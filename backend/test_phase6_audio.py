"""
Phase 6 test suite: Audio Recording & Privacy Lifecycle API.

Uses an isolated temporary SQLite database and temporary AUDIO_DIR so
live data in backend/data/ is never modified.

Usage:
    cd backend
    python -m unittest test_phase6_audio.py -v
"""
import io
import os
import struct
import tempfile
import unittest
import wave

from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

import config
import database
import main
from models.conversation import Conversation
from models.person import Person
from services import audio_service


def _make_tiny_wav(duration_ms: int = 100, sample_rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    n_samples = int(sample_rate * duration_ms / 1000)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack("<" + "h" * n_samples, *([0] * n_samples)))
    return buf.getvalue()


class Phase6AudioTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_phase6.db")
        self.audio_dir = os.path.join(self.tmpdir.name, "audio")
        os.makedirs(self.audio_dir, exist_ok=True)

        self._orig_audio_dir = config.AUDIO_DIR
        self._orig_max_bytes = config.MAX_AUDIO_UPLOAD_BYTES
        config.AUDIO_DIR = self.audio_dir

        self.engine = create_engine(
            f"sqlite:///{self.db_path}", connect_args={"check_same_thread": False}
        )

        @event.listens_for(self.engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        self.TestingSessionLocal = sessionmaker(
            autocommit=False, autoflush=False, bind=self.engine
        )
        database.Base.metadata.create_all(bind=self.engine)

        def override_get_db():
            db = self.TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        main.app.dependency_overrides[database.get_db] = override_get_db
        self.client = TestClient(main.app)
        self.wav_bytes = _make_tiny_wav()

    def tearDown(self):
        main.app.dependency_overrides.clear()
        config.AUDIO_DIR = self._orig_audio_dir
        config.MAX_AUDIO_UPLOAD_BYTES = self._orig_max_bytes
        self.engine.dispose()
        self.tmpdir.cleanup()

    def _create_person(self, name: str, consented: bool = True) -> dict:
        resp = self.client.post(
            "/people",
            json={"name": name, "consented": consented},
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        return resp.json()

    def _upload_audio(
        self,
        person_id: str,
        payload: bytes = None,
        filename: str = "chat.wav",
        content_type: str = "audio/wav",
        **form_data,
    ):
        data = self.wav_bytes if payload is None else payload
        return self.client.post(
            f"/people/{person_id}/conversations/audio",
            files={"file": (filename, data, content_type)},
            data=form_data,
        )

    def test_upload_blocked_without_consent_and_no_file_saved(self):
        bob = self._create_person("Bob", consented=False)
        resp = self._upload_audio(bob["person_id"])
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(os.listdir(self.audio_dir), [])

    def test_upload_unknown_person_404(self):
        resp = self._upload_audio("does-not-exist")
        self.assertEqual(resp.status_code, 404)

    def test_upload_validation_empty_oversized_and_unsupported(self):
        alice = self._create_person("Alice", consented=True)

        # Empty file -> 400
        self.assertEqual(
            self._upload_audio(alice["person_id"], payload=b"").status_code,
            400,
        )

        # Unsupported format -> 415
        self.assertEqual(
            self._upload_audio(
                alice["person_id"],
                payload=b"not audio",
                filename="notes.txt",
                content_type="text/plain",
            ).status_code,
            415,
        )

        # Invalid retention policy -> 422
        self.assertEqual(
            self._upload_audio(
                alice["person_id"],
                retention_policy="forever",
            ).status_code,
            422,
        )

        # Negative duration -> 422
        self.assertEqual(
            self._upload_audio(
                alice["person_id"],
                duration_seconds="-5",
            ).status_code,
            422,
        )

        # Oversized file -> 413
        config.MAX_AUDIO_UPLOAD_BYTES = 100
        self.assertEqual(
            self._upload_audio(alice["person_id"], payload=self.wav_bytes).status_code,
            413,
        )
        self.assertEqual(os.listdir(self.audio_dir), [])

    def test_upload_list_stream_and_path_traversal_sanitization(self):
        alice = self._create_person("Alice", consented=True)
        resp = self._upload_audio(
            alice["person_id"],
            filename="../../evil.wav",
            content_type="audio/wav",
            location="Coffee Shop",
            duration_seconds="12.5",
            retention_policy="meeting",
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        convo = resp.json()
        convo_id = convo["conversation_id"]
        self.assertTrue(convo["has_audio"])
        self.assertEqual(convo["location"], "Coffee Shop")
        self.assertEqual(convo["retention_policy"], "meeting")
        self.assertEqual(convo["audio_size_bytes"], len(self.wav_bytes))
        self.assertEqual(convo["audio_duration_seconds"], 12.5)
        self.assertEqual(convo["audio_content_type"], "audio/wav")
        self.assertNotIn("audio_filename", convo)

        # Stored filename must be a UUID inside self.audio_dir, not "../../evil.wav"
        files_on_disk = os.listdir(self.audio_dir)
        self.assertEqual(len(files_on_disk), 1)
        self.assertTrue(files_on_disk[0].endswith(".wav"))
        self.assertNotIn("evil", files_on_disk[0])

        # List & get
        listed = self.client.get(f"/people/{alice['person_id']}/conversations")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()), 1)
        self.assertEqual(listed.json()[0]["conversation_id"], convo_id)

        single = self.client.get(f"/conversations/{convo_id}")
        self.assertEqual(single.status_code, 200)
        self.assertEqual(single.json()["conversation_id"], convo_id)

        # Stream audio back accurately
        stream = self.client.get(f"/conversations/{convo_id}/audio")
        self.assertEqual(stream.status_code, 200)
        self.assertEqual(stream.content, self.wav_bytes)
        self.assertIn("audio/wav", stream.headers.get("content-type", ""))

    def test_delete_audio_only_keeps_conversation_metadata(self):
        alice = self._create_person("Alice", consented=True)
        convo_id = self._upload_audio(alice["person_id"]).json()["conversation_id"]
        self.assertEqual(len(os.listdir(self.audio_dir)), 1)

        del_audio = self.client.delete(f"/conversations/{convo_id}/audio")
        self.assertEqual(del_audio.status_code, 204)
        self.assertEqual(os.listdir(self.audio_dir), [])

        meta = self.client.get(f"/conversations/{convo_id}").json()
        self.assertFalse(meta["has_audio"])
        self.assertIsNone(meta["audio_size_bytes"])
        self.assertEqual(self.client.get(f"/conversations/{convo_id}/audio").status_code, 404)

    def test_delete_conversation_removes_db_row_and_audio_file(self):
        alice = self._create_person("Alice", consented=True)
        convo_id = self._upload_audio(alice["person_id"]).json()["conversation_id"]
        self.assertEqual(len(os.listdir(self.audio_dir)), 1)

        del_resp = self.client.delete(f"/conversations/{convo_id}")
        self.assertEqual(del_resp.status_code, 204)
        self.assertEqual(os.listdir(self.audio_dir), [])
        self.assertEqual(self.client.get(f"/conversations/{convo_id}").status_code, 404)

    def test_delete_person_removes_all_their_audio_files_and_preserves_others(self):
        alice = self._create_person("Alice", consented=True)
        bob = self._create_person("Bob", consented=True)

        self._upload_audio(alice["person_id"])
        self._upload_audio(alice["person_id"])
        bob_convo = self._upload_audio(bob["person_id"]).json()["conversation_id"]
        self.assertEqual(len(os.listdir(self.audio_dir)), 3)

        del_alice = self.client.delete(f"/people/{alice['person_id']}")
        self.assertEqual(del_alice.status_code, 204)

        # Only Bob's 1 audio file remains
        self.assertEqual(len(os.listdir(self.audio_dir)), 1)
        self.assertEqual(
            self.client.get(f"/conversations/{bob_convo}/audio").status_code,
            200,
        )

    def test_resolve_audio_path_blocks_escape(self):
        self.assertIsNone(audio_service.resolve_audio_path("../secret.db"))
        self.assertIsNone(audio_service.resolve_audio_path("sub/file.wav"))
        self.assertIsNone(audio_service.resolve_audio_path(""))

    def test_webm_codec_mime_type_accepted(self):
        alice = self._create_person("Alice", consented=True)
        resp = self._upload_audio(
            alice["person_id"],
            payload=b"\x1a\x45\xdf\xa3fake-webm",
            filename="recording.webm",
            content_type="audio/webm;codecs=opus",
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        self.assertEqual(resp.json()["audio_content_type"], "audio/webm")

    def test_legacy_conversations_table_migration_preserves_rows(self):
        legacy_db = os.path.join(self.tmpdir.name, "legacy.db")
        legacy_engine = create_engine(f"sqlite:///{legacy_db}")
        try:
            with legacy_engine.begin() as conn:
                conn.execute(text(
                    "CREATE TABLE people (person_id TEXT PRIMARY KEY, name TEXT NOT NULL)"
                ))
                conn.execute(text(
                    "CREATE TABLE conversations ("
                    "conversation_id TEXT PRIMARY KEY, "
                    "person_id TEXT NOT NULL, "
                    "timestamp DATETIME, "
                    "location TEXT, "
                    "transcript TEXT, "
                    "summary TEXT)"
                ))
                conn.execute(text(
                    "INSERT INTO people (person_id, name) VALUES ('p1', 'Alice')"
                ))
                conn.execute(text(
                    "INSERT INTO conversations (conversation_id, person_id, location, transcript) "
                    "VALUES ('c1', 'p1', 'Park', 'Hi there')"
                ))

            database.migrate_conversations_table(legacy_engine)
            # Idempotent second call must also succeed
            database.migrate_conversations_table(legacy_engine)

            with legacy_engine.connect() as conn:
                cols = {r[1] for r in conn.execute(text("PRAGMA table_info(conversations)")).fetchall()}
                for expected in (
                    "retention_policy",
                    "audio_filename",
                    "audio_content_type",
                    "audio_size_bytes",
                    "audio_duration_seconds",
                ):
                    self.assertIn(expected, cols)
                row = conn.execute(text(
                    "SELECT transcript, retention_policy FROM conversations WHERE conversation_id = 'c1'"
                )).fetchone()
                self.assertEqual(row[0], "Hi there")
                self.assertEqual(row[1], "casual")
        finally:
            legacy_engine.dispose()

    def test_global_conversations_list_and_filters(self):
        alice = self._create_person("Alice", consented=True)
        bob = self._create_person("Bob", consented=True)

        self._upload_audio(alice["person_id"], retention_policy="casual", location="Cafe")
        self._upload_audio(bob["person_id"], retention_policy="meeting", location="Office")

        all_resp = self.client.get("/conversations")
        self.assertEqual(all_resp.status_code, 200)
        self.assertEqual(len(all_resp.json()), 2)
        names = {c["person_name"] for c in all_resp.json()}
        self.assertEqual(names, {"Alice", "Bob"})

        by_person = self.client.get(f"/conversations?person_id={bob['person_id']}")
        self.assertEqual(by_person.status_code, 200)
        self.assertEqual(len(by_person.json()), 1)
        self.assertEqual(by_person.json()[0]["person_name"], "Bob")

        by_policy = self.client.get("/conversations?retention_policy=meeting")
        self.assertEqual(by_policy.status_code, 200)
        self.assertEqual(len(by_policy.json()), 1)
        self.assertEqual(by_policy.json()[0]["location"], "Office")

        bad_policy = self.client.get("/conversations?retention_policy=invalid")
        self.assertEqual(bad_policy.status_code, 422)

    def test_delete_person_preserves_audio_files_if_commit_fails(self):
        alice = self._create_person("Alice", consented=True)
        self._upload_audio(alice["person_id"])
        self.assertEqual(len(os.listdir(self.audio_dir)), 1)

        from sqlalchemy.orm import Session as SASession
        with patch.object(SASession, "commit", side_effect=RuntimeError("db failure")):
            with self.assertRaises(RuntimeError):
                self.client.delete(f"/people/{alice['person_id']}")

        # Because commit failed, the audio file MUST still exist on disk.
        self.assertEqual(len(os.listdir(self.audio_dir)), 1)

    def test_health_reports_phase_6(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(resp.json()["phase"], 6)


if __name__ == "__main__":
    unittest.main()

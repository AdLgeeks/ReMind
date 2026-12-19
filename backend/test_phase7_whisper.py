"""
Phase 7 test suite: Whisper Speech-to-Text Transcription API & Privacy Lifecycle.

Uses an isolated temporary SQLite database and temporary AUDIO_DIR so
live data in backend/data/ is never modified.

Usage:
    cd backend
    python -m unittest test_phase7_whisper.py -v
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
from services import speech_service


def _make_tiny_wav(duration_ms: int = 120, sample_rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    n_samples = int(sample_rate * duration_ms / 1000)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack("<" + "h" * n_samples, *([0] * n_samples)))
    return buf.getvalue()


def _fake_result(text: str = "John is starting an AI startup in Bangalore."):
    return speech_service.TranscriptionResult(
        text=text,
        language="en",
        language_probability=0.9821,
        duration_seconds=4.25,
        model=speech_service.get_model_label(),
        segments=[
            {"start": 0.0, "end": 2.1, "text": "John is starting an AI startup"},
            {"start": 2.1, "end": 4.25, "text": "in Bangalore."},
        ],
    )


class Phase7WhisperTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_phase7.db")
        self.audio_dir = os.path.join(self.tmpdir.name, "audio")
        os.makedirs(self.audio_dir, exist_ok=True)

        self._orig_audio_dir = config.AUDIO_DIR
        self._orig_auto_delete = config.WHISPER_AUTO_DELETE_AUDIO
        config.AUDIO_DIR = self.audio_dir
        config.WHISPER_AUTO_DELETE_AUDIO = False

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
        config.WHISPER_AUTO_DELETE_AUDIO = self._orig_auto_delete
        self.engine.dispose()
        self.tmpdir.cleanup()

    def _create_person(self, name: str, consented: bool = True) -> dict:
        resp = self.client.post("/people", json={"name": name, "consented": consented})
        self.assertEqual(resp.status_code, 201, resp.text)
        return resp.json()

    def _upload_audio(self, person_id: str, **form_data) -> dict:
        resp = self.client.post(
            f"/people/{person_id}/conversations/audio",
            files={"file": ("chat.wav", self.wav_bytes, "audio/wav")},
            data=form_data,
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        return resp.json()

    def test_transcribe_existing_conversation_and_retain_audio(self):
        alice = self._create_person("Alice", consented=True)
        convo = self._upload_audio(alice["person_id"], location="Cafe")
        convo_id = convo["conversation_id"]

        with patch("api.conversations.transcribe_audio_file", return_value=_fake_result()) as mock_stt:
            resp = self.client.post(
                f"/conversations/{convo_id}/transcribe",
                json={"language": "en", "delete_audio_after": False},
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        mock_stt.assert_called_once()
        self.assertEqual(mock_stt.call_args.kwargs.get("language"), "en")

        body = resp.json()
        self.assertEqual(body["transcript"], "John is starting an AI startup in Bangalore.")
        self.assertEqual(body["transcript_language"], "en")
        self.assertAlmostEqual(body["transcript_language_prob"], 0.9821, places=4)
        self.assertEqual(body["transcript_model"], speech_service.get_model_label())
        self.assertIsNotNone(body["transcribed_at"])
        self.assertEqual(len(body["segments"]), 2)
        self.assertEqual(body["audio_duration_seconds"], 4.25)
        self.assertTrue(body["has_audio"])
        self.assertEqual(len(os.listdir(self.audio_dir)), 1)

    def test_transcribe_with_delete_audio_after_cleans_disk(self):
        alice = self._create_person("Alice", consented=True)
        convo_id = self._upload_audio(alice["person_id"])["conversation_id"]
        self.assertEqual(len(os.listdir(self.audio_dir)), 1)

        with patch("api.conversations.transcribe_audio_file", return_value=_fake_result()):
            resp = self.client.post(
                f"/conversations/{convo_id}/transcribe",
                json={"delete_audio_after": True},
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertFalse(body["has_audio"])
        self.assertIsNotNone(body["transcript"])
        self.assertEqual(os.listdir(self.audio_dir), [])
        self.assertEqual(self.client.get(f"/conversations/{convo_id}/audio").status_code, 404)

    def test_transcribe_blocked_when_consent_revoked(self):
        alice = self._create_person("Alice", consented=True)
        convo_id = self._upload_audio(alice["person_id"])["conversation_id"]
        self.client.patch(f"/people/{alice['person_id']}", json={"consented": False})

        with patch("api.conversations.transcribe_audio_file", return_value=_fake_result()) as mock_stt:
            resp = self.client.post(f"/conversations/{convo_id}/transcribe")
        self.assertEqual(resp.status_code, 403)
        mock_stt.assert_not_called()

    def test_transcribe_missing_conversation_or_audio_404(self):
        self.assertEqual(
            self.client.post("/conversations/does-not-exist/transcribe").status_code,
            404,
        )
        alice = self._create_person("Alice", consented=True)
        convo_id = self._upload_audio(alice["person_id"])["conversation_id"]
        self.client.delete(f"/conversations/{convo_id}/audio")
        self.assertEqual(
            self.client.post(f"/conversations/{convo_id}/transcribe").status_code,
            404,
        )

    def test_transcribe_model_unavailable_returns_503_and_preserves_audio(self):
        alice = self._create_person("Alice", consented=True)
        convo_id = self._upload_audio(alice["person_id"])["conversation_id"]

        with patch(
            "api.conversations.transcribe_audio_file",
            side_effect=speech_service.SpeechModelUnavailableError("missing model"),
        ):
            resp = self.client.post(
                f"/conversations/{convo_id}/transcribe",
                json={"delete_audio_after": True},
            )
        self.assertEqual(resp.status_code, 503)
        # Raw audio must NOT be deleted when transcription fails.
        self.assertEqual(len(os.listdir(self.audio_dir)), 1)

    def test_transcribe_error_returns_422(self):
        alice = self._create_person("Alice", consented=True)
        convo_id = self._upload_audio(alice["person_id"])["conversation_id"]

        with patch(
            "api.conversations.transcribe_audio_file",
            side_effect=speech_service.TranscriptionError("corrupt audio"),
        ):
            resp = self.client.post(f"/conversations/{convo_id}/transcribe")
        self.assertEqual(resp.status_code, 422)

    def test_one_shot_upload_and_transcribe_ephemeral_audio(self):
        alice = self._create_person("Alice", consented=True)
        with patch("api.conversations.transcribe_audio_file", return_value=_fake_result("Quick sync tomorrow.")):
            resp = self.client.post(
                f"/people/{alice['person_id']}/conversations/transcribe-audio",
                files={"file": ("sync.wav", self.wav_bytes, "audio/wav")},
                data={
                    "location": "Hallway",
                    "retention_policy": "meeting",
                    "delete_audio_after": "true",
                },
            )
        self.assertEqual(resp.status_code, 201, resp.text)
        body = resp.json()
        self.assertEqual(body["transcript"], "Quick sync tomorrow.")
        self.assertFalse(body["has_audio"])
        self.assertEqual(body["location"], "Hallway")
        self.assertEqual(body["retention_policy"], "meeting")
        self.assertEqual(os.listdir(self.audio_dir), [])

    def test_one_shot_failure_leaves_no_orphan_row_or_file(self):
        alice = self._create_person("Alice", consented=True)
        with patch(
            "api.conversations.transcribe_audio_file",
            side_effect=speech_service.SpeechModelUnavailableError("offline"),
        ):
            resp = self.client.post(
                f"/people/{alice['person_id']}/conversations/transcribe-audio",
                files={"file": ("sync.wav", self.wav_bytes, "audio/wav")},
                data={"delete_audio_after": "false"},
            )
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(os.listdir(self.audio_dir), [])
        self.assertEqual(
            self.client.get(f"/people/{alice['person_id']}/conversations").json(),
            [],
        )

    def test_one_shot_blocked_without_consent(self):
        bob = self._create_person("Bob", consented=False)
        resp = self.client.post(
            f"/people/{bob['person_id']}/conversations/transcribe-audio",
            files={"file": ("sync.wav", self.wav_bytes, "audio/wav")},
        )
        self.assertEqual(resp.status_code, 403)

    def test_edit_transcript_endpoint(self):
        alice = self._create_person("Alice", consented=True)
        convo_id = self._upload_audio(alice["person_id"])["conversation_id"]
        patch_resp = self.client.patch(
            f"/conversations/{convo_id}/transcript",
            json={"transcript": "  Corrected transcript text.  "},
        )
        self.assertEqual(patch_resp.status_code, 200, patch_resp.text)
        self.assertEqual(patch_resp.json()["transcript"], "Corrected transcript text.")
        self.assertEqual(
            self.client.patch("/conversations/nope/transcript", json={"transcript": "x"}).status_code,
            404,
        )

    def test_speech_service_raises_when_whisper_missing(self):
        old_model = speech_service._model
        old_avail = speech_service.FASTER_WHISPER_AVAILABLE
        try:
            speech_service._model = None
            speech_service.FASTER_WHISPER_AVAILABLE = False
            with self.assertRaises(speech_service.SpeechModelUnavailableError):
                speech_service._get_model()
        finally:
            speech_service._model = old_model
            speech_service.FASTER_WHISPER_AVAILABLE = old_avail

    def test_legacy_migration_adds_phase7_columns(self):
        legacy_db = os.path.join(self.tmpdir.name, "legacy7.db")
        legacy_engine = create_engine(f"sqlite:///{legacy_db}")
        try:
            with legacy_engine.begin() as conn:
                conn.execute(text(
                    "CREATE TABLE conversations ("
                    "conversation_id TEXT PRIMARY KEY, "
                    "person_id TEXT NOT NULL, "
                    "timestamp DATETIME, "
                    "location TEXT, "
                    "transcript TEXT, "
                    "summary TEXT)"
                ))
            database.migrate_conversations_table(legacy_engine)
            database.migrate_conversations_table(legacy_engine)
            with legacy_engine.connect() as conn:
                cols = {r[1] for r in conn.execute(text("PRAGMA table_info(conversations)")).fetchall()}
                for expected in (
                    "transcript_language",
                    "transcript_language_prob",
                    "transcript_model",
                    "transcript_segments_json",
                    "transcribed_at",
                ):
                    self.assertIn(expected, cols)
        finally:
            legacy_engine.dispose()

    def test_one_shot_runs_transcription_in_threadpool(self):
        alice = self._create_person("Alice", consented=True)
        called_args = []

        async def spy_threadpool(func, *args, **kwargs):
            called_args.append((func, args, kwargs))
            return _fake_result("Threaded transcript")

        with patch("api.conversations.run_in_threadpool", side_effect=spy_threadpool):
            r_temp = self.client.post(
                f"/people/{alice['person_id']}/conversations/transcribe-audio",
                files={"file": ("sync.wav", self.wav_bytes, "audio/wav")},
                data={"delete_audio_after": "true"},
            )
            r_keep = self.client.post(
                f"/people/{alice['person_id']}/conversations/transcribe-audio",
                files={"file": ("sync2.wav", self.wav_bytes, "audio/wav")},
                data={"delete_audio_after": "false"},
            )
        self.assertEqual(r_temp.status_code, 201, r_temp.text)
        self.assertEqual(r_keep.status_code, 201, r_keep.text)
        self.assertEqual(len(called_args), 2)
        self.assertIs(called_args[0][0], speech_service.transcribe_audio_file)
        self.assertIs(called_args[1][0], speech_service.transcribe_audio_file)

    def test_health_reports_phase_7(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["phase"], 7)
        self.assertEqual(body["stt_backend"], "faster-whisper")


if __name__ == "__main__":
    unittest.main()

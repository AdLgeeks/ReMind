"""
Comprehensive tests for security, privacy, consent, recognition logic,
embedding model errors, CORS, threshold consistency, and cascade deletion.

Uses an isolated temporary SQLite database so backend/data/memory_os.db
is never modified.

Usage:
    cd backend
    python -m unittest test_security_and_core.py -v
"""
import os
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

import config
import database
import main
from models.conversation import Conversation
from models.event import Event
from models.face import Face
from models.memory import Memory, MemoryType
from models.person import Person
from models.relationship import RelationshipMilestone
from models.reminder import Reminder
from services import face_service, recognition_service


def _unit_vec(seed: int, dim: int = 512) -> list[float]:
    rng = np.random.default_rng(seed)
    v = rng.normal(size=dim).astype(np.float64)
    v /= np.linalg.norm(v)
    return v.tolist()


def _vec_with_cosine(base: list[float], target_cos: float, seed: int = 999) -> list[float]:
    b = np.array(base, dtype=np.float64)
    b /= np.linalg.norm(b)
    rng = np.random.default_rng(seed)
    orth = rng.normal(size=b.shape)
    orth -= np.dot(orth, b) * b
    orth /= np.linalg.norm(orth)
    v = target_cos * b + np.sqrt(max(0.0, 1.0 - target_cos ** 2)) * orth
    v /= np.linalg.norm(v)
    return v.tolist()


class ReMindSecurityAndCoreTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test_memory_os.db")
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

    def tearDown(self):
        main.app.dependency_overrides.clear()
        self.engine.dispose()
        self.tmpdir.cleanup()

    def _create_person(self, name: str, consented: bool = True) -> dict:
        resp = self.client.post(
            "/people",
            json={
                "name": name,
                "relationship_label": "Friend",
                "where_met": "Campus",
                "consented": consented,
            },
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        return resp.json()

    def _add_face_via_api(self, person_id: str, embedding: list[float]):
        with patch(
            "api.faces.extract_single_face_embedding",
            return_value=(embedding, 0.99, [0.0, 0.0, 100.0, 100.0]),
        ):
            return self.client.post(
                f"/people/{person_id}/faces",
                files={"file": ("face.jpg", b"fake-jpeg", "image/jpeg")},
            )

    def _recognize_via_api(self, embedding: list[float]):
        with patch(
            "api.recognition.extract_single_face_embedding",
            return_value=(embedding, 0.99, [0.0, 0.0, 100.0, 100.0]),
        ):
            return self.client.post(
                "/recognize",
                files={"file": ("frame.jpg", b"fake-jpeg", "image/jpeg")},
            )

    # 1. Consent filtering in recognition
    def test_revoked_consent_blocks_recognition_and_last_seen_update(self):
        vec = _unit_vec(1)
        alice = self._create_person("Alice", consented=True)
        alice_id = alice["person_id"]

        self.assertEqual(self._add_face_via_api(alice_id, vec).status_code, 201)

        # Consented: matches
        r1 = self._recognize_via_api(vec)
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.json()["matched"])
        self.assertEqual(r1.json()["person"]["person_id"], alice_id)
        last_seen_before = r1.json()["person"]["last_seen"]
        self.assertIsNotNone(last_seen_before)

        # Revoke consent
        patch_resp = self.client.patch(f"/people/{alice_id}", json={"consented": False})
        self.assertEqual(patch_resp.status_code, 200)
        self.assertFalse(patch_resp.json()["consented"])

        # Revoked: MUST NOT match
        r2 = self._recognize_via_api(vec)
        self.assertEqual(r2.status_code, 200)
        self.assertFalse(r2.json()["matched"])
        self.assertIsNone(r2.json()["person"])
        self.assertEqual(r2.json()["similarity"], 0.0)

        # last_seen must not have been updated while unconsented
        alice_after = self.client.get(f"/people/{alice_id}").json()
        self.assertEqual(alice_after["last_seen"], last_seen_before)

        # Re-grant consent: matches again
        self.assertEqual(
            self.client.patch(f"/people/{alice_id}", json={"consented": True}).status_code,
            200,
        )
        r3 = self._recognize_via_api(vec)
        self.assertTrue(r3.json()["matched"])
        self.assertEqual(r3.json()["person"]["person_id"], alice_id)

    def test_unconsented_higher_similarity_person_does_not_mask_consented_person(self):
        query = _unit_vec(10)
        consented_vec = _vec_with_cosine(query, config.SIMILARITY_THRESHOLD + 0.15)
        unconsented = self._create_person("Hidden", consented=True)
        visible = self._create_person("Visible", consented=True)

        self.assertEqual(self._add_face_via_api(unconsented["person_id"], query).status_code, 201)
        self.assertEqual(self._add_face_via_api(visible["person_id"], consented_vec).status_code, 201)

        # Revoke consent for the closer match
        self.client.patch(f"/people/{unconsented['person_id']}", json={"consented": False})

        resp = self._recognize_via_api(query)
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["matched"])
        self.assertEqual(body["person"]["person_id"], visible["person_id"])

    def test_unconsented_person_cannot_enroll_face(self):
        bob = self._create_person("Bob", consented=False)
        resp = self._add_face_via_api(bob["person_id"], _unit_vec(2))
        self.assertEqual(resp.status_code, 403)

    # 2. Incompatible fallback embeddings removed
    def test_no_fallback_embedding_helpers_exist(self):
        self.assertFalse(hasattr(face_service, "_compute_fallback_embedding"))
        self.assertFalse(hasattr(face_service, "_get_cascade"))

    def test_model_unavailable_raises_and_returns_503(self):
        old_app = face_service._app
        old_avail = face_service.INSIGHTFACE_AVAILABLE
        try:
            face_service._app = None
            face_service.INSIGHTFACE_AVAILABLE = False

            import cv2
            img = np.full((100, 100, 3), 128, dtype=np.uint8)
            ok, encoded = cv2.imencode(".jpg", img)
            self.assertTrue(ok)
            jpeg_bytes = encoded.tobytes()

            with self.assertRaises(face_service.FaceModelUnavailableError):
                face_service.extract_single_face_embedding(jpeg_bytes)

            alice = self._create_person("Alice", consented=True)
            enroll_resp = self.client.post(
                f"/people/{alice['person_id']}/faces",
                files={"file": ("face.jpg", jpeg_bytes, "image/jpeg")},
            )
            self.assertEqual(enroll_resp.status_code, 503)

            rec_resp = self.client.post(
                "/recognize",
                files={"file": ("frame.jpg", jpeg_bytes, "image/jpeg")},
            )
            self.assertEqual(rec_resp.status_code, 503)
        finally:
            face_service._app = old_app
            face_service.INSIGHTFACE_AVAILABLE = old_avail

    def test_model_init_failure_raises_face_model_unavailable(self):
        old_app = face_service._app
        old_avail = face_service.INSIGHTFACE_AVAILABLE
        try:
            face_service._app = None
            face_service.INSIGHTFACE_AVAILABLE = True
            with patch.object(face_service, "FaceAnalysis", side_effect=RuntimeError("boom")):
                with self.assertRaises(face_service.FaceModelUnavailableError):
                    face_service._get_app()
        finally:
            face_service._app = old_app
            face_service.INSIGHTFACE_AVAILABLE = old_avail

    def test_invalid_and_empty_image_bytes_rejected_422(self):
        for payload in (b"", b"not-an-image"):
            resp = self.client.post(
                "/recognize",
                files={"file": ("bad.jpg", payload, "image/jpeg")},
            )
            self.assertEqual(resp.status_code, 422)

    def test_multiple_faces_rejected_422(self):
        alice = self._create_person("Alice", consented=True)
        err = face_service.MultipleFacesDetectedError(2)
        with patch("api.faces.extract_single_face_embedding", side_effect=err):
            r1 = self.client.post(
                f"/people/{alice['person_id']}/faces",
                files={"file": ("two.jpg", b"fake", "image/jpeg")},
            )
            self.assertEqual(r1.status_code, 422)
        with patch("api.recognition.extract_single_face_embedding", side_effect=err):
            r2 = self.client.post(
                "/recognize",
                files={"file": ("two.jpg", b"fake", "image/jpeg")},
            )
            self.assertEqual(r2.status_code, 422)

    # 3. Threshold consistency & defensive vector checks
    def test_threshold_is_single_source_of_truth(self):
        self.assertEqual(recognition_service.SIMILARITY_THRESHOLD, config.SIMILARITY_THRESHOLD)

    def test_threshold_boundary_behavior(self):
        base = _unit_vec(20)
        alice = self._create_person("Alice", consented=True)
        self.assertEqual(self._add_face_via_api(alice["person_id"], base).status_code, 201)

        below = _vec_with_cosine(base, config.SIMILARITY_THRESHOLD - 0.02, seed=101)
        r_below = self._recognize_via_api(below)
        self.assertEqual(r_below.status_code, 200)
        self.assertFalse(r_below.json()["matched"])
        self.assertIsNone(r_below.json()["person"])

        above = _vec_with_cosine(base, config.SIMILARITY_THRESHOLD + 0.02, seed=102)
        r_above = self._recognize_via_api(above)
        self.assertEqual(r_above.status_code, 200)
        self.assertTrue(r_above.json()["matched"])
        self.assertEqual(r_above.json()["person"]["person_id"], alice["person_id"])

    def test_mismatched_dim_and_zero_vectors_safely_ignored(self):
        db = self.TestingSessionLocal()
        try:
            alice = Person(name="Alice", consented=True)
            db.add(alice)
            db.commit()
            db.refresh(alice)

            bad_dim = Face(person_id=alice.person_id)
            bad_dim.set_embedding([1.0, 0.0, 0.0])  # wrong dim (3 vs 512)
            zero_vec = Face(person_id=alice.person_id)
            zero_vec.set_embedding([0.0] * 512)
            db.add_all([bad_dim, zero_vec])
            db.commit()

            match = recognition_service.recognize(db, _unit_vec(30))
            self.assertFalse(match.is_match)
            self.assertIsNone(match.person)
            self.assertEqual(match.similarity, 0.0)

            zero_query_match = recognition_service.recognize(db, [0.0] * 512)
            self.assertFalse(zero_query_match.is_match)
            self.assertEqual(zero_query_match.similarity, 0.0)
        finally:
            db.close()

    def test_max_similarity_across_multiple_samples(self):
        query = _unit_vec(40)
        weak = _vec_with_cosine(query, 0.1, seed=201)
        strong = _vec_with_cosine(query, 0.92, seed=202)
        alice = self._create_person("Alice", consented=True)
        self.assertEqual(self._add_face_via_api(alice["person_id"], weak).status_code, 201)
        self.assertEqual(self._add_face_via_api(alice["person_id"], strong).status_code, 201)

        resp = self._recognize_via_api(query)
        self.assertTrue(resp.json()["matched"])
        self.assertAlmostEqual(resp.json()["similarity"], 0.92, places=2)

    # 4. CORS configuration
    def test_cors_allows_configured_origins_and_blocks_unknown(self):
        allowed_origin = config.CORS_ALLOW_ORIGINS[0]
        r_allowed = self.client.get("/health", headers={"Origin": allowed_origin})
        self.assertEqual(r_allowed.status_code, 200)
        self.assertEqual(r_allowed.headers.get("access-control-allow-origin"), allowed_origin)
        self.assertNotEqual(r_allowed.headers.get("access-control-allow-origin"), "*")

        r_preflight = self.client.options(
            "/people",
            headers={
                "Origin": allowed_origin,
                "Access-Control-Request-Method": "DELETE",
            },
        )
        self.assertEqual(r_preflight.status_code, 200)
        self.assertEqual(r_preflight.headers.get("access-control-allow-origin"), allowed_origin)

        r_blocked = self.client.get("/health", headers={"Origin": "https://evil.example"})
        self.assertEqual(r_blocked.status_code, 200)
        self.assertIsNone(r_blocked.headers.get("access-control-allow-origin"))

    # 5. Person deletion and full cascade data cleanup
    def test_sqlite_foreign_keys_enabled(self):
        db = self.TestingSessionLocal()
        try:
            pragma = db.execute(text("PRAGMA foreign_keys")).scalar()
            self.assertEqual(pragma, 1)
        finally:
            db.close()

        # Also verify the production engine listener enables PRAGMA foreign_keys=ON
        prod_db = database.SessionLocal()
        try:
            self.assertEqual(prod_db.execute(text("PRAGMA foreign_keys")).scalar(), 1)
        finally:
            prod_db.close()

    def test_delete_person_cascades_all_linked_records_and_preserves_others(self):
        vec_a = _unit_vec(50)
        vec_b = _unit_vec(60)
        db = self.TestingSessionLocal()
        try:
            def seed_person(name: str, vec: list[float]) -> str:
                p = Person(name=name, relationship_label="Colleague", consented=True)
                db.add(p)
                db.flush()

                f1 = Face(person_id=p.person_id, det_score=0.98)
                f1.set_embedding(vec)
                f2 = Face(person_id=p.person_id, det_score=0.95)
                f2.set_embedding(_vec_with_cosine(vec, 0.9, seed=77))

                convo = Conversation(
                    person_id=p.person_id,
                    location="Cafe",
                    transcript="Hello world",
                    summary="Quick chat",
                )
                db.add_all([f1, f2, convo])
                db.flush()

                mem_b = Memory(
                    person_id=p.person_id,
                    source_conversation_id=convo.conversation_id,
                    type=MemoryType.LIFE_EVENT,
                    predicate="lives_in",
                    fact="Lives in Hyderabad",
                )
                db.add(mem_b)
                db.flush()

                mem_a = Memory(
                    person_id=p.person_id,
                    source_conversation_id=convo.conversation_id,
                    type=MemoryType.LIFE_EVENT,
                    predicate="lives_in",
                    fact="Lives in Bangalore",
                    superseded_by_id=mem_b.memory_id,
                )
                ev = Event(person_id=p.person_id, event_type="moved", description="Moved cities")
                ms = RelationshipMilestone(person_id=p.person_id, label="Friend", note="Met again")
                rem = Reminder(person_id=p.person_id, reminder_text="Ask about the move")
                db.add_all([mem_a, ev, ms, rem])
                db.commit()
                return p.person_id

            alice_id = seed_person("Alice", vec_a)
            bob_id = seed_person("Bob", vec_b)
        finally:
            db.close()

        # Delete Alice via HTTP API
        del_resp = self.client.delete(f"/people/{alice_id}")
        self.assertEqual(del_resp.status_code, 204)
        self.assertEqual(self.client.get(f"/people/{alice_id}").status_code, 404)

        # Verify 0 rows remain for Alice across every table, and Bob is untouched
        db = self.TestingSessionLocal()
        try:
            for model in (Person, Face, Conversation, Memory, Event, RelationshipMilestone, Reminder):
                alice_count = db.query(model).filter_by(person_id=alice_id).count()
                bob_count = db.query(model).filter_by(person_id=bob_id).count()
                self.assertEqual(alice_count, 0, f"Orphan rows left in {model.__tablename__} for Alice")
                self.assertGreater(bob_count, 0, f"Bob's rows were unexpectedly removed from {model.__tablename__}")
        finally:
            db.close()

        # Alice's face no longer recognizes; Bob's still does
        self.assertFalse(self._recognize_via_api(vec_a).json()["matched"])
        bob_match = self._recognize_via_api(vec_b).json()
        self.assertTrue(bob_match["matched"])
        self.assertEqual(bob_match["person"]["person_id"], bob_id)

    def test_delete_all_faces_clears_only_target_person(self):
        vec_a = _unit_vec(70)
        vec_b = _unit_vec(80)
        alice = self._create_person("Alice", consented=True)
        bob = self._create_person("Bob", consented=True)
        self._add_face_via_api(alice["person_id"], vec_a)
        self._add_face_via_api(alice["person_id"], _vec_with_cosine(vec_a, 0.9, seed=301))
        self._add_face_via_api(bob["person_id"], vec_b)

        resp = self.client.delete(f"/people/{alice['person_id']}/faces")
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(self.client.get(f"/people/{alice['person_id']}/faces").json(), [])
        self.assertEqual(len(self.client.get(f"/people/{bob['person_id']}/faces").json()), 1)
        self.assertFalse(self._recognize_via_api(vec_a).json()["matched"])


if __name__ == "__main__":
    unittest.main()

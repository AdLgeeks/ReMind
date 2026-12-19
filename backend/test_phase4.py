"""
Phase 4 test script.

This is your Milestone 1 loop, tested for real:
  Register John (face) -> point camera at John -> recognized as John
  Register John only    -> point camera at a stranger -> Unknown

Uses two DIFFERENT real face photos (not the same image twice), so a
false "always matches" bug can't hide behind a rigged test.

Usage:
    cd backend
    python test_phase4.py
"""
import os
import subprocess

from fastapi.testclient import TestClient

from config import SIMILARITY_THRESHOLD
from database import reset_db
from main import app

client = TestClient(app)

import tempfile

JOHN_PHOTO = os.path.join(tempfile.gettempdir(), "test_face.jpg")        # lena.jpg - used as John's enrollment + recognition photo
STRANGER_PHOTO = os.path.join(tempfile.gettempdir(), "stranger_face.jpg")  # messi5.jpg - a different real face, never enrolled


def ensure_test_images():
    if not os.path.exists(JOHN_PHOTO):
        subprocess.run([
            "curl", "-sL", "-o", JOHN_PHOTO,
            "https://raw.githubusercontent.com/opencv/opencv/master/samples/data/lena.jpg",
        ], check=True)
    if not os.path.exists(STRANGER_PHOTO):
        subprocess.run([
            "curl", "-sL", "-o", STRANGER_PHOTO,
            "https://raw.githubusercontent.com/opencv/opencv/master/samples/data/messi5.jpg",
        ], check=True)


def main():
    ensure_test_images()
    reset_db()

    # 1. Recognize BEFORE anyone is enrolled -> Unknown (empty DB case)
    with open(JOHN_PHOTO, "rb") as f:
        resp = client.post("/recognize", files={"file": ("frame.jpg", f, "image/jpeg")})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["matched"] is False
    assert body["person"] is None
    print(f"OK: recognize on empty DB -> Unknown (similarity={body['similarity']})")

    # 2. Register John, consent, enroll his face
    resp = client.post("/people", json={
        "name": "John", "relationship_label": "College Friend", "consented": True,
    })
    john_id = resp.json()["person_id"]
    with open(JOHN_PHOTO, "rb") as f:
        resp = client.post(f"/people/{john_id}/faces", files={"file": ("john1.jpg", f, "image/jpeg")})
    assert resp.status_code == 201
    print("OK: enrolled John's face")

    # 3. Point camera at John (same photo) -> should recognize him with high confidence
    with open(JOHN_PHOTO, "rb") as f:
        resp = client.post("/recognize", files={"file": ("frame.jpg", f, "image/jpeg")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["matched"] is True, body
    assert body["person"]["name"] == "John"
    print(f"OK: recognized John -> similarity={body['similarity']}")

    # 4. Confirm last_seen got bumped by recognition
    resp = client.get(f"/people/{john_id}")
    assert resp.json()["last_seen"] is not None
    print("OK: last_seen updated after recognition")

    # 5. Point camera at a STRANGER (different real face, never enrolled) -> Unknown
    with open(STRANGER_PHOTO, "rb") as f:
        resp = client.post("/recognize", files={"file": ("frame.jpg", f, "image/jpeg")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["matched"] is False, f"FALSE POSITIVE: stranger matched with similarity={body['similarity']}"
    print(f"OK: stranger correctly Unknown -> similarity={body['similarity']} "
          f"(below threshold {SIMILARITY_THRESHOLD})")

    # 6. Register a second person (Sarah) with her own distinct face, confirm no cross-match
    resp = client.post("/people", json={"name": "Sarah", "consented": True})
    sarah_id = resp.json()["person_id"]
    with open(STRANGER_PHOTO, "rb") as f:
        resp = client.post(f"/people/{sarah_id}/faces", files={"file": ("sarah1.jpg", f, "image/jpeg")})
    assert resp.status_code == 201

    with open(STRANGER_PHOTO, "rb") as f:
        resp = client.post("/recognize", files={"file": ("frame.jpg", f, "image/jpeg")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["matched"] is True
    assert body["person"]["name"] == "Sarah", f"expected Sarah, got {body['person']}"
    print(f"OK: recognized Sarah (not confused with John) -> similarity={body['similarity']}")

    # 7. John's photo still correctly resolves to John, not Sarah, with two people enrolled
    with open(JOHN_PHOTO, "rb") as f:
        resp = client.post("/recognize", files={"file": ("frame.jpg", f, "image/jpeg")})
    body = resp.json()
    assert body["matched"] is True
    assert body["person"]["name"] == "John", f"expected John, got {body['person']}"
    print(f"OK: recognized John correctly with 2 people enrolled -> similarity={body['similarity']}")

    print("\nAll Phase 4 checks passed - the Milestone 1 loop works end to end.")


if __name__ == "__main__":
    main()

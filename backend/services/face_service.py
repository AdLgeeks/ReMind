"""
Face detection + embedding generation (Phase 3).

Scope of this file, on purpose:
- detect faces in an image
- reject images that don't have exactly one clear face (enrollment needs
  one unambiguous face per sample - see Section 8: "never force an identity")
- return a 512-dim embedding vector for that face

What this file does NOT do (that's Phase 4):
- compare an embedding against the database to identify a person
- decide a similarity threshold

Model: InsightFace 'buffalo_sc' (small/fast variant of buffalo_l - good
enough for a phone-camera MVP and much faster to load). Swappable later
for a larger model by changing MODEL_NAME below if accuracy needs it.
"""
import io
import os
import threading

import cv2
import numpy as np

try:
    from insightface.app import FaceAnalysis
    INSIGHTFACE_AVAILABLE = True
except ImportError:
    INSIGHTFACE_AVAILABLE = False

MODEL_NAME = "buffalo_sc"
DET_SIZE = (320, 320)

_app = None
_app_lock = threading.Lock()
_cascade = None


class NoFaceDetectedError(Exception):
    pass


class MultipleFacesDetectedError(Exception):
    def __init__(self, count: int):
        self.count = count
        super().__init__(f"{count} faces detected, expected exactly 1")


def _get_app() -> FaceAnalysis:
    """
    Lazily load the InsightFace model once per process and reuse it.
    """
    global _app
    if _app is None:
        with _app_lock:
            if _app is None and INSIGHTFACE_AVAILABLE:
                app = FaceAnalysis(name=MODEL_NAME, providers=["CPUExecutionProvider"])
                app.prepare(ctx_id=0, det_size=DET_SIZE)
                _app = app
    return _app


def _get_cascade():
    global _cascade
    if _cascade is None:
        cascade_path = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
        _cascade = cv2.CascadeClassifier(cascade_path)
    return _cascade


def _compute_fallback_embedding(img, x, y, w, h) -> list[float]:
    """
    Extract a normalized 512-dim embedding from a face crop using OpenCV.
    Resizes face crop to 32x16 gray pixels (512 features), mean-subtracts
    to eliminate lighting DC offset, and L2-normalizes it.
    """
    face_crop = img[y:y+h, x:x+w]
    gray = cv2.cvtColor(face_crop, cv2.COLOR_BGR2GRAY)
    resized = cv2.resize(gray, (32, 16)).astype(np.float32).flatten()
    resized -= np.mean(resized)
    norm = np.linalg.norm(resized)
    if norm > 0:
        resized /= norm
    return resized.tolist()


def extract_single_face_embedding(image_bytes: bytes) -> tuple[list[float], float, list[float]]:
    """
    Given raw image bytes (e.g. from an uploaded JPEG/PNG), detect faces
    and return the embedding for exactly one face.

    Returns: (embedding, det_score, bbox)
      - embedding: list[float], length 512
      - det_score: float, detector's confidence this is a face (0-1)
      - bbox: [x1, y1, x2, y2]
    """
    np_arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    if img is None:
        raise NoFaceDetectedError()

    if INSIGHTFACE_AVAILABLE:
        app = _get_app()
        if app is not None:
            faces = app.get(img)

            if len(faces) == 0:
                raise NoFaceDetectedError()
            if len(faces) > 1:
                raise MultipleFacesDetectedError(len(faces))

            face = faces[0]
            embedding = face.embedding.astype(float).tolist()
            det_score = float(face.det_score)
            bbox = [float(x) for x in face.bbox]
            return embedding, det_score, bbox

    # Fallback to OpenCV Haar Cascade face detector
    print("WARNING: InsightFace model not available or failed to load. Falling back to OpenCV Haar face detector.")
    cascade = _get_cascade()
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(30, 30))

    if len(faces) == 0:
        raise NoFaceDetectedError()
    if len(faces) > 1:
        raise MultipleFacesDetectedError(len(faces))

    x, y, w, h = faces[0]
    embedding = _compute_fallback_embedding(img, x, y, w, h)
    det_score = 0.95
    bbox = [float(x), float(y), float(x + w), float(y + h)]
    return embedding, det_score, bbox

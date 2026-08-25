"""
Face recognition (Phase 4).

Given a query embedding, find the best-matching person in the database
by cosine similarity against every stored Face sample, then decide
whether that match is confident enough to report - or "Unknown".

Section 8 rule this file exists to enforce: "Never force an identity."
A low-confidence match must come back as Unknown, not as a guess.

Scope, on purpose:
- brute-force cosine similarity across all Face rows (fine for tens/
  low hundreds of people - this is Phase 4, not the FAISS optimization
  mentioned for later scale in Section 15)
- one person is matched per query face

What this file does NOT do:
- multi-face / multi-person frames (Phase 16, out of MVP scope)
- decide the threshold value in stone - THRESHOLD below is a starting
  point and needs real calibration against your own enrollment photos
  (Section 8: "must be experimentally calibrated with your model and
  dataset")
"""
from dataclasses import dataclass

import numpy as np
from sqlalchemy.orm import Session

from models.face import Face
from models.person import Person

# Cosine similarity threshold for buffalo_sc embeddings.
# Starting point only - see module docstring. Calibrate against real
# enrollment + recognition photos before relying on this for anything
# beyond a demo.
SIMILARITY_THRESHOLD = 0.45


@dataclass
class RecognitionMatch:
    person: Person | None
    similarity: float  # best similarity score found, even if below threshold
    is_match: bool      # True only if similarity >= SIMILARITY_THRESHOLD


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    denom = (np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def recognize(db: Session, query_embedding: list[float]) -> RecognitionMatch:
    """
    Compare a query embedding against every stored Face sample.
    A person can have multiple Face rows (multiple enrollment samples) -
    we take the BEST (max) similarity across all of a person's samples,
    since any one good sample matching is enough to identify them.
    """
    query_vec = np.array(query_embedding, dtype=float)

    all_faces = db.query(Face).all()
    if not all_faces:
        return RecognitionMatch(person=None, similarity=0.0, is_match=False)

    best_similarity = -1.0
    best_person_id = None

    for face in all_faces:
        stored_vec = np.array(face.get_embedding(), dtype=float)
        sim = _cosine_similarity(query_vec, stored_vec)
        if sim > best_similarity:
            best_similarity = sim
            best_person_id = face.person_id

    is_match = best_similarity >= SIMILARITY_THRESHOLD

    person = None
    if is_match and best_person_id:
        person = db.query(Person).filter_by(person_id=best_person_id).first()

    return RecognitionMatch(
        person=person if is_match else None,
        similarity=round(best_similarity, 4),
        is_match=is_match,
    )

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session

from database import get_db
from schemas.person import PersonOut
from schemas.recognition import RecognitionResult
from services.face_service import (
    extract_single_face_embedding,
    FaceModelUnavailableError,
    NoFaceDetectedError,
    MultipleFacesDetectedError,
)
from services.recognition_service import recognize

router = APIRouter(tags=["recognition"])


@router.post("/recognize", response_model=RecognitionResult)
async def recognize_face(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    'Point the camera at someone' (Phase 4 / Section 8).

    Detects the face in the uploaded frame, embeds it, and compares
    against everyone enrolled. Returns matched=False (Unknown) if no
    stored person clears the similarity threshold - this is a hard
    rule, not a fallback: see Section 8, "never force an identity."

    On a successful match, last_seen is bumped to now, same as the
    manual /people/{id}/mark-seen endpoint from Phase 2.
    """
    image_bytes = await file.read()

    try:
        embedding, det_score, bbox = extract_single_face_embedding(image_bytes)
    except FaceModelUnavailableError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except NoFaceDetectedError:
        raise HTTPException(status_code=422, detail="No face detected in frame.")
    except MultipleFacesDetectedError as e:
        raise HTTPException(
            status_code=422,
            detail=f"{e.count} faces detected. Multi-person recognition is a future phase - "
                   f"please frame one person at a time.",
        )

    result = recognize(db, embedding)

    if result.is_match and result.person:
        result.person.last_seen = datetime.utcnow()
        db.commit()
        db.refresh(result.person)
        return RecognitionResult(
            matched=True,
            similarity=result.similarity,
            person=PersonOut.from_orm_person(result.person),
        )

    return RecognitionResult(matched=False, similarity=result.similarity, person=None)

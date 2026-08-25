from typing import Optional

from pydantic import BaseModel

from schemas.person import PersonOut


class RecognitionResult(BaseModel):
    """
    Response for POST /recognize.

    matched=False means "Unknown person" - person will be null.
    Never send back a low-confidence guess as if it were a match;
    see Section 8: "never force an identity."
    """
    matched: bool
    similarity: float
    person: Optional[PersonOut] = None

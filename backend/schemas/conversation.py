from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict


class ConversationOut(BaseModel):
    """
    API representation of a conversation record (Phase 6).
    Deliberately does not expose server filesystem paths.
    """
    model_config = ConfigDict(from_attributes=True)

    conversation_id: str
    person_id: str
    person_name: Optional[str] = None
    timestamp: datetime
    location: Optional[str] = None
    retention_policy: Literal["casual", "meeting"] = "casual"
    has_audio: bool = False
    audio_content_type: Optional[str] = None
    audio_size_bytes: Optional[int] = None
    audio_duration_seconds: Optional[float] = None
    transcript: Optional[str] = None
    summary: Optional[str] = None

    @classmethod
    def from_orm_conversation(cls, convo, person_name: Optional[str] = None) -> "ConversationOut":
        return cls(
            conversation_id=convo.conversation_id,
            person_id=convo.person_id,
            person_name=person_name if person_name is not None else (convo.person.name if getattr(convo, "person", None) else None),
            timestamp=convo.timestamp,
            location=convo.location,
            retention_policy=convo.retention_policy if convo.retention_policy in ("casual", "meeting") else "casual",
            has_audio=bool(convo.audio_filename),
            audio_content_type=convo.audio_content_type,
            audio_size_bytes=convo.audio_size_bytes,
            audio_duration_seconds=convo.audio_duration_seconds,
            transcript=convo.transcript,
            summary=convo.summary,
        )

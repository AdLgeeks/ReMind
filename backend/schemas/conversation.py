import json
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str


class TranscribeRequest(BaseModel):
    language: Optional[str] = Field(None, max_length=10, description="Optional ISO-639-1 language code (e.g. 'en')")
    delete_audio_after: Optional[bool] = Field(
        None,
        description="If true, delete raw audio after successful transcription (defaults to WHISPER_AUTO_DELETE_AUDIO).",
    )


class TranscriptUpdate(BaseModel):
    transcript: str = Field(..., max_length=100000)


class ConversationOut(BaseModel):
    """
    API representation of a conversation record (Phases 6-7).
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
    transcript_language: Optional[str] = None
    transcript_language_prob: Optional[float] = None
    transcript_model: Optional[str] = None
    transcribed_at: Optional[datetime] = None
    segments: list[TranscriptSegment] = []
    summary: Optional[str] = None

    @classmethod
    def from_orm_conversation(cls, convo, person_name: Optional[str] = None) -> "ConversationOut":
        segments: list[TranscriptSegment] = []
        raw_segments = getattr(convo, "transcript_segments_json", None)
        if raw_segments:
            try:
                parsed = json.loads(raw_segments)
                if isinstance(parsed, list):
                    segments = [TranscriptSegment.model_validate(s) for s in parsed]
            except (ValueError, TypeError):
                segments = []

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
            transcript_language=getattr(convo, "transcript_language", None),
            transcript_language_prob=getattr(convo, "transcript_language_prob", None),
            transcript_model=getattr(convo, "transcript_model", None),
            transcribed_at=getattr(convo, "transcribed_at", None),
            segments=segments,
            summary=convo.summary,
        )

import uuid
from datetime import datetime

from sqlalchemy import Column, String, DateTime, ForeignKey, Text, Integer, Float
from sqlalchemy.orm import relationship as orm_relationship

from database import Base


def new_id():
    return str(uuid.uuid4())


class Conversation(Base):
    """
    A single recorded conversation/event with a person.
    This is the "episodic memory" — raw source of truth.

    Memory rows (facts) are extracted FROM a conversation and keep a
    source_conversation_id pointing back here, so every fact is traceable
    to the moment it was said.

    Audio metadata columns (Phase 6) store only a server-generated UUID
    filename relative to config.AUDIO_DIR so raw audio can be transcribed
    (Phase 7) and safely deleted on request or cascade delete.
    """

    __tablename__ = "conversations"

    conversation_id = Column(String, primary_key=True, default=new_id)
    person_id = Column(String, ForeignKey("people.person_id", ondelete="CASCADE"), nullable=False)

    timestamp = Column(DateTime, default=datetime.utcnow)
    location = Column(String, nullable=True)
    retention_policy = Column(String, nullable=False, default="casual")  # casual | meeting

    audio_filename = Column(String, nullable=True)
    audio_content_type = Column(String, nullable=True)
    audio_size_bytes = Column(Integer, nullable=True)
    audio_duration_seconds = Column(Float, nullable=True)

    transcript = Column(Text, nullable=True)  # raw speech-to-text output
    transcript_language = Column(String, nullable=True)       # e.g. "en"
    transcript_language_prob = Column(Float, nullable=True)   # 0-1 language confidence
    transcript_model = Column(String, nullable=True)          # e.g. "faster-whisper:base"
    transcript_segments_json = Column(Text, nullable=True)    # JSON [{start, end, text}]
    transcribed_at = Column(DateTime, nullable=True)
    summary = Column(Text, nullable=True)     # LLM-generated summary

    person = orm_relationship("Person", back_populates="conversations")
    memories = orm_relationship("Memory", back_populates="source_conversation")

    def __repr__(self):
        return f"<Conversation person={self.person_id[:8]} at={self.timestamp}>"

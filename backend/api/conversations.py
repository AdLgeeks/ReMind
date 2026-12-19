import os
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

import config
from database import get_db
from models.conversation import Conversation
from models.person import Person
from schemas.conversation import ConversationOut
from services.audio_service import (
    AudioTooLargeError,
    EmptyAudioError,
    UnsupportedAudioFormatError,
    delete_audio_file,
    resolve_audio_path,
    save_audio_bytes,
)

router = APIRouter(tags=["conversations"])

_VALID_RETENTION_POLICIES = {"casual", "meeting"}


@router.post(
    "/people/{person_id}/conversations/audio",
    response_model=ConversationOut,
    status_code=201,
)
async def upload_conversation_audio(
    person_id: str,
    file: UploadFile = File(...),
    location: Optional[str] = Form(None),
    duration_seconds: Optional[float] = Form(None),
    retention_policy: str = Form("casual"),
    db: Session = Depends(get_db),
):
    """
    Save a recorded audio clip as a new conversation for a consented person (Phase 6).

    Consent gate: hard 403 block if person.consented is False.
    Size and format are strictly validated, and files are stored under
    config.AUDIO_DIR using server-generated UUID filenames only.
    """
    person = db.query(Person).filter_by(person_id=person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail="Person not found")
    if not person.consented:
        raise HTTPException(
            status_code=403,
            detail="This person has not consented. Cannot record or store audio.",
        )

    normalized_policy = (retention_policy or "casual").strip().lower()
    if normalized_policy not in _VALID_RETENTION_POLICIES:
        raise HTTPException(
            status_code=422,
            detail="retention_policy must be 'casual' or 'meeting'.",
        )

    if duration_seconds is not None and duration_seconds < 0:
        raise HTTPException(
            status_code=422,
            detail="duration_seconds cannot be negative.",
        )

    # Read up to limit + 1 byte so oversized uploads are rejected without buffering unbounded data.
    audio_bytes = await file.read(config.MAX_AUDIO_UPLOAD_BYTES + 1)

    try:
        stored_filename, canonical_mime, size_bytes = save_audio_bytes(
            audio_bytes=audio_bytes,
            original_filename=file.filename,
            content_type=file.content_type,
        )
    except EmptyAudioError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except AudioTooLargeError as e:
        raise HTTPException(status_code=413, detail=str(e))
    except UnsupportedAudioFormatError as e:
        raise HTTPException(status_code=415, detail=str(e))

    convo = Conversation(
        person_id=person_id,
        location=location.strip() if location and location.strip() else None,
        retention_policy=normalized_policy,
        audio_filename=stored_filename,
        audio_content_type=canonical_mime,
        audio_size_bytes=size_bytes,
        audio_duration_seconds=round(duration_seconds, 2) if duration_seconds is not None else None,
    )
    try:
        db.add(convo)
        db.commit()
        db.refresh(convo)
    except Exception:
        db.rollback()
        delete_audio_file(stored_filename)
        raise

    return ConversationOut.from_orm_conversation(convo)


@router.get("/conversations", response_model=list[ConversationOut])
def list_all_conversations(
    person_id: Optional[str] = None,
    retention_policy: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """List conversations across all people (optionally filtered by person or retention policy)."""
    query = db.query(Conversation, Person.name).join(Person, Conversation.person_id == Person.person_id)
    if person_id:
        query = query.filter(Conversation.person_id == person_id)
    if retention_policy:
        policy = retention_policy.strip().lower()
        if policy not in _VALID_RETENTION_POLICIES:
            raise HTTPException(status_code=422, detail="retention_policy must be 'casual' or 'meeting'.")
        query = query.filter(Conversation.retention_policy == policy)
    rows = query.order_by(Conversation.timestamp.desc()).all()
    return [ConversationOut.from_orm_conversation(convo, person_name=name) for convo, name in rows]


@router.get(
    "/people/{person_id}/conversations",
    response_model=list[ConversationOut],
)
def list_person_conversations(person_id: str, db: Session = Depends(get_db)):
    """List conversations recorded for a person, newest first."""
    person = db.query(Person).filter_by(person_id=person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail="Person not found")
    convos = (
        db.query(Conversation)
        .filter_by(person_id=person_id)
        .order_by(Conversation.timestamp.desc())
        .all()
    )
    return [ConversationOut.from_orm_conversation(c) for c in convos]


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(conversation_id: str, db: Session = Depends(get_db)):
    """Fetch metadata for a single conversation."""
    convo = db.query(Conversation).filter_by(conversation_id=conversation_id).first()
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return ConversationOut.from_orm_conversation(convo)


@router.get("/conversations/{conversation_id}/audio")
def stream_conversation_audio(conversation_id: str, db: Session = Depends(get_db)):
    """Stream the stored raw audio file for playback."""
    convo = db.query(Conversation).filter_by(conversation_id=conversation_id).first()
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if not convo.audio_filename:
        raise HTTPException(status_code=404, detail="No raw audio stored for this conversation")

    full_path = resolve_audio_path(convo.audio_filename)
    if not full_path or not os.path.isfile(full_path):
        raise HTTPException(status_code=404, detail="Stored audio file not found on disk")

    return FileResponse(
        path=full_path,
        media_type=convo.audio_content_type or "application/octet-stream",
        filename=f"conversation-{convo.conversation_id[:8]}{os.path.splitext(convo.audio_filename)[1]}",
    )


@router.delete("/conversations/{conversation_id}/audio", status_code=204)
def delete_conversation_audio(conversation_id: str, db: Session = Depends(get_db)):
    """
    Discard only the raw audio file while preserving conversation metadata/transcript
    (Privacy Principle #5: no unnecessary raw audio retention).
    """
    convo = db.query(Conversation).filter_by(conversation_id=conversation_id).first()
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")

    if convo.audio_filename:
        delete_audio_file(convo.audio_filename)
        convo.audio_filename = None
        convo.audio_content_type = None
        convo.audio_size_bytes = None
        convo.audio_duration_seconds = None
        db.commit()
    return None


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, db: Session = Depends(get_db)):
    """
    Delete an individual conversation and its stored raw audio file
    (Privacy Principle #8).
    """
    convo = db.query(Conversation).filter_by(conversation_id=conversation_id).first()
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")

    audio_filename = convo.audio_filename
    db.delete(convo)
    db.commit()
    delete_audio_file(audio_filename)
    return None

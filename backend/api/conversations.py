import json
import os
import tempfile
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

import config
from database import get_db
from models.conversation import Conversation
from models.person import Person
from schemas.conversation import ConversationOut, TranscribeRequest, TranscriptUpdate
from services.audio_service import (
    AudioTooLargeError,
    EmptyAudioError,
    UnsupportedAudioFormatError,
    delete_audio_file,
    resolve_audio_path,
    save_audio_bytes,
    validate_and_resolve_audio_format,
)
from services.speech_service import (
    SpeechModelUnavailableError,
    TranscriptionError,
    transcribe_audio_file,
)

router = APIRouter(tags=["conversations"])

_VALID_RETENTION_POLICIES = {"casual", "meeting"}


def _apply_transcription(convo: Conversation, result) -> None:
    convo.transcript = result.text
    convo.transcript_language = result.language
    convo.transcript_language_prob = result.language_probability
    convo.transcript_model = result.model
    convo.transcript_segments_json = json.dumps(result.segments)
    convo.transcribed_at = datetime.utcnow()
    if convo.audio_duration_seconds is None and result.duration_seconds is not None:
        convo.audio_duration_seconds = result.duration_seconds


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

    return ConversationOut.from_orm_conversation(convo, person_name=person.name)


@router.post(
    "/people/{person_id}/conversations/transcribe-audio",
    response_model=ConversationOut,
    status_code=201,
)
async def upload_and_transcribe_audio(
    person_id: str,
    file: UploadFile = File(...),
    location: Optional[str] = Form(None),
    retention_policy: str = Form("casual"),
    language: Optional[str] = Form(None),
    delete_audio_after: Optional[bool] = Form(None),
    db: Session = Depends(get_db),
):
    """
    One-shot upload + Whisper transcription (Phase 7).

    When delete_audio_after is true, raw audio is transcribed via a temporary
    file and removed immediately — never persisted in AUDIO_DIR (Privacy Principle #5).
    If transcription fails (503/422), no orphaned database row or audio file is kept.
    """
    person = db.query(Person).filter_by(person_id=person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail="Person not found")
    if not person.consented:
        raise HTTPException(
            status_code=403,
            detail="This person has not consented. Cannot record or transcribe audio.",
        )

    normalized_policy = (retention_policy or "casual").strip().lower()
    if normalized_policy not in _VALID_RETENTION_POLICIES:
        raise HTTPException(
            status_code=422,
            detail="retention_policy must be 'casual' or 'meeting'.",
        )

    should_delete = (
        config.WHISPER_AUTO_DELETE_AUDIO if delete_audio_after is None else delete_audio_after
    )

    audio_bytes = await file.read(config.MAX_AUDIO_UPLOAD_BYTES + 1)
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")
    if len(audio_bytes) > config.MAX_AUDIO_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Audio file exceeds maximum size of {config.MAX_AUDIO_UPLOAD_MB} MB.",
        )

    try:
        ext, canonical_mime = validate_and_resolve_audio_format(file.filename, file.content_type)
    except UnsupportedAudioFormatError as e:
        raise HTTPException(status_code=415, detail=str(e))

    stored_filename: Optional[str] = None
    size_bytes: Optional[int] = None
    temp_path: Optional[str] = None

    try:
        if should_delete:
            fd, temp_path = tempfile.mkstemp(suffix=ext)
            try:
                with os.fdopen(fd, "wb") as tmp_file:
                    tmp_file.write(audio_bytes)
            except Exception:
                raise
            result = await run_in_threadpool(transcribe_audio_file, temp_path, language=language)
        else:
            stored_filename, canonical_mime, size_bytes = save_audio_bytes(
                audio_bytes=audio_bytes,
                original_filename=file.filename,
                content_type=file.content_type,
            )
            full_path = resolve_audio_path(stored_filename)
            result = await run_in_threadpool(transcribe_audio_file, full_path, language=language)
    except SpeechModelUnavailableError as e:
        delete_audio_file(stored_filename)
        raise HTTPException(status_code=503, detail=str(e))
    except TranscriptionError as e:
        delete_audio_file(stored_filename)
        raise HTTPException(status_code=422, detail=str(e))
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)

    convo = Conversation(
        person_id=person_id,
        location=location.strip() if location and location.strip() else None,
        retention_policy=normalized_policy,
        audio_filename=stored_filename,
        audio_content_type=canonical_mime if stored_filename else None,
        audio_size_bytes=size_bytes if stored_filename else None,
        audio_duration_seconds=result.duration_seconds,
    )
    _apply_transcription(convo, result)

    try:
        db.add(convo)
        db.commit()
        db.refresh(convo)
    except Exception:
        db.rollback()
        delete_audio_file(stored_filename)
        raise

    return ConversationOut.from_orm_conversation(convo, person_name=person.name)


@router.post("/conversations/{conversation_id}/transcribe", response_model=ConversationOut)
def transcribe_conversation(
    conversation_id: str,
    payload: Optional[TranscribeRequest] = Body(default=None),
    db: Session = Depends(get_db),
):
    """
    Run Whisper speech-to-text on a conversation's stored raw audio (Phase 7).

    Consent gate: hard 403 block if the person's consent has been revoked.
    Raw audio is preserved on error (503/422) and optionally deleted on success
    when delete_audio_after is true (or WHISPER_AUTO_DELETE_AUDIO is enabled).
    """
    convo = db.query(Conversation).filter_by(conversation_id=conversation_id).first()
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")

    person = db.query(Person).filter_by(person_id=convo.person_id).first()
    if not person or not person.consented:
        raise HTTPException(
            status_code=403,
            detail="This person has not consented. Cannot transcribe audio.",
        )

    if not convo.audio_filename:
        raise HTTPException(status_code=404, detail="No raw audio stored for this conversation")

    full_path = resolve_audio_path(convo.audio_filename)
    if not full_path or not os.path.isfile(full_path):
        raise HTTPException(status_code=404, detail="Stored audio file not found on disk")

    language = payload.language if payload else None
    should_delete = (
        config.WHISPER_AUTO_DELETE_AUDIO
        if (payload is None or payload.delete_audio_after is None)
        else payload.delete_audio_after
    )

    try:
        result = transcribe_audio_file(full_path, language=language)
    except SpeechModelUnavailableError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except TranscriptionError as e:
        raise HTTPException(status_code=422, detail=str(e))

    _apply_transcription(convo, result)

    old_audio_filename = convo.audio_filename if should_delete else None
    if should_delete:
        convo.audio_filename = None
        convo.audio_content_type = None
        convo.audio_size_bytes = None

    db.commit()
    db.refresh(convo)

    if old_audio_filename:
        delete_audio_file(old_audio_filename)

    return ConversationOut.from_orm_conversation(convo, person_name=person.name)


@router.patch("/conversations/{conversation_id}/transcript", response_model=ConversationOut)
def update_conversation_transcript(
    conversation_id: str,
    payload: TranscriptUpdate,
    db: Session = Depends(get_db),
):
    """Allow manual correction of a conversation transcript before Phase 8 memory extraction."""
    convo = db.query(Conversation).filter_by(conversation_id=conversation_id).first()
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")

    convo.transcript = payload.transcript.strip()
    db.commit()
    db.refresh(convo)
    person_name = convo.person.name if getattr(convo, "person", None) else None
    return ConversationOut.from_orm_conversation(convo, person_name=person_name)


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
    return [ConversationOut.from_orm_conversation(c, person_name=person.name) for c in convos]


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(conversation_id: str, db: Session = Depends(get_db)):
    """Fetch metadata for a single conversation."""
    convo = db.query(Conversation).filter_by(conversation_id=conversation_id).first()
    if not convo:
        raise HTTPException(status_code=404, detail="Conversation not found")
    person_name = convo.person.name if getattr(convo, "person", None) else None
    return ConversationOut.from_orm_conversation(convo, person_name=person_name)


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

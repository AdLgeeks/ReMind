"""
Audio storage and privacy lifecycle service (Phase 6).

Responsibilities:
- Validate uploaded audio files (non-empty, allowed extension/content-type, size limit).
- Persist audio under config.AUDIO_DIR using server-generated UUID filenames
  (never trust client filenames, preventing path traversal).
- Safely resolve and delete individual audio files.
- Delete all audio files belonging to a person before cascade deletion.

Note: Raw audio is stored only transiently until transcribed in Phase 7 or
explicitly deleted by the user (PROJECT_SPEC Section 17, Privacy Principle #5).
"""
import os
import uuid
from typing import Optional

from sqlalchemy.orm import Session

import config
from models.conversation import Conversation

_EXT_TO_MIME = {
    ".webm": "audio/webm",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".ogg": "audio/ogg",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
}

_MIME_TO_EXT = {
    "audio/webm": ".webm",
    "video/webm": ".webm",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".mp4",
    "audio/x-m4a": ".m4a",
    "audio/m4a": ".m4a",
    "audio/ogg": ".ogg",
    "audio/aac": ".aac",
    "audio/flac": ".flac",
    "audio/x-flac": ".flac",
}


class EmptyAudioError(ValueError):
    pass


class AudioTooLargeError(ValueError):
    pass


class UnsupportedAudioFormatError(ValueError):
    pass


def _normalize_content_type(content_type: Optional[str]) -> str:
    if not content_type:
        return ""
    # Strip codec parameters such as "audio/webm;codecs=opus"
    return content_type.split(";", 1)[0].strip().lower()


def validate_and_resolve_audio_format(
    original_filename: Optional[str],
    content_type: Optional[str],
) -> tuple[str, str]:
    """
    Validate extension/MIME type and return (normalized_ext, canonical_content_type).
    """
    base_name = os.path.basename(original_filename or "")
    _, raw_ext = os.path.splitext(base_name)
    ext = raw_ext.lower()
    mime = _normalize_content_type(content_type)

    if ext in config.ALLOWED_AUDIO_EXTENSIONS:
        canonical_mime = _EXT_TO_MIME.get(ext, mime or "application/octet-stream")
        return ext, canonical_mime

    if mime in config.ALLOWED_AUDIO_CONTENT_TYPES:
        inferred_ext = _MIME_TO_EXT[mime]
        canonical_mime = _EXT_TO_MIME.get(inferred_ext, mime)
        return inferred_ext, canonical_mime

    allowed = ", ".join(sorted(config.ALLOWED_AUDIO_EXTENSIONS))
    raise UnsupportedAudioFormatError(
        f"Unsupported audio format. Allowed extensions: {allowed}"
    )


def resolve_audio_path(stored_filename: str) -> Optional[str]:
    """
    Resolve a stored UUID audio filename strictly inside config.AUDIO_DIR.
    Returns None if invalid or attempting to escape config.AUDIO_DIR.
    """
    if not stored_filename or os.path.basename(stored_filename) != stored_filename:
        return None
    audio_root = os.path.realpath(config.AUDIO_DIR)
    candidate = os.path.realpath(os.path.join(audio_root, stored_filename))
    try:
        if os.path.commonpath([audio_root, candidate]) != audio_root:
            return None
    except ValueError:
        return None
    return candidate


def save_audio_bytes(
    audio_bytes: bytes,
    original_filename: Optional[str],
    content_type: Optional[str],
) -> tuple[str, str, int]:
    """
    Validate and save audio bytes under config.AUDIO_DIR using a UUID filename.
    Returns (stored_filename, canonical_content_type, size_bytes).
    """
    if not audio_bytes:
        raise EmptyAudioError("Uploaded audio file is empty.")

    if len(audio_bytes) > config.MAX_AUDIO_UPLOAD_BYTES:
        raise AudioTooLargeError(
            f"Audio file exceeds maximum size of {config.MAX_AUDIO_UPLOAD_MB} MB."
        )

    ext, canonical_mime = validate_and_resolve_audio_format(original_filename, content_type)

    os.makedirs(config.AUDIO_DIR, exist_ok=True)
    stored_filename = f"{uuid.uuid4().hex}{ext}"
    full_path = resolve_audio_path(stored_filename)
    if full_path is None:
        raise RuntimeError("Failed to construct safe audio storage path.")

    with open(full_path, "wb") as f:
        f.write(audio_bytes)

    return stored_filename, canonical_mime, len(audio_bytes)


def delete_audio_file(stored_filename: Optional[str]) -> bool:
    """
    Remove a stored audio file from disk if it exists.
    Returns True if a file was deleted, False otherwise.
    """
    if not stored_filename:
        return False
    full_path = resolve_audio_path(stored_filename)
    if full_path and os.path.isfile(full_path):
        os.remove(full_path)
        return True
    return False


def collect_person_audio_filenames(db: Session, person_id: str) -> list[str]:
    """
    Collect all stored audio filenames belonging to a person's conversations
    so they can be removed from disk AFTER the database delete commits.
    """
    rows = (
        db.query(Conversation.audio_filename)
        .filter(
            Conversation.person_id == person_id,
            Conversation.audio_filename.isnot(None),
        )
        .all()
    )
    return [filename for (filename,) in rows if filename]


def delete_person_audio_files(db: Session, person_id: str) -> int:
    """
    Delete all recorded audio files belonging to a person's conversations.
    Prefer collect_person_audio_filenames() + db.commit() + delete_audio_file()
    so files are never removed if the DB commit fails.
    """
    deleted = 0
    for filename in collect_person_audio_filenames(db, person_id):
        if delete_audio_file(filename):
            deleted += 1
    return deleted

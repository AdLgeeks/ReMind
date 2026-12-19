"""
Speech-to-Text transcription service using faster-whisper (Phase 7).

Scope:
- Lazily load the configured faster-whisper model once per process.
- Transcribe an audio file on disk and return clean text, detected language,
  duration, and timestamped segments.
- Never fabricate placeholder transcripts: if faster-whisper is missing or
  fails to initialize, raise SpeechModelUnavailableError so callers return 503.
- If an audio file cannot be decoded/transcribed, raise TranscriptionError
  so callers return 422.
"""
from dataclasses import dataclass, field
import os
import threading
from typing import Optional

import numpy as np

import config

try:
    import av
    AV_AVAILABLE = True
except ImportError:
    av = None
    AV_AVAILABLE = False

try:
    from faster_whisper import WhisperModel
    FASTER_WHISPER_AVAILABLE = True
except ImportError:
    WhisperModel = None
    FASTER_WHISPER_AVAILABLE = False

WHISPER_SAMPLE_RATE = 16000

_model = None
_model_lock = threading.Lock()


class SpeechModelUnavailableError(RuntimeError):
    """Raised when faster-whisper is not installed or fails to load."""


class TranscriptionError(RuntimeError):
    """Raised when an audio file cannot be decoded or transcribed."""


@dataclass
class TranscriptionResult:
    text: str
    language: Optional[str] = None
    language_probability: Optional[float] = None
    duration_seconds: Optional[float] = None
    model: str = ""
    segments: list[dict] = field(default_factory=list)


def get_model_label() -> str:
    return f"faster-whisper:{config.WHISPER_MODEL_SIZE}"


def _get_model():
    """
    Lazily load the faster-whisper WhisperModel once per process and reuse it.
    """
    global _model
    if _model is not None:
        return _model

    with _model_lock:
        if _model is not None:
            return _model

        if not FASTER_WHISPER_AVAILABLE or WhisperModel is None:
            raise SpeechModelUnavailableError(
                "faster-whisper is not installed. Run 'pip install faster-whisper' to enable transcription."
            )

        try:
            _model = WhisperModel(
                config.WHISPER_MODEL_SIZE,
                device=config.WHISPER_DEVICE,
                compute_type=config.WHISPER_COMPUTE_TYPE,
            )
        except Exception as exc:
            raise SpeechModelUnavailableError(
                f"Failed to load Whisper model '{config.WHISPER_MODEL_SIZE}': {exc}"
            ) from exc

    return _model


def _decode_audio_16k_mono(audio_path: str) -> np.ndarray:
    """
    Decode audio to a 16 kHz mono float32 waveform using PyAV without
    relying on faster_whisper's decode_audio (which passes metadata_errors='ignore',
    removed in PyAV 19+).
    """
    resampler = av.AudioResampler(
        format="fltp",
        layout="mono",
        rate=WHISPER_SAMPLE_RATE,
    )
    chunks: list[np.ndarray] = []
    with av.open(audio_path, mode="r") as container:
        audio_streams = [s for s in container.streams if s.type == "audio"]
        if not audio_streams:
            raise TranscriptionError("No audio stream found in file.")
        for frame in container.decode(audio_streams[0]):
            resampled = resampler.resample(frame)
            if not resampled:
                continue
            for rframe in resampled:
                chunks.append(rframe.to_ndarray()[0].astype(np.float32, copy=False))
        # Flush any buffered samples in the resampler.
        for rframe in resampler.resample(None):
            chunks.append(rframe.to_ndarray()[0].astype(np.float32, copy=False))

    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32, copy=False)


def transcribe_audio_file(
    audio_path: str,
    language: Optional[str] = None,
) -> TranscriptionResult:
    """
    Transcribe a local audio file using faster-whisper.

    Args:
        audio_path: Absolute path to the audio file on disk.
        language: Optional ISO-639-1 language code (e.g. "en"). Auto-detected if None.
    """
    if not audio_path or not os.path.isfile(audio_path):
        raise TranscriptionError("Audio file not found for transcription.")

    model = _get_model()
    normalized_lang = language.strip().lower() if language and language.strip() else None

    try:
        audio_input = _decode_audio_16k_mono(audio_path) if AV_AVAILABLE else audio_path
        raw_segments, info = model.transcribe(
            audio_input,
            language=normalized_lang,
            vad_filter=True,
        )
        segments: list[dict] = []
        text_parts: list[str] = []
        for seg in raw_segments:
            seg_text = (seg.text or "").strip()
            if not seg_text:
                continue
            text_parts.append(seg_text)
            segments.append(
                {
                    "start": round(float(seg.start), 2),
                    "end": round(float(seg.end), 2),
                    "text": seg_text,
                }
            )
    except SpeechModelUnavailableError:
        raise
    except Exception as exc:
        raise TranscriptionError(f"Failed to transcribe audio: {exc}") from exc

    lang = getattr(info, "language", None)
    lang_prob = getattr(info, "language_probability", None)
    duration = getattr(info, "duration", None)

    return TranscriptionResult(
        text=" ".join(text_parts).strip(),
        language=str(lang) if lang else None,
        language_probability=round(float(lang_prob), 4) if lang_prob is not None else None,
        duration_seconds=round(float(duration), 2) if duration is not None else None,
        model=get_model_label(),
        segments=segments,
    )

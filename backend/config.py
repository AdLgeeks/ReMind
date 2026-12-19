import os

# Base directory of the backend
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# SQLite database file lives in backend/data/
DATA_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

# Temporary recorded audio directory (Phase 6). Deleted on conversation/person removal
# or after transcription cleanup (Phase 7).
AUDIO_DIR = os.path.join(DATA_DIR, "audio")
os.makedirs(AUDIO_DIR, exist_ok=True)

DATABASE_URL = f"sqlite:///{os.path.join(DATA_DIR, 'memory_os.db')}"

# Audio upload constraints (Phase 6)
MAX_AUDIO_UPLOAD_MB = int(os.getenv("MAX_AUDIO_UPLOAD_MB", "25"))
MAX_AUDIO_UPLOAD_BYTES = MAX_AUDIO_UPLOAD_MB * 1024 * 1024
ALLOWED_AUDIO_EXTENSIONS = {".webm", ".wav", ".mp3", ".m4a", ".ogg", ".mp4", ".aac", ".flac"}
ALLOWED_AUDIO_CONTENT_TYPES = {
    "audio/webm",
    "video/webm",  # some browsers emit video/webm for MediaRecorder audio blobs
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/mpeg",
    "audio/mp3",
    "audio/mp4",
    "audio/x-m4a",
    "audio/m4a",
    "audio/ogg",
    "audio/aac",
    "audio/flac",
    "audio/x-flac",
}

# Single source of truth for cosine similarity threshold (InsightFace buffalo_sc, 512-dim ArcFace embeddings).
# Override via environment variable SIMILARITY_THRESHOLD if calibrating on a custom dataset.
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.50"))

# Allowed CORS origins (comma-separated via CORS_ORIGINS env var).
# Defaults strictly to the local server origins used by run.py (port 8080).
_default_origins = "http://localhost:8080,http://127.0.0.1:8080"
CORS_ALLOW_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", _default_origins).split(",")
    if origin.strip()
]

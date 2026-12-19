import os
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from config import CORS_ALLOW_ORIGINS, WHISPER_MODEL_SIZE
from database import init_db
from api.people import router as people_router
from api.faces import router as faces_router
from api.recognition import router as recognition_router
from api.conversations import router as conversations_router

app = FastAPI(title="Personal Memory OS - Phase 7 (Whisper Transcription)")

# Restrict CORS to explicitly configured origins (avoid wildcard with credentials).
allow_credentials = "*" not in CORS_ALLOW_ORIGINS
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOW_ORIGINS,
    allow_credentials=allow_credentials,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.middleware("http")
async def disable_frontend_cache(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.endswith((".html", ".js", ".css")):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


@app.on_event("startup")
def on_startup():
    init_db()

@app.get("/health")
def health():
    return {
        "status": "ok",
        "phase": 7,
        "stt_backend": "faster-whisper",
        "stt_model": WHISPER_MODEL_SIZE,
    }


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


app.include_router(people_router)
app.include_router(faces_router)
app.include_router(recognition_router)
app.include_router(conversations_router)

# Mount frontend directory if it exists
frontend_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")
if os.path.exists(frontend_path):
    app.mount("/", StaticFiles(directory=frontend_path, html=True), name="frontend")

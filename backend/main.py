from fastapi import FastAPI

from database import init_db
from api.people import router as people_router
from api.faces import router as faces_router
from api.recognition import router as recognition_router

app = FastAPI(title="Personal Memory OS - Phase 4 (Face recognition)")


@app.on_event("startup")
def on_startup():
    init_db()


@app.get("/health")
def health():
    return {"status": "ok", "phase": 4}


app.include_router(people_router)
app.include_router(faces_router)
app.include_router(recognition_router)

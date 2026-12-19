# ReMind: Second Brain in AR (Personal Memory OS)

ReMind is an AI-powered **Personal Memory Operating System** designed to augment human memory. The system maintains a persistent, evolving cognitive layer that connects people, conversations, facts, interests, events, relationships, and reminders over months and years.

> [!NOTE]
> While the eventual interface will be lightweight AR glasses, the first prototype is designed and tested entirely using a **smartphone** (providing the camera, microphone, screen, and speaker).

---

## 🚀 Project Vision & Core Flow

The system identifies a person (under appropriate consent and privacy gates) and provides a small contextual reminder: name, where you met, shared interests, recent conversations, life events, and suggested follow-up questions.

```text
REGISTER PERSON -> TALK TO PERSON -> CREATE MEMORY -> CLOSE APP -> RETURN DAYS LATER -> RECOGNIZE PERSON -> RETRIEVE CONTEXT
```

---

## 🛠️ Tech Stack

*   **Backend:** Python 3.11+, FastAPI (REST API), Uvicorn (ASGI web server)
*   **Database:** SQLite (SQLAlchemy ORM)
*   **Face Recognition:** InsightFace (`buffalo_sc` model on CPU), OpenCV, NumPy
*   **Frontend:** Vanilla HTML5, CSS3, and JavaScript (integrated webcam/file inputs, live viewfinder tab, and profile directory)
*   **Testing:** FastAPI TestClient, unittest-style script flows

---

## 📂 Project Structure

```text
ReMind/
├── backend/
│   ├── run.py                 # Server startup script (runs on port 8080)
│   ├── main.py                # FastAPI entry point & static files mounting
│   ├── database.py            # SQLite connection, SessionLocal, and DB init/reset
│   ├── config.py              # Configuration & directories setup
│   ├── models/                # SQLAlchemy database models
│   │   ├── person.py          # Stable profile details & consent gate
│   │   ├── face.py            # 512-dim face embeddings representation
│   │   ├── conversation.py    # Episodic conversation transcripts & summaries
│   │   ├── memory.py          # Evolving structured facts (interests, goals, etc.)
│   │   ├── event.py           # Personal life timeline events
│   │   ├── relationship.py    # State tracking of user-person connection
│   │   └── reminder.py        # AI-generated follow-up suggestions
│   ├── services/              # Business logic layers
│   │   ├── face_service.py    # InsightFace embedding extractor
│   │   ├── recognition_service.py # Cosine similarity matcher (Threshold: 0.50 via config.py)
│   │   ├── audio_service.py   # Validated audio storage & cleanup lifecycle (Phase 6)
│   │   └── speech_service.py  # Local faster-whisper STT transcription (Phase 7)
│   ├── api/                   # REST API Routers
│   │   ├── people.py          # Profiles CRUD endpoints
│   │   ├── faces.py           # Face enrollment endpoints
│   │   ├── recognition.py     # Live query matcher endpoint
│   │   └── conversations.py   # Audio upload, playback & deletion endpoints (Phase 6)
│   ├── schemas/               # Pydantic validation schemas
│   └── data/                  # Local SQLite database destination
└── frontend/                  # Web Dashboard UI (Phase 5 Live Viewfinder)
    ├── index.html
    ├── style.css
    └── app.js
```

---

## ⚙️ Getting Started

### Prerequisites

Ensure you have Python 3.11+ installed. It is highly recommended to run this inside a virtual environment.

### Setup Instructions

1.  **Clone & Navigate:**
    ```bash
    cd "c:/Users/Rysmohammed/Main project/ReMind"
    ```

2.  **Initialize Virtual Environment & Install Dependencies:**
    ```bash
    # Activate virtual environment
    .venv\Scripts\activate

    # Install required packages
    pip install -r backend/requirements.txt
    ```

3.  **Clean Database Setup (Optional):**
    If you have an outdated `memory_os.db` database, remove it to allow the schema to update automatically on startup:
    ```powershell
    Remove-Item backend/data/memory_os.db -ErrorAction Ignore
    ```

---

## 🏃 Running the Project

### Running the Backend & Frontend Web App
To start the FastAPI web server, run:
```bash
cd backend
..\.venv\Scripts\python run.py
```
The server will start on **`http://localhost:8080`**. Open this address in your web browser to test the interactive camera viewfinder, enroll face samples, register profiles, and run face identification.

---

## 🧪 Testing

The codebase includes separate test suites matching the milestones on the development roadmap. Make sure your virtual environment is active before running them:

```bash
# Test Phase 1: Verify data models and database migrations
.venv\Scripts\python backend/test_phase1.py

# Test Phase 2: Verify HTTP CRUD API endpoints for people
.venv\Scripts\python backend/test_phase2.py

# Test Phase 3: Verify face detection & embedding generation on real files
.venv\Scripts\python backend/test_phase3.py

# Test Phase 4: Verify end-to-end face recognition flow
.venv\Scripts\python backend/test_phase4.py

# Test Phases 6-7 & Security: Audio recording, Whisper STT, consent gate, CORS, cascade delete (isolated DB)
cd backend
..\.venv\Scripts\python -m unittest test_phase7_whisper.py test_phase6_audio.py test_security_and_core.py -v
```

---

## 🛡️ Privacy Principles (Consent-First Architecture)

1.  **Consent Gate:** Face enrollment and recording are strictly disabled (`403 Forbidden`) until the person's profile is explicitly marked `consented=True`.
2.  **No Raw Storage:** The system does not save raw camera images or raw audio unless explicitly configured. Face snapshots are immediately compiled into 512-dim embedding vectors, and the original files are discarded.
3.  **Cascade Deletion:** Deleting/forgetting a person triggers a hard cascade delete removing all linked records (faces, conversations, memories, timeline events, and reminders) permanently from the disk.

---

## 🗺️ Roadmap & Current Status

*   [x] **PHASE 1**: Database and data models
*   [x] **PHASE 2**: Person registration API
*   [x] **PHASE 3**: Face embedding generation
*   [x] **PHASE 4**: Face recognition
*   [x] **PHASE 5**: Mobile camera UI (Web Preview Dashboard)
*   [x] **PHASE 6**: Audio recording (Client & Backend)
*   [x] **PHASE 7**: Whisper transcription (Speech-to-Text)
*   [ ] **PHASE 8**: LLM memory extraction (Structured facts parsing)
*   [ ] **PHASE 9**: Persistent memory database (Consolidation engine)
*   [ ] **PHASE 10**: Semantic memory search
*   [ ] **PHASE 11**: Person recognition + memory retrieval
*   [ ] **PHASE 12**: Relationship timeline
*   [ ] **PHASE 13**: AI-generated contextual reminders
*   [ ] **PHASE 14**: Privacy and consent system
*   [ ] **PHASE 15**: Performance optimization
*   [ ] **PHASE 16**: Multi-person conversations
*   [ ] **PHASE 17**: AR glasses interface

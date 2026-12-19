# Master Project Specification: Second Brain in AR (Personal Memory OS)

## 1. PROJECT VISION
The long-term vision is to build a personal memory augmentation system.
The system should help a person remember people, conversations, relationships, interests, life events, and important context.
The eventual interface will be lightweight AR glasses.

### Example:
The user looks at someone.
With appropriate consent and privacy controls, the system identifies the person and provides a small contextual reminder:
- Name
- Where met
- Relationship
- Shared interests
- Previous conversations
- Important things mentioned
- Relevant life events
- Suggested follow-up questions

**Goal**: The goal is NOT to replace human memory. The goal is to **augment human memory**.

---

## 2. IMPORTANT DEVELOPMENT DECISION
**DO NOT START WITH AR GLASSES.**
The first prototype will be tested entirely using a smartphone providing:
- Camera
- Microphone
- Screen
- Speaker

AR glasses are a future interface. The core innovation is the **PERSONAL MEMORY ENGINE**, not the glasses. The architecture allows the phone interface to later be replaced or supplemented by AR glasses.

---

## 3. MVP SCOPE
Focus on **ONE PERSON AT A TIME**.
Do NOT initially attempt:
- Large meetings
- Multiple simultaneous speakers
- Perfect speaker diarization
- Face + voice association for many people
- Real-time AR glasses
- Always-on recording

### First MVP Core Flow:
1. Register a person.
2. Capture several face images.
3. Generate face embeddings.
4. Store the person's profile.
5. Point the phone camera at the person.
6. Recognize the person.
7. Retrieve existing memory.
8. Start a conversation.
9. Record audio.
10. Convert speech to text.
11. Extract structured memories.
12. Store memories persistently.
13. End conversation.
14. Later, see the same person again.
15. Recognize them.
16. Retrieve relevant memories.
17. Display short contextual reminder.

```text
REGISTER JOHN -> TALK TO JOHN -> CREATE MEMORY -> CLOSE APP -> RETURN DAYS LATER -> SEE JOHN -> RECOGNIZE JOHN -> RETRIEVE MEMORY -> REMEMBER JOHN
```

---

## 4. CORE PRODUCT CONCEPT
Think of this as an **"AI-powered Personal Memory Operating System"**.
The system maintains a persistent, evolving memory containing:

- **A. Stable Profile**: Name, Relationship, Where met, Basic profile
- **B. Dynamic Profile**: Current company, Current city, Current projects, Current interests, Current goals
- **C. Interests**: Interests, Frequency of mention, Last mentioned, Confidence, Increasing/decreasing trend
- **D. Life Events**: New job, Moving, Marriage, Birthday, Graduation, Major projects
- **E. Conversation History**: Date, Transcript, Summary, Topics, Related memories
- **F. Relationship Timeline**: First meeting, Important interactions, Shared projects, Reconnecting
- **G. Tasks / Commitments**: "I'll send it tomorrow", "Need to call John", Follow-up actions
- **H. AI-generated Reminders**: Proactive suggestions (e.g., "Ask John how his startup launch went.")

---

## 5. MEMORY PHILOSOPHY
Memory layers (resembling human memory):
1. **Working Memory**: Current conversation.
2. **Short-Term Memory**: Recent conversations and temporary facts.
3. **Long-Term Memory**: Important stable facts, interests, relationships, and life events.
4. **Archived Memory**: Raw transcripts / low-value facts.

**Memory Consolidation**:
- Extract important facts
- Merge duplicate information
- Update existing information
- Resolve contradictions
- Increase confidence when facts are confirmed repeatedly
- Reduce confidence when stale
- Archive low-value information
- Preserve historical events

---

## 6. MEMORY CLASSIFICATION & SCHEMA
Classify information into memory types:
`PROFILE`, `INTEREST`, `LIFE_EVENT`, `PROJECT`, `RELATIONSHIP`, `TASK`, `DECISION`, `COMMITMENT`, `PREFERENCE`, `GENERAL`.

Attributes per memory:
- `person_id`
- `type`
- `fact`
- `importance` (0-1)
- `confidence` (0-1)
- `created_at`
- `last_confirmed`
- `valid_from` / `valid_until` / `superseded_by_id`
- `source`

---

## 7. CONTEXT-BASED RETENTION
Meeting types affect retention policy:
- **Casual Chat**: Summarize, extract facts, archive raw transcript.
- **Legal / Business Meeting**: Preserve detailed meeting record, extract decisions, commitments, tasks, timeline.

---

## 8. FACE RECOGNITION
- Do NOT use image hashing (SHA256).
- Use **Face Embeddings** (InsightFace / ArcFace / MediaPipe / OpenCV).
- Pipeline: Camera -> Face Detection -> Alignment/Crop -> Encoder -> 512-dim Embedding -> Vector Similarity Search -> Person ID.
- Use similarity threshold (configured via `SIMILARITY_THRESHOLD` in `backend/config.py`, default `0.50`). If confidence is below threshold -> **UNKNOWN PERSON**.
- Consent requirement: Recognition performed only on consented individuals.

---

## 9. VOICE / SPEECH
- Speech-to-Text: Pretrained ASR model (`Whisper` / `faster-whisper`, `Deepgram`, etc.).
- Microphone -> Audio Recording -> STT -> Transcript -> LLM Memory Extraction.
- TTS is future extension, not priority for initial MVP.

---

## 10. MULTI-PERSON CONVERSATIONS (FUTURE)
- Future problem: Speaker Diarization + Face Tracking + Voice Identification + Audio-Visual Association.
- Out of initial MVP scope.

---

## 11. MEMORY EXTRACTION
- LLM analyzes STT transcript post-conversation.
- Extracts structured facts (`PROJECT`, `INTEREST`, `LIFE_EVENT`, etc.) instead of saving raw text blobs as profile.

---

## 12. MEMORY UPDATES & TEMPORAL STACK
- Maintains state transitions with temporal validity (e.g., Bangalore -> Hyderabad).
- Preserves historical records (`valid_until`, `superseded_by_id`) while updating current state.

---

## 13. SEMANTIC MEMORY SEARCH
- Uses vector search + semantic similarity rather than pure keyword matching.
- User Question -> Query Embedding -> Vector Search -> Relevant Memories/Conversations -> Context Builder -> LLM -> Answer.
- SQLite initially for local MVP, pgvector/Qdrant later.

---

## 14. KNOWLEDGE GRAPH (FUTURE)
- Represent relationships between People, Projects, Companies, Places, Events, Interests using Knowledge Graphs (e.g. Neo4j).
- SQLite + Vector search initially for MVP.

---

## 15. RECOMMENDED TECH STACK
- **Frontend**: Flutter (Mobile UI)
- **Backend**: Python (FastAPI)
- **Database**: SQLite (SQLAlchemy) initially, PostgreSQL + pgvector later
- **Vector Search**: SQLite / FAISS
- **Face Recognition**: InsightFace / ArcFace / OpenCV
- **Speech-to-Text**: Whisper / faster-whisper
- **LLM**: Reliable modern LLM API
- **Knowledge Graph**: Neo4j (Future)

---

## 16. PROJECT STRUCTURE
```text
backend/
    main.py
    database.py
    config.py
    models/
        person.py
        face.py
        conversation.py
        memory.py
        event.py
        relationship.py
        reminder.py
    schemas/
        person.py
        face.py
        recognition.py
    services/
        face_service.py
        recognition_service.py
        speech_service.py
        memory_service.py
        retrieval_service.py
        reminder_service.py
    api/
        people.py
        faces.py
        recognition.py
        conversations.py
        memories.py
        search.py
    data/

frontend/
    Flutter mobile application
```

---

## 17. PRIVACY PRINCIPLES
1. Explicit consent required for people included in prototype.
2. Recognition only for consented people.
3. Unknown people remain unknown.
4. No unnecessary raw image storage.
5. No unnecessary raw audio retention.
6. Encrypt sensitive data.
7. Allow "Forget this person" (full cascade deletion).
8. Allow deleting individual conversations.
9. Allow deleting all personal data.
10. Recognition toggle off.
11. Recording toggle off.
12. Visual recording indicator.

---

## 18. DEVELOPMENT ROADMAP
- [x] **PHASE 1**: Database and data models
- [x] **PHASE 2**: Person registration API
- [x] **PHASE 3**: Face embedding generation
- [x] **PHASE 4**: Face recognition
- [x] **PHASE 5**: Mobile camera UI (Web Preview Dashboard)
- [x] **PHASE 6**: Audio recording (Client & Backend)
- [x] **PHASE 7**: Whisper transcription (faster-whisper)
- [ ] **PHASE 8**: LLM memory extraction
- [ ] **PHASE 9**: Persistent memory database
- [ ] **PHASE 10**: Semantic memory search
- [ ] **PHASE 11**: Person recognition + memory retrieval
- [ ] **PHASE 12**: Relationship timeline
- [ ] **PHASE 13**: AI-generated contextual reminders
- [ ] **PHASE 14**: Privacy and consent system
- [ ] **PHASE 15**: Performance optimization
- [ ] **PHASE 16**: Multi-person conversations
- [ ] **PHASE 17**: AR glasses interface

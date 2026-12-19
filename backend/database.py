from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker, declarative_base

from config import DATABASE_URL

# check_same_thread=False is needed because FastAPI can use the
# session from a different thread than the one that created it.
engine = create_engine(
    DATABASE_URL, connect_args={"check_same_thread": False}
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    """Enforce foreign-key constraints and DB-level cascades on SQLite."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """FastAPI dependency: yields a DB session and closes it after use."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def migrate_conversations_table(target_engine=None):
    """
    Idempotently add Phase 6 audio metadata columns to an existing SQLite
    conversations table without destroying existing data.
    """
    eng = target_engine or engine
    columns_to_add = [
        ("retention_policy", "TEXT NOT NULL DEFAULT 'casual'"),
        ("audio_filename", "TEXT"),
        ("audio_content_type", "TEXT"),
        ("audio_size_bytes", "INTEGER"),
        ("audio_duration_seconds", "REAL"),
        ("transcript_language", "TEXT"),
        ("transcript_language_prob", "REAL"),
        ("transcript_model", "TEXT"),
        ("transcript_segments_json", "TEXT"),
        ("transcribed_at", "DATETIME"),
    ]
    with eng.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(conversations)")).fetchall()
        if not rows:
            return
        existing = {row[1] for row in rows}
        for col_name, col_ddl in columns_to_add:
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE conversations ADD COLUMN {col_name} {col_ddl}"))


def init_db():
    """Create all tables that don't exist yet and apply lightweight migrations."""
    # Import models here so they register on Base.metadata before create_all.
    from models import person, face, conversation, memory, event, relationship, reminder  # noqa: F401

    Base.metadata.create_all(bind=engine)
    migrate_conversations_table(engine)


def reset_db():
    """Drop and recreate all database tables for clean test isolation."""
    from models import person, face, conversation, memory, event, relationship, reminder  # noqa: F401

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

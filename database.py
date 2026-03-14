"""
Celvios Token Intelligence Scanner — Database Setup
SQLite + SQLAlchemy engine, session factory, and init.
"""
import os
import logging
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, scoped_session
from config import config

logger = logging.getLogger(__name__)

# Resolve to absolute path so SQLite file lives beside app.py
_db_path = os.path.abspath(config.DATABASE_PATH)
_uri = f"sqlite:///{_db_path}"

engine = create_engine(
    _uri,
    echo=False,
    connect_args={"check_same_thread": False},  # allow multi-thread Flask
)

# Enable WAL mode + foreign keys for SQLite
@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_conn, _connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = scoped_session(sessionmaker(bind=engine))


def get_session():
    """Return a new scoped session."""
    return SessionLocal()


def init_db():
    """Create all tables defined in models.py (import triggers Base registration)."""
    from models import Base  # noqa: F401 — import so models are registered
    Base.metadata.create_all(bind=engine)
    logger.info("Database initialised at %s", _db_path)


def close_db():
    """Tear down scoped session."""
    SessionLocal.remove()

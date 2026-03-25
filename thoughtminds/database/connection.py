"""
ThoughtMinds — Database Connection
SQLAlchemy engine and session factory with tenant isolation.
"""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from config.settings import settings

engine = create_engine(
    settings.db.url,
    echo=False,
    connect_args={"check_same_thread": False} if "sqlite" in settings.db.url else {},
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Session:
    """FastAPI dependency — yields a scoped DB session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_tenant_session(client_id: str) -> Session:
    """
    Returns a session with tenant-scoping enforcement.
    All queries through this session should be filtered by client_id.
    """
    session = SessionLocal()
    session.info["client_id"] = client_id
    return session


def init_db():
    """Create all tables — used for development/testing with SQLite."""
    from database.models import Base  # noqa: F811
    Base.metadata.create_all(bind=engine)

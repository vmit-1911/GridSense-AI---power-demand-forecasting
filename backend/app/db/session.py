from typing import Any, Dict, Generator, Optional
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

_engine = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None and settings.resolved_database_url:
        _engine = create_engine(
            settings.resolved_database_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
        )
    return _engine


def get_session_local():
    global _SessionLocal
    engine = get_engine()
    if _SessionLocal is None and engine is not None:
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return _SessionLocal


def get_db() -> Generator[Optional[Session], None, None]:
    """Yield a database session if PostgreSQL is configured, else None."""
    session_factory = get_session_local()
    if session_factory is None:
        yield None
        return
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def check_db_status() -> Dict[str, Any]:
    """Return PostgreSQL connection status without raising on unconfigured/offline DB."""
    url = settings.resolved_database_url
    if not url:
        return {
            "configured": False,
            "connected": False,
            "status": "unconfigured",
            "detail": "PostgreSQL credentials not set in environment variables.",
        }
    engine = get_engine()
    if engine is None:
        return {
            "configured": False,
            "connected": False,
            "status": "unconfigured",
            "detail": "Database engine could not be initialized.",
        }
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {
            "configured": True,
            "connected": True,
            "status": "connected",
            "detail": "PostgreSQL connection healthy.",
        }
    except Exception as exc:
        return {
            "configured": True,
            "connected": False,
            "status": "disconnected",
            "detail": str(exc),
        }

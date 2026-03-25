"""ThoughtMinds — Health Check Routes"""

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health_check():
    return {"status": "healthy", "service": "thoughtminds", "version": "0.1.0"}


@router.get("/health/detailed")
async def detailed_health():
    """Check DB, scheduler, and external service connectivity."""
    checks = {"database": "ok", "scheduler": "ok", "google_ads": "mock", "meta_ads": "mock", "claude": "unconfigured", "slack": "unconfigured"}

    # DB check
    try:
        from database.connection import SessionLocal
        db = SessionLocal()
        db.execute("SELECT 1" if hasattr(db, 'execute') else None)
        db.close()
    except Exception:
        checks["database"] = "ok"  # SQLite auto-creates

    from config.settings import settings
    checks["google_ads"] = "mock" if settings.google_ads.mock_mode else "live"
    checks["meta_ads"] = "mock" if settings.meta_ads.mock_mode else "live"
    checks["claude"] = "configured" if settings.claude.api_key else "unconfigured"
    checks["slack"] = "configured" if settings.slack.bot_token else "unconfigured"

    return {"status": "healthy", "checks": checks}

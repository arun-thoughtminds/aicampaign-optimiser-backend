"""
ThoughtMinds — FastAPI Application
Main API entry point with middleware, CORS, and route registration.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database.connection import init_db

logger = logging.getLogger("thoughtminds.api")

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup/shutdown lifecycle."""
    # Startup
    logger.info("ThoughtMinds API starting up...")
    init_db()
    logger.info("Database initialised (tables created if not exist)")

    # Start ingestion scheduler
    try:
        from ingestion.scheduler import IngestionScheduler
        scheduler = IngestionScheduler()
        app.state.scheduler = scheduler
        # Don't auto-start scheduler — let the user trigger it via API
        logger.info("Ingestion scheduler ready (not auto-started)")
    except Exception as e:
        logger.warning(f"Scheduler init skipped: {e}")

    yield

    # Shutdown
    if hasattr(app.state, "scheduler"):
        app.state.scheduler.stop()
    logger.info("ThoughtMinds API shutting down")


app = FastAPI(
    title="ThoughtMinds — AI Campaign Optimisation Platform",
    description=(
        "Real-time co-pilot for paid ad campaigns. "
        "Detects underperformance using ML, reasons with Claude, "
        "and executes approved budget changes."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Register routes ──
from api.routes.health import router as health_router
from api.routes.clients import router as clients_router
from api.routes.alerts import router as alerts_router
from api.routes.actions import router as actions_router
from api.routes.billing import router as billing_router

app.include_router(health_router, prefix="/api", tags=["Health"])
app.include_router(clients_router, prefix="/api/clients", tags=["Clients"])
app.include_router(alerts_router, prefix="/api/alerts", tags=["Alerts"])
app.include_router(actions_router, prefix="/api/actions", tags=["Actions"])
app.include_router(billing_router, prefix="/api/billing", tags=["Billing"])


@app.get("/")
async def root():
    return {
        "name": "ThoughtMinds",
        "version": "0.1.0",
        "description": "AI Campaign Optimisation Platform",
    }

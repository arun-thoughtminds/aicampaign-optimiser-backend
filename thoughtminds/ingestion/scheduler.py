"""
ThoughtMinds — APScheduler-based Ingestion Scheduler
Replaces Airflow DAGs for local development.
Polls Google Ads and Meta Ads connectors on configurable intervals.
"""

import logging
from datetime import datetime
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import Session

from config.settings import settings
from database.connection import SessionLocal
from database.models import Client, CampaignMetric
from ingestion.connectors.google_ads import GoogleAdsConnector
from ingestion.connectors.meta_ads import MetaAdsConnector

logger = logging.getLogger("thoughtminds.scheduler")


class IngestionScheduler:
    """
    APScheduler-based poller that replaces Airflow for local/dev environments.
    Reads active clients from DB and runs ingestion jobs on schedule.
    """

    def __init__(self):
        self.scheduler = BackgroundScheduler()
        self._is_running = False

    def start(self):
        """Start the scheduler with configured intervals."""
        interval_mins = settings.scheduler.poll_interval_ad_platforms_minutes

        self.scheduler.add_job(
            func=self._poll_all_clients,
            trigger=IntervalTrigger(minutes=interval_mins),
            id="poll_ad_platforms",
            name=f"Poll ad platforms every {interval_mins} min",
            replace_existing=True,
        )

        self.scheduler.start()
        self._is_running = True
        logger.info(f"Ingestion scheduler started — polling every {interval_mins} minutes")

    def stop(self):
        if self._is_running:
            self.scheduler.shutdown(wait=False)
            self._is_running = False
            logger.info("Ingestion scheduler stopped")

    def run_once(self, client_id: Optional[str] = None):
        """Trigger a single poll cycle (useful for testing / manual runs)."""
        if client_id:
            self._poll_single_client(client_id)
        else:
            self._poll_all_clients()

    def _poll_all_clients(self):
        """Iterate over all active clients and poll their ad platforms."""
        db = SessionLocal()
        try:
            clients = db.query(Client).filter(Client.is_active == True).all()
            logger.info(f"Polling {len(clients)} active client(s)")
            for client in clients:
                try:
                    self._poll_single_client(client.id, db)
                except Exception as e:
                    logger.error(f"Failed polling client {client.id}: {e}")
        finally:
            db.close()

    def _poll_single_client(self, client_id: str, db: Optional[Session] = None):
        """Poll Google Ads + Meta Ads for a single client and store metrics."""
        own_session = db is None
        if own_session:
            db = SessionLocal()

        try:
            # Google Ads
            google = GoogleAdsConnector(client_id=client_id)
            if google.authenticate():
                metrics = google.fetch_metrics()
                self._store_metrics(db, metrics)
                logger.info(f"[{client_id}] Google Ads: {len(metrics)} metrics stored")

            # Meta Ads
            meta = MetaAdsConnector(client_id=client_id)
            if meta.authenticate():
                metrics = meta.fetch_metrics()
                self._store_metrics(db, metrics)
                logger.info(f"[{client_id}] Meta Ads: {len(metrics)} metrics stored")

            db.commit()
        except Exception as e:
            db.rollback()
            logger.error(f"[{client_id}] Poll failed: {e}")
            raise
        finally:
            if own_session:
                db.close()

    def _store_metrics(self, db: Session, metrics: list[dict]):
        """Insert fetched metrics into campaign_metrics table."""
        for m in metrics:
            record = CampaignMetric(
                client_id=m["client_id"],
                snapshot_at=datetime.fromisoformat(m["snapshot_at"]) if isinstance(m["snapshot_at"], str) else m["snapshot_at"],
                platform=m["platform"],
                campaign_id=m["campaign_id"],
                campaign_name=m.get("campaign_name"),
                geo=m.get("geo"),
                spend_usd=m.get("spend_usd", 0),
                impressions=m.get("impressions", 0),
                clicks=m.get("clicks", 0),
                conversions=m.get("conversions", 0),
                cpl_usd=m.get("cpl_usd"),
                cpc_usd=m.get("cpc_usd"),
                ctr_pct=m.get("ctr_pct"),
                roas=m.get("roas"),
                frequency=m.get("frequency"),
                budget_remaining_usd=m.get("budget_remaining_usd"),
                daily_budget_usd=m.get("daily_budget_usd"),
            )
            db.add(record)

    def backfill_client(self, client_id: str, days: int = 90):
        """Run historical backfill for a client (onboarding)."""
        db = SessionLocal()
        try:
            logger.info(f"[{client_id}] Starting {days}-day backfill...")

            google = GoogleAdsConnector(client_id=client_id)
            if google.authenticate():
                data = google.backfill(days=days)
                self._store_metrics(db, data)
                logger.info(f"[{client_id}] Google Ads backfill: {len(data)} records")

            meta = MetaAdsConnector(client_id=client_id)
            if meta.authenticate():
                data = meta.backfill(days=days)
                self._store_metrics(db, data)
                logger.info(f"[{client_id}] Meta Ads backfill: {len(data)} records")

            db.commit()
            logger.info(f"[{client_id}] Backfill complete")
        except Exception as e:
            db.rollback()
            logger.error(f"[{client_id}] Backfill failed: {e}")
            raise
        finally:
            db.close()

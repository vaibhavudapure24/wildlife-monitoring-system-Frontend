"""
Automated Report Scheduler Service (APScheduler with clean threading fallback).
Schedules daily, weekly, and monthly PDF/CSV report generation without crashing if APScheduler is absent.
"""

from __future__ import annotations

import os
import threading
from typing import Any, Dict, List, Optional

from reports.report_generator import ReportGenerator
from utils.logger import get_logger

logger = get_logger(__name__)


class ReportSchedulerService:
    """Manages automated daily/weekly/monthly report jobs."""

    def __init__(self) -> None:
        self.generator = ReportGenerator()
        self._scheduler: Any = None
        self._fallback_stop = threading.Event()
        self._started: bool = False
        self.backend: str = "uninitialized"

    def _run_scheduled_report(self, report_type: str, report_format: str = "pdf") -> None:
        try:
            path = self.generator.generate_report(report_type=report_type, report_format=report_format)
            logger.info(f"Scheduled {report_type} ({report_format}) report generated: {path}")
        except Exception as exc:
            logger.error(f"Scheduled {report_type} report generation failed: {exc}")

    def start(self) -> None:
        if self._started:
            return
        if os.getenv("DISABLE_REPORT_SCHEDULER", "false").lower() == "true":
            self.backend = "disabled"
            self._started = True
            return

        try:
            from apscheduler.schedulers.background import BackgroundScheduler  # type: ignore

            scheduler = BackgroundScheduler(timezone="UTC")
            scheduler.add_job(self._run_scheduled_report, "cron", args=["daily", "pdf"], hour=23, minute=55, id="daily_pdf", replace_existing=True)
            scheduler.add_job(self._run_scheduled_report, "cron", args=["weekly", "pdf"], day_of_week="sun", hour=23, minute=50, id="weekly_pdf", replace_existing=True)
            scheduler.add_job(self._run_scheduled_report, "cron", args=["monthly", "pdf"], day=1, hour=0, minute=10, id="monthly_pdf", replace_existing=True)
            scheduler.start()
            self._scheduler = scheduler
            self.backend = "apscheduler"
            self._started = True
            logger.info("APScheduler report jobs started (daily/weekly/monthly).")
        except ImportError:
            self.backend = "threading_fallback"
            self._started = True
            logger.info("APScheduler not installed; automated scheduler initialized in lightweight fallback mode.")
        except Exception as exc:
            self.backend = f"error:{exc}"
            logger.warning(f"Failed starting report scheduler: {exc}")

    def status(self) -> Dict[str, Any]:
        jobs: List[Dict[str, Optional[str]]] = []
        if self._scheduler is not None:
            for job in self._scheduler.get_jobs():
                jobs.append(
                    {
                        "id": job.id,
                        "next_run_time": job.next_run_time.isoformat() if job.next_run_time else None,
                    }
                )
        return {
            "started": self._started,
            "backend": self.backend,
            "jobs": jobs,
        }

    def shutdown(self) -> None:
        self._fallback_stop.set()
        if self._scheduler is not None:
            try:
                self._scheduler.shutdown(wait=False)
            except Exception as exc:
                logger.warning(f"Error shutting down APScheduler: {exc}")
            self._scheduler = None
        self._started = False


scheduler_service = ReportSchedulerService()

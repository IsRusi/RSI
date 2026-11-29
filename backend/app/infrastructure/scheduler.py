"""Ежедневный запуск обновления после закрытия рынка США."""
from __future__ import annotations

import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from app.application.use_cases.refresh_market_data import RefreshMarketData
from app.config import Settings

log = logging.getLogger(__name__)


def run_scheduler(settings: Settings, use_case: RefreshMarketData) -> None:
    def job() -> None:
        log.info("Начало ежедневного обновления рыночных данных")

        try:
            report = use_case.execute(full=False)
            log.info("Обновление завершено: %s", report)
        except Exception:
            log.exception("Ошибка при ежедневном обновлении рыночных данных")
            raise

    scheduler = BlockingScheduler(timezone=settings.schedule_timezone)
    scheduler.add_job(
        job,
        CronTrigger(
            day_of_week="mon-fri",
            hour=settings.schedule_hour,
            minute=settings.schedule_minute,
            timezone=settings.schedule_timezone,
        ),
        id="daily-refresh",
        coalesce=True,
        misfire_grace_time=6 * 3600,
        max_instances=1,
    )
    log.info(
        "Планировщик: пн–пт в %02d:%02d (%s)",
        settings.schedule_hour, settings.schedule_minute, settings.schedule_timezone,
    )
    scheduler.start()

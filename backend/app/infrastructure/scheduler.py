"""Ежедневный запуск обновления после закрытия рынка США."""
from __future__ import annotations

import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from app.application.use_cases.refresh_market_data import AlreadyRunning, RefreshMarketData

from app.config import Settings

log = logging.getLogger(__name__)


def run_scheduler(settings: Settings, use_case: RefreshMarketData) -> None:
    def job() -> None:
        log.info("Начало ежедневного обновления рыночных данных")

        try:
            report = use_case.execute(full=False)
            if report.ok:
                log.info("Обновление завершено: %s", report)
            else:
                log.error("Обновление завершено с ошибками: %s", report.failed)
        except AlreadyRunning:
            log.warning("Пропуск: обновление уже выполняется другим процессом")
        except Exception:
            log.exception("Ошибка при ежедневном обновлении рыночных данных")
            raise


    scheduler = BlockingScheduler(timezone=settings.schedule_timezone)
    scheduler.add_job(
        job,
        CronTrigger(
            day_of_week=settings.schedule_days_of_week,
            hour=settings.schedule_hour,
            minute=settings.schedule_minute,
            timezone=settings.schedule_timezone,
        ),
        id="daily-refresh",
        coalesce=True,
        misfire_grace_time=settings.scheduler_misfire_grace_seconds,
        max_instances=1,
    )
    log.info(
        "Планировщик: %s в %02d:%02d (%s)",
        settings.schedule_days_of_week, settings.schedule_hour, settings.schedule_minute, settings.schedule_timezone,
    )
    scheduler.start()

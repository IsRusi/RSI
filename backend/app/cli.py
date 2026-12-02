"""CLI: init-db | ingest [--full] | scheduler"""
from __future__ import annotations

import argparse
import logging
import sys

from app.config import get_settings
from app.container import build_refresh_use_case, get_engine
from app.infrastructure.db.session import init_db
from app.application.use_cases.refresh_market_data import AlreadyRunning


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="создать таблицы")
    ingest = sub.add_parser("ingest", help="загрузить данные и пересчитать RSI")
    ingest.add_argument("--full", action="store_true", help="первичная загрузка: вся история")
    sub.add_parser("scheduler", help="ежедневное обновление по расписанию")
    args = parser.parse_args()

    settings = get_settings()
    logging.basicConfig(level=settings.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.command == "init-db":
        init_db(get_engine())
        print("Таблицы созданы")
    elif args.command == "ingest":
        init_db(get_engine())
        try:
            report = build_refresh_use_case(settings).execute(full=args.full)
        except AlreadyRunning as exc:
            print(exc)
            sys.exit(2)
        print(report)
        if not report.ok:
            sys.exit(1)  # часть тикеров не обновлена — прогон нельзя считать успешным
    elif args.command == "scheduler":
        from app.infrastructure.scheduler import run_scheduler

        run_scheduler(settings, build_refresh_use_case(settings))


if __name__ == "__main__":
    main()

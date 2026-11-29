"""CLI: init-db | ingest [--full] | scheduler"""
from __future__ import annotations

import argparse
import logging

from app.config import get_settings
from app.container import build_refresh_use_case, get_engine
from app.infrastructure.db.session import init_db


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="создать таблицы")
    ingest = sub.add_parser("ingest", help="загрузить данные и пересчитать RSI")
    ingest.add_argument("--full", action="store_true", help="первичная загрузка: вся история")
    sub.add_parser("scheduler", help="ежедневное обновление по расписанию")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = get_settings()

    if args.command == "init-db":
        init_db(get_engine())
        print("Таблицы созданы")
    elif args.command == "ingest":
        init_db(get_engine())
        report = build_refresh_use_case(settings).execute(full=args.full)
        print(report)
    elif args.command == "scheduler":
        from app.infrastructure.scheduler import run_scheduler

        run_scheduler(settings, build_refresh_use_case(settings))


if __name__ == "__main__":
    main()

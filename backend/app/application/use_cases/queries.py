"""Сценарии чтения для API."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from typing import Callable

from app.application.ports import UnitOfWork
from app.domain.entities import CompositeValue, EtfRsiRow

OVERSOLD_LEVEL = 20
OVERBOUGHT_LEVEL = 80


class Period(str, Enum):
    ONE_YEAR = "1y"
    FIVE_YEARS = "5y"
    MAX = "max"


_PERIOD_DAYS = {Period.ONE_YEAR: 365, Period.FIVE_YEARS: 5 * 365 + 1}


@dataclass(frozen=True)
class CompositeSeries:
    period: Period
    points: list[CompositeValue]


@dataclass(frozen=True)
class EtfTable:
    as_of: date | None
    items: list[EtfRsiRow]


class GetCompositeSeries:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def execute(self, period: Period) -> CompositeSeries:
        with self._uow_factory() as uow:
            start: date | None = None
            days = _PERIOD_DAYS.get(period)
            if days is not None:
                latest = uow.composite.latest_date()
                if latest is None:
                    return CompositeSeries(period, [])
                start = latest - timedelta(days=days)
            return CompositeSeries(period, uow.composite.list_since(start))


class ListEtfRsi:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def execute(self) -> EtfTable:
        with self._uow_factory() as uow:
            rows = sorted(uow.rsi.latest_per_etf(), key=lambda r: r.ticker)
        return EtfTable(as_of=max((r.as_of for r in rows), default=None), items=rows)


@dataclass(frozen=True)
class IngestionStatus:
    last_run: dict | None        # итог последнего запуска из ingestion_runs (None — запусков не было)
    composite_latest_date: date | None
    composite_pending_since: date | None  # не None — есть непересчитанный хвост композита


class GetIngestionStatus:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def execute(self) -> IngestionStatus:
        with self._uow_factory() as uow:
            return IngestionStatus(uow.runs.latest(), uow.composite.latest_date(), uow.composite.dirty_since())


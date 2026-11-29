"""Порты: интерфейсы, которые application-слой требует от внешнего мира.

Реализации лежат в infrastructure. Интерфейсы узкие (ISP): каждый
репозиторий отвечает только за свою таблицу.
"""
from __future__ import annotations

from datetime import date
from typing import Protocol, Sequence

from app.domain.entities import Candle, CompositeValue, Etf, EtfRsiRow, RsiValue


class EtfCatalogProvider(Protocol):
    def fetch_etfs(self) -> list[Etf]: ...


class PriceProvider(Protocol):
    def fetch_daily_candles(
        self, tickers: Sequence[str], start: date | None
    ) -> dict[str, list[Candle]]:
        """`start=None` — максимальная доступная история. Тикеры без данных пропускаются."""
        ...


class EtfRepository(Protocol):
    def upsert_many(self, etfs: Sequence[Etf]) -> None: ...


class CandleRepository(Protocol):
    def upsert_many(self, candles: Sequence[Candle]) -> None: ...
    def get_closes(self, ticker: str) -> list[tuple[date, float]]: ...
    def tickers_with_data(self) -> set[str]: ...


class RsiRepository(Protocol):
    def upsert_many(self, values: Sequence[RsiValue]) -> None: ...
    def first_date(self) -> date | None: ...
    def list_for_composite(self, start: date, end: date) -> list[RsiValue]:
        """RSI фондов, входящих в композит (акции США, без плеча), за [start, end]."""
        ...
    def latest_per_etf(self) -> list[EtfRsiRow]: ...


class CompositeRepository(Protocol):
    def upsert_many(self, values: Sequence[CompositeValue]) -> None: ...
    def latest_date(self) -> date | None: ...
    def list_since(self, start: date | None) -> list[CompositeValue]: ...


class UnitOfWork(Protocol):
    etfs: EtfRepository
    candles: CandleRepository
    rsi: RsiRepository
    composite: CompositeRepository

    def __enter__(self) -> "UnitOfWork": ...
    def __exit__(self, exc_type, exc, tb) -> None: ...
    def commit(self) -> None: ...

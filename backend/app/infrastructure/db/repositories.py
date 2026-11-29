"""PostgreSQL-реализации репозиториев. Все записи — INSERT ... ON CONFLICT DO UPDATE."""
from __future__ import annotations

from datetime import date
from typing import Iterator, Sequence, TypeVar

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.domain.entities import Candle, CompositeValue, Etf, EtfRsiRow, RsiValue
from app.infrastructure.db.models import CandleModel, CompositeRsiModel, EtfModel, EtfRsiModel

T = TypeVar("T")
_CHUNK = 2000  # у драйвера лимит на число bind-параметров в одном запросе


def _chunks(rows: Sequence[T]) -> Iterator[Sequence[T]]:
    for i in range(0, len(rows), _CHUNK):
        yield rows[i : i + _CHUNK]


def _upsert(session: Session, model, rows: list[dict], key: list[str]) -> None:
    update_cols = [c.name for c in model.__table__.columns if c.name not in key and c.name != "updated_at"]
    for chunk in _chunks(rows):
        stmt = pg_insert(model).values(list(chunk))
        stmt = stmt.on_conflict_do_update(
            index_elements=key,
            set_={c: stmt.excluded[c] for c in update_cols},
        )
        session.execute(stmt)


class SqlEtfRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def upsert_many(self, etfs: Sequence[Etf]) -> None:
        rows = [
            {"ticker": e.ticker, "name": e.name, "is_us_equity": e.is_us_equity, "is_leveraged": e.is_leveraged}
            for e in etfs
        ]
        _upsert(self._s, EtfModel, rows, ["ticker"])


class SqlCandleRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def upsert_many(self, candles: Sequence[Candle]) -> None:
        rows = [
            {"ticker": c.ticker, "date": c.date, "open": c.open, "high": c.high,
             "low": c.low, "close": c.close, "volume": c.volume}
            for c in candles
        ]
        _upsert(self._s, CandleModel, rows, ["ticker", "date"])

    def get_closes(self, ticker: str) -> list[tuple[date, float]]:
        stmt = select(CandleModel.date, CandleModel.close).where(CandleModel.ticker == ticker).order_by(CandleModel.date)
        return [(d, c) for d, c in self._s.execute(stmt)]

    def tickers_with_data(self) -> set[str]:
        return set(self._s.scalars(select(CandleModel.ticker).distinct()))


class SqlRsiRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def upsert_many(self, values: Sequence[RsiValue]) -> None:
        rows = [{"ticker": v.ticker, "date": v.date, "value": v.value} for v in values]
        _upsert(self._s, EtfRsiModel, rows, ["ticker", "date"])

    def first_date(self) -> date | None:
        return self._s.scalar(select(func.min(EtfRsiModel.date)))

    def list_for_composite(self, start: date, end: date) -> list[RsiValue]:
        stmt = (
            select(EtfRsiModel.ticker, EtfRsiModel.date, EtfRsiModel.value)
            .join(EtfModel, EtfModel.ticker == EtfRsiModel.ticker)
            .where(EtfModel.is_us_equity.is_(True), EtfModel.is_leveraged.is_(False))
            .where(EtfRsiModel.date >= start, EtfRsiModel.date <= end)
        )
        return [RsiValue(t, d, v) for t, d, v in self._s.execute(stmt)]

    def latest_per_etf(self) -> list[EtfRsiRow]:
        # DISTINCT ON (ticker) ... ORDER BY ticker, date DESC — последнее значение каждого фонда.
        latest = (
            select(EtfRsiModel.ticker, EtfRsiModel.date, EtfRsiModel.value)
            .distinct(EtfRsiModel.ticker)
            .order_by(EtfRsiModel.ticker, EtfRsiModel.date.desc())
            .subquery()
        )
        stmt = select(EtfModel.ticker, EtfModel.name, latest.c.value, latest.c.date).join(
            latest, latest.c.ticker == EtfModel.ticker  # inner join: фонды без RSI исключаются
        )
        return [EtfRsiRow(t, n, v, d) for t, n, v, d in self._s.execute(stmt)]


class SqlCompositeRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def upsert_many(self, values: Sequence[CompositeValue]) -> None:
        rows = [{"date": v.date, "value": v.value, "constituents": v.constituents} for v in values]
        _upsert(self._s, CompositeRsiModel, rows, ["date"])

    def latest_date(self) -> date | None:
        return self._s.scalar(select(func.max(CompositeRsiModel.date)))

    def list_since(self, start: date | None) -> list[CompositeValue]:
        stmt = select(CompositeRsiModel.date, CompositeRsiModel.value, CompositeRsiModel.constituents)
        if start is not None:
            stmt = stmt.where(CompositeRsiModel.date >= start)
        return [CompositeValue(d, v, n) for d, v, n in self._s.execute(stmt.order_by(CompositeRsiModel.date))]

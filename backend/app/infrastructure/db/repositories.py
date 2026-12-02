"""PostgreSQL-реализации репозиториев"""
from __future__ import annotations

from datetime import date
from typing import Iterator, Sequence, TypeVar

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session
from sqlalchemy import delete, func, select

from app.domain.entities import Candle, CompositeValue, Etf, EtfRsiRow, RsiValue
from app.infrastructure.db.models import (
    CandleModel, CompositeDirtyModel, CompositeRsiModel, EtfModel, EtfRsiModel, IngestionRunModel,
)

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

    def get_closes_since(self, ticker: str, start: date) -> list[tuple[date, float]]:
        stmt = (
            select(CandleModel.date, CandleModel.close)
            .where(CandleModel.ticker == ticker, CandleModel.date >= start)
            .order_by(CandleModel.date)
        )
        return [(d, c) for d, c in self._s.execute(stmt)]

    def last_dates(self) -> dict[str, date]:
        stmt = select(CandleModel.ticker, func.max(CandleModel.date)).group_by(CandleModel.ticker)
        return {t: d for t, d in self._s.execute(stmt)}

    def replace_history(self, ticker: str, candles: Sequence[Candle]) -> None:
        # delete + insert выполняются в транзакции вызывающего (UnitOfWork): при ошибке откат.
        self._s.execute(delete(CandleModel).where(CandleModel.ticker == ticker))
        self.upsert_many(candles)
    def tickers_with_data(self) -> set[str]:
        return set(self._s.scalars(select(CandleModel.ticker).distinct()))


class SqlRsiRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def upsert_many(self, values: Sequence[RsiValue]) -> None:
        rows = [{"ticker": v.ticker, "date": v.date, "value": v.value} for v in values]
        _upsert(self._s, EtfRsiModel, rows, ["ticker", "date"])

    def replace_for_ticker(self, ticker: str, values: Sequence[RsiValue]) -> None:
        self._s.execute(delete(EtfRsiModel).where(EtfRsiModel.ticker == ticker))
        self.upsert_many(values)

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

    def replace_range(self, start: date, end: date, values: Sequence[CompositeValue]) -> None:
        self._s.execute(
            delete(CompositeRsiModel).where(CompositeRsiModel.date >= start, CompositeRsiModel.date <= end)
        )
        self.upsert_many(values)
        
    def latest_date(self) -> date | None:
        return self._s.scalar(select(func.max(CompositeRsiModel.date)))

    def list_since(self, start: date | None) -> list[CompositeValue]:
        stmt = select(CompositeRsiModel.date, CompositeRsiModel.value, CompositeRsiModel.constituents)
        if start is not None:
            stmt = stmt.where(CompositeRsiModel.date >= start)
        return [CompositeValue(d, v, n) for d, v, n in self._s.execute(stmt.order_by(CompositeRsiModel.date))]

    def mark_dirty(self, since: date) -> None:
        self._s.execute(pg_insert(CompositeDirtyModel).values(since=since).on_conflict_do_nothing())

    def dirty_since(self) -> date | None:
        return self._s.scalar(select(func.min(CompositeDirtyModel.since)))

    def clear_dirty(self) -> None:
        self._s.execute(delete(CompositeDirtyModel))


class SqlRunLogRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def add(self, started_at, finished_at, ok: bool, details: dict) -> None:
        self._s.add(IngestionRunModel(started_at=started_at, finished_at=finished_at, ok=ok, details=details))

    def latest(self) -> dict | None:
        row = self._s.scalars(select(IngestionRunModel).order_by(IngestionRunModel.id.desc()).limit(1)).first()
        if row is None:
            return None
        return {"started_at": row.started_at, "finished_at": row.finished_at, "ok": row.ok, **row.details}

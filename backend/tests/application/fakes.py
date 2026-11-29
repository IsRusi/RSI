"""In-memory реализации портов. Семантика upsert — по ключу, как в PostgreSQL."""
from __future__ import annotations

from datetime import date
from typing import Sequence

from app.domain.entities import Candle, CompositeValue, Etf, EtfRsiRow, RsiValue


class FakeStore:
    def __init__(self) -> None:
        self.etfs: dict[str, Etf] = {}
        self.candles: dict[tuple[str, date], Candle] = {}
        self.rsi: dict[tuple[str, date], RsiValue] = {}
        self.composite: dict[date, CompositeValue] = {}


class _Etfs:
    def __init__(self, s: FakeStore): self.s = s
    def upsert_many(self, etfs: Sequence[Etf]):
        for e in etfs: self.s.etfs[e.ticker] = e


class _Candles:
    def __init__(self, s: FakeStore): self.s = s
    def upsert_many(self, candles):
        for c in candles: self.s.candles[(c.ticker, c.date)] = c
    def get_closes(self, ticker):
        return sorted((d, c.close) for (t, d), c in self.s.candles.items() if t == ticker)
    def tickers_with_data(self):
        return {t for t, _ in self.s.candles}


class _Rsi:
    def __init__(self, s: FakeStore): self.s = s
    def upsert_many(self, values):
        for v in values: self.s.rsi[(v.ticker, v.date)] = v
    def first_date(self):
        return min((d for _, d in self.s.rsi), default=None)
    def list_for_composite(self, start, end):
        return [
            v for (t, d), v in self.s.rsi.items()
            if start <= d <= end and t in self.s.etfs and self.s.etfs[t].in_composite
        ]
    def latest_per_etf(self):
        latest: dict[str, RsiValue] = {}
        for (t, d), v in self.s.rsi.items():
            if t not in latest or d > latest[t].date: latest[t] = v
        return [EtfRsiRow(t, self.s.etfs[t].name, v.value, v.date) for t, v in latest.items()]


class _Composite:
    def __init__(self, s: FakeStore): self.s = s
    def upsert_many(self, values):
        for v in values: self.s.composite[v.date] = v
    def latest_date(self):
        return max(self.s.composite, default=None)
    def list_since(self, start):
        return [v for d, v in sorted(self.s.composite.items()) if start is None or d >= start]


class FakeUnitOfWork:
    def __init__(self, store: FakeStore):
        self.store = store
        self.etfs, self.candles = _Etfs(store), _Candles(store)
        self.rsi, self.composite = _Rsi(store), _Composite(store)
    def __enter__(self): return self
    def __exit__(self, *exc): return None
    def commit(self): pass


class FakeCatalog:
    def __init__(self, etfs): self._etfs = etfs
    def fetch_etfs(self): return list(self._etfs)


class FakePrices:
    """Отдаёт заранее заданные свечи; запоминает, с какой даты их просили."""
    def __init__(self, data: dict[str, list[Candle]]):
        self.data, self.calls = data, []
    def fetch_daily_candles(self, tickers, start):
        self.calls.append((tuple(tickers), start))
        return {t: [c for c in self.data[t] if start is None or c.date >= start] for t in tickers if t in self.data}

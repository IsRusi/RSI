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
        self.dirty: set[date] = set()
        self.runs: list[dict] = []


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
    def get_closes_since(self, ticker, start):
        return [(d, c) for d, c in self.get_closes(ticker) if d >= start]
    def last_dates(self):
        out = {}
        for t, d in self.s.candles:
            out[t] = max(d, out.get(t, d))
        return out
    def replace_history(self, ticker, candles):
        for key in [k for k in self.s.candles if k[0] == ticker]:
            del self.s.candles[key]
        self.upsert_many(candles)
    def tickers_with_data(self):
        return {t for t, _ in self.s.candles}


class _Rsi:
    def __init__(self, s: FakeStore): self.s = s
    def upsert_many(self, values):
        for v in values: self.s.rsi[(v.ticker, v.date)] = v
    def replace_for_ticker(self, ticker, values):
        for key in [k for k in self.s.rsi if k[0] == ticker]:
            del self.s.rsi[key]
        self.upsert_many(values)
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
    def replace_range(self, start, end, values):
        for d in [d for d in self.s.composite if start <= d <= end]:
            del self.s.composite[d]
        self.upsert_many(values)
    def latest_date(self):
        return max(self.s.composite, default=None)
    def list_since(self, start):
        return [v for d, v in sorted(self.s.composite.items()) if start is None or d >= start]
    def mark_dirty(self, since): self.s.dirty.add(since)
    def dirty_since(self): return min(self.s.dirty, default=None)
    def clear_dirty(self): self.s.dirty.clear()


class _Runs:
    def __init__(self, s): self.s = s
    def add(self, started_at, finished_at, ok, details):
        self.s.runs.append({"started_at": started_at, "finished_at": finished_at, "ok": ok, **details})
    def latest(self): return self.s.runs[-1] if self.s.runs else None


class FakeUnitOfWork:
    def __init__(self, store: FakeStore):
        self.store = store
        self.etfs, self.candles = _Etfs(store), _Candles(store)
        self.rsi, self.composite = _Rsi(store), _Composite(store)
        self.runs = _Runs(store)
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
class FakeLock:
    def __init__(self, available: bool = True):
        self.available, self.acquired, self.released = available, 0, 0
    def acquire(self):
        self.acquired += 1
        return self.available
    def release(self):
        self.released += 1
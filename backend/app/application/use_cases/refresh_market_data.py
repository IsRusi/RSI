"""Сценарий: загрузить свечи, пересчитать RSI фондов и композит.

Один и тот же сценарий отвечает и за первичную загрузку (full=True),
и за ежедневное обновление. Все записи — upsert, поэтому повторный запуск
за ту же дату не создаёт дублей.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable, Iterator, Sequence, TypeVar

from app.application.ports import EtfCatalogProvider, PriceProvider, UnitOfWork
from app.domain.composite import compute_composite
from app.domain.market_calendar import is_session_complete, new_york_today
from app.domain.rsi import DEFAULT_PERIOD, compute_rsi_series

log = logging.getLogger(__name__)
T = TypeVar("T")


@dataclass
class RefreshReport:
    etfs_in_catalog: int = 0
    etfs_with_rsi: int = 0
    etfs_without_data: list[str] = field(default_factory=list)
    composite_days_written: int = 0


def _batched(items: Sequence[T], size: int) -> Iterator[Sequence[T]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


class RefreshMarketData:
    def __init__(
        self,
        catalog: EtfCatalogProvider,
        prices: PriceProvider,
        uow_factory: Callable[[], UnitOfWork],
        clock: Callable[[], datetime],
        *,
        rsi_period: int = DEFAULT_PERIOD,
        batch_size: int = 50,
        refresh_days: int = 30,
    ) -> None:
        self._catalog = catalog
        self._prices = prices
        self._uow_factory = uow_factory
        self._clock = clock
        self._period = rsi_period
        self._batch_size = batch_size
        self._refresh_days = refresh_days

    def execute(self, *, full: bool = False) -> RefreshReport:
        now = self._clock()
        today = new_york_today(now)
        # Окно докачки. Сдвиг adjusted-цен из-за новых дивидендов затрагивает всю
        # историю, но на RSI влияет пренебрежимо; для полной пересборки есть full=True.
        window_start = today - timedelta(days=self._refresh_days)

        etfs = self._catalog.fetch_etfs()
        if not etfs:
            raise RuntimeError("Каталог ETF пуст — обновление остановлено, чтобы не затереть данные")

        report = RefreshReport(etfs_in_catalog=len(etfs))

        with self._uow_factory() as uow:
            uow.etfs.upsert_many(etfs)
            known = set() if full else uow.candles.tickers_with_data()
            uow.commit()

        tickers = sorted({etf.ticker for etf in etfs})
        done = 0
        for batch in _batched(tickers, self._batch_size):
            # Новым фондам нужна вся история, остальным — только свежее окно.
            fresh = [t for t in batch if full or t not in known]
            incremental = [t for t in batch if t not in fresh]
            raw: dict = {}
            if fresh:
                raw.update(self._prices.fetch_daily_candles(fresh, None))
            if incremental:
                raw.update(self._prices.fetch_daily_candles(incremental, window_start))

            with self._uow_factory() as uow:
                for ticker in batch:
                    # Только завершённые сессии: сегодняшняя свеча до закрытия неполная.
                    candles = [c for c in raw.get(ticker, ()) if is_session_complete(c.date, now)]
                    if candles:
                        uow.candles.upsert_many(candles)

                    # RSI рекурсивный, поэтому считаем по всей сохранённой истории.
                    all_rsi = compute_rsi_series(ticker, uow.candles.get_closes(ticker), self._period)
                    if not all_rsi:
                        report.etfs_without_data.append(ticker)
                        continue
                    to_save = all_rsi if ticker in fresh else [v for v in all_rsi if v.date >= window_start]
                    uow.rsi.upsert_many(to_save)
                    report.etfs_with_rsi += 1
                uow.commit()
            done += len(batch)
            log.info("Обработано тикеров: %d/%d", done, len(tickers))

        report.composite_days_written = self._rebuild_composite(None if full else window_start, today)
        return report

    def _rebuild_composite(self, start: date | None, today: date) -> int:
        written = 0
        with self._uow_factory() as uow:
            cursor = start or uow.rsi.first_date()
            if cursor is None:
                return 0
            # Годовыми окнами, чтобы не тянуть в память миллионы строк разом.
            while cursor <= today:
                end = min(cursor + timedelta(days=365), today)
                composite = compute_composite(uow.rsi.list_for_composite(cursor, end))
                uow.composite.upsert_many(composite)
                written += len(composite)
                cursor = end + timedelta(days=1)
            uow.commit()
        return written

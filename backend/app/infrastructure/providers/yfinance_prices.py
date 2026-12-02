"""Адаптер Yahoo Finance"""
from __future__ import annotations

import logging
import math
import time
from datetime import date
from typing import Callable, Sequence

import pandas as pd
import yfinance as yf

from app.domain.entities import Candle

log = logging.getLogger(__name__)


def _num(value, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(number) else number


class YFinancePriceProvider:
    def __init__(
        self,
        retries: int = 3,
        backoff_seconds: float = 5.0,
        sleep: Callable[[float], None] = time.sleep,
        *,
        timeout_seconds: float = 10.0,
        threads: bool = True,
        tz_cache_dir: str = "/tmp/py-yfinance",
    ):
        self._retries = retries
        self._backoff = backoff_seconds
        self._sleep = sleep
        self._timeout = timeout_seconds
        self._threads = threads
        # Отдельный каталог кэша избегает гонки его создания и блокировки sqlite между процессами.
        yf.set_tz_cache_location(tz_cache_dir)

    def fetch_daily_candles(self, tickers: Sequence[str], start: date | None) -> dict[str, list[Candle]]:
        tickers = list(tickers)
        frame = self._download(tickers, start)
        result: dict[str, list[Candle]] = {}
        if frame is None or frame.empty:
            return result
        for ticker in tickers:
            sub = self._extract(frame, ticker, single=len(tickers) == 1)
            if sub is None:
                continue
            candles = self._to_candles(ticker, sub)
            if candles:
                result[ticker] = candles
                # Yahoo при троттлинге отдаёт часть тикеров пустыми: догружаем недостающие отдельным запросом.
        missing = [t for t in tickers if t not in result]
        if missing and len(missing) < len(tickers):
            log.warning("yfinance: нет данных по %d тикерам, повторный запрос", len(missing))
            self._sleep(self._backoff)
            result.update(self._retry_missing(missing, start))
        return result
    
    def _retry_missing(self, missing: list[str], start: date | None) -> dict[str, list[Candle]]:
        frame = self._download(missing, start)
        out: dict[str, list[Candle]] = {}
        if frame is None or frame.empty:
            return out
        for ticker in missing:
            sub = self._extract(frame, ticker, single=len(missing) == 1)
            candles = self._to_candles(ticker, sub) if sub is not None else []
            if candles:
                out[ticker] = candles
        return out
    
    def _download(self, tickers: list[str], start: date | None) -> pd.DataFrame | None:
        # auto_adjust=True: все цены (в т.ч. Close) скорректированы на дивиденды и сплиты.
        kwargs = dict(
            interval="1d", auto_adjust=True, group_by="ticker", progress=False,
            threads=self._threads, timeout=self._timeout,
        )
        if start is None:
            kwargs["period"] = "max"
        else:
            kwargs["start"] = start.isoformat()
        for attempt in range(1, self._retries + 1):
            try:
                frame = yf.download(tickers, **kwargs)
                if frame is not None and not frame.empty:
                    return frame
                log.warning("yfinance: пустой ответ, попытка %d/%d", attempt, self._retries)
            except Exception:  # сеть / rate limit Yahoo
                log.warning("yfinance: попытка %d/%d не удалась", attempt, self._retries, exc_info=True)
            if attempt < self._retries:
                self._sleep(self._backoff * attempt)
        return None

    @staticmethod
    def _extract(frame: pd.DataFrame, ticker: str, single: bool) -> pd.DataFrame | None:
        if isinstance(frame.columns, pd.MultiIndex):
            if ticker in frame.columns.get_level_values(0):
                return frame[ticker]
            if ticker in frame.columns.get_level_values(1):
                return frame.xs(ticker, axis=1, level=1)
            return None
        return frame if single else None

    @staticmethod
    def _to_candles(ticker: str, frame: pd.DataFrame) -> list[Candle]:
        if "Close" not in frame.columns:
            return []
        candles = []
        for index, row in frame.dropna(subset=["Close"]).iterrows():
            close = float(row["Close"])
            candles.append(
                Candle(
                    ticker=ticker,
                    date=pd.Timestamp(index).date(),
                    open=_num(row.get("Open"), close),
                    high=_num(row.get("High"), close),
                    low=_num(row.get("Low"), close),
                    close=close,
                    volume=int(_num(row.get("Volume"), 0)),
                )
            )
        return candles

"""Доменные сущности. Не зависят ни от БД, ни от фреймворков."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class Etf:
    ticker: str
    name: str
    is_us_equity: bool  # фонд держит акции США
    is_leveraged: bool  # плечо / инверсия

    @property
    def in_composite(self) -> bool:
        """Участвует ли фонд в композитном RSI: акции США без плеча."""
        return self.is_us_equity and not self.is_leveraged


@dataclass(frozen=True, slots=True)
class Candle:
    """Дневная свеча. OHLC скорректированы на дивиденды и сплиты (adjusted)."""

    ticker: str
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass(frozen=True, slots=True)
class RsiValue:
    ticker: str
    date: date
    value: float


@dataclass(frozen=True, slots=True)
class CompositeValue:
    date: date
    value: float
    constituents: int  # сколько фондов вошло в среднее


@dataclass(frozen=True, slots=True)
class EtfRsiRow:
    """Строка таблицы: последнее значение RSI фонда."""

    ticker: str
    name: str
    rsi: float
    as_of: date

"""RSI по Уайлдеру (RMA-сглаживание), как в TradingView / ta.rsi."""
from __future__ import annotations

from datetime import date
from typing import Sequence

from app.domain.entities import RsiValue

DEFAULT_PERIOD = 14


def _rsi_from_averages(avg_gain: float, avg_loss: float) -> float:
    # Соглашение TradingView: нет потерь -> 100, нет прибыли -> 0.
    if avg_loss == 0:
        return 100.0
    if avg_gain == 0:
        return 0.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def wilder_rsi(closes: Sequence[float], period: int = DEFAULT_PERIOD) -> list[float | None]:
    """Возвращает список той же длины, что и closes.

    Первые `period` значений — None: для первого RSI нужно `period` изменений
    цены, т.е. `period + 1` цен закрытия. Первое среднее — простое (SMA),
    дальше сглаживание Уайлдера: avg = (prev * (period - 1) + current) / period.
    """
    if period < 1:
        raise ValueError("period must be >= 1")

    n = len(closes)
    result: list[float | None] = [None] * n
    if n <= period:
        return result

    gains = losses = 0.0
    for i in range(1, period + 1):
        delta = closes[i] - closes[i - 1]
        gains += max(delta, 0.0)
        losses += max(-delta, 0.0)
    avg_gain = gains / period
    avg_loss = losses / period
    result[period] = _rsi_from_averages(avg_gain, avg_loss)

    for i in range(period + 1, n):
        delta = closes[i] - closes[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(delta, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-delta, 0.0)) / period
        result[i] = _rsi_from_averages(avg_gain, avg_loss)
    return result


def compute_rsi_series(
    ticker: str,
    closes: Sequence[tuple[date, float]],
    period: int = DEFAULT_PERIOD,
) -> list[RsiValue]:
    """RSI по ряду (дата, adjusted close)."""
    ordered = sorted(closes, key=lambda item: item[0])
    values = wilder_rsi([price for _, price in ordered], period)
    return [
        RsiValue(ticker=ticker, date=day, value=value)
        for (day, _), value in zip(ordered, values)
        if value is not None
    ]

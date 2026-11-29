"""Композитный RSI: простое среднее RSI фондов за торговый день."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Iterable

from app.domain.entities import CompositeValue, RsiValue


def compute_composite(values: Iterable[RsiValue]) -> list[CompositeValue]:
    """На вход — RSI только тех фондов, что входят в композит.

    Если на одну дату у тикера несколько значений, учитывается последнее,
    поэтому повторная передача тех же данных не искажает среднее.
    """
    by_date: dict[date, dict[str, float]] = defaultdict(dict)
    for item in values:
        by_date[item.date][item.ticker] = item.value

    return [
        CompositeValue(
            date=day,
            value=sum(per_ticker.values()) / len(per_ticker),
            constituents=len(per_ticker),
        )
        for day, per_ticker in sorted(by_date.items())
    ]

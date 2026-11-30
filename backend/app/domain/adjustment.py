"""Обнаружение пересчёта adjusted-истории и проверка полноты загруженной истории.

Чистые функции без БД и Yahoo. Пороги — параметры, а не константы: их нужно
подтвердить на реальных данных (см. README, раздел «Подбор порога»).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Sequence

from app.domain.entities import Candle


@dataclass(frozen=True)
class DriftResult:
    compared: int                     # сколько общих дат реально сравнили
    stored_count: int                 # сколько сохранённых дат было в окне
    max_rel_diff: float               # max |new - old| / |old|
    max_diff_date: date | None
    ratio_at_max: float | None        # new / old на дате максимума (0.5 — сплит 2:1, 0.996 — дивиденд)
    missing_dates: tuple[date, ...]   # сохранены в БД, но отсутствуют в свежей выгрузке
    epsilon: float

    @property
    def drifted(self) -> bool:
        return self.compared > 0 and self.max_rel_diff > self.epsilon

    def reason(self) -> str | None:
        """None — всё согласовано. Иначе причина полной перезагрузки тикера."""
        if self.missing_dates:
            return f"missing dates in fresh data: {len(self.missing_dates)} (first {self.missing_dates[0]})"
        if self.drifted:
            return (
                f"adjusted close drift {self.max_rel_diff:.6f} on {self.max_diff_date}, "
                f"new/old={self.ratio_at_max}"
            )
        if self.stored_count > 0 and self.compared == 0:
            return "no overlapping dates to verify adjusted close"
        return None


def detect_adjustment_drift(
    stored: Sequence[tuple[date, float]],
    fresh: Sequence[tuple[date, float]],
    epsilon: float,
    ignore_latest: int = 2,
) -> DriftResult:
    """Сравнивает сохранённые и свежие Close на ВСЕХ общих датах.

    Корпоративное действие меняет цены ДО даты события, поэтому смотреть только
    на свежие даты нельзя. `ignore_latest` самых новых дат свежей выгрузки не
    участвуют в сравнении (Yahoo уточняет их сразу после закрытия), но их всё
    равно записывают обычным upsert.
    """
    stored_map = dict(stored)
    fresh_map = dict(fresh)
    skip = set(sorted(fresh_map)[-ignore_latest:]) if ignore_latest > 0 else set()

    missing = tuple(sorted(d for d in stored_map if d not in fresh_map))

    compared = 0
    best_diff, best_date, best_ratio = -1.0, None, None
    for day in sorted(stored_map.keys() & fresh_map.keys()):
        if day in skip:
            continue
        old, new = stored_map[day], fresh_map[day]
        compared += 1
        if not (math.isfinite(old) and math.isfinite(new)) or old == 0:
            diff, ratio = math.inf, None
        else:
            diff, ratio = abs(old - new) / abs(old), new / old
        if diff > best_diff:
            best_diff, best_date, best_ratio = diff, day, ratio

    return DriftResult(
        compared=compared,
        stored_count=len(stored_map),
        max_rel_diff=max(best_diff, 0.0),
        max_diff_date=best_date,
        ratio_at_max=best_ratio,
        missing_dates=missing,
        epsilon=epsilon,
    )


def validate_history(
    candles: Sequence[Candle],
    stored_closes: Sequence[tuple[date, float]],
    *,
    min_ratio: float = 0.95,
    start_slip_days: int = 7,
) -> str | None:
    """None — историю можно подменять. Иначе причина отказа.

    `min_ratio` и `start_slip_days` — стартовые значения, их нужно проверить на
    реальных ответах Yahoo; это не универсальные константы.
    """
    if not candles:
        return "empty history"

    seen: set[date] = set()
    for c in candles:
        if c.date in seen:
            return f"duplicate date {c.date}"
        seen.add(c.date)
        for name, value in (("close", c.close), ("open", c.open), ("high", c.high), ("low", c.low)):
            if not math.isfinite(value) or value <= 0:
                return f"invalid {name}={value} on {c.date}"

    if stored_closes:
        if len(candles) < min_ratio * len(stored_closes):
            return f"history looks truncated: {len(candles)} rows vs {len(stored_closes)} stored"
        first_new = min(seen)
        first_old = stored_closes[0][0]
        if first_new > first_old + timedelta(days=start_slip_days):
            return f"history starts later than stored: {first_new} vs {first_old}"
    return None
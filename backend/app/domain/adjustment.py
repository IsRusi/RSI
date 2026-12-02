"""Обнаружение пересчёта adjusted-истории и проверка полноты загруженной истории.

Чистые функции без БД и Yahoo. Пороги — параметры, а не константы: их нужно
подтвердить на реальных данных (см. README, раздел «Подбор порога»).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Sequence
from functools import lru_cache

import exchange_calendars as xcals
import pandas as pd

from app.domain.entities import Candle

# Яху отдаёт историю ETF с 1993 года, а календарь по умолчанию покрывает лишь последние ~20 лет
# и бросает DateOutOfBounds. Начало задано явно.
_CALENDAR_START = pd.Timestamp("1990-01-02")


@lru_cache(maxsize=1)
def _get_xnys_calendar():
    return xcals.get_calendar("XNYS", start=_CALENDAR_START)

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

def _sessions(first: date, last: date) -> set[date]:
    """Сессии XNYS в [first, last]; даты раньше начала календаря не проверяются."""
    cal = _get_xnys_calendar()
    lo = max(pd.Timestamp(first), cal.first_session)
    hi = min(pd.Timestamp(last), cal.last_session)
    if lo > hi:
        return set()
    return {s.date() for s in cal.sessions_in_range(lo, hi)}


def _validate_trading_sessions(
    actual_dates: set[date],
    stored_dates: set[date] = frozenset(),
    max_missing: int = 5,
) -> str | None:
    """
    Проверяет полноту истории относительно календаря XNYS между первой и последней датой.

    Строгое «ни одного пропуска» не годится: у Yahoo бывают единичные дыры, и фонд с одной
    дырой навсегда не загрузился бы. Поэтому:
    - день, который уже лежит в БД, но пропал в новой выгрузке, — отказ (регрессия);
    - пропуски, которых не было и в БД (известные дыры Yahoo), допускаются до max_missing;
      больше — признак обрезанного ответа;
    - даты, которых нет в календаре (выходные, праздники), отвергаются, если их не было в БД.
    """
    if not actual_dates:
        return "empty history"

    expected = _sessions(min(actual_dates), max(actual_dates))
    if not expected:
        return None

    tolerated: set[date] = set()
    if stored_dates:
        tolerated = _sessions(min(stored_dates), max(stored_dates)) - stored_dates

    missing = expected - actual_dates
    lost = sorted(missing & stored_dates)   # день уже лежал в БД, а в новой выгрузке его нет
    if lost:
        return f"missing trading sessions: {len(lost)} already stored, first missing: {lost[0]}"

    new_missing = sorted(missing - tolerated)
    if len(new_missing) > max_missing:
        return (
            f"missing trading sessions: {len(new_missing)} (allowed {max_missing}), "
            f"first missing: {new_missing[0]}"
        )

    cal_start = _get_xnys_calendar().first_session.date()
    unexpected = sorted(d for d in actual_dates - expected - stored_dates if d >= cal_start)
    if unexpected:
        return f"dates are not valid XNYS sessions: {unexpected[:5]}"
    return None


def validate_history(
    candles: Sequence[Candle],
    stored_closes: Sequence[tuple[date, float]],
    *,
    min_ratio: float = 0.95,
    start_slip_days: int = 7,
    check_sessions: bool = True,
    max_missing_sessions: int = 5,
) -> str | None:
    """
    None — историю можно подменять.
    Иначе возвращается причина отказа.

    Проверяет:
    - пустую историю;
    - дубликаты;
    - некорректные цены;
    - начало истории;
    - конец истории;
    - полноту торговых сессий XNYS;
    - относительное количество записей.
    """
    if not candles:
        return "empty history"

    seen: set[date] = set()

    for c in candles:
        if c.date in seen:
            return f"duplicate date {c.date}"

        seen.add(c.date)

        for name, value in (
            ("close", c.close),
            ("open", c.open),
            ("high", c.high),
            ("low", c.low),
        ):
            if not math.isfinite(value) or value <= 0:
                return f"invalid {name}={value} on {c.date}"

    if stored_closes:
        old_dates = {d for d, _ in stored_closes}

        if len(candles) < min_ratio * len(stored_closes):
            return (
                f"history looks truncated: "
                f"{len(candles)} rows vs "
                f"{len(stored_closes)} stored"
            )

        first_new = min(seen)
        last_new = max(seen)

        first_old = min(old_dates)
        last_old = max(old_dates)

        if first_new > first_old + timedelta(days=start_slip_days):
            return (
                f"history starts later than stored: "
                f"{first_new} vs {first_old}"
            )

        if last_new < last_old:
            return (
                f"history ends earlier than stored: "
                f"{last_new} vs {last_old}"
            )

    if check_sessions:
        session_problem = _validate_trading_sessions(
            seen, {d for d, _ in stored_closes}, max_missing_sessions,
        )
        if session_problem:
            return session_problem

    return None
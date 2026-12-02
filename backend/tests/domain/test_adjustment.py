from datetime import date, timedelta

import pytest
import exchange_calendars as xcals
import pandas as pd
from app.domain.adjustment import detect_adjustment_drift, validate_history
from app.domain.entities import Candle

D0 = date(2024, 1, 1)
CALENDAR = xcals.get_calendar("XNYS")


def trading_days(start: date, count: int) -> list[date]:
    """Возвращает count реальных торговых сессий NYSE."""
    end = start + timedelta(days=count * 2 + 30)

    sessions = CALENDAR.sessions_in_range(
        pd.Timestamp(start),
        pd.Timestamp(end),
    )

    return [session.date() for session in sessions[:count]]


def candle_for(day: date, price: float = 10.0) -> Candle:
    return Candle(
        "A",
        day,
        price,
        price,
        price,
        price,
        1000,
    )

def test_validate_accepts_complete_history():
    days = trading_days(date(2024, 1, 2), 100)

    candles = [candle_for(day) for day in days]
    stored = [(day, 10.0) for day in days]

    assert validate_history(candles, stored) is None


def test_validate_rejects_missing_last_20_sessions():
    days = trading_days(date(2024, 1, 2), 100)

    candles = [
        candle_for(day)
        for day in days[:-20]
    ]

    stored = [(day, 10.0) for day in days]

    result = validate_history(candles, stored)

    assert result is not None
    assert "truncated" in result or "ends earlier" in result

def test_validate_rejects_missing_internal_session():
    days = trading_days(date(2024, 1, 2), 100)

    missing_day = days[50]

    candles = [
        candle_for(day)
        for day in days
        if day != missing_day
    ]

    stored = [(day, 10.0) for day in days]

    result = validate_history(candles, stored)

    assert result is not None
    assert "missing trading sessions" in result
def test_validate_accepts_weekends_between_sessions():
    days = trading_days(date(2024, 1, 2), 30)

    candles = [candle_for(day) for day in days]
    stored = [(day, 10.0) for day in days]

    assert validate_history(candles, stored) is None
def test_validate_accepts_history_across_market_holiday():
    # 4 июля 2024 — День независимости США.
    days = [
        date(2024, 7, 3),
        date(2024, 7, 5),
    ]

    candles = [candle_for(day) for day in days]
    stored = [(day, 10.0) for day in days]

    assert validate_history(candles, stored) is None
def test_validate_rejects_history_ending_before_stored():
    days = trading_days(date(2024, 1, 2), 100)

    candles = [
        candle_for(day)
        for day in days[:-1]
    ]

    stored = [(day, 10.0) for day in days]

    result = validate_history(
        candles,
        stored,
        min_ratio=0.90,
    )

    assert result is not None
    assert "ends earlier than stored" in result
def test_validate_accepts_history_ending_after_stored():
    days = trading_days(date(2024, 1, 2), 110)

    old_days = days[:100]
    new_days = days

    candles = [candle_for(day) for day in new_days]
    stored = [(day, 10.0) for day in old_days]

    assert validate_history(candles, stored) is None    

def closes(n, scale=lambda i: 1.0):
    return [(D0 + timedelta(days=i), (100 + i * 0.3) * scale(i)) for i in range(n)]


def test_identical_series_has_no_drift():
    r = detect_adjustment_drift(closes(30), closes(32), 1e-4)
    assert r.reason() is None and r.compared > 0 and not r.drifted


def test_noise_below_epsilon_is_not_drift():
    assert detect_adjustment_drift(closes(30), closes(30, lambda i: 1 + 1e-6), 1e-4).reason() is None


def test_dividend_like_adjustment_is_detected():
    r = detect_adjustment_drift(closes(30), closes(32, lambda i: 0.996 if i < 20 else 1.0), 1e-4)
    assert r.drifted and r.max_rel_diff == pytest.approx(0.004, rel=1e-3)
    assert r.ratio_at_max == pytest.approx(0.996)


def test_split_is_detected_with_ratio_half():
    r = detect_adjustment_drift(closes(30), closes(32, lambda i: 0.5 if i < 20 else 1.0), 1e-4)
    assert r.reason() and r.ratio_at_max == pytest.approx(0.5)


def test_change_only_on_oldest_overlap_dates_is_still_detected():
    # корректировка затронула только самые старые даты окна
    r = detect_adjustment_drift(closes(30), closes(32, lambda i: 0.99 if i < 3 else 1.0), 1e-4)
    assert r.drifted and r.max_diff_date < D0 + timedelta(days=3)


def test_two_latest_fresh_dates_are_ignored():
    stored = closes(30)
    fresh = closes(30)
    fresh[-1] = (fresh[-1][0], fresh[-1][1] * 1.05)
    fresh[-2] = (fresh[-2][0], fresh[-2][1] * 1.05)
    assert detect_adjustment_drift(stored, fresh, 1e-4, ignore_latest=2).reason() is None


def test_stored_date_missing_in_fresh_is_reported():
    fresh = [x for x in closes(30) if x[0] != D0 + timedelta(days=29)]
    r = detect_adjustment_drift(closes(30), fresh, 1e-4)
    assert r.missing_dates == (D0 + timedelta(days=29),) and "missing" in r.reason()


def test_no_overlap_cannot_be_verified():
    r = detect_adjustment_drift(closes(10), [(D0 + timedelta(days=50), 1.0)], 1e-4)
    assert r.reason()


def test_zero_old_price_counts_as_drift():
    r = detect_adjustment_drift([(D0, 0.0), (D0 + timedelta(days=1), 1.0)], [(D0, 1.0), (D0 + timedelta(days=1), 1.0)], 1e-4, ignore_latest=0)
    assert r.drifted


VALIDATION_DAYS = trading_days(date(2024, 1, 2), 200)


def _c(i, price=10.0):
    return Candle(
        "A",
        VALIDATION_DAYS[i],
        price,
        price,
        price,
        price,
        1,
    )


def test_validate_rejects_empty_nan_zero_duplicates():
    assert validate_history([], [], min_ratio=0.95)
    assert validate_history([_c(0, float("nan"))], [])
    assert validate_history([_c(0, 0.0)], [])
    assert validate_history([_c(0), _c(0)], [])

def test_validate_rejects_truncated_and_late_start():
    stored_days = VALIDATION_DAYS[:100]
    stored = [(day, 10.0) for day in stored_days]

    # История усечена.
    truncated = [_c(i) for i in range(50)]
    assert validate_history(truncated, stored)

    # История начинается слишком поздно.
    late_start = [_c(i) for i in range(30, 130)]
    assert validate_history(late_start, stored)

    # Полная история с дополнительными новыми сессиями.
    complete = [_c(i) for i in range(105)]
    assert validate_history(complete, stored) is None


def test_validate_works_for_history_older_than_default_calendar_start():
    """SPY торгуется с 1993: календарь xcals по умолчанию (~20 лет) бросал DateOutOfBounds."""
    import exchange_calendars as xcals

    wide = xcals.get_calendar("XNYS", start=pd.Timestamp("1990-01-02"))
    days = [s.date() for s in wide.sessions_in_range(pd.Timestamp("1993-01-29"), pd.Timestamp("1993-06-30"))]
    assert validate_history([candle_for(d) for d in days], []) is None


def test_validate_tolerates_single_yahoo_hole_on_first_load():
    days = trading_days(date(2024, 1, 2), 100)
    candles = [candle_for(d) for d in days if d != days[50]]
    assert validate_history(candles, []) is None       # первичная загрузка: единичная дыра не блокирует фонд


def test_validate_rejects_large_hole_on_first_load():
    days = trading_days(date(2024, 1, 2), 100)
    candles = [candle_for(d) for d in days[:30] + days[60:]]   # 30 сессий подряд потеряно
    assert "missing trading sessions" in validate_history(candles, [])


def test_validate_does_not_blame_hole_that_stored_history_already_has():
    days = trading_days(date(2024, 1, 2), 100)
    holes = set(days[20:40])
    stored = [(d, 10.0) for d in days if d not in holes]
    assert validate_history([candle_for(d) for d in days if d not in holes], stored) is None


def test_validate_rejects_tail_truncated_history():
    days = trading_days(date(2024, 1, 2), 200)
    stored = [(d, 10.0) for d in days]
    assert "ends earlier" in validate_history([candle_for(d) for d in days[:-10]], stored)


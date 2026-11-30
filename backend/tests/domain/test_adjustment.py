from datetime import date, timedelta

import pytest

from app.domain.adjustment import detect_adjustment_drift, validate_history
from app.domain.entities import Candle

D0 = date(2024, 1, 1)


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


def _c(i, price=10.0):
    return Candle("A", D0 + timedelta(days=i), price, price, price, price, 1)


def test_validate_rejects_empty_nan_zero_duplicates():
    assert validate_history([], [], min_ratio=0.95)
    assert validate_history([_c(0, float("nan"))], [])
    assert validate_history([_c(0, 0.0)], [])
    assert validate_history([_c(0), _c(0)], [])


def test_validate_rejects_truncated_and_late_start():
    stored = closes(100)
    assert validate_history([_c(i) for i in range(50)], stored)               # усечена
    assert validate_history([_c(i) for i in range(30, 130)], stored)          # старт позже
    assert validate_history([_c(i) for i in range(105)], stored) is None      # норма
from datetime import date, timedelta

import pytest

from app.domain.rsi import compute_rsi_series, wilder_rsi

# Данные — пример расчёта RSI(14) из учебной таблицы StockCharts (метод Уайлдера).
# В их таблице промежуточные средние округлены, поэтому их значения отличаются
# от точного расчёта на 0.03–0.07; сверяемся с допуском 0.1.
CLOSES = [
    44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08,
    45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64,
    46.21, 46.25, 45.71, 46.45, 45.78, 45.35, 44.03, 44.18, 44.22, 44.57,
    43.42, 42.66, 43.13,
]
EXPECTED_FROM_INDEX_14 = [
    70.53, 66.32, 66.55, 69.41, 66.36, 57.97, 62.93, 63.26, 56.06, 62.38,
    54.71, 50.42, 39.99, 41.46, 41.87, 45.46, 37.30, 33.08, 37.77,
]


def test_matches_reference_values():
    assert wilder_rsi(CLOSES, 14)[14:] == pytest.approx(EXPECTED_FROM_INDEX_14, abs=0.1)


def test_first_value_matches_hand_calculation():
    # Первые 14 изменений цены: средняя прибыль и средний убыток (SMA).
    deltas = [CLOSES[i] - CLOSES[i - 1] for i in range(1, 15)]
    avg_gain = sum(d for d in deltas if d > 0) / 14
    avg_loss = -sum(d for d in deltas if d < 0) / 14
    assert avg_gain == pytest.approx(0.238571, abs=1e-6)
    assert avg_loss == pytest.approx(0.1, abs=1e-9)
    assert wilder_rsi(CLOSES, 14)[14] == pytest.approx(100 - 100 / (1 + avg_gain / avg_loss))


def test_matches_independent_pandas_implementation():
    # Wilder smoothing == EWM с alpha = 1/period, посеянный SMA первых 14 изменений.
    import pandas as pd

    s = pd.Series(CLOSES)
    delta = s.diff()
    gain = delta.clip(lower=0).copy()
    loss = (-delta.clip(upper=0)).copy()
    gain.iloc[14] = gain.iloc[1:15].mean()
    loss.iloc[14] = loss.iloc[1:15].mean()
    gain.iloc[:14] = float("nan")
    loss.iloc[:14] = float("nan")
    avg_gain = gain.iloc[14:].ewm(alpha=1 / 14, adjust=False).mean()
    avg_loss = loss.iloc[14:].ewm(alpha=1 / 14, adjust=False).mean()
    expected = 100 - 100 / (1 + avg_gain / avg_loss)

    assert wilder_rsi(CLOSES, 14)[14:] == pytest.approx(expected.tolist())


def test_result_has_same_length_and_warmup_is_none():
    rsi = wilder_rsi(CLOSES, 14)
    assert len(rsi) == len(CLOSES)
    assert all(v is None for v in rsi[:14])
    assert all(v is not None for v in rsi[14:])


def test_not_enough_data_returns_only_none():
    # Для RSI нужно минимум 15 цен.
    assert wilder_rsi(CLOSES[:14], 14) == [None] * 14
    assert wilder_rsi([], 14) == []


def test_exactly_period_plus_one_prices_gives_single_value():
    rsi = wilder_rsi(CLOSES[:15], 14)
    assert rsi[:14] == [None] * 14
    assert rsi[14] == pytest.approx(70.46, abs=0.01)


def test_only_gains_gives_100_and_only_losses_gives_0():
    assert wilder_rsi([float(i) for i in range(1, 21)], 14)[-1] == 100.0
    assert wilder_rsi([float(i) for i in range(20, 0, -1)], 14)[-1] == 0.0


def test_flat_prices_follow_tradingview_convention():
    assert wilder_rsi([10.0] * 20, 14)[-1] == 100.0


def test_values_are_within_0_100():
    prices = [100 + ((i * 37) % 11) - 5 for i in range(200)]
    for v in wilder_rsi(prices, 14):
        assert v is None or 0 <= v <= 100


def test_invalid_period():
    with pytest.raises(ValueError):
        wilder_rsi(CLOSES, 0)


def test_compute_rsi_series_sorts_by_date_and_skips_warmup():
    start = date(2024, 1, 1)
    series = [(start + timedelta(days=i), p) for i, p in enumerate(CLOSES)]
    shuffled = list(reversed(series))

    result = compute_rsi_series("SPY", shuffled, 14)

    assert [v.date for v in result] == [start + timedelta(days=i) for i in range(14, len(CLOSES))]
    assert {v.ticker for v in result} == {"SPY"}
    assert result[0].value == pytest.approx(70.46, abs=0.01)

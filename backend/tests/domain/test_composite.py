from datetime import date

import pytest

from app.domain.composite import compute_composite
from app.domain.entities import RsiValue

D1, D2, D3 = date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)


def test_composite_is_simple_mean_per_day():
    values = [
        RsiValue("A", D1, 30.0), RsiValue("B", D1, 50.0), RsiValue("C", D1, 70.0),
        RsiValue("A", D2, 10.0), RsiValue("B", D2, 20.0),
    ]
    result = compute_composite(values)

    assert [(c.date, c.value, c.constituents) for c in result] == [(D1, 50.0, 3), (D2, 15.0, 2)]


def test_days_are_sorted_and_gaps_are_not_filled():
    result = compute_composite([RsiValue("A", D3, 40.0), RsiValue("A", D1, 60.0)])
    assert [c.date for c in result] == [D1, D3]


def test_fund_without_rsi_on_a_day_does_not_affect_that_day():
    # B не торговался D2 — среднее считается только по A.
    result = compute_composite([RsiValue("A", D1, 40.0), RsiValue("B", D1, 60.0), RsiValue("A", D2, 80.0)])
    assert result[1].value == 80.0
    assert result[1].constituents == 1


def test_duplicate_ticker_on_same_day_is_counted_once():
    result = compute_composite([RsiValue("A", D1, 10.0), RsiValue("A", D1, 30.0), RsiValue("B", D1, 50.0)])
    assert result[0].constituents == 2
    assert result[0].value == pytest.approx(40.0)  # (30 + 50) / 2, а не (10 + 30 + 50) / 3


def test_empty_input():
    assert compute_composite([]) == []

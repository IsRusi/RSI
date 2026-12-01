
import pytest

from app.domain.classification import build_etf


@pytest.mark.parametrize(
    ("ticker", "name", "holds_us_equities", "leveraged", "expected"),
    [
        ("SPY", "SPDR S&P 500 ETF Trust", True, False, True),
        ("SQQQ", "ProShares UltraPro Short QQQ", False, True, False),
        ("VIXY", "ProShares VIX Short-Term Futures ETF", False, False, False),
        ("KXI", "iShares Global Consumer Staples ETF", False, False, False),
        ("IHI", "iShares U.S. Medical Devices ETF", True, False, True),
        ("SH", "ProShares Short S&P500", False, False, False),
    ],
)
def test_build_etf_classification(
    ticker,
    name,
    holds_us_equities,
    leveraged,
    expected,
):
    etf = build_etf(
        ticker,
        name,
        holds_us_equities=holds_us_equities,
        leveraged=leveraged,
    )

    assert etf.is_us_equity is holds_us_equities
    assert etf.is_leveraged is leveraged
    assert etf.in_composite is expected


def test_build_etf_normalizes_ticker_and_name():
    etf = build_etf(
        " spy ",
        " SPDR S&P 500 ETF Trust ",
        holds_us_equities=True,
        leveraged=False,
    )

    assert etf.ticker == "SPY"
    assert etf.name == "SPDR S&P 500 ETF Trust"


def test_in_composite_requires_us_equity_and_no_leverage():
    assert build_etf(
        "A",
        "Example",
        holds_us_equities=True,
        leveraged=False,
    ).in_composite

    assert not build_etf(
        "B",
        "Example",
        holds_us_equities=True,
        leveraged=True,
    ).in_composite

    assert not build_etf(
        "C",
        "Example",
        holds_us_equities=False,
        leveraged=False,
    ).in_composite

    assert not build_etf(
        "D",
        "Example",
        holds_us_equities=False,
        leveraged=True,
    ).in_composite


def test_build_etf_requires_explicit_classification_flags():
    with pytest.raises(TypeError):
        build_etf("SPY", "SPDR S&P 500 ETF Trust")

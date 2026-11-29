import pytest

from app.domain.classification import build_etf, looks_leveraged, looks_like_non_us_equity


@pytest.mark.parametrize("name", [
    "ProShares UltraPro QQQ", "Direxion Daily S&P 500 Bull 3X Shares",
    "ProShares UltraShort S&P500", "Some Inverse Fund", "2x Leveraged Nasdaq",
])
def test_leveraged_names(name):
    assert looks_leveraged(name)


@pytest.mark.parametrize("name", ["SPDR S&P 500 ETF Trust", "Invesco QQQ Trust", "Vanguard Growth ETF"])
def test_plain_names_not_leveraged(name):
    assert not looks_leveraged(name)


@pytest.mark.parametrize("name", [
    "iShares Core U.S. Aggregate Bond ETF", "SPDR Gold Shares", "iShares MSCI Emerging Markets ETF",
])
def test_non_us_equity_names(name):
    assert looks_like_non_us_equity(name)


def test_goldman_sachs_equity_fund_is_not_mistaken_for_gold():
    assert not looks_like_non_us_equity("Goldman Sachs ActiveBeta U.S. Large Cap Equity ETF")


def test_explicit_flags_override_heuristics():
    etf = build_etf("xyz", "Gold Miners Bull Fund", holds_us_equities=True, leveraged=False)
    assert etf.ticker == "XYZ"
    assert etf.in_composite


def test_in_composite_requires_us_equity_and_no_leverage():
    assert build_etf("A", "x", holds_us_equities=True, leveraged=False).in_composite
    assert not build_etf("A", "x", holds_us_equities=True, leveraged=True).in_composite
    assert not build_etf("A", "x", holds_us_equities=False, leveraged=False).in_composite

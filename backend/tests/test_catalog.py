import json
from pathlib import Path

import httpx

from app.infrastructure.providers.midex_catalog import MidexCatalogProvider


SEED = Path(__file__).resolve().parent.parent / "data" / "etf_catalog.json"

def test_seed_json_loads_with_flags():
    """Проверяем загрузку локального JSON-каталога и классификацию ETF."""
    assert SEED.exists()

    with SEED.open(encoding="utf-8") as file:
        payload = json.load(file)

    assert isinstance(payload, (list, dict))

    items = payload if isinstance(payload, list) else payload["items"]

    # Проверяем наличие обязательных флагов в каждой записи.
    for item in items:
        assert isinstance(item["holds_us_equities"], bool)
        assert isinstance(item["leveraged"], bool)

    etfs = {
        etf.ticker: etf
        for etf in MidexCatalogProvider(None, SEED).fetch_etfs()
    }

    assert len(etfs) > 50

    expected_tickers = {
        "VIXY", "IHI", "XLY", "KIE", "XLP",
        "KXI", "BBH", "IXJ", "XLV", "XLC", "JETS",
    }

    assert expected_tickers.issubset(etfs)

    # Проверяем конкретную классификацию.
    assert  etfs["VIXY"].in_composite
    assert  etfs["KXI"].in_composite
    assert  etfs["IXJ"].in_composite

    assert etfs["IHI"].in_composite
    assert etfs["XLY"].in_composite
    assert etfs["KIE"].in_composite

def test_remote_json_with_explicit_flags_and_dedupe(monkeypatch):
    """Проверяем чтение удалённого JSON, явные флаги и удаление дубликатов."""
    payload = {
        "items": [
            {
                "symbol": "spy",
                "name": "SPDR S&P 500 ETF Trust",
                "holds_us_equities": True,
                "leveraged": False,
            },
            {
                "ticker": "SPY",
                "name": "duplicate",
                "holds_us_equities": False,
                "leveraged": True,
            },
            {
                "ticker": "SQQQ",
                "name": "ProShares UltraPro Short QQQ",
                "holds_us_equities": False,
                "leveraged": True,
            },
            {
                "ticker": "TLT",
                "name": "iShares 20+ Year Treasury Bond ETF",
                "holds_us_equities": False,
                "leveraged": False,
            },
            {
                "name": "no ticker",
                "holds_us_equities": True,
                "leveraged": False,
            },
        ]
    }

    monkeypatch.setattr(
        httpx,
        "get",
        lambda *args, **kwargs: httpx.Response(
            200,
            json=payload,
            request=httpx.Request("GET", "http://x"),
        ),
    )

    etfs = {
        etf.ticker: etf
        for etf in MidexCatalogProvider("http://x", SEED).fetch_etfs()
    }

    assert set(etfs) == {"SPY", "SQQQ", "TLT"}

    # Первый SPY сохраняется, дубликат игнорируется.
    assert etfs["SPY"].name == "SPDR S&P 500 ETF Trust"
    assert etfs["SPY"].is_us_equity is True
    assert etfs["SPY"].is_leveraged is False
    assert etfs["SPY"].in_composite is True

    # Инверсный фонд с плечом исключается.
    assert etfs["SQQQ"].is_us_equity is False
    assert etfs["SQQQ"].is_leveraged is True
    assert etfs["SQQQ"].in_composite is False

    # Облигационный фонд исключается.
    assert etfs["TLT"].is_us_equity is False
    assert etfs["TLT"].is_leveraged is False
    assert etfs["TLT"].in_composite is False

def test_explicit_catalog_flags_take_priority_over_heuristics(monkeypatch):
    """Явные флаги каталога должны иметь приоритет над названием."""
    payload = {
        "items": [
            {
                "ticker": "TEST1",
                "name": "UltraPro Short Example",
                "holds_us_equities": True,
                "leveraged": False,
            },
            {
                "ticker": "TEST2",
                "name": "Example US Equity ETF",
                "holds_us_equities": False,
                "leveraged": True,
            },
        ]
    }

    monkeypatch.setattr(
        httpx,
        "get",
        lambda *args, **kwargs: httpx.Response(
            200,
            json=payload,
            request=httpx.Request("GET", "http://x"),
        ),
    )

    etfs = {
        etf.ticker: etf
        for etf in MidexCatalogProvider("http://x", SEED).fetch_etfs()
    }

    # Несмотря на слова UltraPro и Short, явный leveraged=False важнее.
    assert etfs["TEST1"].is_us_equity
    assert not etfs["TEST1"].is_leveraged
    assert etfs["TEST1"].in_composite

    # Явные флаги также могут переопределять классификацию по названию.
    assert not etfs["TEST2"].is_us_equity
    assert etfs["TEST2"].is_leveraged
    assert not etfs["TEST2"].in_composite


def test_falls_back_to_seed_json_when_remote_fails(monkeypatch):
    """При недоступности удалённого каталога загружается локальный JSON."""

    def fail(*args, **kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "get", fail)

    etfs = MidexCatalogProvider("http://x", SEED).fetch_etfs()

    assert any(etf.ticker == "SPY" for etf in etfs)

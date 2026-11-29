import json
from pathlib import Path

import httpx

from app.infrastructure.providers.midex_catalog import MidexCatalogProvider

SEED = Path(__file__).resolve().parent.parent / "data" / "etf_catalog.json"


def test_seed_csv_loads_with_flags():
    etfs = {e.ticker: e for e in MidexCatalogProvider(None, SEED).fetch_etfs()}
    assert len(etfs) > 50
    assert etfs["SPY"].in_composite
    assert not etfs["TQQQ"].in_composite  # плечо
    assert not etfs["AGG"].in_composite   # не акции США
    assert "AGG" in etfs                  # но в таблицу попадает


def test_remote_json_with_heuristics_and_dedupe(monkeypatch):
    payload = {"items": [
        {"symbol": "spy", "name": "SPDR S&P 500 ETF Trust"},
        {"ticker": "SPY", "name": "duplicate"},
        {"ticker": "SQQQ", "name": "ProShares UltraPro Short QQQ"},
        {"ticker": "TLT", "name": "iShares 20+ Year Treasury Bond ETF"},
        {"name": "no ticker"},
    ]}
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(200, json=payload, request=httpx.Request("GET", "http://x")))

    etfs = {e.ticker: e for e in MidexCatalogProvider("http://x", SEED).fetch_etfs()}

    assert set(etfs) == {"SPY", "SQQQ", "TLT"}
    assert etfs["SPY"].in_composite
    assert etfs["SQQQ"].is_leveraged
    assert not etfs["TLT"].is_us_equity


def test_falls_back_to_csv_when_remote_fails(monkeypatch):
    def fail(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(httpx, "get", fail)
    assert any(e.ticker == "SPY" for e in MidexCatalogProvider("http://x", SEED).fetch_etfs())

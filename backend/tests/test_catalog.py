
"""Тесты адаптера каталога ETF MIDEX без обращения к сети."""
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

    etfs = {
        etf.ticker: etf
        for etf in MidexCatalogProvider(None, SEED).fetch_etfs()
    }

    # Проверяем, что каталог загружен.
    assert len(etfs) > 50

    # Проверяем ожидаемый набор тикеров из текущего seed.
    assert {"ZSL", "SQQQ", "VIXY", "QID", "SPXU", "PSQ"}.issubset(etfs)

    # Проверяем классификацию фондов.
    assert etfs["SQQQ"].is_us_equity
    assert etfs["SQQQ"].is_leveraged
    assert not etfs["SQQQ"].in_composite

    assert etfs["ZSL"].is_leveraged
    assert not etfs["ZSL"].is_us_equity
    assert not etfs["ZSL"].in_composite

    assert etfs["VIXY"].is_leveraged
    assert not etfs["VIXY"].is_us_equity
    assert not etfs["VIXY"].in_composite

    assert etfs["QID"].is_us_equity
    assert etfs["QID"].is_leveraged
    assert not etfs["QID"].in_composite

    assert etfs["SPXU"].is_us_equity
    assert etfs["SPXU"].is_leveraged
    assert not etfs["SPXU"].in_composite

    assert etfs["PSQ"].is_us_equity
    assert etfs["PSQ"].is_leveraged
    assert not etfs["PSQ"].in_composite



def test_remote_json_with_heuristics_and_dedupe(monkeypatch):
    """Проверяем чтение удалённого JSON, эвристики и удаление дубликатов."""
    payload = {
        "items": [
            {"symbol": "spy", "name": "SPDR S&P 500 ETF Trust"},
            {"ticker": "SPY", "name": "duplicate"},
            {"ticker": "SQQQ", "name": "ProShares UltraPro Short QQQ"},
            {"ticker": "TLT", "name": "iShares 20+ Year Treasury Bond ETF"},
            {"name": "no ticker"},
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

    # SPY: обычный американский фонд.
    assert etfs["SPY"].is_us_equity
    assert not etfs["SPY"].is_leveraged
    assert etfs["SPY"].in_composite

    # SQQQ: американский фонд с обратным плечом.
    assert etfs["SQQQ"].is_us_equity
    assert etfs["SQQQ"].is_leveraged
    assert not etfs["SQQQ"].in_composite

    # TLT: облигационный фонд.
    assert not etfs["TLT"].is_us_equity
    assert not etfs["TLT"].is_leveraged
    assert not etfs["TLT"].in_composite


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

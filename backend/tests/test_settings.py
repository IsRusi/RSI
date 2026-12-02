"""Настройки: каждая переменная описана в .env.example, значения валидируются и доходят до компонентов."""
import dataclasses
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import container
from app.application.use_cases.refresh_market_data import RefreshPolicy
from app.config import Settings
from app.domain.entities import Candle

ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"
_KEY = re.compile(r"^(#\s*)?([A-Z][A-Z0-9_]*)=", re.MULTILINE)
COMPOSE_ONLY_PREFIX = "POSTGRES_"          # читает docker compose, а не приложение


def _example_keys():
    commented, active = set(), set()
    for hashes, name in _KEY.findall(ENV_EXAMPLE.read_text(encoding="utf-8")):
        (commented if hashes else active).add(name)
    return commented, active


def test_every_setting_is_documented_in_env_example():
    commented, active = _example_keys()
    missing = {name.upper() for name in Settings.model_fields} - commented - active
    assert not missing, f"не описаны в .env.example: {sorted(missing)}"


def test_env_example_contains_no_unknown_variables():
    _, active = _example_keys()
    known = {name.upper() for name in Settings.model_fields}
    unknown = {k for k in active if not k.startswith(COMPOSE_ONLY_PREFIX)} - known
    assert not unknown, f"в .env.example есть переменные, которых нет в Settings (опечатка?): {sorted(unknown)}"


def test_env_example_values_pass_validation():
    settings = Settings(_env_file=ENV_EXAMPLE)
    assert settings.yf_retries == 3 and settings.cors_origins == ["*"] and settings.log_level == "INFO"


def test_settings_defaults_match_refresh_policy_defaults():
    """Два источника значений по умолчанию не должны разойтись."""
    for field in dataclasses.fields(RefreshPolicy):
        assert field.name in Settings.model_fields, f"{field.name} есть в RefreshPolicy, но не в Settings"
        assert Settings.model_fields[field.name].default == field.default, field.name


@pytest.mark.parametrize("override", [
    {"yf_retries": 0},                 # 0 попыток = «ничего не скачивать» без ошибки
    {"batch_size": 0},
    {"refresh_days": 0},
    {"history_min_ratio": 1.5},
    {"schedule_hour": 24},
    {"composite_chunk_days": 0},
    {"db_pool_size": 0},
    {"log_level": "loud"},
])
def test_invalid_values_are_rejected(override):
    with pytest.raises(ValidationError):
        Settings(**override)


def test_log_level_is_normalized():
    assert Settings(log_level="debug").log_level == "DEBUG"


def test_settings_reach_refresh_use_case_and_providers(monkeypatch):
    import app.infrastructure.providers.yfinance_prices as yf_mod

    tz_dirs = []
    monkeypatch.setattr(yf_mod.yf, "set_tz_cache_location", tz_dirs.append)
    uc = container.build_refresh_use_case(Settings(
        yf_retries=7, yf_backoff_seconds=1.5, yf_timeout_seconds=42, yf_threads=False, yf_tz_cache_dir="/tmp/x",
        catalog_timeout_seconds=9, advisory_lock_key=555, settlement_grace_minutes=3, composite_chunk_days=30,
        cap_grace_days=2, max_missing_sessions=1, validate_sessions=False,
    ))
    prices, catalog, policy = uc._prices, uc._catalog, uc._policy
    assert (prices._retries, prices._backoff, prices._timeout, prices._threads) == (7, 1.5, 42, False)
    assert tz_dirs == ["/tmp/x"]
    assert catalog._timeout == 9
    assert uc._lock._key == 555
    assert (policy.settlement_grace_minutes, policy.composite_chunk_days, policy.cap_grace_days) == (3, 30, 2)
    assert (policy.max_missing_sessions, policy.validate_sessions) == (1, False)


def test_db_pool_settings_reach_engine(monkeypatch):
    monkeypatch.setattr(container, "get_settings", lambda: Settings(
        db_pool_size=3, db_max_overflow=4, db_pool_recycle_seconds=1800, db_pool_pre_ping=False))
    container.get_engine.cache_clear()
    try:
        pool = container.get_engine().pool
        assert (pool.size(), pool._max_overflow, pool._recycle, pool._pre_ping) == (3, 4, 1800, False)
    finally:
        container.get_engine.cache_clear()


def test_yfinance_download_receives_timeout_and_threads(monkeypatch):
    import app.infrastructure.providers.yfinance_prices as yf_mod

    monkeypatch.setattr(yf_mod.yf, "set_tz_cache_location", lambda d: None)
    seen = {}
    monkeypatch.setattr(yf_mod.yf, "download", lambda tickers, **kw: seen.update(kw))
    provider = yf_mod.YFinancePriceProvider(retries=1, backoff_seconds=0, sleep=lambda s: None,
                                            timeout_seconds=42, threads=False)
    assert provider._download(["AAA"], None) is None
    assert seen["timeout"] == 42 and seen["threads"] is False and seen["auto_adjust"] is True


def test_scheduler_uses_configured_days_and_misfire_grace(monkeypatch):
    import app.infrastructure.scheduler as sched

    captured = {}

    class FakeScheduler:
        def __init__(self, timezone=None): ...
        def add_job(self, func, trigger, **kw): captured.update(kw, trigger=trigger)
        def start(self): ...

    monkeypatch.setattr(sched, "BlockingScheduler", FakeScheduler)
    sched.run_scheduler(Settings(schedule_days_of_week="mon,wed", scheduler_misfire_grace_seconds=99,
                                 schedule_hour=7, schedule_minute=5), use_case=None)
    fields = {f.name: str(f) for f in captured["trigger"].fields}
    assert captured["misfire_grace_time"] == 99
    assert (fields["day_of_week"], fields["hour"], fields["minute"]) == ("mon,wed", "7", "5")


def test_use_case_applies_configured_settlement_grace():
    """Сегодняшняя свеча в 16:05 NY: с запасом 15 мин она неполная, с нулевым — окончательная."""
    from tests.application.fakes import FakeCatalog, FakePrices, FakeStore, FakeUnitOfWork
    from app.application.use_cases.refresh_market_data import RefreshMarketData

    now = datetime(2024, 7, 10, 20, 5, tzinfo=timezone.utc)          # 16:05 по Нью-Йорку (EDT)
    candle = Candle("A", now.date(), 1, 1, 1, 1, 1)

    def complete_with(minutes):
        uc = RefreshMarketData(FakeCatalog([]), FakePrices({}), lambda: FakeUnitOfWork(FakeStore()), lambda: now,
                               policy=RefreshPolicy(settlement_grace_minutes=minutes))
        return uc._complete([candle], now)

    assert complete_with(15) == [] and complete_with(0) == [candle]

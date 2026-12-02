"""Composition root: единственное место, где слои собираются вместе."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache

from app.application.use_cases.queries import GetCompositeSeries, GetIngestionStatus, ListEtfRsi
from app.application.use_cases.refresh_market_data import RefreshMarketData
from app.config import Settings, get_settings
from app.infrastructure.db.session import make_engine, make_session_factory
from app.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from app.infrastructure.providers.midex_catalog import MidexCatalogProvider
from app.infrastructure.providers.yfinance_prices import YFinancePriceProvider

from app.application.use_cases.refresh_market_data import RefreshMarketData, RefreshPolicy
from app.infrastructure.db.advisory_lock import PostgresAdvisoryLock

@lru_cache
def get_engine():
    s = get_settings()
    return make_engine(
        s.database_url,
        pool_size=s.db_pool_size,
        max_overflow=s.db_max_overflow,
        pool_recycle=s.db_pool_recycle_seconds,
        pool_pre_ping=s.db_pool_pre_ping,
    )


def uow_factory() -> SqlAlchemyUnitOfWork:
    return SqlAlchemyUnitOfWork(make_session_factory(get_engine()))


def build_refresh_use_case(settings: Settings | None = None) -> RefreshMarketData:
    s = settings or get_settings()
    return RefreshMarketData(
        catalog=MidexCatalogProvider(s.catalog_url, s.catalog_file, timeout=s.catalog_timeout_seconds),
        prices=YFinancePriceProvider(
            retries=s.yf_retries,
            backoff_seconds=s.yf_backoff_seconds,
            timeout_seconds=s.yf_timeout_seconds,
            threads=s.yf_threads,
            tz_cache_dir=s.yf_tz_cache_dir,
        ),
        uow_factory=uow_factory,
        clock=lambda: datetime.now(timezone.utc),
        rsi_period=s.rsi_period,
        batch_size=s.batch_size,
        policy=RefreshPolicy(
            refresh_days=s.refresh_days,
            window_safety_days=s.window_safety_days,
            stale_full_reload_days=s.stale_full_reload_days,
            inactive_after_days=s.inactive_after_days,
            drift_epsilon=s.drift_epsilon,
            drift_ignore_latest=s.drift_ignore_latest,
            history_min_ratio=s.history_min_ratio,
            history_start_slip_days=s.history_start_slip_days,
            validate_sessions=s.validate_sessions,
            max_missing_sessions=s.max_missing_sessions,
            cap_grace_days=s.cap_grace_days,
            batch_pause_seconds=s.batch_pause_seconds,
            settlement_grace_minutes=s.settlement_grace_minutes,
            composite_chunk_days=s.composite_chunk_days,
        ),
        lock=PostgresAdvisoryLock(get_engine(), key=s.advisory_lock_key),
    )


def build_composite_query() -> GetCompositeSeries:
    return GetCompositeSeries(uow_factory)


def build_etf_table_query() -> ListEtfRsi:
    return ListEtfRsi(uow_factory)


def build_status_query() -> GetIngestionStatus:
    return GetIngestionStatus(uow_factory)

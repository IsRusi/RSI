"""Composition root: единственное место, где слои собираются вместе."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache

from app.application.use_cases.queries import GetCompositeSeries, ListEtfRsi
from app.application.use_cases.refresh_market_data import RefreshMarketData
from app.config import Settings, get_settings
from app.infrastructure.db.session import make_engine, make_session_factory
from app.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from app.infrastructure.providers.midex_catalog import MidexCatalogProvider
from app.infrastructure.providers.yfinance_prices import YFinancePriceProvider


@lru_cache
def get_engine():
    return make_engine(get_settings().database_url)


def uow_factory() -> SqlAlchemyUnitOfWork:
    return SqlAlchemyUnitOfWork(make_session_factory(get_engine()))


def build_refresh_use_case(settings: Settings | None = None) -> RefreshMarketData:
    s = settings or get_settings()
    return RefreshMarketData(
        catalog=MidexCatalogProvider(s.catalog_url, s.catalog_file),
        prices=YFinancePriceProvider(),
        uow_factory=uow_factory,
        clock=lambda: datetime.now(timezone.utc),
        rsi_period=s.rsi_period,
        batch_size=s.batch_size,
        refresh_days=s.refresh_days,
    )


def build_composite_query() -> GetCompositeSeries:
    return GetCompositeSeries(uow_factory)


def build_etf_table_query() -> ListEtfRsi:
    return ListEtfRsi(uow_factory)

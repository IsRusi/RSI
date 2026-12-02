import os
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.application.use_cases.queries import GetCompositeSeries, GetIngestionStatus, ListEtfRsi
from app.application.use_cases.refresh_market_data import RefreshMarketData, RefreshPolicy
from app.container import build_composite_query, build_etf_table_query, build_status_query
from app.domain.entities import Candle, Etf
from app.infrastructure.db.models import Base
from app.infrastructure.db.session import init_db, make_engine, make_session_factory
from app.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from app.main import create_app
from tests.application.fakes import FakeCatalog, FakePrices

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL не задан")
if URL:  # тесты делают drop_all: не допускаем запуск на боевой базе
    assert URL.rsplit("/", 1)[-1].split("?")[0].endswith("_test"), "TEST_DATABASE_URL должен указывать на БД *_test"

@pytest.fixture()
def client():
    engine = make_engine(URL)
    Base.metadata.drop_all(engine)
    init_db(engine)
    factory = make_session_factory(engine)
    uow_factory = lambda: SqlAlchemyUnitOfWork(factory)

    def series(t):
        return [Candle(t, date(2024, 1, 1) + timedelta(days=i), 1, 1, 1, 100 + (i % 7) * 2.0 + i * 0.2, 1) for i in range(60)]

    etfs = [Etf("AAA", "Alpha ETF", True, False), Etf("BBB", "Beta ETF", True, False), Etf("NODATA", "Empty", True, False)]
    RefreshMarketData(
        FakeCatalog(etfs), FakePrices({"AAA": series("AAA"), "BBB": series("BBB")}), uow_factory,
        lambda: datetime(2024, 6, 1, 22, 0, tzinfo=timezone.utc),
        policy=RefreshPolicy(validate_sessions=False),   # синтетика по календарным дням
    ).execute(full=True)

    app = create_app()
    app.dependency_overrides[build_composite_query] = lambda: GetCompositeSeries(uow_factory)
    app.dependency_overrides[build_etf_table_query] = lambda: ListEtfRsi(uow_factory)
    app.dependency_overrides[build_status_query] = lambda: GetIngestionStatus(uow_factory)
    yield TestClient(app)
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_composite_endpoint(client):
    body = client.get("/api/composite-rsi", params={"period": "max"}).json()
    assert body["period"] == "max"
    assert (body["oversold_level"], body["overbought_level"], body["scale_min"], body["scale_max"]) == (20, 80, 0, 100)
    assert len(body["points"]) == 60 - 14
    assert all(0 <= p["value"] <= 100 and p["constituents"] == 2 for p in body["points"])


def test_composite_default_period_is_one_year_and_validates_input(client):
    assert client.get("/api/composite-rsi").json()["period"] == "1y"
    assert client.get("/api/composite-rsi", params={"period": "10y"}).status_code == 422


def test_etf_table_endpoint_excludes_funds_without_rsi(client):
    body = client.get("/api/etfs").json()
    assert [i["ticker"] for i in body["items"]] == ["AAA", "BBB"]
    assert body["as_of"] == "2024-02-29"
    assert set(body["items"][0]) == {"ticker", "name", "rsi", "as_of"}


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_status_endpoint_reports_last_run_and_composite_state(client):
    body = client.get("/api/status").json()
    assert isinstance(body["last_run_ok"], bool)            # итог запуска сохранён в ingestion_runs (JSON в PG)
    assert body["last_run_finished_at"] is not None
    assert body["composite_latest_date"] is not None
    assert body["composite_pending_since"] is None          # непересчитанного хвоста нет
    assert isinstance(body["failed"], dict) and isinstance(body["excluded_stale"], list)


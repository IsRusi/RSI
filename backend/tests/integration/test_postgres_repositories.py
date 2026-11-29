"""Интеграционные тесты на настоящем PostgreSQL.

Запуск: TEST_DATABASE_URL=postgresql+psycopg://rsi:rsi@localhost:5432/rsi_test pytest tests/integration
Без переменной окружения тесты пропускаются.
"""
import os
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, text

from app.application.use_cases.queries import GetCompositeSeries, ListEtfRsi, Period
from app.application.use_cases.refresh_market_data import RefreshMarketData
from app.domain.entities import Candle, Etf
from app.infrastructure.db.models import Base, CandleModel, CompositeRsiModel, EtfRsiModel
from app.infrastructure.db.session import init_db, make_engine, make_session_factory
from app.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from tests.application.fakes import FakeCatalog, FakePrices

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL не задан")


@pytest.fixture()
def engine():
    engine = make_engine(URL)
    Base.metadata.drop_all(engine)
    init_db(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


def candles(ticker, days, first=date(2024, 1, 1)):
    out = []
    for i in range(days):
        p = 100 + (i % 5) * 1.3 + i * 0.1
        out.append(Candle(ticker, first + timedelta(days=i), p, p, p, p, 10 + i))
    return out


def test_full_pipeline_on_postgres_is_idempotent(engine):
    factory = make_session_factory(engine)
    uow_factory = lambda: SqlAlchemyUnitOfWork(factory)
    etfs = [
        Etf("AAA", "US fund", True, False), Etf("BBB", "US fund 2", True, False),
        Etf("LLL", "Leveraged", True, True), Etf("NEW", "No history", True, False),
    ]
    prices = FakePrices({t: candles(t, 40) for t in ("AAA", "BBB", "LLL")})
    now = datetime(2024, 3, 1, 22, 0, tzinfo=timezone.utc)
    use_case = RefreshMarketData(FakeCatalog(etfs), prices, uow_factory, lambda: now)

    use_case.execute(full=True)

    def counts():
        with engine.connect() as c:
            return tuple(c.scalar(select(func.count()).select_from(m)) for m in (CandleModel, EtfRsiModel, CompositeRsiModel))

    first = counts()
    assert first == (120, 3 * 26, 26)  # 40 свечей -> 26 значений RSI(14) на фонд

    use_case.execute(full=True)
    use_case.execute(full=False)
    assert counts() == first  # дублей нет

    # Композит: только AAA и BBB; LLL (плечо) и NEW (нет данных) не входят.
    with engine.connect() as c:
        assert c.scalar(select(func.max(CompositeRsiModel.constituents))) == 2

    table = ListEtfRsi(uow_factory).execute()
    assert [r.ticker for r in table.items] == ["AAA", "BBB", "LLL"]  # NEW исключён
    assert all(r.as_of == date(2024, 2, 9) for r in table.items)

    series = GetCompositeSeries(uow_factory).execute(Period.MAX)
    assert len(series.points) == 26


def test_upsert_overwrites_changed_values(engine):
    factory = make_session_factory(engine)
    with SqlAlchemyUnitOfWork(factory) as uow:
        uow.etfs.upsert_many([Etf("AAA", "Old name", True, False)])
        uow.candles.upsert_many([Candle("AAA", date(2024, 1, 2), 1, 1, 1, 1.0, 5)])
        uow.commit()
    with SqlAlchemyUnitOfWork(factory) as uow:
        uow.etfs.upsert_many([Etf("AAA", "New name", True, True)])
        uow.candles.upsert_many([Candle("AAA", date(2024, 1, 2), 2, 2, 2, 2.5, 9)])
        uow.commit()
    with engine.connect() as c:
        assert c.execute(text("select name, is_leveraged from etfs")).one() == ("New name", True)
        assert c.execute(text("select close, volume from candles")).one() == (2.5, 9)

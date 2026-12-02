from datetime import date, datetime, timedelta, timezone

import pytest

import exchange_calendars as xcals
import pandas as pd

from app.application.use_cases.queries import GetCompositeSeries, ListEtfRsi, Period
from app.application.use_cases.refresh_market_data import RefreshMarketData, RefreshPolicy
from app.domain.entities import Candle, Etf
from tests.application.fakes import FakeCatalog, FakePrices, FakeStore, FakeUnitOfWork

FIRST_DAY = date(2024, 1, 1)
# 17:00 в Нью-Йорке (UTC-5 зимой): сессия 15 февраля уже закрыта, все тестовые свечи в прошлом.
NOW = datetime(2024, 2, 15, 22, 0, tzinfo=timezone.utc)

def test_rejected_history_preserves_existing_candles_and_rsi():
    calendar = xcals.get_calendar("XNYS")

    sessions = calendar.sessions_in_range(
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-03-01"),
    )

    days = [session.date() for session in sessions[:30]]

    original = [
        Candle(
            "AAA",
            day,
            100 + i,
            100 + i,
            100 + i,
            100 + i,
            1000,
        )
        for i, day in enumerate(days)
    ]

    use_case, store, _ = build(
        [US],
        {"AAA": original},
        rsi_period=5,
        policy=RefreshPolicy(batch_pause_seconds=0),   # проверка сессий XNYS включена
    )

    # Первоначальная загрузка корректной истории.
    first_report = use_case.execute(full=True)

    assert not first_report.failed
    assert len(store.candles) == 30
    assert store.rsi

    # Сохраняем исходное состояние БД.
    old_candles = dict(store.candles)
    old_rsi = dict(store.rsi)
    old_composite = dict(store.composite)

    # Удаляем одну торговую сессию из середины истории.
    missing_day = days[15]

    incomplete = [
        candle
        for candle in original
        if candle.date != missing_day
    ]

    # Запускаем повторную полную загрузку.
    second_use_case, _, _ = build(
        [US],
        {"AAA": incomplete},
        store=store,
        rsi_period=5,
        policy=RefreshPolicy(batch_pause_seconds=0),   # проверка сессий XNYS включена
    )

    report = second_use_case.execute(full=True)

    # История должна быть отклонена.
    assert "AAA" in report.failed
    assert "missing trading sessions" in report.failed["AAA"]

    # Старые свечи не изменились.
    assert store.candles == old_candles

    # Старые RSI не изменились.
    assert store.rsi == old_rsi

    # Композит тоже не изменился.
    assert store.composite == old_composite

def make_candles(ticker: str, days: int, step: float = 1.0, start_price: float = 100.0, first_day=FIRST_DAY):
    out = []
    for i in range(days):
        price = start_price + (step if i % 3 else -step) * i * 0.1 + i * 0.05
        out.append(Candle(ticker, first_day + timedelta(days=i), price, price, price, price, 1000))
    return out


def build(etfs, prices_data, store=None, now=NOW, **kwargs):
    store = store or FakeStore()
    prices = FakePrices(prices_data)
    # Синтетика по календарным дням не проходит проверку XNYS — по умолчанию она выключена;
    # тесты на реальных сессиях передают свою policy.
    kwargs.setdefault("policy", RefreshPolicy(batch_pause_seconds=0, validate_sessions=False))
    use_case = RefreshMarketData(
        FakeCatalog(etfs), prices, lambda: FakeUnitOfWork(store), lambda: now, **kwargs
    )
    return use_case, store, prices


US = Etf("AAA", "US fund", True, False)
US2 = Etf("BBB", "Another US fund", True, False)
LEV = Etf("LLL", "Leveraged fund", True, True)
BOND = Etf("BND", "Bond fund", False, False)


def test_full_load_computes_rsi_and_composite_only_for_us_unleveraged():
    data = {t.ticker: make_candles(t.ticker, 9) for t in (US, US2, LEV, BOND)}
    # 9 свечей — мало для RSI; берём период 5, чтобы тест был коротким.
    use_case, store, _ = build([US, US2, LEV, BOND], data, rsi_period=5)

    report = use_case.execute(full=True)

    assert report.etfs_with_rsi == 4
    assert {t for t, _ in store.rsi} == {"AAA", "BBB", "LLL", "BND"}
    day = FIRST_DAY + timedelta(days=8)
    assert store.composite[day].constituents == 2  # без LLL (плечо) и BND (не акции)
    expected = (store.rsi[("AAA", day)].value + store.rsi[("BBB", day)].value) / 2
    assert store.composite[day].value == pytest.approx(expected)


def test_etf_without_enough_history_is_excluded_from_table():
    data = {"AAA": make_candles("AAA", 30), "BBB": make_candles("BBB", 5)}  # у BBB нет 15 цен
    use_case, store, _ = build([US, US2], data)

    report = use_case.execute(full=True)

    assert report.etfs_without_data == ["BBB"]
    table = ListEtfRsi(lambda: FakeUnitOfWork(store)).execute()
    assert [r.ticker for r in table.items] == ["AAA"]


def test_etf_with_no_data_at_all_is_excluded():
    use_case, store, _ = build([US, US2], {"AAA": make_candles("AAA", 30)})
    report = use_case.execute(full=True)
    assert report.etfs_without_data == ["BBB"]
    assert not any(t == "BBB" for t, _ in store.rsi)


def test_rerun_is_idempotent_no_duplicates():
    data = {"AAA": make_candles("AAA", 30), "BBB": make_candles("BBB", 30, step=2)}
    use_case, store, _ = build([US, US2], data)

    use_case.execute(full=True)
    snapshot = (dict(store.candles), dict(store.rsi), dict(store.composite))
    use_case.execute(full=False)
    use_case.execute(full=False)

    assert (store.candles, store.rsi, store.composite) == snapshot


def test_incomplete_todays_candle_is_not_saved():
    # Среда 10:00 в Нью-Йорке: свеча за 10 января ещё формируется.
    morning = datetime(2024, 1, 10, 15, 0, tzinfo=timezone.utc)
    data = {"AAA": make_candles("AAA", 10, first_day=date(2024, 1, 1))}  # последняя свеча — 10 января
    use_case, store, _ = build([US], data, now=morning, rsi_period=3)

    use_case.execute(full=True)

    assert max(d for _, d in store.candles) == date(2024, 1, 9)


def test_incremental_run_adds_new_day_and_updates_composite():
    data = {"AAA": make_candles("AAA", 30)}
    store = FakeStore()
    day29 = FIRST_DAY + timedelta(days=29)
    first_run = datetime(2024, 1, 30, 22, 0, tzinfo=timezone.utc)
    use_case, store, _ = build([US], {"AAA": data["AAA"][:29]}, store=store, now=first_run, rsi_period=5)
    use_case.execute(full=True)
    assert day29 not in store.composite

    second_run = datetime(2024, 1, 31, 22, 0, tzinfo=timezone.utc)
    use_case2, _, _ = build([US], data, store=store, now=second_run, rsi_period=5)
    use_case2.execute(full=False)

    assert day29 in store.composite


def test_incremental_run_fetches_full_history_only_for_new_tickers():
    store = FakeStore()
    build([US], {"AAA": make_candles("AAA", 30)}, store=store)[0].execute(full=True)

    use_case, _, prices = build([US, US2], {"AAA": make_candles("AAA", 30), "BBB": make_candles("BBB", 30)}, store=store)
    use_case.execute(full=False)

    calls = {tickers: start for tickers, start in prices.calls}
    assert calls[("BBB",)] is None            # новый фонд — вся история
    assert calls[("AAA",)] is not None        # известный — только свежее окно


def test_empty_catalog_aborts_without_touching_data():
    use_case, store, _ = build([], {})
    with pytest.raises(RuntimeError):
        use_case.execute(full=True)
    assert not store.etfs


def test_composite_query_periods():
    store = FakeStore()
    data = {"AAA": make_candles("AAA", 800)}
    now = datetime(2027, 1, 1, 22, 0, tzinfo=timezone.utc)
    build([US], data, store=store, now=now)[0].execute(full=True)
    query = GetCompositeSeries(lambda: FakeUnitOfWork(store))

    one_year = query.execute(Period.ONE_YEAR).points
    max_points = query.execute(Period.MAX).points

    assert len(max_points) > len(one_year) > 300
    assert one_year[-1].date == max_points[-1].date
    assert (one_year[-1].date - one_year[0].date).days <= 365


def test_composite_query_on_empty_db():
    query = GetCompositeSeries(lambda: FakeUnitOfWork(FakeStore()))
    assert query.execute(Period.ONE_YEAR).points == []
    assert ListEtfRsi(lambda: FakeUnitOfWork(FakeStore())).execute().items == []

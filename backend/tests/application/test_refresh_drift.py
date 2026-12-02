"""Сценарии корректировки adjusted-истории, пропусков, ошибок и атомарности."""
import math
from datetime import date, datetime, timedelta, timezone

import pytest

from app.application.use_cases.refresh_market_data import AlreadyRunning, RefreshMarketData, RefreshPolicy
from app.domain.entities import Candle, Etf
from app.domain.rsi import compute_rsi_series
from tests.application.fakes import FakeCatalog, FakeLock, FakePrices, FakeStore, FakeUnitOfWork

D0 = date(2024, 1, 1)
NOW1 = datetime(2024, 2, 15, 22, 0, tzinfo=timezone.utc)   # 17:00 NY, последняя свеча 9 февраля
NOW2 = datetime(2024, 2, 16, 22, 0, tzinfo=timezone.utc)
AAA, BBB = Etf("AAA", "Alpha", True, False), Etf("BBB", "Beta", True, False)


def series(ticker, n, scale=lambda i: 1.0, skip=()):
    out = []
    for i in range(n):
        if i in skip:
            continue
        p = (100 + 5 * math.sin(i / 3) + i * 0.05) * scale(i)
        out.append(Candle(ticker, D0 + timedelta(days=i), p, p, p, p, 1000))
    return out


class TruncatingPrices(FakePrices):
    """Полная история приходит усечённой (rate limit / обрезанный ответ)."""
    def fetch_daily_candles(self, tickers, start):
        result = super().fetch_daily_candles(tickers, start)
        return {t: (c[-15:] if start is None else c) for t, c in result.items()}


def build(etfs, data, store, now, prices_cls=FakePrices, uow_factory=None, **kw):
    prices = prices_cls(data)
    uc = RefreshMarketData(FakeCatalog(etfs), prices, uow_factory or (lambda: FakeUnitOfWork(store)),
                           lambda: now, policy=RefreshPolicy(batch_pause_seconds=0, validate_sessions=False), **kw)
    return uc, prices


def first_load(etfs=(AAA,), n=40):
    store = FakeStore()
    uc, _ = build(list(etfs), {e.ticker: series(e.ticker, n) for e in etfs}, store, NOW1)
    uc.execute(full=True)
    return store


def test_no_drift_does_plain_upsert_without_refetch():
    store = first_load()
    uc, prices = build([AAA], {"AAA": series("AAA", 45)}, store, NOW2)
    report = uc.execute()
    assert report.refetched == {} and report.ok
    assert all(start is not None for _, start in prices.calls)


def test_noise_below_epsilon_does_not_trigger_refetch():
    store = first_load()
    uc, _ = build([AAA], {"AAA": series("AAA", 45, lambda i: 1 - 1e-6 if i < 25 else 1.0)}, store, NOW2)
    assert uc.execute().refetched == {}


@pytest.mark.parametrize("factor", [0.996, 0.5], ids=["dividend_0.4%", "split_2_to_1"])
def test_adjustment_triggers_full_replace_and_consistent_rsi_and_composite(factor):
    store = first_load()
    new = series("AAA", 45, lambda i: factor if i < 25 else 1.0)
    uc, prices = build([AAA], {"AAA": new}, store, NOW2)

    report = uc.execute()

    assert "AAA" in report.refetched and (("AAA",), None) in prices.calls
    assert store.candles[("AAA", D0)].close == pytest.approx(new[0].close)  # старая база заменена и за пределами окна
    expected = {v.date: v.value for v in compute_rsi_series("AAA", [(c.date, c.close) for c in new])}
    assert {d: v.value for (t, d), v in store.rsi.items()} == pytest.approx(expected)
    # композит пересчитан от самой ранней затронутой даты
    assert {d: v.value for d, v in store.composite.items()} == pytest.approx(expected)


def test_missing_stored_date_triggers_full_reload_and_removes_obsolete_rows():
    store = first_load()
    gone = D0 + timedelta(days=35)
    assert ("AAA", gone) in store.candles and gone in store.composite
    uc, _ = build([AAA], {"AAA": series("AAA", 45, skip={35})}, store, NOW2)

    report = uc.execute()

    assert "missing" in report.refetched["AAA"]
    assert ("AAA", gone) not in store.candles
    assert ("AAA", gone) not in store.rsi
    assert gone not in store.composite  # replace_range убрал строку без участников


def test_downtime_within_limit_extends_window_to_cover_last_stored_date():
    store = first_load()
    now = datetime(2024, 3, 31, 22, 0, tzinfo=timezone.utc)  # простой ~50 дней
    uc, prices = build([AAA], {"AAA": series("AAA", 80)}, store, now)
    uc.execute()
    assert prices.calls[-1][1] == date(2024, 2, 2)  # last_stored(9 фев) - 7, а не today - 30 (1 марта)


def test_downtime_beyond_limit_triggers_full_reload():
    store = first_load()
    now = datetime(2024, 5, 20, 22, 0, tzinfo=timezone.utc)
    uc, prices = build([AAA], {"AAA": series("AAA", 120)}, store, now)
    report = uc.execute()
    assert (("AAA",), None) in prices.calls and "stale" in report.refetched["AAA"]


def test_empty_response_keeps_data_and_caps_composite():
    store = first_load((AAA, BBB))
    last_stored = D0 + timedelta(days=39)
    before = {k: v for k, v in store.candles.items() if k[0] == "AAA"}
    uc, _ = build([AAA, BBB], {"BBB": series("BBB", 45)}, store, NOW2)  # по AAA Yahoo молчит

    report = uc.execute()

    assert "AAA" in report.failed and not report.ok
    assert {k: v for k, v in store.candles.items() if k[0] == "AAA"} == before
    assert report.composite_capped_at == last_stored
    assert max(store.composite) <= last_stored  # композит с неполным составом не опубликован


def test_empty_response_for_long_dead_ticker_does_not_block_composite():
    store = first_load((AAA, BBB))
    now = datetime(2024, 3, 5, 22, 0, tzinfo=timezone.utc)  # AAA без свечей 25 дней > inactive_after_days
    uc, _ = build([AAA, BBB], {"BBB": series("BBB", 60)}, store, now)
    report = uc.execute()
    assert report.inactive == ["AAA"] and report.ok and report.composite_capped_at is None


def test_truncated_full_history_is_rejected_and_old_data_kept():
    store = first_load()
    before_c, before_r = dict(store.candles), dict(store.rsi)
    uc, _ = build([AAA], {"AAA": series("AAA", 45, lambda i: 0.5 if i < 25 else 1.0)}, store, NOW2,
                  prices_cls=TruncatingPrices)

    report = uc.execute()

    assert "truncated" in report.failed["AAA"]
    assert "AAA" not in report.refetched
    assert store.candles == before_c and store.rsi == before_r


def test_failure_during_replace_is_isolated_and_recorded():
    store = first_load((AAA, BBB))

    def factory():
        uow = FakeUnitOfWork(store)
        original = uow.candles.replace_history
        def boom(ticker, candles):
            if ticker == "AAA":
                raise RuntimeError("db down")
            return original(ticker, candles)
        uow.candles.replace_history = boom
        return uow

    data = {"AAA": series("AAA", 45, lambda i: 0.5 if i < 25 else 1.0), "BBB": series("BBB", 45)}
    uc, _ = build([AAA, BBB], data, store, NOW2, uow_factory=factory)

    report = uc.execute()

    assert "db down" in report.failed["AAA"]
    assert "BBB" not in report.failed  # остальные тикеры обработаны


def test_concurrent_run_is_refused_and_lock_released():
    store = FakeStore()
    busy = FakeLock(available=False)
    uc, _ = build([AAA], {"AAA": series("AAA", 40)}, store, NOW1, lock=busy)
    with pytest.raises(AlreadyRunning):
        uc.execute(full=True)
    assert not store.candles

    ok = FakeLock()
    uc, _ = build([AAA], {"AAA": series("AAA", 40)}, store, NOW1, lock=ok)
    uc.execute(full=True)
    assert ok.acquired == 1 and ok.released == 1

# --- пункт 3: «отравленный» фонд не должен вечно замораживать композит -------------------------

def test_long_failure_of_one_fund_stops_freezing_composite_after_grace_period():
    store = first_load((AAA, BBB))
    now = NOW1 + timedelta(days=4)           # последняя свеча AAA 9 фев, сейчас 19 фев: 10 дн. > cap_grace_days (7), < inactive (14)
    uc, _ = build([AAA, BBB], {"BBB": series("BBB", 50)}, store, now)

    report = uc.execute()

    assert "AAA" in report.failed and report.excluded_stale == ["AAA"]
    assert report.composite_capped_at is None
    assert max(store.composite) > D0 + timedelta(days=39)     # композит пошёл дальше по BBB


def test_short_failure_still_caps_composite():
    store = first_load((AAA, BBB))
    uc, _ = build([AAA, BBB], {"BBB": series("BBB", 45)}, store, NOW2)    # 7 дней — в пределах grace
    report = uc.execute()
    assert report.excluded_stale == [] and report.composite_capped_at == D0 + timedelta(days=39)


def test_run_result_is_persisted_for_status_endpoint():
    store = first_load((AAA, BBB))
    uc, _ = build([AAA, BBB], {"BBB": series("BBB", 45)}, store, NOW2)
    uc.execute()
    last = store.runs[-1]
    assert last["ok"] is False and "AAA" in last["failed"]


def test_unhandled_error_is_persisted_and_reraised():
    store = first_load((AAA,))
    uc, _ = build([AAA], {"AAA": series("AAA", 45)}, store, NOW2)

    def boom(*a, **k):
        raise RuntimeError("db exploded")
    uc._publish_composite = boom
    with pytest.raises(RuntimeError):
        uc.execute()
    assert store.runs[-1]["ok"] is False and "db exploded" in store.runs[-1]["error"]


# --- пункт 4: композит восстанавливается после падения между записью RSI и его пересчётом ------

def test_composite_is_repaired_after_crash_between_rsi_write_and_composite_publish():
    store = first_load((AAA, BBB))
    stale = dict(store.composite)
    # Корректировка (0.9 до 30-го дня → дрейф в окне обновления → полная замена) плюс ревизия самых ранних
    # цен: форма ряда меняется, значит RSI старых дат — вне окна обновления — тоже меняется.
    scale = lambda i: (0.9 + 0.03 * (i % 3)) if i < 10 else (0.9 if i < 30 else 1.0)
    drifted = {"AAA": series("AAA", 45, scale), "BBB": series("BBB", 45)}

    uc, _ = build([AAA, BBB], drifted, store, NOW2)

    def crashing_factory():
        uow = FakeUnitOfWork(store)
        def boom(*a, **k):
            raise RuntimeError("crash")
        uow.composite.replace_range = boom      # процесс «падает» при публикации композита
        return uow
    uc._uow_factory = crashing_factory
    with pytest.raises(RuntimeError):
        uc.execute()
    assert store.composite == stale and store.dirty        # RSI обновлён, композит нет, маркер остался

    uc2, _ = build([AAA, BBB], drifted, store, NOW2)       # следующий запуск: дрейфа уже нет, affected_from пуст
    uc2.execute()

    from app.domain.composite import compute_composite
    expected = {c.date: c.value for c in compute_composite(
        [v for v in store.rsi.values() if v.ticker in ("AAA", "BBB")] if isinstance(store.rsi, dict) else [])}
    got = {d: v.value for d, v in store.composite.items()}
    assert expected and got.keys() == expected.keys()
    assert got == pytest.approx(expected) and not store.dirty


def test_dirty_marker_survives_cap_and_is_resumed_later():
    store = first_load((AAA, BBB))
    uc, _ = build([AAA, BBB], {"BBB": series("BBB", 45)}, store, NOW2)   # AAA падает → cap
    uc.execute()
    assert store.dirty and min(store.dirty) == D0 + timedelta(days=40)   # хвост после cap запомнен

    uc2, _ = build([AAA, BBB], {"AAA": series("AAA", 45), "BBB": series("BBB", 45)}, store, NOW2)
    report = uc2.execute()                                               # фонд ожил
    assert report.ok and max(store.composite) == D0 + timedelta(days=44) and not store.dirty


def test_composite_chunk_size_does_not_change_result():
    """COMPOSITE_CHUNK_DAYS — только компромисс память/число запросов: итог одинаков, число чтений разное."""
    def composite(chunk_days):
        store, reads = FakeStore(), []

        def factory():
            uow = FakeUnitOfWork(store)
            original = uow.rsi.list_for_composite
            uow.rsi.list_for_composite = lambda a, b: (reads.append((a, b)), original(a, b))[1]
            return uow

        uc = RefreshMarketData(
            FakeCatalog([AAA, BBB]), FakePrices({t: series(t, 120) for t in ("AAA", "BBB")}),
            factory, lambda: datetime(2024, 5, 1, 22, 0, tzinfo=timezone.utc),
            policy=RefreshPolicy(batch_pause_seconds=0, validate_sessions=False, composite_chunk_days=chunk_days),
        )
        uc.execute(full=True)
        return {d: (round(v.value, 9), v.constituents) for d, v in store.composite.items()}, len(reads)

    (small, small_reads), (large, large_reads) = composite(7), composite(365)
    assert len(large) > 50 and small == large
    assert small_reads > large_reads          # параметр действительно управляет размером окна

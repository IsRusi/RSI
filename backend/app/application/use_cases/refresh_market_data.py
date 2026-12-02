from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable, Iterator, Sequence, TypeVar

from app.application.ports import EtfCatalogProvider, PriceProvider, RunLock, UnitOfWork
from app.domain.adjustment import detect_adjustment_drift, validate_history
from app.domain.composite import compute_composite
from app.domain.entities import Candle, Etf
from app.domain.market_calendar import is_session_complete, new_york_today
from app.domain.rsi import DEFAULT_PERIOD, compute_rsi_series

log = logging.getLogger(__name__)
T = TypeVar("T")


class AlreadyRunning(RuntimeError):
    """Другой процесс уже выполняет обновление."""


@dataclass(frozen=True)
class RefreshPolicy:
    """Пороги обновления. Значения стартовые, их нужно подтвердить на реальных данных."""

    refresh_days: int = 30
    window_safety_days: int = 7        # запас перекрытия с последней сохранённой датой
    stale_full_reload_days: int = 90   # простой дольше — перекачиваем тикер целиком
    inactive_after_days: int = 14      # пустой ответ по «мёртвому» тикеру не блокирует композит
    drift_epsilon: float = 1e-4        # 0.01%; гипотеза, не доказанное значение
    drift_ignore_latest: int = 2
    history_min_ratio: float = 0.95
    history_start_slip_days: int = 7
    batch_pause_seconds: float = 1.0   # троттлинг между батчами Yahoo
    # Сколько дней упавший фонд может удерживать публикацию композита. Дольше — композит
    # идёт дальше без него (состав вправе меняться), а фонд попадает в report.excluded_stale.
    cap_grace_days: int = 7
    # Проверка полноты истории по календарю XNYS при полной замене (выключатель на случай ложных отказов).
    validate_sessions: bool = True
    max_missing_sessions: int = 5   # допустимо новых дыр Yahoo; порог требует проверки на живых данных
    settlement_grace_minutes: int = 15   # через сколько минут после закрытия свеча считается окончательной
    composite_chunk_days: int = 365      # размер окна чтения RSI при пересчёте композита


@dataclass
class RefreshReport:
    etfs_in_catalog: int = 0
    etfs_with_rsi: int = 0
    etfs_without_data: list[str] = field(default_factory=list)
    composite_days_written: int = 0
    refetched: dict[str, str] = field(default_factory=dict)   # тикер -> причина полной замены
    failed: dict[str, str] = field(default_factory=dict)      # тикер -> причина ошибки
    inactive: list[str] = field(default_factory=list)         # пустой ответ, тикер давно без свечей
    composite_capped_at: date | None = None                   # композит опубликован только до этой даты
    excluded_stale: list[str] = field(default_factory=list)   # упали дольше cap_grace_days: из композита исключены

    def to_dict(self) -> dict:
        """JSON-представление для таблицы ingestion_runs и /api/status."""
        return {
            "etfs_in_catalog": self.etfs_in_catalog,
            "etfs_with_rsi": self.etfs_with_rsi,
            "etfs_without_data": self.etfs_without_data,
            "composite_days_written": self.composite_days_written,
            "refetched": self.refetched,
            "failed": self.failed,
            "inactive": self.inactive,
            "excluded_stale": self.excluded_stale,
            "composite_capped_at": self.composite_capped_at.isoformat() if self.composite_capped_at else None,
        }

    @property
    def ok(self) -> bool:
        return not self.failed


@dataclass(frozen=True)
class _Plan:
    last_stored: date | None
    full: bool
    reason: str
    start: date | None  # None — вся история


@dataclass
class _RunState:
    today: date
    affected_from: date | None = None
    cap: date | None = None

    def touch(self, day: date) -> None:
        self.affected_from = day if self.affected_from is None else min(self.affected_from, day)

    def limit(self, day: date) -> None:
        self.cap = day if self.cap is None else min(self.cap, day)


def _batched(items: Sequence[T], size: int) -> Iterator[Sequence[T]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


class RefreshMarketData:
    def __init__(
        self,
        catalog: EtfCatalogProvider,
        prices: PriceProvider,
        uow_factory: Callable[[], UnitOfWork],
        clock: Callable[[], datetime],
        *,
        rsi_period: int = DEFAULT_PERIOD,
        batch_size: int = 50,
        policy: RefreshPolicy | None = None,
        lock: RunLock | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._catalog = catalog
        self._prices = prices
        self._uow_factory = uow_factory
        self._clock = clock
        self._period = rsi_period
        self._batch_size = batch_size
        self._policy = policy or RefreshPolicy()
        self._lock = lock
        self._sleep = sleep

    # --- точка входа -------------------------------------------------------------

    def execute(self, *, full: bool = False) -> RefreshReport:
        if self._lock is not None and not self._lock.acquire():
            raise AlreadyRunning("Обновление уже выполняется другим процессом")
        started = self._clock()
        try:
            report = self._execute(full)
            self._record_run(started, report.ok, report.to_dict())
            return report
        except Exception as exc:
            self._record_run(started, False, {"error": repr(exc)})
            raise
        finally:
            if self._lock is not None:
                self._lock.release()

    def _record_run(self, started: datetime, ok: bool, details: dict) -> None:
        try:  # журнал запусков не должен ронять или маскировать сам запуск
            with self._uow_factory() as uow:
                uow.runs.add(started, self._clock(), ok, details)
                uow.commit()
        except Exception:
            log.exception("Не удалось записать итог запуска")

    def _execute(self, full: bool) -> RefreshReport:
        now = self._clock()
        today = new_york_today(now)

        etfs = self._catalog.fetch_etfs()
        if not etfs:
            raise RuntimeError("Каталог ETF пуст — обновление остановлено, чтобы не затереть данные")
        by_ticker = {e.ticker: e for e in etfs}
        report = RefreshReport(etfs_in_catalog=len(by_ticker))

        with self._uow_factory() as uow:
            uow.etfs.upsert_many(etfs)
            last_dates = uow.candles.last_dates()  # нужны и при full: пустой ответ по тикеру с историей — это сбой
            uow.commit()

        state = _RunState(today=today)
        tickers = sorted(by_ticker)
        done = 0
        for n, batch in enumerate(_batched(tickers, self._batch_size)):
            if n:
                self._sleep(self._policy.batch_pause_seconds)
            plans = {t: self._plan(last_dates.get(t), today, full) for t in batch}
            raw = self._download(batch, plans)
            for ticker in batch:
                try:
                    self._process_ticker(ticker, plans[ticker], raw.get(ticker, []), now, today,
                                         by_ticker[ticker], report, state)
                except Exception as exc:  # один тикер не должен ронять весь прогон
                    log.exception("Ошибка обработки %s", ticker)
                    self._fail(ticker, f"error: {exc!r}", plans[ticker], by_ticker[ticker], report, state)
            done += len(batch)
            log.info("Обработано тикеров: %d/%d", done, len(tickers))

        report.composite_days_written = self._publish_composite(state, today, report)
        return report

    # --- планирование и загрузка -------------------------------------------------

    def _plan(self, last_stored: date | None, today: date, full: bool) -> _Plan:
        p = self._policy
        if full:
            return _Plan(last_stored, True, "full run", None)
        if last_stored is None:
            return _Plan(None, True, "new ticker", None)
        gap = (today - last_stored).days
        if gap > p.stale_full_reload_days:
            return _Plan(last_stored, True, f"stale: last candle {gap} days ago", None)
        # Окно всегда перекрывает последнюю сохранённую дату — иначе нечего сравнивать.
        start = min(today - timedelta(days=p.refresh_days), last_stored - timedelta(days=p.window_safety_days))
        return _Plan(last_stored, False, "", start)

    def _download(self, batch: Sequence[str], plans: dict[str, _Plan]) -> dict[str, list[Candle]]:
        raw: dict[str, list[Candle]] = {}
        fresh = [t for t in batch if plans[t].full]
        incremental = [t for t in batch if not plans[t].full]
        if fresh:
            raw.update(self._prices.fetch_daily_candles(fresh, None))
        if incremental:
            start = min(plans[t].start for t in incremental)  # type: ignore[type-var]
            raw.update(self._prices.fetch_daily_candles(incremental, start))
        return raw

    def _complete(self, candles: Sequence[Candle], now: datetime) -> list[Candle]:
        # Только завершённые сессии: сегодняшняя свеча до закрытия неполная.
        grace = timedelta(minutes=self._policy.settlement_grace_minutes)
        return [c for c in candles if is_session_complete(c.date, now, grace)]

    # --- обработка одного тикера -------------------------------------------------

    def _process_ticker(self, ticker: str, plan: _Plan, raw: Sequence[Candle], now: datetime,
                        today: date, etf: Etf, report: RefreshReport, state: _RunState) -> None:
        candles = self._complete(raw, now)
        if not candles:
            self._handle_empty(ticker, plan, today, etf, report, state)
            return

        if plan.full:
            record = plan.reason not in ("full run", "new ticker")
            self._replace_history(ticker, candles, plan, plan.reason if record else None, etf, report, state)
            return

        # Сравнение — ДО записи: после upsert старых значений уже не будет.
        with self._uow_factory() as uow:
            stored = uow.candles.get_closes_since(ticker, plan.start)  # type: ignore[arg-type]
        drift = detect_adjustment_drift(
            stored, [(c.date, c.close) for c in candles],
            self._policy.drift_epsilon, self._policy.drift_ignore_latest,
        )
        reason = drift.reason()
        if reason:
            log.warning("%s: %s — полная перезагрузка", ticker, reason)
            full_candles = self._complete(
                self._prices.fetch_daily_candles([ticker], None).get(ticker, ()), now
            )
            self._replace_history(ticker, full_candles, plan, reason, etf, report, state)
            return

        with self._uow_factory() as uow:
            uow.candles.upsert_many(candles)
            # RSI рекурсивный, поэтому считаем по всей сохранённой истории.
            all_rsi = compute_rsi_series(ticker, uow.candles.get_closes(ticker), self._period)
            if not all_rsi:
                uow.commit()
                report.etfs_without_data.append(ticker)
                return
            to_save = [v for v in all_rsi if v.date >= plan.start]  # type: ignore[operator]
            uow.rsi.upsert_many(to_save)
            if to_save:  # в той же транзакции, что и RSI: композит не потеряет «хвост» при сбое
                uow.composite.mark_dirty(to_save[0].date)
            uow.commit()
        report.etfs_with_rsi += 1
        if to_save:
            state.touch(to_save[0].date)

    def _replace_history(self, ticker: str, candles: Sequence[Candle], plan: _Plan, refetch_reason: str | None,
                         etf: Etf, report: RefreshReport, state: _RunState) -> None:
        with self._uow_factory() as uow:
            old = uow.candles.get_closes(ticker)
        problem = validate_history(
            candles, old,
            min_ratio=self._policy.history_min_ratio,
            start_slip_days=self._policy.history_start_slip_days,
            check_sessions=self._policy.validate_sessions,
            max_missing_sessions=self._policy.max_missing_sessions,
        )
        if problem:
            self._fail(ticker, f"history rejected: {problem}", plan, etf, report, state)
            return

        rsi = compute_rsi_series(ticker, [(c.date, c.close) for c in candles], self._period)
        with self._uow_factory() as uow:  # одна транзакция: любая ошибка -> откат, старые данные целы
            uow.candles.replace_history(ticker, candles)
            uow.rsi.replace_for_ticker(ticker, rsi)
            first_new = min(c.date for c in candles)
            uow.composite.mark_dirty(min(first_new, old[0][0]) if old else first_new)
            uow.commit()

        first_new = min(c.date for c in candles)
        state.touch(min(first_new, old[0][0]) if old else first_new)
        if refetch_reason:
            report.refetched[ticker] = refetch_reason
        if rsi:
            report.etfs_with_rsi += 1
        else:
            report.etfs_without_data.append(ticker)

    def _handle_empty(self, ticker: str, plan: _Plan, today: date, etf: Etf,
                      report: RefreshReport, state: _RunState) -> None:
        """Пустой ответ — это «неизвестно», а не «изменений нет»."""
        if plan.last_stored is None:
            report.etfs_without_data.append(ticker)  # данных не было и нет
        elif (today - plan.last_stored).days > self._policy.inactive_after_days:
            report.inactive.append(ticker)  # давно без свечей (делистинг) — композит не блокируем
        else:
            self._fail(ticker, "empty response from price provider", plan, etf, report, state)

    def _fail(self, ticker: str, reason: str, plan: _Plan, etf: Etf,
              report: RefreshReport, state: _RunState) -> None:
        log.warning("%s: %s", ticker, reason)
        report.failed[ticker] = reason
        # Фонд из композита не обновился: после его последней даты композит был бы неполным.
        if plan.last_stored is not None and etf.in_composite:
            if (state.today - plan.last_stored).days <= self._policy.cap_grace_days:
                state.limit(plan.last_stored)
            else:
                log.error("%s: сбой длится дольше %d дн. — композит публикуется без него",
                          ticker, self._policy.cap_grace_days)
                report.excluded_stale.append(ticker)

    # --- композит ----------------------------------------------------------------

    def _publish_composite(self, state: _RunState, today: date, report: RefreshReport) -> int:
        end = today
        if state.cap is not None and state.cap < today:
            end = state.cap
            report.composite_capped_at = state.cap
        # Маркер из БД переживает падение процесса между записью RSI и пересчётом композита.
        with self._uow_factory() as uow:
            dirty = uow.composite.dirty_since()
        starts = [d for d in (state.affected_from, dirty) if d is not None]
        if not starts or min(starts) > end:
            return 0
        resume = end + timedelta(days=1) if end < today else None  # хвост после cap пересчитаем позже
        return self._rebuild_composite(min(starts), end, resume)

    def _rebuild_composite(self, start: date, end: date, resume_from: date | None = None) -> int:
        values = []
        with self._uow_factory() as uow:
            cursor = start
            # Годовыми окнами, чтобы не тянуть в память миллионы строк RSI разом.
            while cursor <= end:
                chunk_end = min(cursor + timedelta(days=self._policy.composite_chunk_days), end)
                values.extend(compute_composite(uow.rsi.list_for_composite(cursor, chunk_end)))
                cursor = chunk_end + timedelta(days=1)
            # Диапазон заменяется целиком: даты без участников не должны остаться со старым значением.
            uow.composite.replace_range(start, end, values)
            uow.composite.clear_dirty()
            if resume_from is not None:
                uow.composite.mark_dirty(resume_from)
            uow.commit()
        return len(values)
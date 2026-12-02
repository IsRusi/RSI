"""Какие дневные свечи считаются завершёнными (рынок США, время Нью-Йорка)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
MARKET_CLOSE = time(16, 0)
# Запас на поздние данные Yahoo; ранние закрытия (13:00) укладываются в него.
SETTLEMENT_GRACE = timedelta(minutes=15)


def new_york_today(now: datetime) -> date:
    return now.astimezone(NEW_YORK).date()


def is_session_complete(candle_date: date, now: datetime, grace: timedelta = SETTLEMENT_GRACE) -> bool:
    """Свеча за `candle_date` завершена, если сессия в Нью-Йорке уже закрылась.

    `now` должен быть aware-datetime. `grace` — запас после закрытия на поздние данные источника.
    """
    ny_now = now.astimezone(NEW_YORK)
    if candle_date < ny_now.date():
        return True
    if candle_date > ny_now.date():
        return False
    close_at = datetime.combine(candle_date, MARKET_CLOSE, tzinfo=NEW_YORK) + grace
    return ny_now >= close_at

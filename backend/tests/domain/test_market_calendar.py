from datetime import date, datetime, timezone

from app.domain.market_calendar import is_session_complete

DAY = date(2024, 7, 10)  # июль: EDT, UTC-4


def utc(hour, minute=0, day=10):
    return datetime(2024, 7, day, hour, minute, tzinfo=timezone.utc)


def test_past_day_is_complete():
    assert is_session_complete(date(2024, 7, 9), utc(14))


def test_today_before_close_is_incomplete():
    assert not is_session_complete(DAY, utc(19, 59))  # 15:59 по Нью-Йорку


def test_today_right_after_close_is_still_in_grace_period():
    assert not is_session_complete(DAY, utc(20, 5))  # 16:05


def test_today_after_close_and_grace_is_complete():
    assert is_session_complete(DAY, utc(20, 15))  # 16:15


def test_future_day_is_incomplete():
    assert not is_session_complete(date(2024, 7, 11), utc(23))


def test_new_york_date_is_used_not_utc_date():
    # 01:00 UTC 11 июля = 21:00 10 июля в Нью-Йорке: свеча 10-го уже завершена.
    assert is_session_complete(DAY, utc(1, 0, day=11))


def test_custom_settlement_grace():
    from datetime import timedelta

    assert not is_session_complete(DAY, utc(20, 0))                              # 16:00 — запас 15 мин по умолчанию
    assert is_session_complete(DAY, utc(20, 0), grace=timedelta(0))
    assert not is_session_complete(DAY, utc(20, 20), grace=timedelta(minutes=30))

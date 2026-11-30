"""Межпроцессная блокировка запуска обновления (PostgreSQL advisory lock)."""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

_LOCK_KEY = 724_001  # произвольный константный ключ приложения


class PostgresAdvisoryLock:
    def __init__(self, engine: Engine, key: int = _LOCK_KEY) -> None:
        self._engine = engine
        self._key = key
        self._conn: Connection | None = None

    def acquire(self) -> bool:
        conn = self._engine.connect()
        try:
            got = bool(conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": self._key}).scalar())
            conn.commit()  # session-level lock переживает commit
        except Exception:
            conn.close()
            raise
        if got:
            self._conn = conn  # соединение держим до release(): блокировка живёт на нём
        else:
            conn.close()
        return got

    def release(self) -> None:
        if self._conn is None:
            return
        conn, self._conn = self._conn, None
        try:
            conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": self._key})
            conn.commit()
        finally:
            conn.close()
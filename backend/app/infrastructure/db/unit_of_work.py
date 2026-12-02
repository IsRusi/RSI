from __future__ import annotations

from sqlalchemy.orm import Session, sessionmaker

from app.infrastructure.db.repositories import (
    SqlCandleRepository,
    SqlCompositeRepository,
    SqlEtfRepository,
    SqlRsiRepository,
    SqlRunLogRepository,
)


class SqlAlchemyUnitOfWork:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def __enter__(self) -> "SqlAlchemyUnitOfWork":
        self._session = self._session_factory()
        self.etfs = SqlEtfRepository(self._session)
        self.candles = SqlCandleRepository(self._session)
        self.rsi = SqlRsiRepository(self._session)
        self.composite = SqlCompositeRepository(self._session)
        self.runs = SqlRunLogRepository(self._session)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is not None:
                self._session.rollback()
        finally:
            self._session.close()

    def commit(self) -> None:
        self._session.commit()

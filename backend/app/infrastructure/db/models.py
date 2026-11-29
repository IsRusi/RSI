from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class EtfModel(Base):
    __tablename__ = "etfs"

    ticker: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    is_us_equity: Mapped[bool] = mapped_column(Boolean)
    is_leveraged: Mapped[bool] = mapped_column(Boolean)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CandleModel(Base):
    __tablename__ = "candles"

    ticker: Mapped[str] = mapped_column(ForeignKey("etfs.ticker", ondelete="CASCADE"), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)  # adjusted close
    volume: Mapped[int] = mapped_column(BigInteger)


class EtfRsiModel(Base):
    __tablename__ = "etf_rsi"

    ticker: Mapped[str] = mapped_column(ForeignKey("etfs.ticker", ondelete="CASCADE"), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[float] = mapped_column(Float)

    __table_args__ = (Index("ix_etf_rsi_date", "date"),)


class CompositeRsiModel(Base):
    __tablename__ = "composite_rsi"

    date: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    constituents: Mapped[int] = mapped_column(Integer)

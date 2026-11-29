from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from app.application.use_cases.queries import OVERBOUGHT_LEVEL, OVERSOLD_LEVEL, Period


class CompositePointOut(BaseModel):
    date: date
    value: float
    constituents: int


class CompositeResponse(BaseModel):
    period: Period
    oversold_level: int = OVERSOLD_LEVEL
    overbought_level: int = OVERBOUGHT_LEVEL
    scale_min: int = 0
    scale_max: int = 100
    points: list[CompositePointOut] = Field(default_factory=list)


class EtfRowOut(BaseModel):
    ticker: str
    name: str
    rsi: float
    as_of: date


class EtfTableResponse(BaseModel):
    as_of: date | None
    items: list[EtfRowOut]

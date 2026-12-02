from __future__ import annotations

from datetime import date, datetime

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


class StatusResponse(BaseModel):
    """Состояние данных: фронтенд и оператор видят «застывший» композит без чтения логов."""
    last_run_ok: bool | None = Field(None, description="Итог последнего запуска; null — запусков не было")
    last_run_finished_at: datetime | None = None
    failed: dict[str, str] = Field(default_factory=dict, description="тикер -> причина сбоя в последнем запуске")
    excluded_stale: list[str] = Field(default_factory=list, description="фонды, исключённые из композита из-за долгого сбоя")
    error: str | None = Field(None, description="Необработанная ошибка последнего запуска")
    composite_capped_at: date | None = Field(None, description="композит опубликован лишь до этой даты из-за сбоя фонда")
    composite_latest_date: date | None = None
    composite_pending_since: date | None = Field(None, description="есть непересчитанный хвост композита с этой даты")


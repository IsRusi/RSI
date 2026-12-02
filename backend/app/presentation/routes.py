from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.application.use_cases.queries import GetCompositeSeries, GetIngestionStatus, ListEtfRsi, Period
from app.container import build_composite_query, build_etf_table_query, build_status_query
from app.presentation.schemas import (
    CompositePointOut, CompositeResponse, EtfRowOut, EtfTableResponse, StatusResponse,
)

router = APIRouter(prefix="/api")


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/composite-rsi", response_model=CompositeResponse)
def composite_rsi(
    period: Period = Query(Period.ONE_YEAR, description="1y | 5y | max"),
    use_case: GetCompositeSeries = Depends(build_composite_query),
) -> CompositeResponse:
    series = use_case.execute(period)
    return CompositeResponse(
        period=series.period,
        points=[
            CompositePointOut(date=p.date, value=round(p.value, 2), constituents=p.constituents)
            for p in series.points
        ],
    )


@router.get("/etfs", response_model=EtfTableResponse)
def etf_table(use_case: ListEtfRsi = Depends(build_etf_table_query)) -> EtfTableResponse:
    table = use_case.execute()
    return EtfTableResponse(
        as_of=table.as_of,
        items=[EtfRowOut(ticker=r.ticker, name=r.name, rsi=round(r.rsi, 2), as_of=r.as_of) for r in table.items],
    )


@router.get("/status", response_model=StatusResponse)
def status(use_case: GetIngestionStatus = Depends(build_status_query)) -> StatusResponse:
    st = use_case.execute()
    run = st.last_run or {}
    return StatusResponse(
        last_run_ok=run.get("ok"),
        last_run_finished_at=run.get("finished_at"),
        failed=run.get("failed", {}),
        excluded_stale=run.get("excluded_stale", []),
        error=run.get("error"),
        composite_capped_at=run.get("composite_capped_at"),
        composite_latest_date=st.composite_latest_date,
        composite_pending_since=st.composite_pending_since,
    )


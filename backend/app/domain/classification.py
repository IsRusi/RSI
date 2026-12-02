from __future__ import annotations

import re

from app.domain.entities import Etf

def build_etf(
    ticker: str,
    name: str,
    *,
    holds_us_equities: bool,
    leveraged: bool,
) -> Etf:
    return Etf(
        ticker=ticker.strip().upper(),
        name=name.strip(),
        is_us_equity=holds_us_equities,
        is_leveraged=leveraged,
    )

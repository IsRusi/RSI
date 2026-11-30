
"""Определение: держит ли фонд акции США и есть ли у него плечо.

Приоритет определения:
1. Явные флаги из каталога.
2. Поле country из каталога.
3. Эвристика по названию ETF.
"""
from __future__ import annotations

import re

from app.domain.entities import Etf


_LEVERAGE = re.compile(
    r"(?<![\w])(?:[23]x|-[123]x|ultra|ultrapro|ultrashort|bull|bear|inverse|leveraged|short)(?![\w])",
    re.IGNORECASE,
)

_NOT_US_EQUITY = re.compile(
    r"\b(?:"
    r"bond|bonds|treasury|treasuries|aggregate|municipal|mortgage|corporate|high yield|"
    r"gold|silver|oil|commodity|commodities|bitcoin|ethereum|crypto|volatility|vix|"
    r"currency|currencies|dollar|yen|"
    r"international|emerging|europe|eafe|japan|japanese|china|india|pacific|"
    r"france|french|spain|italy|germany|german|united kingdom|brazil|"
    r"latin america|"
    r"developed markets|ex-us|ex us"
    r")\b",
    re.IGNORECASE,
)

def looks_leveraged(name: str) -> bool:
    return bool(_LEVERAGE.search(name))


def looks_like_non_us_equity(name: str) -> bool:
    return bool(_NOT_US_EQUITY.search(name))


def country_is_us(country: str | None) -> bool | None:
    if not country:
        return None

    normalized = country.strip().lower()

    if normalized in {"сша", "usa", "us", "united states"}:
        return True

    if "сша" in normalized or "united states" in normalized:
        return True

    return False


def build_etf(
    ticker: str,
    name: str,
    *,
    holds_us_equities: bool | None = None,
    leveraged: bool | None = None,
    country: str | None = None,
) -> Etf:
    us_equities = holds_us_equities

    if us_equities is None:
        us_equities = country_is_us(country)

    if us_equities is None:
        us_equities = not looks_like_non_us_equity(name)

    return Etf(
        ticker=ticker.strip().upper(),
        name=name.strip(),
        is_us_equity=us_equities,
        is_leveraged=(
            leveraged if leveraged is not None else looks_leveraged(name)
        ),
    )

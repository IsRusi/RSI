"""Определение: держит ли фонд акции США и есть ли у него плечо.

Явные флаги из каталога всегда приоритетнее. Эвристика по названию
нужна только как запасной вариант, если каталог их не отдаёт.
"""
from __future__ import annotations

import re

from app.domain.entities import Etf

_LEVERAGE = re.compile(
    r"(?<![\w])(?:[23]x|-[123]x|ultra|ultrapro|ultrashort|bull|bear|inverse|leveraged|short)(?![\w])",
    re.IGNORECASE,
)

# Фонды, которые заведомо не про акции США.
_NOT_US_EQUITY = re.compile(
    r"\b(?:bond|bonds|treasury|treasuries|aggregate|municipal|mortgage|corporate|high yield|"
    r"gold|silver|oil|commodity|commodities|bitcoin|ethereum|crypto|volatility|vix|currency|"
    r"dollar|international|emerging|europe|eafe|japan|china|india|pacific|global|world|"
    r"developed markets|ex-us|ex us)\b",
    re.IGNORECASE,
)


def looks_leveraged(name: str) -> bool:
    return bool(_LEVERAGE.search(name))


def looks_like_non_us_equity(name: str) -> bool:
    return bool(_NOT_US_EQUITY.search(name))


def build_etf(
    ticker: str,
    name: str,
    *,
    holds_us_equities: bool | None = None,
    leveraged: bool | None = None,
) -> Etf:
    return Etf(
        ticker=ticker.strip().upper(),
        name=name.strip(),
        is_us_equity=(
            holds_us_equities if holds_us_equities is not None else not looks_like_non_us_equity(name)
        ),
        is_leveraged=leveraged if leveraged is not None else looks_leveraged(name),
    )

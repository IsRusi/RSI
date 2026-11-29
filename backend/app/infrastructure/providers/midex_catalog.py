"""Каталог ETF платформы MIDEX Oracle.

Страница https://midex-oracle.com/ratings?t=etf&region=us рисуется на клиенте (SPA),
поэтому HTML не содержит данных. Адаптер умеет:
  1. читать JSON-эндпоинт, который отдаёт страница (CATALOG_URL, берётся из вкладки Network);
  2. при его отсутствии/ошибке — читать локальный CSV (CATALOG_FILE).
Формат JSON гибкий: список или объект с ключом items/data/results; поля ticker|symbol, name|title.
"""
from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Any

import httpx

from app.domain.classification import build_etf
from app.domain.entities import Etf

log = logging.getLogger(__name__)


def _truthy(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


class MidexCatalogProvider:
    def __init__(self, url: str | None, file_path: Path, timeout: float = 30.0) -> None:
        self._url = url
        self._file = file_path
        self._timeout = timeout

    def fetch_etfs(self) -> list[Etf]:
        if self._url:
            try:
                return self._dedupe(self._from_json(self._url))
            except Exception:
                log.warning("Каталог по URL недоступен, читаю %s", self._file, exc_info=True)
        return self._dedupe(self._from_csv(self._file))

    def _from_json(self, url: str) -> list[Etf]:
        response = httpx.get(url, timeout=self._timeout, follow_redirects=True)
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, dict):
            payload = next((payload[k] for k in ("items", "data", "results") if k in payload), [])
        etfs = []
        for item in payload:
            ticker = item.get("ticker") or item.get("symbol")
            name = item.get("name") or item.get("title") or ticker
            if not ticker:
                continue
            etfs.append(
                build_etf(
                    ticker,
                    name,
                    holds_us_equities=_truthy(item.get("holds_us_equities")),
                    leveraged=_truthy(item.get("leveraged")),
                )
            )
        return etfs

    @staticmethod
    def _from_csv(path: Path) -> list[Etf]:
        with path.open(newline="", encoding="utf-8") as fh:
            return [
                build_etf(
                    row["ticker"],
                    row["name"],
                    holds_us_equities=_truthy(row.get("holds_us_equities")),
                    leveraged=_truthy(row.get("leveraged")),
                )
                for row in csv.DictReader(fh)
                if row.get("ticker")
            ]

    @staticmethod
    def _dedupe(etfs: list[Etf]) -> list[Etf]:
        return list({etf.ticker: etf for etf in etfs}.values())

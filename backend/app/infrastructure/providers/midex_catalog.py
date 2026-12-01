
"""Каталог ETF платформы MIDEX Oracle."""
from __future__ import annotations

import json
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
    def __init__(
        self,
        url: str | None,
        file_path: Path,
        timeout: float = 30.0,
    ) -> None:
        self._url = url
        self._file = file_path
        self._timeout = timeout

    def fetch_etfs(self) -> list[Etf]:
        if self._url:
            try:
                etfs = self._dedupe(self._from_json(self._url))
                if etfs:
                    return etfs
            except Exception:
                log.warning(
                    "Каталог по URL недоступен, читаю локальный JSON",
                    exc_info=True,
                )

        etfs = self._dedupe(self._from_json_file(self._file))

        if not etfs:
            raise ValueError("Локальный JSON-каталог ETF пуст")

        log.info("Загружено ETF из локального JSON: %d", len(etfs))
        return etfs

    def _from_json(self, url: str) -> list[Etf]:
        response = httpx.get(
            url,
            timeout=self._timeout,
            follow_redirects=True,
        )
        response.raise_for_status()

        payload = response.json()

        if isinstance(payload, dict):
            payload = next(
                (payload[k] for k in ("items", "data", "results") if k in payload),
                [],
            )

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
    def _from_json_file(path: Path) -> list[Etf]:
        with path.open(encoding="utf-8") as fh:
            payload = json.load(fh)

        if isinstance(payload, dict):
            payload = next(
                (payload[k] for k in ("items", "data", "results") if k in payload),
                [],
            )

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
    def _dedupe(etfs: list[Etf]) -> list[Etf]:
        result = {}
        for etf in etfs:
            result.setdefault(etf.ticker, etf)
        return list(result.values())

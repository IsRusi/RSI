from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://rsi:rsi@localhost:5432/rsi"

    # Каталог ETF. Если CATALOG_URL не задан или недоступен — берётся json-файл.
    catalog_url: str | None = None
    catalog_file: Path = Path(__file__).resolve().parent.parent / "data" / "etf_catalog.json"

    rsi_period: int = 14
    batch_size: int = 50
    refresh_days: int = 30
    window_safety_days: int = 7
    stale_full_reload_days: int = 90
    inactive_after_days: int = 14
    # Стартовые значения: подтвердить экспериментом на реальных ответах Yahoo.
    drift_epsilon: float = 1e-4
    drift_ignore_latest: int = 2
    history_min_ratio: float = 0.95
    history_start_slip_days: int = 7
    validate_sessions: bool = True        # проверка истории по календарю XNYS; выключатель при ложных отказах
    max_missing_sessions: int = 5
    cap_grace_days: int = 7               # сколько дней упавший фонд может удерживать публикацию композита
    batch_pause_seconds: float = 1.0

    # Ежедневное обновление: после закрытия NYSE. Часовой пояс Нью-Йорка
    # сам учитывает переход на летнее время (в отличие от фиксированного МСК).
    schedule_hour: int = 18
    schedule_minute: int = 0
    schedule_timezone: str = "America/New_York"

    cors_origins: list[str] = ["*"]


@lru_cache
def get_settings() -> Settings:
    return Settings()

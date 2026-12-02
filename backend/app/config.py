from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Все настраиваемые значения. Каждое поле читается из переменной окружения с тем же именем
    в верхнем регистре (YF_RETRIES, DB_POOL_SIZE, ...) и должно быть описано в .env.example —
    это проверяет tests/test_settings.py. Значения по умолчанию совпадают с прежним поведением."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://rsi:rsi@localhost:5432/rsi"

    # --- База данных: пул соединений и межпроцессная блокировка ingestion ---------------
    db_pool_size: int = Field(5, ge=1)
    db_max_overflow: int = Field(10, ge=0)
    db_pool_recycle_seconds: int = -1           # -1: не пересоздавать соединения по времени
    db_pool_pre_ping: bool = True               # проверять соединение перед выдачей из пула
    # Ключ PostgreSQL advisory lock. Менять, только если в одной БД живут несколько таких приложений.
    advisory_lock_key: int = 724_001

    # --- Каталог ETF. Если CATALOG_URL не задан или недоступен — берётся json-файл -------
    catalog_url: str | None = None
    catalog_file: Path = Path(__file__).resolve().parent.parent / "data" / "etf_catalog.json"
    catalog_timeout_seconds: float = Field(30.0, gt=0)

    # --- Yahoo Finance (yfinance) -------------------------------------------------------
    yf_retries: int = Field(3, ge=1)            # попыток на один запрос; 0 означал бы «ничего не скачивать»
    yf_backoff_seconds: float = Field(5.0, ge=0)  # пауза между попытками растёт линейно: backoff * номер попытки
    yf_timeout_seconds: float = Field(10.0, gt=0)  # таймаут одного HTTP-запроса yfinance
    yf_threads: bool = True                     # параллельная загрузка тикеров внутри yf.download
    yf_tz_cache_dir: str = "/tmp/py-yfinance"   # кэш часовых поясов yfinance (должен быть доступен на запись)

    # --- Расчёт и обновление ------------------------------------------------------------
    rsi_period: int = Field(14, ge=2)           # по ТЗ RSI(14): менять только осознанно
    batch_size: int = Field(50, ge=1)
    batch_pause_seconds: float = Field(1.0, ge=0)
    refresh_days: int = Field(30, ge=1)
    window_safety_days: int = Field(7, ge=0)
    stale_full_reload_days: int = Field(90, ge=1)
    inactive_after_days: int = Field(14, ge=1)
    # Стартовые значения: подтвердить экспериментом на реальных ответах Yahoo.
    drift_epsilon: float = Field(1e-4, ge=0)
    drift_ignore_latest: int = Field(2, ge=0)
    history_min_ratio: float = Field(0.95, gt=0, le=1)
    history_start_slip_days: int = Field(7, ge=0)
    validate_sessions: bool = True              # проверка истории по календарю XNYS; выключатель при ложных отказах
    max_missing_sessions: int = Field(5, ge=0)
    cap_grace_days: int = Field(7, ge=0)        # сколько дней упавший фонд может удерживать публикацию композита
    # Через сколько минут после 16:00 NY дневная свеча считается окончательной (запас на поздние данные Yahoo).
    settlement_grace_minutes: int = Field(15, ge=0)
    # Окно пересчёта композита за один запрос к БД: ограничивает память при пересчёте всей истории.
    composite_chunk_days: int = Field(365, ge=1)

    # --- Ежедневное обновление: после закрытия NYSE. Часовой пояс Нью-Йорка --------------
    # сам учитывает переход на летнее время (в отличие от фиксированного МСК).
    schedule_hour: int = Field(18, ge=0, le=23)
    schedule_minute: int = Field(0, ge=0, le=59)
    schedule_timezone: str = "America/New_York"
    schedule_days_of_week: str = "mon-fri"      # синтаксис cron APScheduler: "mon-fri", "mon,wed,fri", ...
    # Если процесс был недоступен в момент запуска, задачу ещё можно выполнить в течение этого времени.
    scheduler_misfire_grace_seconds: int = Field(6 * 3600, ge=1)

    # --- API и логирование --------------------------------------------------------------
    cors_origins: list[str] = ["*"]             # формат в .env — JSON: ["https://example.com"]
    log_level: str = "INFO"                     # DEBUG | INFO | WARNING | ERROR

    @field_validator("log_level")
    @classmethod
    def _valid_log_level(cls, value: str) -> str:
        level = value.strip().upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"LOG_LEVEL должен быть DEBUG, INFO, WARNING, ERROR или CRITICAL, получено {value!r}")
        return level


@lru_cache
def get_settings() -> Settings:
    return Settings()

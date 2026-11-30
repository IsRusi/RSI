# US Market RSI

Композитный RSI рынка США и RSI по каждому ETF. FastAPI + PostgreSQL + Docker

## Запуск

```bash
cp .env.example .env
docker compose up -d --build        # db, создание таблиц, api (http://localhost:8000), scheduler
```

## Первичная загрузка данных

Вся доступная история из Yahoo Finance, расчёт RSI и композита:

```bash
docker compose run --rm api python -m app.cli ingest --full
```

Ежедневное обновление выполняет контейнер `scheduler` (пн–пт, 18:00 по Нью-Йорку, после закрытия рынка).
То же вручную: `docker compose run --rm api python -m app.cli ingest`.
Повторные запуски за ту же дату безопасны — записи обновляются (upsert), дублей нет.

## API

| Метод | Описание |
|---|---|
| `GET /api/composite-rsi?period=1y\|5y\|max` | Композит по торговым дням + уровни 20/80 и шкала 0–100 |
| `GET /api/etfs` | Тикер, название, последнее RSI каждого ETF (фонды без RSI исключены) |
| `GET /api/health` | Проверка живости |

Swagger: http://localhost:8000/docs

## Тесты

```bash
cd backend
pip install -r requirements-dev.txt
pytest                                   # юнит-тесты (RSI, композит, сценарии, адаптеры)

# интеграционные тесты на реальном PostgreSQL (upsert, SQL-запросы, API)
TEST_DATABASE_URL=postgresql+psycopg://rsi:rsi@localhost:5432/rsi_test pytest
```

## Архитектура

```
backend/app/
  domain/          RSI Уайлдера, композит, календарь сессий, классификация ETF (чистый Python)
  application/     порты (Protocol), сценарии: RefreshMarketData, GetCompositeSeries, ListEtfRsi
  infrastructure/  PostgreSQL (SQLAlchemy, upsert), yfinance, каталог, планировщик
  presentation/    FastAPI-роуты и схемы
  container.py     composition root — единственное место, где слои соединяются
```

Зависимости направлены внутрь: `presentation/infrastructure → application → domain`.
Сценарии работают с портами, поэтому БД, Yahoo и каталог заменяются без изменения логики (в тестах — in-memory фейки).

## Расчёт

- RSI по Уайлдеру: первое среднее — SMA за 14 изменений, дальше `avg = (prev·13 + current)/14`. Нужно ≥ 15 цен закрытия.
- Цены — adjusted (`auto_adjust=True`). Берутся только завершённые сессии: сегодняшняя свеча сохраняется лишь после 16:15 по Нью-Йорку.
- Композит за день — простое среднее RSI фондов, которые держат акции США без плеча и имеют RSI в эту сессию.
- Ежедневный прогон перекачивает последние 30 дней и пересчитывает RSI по всей сохранённой истории; новые тикеры автоматически догружаются целиком.

## Каталог ETF

Страница каталога платформы строится на клиенте, поэтому список читается через `MidexCatalogProvider`:
1. если задан `CATALOG_URL` — из JSON-эндпоинта (адрес виден во вкладке Network при открытии `ratings?t=etf&region=us`);
2. иначе, или если эндпоинт недоступен, — из `backend/data/etf_catalog.json` (стартовый набор 149 ETF c ответа сайта по адресу `ratings?t=etf&region=us`).

Флаги `is_us_equity`(акции США) и `is_leveraged`(плечо) определяются в следующем порядке: сначала используются явные значения из полей каталога (holds_us_equities и leveraged), а если эти поля отсутствуют — применяются эвристики по названию ETF, реализованные в `domain/classification.py`.

`is_us_equity` обозначает наличие у ETF экспозиции на акции американских компаний. Этот признак не связан со страной регистрации фонда или биржей, на которой он торгуется.

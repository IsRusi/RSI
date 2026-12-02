# Market RSI Frontend

React + Vite frontend для отображения Composite RSI и RSI по ETF.

## Запуск

```bash
npm install
cp .env.example .env
npm run dev
```

По умолчанию frontend обращается к `http://localhost:8000`.
Если backend работает по другому адресу, укажи его в `VITE_API_URL` в `.env`.

## Сборка

```bash
npm run build
npm run preview
```

## Ожидаемые API-ответы

`GET /api/composite-rsi?period=max`

```json
{
  "points": [
    {"date": "2026-11-30", "value": 48.32, "constituents": 72}
  ]
}
```

`GET /api/etfs`

```json
{
  "as_of": "2026-11-30",
  "items": [
    {"ticker": "SPY", "name": "SPDR S&P 500 ETF Trust", "rsi": 52.1, "as_of": "2026-11-30"}
  ]
}
```

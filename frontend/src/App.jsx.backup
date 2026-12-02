
import React, {
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import Plot from "react-plotly.js";

const API_BASE = (
  import.meta.env?.VITE_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

function formatDate(value) {
  if (!value) return "—";

  const date = new Date(`${value}T00:00:00`);

  if (Number.isNaN(date.getTime())) return "—";

  return new Intl.DateTimeFormat("ru-RU", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  }).format(date);
}

function MarketChart({ data = [] }) {
  const chartData = useMemo(
    () =>
      [...data]
        .filter(
          (item) =>
            item.date &&
            item.value !== null &&
            item.value !== undefined &&
            Number.isFinite(Number(item.value)),
        )
        .sort((a, b) => a.date.localeCompare(b.date)),
    [data],
  );

  const dates = chartData.map((item) => item.date);
  const values = chartData.map((item) => Number(item.value));

  const levels = [
    { value: 20, color: "#26a69a" },
    { value: 50, color: "#787b86" },
    { value: 80, color: "#ef5350" },
  ];

  const traces = [
    {
      x: dates,
      y: values,
      type: "scatter",
      mode: "lines",
      name: "Composite RSI",
      line: {
        color: "#2962ff",
        width: 2,
      },
      customdata: chartData.map((item) => [
        item.constituents ?? "—",
      ]),
      hovertemplate:
        "<b>%{x}</b><br>" +
        "Composite RSI: %{y:.2f}<br>" +
        "ETF в расчёте: %{customdata[0]}" +
        "<extra></extra>",
    },
  ];

  const shapes = levels.map((level) => ({
    type: "line",
    xref: "paper",
    x0: 0,
    x1: 1,
    yref: "y",
    y0: level.value,
    y1: level.value,
    line: {
      color: level.color,
      width: 1,
      dash: level.value === 50 ? "dot" : "dash",
    },
  }));

  const annotations = levels.map((level) => ({
    xref: "paper",
    x: 1,
    xanchor: "left",
    yref: "y",
    y: level.value,
    text: String(level.value),
    showarrow: false,
    font: {
      color: level.color,
      size: 11,
    },
    bgcolor: "#131722",
  }));

  return (
    <div className="market-chart">
      {chartData.length === 0 ? (
        <div className="chart-empty">
          Нет данных для отображения
        </div>
      ) : (
        <Plot
          data={traces}
          layout={{
            autosize: true,
            height: 480,
            paper_bgcolor: "#131722",
            plot_bgcolor: "#131722",
            font: {
              color: "#d1d4dc",
              family: "Arial, sans-serif",
            },
            margin: {
              l: 55,
              r: 45,
              t: 65,
              b: 45,
            },
            hovermode: "x unified",
            dragmode: "pan",
            showlegend: false,
            shapes,
            annotations,
            xaxis: {
              type: "date",
              showgrid: true,
              gridcolor: "#2a2e39",
              linecolor: "#363a45",
              tickfont: {
                color: "#787b86",
              },
              rangeslider: {
                visible: false,
              },
              rangeselector: {
                bgcolor: "#1e222d",
                activecolor: "#2962ff",
                bordercolor: "#363a45",
                borderwidth: 1,
                font: {
                  color: "#d1d4dc",
                },
                buttons: [
                  {
                    count: 1,
                    label: "1M",
                    step: "month",
                    stepmode: "backward",
                  },
                  {
                    count: 3,
                    label: "3M",
                    step: "month",
                    stepmode: "backward",
                  },
                  {
                    count: 6,
                    label: "6M",
                    step: "month",
                    stepmode: "backward",
                  },
                  {
                    count: 1,
                    label: "1Y",
                    step: "year",
                    stepmode: "backward",
                  },
                  {
                    count: 5,
                    label: "5Y",
                    step: "year",
                    stepmode: "backward",
                  },
                  {
                    step: "all",
                    label: "ALL",
                  },
                ],
              },
            },
            yaxis: {
              title: {
                text: "RSI",
                font: {
                  color: "#787b86",
                },
              },
              range: [0, 100],
              dtick: 10,
              fixedrange: true,
              showgrid: true,
              autorange: false,
              gridcolor: "#2a2e39",
              zeroline: false,
              tickfont: {
                color: "#787b86",
              },
            },
            uirevision: "composite-rsi",
          }}
          config={{
            responsive: true,
            scrollZoom: true,
            displayModeBar: true,
            displaylogo: false,
            modeBarButtonsToRemove: [
              "select2d",
              "lasso2d",
              "autoScale2d",
            ],
            toImageButtonOptions: {
              format: "png",
              filename: "composite-rsi",
              height: 800,
              width: 1400,
              scale: 2,
            },
          }}
          style={{
            width: "100%",
            height: "100%",
          }}
          useResizeHandler
        />
      )}
    </div>
  );
}

export default function App() {
  const [series, setSeries] = useState([]);
  const [etfs, setEtfs] = useState([]);

  const [loadingChart, setLoadingChart] = useState(true);
  const [loadingEtfs, setLoadingEtfs] = useState(true);

  const [chartError, setChartError] = useState("");
  const [etfError, setEtfError] = useState("");

  const [updatedAt, setUpdatedAt] = useState(null);

  // Состояние фильтров таблицы
  const [searchQuery, setSearchQuery] = useState("");
  const [rsiFilter, setRsiFilter] = useState("all");
  const [sortOrder, setSortOrder] = useState("desc");

  const loadChart = useCallback(async (selectedPeriod, signal) => {
    const response = await fetch(
      `${API_BASE}/api/composite-rsi?period=${selectedPeriod}`,
      { signal },
    );

    if (!response.ok) {
      throw new Error(`Ошибка API: ${response.status}`);
    }

    const data = await response.json();

    setSeries(Array.isArray(data.points) ? data.points : []);
  }, []);

  // Загружаем всю историю, чтобы Plotly мог переключать периоды
  useEffect(() => {
    const controller = new AbortController();

    setLoadingChart(true);
    setChartError("");

    loadChart("max", controller.signal)
      .catch((error) => {
        if (error.name !== "AbortError") {
          setChartError(
            error.message || "Не удалось загрузить график.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoadingChart(false);
        }
      });

    return () => controller.abort();
  }, [loadChart]);

  // Загружаем список ETF
  useEffect(() => {
    const controller = new AbortController();

    fetch(`${API_BASE}/api/etfs`, {
      signal: controller.signal,
    })
      .then((response) => {
        if (!response.ok) {
          throw new Error(`Ошибка API: ${response.status}`);
        }

        return response.json();
      })
      .then((data) => {
        const rows = Array.isArray(data.items)
          ? data.items
          : [];

        setEtfs(rows);
        setUpdatedAt(data.as_of || null);
      })
      .catch((error) => {
        if (error.name !== "AbortError") {
          setEtfError(
            error.message || "Не удалось загрузить ETF.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoadingEtfs(false);
        }
      });

    return () => controller.abort();
  }, []);

  // Поиск, фильтрация и сортировка ETF
  const filteredEtfs = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();

    let result = etfs.filter((etf) => {
      const ticker = (etf.ticker ?? "").toLowerCase();
      const name = (etf.name ?? "").toLowerCase();

      const matchesSearch =
        !query ||
        ticker.includes(query) ||
        name.includes(query);

      const hasValidRsi =
        etf.rsi !== null &&
        etf.rsi !== undefined &&
        etf.rsi !== "" &&
        Number.isFinite(Number(etf.rsi));

      if (!matchesSearch || !hasValidRsi) {
        return false;
      }

      const rsi = Number(etf.rsi);

      switch (rsiFilter) {
        case "oversold":
          return rsi <= 20;

        case "neutral":
          return rsi > 20 && rsi < 80;

        case "overbought":
          return rsi >= 80;

        default:
          return true;
      }
    });

    result.sort((a, b) => {
      const difference =
        Number(a.rsi) - Number(b.rsi);

      return sortOrder === "asc"
        ? difference
        : -difference;
    });

    return result;
  }, [etfs, searchQuery, rsiFilter, sortOrder]);

  return (
    <main className="page">
      <header className="topbar">
        <div className="page-title">
          Индикатор состояния рынка США
        </div>
      </header>

      <div className="content">
        {/* Легенда графика */}
        <div className="chart-legend">
          <span>
            <i className="dot green" />
            Перепроданность &lt; 20
          </span>

          <span>
            <i className="dot red" />
            Перекупленность &gt; 80
          </span>
        </div>

        {/* График Composite RSI */}
        {loadingChart ? (
          <div className="status-card">
            Загружаю историю композитного RSI…
          </div>
        ) : chartError ? (
          <div className="error-card">
            Не удалось загрузить график: {chartError}.
            Проверь, запущен ли backend по адресу {API_BASE}.
          </div>
        ) : (
          <MarketChart data={series} />
        )}

        {/* Таблица ETF */}
        <section className="table-card">
          <div className="table-heading">
            <div>
              <h2>RSI по ETF</h2>

              <p className="muted">
                Последнее доступное значение для каждого фонда
              </p>
            </div>

            <div className="table-meta">
              <strong>
                {loadingEtfs ? "—" : filteredEtfs.length}
              </strong>
              <span>из {etfs.length} фондов</span>
            </div>
          </div>

          {loadingEtfs ? (
            <div className="status-card">
              Загружаю список ETF…
            </div>
          ) : etfError ? (
            <div className="error-card">
              Не удалось загрузить ETF: {etfError}.
              Проверь доступность backend.
            </div>
          ) : (
            <>
              {/* Фильтры */}
              <div className="table-filters">
                <div className="search-wrapper">
                  <span className="search-icon">⌕</span>

                  <input
                    type="text"
                    className="filter-search"
                    placeholder="Поиск по тикеру или названию..."
                    value={searchQuery}
                    onChange={(event) =>
                      setSearchQuery(event.target.value)
                    }
                  />
                </div>

                <select
                  className="filter-select"
                  value={rsiFilter}
                  onChange={(event) =>
                    setRsiFilter(event.target.value)
                  }
                >
                  <option value="all">
                    Все состояния RSI
                  </option>

                  <option value="oversold">
                    Перепроданность (≤ 20)
                  </option>

                  <option value="neutral">
                    Нейтральная зона (20–80)
                  </option>

                  <option value="overbought">
                    Перекупленность (≥ 80)
                  </option>
                </select>

                <select
                  className="filter-select"
                  value={sortOrder}
                  onChange={(event) =>
                    setSortOrder(event.target.value)
                  }
                >
                  <option value="desc">
                    RSI: сначала высокий
                  </option>

                  <option value="asc">
                    RSI: сначала низкий
                  </option>
                </select>
              </div>

              {filteredEtfs.length === 0 ? (
                <div className="empty-table">
                  По заданным условиям ETF не найдены.
                </div>
              ) : (
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Тикер</th>
                        <th>Название фонда</th>
                        <th>Последний RSI</th>
                        <th>Дата</th>
                      </tr>
                    </thead>

                    <tbody>
                      {filteredEtfs.map((etf) => {
                        const rsi = Number(etf.rsi);

                        const status =
                          rsi >= 80
                            ? "high"
                            : rsi <= 20
                              ? "low"
                              : "normal";

                        return (
                          <tr key={etf.ticker}>
                            <td className="ticker">
                              {etf.ticker}
                            </td>

                            <td className="fund-name">
                              {etf.name}
                            </td>

                            <td>
                              <span
                                className={`rsi-value ${status}`}
                              >
                                {rsi.toFixed(2)}
                              </span>
                            </td>

                            <td className="date-cell">
                              {formatDate(etf.as_of)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}

          {updatedAt && (
            <div className="data-note">
              Дата последнего обновления данных:{" "}
              {formatDate(updatedAt)}
            </div>
          )}
        </section>
      </div>
    </main>
  );
}

const styles = `
:root {
  font-family: Arial, sans-serif;
  color: #d1d4dc;
  background: #131722;
  font-synthesis: none;
}

* {
  box-sizing: border-box;
}

body {
  margin: 0;
  min-width: 320px;
  background: #131722;
}

button,
input,
select {
  font: inherit;
}

.page {
  min-height: 100vh;
  background: #131722;
}

.topbar {
  height: 68px;
  display: flex;
  align-items: center;
  padding: 0 max(24px, calc((100% - 1400px) / 2));
  background: #131722;
  border-bottom: 1px solid #2a2e39;
}

.page-title {
  color: #d1d4dc;
  font-size: 16px;
  font-weight: 600;
}

.content {
  max-width: 1400px;
  margin: 0 auto;
  padding: 32px 24px;
}

.chart-legend {
  display: flex;
  align-items: center;
  gap: 20px;
  margin-bottom: 10px;
  color: #a0a3ad;
  font-size: 12px;
}

.chart-legend span {
  display: flex;
  align-items: center;
  gap: 8px;
}

.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  display: inline-block;
}

.dot.green {
  background: #26a69a;
}

.dot.red {
  background: #ef5350;
}

.market-chart {
  width: 100%;
  min-width: 0;
  height: 480px;
  position: relative;
}

.chart-empty {
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #787b86;
  background: #131722;
  border-radius: 8px;
}

.table-card {
  margin-top: 20px;
  padding: 20px;
  background: #131722;
  border: 1px solid #2a2e39;
  border-radius: 4px;
  box-shadow: none;
}

.table-heading {
  display: flex;
  align-items: start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 18px;
}

.table-heading h2 {
  color: #d1d4dc;
}

.muted {
  color: #787b86;
  font-size: 13px;
}

.table-meta {
  display: flex;
  flex-direction: column;
  align-items: end;
  color: #787b86;
  font-size: 10px;
}

.table-meta strong {
  color: #d1d4dc;
  font-size: 23px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}

.table-filters {
  display: flex;
  gap: 10px;
  margin-bottom: 18px;
  flex-wrap: wrap;
}

.search-wrapper {
  position: relative;
  flex: 1;
  min-width: 200px;
}

.search-icon {
  position: absolute;
  left: 12px;
  top: 50%;
  transform: translateY(-50%);
  color: #787b86;
  font-size: 19px;
  pointer-events: none;
}

.filter-search,
.filter-select {
  height: 38px;
  padding: 0 12px;
  color: #d1d4dc;
  background: #1e222d;
  border: 1px solid #363a45;
  border-radius: 4px;
  font-size: 12px;
  outline: none;
}

.filter-search {
  width: 100%;
  padding-left: 36px;
}

.filter-select {
  min-width: 190px;
  cursor: pointer;
}

.filter-search:focus,
.filter-select:focus {
  border-color: #2962ff;
}

.filter-search::placeholder {
  color: #787b86;
}

.filter-select option {
  background: #1e222d;
  color: #d1d4dc;
}

.table-scroll {
  overflow-x: auto;
}

table {
  border-collapse: collapse;
  width: 100%;
  text-align: left;
}

th {
  padding: 11px 12px;
  color: #787b86;
  font-size: 10px;
  font-weight: 600;
  letter-spacing: .5px;
  text-transform: uppercase;
  background: #1e222d;
}

td {
  padding: 12px;
  color: #d1d4dc;
  border-bottom: 1px solid #2a2e39;
  font-size: 12px;
}

tbody tr:last-child td {
  border-bottom: 0;
}

tbody tr:hover {
  background: #1e222d;
}

.ticker {
  color: #d1d4dc;
  font-weight: 700;
  letter-spacing: .3px;
}

.fund-name {
  min-width: 240px;
  color: #a0a3ad;
}

.rsi-value {
  display: inline-block;
  min-width: 56px;
  padding: 4px 8px;
  border-radius: 6px;
  text-align: center;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.rsi-value.normal {
  color: #d1d4dc;
  background: #2a2e39;
}

.rsi-value.high {
  color: #ef5350;
  background: #3b2428;
}

.rsi-value.low {
  color: #26a69a;
  background: #1c3433;
}

.date-cell,
.data-note {
  color: #787b86;
}

.data-note {
  padding: 12px 12px 2px;
  font-size: 10px;
}

.status-card,
.empty-table {
  padding: 35px 15px;
  text-align: center;
  color: #787b86;
  font-size: 13px;
}

.error-card {
  padding: 16px;
  margin-top: 12px;
  border: 1px solid #5a3035;
  border-radius: 4px;
  background: #2b2025;
  color: #ef5350;
  font-size: 12px;
}

@media (max-width: 700px) {
  .content {
    padding: 24px 14px;
  }

  .topbar {
    padding: 0 14px;
  }

  .chart-legend {
    flex-wrap: wrap;
    gap: 10px 16px;
  }

  .table-card {
    padding: 14px 10px;
  }

  .table-heading {
    flex-direction: column;
  }

  .table-filters {
    flex-direction: column;
  }

  .search-wrapper {
    width: 100%;
  }

  .filter-search,
  .filter-select {
    width: 100%;
  }

  .market-chart {
    height: 380px;
  }

  .table-meta {
    align-items: start;
  }
}
`;

if (
  typeof document !== "undefined" &&
  !document.getElementById("market-rsi-styles")
) {
  const style = document.createElement("style");
  style.id = "market-rsi-styles";
  style.textContent = styles;
  document.head.appendChild(style);
}

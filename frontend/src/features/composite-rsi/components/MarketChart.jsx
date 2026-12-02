import { useMemo } from "react";
import Plot from "react-plotly.js";

const LEVELS = [
  { value: 20, color: "#26a69a" },
  { value: 50, color: "#787b86" },
  { value: 80, color: "#ef5350" },
];

export default function MarketChart({ data = [] }) {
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

  const initialDateRange = useMemo(() => {
    if (dates.length === 0) return undefined;

    const lastDate = dates[dates.length - 1];

    // Даты в формате YYYY-MM-DD обрабатываем без UTC-сдвига.
    const [year, month, day] = lastDate.split("-").map(Number);
    const endDate = new Date(year, month - 1, day);
    const startDate = new Date(endDate);

    startDate.setDate(startDate.getDate() - 30);

    const formatDate = (date) => {
      const y = date.getFullYear();
      const m = String(date.getMonth() + 1).padStart(2, "0");
      const d = String(date.getDate()).padStart(2, "0");

      return `${y}-${m}-${d}`;
    };

    return [formatDate(startDate), lastDate];
  }, [dates]);

  const traces = [
    {
      x: dates,
      y: values,
      type: "scatter",
      mode: "lines",
      name: "Composite RSI",
      line: { color: "#2962ff", width: 2 },
      customdata: chartData.map((item) => [item.constituents ?? "—"]),
      hovertemplate:
        "<b>%{x}</b><br>" +
        "Composite RSI: %{y:.2f}<br>" +
        "ETF в расчёте: %{customdata[0]}" +
        "<extra></extra>",
    },
  ];

  const shapes = LEVELS.map((level) => ({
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

  const annotations = LEVELS.map((level) => ({
    xref: "paper",
    x: 1,
    xanchor: "left",
    yref: "y",
    y: level.value,
    text: String(level.value),
    showarrow: false,
    font: { color: level.color, size: 11 },
    bgcolor: "#131722",
  }));

  if (chartData.length === 0) {
    return <div className="chart-empty">Нет данных для отображения</div>;
  }

  return (
    <div className="market-chart">
      <Plot
        data={traces}
        layout={{
          autosize: true,
          height: 480,
          paper_bgcolor: "#131722",
          plot_bgcolor: "#131722",
          font: { color: "#d1d4dc", family: "Arial, sans-serif" },
          margin: { l: 55, r: 45, t: 65, b: 45 },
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
            range: initialDateRange,
            tickfont: { color: "#787b86" },
            rangeslider: { visible: false },
            rangeselector: {
              bgcolor: "#1e222d",
              activecolor: "#2962ff",
              bordercolor: "#363a45",
              borderwidth: 1,
              font: { color: "#d1d4dc" },
              buttons: [
                { count: 1, label: "1M", step: "month", stepmode: "backward" },
                { count: 3, label: "3M", step: "month", stepmode: "backward" },
                { count: 6, label: "6M", step: "month", stepmode: "backward" },
                { count: 1, label: "1Y", step: "year", stepmode: "backward" },
                { count: 5, label: "5Y", step: "year", stepmode: "backward" },
                { step: "all", label: "ALL" },
              ],
            },
          },
          yaxis: {
            title: { text: "RSI", font: { color: "#787b86" } },
            range: [0, 100],
            dtick: 10,
            fixedrange: true,
            showgrid: true,
            autorange: false,
            gridcolor: "#2a2e39",
            zeroline: false,
            tickfont: { color: "#787b86" },
          },
          uirevision: "composite-rsi",
        }}
        config={{
          responsive: true,
          scrollZoom: true,
          displayModeBar: true,
          displaylogo: false,
          modeBarButtonsToRemove: ["select2d", "lasso2d", "autoScale2d"],
          toImageButtonOptions: {
            format: "png",
            filename: "composite-rsi",
            height: 800,
            width: 1400,
            scale: 2,
          },
        }}
        style={{ width: "100%", height: "100%" }}
        useResizeHandler
      />
    </div>
  );
}

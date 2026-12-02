import { useMemo, useState } from "react";
import MarketChart from "../features/composite-rsi/components/MarketChart.jsx";
import ChartLegend from "../features/composite-rsi/components/ChartLegend.jsx";
import { useCompositeRsi } from "../features/composite-rsi/hooks/useCompositeRsi.js";
import EtfTable from "../features/etf/components/EtfTable.jsx";
import EtfFilters from "../features/etf/components/EtfFilters.jsx";
import { useEtfs } from "../features/etf/hooks/useEtfs.js";
import { filterEtfs } from "../features/etf/utils/filterEtfs.js";
import Loader from "../shared/ui/Loader.jsx";

export default function App() {
  const {
    series,
    loading: loadingChart,
    error: chartError,
  } = useCompositeRsi();

  const {
    etfs,
    updatedAt,
    loading: loadingEtfs,
    error: etfError,
  } = useEtfs();

  const [searchQuery, setSearchQuery] = useState("");
  const [rsiFilter, setRsiFilter] = useState("all");
  const [sortOrder, setSortOrder] = useState("desc");

  const filteredEtfs = useMemo(
    () => filterEtfs(etfs, { searchQuery, rsiFilter, sortOrder }),
    [etfs, searchQuery, rsiFilter, sortOrder],
  );

  const validEtfCount = useMemo(
    () => etfs.filter((etf) => Number.isFinite(Number(etf.rsi)) && etf.rsi !== null && etf.rsi !== "").length,
    [etfs],
  );

  return (
    <main className="page">
      <header className="topbar">
        <div className="page-title">Индикатор состояния рынка США</div>
      </header>

      <div className="content">
        <ChartLegend />

        {loadingChart ? (
          <Loader>Загружаю историю композитного RSI…</Loader>
        ) : chartError ? (
          <div className="error-card">
            Не удалось загрузить график: {chartError}
          </div>
        ) : (
          <MarketChart data={series} />
        )}

        <section className="table-card">
          <div className="table-heading">
            <div>
              <h2>RSI по ETF</h2>
              <p className="muted">Последнее доступное значение для каждого фонда</p>
            </div>
            <div className="table-meta">
              <strong>{loadingEtfs ? "—" : filteredEtfs.length}</strong>
              <span>из {validEtfCount} фондов</span>
            </div>
          </div>

          {loadingEtfs ? (
            <Loader>Загружаю список ETF…</Loader>
          ) : etfError ? (
            <div className="error-card">Не удалось загрузить ETF: {etfError}</div>
          ) : (
            <>
              <EtfFilters
                searchQuery={searchQuery}
                onSearchChange={setSearchQuery}
                rsiFilter={rsiFilter}
                onRsiFilterChange={setRsiFilter}
                sortOrder={sortOrder}
                onSortOrderChange={setSortOrder}
              />
              <EtfTable etfs={filteredEtfs} />
            </>
          )}

          {updatedAt && (
            <div className="data-note">
              Дата последнего обновления данных: {updatedAt}
            </div>
          )}
        </section>
      </div>
    </main>
  );
}

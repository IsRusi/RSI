export default function EtfFilters({
  searchQuery,
  onSearchChange,
  rsiFilter,
  onRsiFilterChange,
  sortOrder,
  onSortOrderChange,
}) {
  return (
    <div className="table-filters">
      <div className="search-wrapper">
        <span className="search-icon" aria-hidden="true">⌕</span>
        <input
          type="search"
          className="filter-search"
          placeholder="Поиск по тикеру или названию..."
          value={searchQuery}
          onChange={(event) => onSearchChange(event.target.value)}
          aria-label="Поиск ETF"
        />
      </div>

      <select
        className="filter-select"
        value={rsiFilter}
        onChange={(event) => onRsiFilterChange(event.target.value)}
        aria-label="Фильтр по состоянию RSI"
      >
        <option value="all">Все состояния RSI</option>
        <option value="oversold">Перепроданность (≤ 20)</option>
        <option value="neutral">Нейтральная зона (20–80)</option>
        <option value="overbought">Перекупленность (≥ 80)</option>
      </select>

      <select
        className="filter-select"
        value={sortOrder}
        onChange={(event) => onSortOrderChange(event.target.value)}
        aria-label="Сортировка по RSI"
      >
        <option value="desc">RSI: сначала высокий</option>
        <option value="asc">RSI: сначала низкий</option>
      </select>
    </div>
  );
}

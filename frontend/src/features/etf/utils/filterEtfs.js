export function filterEtfs(
  etfs,
  { searchQuery = "", rsiFilter = "all", sortOrder = "desc" } = {},
) {
  const query = searchQuery.trim().toLowerCase();

  const result = etfs.filter((etf) => {
    const ticker = String(etf.ticker ?? "").toLowerCase();
    const name = String(etf.name ?? "").toLowerCase();

    const hasValidRsi =
      etf.rsi !== null &&
      etf.rsi !== undefined &&
      etf.rsi !== "" &&
      Number.isFinite(Number(etf.rsi));

    if (!hasValidRsi) return false;

    const matchesSearch = !query || ticker.includes(query) || name.includes(query);
    if (!matchesSearch) return false;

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

  return result.sort((a, b) => {
    const difference = Number(a.rsi) - Number(b.rsi);
    return sortOrder === "asc" ? difference : -difference;
  });
}

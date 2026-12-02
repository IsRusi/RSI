export default function ChartLegend() {
  return (
    <div className="chart-legend">
      <span><i className="dot green" />Перепроданность ≤ 20</span>
      <span><i className="dot red" />Перекупленность ≥ 80</span>
    </div>
  );
}

import { formatDate } from "../../../shared/lib/formatDate.js";

export default function EtfTableRow({ etf }) {
  const rsi = Number(etf.rsi);
  const status = rsi >= 80 ? "high" : rsi <= 20 ? "low" : "normal";

  return (
    <tr>
      <td className="ticker">{etf.ticker}</td>
      <td className="fund-name">{etf.name}</td>
      <td>
        <span className={`rsi-value ${status}`}>{rsi.toFixed(2)}</span>
      </td>
      <td className="date-cell">{formatDate(etf.as_of)}</td>
    </tr>
  );
}

import EtfTableRow from "./EtfTableRow.jsx";

export default function EtfTable({ etfs = [] }) {
  if (etfs.length === 0) {
    return <div className="empty-table">По заданным условиям ETF не найдены.</div>;
  }

  return (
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
          {etfs.map((etf) => (
            <EtfTableRow key={etf.ticker} etf={etf} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

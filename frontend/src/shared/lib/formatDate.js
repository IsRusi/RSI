export function formatDate(value) {
  if (!value) return "—";

  // Для даты YYYY-MM-DD фиксируем локальное время, чтобы избежать сдвига дня.
  const date = new Date(`${value}T00:00:00`);

  if (Number.isNaN(date.getTime())) return "—";

  return new Intl.DateTimeFormat("ru-RU", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  }).format(date);
}

import { useEffect, useState } from "react";
import { fetchEtfs } from "../api/etfApi.js";

export function useEtfs() {
  const [etfs, setEtfs] = useState([]);
  const [updatedAt, setUpdatedAt] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      setLoading(true);
      setError("");

      try {
        const data = await fetchEtfs(controller.signal);
        setEtfs(Array.isArray(data.items) ? data.items : []);
        setUpdatedAt(data.as_of || null);
      } catch (err) {
        if (err.name !== "AbortError") {
          setError(err.message || "Не удалось загрузить ETF.");
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    load();
    return () => controller.abort();
  }, []);

  return { etfs, updatedAt, loading, error };
}

import { useEffect, useState } from "react";
import { fetchCompositeRsi } from "../api/compositeRsiApi.js";

export function useCompositeRsi() {
  const [series, setSeries] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      setLoading(true);
      setError("");

      try {
        const data = await fetchCompositeRsi("max", controller.signal);
        setSeries(Array.isArray(data.points) ? data.points : []);
      } catch (err) {
        if (err.name !== "AbortError") {
          setError(err.message || "Не удалось загрузить график.");
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    load();
    return () => controller.abort();
  }, []);

  return { series, loading, error };
}

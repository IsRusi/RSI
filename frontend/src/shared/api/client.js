const API_BASE = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

export async function apiGet(path, { signal } = {}) {
  const response = await fetch(`${API_BASE}${path}`, { signal });

  if (!response.ok) {
    throw new Error(`Ошибка API: ${response.status}`);
  }

  return response.json();
}

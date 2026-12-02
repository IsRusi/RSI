import { apiGet } from "../../../shared/api/client.js";

export function fetchCompositeRsi(period = "max", signal) {
  return apiGet(`/api/composite-rsi?period=${encodeURIComponent(period)}`, { signal });
}

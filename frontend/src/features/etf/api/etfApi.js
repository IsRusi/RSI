import { apiGet } from "../../../shared/api/client.js";

export function fetchEtfs(signal) {
  return apiGet("/api/etfs", { signal });
}

const getApiKey = () =>
  typeof window !== "undefined" ? localStorage.getItem("sm_api_key") || "" : "";

export const apiHeaders = () => ({
  "Content-Type": "application/json",
  "X-API-Key": getApiKey(),
});

export async function apiFetch<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...options,
    headers: { ...apiHeaders(), ...(options?.headers ?? {}) },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

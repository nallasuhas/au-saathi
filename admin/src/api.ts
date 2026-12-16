import { useCallback, useEffect, useState } from "react";

const KEY = "au-saathi-admin";
export const getToken = () => sessionStorage.getItem(KEY) ?? "";
export const setToken = (token: string) => sessionStorage.setItem(KEY, token);
export const clearToken = () => sessionStorage.removeItem(KEY);

export interface TabProps { onSignedOut: (why?: string) => void }

export class ApiError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

const MESSAGES: Record<number, string> = {
  401: "That token is not correct.",
  429: "Too many wrong tokens. Wait a minute and try again.",
  503: "The dashboard is off. Set ADMIN_TOKEN (16 characters or more) in the server's .env file and restart the API.",
};

export async function call<T>(path: string, body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`/admin/v1/${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: { Authorization: `Bearer ${getToken()}`, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "The API is not answering. Is it running on port 8000?");
  }
  if (!r.ok) throw new ApiError(r.status, MESSAGES[r.status] ?? `The API is not answering properly (error ${r.status}). Is it running on port 8000?`);
  return r.status === 204 || r.headers.get("content-length") === "0" ? (undefined as T) : r.json();
}

/** Load one endpoint. `every` repeats it, in milliseconds, for work in progress. */
export function useData<T>(path: string, { onSignedOut }: TabProps, every?: (data: T | null) => number | undefined) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    try {
      setData(await call<T>(path));
      setError("");
    } catch (e) {
      const { status, message } = e as ApiError;
      if (status in MESSAGES) onSignedOut(message);
      else setError(message);
    }
    // onSignedOut is a new function on every render and never changes what is loaded.
  }, [path]);
  useEffect(() => { void load(); }, [load]);
  const wait = every?.(data);
  useEffect(() => {
    if (!wait) return;
    const timer = setInterval(load, wait);
    return () => clearInterval(timer);
  }, [wait, load]);
  return { data, error, load };
}

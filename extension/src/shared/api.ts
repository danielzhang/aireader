/** 本地运行时接口封装。只访问 127.0.0.1，被 manifest 的 host_permissions 限定。 */

import type { Feed, Status, TriggerResult } from "./types";

export const BASE_URL = "http://127.0.0.1:8787";

export class HttpError extends Error {
  readonly status: number;

  constructor(status: number) {
    super(`HTTP ${status}`);
    this.status = status;
    this.name = "HttpError";
  }
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, { cache: "no-store", ...(init ?? {}) });
  if (!resp.ok) throw new HttpError(resp.status);
  return (await resp.json()) as T;
}

export function getFeed(date?: string | null): Promise<Feed> {
  const url = date ? `${BASE_URL}/feed.json?date=${encodeURIComponent(date)}` : `${BASE_URL}/feed.json`;
  return fetchJson<Feed>(url);
}

export function getStatus(): Promise<Status> {
  return fetchJson<Status>(`${BASE_URL}/status.json`);
}

export async function triggerRun(force: boolean): Promise<TriggerResult> {
  let resp: Response;
  try {
    resp = await fetch(`${BASE_URL}/run`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ force }),
    });
  } catch (err) {
    return { ok: false, reason: String(err instanceof Error ? err.message : err) };
  }

  if (resp.status === 429) {
    const data = (await resp.json().catch(() => ({}))) as { remaining?: number };
    return { ok: false, reason: "cooldown", remaining: data.remaining ?? 0 };
  }
  if (resp.status === 409) return { ok: false, reason: "running" };
  if (!resp.ok) return { ok: false, reason: `HTTP ${resp.status}` };
  return { ok: true };
}

/** 轻量结构校验：结构不符时降级提示，而不是白屏。对应 backend 的 feed.schema.json。 */

import type { Feed, FeedItem } from "./types";

export interface FeedCheck {
  ok: boolean;
  detail?: string;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isItem(value: unknown): value is FeedItem {
  if (!isObject(value)) return false;
  return (
    typeof value.id === "string" &&
    typeof value.title === "string" &&
    typeof value.url === "string" &&
    typeof value.score === "number" &&
    (value.tags === undefined || Array.isArray(value.tags))
  );
}

export function checkFeed(value: unknown): FeedCheck {
  if (!isObject(value)) return { ok: false, detail: "root" };
  if (typeof value.data_date !== "string") return { ok: false, detail: "data_date" };
  if (!Array.isArray(value.items)) return { ok: false, detail: "items" };
  if (value.categories !== undefined && !Array.isArray(value.categories)) {
    return { ok: false, detail: "categories" };
  }
  const bad = value.items.find((item) => !isItem(item));
  if (bad !== undefined) return { ok: false, detail: "items[].{id,title,url,score}" };
  return { ok: true };
}

export function asFeed(value: unknown): Feed | null {
  return checkFeed(value).ok ? (value as Feed) : null;
}

/** 与本地运行时的数据契约（对应 backend 的 feed.schema.json）。 */

export interface FeedScores {
  freshness?: number;
  growth?: number;
  heat?: number;
  trust?: number;
}

export interface FeedItem {
  id: string;
  title: string;
  url: string;
  source: string;
  domain: string;
  category: string;
  published_at: string | null;
  summary: string;
  scores?: FeedScores;
  score: number;
  reason?: string;
  tags?: string[];
  pinned?: boolean;
  heat_sources?: number;
}

export interface FeedCategory {
  name: string;
  count: number;
}

export interface Feed {
  data_date: string;
  generated_at: string;
  stale: boolean;
  engine: string;
  provider: string;
  stages?: Record<string, string>;
  stats?: Record<string, unknown>;
  categories?: FeedCategory[];
  items: FeedItem[];
}

export interface Status {
  state: string;
  stage: string | null;
  last_success_at: string | null;
  last_error: string | null;
  cooldown_until: string | null;
  cooldown_remaining?: number;
  engine: string | null;
  today?: string;
  dates?: string[];
  progress?: { done: number; total: number } | null;
}

export interface StoredState {
  feed: Feed | null;
  status: Status | null;
  error: string | null;
  errorDetail: string | null;
  readIds: string[];
  fetchedAt: number | null;
}

export type PopupRequest =
  | { type: "refresh" }
  | { type: "state" }
  | { type: "markRead"; id: string }
  | { type: "markAllRead" }
  | { type: "regenerate" };

export type TriggerResult =
  | { ok: true }
  | { ok: false; reason: "cooldown"; remaining: number }
  | { ok: false; reason: "running" }
  | { ok: false; reason: string };

/** 弹窗渲染：只负责把状态画成 DOM，不持有状态、不发请求。 */

import { t } from "../shared/messages";
import { relativeTime, todayStr } from "../shared/time";
import type { Feed, FeedItem, Status } from "../shared/types";

export interface PopupState {
  feed: Feed | null;
  status: Status | null;
  error: string | null;
  errorDetail: string | null;
  readIds: Set<string>;
  dates: string[];
  selectedDate: string | null;
  category: string; // "" 表示「全部」
  query: string;
}

export interface RenderActions {
  openDate(date: string | null): void;
  selectCategory(name: string): void;
  markRead(id: string): void;
  retry(): void;
}

const STAGE_KEYS: Record<string, string> = {
  fetch: "stageFetch",
  prefilter: "stagePrefilter",
  score: "stageScore",
  select: "stageSelect",
  persist: "stagePersist",
};

const INCOMPATIBLE = "feed_incompatible";

function byId<T extends HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (!node) throw new Error(`missing element #${id}`);
  return node as T;
}

export function shortDate(date: string): string {
  if (date === todayStr()) return t("today", undefined, "今天");
  const [, month, day] = date.split("-");
  return `${month}-${day}`;
}

function scoreClass(score: number): string {
  if (score >= 85) return "high";
  if (score >= 70) return "mid";
  return "low";
}

function visibleItems(state: PopupState): FeedItem[] {
  const items = state.feed?.items ?? [];
  const query = state.query.trim().toLowerCase();
  return items.filter((item) => {
    if (state.category && item.category !== state.category) return false;
    if (!query) return true;
    return [item.title, item.source, item.summary, (item.tags ?? []).join(" ")]
      .join(" ")
      .toLowerCase()
      .includes(query);
  });
}

function renderStatusBar(state: PopupState): void {
  const bar = byId("statusbar");
  const text = byId("statusText");
  const action = byId<HTMLButtonElement>("statusAction");

  bar.className = "statusbar";
  action.classList.add("hidden");
  action.disabled = false;

  if (state.error) {
    bar.classList.add("err");
    text.textContent = state.error === INCOMPATIBLE ? t("feedIncompatible") : t("subtitleOffline");
    action.textContent = t("retry", undefined, "重试");
    action.classList.remove("hidden");
    return;
  }

  const status = state.status;
  if (status?.state === "running") {
    const stageKey = status.stage ? STAGE_KEYS[status.stage] : undefined;
    const stage = stageKey ? t(stageKey) : t("stageUnknown");
    text.textContent = t("generatingStage", [stage]);
    return;
  }

  if (status?.state === "failed") {
    bar.classList.add("err");
    text.textContent = t("failedPrefix", [(status.last_error || t("unknownError")).slice(0, 40)]);
    action.textContent = t("retry", undefined, "重试");
    action.classList.remove("hidden");
    return;
  }

  if (state.feed && (state.feed.stale || state.feed.data_date !== todayStr())) {
    bar.classList.add("warn");
    text.textContent = t("showingStale", [state.feed.data_date]);
    action.textContent = t("backfill");
    action.classList.remove("hidden");
    return;
  }

  bar.classList.add("hidden");
}

function renderDates(state: PopupState, actions: RenderActions): void {
  const container = byId("dates");
  const dates = new Set(state.dates);
  dates.add(todayStr());
  const ordered = [...dates].sort().reverse().slice(0, 7);
  container.textContent = "";

  for (const date of ordered) {
    const chip = document.createElement("button");
    const active = (state.selectedDate ?? state.feed?.data_date) === date;
    chip.className = `chip date${active ? " active" : ""}`;
    chip.textContent = shortDate(date);
    chip.addEventListener("click", () => actions.openDate(date));
    container.appendChild(chip);
  }
}

function renderChips(state: PopupState, actions: RenderActions): void {
  const container = byId("chips");
  const items = state.feed?.items ?? [];
  const counts = new Map<string, number>();
  for (const item of items) counts.set(item.category, (counts.get(item.category) ?? 0) + 1);

  const names = [
    { key: "", label: t("chipAll", undefined, "全部"), count: items.length },
    ...((state.feed?.categories ?? []).map((category) => ({
      key: category.name,
      label: category.name,
      count: counts.get(category.name) ?? 0,
    }))),
  ];

  container.textContent = "";
  for (const name of names) {
    const chip = document.createElement("button");
    chip.className = `chip${state.category === name.key ? " active" : ""}`;
    chip.textContent = name.label;
    const num = document.createElement("span");
    num.className = "num";
    num.textContent = String(name.count);
    chip.appendChild(num);
    chip.addEventListener("click", () => actions.selectCategory(name.key));
    container.appendChild(chip);
  }
}

function renderItem(state: PopupState, item: FeedItem, actions: RenderActions): HTMLElement {
  const node = document.createElement("a");
  node.className = `item${state.readIds.has(item.id) ? " read" : ""}`;
  node.href = item.url;
  node.target = "_blank";
  node.rel = "noopener noreferrer";
  if (item.reason) node.title = item.reason;

  const head = document.createElement("div");
  head.className = "item-head";

  const score = document.createElement("span");
  score.className = `score ${scoreClass(item.score)}`;
  score.textContent = String(item.score);
  const scores = item.scores ?? {};
  score.title = t("scoreTooltip", [
    String(Math.round((scores.freshness ?? 0) * 100)),
    String(scores.growth ?? 0),
    String(scores.heat ?? 0),
    String(scores.trust ?? 1),
  ]);

  const title = document.createElement("div");
  title.className = "title";
  title.textContent = item.title;

  head.append(score, title);
  node.appendChild(head);

  const meta = document.createElement("div");
  meta.className = "meta";
  const parts = [item.source, relativeTime(item.published_at)].filter(Boolean) as string[];
  parts.forEach((value, index) => {
    if (index > 0) {
      const dot = document.createElement("span");
      dot.className = "dot";
      dot.textContent = "·";
      meta.appendChild(dot);
    }
    const span = document.createElement("span");
    span.textContent = value;
    meta.appendChild(span);
  });

  if ((item.heat_sources ?? 0) >= 3) {
    const heat = document.createElement("span");
    heat.className = "heat";
    heat.textContent = t("heatSources", [String(item.heat_sources)]);
    meta.appendChild(heat);
  }
  if (item.pinned) {
    const pin = document.createElement("span");
    pin.className = "pin";
    pin.textContent = t("pinned", undefined, "重点");
    meta.appendChild(pin);
  }
  node.appendChild(meta);

  if (item.summary) {
    const summary = document.createElement("div");
    summary.className = "summary";
    summary.textContent = item.summary;
    node.appendChild(summary);
  }

  if (item.tags?.length) {
    const tags = document.createElement("div");
    tags.className = "tags";
    for (const tag of item.tags.slice(0, 4)) {
      const span = document.createElement("span");
      span.className = "tag";
      span.textContent = tag;
      tags.appendChild(span);
    }
    node.appendChild(tags);
  }

  node.addEventListener("click", () => {
    actions.markRead(item.id);
    node.classList.add("read");
  });

  return node;
}

function renderEmpty(emoji: string, text: string, command?: string): void {
  const list = byId("list");
  const wrap = document.createElement("div");
  wrap.className = "state";
  const icon = document.createElement("span");
  icon.className = "emoji";
  icon.textContent = emoji;
  wrap.appendChild(icon);
  wrap.appendChild(document.createTextNode(text));
  if (command) {
    const code = document.createElement("code");
    code.textContent = command;
    wrap.appendChild(code);
  }
  list.textContent = "";
  list.appendChild(wrap);
}

export function renderSubtitle(state: PopupState): void {
  const subtitle = byId("subtitle");
  if (!state.feed) {
    subtitle.textContent = state.error ? t("subtitleOffline") : t("subtitleLoading");
    return;
  }
  const total = state.feed.items.length;
  const unread = state.feed.items.filter((item) => !state.readIds.has(item.id)).length;
  subtitle.textContent = t("subtitleUnread", [String(unread), String(total)]);
}

function renderFooter(state: PopupState): void {
  const engine = byId("engine");
  const regen = byId<HTMLButtonElement>("regen");
  if (!state.feed) {
    engine.textContent = "";
    engine.className = "engine";
  } else {
    const label = state.feed.engine === "rules" ? t("engineRules") : t("engineModel");
    engine.textContent = t("engineSummary", [label, relativeTime(state.feed.generated_at)]);
    engine.className = `engine${state.feed.engine !== "rules" ? " llm" : ""}`;
  }
  regen.disabled = state.status?.state === "running";
}

export function render(state: PopupState, actions: RenderActions): void {
  renderStatusBar(state);
  renderDates(state, actions);
  renderChips(state, actions);
  renderSubtitle(state);

  const list = byId("list");
  const items = visibleItems(state);

  if (state.error === INCOMPATIBLE) {
    renderEmpty("⚠️", t("feedIncompatibleHint", [state.errorDetail ?? "-"]));
  } else if (state.error) {
    renderEmpty("🔌", t("offlineHint"), t("offlineCommand"));
  } else if (!state.feed) {
    const running = state.status?.state === "running";
    renderEmpty(running ? "⏳" : "☕️", running ? t("emptyRunning") : t("emptyNoFeed"));
  } else if (!items.length) {
    renderEmpty("🔍", state.query || state.category ? t("emptyNoMatch") : t("emptyNoItems"));
  } else {
    const frag = document.createDocumentFragment();
    for (const item of items) frag.appendChild(renderItem(state, item, actions));
    list.textContent = "";
    list.appendChild(frag);
  }

  renderFooter(state);
}

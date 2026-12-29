/** 弹窗入口：加载状态、拉取结果、绑定交互。 */

import { HttpError, getFeed } from "../shared/api";
import { t } from "../shared/messages";
import type { PopupRequest, StoredState, TriggerResult } from "../shared/types";
import { render, renderSubtitle, type PopupState, type RenderActions } from "./render";
import { todayStr } from "../shared/time";
import "./styles.css";

const state: PopupState = {
  feed: null,
  status: null,
  error: null,
  errorDetail: null,
  readIds: new Set<string>(),
  dates: [],
  selectedDate: null,
  category: "",
  query: "",
};

let pollTimer: number | null = null;

function byId<T extends HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (!node) throw new Error(`missing element #${id}`);
  return node as T;
}

const actions: RenderActions = {
  openDate(date) {
    void loadFeed(date);
  },
  selectCategory(name) {
    state.category = name;
    render(state, actions);
  },
  markRead(id) {
    state.readIds.add(id);
    void chrome.runtime.sendMessage({ type: "markRead", id } satisfies PopupRequest);
    renderSubtitle(state);
  },
  retry() {
    void (async () => {
      await chrome.runtime.sendMessage({ type: "refresh" } satisfies PopupRequest);
      await init();
      startPolling();
    })();
  },
};

// ---------------------------------------------------------------- 数据

async function loadState(): Promise<void> {
  const data = (await chrome.runtime.sendMessage({ type: "state" } satisfies PopupRequest)) as
    | Partial<StoredState>
    | undefined;
  state.readIds = new Set(data?.readIds ?? []);
  state.status = data?.status ?? null;
  state.error = data?.error ?? null;
  state.errorDetail = data?.errorDetail ?? null;
  state.dates = data?.status?.dates ?? [];
  if (data?.feed) {
    state.feed = data.feed;
    state.selectedDate = state.selectedDate ?? data.feed.data_date;
  }
}

async function loadFeed(date: string | null): Promise<void> {
  try {
    state.feed = await getFeed(date);
    state.selectedDate = state.feed.data_date;
    if (state.error !== "feed_incompatible") state.error = null;
  } catch (err) {
    if (err instanceof HttpError && err.status === 404) {
      state.feed = null;
      state.selectedDate = date;
      state.error = null;
    } else {
      state.error = String(err instanceof Error ? err.message : err);
    }
  }
  render(state, actions);
}

function startPolling(): void {
  if (pollTimer !== null) return;
  pollTimer = window.setInterval(async () => {
    await loadState();
    const running = state.status?.state === "running";
    render(state, actions);
    if (!running) {
      const target = state.selectedDate === todayStr() ? null : state.selectedDate;
      await loadFeed(target);
      if (pollTimer !== null) {
        window.clearInterval(pollTimer);
        pollTimer = null;
      }
    }
  }, 3000);
}

async function init(): Promise<void> {
  applyStaticLabels();
  await loadState();
  render(state, actions);
  if (!state.feed) await loadFeed(null);
  if (state.status?.state === "running") startPolling();
}

function applyStaticLabels(): void {
  byId("appName").textContent = t("appName", undefined, "AI Reader");
  byId("refresh").title = t("refresh", undefined, "Refresh");
  byId("refresh").textContent = "⟳";
  byId("settings").title = t("openOptions", undefined, "Settings");
  byId("settings").textContent = "⚙";
  byId("regen").textContent = t("regen", undefined, "Regenerate");
  byId<HTMLInputElement>("search").placeholder = t("searchPlaceholder");
}

// ---------------------------------------------------------------- 事件

byId("refresh").addEventListener("click", async () => {
  const button = byId("refresh");
  button.classList.add("spinning");
  await chrome.runtime.sendMessage({ type: "refresh" } satisfies PopupRequest);
  await init();
  button.classList.remove("spinning");
});

byId("statusAction").addEventListener("click", async () => {
  const button = byId<HTMLButtonElement>("statusAction");
  button.disabled = true;
  await chrome.runtime.sendMessage({ type: "refresh" } satisfies PopupRequest);
  await new Promise((resolve) => setTimeout(resolve, 800));
  await init();
  startPolling();
});

byId("regen").addEventListener("click", async () => {
  const last = state.feed ? new Date(state.feed.generated_at).toLocaleString() : t("never");
  if (!confirm(t("regenConfirm", [last]))) return;

  byId<HTMLButtonElement>("regen").disabled = true;
  const result = (await chrome.runtime.sendMessage({ type: "regenerate" } satisfies PopupRequest)) as
    | TriggerResult
    | undefined;

  if (result && !result.ok) {
    if (result.reason === "cooldown" && "remaining" in result) {
      alert(t("cooldownAlert", [String(result.remaining)]));
    } else if (result.reason === "running") {
      alert(t("runningAlert"));
    } else {
      alert(t("failedAlert", [String(result.reason)]));
    }
  }
  await init();
  startPolling();
});

byId("settings").addEventListener("click", () => {
  void chrome.runtime.openOptionsPage();
});

let searchTimer: number | null = null;
byId<HTMLInputElement>("search").addEventListener("input", (event) => {
  const value = (event.target as HTMLInputElement).value;
  if (searchTimer !== null) window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => {
    state.query = value;
    render(state, actions);
  }, 120);
});

void init();

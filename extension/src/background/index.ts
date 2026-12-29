/** 后台：轮询本地运行时，维护缓存、角标与已读状态。 */

import { HttpError, getFeed, getStatus, triggerRun } from "../shared/api";
import { checkFeed } from "../shared/feed";
import type { Feed, FeedItem, PopupRequest, Status, StoredState, TriggerResult } from "../shared/types";

const ALARM = "refresh-feed";
const REFRESH_MINUTES = 30;
const MAX_READ_IDS = 800;

const todayStr = (): string => new Date().toLocaleDateString("sv-SE"); // YYYY-MM-DD，本地时区

async function readIds(): Promise<string[]> {
  const stored = await chrome.storage.local.get("readIds");
  const ids = stored.readIds as string[] | undefined;
  return Array.isArray(ids) ? ids : [];
}

async function setBadge(items: FeedItem[], readIds: string[]): Promise<void> {
  const unread = items.filter((item) => !readIds.includes(item.id)).length;
  await chrome.action.setBadgeBackgroundColor({ color: "#2563eb" });
  await chrome.action.setBadgeText({ text: unread > 0 ? String(unread) : "" });
}

async function setOffline(error: string): Promise<void> {
  await chrome.storage.local.set({ error, errorDetail: null });
  await chrome.action.setBadgeBackgroundColor({ color: "#dc2626" });
  await chrome.action.setBadgeText({ text: "!" });
}

async function refresh(): Promise<{ ok: boolean; error?: string }> {
  let status: Status;
  try {
    status = await getStatus();
  } catch (err) {
    const message = String(err instanceof Error ? err.message : err);
    await setOffline(message);
    return { ok: false, error: message };
  }

  let feed: Feed | null = null;
  let error: string | null = null;
  let errorDetail: string | null = null;
  try {
    const raw = await getFeed();
    const check = checkFeed(raw);
    if (check.ok) {
      feed = raw as Feed;
    } else {
      // 结构不匹配：明确提示升级，而不是渲染一半后白屏
      error = "feed_incompatible";
      errorDetail = check.detail ?? null;
    }
  } catch (err) {
    // 404 表示今天还没有结果，其他错误按「无数据」处理，状态仍可展示
    if (!(err instanceof HttpError && err.status === 404)) {
      error = String(err instanceof Error ? err.message : err);
    }
  }

  const ids = await readIds();
  const liveIds = new Set((feed?.items ?? []).map((item) => item.id));
  const trimmed = ids.filter((id) => liveIds.has(id)).slice(-MAX_READ_IDS);

  await chrome.storage.local.set({
    feed,
    status,
    fetchedAt: Date.now(),
    error,
    errorDetail,
    readIds: trimmed,
  });
  await setBadge(feed?.items ?? [], trimmed);

  const stale = !feed || feed.data_date !== todayStr() || feed.stale;
  if (stale && status.state !== "running" && (status.cooldown_remaining ?? 0) === 0) {
    void triggerRun(false);
  }
  return { ok: error === null };
}

async function markRead(id: string): Promise<void> {
  const ids = await readIds();
  if (!ids.includes(id)) {
    ids.push(id);
    await chrome.storage.local.set({ readIds: ids });
  }
  const stored = await chrome.storage.local.get("feed");
  const feed = stored.feed as Feed | null;
  await setBadge(feed?.items ?? [], ids);
}

async function markAllRead(): Promise<void> {
  const stored = await chrome.storage.local.get("feed");
  const feed = stored.feed as Feed | null;
  const ids = (feed?.items ?? []).map((item) => item.id).slice(-MAX_READ_IDS);
  await chrome.storage.local.set({ readIds: ids });
  await setBadge([], []);
}

async function handleRegenerate(): Promise<TriggerResult> {
  const result = await triggerRun(true);
  if (result.ok) await refresh();
  return result;
}

chrome.runtime.onInstalled.addListener(async () => {
  await chrome.alarms.create(ALARM, { delayInMinutes: 1, periodInMinutes: REFRESH_MINUTES });
  await refresh();
});

chrome.runtime.onStartup.addListener(async () => {
  await chrome.alarms.create(ALARM, { delayInMinutes: 1, periodInMinutes: REFRESH_MINUTES });
  await refresh();
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === ALARM) void refresh();
});

chrome.runtime.onMessage.addListener((message: PopupRequest, _sender, sendResponse) => {
  const run = async (): Promise<unknown> => {
    switch (message.type) {
      case "refresh":
        return refresh();
      case "state": {
        const stored = (await chrome.storage.local.get([
          "feed",
          "status",
          "error",
          "errorDetail",
          "readIds",
          "fetchedAt",
        ])) as Partial<StoredState>;
        return { ...stored, readIds: stored.readIds ?? [] };
      }
      case "markRead":
        await markRead(message.id);
        return { ok: true };
      case "markAllRead":
        await markAllRead();
        return { ok: true };
      case "regenerate":
        return handleRegenerate();
      default:
        return null;
    }
  };

  run().then(sendResponse);
  return true; // 异步回包
});

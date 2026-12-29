/** 选项页：展示运行时状态、配置路径与常用命令，提供一键盘点动作。 */

import { getFeed, getStatus } from "../shared/api";
import { t } from "../shared/messages";
import { relativeTime } from "../shared/time";
import type { Feed, PopupRequest, Status } from "../shared/types";
import "./styles.css";

const CONFIG_DIR = "~/Library/Application Support/AIReader/config/";

function byId<T extends HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (!node) throw new Error(`missing element #${id}`);
  return node as T;
}

function applyI18n(): void {
  for (const node of Array.from(document.querySelectorAll<HTMLElement>("[data-i18n]"))) {
    node.textContent = t(node.dataset.i18n ?? "");
  }
  document.title = t("optionsTitle");
  byId("configDir").textContent = CONFIG_DIR;
  byId("footer").textContent = `${t("appName")} · v${chrome.runtime.getManifest().version}`;
}

async function copyText(text: string, button: HTMLButtonElement): Promise<void> {
  await navigator.clipboard.writeText(text);
  const original = button.textContent;
  button.textContent = t("optionsCopied");
  setTimeout(() => {
    button.textContent = original;
  }, 1200);
}

function renderStatus(status: Status | null, feed: Feed | null, connected: boolean): void {
  const pill = byId("connection");
  pill.textContent = connected ? t("optionsConnected") : t("optionsDisconnected");
  pill.className = `pill ${connected ? "ok" : "err"}`;

  byId("status").textContent = status?.state ?? t("optionsNoData");
  const engine = feed?.engine ?? status?.engine ?? "";
  byId("engine").textContent =
    engine === "" ? t("optionsNoData") : engine === "rules" ? t("engineRules") : t("engineModel");
  byId("lastRun").textContent = feed ? relativeTime(feed.generated_at) : t("optionsNoData");
  byId("todayItems").textContent = feed ? String(feed.items.length) : t("optionsNoData");
}

async function load(): Promise<void> {
  let status: Status | null = null;
  let feed: Feed | null = null;
  let connected = false;

  try {
    status = await getStatus();
    connected = true;
  } catch {
    connected = false;
  }
  if (connected) {
    try {
      feed = await getFeed();
    } catch {
      feed = null;
    }
  }
  renderStatus(status, feed, connected);
}

applyI18n();
void load();

byId("refresh").addEventListener("click", async () => {
  const button = byId<HTMLButtonElement>("refresh");
  button.disabled = true;
  await chrome.runtime.sendMessage({ type: "refresh" } satisfies PopupRequest);
  await load();
  button.disabled = false;
});

byId("markAllRead").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: "markAllRead" } satisfies PopupRequest);
});

byId("openApi").addEventListener("click", () => {
  void chrome.tabs.create({ url: "http://127.0.0.1:8787/feed.json" });
});

for (const button of Array.from(document.querySelectorAll<HTMLButtonElement>("button.copy"))) {
  button.addEventListener("click", () => {
    const targetId = button.dataset.copy;
    const literal = button.dataset.copyText;
    const text = literal ?? (targetId ? byId(targetId).textContent ?? "" : "");
    void copyText(text, button);
  });
}

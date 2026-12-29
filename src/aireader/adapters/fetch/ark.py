"""方舟 Bot + 联网插件通道（备选）。

用于只有 Bot 权限、没有搜索 API 的用户。返回内容含参考卡片（text_card），
字段为 title / url / sitename，同时从正文里兜底提取 Markdown 链接。
"""

from __future__ import annotations

import json
import logging
import os
import re

import requests

from aireader.domain.models import make_candidate

log = logging.getLogger(__name__)

_MD_LINK = re.compile(r"\[([^\]]{4,120})\]\((https?://[^)\s]+)\)")

PROMPT = (
    "请检索最近 48 小时内 AI 领域的重要进展，覆盖模型发布、Agent 与工程化实践、"
    "推理与算力成本、开源模型与工具。每条给出：标题、原文链接、一句话摘要。"
    "只列真实存在的链接，不要编造。"
)


def _extract(node, sink: list) -> None:
    if isinstance(node, dict):
        title = node.get("title") or node.get("Title")
        url = node.get("url") or node.get("Url")
        if isinstance(title, str) and isinstance(url, str) and url.startswith("http"):
            candidate = make_candidate(
                title=title,
                url=url,
                snippet=node.get("snippet") or node.get("text") or "",
                source=node.get("sitename") or node.get("SiteName") or "",
                origin="ark_bot",
            )
            if candidate:
                sink.append(candidate)
        for value in node.values():
            _extract(value, sink)
    elif isinstance(node, list):
        for value in node:
            _extract(value, sink)


def fetch(cfg: dict, queries: list[str]) -> list[dict]:
    sub = cfg.get("ark_bot") or {}
    api_key = os.environ.get(sub.get("api_key_env") or "ARK_API_KEY", "")
    bot_id = os.environ.get(sub.get("bot_id_env") or "ARK_BOT_ID", "")
    base_url = (sub.get("base_url") or "").rstrip("/")
    if not (api_key and bot_id and base_url):
        log.warning("方舟 Bot 未配置完整（Key / Bot ID / base_url），跳过该通道")
        return []

    body = {
        "model": bot_id,
        "stream": False,
        "messages": [{"role": "user", "content": PROMPT + "\n关注点：" + "；".join(queries[:6])}],
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    try:
        resp = requests.post(
            f"{base_url}/bots/chat/completions",
            headers=headers,
            data=json.dumps(body),
            timeout=int(cfg.get("timeout_seconds", 120)),
        )
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:  # noqa: BLE001
        log.warning("方舟 Bot 调用失败: %s", exc)
        return []

    candidates: list[dict] = []
    _extract(payload, candidates)

    # 兜底：从正文 Markdown 链接里补
    content = ""
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        pass
    for title, url in _MD_LINK.findall(content or ""):
        candidate = make_candidate(title=title, url=url, origin="ark_bot")
        if candidate:
            candidates.append(candidate)

    log.info("方舟 Bot 返回 %d 条候选", len(candidates))
    return candidates

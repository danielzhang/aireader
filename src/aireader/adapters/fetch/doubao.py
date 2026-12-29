"""豆包搜索 API 通道（主通道）。

接口形态：POST {base_url}，Header 带 Bearer Key，body 形如 {"Query": "...", "DocCount": N}。
不同版本字段大小写不一致，因此这里用「容错抽取」：递归找同时具备链接与标题的节点。
真实 Key 到手后，如果字段命名差异较大，只需调整 _extract。
"""

from __future__ import annotations

import json
import logging
import os

import requests

from aireader.domain.models import make_candidate

log = logging.getLogger(__name__)

TIMEOUT = 60

_TITLE_KEYS = ("Title", "title", "name", "Name")
_URL_KEYS = ("Url", "url", "URL", "link", "web_url", "href")
_SNIPPET_KEYS = ("Snippet", "snippet", "Summary", "summary", "Description", "content", "desc")
_SITE_KEYS = ("SiteName", "sitename", "site", "source", "publisher")
_TIME_KEYS = ("PublishTime", "publish_time", "published_at", "pub_time", "time", "date")


def _first(node: dict, keys) -> str | None:
    for key in keys:
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            return value
        if isinstance(value, (int, float)):
            return str(value)
    return None


def _extract(node, sink: list) -> None:
    if isinstance(node, dict):
        url = _first(node, _URL_KEYS)
        title = _first(node, _TITLE_KEYS)
        if url and title and url.startswith("http"):
            candidate = make_candidate(
                title=title,
                url=url,
                snippet=_first(node, _SNIPPET_KEYS) or "",
                source=_first(node, _SITE_KEYS) or "",
                published_at=_first(node, _TIME_KEYS),
                origin="doubao_search",
            )
            if candidate:
                sink.append(candidate)
        for value in node.values():
            _extract(value, sink)
    elif isinstance(node, list):
        for value in node:
            _extract(value, sink)


def fetch(cfg: dict, queries: list[str]) -> list[dict]:
    api_key = os.environ.get(cfg.get("api_key_env") or "DOUBAO_SEARCH_KEY", "")
    base_url = (cfg.get("base_url") or "").strip()
    if not api_key or not base_url:
        log.warning("豆包搜索未配置 Key 或 base_url，跳过该通道")
        return []

    count = int(cfg.get("per_query_count", 15))
    timeout = int(cfg.get("timeout_seconds", TIMEOUT))
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    candidates: list[dict] = []
    for query in queries:
        body = {"Query": query, "DocCount": count}
        try:
            resp = requests.post(base_url, headers=headers, data=json.dumps(body), timeout=timeout)
            resp.raise_for_status()
            payload = resp.json()
        except Exception as exc:  # noqa: BLE001 - 单条 query 失败不影响整体
            log.warning("豆包搜索失败 [%s]: %s", query, exc)
            continue

        found: list[dict] = []
        _extract(payload, found)
        log.info("豆包搜索 [%s] 返回 %d 条", query, len(found))
        candidates.extend(found)

    return candidates

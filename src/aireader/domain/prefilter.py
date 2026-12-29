"""S2 初筛：只剔除明显无关，不做价值判断（避免与终筛叠加误杀）。"""

from __future__ import annotations

import logging
import re

from aireader.domain.text import host_matches

log = logging.getLogger(__name__)


def _compile(patterns) -> list[re.Pattern]:
    compiled = []
    for pattern in patterns or []:
        try:
            compiled.append(re.compile(pattern, re.IGNORECASE))
        except re.error as exc:
            log.error("正则无效已跳过 [%s]: %s", pattern, exc)
    return compiled


def apply(candidates: list[dict], rules: dict, sites: dict, limit: int) -> tuple[list[dict], dict]:
    selection = rules.get("selection") or {}
    topics = rules.get("topics") or {}
    min_title = int(selection.get("min_title_length", 8))
    exclude = _compile(rules.get("exclude_patterns"))
    pin = _compile(rules.get("pin_patterns"))
    deny_topics = _compile(["|".join(map(re.escape, topics.get("deny") or []))] if topics.get("deny") else [])

    domains = (sites or {}).get("domains") or {}
    allow = [d for d in domains.get("allow") or [] if d]
    deny = [d for d in domains.get("deny") or [] if d]

    stats = {"input": len(candidates), "short": 0, "denied_domain": 0, "denied_topic": 0, "excluded": 0, "truncated": 0}
    kept: list[dict] = []

    for item in candidates:
        if len(item["title"]) < min_title:
            stats["short"] += 1
            continue
        if deny and host_matches(item["domain"], deny):
            stats["denied_domain"] += 1
            continue
        if allow and not host_matches(item["domain"], allow):
            stats["denied_domain"] += 1
            continue

        text = f"{item['title']} {item.get('snippet','')}"
        if deny_topics and any(p.search(text) for p in deny_topics):
            stats["denied_topic"] += 1
            continue
        if any(p.search(text) for p in exclude):
            stats["excluded"] += 1
            continue

        item["pinned"] = any(p.search(text) for p in pin)
        kept.append(item)

    # 超过上限时优先保留置顶与更新的内容
    if len(kept) > limit:
        stats["truncated"] = len(kept) - limit
        kept.sort(key=lambda i: (i.get("pinned", False), i.get("published_at") or ""), reverse=True)
        kept = kept[:limit]

    log.info(
        "初筛：%d → %d（太短 %d，域名过滤 %d，主题无关 %d，命中排除 %d，截断 %d）",
        stats["input"], len(kept), stats["short"], stats["denied_domain"],
        stats["denied_topic"], stats["excluded"], stats["truncated"],
    )
    return kept, stats

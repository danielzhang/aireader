"""候选与结果的统一结构。

当前对外契约是普通 dict（插件与 feed.json 直接消费），这里只集中「怎么造一条候选」，
字段口径变了只改这一处。转成 dataclass 留给后续有测试兜底的阶段。
"""

from __future__ import annotations

import hashlib
from typing import Any

from aireader.domain.text import canonical_url, clean_text, domain_of, normalize_time

Candidate = dict
Feed = dict


def make_candidate(
    title: str,
    url: str,
    snippet: str = "",
    source: str = "",
    published_at: str | None = None,
    tags: list | None = None,
    origin: str = "",
) -> dict | None:
    title = clean_text(title, 300)
    url = (url or "").strip()
    if not title or not url.startswith("http"):
        return None
    canon = canonical_url(url)
    return {
        "id": hashlib.sha1(canon.encode("utf-8")).hexdigest()[:16],
        "title": title,
        "url": url,
        "canonical": canon,
        "snippet": clean_text(snippet, 600),
        "source": (source or domain_of(url) or "unknown")[:40],
        "domain": domain_of(url),
        "published_at": normalize_time(published_at),
        "tags": list(tags or [])[:4],
        "origin": origin,
    }


def dedupe_candidates(items: list[dict]) -> list[dict]:
    """同一 canonical URL 只留第一条。"""
    seen: set[str] = set()
    out: list[dict] = []
    for item in items:
        if item["canonical"] in seen:
            continue
        seen.add(item["canonical"])
        out.append(item)
    return out


def feed_item(item: dict) -> dict[str, Any]:
    """把内部条目投影成对外的 feed 字段（顺序即输出顺序）。"""
    return {
        "id": item["id"],
        "title": item["title"],
        "url": item["url"],
        "source": item["source"],
        "domain": item["domain"],
        "category": item["category"],
        "published_at": item.get("published_at"),
        "summary": clean_summary(item["title"], item.get("summary") or item.get("snippet", "")),
        "scores": item.get("scores", {}),
        "score": item.get("score", 0),
        "reason": item.get("reason", ""),
        "tags": (item.get("tags") or [])[:4],
        "pinned": bool(item.get("pinned")),
        "heat_sources": len(item.get("heat_sources") or []),
    }


def clean_summary(title: str, summary: str) -> str:
    """摘要若只是标题的重复（有些源如此），去掉重复部分。"""
    summary = (summary or "").strip()
    if not summary:
        return ""
    head = summary[: min(len(title), 24)]
    if title and head and title.startswith(head):
        rest = summary[len(title) :].strip(" ：:·-—|…")
        return rest[:120] if len(rest) >= 8 else ""
    return summary[:120]

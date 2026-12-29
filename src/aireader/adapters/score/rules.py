"""终筛：纯规则兜底。无任何模型可用时保证链路不断。"""

from __future__ import annotations

import logging

from aireader.domain.scoring import guess_category, keyword_growth

log = logging.getLogger(__name__)


def _first_sentence(text: str, limit: int = 60) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    for sep in ("。", "！", "？", ". ", "!", "?"):
        head, found, rest = text.partition(sep)
        if found:
            text = head + sep.strip()
            break
    if len(text) <= limit:
        return text
    return text[:limit].rstrip("，,、;；") + "…"


def score(items: list[dict], rules: dict) -> dict:
    categories = [c.get("name", "") for c in rules.get("categories") or []]
    results: dict = {}
    for item in items:
        growth = keyword_growth(item, rules)
        results[item["id"]] = {
            "id": item["id"],
            "category": guess_category(item, categories),
            "growth": growth,
            "summary": _first_sentence(item.get("snippet") or item.get("title") or ""),
            "reason": "规则评分",
            "reject": growth < 40,
            "tags": (item.get("tags") or [])[:3],
        }
    log.info("规则终筛完成：%d 条", len(results))
    return results

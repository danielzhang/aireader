"""S4 筛选：按分类配额、去重、排序。"""

from __future__ import annotations

from aireader.domain.text import shingles, similarity


def dedupe_similar(items: list[dict], threshold: float) -> list[dict]:
    """同一事件只留信息密度最高的一条（按分数取高）。"""
    ranked = sorted(items, key=lambda i: i.get("score", 0), reverse=True)
    keys = {id(item): shingles(item.get("title", "")) for item in ranked}
    kept: list[dict] = []
    for item in ranked:
        if any(similarity(keys[id(item)], keys[id(other)]) >= threshold for other in kept):
            continue
        kept.append(item)
    return kept


def select_items(items: list[dict], rules: dict, min_score_shift: int = 0) -> tuple[list[dict], dict]:
    selection = rules.get("selection") or {}
    max_items = int(selection.get("max_items", 20))
    max_per_source = int(selection.get("max_per_source", 3))
    include_threshold = int(selection.get("include_threshold", 60))
    dedupe_sim = float(selection.get("dedupe_similarity", 0.85))

    cat_cfg = {c["name"]: c for c in rules.get("categories") or [] if c.get("name")}
    buckets: dict[str, list[dict]] = {}
    for item in items:
        buckets.setdefault(item.get("category") or next(iter(cat_cfg), ""), []).append(item)

    stats = {"dropped_low": 0, "dropped_quota": 0}
    picked: list[dict] = []

    for name, bucket in buckets.items():
        conf = cat_cfg.get(name) or {}
        min_score = max(0, int(conf.get("min_score", include_threshold)) + min_score_shift)
        cap = int(conf.get("max_items", max_items))
        bucket.sort(key=lambda i: i.get("score", 0), reverse=True)

        pinned = [i for i in bucket if i.get("pinned")]
        normal = [i for i in bucket if not i.get("pinned")]
        passed = [i for i in normal if i.get("score", 0) >= min_score]
        stats["dropped_low"] += len(normal) - len(passed)

        room = max(0, cap - len(pinned))
        if len(passed) > room:
            stats["dropped_quota"] += len(passed) - room
            passed = passed[:room]
        picked.extend(pinned + passed)

    picked = dedupe_similar(picked, dedupe_sim)
    picked.sort(key=lambda i: i.get("score", 0), reverse=True)

    per_source: dict[str, int] = {}
    capped: list[dict] = []
    for item in picked:
        source = item.get("source") or ""
        if not item.get("pinned") and per_source.get(source, 0) >= max_per_source:
            stats["dropped_quota"] += 1
            continue
        per_source[source] = per_source.get(source, 0) + 1
        capped.append(item)

    if len(capped) > max_items:
        stats["dropped_quota"] += len(capped) - max_items
        capped = capped[:max_items]

    return capped, stats

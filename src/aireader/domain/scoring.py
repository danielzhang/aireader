"""三轴打分、热度聚类、来源可信度、规则兜底用的粗归类。"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from aireader.domain.text import has_cjk, shingles, similarity

log = logging.getLogger(__name__)

# 规则兜底时用于粗归类的线索词
CATEGORY_HINTS = {
    "AI 前沿与研究": ["研究", "论文", "benchmark", "基准", "能力", "训练", "架构", "评测", "模型"],
    "Agent 与工程化": ["agent", "rag", "工具调用", "工作流", "工程化", "落地", "部署", "编排"],
    "模型与工具": ["发布", "版本", "api", "sdk", "工具", "框架", "开源", "插件", "命令行"],
    "行业与政策": ["政策", "监管", "法规", "行业", "市场", "合作", "收购", "标准"],
    "安全与合规": ["安全", "漏洞", "对齐", "隐私", "合规", "风险", "攻击", "越狱"],
    "深度观点": ["观点", "思考", "反思", "复盘", "访谈", "趋势", "预测", "经验"],
}


# ---------------------------------------------------------------- 三轴

def freshness_coef(published_at: str | None, axis: dict, now: datetime | None = None) -> float:
    curve = sorted((float(h), float(c)) for h, c in (axis.get("curve") or []))
    missing = float(axis.get("missing_value", 0.7))
    if not published_at or not curve:
        return missing
    try:
        dt = datetime.fromisoformat(published_at)
    except ValueError:
        return missing
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    hours = ((now or datetime.now().astimezone()) - dt).total_seconds() / 3600.0
    hours = max(0.0, hours)
    if hours <= curve[0][0]:
        return curve[0][1]
    for (h1, c1), (h2, c2) in zip(curve, curve[1:]):
        if hours <= h2:
            span = h2 - h1
            ratio = (hours - h1) / span if span > 0 else 1.0
            return c1 + (c2 - c1) * ratio
    return 0.0


def trust_factor(domain: str, cfg: dict) -> float:
    """来源可信度按「相对基准」折算，而非绝对值乘，避免把未知来源直接压死。

    基准 = default（默认 0.75）。tier1 0.95/0.75 ≈ 1.27 加成，tier3 0.45/0.75 = 0.6 折价。
    """
    default = float(cfg.get("default", 0.75))
    tiers = cfg.get("domains") or {}
    for tier in ("tier1", "tier3", "tier2"):
        for item in tiers.get(tier) or []:
            item = str(item).lower().lstrip(".")
            if item and (domain == item or domain.endswith("." + item)):
                ratio = float(cfg.get(tier, default)) / default if default else 1.0
                return max(0.6, min(1.15, ratio))
    return 1.0


def compute_heat(items: list[dict], axis: dict) -> None:
    """按标题相似度聚类，用独立域名数衡量「大家都在看」。"""
    threshold = float(axis.get("similarity", 0.5))
    min_sources = max(1, int(axis.get("min_sources", 3)))
    bonus = float(axis.get("bilingual_bonus", 0))

    keys = [shingles(item.get("title", "")) for item in items]
    clusters: list[dict] = []
    assigned = [False] * len(items)

    for i, key in enumerate(keys):
        if assigned[i]:
            continue
        members = [i]
        assigned[i] = True
        for j in range(i + 1, len(items)):
            if assigned[j]:
                continue
            if similarity(key, keys[j]) >= threshold:
                members.append(j)
                assigned[j] = True
        domains = {items[m].get("domain") or "" for m in members}
        domains.discard("")
        zh = any(has_cjk(items[m].get("title", "")) for m in members)
        en = any(not has_cjk(items[m].get("title", "")) for m in members)
        unique = len(domains)
        heat = 100.0 if unique >= min_sources else round(unique / min_sources * 60)
        if zh and en and bonus:
            heat = min(100.0, heat + bonus)
        clusters.append({"members": members, "heat": heat, "sources": sorted(domains)})

    for cluster in clusters:
        for idx in cluster["members"]:
            items[idx]["heat"] = cluster["heat"]
            items[idx]["heat_sources"] = cluster["sources"]

    hot = sum(1 for c in clusters if len(c["sources"]) >= min_sources)
    log.info("热度聚类：%d 组，其中 %d 组达到 %d 个来源", len(clusters), hot, min_sources)


# ---------------------------------------------------------------- 规则兜底打分

def keyword_growth(item: dict, rules: dict) -> int:
    keywords = rules.get("keywords") or {}
    text = f"{item.get('title','')} {item.get('snippet','')}"
    score = 45.0
    hits = 0
    for row in keywords.get("boost") or []:
        try:
            if re.search(row["pattern"], text, re.IGNORECASE):
                score += float(row["weight"])
                hits += 1
        except (KeyError, re.error):
            continue
    for row in keywords.get("penalize") or []:
        try:
            if re.search(row["pattern"], text, re.IGNORECASE):
                score += float(row["weight"])
        except (KeyError, re.error):
            continue
    if hits == 0:
        score = min(score, 55)
    return max(0, min(100, int(round(score))))


def guess_category(item: dict, categories: list[str]) -> str:
    text = f"{item.get('title','')} {item.get('snippet','')}".lower()
    best, best_hits = (categories[0] if categories else "AI 前沿与研究"), 0
    for name in categories:
        hits = sum(1 for word in CATEGORY_HINTS.get(name, []) if word.lower() in text)
        if hits > best_hits:
            best, best_hits = name, hits
    return best


# ---------------------------------------------------------------- 打分

def apply_scores(items: list[dict], rules: dict, now: datetime | None = None) -> None:
    scoring = rules.get("scoring") or {}
    axes = scoring.get("axes") or {}
    fresh_axis = axes.get("freshness") or {}
    heat_axis = axes.get("heat") or {}
    w_fresh = float(fresh_axis.get("weight", 55))
    w_growth = float((axes.get("growth") or {}).get("weight", 25))
    w_heat = float(heat_axis.get("weight", 20))
    trust_cfg = rules.get("sources_trust") or {}

    for item in items:
        fresh = freshness_coef(item.get("published_at"), fresh_axis, now)
        growth = float(item.get("growth", 0))
        heat = float(item.get("heat", 0))
        raw = w_fresh * fresh + w_growth * growth / 100.0 + w_heat * heat / 100.0
        trust = trust_factor(item.get("domain", ""), trust_cfg)
        item["scores"] = {
            "freshness": round(fresh, 2),
            "growth": int(growth),
            "heat": int(heat),
            "trust": round(trust, 2),
        }
        item["score"] = max(0, min(100, int(round(raw * trust))))

"""管线编排：S1 拉取 → S2 初筛 → S3 终筛 → S4 筛选 → S5 落盘。

通道选择与降级都在这一层决定，适配器只管「怎么调」。
"""

from __future__ import annotations

import logging
import os
import pathlib
import shutil
import time

from aireader.adapters.fetch import accounts as fetch_accounts
from aireader.adapters.fetch import ark as fetch_ark
from aireader.adapters.fetch import doubao as fetch_doubao
from aireader.adapters.fetch import rss as fetch_rss
from aireader.adapters.score import cli as score_cli
from aireader.adapters.score import openai as score_openai
from aireader.adapters.score import rules as score_rules
from aireader.domain import prefilter, scoring, selection
from aireader.domain.models import dedupe_candidates, feed_item
from aireader.errors import AlreadyRunning, FetchError, ScoreError
from aireader.infra import config, state, store

log = logging.getLogger(__name__)

__all__ = ["AlreadyRunning", "execute"]


# ---------------------------------------------------------------- 拉取

def _resolve_fetch_provider(fetch_cfg: dict) -> str:
    provider = (fetch_cfg.get("provider") or "auto").strip()
    if provider != "auto":
        return provider
    key_env = fetch_cfg.get("api_key_env") or "DOUBAO_SEARCH_KEY"
    has_key = bool(os.environ.get(key_env)) and bool(fetch_cfg.get("base_url"))
    chosen = "doubao_search" if has_key else "rss"
    log.info("拉取通道自动选择：%s（%s）", chosen, "已配置搜索 Key" if has_key else "未配置 Key，改用无需凭据的 RSS 通道")
    return chosen


def gather_candidates(providers: dict, sites: dict, accounts: list[dict]) -> list[dict]:
    fetch_cfg = providers.get("fetch") or {}
    provider = _resolve_fetch_provider(fetch_cfg)
    queries = list(fetch_cfg.get("queries") or []) + list((sites or {}).get("extra_queries") or [])

    if provider == "doubao_search":
        items = fetch_doubao.fetch(fetch_cfg, queries)
    elif provider == "ark_bot":
        items = fetch_ark.fetch(fetch_cfg, queries)
    elif provider == "rss":
        items = fetch_rss.fetch(fetch_cfg, sites or {})
    else:
        log.error("未知的拉取通道: %s", provider)
        items = []

    items.extend(fetch_accounts.fetch(accounts))
    deduped = dedupe_candidates(items)
    log.info("拉取通道=%s，原始 %d 条，去重后 %d 条", provider, len(items), len(deduped))
    return deduped


# ---------------------------------------------------------------- 终筛

def has_command(command: str) -> bool:
    """守护进程的 PATH 通常不含 ~/.local/bin，这里显式兜一层。"""
    if shutil.which(command):
        return True
    return (pathlib.Path.home() / ".local" / "bin" / command).exists()


def run_scoring(items: list[dict], providers: dict, rules: dict, allow_cli_retry: bool = False) -> tuple[dict, str]:
    """返回 (id -> 终筛结果, 实际使用的引擎名)。引擎失败自动降级。

    CLI 连续失败后会熔断数小时，避免每次执行都白等；手动重新生成会强制重试。
    """
    score_cfg = providers.get("score") or {}
    provider = (score_cfg.get("provider") or "auto").strip()
    if provider == "auto":
        command = (score_cfg.get("command") or ["codex"])[0]
        provider = "cli" if has_command(command) else "rules"
        log.info("终筛通道自动选择：%s", provider)

    if provider == "cli":
        if state.cli_blocked() and not allow_cli_retry:
            log.info("终筛 CLI 处于熔断期，本次直接使用规则评分")
        else:
            results = score_cli.score(items, score_cfg, rules)
            if results:
                state.unblock_cli()
                return results, "cli"
            log.warning("CLI 终筛无有效结果，熔断 6 小时并降级为规则评分")
            state.block_cli(6)
    elif provider == "openai_compatible":
        results = score_openai.score(items, score_cfg, rules)
        if results:
            return results, "openai"
        log.warning("OpenAI 兼容终筛无有效结果，降级为规则评分")

    return score_rules.score(items, rules), "rules"


# ---------------------------------------------------------------- 结果组装

def _merge_scoring(batch: list[dict], results: dict, rules_cfg: dict) -> tuple[list[dict], dict]:
    categories = [c.get("name", "") for c in rules_cfg.get("categories") or []]
    merged: list[dict] = []
    stats = {"rejected": 0, "unscored": 0}

    for item in batch:
        row = results.get(item["id"])
        if not row:
            stats["unscored"] += 1
            continue
        if row.get("reject"):
            stats["rejected"] += 1
            continue
        category = row.get("category") or ""
        if category not in categories:
            category = scoring.guess_category(item, categories)
        item["category"] = category
        item["growth"] = max(0, min(100, int(row.get("growth") or 0)))
        item["summary"] = str(row.get("summary") or "")[:120]
        item["reason"] = str(row.get("reason") or "")[:40]
        if row.get("tags"):
            item["tags"] = [str(t)[:12] for t in row["tags"]][:4]
        merged.append(item)

    return merged, stats


def _build_feed(selected: list[dict], meta: dict) -> dict:
    counts: dict[str, int] = {}
    for item in selected:
        counts[item["category"]] = counts.get(item["category"], 0) + 1

    order = [c.get("name") for c in meta["rules"].get("categories") or []]
    return {
        "data_date": state.today(),
        "generated_at": state.iso(),
        "stale": False,
        "engine": meta["engine"],
        "provider": meta["provider"],
        "stages": meta["stages"],
        "stats": meta["stats"],
        "categories": [{"name": name, "count": counts[name]} for name in order if counts.get(name)],
        "items": [feed_item(item) for item in selected],
    }


# ---------------------------------------------------------------- 主流程

def execute(force: bool = False) -> dict:
    lock = state.RunLock()
    if not lock.acquire():
        raise AlreadyRunning("已有任务在运行")

    started = time.time()
    stages = {"fetch": "pending", "prefilter": "pending", "score": "pending", "select": "pending", "persist": "pending"}
    try:
        rules_cfg = config.load_rules()
        providers_cfg = config.load_providers()
        sites_cfg = config.load_sites()
        accounts = config.load_accounts()
        fetch_cfg = providers_cfg.get("fetch") or {}
        provider_name = fetch_cfg.get("provider") or "rss"

        state.set_state("running", "fetch")
        state.write_status(engine=None, progress=None)
        candidates = gather_candidates(providers_cfg, sites_cfg, accounts)
        stages["fetch"] = f"ok:{len(candidates)}"
        if not candidates:
            raise FetchError("没有拉取到任何候选内容，请检查拉取通道配置")

        state.set_state("running", "prefilter")
        limit = int(fetch_cfg.get("max_candidates", 60))
        shortlist, pre_stats = prefilter.apply(candidates, rules_cfg, sites_cfg, limit)
        stages["prefilter"] = f"ok:{len(shortlist)}"
        if not shortlist:
            raise FetchError("初筛后没有剩余内容，请检查主题与排除规则")

        state.set_state("running", "score")
        state.write_status(progress={"done": 0, "total": len(shortlist)})
        results, engine = run_scoring(shortlist, providers_cfg, rules_cfg, allow_cli_retry=force)
        stages["score"] = f"ok:{len(results)}" if results else "empty"
        state.write_status(engine=engine)

        scored, score_stats = _merge_scoring(shortlist, results, rules_cfg)
        if not scored:
            raise ScoreError("终筛后没有可用内容（模型或规则均未给出有效评分）")

        state.set_state("running", "select")
        scoring.compute_heat(scored, (rules_cfg.get("scoring") or {}).get("heat") or {})
        scoring.apply_scores(scored, rules_cfg, now=state.now())
        # 规则兜底的 growth 是关键词代理值，量纲偏低；按配置下移门槛，避免降级当天只剩个位数
        shift = int((rules_cfg.get("selection") or {}).get("rules_threshold_shift", -8)) if engine == "rules" else 0
        selected, select_stats = selection.select_items(scored, rules_cfg, min_score_shift=shift)
        stages["select"] = f"ok:{len(selected)}"

        feed = _build_feed(
            selected,
            {
                "engine": engine,
                "provider": provider_name,
                "stages": stages,
                "rules": rules_cfg,
                "stats": {
                    "candidates": len(candidates),
                    "prefiltered": len(shortlist),
                    "scored": len(results),
                    "selected": len(selected),
                    "dropped_rejected": score_stats["rejected"],
                    "dropped_unscored": score_stats["unscored"],
                    "dropped_low": select_stats["dropped_low"],
                    "dropped_quota": select_stats["dropped_quota"],
                    "prefilter": pre_stats,
                },
            },
        )

        state.set_state("running", "persist")
        stages["persist"] = "ok"
        feed["stages"] = stages
        store.save_feed(feed)
        store.prune_archive(int((rules_cfg.get("selection") or {}).get("retention_days", 7)))

        state.write_status(
            last_success_at=state.iso(),
            cooldown_until=None,
            progress=None,
        )
        state.set_state("done")
        state.start_cooldown(10)
        log.info(
            "完成：候选 %d → 初筛 %d → 终筛 %d → 入选 %d（引擎 %s，耗时 %.1fs）",
            len(candidates), len(shortlist), len(results), len(selected),
            engine, time.time() - started,
        )
        return feed

    except Exception as exc:  # noqa: BLE001 - 失败必须落到状态文件里
        log.exception("执行失败: %s", exc)
        state.set_state("failed", error=str(exc)[:300])
        state.write_status(progress=None)
        state.start_cooldown(5)
        raise
    finally:
        lock.release()

"""RSS 通道：无需任何 Key，用于首次试用与全链路降级。

与豆包通道产出的候选结构完全一致，因此后续初筛/终筛/筛选逻辑完全复用。
"""

from __future__ import annotations

import calendar
import concurrent.futures
import logging
from datetime import datetime, timezone

import feedparser
import requests

from aireader.domain.models import make_candidate

log = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 AIReader/2.0",
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
}
MAX_PER_SITE = 20


def _published(entry) -> str | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        value = entry.get(key)
        if value:
            return datetime.fromtimestamp(calendar.timegm(value), tz=timezone.utc).isoformat()
    return None


def _fetch_site(site: dict, timeout: int = 20) -> list[dict]:
    url = site.get("rss") or ""
    if not url:
        return []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        log.warning("站点 %s 抓取失败: %s", site.get("id"), exc)
        return []

    parsed = feedparser.parse(resp.content)
    if parsed.bozo and not parsed.entries:
        log.warning("站点 %s 解析失败: %s", site.get("id"), parsed.get("bozo_exception"))
        return []

    items: list[dict] = []
    for entry in parsed.entries[:MAX_PER_SITE]:
        link = entry.get("link") or ""
        summary = entry.get("summary") or ""
        if not summary and entry.get("content"):
            summary = entry["content"][0].get("value", "")
        candidate = make_candidate(
            title=entry.get("title") or "",
            url=link,
            snippet=summary,
            source=site.get("name") or site.get("id") or "",
            published_at=_published(entry),
            tags=site.get("tags") or [],
            origin="rss",
        )
        if candidate:
            candidate["tier"] = site.get("tier", "tier2")
            items.append(candidate)
    log.info("站点 %-14s 取到 %2d 条", site.get("id"), len(items))
    return items


def fetch(cfg: dict, sites_cfg: dict) -> list[dict]:
    sites = [s for s in (sites_cfg.get("sites") or []) + (sites_cfg.get("extra_sites") or []) if s.get("rss")]
    if not sites:
        log.warning("sites.yaml 中没有配置任何 rss，跳过该通道")
        return []

    timeout = int((cfg.get("rss") or {}).get("timeout_seconds", 20))
    results: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for items in pool.map(lambda s: _fetch_site(s, timeout), sites):
            results.extend(items)
    return results

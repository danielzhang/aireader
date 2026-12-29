"""结果落盘：原子写、按日归档、超期清理。"""

from __future__ import annotations

import json
import logging
import os
from datetime import timedelta

from aireader import settings
from aireader.infra import state

log = logging.getLogger(__name__)


def write_json_atomic(path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def save_feed(feed: dict) -> None:
    date = feed["data_date"]
    write_json_atomic(settings.ARCHIVE_DIR / f"{date}.json", feed)
    write_json_atomic(settings.DATA_DIR / "feed.json", feed)
    log.info("已写入结果：%s（%d 条）", date, len(feed.get("items") or []))


def prune_archive(days: int) -> None:
    if not settings.ARCHIVE_DIR.exists():
        return
    cutoff = (state.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    removed = 0
    for path in settings.ARCHIVE_DIR.glob("*.json"):
        if path.stem < cutoff:
            path.unlink(missing_ok=True)
            removed += 1
    if removed:
        log.info("清理过期归档 %d 个", removed)


def list_dates(limit: int = 7) -> list[str]:
    if not settings.ARCHIVE_DIR.exists():
        return []
    dates = sorted((p.stem for p in settings.ARCHIVE_DIR.glob("*.json")), reverse=True)
    return dates[:limit]


def read_feed(date: str | None = None) -> dict | None:
    path = settings.ARCHIVE_DIR / f"{date}.json" if date else settings.DATA_DIR / "feed.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        log.warning("读取 %s 失败: %s", path, exc)
        return None


def feed_with_meta(date: str | None = None) -> dict | None:
    """读取结果并补上 stale 标记：非当天即为旧数据。"""
    feed = read_feed(date)
    if not feed:
        return None
    feed["stale"] = feed.get("data_date") != state.today()
    return feed

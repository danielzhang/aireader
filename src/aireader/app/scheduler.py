"""启动补跑：避免重启或休眠错过每日定时。"""

from __future__ import annotations

import logging
import threading
import time

from aireader.app import pipeline
from aireader.infra import state, store

log = logging.getLogger(__name__)


def _catch_up() -> None:
    """当天还没结果且已过 08:00 时补一次。"""
    time.sleep(5)
    try:
        if state.read_status().get("state") == "running" or state.cooldown_remaining() > 0:
            return
        feed = store.read_feed()
        if feed and feed.get("data_date") == state.today():
            return
        if state.now().hour < 8:
            return
        log.info("检测到当天结果缺失，触发补跑")
        pipeline.execute(force=False)
    except pipeline.AlreadyRunning:
        log.info("启动补跑跳过：已有任务在运行")
    except Exception as exc:  # noqa: BLE001
        log.warning("启动补跑失败: %s", exc)


def start() -> threading.Thread:
    thread = threading.Thread(target=_catch_up, name="catch-up", daemon=True)
    thread.start()
    return thread

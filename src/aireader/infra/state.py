"""运行状态、单实例锁与冷却控制。"""

from __future__ import annotations

import fcntl
import json
import logging
import os
from datetime import datetime, timedelta
from typing import Any, TextIO

from aireader import settings

log = logging.getLogger(__name__)

STATE_FILE = settings.DATA_DIR / "status.json"
LOCK_FILE = settings.DATA_DIR / "run.lock"

DEFAULT_COOLDOWN_MINUTES = 10

_EMPTY_STATUS = {
    "state": "idle",
    "stage": None,
    "started_at": None,
    "finished_at": None,
    "last_success_at": None,
    "last_error": None,
    "cooldown_until": None,
    "engine": None,
    "progress": None,
}


def now() -> datetime:
    return datetime.now().astimezone()


def today() -> str:
    return now().strftime("%Y-%m-%d")


def iso(dt: datetime | None = None) -> str:
    return (dt or now()).isoformat(timespec="seconds")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def read_status() -> dict:
    if not STATE_FILE.exists():
        return dict(_EMPTY_STATUS)
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return dict(_EMPTY_STATUS)
    merged = dict(_EMPTY_STATUS)
    merged.update(data)
    return merged


def write_status(**fields: Any) -> dict:
    status = read_status()
    status.update(fields)
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATE_FILE)
    return status


def set_state(state: str, stage: str | None = None, error: str | None = None) -> dict:
    fields: dict[str, Any] = {"state": state, "stage": stage}
    if state == "running":
        fields["started_at"] = iso()
        fields["last_error"] = None
    else:
        fields["finished_at"] = iso()
        if error:
            fields["last_error"] = error
    return write_status(**fields)


def cooldown_remaining() -> int:
    """剩余冷却秒数，0 表示可执行。"""
    until = parse_iso(read_status().get("cooldown_until"))
    if not until:
        return 0
    delta = (until - now()).total_seconds()
    return max(0, int(delta))


def start_cooldown(minutes: int = DEFAULT_COOLDOWN_MINUTES) -> None:
    write_status(cooldown_until=iso(now() + timedelta(minutes=minutes)))


def cli_blocked() -> bool:
    """终筛 CLI 熔断：连续失败后短时间内直接跳过，避免每次白等。"""
    until = parse_iso(read_status().get("cli_disabled_until"))
    return bool(until and until > now())


def block_cli(hours: int = 6) -> None:
    write_status(cli_disabled_until=iso(now() + timedelta(hours=hours)))


def unblock_cli() -> None:
    write_status(cli_disabled_until=None)


class RunLock:
    """进程级单实例锁：拿不到锁说明已有任务在跑。"""

    def __init__(self) -> None:
        self._fh: TextIO | None = None

    def acquire(self) -> bool:
        settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
        fh = open(LOCK_FILE, "w")
        self._fh = fh
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fh.write(str(os.getpid()))
            fh.flush()
            return True
        except OSError:
            fh.close()
            self._fh = None
            return False

    def release(self) -> None:
        if self._fh is None:
            return
        try:
            fcntl.flock(self._fh, fcntl.LOCK_UN)
        finally:
            self._fh.close()
            self._fh = None

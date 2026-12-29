"""路径解析、.env 加载、日志初始化。

BASE 是「运行时根目录」：仓库根目录（开发）或 ~/Library/Application Support/AIReader（安装后），
config/、data/、logs/ 都相对它定位，因此源码运行与安装运行表现一致。
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import pathlib
import re
import sys
from typing import Any

APP_NAME = "AIReader"

_ENV_PLACEHOLDER = re.compile(r"\$\{([A-Za-z0-9_]+)\}")
_LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)-18s | %(message)s"


def _dev_root(here: pathlib.Path) -> pathlib.Path | None:
    """源码树判定：<repo>/src/aireader/settings.py 且仓库根有 pyproject.toml。"""
    root = here.parents[2]
    if (root / "pyproject.toml").exists() and (root / "src" / "aireader").is_dir():
        return root
    return None


def _user_data_dir() -> pathlib.Path:
    """装进 venv / site-packages 后，配置与数据落到用户级目录。"""
    if sys.platform == "darwin":
        return pathlib.Path.home() / "Library" / "Application Support" / APP_NAME
    if os.name == "nt":
        return pathlib.Path(os.environ.get("APPDATA") or pathlib.Path.home() / "AppData" / "Roaming") / APP_NAME
    base = os.environ.get("XDG_DATA_HOME") or str(pathlib.Path.home() / ".local" / "share")
    return pathlib.Path(base) / APP_NAME


def _resolve_base() -> pathlib.Path:
    """运行时根目录：AIREADER_HOME 优先，其次源码树仓库根，最后用户级目录。"""
    override = os.environ.get("AIREADER_HOME")
    if override:
        return pathlib.Path(override).expanduser().resolve()
    here = pathlib.Path(__file__).resolve()
    dev = _dev_root(here)
    return dev if dev else _user_data_dir()


BASE = _resolve_base()
CONFIG_DIR = BASE / "config"
DATA_DIR = BASE / "data"
ARCHIVE_DIR = DATA_DIR / "archive"
LOGS_DIR = BASE / "logs"
RESOURCES = pathlib.Path(__file__).resolve().parent / "resources"
SCHEMAS_DIR = RESOURCES / "schemas"
EXAMPLES_DIR = RESOURCES / "examples"


def load_dotenv() -> None:
    """读取 BASE/.env；已存在的环境变量优先，便于临时覆盖。"""
    path = BASE / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def expand_env(node: Any) -> Any:
    if isinstance(node, str):
        return _ENV_PLACEHOLDER.sub(lambda m: os.environ.get(m.group(1), ""), node)
    if isinstance(node, list):
        return [expand_env(item) for item in node]
    if isinstance(node, dict):
        return {k: expand_env(v) for k, v in node.items()}
    return node


def setup_logging(verbose: bool = False) -> None:
    """控制台 + 轮转文件。"""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s | %(message)s", "%H:%M:%S"))
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    root.addHandler(console)

    file_handler = logging.handlers.RotatingFileHandler(
        LOGS_DIR / "runner.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    root.addHandler(file_handler)

    # 第三方库降噪
    for noisy in ("urllib3", "requests"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

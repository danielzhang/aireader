"""测试公共设施：路径隔离、示例配置、冻结候选。

所有测试都跑在 tmp 目录上，既不会读仓库里的 `config/`，也不会写 `data/`。
"""

from __future__ import annotations

import json
import pathlib
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:  # 未 pip install 时也能直接跑 pytest
    sys.path.insert(0, str(SRC))

from aireader import settings  # noqa: E402
from aireader.infra import state  # noqa: E402

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
CONTRACT = pathlib.Path(__file__).resolve().parent / "contract" / "fixtures"


@pytest.fixture(autouse=True)
def runtime(tmp_path, monkeypatch):
    """把运行目录整体搬到 tmp；settings 与 state 的模块级常量都要改。"""
    monkeypatch.setattr(settings, "BASE", tmp_path)
    monkeypatch.setattr(settings, "CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(settings, "ARCHIVE_DIR", tmp_path / "data" / "archive")
    monkeypatch.setattr(settings, "LOGS_DIR", tmp_path / "logs")
    for folder in (settings.CONFIG_DIR, settings.ARCHIVE_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    # state / store 在 import 时就把路径算成了模块常量
    monkeypatch.setattr(state, "STATE_FILE", settings.DATA_DIR / "status.json")
    monkeypatch.setattr(state, "LOCK_FILE", settings.DATA_DIR / "run.lock")
    return tmp_path


def _example(name: str) -> dict:
    return yaml.safe_load((settings.EXAMPLES_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture
def rules_cfg() -> dict:
    return _example("rules.yaml")


@pytest.fixture
def sites_cfg() -> dict:
    return _example("sites.yaml")


@pytest.fixture
def providers_cfg() -> dict:
    return _example("providers.yaml")


@pytest.fixture
def candidates() -> list[dict]:
    """2026-12-21 冻结的 137 条真实候选（含 URL、时间、来源层级）。"""
    raw = (FIXTURES / "candidates-2026-12-21.json").read_text(encoding="utf-8")
    return json.loads(raw)


@pytest.fixture
def golden_feed() -> dict:
    raw = (FIXTURES / "feed-2026-12-21.golden.json").read_text(encoding="utf-8")
    return json.loads(raw)

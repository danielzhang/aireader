"""快照测试：固定候选 + 冻结时钟 → feed.json 必须与重构前逐字节一致。

golden 文件是 R1 结构搬迁前用旧代码产出的，这条测试是「重构不改行为」的证据。
"""

from __future__ import annotations

import copy
import json
import pathlib
from datetime import datetime

import pytest

from aireader import settings
from aireader.app import pipeline
from aireader.infra import config, state

FIXTURES = pathlib.Path(__file__).resolve().parents[1] / "fixtures"
FROZEN = datetime.fromisoformat("2026-12-21T15:00:00+08:00")


@pytest.fixture
def frozen(monkeypatch, candidates):
    # 示例配置铺到隔离目录，避免依赖开发者本机的 config/
    config.init_config()
    monkeypatch.setattr(state, "now", lambda: FROZEN)
    monkeypatch.setattr(pipeline, "gather_candidates", lambda *args, **kwargs: copy.deepcopy(candidates))
    # 固定走规则兜底：CI 上不一定装了 codex，本机装了也不能让结果漂移
    monkeypatch.setattr(pipeline, "has_command", lambda command: False)


def test_feed_与重构前逐字节一致(frozen):
    pipeline.execute(force=False)

    produced = (settings.DATA_DIR / "feed.json").read_text(encoding="utf-8")
    golden = (FIXTURES / "feed-2026-12-21.golden.json").read_text(encoding="utf-8")
    assert produced == golden


def test_关键指标与_golden_对齐(frozen, golden_feed):
    feed = pipeline.execute(force=False)

    assert feed["engine"] == golden_feed["engine"] == "rules"
    assert feed["stages"] == golden_feed["stages"]
    assert feed["stats"]["candidates"] == golden_feed["stats"]["candidates"]
    assert len(feed["items"]) == len(golden_feed["items"]) == 7
    assert [i["id"] for i in feed["items"]] == [i["id"] for i in golden_feed["items"]]


def test_归档与当日结果同时落盘(frozen):
    feed = pipeline.execute(force=False)

    archived = settings.ARCHIVE_DIR / f"{feed['data_date']}.json"
    assert archived.exists()
    assert json.loads(archived.read_text(encoding="utf-8")) == feed


def test_执行后状态为_done_并进入冷却(frozen):
    pipeline.execute(force=False)

    status = state.read_status()
    assert status["state"] == "done"
    assert status["last_success_at"] == "2026-12-21T15:00:00+08:00"
    assert status["engine"] == "rules"
    assert state.cooldown_remaining() > 0

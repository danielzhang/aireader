"""契约测试：OpenAI 兼容终筛（用录制的响应，不联网）。"""

from __future__ import annotations

import json
import pathlib

import pytest

from aireader.adapters.score import openai

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
RULES = {"categories": [{"name": "模型与工具"}, {"name": "行业与政策"}]}


class _Resp:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


def _items(count: int = 2) -> list[dict]:
    return [
        {"id": f"id-{i}", "title": f"候选标题 {i}", "source": "s", "snippet": "摘要", "published_at": None}
        for i in range(1, count + 1)
    ]


@pytest.fixture
def cfg() -> dict:
    return {
        "batch_size": 15,
        "openai": {"base_url": "https://llm.invalid/v1", "model": "deepseek-chat", "api_key_env": "FIXTURE_LLM_KEY"},
    }


@pytest.fixture
def recorded(monkeypatch):
    payload = json.loads((FIXTURES / "openai_chat.json").read_text(encoding="utf-8"))
    bodies: list[dict] = []

    def fake_post(url, headers=None, data=None, timeout=None):
        bodies.append({"url": url, "body": json.loads(data)})
        return _Resp(payload)

    monkeypatch.setenv("FIXTURE_LLM_KEY", "test-key")
    monkeypatch.setattr(openai.requests, "post", fake_post)
    return bodies


def test_解析代码块里的结果(cfg, recorded):
    results = openai.score(_items(), cfg, RULES)
    assert set(results) == {"id-1", "id-2"}
    assert results["id-1"]["growth"] == 82
    assert results["id-2"]["reject"] is True


def test_请求地址与模型来自配置(cfg, recorded):
    openai.score(_items(), cfg, RULES)
    assert recorded[0]["url"] == "https://llm.invalid/v1/chat/completions"
    assert recorded[0]["body"]["model"] == "deepseek-chat"
    assert recorded[0]["body"]["temperature"] == 0.2


def test_system_prompt_带上分类(cfg, recorded):
    openai.score(_items(), cfg, RULES)
    system = recorded[0]["body"]["messages"][0]["content"]
    assert "模型与工具、行业与政策" in system


def test_配置不全直接跳过(cfg, recorded, monkeypatch):
    monkeypatch.delenv("FIXTURE_LLM_KEY", raising=False)
    assert openai.score(_items(), cfg, RULES) == {}
    assert recorded == []


def test_请求失败降级为空(cfg, monkeypatch):
    monkeypatch.setenv("FIXTURE_LLM_KEY", "test-key")

    def boom(*args, **kwargs):
        raise RuntimeError("502")

    monkeypatch.setattr(openai.requests, "post", boom)
    assert openai.score(_items(), cfg, RULES) == {}


def test_按批请求(cfg, recorded):
    cfg["batch_size"] = 1
    openai.score(_items(3), cfg, RULES)
    assert len(recorded) == 3

"""契约测试：方舟 Bot 通道（参考卡片 + 正文 Markdown 兜底）。"""

from __future__ import annotations

import json
import pathlib

import pytest

from aireader.adapters.fetch import ark

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


class _Resp:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


@pytest.fixture
def cfg() -> dict:
    return {
        "ark_bot": {
            "api_key_env": "FIXTURE_ARK_KEY",
            "bot_id_env": "FIXTURE_ARK_BOT",
            "base_url": "https://ark.invalid/api/v3",
        },
        "timeout_seconds": 5,
    }


@pytest.fixture
def recorded(monkeypatch):
    payload = json.loads((FIXTURES / "ark_bot_chat.json").read_text(encoding="utf-8"))
    bodies: list[dict] = []

    def fake_post(url, headers=None, data=None, timeout=None):
        bodies.append(json.loads(data))
        return _Resp(payload)

    monkeypatch.setenv("FIXTURE_ARK_KEY", "test-key")
    monkeypatch.setenv("FIXTURE_ARK_BOT", "bot-123")
    monkeypatch.setattr(ark.requests, "post", fake_post)
    return bodies


class TestFetch:
    def test_参考卡片与正文链接都抽取(self, cfg, recorded):
        items = ark.fetch(cfg, ["Agent 工程化"])
        urls = [i["url"] for i in items]
        assert urls == [
            "https://deepseek.com/blog/v4",
            "https://deepseek.com/blog/v4",
            "https://openai.com/index/agent-sdk",
        ]
        assert all(i["origin"] == "ark_bot" for i in items)

    def test_参考卡片带来源名(self, cfg, recorded):
        item = ark.fetch(cfg, ["q"])[0]
        assert item["source"] == "DeepSeek"
        assert item["snippet"] == "面向长上下文推理的开源模型"

    def test_请求体带上关注点(self, cfg, recorded):
        ark.fetch(cfg, ["Agent", "RAG"])
        body = recorded[0]
        assert body["model"] == "bot-123"
        assert body["stream"] is False
        assert "Agent；RAG" in body["messages"][0]["content"]

    def test_配置不全直接跳过(self, monkeypatch):
        monkeypatch.delenv("FIXTURE_ARK_KEY", raising=False)
        monkeypatch.setattr(ark.requests, "post", lambda *a, **k: pytest.fail("不应发起请求"))
        cfg = {"ark_bot": {"api_key_env": "FIXTURE_ARK_KEY", "base_url": "https://x"}}
        assert ark.fetch(cfg, ["q"]) == []

    def test_调用失败返回空列表(self, cfg, monkeypatch):
        monkeypatch.setenv("FIXTURE_ARK_KEY", "test-key")
        monkeypatch.setenv("FIXTURE_ARK_BOT", "bot-123")

        def boom(*args, **kwargs):
            raise RuntimeError("配额耗尽")

        monkeypatch.setattr(ark.requests, "post", boom)
        assert ark.fetch(cfg, ["q"]) == []

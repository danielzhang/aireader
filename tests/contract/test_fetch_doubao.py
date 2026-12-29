"""契约测试：豆包搜索通道的解析（用录制的真实响应，不联网）。"""

from __future__ import annotations

import json
import pathlib

import pytest

from aireader.adapters.fetch import doubao

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


class _Resp:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


@pytest.fixture
def recorded(monkeypatch):
    payload = json.loads((FIXTURES / "doubao_search.json").read_text(encoding="utf-8"))
    calls: list[dict] = []

    def fake_post(url, headers=None, data=None, timeout=None):
        calls.append(json.loads(data))
        return _Resp(payload)

    monkeypatch.setenv("FIXTURE_DOUBAO_KEY", "test-key")
    monkeypatch.setattr(doubao.requests, "post", fake_post)
    return calls


@pytest.fixture
def cfg() -> dict:
    return {"api_key_env": "FIXTURE_DOUBAO_KEY", "base_url": "https://example.invalid/search", "per_query_count": 15}


class TestFetch:
    def test_容错抽取同时兼容大小写字段(self, cfg, recorded):
        items = doubao.fetch(cfg, ["AI 大模型 最新发布"])
        assert [i["title"] for i in items] == ["OpenAI 发布新一代推理模型", "Anthropic 更新 Claude 上下文窗口"]

    def test_产出结构与_rss_通道一致(self, cfg, recorded):
        item = doubao.fetch(cfg, ["q"])[0]
        assert item["origin"] == "doubao_search"
        assert item["domain"] == "openai.com"
        assert item["source"] == "OpenAI"
        assert item["canonical"] == "https://openai.com/index/new-reasoning-model"
        assert item["snippet"] == "摘要内容：面向 Agent 的推理优化"
        assert item["published_at"] == "2026-12-21T09:00:00+08:00"

    def test_数字时间戳与_www_归一(self, cfg, recorded):
        item = doubao.fetch(cfg, ["q"])[1]
        assert item["domain"] == "anthropic.com"
        assert item["published_at"] == "2026-12-20T20:13:20+00:00"

    def test_丢弃缺链接与非_http_链接(self, cfg, recorded):
        items = doubao.fetch(cfg, ["q"])
        assert all(i["url"].startswith("http") for i in items)
        assert len(items) == 2

    def test_每条_query_都发一次请求(self, cfg, recorded):
        doubao.fetch(cfg, ["q1", "q2"])
        assert [c["Query"] for c in recorded] == ["q1", "q2"]
        assert recorded[0]["DocCount"] == 15

    def test_缺少_Key_或_base_url_直接跳过(self, monkeypatch):
        monkeypatch.delenv("FIXTURE_DOUBAO_KEY", raising=False)
        monkeypatch.setattr(doubao.requests, "post", lambda *a, **k: pytest.fail("不应发起请求"))
        assert doubao.fetch({"api_key_env": "FIXTURE_DOUBAO_KEY", "base_url": "https://x"}, ["q"]) == []
        assert doubao.fetch({"api_key_env": "FIXTURE_DOUBAO_KEY"}, ["q"]) == []

    def test_单条_query_失败不影响其他(self, cfg, monkeypatch):
        payload = json.loads((FIXTURES / "doubao_search.json").read_text(encoding="utf-8"))
        seen: list[str] = []

        def flaky(url, headers=None, data=None, timeout=None):
            query = json.loads(data)["Query"]
            seen.append(query)
            if query == "bad":
                raise RuntimeError("网络不可用")
            return _Resp(payload)

        monkeypatch.setenv("FIXTURE_DOUBAO_KEY", "test-key")
        monkeypatch.setattr(doubao.requests, "post", flaky)
        items = doubao.fetch(cfg, ["bad", "good"])
        assert seen == ["bad", "good"]
        assert len(items) == 2

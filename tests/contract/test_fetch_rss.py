"""契约测试：RSS 通道用录制的真实 XML 走真实解析（不联网）。"""

from __future__ import annotations

import pathlib

from aireader.adapters.fetch import rss

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


class _Resp:
    def __init__(self, content: bytes) -> None:
        self.content = content

    def raise_for_status(self) -> None:
        return None


def _sites(**overrides) -> dict:
    site = {
        "id": "example",
        "name": "Example AI",
        "rss": "https://example.com/feed.xml",
        "tier": "tier1",
        "tags": ["大模型"],
    }
    site.update(overrides)
    return {"sites": [site], "extra_sites": [], "extra_queries": []}


def test_解析标题链接时间与来源(monkeypatch):
    xml = (FIXTURES / "rss_sample.xml").read_bytes()
    monkeypatch.setattr(rss.requests, "get", lambda *a, **k: _Resp(xml))

    items = rss.fetch({"rss": {"timeout_seconds": 5}}, _sites())
    assert [i["title"] for i in items] == ["OpenAI 发布新模型并开放 API", "Anthropic 更新开发者文档"]

    first = items[0]
    assert first["url"] == "https://example.com/posts/openai-new-model?utm_source=rss"
    assert first["canonical"] == "https://example.com/posts/openai-new-model"
    assert first["snippet"] == "摘要内容：面向 Agent 的推理优化"
    assert first["published_at"] == "2026-12-21T00:00:00+00:00"
    assert first["source"] == "Example AI"
    assert first["tier"] == "tier1"
    assert first["tags"] == ["大模型"]
    assert first["origin"] == "rss"


def test_未给时间则为_none(monkeypatch):
    xml = (FIXTURES / "rss_sample.xml").read_bytes()
    monkeypatch.setattr(rss.requests, "get", lambda *a, **k: _Resp(xml))
    assert rss.fetch({"rss": {}}, _sites())[1]["published_at"] is None


def test_单站点失败不影响整体(monkeypatch):
    xml = (FIXTURES / "rss_sample.xml").read_bytes()

    def flaky(url, headers=None, timeout=None):
        if url.endswith("bad.xml"):
            raise RuntimeError("连接超时")
        return _Resp(xml)

    monkeypatch.setattr(rss.requests, "get", flaky)
    sites = {
        "sites": [
            {"id": "bad", "rss": "https://example.com/bad.xml"},
            {"id": "good", "rss": "https://example.com/good.xml", "name": "Good"},
        ]
    }
    items = rss.fetch({"rss": {}}, sites)
    assert len(items) == 2
    assert {i["source"] for i in items} == {"Good"}


def test_没有配置_rss_时跳过(monkeypatch):
    monkeypatch.setattr(rss.requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应请求")))
    assert rss.fetch({"rss": {}}, {"sites": [], "extra_sites": []}) == []


def test_额外站点与主站点合并(monkeypatch):
    xml = (FIXTURES / "rss_sample.xml").read_bytes()
    monkeypatch.setattr(rss.requests, "get", lambda *a, **k: _Resp(xml))
    sites = {"sites": [], "extra_sites": [{"id": "extra", "name": "Extra", "rss": "https://example.com/extra.xml"}]}
    assert len(rss.fetch({"rss": {}}, sites)) == 2

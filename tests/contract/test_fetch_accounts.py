"""契约测试：个人账户通道（Cookie 抓页面 / 手动导出文件）。"""

from __future__ import annotations

import json
import pathlib

import pytest

from aireader.adapters.fetch import accounts

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


class _Resp:
    def __init__(self, text: str) -> None:
        self.text = text

    def raise_for_status(self) -> None:
        return None


class TestHttpCookie:
    @pytest.fixture
    def account(self) -> dict:
        return {
            "id": "blog",
            "name": "我的订阅",
            "strategy": "http_cookie",
            "url": "https://example.com",
            "auth": {"secret_env": "FIXTURE_COOKIE"},
            "extract": {
                "item_selector": "article.post",
                "title_selector": "a.title",
                "time_selector": "time",
                "summary_selector": "p.summary",
            },
            "tags": ["个人订阅"],
        }

    def test_按选择器抽取并补全相对链接(self, account, monkeypatch):
        html = (FIXTURES / "accounts_page.html").read_text(encoding="utf-8")
        monkeypatch.setenv("FIXTURE_COOKIE", "session=abc")
        monkeypatch.setattr(accounts.requests, "get", lambda *a, **k: _Resp(html))

        items = accounts.fetch([account])
        assert [i["url"] for i in items] == ["https://example.com/p/1", "https://example.com/p/2"]
        assert items[0]["title"] == "OpenAI 发布新模型"
        assert items[0]["snippet"] == "第一段摘要"
        assert items[0]["published_at"] == "2026-12-21T09:00:00+08:00"
        assert items[0]["source"] == "我的订阅"
        assert items[0]["origin"] == "account"
        assert items[1]["published_at"] is None
        assert len(items) == 2  # 没有链接的条目被跳过

    def test_缺少_Cookie_时跳过(self, account, monkeypatch):
        monkeypatch.delenv("FIXTURE_COOKIE", raising=False)
        monkeypatch.setattr(accounts.requests, "get", lambda *a, **k: pytest.fail("不应发起请求"))
        assert accounts.fetch([account]) == []

    def test_请求失败返回空(self, account, monkeypatch):
        monkeypatch.setenv("FIXTURE_COOKIE", "session=abc")

        def boom(*args, **kwargs):
            raise RuntimeError("401")

        monkeypatch.setattr(accounts.requests, "get", boom)
        assert accounts.fetch([account]) == []


class TestManualExport:
    def test_读取_json_导出(self, tmp_path):
        path = tmp_path / "export.json"
        path.write_text(json.dumps([
            {"title": "OpenAI 发布新模型", "url": "https://example.com/a", "summary": "摘要", "date": "2026-12-21"},
            {"name": "Anthropic 更新文档", "link": "https://example.com/b"},
            {"title": "缺少链接"},
        ]), encoding="utf-8")

        items = accounts.fetch([{"id": "exp", "name": "导出", "strategy": "manual_export", "path": str(path)}])
        assert [i["url"] for i in items] == ["https://example.com/a", "https://example.com/b"]
        assert items[0]["published_at"] == "2026-12-21T00:00:00+00:00"
        assert items[0]["snippet"] == "摘要"

    def test_读取纯文本链接清单(self, tmp_path):
        path = tmp_path / "links.txt"
        path.write_text("OpenAI 新模型 - https://example.com/a\n今天没有链接\n", encoding="utf-8")

        items = accounts.fetch([{"id": "txt", "name": "文本", "path": str(path)}])
        assert len(items) == 1
        assert items[0]["url"] == "https://example.com/a"
        assert items[0]["title"] == "OpenAI 新模型"

    def test_文件不存在返回空(self, tmp_path):
        assert accounts.fetch([{"id": "x", "path": str(tmp_path / "missing.json")}]) == []

    def test_损坏的_json_不抛异常(self, tmp_path):
        path = tmp_path / "broken.json"
        path.write_text("{not json", encoding="utf-8")
        assert accounts.fetch([{"id": "x", "path": str(path)}]) == []

    def test_空账户列表(self):
        assert accounts.fetch([]) == []

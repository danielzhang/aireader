"""契约测试：X（Twitter）关注流。用渲染后的 DOM 片段，不联网、不起浏览器。"""

from __future__ import annotations

import pathlib

from aireader.adapters.fetch import accounts, x_timeline

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


def _html() -> str:
    return (FIXTURES / "x_timeline.html").read_text(encoding="utf-8")


def _following_html() -> str:
    return (FIXTURES / "x_following.html").read_text(encoding="utf-8")


class TestParse:
    def test_抽取推文_过滤转推与广告_去重(self):
        items = x_timeline.parse_timeline_html(_html(), {"id": "x-home", "name": "X 关注流"})

        assert [i["url"] for i in items] == [
            "https://x.com/OpenAI/status/1800000000000000001",
            "https://x.com/simonw/status/1800000000000000003",
            "https://x.com/marketingguy/status/1800000000000000004",
        ]
        first = items[0]
        assert first["title"] == "GPT-5.2 发布：推理与工具调用全面升级。"
        assert first["snippet"] == "GPT-5.2 发布：推理与工具调用全面升级。 今晚开始灰度。"
        assert first["published_at"] == "2026-12-22T09:30:00+00:00"
        assert first["origin"] == "x_timeline"
        assert first["source"] == "X 关注流"
        assert first["domain"] == "x.com"
        # 只有 /photo/1 链接时剥掉尾巴，且没有时间节点
        assert items[1]["published_at"] is None
        assert items[1]["title"] == "New benchmark run for local models."
        # 正文恰好是「推广」的推文不能被当成广告
        assert items[2]["title"] == "推广"

    def test_可选收转推(self):
        items = x_timeline.parse_timeline_html(
            _html(), {"id": "x-home", "name": "X 关注流", "include_reposts": True}
        )
        assert "https://x.com/DarioAmodei/status/1800000000000000002" in [i["url"] for i in items]
        assert len(items) == 4  # 广告与重复条目仍然被过滤

    def test_兼容改版_dom_没有_testid(self):
        html = (FIXTURES / "x_timeline_new.html").read_text(encoding="utf-8")
        items = x_timeline.parse_timeline_html(html, {"id": "naval", "name": "Naval"})

        assert [i["url"] for i in items] == [
            "https://x.com/naval/status/2137620718204641288",
            "https://x.com/naval/status/2137619378950852715",
        ]
        assert items[0]["title"] == "The universe is a positive-sum Stag Hunt, not a zero-sum Prisoner’s Dilemma."
        assert items[0]["source"] == "Naval"
        # 改版页面只有「15h」这类相对时间，按渲染时刻换算
        assert items[0]["published_at"] is not None
        assert items[0]["published_at"].endswith("+00:00")
        assert items[1]["published_at"] is not None

    def test_空_html_返回空(self):
        assert x_timeline.parse_timeline_html("", {"id": "x"}) == []
        assert x_timeline.parse_timeline_html("<html><body></body></html>", {"id": "x"}) == []


class TestFollowing:
    def test_解析关注名单_去重并跳过非用户条目(self):
        people = x_timeline.parse_following_html(_following_html())
        assert people == [
            {"handle": "naval", "name": "Naval"},
            {"handle": "thsottiaux", "name": "Tibo"},
        ]

    def test_逐人抓主页推文_受_limit_限制(self, monkeypatch):
        seen: list[str] = []

        def fake_dump(profile, url, *args, **kwargs):
            seen.append(url)
            return _following_html() if url.endswith("/following") else _html()

        monkeypatch.setattr(x_timeline, "dump_dom", fake_dump)
        monkeypatch.setattr(x_timeline.time, "sleep", lambda *_: None)
        items = x_timeline.fetch_following({"id": "me", "url": "https://x.com/me/following"})

        assert seen[0] == "https://x.com/me/following"
        assert seen[1:] == ["https://x.com/naval", "https://x.com/thsottiaux"]
        assert [i["source"] for i in items] == ["Naval"] * 3 + ["Tibo"] * 3
        assert all(i["origin"] == "x_timeline" for i in items)

        monkeypatch.setattr(x_timeline, "dump_dom", fake_dump)
        seen.clear()
        x_timeline.fetch_following({"id": "me", "url": "https://x.com/me/following", "limit": 1})
        assert seen == ["https://x.com/me/following", "https://x.com/naval"]

    def test_没有_url_时跳过(self):
        assert x_timeline.fetch_following({"id": "me"}) == []

    def test_限流返回空时退避重试(self, monkeypatch):
        calls: list[str] = []

        def flaky_dump(profile, url, *args, **kwargs):
            calls.append(url)
            if url.endswith("/following"):
                return "" if len(calls) < 2 else _following_html()
            return _html()

        monkeypatch.setattr(x_timeline, "dump_dom", flaky_dump)
        monkeypatch.setattr(x_timeline.time, "sleep", lambda *_: None)
        items = x_timeline.fetch_following({"id": "me", "url": "https://x.com/me/following", "limit": 1})
        assert calls == ["https://x.com/me/following", "https://x.com/me/following", "https://x.com/naval"]
        assert len(items) == 3

    def test_渲染时带正常_UA(self, monkeypatch, tmp_path):
        captured: list[list[str]] = []

        class _Proc:
            returncode = 0
            stdout = "<html></html>"
            stderr = ""

        monkeypatch.setattr(x_timeline, "chrome_binary", lambda: "/usr/bin/true")
        monkeypatch.setattr(x_timeline.subprocess, "run", lambda cmd, **kw: captured.append(cmd) or _Proc())
        x_timeline.dump_dom(str(tmp_path / "profile"), "https://x.com/home")
        assert any(arg.startswith("--user-agent=Mozilla/5.0") for arg in captured[0])


class TestFetch:
    def test_用渲染后的_dom_生成候选(self, monkeypatch):
        monkeypatch.setattr(x_timeline, "dump_dom", lambda *a, **k: _html())
        items = x_timeline.fetch({"id": "x-home", "name": "X 关注流"})
        assert len(items) == 3
        assert items[0]["origin"] == "x_timeline"

    def test_没有_chrome_时返回空(self, monkeypatch):
        monkeypatch.setattr(x_timeline, "chrome_binary", lambda: None)
        assert x_timeline.fetch({"id": "x-home"}) == []

    def test_未登录时返回空并提示(self, monkeypatch):
        monkeypatch.setattr(x_timeline, "dump_dom", lambda *a, **k: "<html><body>登录</body></html>")
        assert x_timeline.fetch({"id": "x-home"}) == []

    def test_渲染异常返回空(self, monkeypatch):
        monkeypatch.setattr(x_timeline, "chrome_binary", lambda: "/usr/bin/false")

        def boom(*args, **kwargs):
            raise OSError("no such file")

        monkeypatch.setattr(x_timeline.subprocess, "run", boom)
        assert x_timeline.dump_dom("~/tmp-profile", "https://x.com/home") == ""

    def test_accounts_通道按策略分派(self, monkeypatch):
        monkeypatch.setattr(x_timeline, "fetch", lambda account: [{"id": "stub", "url": "https://x.com/a/status/1"}])
        items = accounts.fetch([{"id": "x-home", "strategy": "x_timeline"}])
        assert items == [{"id": "stub", "url": "https://x.com/a/status/1"}]

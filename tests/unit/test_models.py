"""domain.models：候选构造、去重、对外投影。"""

from __future__ import annotations

from aireader.domain.models import clean_summary, dedupe_candidates, feed_item, make_candidate


class TestMakeCandidate:
    def test_正常构造(self):
        item = make_candidate("AI 周报", "https://example.com/a?utm_source=x", snippet="摘要", source="Example", tags=["A"])
        assert item is not None
        assert item["canonical"] == "https://example.com/a"
        assert item["domain"] == "example.com"
        assert item["origin"] == ""
        assert len(item["id"]) == 16

    def test_同一篇文章的_id_稳定(self):
        one = make_candidate("标题", "https://example.com/a?utm_source=x")
        two = make_candidate("标题", "https://www.example.com/a#top")
        assert one is not None and two is not None
        assert one["id"] == two["id"]

    def test_空标题或非_http_链接被丢弃(self):
        assert make_candidate("", "https://example.com/a") is None
        assert make_candidate("标题", "") is None
        assert make_candidate("标题", "ftp://example.com/a") is None

    def test_来源缺省取域名(self):
        item = make_candidate("标题", "https://news.example.com/a")
        assert item is not None
        assert item["source"] == "news.example.com"

    def test_来源截断_40_标签截断_4(self):
        item = make_candidate("标题", "https://example.com/a", source="x" * 80, tags=["1", "2", "3", "4", "5"])
        assert item is not None
        assert len(item["source"]) == 40
        assert item["tags"] == ["1", "2", "3", "4"]

    def test_摘要清洗并截断_600(self):
        item = make_candidate("标题", "https://example.com/a", snippet="<p>" + "字" * 800 + "</p>")
        assert item is not None
        assert len(item["snippet"]) == 600

    def test_时间归一为_iso(self):
        item = make_candidate("标题", "https://example.com/a", published_at="2026-12-21")
        assert item is not None
        assert item["published_at"] == "2026-12-21T00:00:00+00:00"

    def test_缺失时间为_none(self):
        item = make_candidate("标题", "https://example.com/a", published_at="")
        assert item is not None
        assert item["published_at"] is None


class TestDedupeCandidates:
    def test_同一_canonical_只留第一条(self):
        first = make_candidate("标题一", "https://example.com/a?utm_source=x")
        second = make_candidate("标题二", "https://example.com/a")
        assert first and second
        kept = dedupe_candidates([first, second])
        assert [i["title"] for i in kept] == ["标题一"]


class TestCleanSummary:
    def test_摘要只是标题前缀时清空(self):
        assert clean_summary("AI 大模型周报第二十期", "AI 大模型周报") == ""

    def test_去掉与标题重复的前缀(self):
        assert clean_summary("ABCDEFGHIJ", "ABCDEFGHIJ：这里有足够长的补充说明") == "这里有足够长的补充说明"

    def test_正常摘要原样保留(self):
        assert clean_summary("AI 周报", "本期聚焦 Agent 工具链") == "本期聚焦 Agent 工具链"

    def test_空摘要(self):
        assert clean_summary("标题", "   ") == ""

    def test_超过_120_字截断(self):
        assert len(clean_summary("标题", "字" * 300)) == 120


class TestFeedItem:
    def test_投影字段与顺序(self):
        item = {
            "id": "abc",
            "title": "标题",
            "url": "https://example.com/a",
            "source": "Example",
            "domain": "example.com",
            "category": "模型与工具",
            "published_at": "2026-12-21T00:00:00+00:00",
            "summary": "一句话摘要",
            "scores": {"freshness": 0.9},
            "score": 77,
            "reason": "规则评分",
            "tags": ["a", "b", "c", "d", "e"],
            "pinned": 1,
            "heat_sources": ["a.com", "b.com"],
        }
        out = feed_item(item)
        assert list(out) == [
            "id", "title", "url", "source", "domain", "category", "published_at",
            "summary", "scores", "score", "reason", "tags", "pinned", "heat_sources",
        ]
        assert out["pinned"] is True
        assert out["tags"] == ["a", "b", "c", "d"]
        assert out["heat_sources"] == 2  # 对外只暴露来源数量

    def test_缺省字段有兜底(self):
        out = feed_item({"id": "a", "title": "标题", "url": "u", "source": "s", "domain": "d", "category": "c"})
        assert out["summary"] == ""
        assert out["score"] == 0
        assert out["pinned"] is False
        assert out["heat_sources"] == 0

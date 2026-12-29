"""domain.prefilter：S2 初筛只剔明显无关，不做价值判断。"""

from __future__ import annotations

from aireader.domain.prefilter import apply


def _item(title: str, domain: str = "example.com", snippet: str = "", published_at: str | None = None) -> dict:
    return {"title": title, "domain": domain, "snippet": snippet, "published_at": published_at}


def _run(items, rules_cfg, sites_cfg, limit=60):
    return apply(items, rules_cfg, sites_cfg, limit)


class TestTitleLength:
    def test_太短的标题被丢弃(self, rules_cfg, sites_cfg):
        kept, stats = _run([_item("AI"), _item("这是一个足够长的标题内容")], rules_cfg, sites_cfg)
        assert [i["title"] for i in kept] == ["这是一个足够长的标题内容"]
        assert stats["short"] == 1


class TestDomainFilter:
    def test_deny_域名命中即丢(self, rules_cfg, sites_cfg):
        sites = {**sites_cfg, "domains": {"allow": [], "deny": ["spam.example"]}}
        kept, stats = _run([_item("来自垃圾站点的长标题", domain="spam.example")], rules_cfg, sites)
        assert kept == []
        assert stats["denied_domain"] == 1

    def test_allow_非空时只留白名单(self, rules_cfg, sites_cfg):
        sites = {**sites_cfg, "domains": {"allow": ["good.com"], "deny": []}}
        items = [_item("白名单站点的长标题", domain="good.com"), _item("其他站点的长标题", domain="bad.com")]
        kept, stats = _run(items, rules_cfg, sites)
        assert [i["domain"] for i in kept] == ["good.com"]
        assert stats["denied_domain"] == 1

    def test_deny_优先于_allow(self, rules_cfg, sites_cfg):
        sites = {**sites_cfg, "domains": {"allow": ["good.com"], "deny": ["sub.good.com"]}}
        kept, _ = _run([_item("子域名下的长标题", domain="sub.good.com")], rules_cfg, sites)
        assert kept == []


class TestContentRules:
    def test_主题黑名单(self, rules_cfg, sites_cfg):
        kept, stats = _run([_item("某厂招聘大模型算法工程师若干名")], rules_cfg, sites_cfg)
        assert kept == []
        assert stats["denied_topic"] == 1

    def test_排除正则(self, rules_cfg, sites_cfg):
        kept, stats = _run([_item("某 AI 公司完成新一轮融资消息")], rules_cfg, sites_cfg)
        assert kept == []
        assert stats["excluded"] == 1

    def test_命中硬保留打上置顶(self, rules_cfg, sites_cfg):
        kept, _ = _run([_item("OpenAI 正式发布新一代推理模型")], rules_cfg, sites_cfg)
        assert kept[0]["pinned"] is True

    def test_未命中置顶规则为_false(self, rules_cfg, sites_cfg):
        kept, _ = _run([_item("关于上下文窗口的一次实验记录")], rules_cfg, sites_cfg)
        assert kept[0]["pinned"] is False


class TestTruncation:
    def test_超限时置顶优先再按时间(self, rules_cfg, sites_cfg):
        items = [
            _item("普通条目甲关于推理成本", published_at="2026-12-21T10:00:00+08:00"),
            _item("普通条目乙关于训练数据", published_at="2026-12-21T12:00:00+08:00"),
            _item("普通条目丙关于评测基准", published_at="2026-12-21T09:00:00+08:00"),
            _item("重大版本更新说明若干", published_at="2026-12-20T09:00:00+08:00"),
        ]
        kept, stats = _run(items, rules_cfg, sites_cfg, limit=2)
        assert stats["truncated"] == 2
        assert [i["title"] for i in kept] == ["重大版本更新说明若干", "普通条目乙关于训练数据"]

    def test_未超限不截断(self, rules_cfg, sites_cfg):
        kept, stats = _run([_item("单个条目的长标题内容")], rules_cfg, sites_cfg, limit=2)
        assert len(kept) == 1
        assert stats["truncated"] == 0


class TestStats:
    def test_统计字段齐全(self, rules_cfg, sites_cfg):
        _, stats = _run([_item("统计字段检查用的长标题")], rules_cfg, sites_cfg)
        assert set(stats) == {"input", "short", "denied_domain", "denied_topic", "excluded", "truncated"}
        assert stats["input"] == 1

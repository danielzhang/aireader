"""domain.scoring：三轴打分、可信度折算、热度聚类、规则兜底。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from aireader.domain.scoring import (
    apply_scores,
    compute_heat,
    freshness_coef,
    guess_category,
    keyword_growth,
    trust_factor,
)

NOW = datetime.fromisoformat("2026-12-21T15:00:00+08:00")


def _published(hours_ago: float) -> str:
    return (NOW - timedelta(hours=hours_ago)).isoformat()


class TestFreshness:
    axis = {"curve": [[6, 1.0], [12, 0.9], [24, 0.75], [72, 0.5]], "missing_value": 0.7}

    def test_曲线内的整数档位(self):
        assert freshness_coef(_published(3), self.axis, NOW) == 1.0
        assert freshness_coef(_published(12), self.axis, NOW) == pytest.approx(0.9)
        assert freshness_coef(_published(24), self.axis, NOW) == pytest.approx(0.75)

    def test_线性插值(self):
        assert freshness_coef(_published(9), self.axis, NOW) == pytest.approx(0.95)
        assert freshness_coef(_published(48), self.axis, NOW) == pytest.approx(0.625)

    def test_超出最后一档归零(self):
        assert freshness_coef(_published(100), self.axis, NOW) == 0.0

    def test_未来时间按最高档(self):
        assert freshness_coef(_published(-5), self.axis, NOW) == 1.0

    def test_缺失或非法时间用中性值(self):
        assert freshness_coef(None, self.axis, NOW) == 0.7
        assert freshness_coef("", self.axis, NOW) == 0.7
        assert freshness_coef("昨天", self.axis, NOW) == 0.7
        assert freshness_coef(_published(1), {"curve": []}, NOW) == 0.7

    def test_无时区时间按_utc_解释(self):
        naive = (NOW.astimezone(timezone.utc) - timedelta(hours=7)).replace(tzinfo=None).isoformat()
        assert freshness_coef(naive, self.axis, NOW) == pytest.approx(1 - 0.1 / 6)


class TestTrust:
    cfg = {
        "default": 0.75,
        "tier1": 0.95,
        "tier2": 0.75,
        "tier3": 0.45,
        "domains": {"tier1": ["a.com"], "tier2": ["b.com"], "tier3": ["c.com"]},
    }

    def test_tier1_有上限加成(self):
        assert trust_factor("a.com", self.cfg) == pytest.approx(1.15)
        assert trust_factor("news.a.com", self.cfg) == pytest.approx(1.15)

    def test_tier2_与_default_持平(self):
        assert trust_factor("b.com", self.cfg) == pytest.approx(1.0)

    def test_tier3_有下限折价(self):
        assert trust_factor("c.com", self.cfg) == pytest.approx(0.6)

    def test_未列出的域名不打折(self):
        assert trust_factor("unknown.com", self.cfg) == 1.0

    def test_忽略前导点与大小写(self):
        cfg = {"default": 0.75, "tier1": 0.95, "domains": {"tier1": [".A.com"]}}
        assert trust_factor("x.a.com", cfg) == pytest.approx(1.15)

    def test_default_为_0_时不除零(self):
        assert trust_factor("a.com", {"default": 0, "tier1": 0.9, "domains": {"tier1": ["a.com"]}}) == 1.0

    def test_真实配置里_openai_为_tier1(self, rules_cfg):
        assert trust_factor("openai.com", rules_cfg["sources_trust"]) == pytest.approx(1.15)


class TestComputeHeat:
    axis = {"min_sources": 3, "bilingual_bonus": 5, "similarity": 0.5}

    def test_三个独立来源达到满分(self):
        items = [
            {"title": "OpenAI releases GPT-5", "domain": "a.com"},
            {"title": "OpenAI releases GPT-5", "domain": "b.com"},
            {"title": "OpenAI releases GPT-5", "domain": "c.com"},
        ]
        compute_heat(items, self.axis)
        assert [i["heat"] for i in items] == [100.0, 100.0, 100.0]
        assert items[0]["heat_sources"] == ["a.com", "b.com", "c.com"]

    def test_不足来源数按比例折算(self):
        items = [
            {"title": "OpenAI releases GPT-5", "domain": "a.com"},
            {"title": "OpenAI releases GPT-5", "domain": "b.com"},
        ]
        compute_heat(items, self.axis)
        assert items[0]["heat"] == 40

    def test_同域名的重复报道不算热度(self):
        items = [
            {"title": "OpenAI releases GPT-5", "domain": "a.com"},
            {"title": "OpenAI releases GPT-5", "domain": "a.com"},
        ]
        compute_heat(items, self.axis)
        assert items[0]["heat"] == 20

    def test_中英双语加权(self):
        items = [
            {"title": "OpenAI releases GPT-5", "domain": "a.com"},
            {"title": "OpenAI releases GPT-5 发布", "domain": "b.com"},
        ]
        compute_heat(items, self.axis)
        assert items[0]["heat"] == 45

    def test_空域名不计入来源(self):
        items = [{"title": "OpenAI releases GPT-5", "domain": ""}]
        compute_heat(items, self.axis)
        assert items[0]["heat"] == 0
        assert items[0]["heat_sources"] == []


class TestApplyScores:
    def test_三轴加权后乘可信度(self, rules_cfg):
        item = {
            "title": "标题",
            "domain": "unknown.com",
            "published_at": _published(24),
            "growth": 60,
            "heat": 40,
        }
        apply_scores([item], rules_cfg, now=NOW)
        assert item["scores"] == {"freshness": 0.75, "growth": 60, "heat": 40, "trust": 1.0}
        assert item["score"] == 64  # 55*0.75 + 25*0.6 + 20*0.4

    def test_可信度加成不超过_100(self, rules_cfg):
        item = {"title": "标题", "domain": "openai.com", "published_at": _published(1), "growth": 100, "heat": 100}
        apply_scores([item], rules_cfg, now=NOW)
        assert item["scores"]["trust"] == 1.15
        assert item["score"] == 100

    def test_缺字段按_0_处理(self, rules_cfg):
        item = {"title": "标题", "domain": "unknown.com", "published_at": None}
        apply_scores([item], rules_cfg, now=NOW)
        assert item["score"] == round(55 * 0.7 * 1.0)


class TestKeywordGrowth:
    def test_命中关键词累加(self, rules_cfg):
        assert keyword_growth({"title": "大模型 Agent 开源", "snippet": ""}, rules_cfg) == 86

    def test_未命中封顶_55(self, rules_cfg):
        assert keyword_growth({"title": "随便写点什么", "snippet": ""}, rules_cfg) == 45

    def test_负面词扣分(self, rules_cfg):
        assert keyword_growth({"title": "融资消息", "snippet": ""}, rules_cfg) == 15

    def test_上下界收敛(self):
        high = {"keywords": {"boost": [{"pattern": "x", "weight": 500}]}}
        low = {"keywords": {"penalize": [{"pattern": "x", "weight": -500}]}}
        assert keyword_growth({"title": "x"}, high) == 100
        assert keyword_growth({"title": "x"}, low) == 0

    def test_非法正则被跳过(self):
        rules = {"keywords": {"boost": [{"pattern": "["}, {"pattern": "大模型", "weight": 10}]}}
        assert keyword_growth({"title": "大模型"}, rules) == 55


class TestGuessCategory:
    def test_按线索词命中数归类(self):
        categories = ["安全与合规", "深度观点"]
        assert guess_category({"title": "某模型曝出漏洞与越狱风险"}, categories) == "安全与合规"

    def test_无分类时给默认分类(self):
        assert guess_category({"title": "任意"}, []) == "AI 前沿与研究"

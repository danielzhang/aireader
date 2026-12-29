"""契约测试：纯规则终筛（无模型可用时的兜底）。"""

from __future__ import annotations

from aireader.adapters.score import rules as score_rules


def _item(title: str, snippet: str = "", id_: str = "id-1") -> dict:
    return {"id": id_, "title": title, "snippet": snippet, "source": "s", "tags": ["a", "b", "c", "d"]}


class TestScore:
    def test_高分内容不被拒绝(self, rules_cfg):
        result = score_rules.score([_item("OpenAI 发布大模型并开源 Agent 框架")], rules_cfg)
        row = result["id-1"]
        assert row["reject"] is False
        assert row["growth"] == 86
        assert row["reason"] == "规则评分"

    def test_营销内容被拒绝(self, rules_cfg):
        row = score_rules.score([_item("融资快讯：某公司估值翻倍")], rules_cfg)["id-1"]
        assert row["growth"] < 40
        assert row["reject"] is True

    def test_分类按线索词推断(self, rules_cfg):
        row = score_rules.score([_item("某模型被发现安全漏洞与越狱风险")], rules_cfg)["id-1"]
        assert row["category"] == "安全与合规"

    def test_分类必须在配置的分类里(self, rules_cfg):
        names = {c["name"] for c in rules_cfg["categories"]}
        for title in ["模型发布", "安全漏洞", "行业政策", "访谈复盘"]:
            assert score_rules.score([_item(title)], rules_cfg)["id-1"]["category"] in names

    def test_摘要取第一句(self, rules_cfg):
        row = score_rules.score([_item("某模型发布", "第一句是结论。第二句是细节。")], rules_cfg)["id-1"]
        assert row["summary"] == "第一句是结论。"

    def test_无摘要时回退标题(self, rules_cfg):
        row = score_rules.score([_item("只有标题的内容")], rules_cfg)["id-1"]
        assert row["summary"] == "只有标题的内容"

    def test_过长的第一句被截断(self, rules_cfg):
        long_sentence = "这是一个没有任何标点符号所以会一直延续下去的很长的句子" * 3
        row = score_rules.score([_item("标题", long_sentence)], rules_cfg)["id-1"]
        assert row["summary"].endswith("…")
        assert len(row["summary"]) <= 61

    def test_标签最多三个(self, rules_cfg):
        row = score_rules.score([_item("标题")], rules_cfg)["id-1"]
        assert row["tags"] == ["a", "b", "c"]

    def test_空列表返回空字典(self, rules_cfg):
        assert score_rules.score([], rules_cfg) == {}

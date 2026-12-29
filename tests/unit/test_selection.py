"""domain.selection：分类配额、去重、来源上限、排序。"""

from __future__ import annotations

from aireader.domain.selection import dedupe_similar, select_items

RULES = {
    "categories": [
        {"name": "模型与工具", "min_score": 58, "max_items": 4},
        {"name": "深度观点", "min_score": 60, "max_items": 3},
    ],
    "selection": {
        "max_items": 20,
        "max_per_source": 3,
        "include_threshold": 60,
        "dedupe_similarity": 0.85,
    },
}


def _item(title: str, score: int, category: str = "模型与工具", source: str = "", pinned: bool = False) -> dict:
    return {
        "id": title,
        "title": title,
        "score": score,
        "category": category,
        "source": source or f"src-{title}",
        "pinned": pinned,
    }


class TestDedupeSimilar:
    def test_保留分数更高的同题(self):
        low = _item("OpenAI 发布 GPT-5 模型能力大幅提升", 70)
        high = _item("OpenAI 发布 GPT-5 模型能力大幅提升", 90)
        assert dedupe_similar([low, high], 0.85) == [high]

    def test_不同主题都保留(self):
        one = _item("OpenAI 发布 GPT-5 模型能力大幅提升", 90)
        two = _item("Anthropic 发布 Claude 新版本上下文窗口翻倍", 80)
        assert len(dedupe_similar([one, two], 0.85)) == 2


class TestSelectItems:
    def test_分类配额截断(self):
        items = [_item(f"模型与工具第{i}条关于新框架", score) for i, score in enumerate([90, 80, 70, 60, 50, 40])]
        picked, stats = select_items(items, RULES)
        assert [i["score"] for i in picked] == [90, 80, 70, 60]
        assert stats["dropped_low"] == 2
        assert stats["dropped_quota"] == 0

    def test_门槛下移让规则兜底也能入选(self):
        item = _item("模型与工具低分但达标", 55)
        assert select_items([item], RULES)[0] == []
        assert [i["score"] for i in select_items([item], RULES, min_score_shift=-8)[0]] == [55]

    def test_置顶条目不占配额也不看门槛(self):
        pinned = [_item(f"置顶{i}正式发布", 10, pinned=True) for i in range(3)]
        picked, _ = select_items(pinned, RULES)
        assert [i["score"] for i in picked] == [10, 10, 10]

    def test_置顶占满配额后普通条目全丢(self):
        items = [_item(f"置顶{i}正式发布", 90, pinned=True) for i in range(4)] + [_item("普通条目分数很高", 95)]
        picked, stats = select_items(items, RULES)
        assert len(picked) == 4
        assert stats["dropped_low"] == 0

    def test_单来源上限(self):
        items = [_item(f"来自同一来源的第{i}条内容", 90 - i * 5, source="S") for i in range(4)]
        picked, stats = select_items(items, RULES)
        assert len(picked) == 3
        assert stats["dropped_quota"] == 1

    def test_置顶不受单来源上限约束(self):
        # 来源配额先被普通条目占满，置顶条目仍然保留
        items = [_item(f"来自同一来源的第{i}条内容", 80 - i, source="S") for i in range(3)]
        items.append(_item("置顶的重要发布", 40, source="S", pinned=True))
        picked, _ = select_items(items, RULES)
        assert len(picked) == 4
        assert any(i["pinned"] for i in picked)

    def test_总分上限(self):
        items = [_item(f"深度观点第{i}条独立思考", 90, category="深度观点") for i in range(5)]
        items += [_item(f"模型与工具第{i}条新框架", 90) for i in range(5)]
        rules = {
            "categories": RULES["categories"],
            "selection": {**RULES["selection"], "max_items": 6},
        }
        picked, stats = select_items(items, rules)
        assert len(picked) == 6
        assert stats["dropped_quota"] == 4

    def test_结果按分数降序(self):
        items = [_item("模型与工具低分条目", 60), _item("模型与工具高分条目", 90)]
        picked, _ = select_items(items, RULES)
        assert [i["score"] for i in picked] == [90, 60]

    def test_未归类条目落到第一个分类(self):
        item = {"id": "x", "title": "没有分类的条目", "score": 90, "source": "s"}
        picked, _ = select_items([item], RULES)
        assert picked == [item]

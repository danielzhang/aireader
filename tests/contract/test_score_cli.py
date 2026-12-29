"""契约测试：本地 CLI 终筛（不真的调用 codex）。"""

from __future__ import annotations

import json
import pathlib

from aireader.adapters.score import cli

RULES = {"categories": [{"name": "模型与工具"}, {"name": "深度观点"}]}


def _items(count: int) -> list[dict]:
    return [
        {"id": f"id-{i}", "title": f"候选标题 {i}", "source": "s", "snippet": "摘要", "published_at": None}
        for i in range(count)
    ]


class _Proc:
    returncode = 0
    stdout = ""
    stderr = ""


def _writer(rows: list[dict], calls: list[list[str]]):
    """模拟 CLI：从命令参数里认出输出文件并写入结果。"""

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        out_path = pathlib.Path(cmd[cmd.index("--output-last-message") + 1])
        out_path.write_text(json.dumps({"results": rows}, ensure_ascii=False), encoding="utf-8")
        return _Proc()

    return fake_run


def test_按批调用并合并结果(monkeypatch, rules_cfg):
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        out_path = pathlib.Path(cmd[cmd.index("--output-last-message") + 1])
        prompt = json.loads(kwargs["input"][kwargs["input"].index("["):])
        rows = [{"id": row["id"], "growth": 80, "category": "模型与工具", "reject": False} for row in prompt]
        out_path.write_text(json.dumps({"results": rows}), encoding="utf-8")
        return _Proc()

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    results = cli.score(_items(3), {"batch_size": 2, "command": ["codex", "exec", "--output-last-message", "{out_file}", "-"]}, rules_cfg)

    assert len(calls) == 2
    assert set(results) == {"id-0", "id-1", "id-2"}
    assert all(r["growth"] == 80 for r in results.values())


def test_命令模板里的占位符被替换(monkeypatch, rules_cfg):
    calls: list[list[str]] = []
    monkeypatch.setattr(cli.subprocess, "run", _writer([], calls))

    cli.score(_items(1), {"batch_size": 15, "command": ["codex", "--output-schema", "{schema_file}", "--output-last-message", "{out_file}", "-"]}, rules_cfg)

    cmd = calls[0]
    assert all("{" not in part for part in cmd)
    assert pathlib.Path(cmd[cmd.index("--output-schema") + 1]).name == "schema.json"
    assert pathlib.Path(cmd[cmd.index("--output-last-message") + 1]).name == "out.json"


def test_prompt_包含分类与候选(monkeypatch, rules_cfg):
    captured: list[str] = []

    def fake_run(cmd, **kwargs):
        captured.append(kwargs["input"])
        return _Proc()

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    cli.score(_items(1), {"batch_size": 15, "command": ["codex", "-"]}, rules_cfg)

    prompt = captured[0]
    assert "、".join(c["name"] for c in rules_cfg["categories"]) in prompt
    assert '"id": "id-0"' in prompt


def test_未产出结果文件返回空(monkeypatch, rules_cfg):
    monkeypatch.setattr(cli.subprocess, "run", lambda cmd, **kwargs: _Proc())
    assert cli.score(_items(1), {"batch_size": 15, "command": ["codex", "-"]}, rules_cfg) == {}


def test_非法_json_返回空(monkeypatch, rules_cfg):
    def fake_run(cmd, **kwargs):
        pathlib.Path(cmd[cmd.index("--output-last-message") + 1]).write_text("这不是 JSON", encoding="utf-8")
        return _Proc()

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    cfg = {"batch_size": 15, "command": ["codex", "--output-last-message", "{out_file}", "-"]}
    assert cli.score(_items(1), cfg, rules_cfg) == {}


def test_命令不存在返回空(monkeypatch, rules_cfg):
    def boom(cmd, **kwargs):
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(cli.subprocess, "run", boom)
    cfg = {"batch_size": 15, "command": ["codex", "--output-last-message", "{out_file}", "-"]}
    assert cli.score(_items(1), cfg, rules_cfg) == {}


def test_连续两批失败就提前中止(monkeypatch, rules_cfg):
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        return _Proc()

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    cfg = {"batch_size": 1, "command": ["codex", "--output-last-message", "{out_file}", "-"]}
    assert cli.score(_items(5), cfg, rules_cfg) == {}
    assert len(calls) == 2


def test_解析带代码块的_json():
    assert cli._parse_json('说明\n```json\n{"results": [{"id": "a"}]}\n```') == {"results": [{"id": "a"}]}
    assert cli._parse_json("没有 json") is None
    assert cli._parse_json("") is None


def test_摘要与来源进入_prompt(monkeypatch, rules_cfg):
    captured: list[str] = []

    def fake_run(cmd, **kwargs):
        captured.append(kwargs["input"])
        return _Proc()

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    cli.score([{"id": "x", "title": "标题", "source": "OpenAI", "snippet": "很长的摘要", "published_at": None}],
              {"batch_size": 15, "command": ["codex", "-"]}, rules_cfg)
    assert '"source": "OpenAI"' in captured[0]
    assert "很长的摘要" in captured[0]

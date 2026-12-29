"""契约测试：feed.schema.json 必须能描述真实输出，且能挡住结构漂移。"""

from __future__ import annotations

import json
import pathlib

import jsonschema
import pytest

from aireader import settings

ROOT = pathlib.Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests" / "fixtures" / "feed-2026-12-21.golden.json"


def _schema() -> dict:
    return json.loads((settings.SCHEMAS_DIR / "feed.schema.json").read_text(encoding="utf-8"))


def _golden() -> dict:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def test_schema_文件随包发布且可解析():
    schema = _schema()
    assert schema["title"] == "feed.json"
    assert "items" in schema["properties"]


def test_真实产出符合_schema():
    jsonschema.Draft202012Validator(_schema()).validate(_golden())


def test_缺少必需字段会被挡住():
    feed = _golden()
    feed.pop("data_date")
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(_schema()).validate(feed)


def test_条目字段类型错误会被挡住():
    feed = _golden()
    feed["items"][0]["score"] = "85"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(_schema()).validate(feed)


def test_允许空结果集():
    feed = _golden()
    feed["items"] = []
    feed["categories"] = []
    jsonschema.Draft202012Validator(_schema()).validate(feed)

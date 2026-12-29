"""配置的加载、校验、初始化与版本迁移。

仓库只发示例（`resources/examples/`），用户配置永远在运行目录的 `config/`。
每次加载都会按 `resources/schemas/` 校验，报错定位到具体字段。
"""

from __future__ import annotations

import json
import pathlib
import re
import shutil
from typing import Any

import jsonschema
import yaml

from aireader import settings
from aireader.errors import ConfigError
from aireader.settings import expand_env

CURRENT_VERSION = 1

# 文件名 → 校验用的 schema
_SPECS = {
    "rules.yaml": "rules",
    "providers.yaml": "providers",
    "sites.yaml": "sites",
    "accounts.yaml": "accounts",
}

_VERSION_LINE = re.compile(r"^version\s*:", re.MULTILINE)
_schema_cache: dict[str, dict] = {}


def _load_schema(name: str) -> dict:
    if name not in _schema_cache:
        path = settings.SCHEMAS_DIR / f"{name}.schema.json"
        if not path.exists():
            raise ConfigError(f"缺少校验规则文件：{path}")
        _schema_cache[name] = json.loads(path.read_text(encoding="utf-8"))
    return _schema_cache[name]


def _format_error(error: jsonschema.ValidationError) -> str:
    path = ".".join(str(part) for part in error.absolute_path) or "(根)"
    return f"{path}: {error.message}"


def validate(filename: str, data: Any) -> None:
    schema = _load_schema(_SPECS[filename])
    errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(data), key=lambda e: list(map(str, e.absolute_path)))
    if not errors:
        return
    detail = "；".join(_format_error(e) for e in errors[:3])
    more = f"（另有 {len(errors) - 3} 处）" if len(errors) > 3 else ""
    raise ConfigError(f"{filename} 校验失败 → {detail}{more}")


def _ensure_version(path: pathlib.Path, text: str, data: dict) -> bool:
    """把缺失/过旧的 version 补上；改动前先备份原文件。"""
    version = data.get("version")
    if version == CURRENT_VERSION:
        return False
    if isinstance(version, int) and version > CURRENT_VERSION:
        raise ConfigError(f"{path.name} 的 version={version} 比当前程序支持的 {CURRENT_VERSION} 新，请升级 aireader")

    backup = path.with_name(path.name + ".bak")
    if isinstance(version, int):
        text = _VERSION_LINE.sub(f"version: {CURRENT_VERSION}", text, count=1)
    else:
        text = text.rstrip("\n") + f"\nversion: {CURRENT_VERSION}\n"
    try:
        shutil.copyfile(path, backup)
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"{path.name} 需要升级到 version {CURRENT_VERSION}，但写入失败（{exc}），请检查目录权限") from exc
    data["version"] = CURRENT_VERSION
    return True


def load_document(filename: str) -> dict:
    """读取并校验一份配置文件；文件不存在时按空配置处理。"""
    path = settings.CONFIG_DIR / filename
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"{filename} 顶层必须是键值结构，实际是 {type(data).__name__}")
    data = expand_env(data)
    _ensure_version(path, text, data)
    validate(filename, data)
    return data


# ---------------------------------------------------------------- 业务读取

def load_rules() -> dict:
    return load_document("rules.yaml")


def load_providers() -> dict:
    return load_document("providers.yaml")


def load_sites() -> dict:
    return load_document("sites.yaml")


def load_accounts() -> list:
    data = load_document("accounts.yaml")
    accounts = data.get("accounts") or []
    return [a for a in accounts if a and a.get("enabled")]


# ---------------------------------------------------------------- 生命周期

def init_config() -> list[str]:
    """把示例配置铺到运行目录，已存在的文件一律不覆盖。"""
    settings.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    for filename in _SPECS:
        target = settings.CONFIG_DIR / filename
        if target.exists():
            continue
        shutil.copyfile(settings.EXAMPLES_DIR / filename, target)
        created.append(filename)
    return created


def check() -> list[tuple[str, str]]:
    """体检结果，按 (ok|warn|fail, 说明) 返回。"""
    issues: list[tuple[str, str]] = []
    if not settings.CONFIG_DIR.exists():
        return [("fail", f"配置目录不存在：{settings.CONFIG_DIR}（执行 aireader config init 生成）")]
    issues.append(("ok", f"配置目录 {settings.CONFIG_DIR}"))

    for filename in _SPECS:
        path = settings.CONFIG_DIR / filename
        if not path.exists():
            level = "fail" if filename == "rules.yaml" else "warn"
            suffix = "（必填）" if level == "fail" else "（按空配置处理）"
            issues.append((level, f"{filename} 不存在{suffix}"))
            continue
        try:
            load_document(filename)
        except ConfigError as exc:
            issues.append(("fail", str(exc)))
        else:
            issues.append(("ok", f"{filename} 校验通过"))
    return issues


def migrate() -> list[str]:
    """把各配置文件的 version 补到当前版本；改动前自动备份。"""
    messages: list[str] = []
    for filename in _SPECS:
        path = settings.CONFIG_DIR / filename
        if not path.exists():
            messages.append(f"{filename} 不存在，跳过（可用 aireader config init 生成）")
            continue
        text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(text) or {}
        if not isinstance(data, dict):
            raise ConfigError(f"{filename} 顶层必须是键值结构，实际是 {type(data).__name__}")
        if _ensure_version(path, text, data):
            messages.append(f"{filename} 已升级到 version {CURRENT_VERSION}（原文件备份为 {path.name}.bak）")
        else:
            messages.append(f"{filename} 已是 version {CURRENT_VERSION}")
    return messages

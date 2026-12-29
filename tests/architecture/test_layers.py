"""分层约束：用 AST 断言依赖方向，防止重构半年后长回脚本集合。

规则见 docs/refactor-plan.md §3.1：
    domain 不 import 任何 I/O、网络、配置
    adapters 只依赖 domain / ports
    app 不直接调 requests / subprocess
    infra 与 entry（cli、http）是入口层，http 允许依赖 app
"""

from __future__ import annotations

import ast
import pathlib

import pytest

PACKAGE = pathlib.Path(__file__).resolve().parents[2] / "src" / "aireader"

IO_MODULES = {
    "requests",
    "subprocess",
    "yaml",
    "pathlib",
    "jsonschema",
    "feedparser",
    "bs4",
    "socket",
    "http.server",
    "urllib.request",
    "concurrent.futures",
    "shutil",
    "tempfile",
    "fcntl",
    "os",
}


def _modules() -> list[tuple[str, pathlib.Path]]:
    return sorted(
        (str(path.relative_to(PACKAGE)), path)
        for path in PACKAGE.rglob("*.py")
        if "__pycache__" not in path.parts
    )


def _imports(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
    return found


def _package_imports(names: set[str]) -> set[str]:
    return {name for name in names if name == "aireader" or name.startswith("aireader.")}


def _within(name: str, layer: str) -> bool:
    return name == f"aireader.{layer}" or name.startswith(f"aireader.{layer}.")


@pytest.fixture(scope="module")
def modules() -> dict[str, set[str]]:
    return {name: _imports(path) for name, path in _modules()}


def test_包结构完整(modules):
    for expected in (
        "cli.py",
        "settings.py",
        "errors.py",
        "domain/scoring.py",
        "adapters/fetch/rss.py",
        "adapters/score/cli.py",
        "app/pipeline.py",
        "infra/http.py",
    ):
        assert expected in modules


def test_domain_不碰_io(modules):
    for name, imports in modules.items():
        if not name.startswith("domain/"):
            continue
        assert not (imports & IO_MODULES), f"{name} 引入了 I/O 依赖：{imports & IO_MODULES}"
        outside = {m for m in _package_imports(imports) if not _within(m, "domain")}
        assert not outside, f"{name} 只允许依赖 aireader.domain：{outside}"


def test_adapters_不依赖_app_infra_cli(modules):
    for name, imports in modules.items():
        if not name.startswith("adapters/"):
            continue
        leaked = {m for m in imports if any(_within(m, layer) for layer in ("app", "infra", "cli"))}
        assert not leaked, f"{name} 反向依赖了上层：{leaked}"


def test_app_不直接用网络与子进程(modules):
    for name, imports in modules.items():
        if not name.startswith("app/"):
            continue
        leaked = imports & {"requests", "subprocess", "feedparser", "bs4"}
        assert not leaked, f"{name} 应通过适配器访问外部：{leaked}"


def test_infra_除_http_外不依赖_app(modules):
    for name, imports in modules.items():
        if not name.startswith("infra/") or name == "infra/http.py":
            continue
        assert not {m for m in imports if _within(m, "app")}, f"{name} 不应依赖 app"


def test_业务层不反向依赖_cli(modules):
    for name, imports in modules.items():
        if name in {"cli.py", "__main__.py"}:  # 两个入口都允许组装 cli
            continue
        assert not {m for m in imports if _within(m, "cli")}, f"{name} 反向依赖了 cli"


def test_入口层例外被显式允许(modules):
    # http 与 cli 是入口层，可以组装 app；这条测试固定该例外，避免被误删
    assert any(_within(m, "app") for m in modules["infra/http.py"])
    assert any(_within(m, "app") for m in modules["cli.py"])


def test_没有模块依赖_adapters_的具体实现跨层(modules):
    # domain 之外只有 app 可以 import adapters
    for name, imports in modules.items():
        if name.startswith(("app/", "adapters/")):
            continue
        leaked = {m for m in imports if _within(m, "adapters")}
        assert not leaked, f"{name} 不应直接依赖适配器：{leaked}"

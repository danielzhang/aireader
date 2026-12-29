#!/usr/bin/env python3
"""版本号同步：以 src/aireader/__init__.py 为唯一来源，写进插件清单。

    ./scripts/sync_version.py           同步
    ./scripts/sync_version.py --check   只检查，不一致时退出码 1（给 CI 用）
"""

from __future__ import annotations

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
INIT = ROOT / "src" / "aireader" / "__init__.py"
TARGETS = (
    ROOT / "extension" / "public" / "manifest.json",
    ROOT / "extension" / "package.json",
)


def current_version() -> str:
    match = re.search(r'^__version__\s*=\s*"([^"]+)"', INIT.read_text(encoding="utf-8"), re.MULTILINE)
    if not match:
        raise SystemExit(f"未在 {INIT} 找到 __version__")
    return match.group(1)


def main() -> int:
    version = current_version()
    check_only = "--check" in sys.argv
    stale: list[str] = []

    for path in TARGETS:
        if not path.exists():
            raise SystemExit(f"找不到版本载体：{path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") == version:
            print(f"{path.relative_to(ROOT)} 已是 {version}")
            continue
        if check_only:
            stale.append(f"{path.relative_to(ROOT)}={data.get('version')}")
            continue
        data["version"] = version
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{path.relative_to(ROOT)} 已更新为 {version}")

    if stale:
        print(f"版本不一致：__init__.py={version} → " + "，".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

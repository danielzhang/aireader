#!/bin/bash
# 本地调试：直接从仓库运行，不安装、不注册守护进程。
#
#   ./scripts/dev.sh              启动服务（默认 8787）
#   ./scripts/dev.sh run --force  只跑一次采集
#
# 注意：如果仓库位于桌面等受 macOS 隐私保护的目录，服务可以手动运行，
# 但由 launchd 拉起的进程读不到该目录，因此正式使用请走 ./scripts/install.sh。

set -euo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$BASE"

if [[ ! -x ".venv/bin/python" ]]; then
  echo "首次运行，创建虚拟环境…"
  python3 -m venv .venv
  ./.venv/bin/pip install -q --upgrade pip
  ./.venv/bin/pip install -q -e "$BASE"
elif ! ./.venv/bin/python -c "import jsonschema" >/dev/null 2>&1; then
  echo "补齐依赖…"
  ./.venv/bin/pip install -q -e "$BASE"
fi

if [[ ! -f "config/rules.yaml" ]]; then
  echo "生成默认配置到 config/…"
  PYTHONPATH="$BASE/src" ./.venv/bin/python -m aireader config init
fi

if [[ $# -gt 0 && "$1" != "serve" ]]; then
  PYTHONPATH="$BASE/src" exec ./.venv/bin/python -m aireader "$@"
fi
PYTHONPATH="$BASE/src" exec ./.venv/bin/python -m aireader serve --port 8787

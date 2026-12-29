#!/bin/bash
# 采集入口（兼容旧调用方式）。
#
# 正式调度由本地运行时负责：
#   - launchd 每天 08:00 触发
#   - 打开插件发现当天缺数据时自动补跑
#
# 这个脚本保留给「外部定时器 / 手动」使用；当天已有结果时直接跳过，不会重复消耗模型额度。

set -euo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$BASE"

RUNTIME="$HOME/Library/Application Support/AIReader"
if [[ -x "$RUNTIME/.venv/bin/python" ]]; then
  cd "$RUNTIME"
  PYTHONPATH="$RUNTIME/src" exec "$RUNTIME/.venv/bin/python" -m aireader run --only-if-stale
fi

if [[ ! -x ".venv/bin/python" ]]; then
  echo "未找到运行环境，请先执行 ./scripts/install.sh" >&2
  exit 1
fi
PYTHONPATH="$BASE/src" exec ./.venv/bin/python -m aireader run --only-if-stale

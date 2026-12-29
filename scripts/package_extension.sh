#!/bin/bash
# 打包浏览器扩展：先构建，再把 dist/ 打成 zip（用于 GitHub Release 或手动分发）
#
#   ./scripts/package_extension.sh            输出 dist-packages/aireader-extension-<version>.zip
#
# 注意：zip 内的根目录就是扩展本体，解压后可直接「加载已解压的扩展程序」。

set -euo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$BASE"

VERSION="$(PYTHONPATH="$BASE/src" python3 -c 'import aireader; print(aireader.__version__)' 2>/dev/null \
  || ./.venv/bin/python -c 'import aireader; print(aireader.__version__)')"
OUT="$BASE/dist-packages"
ZIP="$OUT/aireader-extension-$VERSION.zip"

if ! command -v npm >/dev/null 2>&1; then
  echo "需要 Node.js 与 npm 才能构建扩展：https://nodejs.org" >&2
  exit 1
fi

echo "==> 安装依赖"
cd "$BASE/extension"
if [[ ! -d node_modules ]]; then
  npm ci --silent 2>/dev/null || npm install --silent
fi

echo "==> 构建扩展（v${VERSION}）"
npm run build

echo "==> 打包"
mkdir -p "$OUT"
rm -f "$ZIP"
cd "$BASE/extension/dist"
zip -qr "$ZIP" . -x "*.DS_Store"

echo "完成：$ZIP"
echo "安装：Chrome → chrome://extensions → 开发者模式 → 加载已解压的扩展程序 → 选择 extension/dist"

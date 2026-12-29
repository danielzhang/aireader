#!/bin/bash
# 安装 / 卸载本地运行时（macOS）
#
#   ./scripts/install.sh              安装并启动（每日 08:00 自动采集）
#   ./scripts/install.sh --uninstall   卸载
#
# 安装会把运行时（Python 包）装进 ~/Library/Application Support/AIReader/.venv，
# 配置与数据也放在那里。这样无论仓库放在哪里（包括桌面这类受系统隐私保护的目录）
# 都能正常运行，也不会把用户配置混进源码目录。

set -euo pipefail

BASE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_NAME="AIReader"
RUNTIME="$HOME/Library/Application Support/$APP_NAME"
VENV="$RUNTIME/.venv"
AGENTS="$HOME/Library/LaunchAgents"
DOMAIN="gui/$(id -u)"
DAEMON_LABEL="com.aireader.daemon"
DAILY_LABEL="com.aireader.daily"
PORT=8787

uninstall() {
  for label in "$DAEMON_LABEL" "$DAILY_LABEL"; do
    launchctl bootout "$DOMAIN/$label" 2>/dev/null || true
    rm -f "$AGENTS/$label.plist"
  done
  # 旧版本遗留的服务
  launchctl bootout "$DOMAIN/com.itinfocollector.server" 2>/dev/null || true
  rm -f "$AGENTS/com.itinfocollector.server.plist"
  pkill -f "itinfocollector/.*serve.py" 2>/dev/null || true
  echo "已卸载本地运行时（运行目录与数据保留：$RUNTIME）"
}

port_busy() {
  lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1
}

wait_port_free() {
  for _ in $(seq 1 24); do
    port_busy || return 0
    sleep 0.5
  done
  return 1
}

if [[ "${1:-}" == "--uninstall" ]]; then
  uninstall
  exit 0
fi

echo "==> 准备运行目录 $RUNTIME"
mkdir -p "$RUNTIME/config" "$RUNTIME/data" "$RUNTIME/logs" "$AGENTS"

echo "==> 准备 Python 环境"
if [[ ! -x "$VENV/bin/python" ]]; then
  python3 -m venv "$VENV"
fi
"$VENV/bin/pip" install -q --upgrade pip setuptools wheel >/dev/null
# 先装依赖，再强制重装包本身：版本号不变时 pip 默认不会更新代码
"$VENV/bin/pip" install -q "$BASE"
"$VENV/bin/pip" install -q --force-reinstall --no-deps "$BASE"

echo "==> 生成配置（已有文件不覆盖）"
AIREADER_HOME="$RUNTIME" "$VENV/bin/aireader" config init

# 旧版本把代码放在 src/ 与 runner/，残留会让守护进程跑到旧代码
rm -rf "$RUNTIME/src" "$RUNTIME/runner"
rm -f "$RUNTIME/requirements.txt"

if [[ ! -f "$RUNTIME/.env" ]]; then
  cp "$BASE/.env.example" "$RUNTIME/.env"
  chmod 600 "$RUNTIME/.env"
fi

echo "==> 注册守护进程"
cat >"$AGENTS/$DAEMON_LABEL.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$DAEMON_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$VENV/bin/aireader</string>
    <string>serve</string>
    <string>--port</string><string>$PORT</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>AIREADER_HOME</key><string>$RUNTIME</string>
  </dict>
  <key>WorkingDirectory</key><string>$RUNTIME</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$RUNTIME/logs/launchd.out.log</string>
  <key>StandardErrorPath</key><string>$RUNTIME/logs/launchd.err.log</string>
</dict>
</plist>
PLIST

cat >"$AGENTS/$DAILY_LABEL.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$DAILY_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/curl</string>
    <string>-sS</string><string>-X</string><string>POST</string>
    <string>-H</string><string>Content-Type: application/json</string>
    <string>-d</string><string>{}</string>
    <string>http://127.0.0.1:$PORT/run</string>
  </array>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>$RUNTIME/logs/daily.log</string>
  <key>StandardErrorPath</key><string>$RUNTIME/logs/daily.err.log</string>
</dict>
</plist>
PLIST

echo "==> 释放端口 $PORT"
# 停掉旧版本残留进程，否则新守护进程会因为端口占用反复重启
launchctl bootout "$DOMAIN/com.itinfocollector.server" 2>/dev/null || true
rm -f "$AGENTS/com.itinfocollector.server.plist"
pkill -f "itinfocollector/.*serve.py" 2>/dev/null || true
launchctl bootout "$DOMAIN/$DAEMON_LABEL" 2>/dev/null || true
if ! wait_port_free; then
  echo "警告：端口 $PORT 仍被占用，守护进程可能无法启动。请检查：lsof -nP -iTCP:$PORT -sTCP:LISTEN" >&2
fi

for label in "$DAEMON_LABEL" "$DAILY_LABEL"; do
  launchctl bootout "$DOMAIN/$label" 2>/dev/null || true
  launchctl bootstrap "$DOMAIN" "$AGENTS/$label.plist"
  launchctl enable "$DOMAIN/$label"
done

sleep 2
echo
echo "完成。"
echo "  数据接口：http://127.0.0.1:$PORT/feed.json"
echo "  每日任务：08:00 自动执行（机器休眠会顺延补跑）"
echo "  配置文件：$RUNTIME/config/"
echo "  凭据文件：$RUNTIME/.env"
echo "  自检命令：$VENV/bin/aireader doctor"
echo "  查看日志：tail -f \"$RUNTIME/logs/runner.log\""
echo
echo "下一步：把豆包搜索的 Key 填进 $RUNTIME/.env，并在 providers.yaml 里把 fetch.provider 改成 doubao_search"

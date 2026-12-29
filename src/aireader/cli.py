"""命令行入口。

    aireader serve                    启动本地运行时（默认 8787）
    aireader run [--force]            立即执行一次采集
    aireader status                   查看当前状态
    aireader doctor                   自检：配置、凭据、CLI、端口、守护进程、今日数据
    aireader config init|check|migrate 配置生命周期
    aireader x login|check            X（Twitter）关注流：登录与自检
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys

from aireader import settings
from aireader.app import pipeline
from aireader.errors import ConfigError
from aireader.infra import config as config_mod
from aireader.infra import state, store

_MARKS = {"ok": "[ok]  ", "warn": "[warn]", "fail": "[fail]"}


# ---------------------------------------------------------------- 输出

def _print_rows(rows: list[tuple[str, str]]) -> int:
    for level, text in rows:
        print(f"{_MARKS.get(level, level)} {text}")
    return 1 if any(level == "fail" for level, _ in rows) else 0


# ---------------------------------------------------------------- doctor

def _port_open(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def _daemon_loaded() -> bool | None:
    """macOS 上查 launchd 是否加载了守护进程；其他平台返回 None（不适用）。"""
    if sys.platform != "darwin":
        return None
    proc = subprocess.run(
        ["launchctl", "print", f"gui/{os.getuid()}/com.aireader.daemon"],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0


def _credential_names(providers: dict, accounts: list[dict]) -> list[str]:
    names: list[str] = []
    fetch = providers.get("fetch") or {}
    ark = fetch.get("ark_bot") or {}
    openai = (providers.get("score") or {}).get("openai") or {}
    for name in (fetch.get("api_key_env"), ark.get("api_key_env"), ark.get("bot_id_env"), openai.get("api_key_env")):
        if name:
            names.append(name)
    for account in accounts:
        secret = (account.get("auth") or {}).get("secret_env")
        if secret:
            names.append(secret)
    return names


def _doctor() -> int:
    rows: list[tuple[str, str]] = [("ok", f"运行目录 {settings.BASE}")]
    rows.extend(config_mod.check())

    providers: dict = {}
    accounts: list[dict] = []
    try:
        providers = config_mod.load_providers()
        accounts = config_mod.load_accounts()
    except ConfigError as exc:
        rows.append(("fail", f"无法读取供应商配置：{exc}"))

    for name in _credential_names(providers, accounts):
        if os.environ.get(name):
            rows.append(("ok", f"凭据 {name} 已设置"))
        else:
            rows.append(("warn", f"凭据 {name} 未设置（相关通道会跳过）"))

    command = ((providers.get("score") or {}).get("command") or ["codex"])[0]
    if pipeline.has_command(command):
        rows.append(("ok", f"终筛命令 {command} 可用"))
    else:
        rows.append(("warn", f"终筛命令 {command} 不存在（将用规则评分兜底）"))

    if _port_open(8787):
        rows.append(("ok", "服务 127.0.0.1:8787 在监听"))
    else:
        rows.append(("warn", "服务 127.0.0.1:8787 未监听（执行 aireader serve 或 scripts/install.sh）"))

    loaded = _daemon_loaded()
    if loaded is None:
        rows.append(("warn", "守护进程检查仅支持 macOS"))
    elif loaded:
        rows.append(("ok", "守护进程 com.aireader.daemon 已加载"))
    else:
        rows.append(("warn", "守护进程 com.aireader.daemon 未加载"))

    feed = store.read_feed()
    if not feed:
        rows.append(("warn", "还没有生成过结果"))
    elif feed.get("data_date") == state.today():
        rows.append(("ok", f"今日数据 {feed['data_date']}（{len(feed.get('items') or [])} 条，引擎 {feed.get('engine')}）"))
    else:
        rows.append(("warn", f"最新结果是 {feed.get('data_date')}，今天还没跑"))
    return _print_rows(rows)


# ---------------------------------------------------------------- config

def _config(args) -> int:
    if args.config_command == "init":
        created = config_mod.init_config()
        if created:
            print(f"已生成 {len(created)} 份配置到 {settings.CONFIG_DIR}：{', '.join(created)}")
        else:
            print(f"配置已齐全，未做改动：{settings.CONFIG_DIR}")
        return 0

    if args.config_command == "check":
        code = _print_rows(config_mod.check())
        print("完整自检（凭据 / CLI / 端口 / 守护进程）请运行 aireader doctor")
        return code

    if args.config_command == "migrate":
        for line in config_mod.migrate():
            print(line)
        return 0

    print("用法：aireader config init|check|migrate")
    return 0


# ---------------------------------------------------------------- x.com

def _x(args) -> int:
    from aireader.app import x as x_flow

    raw = config_mod.load_document("accounts.yaml").get("accounts") or []
    account = x_flow.pick_account(raw)
    if not account:
        print("accounts.yaml 里还没有 x_timeline 账户，先加一条（示例见 docs/configuration.md）")
        return 1

    if args.x_command == "login":
        profile = x_flow.profile_of(account)
        print(f"打开 Chrome 登录 X，登录态会存进 {profile}")
        print("在窗口里完成登录后直接关闭窗口即可；之后抓取都用这份登录态。")
        code = x_flow.login(account)
        if code != 0:
            print(f"Chrome 异常退出（{code}）：检查是否安装了 Chrome，或用 AIREADER_CHROME 指定路径")
            return 1
        print("窗口已关闭。执行 aireader x check 确认登录态")
        return 0

    if args.x_command == "check":
        payload = x_flow.check(account)
        if not payload["chrome"]:
            print("[fail] 找不到 Chrome（可用 AIREADER_CHROME 指定路径）")
            return 1
        print(f"[ok]   Chrome {payload['chrome']}")
        print(f"[ok]   登录态目录 {payload['profile']}")
        if payload["tweets"]:
            print(f"[ok]   首页可见 {payload['tweets']} 条推文，登录态可用")
            return 0
        print("[warn] 首页没看到推文：未登录或登录态已过期，执行 aireader x login")
        return 1

    print("用法：aireader x login|check")
    return 0


# ---------------------------------------------------------------- 主入口

def main() -> int:
    parser = argparse.ArgumentParser(prog="aireader", description="AI Reader 本地运行时")
    sub = parser.add_subparsers(dest="command")

    serve_p = sub.add_parser("serve", help="启动 HTTP 服务")
    serve_p.add_argument("--port", type=int, default=8787)

    run_p = sub.add_parser("run", help="执行一次采集")
    run_p.add_argument("--force", action="store_true", help="忽略冷却限制")
    run_p.add_argument("--only-if-stale", action="store_true", help="当天已有结果则跳过")
    run_p.add_argument("-v", "--verbose", action="store_true")

    status_p = sub.add_parser("status", help="查看状态")
    status_p.add_argument("-v", "--verbose", action="store_true")

    sub.add_parser("doctor", help="自检：配置、凭据、CLI、端口、守护进程、今日数据")

    config_p = sub.add_parser("config", help="配置生命周期")
    config_sub = config_p.add_subparsers(dest="config_command")
    config_sub.add_parser("init", help="把示例配置铺到运行目录（不覆盖已有文件）")
    config_sub.add_parser("check", help="校验配置文件")
    config_sub.add_parser("migrate", help="升级配置文件版本（改动前自动备份）")

    x_p = sub.add_parser("x", help="X（Twitter）关注流：登录与自检")
    x_sub = x_p.add_subparsers(dest="x_command")
    x_sub.add_parser("login", help="打开 Chrome 手动登录 X（登录态存进独立 profile）")
    x_sub.add_parser("check", help="检查 Chrome 与 X 登录态是否可用")

    args = parser.parse_args()
    settings.load_dotenv()
    settings.setup_logging(getattr(args, "verbose", False))

    if args.command == "serve":
        from aireader.infra import http

        http.serve(args.port)
        return 0

    if args.command == "status":
        payload = state.read_status()
        payload["today"] = state.today()
        payload["cooldown_remaining"] = state.cooldown_remaining()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.command == "doctor":
        return _doctor()

    if args.command == "config":
        return _config(args)

    if args.command == "x":
        return _x(args)

    if args.command == "run":
        if args.only_if_stale:
            from aireader.infra import store

            feed = store.read_feed()
            if feed and feed.get("data_date") == state.today():
                print(f"今天已有结果（{feed['data_date']}，{len(feed.get('items') or [])} 条），跳过")
                return 0
        try:
            feed = pipeline.execute(force=args.force)
        except pipeline.AlreadyRunning:
            print("已有任务在运行，本次跳过")
            return 2
        except Exception as exc:  # noqa: BLE001
            print(f"执行失败: {exc}")
            return 1
        print(f"完成：{len(feed['items'])} 条（引擎 {feed['engine']}，日期 {feed['data_date']}）")
        for item in feed["items"][:5]:
            print(f"  · [{item['score']}] {item['title'][:56]}")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())

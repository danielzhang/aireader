"""本地运行时 HTTP 服务：只读数据接口 + 任务触发接口。

仅监听 127.0.0.1，不对外网开放。
    GET  /feed.json?date=YYYY-MM-DD   结果（缺省为最近一次成功结果）
    GET  /status.json                 任务状态、进度、冷却
    POST /run  {"force": true}        触发执行
    GET  /health                      存活探针

这是入口层（与 cli 并列）：只做协议转换，可以直接依赖 app 层。
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from aireader.app import pipeline, scheduler
from aireader.infra import state, store

log = logging.getLogger(__name__)

HOST = "127.0.0.1"
DEFAULT_PORT = 8787


class Handler(BaseHTTPRequestHandler):
    server_version = "AIReader/2.0"

    # -------------------------------------------------- 基础
    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:  # 降低噪音
        if not self.path.startswith(("/status.json", "/health")):
            log.debug("%s %s", self.address_string(), fmt % args)

    # -------------------------------------------------- 路由
    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send(204, {})

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        route = parsed.path.rstrip("/") or "/"
        query = urllib.parse.parse_qs(parsed.query)

        if route == "/health":
            return self._send(200, {"ok": True, "date": state.today()})

        if route == "/status.json":
            status = state.read_status()
            status["today"] = state.today()
            status["cooldown_remaining"] = state.cooldown_remaining()
            status["dates"] = store.list_dates()
            return self._send(200, status)

        if route == "/feed.json":
            date = next(iter(query.get("date") or []), None)
            feed = store.feed_with_meta(date)
            if not feed:
                return self._send(404, {"error": "no_feed", "date": date})
            return self._send(200, feed)

        return self._send(404, {"error": "not_found", "path": route})

    def do_POST(self) -> None:  # noqa: N802
        route = urllib.parse.urlsplit(self.path).path.rstrip("/")
        if route != "/run":
            return self._send(404, {"error": "not_found"})

        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            body = {}
        force = bool(body.get("force"))

        if state.read_status().get("state") == "running":
            return self._send(409, {"error": "already_running", "status": state.read_status()})

        remaining = state.cooldown_remaining()
        if remaining > 0 and not force:
            return self._send(429, {"error": "cooldown", "remaining": remaining})

        def runner() -> None:
            try:
                pipeline.execute(force=force)
            except pipeline.AlreadyRunning:
                log.info("触发被忽略：已有任务在运行")
            except Exception as exc:  # noqa: BLE001 - 后台任务异常不拖垮服务
                log.warning("后台任务失败: %s", exc)

        threading.Thread(target=runner, name="pipeline", daemon=True).start()
        return self._send(202, {"accepted": True, "force": force})


def serve(port: int = DEFAULT_PORT) -> None:
    try:
        server = ThreadingHTTPServer((HOST, port), Handler)
    except OSError as exc:
        log.error(
            "端口 %d 无法监听（%s）。请检查是否已有进程占用：lsof -nP -iTCP:%d -sTCP:LISTEN",
            port, exc, port,
        )
        raise
    log.info("本地运行时已启动: http://%s:%d", HOST, port)
    scheduler.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("已停止")
    finally:
        server.server_close()

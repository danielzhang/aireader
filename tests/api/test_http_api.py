"""API 测试：起真实 HTTP 服务，验证 4 个只读/触发接口与边界。"""

from __future__ import annotations

import json
import threading
from http.server import ThreadingHTTPServer

import pytest
import requests

from aireader import settings
from aireader.app import pipeline
from aireader.infra import http, state


@pytest.fixture
def api():
    server = ThreadingHTTPServer(("127.0.0.1", 0), http.Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def _write_feed(date: str) -> dict:
    feed = {
        "data_date": date,
        "generated_at": f"{date}T08:00:00+08:00",
        "stale": False,
        "engine": "rules",
        "provider": "auto",
        "stages": {},
        "stats": {},
        "categories": [{"name": "模型与工具", "count": 1}],
        "items": [{"id": "a", "title": "标题"}],
    }
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (settings.DATA_DIR / "feed.json").write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
    return feed


class TestHealth:
    def test_存活探针(self, api):
        resp = requests.get(f"{api}/health", timeout=5)
        assert resp.status_code == 200
        assert resp.json() == {"ok": True, "date": state.today()}

    def test_未知路径_404(self, api):
        resp = requests.get(f"{api}/nope", timeout=5)
        assert resp.status_code == 404
        assert resp.json()["error"] == "not_found"

    def test_cors_预检(self, api):
        resp = requests.options(f"{api}/feed.json", timeout=5)
        assert resp.status_code == 204
        assert resp.headers["Access-Control-Allow-Origin"] == "*"
        assert "GET" in resp.headers["Access-Control-Allow-Methods"]


class TestStatus:
    def test_默认状态包含派生字段(self, api):
        payload = requests.get(f"{api}/status.json", timeout=5).json()
        assert payload["state"] == "idle"
        assert payload["today"] == state.today()
        assert payload["cooldown_remaining"] == 0
        assert payload["dates"] == []

    def test_列出归档日期(self, api):
        (settings.ARCHIVE_DIR / "2026-12-21.json").write_text("{}", encoding="utf-8")
        (settings.ARCHIVE_DIR / "2026-12-20.json").write_text("{}", encoding="utf-8")
        payload = requests.get(f"{api}/status.json", timeout=5).json()
        assert payload["dates"] == ["2026-12-21", "2026-12-20"]

    def test_状态文件内容透出(self, api):
        state.write_status(state="failed", last_error="拉取失败")
        payload = requests.get(f"{api}/status.json", timeout=5).json()
        assert payload["state"] == "failed"
        assert payload["last_error"] == "拉取失败"

    def test_冷却剩余秒数(self, api):
        state.start_cooldown(10)
        payload = requests.get(f"{api}/status.json", timeout=5).json()
        assert payload["cooldown_remaining"] > 500


class TestFeed:
    def test_没有结果时_404(self, api):
        resp = requests.get(f"{api}/feed.json", timeout=5)
        assert resp.status_code == 404
        assert resp.json()["error"] == "no_feed"

    def test_返回最新结果(self, api):
        _write_feed(state.today())
        resp = requests.get(f"{api}/feed.json", timeout=5)
        assert resp.status_code == 200
        assert resp.json()["stale"] is False

    def test_非当天结果标记_stale(self, api):
        _write_feed("2020-01-01")
        assert requests.get(f"{api}/feed.json", timeout=5).json()["stale"] is True

    def test_按日期读取归档(self, api):
        (settings.ARCHIVE_DIR / "2026-12-20.json").write_text(
            json.dumps({"data_date": "2026-12-20", "items": []}), encoding="utf-8"
        )
        resp = requests.get(f"{api}/feed.json", params={"date": "2026-12-20"}, timeout=5)
        assert resp.status_code == 200
        assert resp.json()["data_date"] == "2026-12-20"

    def test_归档缺失时_404(self, api):
        resp = requests.get(f"{api}/feed.json", params={"date": "1999-01-01"}, timeout=5)
        assert resp.status_code == 404
        assert resp.json()["date"] == "1999-01-01"

    def test_禁用缓存(self, api):
        _write_feed(state.today())
        assert "no-store" in requests.get(f"{api}/feed.json", timeout=5).headers["Cache-Control"]


class TestRun:
    def test_触发返回_202(self, api, monkeypatch):
        fired = threading.Event()
        monkeypatch.setattr(pipeline, "execute", lambda force=False: fired.set())

        resp = requests.post(f"{api}/run", json={}, timeout=5)
        assert resp.status_code == 202
        assert resp.json() == {"accepted": True, "force": False}
        assert fired.wait(5)

    def test_force_透传(self, api, monkeypatch):
        fired = threading.Event()
        monkeypatch.setattr(pipeline, "execute", lambda force=False: fired.set())

        resp = requests.post(f"{api}/run", json={"force": True}, timeout=5)
        assert resp.status_code == 202
        assert resp.json()["force"] is True
        assert fired.wait(5)

    def test_运行中返回_409(self, api, monkeypatch):
        monkeypatch.setattr(pipeline, "execute", lambda force=False: pytest.fail("不应执行"))
        state.write_status(state="running")

        resp = requests.post(f"{api}/run", json={}, timeout=5)
        assert resp.status_code == 409
        assert resp.json()["error"] == "already_running"

    def test_冷却中返回_429(self, api, monkeypatch):
        monkeypatch.setattr(pipeline, "execute", lambda force=False: pytest.fail("不应执行"))
        state.start_cooldown(10)

        resp = requests.post(f"{api}/run", json={}, timeout=5)
        assert resp.status_code == 429
        assert resp.json()["remaining"] > 500

    def test_冷却中_force_仍然执行(self, api, monkeypatch):
        fired = threading.Event()
        monkeypatch.setattr(pipeline, "execute", lambda force=False: fired.set())
        state.start_cooldown(10)

        assert requests.post(f"{api}/run", json={"force": True}, timeout=5).status_code == 202
        assert fired.wait(5)

    def test_非法_json_按空处理(self, api, monkeypatch):
        fired = threading.Event()
        monkeypatch.setattr(pipeline, "execute", lambda force=False: fired.set())

        resp = requests.post(f"{api}/run", data="not json", timeout=5)
        assert resp.status_code == 202
        assert fired.wait(5)

    def test_未知_POST_路径_404(self, api):
        assert requests.post(f"{api}/trigger", json={}, timeout=5).status_code == 404

    def test_后台异常不影响服务(self, api, monkeypatch):
        def boom(force=False):
            raise RuntimeError("拉取失败")

        monkeypatch.setattr(pipeline, "execute", boom)
        assert requests.post(f"{api}/run", json={}, timeout=5).status_code == 202
        # 服务仍可用
        assert requests.get(f"{api}/health", timeout=5).status_code == 200

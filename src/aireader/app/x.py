"""X 关注流的人工步骤：登录窗口与登录态自检。

抓取本身在 adapters/fetch/x_timeline.py；这里只负责挑账户、补默认值、把结果整理成 CLI 可打印的结构。
"""

from __future__ import annotations

from aireader.adapters.fetch import x_timeline


def pick_account(accounts: list[dict]) -> dict:
    """从 accounts.yaml 的原始列表里挑第一个 x_timeline 账户（不在意 enabled）。"""
    for account in accounts:
        if isinstance(account, dict) and account.get("strategy") == "x_timeline":
            return account
    return {}


def profile_of(account: dict) -> str:
    return str(account.get("profile") or x_timeline.DEFAULT_PROFILE)


def login(account: dict) -> int:
    """打开有头 Chrome 让用户手动登录，返回退出码。"""
    return x_timeline.launch_login(profile_of(account))


def check(account: dict) -> dict:
    """抓一次首页，判断登录态是否可用。"""
    payload = {
        "chrome": x_timeline.chrome_binary(),
        "profile": profile_of(account),
        "configured": bool(account),
        "tweets": 0,
        "logged_in": False,
    }
    if not payload["chrome"]:
        return payload
    url = str(account.get("url") or x_timeline.DEFAULT_URL)
    html = x_timeline.dump_dom(profile_of(account), url, wait_ms=5000, timeout=90)
    tweets = len(x_timeline.parse_timeline_html(html, account or {"id": "x", "name": "X"}))
    payload["tweets"] = tweets
    payload["logged_in"] = tweets > 0
    return payload

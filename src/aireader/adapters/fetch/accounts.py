"""个人账户内容源：从你已登录的页面或手动导出文件中取内容。

三种策略：
  http_cookie   带 Cookie 请求页面并用 CSS 选择器抽取
  manual_export 读取你导出的 JSON / 纯文本链接清单
  x_timeline    X（Twitter）单条时间线，用本机 Chrome 登录态渲染后解析（见 x_timeline.py）
  x_following   先读你的 /following 名单，再逐个抓这些人主页的最近推文（关注变化自动生效）

Cookie 只从环境变量读取，配置文件里只写变量名。
"""

from __future__ import annotations

import json
import logging
import os
import pathlib
import re

import requests
from bs4 import BeautifulSoup

from aireader.adapters.fetch import x_timeline
from aireader.domain.models import make_candidate

log = logging.getLogger(__name__)

_JSON_KEYS_TITLE = ("title", "name", "headline")
_JSON_KEYS_URL = ("url", "link", "href")
_URL_LINE = re.compile(r"https?://\S+")


def _from_cookie(account: dict) -> list[dict]:
    auth = account.get("auth") or {}
    secret_env = auth.get("secret_env") or ""
    cookie = os.environ.get(secret_env, "")
    url = (account.get("url") or "").strip()
    if not cookie or not url:
        log.warning("账户 %s 缺少 Cookie(%s) 或 url，跳过", account.get("id"), secret_env)
        return []

    try:
        resp = requests.get(
            url,
            headers={
                "Cookie": cookie,
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
            },
            timeout=30,
        )
        resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        log.warning("账户 %s 请求失败: %s", account.get("id"), exc)
        return []

    extract = account.get("extract") or {}
    item_sel = extract.get("item_selector") or "article"
    title_sel = extract.get("title_selector") or "a"
    time_sel = extract.get("time_selector") or ""
    summary_sel = extract.get("summary_selector") or ""

    soup = BeautifulSoup(resp.text, "html.parser")
    items: list[dict] = []
    for node in soup.select(item_sel):
        link_node = node.select_one(title_sel) or node.select_one("a")
        if not link_node:
            continue
        href = str(link_node.get("href") or "")
        if href.startswith("/"):
            href = url.rstrip("/") + href
        summary_node = node.select_one(summary_sel) if summary_sel else None
        summary = summary_node.get_text(" ", strip=True) if summary_node else ""
        published = ""
        if time_sel:
            time_node = node.select_one(time_sel)
            if time_node:
                published = str(time_node.get("datetime") or time_node.get_text(strip=True))
        candidate = make_candidate(
            title=link_node.get_text(" ", strip=True),
            url=href,
            snippet=summary,
            source=account.get("name") or account.get("id") or "账户",
            published_at=published or None,
            tags=account.get("tags") or ["个人订阅"],
            origin="account",
        )
        if candidate:
            items.append(candidate)

    log.info("账户 %s 取到 %d 条", account.get("id"), len(items))
    return items


def _from_export(account: dict) -> list[dict]:
    raw_path = (account.get("path") or "").strip()
    if not raw_path:
        return []
    path = pathlib.Path(raw_path).expanduser()
    if not path.exists():
        log.warning("账户 %s 的导出文件不存在: %s", account.get("id"), path)
        return []

    text = path.read_text(encoding="utf-8", errors="ignore")
    items: list[dict] = []

    if path.suffix.lower() == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            log.warning("账户 %s 的 JSON 解析失败: %s", account.get("id"), exc)
            return []

        rows = data if isinstance(data, list) else data.get("items") or []
        for row in rows:
            if not isinstance(row, dict):
                continue
            title = next((row[k] for k in _JSON_KEYS_TITLE if row.get(k)), "")
            url = next((row[k] for k in _JSON_KEYS_URL if row.get(k)), "")
            candidate = make_candidate(
                title=str(title),
                url=str(url),
                snippet=str(row.get("summary") or row.get("desc") or ""),
                source=account.get("name") or account.get("id") or "账户",
                published_at=row.get("published_at") or row.get("date"),
                tags=account.get("tags") or ["个人订阅"],
                origin="account",
            )
            if candidate:
                items.append(candidate)
    else:
        for line in text.splitlines():
            match = _URL_LINE.search(line)
            if not match:
                continue
            url = match.group(0)
            title = line.replace(url, "").strip(" -|,\t") or url
            candidate = make_candidate(
                title=title,
                url=url,
                source=account.get("name") or account.get("id") or "账户",
                tags=account.get("tags") or ["个人订阅"],
                origin="account",
            )
            if candidate:
                items.append(candidate)

    log.info("账户 %s 从导出文件取到 %d 条", account.get("id"), len(items))
    return items


def fetch(accounts: list[dict]) -> list[dict]:
    if not accounts:
        return []
    results: list[dict] = []
    for account in accounts:
        strategy = account.get("strategy") or "manual_export"
        try:
            if strategy == "http_cookie":
                results.extend(_from_cookie(account))
            elif strategy == "x_timeline":
                results.extend(x_timeline.fetch(account))
            elif strategy == "x_following":
                results.extend(x_timeline.fetch_following(account))
            else:
                results.extend(_from_export(account))
        except Exception as exc:  # noqa: BLE001 - 单个账户失败不影响整体
            log.warning("账户 %s 处理异常: %s", account.get("id"), exc)
    return results

"""X（Twitter）关注流：借本机 Chrome 渲染后用 DOM 解析。

X 的内容全由 JS 渲染，带 Cookie 直接请求只能拿到空壳，所以这里复用本机 Chrome：
以 headless 模式打开页面，`--dump-dom` 等渲染完成后把 DOM 打到 stdout，再用 bs4 解析。

登录态存在独立 profile 目录（默认 `$AIREADER_HOME/chrome-x`），
首次执行 `aireader x login` 手动登录一次，之后 headless 抓取沿用这份 Cookie。
"""

from __future__ import annotations

import logging
import os
import pathlib
import re
import shutil
import subprocess
import time

from bs4 import BeautifulSoup

from aireader import settings
from aireader.domain.models import make_candidate
from aireader.domain.text import normalize_time

log = logging.getLogger(__name__)

DEFAULT_PROFILE = str(settings.BASE / "chrome-x")
DEFAULT_URL = "https://x.com/home"
LOGIN_URL = "https://x.com/login"
# 逐个抓主页时的间隔：连着发会被 X 限流（页面直接返回空），慢一点更稳
_PAGE_PAUSE = 3.0
# 某个人的主页返回空时，等一会儿再试一次（限流窗口通常很短）
_RETRY_PAUSE = 10.0

# 常见安装位置，按优先级探测；可用 AIREADER_CHROME 环境变量显式指定
_CHROME_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
)
_CHROME_NAMES = ("google-chrome", "chromium", "chromium-browser")

_STATUS_SUFFIX = re.compile(r"/(photo|video|analytics)(/.*)?$")
# 推广推文的角标文案；注意 placementTracking 是「所有」推文的曝光埋点，不能当广告标记
_AD_LABELS = {"Promoted", "Ad", "广告", "推广"}
# headless 默认 UA 带 HeadlessChrome，X 会直接断连（页面返回空），所以统一伪装成普通 Chrome。
# 代价是 X 会下发改版后的 DOM（没有 data-testid），因此解析器同时兼容新旧两套结构。
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def chrome_binary() -> str | None:
    """本机 Chrome 可执行文件；找不到返回 None。"""
    override = os.environ.get("AIREADER_CHROME") or ""
    if override and pathlib.Path(override).exists():
        return override
    for path in _CHROME_PATHS:
        if pathlib.Path(path).exists():
            return path
    for name in _CHROME_NAMES:
        found = shutil.which(name)
        if found:
            return found
    return None


def _base_args(chrome: str, profile: str) -> list[str]:
    path = pathlib.Path(profile).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return [
        chrome,
        f"--user-data-dir={path}",
        f"--user-agent={_USER_AGENT}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--mute-audio",
        "--hide-scrollbars",
    ]


def dump_dom(profile: str, url: str, wait_ms: int = 5000, timeout: int = 120) -> str:
    """headless 渲染并返回最终 DOM；Chrome 不可用时返回空串。"""
    chrome = chrome_binary()
    if not chrome:
        log.warning("找不到 Chrome，X 关注流跳过（可用 AIREADER_CHROME 指定路径）")
        return ""
    cmd = _base_args(chrome, profile) + [
        "--headless=new",
        f"--virtual-time-budget={wait_ms}",
        "--dump-dom",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("X 页面渲染失败: %s", exc)
        return ""
    if proc.returncode != 0 and not proc.stdout:
        log.warning("Chrome 退出码 %s：%s", proc.returncode, (proc.stderr or "")[-300:])
        return ""
    return proc.stdout


def _absolute(href: str) -> str:
    if href.startswith("/"):
        return "https://x.com" + href
    if href.startswith("http"):
        return href
    return ""


def _is_promoted(node) -> bool:
    """正文之外的角标文案是「推广 / Promoted」时判为广告。"""
    for span in node.find_all("span"):
        if span.get_text(strip=True) not in _AD_LABELS:
            continue
        if span.find_parent(attrs={"data-testid": "tweetText"}) is not None:
            continue
        return True
    return False


_STATUS_ID = re.compile(r"/status/(\d+)$")
_RELATIVE = re.compile(r"^(\d+)\s*([smhd])$")
_RELATIVE_UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def _relative_time(label: str) -> str | None:
    """改版页面只有「15h」这类相对时间，按渲染时刻换算成 ISO。"""
    match = _RELATIVE.match((label or "").strip())
    if not match:
        return None
    return normalize_time(int(time.time()) - int(match.group(1)) * _RELATIVE_UNIT[match.group(2)])


def _status_anchor(node) -> tuple[str, str]:
    """取节点里第一条推文的（永久链接, 时间标签文本）。

    同一条推文常有多个链接（正文、时间），时间标签只在其中一个上，所以要遍历完再取。
    """
    url = ""
    label = ""
    for anchor in node.select('a[href*="/status/"]'):
        href = _STATUS_SUFFIX.sub("", str(anchor.get("href") or "").split("?")[0])
        if not _STATUS_ID.search(href):
            continue
        current = _absolute(href)
        if not url:
            url = current
        elif current != url:  # 引用推文的链接，跳过
            continue
        text = anchor.get_text(" ", strip=True)
        if text and not label:
            label = text
    return url, label


def _parse_redesign(soup, account: dict) -> list[dict]:
    """X 新版 DOM（改用 role=article，没有 data-testid、也没有 datetime）的兜底解析。"""
    source = account.get("name") or account.get("id") or "X"
    tags = account.get("tags") or ["个人订阅"]
    items: list[dict] = []
    seen: set[str] = set()
    for node in soup.select('[role="article"]'):
        url, label = _status_anchor(node)
        if not url or url in seen:
            continue
        text_node = node.select_one("[lang]")
        text = text_node.get_text("\n", strip=True) if text_node else ""
        if not text:
            continue
        seen.add(url)
        lines = [line for line in text.split("\n") if line.strip()]
        candidate = make_candidate(
            title=lines[0][:120] if lines else "",
            url=url,
            snippet=" ".join(lines)[:600],
            source=source,
            published_at=_relative_time(label),
            tags=tags,
            origin="x_timeline",
        )
        if candidate:
            items.append(candidate)
    return items


def parse_timeline_html(html: str, account: dict) -> list[dict]:
    """从渲染后的 DOM 中抽取推文（纯函数，便于用 fixture 测试）。"""
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    include_reposts = bool(account.get("include_reposts"))
    source = account.get("name") or account.get("id") or "X"
    tags = account.get("tags") or ["个人订阅"]

    nodes = soup.select('article[data-testid="tweet"]')
    if not nodes:  # 改版后的页面没有 data-testid
        return _parse_redesign(soup, account)

    items: list[dict] = []
    seen: set[str] = set()
    for node in nodes:
        if _is_promoted(node):  # 广告
            continue
        if not include_reposts and node.select_one('[data-testid="socialContext"]'):  # 「XX 转推了」
            continue

        text_node = node.select_one('[data-testid="tweetText"]')
        text = text_node.get_text("\n", strip=True) if text_node else ""
        if not text:
            continue

        time_node = node.select_one("time[datetime]")
        anchor = time_node.find_parent("a") if time_node else None
        anchor = anchor or node.select_one('a[href*="/status/"]')
        if anchor is None:
            continue
        href = _STATUS_SUFFIX.sub("", str(anchor.get("href") or "").split("?")[0])
        url = _absolute(href)
        if not url or "/status/" not in url or url in seen:
            continue
        seen.add(url)

        lines = [line for line in text.split("\n") if line.strip()]
        title = lines[0][:120] if lines else ""
        candidate = make_candidate(
            title=title,
            url=url,
            snippet=" ".join(lines)[:600],
            source=source,
            published_at=str(time_node.get("datetime") or "") if time_node else None,
            tags=tags,
            origin="x_timeline",
        )
        if candidate:
            items.append(candidate)
    return items


def fetch(account: dict) -> list[dict]:
    """抓一个 x_timeline 账户的关注流。"""
    profile = str(account.get("profile") or DEFAULT_PROFILE)
    url = str(account.get("url") or DEFAULT_URL)
    html = dump_dom(profile, url)
    items = parse_timeline_html(html, account)
    if not items:
        log.warning(
            "账户 %s 没取到推文：可能未登录、登录窗口还开着占用了 profile，或页面结构有变。"
            "先关掉登录窗口，再执行 aireader x login / aireader x check",
            account.get("id"),
        )
        return []
    log.info("账户 %s 取到 %d 条推文", account.get("id"), len(items))
    return items


def parse_following_html(html: str) -> list[dict]:
    """从「关注列表」页解析出被关注账号：[{handle, name}]（纯函数）。"""
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    people: list[dict] = []
    seen: set[str] = set()
    for cell in soup.select('li[data-key^="user-"] div[data-href]'):
        handle = str(cell.get("data-href") or "").strip().strip("/")
        if not handle or "/" in handle or handle in seen:
            continue
        seen.add(handle)
        lines = [line for line in cell.get_text("\n", strip=True).split("\n") if line]
        people.append({"handle": handle, "name": lines[0] if lines else handle})
    return people


def _read_following(profile: str, url: str, account_id: str, attempts: int = 3) -> list[dict]:
    """关注列表页会被 X 限流（连发直接返回空），失败时退避重试。"""
    for attempt in range(1, attempts + 1):
        people = parse_following_html(dump_dom(profile, url))
        if people:
            return people
        if attempt < attempts:
            wait = 5 * attempt
            log.info("账户 %s 关注名单为空，%d 秒后重试（第 %d 次）", account_id, wait, attempt + 1)
            time.sleep(wait)
    return []


def fetch_following(account: dict) -> list[dict]:
    """读一次关注列表页，再逐个抓这些人主页的首屏推文。

    关注列表每次现读，所以你在 X 上新关注谁，下一次采集就会自动带上。
    """
    profile = str(account.get("profile") or DEFAULT_PROFILE)
    url = str(account.get("url") or "").strip()
    if not url:
        log.warning("账户 %s 缺少 url（应形如 https://x.com/<你的用户名>/following）", account.get("id"))
        return []

    people = _read_following(profile, url, str(account.get("id") or "x_following"))
    if not people:
        log.warning(
            "账户 %s 没解析到关注名单：确认已登录、url 是你的 /following 页，或页面结构有变",
            account.get("id"),
        )
        return []

    limit = int(account.get("limit") or 20)
    people = people[:limit]
    log.info(
        "账户 %s 关注名单 %d 人，逐个抓最近推文（间隔 %.0f 秒，避免被限流）",
        account.get("id"),
        len(people),
        _PAGE_PAUSE,
    )

    items: list[dict] = []
    misses = 0
    for index, person in enumerate(people, 1):
        sub = {**account, "name": person["name"], "url": f"https://x.com/{person['handle']}"}
        got = parse_timeline_html(dump_dom(profile, sub["url"]), sub)
        if not got:  # 限流时会返回空页面，等一会儿再试一次
            time.sleep(_RETRY_PAUSE)
            got = parse_timeline_html(dump_dom(profile, sub["url"]), sub)
        if got:
            items.extend(got)
            misses = 0
        else:
            misses += 1
            log.info("账户 %s：%s 没取到推文，跳过", account.get("id"), person["handle"])
            if misses >= 3:
                log.warning("账户 %s 连续 %d 人取不到，疑似被 X 限流，本次中止（下次执行会重试）", account.get("id"), misses)
                break
        if index < len(people):
            time.sleep(_PAGE_PAUSE)
    log.info("账户 %s 共取到 %d 条推文", account.get("id"), len(items))
    return items


def launch_login(profile: str, url: str = LOGIN_URL) -> int:
    """打开有头 Chrome 让用户登录，返回 Chrome 退出码；找不到 Chrome 返回 1。"""
    chrome = chrome_binary()
    if not chrome:
        log.error("找不到 Chrome，无法打开登录窗口（可用 AIREADER_CHROME 指定路径）")
        return 1
    cmd = _base_args(chrome, profile) + [url]
    try:
        return subprocess.run(cmd, check=False).returncode
    except OSError as exc:
        log.error("启动 Chrome 失败: %s", exc)
        return 1

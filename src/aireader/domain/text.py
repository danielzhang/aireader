"""文本与 URL 处理：清洗、归一化、相似度。全部纯函数。"""

from __future__ import annotations

import html
import re
import urllib.parse
from datetime import datetime, timezone

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_CLEAN_RE = re.compile(r"[^0-9a-z\u4e00-\u9fff]+")
_TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref", "spm", "from"}
_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
# 只剥离标准 HTML 标签，避免把 <custom-element> 这类技术名词误删
_HTML_TAGS = (
    r"(?:a|p|div|span|strong|em|b|i|u|s|br|hr|img|ul|ol|li|h[1-6]|figure|figcaption"
    r"|blockquote|code|pre|table|thead|tbody|tr|td|th|section|article|header|footer|small|sup|sub)"
)
_TAG_RE = re.compile(rf"<\s*/?\s*{_HTML_TAGS}\b[^>]*>", re.IGNORECASE)
_SPACE_RE = re.compile(r"\s+")


# ---------------------------------------------------------------- URL

def canonical_url(url: str) -> str:
    if not url:
        return ""
    try:
        parsed = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return url.strip()
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query) if k.lower() not in _TRACKING]
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = parsed.path.rstrip("/") or "/"
    return urllib.parse.urlunsplit((parsed.scheme or "https", netloc, path, urllib.parse.urlencode(query), ""))


def domain_of(url: str) -> str:
    try:
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def url_host(url: str) -> str:
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def host_matches(host: str, domains: list[str]) -> bool:
    host = (host or "").lower()
    for domain in domains or []:
        domain = str(domain).lower().lstrip(".").strip()
        if domain and (host == domain or host.endswith("." + domain)):
            return True
    return False


# ---------------------------------------------------------------- 文本

def clean_text(raw: str, limit: int) -> str:
    """去标签、反转义、压缩空白。摘要常带 HTML，直接展示会很难看。"""
    text = _TAG_RE.sub(" ", raw or "")
    text = html.unescape(text)
    text = _SPACE_RE.sub(" ", text).strip()
    return text[:limit]


def has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


def shingles(text: str) -> set:
    cleaned = _CLEAN_RE.sub("", (text or "").lower())
    if len(cleaned) < 4:
        return set(cleaned)
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)}


def similarity(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


# ---------------------------------------------------------------- 时间

def normalize_time(value) -> str | None:
    """把各种时间写法统一成带时区的 ISO8601，无法识别则返回 None。"""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 1e11 else value
        try:
            return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if text.isdigit():
        return normalize_time(int(text))
    if _ISO_RE.match(text):
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y-%m-%d", "%a, %d %b %Y %H:%M:%S %z"):
        try:
            return datetime.strptime(text, fmt).astimezone().isoformat()
        except ValueError:
            continue
    return None

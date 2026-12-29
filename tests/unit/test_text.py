"""domain.text：URL 归一化、清洗、相似度、时间归一。"""

from __future__ import annotations

import pytest

from aireader.domain.text import (
    canonical_url,
    clean_text,
    domain_of,
    has_cjk,
    host_matches,
    normalize_time,
    shingles,
    similarity,
    url_host,
)


class TestCanonicalUrl:
    def test_去追踪参数与锚点(self):
        assert canonical_url("https://www.Example.com/Post/?utm_source=x&id=2#frag") == "https://example.com/Post?id=2"

    def test_去尾斜杠并保留根路径(self):
        assert canonical_url("https://example.com/a/b/") == "https://example.com/a/b"
        assert canonical_url("http://example.com") == "http://example.com/"

    def test_空值原样返回(self):
        assert canonical_url("") == ""

    def test_域名大小写归一(self):
        assert canonical_url("HTTPS://WWW.Example.COM/a") == "https://example.com/a"


class TestDomain:
    def test_domain_of_去_www(self):
        assert domain_of("https://www.example.com/a") == "example.com"

    def test_url_host_保留_www(self):
        assert url_host("https://www.example.com/a") == "www.example.com"

    def test_非法_url_返回空(self):
        assert domain_of("") == ""
        assert url_host("") == ""

    @pytest.mark.parametrize("host, expected", [
        ("blog.example.com", True),
        ("example.com", True),
        ("notexample.com", False),
        ("", False),
    ])
    def test_host_matches_按域名后缀(self, host, expected):
        assert host_matches(host, ["example.com"]) is expected

    def test_host_matches_容忍前导点(self):
        assert host_matches("www.cnblogs.com", [".cnblogs.com"]) is True


class TestCleanText:
    def test_剥离标准标签(self):
        assert clean_text("<p>hello <strong>world</strong></p>", 100) == "hello world"

    def test_保留自定义标签名词(self):
        # <datasette-lite> 这类技术名词不能被当成 HTML 删掉
        assert clean_text("The <datasette-lite> Web Component", 100) == "The <datasette-lite> Web Component"

    def test_反转义与压缩空白(self):
        assert clean_text("a &amp; b\n\t c", 100) == "a & b c"

    def test_按长度截断(self):
        assert clean_text("abcdef", 3) == "abc"

    def test_空输入(self):
        assert clean_text(None, 10) == ""


class TestSimilarity:
    def test_短文本退化为字符集合(self):
        assert shingles("ab") == {"a", "b"}

    def test_双字切片(self):
        assert shingles("abcd") == {"ab", "bc", "cd"}

    def test_忽略标点与大小写(self):
        assert shingles("A, b!") == shingles("a b")

    def test_相似度边界(self):
        assert similarity({1, 2}, {1, 2}) == 1.0
        assert similarity({1, 2}, {3, 4}) == 0.0
        assert similarity(set(), {1}) == 0.0
        assert similarity({1, 2}, {2, 3}) == pytest.approx(1 / 3)


class TestHasCjk:
    def test_中文与英文(self):
        assert has_cjk("AI 前沿") is True
        assert has_cjk("AI frontier") is False
        assert has_cjk("") is False


class TestNormalizeTime:
    def test_带时区_iso_原样保留(self):
        assert normalize_time("2026-12-21T15:00:00+08:00") == "2026-12-21T15:00:00+08:00"

    def test_仅日期按_utc(self):
        assert normalize_time("2026-12-21") == "2026-12-21T00:00:00+00:00"

    def test_秒级与毫秒级时间戳(self):
        assert normalize_time(1_700_000_000) == "2023-11-14T22:13:20+00:00"
        assert normalize_time(1_700_000_000_000) == "2023-11-14T22:13:20+00:00"
        assert normalize_time("1700000000") == "2023-11-14T22:13:20+00:00"

    def test_z_后缀(self):
        assert normalize_time("2026-12-21T00:00:00Z") == "2026-12-21T00:00:00+00:00"

    def test_本地时间格式(self):
        assert normalize_time("2026-12-21 08:30:00").startswith("2026-12-21T08:30:00")

    @pytest.mark.parametrize("value", [None, "", "not-a-date", "2026/13/45"])
    def test_无法识别返回_none(self, value):
        assert normalize_time(value) is None

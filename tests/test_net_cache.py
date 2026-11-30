import gzip
import io
import json
import os
import time
import unittest
import urllib.error
from unittest import mock

from _util import TempHome, fixture

from mcwiki import cache, config, net, pages
from mcwiki.errors import NetworkError, PageNotFound, WikiAPIError


class FakeResp(io.BytesIO):
    def __init__(self, payload, gz=False):
        raw = json.dumps(payload).encode("utf-8")
        super().__init__(gzip.compress(raw) if gz else raw)
        self.headers = {"Content-Encoding": "gzip"} if gz else {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(code, retry_after=None):
    hdrs = {"Retry-After": retry_after} if retry_after else {}
    return urllib.error.HTTPError("https://x/api.php", code, "err", hdrs, None)


class Api(TempHome):
    offline = False

    def setUp(self):
        super().setUp()
        self.sleep = mock.patch("mcwiki.net.time.sleep").start()
        self.addCleanup(mock.patch.stopall)

    def urlopen(self, *results):
        it = iter(results)

        def fake(req, timeout=None):
            self.last_request = req
            r = next(it)
            if isinstance(r, Exception):
                raise r
            return r
        return mock.patch("mcwiki.net.urllib.request.urlopen", side_effect=fake)

    def test_gzip_and_params(self):
        with self.urlopen(FakeResp({"ok": 1}, gz=True)):
            self.assertEqual(net.api("zh", action="query", titles="猪灵"), {"ok": 1})
        url = self.last_request.full_url
        self.assertIn("format=json", url)
        self.assertIn("formatversion=2", url)
        self.assertEqual(self.last_request.get_header("Accept-encoding"), "gzip")
        self.assertTrue(self.last_request.get_header("User-agent").startswith("mcwiki-cli/"))

    def test_retry_after_429(self):
        with self.urlopen(http_error(429, "2"), FakeResp({"ok": 1})):
            self.assertEqual(net.api("en", action="query"), {"ok": 1})
        self.sleep.assert_called_once_with(2)

    def test_gives_up_on_5xx(self):
        with self.urlopen(*[http_error(503)] * 4):
            with self.assertRaises(NetworkError):
                net.api("en", action="query")

    def test_4xx_is_api_error(self):
        with self.urlopen(http_error(403)):
            with self.assertRaises(WikiAPIError):
                net.api("en", action="query")

    def test_connection_errors_retry_then_network_error(self):
        errs = [urllib.error.URLError("dns")] * 4
        with self.urlopen(*errs):
            with self.assertRaises(NetworkError):
                net.api("en", action="query")
        self.assertEqual(self.sleep.call_count, 3)

    def test_missing_title(self):
        with self.urlopen(FakeResp({"error": {"code": "missingtitle", "info": "x"}})):
            with self.assertRaises(PageNotFound) as cm:
                net.api("zh", action="parse", page="不存在")
        self.assertEqual(cm.exception.title, "不存在")

    def test_maxlag_retry(self):
        with self.urlopen(FakeResp({"error": {"code": "maxlag", "lag": 1}}), FakeResp({"ok": 2})):
            self.assertEqual(net.api("en", action="query"), {"ok": 2})

    def test_post(self):
        with self.urlopen(FakeResp({"ok": 1})):
            net.api("zh", _post=True, action="parse", text="x")
        self.assertEqual(self.last_request.full_url, net.SITES["zh"])
        self.assertIn(b"action=parse", self.last_request.data)

    def test_user_agent_override(self):
        os.environ["MCWIKI_USER_AGENT"] = "my-bot/1.0"
        self.assertEqual(net.user_agent(), "my-bot/1.0")

    def test_no_network_env(self):
        os.environ["MCWIKI_NO_NETWORK"] = "1"
        with self.assertRaises(NetworkError):
            net.api("zh", action="query")


class PageUrl(unittest.TestCase):
    def test_page_url(self):
        self.assertEqual(net.page_url("zh", "猪灵"), "https://zh.minecraft.wiki/w/猪灵")
        self.assertEqual(net.page_url("en", "Golden Helmet"), "https://minecraft.wiki/w/Golden_Helmet")
        self.assertEqual(net.page_url("en", "A?B"), "https://minecraft.wiki/w/A%3FB")


class Cache(TempHome):
    def test_roundtrip_and_ttl(self):
        p = cache.path("pages", "zh", "k")
        cache.write(p, {"a": "中文"})
        self.assertEqual(cache.read(p, 100), ({"a": "中文"}, False))
        old = time.time() - 200
        os.utime(p, (old, old))
        self.assertEqual(cache.read(p, 100), ({"a": "中文"}, True))

    def test_corrupt_is_miss(self):
        p = cache.path("pages", "zh", "bad")
        os.makedirs(os.path.dirname(p))
        with open(p, "wb") as f:
            f.write(b"\x1f\x8b broken")
        self.assertEqual(cache.read(p), (None, False))

    def test_cache_dir_env(self):
        os.environ["MCWIKI_CACHE_DIR"] = os.path.join(self.home, "elsewhere")
        self.assertTrue(cache.path("pages", "en", "x").startswith(os.path.join(self.home, "elsewhere")))


class FetchPage(TempHome):
    def seed(self, title="测试生物", age=0):
        p = pages._page_path("zh", title)
        cache.write(p, {"title": title, "revid": 1, "html": fixture("page_zh.html"), "langlinks": {},
                        "redirected_from": None, "fragment": None, "fetched": "2026-01-01 00:00"})
        if age:
            t = time.time() - age
            os.utime(p, (t, t))

    def test_fresh_cache_used_offline(self):
        self.seed()
        self.assertEqual(pages.fetch_page("zh", "测试生物")["source"], "cache")

    def test_stale_cache_when_network_down(self):
        self.seed(age=config.PAGE_TTL + 86400)
        page = pages.fetch_page("zh", "测试生物")
        self.assertEqual(page["source"], "stale")
        self.assertGreater(page["stale_days"], 7)

    def test_no_cache_no_network(self):
        with self.assertRaises(NetworkError):
            pages.fetch_page("zh", "测试生物")

    def test_online_writes_both_titles(self):
        os.environ.pop("MCWIKI_NO_NETWORK")
        resp = {"parse": {"title": "盔甲", "revid": 9, "text": "<p>x</p>", "langlinks": [{"lang": "en", "title": "Armor"}],
                          "redirects": [{"from": "金头盔", "to": "盔甲", "tofragment": "头盔"}]}}
        with mock.patch("mcwiki.net.api", return_value=resp) as api:
            page = pages.fetch_page("zh", "金头盔")
            self.assertEqual(api.call_args.kwargs["variant"], "zh-cn")
        self.assertEqual((page["title"], page["fragment"], page["redirected_from"]), ("盔甲", "头盔", "金头盔"))
        self.assertEqual(page["langlinks"], {"en": "Armor"})
        os.environ["MCWIKI_NO_NETWORK"] = "1"
        self.assertEqual(pages.fetch_page("zh", "盔甲")["redirected_from"], None)
        self.assertEqual(pages.fetch_page("zh", "金头盔")["fragment"], "头盔")

    def test_load_page_no_offline_pack(self):
        with self.assertRaises(NetworkError) as cm:
            pages.load_page("zh", "测试生物")
        self.assertIn("离线包也用不上", str(cm.exception))

    def test_resolve_title_via_langlinks(self):
        os.environ.pop("MCWIKI_NO_NETWORK")
        resp = {"query": {"pages": [{"title": "猪灵", "langlinks": [{"lang": "en", "title": "Piglin"}]}]}}
        with mock.patch("mcwiki.net.api", return_value=resp):
            self.assertEqual(pages.resolve_title("en", "猪灵"), "Piglin")
        self.assertEqual(pages.resolve_title("en", "Piglin"), "Piglin")   # 已经是英文就不查
        os.environ["MCWIKI_NO_NETWORK"] = "1"
        self.assertEqual(pages.resolve_title("en", "猪灵"), "Piglin")      # 断网时用缓存的语言链接


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Offline tests: scrape Nitter fallback leg, host bench demotion,
opt-in proxy-first http_get. Network mocked; no live calls."""
from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "xkit.py")


def load_xkit():
    spec = importlib.util.spec_from_file_location("xkit_fb_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


x = load_xkit()

PAGE = """
<div class="timeline-item " data-username="jack">
<a class="tweet-link" href="/jack/status/111#m"></a>
<span class="tweet-date"><a title="Dec 30, 2026">x</a></span>
<div class="tweet-content media-body">hello world</div>
</div>
<div class="timeline-item " data-username="other">
<a class="tweet-link" href="/other/status/222#m"></a>
<div class="tweet-content media-body">not jack</div>
</div>
"""


class ScrapeNitterTest(unittest.TestCase):
    def setUp(self):
        x._NITTER_BENCH.clear()
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        os.environ.pop("XKIT_SCRAPE_NITTER", None)
        os.environ.pop("XKIT_NITTER_BENCH_S", None)

    def tearDown(self):
        self.env.stop()
        x._NITTER_BENCH.clear()

    def test_fallback_skips_dead_host_and_filters_own_handle(self):
        calls = []

        def fake_curl(url, timeout=25, tor_timeout=None):
            calls.append(url)
            if "dead.example" in url:
                return 403, "bot wall"
            return 200, PAGE

        with mock.patch.object(x, "_nitter_pool_ordered",
                               return_value=["dead.example", "live.example"]), \
             mock.patch.object(x, "_valid_nitter_host", return_value=True), \
             mock.patch.object(x, "_host_is_public", return_value=True), \
             mock.patch.object(x, "_curl_get", side_effect=fake_curl):
            posts, host = x.scrape_nitter("jack", 5)
        self.assertEqual(host, "live.example")
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["id"], "111")
        self.assertEqual(posts[0]["author"]["screen_name"], "jack")
        self.assertEqual(len(calls), 2)

    def test_bench_demotes_host_failed_but_never_drops(self):
        x._nitter_bench_note("dead.example", 403)
        order = x._nitter_bench_order(["dead.example", "live.example"])
        self.assertEqual(order, ["live.example", "dead.example"])
        # account-level answers do not demote
        x._NITTER_BENCH.clear()
        x._nitter_bench_note("gone.example", 404)
        self.assertEqual(
            x._nitter_bench_order(["gone.example", "live.example"]),
            ["gone.example", "live.example"])
        # 200 clears a demotion
        x._nitter_bench_note("dead.example", 0)
        x._nitter_bench_note("dead.example", 200)
        self.assertEqual(
            x._nitter_bench_order(["dead.example", "live.example"]),
            ["dead.example", "live.example"])

    def test_bench_disabled_by_env(self):
        with mock.patch.dict(os.environ, {"XKIT_NITTER_BENCH_S": "0"}):
            x._nitter_bench_note("dead.example", 500)
            self.assertEqual(
                x._nitter_bench_order(["dead.example", "live.example"]),
                ["dead.example", "live.example"])

    def test_scrape_nitter_kill_switch(self):
        with mock.patch.dict(os.environ, {"XKIT_SCRAPE_NITTER": "0"}), \
             mock.patch.object(x, "_curl_get") as curl:
            posts, host = x.scrape_nitter("jack", 5)
        self.assertEqual((posts, host), ([], None))
        curl.assert_not_called()


class ProxyFirstTest(unittest.TestCase):
    def test_proxy_first_skips_direct_and_falls_back(self):
        with mock.patch.dict(os.environ, {"XKIT_PROXY_FIRST": "1"}), \
             mock.patch.object(x, "TOR_PROXY", "127.0.0.1:9050"), \
             mock.patch.object(x, "_fetch_via_proxy",
                               return_value=(200, b"ok")) as via_proxy, \
             mock.patch.object(x, "_fetch_via_child") as direct:
            code, body = x.http_get("https://example.com/x", timeout=5)
        self.assertEqual((code, body), (200, b"ok"))
        via_proxy.assert_called_once()
        direct.assert_not_called()

        with mock.patch.dict(os.environ, {"XKIT_PROXY_FIRST": "1"}), \
             mock.patch.object(x, "TOR_PROXY", "127.0.0.1:9050"), \
             mock.patch.object(x, "_fetch_via_proxy",
                               side_effect=OSError("down")), \
             mock.patch.object(x, "_fetch_via_child",
                               return_value=(200, b"direct")) as direct:
            code, body = x.http_get("https://example.com/x", timeout=5)
        self.assertEqual((code, body), (200, b"direct"))
        direct.assert_called_once()

    def test_default_stays_direct_first(self):
        with mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch.object(x, "TOR_PROXY", "127.0.0.1:9050"), \
             mock.patch.object(x, "_fetch_via_child",
                               return_value=(200, b"direct")) as direct, \
             mock.patch.object(x, "_fetch_via_proxy") as via_proxy:
            os.environ.pop("XKIT_PROXY_FIRST", None)
            code, body = x.http_get("https://example.com/x", timeout=5)
        self.assertEqual((code, body), (200, b"direct"))
        direct.assert_called_once()
        via_proxy.assert_not_called()


if __name__ == "__main__":
    unittest.main()

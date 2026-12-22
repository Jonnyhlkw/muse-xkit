#!/usr/bin/env python3
"""Offline tests: the optional TinySearch (TinyFish) search leg.

The leg is opt-in: it never runs (and never touches the network) unless
XKIT_TINYFISH_API_KEY is set, or XKIT_TINYFISH=1 with a key in
TINYFISH_API_KEY. These tests pin the off-by-default behaviour, the
request shape, that the key only goes to the exact host
api.search.tinyfish.ai (never in argv, never via a proxy, redirects not
followed) and the x.com post parsing.
Run:  python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import os
import subprocess
import sys
import unittest
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "xkit.py")


def load_xkit():
    spec = importlib.util.spec_from_file_location("xkit_tinyfish_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


x = load_xkit()
FAKE_KEY = "test-tinyfish-key-0000"
CLEAN_ENV = {"XKIT_TINYFISH_API_KEY": "", "XKIT_TINYFISH": "", "TINYFISH_API_KEY": ""}

PAGE = {"query": "claude code", "page": 0, "results": [
    {"position": 1, "site_name": "x.com", "url": "https://x.com/alice/status/111",
     "title": "alice on X: \"hi\"", "snippet": "hello\nworld", "date": "2026-12-20"},
    {"position": 2, "site_name": "x.com", "url": "https://x.com/bob/article/222",
     "title": "an article", "snippet": "long read", "date": "Dec 19, 2026"},
    {"position": 3, "site_name": "x.com", "url": "https://x.com/carol", "title": "a profile"},
    {"position": 4, "site_name": "example.com", "url": "https://example.com/x.com/status/1",
     "title": "elsewhere"},
]}


class TinyfishLegTest(unittest.TestCase):
    def setUp(self):
        self.calls = []

    def fake_run(self, code=200, body=PAGE):
        def run(cmd, **kwargs):
            self.calls.append((cmd, kwargs.get("input", b"")))
            raw = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
            return SimpleNamespace(returncode=0, stdout=raw + f"\n{code}".encode(), stderr=b"")
        return run

    def test_off_by_default_makes_no_request(self):
        with mock.patch.dict(os.environ, CLEAN_ENV), \
                mock.patch.object(subprocess, "run", self.fake_run()):
            self.assertEqual(x.search_tinyfish("bitcoin", 5), ([], "off"))
            self.assertFalse(x._tinyfish_enabled())
        # A key set for other tools does not switch the leg on.
        with mock.patch.dict(os.environ, {**CLEAN_ENV, "TINYFISH_API_KEY": FAKE_KEY}), \
                mock.patch.object(subprocess, "run", self.fake_run()):
            self.assertEqual(x.search_tinyfish("bitcoin", 5), ([], "off"))
        self.assertEqual(self.calls, [])

    def test_request_shape_and_parsing(self):
        env = {**CLEAN_ENV, "XKIT_TINYFISH_API_KEY": FAKE_KEY}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run()), \
                redirect_stderr(io.StringIO()):
            posts, status = x.search_tinyfish("claude code", 5)
        self.assertEqual(status, "ok")
        self.assertEqual([p["url"] for p in posts],
                         ["https://x.com/alice/status/111", "https://x.com/bob/article/222"])
        self.assertEqual(posts[0]["engine"], "tinyfish")
        self.assertEqual(posts[0]["date"], "2026-12-20")
        self.assertEqual(posts[1]["date"], "")  # non-ISO date dropped, not cut
        self.assertNotIn("\n", posts[0]["text"])
        self.assertEqual(len(self.calls), 1)
        cmd, stdin = self.calls[0]
        url = urllib.parse.urlparse(cmd[-1])
        self.assertEqual((url.scheme, url.hostname, url.path), ("https", "api.search.tinyfish.ai", "/"))
        self.assertEqual(urllib.parse.parse_qs(url.query),
                         {"query": ["claude code"], "include_domains": ["x.com"]})
        self.assertNotIn("-d", cmd)
        # Key over stdin only, direct connection, redirects not followed.
        self.assertIn(f"X-API-Key: {FAKE_KEY}".encode(), stdin)
        self.assertIn(b"X-TF-Client-Name: muse-xkit", stdin)
        self.assertNotIn(FAKE_KEY, " ".join(cmd))
        self.assertNotIn("--proxy", cmd)
        self.assertIn("--noproxy", cmd)
        self.assertNotIn("-L", cmd)
        self.assertNotIn("--location", cmd)

    def test_non_english_query_sends_language(self):
        env = {**CLEAN_ENV, "XKIT_TINYFISH_API_KEY": FAKE_KEY}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run()):
            x.search_tinyfish("人工智能", 5)
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.calls[0][0][-1]).query)
        self.assertEqual(query["language"], ["zh"])

    def test_blank_dedicated_key_falls_back(self):
        env = {**CLEAN_ENV, "XKIT_TINYFISH_API_KEY": "  ", "XKIT_TINYFISH": "1",
               "TINYFISH_API_KEY": FAKE_KEY}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(x._tinyfish_key(), FAKE_KEY)

    def test_unexpected_subprocess_output_never_raises(self):
        env = {**CLEAN_ENV, "XKIT_TINYFISH_API_KEY": FAKE_KEY}
        odd = SimpleNamespace(returncode=0, stdout="not bytes", stderr="")
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", return_value=odd), \
                redirect_stderr(io.StringIO()):
            self.assertEqual(x.search_tinyfish("bitcoin", 5), ([], "fail"))

    def test_count_caps_posts(self):
        env = {**CLEAN_ENV, "XKIT_TINYFISH_API_KEY": FAKE_KEY}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run()):
            posts, status = x.search_tinyfish("claude code", 1)
        self.assertEqual((len(posts), status), (1, "ok"))

    def test_opt_in_reuses_existing_tinyfish_key(self):
        env = {**CLEAN_ENV, "XKIT_TINYFISH": "1", "TINYFISH_API_KEY": f" {FAKE_KEY}\n"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run()):
            posts, status = x.search_tinyfish("bitcoin", 1)
        self.assertEqual((len(posts), status), (1, "ok"))
        self.assertIn(f"X-API-Key: {FAKE_KEY}\"".encode(), self.calls[0][1])

    def test_key_never_leaves_for_another_host(self):
        bad = ["https://api.search.tinyfish.ai.evil.example/?query=q",
               "https://evil.example/?u=https://api.search.tinyfish.ai/",
               "https://api.tinyfish.ai/?query=q",
               "http://api.search.tinyfish.ai/?query=q",
               "https://api.search.tinyfish.ai:8443/?query=q",
               "https://user:pw@api.search.tinyfish.ai/?query=q"]
        with mock.patch.object(subprocess, "run", self.fake_run()):
            for url in bad:
                self.assertEqual(x._tinyfish_get(url, FAKE_KEY), (0, ""), url)
            # A key with a line break would inject a header: refused.
            self.assertEqual(x._tinyfish_get(x._TINYFISH_SEARCH_URL, "a\nX-Evil: 1"), (0, ""))
        self.assertEqual(self.calls, [])

    def test_long_query_is_not_sent(self):
        env = {**CLEAN_ENV, "XKIT_TINYFISH_API_KEY": FAKE_KEY}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run()), \
                redirect_stderr(io.StringIO()):
            self.assertEqual(x.search_tinyfish("q" * 2001, 5), ([], "skipped"))
        self.assertEqual(self.calls, [])

    def test_error_statuses(self):
        env = {**CLEAN_ENV, "XKIT_TINYFISH_API_KEY": FAKE_KEY}
        with mock.patch.dict(os.environ, env), redirect_stderr(io.StringIO()) as err:
            for code in (401, 402, 403, 429):
                with mock.patch.object(subprocess, "run", self.fake_run(code=code, body={})):
                    self.assertEqual(x.search_tinyfish("bitcoin", 5), ([], str(code)))
            with mock.patch.object(subprocess, "run", self.fake_run(code=302, body=b"")):
                self.assertEqual(x.search_tinyfish("bitcoin", 5), ([], "fail"))
            with mock.patch.object(subprocess, "run", self.fake_run(body=b"<html>")):
                self.assertEqual(x.search_tinyfish("bitcoin", 5), ([], "fail"))
            with mock.patch.object(subprocess, "run",
                                   self.fake_run(body={"results": {"url": "https://x.com/a/status/1"}})):
                self.assertEqual(x.search_tinyfish("bitcoin", 5), ([], "fail"))
            only_profiles = {"results": [{"url": "https://x.com/carol"}]}
            with mock.patch.object(subprocess, "run", self.fake_run(body=only_profiles)):
                self.assertEqual(x.search_tinyfish("bitcoin", 5), ([], "nostatus"))
            with mock.patch.object(subprocess, "run", self.fake_run(body={"results": None})):
                self.assertEqual(x.search_tinyfish("bitcoin", 5), ([], "empty"))
        self.assertNotIn(FAKE_KEY, err.getvalue())

    def _run_search(self, env):
        legs = dict(
            search_nitter=([], None), _searxng_base="", search_searxng=[],
            search_exa=([], "off"), search_ddg=([], "off"),
            search_startpage=([], "off"), search_tavily=([], "off"),
            search_you=([], "off"), search_keenable=([], "off"),
            search_aimlapi=([], "off"))
        patches = [mock.patch.object(x, k, return_value=v) for k, v in legs.items()]
        tf_post = {"handle": "alice", "id": "111", "date": "", "text": "t",
                   "stats": {}, "url": "https://x.com/alice/status/111", "engine": "tinyfish"}
        tf = mock.patch.object(x, "search_tinyfish", return_value=([tf_post], "ok"))
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), tf as tf_mock, \
                mock.patch.object(x, "_enrich_stats", return_value=0), \
                mock.patch.object(x, "http_json", side_effect=OSError("down")), \
                mock.patch.object(x, "grok_authed", return_value=False):
            for p in patches:
                p.start()
            try:
                with redirect_stdout(out), redirect_stderr(io.StringIO()):
                    try:
                        x.cmd_search(argparse.Namespace(query="bitcoin", count=5, json=False))
                    except SystemExit:
                        pass
            finally:
                for p in patches:
                    p.stop()
        return tf_mock, out.getvalue()

    def test_cmd_search_skips_leg_when_off(self):
        tf_mock, out = self._run_search(CLEAN_ENV)
        tf_mock.assert_not_called()
        self.assertNotIn("https://x.com/alice/status/111", out)

    def test_cmd_search_merges_leg_when_on(self):
        tf_mock, out = self._run_search({**CLEAN_ENV, "XKIT_TINYFISH_API_KEY": FAKE_KEY})
        tf_mock.assert_called_once()
        self.assertIn("tinyfish", out)
        self.assertIn("https://x.com/alice/status/111", out)
        self.assertNotIn(FAKE_KEY, out)


if __name__ == "__main__":
    unittest.main()

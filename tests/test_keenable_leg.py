#!/usr/bin/env python3
"""Offline tests: the optional Keenable search leg.

The leg is opt-in: it never runs (and never touches the network) unless
XKIT_KEENABLE=1 or XKIT_KEENABLE_API_KEY is set. These tests pin the
off-by-default behaviour, the keyless/keyed request shape, the x.com
post parsing and the 429 path.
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
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "xkit.py")


def load_xkit():
    spec = importlib.util.spec_from_file_location("xkit_keenable_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


x = load_xkit()
DEAD = "127.0.0.1:9"  # discard port: nothing answers, so legs go direct
CLEAN_ENV = {"XKIT_DDG_TOR": DEAD, "XKIT_KEENABLE": "", "XKIT_KEENABLE_API_KEY": ""}

RESULTS = {"results": [
    {"title": "a post", "url": "https://x.com/alice/status/111",
     "description": "", "snippet": "hello\nworld", "published_at": "2026-12-13T10:00:00Z"},
    {"title": "an article", "url": "https://x.com/bob/article/222", "snippet": "long read"},
    {"title": "a profile", "url": "https://x.com/carol"},
    {"title": "elsewhere", "url": "https://example.com/x.com/status/1"},
]}


def reset_route_cache():
    x._TOR_ROUTE_CACHE.clear()
    x._TOR_ROUTE_NOTED.clear()


class KeenableLegTest(unittest.TestCase):
    def setUp(self):
        reset_route_cache()
        self.calls = []

    def fake_run(self, code=200, body=RESULTS):
        def run(cmd, **kwargs):
            self.calls.append((cmd, kwargs.get("input", b"")))
            raw = json.dumps(body).encode() if isinstance(body, dict) else body
            return SimpleNamespace(returncode=0, stdout=raw + f"\n{code}".encode(), stderr=b"")
        return run

    def test_off_by_default_makes_no_request(self):
        with mock.patch.dict(os.environ, CLEAN_ENV), \
                mock.patch.object(subprocess, "run", self.fake_run()):
            self.assertEqual(x.search_keenable("bitcoin", 5), ([], "off"))
        self.assertEqual(self.calls, [])
        with mock.patch.dict(os.environ, {**CLEAN_ENV, "XKIT_KEENABLE": "0"}):
            self.assertFalse(x._keenable_enabled())

    def test_keyless_request_and_parsing(self):
        env = {**CLEAN_ENV, "XKIT_KEENABLE": "1"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run()), \
                redirect_stderr(io.StringIO()):
            posts, status = x.search_keenable("claude code", 5)
        self.assertEqual(status, "ok")
        self.assertEqual([p["url"] for p in posts],
                         ["https://x.com/alice/status/111", "https://x.com/bob/article/222"])
        self.assertEqual(posts[0]["engine"], "keenable")
        self.assertEqual(posts[0]["date"], "2026-12-13")
        self.assertNotIn("\n", posts[0]["text"])
        cmd, stdin = [c for c in self.calls if "keenable" in c[0][-1]][0]
        self.assertEqual(cmd[-1], "https://api.keenable.ai/v1/search/public")
        self.assertNotIn("--proxy", cmd)  # no Tor here: direct fallback
        payload = json.loads(cmd[cmd.index("-d") + 1])
        self.assertEqual(payload, {"query": "site:x.com claude code", "max_results": 10})
        self.assertIn(b"X-Keenable-Title: muse-xkit", stdin)
        self.assertNotIn(b"X-API-Key", stdin)

    def test_keyed_request_keeps_key_out_of_argv(self):
        env = {**CLEAN_ENV, "XKIT_KEENABLE_API_KEY": "kn-secret-777"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run()), \
                redirect_stderr(io.StringIO()):
            posts, status = x.search_keenable("bitcoin", 1)
        self.assertEqual((len(posts), status), (1, "ok"))
        cmd, stdin = [c for c in self.calls if "keenable" in c[0][-1]][0]
        self.assertEqual(cmd[-1], "https://api.keenable.ai/v1/search")
        self.assertNotIn("kn-secret-777", " ".join(cmd))
        self.assertIn(b"X-API-Key: kn-secret-777", stdin)

    def test_429_and_nostatus(self):
        env = {**CLEAN_ENV, "XKIT_KEENABLE": "1"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run(code=429, body={})), \
                redirect_stderr(io.StringIO()):
            self.assertEqual(x.search_keenable("bitcoin", 5), ([], "429"))
        self.assertEqual(len(self.calls), 1)  # direct: single attempt
        only_profiles = {"results": [{"title": "p", "url": "https://x.com/carol"}]}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run(body=only_profiles)), \
                redirect_stderr(io.StringIO()):
            self.assertEqual(x.search_keenable("bitcoin", 5), ([], "nostatus"))

    def _run_search(self, env):
        legs = dict(
            search_nitter=([], None), _searxng_base="", search_searxng=[],
            search_exa=([], "off"), search_ddg=([], "off"),
            search_startpage=([], "off"), search_tavily=([], "off"),
            search_you=([], "off"))
        patches = [mock.patch.object(x, k, return_value=v) for k, v in legs.items()]
        kn_post = {"handle": "alice", "id": "111", "date": "", "text": "t",
                   "stats": {}, "url": "https://x.com/alice/status/111", "engine": "keenable"}
        kn = mock.patch.object(x, "search_keenable", return_value=([kn_post], "ok"))
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), kn as kn_mock, \
                mock.patch.object(x, "_enrich_stats", return_value=0):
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
        return kn_mock, out.getvalue()

    def test_cmd_search_skips_leg_when_off(self):
        with mock.patch.object(x, "http_json", side_effect=OSError("down")), \
                mock.patch.object(x, "grok_authed", return_value=False):
            kn_mock, _ = self._run_search(CLEAN_ENV)
        kn_mock.assert_not_called()

    def test_cmd_search_merges_leg_when_on(self):
        kn_mock, out = self._run_search({**CLEAN_ENV, "XKIT_KEENABLE": "1"})
        kn_mock.assert_called_once()
        self.assertIn("keenable", out)
        self.assertIn("https://x.com/alice/status/111", out)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Offline tests: the optional AI/ML API Toolbox search leg.

The leg is opt-in and paid per run: it never runs (and never touches the
network) unless XKIT_AIMLAPI_API_KEY is set, or XKIT_AIMLAPI=1 with a key
in AIMLAPI_API_KEY. These tests pin the off-by-default behaviour, the
request shape, that the key only goes to the exact host tools.aimlapi.com
(never in argv, never via a proxy, redirects not followed) and the x.com
post parsing.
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
    spec = importlib.util.spec_from_file_location("xkit_aimlapi_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


x = load_xkit()
FAKE_KEY = "test-aiml-key-0000"
CLEAN_ENV = {"XKIT_AIMLAPI_API_KEY": "", "XKIT_AIMLAPI": "", "AIMLAPI_API_KEY": ""}

RUN = {"status": "completed", "is_error": False, "untrusted": True,
       "output": {"results": [
           {"url": "https://x.com/alice/status/111", "title": "alice on X: \"hi\"",
            "description": "hello\nworld"},
           {"url": "https://x.com/bob/article/222", "title": "an article",
            "description": "long read"},
           {"url": "https://x.com/carol", "title": "a profile"},
           {"url": "https://example.com/x.com/status/1", "title": "elsewhere"},
       ]}}


class AimlapiLegTest(unittest.TestCase):
    def setUp(self):
        self.calls = []

    def fake_run(self, code=200, body=RUN):
        def run(cmd, **kwargs):
            self.calls.append((cmd, kwargs.get("input", b"")))
            raw = json.dumps(body).encode() if isinstance(body, dict) else body
            return SimpleNamespace(returncode=0, stdout=raw + f"\n{code}".encode(), stderr=b"")
        return run

    def test_off_by_default_makes_no_request(self):
        with mock.patch.dict(os.environ, CLEAN_ENV), \
                mock.patch.object(subprocess, "run", self.fake_run()):
            self.assertEqual(x.search_aimlapi("bitcoin", 5), ([], "off"))
            self.assertFalse(x._aimlapi_enabled())
        # A key configured for other tools does not switch the paid leg on.
        with mock.patch.dict(os.environ, {**CLEAN_ENV, "AIMLAPI_API_KEY": FAKE_KEY}), \
                mock.patch.object(subprocess, "run", self.fake_run()):
            self.assertEqual(x.search_aimlapi("bitcoin", 5), ([], "off"))
        self.assertEqual(self.calls, [])

    def test_request_shape_and_parsing(self):
        env = {**CLEAN_ENV, "XKIT_AIMLAPI_API_KEY": FAKE_KEY}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run()), \
                redirect_stderr(io.StringIO()):
            posts, status = x.search_aimlapi("claude code", 5)
        self.assertEqual(status, "ok")
        self.assertEqual([p["url"] for p in posts],
                         ["https://x.com/alice/status/111", "https://x.com/bob/article/222"])
        self.assertEqual(posts[0]["engine"], "aimlapi")
        self.assertNotIn("\n", posts[0]["text"])
        self.assertEqual(len(self.calls), 1)
        cmd, stdin = self.calls[0]
        self.assertEqual(cmd[-1], "https://tools.aimlapi.com/v1/tools/run")
        payload = json.loads(cmd[cmd.index("-d") + 1])
        self.assertEqual(payload["tool"], "context-dev/web-search")
        self.assertEqual(payload["input"], {"query": "site:x.com claude code",
                                            "numResults": 10,
                                            "includeDomains": ["x.com"]})
        self.assertLessEqual(payload["max_cost_usd"], 0.02)
        # Key over stdin only, direct connection, redirects not followed.
        self.assertIn(f"Authorization: Bearer {FAKE_KEY}".encode(), stdin)
        self.assertNotIn(FAKE_KEY, " ".join(cmd))
        self.assertNotIn("--proxy", cmd)
        self.assertIn("--noproxy", cmd)
        self.assertNotIn("-L", cmd)
        self.assertNotIn("--location", cmd)

    def test_opt_in_reuses_existing_aimlapi_key(self):
        env = {**CLEAN_ENV, "XKIT_AIMLAPI": "1", "AIMLAPI_API_KEY": FAKE_KEY}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run()), \
                redirect_stderr(io.StringIO()):
            posts, status = x.search_aimlapi("bitcoin", 1)
        self.assertEqual((len(posts), status), (1, "ok"))
        self.assertIn(f"Authorization: Bearer {FAKE_KEY}".encode(), self.calls[0][1])

    def test_key_never_sent_to_other_hosts(self):
        bad = ["https://evil.example/v1/tools/run",
               "https://tools.aimlapi.com.evil.example/v1/tools/run",
               "https://evil.example/?u=https://tools.aimlapi.com/",
               "https://api.aimlapi.com/v1/tools/run",
               "http://tools.aimlapi.com/v1/tools/run",
               "https://tools.aimlapi.com:8443/v1/tools/run",
               "https://user:pw@tools.aimlapi.com/v1/tools/run"]
        with mock.patch.object(subprocess, "run", self.fake_run()):
            for url in bad:
                self.assertEqual(x._aimlapi_post(url, {}, FAKE_KEY), (0, ""), url)
        self.assertEqual(self.calls, [])

    def test_redirect_is_not_followed(self):
        env = {**CLEAN_ENV, "XKIT_AIMLAPI_API_KEY": FAKE_KEY}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(subprocess, "run", self.fake_run(code=302, body=b"")), \
                redirect_stderr(io.StringIO()):
            self.assertEqual(x.search_aimlapi("bitcoin", 5), ([], "fail"))
        self.assertEqual(len(self.calls), 1)
        cmd, _ = self.calls[0]
        self.assertNotIn("-L", cmd)
        self.assertIn("=https", cmd)

    def test_error_statuses(self):
        env = {**CLEAN_ENV, "XKIT_AIMLAPI_API_KEY": FAKE_KEY}
        with mock.patch.dict(os.environ, env), redirect_stderr(io.StringIO()):
            with mock.patch.object(subprocess, "run", self.fake_run(code=401, body={})):
                self.assertEqual(x.search_aimlapi("bitcoin", 5), ([], "401"))
            with mock.patch.object(subprocess, "run",
                                   self.fake_run(body={"is_error": True, "output": {}})):
                self.assertEqual(x.search_aimlapi("bitcoin", 5), ([], "fail"))
            only_profiles = {"output": {"results": [{"url": "https://x.com/carol"}]}}
            with mock.patch.object(subprocess, "run", self.fake_run(body=only_profiles)):
                self.assertEqual(x.search_aimlapi("bitcoin", 5), ([], "nostatus"))

    def _run_search(self, env):
        legs = dict(
            search_nitter=([], None), _searxng_base="", search_searxng=[],
            search_exa=([], "off"), search_ddg=([], "off"),
            search_startpage=([], "off"), search_tavily=([], "off"),
            search_you=([], "off"), search_keenable=([], "off"),
            search_tinyfish=([], "off"))
        patches = [mock.patch.object(x, k, return_value=v) for k, v in legs.items()]
        am_post = {"handle": "alice", "id": "111", "date": "", "text": "t",
                   "stats": {}, "url": "https://x.com/alice/status/111", "engine": "aimlapi"}
        am = mock.patch.object(x, "search_aimlapi", return_value=([am_post], "ok"))
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), am as am_mock, \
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
        return am_mock, out.getvalue()

    def test_cmd_search_skips_leg_when_off(self):
        am_mock, out = self._run_search(CLEAN_ENV)
        am_mock.assert_not_called()
        self.assertNotIn("https://x.com/alice/status/111", out)

    def test_cmd_search_merges_leg_when_on(self):
        am_mock, out = self._run_search({**CLEAN_ENV, "XKIT_AIMLAPI_API_KEY": FAKE_KEY})
        am_mock.assert_called_once()
        self.assertIn("aimlapi", out)
        self.assertIn("https://x.com/alice/status/111", out)
        self.assertNotIn(FAKE_KEY, out)


if __name__ == "__main__":
    unittest.main()

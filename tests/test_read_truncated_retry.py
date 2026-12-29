#!/usr/bin/env python3
"""Offline tests for issue #15: retry _TruncatedBody on the same leg
inside _read_one before falling through to the next channel.

Run: python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import os
import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "xkit.py")

spec = importlib.util.spec_from_file_location("xkit_read_truncated_retry", SCRIPT)
x = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = x
spec.loader.exec_module(x)


def status(sid, text="long post body"):
    return {"id": sid, "text": text, "author": {"screen_name": "alice"},
            "likes": 1, "reposts": 0, "replies": 0, "bookmarks": 0,
            "created_at": "2026-12-29", "media": {"photos": [], "videos": []}}


def run_cmd(fn, **kw):
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with redirect_stdout(out), redirect_stderr(err):
        try:
            fn(argparse.Namespace(**kw))
        except SystemExit as e:
            code = e.code or 0
    return code, out.getvalue(), err.getvalue()


class ReadTruncatedRetryTest(unittest.TestCase):
    def setUp(self):
        self.sleep = mock.patch.object(x.time, "sleep").start()
        self.addCleanup(mock.patch.stopall)

    def test_v2_truncated_once_retries_same_channel(self):
        calls = []
        truncated = x._TruncatedBody("truncated body: 39279/42550 bytes", b"{")

        def fake_json(url, timeout=30):
            calls.append(url)
            if len(calls) == 1:
                raise truncated
            return {"status": status("100")}

        with mock.patch.object(x, "http_json", side_effect=fake_json):
            s, channel, errs = x._read_one("100")
        self.assertEqual(calls, [x.FX2 + "/status/100", x.FX2 + "/status/100"])
        self.assertIsNotNone(s)
        self.assertEqual(channel, "fxembed-v2-status")
        self.assertEqual(errs, [])
        self.sleep.assert_called()

    def test_v1_truncated_once_retries_same_channel(self):
        calls = []
        truncated = x._TruncatedBody("truncated body: 35528/41251 bytes", b"{")

        def fake_json(url, timeout=30):
            calls.append(url)
            if url == x.FX1 + "/status/100":
                if calls.count(url) == 1:
                    raise truncated
                return {"tweet": status("100")}
            return {"status": {}}

        with mock.patch.object(x, "http_json", side_effect=fake_json):
            s, channel, errs = x._read_one("100")
        self.assertEqual(calls.count(x.FX1 + "/status/100"), 2)
        self.assertEqual(calls.count(x.FX2 + "/status/100"), 1)
        self.assertIsNotNone(s)
        self.assertEqual(channel, "fxembed-v1")

    def test_persistent_truncation_exhausts_retries_then_falls_back(self):
        calls = []

        def fake_json(url, timeout=30):
            calls.append(url)
            raise x._TruncatedBody("truncated body: 17775/42551 bytes", b"{")

        with mock.patch.object(x, "http_json", side_effect=fake_json):
            code, out, err = run_cmd(x.cmd_read, url="https://x.com/alice/status/100")
        self.assertEqual(code, 3)
        self.assertIn("channel=none", out)
        self.assertIn("all public channels failed", out)
        self.assertEqual(calls.count(x.FX2 + "/status/100"), 2)
        self.assertEqual(calls.count(x.FX1 + "/status/100"), 2)

    def test_non_truncation_error_does_not_retry_same_channel(self):
        calls = []

        def fake_json(url, timeout=30):
            calls.append(url)
            if url == x.FX2 + "/status/100":
                raise OSError("connection reset")
            return {"tweet": status("100")}

        with mock.patch.object(x, "http_json", side_effect=fake_json):
            s, channel, errs = x._read_one("100")
        self.assertEqual(calls.count(x.FX2 + "/status/100"), 1)
        self.assertEqual(channel, "fxembed-v1")
        self.assertIsNotNone(s)


if __name__ == "__main__":
    unittest.main()

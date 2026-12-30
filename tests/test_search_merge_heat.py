#!/usr/bin/env python3
"""Offline tests: merge dedupe key normalization, heat timestamp
fallback (snowflake/loose dates), leg error labels. No live calls."""
from __future__ import annotations

import importlib.util
import os
import sys
import time
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "xkit.py")


def load_xkit():
    spec = importlib.util.spec_from_file_location("xkit_mh_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


x = load_xkit()


def snowflake(ts):
    return str((int(ts * 1000) - x._SNOWFLAKE_EPOCH_MS) << 22)


class MergeKeyTest(unittest.TestCase):
    def test_int_and_str_id_match(self):
        self.assertEqual(x._merge_key({"id": 123}), x._merge_key({"id": "123"}))

    def test_url_only_matches_id_twin(self):
        self.assertEqual(
            x._merge_key({"url": "https://twitter.com/a/status/456?s=20"}),
            x._merge_key({"id": "456"}))

    def test_keyless_is_empty(self):
        self.assertEqual(x._merge_key({"text": "hi"}), "")

    def test_env_rollback_raw_id(self):
        with mock.patch.dict(os.environ, {"XKIT_MERGE_DEDUP_NORM": "0"}):
            self.assertEqual(x._merge_key({"id": 123}), 123)
            self.assertIsNone(x._merge_key({"url": "https://x.com/a/status/1"}))


class HeatTsTest(unittest.TestCase):
    def test_snowflake_fallback(self):
        now = time.time()
        ts = x._heat_ts({"id": snowflake(now - 3600)}, now)
        self.assertAlmostEqual(ts, now - 3600, delta=2)

    def test_url_snowflake_and_future_rejected(self):
        now = time.time()
        sid = snowflake(now - 60)
        self.assertIsNotNone(
            x._heat_ts({"url": f"https://x.com/a/status/{sid}"}, now))
        self.assertIsNone(x._heat_ts({"id": snowflake(now + 7 * 86400)}, now))

    def test_loose_dates(self):
        now = time.time()
        self.assertIsNotNone(x._heat_ts({"date": "2026-12-30"}, now))
        self.assertIsNotNone(
            x._heat_ts({"date": "2026-12-30T10:00:00+08:00"}, now))
        self.assertIsNotNone(x._heat_ts(
            {"date": "Wed, 30 Dec 2026 10:00:00 GMT"}, now))

    def test_env_rollback(self):
        now = time.time()
        with mock.patch.dict(os.environ, {"XKIT_HEAT_TS_FALLBACK": "0"}):
            self.assertIsNone(x._heat_ts({"id": snowflake(now)}, now))

    def test_fresh_snowflake_beats_old_high_heat(self):
        now = time.time()
        fresh = {"id": snowflake(now - 3600), "stats": {"likes": "1"}}
        old = {"id": snowflake(now - 30 * 86400),
               "date": "2026-11-30", "stats": {"likes": "999K"}}
        self.assertEqual(x._zh_heat_order([old, fresh])[0], fresh)


class LegErrorLabelTest(unittest.TestCase):
    def _run_search(self, env=None):
        captured = {}

        def fake_print(query, posts, via, as_json=False):
            captured["posts"] = posts
            captured["via"] = via

        def boom(q, c):
            raise ValueError("bad leg")

        patches = {
            "search_searxng": lambda q, c: [],
            "search_nitter": lambda q, c, budget=0: ([], "h"),
            "search_exa": lambda q, c: ([], "empty"),
            "search_ddg": boom,
            "search_startpage": lambda q, c: ([], "empty"),
            "search_tavily": lambda q, c: (
                [{"id": 777, "text": "t", "handle": "a",
                  "url": "https://x.com/a/status/777"}], "ok"),
            "search_you": lambda q, c: (
                [{"url": "https://twitter.com/a/status/777?s=20",
                  "stats": {"likes": "5"}},
                 {"text": "keyless1"}, {"text": "keyless2"}], "ok"),
            "search_parallel": lambda q, c: ([], "empty"),
            "_searxng_base": lambda: "",
            "_ddg_tor_addr": lambda: None,
            "_sp_tor_addr": lambda: None,
            "_enrich_stats": lambda posts, budget=0: 0,
            "_print_search_posts": fake_print,
            "http_json": lambda url, timeout=0: {"results": []},
        }
        args = types.SimpleNamespace(query="claude code", count=5, json=False)
        with mock.patch.dict(os.environ, env or {}):
            with mock.patch.multiple(x, **patches):
                x.cmd_search(args)
        return captured

    def test_error_label_and_dedupe(self):
        cap = self._run_search()
        self.assertIn("(error:ValueError)", cap["via"])
        self.assertNotIn("(timeout)", cap["via"])
        # int-id and url-only copies merged; keyless posts both kept
        self.assertEqual(len(cap["posts"]), 3)
        self.assertEqual(cap["posts"][0]["stats"], {"likes": "5"})

    def test_error_label_env_off(self):
        cap = self._run_search({"XKIT_LEG_ERROR_LABELS": "0"})
        self.assertIn("(timeout)", cap["via"])


if __name__ == "__main__":
    unittest.main()

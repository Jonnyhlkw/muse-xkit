#!/usr/bin/env python3
"""Offline tests: search merge hardening batch.

Comma-grouped counts, heat recency tiebreak, enrichment fresh
first, timestamp sanity gate, duplicate field fill, merge
boundary sanitize, FxEmbed per-item guard. No live calls.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "xkit.py")


def load_xkit():
    spec = importlib.util.spec_from_file_location("xkit_hard_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


x = load_xkit()


def snowflake(ts):
    return str((int(ts * 1000) - x._SNOWFLAKE_EPOCH_MS) << 22)


def post(pid, ts=None, likes=None, **kw):
    p = {"handle": "alice", "id": pid, "url": "", "text": "t",
         "date": "", "stats": {} if likes is None else {"likes": likes}}
    if ts is not None:
        p["_ts"] = ts
    p.update(kw)
    return p


class CommaCounts(unittest.TestCase):
    def test_grouped_likes_parse(self):
        self.assertEqual(x._likes_num(post("1", likes="83,679")), 83679)
        self.assertEqual(x._likes_num(post("1", likes="1,234.5K")), 1234500)

    def test_malformed_commas_zero(self):
        for v in ("1,23", ",123", "1,,234", "12,34,567"):
            self.assertEqual(x._likes_num(post("1", likes=v)), 0, v)
            self.assertEqual(x._num(v), 0, v)

    def test_num_grouped_and_plain(self):
        self.assertEqual(x._num("83,679"), 83679)
        self.assertEqual(x._num("900"), 900)
        self.assertEqual(x._num(42), 42)

    def test_env_rollback(self):
        with mock.patch.dict(os.environ, {"XKIT_HEAT_COMMA_COUNTS": "0"}):
            self.assertEqual(x._likes_num(post("1", likes="83,679")), 0)


class HeatTiebreak(unittest.TestCase):
    def test_same_likes_newest_first(self):
        now = time.time()
        old = post(snowflake(now - 70 * 3600), ts=now - 70 * 3600)
        fresh = post(snowflake(now - 3600), ts=now - 3600)
        self.assertEqual(x._zh_heat_order([old, fresh]), [fresh, old])

    def test_likes_still_win_within_tier(self):
        now = time.time()
        hot_old = post(snowflake(now - 70 * 3600), ts=now - 70 * 3600,
                       likes="900")
        cold_fresh = post(snowflake(now - 3600), ts=now - 3600, likes="5")
        self.assertEqual(x._zh_heat_order([cold_fresh, hot_old]),
                         [hot_old, cold_fresh])

    def test_no_ts_last_in_tie_group(self):
        now = time.time()
        dated = post(snowflake(now - 3600), ts=now - 3600)
        undated = post("123", likes=None)
        undated["id"] = "not-a-snowflake"
        out = x._zh_heat_order([undated, dated])
        self.assertEqual(out[0], dated)

    def test_env_rollback_bucket_order(self):
        now = time.time()
        old = post(snowflake(now - 70 * 3600), ts=now - 70 * 3600)
        fresh = post(snowflake(now - 3600), ts=now - 3600)
        with mock.patch.dict(os.environ,
                             {"XKIT_HEAT_RECENCY_TIEBREAK": "0"}):
            self.assertEqual(x._zh_heat_order([old, fresh]), [old, fresh])


class EnrichOrder(unittest.TestCase):
    def test_fresh_first_no_ts_last(self):
        now = time.time()
        old = post(snowflake(now - 10 * 86400), ts=now - 10 * 86400)
        fresh = post(snowflake(now - 3600), ts=now - 3600)
        undated = post("x")
        out = x._enrich_order([old, undated, fresh])
        self.assertEqual(out, [fresh, old, undated])

    def test_env_rollback(self):
        posts = [post("1"), post("2")]
        with mock.patch.dict(os.environ, {"XKIT_ENRICH_FRESH_FIRST": "0"}):
            self.assertEqual(x._enrich_order(posts), posts)


class HeatTsSane(unittest.TestCase):
    def test_future_date_falls_to_snowflake(self):
        now = time.time()
        p = post(snowflake(now - 3600), date="2099-01-01")
        ts = x._heat_ts(p, now)
        self.assertAlmostEqual(ts, now - 3600, delta=2)

    def test_nan_ts_not_trusted(self):
        now = time.time()
        p = post(snowflake(now - 7200), ts=float("nan"))
        self.assertAlmostEqual(x._heat_ts(p, now), now - 7200, delta=2)

    def test_future_loose_date_rejected(self):
        now = time.time()
        p = post("x", date="2099-06-01T00:00:00+00:00")
        self.assertIsNone(x._heat_ts(p, now))

    def test_env_rollback_trusts(self):
        now = time.time()
        p = post("x", date="2099-01-01")
        with mock.patch.dict(os.environ, {"XKIT_HEAT_TS_SANE": "0"}):
            self.assertGreater(x._heat_ts(p, now), now)


class DupFill(unittest.TestCase):
    def test_partial_stats_fill_per_key(self):
        cur = post("1", likes="0", stats={"likes": "0", "replies": "3"})
        dup = post("1", stats={"likes": "50", "views": "900",
                               "replies": "9"})
        x._merge_dup_fields(cur, dup)
        self.assertEqual(cur["stats"],
                         {"likes": "50", "replies": "3", "views": "900"})

    def test_date_upgrade_handle_and_ts(self):
        now = time.time()
        cur = post("1", handle="?", date="2026-12-31")
        dup = post("1", handle="alice", date="Dec 31, 2026 · 1:00 PM UTC",
                   _ts=now)
        x._merge_dup_fields(cur, dup)
        self.assertEqual(cur["handle"], "alice")
        self.assertEqual(cur["date"], "Dec 31, 2026 · 1:00 PM UTC")
        self.assertEqual(cur["_ts"], now)

    def test_stats_copied_not_aliased(self):
        cur = post("1")
        dup = post("1", stats={"likes": "5"})
        x._merge_dup_fields(cur, dup)
        cur["stats"]["likes"] = "6"
        self.assertEqual(dup["stats"]["likes"], "5")

    def test_env_rollback_all_or_nothing(self):
        cur = post("1", stats={"likes": "0"})
        dup = post("1", stats={"likes": "50", "views": "9"})
        with mock.patch.dict(os.environ, {"XKIT_MERGE_DUP_FILL": "0"}):
            x._merge_dup_fields(cur, dup)
        self.assertEqual(cur["stats"], {"likes": "0"})


class Sanitize(unittest.TestCase):
    def test_shape_drift_normalized(self):
        p = {"handle": 7, "text": None, "date": 20261231, "url": ["x"],
             "stats": "lots", "id": 12345}
        out = x._sanitize_post(p)
        self.assertEqual(out["handle"], "")
        self.assertEqual(out["date"], "")
        self.assertEqual(out["stats"], {})
        self.assertEqual(out["id"], 12345)

    def test_non_dict_and_empty_drop(self):
        self.assertIsNone(x._sanitize_post("nope"))
        self.assertIsNone(x._sanitize_post({"id": "", "url": "",
                                            "text": ""}))

    def test_well_formed_same_dict(self):
        p = post("123")
        self.assertIs(x._sanitize_post(p), p)

    def test_merge_key_raw_malformed(self):
        self.assertEqual(x._merge_key("nope"), "")
        self.assertEqual(x._merge_key({"url": 42}), "")


class FxItemGuard(unittest.TestCase):
    def test_bad_items_do_not_sink_batch(self):
        now = time.time()
        good = {"status": {"id": snowflake(now), "text": "hi",
                           "created_at": "Dec 31, 2026",
                           "author": {"screen_name": "alice"},
                           "likes": 5}}
        bad_author = {"status": {"id": snowflake(now), "text": "yo",
                                 "author": "alice"}}
        bad_name = {"status": {"id": snowflake(now), "text": 9,
                               "author": {"screen_name": 7}}}
        no_id = {"status": {"text": "orphan",
                            "author": {"screen_name": "bob"}}}
        items = x._fx_search_items([good, bad_author, bad_name, no_id,
                                    "junk", None])
        posts = [p for _, p in items]
        self.assertEqual(len(posts), 3)
        self.assertEqual(posts[0]["handle"], "alice")
        self.assertEqual(posts[1]["handle"], "")
        self.assertEqual(posts[2]["text"], "")

    def test_env_rollback_raises(self):
        bad = [{"status": {"id": "123456789", "author": "alice"}}]
        with mock.patch.dict(os.environ,
                             {"XKIT_FXSEARCH_ITEM_GUARD": "0"}):
            with self.assertRaises(Exception):
                x._fx_search_items(bad)


if __name__ == "__main__":
    unittest.main()

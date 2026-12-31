"""hot multi-source + item isolation, weir status labels (v3.3.0)."""
import contextlib
import io
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import xkit  # noqa: E402


def run_hot(platform="weibo", count=3, side_effect=None, env=None):
    args = types.SimpleNamespace(platform=platform, count=count)
    buf = io.StringIO()
    with mock.patch.dict(os.environ, env or {}, clear=False), \
            mock.patch.object(xkit, "http_json",
                              side_effect=side_effect) as hj, \
            contextlib.redirect_stdout(buf):
        try:
            xkit.cmd_hot(args)
            code = 0
        except SystemExit as e:
            code = e.code
    return code, buf.getvalue(), hj


class HotParseTest(unittest.TestCase):
    def test_60s_isolation_and_fill(self):
        d = {"data": [
            "junk",
            {"title": "", "link": "https://example.com/a"},
            {"title": 12345, "hot_value": 999,
             "link": "https://example.com/b"},
            {"title": ["x"], "link": "https://example.com/c"},
            {"title": "real", "hot_value_desc": "10万",
             "hot_value": {"bad": 1}, "link": 42},
            {"title": "third", "link": "https://example.com/d"},
        ]}
        shown, total = xkit._hot_parse(d, 3, "60s")
        self.assertEqual(total, 6)
        self.assertEqual([s[0] for s in shown], ["12345", "real", "third"])
        self.assertEqual(shown[0][1], "999")
        self.assertEqual(shown[1][1], "10万")
        self.assertEqual(shown[1][2], "")  # non-str link dropped

    def test_newsnow_isolation(self):
        d = {"items": [None, {"title": True},
                       {"title": "a", "url": "https://example.com/a"},
                       {"title": "b", "mobileUrl": "https://example.com/b"}]}
        shown, total = xkit._hot_parse(d, 5, "newsnow")
        self.assertEqual([s[0] for s in shown], ["a", "b"])
        self.assertEqual(total, 4)

    def test_top_level_drift_raises(self):
        for bad, kind in (([], "60s"), ({"items": []}, "60s"),
                          ({"data": {}}, "60s"), ({"data": []}, "newsnow")):
            with self.assertRaises(ValueError):
                xkit._hot_parse(bad, 3, kind)


class HotMultiSourceTest(unittest.TestCase):
    def test_first_source_wins_with_heat(self):
        payload = {"data": [{"title": "t1", "hot_value_desc": "5万",
                             "link": "https://example.com/1"}]}
        code, out, hj = run_hot(side_effect=lambda url, timeout=15: payload)
        self.assertEqual(code, 0)
        self.assertIn("via 60s-crystelf (showing 1 of 1)", out)
        self.assertIn("t1  [5万]", out)
        self.assertIn("channel=60s-crystelf", out)
        self.assertEqual(hj.call_count, 1)

    def test_falls_through_bot_wall_to_newsnow(self):
        def fake(url, timeout=15):
            if "crystelf" in url:
                raise ValueError("not json")  # bot-wall HTML
            return {"items": [{"title": "n1",
                               "url": "https://example.com/n"}]}
        code, out, hj = run_hot(side_effect=fake)
        self.assertEqual(code, 0)
        self.assertIn("via newsnow", out)
        self.assertIn("channel=newsnow", out)
        self.assertEqual(hj.call_count, 2)

    def test_empty_source_falls_through(self):
        def fake(url, timeout=15):
            if "crystelf" in url:
                return {"data": []}
            if "newsnow" in url:
                return {"items": []}
            return {"data": [{"title": "v1", "link": ""}]}
        code, out, _ = run_hot(side_effect=fake)
        self.assertEqual(code, 0)
        self.assertIn("via 60s-viki", out)

    def test_all_sources_fail_exit3(self):
        code, out, hj = run_hot(
            side_effect=lambda url, timeout=15: (_ for _ in ()).throw(
                OSError("down")))
        self.assertEqual(code, 3)
        self.assertIn("hot failed", out)
        self.assertEqual(hj.call_count, 3)

    def test_other_platforms_newsnow_only(self):
        payload = {"items": [{"title": "b1", "url": ""}]}
        code, out, hj = run_hot(platform="baidu",
                                side_effect=lambda url, timeout=15: payload)
        self.assertEqual(code, 0)
        self.assertIn("via newsnow", out)
        self.assertEqual(hj.call_count, 1)
        self.assertIn("newsnow", hj.call_args.args[0])

    def test_rollback_env_old_path(self):
        items = [{"title": "", "url": ""},
                 {"title": "kept", "url": "https://example.com/k"},
                 {"title": "past-cut", "url": ""}]
        code, out, hj = run_hot(
            count=2,
            side_effect=lambda url, timeout=30: {"items": items},
            env={"XKIT_HOT_MULTISOURCE": "0"})
        self.assertEqual(code, 0)
        # Old slice-then-filter: blank eats a slot, past-cut unseen.
        self.assertIn("(showing 1 of 3)", out)
        self.assertNotIn("past-cut", out)
        self.assertEqual(hj.call_count, 1)


class WeirNoteTest(unittest.TestCase):
    def test_status_labels(self):
        self.assertEqual(xkit._weir_note('{"http": 402}', ""),
                         "http 402 (quota exhausted)")
        self.assertEqual(xkit._weir_note('{"http": 429}', ""),
                         "http 429 (rate limited)")
        self.assertEqual(xkit._weir_note('{"http": 503}', ""), "http 503")

    def test_no_status_old_note(self):
        self.assertEqual(xkit._weir_note("quota_exceeded", ""),
                         "quota_exceeded")
        self.assertEqual(xkit._weir_note("", "boom"), "boom")

    def test_rollback_env(self):
        with mock.patch.dict(os.environ,
                             {"XKIT_WEIR_STATUS_LABELS": "0"}):
            self.assertEqual(
                xkit._weir_note('{"http": 402, "e": "quota_exceeded"}', ""),
                "quota_exceeded")


if __name__ == "__main__":
    unittest.main()

"""v3.6.0: entry guards, hot expansion/keyword/new-only/snapshot,
cn topic pool + bridge, status hot-source probes. Offline."""
import contextlib
import io
import json
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import xkit  # noqa: E402


def run(fn, args, **patches):
    buf, err = io.StringIO(), io.StringIO()
    ctx = [mock.patch.object(xkit, k, v) for k, v in patches.items()]
    for c in ctx:
        c.start()
    try:
        with contextlib.redirect_stdout(buf), \
                contextlib.redirect_stderr(err):
            try:
                fn(args)
                code = 0
            except SystemExit as e:
                code = e.code
    finally:
        for c in ctx:
            c.stop()
    return code, buf.getvalue(), err.getvalue()


def hot_args(**kw):
    base = dict(platform="ithome", count=20, keyword=None,
                new_only=False, state=None, no_snapshot=True,
                json=False)
    base.update(kw)
    return types.SimpleNamespace(**base)


def nn(items):
    return lambda url, timeout=15: {"items": [
        {"title": t, "url": f"https://example.com/{t}"}
        for t in items]}


class EntryGuardTest(unittest.TestCase):
    def test_bad_post_refs_rejected_zero_fetch(self):
        for url in ("https://notx.com/jack/status/20",
                    "https://example.com/redirect?u=https://x.com/jack/status/20",
                    "https://x.com/jack/status/" + "1" * 29,
                    None, 42):
            code, out, err = run(
                xkit.cmd_read, types.SimpleNamespace(url=url),
                http_json=mock.Mock(side_effect=AssertionError))
            self.assertEqual(code, 2, url)
            self.assertIn("skipped(bad-url)", err)

    def test_valid_post_refs(self):
        for url in ("https://x.com/jack/status/20",
                    "https://mobile.twitter.com/jack/status/20?s=1",
                    "see https://fxtwitter.com/jack/status/20 ok",
                    "1234567890"):
            self.assertIsNotNone(xkit._valid_post_ref(url), url)

    def test_handle_normalization(self):
        self.assertEqual(xkit._valid_handle(" https://x.com/jack "), "jack")
        self.assertEqual(xkit._valid_handle("@jack"), "jack")
        for bad in ("@@jack", "https://notx.com/jack",
                    "https://x.com/home", None, "a" * 16):
            self.assertIsNone(xkit._valid_handle(bad), bad)

    def test_count_guard_reject_and_clamp(self):
        args = types.SimpleNamespace(count=0)
        code, out, err = run(
            lambda a: xkit._entry_count_guard(a, "hot",
                                              {"count": 100}, 0),
            args)
        self.assertEqual(code, 2)
        self.assertIn("skipped(bad-count)", err)
        args = types.SimpleNamespace(count=10000)
        code, out, err = run(
            lambda a: xkit._entry_count_guard(a, "hot",
                                              {"count": 100}, 0),
            args)
        self.assertEqual((code, args.count), (0, 100))
        self.assertIn("count-clamped:10000->100", err)

    def test_watch_keywords_dedupe_and_reject(self):
        args = types.SimpleNamespace(
            keywords=[" Claude ", "claude", "AI", ""], count=5,
            state=None)
        with mock.patch.object(xkit, "_watch_measure",
                               return_value={"n": 1, "likes": 0,
                                             "via": "x",
                                             "top": None}) as wm, \
                tempfile.TemporaryDirectory() as d:
            args.state = os.path.join(d, "s.json")
            code, out, err = run(xkit.cmd_watch, args)
        self.assertEqual(code, 0)
        self.assertEqual(wm.call_count, 2)  # Claude + AI once each
        self.assertIn("dropped:1", err)
        code, out, err = run(
            xkit.cmd_watch,
            types.SimpleNamespace(keywords=["  "], count=5,
                                  state=None))
        self.assertEqual(code, 2)
        self.assertIn("skipped(bad-keywords)", err)

    def test_batch_bad_delay(self):
        code, out, err = run(
            xkit.cmd_batch,
            types.SimpleNamespace(file="-", delay=float("nan"),
                                  concurrency=1, json=False))
        self.assertEqual(code, 2)
        self.assertIn("skipped(bad-delay)", err)


class HotExpandTest(unittest.TestCase):
    def test_new_platforms_registered_newsnow_only(self):
        for plat in ("thepaper", "cls", "wallstreetcn", "sspai",
                     "ithome", "v2ex", "hackernews",
                     "producthunt", "juejin"):
            self.assertIn(plat, xkit.HOT_PLATFORMS)
            self.assertEqual(
                [n for n, _u, _k in xkit._hot_sources(plat)],
                ["newsnow"])
        self.assertNotIn("36kr", xkit.HOT_PLATFORMS)

    def test_keyword_filter_deep_fetch_real_rank(self):
        items = [f"story {i}" for i in range(60)]
        items[50] = "Claude deep hit"
        code, out, err = run(
            xkit.cmd_hot, hot_args(count=5, keyword=["claude"]),
            http_json=nn(items))
        self.assertEqual(code, 0)
        self.assertIn("51. Claude deep hit", out)
        self.assertIn("matched=1", out)

    def test_bad_keyword_zero_fetch(self):
        code, out, err = run(
            xkit.cmd_hot, hot_args(keyword=["  "]),
            http_json=mock.Mock(side_effect=AssertionError))
        self.assertEqual(code, 2)
        self.assertIn("skipped(bad-keywords)", err)

    def test_new_only_diff_and_state_coexist(self):
        with tempfile.TemporaryDirectory() as d:
            state = os.path.join(d, "s.json")
            with open(state, "w") as f:
                json.dump({"watch": {"Claude": []}}, f)
            a = hot_args(new_only=True, state=state)
            code, out, _ = run(xkit.cmd_hot, a,
                               http_json=nn(["a", "b"]))
            self.assertIn("new=2", out)
            code, out, _ = run(xkit.cmd_hot, a,
                               http_json=nn(["a", "b", "c"]))
            self.assertIn("new=1", out)
            self.assertIn("c", out)
            saved = json.loads(pathlib.Path(state).read_text())
            self.assertIn("watch", saved)
            self.assertIn("hot_seen", saved)

    def test_snapshot_rank_deltas_and_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            state = os.path.join(d, "s.json")
            a = hot_args(state=state, no_snapshot=False)
            code, out, _ = run(xkit.cmd_hot, a,
                               http_json=nn(["a", "b", "c"]))
            self.assertNotIn("NEW", out)
            code, out, _ = run(xkit.cmd_hot, a,
                               http_json=nn(["b", "a", "d"]))
            self.assertIn("▲1", out)
            self.assertIn("▼1", out)
            self.assertIn("NEW", out)
            self.assertIn("dropped: c", out)
            self.assertIn("prev_snapshot_age=", out)
            hist = json.loads(pathlib.Path(state).read_text())["hot_snapshot"]["ithome"]
            self.assertEqual(len(hist), 2)

    def test_hot_json_native_fields(self):
        with tempfile.TemporaryDirectory() as d:
            a = hot_args(state=os.path.join(d, "s.json"),
                         no_snapshot=False, json=True, count=2)
            code, out, err = run(xkit.cmd_hot, a,
                                 http_json=nn(["a", "b"]))
            payload = json.loads(out)
            self.assertEqual(payload["platform"], "ithome")
            self.assertEqual(payload["items"][0]["rank"], 1)
            self.assertIn("dropped", payload)
            self.assertIn("channel=newsnow", err)


class CnPoolTest(unittest.TestCase):
    def cn_args(self, **kw):
        base = dict(platform="weibo", topics=5, count=3,
                    platforms=None, keyword=None,
                    pool_only=False, json=False)
        base.update(kw)
        return types.SimpleNamespace(**base)

    def fake_fetch(self, mapping):
        def fetch(plat, count):
            items = mapping.get(plat)
            if items is None:
                return [], None, 0, [f"{plat}: down"]
            return ([{"title": t, "hot": "", "link": link}
                     for t, link in items],
                    "newsnow", len(items), [])
        return fetch

    def test_pool_merge_dedupe_resonance(self):
        mapping = {
            "ithome": [("Claude 发布!", "https://e/1"),
                       ("only ithome", "https://e/2")],
            "sspai": [("Claude发布", "https://e/3"),
                      ("only sspai", "https://e/4")],
        }
        code, out, err = run(
            xkit.cmd_cn,
            self.cn_args(platforms="ithome,sspai", pool_only=True),
            _hot_fetch=self.fake_fetch(mapping))
        self.assertEqual(code, 0)
        self.assertIn("命中4", out)
        self.assertIn("去重后", out)
        lines = [ln for ln in out.splitlines() if ln[:2] == "1."]
        self.assertIn("Claude", lines[0])  # resonance first
        self.assertIn("IT之家+少数派", lines[0])

    def test_pool_partial_failure_and_all_fail(self):
        mapping = {"ithome": [("a", "https://e/1")]}
        code, out, _ = run(
            xkit.cmd_cn,
            self.cn_args(platforms="ithome,cls", pool_only=True),
            _hot_fetch=self.fake_fetch(mapping))
        self.assertEqual(code, 0)
        self.assertIn("失败:cls", out)
        code, out, _ = run(
            xkit.cmd_cn,
            self.cn_args(platforms="cls,sspai", pool_only=True),
            _hot_fetch=self.fake_fetch({}))
        self.assertEqual(code, 3)

    def test_bad_platforms_zero_fetch(self):
        code, out, err = run(
            xkit.cmd_cn,
            self.cn_args(platforms="ithome,nope", pool_only=True),
            _hot_fetch=mock.Mock(side_effect=AssertionError))
        self.assertEqual(code, 2)
        self.assertIn("skipped(bad-platforms)", err)

    def test_bridge_searches_topics_in_order(self):
        mapping = {"ithome": [("topic a", "https://e/1"),
                              ("topic b", "https://e/2")]}
        def fake_search(title, count):
            return ([{"handle": "jack", "stats": {"likes": 3},
                      "text": f"post about {title}",
                      "url": "https://x.com/jack/status/1"}],
                    ["mock=1"])
        code, out, _ = run(
            xkit.cmd_cn,
            self.cn_args(platforms="ithome", topics=2),
            _hot_fetch=self.fake_fetch(mapping),
            _cn_search_topic=fake_search)
        self.assertEqual(code, 0)
        self.assertLess(out.index("topic a"), out.index("topic b"))
        self.assertIn("channel=cn-bridge", out)


class StatusProbeTest(unittest.TestCase):
    def test_hot_source_probes_registered(self):
        captured = {}
        def fake_run_probes(jobs, cap=None):
            captured["labels"] = [label for label, _ in jobs]
        with mock.patch.object(xkit, "_run_probes",
                               fake_run_probes), \
                contextlib.redirect_stdout(io.StringIO()):
            xkit.cmd_status(types.SimpleNamespace(json=False))
        for label in ("hot-60s-crystelf", "hot-newsnow",
                      "hot-60s-viki"):
            self.assertIn(label, captured["labels"])


if __name__ == "__main__":
    unittest.main()

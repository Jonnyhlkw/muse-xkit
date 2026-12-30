#!/usr/bin/env python3
"""Offline tests for v2.9 commands: thread/media/search-users + packaging.

Network is mocked at http_json/_read_one/scrape_fxembed/_curl_get.
Run:  python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "xkit.py")


def load_xkit():
    spec = importlib.util.spec_from_file_location("xkit_v29_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


x = load_xkit()


def run_cmd(fn, **kw):
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with redirect_stdout(out), redirect_stderr(err):
        try:
            fn(argparse.Namespace(**kw))
        except SystemExit as e:
            code = e.code or 0
    return code, out.getvalue(), err.getvalue()


def status(sid, text="hi", author="alice", photos=(), videos=(), quote=None):
    s = {"id": sid, "text": text, "author": {"screen_name": author},
         "likes": 1, "reposts": 0, "replies": 0, "bookmarks": 0,
         "created_at": "2026-12-14",
         "media": {"photos": [{"url": u} for u in photos],
                   "videos": [{"url": u} for u in videos]}}
    if quote:
        s["quote"] = quote
    return s


PHOTO = "https://pbs.twimg.com/media/ABC.jpg"
VIDEO = "https://video.twimg.com/ext_tw_video/1/vid/avc1/720x720/x.mp4"


class ThreadTest(unittest.TestCase):
    def test_thread_chain_and_cap(self):
        payload = {"status": status("100"),
                   "thread": [status("100", "one"), status("101", "two"),
                              status("102", "three", photos=[PHOTO])]}
        with mock.patch.object(x, "http_json", return_value=payload):
            code, out, _ = run_cmd(x.cmd_thread,
                                   url="https://x.com/alice/status/100",
                                   count=2)
        self.assertEqual(code, 0)
        self.assertIn("thread (2 of 3 shown)", out)
        self.assertIn("[1/2]", out)
        self.assertIn("raise --count", out)
        self.assertIn("channel=fxembed-conversation-thread", out)

    def test_thread_single_post_honest_note(self):
        payload = {"status": status("100"), "thread": [status("100")]}
        with mock.patch.object(x, "http_json", return_value=payload):
            code, out, _ = run_cmd(x.cmd_thread, url="1000000000000000000",
                                   count=50)
        self.assertEqual(code, 0)
        self.assertIn("single post, no thread chain", out)

    def test_thread_conversation_fail_falls_back_root(self):
        with mock.patch.object(x, "http_json", side_effect=OSError("down")), \
             mock.patch.object(x, "_read_one",
                               return_value=(status("100"), "fxembed-v1", [])):
            code, out, _ = run_cmd(x.cmd_thread,
                                   url="https://x.com/alice/status/100",
                                   count=50)
        self.assertEqual(code, 0)
        self.assertIn("root only", out)

    def test_thread_all_fail_exit3(self):
        with mock.patch.object(x, "http_json", side_effect=OSError("down")), \
             mock.patch.object(x, "_read_one", return_value=(None, None, [])):
            code, out, _ = run_cmd(x.cmd_thread,
                                   url="https://x.com/alice/status/100",
                                   count=50)
        self.assertEqual(code, 3)
        self.assertIn("channel=none", out)

    def test_thread_parent_walk(self):
        mid = status("101", "two")
        mid["replying_to"] = {"screen_name": "alice", "status": "100"}
        payload = {"status": mid, "thread": [mid, status("102", "three")]}
        with mock.patch.object(x, "http_json", return_value=payload), \
             mock.patch.object(x, "_read_one",
                               return_value=(status("100", "one"),
                                             "fxembed-v2-status", [])):
            code, out, _ = run_cmd(x.cmd_thread,
                                   url="https://x.com/alice/status/101",
                                   count=50)
        self.assertEqual(code, 0)
        self.assertIn("thread (3 of 3 shown)", out)
        self.assertLess(out.index("one"), out.index("two"))
        self.assertIn("+parent-walk", out)

    def test_thread_bad_ref_exit2(self):
        code, _, _ = run_cmd(x.cmd_thread, url="not a link", count=50)
        self.assertEqual(code, 2)


class MediaTest(unittest.TestCase):
    def test_status_media_whitelist_dedupe_quote(self):
        s = status("100", photos=[PHOTO, PHOTO, "https://evil.example/x.jpg"],
                   videos=[VIDEO],
                   quote=status("99", photos=["https://pbs.twimg.com/media/Q.png"]))
        items = x._status_media(s)
        self.assertEqual([k for k, _ in items], ["photo", "video", "photo"])
        self.assertNotIn("evil.example", str(items))

    def test_media_post_mode(self):
        s = status("100", photos=[PHOTO], videos=[VIDEO])
        with mock.patch.object(x, "_read_one",
                               return_value=(s, "fxembed-v2-status", [])):
            code, out, _ = run_cmd(x.cmd_media,
                                   target="https://x.com/alice/status/100",
                                   count=20, download=None)
        self.assertEqual(code, 0)
        self.assertIn("media (2 item(s) from 1 post(s))", out)
        self.assertIn("[photo] (100) " + PHOTO, out)

    def test_media_account_mode_filters(self):
        posts = [status("100"), status("101", photos=[PHOTO]),
                 status("102", videos=[VIDEO])]
        with mock.patch.object(x, "scrape_fxembed", return_value=posts):
            code, out, _ = run_cmd(x.cmd_media, target="@alice",
                                   count=20, download=None)
        self.assertEqual(code, 0)
        self.assertIn("media (2 item(s) from 2 post(s))", out)

    def test_media_none_found(self):
        with mock.patch.object(x, "_read_one",
                               return_value=(status("100"), "fxembed-v1", [])):
            code, out, _ = run_cmd(x.cmd_media,
                                   target="https://x.com/alice/status/100",
                                   count=20, download=None)
        self.assertEqual(code, 0)
        self.assertIn("no photos/videos found", out)

    def test_media_download_and_skip_existing(self):
        s = status("100", photos=[PHOTO])
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(x, "_read_one",
                                   return_value=(s, "fxembed-v1", [])), \
                 mock.patch.object(x, "_download_media",
                                   return_value=123) as dl:
                code, out, _ = run_cmd(
                    x.cmd_media, target="https://x.com/alice/status/100",
                    count=20, download=d)
            self.assertEqual(code, 0)
            self.assertIn("download ok=1 skip=0 fail=0", out)
            dl.assert_called_once()
            # second run: file exists -> skip, no download call
            dest = os.path.join(d, x._media_filename("100", 1, "photo", PHOTO))
            with open(dest, "wb") as f:
                f.write(b"x")
            with mock.patch.object(x, "_read_one",
                                   return_value=(s, "fxembed-v1", [])), \
                 mock.patch.object(x, "_download_media") as dl2:
                code, out, _ = run_cmd(
                    x.cmd_media, target="https://x.com/alice/status/100",
                    count=20, download=d)
            self.assertEqual(code, 0)
            self.assertIn("skip=1", out)
            dl2.assert_not_called()

    def test_download_rejects_non_whitelist(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                x._download_media("https://evil.example/x.jpg",
                                  os.path.join(d, "x.jpg"))

    def test_media_filename_sanitized(self):
        self.assertEqual(
            x._media_filename("../../etc", 1, "photo", PHOTO), "post-1.jpg")
        self.assertEqual(
            x._media_filename("100", 2, "video", VIDEO), "100-2.mp4")


USERS_HTML = """
<div class="timeline">
<div class="timeline-item" data-username="elonmusk">
 <div class="tweet-body profile-result"><div class="tweet-header">
  <a class="fullname" href="/elonmusk" title="Elon Musk">Elon Musk</a>
  <div class="verified-icon blue"></div>
  <a class="username" href="/elonmusk" title="@elonmusk">@elonmusk</a></div>
  <div class="tweet-content media-body" dir="auto">bio &amp; more</div>
 </div></div>
<div class="timeline-item" data-username="ElonMuskPD">
 <div class="tweet-body profile-result"><div class="tweet-header">
  <a class="fullname" href="/ElonMuskPD">Not Elon Musk</a>
  <a class="username" href="/ElonMuskPD">@ElonMuskPD</a></div>
  <div class="tweet-content media-body" dir="auto"></div>
 </div></div>
</div>"""


class SearchUsersTest(unittest.TestCase):
    def test_parse_users(self):
        users = x._parse_nitter_users(USERS_HTML)
        self.assertEqual([u["screen_name"] for u in users],
                         ["elonmusk", "ElonMuskPD"])
        self.assertTrue(users[0]["verified"])
        self.assertFalse(users[1]["verified"])
        self.assertEqual(users[0]["description"], "bio & more")

    def test_search_users_pool_failover(self):
        calls = []

        def fake_curl(url, timeout=15, tor_timeout=None):
            calls.append(url)
            if "dead.example" in url:
                return 403, "bot wall"
            return 200, USERS_HTML

        with mock.patch.object(x, "_nitter_pool_ordered",
                               return_value=["dead.example",
                                             "nitter.mie.foundation"]), \
             mock.patch.object(x, "_valid_nitter_host", return_value=True), \
             mock.patch.object(x, "_curl_get", side_effect=fake_curl), \
             mock.patch.object(x, "_search_users_ddg", return_value=[]), \
             mock.patch.object(x, "_search_users_searxng", return_value=[]), \
             mock.patch.object(x, "_search_users_fxembed", return_value=[]):
            code, out, _ = run_cmd(x.cmd_search_users, query="elon", count=10)
        self.assertEqual(code, 0)
        self.assertIn("@elonmusk [verified]", out)
        self.assertIn("channel=nitter-users", out)
        self.assertEqual(len(calls), 2)  # parallel probe of both hosts

    def test_search_users_all_fail_exit3(self):
        with mock.patch.object(x, "_nitter_pool_ordered",
                               return_value=["nitter.mie.foundation"]), \
             mock.patch.object(x, "_valid_nitter_host", return_value=True), \
             mock.patch.object(x, "_curl_get", return_value=(503, "")), \
             mock.patch.object(x, "_search_users_ddg", return_value=[]), \
             mock.patch.object(x, "_search_users_searxng", return_value=[]), \
             mock.patch.object(x, "_search_users_fxembed", return_value=[]):
            code, out, err = run_cmd(x.cmd_search_users, query="elon",
                                     count=10)
        self.assertEqual(code, 3)
        self.assertIn("channel=none", out)

    def test_parse_ddg_users_profile_first(self):
        html_text = (
            '<a class="result__a" href="//duckduckgo.com/l/?uddg='
            'https%3A%2F%2Fx.com%2Fsomeone%2Fstatus%2F123">'
            'Some One on X: "hi"</a>'
            '<a class="result__snippet" href="x">post text</a>'
            '<a class="result__a" href="//duckduckgo.com/l/?uddg='
            'https%3A%2F%2Fx.com%2FElonMusk">Elon Musk (@elonmusk) / X</a>'
            '<a class="result__snippet" href="x">bio here</a>'
            '<a class="result__a" href="//duckduckgo.com/l/?uddg='
            'https%3A%2F%2Fx.com%2Fhome">Home / X</a>'
            '<a class="result__snippet" href="x"></a>')
        users = x._parse_ddg_users(html_text)
        self.assertEqual(users[0]["screen_name"], "ElonMusk")
        self.assertEqual(users[0]["name"], "Elon Musk")
        self.assertEqual(users[0]["description"], "bio here")
        self.assertNotIn("home", [u["screen_name"] for u in users])

    def test_search_users_index_leg_fallback(self):
        # Nitter pool dead, DDG index leg answers: still succeeds.
        ddg_users = [{"screen_name": "elonmusk", "name": "Elon Musk",
                      "verified": False, "description": "bio",
                      "_score": 30}]
        with mock.patch.object(x, "_nitter_pool_ordered",
                               return_value=["nitter.mie.foundation"]), \
             mock.patch.object(x, "_valid_nitter_host", return_value=True), \
             mock.patch.object(x, "_curl_get", return_value=(0, "")), \
             mock.patch.object(x, "_search_users_ddg",
                               return_value=ddg_users), \
             mock.patch.object(x, "_search_users_searxng", return_value=[]), \
             mock.patch.object(x, "_search_users_fxembed", return_value=[]):
            code, out, _ = run_cmd(x.cmd_search_users, query="elon",
                                   count=5)
        self.assertEqual(code, 0)
        self.assertIn("@elonmusk", out)
        self.assertIn("ddg-users", out)


class PackagingTest(unittest.TestCase):
    def test_pyproject_console_script(self):
        with open(os.path.join(ROOT, "pyproject.toml"),
                  encoding="utf-8") as f:
            text = f.read()
        self.assertIn('name = "muse-xkit"', text)
        self.assertRegex(text, r'version = "\d+\.\d+\.\d+"')
        self.assertIn('xkit = "xkit:main"', text)


if __name__ == "__main__":
    unittest.main()

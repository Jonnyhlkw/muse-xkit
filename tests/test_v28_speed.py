#!/usr/bin/env python3
"""Offline tests for v2.8 staging: parallel status probes + scrape note.

Network is never touched: probes are fakes, scrape legs are mocked.
Run:  python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import os
import re
import sys
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "xkit.py")


def load_xkit():
    spec = importlib.util.spec_from_file_location("xkit_v28_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


x = load_xkit()
TIMING = re.compile(r"\(\d+\.\d+s\)$")


def strip_timing(line):
    return TIMING.sub("(T)", line)


class ParallelProbes(unittest.TestCase):
    def jobs(self):
        def ok():
            return True, "HTTP 200"

        def down():
            return False, "leg status=empty"

        def boom():
            raise RuntimeError("kaboom")

        return [("fxembed-status", ok),
                ("you-search", down),
                (None, "SKIP rsshub-twitter-user      XKIT_RSSHUB_URL not set"),
                ("grok-x_search", boom)]

    def test_output_order_and_format_match_serial(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            x._run_probes(self.jobs())
        lines = buf.getvalue().splitlines()
        self.assertEqual([strip_timing(l) for l in lines], [
            "OK   fxembed-status               HTTP 200  (T)",
            "DOWN you-search                   leg status=empty  (T)",
            "SKIP rsshub-twitter-user      XKIT_RSSHUB_URL not set",
            "DOWN grok-x_search                kaboom  (T)",
        ])

    def test_actually_parallel(self):
        def slow():
            time.sleep(0.15)
            return True, "ok"

        jobs = [(f"probe-{i}", slow) for i in range(8)]
        buf = io.StringIO()
        t0 = time.time()
        with redirect_stdout(buf):
            x._run_probes(jobs)
        elapsed = time.time() - t0
        self.assertLess(elapsed, 0.6)  # serial would be 1.2s
        self.assertEqual(len(buf.getvalue().splitlines()), 8)


def post(author, pid):
    return {"id": str(pid), "text": f"post {pid}",
            "author": {"screen_name": author},
            "likes": 1, "reposts": 0, "replies": 0, "bookmarks": 0,
            "created_at": "2026-12-13"}


def run_scrape(posts, count=20, include_replies=False, as_json=False):
    args = argparse.Namespace(handle="NASA", count=count,
                              include_replies=include_replies, json=as_json)
    buf = io.StringIO()
    with mock.patch.object(x, "scrape_fxembed", return_value=posts), \
            redirect_stdout(buf):
        x.cmd_scrape(args)
    return buf.getvalue()


class ScrapeNote(unittest.TestCase):
    def test_full_count_no_others(self):
        out = run_scrape([post("NASA", i) for i in range(20)])
        lines = out.splitlines()
        self.assertEqual(lines[0], "@NASA: 20 posts")
        self.assertIn("requested=20 returned=20", lines[1])
        self.assertIn("replies to others filtered", lines[1])
        self.assertNotIn("related accounts", lines[1])
        self.assertNotIn("fewer than requested", lines[1])
        self.assertTrue(lines[-1].startswith(
            "[xkit] channel=fxembed-statuses(with_replies=1) elapsed="))

    def test_short_and_related_accounts(self):
        posts = [post("NASA", 1), post("NASASpox", 2)]
        out = run_scrape(posts, count=20)
        note = out.splitlines()[1]
        self.assertIn("requested=20 returned=2", note)
        self.assertIn("1 post(s) by related accounts included", note)
        self.assertIn("fewer than requested", note)

    def test_include_replies_wording(self):
        out = run_scrape([post("NASA", 1)], count=1, include_replies=True)
        self.assertIn("includes replies to others", out.splitlines()[1])

    def test_existing_lines_unchanged(self):
        # Only the note line is added; first line, status lines and the
        # channel line keep their old format byte for byte.
        posts = [post("NASA", 1)]
        out = run_scrape(posts, count=1)
        lines = out.splitlines()
        self.assertEqual(lines[0], "@NASA: 1 posts")
        self.assertEqual("\n".join(lines[2:-1]), x.status_line(posts[0]))

    def test_json_adds_fields_keeps_old(self):
        posts = [post("NASA", 1), post("NASASpox", 2)]
        out = run_scrape(posts, count=20, as_json=True)
        d = json.loads(out[:out.rindex("}") + 1])
        self.assertEqual(d["handle"], "NASA")
        self.assertEqual(d["channel"], "fxembed-statuses(with_replies=1)")
        self.assertEqual(len(d["posts"]), 2)
        self.assertIn("untrusted", d["notice"])
        self.assertEqual(d["requested"], 20)
        self.assertEqual(d["returned"], 2)
        self.assertEqual(d["other_authors"], 1)
        self.assertIn("fewer than requested", d["note"])


if __name__ == "__main__":
    unittest.main()

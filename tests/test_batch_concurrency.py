#!/usr/bin/env python3
"""Offline tests: batch bounded concurrency (v3.1.0).

batch used to read up to 100 links strictly sequentially with a 0.5s
pacing delay. It now reads with bounded concurrency (default 4,
--concurrency / XKIT_BATCH_CONCURRENCY, clamp 1..12; 1 = old
sequential pacing), collects results and prints them in input order,
so output matches the sequential version apart from elapsed.

Run: python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import os
import sys
import threading
import time
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "xkit.py")

spec = importlib.util.spec_from_file_location("xkit_batch_conc", SCRIPT)
x = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = x
spec.loader.exec_module(x)

REFS = [f"https://x.com/alice/status/{1000000000000000000 + i}"
        for i in range(12)]


def status(sid):
    return {"id": str(sid), "text": f"post {sid}",
            "author": {"screen_name": "alice"}, "likes": 1,
            "reposts": 0, "replies": 0, "bookmarks": 0,
            "created_at": "2026-12-30",
            "media": {"photos": [], "videos": []}}


def run_batch(conc=None, delay=0.0, refs=REFS, env=None):
    out, err = io.StringIO(), io.StringIO()
    code = 0
    args = argparse.Namespace(file="-", delay=delay, concurrency=conc)
    with mock.patch.dict(os.environ, env or {}, clear=False), \
            mock.patch.object(sys, "stdin", io.StringIO("\n".join(refs))), \
            redirect_stdout(out), redirect_stderr(err):
        try:
            x.cmd_batch(args)
        except SystemExit as e:
            code = e.code or 0
    return code, out.getvalue(), err.getvalue()


def strip_elapsed(text):
    return "\n".join(ln for ln in text.splitlines()
                     if "batch ok=" not in ln)


class ConcurrencyParsing(unittest.TestCase):
    def parse(self, conc=None, env=None):
        args = argparse.Namespace(concurrency=conc)
        with mock.patch.dict(os.environ, env or {}, clear=False):
            if env is None:
                os.environ.pop("XKIT_BATCH_CONCURRENCY", None)
            return x._batch_concurrency(args)

    def test_default_4(self):
        self.assertEqual(self.parse(), 4)

    def test_env_and_arg_precedence(self):
        self.assertEqual(self.parse(env={"XKIT_BATCH_CONCURRENCY": "2"}), 2)
        self.assertEqual(
            self.parse(conc=3, env={"XKIT_BATCH_CONCURRENCY": "2"}), 3)

    def test_clamp_and_invalid(self):
        self.assertEqual(self.parse(conc=99), 12)
        self.assertEqual(self.parse(conc=0), 1)
        self.assertEqual(self.parse(env={"XKIT_BATCH_CONCURRENCY": "x"}), 4)


class BatchConcurrency(unittest.TestCase):
    def fake_read(self, peak):
        lock = threading.Lock()
        state = {"cur": 0}

        def _read(tid, handle=None):
            with lock:
                state["cur"] += 1
                peak[0] = max(peak[0], state["cur"])
            try:
                time.sleep(0.05)
                if tid.endswith("05"):
                    return None, None, ["fxembed v2 status failed: boom"]
                if tid.endswith("07"):
                    raise RuntimeError("kaboom")
                return status(tid), "fxembed-v2-status", []
            finally:
                with lock:
                    state["cur"] -= 1
        return _read

    def test_concurrent_peak_capped_and_order_kept(self):
        peak = [0]
        with mock.patch.object(x, "_read_one", self.fake_read(peak)):
            code, out, err = run_batch(conc=4)
        self.assertEqual(code, 0)
        self.assertLessEqual(peak[0], 4)
        self.assertGreater(peak[0], 1)
        self.assertIn("batch ok=10 fail=2", out)
        heads = [ln for ln in out.splitlines() if ln.startswith("--- batch")]
        self.assertEqual([h.split(":")[0] for h in heads],
                         [f"--- batch {i + 1}/12" for i in range(12)])

    def test_output_matches_sequential(self):
        peak = [0]
        with mock.patch.object(x, "_read_one", self.fake_read(peak)):
            _, out_seq, err_seq = run_batch(conc=1)
            _, out_con, err_con = run_batch(conc=4)
        self.assertEqual(strip_elapsed(out_seq), strip_elapsed(out_con))
        self.assertEqual(sorted(err_seq.splitlines()),
                         sorted(err_con.splitlines()))

    def test_sequential_peak_1(self):
        peak = [0]
        with mock.patch.object(x, "_read_one", self.fake_read(peak)):
            run_batch(conc=1)
        self.assertEqual(peak[0], 1)

    def test_unparseable_and_all_fail_exit3(self):
        with mock.patch.object(
                x, "_read_one",
                lambda tid, handle=None: (None, None, ["nope"])):
            code, out, _ = run_batch(conc=4, refs=["not a link", REFS[0]])
        self.assertEqual(code, 3)
        self.assertIn("could not parse a tweet id", out)
        self.assertIn("batch ok=0 fail=2", out)


if __name__ == "__main__":
    unittest.main()

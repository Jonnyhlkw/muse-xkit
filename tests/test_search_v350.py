"""Nitter state isolation + leg timeout notes + count cap (v3.5.0)."""
import os
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import xkit  # noqa: E402


class ClampCountTest(unittest.TestCase):
    def test_oversized_clamped_with_note(self):
        self.assertEqual(xkit._clamp_count(10000, 100),
                         (100, "count-clamped:10000->100"))
        self.assertEqual(xkit._clamp_count(101, 100),
                         (100, "count-clamped:101->100"))

    def test_normal_untouched(self):
        for c in (1, 20, 100):
            self.assertEqual(xkit._clamp_count(c, 100), (c, None))

    def test_non_int_untouched(self):
        for c in ("10000", None, True, 10000.0):
            self.assertEqual(xkit._clamp_count(c, 100), (c, None))

    def test_cap_off_rollback(self):
        with mock.patch.dict(os.environ, {"XKIT_COUNT_CAP": "0"}):
            self.assertEqual(xkit._clamp_count(10000, 100), (10000, None))


class MissingLegNoteTest(unittest.TestCase):
    def test_unfinished_leg_labeled_timeout(self):
        self.assertEqual(xkit._missing_leg_note("nitter", False, []),
                         "nitter(timeout)")
        self.assertEqual(xkit._missing_leg_note("fxsearch", False, None),
                         "fxsearch(timeout)")

    def test_done_or_posts_no_note(self):
        self.assertIsNone(xkit._missing_leg_note("nitter", True, []))
        self.assertIsNone(xkit._missing_leg_note("nitter", False, [{"id": "1"}]))

    def test_notes_off_rollback(self):
        with mock.patch.dict(os.environ, {"XKIT_LEG_TIMEOUT_NOTES": "0"}):
            self.assertIsNone(xkit._missing_leg_note("nitter", False, []))


class NitterLegIsolationTest(unittest.TestCase):
    def _state(self):
        return {"abandoned": threading.Event()}

    def test_capture_survives_global_overwrite(self):
        def fake(query, count, budget=75):
            xkit._NITTER_LAST_MODE = "latest"
            xkit._NITTER_LAST_FULL_MATCH = True
            return [{"id": "1"}], "host.example"
        state = self._state()
        with mock.patch.object(xkit, "search_nitter", fake):
            posts, host = xkit._nitter_leg("q", 5, 45, state)
        # A straggler overwrites the globals after the leg returns;
        # the per-search capture must not move.
        xkit._NITTER_LAST_MODE = "decomposed"
        xkit._NITTER_LAST_FULL_MATCH = False
        self.assertEqual((posts, host), ([{"id": "1"}], "host.example"))
        self.assertEqual(state["mode"], "latest")
        self.assertTrue(state["full"])

    def test_busy_when_lock_held(self):
        called = []
        state = self._state()
        xkit._NITTER_LEG_LOCK.acquire()
        try:
            with mock.patch.object(
                    xkit, "search_nitter",
                    lambda *a, **k: called.append(1)):
                with mock.patch.dict(
                        os.environ, {"XKIT_NITTER_LOCK_WAIT_S": "0.05"}):
                    posts, host = xkit._nitter_leg("q", 5, 45, state)
        finally:
            xkit._NITTER_LEG_LOCK.release()
        self.assertEqual((posts, host), ([], "busy"))
        self.assertTrue(state["busy"])
        self.assertEqual(called, [])

    def test_abandoned_skips_call(self):
        called = []
        state = self._state()
        state["abandoned"].set()
        with mock.patch.object(
                xkit, "search_nitter", lambda *a, **k: called.append(1)):
            posts, host = xkit._nitter_leg("q", 5, 45, state)
        self.assertEqual((posts, host), ([], "abandoned"))
        self.assertEqual(called, [])

    def test_isolation_off_direct_call(self):
        def fake(query, count, budget=75):
            xkit._NITTER_LAST_MODE = "top"
            xkit._NITTER_LAST_FULL_MATCH = True
            return [], "host.example"
        state = self._state()
        state["abandoned"].set()  # ignored on the rollback path
        with mock.patch.object(xkit, "search_nitter", fake):
            with mock.patch.dict(
                    os.environ, {"XKIT_NITTER_STATE_ISOLATION": "0"}):
                posts, host = xkit._nitter_leg("q", 5, 45, state)
        self.assertEqual(host, "host.example")
        self.assertEqual(state["mode"], "top")
        self.assertTrue(state["full"])


if __name__ == "__main__":
    unittest.main()

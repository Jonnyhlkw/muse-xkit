"""v2.8 tests: status probe cap, search early-return rules,
Tor auto-probe retry, hot header count."""
import contextlib
import io
import os
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import xkit


class ProbeCapTest(unittest.TestCase):
    def run_probes(self, jobs, cap):
        buf = io.StringIO()
        t0 = time.time()
        with contextlib.redirect_stdout(buf):
            xkit._run_probes(jobs, cap=cap)
        return buf.getvalue(), time.time() - t0

    def test_slow_probe_capped_not_waited(self):
        def slow():
            time.sleep(5)
            return True, "late"
        out, elapsed = self.run_probes(
            [("fast", lambda: (True, "ok")), ("slow", slow),
             (None, "SKIP x")], cap=0.5)
        self.assertLess(elapsed, 2)
        lines = out.strip().splitlines()
        self.assertTrue(lines[0].startswith("OK   fast"))
        # 2026-12-30: cap-exceeded is SLOW, not DOWN (not proven dead)
        self.assertTrue(lines[1].startswith("SLOW slow"))
        self.assertIn("probe cap 0.5s exceeded", lines[1])
        self.assertEqual(lines[2], "SKIP x")

    def test_no_cap_waits(self):
        out, elapsed = self.run_probes(
            [("a", lambda: (time.sleep(0.3), (True, "ok"))[1])], cap=0)
        self.assertGreaterEqual(elapsed, 0.3)
        self.assertIn("OK   a", out)


class EarlyReturnTest(unittest.TestCase):
    def test_cap_reached(self):
        self.assertTrue(xkit._search_early_return(70, 20, 3, 5))
        self.assertTrue(xkit._search_early_return(40, 10, 3, 5))

    def test_surplus_after_12s(self):
        self.assertTrue(xkit._search_early_return(50, 20, 5, 13))
        self.assertFalse(xkit._search_early_return(50, 20, 5, 11))
        self.assertFalse(xkit._search_early_return(50, 20, 4, 13))
        self.assertFalse(xkit._search_early_return(49, 20, 5, 13))

    def test_slow_leg_timeout(self):
        # Hedged deadline (2026-12-18 bailian): slow-leg cutoff
        # 35s -> 25s, plus 4 settled index legs with 2x surplus
        # returns at 15s.
        self.assertTrue(xkit._search_early_return(20, 20, 3, 26))
        self.assertFalse(xkit._search_early_return(19, 20, 3, 26))
        self.assertFalse(xkit._search_early_return(20, 20, 3, 24))
        self.assertTrue(xkit._search_early_return(40, 20, 4, 15))
        self.assertFalse(xkit._search_early_return(40, 20, 4, 14))
        self.assertFalse(xkit._search_early_return(39, 20, 4, 15))

    def test_no_false_trigger_early(self):
        self.assertFalse(xkit._search_early_return(10, 20, 6, 3))

    def test_surplus_waits_for_nitter(self):
        # Paired test 2026-12-13: cutting a pending Nitter leg cost
        # 20% of results; rule (b) must not fire while it runs.
        self.assertFalse(xkit._search_early_return(
            50, 20, 5, 13, nitter_done=False))
        self.assertTrue(xkit._search_early_return(
            50, 20, 5, 13, nitter_done=True))


class TorAutoprobeTest(unittest.TestCase):
    def setUp(self):
        xkit._TOR_AUTOPROBE_CACHE = None

    def tearDown(self):
        xkit._TOR_AUTOPROBE_CACHE = None

    def fake_curl_ok(self, cmd, **kw):
        return types.SimpleNamespace(returncode=0, stdout=b"body\n200")

    def test_direct_fail_tor_reachable_retries_and_notes(self):
        err = io.StringIO()
        with mock.patch.object(xkit, "_fetch_via_child",
                               side_effect=OSError("direct down")), \
             mock.patch.object(xkit, "TOR_PROXY", ""), \
             mock.patch.object(xkit, "_tor_autoprobe",
                               return_value="127.0.0.1:9050"), \
             mock.patch.object(xkit.subprocess, "run",
                               side_effect=self.fake_curl_ok), \
             contextlib.redirect_stderr(err):
            code, body = xkit.http_get("https://example.com/x")
        self.assertEqual((code, body), (200, b"body"))
        self.assertIn("retried via Tor (auto-detected", err.getvalue())

    def test_no_tor_reraises_direct_error(self):
        with mock.patch.object(xkit, "_fetch_via_child",
                               side_effect=OSError("direct down")), \
             mock.patch.object(xkit, "TOR_PROXY", ""), \
             mock.patch.object(xkit, "_tor_autoprobe", return_value=""):
            with self.assertRaises(OSError) as cm:
                xkit.http_get("https://example.com/x")
        self.assertEqual(str(cm.exception), "direct down")

    def test_autoprobe_disabled_by_env(self):
        with mock.patch.dict(os.environ, {"XKIT_TOR_AUTOPROBE": "0"}):
            self.assertEqual(xkit._tor_autoprobe(), "")

    def test_direct_success_no_probe_no_note(self):
        err = io.StringIO()
        with mock.patch.object(xkit, "_fetch_via_child",
                               return_value=(200, b"ok")), \
             mock.patch.object(xkit, "_tor_autoprobe") as probe, \
             contextlib.redirect_stderr(err):
            code, body = xkit.http_get("https://example.com/x")
        self.assertEqual((code, body), (200, b"ok"))
        probe.assert_not_called()
        self.assertEqual(err.getvalue(), "")

    def test_tor_retry_failure_reraises_direct(self):
        def curl_fail(cmd, **kw):
            return types.SimpleNamespace(returncode=7, stdout=b"\n000")
        with mock.patch.object(xkit, "_fetch_via_child",
                               side_effect=OSError("direct down")), \
             mock.patch.object(xkit, "TOR_PROXY", ""), \
             mock.patch.object(xkit, "_tor_autoprobe",
                               return_value="127.0.0.1:9050"), \
             mock.patch.object(xkit.subprocess, "run",
                               side_effect=curl_fail):
            with self.assertRaises(OSError) as cm:
                xkit.http_get("https://example.com/x")
        self.assertEqual(str(cm.exception), "direct down")


class HotHeaderTest(unittest.TestCase):
    def test_header_showing_of_total(self):
        items = [{"title": f"t{i}", "url": f"https://example.com/{i}"}
                 for i in range(30)]
        args = types.SimpleNamespace(platform="weibo", count=10)
        buf = io.StringIO()
        with mock.patch.object(xkit, "http_json",
                               return_value={"items": items}), \
             contextlib.redirect_stdout(buf):
            xkit.cmd_hot(args)
        lines = buf.getvalue().splitlines()
        self.assertIn("(showing 10 of 30)", lines[0])
        self.assertEqual(sum(1 for l in lines if l[:3].strip().rstrip(".").isdigit()), 10)


if __name__ == "__main__":
    unittest.main()

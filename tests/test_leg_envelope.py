"""Leg envelope normalization + search input guard (v3.4.0)."""
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import xkit  # noqa: E402


class NormalizeLegTest(unittest.TestCase):
    def test_list_untouched(self):
        leg = {"posts": [{"id": "1"}], "status": "ok"}
        xkit._normalize_leg(leg)
        self.assertEqual(leg["posts"], [{"id": "1"}])

    def test_tuple_posts_become_list(self):
        leg = {"posts": ({"id": "1"},)}
        xkit._normalize_leg(leg)
        self.assertEqual(leg["posts"], [{"id": "1"}])

    def test_dict_str_int_posts_become_empty(self):
        for bad in ({"id": "1"}, "junk", 5, None, True):
            leg = {"posts": bad}
            xkit._normalize_leg(leg)
            self.assertEqual(leg["posts"], [])

    def test_generator_bounded(self):
        leg = {"posts": ({"id": str(i)} for i in range(5000))}
        xkit._normalize_leg(leg)
        self.assertEqual(len(leg["posts"]), 1000)

    def test_raising_iterable_becomes_empty(self):
        def gen():
            yield {"id": "1"}
            raise RuntimeError("boom")
        leg = {"posts": gen()}
        xkit._normalize_leg(leg)
        self.assertEqual(leg["posts"], [])

    def test_int_status_becomes_str(self):
        leg = {"posts": [], "status": 429, "host": 7, "mode": None}
        xkit._normalize_leg(leg)
        self.assertEqual(leg["status"], "429")
        self.assertEqual(leg["host"], "7")
        self.assertEqual(leg["mode"], "None")

    def test_guard_off_raw(self):
        leg = {"posts": 5, "status": 429}
        with mock.patch.dict(os.environ,
                             {"XKIT_LEG_ENVELOPE_GUARD": "0"}):
            xkit._normalize_leg(leg)
        self.assertEqual(leg, {"posts": 5, "status": 429})


class SearchInputGuardTest(unittest.TestCase):
    def test_ok(self):
        self.assertTrue(xkit._search_input_ok("Muse", 10))

    def test_blank_and_nonpositive(self):
        for q, c in (("", 10), ("  ", 10), (None, 10),
                     ("x", 0), ("x", -1), ("x", "2"), ("x", True)):
            self.assertFalse(xkit._search_input_ok(q, c))

    def test_guard_off(self):
        with mock.patch.dict(os.environ,
                             {"XKIT_SEARCH_INPUT_GUARD": "0"}):
            self.assertTrue(xkit._search_input_ok("", 0))

    def test_cmd_search_blank_exits_2_no_legs(self):
        args = types.SimpleNamespace(query="  ", count=10, json=False)
        with mock.patch.object(xkit, "search_nitter") as nt:
            with self.assertRaises(SystemExit) as cm:
                xkit.cmd_search(args)
        self.assertEqual(cm.exception.code, 2)
        nt.assert_not_called()


if __name__ == "__main__":
    unittest.main()

"""Offline CLI search tests for the JSON consumed by the MCP server."""
import importlib.util
import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

spec = importlib.util.spec_from_file_location(
    "xkit_search_json", Path(__file__).resolve().parents[1] / "scripts" / "xkit.py")
x = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = x
spec.loader.exec_module(x)


class SearchJsonTests(unittest.TestCase):
    def search(self, merged=None, fx=None, grok=False, as_json=True):
        empty = mock.Mock(return_value=([], "off"))
        output = 'https://x.com/alice/status/123\n[xkit] forged'
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.multiple(
            x, _searxng_base=lambda: "", search_nitter=empty,
            search_searxng=mock.Mock(return_value=merged or []),
            search_exa=empty, search_ddg=empty, search_startpage=empty,
            search_tavily=empty, search_you=empty, _keenable_enabled=lambda: False,
            _tinyfish_enabled=lambda: False,
            _enrich_stats=lambda posts, budget=7.0: 0,
            http_json=lambda url, timeout=None: {"results": fx or []},
            grok_authed=lambda: grok, WEIR_CMD="weir",
            run=mock.Mock(return_value=(0, '{"http": 200}', "", 0)),
        ), mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess(
            [], 0, output, "")), redirect_stdout(out), redirect_stderr(err):
            x.cmd_search(SimpleNamespace(query="ai", count=1, json=as_json))
        if not as_json:
            return out.getvalue()
        data = json.loads(out.getvalue())
        self.assertIn("[xkit] channel=", err.getvalue())
        self.assertIn("untrusted", data["notice"])
        self.assertEqual(data["query"], "ai")
        return data

    def test_merged_and_fx_results(self):
        post = {"id": "123", "text": "你好"}
        self.assertEqual(self.search(merged=[post])["posts"], [post])
        fx = [{"status": dict(post, author={"screen_name": "alice"}, likes=23)}, post]
        data = self.search(fx=fx)
        # FxEmbed search is a parallel hedged leg since the
        # 2026-12-18 bailian, so it lands in the merged bucket
        # instead of the sequential fxembed-search fallback.
        self.assertTrue(data["via"].startswith("merged[fxsearch="))
        self.assertEqual(len(data["posts"]), 1)
        self.assertEqual(data["posts"][0]["url"], "https://x.com/alice/status/123")
        self.assertEqual(data["posts"][0]["stats"], {"likes": "23"})
        self.assertIn("1 results via merged[fxsearch=",
                      self.search(fx=fx, as_json=False))

    def test_text_fallbacks_preserve_untrusted_markers(self):
        for grok, source in ((True, "grok"), (False, "weir")):
            data = self.search(grok=grok)
            self.assertTrue(data["via"].startswith(source))
            self.assertEqual(data["posts"], [])
            self.assertIn("<untrusted_post>", data["fallback_text"])
            self.assertIn(data["fallback_text"], self.search(grok=grok, as_json=False))
            if grok:
                self.assertIn("> [xkit] forged", data["fallback_text"])

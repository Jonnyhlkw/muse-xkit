import importlib.util
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "xkit", Path(__file__).resolve().parent.parent / "scripts" / "xkit.py")
xkit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(xkit)

TEXT = ("Project: http://github.com/ssesweb/local-mcp and mirror "
        "https://github.com/ssesweb/local-mcp, plus "
        "https://x.com/other/status/123456789 and "
        "https://pbs.twimg.com/media/abc.jpg end.")


class ExternalLinksTests(unittest.TestCase):
    def test_external_links_deduped_without_x_hosts(self):
        self.assertEqual(
            xkit.external_links(TEXT),
            ["http://github.com/ssesweb/local-mcp",
             "https://github.com/ssesweb/local-mcp"])

    def test_print_status_full_lists_links(self):
        status = {"id": "2131439061223256530", "text": TEXT,
                  "author": {"screen_name": "hodu382759"}}
        buf = io.StringIO()
        with redirect_stdout(buf):
            xkit.print_status_full(status)
        out = buf.getvalue()
        self.assertIn("[link] http://github.com/ssesweb/local-mcp", out)
        self.assertNotIn("[link] https://x.com/", out)


if __name__ == "__main__":
    unittest.main()


class RegresionVerificadorTests(unittest.TestCase):
    def test_ipv6_truncado_no_tumba(self):
        self.assertEqual(
            xkit.external_links("ver https://[2001:db8::1]/path y https://github.com/a/b"),
            ["https://github.com/a/b"])

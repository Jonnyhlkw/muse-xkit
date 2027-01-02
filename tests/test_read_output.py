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


class ExternalLinksPrivacyTests(unittest.TestCase):
    def test_internal_hosts_dropped(self):
        text = ("a http://127.0.0.1/admin b http://192.168.1.1/router "
                "c http://10.0.0.5/x d http://localhost:8080/x "
                "e http://nas.local/x f http://intranet/x "
                "g https://github.com/a/b")
        self.assertEqual(xkit.external_links(text),
                         ["https://github.com/a/b"])

    def test_ipv6_embedded_private_hosts_dropped(self):
        text = ("a http://[::127.0.0.1]/admin "
                "b http://[64:ff9b::a9fe:a9fe]/latest/meta-data/ "
                "c http://[::ffff:0:10.0.0.5]/x "
                "d https://github.com/a/b")
        self.assertEqual(xkit.external_links(text),
                         ["https://github.com/a/b"])

    def test_credentials_and_sensitive_params_stripped(self):
        text = ("https://user:hunter2@example.com/path?token=abc123"
                "&page=2&api_key=xyz#access_token=frag")
        self.assertEqual(xkit.external_links(text),
                         ["https://example.com/path?page=2"])

    def test_compound_sensitive_params_stripped(self):
        text = ("https://example.com/path?auth_token=a&client_secret=b"
                "&api-key=c&session_id=d&ok=1")
        self.assertEqual(xkit.external_links(text),
                         ["https://example.com/path?ok=1"])

    def test_semicolon_separated_sensitive_params_stripped(self):
        text = "https://example.com/path?a=1;token=secret&ok=2"
        self.assertEqual(xkit.external_links(text),
                         ["https://example.com/path?a=1&ok=2"])
        encoded = "https://example.com/?q=a%3Bb&ok=1"
        self.assertEqual(xkit.external_links(encoded), [encoded])

    def test_similar_harmless_params_kept(self):
        text = "https://example.com/?monkey=banana&author=bob&tokenizer=x"
        self.assertEqual(xkit.external_links(text), [text])

    def test_zero_cap_returns_no_links(self):
        self.assertEqual(xkit.external_links(TEXT, cap=0), [])

    def test_normal_link_unchanged(self):
        text = "ver https://example.com:8443/a/b?x=1&y=2 fin"
        self.assertEqual(xkit.external_links(text),
                         ["https://example.com:8443/a/b?x=1&y=2"])


if __name__ == "__main__":
    unittest.main()


class RegresionVerificadorTests(unittest.TestCase):
    def test_ipv6_truncado_no_tumba(self):
        self.assertEqual(
            xkit.external_links("ver https://[2001:db8::1]/path y https://github.com/a/b"),
            ["https://github.com/a/b"])

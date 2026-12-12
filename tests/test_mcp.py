#!/usr/bin/env python3
"""Offline tests for the stdio MCP server (mcp/server.py).

Spawns the real server and speaks JSON-RPC; the only tool call made is
one that fails argument parsing inside the CLI, so no network is used.
Run:  python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "mcp", "server.py")


class McpProtocolTests(unittest.TestCase):
    def rpc(self, messages):
        payload = "".join(json.dumps(m) + "\n" for m in messages)
        p = subprocess.run([sys.executable, SERVER], input=payload,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return [json.loads(line) for line in p.stdout.splitlines() if line.strip()]

    def test_initialize_list_ping_unknown(self):
        resps = self.rpc([
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                        "clientInfo": {"name": "test", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "ping"},
            {"jsonrpc": "2.0", "id": 4, "method": "no/such"},
        ])
        self.assertEqual(len(resps), 4)  # notification gets no reply
        self.assertEqual(resps[0]["result"]["serverInfo"]["name"], "muse-xkit")
        tools = resps[1]["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertTrue({"xkit_status", "xkit_read", "xkit_comments",
                         "xkit_scrape", "xkit_search", "xkit_trends",
                         "xkit_hot", "xkit_watch", "xkit_user",
                         "xkit_followers", "xkit_following",
                         "xkit_batch"} <= names)
        for t in tools:
            self.assertEqual(t["inputSchema"]["type"], "object")
        self.assertEqual(resps[2]["result"], {})
        self.assertEqual(resps[3]["error"]["code"], -32601)

    def test_call_bad_url_is_error_not_crash(self):
        resps = self.rpc([
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "xkit_read",
                        "arguments": {"url": "not-a-link"}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "xkit_nope", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "xkit_search", "arguments": {}}},
        ])
        self.assertTrue(resps[0]["result"]["isError"])
        self.assertIn("could not parse", resps[0]["result"]["content"][0]["text"])
        self.assertTrue(resps[1]["result"]["isError"])
        self.assertTrue(resps[2]["result"]["isError"])  # missing query


if __name__ == "__main__":
    unittest.main()

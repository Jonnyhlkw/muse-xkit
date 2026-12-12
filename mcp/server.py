#!/usr/bin/env python3
"""muse-xkit MCP server — stdio JSON-RPC, Python stdlib only.

Wraps scripts/xkit.py as MCP tools so Claude Code / Codex / Cursor and
other MCP clients can read X without an API key or account cookies.
Each tool shells out to the CLI (no shell, argv list), so every CLI
safety property carries over: read-only, untrusted-post wrapping,
SSRF guards, channel/elapsed markers.

Protocol: MCP over stdio, newline-delimited JSON-RPC 2.0
(Content-Length framing is also accepted on input).
No third-party dependencies: python3 mcp/server.py
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
XKIT = os.path.join(ROOT, "scripts", "xkit.py")
VERSION = "2.7.0"
MAX_OUTPUT = 100_000  # chars returned to the client per tool call

# name -> (description, inputSchema properties, required, argv builder, timeout)
def _clamp(value, lo, hi, default):
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return default


def _str(value):
    return value if isinstance(value, str) else ""


TOOLS = {
    "xkit_status": (
        "Probe every xkit channel and return the health matrix.",
        {}, [],
        lambda a: (["status"], None), 300),
    "xkit_read": (
        "Read one X post in full (text, engagement, media, external "
        "links listed separately) from its URL or numeric id.",
        {"url": {"type": "string", "description": "x.com post URL or tweet id"}},
        ["url"],
        lambda a: (["read", _str(a.get("url"))], None), 120),
    "xkit_comments": (
        "Read a post's thread and replies (cursor paging).",
        {"url": {"type": "string"},
         "count": {"type": "integer", "description": "max replies (default 20)"},
         "pages": {"type": "integer", "description": "max pages (default 5)"}},
        ["url"],
        lambda a: (["comments", _str(a.get("url")),
                    "--count", str(_clamp(a.get("count"), 1, 200, 20)),
                    "--pages", str(_clamp(a.get("pages"), 1, 20, 5))], None), 240),
    "xkit_scrape": (
        "Scrape an account's recent posts (timeline) by handle.",
        {"handle": {"type": "string"},
         "count": {"type": "integer", "description": "max posts (default 20)"},
         "include_replies": {"type": "boolean"}},
        ["handle"],
        lambda a: (["scrape", _str(a.get("handle")),
                    "--count", str(_clamp(a.get("count"), 1, 200, 20))]
                   + (["--include-replies"] if a.get("include_replies") else []),
                   None), 300),
    "xkit_search": (
        "Search X by keyword across seven free legs in parallel, merged "
        "and deduped (Chinese queries get the zh recall/heat treatment).",
        {"query": {"type": "string"},
         "count": {"type": "integer", "description": "target result count (default 10)"}},
        ["query"],
        lambda a: (["search", _str(a.get("query")),
                    "--count", str(_clamp(a.get("count"), 1, 50, 10))], None), 300),
    "xkit_trends": (
        "X trending topics with volumes and rank deltas; region is a "
        "trends24 slug like 'japan' (empty = worldwide).",
        {"region": {"type": "string"},
         "count": {"type": "integer", "description": "max trends (default 20)"}},
        [],
        lambda a: (["trends", "--count", str(_clamp(a.get("count"), 1, 50, 20))]
                   + (["--region", _str(a.get("region"))]
                      if _str(a.get("region")) else []), None), 180),
    "xkit_hot": (
        "Chinese-platform hot list (weibo/zhihu/bilibili-hot-search/"
        "douyin/toutiao/baidu).",
        {"platform": {"type": "string"},
         "count": {"type": "integer", "description": "max items (default 20)"}},
        [],
        lambda a: (["hot", _str(a.get("platform")) or "weibo",
                    "--count", str(_clamp(a.get("count"), 1, 50, 20))], None), 120),
    "xkit_watch": (
        "Keyword velocity: post volume + engagement per keyword vs the "
        "rolling baseline (new/RISING/steady/falling).",
        {"keywords": {"type": "array", "items": {"type": "string"}},
         "count": {"type": "integer"}},
        ["keywords"],
        lambda a: (["watch"]
                   + [k for k in (a.get("keywords") or [])
                      if isinstance(k, str) and k.strip()][:10]
                   + ["--count", str(_clamp(a.get("count"), 1, 50, 20))], None), 600),
    "xkit_user": (
        "Account profile: name, bio, follower/following/post counts, "
        "joined date, verification.",
        {"handle": {"type": "string"}}, ["handle"],
        lambda a: (["user", _str(a.get("handle"))], None), 120),
    "xkit_followers": (
        "List an account's followers (upstream FxEmbed profile endpoint; "
        "fails loud with a fallback hint when upstream has no data).",
        {"handle": {"type": "string"},
         "count": {"type": "integer", "description": "max users (default 20)"}},
        ["handle"],
        lambda a: (["followers", _str(a.get("handle")),
                    "--count", str(_clamp(a.get("count"), 1, 200, 20))], None), 240),
    "xkit_following": (
        "List accounts a user follows (same upstream caveat as followers).",
        {"handle": {"type": "string"},
         "count": {"type": "integer", "description": "max users (default 20)"}},
        ["handle"],
        lambda a: (["following", _str(a.get("handle")),
                    "--count", str(_clamp(a.get("count"), 1, 200, 20))], None), 240),
    "xkit_batch": (
        "Read many post links in one call (sequential, rate-limited, "
        "one failure never stops the rest).",
        {"urls": {"type": "array", "items": {"type": "string"}},
         "delay": {"type": "number", "description": "seconds between reads (default 0.5)"}},
        ["urls"],
        lambda a: (["batch", "-", "--delay",
                    str(max(0.0, min(10.0, float(a.get("delay") or 0.5))))],
                   "\n".join(u for u in (a.get("urls") or [])
                             if isinstance(u, str))[:50_000]), 900),
}


def tool_list():
    out = []
    for name, (desc, props, required, _build, _timeout) in TOOLS.items():
        out.append({
            "name": name,
            "description": desc,
            "inputSchema": {"type": "object", "properties": props,
                            "required": required},
        })
    return out


def call_tool(name, args):
    """Returns (text, is_error). Never raises."""
    spec = TOOLS.get(name)
    if spec is None:
        return f"unknown tool: {name}", True
    if not isinstance(args, dict):
        args = {}
    _desc, _props, required, build, timeout = spec
    for field in required:
        if not args.get(field):
            return f"missing required argument: {field}", True
    try:
        argv, stdin_text = build(args)
    except Exception as e:
        return f"bad arguments: {e}", True
    try:
        p = subprocess.run([sys.executable, XKIT] + argv,
                           input=stdin_text, capture_output=True, text=True,
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        return f"xkit {argv[0]} timed out after {timeout}s", True
    except Exception as e:
        return f"failed to run xkit: {e}", True
    text = p.stdout or ""
    if p.returncode != 0 and p.stderr:
        text += ("\n" if text else "") + "[stderr]\n" + p.stderr
    if len(text) > MAX_OUTPUT:
        text = text[:MAX_OUTPUT] + "\n[output truncated]"
    return text.strip() or f"(no output, exit {p.returncode})", p.returncode != 0


def handle(msg):
    """One JSON-RPC message -> response dict or None (notification)."""
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "invalid request"}}
    method = msg.get("method", "")
    mid = msg.get("id")
    params = msg.get("params") or {}
    if mid is None:  # notification, e.g. notifications/initialized
        return None
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": params.get("protocolVersion") or "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "muse-xkit", "version": VERSION}}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": tool_list()}}
    if method == "tools/call":
        text, is_error = call_tool(params.get("name", ""),
                                   params.get("arguments") or {})
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "content": [{"type": "text", "text": text}],
            "isError": is_error}}
    return {"jsonrpc": "2.0", "id": mid,
            "error": {"code": -32601, "message": f"method not found: {method}"}}


def read_message(stream):
    """Read one message: newline-delimited JSON, or Content-Length framed."""
    line = stream.readline()
    if not line:
        return None
    line = line.strip()
    if not line:
        return read_message(stream)
    if line.lower().startswith(b"content-length:"):
        length = int(line.split(b":", 1)[1])
        while True:  # skip remaining headers
            header = stream.readline()
            if not header or header in (b"\r\n", b"\n"):
                break
        return stream.read(length)
    return line


def main():
    stream = sys.stdin.buffer
    while True:
        raw = read_message(stream)
        if raw is None:
            break
        try:
            msg = json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            resp = {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32700, "message": "parse error"}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()

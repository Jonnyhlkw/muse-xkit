#!/usr/bin/env python3
"""muse-xkit — free, login-free X (Twitter) toolkit for Muse & AI agents.

Four capabilities, each with a fixed primary channel + fallback chain:

  read      FxEmbed status (v2 -> v1) -> optional syndication helper
            -> [fallback: read the page in a live browser]
  comments  FxEmbed /2/conversation (cursor paging, full reply list)
  scrape    FxEmbed /2/profile/<h>/statuses?with_replies=1 (cursor paging)
            -> optional RSSHub /twitter/user/<h> -> fail loud
  search    Nitter public instances (free, no login) -> optional local
            SearXNG site:x.com (free, index-based) -> FxEmbed /2/search
            -> optional Grok CLI x_search -> optional Weir x-search
            -> [fallback: web search with site:x.com]

  status    probe every channel and print the health matrix

Design rules:
- No X account, no cookies, no X API key. Public/unauthenticated
  channels only; read-only (never post, like, follow, or DM).
- Sequential requests; a channel fails once, then the chain moves on
  (no retry loops). Every run ends with a
  `[xkit] channel=... elapsed=...` line naming the channel that
  actually produced the output.
- Optional channels are off unless configured (see environment
  variables below). Free channels always run first.

Environment variables (all optional):
  XKIT_RSSHUB_URL     RSSHub base URL, e.g. http://127.0.0.1:1200
                      (enables the RSSHub scrape fallback)
  XKIT_SEARXNG_URL    SearXNG base URL with JSON output enabled,
                      e.g. http://127.0.0.1:8888 (enables SearXNG search)
  XKIT_TOR_PROXY      SOCKS5 proxy for one retry when a direct fetch
                      fails, e.g. 127.0.0.1:9050
  XKIT_WEIR_CMD       Path to a Weir CLI compatible with
                      `x-search --query Q --max N` / `whoami`
                      (paid credits; bring your own)
  XKIT_SYNDICATION_CMD  Path to a syndication reader invoked as
                      `<cmd> <url-or-id>` for the read fallback
  XKIT_NITTER_HOSTS   Comma-separated Nitter instance hostnames,
                      overriding the built-in rotation list
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

FX2 = "https://api.fxtwitter.com/2"
FX1 = "https://api.fxtwitter.com"
RSSHUB = os.environ.get("XKIT_RSSHUB_URL", "").rstrip("/")
SEARXNG_URL = os.environ.get("XKIT_SEARXNG_URL", "").rstrip("/")
TOR_PROXY = os.environ.get("XKIT_TOR_PROXY", "")
WEIR_CMD = os.environ.get("XKIT_WEIR_CMD", "")
SYNDICATION_CMD = os.environ.get("XKIT_SYNDICATION_CMD", "")
# Public Nitter instances for no-login X search. Instances flip month to
# month (upstream zedeus/nitter was archived 2026-10-09 after X legal
# letters), so treat any single instance as temporary and keep a rotation.
# Override with XKIT_NITTER_HOSTS.
NITTER_INSTANCES = [
    h.strip() for h in os.environ.get("XKIT_NITTER_HOSTS", "").split(",") if h.strip()
] or [
    "nitter.mie.foundation",
    "nitter.netbub.com",
    "nitter.pp.ua",
    "nitter.tiekoetter.is",
    "nitter.privacyredirect.com",
    "nitter.catsarch.com",
    "nitter.r4fo.com",
    "nitter.jaydenha.uk",
    "nitter.kareem.one",
]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
TWEET_URL_RE = re.compile(r"(?:x|twitter)\.com/([A-Za-z0-9_]{1,20})/status/(\d{1,25})", re.I)


def http_get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=min(timeout, 15)) as r:
            return r.status, r.read()
    except Exception:
        if not TOR_PROXY:
            raise
        # One retry through the configured SOCKS5 proxy (e.g. local Tor),
        # useful when the direct egress path is flaky.
        p = subprocess.run(["curl", "-s", "-m", str(timeout), "--socks5-hostname",
                            TOR_PROXY, "-A", UA, "-w", "\n%{http_code}", url],
                           capture_output=True, timeout=timeout + 10)
        body, _, code = p.stdout.rpartition(b"\n")
        if p.returncode != 0 or not code.strip().isdigit() or int(code) >= 400:
            raise
        return int(code), body


def http_json(url, timeout=30):
    _, raw = http_get(url, timeout)
    return json.loads(raw.decode("utf-8", "replace"))


def run(cmd, timeout=120):
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr, time.time() - t0


def parse_ref(value):
    m = TWEET_URL_RE.search(value.strip())
    if m:
        return m.group(1), m.group(2)
    if re.fullmatch(r"\d{10,25}", value.strip()):
        return None, value.strip()
    return None, None


def status_line(s):
    a = (s.get("author") or {}).get("screen_name") or "?"
    return (f"@{a} ({s.get('id')})  [likes={s.get('likes')} reposts={s.get('reposts')} "
            f"replies={s.get('replies')} bookmarks={s.get('bookmarks')} {s.get('created_at','')}]"
            f"\n    {(s.get('text') or '').replace(chr(10), ' ')}")


def print_status_full(s):
    print(status_line(s))
    if s.get("url"):
        print(f"    {s['url']}")
    media = (s.get("media") or {})
    photos = media.get("photos") or []
    videos = media.get("videos") or []
    for ph in photos:
        print(f"    [photo] {ph.get('url','')}")
    for v in videos:
        print(f"    [video] {v.get('url','')}")
    q = s.get("quote")
    if q:
        print("    quoted:")
        print("    " + status_line(q).replace("\n", "\n    "))


# ---------------- read ----------------

def cmd_read(args):
    t0 = time.time()
    handle, tid = parse_ref(args.url)
    if not tid:
        print(f"error: could not parse a tweet id from: {args.url!r}")
        sys.exit(2)
    # 1) FxEmbed v2 status
    try:
        d = http_json(f"{FX2}/status/{tid}")
        s = d.get("status") or {}
        if s.get("text") is not None:
            print_status_full(s)
            print(f"[xkit] channel=fxembed-v2-status elapsed={time.time()-t0:.1f}s")
            return
    except Exception as e:
        print(f"[xkit] fxembed v2 status failed: {str(e)[:160]}", file=sys.stderr)
    # 2) FxEmbed v1
    try:
        d = http_json(f"{FX1}/status/{tid}")
        s = d.get("tweet") or {}
        if s:
            s = dict(s)
            s.setdefault("author", {"screen_name": (s.get("author") or {}).get("screen_name", handle or "?")})
            print_status_full(s)
            print(f"[xkit] channel=fxembed-v1 elapsed={time.time()-t0:.1f}s")
            return
    except Exception as e:
        print(f"[xkit] fxembed v1 failed: {str(e)[:160]}", file=sys.stderr)
    # 3) Optional syndication helper (bring your own)
    if SYNDICATION_CMD:
        rc, out, err, _ = run([SYNDICATION_CMD, args.url], timeout=180)
        if rc == 0 and out.strip():
            print(out)
            print(f"[xkit] channel=syndication-helper elapsed={time.time()-t0:.1f}s")
            return
        print(f"[xkit] syndication helper failed rc={rc}: {err.strip()[:160]}", file=sys.stderr)
    print("[xkit] all public channels failed; fallback: read the page in a live browser")
    print(f"[xkit] channel=none elapsed={time.time()-t0:.1f}s")
    sys.exit(3)


# ---------------- comments ----------------

def cmd_comments(args):
    t0 = time.time()
    handle, tid = parse_ref(args.url)
    if not tid:
        print(f"error: could not parse a tweet id from: {args.url!r}")
        sys.exit(2)
    replies, root, cursor, pages = [], None, None, 0
    try:
        while len(replies) < args.count and pages < args.pages:
            q = {"count": min(50, args.count - len(replies))}
            if cursor:
                q["cursor"] = cursor
            d = http_json(f"{FX2}/conversation/{tid}?{urllib.parse.urlencode(q)}")
            if root is None:
                root = d.get("status")
                thread = d.get("thread") or []
                if thread:
                    print(f"--- thread ({len(thread)}) ---")
                    for s in thread:
                        print(status_line(s))
                    print()
            batch = d.get("replies") or []
            replies.extend(batch)
            cursor = ((d.get("cursor") or {}).get("bottom"))
            pages += 1
            if not batch or not cursor:
                break
            time.sleep(0.5)
    except Exception as e:
        print(f"[xkit] fxembed conversation failed: {str(e)[:160]}", file=sys.stderr)
    if replies:
        if root:
            print(f"### ROOT POST: {status_line(root)}\n")
        print(f"--- replies ({len(replies[:args.count])} shown, {pages} page(s)) ---")
        for s in replies[:args.count]:
            print(status_line(s))
            print()
        if cursor:
            print("(more replies available; raise --count/--pages)")
        print(f"[xkit] channel=fxembed-conversation elapsed={time.time()-t0:.1f}s")
        return
    print("[xkit] no comments retrieved via public channels; fallback: live browser")
    print(f"[xkit] channel=none elapsed={time.time()-t0:.1f}s")
    sys.exit(3)


# ---------------- scrape ----------------

def scrape_fxembed(handle, count, include_replies):
    posts, cursor = [], None
    while len(posts) < count:
        q = {"count": min(50, count - len(posts) + 10), "with_replies": "1"}
        if cursor:
            q["cursor"] = cursor
        url = f"{FX2}/profile/{handle}/statuses?{urllib.parse.urlencode(q)}"
        try:
            d = http_json(url)
        except urllib.error.HTTPError:
            # FxEmbed statuses throws transient 404s upstream (observed
            # 2026-12-10); one retry, then the caller falls to RSSHub.
            time.sleep(3)
            d = http_json(url)
        batch = d.get("results") or []
        if not batch:
            break
        for s in batch:
            if s.get("type") not in (None, "status"):
                continue
            if not include_replies:
                reply_to = (s.get("replying_to") or {}).get("screen_name")
                if reply_to and reply_to.lower() != handle.lower():
                    continue
            posts.append(s)
        cursor = ((d.get("cursor") or {}).get("bottom"))
        if not cursor:
            break
        time.sleep(0.5)
    return posts[:count]


def scrape_rsshub(handle, count):
    _, raw = http_get(f"{RSSHUB}/twitter/user/{handle}", timeout=30)
    root = ET.fromstring(raw)
    posts = []
    for it in root.findall(".//item")[:count]:
        link = it.findtext("link") or ""
        m = re.search(r"/status/(\d+)", link)
        desc = re.sub(r"<[^>]+>", " ", it.findtext("description") or "")
        posts.append({"id": m.group(1) if m else "", "url": link,
                      "text": re.sub(r"\s+", " ", desc).strip(),
                      "created_at": it.findtext("pubDate") or "",
                      "author": {"screen_name": handle}})
    return posts


def cmd_scrape(args):
    t0 = time.time()
    h = args.handle.lstrip("@")
    posts, channel = [], None
    try:
        posts = scrape_fxembed(h, args.count, args.include_replies)
        if posts:
            channel = "fxembed-statuses(with_replies=1)"
    except Exception as e:
        print(f"[xkit] fxembed statuses failed: {str(e)[:160]}", file=sys.stderr)
    if not posts and RSSHUB:
        try:
            posts = scrape_rsshub(h, args.count)
            if posts:
                channel = "rsshub-twitter-user"
        except Exception as e:
            print(f"[xkit] rsshub failed: {str(e)[:160]}", file=sys.stderr)
    if not posts:
        print(f"[xkit] scrape failed for @{h} on all channels")
        print(f"[xkit] channel=none elapsed={time.time()-t0:.1f}s")
        sys.exit(3)
    if args.json:
        print(json.dumps({"handle": h, "channel": channel, "posts": posts},
                         ensure_ascii=False, indent=2))
    else:
        print(f"@{h}: {len(posts)} posts")
        for s in posts:
            print(status_line(s))
    print(f"[xkit] channel={channel} elapsed={time.time()-t0:.1f}s")


# ---------------- search ----------------

def grok_authed():
    env = dict(os.environ, PATH=os.path.expanduser("~/.grok/bin:") + os.environ.get("PATH", ""))
    try:
        p = subprocess.run(["grok", "models"], capture_output=True, text=True, timeout=30, env=env)
        return "You are logged in with grok.com" in (p.stdout + p.stderr)
    except Exception:
        return False


def _strip_html(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = (s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
          .replace("&quot;", '"').replace("&#39;", "'").replace("&nbsp;", " "))
    return re.sub(r"\s+", " ", s).strip()


def _parse_nitter_search(html_text):
    posts = []
    for chunk in re.split(r'class="timeline-item', html_text)[1:]:
        m_user = re.search(r'data-username="([^"]+)"', chunk)
        m_link = re.search(r'tweet-link" href="/[^"]+/status/(\d+)#m"', chunk)
        m_date = re.search(r'tweet-date"><a[^>]*title="([^"]+)"', chunk)
        m_text = re.search(r'class="tweet-content[^"]*"[^>]*>(.*?)</div>', chunk, re.S)
        if not (m_user and m_link):
            continue
        stats = {}
        for key, icon in (("replies", "icon-comment"), ("reposts", "icon-retweet"),
                          ("likes", "icon-heart"), ("views", "icon-views")):
            m = re.search(icon + r'" title=""></span>([^<]*)</div>', chunk)
            stats[key] = (m.group(1).strip() if m and m.group(1).strip() else "0")
        posts.append({
            "handle": m_user.group(1), "id": m_link.group(1),
            "date": m_date.group(1) if m_date else "",
            "text": _strip_html(m_text.group(1) if m_text else ""),
            "stats": stats,
            "url": f"https://x.com/{m_user.group(1)}/status/{m_link.group(1)}",
        })
    return posts


def _curl_get(url, timeout=25):
    """curl fetch with redirect following; direct first, optional proxy retry.

    Returns (http_code, body_str); code 0 on transport failure.
    """
    attempts = [(None, min(timeout, 20))]
    if TOR_PROXY:
        attempts.append((TOR_PROXY, timeout + 15))
    last = (0, "")
    for proxy, tmo in attempts:
        cmd = ["curl", "-s", "-L", "-m", str(tmo), "-A", UA, "-w", "\n%{http_code}"]
        if proxy:
            cmd += ["--socks5-hostname", proxy]
        cmd.append(url)
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=tmo + 10)
        except Exception:
            continue
        body, _, code = p.stdout.rpartition(b"\n")
        if code.strip().isdigit() and int(code) == 200:
            return 200, body.decode("utf-8", "replace")
        last = (int(code) if code.strip().isdigit() else 0,
                body.decode("utf-8", "replace"))
        if not proxy and last[0] and last[0] < 500 and last[0] != 429:
            return last  # definitive HTTP answer (403 bot wall etc.), no retry
    return last


def search_nitter(query, count):
    """Free no-login X search via public Nitter instances (top results).

    Returns (posts, instance) or ([], None). One try per instance, in order.
    """
    for host in NITTER_INSTANCES:
        url = f"https://{host}/search?f=tweets&q={urllib.parse.quote(query)}"
        code, text = _curl_get(url, timeout=25)
        if code != 200:
            print(f"[xkit] nitter {host}: HTTP {code}", file=sys.stderr)
            continue
        posts = _parse_nitter_search(text)
        if posts:
            return posts[:count], host
        print(f"[xkit] nitter {host}: 200 but no tweets parsed (bot wall or empty)",
              file=sys.stderr)
    return [], None


def search_searxng(query, count):
    """Free X search via a local SearXNG site:x.com (search-engine index).

    Index-based, not realtime. Requires XKIT_SEARXNG_URL pointing at a
    SearXNG instance with JSON output enabled. Returns posts list.
    """
    if not SEARXNG_URL:
        return []
    lang = "zh-CN" if re.search(r"[一-鿿]", query) else "en"
    q = urllib.parse.urlencode({"q": f"site:x.com {query}", "format": "json",
                                "language": lang})
    try:
        d = http_json(f"{SEARXNG_URL}/search?{q}", timeout=60)
    except Exception as e:
        print(f"[xkit] searxng failed: {str(e)[:160]}", file=sys.stderr)
        return []
    posts = []
    for r in d.get("results") or []:
        url = r.get("url") or ""
        host = urllib.parse.urlparse(url).netloc.lower()
        if host not in ("x.com", "twitter.com", "www.x.com", "www.twitter.com"):
            continue
        m = TWEET_URL_RE.search(url)
        posts.append({
            "handle": m.group(1) if m else "",
            "id": m.group(2) if m else "",
            "date": r.get("publishedDate") or "",
            "text": _strip_html(r.get("content") or r.get("title") or ""),
            "stats": {},
            "url": url,
            "engine": r.get("engine") or "",
        })
        if len(posts) >= count:
            break
    return posts


def _print_search_posts(query, posts, via):
    print(f"search '{query}': {len(posts)} results via {via}")
    for p in posts:
        st = p.get("stats") or {}
        stat_s = " ".join(f"{k}={v}" for k, v in st.items())
        head = f"@{p['handle']}" if p.get("handle") else "(x.com page)"
        print(f"{head} ({p.get('id','')})  [{p.get('date','')} {stat_s}]".rstrip())
        if p.get("text"):
            print(f"    {p['text'][:280]}")
        print(f"    {p['url']}")


def cmd_search(args):
    t0 = time.time()
    # Free-first: free no-login channels first; paid pools (Grok/Weir)
    # only as late fallback.
    # 1) Nitter public instances (free, no login; real X top search)
    posts, host = search_nitter(args.query, args.count)
    if posts:
        _print_search_posts(args.query, posts, f"nitter({host})")
        print(f"[xkit] channel=nitter-search({host}) elapsed={time.time()-t0:.1f}s")
        return
    print("[xkit] nitter: no instance returned results", file=sys.stderr)
    # 2) Local SearXNG site:x.com (free, search-engine index; optional)
    posts = search_searxng(args.query, args.count)
    if posts:
        _print_search_posts(args.query, posts, "searxng(site:x.com, index-based)")
        print(f"[xkit] channel=searxng-x-search elapsed={time.time()-t0:.1f}s")
        return
    if SEARXNG_URL:
        print("[xkit] searxng: no x.com results", file=sys.stderr)
    # 3) FxEmbed search (free)
    try:
        d = http_json(f"{FX2}/search?{urllib.parse.urlencode({'q': args.query, 'count': args.count})}")
        res = d.get("results") or []
        if res:
            print(f"search '{args.query}': {len(res)} results")
            for it in res:
                print(status_line(it.get("status") or it))
            print(f"[xkit] channel=fxembed-search elapsed={time.time()-t0:.1f}s")
            return
        print("[xkit] fxembed search: no results (shallow index)", file=sys.stderr)
    except Exception as e:
        print(f"[xkit] fxembed search failed: {str(e)[:160]}", file=sys.stderr)
    # 4) Grok x_search (optional; needs the Grok CLI signed in, spends
    #    your own Grok subscription pool)
    if grok_authed():
        prompt = (
            f"Use X Search (x_search) only, skip web search. Find up to {args.count} "
            f"representative recent X posts about: {args.query}. This is read-only: do not "
            "post, reply, like, repost or follow anything. For each post give date, account, "
            "a short summary and the direct x.com URL. If nothing is found, say so honestly "
            "instead of inventing posts.")
        env = dict(os.environ, PATH=os.path.expanduser("~/.grok/bin:") + os.environ.get("PATH", ""))
        try:
            p = subprocess.run(["grok", "--no-subagents", "--max-turns", "4",
                                "--reasoning-effort", "low", "-p", prompt],
                               capture_output=True, text=True, timeout=120, env=env)
        except subprocess.TimeoutExpired:
            print("[xkit] grok search timed out after 120s", file=sys.stderr)
            p = None
        if p is not None:
            # A signed-in headless session may still lack the x_search tool;
            # treat a no-tool refusal / no x.com URLs as channel failure.
            no_tool = ("x_search" in p.stdout and "x.com/" not in p.stdout)
            if p.returncode == 0 and p.stdout.strip() and not no_tool and "x.com/" in p.stdout:
                print(p.stdout)
                print(f"[xkit] channel=grok-x_search(spends Grok pool) elapsed={time.time()-t0:.1f}s")
                return
            print(f"[xkit] grok search unusable rc={p.returncode}: {(p.stderr or p.stdout).strip()[:160]}",
                  file=sys.stderr)
    # 5) Weir x-search (optional; needs XKIT_WEIR_CMD, spends your credits)
    if WEIR_CMD:
        rc, out, err, _ = run([WEIR_CMD, "x-search", "--query", args.query,
                               "--max", str(args.count)], timeout=90)
        if rc == 0 and '"http": 200' in out:
            print(out)
            print(f"[xkit] channel=weir-x_search(spends Weir credits) elapsed={time.time()-t0:.1f}s")
            return
        note = "quota_exceeded" if "quota_exceeded" in (out + err) else (err or out).strip()[-160:]
        print(f"[xkit] weir unavailable: {note}", file=sys.stderr)
    print("[xkit] all scripted search channels down; fallback: web search with a site:x.com query")
    print(f"[xkit] channel=none elapsed={time.time()-t0:.1f}s")
    sys.exit(3)


# ---------------- status ----------------

def probe(label, fn):
    t0 = time.time()
    try:
        ok, detail = fn()
    except Exception as e:
        ok, detail = False, str(e)[:120]
    print(f"{'OK  ' if ok else 'DOWN'} {label:<28} {detail}  ({time.time()-t0:.1f}s)")
    return ok


def cmd_status(args):
    print("xkit channel health:")
    def fx(path):
        def f():
            code, _ = http_get(f"{FX2}{path}", timeout=20)
            return code == 200, f"HTTP {code}"
        return f
    probe("fxembed-status", fx("/status/20"))
    probe("fxembed-conversation", fx("/conversation/20?count=1"))
    probe("fxembed-statuses", fx("/profile/jack/statuses?count=1&with_replies=1"))
    probe("fxembed-search", fx("/search?q=test&count=1"))
    def nit():
        posts, host = search_nitter("bitcoin", 3)
        return bool(posts), f"{host}: {len(posts)} tweets" if posts else "no instance answered"
    probe("nitter-search", nit)
    if SEARXNG_URL:
        def sx():
            posts = search_searxng("bitcoin", 3)
            return bool(posts), f"{len(posts)} x.com results (index)"
        probe("searxng-x-search", sx)
    else:
        print("SKIP searxng-x-search          XKIT_SEARXNG_URL not set")
    if RSSHUB:
        def rss():
            code, raw = http_get(f"{RSSHUB}/twitter/user/jack", timeout=20)
            n = raw.count(b"<item>")
            return code == 200 and n > 0, f"HTTP {code}, {n} items"
        probe("rsshub-twitter-user", rss)
    else:
        print("SKIP rsshub-twitter-user      XKIT_RSSHUB_URL not set")
    def grok():
        ok = grok_authed()
        return ok, "signed in" if ok else "not signed in / CLI absent (optional channel)"
    probe("grok-x_search", grok)
    if WEIR_CMD:
        def weir():
            rc, out, err, _ = run([WEIR_CMD, "whoami"], timeout=40)
            return ('"http": 200' in out, "whoami 200" if '"http": 200' in out else (err or out)[:100])
        probe("weir-x_search", weir)
    else:
        print("SKIP weir-x_search            XKIT_WEIR_CMD not set (optional channel)")


def main():
    ap = argparse.ArgumentParser(prog="xkit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("read"); p.add_argument("url"); p.add_argument("--media", action="store_true"); p.set_defaults(fn=cmd_read)
    p = sub.add_parser("comments"); p.add_argument("url"); p.add_argument("--count", type=int, default=20); p.add_argument("--pages", type=int, default=5); p.set_defaults(fn=cmd_comments)
    p = sub.add_parser("scrape"); p.add_argument("handle"); p.add_argument("--count", type=int, default=20); p.add_argument("--include-replies", action="store_true"); p.add_argument("--json", action="store_true"); p.set_defaults(fn=cmd_scrape)
    p = sub.add_parser("search"); p.add_argument("query"); p.add_argument("--count", type=int, default=10); p.set_defaults(fn=cmd_search)
    p = sub.add_parser("status"); p.set_defaults(fn=cmd_status)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()

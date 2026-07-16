#!/usr/bin/env python3
"""
Forge Audit — social handle probe.

Instagram and X both return HTTP 200 for missing handles (SPA serves a
generic shell). The agent must read body/meta to detect a dead handle,
not trust the status code.

Usage patterns:
  python3 probe_social.py instagram <handle>
  python3 probe_social.py x <handle>
  python3 probe_social.py linkedin <slug>

This script is read-only and uses urllib with a real User-Agent. For
cases that need JS execution, fall back to browser_navigate from the
agent loop.
"""
from __future__ import annotations
import json
import re
import sys
import urllib.request
import urllib.error

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
)


def fetch(url: str, timeout: int = 12) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, f"ERROR: {type(e).__name__}: {e}"


def probe_instagram(handle: str) -> dict:
    handle = handle.lstrip("@")
    url = f"https://www.instagram.com/{handle}/"
    status, body = fetch(url)
    # SPA serves 200 even for missing. Look for og:description or title.
    og_desc = re.search(r'<meta property="og:description" content="([^"]+)"', body)
    title = re.search(r"<title[^>]*>([^<]+)</title>", body)
    followers = None
    # crude parse: "1,234 Followers" or similar in body
    m = re.search(r'([\d,]+)\s+Followers', body)
    if m:
        followers = m.group(1)
    exists = "Sorry, this page isn't available" not in body and "Page Not Found" not in body
    return {
        "platform": "instagram",
        "handle": handle,
        "url": url,
        "http_status": status,
        "exists_signal": exists,
        "title": title.group(1).strip() if title else None,
        "og_description": og_desc.group(1).strip() if og_desc else None,
        "followers_text": followers,
    }


def probe_x(handle: str) -> dict:
    handle = handle.lstrip("@")
    url = f"https://x.com/{handle}"
    status, body = fetch(url)
    og_desc = re.search(r'<meta property="og:description" content="([^"]+)"', body)
    title = re.search(r"<title[^>]*>([^<]+)</title>", body)
    exists = "This account doesn't exist" not in body and "Account suspended" not in body
    return {
        "platform": "x",
        "handle": handle,
        "url": url,
        "http_status": status,
        "exists_signal": exists,
        "title": title.group(1).strip() if title else None,
        "og_description": og_desc.group(1).strip() if og_desc else None,
    }


def probe_linkedin(slug: str) -> dict:
    """LinkedIn company slug or user vanity."""
    # Try both formats; LinkedIn redirects handle ambiguity server-side.
    results = []
    for path in [f"https://www.linkedin.com/company/{slug}", f"https://www.linkedin.com/in/{slug}"]:
        status, body = fetch(path)
        results.append({"url": path, "http_status": status, "body_len": len(body)})
    return {"platform": "linkedin", "slug": slug, "probes": results}


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: probe_social.py <platform> <handle>")
        print("  platforms: instagram | x | linkedin")
        return 2
    platform, handle = sys.argv[1], sys.argv[2]
    if platform == "instagram":
        result = probe_instagram(handle)
    elif platform in ("x", "twitter"):
        result = probe_x(handle)
    elif platform == "linkedin":
        result = probe_linkedin(handle)
    else:
        print(f"Unknown platform: {platform}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
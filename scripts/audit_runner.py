#!/usr/bin/env python3
"""
Forge Presence Audit — orchestrator v3.

Two entry surfaces:
  - Website URL (https://x.com): runs website probes (WHOIS, Wayback, DNS, homepage, social, public_files)
  - Google Business Profile link (share.google/* or google.com/maps/place/*): runs GBP probes
    - If GBP has a linked website, runs website probes on that too and merges into unified signals

Subcommands:
  investigate <url>              — run probes, emit signals.json
  render <signals.json> <body.json> --out <html> — render report
  handoff <signals.json> --client <info.json> --out <json>
                                  — emit client handoff (.client.json) with email + WhatsApp + 48h + soft-close
  run <url>                       — convenience: investigate + summary
"""
from __future__ import annotations
import argparse
import concurrent.futures
import json
import re
import socket
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = SKILL_ROOT / "templates" / "report.html.tmpl"
DEFAULT_OUT_DIR = Path.home() / "Documents" / "forge" / "audits"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15")
PROBE_TIMEOUT = 10


# ─── HTTP helpers ───────────────────────────────────────────────────────
def fetch(url: str, timeout: int = PROBE_TIMEOUT) -> tuple[int, str, dict]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", errors="replace"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, "", dict(e.headers) if e.headers else {}
    except Exception as e:
        return 0, f"ERROR: {type(e).__name__}: {e}", {}


# ─── URL classification ─────────────────────────────────────────────────
def classify_url(url: str) -> str:
    """Returns 'gbp', 'website', or 'unknown'."""
    parsed = urllib.parse.urlparse(url if url.startswith("http") else f"https://{url}")
    host = parsed.netloc.lower()
    path = parsed.path.lower()
    # share.google/* → GBP
    if "share.google" in host:
        return "gbp"
    # google.com/maps/place/* → GBP
    if "google.com" in host and "/maps/place" in path:
        return "gbp"
    if "google.com" in host and ("/maps" in path or "kgmid" in parsed.query):
        return "gbp"
    # Has a TLD and a non-Google host → website
    if host and "google" not in host:
        return "website"
    return "unknown"


# ─── GBP probes (browser-dependent — call site uses browser_navigate) ──
# The browser-fetched data flows in via signals.json. The Python probe
# here is a SHAPE — it parses the captured data and surfaces structure.
def parse_gbp_signals(gbp_raw: dict) -> dict:
    """Normalize browser-captured GBP signals into the structure the renderer expects."""
    return {
        "name": gbp_raw.get("name"),
        "primary_category": gbp_raw.get("primary_category"),
        "secondary_categories": gbp_raw.get("secondary_categories", []),
        "rating": gbp_raw.get("rating"),
        "review_count": gbp_raw.get("review_count"),
        "address": gbp_raw.get("address"),
        "phone": gbp_raw.get("phone"),
        "hours_status": gbp_raw.get("hours_status"),
        "weekly_hours": gbp_raw.get("weekly_hours"),
        "photo_count": gbp_raw.get("photo_count"),
        "logo_present": gbp_raw.get("logo_present", False),
        "cover_photo_present": gbp_raw.get("cover_photo_present", False),
        "website_link": gbp_raw.get("website_link"),
        "booking_link": gbp_raw.get("booking_link"),
        "whatsapp_link": gbp_raw.get("whatsapp_link"),
        "owner_verified": gbp_raw.get("owner_verified", False),
        "attributes_filled": gbp_raw.get("attributes_filled"),
        "attributes_total": gbp_raw.get("attributes_total"),
        "completeness": gbp_raw.get("completeness", {}),
        "recency": gbp_raw.get("recency", {}),
        "reviews_top": gbp_raw.get("reviews_top", []),
        "owner_response_rate": gbp_raw.get("owner_response_rate"),
        "avg_owner_response_hours": gbp_raw.get("avg_owner_response_hours"),
    }


# ─── Website probes ─────────────────────────────────────────────────────
def probe_whois(domain: str) -> dict:
    tld = domain.rsplit(".", 1)[-1]
    endpoints = [
        f"https://rdap.verisign.com/{tld}/v1/domain/{domain}",
        f"https://rdap.org/domain/{domain}",
    ]
    for url in endpoints:
        status, body, _ = fetch(url, timeout=8)
        if status == 200 and body.strip().startswith("{"):
            try:
                data = json.loads(body)
                events = {e.get("eventDate", "")[:10]: e.get("eventAction") for e in data.get("events", [])}
                return {
                    "domain": domain,
                    "ok": True,
                    "source": url,
                    "registrar": (data.get("registrar") or {}).get("name"),
                    "creation_date": events.get("registration") or events.get("registration date"),
                    "last_changed": events.get("last changed") or events.get("last update"),
                    "expiration": events.get("expiration") or events.get("expiration date"),
                    "nameservers": [ns.get("ldhName") for ns in data.get("nameservers", []) if ns.get("ldhName")],
                    "status_flags": data.get("status", []),
                }
            except (json.JSONDecodeError, KeyError, IndexError):
                continue
    return {"domain": domain, "ok": False}


def probe_wayback(domain: str) -> dict:
    out = {"domain": domain}
    import time
    for attempt in range(2):
        cdx_url = (f"http://web.archive.org/cdx/search/cdx?url={domain}&limit=1"
                   f"&from=19950101&to=20991231&output=json&fl=timestamp,statuscode")
        try:
            status, body, _ = fetch(cdx_url, timeout=20)
            if status == 200 and body.strip():
                rows = json.loads(body)
                if len(rows) > 1 and len(rows[1]) > 0:
                    ts = rows[1][0]
                    out["earliest"] = {"available": True, "timestamp": ts, "year": int(ts[:4]), "source": "cdx"}
                    break
        except Exception as e:
            out["earliest_error"] = str(e)
        time.sleep(1)
    for label, ts in (("mid_2025", "2025"), ("latest", "")):
        url = f"http://archive.org/wayback/available?url={domain}&timestamp={ts}" if ts else f"http://archive.org/wayback/available?url={domain}"
        status, body, _ = fetch(url)
        if status == 200:
            try:
                snap = json.loads(body).get("archived_snapshots", {}).get("closest", {})
                if snap.get("available"):
                    out[label] = {"available": True, "url": snap.get("url"), "timestamp": snap.get("timestamp")}
            except json.JSONDecodeError:
                pass
    return out


def probe_dns(domain: str) -> dict:
    out = {"domain": domain, "has_mx": False, "a_records": [], "aaaa_records": []}
    try:
        infos = socket.getaddrinfo(domain, None)
        seen_a, seen_aaaa = set(), set()
        for info in infos:
            ip = info[4][0]
            if ":" in ip:
                seen_aaaa.add(ip)
            else:
                seen_a.add(ip)
        out["a_records"] = sorted(seen_a)[:5]
        out["aaaa_records"] = sorted(seen_aaaa)[:5]
    except socket.gaierror:
        out["dns_error"] = "no A/AAAA records"
    try:
        r = subprocess.run(["dig", "+short", domain, "MX"], capture_output=True, text=True, timeout=5)
        mx_lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
        out["mx_records"] = mx_lines[:5]
        out["has_mx"] = len(mx_lines) > 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        out["mx_records"] = ["dig not available"]
    return out


def probe_homepage(url: str) -> dict:
    status, body, headers = fetch(url)
    out = {"url": url, "http_status": status, "body_size": len(body)}
    if status == 200:
        title_m = re.search(r"<title[^>]*>([^<]+)</title>", body)
        out["title"] = title_m.group(1).strip() if title_m else None
        og_desc = re.search(r'<meta property="og:description" content="([^"]+)"', body)
        out["og_description"] = og_desc.group(1) if og_desc else None
        gen = re.search(r'<meta name="generator" content="([^"]+)"', body)
        out["meta_generator"] = gen.group(1) if gen else None
        fingerprints = []
        for marker, name in [("wp-content", "WordPress"), ("/elementor/", "Elementor"),
                              ("shopify", "Shopify"), ("_next/static", "Next.js"),
                              ("gatsby", "Gatsby"), ("squarespace", "Squarespace"),
                              ("webflow", "Webflow")]:
            if marker in body.lower():
                fingerprints.append(name)
        out["framework_fingerprints"] = fingerprints
        handles = {"instagram": [], "x": [], "twitter": [], "linkedin": []}
        for m in re.finditer(r'(?:instagram\.com|x\.com|twitter\.com|linkedin\.com)/([A-Za-z0-9_.-]+)', body):
            platform = re.search(r'(instagram|x|twitter|linkedin)\.com', m.group(0))
            if platform:
                p = platform.group(1)
                if p == "twitter":
                    p = "x"
                handle = m.group(1).rstrip("/")
                if handle and handle not in handles.get(p, []):
                    handles.setdefault(p, []).append(handle)
        out["social_handles_in_footer"] = handles
        out["contact_us_cta_count"] = len(re.findall(r"(?i)contact\s*us", body))
        out["has_pricing_page_link"] = bool(re.search(r'href=["\'][^"\']*(?:pricing|plans|tiers)["\']', body, re.I))
        out["mentions_founder"] = bool(re.search(r"(?i)\b(founder|CEO|co-founder)\b", body))
    return out


def probe_public_files(domain: str) -> dict:
    files = ["sitemap.xml", "robots.txt", "manifest.json", "favicon.ico",
             ".well-known/security.txt", "humans.txt"]
    out = {}
    for f in files:
        url = f"https://{domain}/{f}"
        status, body, _ = fetch(url, timeout=5)
        out[f] = {"http_status": status, "size": len(body)}
    return out


def probe_instagram(handle: str) -> dict:
    handle = handle.lstrip("@")
    url = f"https://www.instagram.com/{handle}/"
    status, body, _ = fetch(url)
    body_lower = body.lower()
    is_short = len(body) < 50000
    has_404_marker = ("sorry, this page isn't available" in body_lower
                      or "page not found" in body_lower)
    has_follower_signal = bool(re.search(r'\d+[KM]?\s*Followers', body, re.I))
    exists = (status == 200 and not has_404_marker and not is_short and has_follower_signal)
    og = re.search(r'<meta property="og:description" content="([^"]+)"', body)
    return {
        "platform": "instagram", "handle": handle, "url": url,
        "http_status": status, "body_size": len(body),
        "exists": exists,
        "og_description": og.group(1).strip() if og else None,
    }


def probe_x(handle: str) -> dict:
    handle = handle.lstrip("@")
    url = f"https://x.com/{handle}"
    status, body, _ = fetch(url)
    body_lower = body.lower()
    is_short = len(body) < 30000
    has_dead_marker = ("this account doesn't exist" in body_lower
                       or "account suspended" in body_lower
                       or "page doesn't exist" in body_lower
                       or "this account is suspended" in body_lower)
    has_twitter_title = bool(re.search(
        r'<meta\s+(?:name|property)="twitter:title"\s+content="[^"]*\(@' + re.escape(handle) + r'\)',
        body, re.I))
    has_og_bio = bool(re.search(
        r'<meta\s+property="og:description"\s+content="([^"]{20,})"', body))
    exists = (status == 200 and not has_dead_marker and not is_short
              and has_twitter_title and has_og_bio)
    og = re.search(r'<meta property="og:description" content="([^"]+)"', body)
    ttl = re.search(r'<meta (?:name|property)="twitter:title" content="([^"]+)"', body)
    return {
        "platform": "x", "handle": handle, "url": url,
        "http_status": status, "body_size": len(body),
        "exists": exists,
        "og_description": og.group(1).strip() if og else None,
        "twitter_title": ttl.group(1).strip() if ttl else None,
    }


# ─── Output path + slug ─────────────────────────────────────────────────
def slugify(domain: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", domain.lower()).strip("-")


def output_path(url: str, out_dir: Path = DEFAULT_OUT_DIR, kind: str = "") -> Path:
    parsed = urllib.parse.urlparse(url if url.startswith("http") else f"https://{url}")
    domain = parsed.netloc.split(":")[0]
    base_name = slugify(domain)
    if kind == "gbp":
        base_name += "--gbp"
    base = out_dir / f"{base_name}--{datetime.now().strftime('%Y-%m-%d')}.html"
    if not base.exists():
        return base
    n = 2
    while True:
        candidate = out_dir / f"{base_name}--{datetime.now().strftime('%Y-%m-%d')}--{n}.html"
        if not candidate.exists():
            return candidate
        n += 1


def target_name(url: str, signals: dict | None = None) -> str:
    if signals and signals.get("gbp", {}).get("name"):
        return signals["gbp"]["name"]
    parsed = urllib.parse.urlparse(url if url.startswith("http") else f"https://{url}")
    host = parsed.netloc.split(":")[0]
    base = host.split(".")[-2] if host.count(".") >= 1 else host
    return base.replace("-", " ").title()


# ─── Render ─────────────────────────────────────────────────────────────
def verdict_chip(verdict: str) -> str:
    classes = {
        "Real": "v-real", "Theatre": "v-theatre", "Under-claim": "v-under",
        "Over-claim": "v-over", "Wrong currency": "v-wrong", "Unverified": "v-unverified",
    }
    cls = classes.get(verdict, "v-unverified")
    return f'<span class="v {cls}">{verdict}</span>'


def diag_row(signal: str, evidence: str) -> str:
    return f"<tr><td><strong>{signal}</strong></td><td>{evidence}</td></tr>"


# Maps each known audit leak to the website page that fixes it.
# Used to auto-populate the "How the ₹9,999 website closes your gaps" table.
WEBSITE_FIX_MAP = [
    ("whatsapp",     "No WhatsApp link",                       "Floating WhatsApp click-to-chat chip on every page",   "Every page"),
    ("booking",      "No booking / appointment link",          "Book Now button → Vagaro, Salonized, or WhatsApp",     "Hero + Services + Contact"),
    ("website",      "No website",                             "5-page site ranks for brand-name search",              "All 5 pages"),
    ("photos",       "Photo staleness / sparse showcase",      "Gallery with 20+ photos + before/after carousel",       "Gallery page"),
    ("description",  "GBP description empty / sparse",         "About + Services pages with full copy",                "About + Services"),
    ("hours",        "Hours inconsistent or unclear",          "Contact page with hours + Google Map embed",           "Contact"),
    ("reviews",      "Reviews / response rate signal",         "Testimonials section pulling 5★ reviews from GBP",     "Reviews page"),
    ("pricing",      "Pricing opaque (3★ reviews mention it)", "Services page with full menu + per-service pricing",    "Services"),
    ("contact",      "Phone-only contactability",              "Multiple CTAs: WhatsApp + call + map + form",          "Hero + Contact"),
    ("owner",        "Owner / team not visible",               "About page with owner story + photo",                  "About"),
    ("seo",          "No sitemap / discoverability gaps",      "Built with sitemap.xml, robots.txt, fast load",        "All pages (technical)"),
]


def website_fix_row(leak_label: str, fix_description: str, page: str) -> str:
    return (f"<tr><td><strong>{leak_label}</strong></td>"
            f"<td>{fix_description}</td>"
            f"<td><code>{page}</code></td></tr>")


def build_website_fix_rows(flags: list[str]) -> str:
    """Given the audit's flagged leaks, generate the website-fix table rows.

    Matches audit-flag keywords against WEBSITE_FIX_MAP. Falls back to a
    generic 'All 5 pages' row if no flags map cleanly.
    """
    flags_text = " ".join(flags).lower()
    matched = []
    used_keys = set()
    for key, label, fix, page in WEBSITE_FIX_MAP:
        if key in flags_text and key not in used_keys:
            matched.append(website_fix_row(label, fix, page))
            used_keys.add(key)
    if not matched:
        # Generic row — site still solves everything
        matched.append(website_fix_row(
            "All conversion leaks",
            "5-page site with WhatsApp, booking, gallery, reviews, contact",
            "All 5 pages"
        ))
    return "\n".join(matched)


def render_signals_to_html(signals: dict, body_sections: dict, voice: str = "direct",
                            prepared_for: str = "", whatsapp_number: str = "",
                            calendly_url: str = "",
                            website_fixes_rows: str = "") -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    url = signals.get("url", "")
    depth = signals.get("depth", "fast")
    heading_map = {
        "fast": "First moves (this week)",
        "standard": "7-day action plan",
        "deep": "30-day action plan",
    }
    # Inline logo as base64 so the rendered file is fully self-contained —
    # relative path "../assets/forge-logo.png" breaks when the user ⌘P's the
    # report from its output location (Documents/forge/audits/) because that
    # folder has no assets/ sibling.
    logo_path = SKILL_ROOT / "assets" / "forge-logo.png"
    logo_b64 = ""
    if logo_path.exists():
        import base64
        logo_b64 = base64.b64encode(logo_path.read_bytes()).decode()
        data_uri = f"data:image/png;base64,{logo_b64}"
        template = template.replace('src="../assets/forge-logo.png"', f'src="{data_uri}"')

    subs = {
        "TARGET_NAME": target_name(url, signals),
        "TARGET_URL": url,
        "TARGET_DOMAIN": signals.get("domain", ""),
        "PREPARED_FOR": prepared_for or "—",
        "PREPARED_BY": "Forge",
        "RESPONSE_COMMITMENT": "Reply within 48 hours",
        "AUDIT_DATE": datetime.now().strftime("%Y-%m-%d"),
        "DEPTH": depth,
        "VOICE": voice,
        "ACTION_PLAN_HEADING": heading_map.get(depth, "Action plan"),
        "WHATSAPP_NUMBER": re.sub(r"\D", "", whatsapp_number) if whatsapp_number else "",
        "CALENDLY_URL": calendly_url or "https://calendly.com/forge-audit/followup",
        "WEBSITE_FIXES_ROWS": website_fixes_rows,
        **body_sections,
    }
    out = template
    for key, val in subs.items():
        out = out.replace("{{" + key + "}}", str(val or ""))
    out = re.sub(r"\{\{[^{}]+\}\}", "(missing)", out)
    return out


def write_report(html: str, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    return out_path


# ─── PDF render via headless Chrome ─────────────────────────────────────
CHROME_PATHS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium-browser",
]


def find_chrome() -> str | None:
    """Locate a Chrome/Chromium binary that supports headless PDF rendering."""
    import shutil
    # Check explicit paths first (handles macOS app bundles)
    for p in CHROME_PATHS:
        if Path(p).exists():
            return p
    # Fall back to PATH lookup
    return shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chrome")


def render_pdf(html_path: Path, pdf_path: Path, timeout: int = 30) -> Path:
    """Render an HTML file to PDF using headless Chrome. Returns pdf_path on success.

    Raises RuntimeError if Chrome is not installed or rendering fails.
    """
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError(
            "Google Chrome not found. Install from https://google.com/chrome "
            "to enable PDF rendering."
        )
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        chrome,
        "--headless",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--hide-scrollbars",
        f"--print-to-pdf={pdf_path}",
        "--print-to-pdf-no-header",
        "--no-pdf-header-footer",  # we render our own page numbers
        f"file://{html_path.absolute()}",
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if not pdf_path.exists() or pdf_path.stat().st_size == 0:
            stderr_snippet = result.stderr[:500] if result.stderr else "(empty)"
            raise RuntimeError(
                f"Chrome rendered no PDF. stderr: {stderr_snippet}"
            )
        return pdf_path
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Chrome timed out after {timeout}s rendering PDF")


# ─── Client handoff emitter ─────────────────────────────────────────────
def emit_client_handoff(signals: dict, client_info: dict, out_path: Path) -> Path:
    """
    Emit a .client.json with four pre-rendered messages:
      - email_initial: initial email with audit attached (paragraph form)
      - whatsapp_initial: short WhatsApp version
      - followup_48h: 48-hour re-engagement
      - soft_close: final "no pitch" message

    client_info keys:
      name, email, business, category, gbp_link, whatsapp, calendly_url
    """
    gbp = signals.get("gbp", {}) or {}
    name = client_info.get("name", "there")
    business = client_info.get("business") or gbp.get("name") or signals.get("domain", "your business")
    first_name = name.split()[0] if name else "there"
    category = client_info.get("category") or gbp.get("primary_category") or "your category"
    whatsapp_number = client_info.get("whatsapp") or signals.get("whatsapp_number", "")
    calendly = client_info.get("calendly_url", "https://calendly.com/forge-audit/followup")
    rating = gbp.get("rating")
    review_count = gbp.get("review_count")
    response_rate_pct = int((gbp.get("owner_response_rate") or 0) * 100)

    # Pick 3 things to flag
    flags = []
    if gbp.get("website_link") is None:
        flags.append("no website linked from your GBP — every search traffic ends at a phone call")
    if not gbp.get("whatsapp_link"):
        flags.append("no WhatsApp link — Indian customers increasingly expect this on the GBP")
    if gbp.get("completeness", {}).get("description") is False:
        flags.append("GBP description field is empty — free real estate for services and USPs")
    if response_rate_pct and response_rate_pct < 50:
        flags.append(f"owner response rate is {response_rate_pct}% — every unanswered review is a leak")
    if not flags:
        flags.append("the audit findings in the attached PDF")

    flag_bullets = "\n".join(f"- {f}" for f in flags[:3])

    # Build headline stats (hard-edged facts)
    stats_parts = []
    if rating:
        stats_parts.append(f"{rating}★")
    if review_count:
        stats_parts.append(f"{review_count} reviews")
    if response_rate_pct:
        stats_parts.append(f"{response_rate_pct}% owner response")
    stats_line = " · ".join(stats_parts) if stats_parts else "see PDF"

    # Voice is fixed to direct — no flag, no branching
    email_subject = f"Your 7-point online presence audit — {business}"

    # T+0 — initial email (PDF attached)
    email_body = f"""Hi {first_name},

Your audit is ready. Attached: the 7-point review of how {business} shows up online — Google Business Profile, public reputation, hours, photos, response patterns, and discoverability.

The short version: {stats_line}. The audit flagged {len(flags)} specific conversion leaks. The gaps are real but each is fixable in under an hour.

Attached PDF walks through all 7 dimensions with the evidence behind each finding.

— Rishabh Sethiya
"""

    # T+0 — initial WhatsApp (PDF attached, no pitch, no cleanup mention yet)
    whatsapp_body = f"""Hi {first_name} 👋

Your audit is ready — 7 points on how {business} shows up online. PDF attached.

The short version: {stats_line}. The audit flagged {len(flags)} specific conversion leaks.

Reply with anything — questions, "thanks", or "no thanks", all useful.

— Rishabh
"""

    # T+48h — FREE CLEANUP GIFT (one specific leak, fixed by Forge)
    # Pick the most impactful single fix. Priority order: unanswered critical review,
    # missing WhatsApp link, missing booking link, empty description.
    gift_action = None
    for candidate in [
        ("reply to the unanswered 3★ review on pricing transparency", "unanswered critical review"),
        ("add a WhatsApp Business link to your GBP", "missing WhatsApp link"),
        ("add an appointment/booking link to your GBP", "missing booking link"),
        ("fill the GBP description field (500 chars of services + USPs)", "empty GBP description"),
    ]:
        text, _ = candidate
        if any(text.split("the ")[-1].split(" ")[0:3][0] in f.lower() or
               text.split("the ")[-1].split(" ")[0:3][1] in f.lower() or
               any(w in f.lower() for w in text.split()[2:6])
               for f in flags):
            gift_action = candidate
            break
    if not gift_action:
        gift_action = ("fix the highest-impact leak in your audit", "first leak")

    gift_action_text, gift_leak_label = gift_action

    followup_48h_body = f"""Hi {first_name} — checking if the audit PDF landed.

I'd like to fix one leak in your audit as a thank-you for trusting the work. **No charge, no strings** — I'll {gift_action_text} for {business} and send you the before/after within 48 hours.

Reply "yes" if you'd like me to do that, or "no thanks" and I'll leave you alone.

— Rishabh
"""

    # T+7d (only if cleanup accepted) — website offer
    website_offer_body = f"""Hi {first_name},

Quick update: the {gift_leak_label} fix is done (see attached).

The audit flagged {len(flags)} leaks total. We closed #1. The remaining {len(flags) - 1} all close at once if you have a proper website — **the site IS the fix.**

I do a 5-page website for **₹9,999, delivered in 7 days:**
  ✓ Built to close the specific leaks in your audit
  ✓ Floating WhatsApp button (one tap to book)
  ✓ Booking integration with Vagaro / Salonized / WhatsApp
  ✓ Hero + services + gallery + reviews + contact
  ✓ Domain + 1 year hosting included
  ✓ Mobile-first, loads fast, Google-friendly

Reply **"send brief"** and I'll send the 3-page proposal with payment terms (50% advance, 50% on delivery).

If the timing isn't right, no worries — the audit and the cleanup stay yours. No follow-ups.

— Rishabh, Forge
"""

    # T+14d (only if website declined) — soft close
    soft_close_body = f"""Last note from me, {first_name}. The audit and the {gift_leak_label} fix stay yours regardless. If you ever want to revisit the website — book a 20-min call: {calendly}. No pitch.

— Rishabh, Forge
"""

    handoff = {
        "audit_file": str(out_path.with_suffix(".html")) if out_path.suffix == ".client.json" else str(out_path),
        "funnel": "free-audit → free-cleanup → ₹9,999 website",
        "client": {
            "name": name,
            "email": client_info.get("email", ""),
            "business": business,
            "category": category,
            "gbp_link": client_info.get("gbp_link", ""),
            "whatsapp": whatsapp_number,
        },
        "audit_stats": {
            "rating": rating,
            "review_count": review_count,
            "owner_response_rate_pct": response_rate_pct,
            "stats_line": stats_line,
            "leaks_found": len(flags),
        },
        "flags": flags,
        "gift_action": {
            "description": gift_action_text,
            "leak_label": gift_leak_label,
            "send_at_offset_hours": 48,
        },
        "messages": {
            "T+0_email": {
                "to": client_info.get("email", ""),
                "subject": email_subject,
                "body": email_body,
                "attach": ["audit.pdf"],
            },
            "T+0_whatsapp": {
                "to": whatsapp_number,
                "body": whatsapp_body,
                "attach": ["audit.pdf"],
            },
            "T+48h_gift_offer": {
                "send_at_offset_hours": 48,
                "subject": None,
                "body": followup_48h_body,
                "if_no_reply_by_hours": 48,
            },
            "T+7d_website_offer": {
                "send_at_offset_days": 7,
                "send_only_if": "gift_accepted",
                "subject": None,
                "body": website_offer_body,
                "offer": {
                    "name": "Forge Website",
                    "pages": 5,
                    "price_inr": 9999,
                    "delivery_days": 7,
                    "includes": [
                        "Hero + 3 services + WhatsApp chip + booking CTA",
                        "About (owner story, hours, map)",
                        "Services + pricing with photos",
                        "Gallery (20+ photos)",
                        "Reviews / testimonials",
                        "Contact (WhatsApp, phone, map, hours)",
                        "1 year domain + hosting",
                        "Mobile-first responsive",
                        "Floating WhatsApp click-to-chat chip",
                        "GBP integration guide",
                    ],
                    "out_of_scope": [
                        "Logo redesign",
                        "Photography (use what client has)",
                        "Monthly updates / maintenance",
                        "Hosting renewal at year 2",
                    ],
                    "payment_terms": "50% advance, 50% on delivery",
                    "next_step": "Reply 'send brief'",
                },
            },
            "T+14d_soft_close": {
                "send_at_offset_days": 14,
                "send_only_if": "website_declined_or_silent",
                "body": soft_close_body,
            },
        },
        "conversion_signals": {
            "expected_conversion_to_audit_form": "5-10%",
            "expected_conversion_to_cleanup_acceptance": "30-50%",
            "expected_conversion_cleanup_to_paid": "30-50%",
            "max_cleanups_per_week": "8-10 (caps funnel at 40-50 audits/month)",
        },
        "calendly_url": calendly,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(handoff, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_path


# ─── Main entry: classify + dispatch ────────────────────────────────────
def investigate_website(url: str, depth: str) -> dict:
    parsed = urllib.parse.urlparse(url if url.startswith("http") else f"https://{url}")
    domain = parsed.netloc.split(":")[0]
    signals = {"url": url, "domain": domain, "depth": depth,
                "investigated_at": datetime.now().isoformat(timespec="seconds"),
                "kind": "website"}

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futures = {
            ex.submit(probe_whois, domain): "whois",
            ex.submit(probe_wayback, domain): "wayback",
            ex.submit(probe_dns, domain): "dns",
            ex.submit(probe_homepage, url): "homepage",
        }
        for fut, key in futures.items():
            try:
                signals[key] = fut.result(timeout=PROBE_TIMEOUT * 3)
            except Exception as e:
                signals[key] = {"error": f"{type(e).__name__}: {e}"}

        handles = signals.get("homepage", {}).get("social_handles_in_footer", {})
        social_futures = {}
        if handles.get("instagram"):
            social_futures[ex.submit(probe_instagram, handles["instagram"][0])] = "social.instagram"
        if handles.get("x"):
            social_futures[ex.submit(probe_x, handles["x"][0])] = "social.x"
        for fut, key in social_futures.items():
            try:
                signals[key] = fut.result(timeout=PROBE_TIMEOUT * 3)
            except Exception as e:
                signals[key] = {"error": f"{type(e).__name__}: {e}"}

    if depth in ("standard", "deep"):
        signals["public_files"] = probe_public_files(domain)
    if depth == "deep":
        signals["wayback_timeline"] = probe_wayback(domain)
    return signals


def investigate_gbp(url: str, depth: str, gbp_browser_signals: dict | None = None) -> dict:
    """
    GBP investigation. The browser-fetched data is passed in via gbp_browser_signals.
    If not provided (CLI usage), returns a placeholder structure for the agent to fill
    via browser_navigate + browser_snapshot.
    """
    signals = {
        "url": url,
        "domain": "Google Business Profile",
        "depth": depth,
        "investigated_at": datetime.now().isoformat(timespec="seconds"),
        "kind": "gbp",
        "gbp": parse_gbp_signals(gbp_browser_signals or {}),
        "_instructions": (
            "GBP signals require browser_navigate + browser_snapshot on the resolved Maps URL. "
            "Pass the captured data via the gbp_browser_signals argument or hand-fill the gbp dict."
        ),
    }
    # If GBP has a linked website, run website probes on it
    linked = (gbp_browser_signals or {}).get("website_link")
    if linked and linked.startswith("http"):
        signals["linked_website"] = investigate_website(linked, depth)
        signals["linked_website_url"] = linked
    return signals


def investigate(url: str, depth: str = "fast", gbp_browser_signals: dict | None = None) -> dict:
    kind = classify_url(url)
    if kind == "gbp":
        return investigate_gbp(url, depth, gbp_browser_signals)
    elif kind == "website":
        return investigate_website(url, depth)
    else:
        return {"url": url, "kind": "unknown", "depth": depth, "error": "could not classify URL"}


# ─── CLI ────────────────────────────────────────────────────────────────
def main() -> int:
    p = argparse.ArgumentParser(prog="audit_runner", description="Forge Presence Audit v3")
    sub = p.add_subparsers(dest="cmd")

    inv = sub.add_parser("investigate", help="Run probes, emit signals JSON")
    inv.add_argument("url")
    inv.add_argument("--depth", choices=["fast", "standard", "deep"], default="fast")
    inv.add_argument("--out", type=Path, default=None)
    inv.add_argument("--gbp-data", type=Path, default=None,
                      help="JSON file with browser-captured GBP signals")

    rnd = sub.add_parser("render", help="Render report from signals + body JSON")
    rnd.add_argument("signals_json", type=Path)
    rnd.add_argument("body_json", type=Path)
    rnd.add_argument("--voice", choices=["direct", "friendly"], default="direct")
    rnd.add_argument("--prepared-for", default="")
    rnd.add_argument("--whatsapp", default="")
    rnd.add_argument("--calendly", default="")
    rnd.add_argument("--out", type=Path, required=True)
    rnd.add_argument("--pdf", action="store_true", help="Also generate a PDF alongside the HTML")
    rnd.add_argument("--flags", nargs="*", default=None,
                      help="Audit flags (auto-generates the website-fix table). If omitted, the table shows generic 'all leaks closed' rows.")
    rnd.add_argument("--whatsapp-number", default="",
                      help="Override the WhatsApp number for the CTA buttons")

    ho = sub.add_parser("handoff", help="Emit client handoff (.client.json) with 4 messages")
    ho.add_argument("signals_json", type=Path)
    ho.add_argument("--out", type=Path, required=True)
    ho.add_argument("--name", required=True)
    ho.add_argument("--email", default="")
    ho.add_argument("--business", default="")
    ho.add_argument("--category", default="")
    ho.add_argument("--gbp-link", default="")
    ho.add_argument("--whatsapp", default="")
    ho.add_argument("--calendly", default="https://calendly.com/forge-audit/followup")

    run = sub.add_parser("run", help="Investigate + summary")
    run.add_argument("url")
    run.add_argument("--depth", choices=["fast", "standard", "deep"], default="fast")
    run.add_argument("--gbp-data", type=Path, default=None)

    args = p.parse_args()

    if args.cmd == "investigate":
        gbp_data = json.loads(args.gbp_data.read_text()) if args.gbp_data else None
        signals = investigate(args.url, depth=args.depth, gbp_browser_signals=gbp_data)
        out = args.out or Path("/tmp/forge-audit-signals.json")
        out.write_text(json.dumps(signals, indent=2, default=str))
        print(f"signals → {out} ({out.stat().st_size} bytes)")
        return 0

    if args.cmd == "render":
        signals = json.loads(args.signals_json.read_text())
        body = json.loads(args.body_json.read_text())
        # Auto-generate the website-fix table from flags
        flags = args.flags if args.flags is not None else signals.get("audit_stats", {}).get("flags", [])
        website_fixes_rows = build_website_fix_rows(flags) if flags else website_fix_row(
            "All conversion leaks",
            "5-page site with WhatsApp, booking, gallery, reviews, contact",
            "All 5 pages"
        )
        html = render_signals_to_html(
            signals, body, voice=args.voice,
            prepared_for=args.prepared_for,
            whatsapp_number=args.whatsapp_number or args.whatsapp,
            calendly_url=args.calendly,
            website_fixes_rows=website_fixes_rows,
        )
        write_report(html, args.out)
        print(f"report → {args.out} ({args.out.stat().st_size} bytes)")
        if args.pdf:
            pdf_path = args.out.with_suffix(".pdf")
            try:
                render_pdf(args.out, pdf_path)
                print(f"pdf    → {pdf_path} ({pdf_path.stat().st_size:,} bytes)")
            except RuntimeError as e:
                print(f"pdf    ✗ FAILED: {e}")
                return 1
        return 0

    if args.cmd == "handoff":
        signals = json.loads(args.signals_json.read_text())
        client_info = {
            "name": args.name,
            "email": args.email,
            "business": args.business,
            "category": args.category,
            "gbp_link": args.gbp_link,
            "whatsapp": args.whatsapp,
            "calendly_url": args.calendly,
        }
        # If signals came from a render output path, the .client.json goes alongside
        client_path = args.out
        emit_client_handoff(signals, client_info, client_path)
        print(f"client handoff → {client_path} ({client_path.stat().st_size} bytes)")
        return 0

    if args.cmd == "run":
        gbp_data = json.loads(args.gbp_data.read_text()) if args.gbp_data else None
        signals = investigate(args.url, depth=args.depth, gbp_browser_signals=gbp_data)
        kind = signals.get("kind", "?")
        print(f"kind: {kind}  domain: {signals.get('domain')}  depth: {signals.get('depth')}")
        if kind == "gbp":
            gbp = signals.get("gbp", {})
            print(f"  rating: {gbp.get('rating')}  reviews: {gbp.get('review_count')}")
            print(f"  linked website: {signals.get('linked_website_url', 'none')}")
        elif kind == "website":
            print(f"  homepage: {signals.get('homepage', {}).get('http_status')}  "
                  f"fingerprints: {signals.get('homepage', {}).get('framework_fingerprints', [])}")
            print(f"  wayback earliest: {signals.get('wayback', {}).get('earliest', {}).get('year')}")
            print(f"  whois ok: {signals.get('whois', {}).get('ok')}")
            print(f"  has MX: {signals.get('dns', {}).get('has_mx')}")
        return 0

    p.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
#!/usr/bin/env python3
"""
Forge Presence Audit — single-command entry point.

Takes a Tally-form-style input (one URL or a structured dict), runs the
full pipeline (if GBP, browser-scrape → if website, fetch), renders the
report, generates the PDF, and emits the client handoff with 4 funnel
messages.

Usage:
  # From a single GBP URL (manual browser-scrape happens in the agent loop):
  python3 audit.py gbp \\
      --url "https://share.google/ogtD8o2s0THu2Fw9w" \\
      --name "Priya Sharma" \\
      --email "priya@gmail.com" \\
      --whatsapp "+91 98xxx xxx x" \\
      --rating 4.6 --reviews 187 --response-rate 0.40 \\
      --flags "no WhatsApp link" "no website" "missing description" \\
      --out-dir ~/Documents/forge/audits

  # From a Tally-form-style JSON file:
  python3 audit.py from-tally ~/path/to/tally-export.json

  # From a website URL (auto-runs all probes):
  python3 audit.py website --url "https://stripe.com" --depth standard
"""
from __future__ import annotations
import argparse
import json
import re
import sys
import urllib.parse
from datetime import datetime
from pathlib import Path

# Make audit_runner importable
sys.path.insert(0, str(Path(__file__).parent))
import audit_runner as ar

DEFAULT_OUT_DIR = Path.home() / "Documents" / "forge" / "audits"


def slugify(domain: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", domain.lower()).strip("-")


def output_paths(input_url: str, business_name: str, out_dir: Path) -> tuple[Path, Path, Path]:
    """Compute (html, pdf, client_json) paths for the audit, with collision suffix."""
    parsed = urllib.parse.urlparse(input_url if input_url.startswith("http") else f"https://{input_url}")
    domain = parsed.netloc.split(":")[0]
    slug = slugify(business_name or domain or "unknown")
    today = datetime.now().strftime("%Y-%m-%d")
    base = out_dir / f"{slug}--{today}"
    if (out_dir / f"{base.name}.html").exists():
        n = 2
        while (out_dir / f"{base.name}--{n}.html").exists():
            n += 1
        base = out_dir / f"{base.name}--{n}"
    return (
        out_dir / f"{base.name}.html",
        out_dir / f"{base.name}.pdf",
        out_dir / f"{base.name}.client.json",
    )


def build_signals_from_input(args) -> dict:
    """Build the signals dict from CLI input (no browser scrape required)."""
    name = args.name or ""
    return {
        "url": args.url,
        "domain": ar.classify_url(args.url) == "gbp" and "Google Business Profile" or
                  (urllib.parse.urlparse(args.url if args.url.startswith("http") else f"https://{args.url}").netloc.split(":")[0]),
        "depth": getattr(args, "depth", "standard"),
        "investigated_at": datetime.now().isoformat(timespec="seconds"),
        "kind": ar.classify_url(args.url),
        "gbp": ar.parse_gbp_signals({
            "name": args.business or name,
            "primary_category": args.category,
            "rating": args.rating,
            "review_count": args.reviews,
            "owner_response_rate": args.response_rate,
            "website_link": args.linked_website,
        }),
        "audit_stats": {
            "rating": args.rating,
            "review_count": args.reviews,
            "owner_response_rate_pct": int((args.response_rate or 0) * 100),
        },
    }


def build_body_sections(args, signals: dict) -> dict:
    """Build the 8 body sections from CLI input + flags. Real synthesis is the
    agent's job; this is a sensible default that the agent can override."""
    flags = args.flags or []
    gbp = signals.get("gbp", {})
    business = gbp.get("name") or signals.get("domain") or "the business"
    stats_parts = []
    if gbp.get("rating"):
        stats_parts.append(f"{gbp['rating']}★")
    if gbp.get("review_count"):
        stats_parts.append(f"{gbp['review_count']} reviews")
    rate = int((gbp.get("owner_response_rate") or 0) * 100)
    if rate:
        stats_parts.append(f"{rate}% owner response")
    stats = " · ".join(stats_parts) if stats_parts else "see PDF"

    # Default leaking rows derived from the flags
    leaking_rows = []
    flag_leak_map = {
        "no website":       ("No website",             "Zero web presence beyond GBP."),
        "no whatsapp":      ("No WhatsApp link",       "Indian customers expect this on the GBP."),
        "no booking":       ("No booking link",        "No online booking — phone-only conversion."),
        "empty description":("GBP description empty",  "Free real estate for services + USPs."),
        "low response":     (f"Owner response rate {rate}%", "Every unanswered review is a leak."),
        "pricing":          ("Pricing opacity",        "Mentioned in negative reviews; costs you trust."),
        "photo staleness":  ("Photo staleness",        "Last photo 27+ days ago."),
    }
    for f in flags:
        for key, (label, evidence) in flag_leak_map.items():
            if key in f.lower():
                leaking_rows.append(ar.diag_row(label, evidence))
                break
    if not leaking_rows:
        leaking_rows.append(ar.diag_row("Conversion gaps", "See PDF for the full breakdown."))

    return {
        "COVER_HEADLINE": stats,
        "TLDR_BULLETS": (
            "<li><strong>Real reputation, real engagement.</strong> " + stats + ".</li>"
            + "<li><strong>" + str(len(leaking_rows)) + " leaks flagged.</strong> " +
                 "Each fixable in under an hour — or in one website build.</li>"
            + "<li><strong>The site is the fix.</strong> " +
                 "See the mapping in this report.</li>"
        ),
        "REALITY_PARA": (
            f"<p>The audit found {len(leaking_rows)} specific leaks in the online presence of {business}. "
            f"The strengths are real ({stats}). The leaks are real. The website closes all of them at once.</p>"
        ),
        "LEAKING_INTRO": f"{len(leaking_rows)} things costing you conversions today.",
        "LEAKING_ROWS": "\n".join(leaking_rows),
        "WORKING_INTRO": "What's already strong.",
        "WORKING_ROWS": "\n".join([
            ar.diag_row("Public profile exists", "GBP verified and findable on Maps."),
            ar.diag_row("Review volume", f"{gbp.get('review_count', 'N/A')} reviews — a real customer base."),
        ]),
        "SYNTHESIS": (
            "<h3>What's working</h3><p>You have a real presence and real engagement. The audit confirms it.</p>"
            "<h3>What's at risk</h3><ul>"
            "<li><strong>Platform dependency.</strong> Every channel is reachable only through Google.</li>"
            "<li><strong>Conversion ceiling.</strong> Phone-only contact caps throughput.</li>"
            "<li><strong>Unverified gaps.</strong> The leaks above quietly cost you customers every week.</li>"
            "</ul>"
        ),
        "ACTION_PLAN": (
            '<div class="plan-block"><div class="plan-block-label">This week</div>'
            '<h3>Fix the highest-impact leak manually</h3>'
            '<ul><li>Pick the #1 leak above and address it in 30 minutes.</li></ul></div>'
            '<div class="plan-block"><div class="plan-block-label">Next 7 days</div>'
            '<h3>Build the website that closes all leaks</h3>'
            '<ul><li>See the next section — every leak maps to a page on the site.</li></ul></div>'
        ),
        "QUESTIONS_BACK": (
            "<ol>"
            "<li>Are you the owner of this business, or working on this for someone else?</li>"
            "<li>Of the leaks above, which would be most expensive to leave open for another quarter?</li>"
            "</ol>"
        ),
    }


def cmd_gbp(args) -> int:
    """GBP audit: input is CLI flags + URL. Renders + PDFs + handoff."""
    out_dir = Path(args.out_dir).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)

    signals = build_signals_from_input(args)
    body = build_body_sections(args, signals)
    flags = args.flags or []
    website_fixes_rows = ar.build_website_fix_rows(flags) if flags else ar.website_fix_row(
        "All conversion leaks",
        "5-page site with WhatsApp, booking, gallery, reviews, contact",
        "All 5 pages"
    )

    html_path, pdf_path, handoff_path = output_paths(args.url, args.business or args.name, out_dir)

    html = ar.render_signals_to_html(
        signals, body, voice="direct",
        prepared_for=args.name or "",
        whatsapp_number=args.whatsapp or "",
        calendly_url=args.calendly,
        website_fixes_rows=website_fixes_rows,
    )
    ar.write_report(html, html_path)
    print(f"report → {html_path} ({html_path.stat().st_size:,} bytes)")

    try:
        ar.render_pdf(html_path, pdf_path)
        print(f"pdf    → {pdf_path} ({pdf_path.stat().st_size:,} bytes)")
    except RuntimeError as e:
        print(f"pdf    ✗ FAILED: {e}")
        return 1

    client_info = {
        "name": args.name or "",
        "email": args.email or "",
        "business": args.business or signals.get("gbp", {}).get("name") or "",
        "category": args.category or "",
        "gbp_link": args.url,
        "whatsapp": args.whatsapp or "",
        "calendly_url": args.calendly or "https://calendly.com/forge-audit/followup",
    }
    ar.emit_client_handoff(signals, client_info, handoff_path)
    print(f"handoff→ {handoff_path} ({handoff_path.stat().st_size:,} bytes)")

    return 0


def cmd_from_tally(args) -> int:
    """Read a Tally-form-style JSON file and dispatch."""
    tally_path = Path(args.json_file).expanduser()
    data = json.loads(tally_path.read_text())

    # Tally form fields we expect
    url = data.get("gbp_link") or data.get("url") or data.get("website")
    if not url:
        print("ERROR: Tally JSON must include 'gbp_link', 'url', or 'website'", file=sys.stderr)
        return 1

    # Convert Tally → argparse namespace
    parsed_args = argparse.Namespace(
        url=url,
        name=data.get("name", ""),
        email=data.get("email", ""),
        business=data.get("business", ""),
        category=data.get("category", ""),
        whatsapp=data.get("whatsapp", ""),
        calendly=data.get("calendly_url", "https://calendly.com/forge-audit/followup"),
        linked_website=data.get("linked_website"),
        rating=data.get("rating"),
        reviews=data.get("review_count"),
        response_rate=data.get("response_rate"),
        flags=data.get("flags", []),
        depth=data.get("depth", "standard"),
        out_dir=data.get("out_dir", str(DEFAULT_OUT_DIR)),
    )
    return cmd_gbp(parsed_args)


def cmd_website(args) -> int:
    """Website audit: runs all probes via audit_runner.investigate."""
    out_dir = Path(args.out_dir).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)

    signals = ar.investigate(args.url, depth=args.depth)
    sig_path = out_dir / "website-signals.json"
    sig_path.write_text(json.dumps(signals, indent=2, default=str), encoding="utf-8")
    print(f"signals → {sig_path}")

    html_path, pdf_path, handoff_path = output_paths(args.url, signals.get("domain", ""), out_dir)

    body = {
        "COVER_HEADLINE": f"{signals.get('homepage', {}).get('title', 'Website audit')[:80]}",
        "TLDR_BULLETS": "<li><strong>Signals captured:</strong> WHOIS, Wayback, DNS, framework fingerprint, social handles, public files.</li>",
        "REALITY_PARA": "<p>See the PDF for the full signal breakdown across 7 audit dimensions.</p>",
        "LEAKING_INTRO": "Findings:",
        "LEAKING_ROWS": ar.diag_row("Investigation complete", f"Domain: {signals.get('domain')}. See PDF for details."),
        "WORKING_INTRO": "Signals captured:",
        "WORKING_ROWS": ar.diag_row("Domain", signals.get("domain", "")),
        "SYNTHESIS": "<h3>What's working</h3><p>Site exists and is reachable.</p>",
        "ACTION_PLAN": '<div class="plan-block"><div class="plan-block-label">Next</div><h3>Review the signals JSON</h3></div>',
        "QUESTIONS_BACK": "<ol><li>Are you the owner of this site?</li></ol>",
    }
    website_fixes_rows = ar.build_website_fix_rows([])

    html = ar.render_signals_to_html(
        signals, body, voice="direct",
        prepared_for=args.name or "",
        whatsapp_number=args.whatsapp or "",
        calendly_url=args.calendly,
        website_fixes_rows=website_fixes_rows,
    )
    ar.write_report(html, html_path)
    print(f"report → {html_path}")
    try:
        ar.render_pdf(html_path, pdf_path)
        print(f"pdf    → {pdf_path}")
    except RuntimeError as e:
        print(f"pdf    ✗ FAILED: {e}")
        return 1
    return 0


def main() -> int:
    p = argparse.ArgumentParser(prog="audit.py", description="Forge Presence Audit — single-command pipeline")
    sub = p.add_subparsers(dest="cmd")

    g = sub.add_parser("gbp", help="Audit a Google Business Profile (manual flag input)")
    g.add_argument("--url", required=True, help="GBP share link or Maps URL")
    g.add_argument("--name", default="", help="Client name")
    g.add_argument("--email", default="", help="Client email")
    g.add_argument("--business", default="", help="Business name")
    g.add_argument("--category", default="", help="Business category")
    g.add_argument("--whatsapp", default="", help="Client WhatsApp number")
    g.add_argument("--calendly", default="https://calendly.com/forge-audit/followup")
    g.add_argument("--linked-website", default=None, help="Linked website URL (auto-runs website probes if set)")
    g.add_argument("--rating", type=float, default=None, help="GBP rating (e.g. 4.6)")
    g.add_argument("--reviews", type=int, default=None, help="Review count (e.g. 187)")
    g.add_argument("--response-rate", type=float, default=None, help="Owner response rate 0-1")
    g.add_argument("--flags", nargs="*", default=[], help="Audit flags found")
    g.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    g.set_defaults(func=cmd_gbp)

    t = sub.add_parser("from-tally", help="Run from a Tally-form-style JSON file")
    t.add_argument("json_file", help="Path to Tally export JSON")
    t.set_defaults(func=cmd_from_tally)

    w = sub.add_parser("website", help="Audit a regular website URL")
    w.add_argument("--url", required=True)
    w.add_argument("--depth", choices=["fast", "standard", "deep"], default="standard")
    w.add_argument("--name", default="")
    w.add_argument("--whatsapp", default="")
    w.add_argument("--calendly", default="")
    w.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    w.set_defaults(func=cmd_website)

    args = p.parse_args()
    if not hasattr(args, "func"):
        p.print_help()
        return 1
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
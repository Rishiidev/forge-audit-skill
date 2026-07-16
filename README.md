# Forge Presence Audit skill

A Hermes Agent skill that turns a **Google Business Profile share link** or a **website URL** into a complete audit deliverable:

1. A branded **HTML report** (8 sections, your Forge logo, mobile + print CSS)
2. A **PDF** rendered via headless Chrome (4 pages, WhatsApp-ready, ≤600KB)
3. A `.client.json` with **4 pre-rendered messages** for the funnel:

```
T+0     Audit PDF delivered (free)
T+48h   Free Cleanup Gift — fix one specific leak
T+7d    ₹9,999 Website Offer — 5 pages, 7-day delivery
T+14d   Soft close — no pitch
```

The website offer is positioned as **"the site IS the fix"** — each audit leak maps to a specific page on the ₹9,999 site.

## Quick start

### Natural language (Hermes Agent)

Just paste the Tally form contents:

```
audit
Name: Priya Sharma
Email: priya@gmail.com
Business: De Bella & Beau Hair, Skin & Nail Salon
Category: Hair Salon
GBP: https://share.google/ogtD8o2s0THu2Fw9w
WhatsApp: +91 98xxx xxx x
```

The skill parses, runs the pipeline, lands 3 files in `~/Documents/forge/audits/`.

### Direct CLI

```bash
# GBP audit (manual flags)
python3 scripts/audit.py gbp \
    --url "https://share.google/ogtD8o2s0THu2Fw9w" \
    --name "Priya Sharma" \
    --email "priya@gmail.com" \
    --business "De Bella & Beau" \
    --whatsapp "+91 98xxx xxx x" \
    --rating 4.6 --reviews 187 --response-rate 0.40 \
    --flags "no website" "no whatsapp link" "empty description"

# From Tally JSON export
python3 scripts/audit.py from-tally ~/Downloads/tally-export.json

# Website audit (no GBP)
python3 scripts/audit.py website --url "https://stripe.com" --depth standard
```

## What you get

For each audit, three files land in `~/Documents/forge/audits/`:

| File | Size | Purpose |
|---|---|---|
| `<business>--<date>.html` | ~225KB | The report (self-contained, logo inlined as base64) |
| `<business>--<date>.pdf` | ~580KB | 4 pages, ready to attach to WhatsApp |
| `<business>--<date>.client.json` | ~5KB | 4 funnel messages, auto-personalized |

## What's inside

```
.
├── SKILL.md                  # Skill definition for the agent
├── scripts/
│   ├── audit.py              # Single-command entry point (gbp / from-tally / website)
│   ├── audit_runner.py       # Core engine: probes, render, PDF, handoff
│   └── probe_social.py       # Instagram/X handle existence helper
├── templates/
│   └── report.html.tmpl      # The locked report template
├── assets/
│   └── forge-logo.png        # Your Forge logo
└── references/
    ├── depth-playbooks.md    # Per-depth probe sequences
    ├── voice-deltas.md       # Direct-voice writing examples
    └── redaction-checklist.md # Pre-ship scrub + forwarding checklist
```

## The funnel

```
┌────────────────────────────────────────────────────────────┐
│  T+0       Audit PDF delivered (free)                       │
│  T+48h     Free Cleanup Gift — fix one specific leak        │
│  T+7d      ₹9,999 Website Offer — 5 pages, 7-day delivery  │
│  T+14d     Soft close — no pitch                            │
└────────────────────────────────────────────────────────────┘
```

### ₹9,999 offer (the website)

5 pages, 7-day delivery, mobile-first, floating WhatsApp chip, 1 year hosting:

- **Home** — hero + 3 services + WhatsApp + booking CTA
- **About** — owner story + hours + map
- **Services + Pricing** — full menu with per-service pricing
- **Gallery** — 20+ photos
- **Reviews / Testimonials** — pulled from GBP
- **Contact** — WhatsApp + phone + map + hours

Out of scope (declared in offer): logo redesign, photography, monthly updates, hosting renewal at year 2.

## Requirements

- Python 3.11+
- Google Chrome (for PDF rendering via headless)
- Internet access (for WHOIS, Wayback, DNS, social probes)

## License

Private skill for Rishabh Sethiya / Forge. Not for redistribution.
## Sibling skill: Website builder

The audit **promises** the ₹9,999 website. The sibling skill **[`forge-website`](https://github.com/Rishiidev/forge-website)** **ships** it.

The `.client.json` emitted here carries a `delivery_command` at `messages.T+7d_website_offer.offer.delivery_command` — paste-and-run when the prospect says yes:

```bash
python3 ~/.hermes/skills/forge/website/scripts/build.py \
    --from-client ~/Documents/forge/audits/<business>--<date>.client.json \
    --deploy vercel    # or cloudflare
```

Outputs the 5-page site at `~/Documents/forge/sites/<slug>/`, deploys it to Vercel/Cloudflare, emits a WhatsApp handoff draft. [Full README](website/README.md).

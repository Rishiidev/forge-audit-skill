---
name: forge-audit
description: When the user pastes a URL or Tally-form input with audit intent (e.g. "audit this GBP", "audit bruuhh.com", "here's the form data, run the audit"), run the Forge Presence Audit pipeline: investigate (GBP via browser scrape OR website via parallel HTTP probes) → render branded HTML report → generate PDF via headless Chrome → emit 4-message client handoff (.client.json) for the T+0 → T+48h gift → T+7d website offer → T+14d soft-close funnel. The website offer is the ₹9,999 "Forge Website" 5-page package that closes every leak the audit finds. Output: 3 files at ~/Documents/forge/audits/<business>--<YYYY-MM-DD>.{html,pdf,client.json}.
---

# Forge Presence Audit

A drop-link-and-ship skill that turns one GBP share link or website URL into a complete audit deliverable plus the entire 14-day follow-up sequence.

**Workflow:**

```
Client submits Tally form
        ↓
You paste form data + URL to Hermes
        ↓
Skill runs:
  1. Investigate (browser scrape for GBP, parallel HTTP probes for website)
  2. Render branded HTML report (your Forge logo, prepared by Forge, ₹9,999 website pitch)
  3. Generate PDF via headless Chrome
  4. Emit .client.json with 4 pre-rendered messages for the funnel
        ↓
You get 3 files on disk:
  ~/Documents/forge/audits/<business>--<date>.html     (the report)
  ~/Documents/forge/audits/<business>--<date>.pdf      (3-5 pages, WhatsApp-ready)
  ~/Documents/forge/audits/<business>--<date>.client.json  (4 messages, auto-personalized)
        ↓
T+0     You forward the PDF via WhatsApp + paste the T+0 message
T+48h   Paste the gift-offer message from .client.json
T+7d    Paste the website offer message (only if gift accepted)
T+14d   Paste the soft-close (if declined/silent)
```

## When to invoke

Trigger on:
- "audit this", "audit <url>", "run an audit"
- Pasted Tally-form-style input (name + email + business + GBP link + WhatsApp)
- "check this GBP", "what do you think about <business>"
- `/forge-audit <url>`

Do NOT use for: ongoing product work, code review, anything that isn't a co-founder-style audit of a brand's online presence.

## How to invoke

### Natural language (preferred)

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

### Slash load

```
/forge-audit https://share.google/ogtD8o2s0THu2Fw9w
```

Loads the skill explicitly.

### Direct CLI (no agent)

```bash
python3 ~/.hermes/skills/forge/audit/scripts/audit.py gbp \
    --url "https://share.google/ogtD8o2s0THu2Fw9w" \
    --name "Priya Sharma" \
    --email "priya@gmail.com" \
    --business "De Bella & Beau" \
    --category "Hair Salon" \
    --whatsapp "+91 98xxx xxx x" \
    --rating 4.6 --reviews 187 --response-rate 0.40 \
    --flags "no website" "no whatsapp link" "empty description" "owner response rate 40%"
```

Or from a Tally JSON export:

```bash
python3 ~/.hermes/skills/forge/audit/scripts/audit.py from-tally ~/Downloads/tally-export.json
```

For website-only audits (no GBP):

```bash
python3 ~/.hermes/skills/forge/audit/scripts/audit.py website \
    --url "https://stripe.com" --depth standard
```

## What the runner does

`scripts/audit.py` is the single-command entry point. It calls into `scripts/audit_runner.py` for the actual work:

| Step | Module | What |
|---|---|---|
| 1. Classify URL | `classify_url()` | Detects GBP (`share.google/*`, `google.com/maps/place/*`) vs website |
| 2. Investigate | `investigate_gbp()` / `investigate_website()` | Parallel HTTP probes for website; browser-scrape for GBP (done by agent, passed in via flags) |
| 3. Render HTML | `render_signals_to_html()` | Fills template with logo inlined as base64 (portable PDFs), brand surfaces, content sections |
| 4. Render PDF | `render_pdf()` | Headless Chrome → A4 PDF |
| 5. Emit handoff | `emit_client_handoff()` | 4-message funnel JSON with auto-personalized copy |

## The 8 report sections

1. **Cover** — Forge logo (your PNG, inlined as base64) + business name + stats headline + prepared-for/by Forge meta block + 48h response commitment
2. **TL;DR** — 3-4 bullet scannable summary
3. **Reality check** — 2-3 sentence prose framing
4. **What's leaking** — table of conversion gaps with evidence (moved first, before strengths)
5. **What's working** — table of strengths
6. **What this means** — synthesis: strengths + risks with evidence
7. **7-day action plan** — Day 1, Day 2, Day 3, Day 4-7 color-bordered blocks
8. **How the ₹9,999 website closes your gaps** — auto-generated table mapping each audit leak to the website page that fixes it + olive bundle box with offer details
9. **Quick questions to sharpen this** — questions back to the client (formerly "calibration")
10. **CTA** — olive-green block with WhatsApp reply + Calendly buttons
11. **Footer** — "Online Presence Audit · <business> · <date>" + Forge logo

## The funnel (₹9,999 website as the destination)

```
┌────────────────────────────────────────────────────────────┐
│  T+0       Audit PDF delivered (free)                       │
│  T+48h     Free Cleanup Gift — fix one specific leak        │
│  T+7d      ₹9,999 Website Offer — 5 pages, 7-day delivery  │
│  T+14d     Soft close — no pitch                            │
└────────────────────────────────────────────────────────────┘
```

The website offer is positioned as "the site IS the fix" — each audit leak maps to a specific page on the ₹9,999 site.

### ₹9,999 offer (the website)

5 pages, 7-day delivery, mobile-first, floating WhatsApp chip, 1 year hosting:
- Home (hero + 3 services + WhatsApp + booking CTA)
- About (owner story + hours + map)
- Services + Pricing (full menu, per-service pricing)
- Gallery (20+ photos)
- Reviews / Testimonials (pulled from GBP)
- Contact (WhatsApp + phone + map + hours)

Out of scope (declared in offer): logo redesign, photography, monthly updates, hosting renewal at year 2.

## Files

| File | Purpose |
|---|---|
| `SKILL.md` | This file — the v3 skill definition |
| `scripts/audit.py` | Single-command entry point (`gbp`, `from-tally`, `website` subcommands) |
| `scripts/audit_runner.py` | Core engine: probes, classify_url, render_signals_to_html, render_pdf, emit_client_handoff |
| `scripts/probe_social.py` | Helper for Instagram/X handle existence checks |
| `templates/report.html.tmpl` | The HTML template with inlined CSS, print rules, mobile responsive |
| `assets/forge-logo.png` | Your Forge logo (copied from Desktop on first use) |
| `references/depth-playbooks.md` | Per-depth probe sequences |
| `references/voice-deltas.md` | Writing examples |
| `references/redaction-checklist.md` | Pre-ship scrub list |

## Pitfalls

- **Don't ask clarifying questions in round one.** Investigate first.
- **Don't paste raw WHOIS/Wayback/HTML inline.** Synthesise.
- **Don't fabricate evidence.** "We could not verify X" beats inventing.
- **Don't include filesystem artefacts in the shipped report** unless the user owns the target (then never).
- **Don't skip the calibration questions** (now "Quick questions to sharpen this").
- **Don't rebrand the cover.** Forge is the surface.
- **Don't auto-publish or auto-send.** File lands on disk; user reviews and forwards.
- **Don't break the website-pitch section.** It's the funnel's destination.

## Verification (after every run)

Before declaring done:

```bash
ls -la ~/Documents/forge/audits/<file>.{html,pdf,client.json}   # all 3 exist
grep -c '{{' <file>.html                                          # must be 0
grep -c '<h2' <file>.html                                         # must be 7+
file <file>.pdf                                                   # valid PDF
```

Open PDF, confirm:
- Forge logo on cover + every footer
- "Prepared by Forge" in cover meta
- ₹9,999 website section with auto-generated fix rows
- Olive CTA block at the end

## Companion skills

- **`co-founder-style-audit`** — load first if you want the underlying methodology.
- **`agent-reach`** — for search/social at depth (used in `standard`/`deep` depths).

## Companion references (loaded on demand)

- `references/depth-playbooks.md`
- `references/voice-deltas.md`
- `references/redaction-checklist.md`
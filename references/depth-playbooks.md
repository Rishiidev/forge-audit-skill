# Per-depth probe playbooks

The runner (`scripts/audit.py`) handles the standard set automatically. This file is for when you need to go deeper or troubleshoot a specific signal.

## fast (default — ~2 min)

The runner's `gbp` subcommand takes input flags directly — no real probe needed for GBP. For websites, it runs 4 parallel probes:

```bash
# Parallel probes for website
python3 ~/.hermes/skills/forge/audit/scripts/audit.py website \
    --url <url> --depth fast
```

Behind the scenes: WHOIS, Wayback CDX, DNS, homepage meta + framework fingerprint.

## standard (~5 min)

Adds:
- 6-file public probe (sitemap, robots, manifest, favicon, security.txt, humans.txt)
- Linked-website probe if GBP has a website link

## deep (~15 min)

Adds:
- Wayback timeline (earliest + mid_2025 + latest)
- All 6 public files probed even on standard mode
- Competitive landscape cross-cut (when target mentions competitors)

## GBP-specific (browser-dependent)

The runner can't fetch GBP directly (JS-rendered). The agent (you) does:

```python
# 1. browser_navigate to the resolved Maps URL
browser_navigate("https://www.google.com/maps/place/<business>")

# 2. browser_snapshot — get the AX tree
browser_snapshot()

# 3. Parse the AX tree to extract:
#    - name (h1 or aria-label)
#    - rating + review_count (usually visible near the name)
#    - categories (under the name)
#    - address, phone, hours
#    - website_link (in the sidebar)
#    - photo_count, completeness fields
#    - top 3-5 reviews (scroll the panel if needed)

# 4. Pass the captured data to audit.py gbp --flags etc.
```

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| "Forge logo not rendering" | Template uses base64 inline (auto) — but if you hand-edit the HTML, paths break | Don't edit the rendered HTML |
| "PDF generation failed" | Chrome not installed or path wrong | `find_chrome()` checks `/Applications/Google Chrome.app/...` first |
| "Way back earliest year is 0" | CDX API rate-limited or transient | Retry; CDX returns empty on rate limit |
| "WHOIS returns ok=False" | RDAP endpoint blocked for that TLD | Try the alternative RDAP endpoint in `probe_whois()` |
| "Leftover placeholders in HTML" | Body sections dict missing keys | All 8 body keys are required: REALITY_PARA, TLDR_BULLETS, LEAKING_ROWS, WORKING_ROWS, SYNTHESIS, ACTION_PLAN, QUESTIONS_BACK, COVER_HEADLINE |
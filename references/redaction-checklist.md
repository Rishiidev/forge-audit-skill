# Redaction checklist — before any audit is forwarded to the client

Forge audits are sent as PDFs to the client. They must not contain anything about *your* private environment. Run through this list before forwarding.

## Hard redactions (block ship)

- [ ] **No file paths from your machine.** If filesystem scan surfaced anything, generalize: "the operator keeps an active project folder" — never `/Users/rishabhsethiya/...`.
- [ ] **No internal codenames, customer names, or vendor lists from your files.** If a corroborating claim came from your own invoices/repos, scrub party names.
- [ ] **No PEM keys, API tokens, .env contents.** Even accidental mention.
- [ ] **No personal client roster of Forge.** A Forge audit on `acme.com` cannot include "we also did work for X" — different engagement.
- [ ] **No raw WHOIS JSON, raw Wayback timestamps, raw HTML inline.** All synthesised into plain prose.

## Soft redactions (rephrase)

- [ ] **Founder/team names from your contacts:** if a search returned a personal LinkedIn, ask: did the brand publicise this person? If not, drop the name; refer to "a founder-adjacent profile" instead.
- [ ] **Internal jargon:** "ship-blocker", "leak", "theatre" — direct voice keeps them; no need to translate in direct mode.

## Pre-ship verification

1. Open the PDF, skim top to bottom. Any `/Users/...` path? Any API key-shaped string? Any "we did work for X" wording? Strip.
2. Cover: target name + URL + date + Forge logo. Nothing else about you.
3. CTA buttons: WhatsApp number (client's, not yours) + your Calendly. No personal phone numbers.
4. Footer: "Online Presence Audit · <business> · <date>" + Forge logo. No personal signatures.

If any check fails, fix before forwarding.

## Forwarding checklist

1. [ ] PDF generated (not HTML — clients read PDFs on phones)
2. [ ] PDF ≤ 2MB (compress if larger; clients balk at >5MB)
3. [ ] Filename clean: `<business>--<date>.pdf` (no spaces, no underscores)
4. [ ] T+0 message (from .client.json) ready to paste
5. [ ] T+0 PDF attachment named for the client (optional: rename to `<business>-audit.pdf` for clarity)
6. [ ] Calendar reminder set for T+48h gift-offer send
7. [ ] Calendar reminder set for T+7d website-offer send
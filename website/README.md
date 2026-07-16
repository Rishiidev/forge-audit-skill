# Website builder (mirror)

This directory mirrors [Rishiidev/forge-website](https://github.com/Rishiidev/forge-website) so that anyone installing this audit skill has the deliverable skill one keystroke away.

## Use it

```bash
# Install the full skill (preferred)
git clone https://github.com/Rishiidev/forge-website ~/.hermes/skills/forge/website

# Or use these local files directly:
python3 website/build.py \
    --from-client ~/Documents/forge/audits/<business>--<date>.client.json \
    --deploy vercel
```

The audit's `.client.json` ships a copy-pasteable `delivery_command` field at `messages.T+7d_website_offer.offer.delivery_command` — see `../README.md`.

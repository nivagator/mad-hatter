# Mad Hatter Amp Lab Website

Hugo site for [madhatteramplab.com](https://madhatteramplab.com/), built with the custom `mad-hatter` theme (requires Hugo >= `0.146.0`).

## Quick Start

```bash
# Local dev server
hugo server -D

# Production build into public/
hugo
```

## Repo Structure

| Path | Purpose |
|---|---|
| `content/nam-models.md` | `/nam-models/` product catalog page |
| `data/nam_models.json` | Data source for all NAM packs, prices, specs, and links |
| `layouts/partials/nam-models-grid.html` | Catalog grid template, category filters, and cards |
| `themes/mad-hatter/` | Custom theme (layouts, CSS, navigation in `hugo.toml`) |
| `themes/mad-hatter/static/img/packs/` | Optimized 800×800 JPEG pack thumbnails (served at `/img/packs/`) |
| `scripts/sync_shopify.py` | Compares and syncs `https://shop.madhatteramplab.com/` with `data/nam_models.json` |
| `.github/workflows/sync-shopify.yml` | Weekly GitHub Actions workflow that syncs Shopify updates and opens a PR |

> **Note:** Keep pack thumbnails in `themes/mad-hatter/static/img/packs/`, not root `static/img/`—root `static/img/*` is gitignored in `.gitignore`.

## Managing `/nam-models/`

### Key Fields in `data/nam_models.json`

- `category`: `"amp"`, `"bundle"`, or `"pedal"`
- `price` / `compare_at_price`: USD price (`compare_at_price` is `null` unless on sale)
- `t3k_url`: Free TONE3000 sample URL, or `""` if not published on TONE3000 yet (omits the `Free T3K Sample` button cleanly)
- `status`: `"available"`, `"coming-soon"`, or `"hidden"` (omitted from the page)

### Syncing from Shopify

Requires Python 3 with `beautifulsoup4` and `pillow`:

```bash
# Check for drift (missing packs, delisted packs, price/sale differences)
python3 scripts/sync_shopify.py --check

# Update prices/sales in place and append new Shopify packs + thumbnails
python3 scripts/sync_shopify.py --sync
```

After running `--sync` for a new release, replace any `TODO:` description, set `models_count` / `capture_type` / `t3k_url`, adjust ordering in `data/nam_models.json`, and deploy Hugo.

## Automated Sync (GitHub Actions)

`.github/workflows/sync-shopify.yml` runs every week at `0 0 * * 1` UTC (Sunday **6:00 PM CST** / **7:00 PM CDT**) and can also be triggered manually via `workflow_dispatch`. When changes are detected, it verifies the Hugo build and opens a PR against `master` from `chore/sync-shopify-catalog`.

**One-time GitHub repo setting required:** In **Settings → Actions → General → Workflow permissions**, enable **"Allow GitHub Actions to create and approve pull requests"**.

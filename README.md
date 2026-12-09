# NPCI UPI circular scraper

Collects every circular from https://www.npci.org.in/circulars/upi and saves or updates it in a MongoDB `circulars` collection, with its PDF on disk. Run it once, or leave it running and it checks every hour.

## How it works

1. `browser.py` opens the page in headless Chromium (Playwright). Plain `requests` gets a 403 from the site's Akamai protection; a real browser loads it normally.
2. It calls the same JSON API the page uses, `/api/circulars/upi`, 50 circulars at a time, waiting at least 2 seconds between requests.
3. `parser.py` turns each item into a `Circular`: circular number (e.g. `OC 242`), clean title, financial year, PDF link, and a fingerprint (SHA-256 of the raw title and PDF link).
4. `scraper.py` decides for each circular whether it is **new**, **changed** (same NPCI id, different fingerprint) or **unchanged**, and downloads the PDF when needed. A PDF that is missing on disk is downloaded again.
5. `database.py` writes to MongoDB with upserts on a unique index on `npci_id`, so duplicates are impossible. A changed circular gets `revision + 1`, and its old version is pushed into `history`.
6. `run.py` runs one check (`--once`) or loops every `INTERVAL_MINUTES`. A failed check is logged and the loop carries on.

| File | Job |
|---|---|
| `npci_scraper/config.py` | settings from environment variables or `.env` |
| `npci_scraper/browser.py` | Chromium, JSON API calls, polite pauses, PDF download |
| `npci_scraper/parser.py` | circular number, title and year from NPCI's inconsistent titles |
| `npci_scraper/scraper.py` | one full check: collect, classify, download, save |
| `npci_scraper/database.py` | MongoDB indexes, insert, update and history |
| `run.py` | command line: once or every hour |

## Run it

```bash
pip install -r requirements.txt
python -m playwright install chromium
cp .env.example .env           # set MONGO_URI if MongoDB is not on localhost:27017
python run.py --once           # one check: this year and last year
python run.py --once --all-years   # every year on the site
python run.py                  # keep running, check every hour
```

Or with Docker (starts MongoDB too):

```bash
docker compose up -d --build
docker compose logs -f scraper
```

## Tests

```bash
python -m pytest -q
```

31 tests, no network and no real database. A fake browser serves real JSON captured from NPCI, and `mongomock` stands in for MongoDB. They cover 14 real title formats, the financial-year formats, first run, repeat run, a new circular, an edited circular, a failed PDF download and a deleted PDF.

## Use it from your own code

```python
from npci_scraper.browser import NpciBrowser
from npci_scraper.config import load_settings
from npci_scraper.database import CircularStore
from npci_scraper.scraper import run_once

settings = load_settings()
store = CircularStore.connect(settings)
with NpciBrowser(settings) as browser:
    summary = run_once(settings, browser, store)
print(summary.describe())
```

## A stored document

```
npci_id: 4484                    circular_number: "OC 242"
title: "UPI Vyapaar Saksham Scheme for Promoting UPI Acceptance among Small Merchants"
financial_year: "FY 26-27"       listing_year: 2026
pdf_url: "https://www.npci.org.in/uploads/UPI_OC_242_....pdf"
local_file: "downloads/UPI/FY_26-27/4484_....pdf"   file_size_bytes, file_sha256
fingerprint: "84cc6789e520f442"  revision: 1   history: [...]
first_seen_at, last_seen_at, last_changed_at
```

## Notes

- No stealth plugins, fake fingerprints or CAPTCHA solving. If NPCI blocks the browser, the run logs the error and tries again next time.
- npci.org.in's robots.txt disallows generic crawlers, so ask NPCI for permission or an official feed before running this permanently.

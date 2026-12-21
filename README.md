# equibin-ipo-data

IPO list data for the **Equibin** Android app, served as one JSON file from GitHub Pages.

- **JSON:** `https://equibin.github.io/equibin-ipo-data/data.json`
- **Source:** [IPOWatch](https://ipowatch.in/upcoming-ipo-list/) — an unofficial aggregator, not affiliated with NSE, BSE or SEBI. Every payload carries `meta.source`, `meta.source_note` and `meta.fetched_at` so the app can show where the data came from and how fresh it is.
- **Refresh:** GitHub Actions (`.github/workflows/refresh.yml`) runs 4x a day (02:00, 08:00, 14:00, 20:00 UTC = 07:30, 13:30, 19:30, 01:30 IST), fetches the list, rewrites `data.json` and commits it if anything changed. `workflow_dispatch` runs it on demand.
- **Page:** `index.html` renders the same JSON as a simple read-only list.

## Files

| File | What it is |
| --- | --- |
| `fetch_ipos.py` | Fetcher. Pulls the IPOWatch pages, extracts the `initialIpos` payload, normalizes it into the fixed schema, writes `data.json` atomically. Exits non-zero and leaves the old file alone if every source fails. |
| `data.json` | The data the app reads. Committed by the workflow, so the Pages URL is always current. |
| `index.html` | Human-readable view of `data.json`. |
| `.github/workflows/refresh.yml` | Cron + manual refresh. |

## Scope

This repository holds public IPO data only. Nothing else about the app or its
user is stored here: no price files, no symbol lists, no trading records.

Stock quotes for the calls the app tracks are fetched by the app itself, on the
phone, from Yahoo Finance's public chart endpoint. Nothing about those quotes or
the calls is published anywhere.

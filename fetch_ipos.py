#!/usr/bin/env python3
"""
Equibin IPO data fetcher.

Pulls the public IPO list from IPOWatch (an unofficial aggregator) and writes a
fixed-schema JSON file that the Equibin Android app reads.

Usage:
    python3 fetch_ipos.py                 # writes ./data.json
    python3 fetch_ipos.py --out /path/data.json

Exit codes:
    0  data written
    1  every source failed - existing data.json is left untouched
"""

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.request

SOURCES = [
    "https://ipowatch.in/upcoming-ipo-list/",
    "https://ipowatch.in/mainboard-ipo-list/",
]

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0 Safari/537.36")

SCHEMA_VERSION = 1
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-IN,en"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def extract_ipos(html):
    """The page is a Next.js app; the IPOs ship inside its flight payload.
    Since 24 Dec 2026 they are full records spread over several page blocks.
    Before that they were one "initialIpos":[...] array, still read if present."""
    unescaped = html.replace('\\\\"', "\x01").replace('\\"', '"').replace("\x01", '\\"')
    return extract_initial_ipos(unescaped) or extract_records(unescaped)


def extract_records(unescaped):
    """Collect every {"id":...} object that has the fields of a full IPO record.
    The page repeats records (one per block), so keep the first of each id."""
    decoder = json.JSONDecoder()
    found = {}
    for m in re.finditer(r'\{"id":', unescaped):
        try:
            obj, _ = decoder.raw_decode(unescaped, m.start())
        except json.JSONDecodeError:
            continue
        if all(k in obj for k in ("name", "slug", "issueStatus", "priceBand", "lotSize")):
            found.setdefault(obj["id"], obj)
    return list(found.values())


def extract_initial_ipos(unescaped):
    idx = unescaped.find('"initialIpos"')
    if idx < 0:
        return []
    start = unescaped.find("[", idx)
    if start < 0:
        return []
    depth = 0
    in_str = False
    esc = False
    end = -1
    for i in range(start, len(unescaped)):
        c = unescaped[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end < 0:
        return []
    try:
        arr = json.loads(unescaped[start:end])
    except json.JSONDecodeError:
        return []
    return arr if isinstance(arr, list) else []


def to_float(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v).replace(",", ""))
    return float(m.group(0)) if m else None


def parse_price_band(text):
    if not text:
        return None, None
    nums = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]
    if not nums:
        return None, None
    if len(nums) >= 2:
        return min(nums[0], nums[1]), max(nums[0], nums[1])
    return nums[0], nums[0]


def parse_lot(text):
    if not text:
        return None
    m = re.search(r"(\d[\d,]*)", text)
    if not m:
        return None
    n = int(m.group(1).replace(",", ""))
    return n or None


def parse_issue_size(text):
    if not text:
        return None
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(Cr|Crore|Lakh|L)", text, re.I)
    if not m:
        return None
    val = float(m.group(1).replace(",", ""))
    if m.group(2).lower().startswith("l"):
        val = round(val / 100.0, 2)
    return val


def format_issue_size(value):
    """The source now sends the issue size in plain rupees; the app expects "134.64 Cr"."""
    if isinstance(value, (int, float)):
        return "%.2f Cr" % (value / 1e7)
    return clean(value)


def parse_day(text):
    if not text:
        return None
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3,})\s+(\d{4})", str(text))
    if not m:
        return None
    for fmt in ("%d %b %Y", "%d %B %Y"):
        try:
            return dt.datetime.strptime("%s %s %s" % (m.group(1), m.group(2), m.group(3)), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse_iso_day(text):
    if not text:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(text))
    return m.group(1) if m else parse_day(text)


def clean(text):
    return re.sub(r"\s+", " ", str(text)).strip() if text is not None else None


def normalize(raw):
    status = (clean(raw.get("issueStatus")) or "").lower()
    if status not in ("open", "upcoming", "closed", "listed"):
        status = "upcoming"
    price_low, price_high = parse_price_band(raw.get("priceBand"))
    lot = parse_lot(raw.get("lotSize"))
    gmp = to_float(raw.get("gmp"))
    sub = to_float(raw.get("subscription"))
    if (raw.get("subDisplay") or "").strip() in ("—", "-", ""):
        sub = None
    issue_size = format_issue_size(raw.get("issueSize"))
    min_inv = int(round(price_high * lot)) if (price_high and lot) else None
    slug = clean(raw.get("slug"))
    return {
        "id": raw.get("id"),
        "name": clean(raw.get("name")),
        "slug": slug,
        "url": ("https://ipowatch.in/%s/" % slug) if slug else None,
        "type": clean(raw.get("type")),
        "status": status,
        "sector": clean(raw.get("sector")),
        "price_band": clean(raw.get("priceBand")),
        "price_low": price_low,
        "price_high": price_high,
        "lot_size": lot,
        "min_investment": min_inv,
        "issue_size": issue_size,
        "issue_size_cr": parse_issue_size(issue_size),
        "gmp": gmp,
        "gmp_percent": to_float(raw.get("premiumPct")),
        "subscription": sub,
        "open_date": parse_day(raw.get("openDate")),
        "close_date": parse_day(raw.get("closeDate")),
        "allotment_date": parse_iso_day(raw.get("allotmentDate")),
        "listing_date": parse_iso_day(raw.get("listingDate")),
        "logo": clean(raw.get("logo")),
    }


STATUS_ORDER = {"open": 0, "upcoming": 1, "closed": 2, "listed": 3}


def sort_key(ipo):
    return (STATUS_ORDER.get(ipo["status"], 9), ipo["open_date"] or "9999", ipo["name"] or "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json"))
    ap.add_argument("--source", action="append", default=None)
    args = ap.parse_args()

    sources = args.source or SOURCES
    by_id = {}
    used = []
    errors = []
    for url in sources:
        got = False
        for attempt in (1, 2):
            try:
                html = fetch(url)
                rows = extract_ipos(html)
                if rows:
                    for raw in rows:
                        n = normalize(raw)
                        if n.get("id") is not None and n.get("name"):
                            by_id[n["id"]] = n
                    used.append(url)
                    print("ok  %s -> %d rows" % (url, len(rows)))
                    got = True
                    break
                errors.append("%s: no IPO rows found in page" % url)
            except Exception as exc:
                errors.append("%s: %s" % (url, exc))
                time.sleep(2)
        if not got:
            print("fail %s" % url, file=sys.stderr)

    if not by_id:
        print("ERROR: every source failed, data.json left untouched", file=sys.stderr)
        for e in errors:
            print("  " + e, file=sys.stderr)
        return 1

    ipos = sorted(by_id.values(), key=sort_key)
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "meta": {
            "schema_version": SCHEMA_VERSION,
            "source": "IPOWatch",
            "source_urls": used,
            "source_note": "Unofficial aggregator. Not affiliated with NSE, BSE or SEBI. Verify before acting.",
            "fetched_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "fetched_at_ist": now.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST"),
            "count": len(ipos),
            "counts": {s: sum(1 for i in ipos if i["status"] == s) for s in ("open", "upcoming", "closed", "listed")},
            "generator": "equibin-ipo-data/fetch_ipos.py",
        },
        "ipos": ipos,
    }

    tmp = args.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    os.replace(tmp, args.out)
    print("wrote %s (%d ipos: %s)" % (args.out, len(ipos), payload["meta"]["counts"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

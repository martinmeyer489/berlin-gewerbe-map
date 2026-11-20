#!/usr/bin/env python3
"""
Scrape Berlin commercial real estate listings (Ladenflaechen / Gewerbeimmobilien)
from kleinanzeigen.de and write them to data/listings.json.

Stdlib only. Be polite: sequential requests with a delay between them.

Usage:
    python3 scrape.py                  # 3 pages of all commercial listings
    python3 scrape.py --pages 5
    python3 scrape.py --retail-only    # only Einzelhandel/Kioske (Ladenflaechen)
    python3 scrape.py --no-details     # skip detail pages (no exact coords)
"""

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from html import unescape
from pathlib import Path

from normalize import normalize

BASE = "https://www.kleinanzeigen.de"
LIST_PATH = "/s-gewerbeimmobilien/berlin/anzeige:angebote/{page}c277l3331"
RETAIL_FILTER = "+gewerbeimmobilien.objektart_s:einzelhandel_kioske"
OUT_FILE = Path(__file__).parent / "data" / "listings.json"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


def fetch(url: str, retries: int = 3) -> str:
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < retries - 1:
                wait = 5 * (attempt + 1)
                print(f"    HTTP {e.code}, retrying in {wait}s...", file=sys.stderr)
                time.sleep(wait)
                continue
            raise
    return ""


def parse_list_page(html: str) -> list[dict]:
    """Extract listing cards from a search result page."""
    listings = []
    for m in re.finditer(r'<article[^>]*data-adid="(\d+)"[^>]*>', html):
        adid = m.group(1)
        end = html.find("</article>", m.start())
        chunk = html[m.start() : end if end != -1 else m.start() + 30000]

        href = re.search(r'data-href="([^"]+)"', chunk)
        ld = re.search(
            r'<script type="application/ld\+json">(.*?)</script>', chunk, re.S
        )
        title = desc = image = ""
        if ld:
            try:
                data = json.loads(unescape(ld.group(1)))
                title = data.get("title", "")
                desc = data.get("description", "")
                image = data.get("contentUrl", "")
            except json.JSONDecodeError:
                pass

        loc = re.search(r"<span>(\d{5}) ([^<]+)</span>", chunk)
        price = re.search(
            r'text-secondary">\s*([^<]+?)\s*</p>', chunk
        )
        area = re.search(r"text-onSurfaceSubdued\">([\d.,]+) m²</p>", chunk)

        listings.append(
            {
                "id": adid,
                "url": BASE + href.group(1) if href else "",
                "title": title,
                "description": desc,
                "image": image,
                "plz": loc.group(1) if loc else "",
                "district": loc.group(2).strip() if loc else "",
                "price": unescape(price.group(1)).strip() if price else "",
                "area_m2": area.group(1) if area else "",
                "lat": None,
                "lon": None,
            }
        )
    return listings


def enrich_from_detail(listing: dict) -> None:
    """Fetch the detail page and fill in exact coordinates + locality."""
    if not listing["url"]:
        return
    html = fetch(listing["url"])

    def meta(name: str) -> str:
        m = re.search(
            rf'<meta property="og:{name}" content="([^"]*)"', html
        )
        return m.group(1) if m else ""

    lat, lon = meta("latitude"), meta("longitude")
    try:
        listing["lat"] = float(lat)
        listing["lon"] = float(lon)
    except ValueError:
        pass
    if not listing["district"]:
        listing["district"] = meta("locality").replace("Berlin - ", "")
    if not listing["image"]:
        listing["image"] = meta("image")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=3)
    ap.add_argument("--retail-only", action="store_true")
    ap.add_argument("--no-details", action="store_true")
    ap.add_argument("--delay", type=float, default=1.5)
    args = ap.parse_args()

    suffix = RETAIL_FILTER if args.retail_only else ""
    listings: dict[str, dict] = {}

    for page in range(1, args.pages + 1):
        page_seg = f"seite:{page}/" if page > 1 else ""
        url = BASE + LIST_PATH.format(page=page_seg) + suffix
        print(f"List page {page}: {url}")
        html = fetch(url)
        found = parse_list_page(html)
        print(f"  -> {len(found)} listings")
        if not found:
            break
        for l in found:
            listings.setdefault(l["id"], l)
        time.sleep(args.delay)

    all_listings = list(listings.values())
    print(f"Total unique listings: {len(all_listings)}")

    if not args.no_details:
        for i, l in enumerate(all_listings, 1):
            print(f"[{i}/{len(all_listings)}] detail: {l['title'][:60]}")
            try:
                enrich_from_detail(l)
            except Exception as e:
                print(f"    failed: {e}")
            time.sleep(args.delay)

    for l in all_listings:
        normalize(l)  # numeric price/area, listing type, €/m²

    with_coords = sum(1 for l in all_listings if l["lat"] is not None)
    OUT_FILE.write_text(
        json.dumps(all_listings, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Wrote {len(all_listings)} listings ({with_coords} with coords) -> {OUT_FILE}")


if __name__ == "__main__":
    main()

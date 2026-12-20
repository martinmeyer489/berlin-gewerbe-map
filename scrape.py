#!/usr/bin/env python3
"""
Scrape Berlin commercial real estate listings (Ladenflaechen / Gewerbeimmobilien)
from kleinanzeigen.de and write them to data/listings.json.

Stdlib only. Be polite: sequential requests with a delay between them.

Usage:
    python3 scrape.py                  # all pages (up to 50), incremental
    python3 scrape.py --pages 5
    python3 scrape.py --retail-only    # only Einzelhandel/Kioske (Ladenflaechen)
    python3 scrape.py --no-details     # skip detail pages (no exact coords)
    python3 scrape.py --no-store       # without Cloudflare: only data/listings.json, no history

The result goes to the history store (store.py, Cloudflare D1); data/listings.json is
then exported from it. Exit codes: 0 ok; 10 stored, but a source failed or looks
suspect (the pipeline goes on, the owner is alerted); 3 D1 was unreachable, the crawl is
kept in data/pending/ and recorded by the next run.

The crawling code reports each source in sources.common.CRAWL_STATUS (see "THE CRAWLER
CONTRACT" in store.py). Only a complete crawl marks ads as gone; a source without an entry
was not crawled. With Kleinanzeigen paused, run with --state-only.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from html import unescape
from pathlib import Path

import store
from cloudflare import ARCHIVE
from dedupe import merge_listings
from normalize import normalize
from sources.common import is_landlord, portal_status, set_status

try:
    from sources.common import CRAWL_STATUS
except ModuleNotFoundError:      # arrives with the sources branch; until then nothing is recorded
    CRAWL_STATUS: dict[str, dict] = {}

BASE = "https://www.kleinanzeigen.de"
LIST_PATH = "/s-gewerbeimmobilien/berlin/anzeige:angebote/{page}c277l3331"
RETAIL_FILTER = "+gewerbeimmobilien.objektart_s:einzelhandel_kioske"
SUBCATEGORIES = [
    ("einzelhandel_kioske", "Einzelhandel & Kioske"),
    ("gastronomie_hotels", "Gastronomie & Hotels"),
    ("lager_halle_produktion", "Lager, Hallen & Produktion"),
    ("weiteres_gewerbe", "Weiteres Gewerbe"),
]
OUT_FILE = Path(__file__).parent / "data" / "listings.json"
CHECKPOINT = OUT_FILE.parent / "cache" / "scrape_checkpoint.json"   # resume an interrupted run
EXIT_WARN, EXIT_SPOOLED = 10, 3

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


def fetch(url: str, retries: int = 3) -> str:
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=20) as resp:
                html = resp.read().decode("utf-8", errors="replace")
            ARCHIVE.page("kleinanzeigen", url, html, "detail" if "/s-anzeige/" in url else "list")
            return html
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
    """Fetch the detail page and fill in exact coordinates, locality & structured details."""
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

    # Full description body
    desc_m = re.search(r'id="viewad-description-text"[^>]*>(.*?)</p>', html, re.S)
    if desc_m:
        full_desc = re.sub(r"<br\s*/?>", "\n", desc_m.group(1), flags=re.I)
        full_desc = re.sub(r"<[^>]+>", " ", full_desc)
        full_desc = re.sub(r"[ \t]+", " ", unescape(full_desc)).strip()
        if len(full_desc) > len(listing.get("description") or ""):
            listing["description"] = full_desc[:2500]

    # Structured detail attributes (Objektart, Etage, Nebenkosten, Provision, etc.)
    kv = {}
    for k, v in re.findall(
        r'addetailslist--detail[^>]*>\s*([^<]+?)\s*<span[^>]*>\s*([^<]+?)\s*</span>',
        html, re.S,
    ):
        kv[unescape(k).strip()] = unescape(v).strip()
    if kv.get("Objektart"):
        listing["objektart"] = kv["Objektart"]
    if kv.get("Etage"):
        listing["etage"] = kv["Etage"]
    if kv.get("Nebenkosten"):
        listing["nebenkosten_raw"] = kv["Nebenkosten"]
    if kv.get("Provision"):
        listing["provision_raw"] = kv["Provision"]
    if kv.get("Verfügbar ab"):
        listing["available_from"] = kv["Verfügbar ab"]


def save(listings: list[dict], path: Path | None = None, merge: bool = True) -> None:
    """Normalize and write atomically; works on copies, the raw ads stay unmerged."""
    path = path or OUT_FILE
    out = [normalize(dict(l)) for l in listings]
    if merge:
        out = merge_listings(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_known(use_store: bool) -> tuple[dict[str, dict], object]:
    """(known ads by id, database or None). D1 first; listings.json when D1 is not
    available; then whatever an interrupted run had already fetched."""
    def from_file(path: Path) -> dict[str, dict]:
        try:
            return {l["id"]: l for l in json.loads(path.read_text(encoding="utf-8"))}
        except (OSError, json.JSONDecodeError, KeyError):
            return {}

    known, db = {}, None
    if use_store:
        try:
            db = store.connect()
            store.flush(db)
            known = store.load_previous(db)
        except Exception as e:      # crawl anyway: finish() spools the result
            db = None
            store.warn(f"D1 not usable, continuing with listings.json: {e}")
    known = known or from_file(OUT_FILE)
    for lid, l in from_file(CHECKPOINT).items():
        if l.get("lat") is not None and (known.get(lid) or {}).get("lat") is None:
            known[lid] = l
    return known, db


def source_runs(status: dict[str, dict], listings: list[dict], carried: set[str]) -> list:
    """SourceRuns for every source that was crawled, from sources.common.CRAWL_STATUS.
    `carried` = ids that were copied from an earlier run, so they prove nothing."""
    runs = [store.SourceRun(src, st["status"], st.get("reason") or "",
                            {l["id"] for l in listings
                             if store.source_of(l) == src and l["id"] not in carried})
            for src, st in status.items() if st["status"] != "skipped"]
    known = {r.source for r in runs}
    lost = {store.source_of(l) for l in listings if l["id"] not in carried} - known
    if lost:
        store.warn(f"ads of {', '.join(sorted(lost))} are not recorded: no crawl status was reported")
    return runs


def finish(runs: list, listings: list[dict], started_at: str, db) -> int:
    """Record the crawl in D1 and export listings.json from it. Returns the exit code."""
    try:
        db = db or store.connect()
        store.flush(db)                 # an older spooled crawl must be recorded first
        report = store.record(db, runs, listings, started_at)
    except Exception as e:
        f = store.spool(runs, listings, started_at)
        store.warn(f"crawl NOT recorded in D1 ({type(e).__name__}: {e}). It is kept in {f}; the next "
                   "run records it, or run `store.py flush`. listings.json was not changed.")
        return EXIT_SPOOLED
    CHECKPOINT.unlink(missing_ok=True)
    bad = [r for r in report if r["status"] in ("suspect", "failed")]
    if not runs:
        store.warn("no source was crawled")
        bad = [None]
    try:
        store.export(db, OUT_FILE)
    except Exception as e:
        store.warn(f"crawl is stored, but listings.json was not refreshed: {e}")
        return EXIT_WARN
    return EXIT_WARN if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=50,
                    help="max list pages (Kleinanzeigen serves at most ~50)")
    ap.add_argument("--retail-only", action="store_true")
    ap.add_argument("--subcategories-only", action="store_true",
                    help="crawl dedicated retail/gastro/hall subcategories + state landlords (fast boost)")
    ap.add_argument("--state-only", action="store_true",
                    help="only fetch & merge Berlin state-owned landlords into existing listings")
    ap.add_argument("--no-state", action="store_true",
                    help="skip Berlin state-owned landlord adapters")
    ap.add_argument("--no-details", action="store_true")
    ap.add_argument("--refresh-details", action="store_true",
                    help="re-fetch detail pages even for already known ads")
    ap.add_argument("--delay", type=float, default=1.5)
    ap.add_argument("--no-store", action="store_true",
                    help="do not use Cloudflare: no history, listings.json is overwritten")
    args = ap.parse_args()
    # Kleinanzeigen's terms and robots.txt forbid crawling without written consent. The
    # owner knows and runs it anyway for this personal project (2026-12-20). Keep it slow,
    # and if they block us, stop: no workarounds. KLEINANZEIGEN_PAUSED=1 switches it off.
    paused = os.environ.get("KLEINANZEIGEN_PAUSED") == "1"
    if paused:
        args.state_only, args.subcategories_only = True, False

    # Incremental: known ads keep their coordinates and first_seen date, so only
    # new ads need a (slow) detail-page fetch.
    started_at = store.now_local()
    previous, db = load_known(not args.no_store)
    if not args.no_store:
        ARCHIVE.enable()
    today = started_at[:10]

    suffix = RETAIL_FILTER if args.retail_only else ""
    listings: dict[str, dict] = {}

    # Per-source completeness lands in sources.common.CRAWL_STATUS (see there).
    set_status("kleinanzeigen", "skipped", reason="paused" if paused else "--state-only")
    if args.state_only:
        listings = {k: dict(v) for k, v in previous.items() if not is_landlord(v)}
    elif args.subcategories_only:
        # Keep existing Kleinanzeigen ads and expand dedicated commercial subcategories
        listings = {k: dict(v) for k, v in previous.items() if not is_landlord(v)}
        for sub_slug, sub_label in SUBCATEGORIES:
            sub_filter = f"+gewerbeimmobilien.objektart_s:{sub_slug}"
            for page in range(1, min(args.pages, 15) + 1):
                page_seg = f"seite:{page}/" if page > 1 else ""
                url = BASE + LIST_PATH.format(page=page_seg) + sub_filter
                print(f"[{sub_slug} p{page}] {url}", flush=True)
                try:
                    html = fetch(url)
                except Exception as e:
                    print(f"  failed: {e} - next subcat")
                    break
                found = parse_list_page(html)
                if not found:
                    break
                added_on_page = 0
                for l in found:
                    l["source"] = "kleinanzeigen"
                    l["objektart"] = sub_label
                    if l["id"] not in listings:
                        listings[l["id"]] = l
                        added_on_page += 1
                    else:
                        listings[l["id"]]["objektart"] = listings[l["id"]].get("objektart") or sub_label
                print(f"  -> {len(found)} cards ({added_on_page} brand-new)")
                # Stop paging this subcategory if Kleinanzeigen wrapped around to last page
                if page > 1 and all(f["id"] in previous and added_on_page == 0 and page > 6 for f in found[:3]):
                    break
                time.sleep(args.delay)
        set_status("kleinanzeigen", "partial", len(listings), "subcategories only")
    else:
        end, page = "page_limit", 0
        for page in range(1, args.pages + 1):
            page_seg = f"seite:{page}/" if page > 1 else ""
            url = BASE + LIST_PATH.format(page=page_seg) + suffix
            print(f"List page {page}: {url}")
            try:
                html = fetch(url)
            except Exception as e:
                print(f"  failed: {e} - stopping")
                end = "error"
                break
            found = parse_list_page(html)
            new = [l for l in found if l["id"] not in listings]
            print(f"  -> {len(found)} listings, {len(new)} new")
            # past the last page Kleinanzeigen repeats the final page
            if not new:
                end = "last_page" if found else "empty"
                break
            for l in new:
                l["source"] = "kleinanzeigen"
                listings[l["id"]] = l
            time.sleep(args.delay)
        status, reason = portal_status(end, page, limited=args.retail_only or (end == "page_limit" and args.pages < 50))
        set_status("kleinanzeigen", status, len(listings), reason)

    if not args.no_state:
        from sources.state_landlords import fetch_all_state_landlords
        for sl in fetch_all_state_landlords():
            listings[sl["id"]] = sl

    all_listings = list(listings.values())
    reused = 0
    for l in all_listings:
        old = previous.get(l["id"])
        l["first_seen"] = (old or {}).get("first_seen") or today
        l["last_seen"] = today
        if old and old.get("lat") is not None and not args.refresh_details:
            l["lat"], l["lon"] = old["lat"], old["lon"]
            l["image"] = l["image"] or old.get("image", "")
            l["district"] = l["district"] or old.get("district", "")
            for k in ("objektart", "etage", "nebenkosten_raw", "provision_raw",
                      "available_from", "nearby", "distances", "pedestrian_zone", "foot_traffic"):
                if not l.get(k) and old.get(k) is not None:
                    l[k] = old[k]
            if len(old.get("description") or "") > len(l.get("description") or ""):
                l["description"] = old["description"]
            reused += 1
    print(f"Total unique listings: {len(all_listings)} "
          f"({reused} known)")

    if not args.no_details and not paused:      # detail pages are Kleinanzeigen only
        todo = [
            l for l in all_listings
            if l["lat"] is None and l.get("source", "kleinanzeigen") == "kleinanzeigen"
        ]
        for i, l in enumerate(todo, 1):
            print(f"[{i}/{len(todo)}] detail: {l['title'][:60]}", flush=True)
            try:
                enrich_from_detail(l)
            except Exception as e:
                print(f"    failed: {e}")
            # checkpoint: an interrupted run resumes from here next time,
            # because ads with coordinates are reused above
            if i % 25 == 0:
                save(all_listings, CHECKPOINT, merge=False)
            time.sleep(args.delay)

    with_coords = sum(1 for l in all_listings if l["lat"] is not None)
    print(f"Crawled {len(all_listings)} ads ({with_coords} with coords), "
          f"raw pages archived: {ARCHIVE.saved}, failed: {ARCHIVE.failed}")
    if args.no_store:
        save(all_listings)
        CHECKPOINT.unlink(missing_ok=True)
        return 0
    # these modes start from copies of earlier portal ads, which were not seen today
    carried = {k for k, v in previous.items() if store.source_of(v) == "kleinanzeigen"} \
        if args.state_only or args.subcategories_only else set()
    return finish(source_runs(CRAWL_STATUS, all_listings, carried), all_listings, started_at, db)


if __name__ == "__main__":
    sys.exit(main())

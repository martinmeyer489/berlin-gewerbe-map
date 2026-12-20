"""Shared helpers for listing adapters: sources, crawl status, HTTP, geocoding.

Crawl status
------------
After a run, ``CRAWL_STATUS`` holds one entry per source:

    {"gsg": {"status": "complete", "count": 140, "reason": ""}, ...}

status is one of
  complete  every offer the source lists was read. ONLY then does a missing ad
            mean it is gone from the source. ``count`` may legitimately be 0.
  partial   some offers were read, others may exist (capped, a page failed, or
            limited by command-line flags). Never mark ads as gone.
  failed    nothing usable was read (network error, block or changed markup).
  skipped   not crawled in this run (flag, or the site's terms forbid it).
A source without an entry was not crawled: treat it like "skipped".
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from html import unescape
from pathlib import Path

HERE = Path(__file__).parent.parent
GEOCODE_CACHE = HERE / "data" / "cache" / "geocode.json"
DELAY = 1.5  # seconds between requests to the same site

# source key -> label. These are landlords letting their own space directly.
LANDLORDS = {
    "gewobag": "Gewobag (Landeseigen)",
    "wbm": "WBM (Landeseigen)",
    "gesobau": "GESOBAU (Landeseigen)",
    "howoge": "HOWOGE (Landeseigen)",
    "bim": "BIM (Land Berlin)",
    "gsg": "GSG Berlin (Gewerbehöfe)",
}

UA = {"User-Agent": "Mozilla/5.0 (compatible; listings-fetcher/1.0)"}
NOMINATIM_UA = {"User-Agent": "berlin-gewerbe-map/2.0 (open-source Berlin research)"}

CRAWL_STATUS: dict[str, dict] = {}


class ParseError(Exception):
    """The page loaded but doesn't look like the list we know."""


class PartialCrawl(Exception):
    """Some offers were read, but the list is known to be incomplete."""

    def __init__(self, reason: str, items: list[dict]):
        super().__init__(reason)
        self.items = items


def set_status(source: str, status: str, count: int = 0, reason: str = "") -> None:
    assert status in ("complete", "partial", "failed", "skipped"), status
    CRAWL_STATUS[source] = {"status": status, "count": count, "reason": reason}


def run_adapter(source: str, adapter, cache: dict) -> list[dict]:
    """Run one adapter; record its status and never raise."""
    try:
        items = adapter(cache)
    except PartialCrawl as e:
        set_status(source, "partial", len(e.items), str(e))
        return e.items
    except Exception as e:
        set_status(source, "failed", 0, f"{type(e).__name__}: {e}")
        return []
    set_status(source, "complete", len(items))
    return items


def portal_status(end: str, page: int, limited: bool, page_cap: int = 50) -> tuple[str, str]:
    """Status of a paged portal crawl -> (status, reason).

    end: "last_page" (the portal repeated its last page), "empty" (a page without
    ads, maybe a block page), "error", or "page_limit" (our own --pages limit).
    Reaching page_cap means the portal cut the results off, even when it then
    repeats the last page.
    """
    if end in ("empty", "error") and page <= 1:
        return "failed", f"{end} on page 1"
    if limited:
        return "partial", "limited by command-line flags"
    if end == "last_page" and page <= page_cap:
        return "complete", ""
    if end in ("empty", "error"):
        return "partial", f"{end} on page {page}"
    return "partial", f"results capped at page {min(page, page_cap)}"


def is_landlord(listing: dict) -> bool:
    return listing.get("source") in LANDLORDS


def fetch(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def clean(html_fragment: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", html_fragment)
    return re.sub(r"\s+", " ", unescape(txt)).strip()


def find(pattern: str, text: str) -> str:
    """First group of the first match, cleaned of markup, or ''."""
    m = re.search(pattern, text, re.S)
    return clean(m.group(1)) if m else ""


def plz_of(address: str) -> str:
    return find(r"\b(\d{5})\b", address)


def geocodable(address: str) -> str:
    """Reduce 'Lobeckstr. 30-35, Ritterstr. 24-27, 10969 Berlin / Kreuzberg' to
    'Lobeckstr. 30, 10969 Berlin': Nominatim can't resolve number ranges."""
    plz = plz_of(address)
    street = re.sub(r"(?<=Straße)\s+Str\.\s*(?=\d)", " ", address.split(",")[0])
    m = re.match(r"(.*?\D)(\d+\s?[a-zA-Z]?)\b", street)
    if m:
        street = m.group(1).strip() + " " + m.group(2)
    return f"{street.strip()}, {plz} Berlin" if plz else street.strip()


def geocode_berlin_address(address: str, cache: dict) -> tuple[float | None, float | None, str]:
    """Geocode a Berlin street address via cached Nominatim."""
    key = re.sub(r"\s+", " ", address.strip().lower())
    if not key:
        return None, None, ""
    if key in cache:
        hit = cache[key]
        return hit.get("lat"), hit.get("lon"), hit.get("suburb", "")

    q = address if "berlin" in key else f"{address}, Berlin"
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({
        "q": q, "format": "json", "addressdetails": "1", "limit": "1", "countrycodes": "de",
    })
    time.sleep(1.05)  # strict 1 req/s Nominatim policy
    try:
        req = urllib.request.Request(url, headers=NOMINATIM_UA)
        rows = json.loads(urllib.request.urlopen(req, timeout=12).read().decode("utf-8"))
    except Exception:
        return None, None, ""  # transient: don't cache, try again next run
    if not rows:
        cache[key] = {"lat": None, "lon": None, "suburb": ""}
        return None, None, ""
    r = rows[0]
    addr = r.get("address") or {}
    suburb = addr.get("suburb") or addr.get("quarter") or addr.get("borough") or ""
    suburb = suburb.replace("Bezirk ", "").strip()
    res = {"lat": round(float(r["lat"]), 6), "lon": round(float(r["lon"]), 6), "suburb": suburb}
    cache[key] = res
    return res["lat"], res["lon"], suburb

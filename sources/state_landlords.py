#!/usr/bin/env python3
"""Adapters for landlords that let commercial space directly (mostly state-owned).

Registered here: Gewobag and WBM (below), GSG (gsg.py) and BIM (bim.py).
BLOCKED_BY_TERMS lists sites whose terms forbid this use; they are never
requested. See docs/LISTING_SOURCES.md for the wording and contacts.

Geocoding is limited to 1 request/s with a cache in data/cache/geocode.json.
"""
from __future__ import annotations

import json
import re
import time
from html import unescape

from .bim import fetch_bim
from .common import (CRAWL_STATUS, DELAY, GEOCODE_CACHE, ParseError, PartialCrawl,
                     clean as _clean, fetch as _fetch, geocode_berlin_address, run_adapter, set_status)
from .gsg import fetch_gsg

RE_NOT_COMMERCIAL = re.compile(r"stellplatz|parkplatz|garage\b|\d-zimmer-wohnung", re.I)


def fetch_gewobag(cache: dict) -> list[dict]:
    """Fetch all pages of Gewobag's commercial offers.

    "buero_praxen" is the filter behind the site's own "Gewerbe" link and also
    holds its shops; other objekttyp values return 404 (2026-12-20).
    """
    obj_label = "Büros & Praxen"
    seen = {}
    page = 1
    while True:
        seg = f"page/{page}/" if page > 1 else ""
        url = f"https://www.gewobag.de/fuer-mietinteressentinnen/mietangebote/{seg}?objekttyp%5B%5D=buero_praxen"
        try:
            html = _fetch(url)
        except Exception as e:
            if page == 1:
                raise
            raise PartialCrawl(f"page {page}: {e}", list(seen.values()))
        if page == 1 and "angebot-big-box" not in html:
            raise ParseError("Gewobag: no offers on page 1")
        for m in re.finditer(r'<article[^>]*class="[^"]*angebot-big-box[^"]*"[^>]*>(.*?)</article>', html, re.S):
            chunk = m.group(1)
            link_m = re.search(r'href="(https://www\.gewobag\.de/fuer-mietinteressentinnen/mietangebote/([^/"]+)/?)"', chunk)
            if not link_m:
                continue
            full_url, ext_id = link_m.group(1), link_m.group(2)
            if ext_id in seen:
                continue
            title_m = re.search(r'class="angebot-title"[^>]*>(.*?)</h3>', chunk, re.S)
            if title_m and RE_NOT_COMMERCIAL.search(_clean(title_m.group(1))):
                continue
            addr_m = re.search(r"<address>(.*?)</address>", chunk, re.S)
            reg_m = re.search(r'class="angebot-region".*?<td>(.*?)</td>', chunk, re.S)
            area_m = re.search(r'class="angebot-area".*?<td>(.*?)</td>', chunk, re.S)
            warm_m = re.search(r'class="angebot-kosten".*?<td>(.*?)</td>', chunk, re.S)
            sqm_m = re.search(r'class="angebot-kosten-pro-qm".*?<td>(.*?)</td>', chunk, re.S)
            avail_m = re.search(r'class="availability".*?<td>(.*?)</td>', chunk, re.S)
            img_m = re.search(r'<img[^>]+src="([^"]+gewo-immo-media[^"]+)"', chunk)
            chars_m = re.findall(r"<li>(.*?)</li>", chunk[chunk.find("angebot-characteristics"):] if "angebot-characteristics" in chunk else "", re.S)

            address = _clean(addr_m.group(1)) if addr_m else ""
            plz_m = re.search(r"\b(\d{5})\b", address)
            plz = plz_m.group(1) if plz_m else ""
            region = _clean(reg_m.group(1)) if reg_m else ""
            area_raw = _clean(area_m.group(1)).replace("m²", "").strip() if area_m else ""
            sqm_price = _clean(sqm_m.group(1)).replace("ab ", "") if sqm_m else ""
            warm_price = _clean(warm_m.group(1)).replace("ab ", "") if warm_m else ""
            price_str = sqm_price or warm_price

            lat, lon, sub = geocode_berlin_address(re.sub(r"/[A-Za-zÄÖÜäöüß-]+$", "", address), cache)
            district = region or sub

            desc_parts = [f"Landeseigener Vermieter (Gewobag) · Provisionsfrei · Objektart: {obj_label}."]
            if address:
                desc_parts.append(f"Adresse: {address}.")
            if warm_price:
                desc_parts.append(f"Gesamtmiete (warm): {warm_price}.")
            if avail_m:
                desc_parts.append(f"Frei ab: {_clean(avail_m.group(1))}.")
            if chars_m:
                desc_parts.append("Ausstattung: " + ", ".join(_clean(c) for c in chars_m[:6]))

            seen[ext_id] = {
                "id": f"gewobag_{ext_id}",
                "source": "gewobag",
                "source_label": "Gewobag (Landeseigen)",
                "commission_free": True,
                "url": full_url,
                "title": _clean(title_m.group(1)) if title_m else f"Gewerbefläche {address}",
                "description": " ".join(desc_parts),
                "image": img_m.group(1) if img_m else "",
                "plz": plz,
                "district": district,
                "address": address,
                "price": price_str,
                "warm_rent_raw": warm_price,
                "area_m2": area_raw,
                "objektart": obj_label,
                "lat": lat,
                "lon": lon,
            }
        if f"/page/{page + 1}/" not in html:
            return list(seen.values())
        page += 1
        if page > 30:
            raise PartialCrawl("more than 30 pages", list(seen.values()))
        time.sleep(DELAY)


def fetch_wbm(cache: dict) -> list[dict]:
    """Fetch commercial offers from WBM Wohnungsbaugesellschaft Berlin-Mitte."""
    url = "https://www.wbm.de/gewerbe-berlin/"
    html = _fetch(url)
    out = []
    # Split on property-types blocks inside WBM's commercial teaser list
    chunks = html.split('<div class="textWrap"')
    for idx, ch in enumerate(chunks[1:], 1):
        block = chunks[idx - 1][-500:] + ch[:2600]
        ptype_m = re.search(r'class="property-type"[^>]*>(.*?)</div>', ch, re.S)
        title_m = re.search(r'class="title"[^>]*>(.*?)</div>', ch, re.S)
        addr_m = re.search(r'class="address"[^>]*>(.*?)</div>', ch, re.S)
        if not title_m or not addr_m:
            continue
        props = dict(
            (_clean(k), _clean(v))
            for k, v in re.findall(
                r'class="main-property-label"[^>]*>(.*?)</div>\s*<div class="main-property-value"[^>]*>(.*?)</div>',
                ch, re.S,
            )
        )
        link_m = re.search(r'href="([^"]+)"[^>]*class="offer-link"', ch)
        img_m = re.search(r'<img[^>]+src="([^"]+)"', block)

        address = _clean(addr_m.group(1))
        plz_m = re.search(r"\b(\d{5})\b", address)
        plz = plz_m.group(1) if plz_m else ""
        href = unescape(link_m.group(1)) if link_m else url
        if href.startswith("/"):
            href = "https://www.wbm.de" + href
        ext_id = re.sub(r"\W+", "", href.rsplit("/", 1)[-1])[-16:] or str(idx)
        img = img_m.group(1) if img_m else ""
        if img.startswith("/"):
            img = "https://www.wbm.de" + img

        lat, lon, sub = geocode_berlin_address(address, cache)
        rent_raw = props.get("Nettokaltmiete:", "")
        area_raw = props.get("Fläche:", "").replace("m²", "").strip()
        avail = props.get("Verfügbar ab:", "")
        ptype = _clean(ptype_m.group(1)) if ptype_m else "Gewerbe"

        out.append({
            "id": f"wbm_{ext_id}",
            "source": "wbm",
            "source_label": "WBM (Landeseigen)",
            "commission_free": True,
            "url": href,
            "title": _clean(title_m.group(1)),
            "description": f"Landeseigener Vermieter (WBM) · Provisionsfrei · {ptype} · Adresse: {address} · Verfügbar ab: {avail}.",
            "image": img,
            "plz": plz,
            "district": sub or "Mitte",
            "address": address,
            "price": rent_raw,
            "area_m2": area_raw,
            "objektart": ptype,
            "lat": lat,
            "lon": lon,
        })
    if not out:
        raise ParseError("WBM: no offers found (empty list or changed markup)")
    return out


ADAPTERS = {
    "gewobag": fetch_gewobag,
    # WBM's Impressum forbids automated queries (found 2026-12-20). It ran before
    # that was known; whether to keep it is the owner's decision.
    "wbm": fetch_wbm,
    "gsg": fetch_gsg,
    "bim": fetch_bim,
}

BLOCKED_BY_TERMS = {
    "gesobau": "Impressum forbids automated queries and reuse in other databases",
    "degewo": "legal notice forbids automated queries and reuse in other databases",
    "stadtundland": "Impressum forbids automated queries; no public list found either",
    "berlinovo": "Impressum forbids electronic processing and use on other websites",
    "howoge": "Impressum allows private use only and forbids republication",
}


def fetch_all_state_landlords() -> list[dict]:
    """Run every registered adapter. One failure never affects the others;
    common.CRAWL_STATUS tells "0 offers" apart from "failed"."""
    GEOCODE_CACHE.parent.mkdir(parents=True, exist_ok=True)
    cache = json.loads(GEOCODE_CACHE.read_text(encoding="utf-8")) if GEOCODE_CACHE.exists() else {}
    out = []
    for source, adapter in ADAPTERS.items():
        out += run_adapter(source, adapter, cache)
    for source, reason in BLOCKED_BY_TERMS.items():
        set_status(source, "skipped", reason=reason)
    GEOCODE_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    for source in ADAPTERS:
        s = CRAWL_STATUS[source]
        print(f"  {source}: {s['count']} offers, {s['status']} {s['reason']}".rstrip())
    return out


if __name__ == "__main__":
    items = fetch_all_state_landlords()
    print(f"Total state-landlord commercial listings: {len(items)}")
    for x in items[:5]:
        print(" ", x["id"], "|", x["district"], "|", x["area_m2"], "m² |", x["price"], "|", x["lat"], x["lon"])

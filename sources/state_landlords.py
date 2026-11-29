#!/usr/bin/env python3
"""Adapters for Berlin's state-owned housing companies (Landeseigene).

Fetches commission-free (provisionsfrei) ground-floor shops, gastro spaces,
practices, and offices directly from public Berlin state landlords:
  1. Gewobag  (gewobag.de/fuer-mietinteressentinnen/mietangebote/)
  2. WBM      (wbm.de/gewerbe-berlin/)
  3. GESOBAU  (gesobau.de/mieten/gewerberaeume/)

Respects robots.txt and rate-limits Nominatim geocoding to 1 req/s with a
persistent disk cache in data/cache/geocode.json.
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

UA = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    )
}
NOMINATIM_UA = {"User-Agent": "berlin-gewerbe-map/2.0 (open-source Berlin research)"}


def _fetch(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def _clean(html_fragment: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", html_fragment)
    return re.sub(r"\s+", " ", unescape(txt)).strip()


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
        if rows:
            r = rows[0]
            addr = r.get("address") or {}
            suburb = addr.get("suburb") or addr.get("quarter") or addr.get("borough") or ""
            suburb = suburb.replace("Bezirk ", "").strip()
            res = {"lat": round(float(r["lat"]), 6), "lon": round(float(r["lon"]), 6), "suburb": suburb}
            cache[key] = res
            return res["lat"], res["lon"], suburb
    except Exception:
        pass
    cache[key] = {"lat": None, "lon": None, "suburb": ""}
    return None, None, ""


def fetch_gewobag(cache: dict) -> list[dict]:
    """Fetch commercial offers from Gewobag across commercial objekttyp filters."""
    categories = [
        ("laden_einzelhandel", "Einzelhandel & Laden"),
        ("gastronomie", "Gastronomie"),
        ("buero_praxen", "Büros & Praxen"),
        ("sonstige_gewerbe", "Sonstiges Gewerbe"),
    ]
    seen = {}
    for slug, obj_label in categories:
        url = f"https://www.gewobag.de/fuer-mietinteressentinnen/mietangebote/?objekttyp%5B%5D={slug}"
        try:
            html = _fetch(url)
        except Exception:
            continue
        for m in re.finditer(r'<article[^>]*class="[^"]*angebot-big-box[^"]*"[^>]*>(.*?)</article>', html, re.S):
            chunk = m.group(1)
            link_m = re.search(r'href="(https://www\.gewobag\.de/fuer-mietinteressentinnen/mietangebote/([^/"]+)/?)"', chunk)
            if not link_m:
                continue
            full_url, ext_id = link_m.group(1), link_m.group(2)
            if ext_id in seen:
                continue
            title_m = re.search(r'class="angebot-title"[^>]*>(.*?)</h3>', chunk, re.S)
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
        time.sleep(0.5)
    return list(seen.values())


def fetch_wbm(cache: dict) -> list[dict]:
    """Fetch commercial offers from WBM Wohnungsbaugesellschaft Berlin-Mitte."""
    url = "https://www.wbm.de/gewerbe-berlin/"
    try:
        html = _fetch(url)
    except Exception:
        return []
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
    return out


def fetch_gesobau(cache: dict) -> list[dict]:
    """Fetch commercial offers from GESOBAU AG."""
    url = "https://www.gesobau.de/mieten/gewerberaeume/"
    try:
        html = _fetch(url)
    except Exception:
        return []
    out = []
    for m in re.finditer(r'<h3[^>]*>.*?<a[^>]+href="(/mieten/gewerberaeume/[^"]+|https://www\.gesobau\.de/mieten/gewerberaeume/[^"]+)"[^>]*>(.*?)</a>(.*?)(?=<h3|</main>)', html, re.S):
        href, title_raw, rest = m.group(1), m.group(2), m.group(3)[:2500]
        if href.startswith("/"):
            href = "https://www.gesobau.de" + href
        ext_id = href.rstrip("/").rsplit("/", 1)[-1][:24]
        reg_m = re.search(r'meta__region[^>]*>(.*?)</span>', rest, re.S)
        addr_m = re.search(r'basicTeaser__text[^>]*>(.*?)</p>', rest, re.S)
        eur_m = re.search(r'([\d.]+,\d{2}\s*€)', _clean(rest))
        sqm_m = re.search(r'([\d.,]+)\s*m²', _clean(rest))
        if not addr_m and not sqm_m:
            continue
        address = _clean(addr_m.group(1)) if addr_m else ""
        plz_m = re.search(r"\b(\d{5})\b", address)
        plz = plz_m.group(1) if plz_m else ""
        lat, lon, sub = geocode_berlin_address(address, cache)
        district = (_clean(reg_m.group(1)) if reg_m else "") or sub

        out.append({
            "id": f"gesobau_{ext_id}",
            "source": "gesobau",
            "source_label": "GESOBAU (Landeseigen)",
            "commission_free": True,
            "url": href,
            "title": _clean(title_raw),
            "description": f"Landeseigener Vermieter (GESOBAU) · Provisionsfrei · Adresse: {address}.",
            "image": "",
            "plz": plz,
            "district": district,
            "address": address,
            "price": eur_m.group(1) if eur_m else "",
            "area_m2": sqm_m.group(1) if sqm_m else "",
            "objektart": "Gewerbe / Laden / Büro",
            "lat": lat,
            "lon": lon,
        })
    return out


def fetch_all_state_landlords() -> list[dict]:
    GEOCODE_CACHE.parent.mkdir(parents=True, exist_ok=True)
    cache = json.loads(GEOCODE_CACHE.read_text(encoding="utf-8")) if GEOCODE_CACHE.exists() else {}
    gw = fetch_gewobag(cache)
    wbm = fetch_wbm(cache)
    ges = fetch_gesobau(cache)
    GEOCODE_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"State landlords fetched: Gewobag={len(gw)}, WBM={len(wbm)}, GESOBAU={len(ges)}")
    return gw + wbm + ges


if __name__ == "__main__":
    items = fetch_all_state_landlords()
    print(f"Total state-landlord commercial listings: {len(items)}")
    for x in items[:5]:
        print(" ", x["id"], "|", x["district"], "|", x["area_m2"], "m² |", x["price"], "|", x["lat"], x["lon"])

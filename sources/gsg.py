"""GSG Berlin (Gewerbehöfe): https://www.gsg.de/immobiliensuche/

One static page holds every offer as a card with address, m² and net €/m².
Checked 2026-12-20: robots.txt allows the path; the Impressum has no clause
on automated access or reuse.
"""
from __future__ import annotations

import re
from urllib.parse import unquote

from .common import LANDLORDS, ParseError, PartialCrawl, clean, fetch, find, geocodable, geocode_berlin_address, plz_of

URL = "https://www.gsg.de/immobiliensuche/"
RE_CARD = re.compile(
    r'data-size="([^"]*)"\s+data-price="([^"]*)"[^>]*>\s*<a class="card" href="([^"]+)"(.*?)</a>', re.S)


def _de(number: str) -> str:
    """'184.23' -> '184,23' (normalize.py parses German numbers); 0 -> ''."""
    try:
        return f"{float(number):.2f}".replace(".", ",") if float(number) > 0 else ""
    except ValueError:
        return ""


def parse(html: str) -> tuple[list[dict], int]:
    """Return (listings without coordinates, number of offers the page announces)."""
    total = re.search(r'<h2 class="type">\s*(\d+)\s+Objekte?\b', html)
    if not total:
        raise ParseError("GSG: offer count not found")
    out = {}
    for size, price, url, card in RE_CARD.findall(html):
        slug = unquote(url.rstrip("/").rsplit("/", 1)[-1]).replace("²", "2")
        slug = re.sub(r"[^a-z0-9]+", "-", slug.lower()).strip("-")
        address = find(r'class="object__address">(.*?)</span>', card)
        kind = find(r'class="object__type">(.*?)<span', card)
        out[slug] = {
            "id": f"gsg_{slug}",
            "source": "gsg",
            "source_label": LANDLORDS["gsg"],
            "commission_free": True,
            "url": url,
            "title": find(r"<h3[^>]*>(.*?)</h3>", card),
            "description": f"Direkt vom Eigentümer (GSG Berlin) · {kind} · Adresse: {address}. "
                           "Nettokaltmiete pro m², zzgl. Nebenkosten.",
            "image": find(r'<img[^>]+src="([^"]+)"', card),
            "plz": plz_of(address),
            "district": address.rsplit("/", 1)[1].strip() if "/ " in address else "",
            "address": address,
            "price": f"{_de(price)} €" if _de(price) else "",
            "area_m2": _de(size),
            "objektart": clean(kind),
            "lat": None,
            "lon": None,
        }
    return list(out.values()), int(total.group(1))


def fetch_gsg(cache: dict) -> list[dict]:
    items, total = parse(fetch(URL, timeout=40))
    for l in items:
        l["lat"], l["lon"], suburb = geocode_berlin_address(geocodable(re.sub(
            r"^.*GSG-HOF\s+", "", l["address"])), cache)
        l["district"] = l["district"] or suburb
    if len(items) != total:
        raise PartialCrawl(f"read {len(items)} of {total} announced offers", items)
    return items

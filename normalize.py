#!/usr/bin/env python3
"""
Normalize scraped listings: turn the raw Kleinanzeigen strings into numbers
the map can filter and sort on. Stdlib only, idempotent.

Adds per listing:
  price_eur     float | None   parsed number from "2.640 €", "95.000 € VB"
  negotiable    bool           "VB" present
  area_sqm      float | None   from area_m2, else first "NNN m²" in the title
  area_source   "listing" | "title" | None
  listing_type  "rent" | "sale" | "coworking" | "virtual_office" | "other"
  price_kind    "monthly" | "per_sqm" | "purchase" | None
  eur_per_sqm   float | None   monthly rent per m² (rent listings only)

The category is "Gewerbeimmobilien > mieten", but in practice it also holds
business transfers (Ablöse/Verkauf), virtual-office address services and
used steel halls. Those are classified here so the UI can hide them.

Usage:
    python3 normalize.py            # rewrites data/listings.json in place
"""

import json
import re
from pathlib import Path

LISTINGS = Path(__file__).parent / "data" / "listings.json"

# prices at or above this are almost certainly a purchase price / Ablöse,
# not a monthly rent (largest real rent in the data set is ~10.6k)
SALE_PRICE_MIN = 30_000
# a "rent" below this with no virtual-office wording is a €/m² quote
PER_SQM_PRICE_MAX = 60

RE_NUMBER = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?")
RE_AREA_IN_TEXT = re.compile(
    r"(?:ca\.?\s*)?(\d{1,3}(?:\.\d{3})+|\d+(?:,\d+)?)\s*(?:m²|m2|qm|m\")",
    re.I,
)
RE_VIRTUAL = re.compile(
    r"virtual\s*office|gesch(ä|ae)ftsadresse|firmensitz|business\s*adresse", re.I
)
# desks and serviced offices: rented per seat, so €/m² is meaningless
RE_COWORK = re.compile(
    r"co-?working|flex\s*-?desk|fix\s*-?desk|hot\s*-?desk|private\s+desk|shared\s+office|"
    r"\bregus\b|design\s+offices|\bspaces\b|\bsignature\b|wework|mindspace|"
    r"business\s*-?cent(?:er|re)|bürogemeinschaft|\barbeitsplatz\b|"
    r"büroraum\s+für\s+\d+\s+person|offene\s+arbeitsplätze|"
    # "mit 2 Arbeitsplätzen", "2-3 Arbeitsplätze" = desks; "20 Arbeitsplätze" = office
    r"\b[1-6](?:\s*-\s*[1-6])?\s+arbeitsplätze", re.I
)
RE_SALE = re.compile(
    r"zu\s+verkaufen|zum\s+verkauf\b|notverkauf|\bverkaufe\b|ablöse|renditeobjekt|"
    r"kaufpreis|kapitalanlage", re.I
)
RE_OTHER = re.compile(
    r"stahlhalle|ankauf\s+und\s+demontage|hallentragwerk|franchise|"
    r"photovoltaik|solar-?investment|solaranlage", re.I
)


def parse_de_number(s: str) -> float | None:
    """'2.640' -> 2640.0, '138,92' -> 138.92, '1.000' -> 1000.0"""
    if not s:
        return None
    m = RE_NUMBER.search(s)
    if not m:
        return None
    return float(m.group(0).replace(".", "").replace(",", "."))


def area_from_text(text: str) -> float | None:
    m = RE_AREA_IN_TEXT.search(text or "")
    if not m:
        return None
    v = parse_de_number(m.group(1))
    return v if v and 3 <= v <= 50_000 else None


def classify(title: str, price: float | None) -> str:
    if RE_VIRTUAL.search(title):
        return "virtual_office"
    if RE_COWORK.search(title):
        return "coworking"
    if RE_OTHER.search(title):
        return "other"
    if (price is not None and price >= SALE_PRICE_MIN) or RE_SALE.search(title):
        return "sale"
    return "rent"


def normalize(l: dict) -> dict:
    raw_price = l.get("price") or ""
    price = parse_de_number(raw_price)
    l["price_eur"] = price
    l["negotiable"] = "VB" in raw_price

    area = parse_de_number(l.get("area_m2") or "")
    source = "listing" if area else None
    if not area:
        area = area_from_text(l.get("title", ""))
        source = "title" if area else None
    l["area_sqm"] = area
    l["area_source"] = source

    kind = classify(l.get("title", ""), price)
    l["listing_type"] = kind

    if price is None:
        l["price_kind"] = None
    elif kind == "sale":
        l["price_kind"] = "purchase"
    elif kind == "rent" and price <= PER_SQM_PRICE_MAX:
        l["price_kind"] = "per_sqm"
    else:
        l["price_kind"] = "monthly"

    eps = None
    if kind == "rent" and price is not None:
        if l["price_kind"] == "per_sqm":
            eps = price
        elif area:
            eps = price / area
    l["eur_per_sqm"] = round(eps, 2) if eps is not None else None
    return l


def main() -> None:
    listings = json.loads(LISTINGS.read_text(encoding="utf-8"))
    for l in listings:
        normalize(l)
    LISTINGS.write_text(
        json.dumps(listings, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    from collections import Counter
    c = Counter(l["listing_type"] for l in listings)
    print(f"normalized {len(listings)} listings: {dict(c)}")
    print(f"  with area: {sum(1 for l in listings if l['area_sqm'])}, "
          f"with €/m²: {sum(1 for l in listings if l['eur_per_sqm'])}")


if __name__ == "__main__":
    main()

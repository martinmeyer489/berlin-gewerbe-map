#!/usr/bin/env python3
"""
Normalize scraped listings: turn the raw Kleinanzeigen strings into numbers
the map can filter and sort on. Stdlib only, idempotent.

Adds per listing:
  price_eur       float | None   parsed number from "2.640 €", "95.000 € VB"
  negotiable      bool           "VB" present
  area_sqm        float | None   from area_m2, else the title, else a labelled total in the description
  price_source    "listing" | "title" | "description" | None (not "listing" = read from text)
  area_source     "listing" | "title" | "description" | None
  listing_type    "rent" | "sale" | "coworking" | "virtual_office" | "other"
  price_kind      "monthly" | "per_sqm" | "purchase" | None
  eur_per_sqm     float | None   monthly rent per m² (rent listings only)
  space_category  "retail_gastro" | "office" | "industrial" | "other"
  floor_hint      "ground" | "upper_or_basement" | "unknown"
  signals         dict[str,bool] gastro/exhaust/terrace/shopfront/ablose flags
  days_on_market  int            days between first_seen and last_seen

The category is "Gewerbeimmobilien > mieten", but in practice it also holds
business transfers (Ablöse/Verkauf), virtual-office address services and
used steel halls. Those are classified here so the UI can hide them.

Usage:
    python3 normalize.py            # rewrites data/listings.json in place
"""

import json
import re
from datetime import date
from pathlib import Path

LISTINGS = Path(__file__).parent / "data" / "listings.json"

# prices at or above this are almost certainly a purchase price / Ablöse,
# not a monthly rent (largest real rent in the data set is ~10.6k)
SALE_PRICE_MIN = 30_000
# a "rent" below this with no virtual-office wording is a €/m² quote;
# values <= 2 € are Kleinanzeigen "Preis auf Anfrage" placeholders
PER_SQM_PRICE_MIN = 3
PER_SQM_PRICE_MAX = 60

RE_NUMBER = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?")
RE_AREA_IN_TEXT = re.compile(
    r"(?:ca\.?\s*)?(\d{1,3}(?:\.\d{3})+|\d+(?:,\d+)?)\s*(?:m²|m2|qm|m\")",
    re.I,
)
NUM = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)"
SQM = r"(?:m²|m2\b|qm\b|quadratmeter)"
# "240-350 m²", "ab 200 m²", "bis 90 m²": the size of the offer is not known
RE_AREA_RANGE = re.compile(
    rf"(?:\bab|\bbis(?:\s+zu)?|\bvon|\bzwischen|\d\s*(?:m²|m2|qm)?\s*[-–/+]|\d\s*(?:m²|m2|qm)?\s*(?:und|oder|bis))"
    rf"\s*(?:ca\.?\s*)?{NUM}\s*{SQM}|teilbar", re.I)
# Description: only a labelled total counts, never a room, a plot or a lower bound
RE_AREA_LABELLED = re.compile(
    r"(?<![a-zäöüß])(?:gesamt(?:e\s+)?(?:fläche|mietfläche|nutzfläche)|(?:gesamt)?mietfläche|nutzfläche|gewerbefläche|"
    r"vermietbare\s+fläche|bürofläche|ladenfläche|größe)"
    rf"(?:\s+beträgt|\s+von|\s+umfasst)?\s*:?\s*(?:insgesamt\s+)?(?:ca\.?\s*|rund\s+)?{NUM}\s*{SQM}"
    r"(?!\s*(?:bis|[-–+]))", re.I)
EURO = r"(?:€|euro\b|eur\b)"
PER_SQM = rf"(?:/|pro|je|per)\s*{SQM}"
RE_RENT_LABELLED = re.compile(
    r"(?<![a-zäöüß])(?:netto-?\s?kaltmiete|kaltmiete|nettomiete|grundmiete|monatsmiete|miete|mietpreis)"
    rf"(?:\s*\(?\s*(?:netto|kalt|monatlich|mtl\.?|pro\s+monat)\s*\)?)*(?:\s+(?:beträgt|von|liegt\s+bei))?\s*:?\s*"
    rf"(?:ca\.?\s*)?{NUM}\s*(?:,-+\s*)?{EURO}\s*({PER_SQM})?", re.I)
RE_TITLE_PER_SQM = re.compile(rf"(\bab\s+)?{NUM}\s*(?:,-+\s*)?{EURO}\s*{PER_SQM}", re.I)
RE_VIRTUAL = re.compile(
    r"virtual\s*office|gesch(ä|ae)ftsadresse|business\s*adresse", re.I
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

# Property & café-readiness signal regexes
RE_RETAIL_GASTRO = re.compile(
    r"laden(?:lokal|fläche|geschäft)?|einzelhandel|kiosk|verkaufsfläche|"
    r"gastro(?:nomie|fläche|betrieb)?|caf[eé]|bistro|restaurant|imbiss|"
    r"bäckerei|konditorei|schaufenster|eckladen|eckgeschäft|\bbar\b|kneipe",
    re.I,
)
RE_INDUSTRIAL = re.compile(
    r"\blager(?:halle|fläche|raum)?\b|\bhalle\b|produktion|werkstatt|"
    r"logistik|stellplatz|tiefgarage|\bgarage\b|manufaktur",
    re.I,
)
RE_OFFICE = re.compile(
    r"\bbüro(?:fläche|raum|räume|etage)?\b|\boffice\b|kanzlei|praxis(?:fläche)?|"
    r"atelier|schulung|seminar|arbeitsplatz|arbeitsplätze",
    re.I,
)
RE_GROUND_FLOOR = re.compile(
    r"\berdgeschoss\b|\beg\b|straßenebene|ebenerdig|ladenlokal|ladengeschäft|"
    r"schaufenster|eckladen|eckgeschäft|\bkiosk\b",
    re.I,
)
RE_UPPER_BASEMENT = re.compile(
    r"\b\d+\.\s*og\b|\bog\b|obergeschoss|dachgeschoss|\bdg\b|"
    r"souterrain|\bkeller\b|untergeschoss|\bug\b|büroetage",
    re.I,
)
RE_EXISTING_GASTRO = re.compile(
    r"gastro(?:nomie|fläche|betrieb|küche)?|caf[eé]|bistro|restaurant|"
    r"imbiss|bäckerei|konditorei|schank|speisewirtschaft|vollküche|konzession",
    re.I,
)
RE_NO_GASTRO = re.compile(
    r"kein(?:e)?\s+gastro(?:nomie)?|gastronomie\s+nicht\s+mögl|"
    r"nicht\s+für\s+gastro(?:nomie)?|ohne\s+gastro(?:nomie)?",
    re.I,
)
RE_EXHAUST = re.compile(
    r"abluft|fettabscheider|dunstabzug|küchenabluft|gastro-?lüftung", re.I
)
RE_TERRACE = re.compile(
    r"terrasse|außenbereich|außengastro|außensitz|freisitz|schanigarten|"
    r"vorgarten|straßencaf[eé]|sommerterrasse",
    re.I,
)
RE_SHOPFRONT = re.compile(
    r"schaufenster|ecklage|eckladen|eckgeschäft|laufkundschaft|"
    r"passanten|fußgängerzone|1a-lage",
    re.I,
)
RE_ABLOSE = re.compile(r"ablöse|abstand|übernahme|inventar", re.I)
RE_COMMISSION_FREE = re.compile(r"provisionsfrei|ohne\s+provision|direkt\s+vom\s+eigentümer", re.I)
RE_HIGH_CEILING = re.compile(r"deckenhöhe\s*(?:ca\.?\s*)?(?:[3456](?:[.,]\d+)?)\s*m|hohe\s+decken|altbau.*stuck", re.I)
RE_BARRIER_FREE = re.compile(r"barrierefrei|stufenlos|behindertengerecht|personenaufzug|\baufzug\b|fahrstuhl", re.I)


def extract_cafe_properties(l: dict) -> dict:
    """Extract space category, floor hint, and physical capability signals."""
    title = l.get("title") or ""
    desc = l.get("description") or ""
    obj_art = (l.get("objektart") or "").lower()
    text = f"{title} {desc}".strip()

    # 1) Structured objektart from portal takes precedence when unambiguous
    if any(k in obj_art for k in ("gastronomie", "einzelhandel", "laden", "kiosk")):
        space_category = "retail_gastro"
    elif any(k in obj_art for k in ("lager", "halle", "produktion")):
        space_category = "industrial"
    elif any(k in obj_art for k in ("büro", "prax")):
        space_category = "retail_gastro" if RE_RETAIL_GASTRO.search(title) else "office"
    elif RE_INDUSTRIAL.search(title) and not RE_RETAIL_GASTRO.search(title):
        space_category = "industrial"
    elif RE_RETAIL_GASTRO.search(title) or (
        RE_RETAIL_GASTRO.search(desc) and not RE_OFFICE.search(title)
    ):
        space_category = "retail_gastro"
    elif RE_OFFICE.search(title) or RE_OFFICE.search(desc):
        space_category = "office"
    elif RE_INDUSTRIAL.search(desc):
        space_category = "industrial"
    else:
        space_category = "other"

    # 2) Structured floor (etage) from detail page, else regex
    etage_raw = str(l.get("etage") or "").strip().lower()
    g_title, u_title = bool(RE_GROUND_FLOOR.search(title)), bool(RE_UPPER_BASEMENT.search(title))
    g_text, u_text = bool(RE_GROUND_FLOOR.search(text)), bool(RE_UPPER_BASEMENT.search(text))
    if etage_raw in ("0", "eg", "erdgeschoss", "parterre"):
        floor_hint = "ground"
    elif etage_raw and (etage_raw.lstrip("-").isdigit() and int(etage_raw) != 0):
        floor_hint = "upper_or_basement"
    elif g_title and not u_title:
        floor_hint = "ground"
    elif u_title and not g_title:
        floor_hint = "upper_or_basement"
    elif g_text and not u_text:
        floor_hint = "ground"
    elif u_text and not g_text:
        floor_hint = "upper_or_basement"
    else:
        floor_hint = "unknown"

    no_gastro = bool(RE_NO_GASTRO.search(text))
    existing_gastro = (bool(RE_EXISTING_GASTRO.search(text)) or "gastronomie" in obj_art) and not no_gastro
    prov_raw = (l.get("provision_raw") or "").lower()
    commission_free = bool(
        l.get("commission_free")
        or "provisionsfrei" in prov_raw
        or "nein" in prov_raw
        or RE_COMMISSION_FREE.search(text)
    )
    signals = {
        "existing_gastro": existing_gastro,
        "no_gastro": no_gastro,
        "has_exhaust": bool(RE_EXHAUST.search(text)),
        "has_terrace": bool(RE_TERRACE.search(text)),
        "has_shopfront": bool(RE_SHOPFRONT.search(text)),
        "has_ablose": bool(RE_ABLOSE.search(text)),
        "commission_free": commission_free,
        "high_ceiling": bool(RE_HIGH_CEILING.search(text)),
        "barrier_free": bool(RE_BARRIER_FREE.search(text)),
    }

    days_on_market = 0
    fs, ls = l.get("first_seen"), l.get("last_seen")
    if fs and ls:
        try:
            days_on_market = max(0, (date.fromisoformat(ls) - date.fromisoformat(fs)).days)
        except ValueError:
            days_on_market = 0

    return {
        "space_category": space_category,
        "floor_hint": floor_hint,
        "signals": signals,
        "commission_free": commission_free,
        "days_on_market": days_on_market,
    }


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


def area_from_description(text: str) -> float | None:
    """The labelled total area, if the text names exactly one."""
    values = {parse_de_number(v) for v in RE_AREA_LABELLED.findall(text or "")}
    v = values.pop() if len(values) == 1 else None
    return v if v and 5 <= v <= 50_000 else None


def rent_from_text(title: str, desc: str) -> tuple[float | None, str | None]:
    """(rent, "title" | "description"): €/m² or a monthly rent, as stated.

    Lower bounds ("ab 15 €/m²") and texts naming several rents are ignored.
    """
    per_sqm = RE_TITLE_PER_SQM.findall(title or "")
    if len(per_sqm) == 1 and not per_sqm[0][0]:
        v = parse_de_number(per_sqm[0][1])
        if PER_SQM_PRICE_MIN <= v <= PER_SQM_PRICE_MAX:
            return v, "title"
    found = {(parse_de_number(v), bool(unit)) for v, unit in RE_RENT_LABELLED.findall(desc or "")}
    if len(found) == 1:
        v, unit = found.pop()
        # a value that contradicts its own unit would be misread further down
        if (PER_SQM_PRICE_MIN <= v <= PER_SQM_PRICE_MAX) if unit else (100 <= v < SALE_PRICE_MIN):
            return v, "description"
    return None, None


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
    exact = source != "title" or not RE_AREA_RANGE.search(l.get("title", ""))
    if not area:
        area = area_from_description(l.get("description", ""))
        source = "description" if area else None
    l["area_sqm"] = area
    l["area_source"] = source

    kind = classify(l.get("title", ""), price)
    l["listing_type"] = kind

    # "1 €" / "1 € VB" in Kleinanzeigen rentals is a placeholder for "price on request"
    if kind == "rent" and price is not None and price < PER_SQM_PRICE_MIN:
        price = None
    l["price_source"] = "listing" if price is not None else None
    if kind == "rent" and price is None:
        price, l["price_source"] = rent_from_text(l.get("title", ""), l.get("description", ""))
    l["price_eur"] = price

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
        elif area and exact:  # "240-350 m²" has no meaningful €/m²
            eps = price / area
    l["eur_per_sqm"] = round(eps, 2) if eps is not None else None
    props = extract_cafe_properties(l)
    l["space_category"] = props["space_category"]
    l["floor_hint"] = props["floor_hint"]
    l["signals"] = props["signals"]
    l["commission_free"] = props["commission_free"]
    l["days_on_market"] = props["days_on_market"]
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

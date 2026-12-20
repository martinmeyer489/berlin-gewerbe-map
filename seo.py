#!/usr/bin/env python3
"""Render the static search-engine pages from the exported data (stdlib only).

    python3 seo.py                  # data/ -> seo_out/ (git-ignored), run by pipeline.sh
    python3 seo.py --data DIR --out DIR

Pages: rents per district and space type, one page per district with enough data, state-owned
landlords, the change-of-use guide, robots.txt, sitemap.xml and the 404 page.
Everything is built and checked in a new release folder first; then the link seo_out/current is
switched in one step. Any error leaves the pages that are online untouched.

Rationale, keywords and thresholds: docs/SEO.md. Base URL: web/public/site.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).parent
DATA = HERE / "data"
OUT = HERE / "seo_out"
SITE_FILE = HERE / "web" / "public" / "site.json"
GUIDE_FILE = HERE / "seo_pages" / "nutzungsaenderung.html"
LEGAL_DIR = HERE / "legal"

# ---- thresholds (docs/SEO.md explains them)
ENTER_N = 20            # a district gets a page from this many priced offers on ...
LEAVE_N = 14            # ... keeps it while it has this many ...
FLOOR_N = 8             # ... loses it at once below this ...
GRACE_DAYS = 14         # ... and after this many days between FLOOR_N and LEAVE_N
MIN_CELL = 5            # fewer offers: no median is published
MIN_BERLIN = 100        # fewer priced offers in all of Berlin: the data is broken, publish nothing
MAX_AGE_DAYS = 30       # rent figures use ads seen within this many days of the newest data
SUPPLY_DAYS = 3         # "current supply": seen within this many days of the newest data
EPS_RANGE = (3, 100)    # €/m² outside is a typo, a desk or a takeover price
MIN_AREA = 10           # m²; smaller "spaces" are desks

TYPES = {"office": "Büro & Praxis", "retail_gastro": "Laden & Gastronomie",
         "industrial": "Lager, Werkstatt & Produktion", "other": "Ohne klare Zuordnung"}

# Districts people search for (the boroughs before the 2001 reform) and the Ortsteile in them
STADTTEILE = {
    "Mitte": ["Mitte"],
    "Tiergarten & Moabit": ["Tiergarten", "Moabit", "Hansaviertel"],
    "Wedding & Gesundbrunnen": ["Wedding", "Gesundbrunnen"],
    "Friedrichshain": ["Friedrichshain"],
    "Kreuzberg": ["Kreuzberg"],
    "Prenzlauer Berg": ["Prenzlauer Berg"],
    "Pankow": ["Pankow", "Niederschönhausen", "Rosenthal", "Wilhelmsruh", "Blankenfelde", "Buch",
               "Französisch Buchholz"],
    "Weißensee": ["Weißensee", "Blankenburg", "Heinersdorf", "Karow", "Stadtrandsiedlung Malchow"],
    "Charlottenburg": ["Charlottenburg", "Westend", "Charlottenburg-Nord"],
    "Wilmersdorf": ["Wilmersdorf", "Halensee", "Schmargendorf", "Grunewald"],
    "Spandau": ["Spandau", "Haselhorst", "Siemensstadt", "Staaken", "Gatow", "Kladow", "Hakenfelde",
                "Falkenhagener Feld", "Wilhelmstadt"],
    "Steglitz": ["Steglitz", "Lichterfelde", "Lankwitz"],
    "Zehlendorf": ["Zehlendorf", "Dahlem", "Nikolassee", "Wannsee", "Schlachtensee"],
    "Schöneberg": ["Schöneberg", "Friedenau"],
    "Tempelhof": ["Tempelhof", "Mariendorf", "Marienfelde", "Lichtenrade"],
    "Neukölln": ["Neukölln", "Britz", "Buckow", "Rudow", "Gropiusstadt"],
    "Treptow": ["Alt-Treptow", "Plänterwald", "Baumschulenweg", "Niederschöneweide", "Johannisthal",
                "Adlershof", "Altglienicke", "Bohnsdorf"],
    "Köpenick": ["Köpenick", "Oberschöneweide", "Friedrichshagen", "Rahnsdorf", "Grünau", "Müggelheim",
                 "Schmöckwitz"],
    "Marzahn": ["Marzahn", "Biesdorf"],
    "Hellersdorf": ["Hellersdorf", "Kaulsdorf", "Mahlsdorf"],
    "Lichtenberg": ["Lichtenberg", "Friedrichsfelde", "Karlshorst", "Rummelsburg", "Fennpfuhl"],
    "Hohenschönhausen": ["Alt-Hohenschönhausen", "Neu-Hohenschönhausen", "Malchow", "Wartenberg",
                         "Falkenberg"],
    "Reinickendorf": ["Reinickendorf", "Tegel", "Konradshöhe", "Heiligensee", "Frohnau", "Hermsdorf",
                      "Waidmannslust", "Lübars", "Wittenau", "Märkisches Viertel", "Borsigwalde"],
}
STADTTEIL_OF = {o: s for s, os_ in STADTTEILE.items() for o in os_}

RENTS = "/gewerbemieten-berlin"
LANDLORDS = "/landeseigene-gewerbeflaechen-berlin"
GUIDE = "/nutzungsaenderung-berlin"
CHECKED = "20. Dezember 2026"   # when the facts and links in LANDLORD_FACTS were last checked

BETEILIGUNG = ("https://www.berlin.de/sen/finanzen/vermoegen/beteiligungen/beteiligungsbericht/"
               "beteiligungsbericht-2026.pdf")
# key (source in listings.json, or None when we don't collect it), name, owner, url, facts
LANDLORD_FACTS = [
    ("gewobag", "Gewobag", "Land Berlin 96,69 %, Rest eigene Anteile",
     "https://www.gewobag.de/fuer-mietinteressentinnen/mietangebote-finden/gewerbe/",
     "Nennt selbst knapp 2.000 Gewerbeeinheiten auf rund 260.000 m², darunter Läden im Erdgeschoss, "
     "Bürogebäude, Einkaufspassagen und Ärztehäuser."),
    (None, "HOWOGE", "Land Berlin 100 %",
     "https://www.howoge.de/immobiliensuche/gewerberaumsuche.html",
     "Führt freie Gewerberäume in einer eigenen Liste und zeigt dort auch Flächen in Neubauprojekten."),
    (None, "degewo", "Land Berlin 100 %", "https://www.degewo.de/immosuche/gewerbe",
     "Hat eine eigene Online-Suche nur für Gewerbeflächen."),
    (None, "GESOBAU", "Land Berlin 100 %", "https://www.gesobau.de/mieten/gewerberaeume/",
     "Bietet Büro-, Lager- und Praxisräume auf einer eigenen Seite an. Der Wohnungsbestand liegt laut "
     "Land Berlin vor allem im Berliner Norden."),
    (None, "STADT UND LAND", "Land Berlin 100 %",
     "https://www.stadtundland.de/mieten/gewerbeimmobilien",
     "Nennt als Schwerpunkte Neukölln, Tempelhof-Schöneberg, Treptow und Hellersdorf. Statt einer "
     "Angebotsliste stehen dort Ansprechpersonen für die Gewerbevermietung."),
    ("wbm", "WBM", "Land Berlin 100 %", "https://www.wbm.de/gewerbe-berlin/",
     "Nennt mehr als 314.000 m² Gewerbefläche in Mitte, Friedrichshain, Kreuzberg und Spandau."),
    ("bim", "BIM Berliner Immobilienmanagement", "Land Berlin 100 %",
     "https://www.bim-berlin.de/landesimmobilien/angebote/vermietungsobjekte",
     "Keine Wohnungsgesellschaft: Die BIM betreut einen großen Teil der landeseigenen Immobilien und "
     "vermietet daraus Büros, Läden und Lagerflächen. Mieten stehen in der Regel nicht in der Liste."),
]
GSG_FACT = ("gsg", "GSG Berlin", "privat (CPI Property Group)", "https://www.gsg.de/immobiliensuche/",
            "1965 vom Senat mitgegründet, aber seit 2007 nicht mehr im Besitz des Landes. Nennt mehr als "
            "40 Standorte in Berlin, vor allem Gewerbehöfe, mit rund 1 Million m².")
SOURCE_NAMES = {"gewobag": "Gewobag", "wbm": "WBM", "bim": "BIM", "gsg": "GSG Berlin",
                "howoge": "HOWOGE", "gesobau": "GESOBAU"}

MONTHS = ("Januar Februar März April Mai Juni Juli August September Oktober November Dezember").split()


class SeoError(Exception):
    """The data is not good enough to publish; the pages online stay as they are."""


# ------------------------------------------------------------------ formatting

def e(v) -> str:
    return escape(str(v), quote=True)


def num(v, digits: int = 0) -> str:
    return f"{v:,.{digits}f}".translate(str.maketrans(",.", ".,"))


def eur(v) -> str:
    return num(v, 2) + " €"


def de_date(iso: str) -> str:
    y, m, d = map(int, iso.split("-"))
    return f"{d}. {MONTHS[m - 1]} {y}"


def slugify(name: str) -> str:
    s = name.lower().translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}))
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def plural(n: int, one: str, many: str) -> str:
    return f"{num(n)} {one if n == 1 else many}"


def district_path(name: str) -> str:
    return f"{RENTS}/{slugify(name)}"


# ------------------------------------------------------------------ data

def in_ring(x: float, y: float, ring: list) -> bool:
    inside = False
    for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def in_geometry(x: float, y: float, geo: dict) -> bool:
    polys = geo["coordinates"] if geo["type"] == "MultiPolygon" else [geo["coordinates"]]
    return any(in_ring(x, y, p[0]) and not any(in_ring(x, y, h) for h in p[1:]) for p in polys)


class AreaIndex:
    """Which area contains a point. Independent of assess.py, which may have failed or lag behind."""

    def __init__(self, features: list[dict], key: str = "plr_id"):
        self.items = []
        for f in features:
            geo = f["geometry"]
            polys = geo["coordinates"] if geo["type"] == "MultiPolygon" else [geo["coordinates"]]
            xs = [p[0] for poly in polys for p in poly[0]]
            ys = [p[1] for poly in polys for p in poly[0]]
            self.items.append((min(xs), max(xs), min(ys), max(ys), geo, f["properties"][key]))

    def find(self, lat, lon) -> str | None:
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
            return None
        for x0, x1, y0, y1, geo, name in self.items:
            if x0 <= lon <= x1 and y0 <= lat <= y1 and in_geometry(lon, lat, geo):
                return name
        return None


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise SeoError(f"{path.name}: {err}") from err


def days_between(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def providers(ad: dict) -> set[str]:
    return {ad.get("source") or "kleinanzeigen"} | {s.get("provider") for s in ad.get("sources") or []}


def stats(values: list[float]) -> dict | None:
    """Median and middle half; None when the sample is too small to publish."""
    if len(values) < MIN_CELL:
        return None
    q1, med, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return {"n": len(values), "median": med, "q1": q1, "q3": q3}


class Group:
    """The rent offers of one area."""

    def __init__(self, ads: list[dict], newest: str):
        self.ads = ads
        self.priced = [a for a in ads if usable_rent(a)]
        self.n = len(self.priced)
        self.all = stats([a["eur_per_sqm"] for a in self.priced])
        self.by_type = {t: stats([a["eur_per_sqm"] for a in self.priced if a.get("space_category") == t])
                        for t in TYPES}
        self.n_type = Counter(a.get("space_category") for a in self.priced)
        self.supply = [a for a in ads if not a.get("stale")
                       and days_between(a["last_seen"], newest) <= SUPPLY_DAYS]
        self.supply_type = Counter(a.get("space_category") for a in self.supply)

    def dominant(self) -> tuple[str, int] | None:
        """A single direct landlord behind a quarter or more of the sample."""
        c = Counter(p for a in self.priced for p in providers(a) if p in SOURCE_NAMES)
        top = c.most_common(1)
        return top[0] if top and top[0][1] >= self.n / 4 else None


def usable_rent(ad: dict) -> bool:
    v, area = ad.get("eur_per_sqm"), ad.get("area_sqm")
    return (isinstance(v, (int, float)) and EPS_RANGE[0] <= v <= EPS_RANGE[1]
            and (area is None or area >= MIN_AREA))


class Model:
    def __init__(self, data: Path):
        listings = read_json(data / "listings.json")
        if not isinstance(listings, list) or not listings:
            raise SeoError("listings.json is empty")
        self.kieze = read_json(data / "kieze.json")
        ortsteil = read_json(data / "kiez_ortsteil.json")
        index = AreaIndex(read_json(data / "layers" / "kieze.geojson")["features"])
        self.kiez_of = {pid: STADTTEIL_OF.get(o) for pid, o in ortsteil.items()}
        seen = {l["last_seen"] for l in listings if re.fullmatch(r"\d{4}-\d\d-\d\d", l.get("last_seen") or "")}
        if not seen:
            raise SeoError("no ad has a last_seen date")
        self.newest = max(seen)
        groups = defaultdict(list)
        rent = []
        for l in listings:
            if l.get("listing_type") != "rent" or l.get("last_seen") not in seen:
                continue
            if days_between(l["last_seen"], self.newest) > MAX_AGE_DAYS:
                continue
            rent.append(l)
            name = self.kiez_of.get(index.find(l.get("lat"), l.get("lon")))
            if name:
                groups[name].append(l)
        self.berlin = Group(rent, self.newest)
        if self.berlin.n < MIN_BERLIN:
            raise SeoError(f"only {self.berlin.n} offers with a usable rent, need {MIN_BERLIN}")
        self.districts = {s: Group(groups[s], self.newest) for s in STADTTEILE}
        # for the map's Ortsteil filter: the label most ads use, if it names a place in the district
        # (many ads in Moabit or Wedding only say "Mitte", after the borough)
        names = {s: {o.replace("ß", "ss") for o in os_} | {s} for s, os_ in STADTTEILE.items()}
        self.labels = {s: Counter(a["district"] for a in g.supply
                                  if (a.get("district") or "").replace("ß", "ss") in names[s]).most_common(1)
                       for s, g in self.districts.items()}

    def map_link(self, name: str) -> str | None:
        top = self.labels.get(name)
        return f"/#ortsteil={quote(top[0][0])}" if top else None


def choose_districts(counts: dict[str, int], previous: dict[str, dict], today: str) -> dict[str, dict]:
    """Districts that get a page. Hysteresis keeps a page from flickering around the threshold."""
    out = {}
    for name, n in counts.items():
        old = previous.get(name)
        if n >= (LEAVE_N if old else ENTER_N):
            out[name] = {"since": old["since"] if old else today, "below_since": None}
        elif old and n >= FLOOR_N:
            below = old.get("below_since") or today
            if days_between(below, today) < GRACE_DAYS:
                out[name] = {"since": old["since"], "below_since": below}
    return out


# ------------------------------------------------------------------ HTML

CSS = """
:root{color-scheme:light dark;--bg:hsl(220 20% 98%);--fg:hsl(224 71% 4%);--card:#fff;--muted:hsl(220 9% 40%);
--line:hsl(220 13% 89%);--soft:hsl(220 14% 94%);--accent:hsl(243 75% 55%);--bar:hsl(243 75% 80%)}
@media (prefers-color-scheme:dark){:root{--bg:hsl(222 47% 7%);--fg:hsl(210 40% 96%);--card:hsl(222 47% 10%);
--muted:hsl(215 20% 68%);--line:hsl(217 33% 19%);--soft:hsl(217 33% 16%);--accent:hsl(236 90% 78%);--bar:hsl(239 50% 45%)}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 ui-sans-serif,system-ui,sans-serif;overflow-wrap:break-word}
a{color:var(--accent);text-underline-offset:3px}
a:focus-visible,.scroll:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:4px}
.wrap{max-width:60rem;margin:0 auto;padding:0 1rem}
.skip{position:absolute;left:-999px}.skip:focus{left:1rem;top:.5rem;background:var(--card);padding:.5rem;z-index:1}
header.site{background:var(--card);border-bottom:1px solid var(--line)}
header.site .wrap{display:flex;flex-wrap:wrap;align-items:center;gap:.4rem 1.25rem;padding-top:.6rem;padding-bottom:.6rem}
.brand{display:flex;align-items:center;gap:.6rem;font-weight:800;color:inherit;text-decoration:none}
.brand img{width:2rem;height:2rem}
nav.main{display:flex;flex-wrap:wrap;gap:0 1rem;font-size:.9rem}
nav.main a{color:var(--muted);text-decoration:none;padding:.35rem 0}
nav.main a:hover,nav.main a[aria-current]{color:var(--fg);text-decoration:underline}
.crumbs{font-size:.85rem;color:var(--muted);margin:1rem 0 0}
.crumbs ol{display:flex;flex-wrap:wrap;list-style:none;margin:0;padding:0}
.crumbs li+li::before{content:"›";margin:0 .5rem}
h1{font-size:clamp(1.55rem,5vw,2.15rem);line-height:1.2;letter-spacing:-.02em;margin:.6rem 0 .75rem;text-wrap:balance}
h2{font-size:1.3rem;line-height:1.3;margin:2.4rem 0 .6rem;text-wrap:balance}
h3{font-size:1.05rem;margin:1.6rem 0 .3rem}
p,ul,ol{margin:.6rem 0;max-width:46rem}
li+li{margin-top:.3rem}
.crumbs li+li{margin-top:0}
.lead{font-size:1.1rem}
.meta,.note,small{color:var(--muted);font-size:.875rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:.75rem;padding:.9rem 1.1rem;margin:1rem 0}
.card>:first-child{margin-top:0}.card>:last-child{margin-bottom:0}
.btn{display:inline-block;background:hsl(243 75% 55%);color:#fff;font-weight:600;text-decoration:none;border-radius:.6rem;padding:.6rem 1rem}
.btn:hover{background:hsl(243 75% 47%)}
.scroll{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:.75rem;margin:1rem 0}
table{border-collapse:collapse;width:100%;font-size:.92rem;font-variant-numeric:tabular-nums}
caption{text-align:left;padding:.75rem .9rem 0;color:var(--muted);font-size:.875rem}
th,td{padding:.55rem .9rem;text-align:right;vertical-align:top;border-top:1px solid var(--line);white-space:nowrap}
thead th{border-top:0;color:var(--muted);font-weight:600;vertical-align:bottom;white-space:normal}
th:first-child,td.t{text-align:left}
tbody th{font-weight:600;white-space:normal;min-width:8.5rem}
td small{display:block}
td.t{white-space:normal;min-width:13rem}
tr.total th,tr.total td{background:var(--soft)}
tr.total .range{background:var(--line)}
.range{display:block;position:relative;height:.4rem;min-width:7rem;margin-top:.35rem;background:var(--soft);border-radius:1rem}
.range i{position:absolute;top:0;bottom:0;background:var(--bar);border-radius:1rem}
.range b{position:absolute;top:-.15rem;bottom:-.15rem;width:.2rem;margin-left:-.1rem;background:var(--fg);border-radius:1rem}
.links{columns:2 16rem;padding-left:1.2rem}
@media (max-width:40rem){table{font-size:.85rem}th,td{padding:.5rem .45rem}th:first-child{padding-left:.75rem}
tbody th{min-width:5.5rem}.range{min-width:5rem}}
footer.site{margin-top:3rem;border-top:1px solid var(--line);color:var(--muted);font-size:.85rem;padding:1rem 0 2rem}
"""


class Page:
    def __init__(self, path: str, title: str, description: str, crumbs: list[tuple[str, str]], body: str,
                 jsonld: list[dict] | None = None, index: bool = True):
        self.path, self.title, self.description = path, title, description
        self.crumbs, self.body, self.jsonld, self.index = crumbs, body, jsonld or [], index

    @property
    def file(self) -> str:
        return self.path.lstrip("/") + ".html"

    def content_hash(self) -> str:
        """Changes when the visible content changes, not when only the date does."""
        text = re.sub(r"\d{1,2}\. (?:%s) \d{4}" % "|".join(MONTHS), "", self.title + self.body)
        return hashlib.sha256(text.encode()).hexdigest()[:16]


def script_json(obj: dict) -> str:
    # "<" must not appear in a script element, whatever the data holds
    return ('<script type="application/ld+json">'
            + json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c") + "</script>")


NAV = [("/", "Karte"), (RENTS, "Gewerbemieten"), (LANDLORDS, "Landeseigene Vermieter"),
       (GUIDE, "Nutzungsänderung")]


def render(page: Page, site: dict) -> str:
    base = site["base_url"]
    url = base + page.path
    crumbs = [("/", "Karte"), *page.crumbs]
    ld = list(page.jsonld)
    if page.index:
        ld.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": base + path}
            for i, (path, name) in enumerate(crumbs, 1)]})
    crumb_html = "".join(
        f'<li aria-current="page">{e(n)}</li>' if i == len(crumbs) - 1 else f'<li><a href="{e(p)}">{e(n)}</a></li>'
        for i, (p, n) in enumerate(crumbs))
    nav = "".join(f'<a href="{p}"{" aria-current=page" if p == page.path else ""}>{n}</a>' for p, n in NAV)
    legal = ('<p><a href="/impressum">Impressum</a> · <a href="/datenschutz">Datenschutz</a></p>'
             if site.get("legal_pages") else "")
    head = (f'<link rel="canonical" href="{e(url)}">\n'
            f'<meta property="og:type" content="website">\n<meta property="og:locale" content="de_DE">\n'
            f'<meta property="og:site_name" content="{e(site["name"])}">\n'
            f'<meta property="og:title" content="{e(page.title)}">\n'
            f'<meta property="og:description" content="{e(page.description)}">\n'
            f'<meta property="og:url" content="{e(url)}">\n'
            f'<meta property="og:image" content="{e(base)}/og.png">\n'
            f'<meta name="twitter:card" content="summary_large_image">'
            if page.index else '<meta name="robots" content="noindex">')
    return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(page.title)}</title>
<meta name="description" content="{e(page.description)}">
{head}
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<style>{CSS}</style>
{"".join(script_json(o) for o in ld)}
</head>
<body>
<a class="skip" href="#inhalt">Zum Inhalt</a>
<header class="site"><div class="wrap">
<a class="brand" href="/"><img src="/icon.svg" alt="" width="32" height="32">{e(site["name"])}</a>
<nav class="main" aria-label="Hauptnavigation">{nav}</nav>
</div></header>
<main class="wrap" id="inhalt">
<nav class="crumbs" aria-label="Brotkrumen"><ol>{crumb_html}</ol></nav>
{page.body}
</main>
<footer class="site"><div class="wrap">
<p>Angebotsdaten aus öffentlichen Inseraten, ohne Gewähr. Geodaten: Land Berlin (Datenlizenz Deutschland – Zero)
und © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap-Mitwirkende</a>. Keine Rechtsberatung.</p>
{legal}</div></footer>
</body>
</html>
"""


def scroll_table(label: str, head: str, rows: str, caption: str = "") -> str:
    cap = f"<caption>{caption}</caption>" if caption else ""
    return (f'<div class="scroll" role="region" aria-label="{e(label)}" tabindex="0"><table>{cap}'
            f"<thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>")


def cell(s: dict | None, n: int) -> str:
    if not s:
        return f"<td>–<small>{n} {'Angebot' if n == 1 else 'Angebote'}</small></td>"
    return f"<td>{eur(s['median'])}<small>{num(s['n'])} Angebote</small></td>"


def range_cell(s: dict | None, scale: float) -> str:
    if not s:
        return "<td>–</td>"
    pct = lambda v: f"{min(100, v / scale * 100):.1f}%"
    return (f"<td>{num(s['q1'], 2)} – {eur(s['q3'])}<span class=range aria-hidden=true>"
            f"<i style=\"left:{pct(s['q1'])};width:{min(100, (s['q3'] - s['q1']) / scale * 100):.1f}%\"></i>"
            f"<b style=\"left:{pct(s['median'])}\"></b></span></td>")


def type_rows(g: Group, other: Group | None = None) -> str:
    scale = max([s["q3"] for s in [g.all, *g.by_type.values()] if s] or [1])
    rows = ""
    for t, label in [*TYPES.items(), (None, "Alle Angebote")]:
        s, n = (g.by_type[t], g.n_type[t]) if t else (g.all, g.n)
        if not n:
            continue
        cmp_ = ""
        if other:
            o = other.by_type[t] if t else other.all
            cmp_ = f"<td>{eur(o['median']) if o else '–'}</td>"
        rows += f"<tr{'' if t else ' class=total'}><th scope=row>{e(label)}</th>{cell(s, n)}{range_cell(s, scale)}{cmp_}</tr>"
    return rows


def method_html(m: Model) -> str:
    return f"""<h2 id="methode">So entstehen die Zahlen</h2>
<ul>
<li><strong>Quelle:</strong> öffentliche Mietinserate für Gewerberäume in Berlin, von einem Kleinanzeigenportal
und direkt von Vermietern (Gewobag, WBM, BIM, GSG). Andere große Portale und die meisten Makler fehlen.</li>
<li><strong>Zeitraum:</strong> Inserate, die in den {MAX_AGE_DAYS} Tagen bis zum {de_date(m.newest)} online waren. Mehrfach
eingestellte Räume zählen einmal, soweit sie sich erkennen lassen.</li>
<li><strong>Berechnung:</strong> verlangte Monatsmiete geteilt durch Fläche oder der genannte Quadratmeterpreis.
Wir zeigen den Median: Die Hälfte der Angebote ist günstiger, die Hälfte teurer. Die „mittlere Hälfte“ lässt
das billigste und das teuerste Viertel weg.</li>
<li><strong>Nicht enthalten:</strong> Coworking, virtuelle Büros, Kauf- und Ablöseangebote, Inserate ohne Preis oder
Fläche, Räume unter {MIN_AREA} m² sowie Werte unter {EPS_RANGE[0]} € oder über {EPS_RANGE[1]} € je m².</li>
<li><strong>Kleine Stichproben:</strong> Bei weniger als {MIN_CELL} Angeboten nennen wir keinen Wert.</li>
<li><strong>Grenzen:</strong> Inserate sagen oft nicht, ob Nebenkosten oder Umsatzsteuer enthalten sind. Viele
Standorte sind nur ungefähr (nach Postleitzahl) bekannt, deshalb kann ein Angebot im Nachbarstadtteil landen.
Die Art der Fläche leiten wir aus Kategorie und Text des Inserats ab.</li>
</ul>"""


NOT_OFFICIAL = """Das sind <strong>verlangte Mieten aus Inseraten</strong>, keine abgeschlossenen
Verträge und <strong>kein amtlicher Mietspiegel</strong>."""


def rents_page(m: Model, pages: dict[str, dict], site: dict) -> Page:
    b = m.berlin
    shown = sorted((s for s, g in m.districts.items() if g.all), key=lambda s: -m.districts[s].all["median"])
    scale = max([m.districts[s].all["q3"] for s in shown] or [1])
    rows = ""
    for s in shown:
        g = m.districts[s]
        name = f'<a href="{district_path(s)}">{e(s)}</a>' if s in pages else e(s)
        rows += (f"<tr><th scope=row>{name}</th>{cell(g.all, g.n)}{range_cell(g.all, scale)}"
                 + "".join(cell(g.by_type[t], g.n_type[t]) for t in ("office", "retail_gastro", "industrial"))
                 + "</tr>")
    rows += (f"<tr class=total><th scope=row>Berlin gesamt</th>{cell(b.all, b.n)}{range_cell(b.all, scale)}"
             + "".join(cell(b.by_type[t], b.n_type[t]) for t in ("office", "retail_gastro", "industrial")) + "</tr>")
    missing = [s for s, g in m.districts.items() if not g.all]
    missing_html = (f"<p class=note>Zu wenige Angebote für einen Wert: {e(', '.join(missing))}.</p>" if missing else "")
    linked = [s for s in STADTTEILE if s in pages]
    district_links = ("<h2>Gewerbemieten nach Stadtteil</h2><p>Für diese Stadtteile gibt es eine eigene Seite mit Mieten, "
                      "aktuellem Angebot und Daten zu den Kiezen:</p><ul class=links>"
                      + "".join(f'<li><a href="{district_path(s)}">{e(s)}</a></li>' for s in linked) + "</ul>"
                      if linked else "")
    sentence = "; ".join(f"{TYPES[t]} {eur(b.by_type[t]['median'])}"
                         for t in ("office", "retail_gastro", "industrial") if b.by_type[t])
    body = f"""<h1>Gewerbemieten in Berlin: Angebotsmieten pro m² nach Stadtteil</h1>
<p class="lead">Gewerberäume werden in Berlin derzeit im Median für <strong>{eur(b.all['median'])} pro m² und Monat</strong>
angeboten. Die mittlere Hälfte der Angebote liegt zwischen {eur(b.all['q1'])} und {eur(b.all['q3'])}.</p>
<p class="meta">Stand {de_date(m.newest)} · {plural(b.n, "Angebot", "Angebote")} mit Preis und Fläche</p>
<div class="card"><p>{NOT_OFFICIAL} Was wirklich gezahlt wird, kann darunter oder darüber liegen.
<a href="#methode">So entstehen die Zahlen</a></p></div>

<h2>Mieten nach Art der Fläche</h2>
{scroll_table("Mieten nach Art der Fläche", "<th scope=col>Art der Fläche</th><th scope=col>Median je m²</th><th scope=col>Mittlere Hälfte</th>", type_rows(b), "Angebotsmiete pro m² und Monat, ganz Berlin")}

<h2>Mieten nach Stadtteil</h2>
<p>Der teuerste Stadtteil steht oben. Unter jedem Wert steht, auf wie vielen Angeboten er beruht.
Der Balken zeigt die mittlere Hälfte, der Strich den Median.</p>
{scroll_table("Mieten nach Stadtteil", "<th scope=col>Stadtteil</th><th scope=col>Median je m²</th><th scope=col>Mittlere Hälfte</th><th scope=col>Büro &amp; Praxis</th><th scope=col>Laden &amp; Gastro</th><th scope=col>Lager &amp; Werkstatt</th>", rows, "Angebotsmiete pro m² und Monat")}
{missing_html}
<p class=note>Die Stadtteile folgen den Bezirken vor der Reform von 2001, weil Angebote meist so gesucht werden.
Friedenau zählt zum Beispiel zu Schöneberg, Adlershof zu Treptow.</p>

<h2>Gibt es einen Gewerbemietspiegel für Berlin?</h2>
<p>Nein, einen amtlichen gibt es nicht. Die Senatsverwaltung für Finanzen schrieb im November 2025, dass es für Gewerberäume
keinen Mietspiegel gibt und dass die IHK Berlin ihren früheren „Orientierungsrahmen für Gewerbemieten“ seit vielen Jahren nicht
mehr fortführt
(<a href="https://pardok.parlament-berlin.de/starweb/adis/citat/VT/19/SchrAnfr/S19-24309.pdf">Drucksache 19/24309, Antwort zu Frage 3</a>).
Auch eine systematische staatliche Erfassung der Gewerbemieten fehlt. Gewerbemieten sind frei verhandelbar
(<a href="https://www.berlin.de/ba-charlottenburg-wilmersdorf/verwaltung/service-und-organisationseinheiten/wirtschaftsfoerderung/artikel.1235663.php">Bezirksamt Charlottenburg-Wilmersdorf</a>).</p>
<p>Zum Vergleich taugen deshalb vor allem viele aktuelle Angebote für ähnliche Räume in derselben Lage. Auf der
<a href="/">Karte</a> siehst du sie einzeln, mit Größe und Preis. Wer die Vergleichsmiete für einen Vertrag oder Streit
belastbar braucht, sollte sachverständigen Rat einholen.</p>
{district_links}
{method_html(m)}
<h2>Weiter</h2>
<ul>
<li><a href="{LANDLORDS}">Gewerberäume von landeseigenen Vermietern</a></li>
<li><a href="{GUIDE}">Nutzungsänderung: Passt deine Idee in den Raum?</a></li>
</ul>"""
    desc = (f"Was kosten Gewerberäume in Berlin? Angebotsmieten je m² aus {num(b.n)} Inseraten, nach Stadtteil und Flächenart. "
            f"Mit Methode und Stichprobe, kein amtlicher Mietspiegel.")
    dataset = {"@context": "https://schema.org", "@type": "Dataset",
               "name": "Angebotsmieten für Gewerberäume in Berlin nach Stadtteil",
               "description": f"Median und mittlere Hälfte der verlangten Monatsmieten je Quadratmeter für Gewerberäume in Berlin, "
                              f"berechnet aus {b.n} öffentlichen Inseraten. Keine Vertragsmieten, kein amtlicher Mietspiegel.",
               "url": site["base_url"] + RENTS, "inLanguage": "de", "isAccessibleForFree": True,
               "dateModified": m.newest, "spatialCoverage": "Berlin",
               "variableMeasured": f"Angebotsmiete in Euro je Quadratmeter und Monat ({sentence})"}
    return Page(RENTS, "Gewerbemieten Berlin: Preise pro m² nach Stadtteil", desc,
                [(RENTS, "Gewerbemieten Berlin")], body, [dataset])


def kiez_facts(m: Model, name: str) -> dict:
    ks = [k for pid, k in m.kieze.items() if m.kiez_of.get(pid) == name]
    total = lambda f: sum(k.get(f) or 0 for k in ks)
    brw = [k["brw_eur_sqm"] for k in ks if k.get("brw_eur_sqm")]
    return {"kieze": ks, "population": total("population"), "brw": brw,
            "social": Counter(k.get("social_status_raw") for k in ks),
            "gastro": total("cafes_count") + total("bars_rest_count"), "retail": total("retail_count"),
            "centers": sorted({k["center_name"] for k in ks if k.get("center_name")
                               and k.get("center_type") in ("Hauptzentrum", "Stadtteilzentrum", "Zentrumsbereich",
                                                            "Zentrumsbereichskern", "Zentrumsbereichskern (klein)")})}


SIZES = [(0, 50, "bis 50 m²"), (50, 100, "50 bis 100 m²"), (100, 250, "100 bis 250 m²"), (250, 1e9, "über 250 m²")]


def district_page(m: Model, name: str, pages: dict[str, dict]) -> Page:
    g, b, k = m.districts[name], m.berlin, kiez_facts(m, name)
    loc = f"Berlin-{name}"
    s = g.all
    diff = round((s["median"] / b.all["median"] - 1) * 100)
    versus = ("etwa so viel wie im Berliner Median" if abs(diff) < 3 else
              f"{abs(diff)} % {'mehr' if diff > 0 else 'weniger'} als der Berliner Median von {eur(b.all['median'])}")
    dom = g.dominant()
    dom_html = (f" <strong>Wichtig:</strong> {num(dom[1])} der {num(g.n)} Angebote kommen von {e(SOURCE_NAMES[dom[0]])}. "
                f"Dieser Vermieter prägt die Werte hier stark." if dom else "")
    sup = g.supply
    sizes = [(label, sum(1 for a in sup if a.get("area_sqm") and lo < a["area_sqm"] <= hi)) for lo, hi, label in SIZES]
    sized = sum(n for _, n in sizes)
    types = [f"{plural(g.supply_type[t], 'Angebot', 'Angebote')} {label}" for t, label in (
        ("office", "für Büro oder Praxis"), ("retail_gastro", "für Laden oder Gastronomie"),
        ("industrial", "für Lager, Werkstatt oder Produktion"), ("other", "ohne klare Zuordnung")) if g.supply_type[t]]
    direct = Counter(p for a in sup for p in providers(a) if p in SOURCE_NAMES)
    direct_html = ("<li>Direkt vom Vermieter: " + ", ".join(f"{e(SOURCE_NAMES[p])} ({n})" for p, n in direct.most_common())
                   + f'. <a href="{LANDLORDS}">Mehr zu diesen Vermietern</a></li>' if direct else "")
    size_html = ("<li>Nach Größe: " + ", ".join(f"{label}: {n}" for label, n in sizes if n)
                 + (f" ({len(sup) - sized} ohne Angabe)" if len(sup) > sized else "") + "</li>" if sized else "")
    link = m.map_link(name)
    map_html = (f'<p><a class="btn" href="{e(link)}">Angebote auf der Karte ansehen</a></p>'
                f'<p class=note>Die Karte filtert nach der Ortsangabe im Inserat („{e(m.labels[name][0][0])}“), diese Seite nach der Lage. '
                f"Die Anzahl kann deshalb abweichen.</p>" if link else "")
    supply_html = (f"""<p>Zuletzt waren <strong>{plural(len(sup), "Mietangebot", "Mietangebote")}</strong> online (Stand {de_date(m.newest)}),
auch solche ohne Preis:</p><ul><li>{", ".join(types)}</li>{size_html}{direct_html}</ul>""" if sup else
                   "<p>Beim letzten Abruf waren hier keine Angebote online.</p>")
    top = sorted(k["kieze"], key=lambda x: -((x.get("cafes_count") or 0) + (x.get("bars_rest_count") or 0)))[:6]
    social = ", ".join(f"{label} in {plural(n, 'Kiez', 'Kiezen')}" for label in ("hoch", "mittel", "niedrig", "sehr niedrig")
                       if (n := k["social"].get(label)))
    opt = lambda v: num(v) if v is not None else "–"
    kiez_rows = "".join(
        f"<tr><th scope=row>{e(x['name'])}</th><td>{opt(x.get('population'))}</td>"
        f"<td>{num((x.get('cafes_count') or 0) + (x.get('bars_rest_count') or 0))}</td>"
        f"<td>{opt(x.get('retail_count'))}</td>"
        f"<td>{num(x['brw_eur_sqm']) + ' €' if x.get('brw_eur_sqm') else '–'}</td></tr>" for x in top)
    ortsteile = STADTTEILE[name]
    area_html = (f"<p class=note>Hier enthalten: {e(', '.join(ortsteile))}.</p>" if len(ortsteile) > 1 else "")
    brw_html = (f"<li>Bodenrichtwert 2026: im Median der Kieze {num(statistics.median(k['brw']))} € je m² Grundstück "
                f"({num(min(k['brw']))} bis {num(max(k['brw']))} €)</li>" if k["brw"] else "")
    center_html = f"<li>Zentren laut Stadtentwicklungsplan: {e(', '.join(k['centers']))}</li>" if k["centers"] else ""
    others = sorted((s2 for s2 in pages if s2 != name),
                    key=lambda s2: abs(m.districts[s2].all["median"] - s["median"]) if m.districts[s2].all else 1e9)[:4]
    others_html = ("<h2>Stadtteile mit ähnlichen Mieten</h2><ul>" + "".join(
        f'<li><a href="{district_path(o)}">{e(o)}</a>: {eur(m.districts[o].all["median"])} je m²</li>'
        for o in others if m.districts[o].all) + "</ul>" if others else "")
    body = f"""<h1>Gewerbemieten in {e(loc)}</h1>
<p class="lead">Gewerberäume in {e(name)} werden im Median für <strong>{eur(s['median'])} pro m² und Monat</strong> angeboten,
{versus}. Die mittlere Hälfte liegt zwischen {eur(s['q1'])} und {eur(s['q3'])}.</p>
<p class="meta">Stand {de_date(m.newest)} · {plural(g.n, "Angebot", "Angebote")} mit Preis und Fläche</p>
{area_html}
<div class="card"><p>{NOT_OFFICIAL}{dom_html} <a href="{RENTS}#methode">So entstehen die Zahlen</a></p></div>

<h2>Miete pro m² nach Art der Fläche</h2>
{scroll_table("Miete nach Art der Fläche", "<th scope=col>Art der Fläche</th><th scope=col>Median je m²</th><th scope=col>Mittlere Hälfte</th><th scope=col>Berlin, Median</th>", type_rows(g, b), f"Angebotsmiete pro m² und Monat in {e(name)}")}

<h2>Aktuelles Angebot</h2>
{supply_html}
{map_html}

<h2>Die Kieze in {e(name)}</h2>
<ul>
<li>{num(k['population'])} Menschen leben in {plural(len(k['kieze']), "Kiez", "Kiezen")} (amtliche Planungsräume)</li>
<li>{num(k['gastro'])} Cafés, Bars und Restaurants sowie {num(k['retail'])} Geschäfte sind in OpenStreetMap eingetragen</li>
{f"<li>Sozialer Status (Monitoring Soziale Stadtentwicklung 2023): {social}</li>" if social else ""}
{brw_html}{center_html}
</ul>
{scroll_table(f"Kieze mit der meisten Gastronomie in {name}", "<th scope=col>Kiez</th><th scope=col>Einwohner</th><th scope=col>Cafés, Bars, Restaurants</th><th scope=col>Geschäfte</th><th scope=col>Bodenrichtwert je m²</th>", kiez_rows, "Die Kieze mit der meisten Gastronomie: Laufkundschaft und Konkurrenz zugleich")}

{others_html}
<h2>Vor dem Mietvertrag</h2>
<p>Prüfe, ob deine Nutzung im Raum genehmigt ist. Aus einem Laden wird zum Beispiel nicht ohne Weiteres ein Café.
Unser <a href="{GUIDE}">Leitfaden zur Nutzungsänderung</a> erklärt den Ablauf.
Alle Stadtteile im Vergleich findest du unter <a href="{RENTS}">Gewerbemieten Berlin</a>.</p>"""
    parts = ", ".join(f"{lab} {eur(g.by_type[t]['median'])}" for t, lab in
                      (("office", "Büro"), ("retail_gastro", "Laden"), ("industrial", "Lager/Werkstatt")) if g.by_type[t])
    desc = (f"Angebotsmieten in {loc}: im Median {eur(s['median'])} je m²" + (f" ({parts})" if parts else "")
            + f". {g.n} Inserate, aktuelles Angebot und Kiez-Daten.")
    return Page(district_path(name), f"Gewerbemieten {loc}: Preise pro m² und Angebot", desc,
                [(RENTS, "Gewerbemieten Berlin"), (district_path(name), name)], body)


def landlords_page(m: Model) -> Page:
    by_source = defaultdict(list)
    for a in m.berlin.ads:
        for p in providers(a):
            by_source[p].append(a)

    def collected(key) -> Group | None:
        return Group(by_source[key], m.newest) if key and by_source.get(key) else None

    def section(fact) -> str:
        key, name, owner, url, text = fact
        g = collected(key)
        ours = ""
        if g and g.supply:
            price = Group(g.supply, m.newest).all
            areas = sorted(a["area_sqm"] for a in g.supply if a.get("area_sqm"))
            ours = (f"<p><strong>In unserer Karte:</strong> {plural(len(g.supply), 'Mietangebot', 'Mietangebote')} (Stand {de_date(m.newest)})"
                    + (f", {num(areas[0])} bis {num(areas[-1])} m²" if len(areas) >= MIN_CELL else "")
                    + (f", im Median {eur(price['median'])} je m² verlangt ({price['n']} Angebote mit Preis)" if price else "")
                    + ".</p>")
        return (f"<h3>{e(name)}</h3><p>{e(text)}</p>{ours}"
                f'<p><a href="{e(url)}">Gewerbeangebote bei {e(name)}</a></p>')

    rows = ""
    for key, name, owner, url, _ in [*LANDLORD_FACTS, GSG_FACT]:
        g = collected(key)
        count = num(len(g.supply)) if g and g.supply else "nicht enthalten"
        rows += (f'<tr><th scope=row><a href="{e(url)}">{e(name)}</a></th><td class=t>{e(owner)}</td><td>{count}</td></tr>')
    body = f"""<h1>Gewerberäume von Berlins landeseigenen Vermietern mieten</h1>
<p class="lead">Das Land Berlin besitzt sechs große Wohnungsunternehmen und die Immobiliengesellschaft BIM. Alle sieben vermieten
auch Läden, Büros, Praxen oder Lager, aber jedes auf einer eigenen Seite. Hier sind die Wege dorthin.</p>
<p class="meta">Links und Eigentümer geprüft am {CHECKED} · Anzahl der Angebote: Stand {de_date(m.newest)}</p>
{scroll_table("Vermieter im Überblick", "<th scope=col>Vermieter (Gewerbeseite)</th><th scope=col style=text-align:left>Eigentümer</th><th scope=col>Angebote in unserer Karte</th>", rows)}
<p class=note>„Nicht enthalten“ heißt nur, dass wir diesen Vermieter nicht erfassen. Freie Räume stehen dann auf seiner eigenen Seite.
Eigentümer laut <a href="{BETEILIGUNG}">Beteiligungsbericht 2026 des Landes Berlin</a>. Zur GSG siehe unten.</p>

<h2>Die landeseigenen Vermieter im Einzelnen</h2>
{"".join(section(f) for f in LANDLORD_FACTS)}

<h2>Kein Landesunternehmen: GSG Berlin</h2>
{section(GSG_FACT)}
<p class=note>Quellen: <a href="https://www.gsg.de/en/company/">Unternehmensgeschichte der GSG</a> und
<a href="https://www.berlin.de/ba-charlottenburg-wilmersdorf/verwaltung/service-und-organisationseinheiten/wirtschaftsfoerderung/artikel.1235663.php">Bezirksamt Charlottenburg-Wilmersdorf</a>.</p>

<h2>So gehst du vor</h2>
<ol>
<li>Suche auf mehreren Seiten. Eine gemeinsame Gewerbesuche dieser Vermieter haben wir nicht gefunden.</li>
<li>Vergleiche den Quadratmeterpreis mit den <a href="{RENTS}">Angebotsmieten im Stadtteil</a>.</li>
<li>Frage vor der Zusage, welche Nutzung für den Raum genehmigt ist, und lies unseren
<a href="{GUIDE}">Leitfaden zur Nutzungsänderung</a>.</li>
</ol>
<p><a class="btn" href="/">Angebote auf der Karte ansehen</a></p>
<p class=note>Wir sind mit keinem dieser Unternehmen verbunden.</p>"""
    return Page(LANDLORDS, "Gewerbe mieten bei Gewobag, HOWOGE, degewo & Co. in Berlin",
                "Wo HOWOGE, degewo, Gewobag, GESOBAU, STADT UND LAND, WBM und BIM Läden, Büros und Praxen vermieten: "
                "direkte Links, Eigentümer und aktuelle Angebotszahlen.",
                [(LANDLORDS, "Landeseigene Vermieter")], body)


def guide_page() -> Page:
    return Page(GUIDE, "Nutzungsänderung in Berlin: Leitfaden für Gewerberäume",
                "Wann braucht ein Laden, Café oder Studio in Berlin eine Genehmigung zur Nutzungsänderung? Verfahren, Unterlagen und "
                "Fristen nach der aktuellen Bauordnung, mit amtlichen Quellen.",
                [(GUIDE, "Nutzungsänderung")], GUIDE_FILE.read_text(encoding="utf-8"))


def legal_pages(site: dict, folder: Path) -> list[Page]:
    """Impressum and privacy notice, only when switched on and fully filled in."""
    if not site.get("legal_pages"):
        return []
    out = []
    for slug, title in (("impressum", "Impressum"), ("datenschutz", "Datenschutzerklärung")):
        f = folder / f"{slug}.html"
        body = f.read_text(encoding="utf-8") if f.exists() else ""
        if not body.strip() or "[[" in body:
            raise SeoError(f"legal_pages is on, but legal/{slug}.html is missing or still has [[placeholders]]")
        out.append(Page(f"/{slug}", title, f"{title} von {site['name']}", [(f"/{slug}", title)], body))
    return out


NOT_FOUND = Page("/404", "Seite nicht gefunden", "Diese Seite gibt es nicht.", [("/404", "Nicht gefunden")],
                 f"""<h1>Diese Seite gibt es nicht</h1>
<p>Vielleicht wurde sie entfernt, zum Beispiel weil es für einen Stadtteil zu wenige Angebote gibt.</p>
<ul><li><a href="/">Zur Karte mit allen Angeboten</a></li><li><a href="{RENTS}">Gewerbemieten in Berlin</a></li>
<li><a href="{LANDLORDS}">Landeseigene Vermieter</a></li><li><a href="{GUIDE}">Leitfaden zur Nutzungsänderung</a></li></ul>""",
                 index=False)


# ------------------------------------------------------------------ check and publish

class Links(HTMLParser):
    def __init__(self, html: str):
        super().__init__()
        self.hrefs, self.ids, self.h1 = [], set(), 0
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("href"):
            self.hrefs.append(a["href"])
        self.h1 += tag == "h1"


def check(files: dict[str, str], pages: list[Page]) -> None:
    """Refuse to publish a set with dead internal links, duplicate titles or leftovers."""
    parsed = {p.path: Links(files[p.file]) for p in pages}
    for field in ("title", "description"):
        for value, n in Counter(getattr(p, field) for p in pages).items():
            if n > 1:
                raise SeoError(f"{field} used {n} times: {value}")
    for path, doc in parsed.items():
        if doc.h1 != 1:
            raise SeoError(f"{path}: {doc.h1} h1 elements")
        for href in doc.hrefs:
            target, _, anchor = href.partition("#")
            if href.startswith("/") and target != "/":
                if target not in parsed:
                    raise SeoError(f"{path}: dead link {href}")
                if anchor and anchor not in parsed[target].ids:
                    raise SeoError(f"{path}: dead anchor {href}")
            elif href.startswith("#") and anchor not in doc.ids:
                raise SeoError(f"{path}: dead anchor {href}")
        if "{{" in files[path.lstrip("/") + ".html"]:
            raise SeoError(f"{path}: unfilled template")


def sitemap(entries: list[tuple[str, str]]) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"<url><loc>{e(u)}</loc><lastmod>{d}</lastmod></url>\n" for u, d in entries) + "</urlset>\n")


def build(data: Path, state: dict, site: dict, today: str, legal: Path = LEGAL_DIR) -> tuple[dict[str, str], dict]:
    """-> ({relative path: content}, new state). Writes nothing."""
    if not re.fullmatch(r"https://[a-z0-9.-]+", site.get("base_url", "")):
        raise SeoError("base_url in site.json must look like https://example.org, without a slash at the end")
    m = Model(data)
    chosen = choose_districts({s: g.n for s, g in m.districts.items()}, state.get("districts", {}), today)
    pages = [rents_page(m, chosen, site), *(district_page(m, s, chosen) for s in STADTTEILE if s in chosen),
             landlords_page(m), guide_page(), *legal_pages(site, legal)]
    files = {p.file: render(p, site) for p in [*pages, NOT_FOUND]}
    check(files, [*pages, NOT_FOUND])
    lastmod = {}
    for p in pages:
        h, old = p.content_hash(), state.get("lastmod", {}).get(p.path)
        lastmod[p.path] = old if old and old["hash"] == h else {"hash": h, "date": today}
    files["sitemap.xml"] = sitemap([(site["base_url"] + "/", m.newest),
                                    *((site["base_url"] + p.path, lastmod[p.path]["date"]) for p in pages)])
    files["robots.txt"] = ("User-agent: *\nDisallow: /data/assess/\n\n"
                           f"Sitemap: {site['base_url']}/sitemap.xml\n")
    return files, {"districts": chosen, "lastmod": lastmod}


def publish(files: dict[str, str], out: Path) -> Path:
    """Write a complete release, then switch the link `current` to it atomically."""
    releases = out / "releases"
    stamp = time.strftime("%Y%m%dT%H%M%S") + f"-{time.time_ns() % 10**9:09d}"
    tmp = releases / f".{stamp}"
    tmp.mkdir(parents=True)
    try:
        for name, text in files.items():
            f = tmp / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        release = tmp.rename(releases / stamp)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    link = out / ".current.new"
    link.unlink(missing_ok=True)
    link.symlink_to(Path("releases") / stamp)
    os.replace(link, out / "current")
    for old in sorted(p for p in releases.iterdir())[:-2]:   # keep the previous one for open requests
        shutil.rmtree(old, ignore_errors=True)
    return release


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    os.umask(0o022)   # the web server must be able to read the pages
    state_file = args.out / "state.json"
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    try:
        files, state = build(args.data, state, read_json(SITE_FILE), date.today().isoformat())
        publish(files, args.out)
    except (SeoError, OSError, KeyError, TypeError, ValueError) as err:
        print(f"seo: nothing published, the previous pages stay online: {type(err).__name__}: {err}", file=sys.stderr)
        return 1
    tmp = state_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(state_file)
    print(f"seo: {sum(f.endswith('.html') for f in files) - 1} pages, {len(state['districts'])} districts: "
          + ", ".join(state["districts"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

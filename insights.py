#!/usr/bin/env python3
"""Market insights from the history store: what similar spaces cost, how long they
stayed online and whether a price moved. Stdlib only, reads D1, never writes to it.

    agent-secret exec CLOUDFLARE_API_TOKEN -- python3 insights.py

Output (git-ignored, loaded lazily by the frontend, replaced as a whole):
    data/insights/meta.json             tracking start, thresholds, rows read
    data/insights/listing/<id>.json     one ad: dates, price changes, earlier ads, comparables
    data/insights/kiez/<plr_id>.json    trend figures of a Kiez
    data/insights/ortsteil/<name>.json  the same per Ortsteil, plus _berlin.json
    data/insights/notable.json          low-priced past offers that went quickly

WHAT COUNTS AS MEASURED
A start or an end of an ad is only measured when a complete crawl (`ok` scrape run) of
its source happened at most MAX_GAP days earlier. Everything before the first complete
crawl, so all of November 2026, has an unknown start: such ads get their dates, but no
duration, and they don't count as new or gone in any week. Below a threshold the files
carry the sample size and no figure. An ad that disappears is offline, not rented.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import store
from berlin_wfs import point_in_ring
from cloudflare import CloudflareError
from normalize import extract_cafe_properties

DATA = Path(__file__).parent / "data"

MAX_GAP = 3               # days between two complete crawls that still count as gapless
MIN_MEDIAN = 5            # offers behind any median or range
MIN_DEAL = 8              # offers behind the price indicator
MIN_ENDS = 10             # measured endings behind "time online" of a Kiez, Ortsteil or Berlin
MIN_COMP_ENDS = 5         # the same among the comparables of one ad
MIN_TRACKING_DAYS = 28    # shorter observation would only contain short durations
MIN_WEEKS = 2             # complete weeks before a trend is shown
MIN_WEEK_RUNS = 5         # complete crawls in a week, for every main source
MIN_NOTABLE = 5           # past offers before the overview appears
MAX_WEEKS = 26
MAX_SPREAD = 3            # p75 above 3 x p25: the offers are too different for an indicator
AREA_TOLERANCE = 0.30
RADII = (1000, 2500)      # metres; "same Kiez" also counts in the first step
MAX_AGE_DAYS = 365        # older offers are no comparables
EPS_PLAUSIBLE = (2, 150)  # €/m² outside are parser errors or storage boxes
NOTABLE_DAYS = 14
MAX_PRICE_FACTOR = 2      # a bigger jump is another offer under the same ad, not a price move

THRESHOLDS = {"median": MIN_MEDIAN, "deal": MIN_DEAL, "ends": MIN_ENDS, "comp_ends": MIN_COMP_ENDS,
              "tracking_days": MIN_TRACKING_DAYS, "weeks": MIN_WEEKS, "week_runs": MIN_WEEK_RUNS,
              "notable": MIN_NOTABLE}


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


def _days(a: str, b: str) -> int:
    return (_d(b) - _d(a)).days


# ------------------------------------------------------------------ reading

COLS = ["id", "source", "listing_type", "district", "lat", "lon", "price_eur", "price_kind",
        "area_sqm", "eur_per_sqm", "first_seen", "last_seen", "gone_on", "kiez_plr_id"]


def _select(db, sql: str, params=()):
    if not sql.lstrip().upper().startswith("SELECT"):
        raise ValueError("insights.py only reads")
    return db.execute(sql, params).fetchall()


def _paged(db, table: str, cols: list[str], key: list[str], page: int = 5000):
    last = None
    while True:
        where = f"WHERE ({','.join(key)}) > ({','.join('?' * len(key))})" if last else ""
        rows = _select(db, f"SELECT {','.join(cols)} FROM {table} {where} "
                           f"ORDER BY {','.join(key)} LIMIT {page}", last or [])
        yield from rows
        if len(rows) < page:
            return
        last = [rows[-1][cols.index(k)] for k in key]


@dataclass
class History:
    ads: dict[str, dict]
    events: dict[str, list[tuple]]             # id -> [(on_date, kind, old, new)]
    ok_days: dict[str, list[str]]              # source -> days with a complete crawl
    today: str
    kieze: dict[str, dict] = field(default_factory=dict)

    def covered(self, source: str, day: str) -> bool:
        """Was there a complete crawl shortly before that day?"""
        return any(0 < _days(d, day) <= MAX_GAP for d in self.ok_days.get(source, []))


def load(db, today: str, data: Path = DATA) -> History:
    ads = {r[0]: dict(zip(COLS, r)) for r in _paged(db, "listings", COLS, ["id"])}
    for a in ads.values():
        a.update(property_id=None, category=None)
    for lid, pid in _paged(db, "listing_property", ["listing_id", "property_id"], ["listing_id"]):
        if lid in ads:
            ads[lid]["property_id"] = pid
    for lid, cat in _paged(db, "listing_signals", ["listing_id", "space_category"], ["listing_id"]):
        if lid in ads:
            ads[lid]["category"] = cat
    # ads that went offline before assess.py saw them: classify from the text, which stays here
    missing = [i for i, a in ads.items() if not a["category"]]
    for i in range(0, len(missing), 200):
        for lid, title, desc, art in _select(
                db, "SELECT id, title, description, json_extract(record_json,'$.objektart') FROM listings "
                    "WHERE id IN (SELECT value FROM json_each(?))", [json.dumps(missing[i:i + 200])]):
            ads[lid]["category"] = extract_cafe_properties(
                {"title": title, "description": desc, "objektart": art})["space_category"]
    events = defaultdict(list)
    key = ["listing_id", "on_date", "kind", "old", "new"]
    for lid, *ev in _paged(db, "events", key, key):
        if ev[1] in ("price_drop", "price_rise", "gone", "relisted"):
            events[lid].append(tuple(ev))
    ok = defaultdict(set)
    for src, day in _select(db, "SELECT source, substr(started_at,1,10) FROM runs "
                                "WHERE origin='scrape' AND status='ok'"):
        if day <= today:
            ok[src].add(day)
    h = History(ads, {k: sorted(v) for k, v in events.items()},
                {k: sorted(v) for k, v in ok.items()}, today)
    locate(h, data / "layers" / "kieze.geojson")
    for a in ads.values():
        derive(h, a)
    return h


def locate(h: History, path: Path) -> None:
    """Kiez of ads that assess.py has not placed, from the simplified polygons."""
    shapes = []
    if path.exists():
        for f in json.loads(path.read_text(encoding="utf-8"))["features"]:
            p, g = f["properties"], f["geometry"]
            polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
            rings = [poly[0] for poly in polys]
            xs, ys = [c[0] for r in rings for c in r], [c[1] for r in rings for c in r]
            h.kieze[p["plr_id"]] = {"name": p.get("name") or p["plr_id"]}
            shapes.append((min(xs), min(ys), max(xs), max(ys), p["plr_id"], rings))
    for a in h.ads.values():
        if a["kiez_plr_id"] or a["lat"] is None or a["lon"] is None:
            continue
        x, y = a["lon"], a["lat"]
        a["kiez_plr_id"] = next((pid for x0, y0, x1, y1, pid, rings in shapes
                                 if x0 <= x <= x1 and y0 <= y <= y1
                                 and any(point_in_ring(x, y, r) for r in rings)), None)


def derive(h: History, a: dict) -> None:
    """start, start_exact, end_exact, days (measured only), confirmed."""
    ev = h.events.get(a["id"], [])
    start, back = a["first_seen"], None
    flaps = set()                     # missing for a moment only: never really offline
    for on, kind, old, _ in ev:
        if kind != "relisted" or not old:
            continue
        if _days(old, on) <= MAX_GAP:
            flaps.add(old)
        else:
            start = back = on
    a["relisted_on"], a["start"] = back, start
    a["start_exact"] = bool(start and h.covered(a["source"], start))
    a["end_exact"] = bool(a["gone_on"] and a["last_seen"] and h.covered(a["source"], a["gone_on"])
                          and _days(a["last_seen"], a["gone_on"]) <= MAX_GAP)
    a["days"] = _days(start, a["last_seen"]) if a["start_exact"] and a["last_seen"] else None
    a["gone_days"] = [on for on, kind, *_ in ev if kind == "gone" and on not in flaps]
    # seen recently; otherwise its source is paused or broken and it may be offline
    a["confirmed"] = bool(not a["gone_on"] and a["last_seen"]
                          and _days(a["last_seen"], h.today) <= store.STALE_DAYS)
    # coworking operators rotate "from" prices through their ads: no market signal
    a["prices"] = [(on, float(old), float(new)) for on, kind, old, new in ev
                   if kind in ("price_drop", "price_rise") and a["listing_type"] in ("rent", "sale")
                   and float(old or 0) > 0 and float(new or 0) > 0
                   and max(float(old), float(new)) <= MAX_PRICE_FACTOR * min(float(old), float(new))]
    lo, hi = EPS_PLAUSIBLE
    a["eps"] = (a["eur_per_sqm"] if a["listing_type"] == "rent" and a["eur_per_sqm"]
                and lo <= a["eur_per_sqm"] <= hi else None)


# ------------------------------------------------------------------ figures

def summary(values: list[float], minimum: int = MIN_MEDIAN) -> dict:
    """Sample size, and the figures only when the sample is large enough."""
    out = {"n": len(values)}
    if len(values) >= minimum:
        q = statistics.quantiles(values, n=4, method="inclusive")
        out.update(median=round(q[1], 2), p25=round(q[0], 2), p75=round(q[2], 2),
                   min=round(min(values), 2), max=round(max(values), 2))
    return out


def time_online(ads: list[dict], minimum: int, tracked: int) -> dict:
    """Median days online (Kaplan-Meier). Ads still online count as "at least so long";
    taking only finished ads would make the market look faster than it is.
    No median when fewer than half of the ads are known to have ended."""
    spells = [(a["days"], a["end_exact"]) for a in ads if a["days"] is not None]
    ends = sorted(d for d, ended in spells if ended)
    out = {"n_ended": len(ends), "n": len(spells)}
    if len(ends) < minimum or tracked < MIN_TRACKING_DAYS:
        return out
    alive = 1.0
    for t, k in sorted(Counter(ends).items()):
        alive *= 1 - k / sum(1 for d, _ in spells if d >= t)
        if alive <= 0.5 + 1e-9:
            return {**out, "median_days": t}
    return out


def one_per_unit(ads) -> list[dict]:
    """Cross-posts and re-posts of a unit must not count several times: keep the latest."""
    best: dict = {}
    for a in ads:
        k = a["property_id"] or a["id"]
        rank = (a["confirmed"], a["last_seen"] or "", a["first_seen"] or "", a["id"])
        if k not in best or rank > best[k][0]:
            best[k] = (rank, a)
    seen, out = set(), []
    for _, a in best.values():
        same = (a["lat"], a["lon"], a["area_sqm"], a["eur_per_sqm"])
        if a["eur_per_sqm"] is None or same not in seen:
            seen.add(same)
            out.append(a)
    return out


def main_sources(h: History) -> list[str]:
    """Sources with at least a tenth of the ads that are online."""
    n = Counter(a["source"] for a in h.ads.values() if not a["gone_on"])
    return sorted(s for s, k in n.items() if k >= 0.1 * sum(n.values()))


def tracking(h: History) -> tuple[str | None, int]:
    """(first day on which every main source was crawled completely, days since)"""
    src = main_sources(h)
    if not src or any(s not in h.ok_days for s in src):
        return None, 0
    since = max(h.ok_days[s][0] for s in src)
    return since, _days(since, h.today)


def complete_weeks(h: History) -> list[tuple[str, str]]:
    """(Monday, Sunday) of finished weeks in which the crawls had no relevant gap."""
    since, _ = tracking(h)
    if not since:
        return []
    out, src = [], main_sources(h)
    monday = _d(since) + timedelta(days=(7 - _d(since).weekday()) % 7)
    while (sunday := monday + timedelta(days=6)) < _d(h.today):
        a, b = monday.isoformat(), sunday.isoformat()
        if all(h.covered(s, a) and sum(a <= d <= b for d in h.ok_days[s]) >= MIN_WEEK_RUNS for s in src):
            out.append((a, b))
        monday += timedelta(days=7)
    return out[-MAX_WEEKS:]


def eps_on(a: dict, day: str) -> float:
    """€/m² as advertised on an earlier day."""
    later = [old for on, old, _ in a["prices"] if on > day]
    return a["eps"] * later[0] / a["price_eur"] if later and a["price_eur"] else a["eps"]


def new_on(h: History, a: dict) -> str | None:
    return a["first_seen"] if a["first_seen"] and h.covered(a["source"], a["first_seen"]) else None


def region(h: History, ads: list[dict], weeks, since, tracked, exported: set | None) -> dict:
    online = [a for a in ads if not a["gone_on"] and (exported is None or a["id"] in exported)]
    now = [a for a in online if a["confirmed"]]
    rents = [a for a in one_per_unit(now) if a["eps"]]
    by_cat = defaultdict(list)
    for a in rents:
        by_cat[a["category"]].append(a["eps"])
    rows = []
    priced = [a for a in ads if a["eps"]]
    for a0, a1 in weeks:
        inside = lambda d: bool(d) and a0 <= d <= a1
        eps = [eps_on(a, a1) for a in one_per_unit(
            [x for x in priced if x["start"] <= a1 <= (x["last_seen"] or "")])]
        rows.append({
            "from": a0, "to": a1,
            "new": sum(inside(new_on(h, a)) for a in ads),
            "gone": sum(inside(d) and h.covered(a["source"], d) for a in ads for d in a["gone_days"]),
            "cuts": sum(inside(on) and new < old and h.covered(a["source"], on)
                        for a in ads for on, old, new in a["prices"]),
            "n_eps": len(eps),
            "median_eps": round(statistics.median(eps), 2) if len(eps) >= MIN_MEDIAN else None})
    return {"day": h.today, "since": since, "tracked_days": tracked,
            "online": len(now), "unconfirmed": len(online) - len(now),
            "online_rent": sum(a["listing_type"] == "rent" for a in now),
            "eps": summary([a["eps"] for a in rents]),
            "eps_by_category": {c: summary(v) for c, v in sorted(by_cat.items(), key=lambda x: str(x[0]))},
            "weeks": rows if len(rows) >= MIN_WEEKS else [], "n_weeks": len(rows),
            "time_online": time_online(ads, MIN_ENDS, tracked)}


# ------------------------------------------------------------------ one ad

def dist_m(a: dict, b: dict) -> float:
    dy = (a["lat"] - b["lat"]) * 111_320
    dx = (a["lon"] - b["lon"]) * 111_320 * math.cos(math.radians(52.5))
    return math.hypot(dx, dy)


def fact(h: History, a: dict) -> dict:
    """The plain facts of an ad that may be offline: no id, text, image or contact."""
    return {"type": a["listing_type"], "category": a["category"], "area": a["area_sqm"], "eps": a["eps"],
            "kiez": (h.kieze.get(a["kiez_plr_id"]) or {}).get("name"), "district": a["district"],
            "first_seen": a["first_seen"], "last_seen": a["last_seen"], "gone_on": a["gone_on"],
            "days": a["days"] if a["end_exact"] else None}


class Pool:
    """Priced rental offers of the last year, in a grid for quick neighbourhood search."""
    CELL = 2500 / 111_320

    def __init__(self, h: History):
        self.h, self.grid = h, defaultdict(list)
        for a in h.ads.values():
            if (a["eps"] and a["area_sqm"] and a["lat"] is not None and a["lon"] is not None
                    and _days(a["last_seen"], h.today) <= MAX_AGE_DAYS):
                self.grid[a["category"], *self._cell(a)].append(a)

    def _cell(self, a):
        return math.floor(a["lat"] / self.CELL), math.floor(a["lon"] * 0.6 / self.CELL)

    def near(self, a: dict, radius: int) -> list[dict]:
        y, x = self._cell(a)
        hits = [b for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                for b in self.grid[a["category"], y + dy, x + dx]
                if b["id"] != a["id"] and not (a["property_id"] and b["property_id"] == a["property_id"])
                and abs(b["area_sqm"] - a["area_sqm"]) <= AREA_TOLERANCE * a["area_sqm"]
                and (dist_m(a, b) <= radius or (a["kiez_plr_id"] and a["kiez_plr_id"] == b["kiez_plr_id"]))]
        return one_per_unit(hits)


def comparables(h: History, pool: Pool, a: dict, tracked: int, exported: set | None) -> dict:
    """Other offers of the same category and similar size nearby, or why there are none."""
    if a["listing_type"] != "rent":
        return {"status": "not_rent"}
    if not a["area_sqm"] or a["lat"] is None or a["lon"] is None:
        return {"status": "no_area"}
    for radius in RADII:
        hits = pool.near(a, radius)
        if len(hits) >= MIN_DEAL:
            break
    out = {"radius": radius, "category": a["category"],
           "area_min": round(a["area_sqm"] * (1 - AREA_TOLERANCE)),
           "area_max": round(a["area_sqm"] * (1 + AREA_TOLERANCE)), **summary([b["eps"] for b in hits])}
    if len(hits) < MIN_MEDIAN:
        return {"status": "few", **out}
    size = lambda b: abs(b["area_sqm"] - a["area_sqm"])
    current = sorted((b for b in hits if b["confirmed"]), key=size)
    earlier = sorted((b for b in hits if not b["confirmed"]), key=lambda b: b["last_seen"], reverse=True)
    return {"status": "ok", **out, "n_current": len(current), "n_earlier": len(earlier),
            "values": sorted([b["eps"], int(b["confirmed"])] for b in hits),
            "current": [b["id"] for b in current if exported is None or b["id"] in exported][:5],
            "earlier": [fact(h, b) for b in earlier[:5]],
            "time_online": time_online(hits, MIN_COMP_ENDS, tracked)}


def deal(a: dict, comps: dict) -> dict | None:
    """Where the asking €/m² lies among the comparables: outside the middle half or not.
    Less than half the median is more often a mistake in the ad than a bargain."""
    if not a["eps"] or comps.get("status") != "ok" or comps["n"] < MIN_DEAL:
        return None
    if comps["p75"] > MAX_SPREAD * comps["p25"]:
        return None
    eps, med = a["eps"], comps["median"]
    verdict = ("check" if eps < 0.5 * med else "low" if eps < comps["p25"]
               else "high" if eps > comps["p75"] else "usual")
    return {"verdict": verdict, "eps": eps, "pct": round(100 * (eps / med - 1), 1), "n": comps["n"]}


def listing_insight(h: History, pool: Pool, by_unit: dict, a: dict, tracked, since, exported) -> dict:
    comps = comparables(h, pool, a, tracked, exported)
    unit = by_unit.get(a["property_id"], []) if a["property_id"] else []
    earlier = sorted((b for b in unit if b["id"] != a["id"] and b["gone_on"]
                      and b["last_seen"] < a["first_seen"]), key=lambda b: b["last_seen"], reverse=True)
    prices = [{"on": a["first_seen"], "price": a["prices"][0][1]}] if a["prices"] else []
    prices += [{"on": on, "price": new} for on, _, new in a["prices"]]
    return {"id": a["id"], "day": h.today, "since": since, "tracked_days": tracked,
            "first_seen": a["first_seen"], "last_seen": a["last_seen"], "relisted_on": a["relisted_on"],
            "days_online": a["days"], "confirmed": a["confirmed"],
            "price_kind": a["price_kind"], "prices": prices,
            "earlier": [fact(h, b) for b in earlier[:5]], "n_earlier": len(earlier),
            "comps": comps, "deal": deal(a, comps)}


def notable(h: History, pool: Pool, tracked: int, since) -> dict:
    """Offers clearly below comparable ones that were offline within NOTABLE_DAYS.
    Both the start and the end must be measured."""
    out = []
    for a in h.ads.values():
        if not (a["eps"] and a["end_exact"] and a["days"] is not None and a["days"] <= NOTABLE_DAYS
                and a["lat"] is not None and a["lon"] is not None and a["area_sqm"]):
            continue
        d = deal(a, comparables(h, pool, a, tracked, None))
        if d and d["verdict"] == "low":
            out.append({**fact(h, a), "pct": d["pct"], "n": d["n"]})
    out.sort(key=lambda x: (x["gone_on"], x["pct"]), reverse=True)
    return {"day": h.today, "since": since, "n": len(out), "max_days": NOTABLE_DAYS,
            "offers": out[:30] if len(out) >= MIN_NOTABLE else []}


# ------------------------------------------------------------------ writing

def file_name(name: str) -> str:
    return name.replace("/", "_")


def build(h: History, exported: set | None = None) -> dict[str, dict]:
    """{relative path: content}. `exported` = ids the map shows (None: all that are online)."""
    since, tracked = tracking(h)
    weeks, pool = complete_weeks(h), Pool(h)
    by_unit, by_kiez, by_district = defaultdict(list), defaultdict(list), defaultdict(list)
    for a in h.ads.values():
        by_unit[a["property_id"]].append(a)
        by_kiez[a["kiez_plr_id"]].append(a)
        by_district[a["district"]].append(a)
    files = {}
    reg = lambda ads: region(h, ads, weeks, since, tracked, exported)
    for pid, ads in by_kiez.items():
        if pid:
            files[f"kiez/{pid}.json"] = {"name": (h.kieze.get(pid) or {}).get("name"), **reg(ads)}
    for name, ads in by_district.items():
        if name and not name.startswith(("_", ".")):
            files[f"ortsteil/{file_name(name)}.json"] = {"name": name, **reg(ads)}
    files["ortsteil/_berlin.json"] = {"name": "Berlin", **reg(list(h.ads.values()))}
    for a in h.ads.values():
        if not a["gone_on"] and (exported is None or a["id"] in exported) and re.fullmatch(r"[\w-][\w.-]*", a["id"]):
            files[f"listing/{a['id']}.json"] = listing_insight(h, pool, by_unit, a, tracked, since, exported)
    files["notable.json"] = notable(h, pool, tracked, since)
    files["meta.json"] = {"day": h.today, "since": since, "tracked_days": tracked,
                          "ok_runs": {s: len(d) for s, d in h.ok_days.items()}, "n_weeks": len(weeks),
                          "thresholds": THRESHOLDS}
    return files


def write(files: dict[str, dict], out: Path) -> None:
    """Replace the directory as a whole, so no file of a vanished ad stays behind."""
    new, old = out.with_name(out.name + ".new"), out.with_name(out.name + ".old")
    for d in (new, old):
        shutil.rmtree(d, ignore_errors=True)
    for name, body in files.items():
        f = new / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if out.exists():
        out.rename(old)
    new.rename(out)
    shutil.rmtree(old, ignore_errors=True)


def report(files: dict[str, dict]) -> None:
    ads = [f for n, f in files.items() if n.startswith("listing/")]
    m, berlin = files["meta.json"], files["ortsteil/_berlin.json"]
    print(f"insights: {len(files)} files, {len(ads)} ads; complete crawls since {m['since'] or '-'} "
          f"({m['tracked_days']} days, {m['n_weeks']} complete weeks)")
    print(f"  comparables: {dict(Counter(a['comps']['status'] for a in ads))}")
    print(f"  price indicator: {dict(Counter(a['deal']['verdict'] for a in ads if a['deal']))}")
    print(f"  days online measured: {sum(a['days_online'] is not None for a in ads)}, "
          f"price changes: {sum(bool(a['prices']) for a in ads)}, "
          f"earlier ads of the unit: {sum(bool(a['earlier']) for a in ads)}")
    print(f"  Berlin: {berlin['online']} online, {berlin['unconfirmed']} not confirmed, "
          f"eps {berlin['eps']}, time online {berlin['time_online']}, notable {files['notable.json']['n']}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=DATA, help="directory with listings.json and layers/")
    ap.add_argument("--out", type=Path, help="default: <data>/insights")
    args = ap.parse_args()
    try:
        db = store.connect()
        store.require_schema(db)
        h = load(db, date.today().isoformat(), args.data)
        f = args.data / "listings.json"
        exported = {l["id"] for l in json.loads(f.read_text(encoding="utf-8"))} if f.exists() else None
        files = build(h, exported)
        files["meta.json"]["rows_read"] = db.rows_read
        write(files, args.out or args.data / "insights")
        report(files)
        print(f"D1 rows read {db.rows_read}, written {db.rows_written}")
        return 0
    except (CloudflareError, OSError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

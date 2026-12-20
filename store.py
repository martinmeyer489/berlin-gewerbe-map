#!/usr/bin/env python3
"""History store: the only writer of the Cloudflare D1 database `berlin-gewerbe`.

Every scrape is recorded per source; nothing is ever deleted. data/listings.json is
an export of what D1 says is online.

    agent-secret exec CLOUDFLARE_API_TOKEN -- python3 store.py <command> [--dry-run]

    migrate          create/extend the schema (additive, idempotent)
    backfill-git     replay the git revisions of data/listings.json
    flush            record crawls that were spooled while D1 was unreachable
    export           write data/listings.json from the ads that are online
    ingest-enriched  store the results of enrich.py / build_kieze.py / assess.py
    stats            show what is stored (read only)
    backup           all tables as gzipped JSONL to R2 under backups/<date>/
    restore DATE     load such a backup; never overwrites existing rows
    lifecycle        expire raw pages (not backups/) in R2 after 90 days

`--memory` runs any command on an empty in-memory database (a rehearsal).

THE CRAWLER CONTRACT
--------------------
The crawler reports each source in sources.common.CRAWL_STATUS:

    {"gsg": {"status": "complete", "count": 140, "reason": ""}, ...}

  complete  every offer was read. Only then can ads that were not seen be marked gone.
  partial   some offers were read: ads are recorded, none is marked gone.
  failed    nothing usable was read. Its ads are simply missing from the list.
  skipped, or no entry: not crawled (paused, forbidden, flags). Nothing is recorded, so
            its ads stay as they are and are exported with `stale: true` once they
            have not been seen for STALE_DAYS.

scrape.py turns that into SourceRuns (see source_runs there) and hands them over with
the raw, NOT yet deduplicated ads. `seen` is the set of ids really found in this
crawl, without copies of earlier ads; None means all ads of that source in the list.

Run status in D1: ok | partial | failed | suspect (complete, but fewer than 60 % of the
expected ads: nothing is marked gone).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import cloudflare
from cloudflare import CloudflareError, bulk, json_chunks
from dedupe import is_duplicate, merge_listings
from normalize import normalize

HERE = Path(__file__).parent
DATA = HERE / "data"
LISTINGS = DATA / "listings.json"
SCHEMA = HERE / "d1" / "schema.sql"
PENDING = DATA / "pending"            # crawls waiting for D1 (git-ignored)

GUARD_RATIO = 0.6         # fewer ads than this share of the baseline -> suspect
GUARD_RUNS = 7            # baseline = median of that many ok runs
MIN_HISTORY = 3           # with fewer ok runs the ads now online also count
RAW_DAYS = 90
STALE_DAYS = 3            # online in D1, but not seen for longer than this
# R2 prefixes that get an expiry rule
SOURCES = ["kleinanzeigen", "gewobag", "wbm", "gesobau", "howoge", "bim", "gsg"]

# columns store.py adds to the original `listings` table
ADDED_COLUMNS = {
    "source": "TEXT", "address": "TEXT", "gone_on": "TEXT",
    "record_json": "TEXT",      # the scraped ad as the crawler delivered it
    "record_on": "TEXT",        # day record_json was last written
    "content_hash": "TEXT",
    "distances_json": "TEXT", "kiez_plr_id": "TEXT",
    "enriched_json": "TEXT",    # latest zoning/Kiez/score record, compact
    "enriched_hash": "TEXT", "enriched_on": "TEXT",
}
VIEWS = {
    "v_assessments": """SELECT l.id AS listing_id, u.key AS use_id,
        json_extract(u.value,'$.status') AS status,
        json_extract(u.value,'$.confidence') AS confidence
        FROM listings l, json_each(l.enriched_json,'$.assessments') u""",
    "v_founder_evaluations": """SELECT l.id AS listing_id, u.key AS use_id,
        json_extract(u.value,'$.score') AS score,
        json_extract(u.value,'$.verdict') AS verdict,
        json_extract(u.value,'$.pillars') AS pillars_json,
        l.kiez_plr_id, l.gone_on
        FROM listings l, json_each(l.enriched_json,'$.founder_decisions') u""",
}


@dataclass
class SourceRun:
    source: str
    status: str                  # complete | partial | failed
    reason: str = ""
    seen: set | None = None


def connect(memory: bool = False):
    return cloudflare.Sqlite() if memory else cloudflare.D1()


def now_local() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def warn(msg: str) -> None:
    print(f"WARNING: {msg}", file=sys.stderr, flush=True)


# ------------------------------------------------------------------ schema

def migrate(db) -> None:
    sql = re.sub(r"--[^\n]*", "", SCHEMA.read_text(encoding="utf-8"))
    db.batch([(s.strip(), []) for s in sql.split(";") if s.strip()])
    have = {r[0] for r in db.execute("SELECT name FROM pragma_table_info('listings')").fetchall()}
    new = [c for c in ADDED_COLUMNS if c not in have]
    if new:
        db.batch([(f"ALTER TABLE listings ADD COLUMN {c} {ADDED_COLUMNS[c]}", []) for c in new])
    db.batch([(f"CREATE VIEW IF NOT EXISTS {n} AS {s}", []) for n, s in VIEWS.items()])
    db.batch([("UPDATE listings SET source=CASE WHEN id LIKE 'gewobag%' THEN 'gewobag' "
               "WHEN id LIKE 'wbm%' THEN 'wbm' WHEN id LIKE 'gesobau%' THEN 'gesobau' "
               "ELSE 'kleinanzeigen' END WHERE source IS NULL", [])])


def require_schema(db) -> None:
    have = {r[0] for r in db.execute("SELECT name FROM pragma_table_info('listings')").fetchall()}
    if not have >= set(ADDED_COLUMNS):
        raise CloudflareError("the D1 schema is not migrated yet: run `store.py migrate` first")


# ------------------------------------------------------------------ ad records

# raw facts of the ad, not values derived by normalize.py: a better parser must not
# look like an edited ad. A change of any of them is a new observation
CONTENT_FIELDS = ("title", "price", "area_m2", "description", "nebenkosten_raw",
                  "provision_raw", "objektart", "etage", "available_from",
                  "warm_rent_raw", "address")
EDIT_FIELDS = ("title", "description", "area_sqm", "nebenkosten_raw", "provision_raw", "etage")
# derived again on every run, or kept in columns of their own
DROP_FROM_RECORD = {"first_seen", "last_seen", "days_on_market", "sources", "signals",
                    "nearby", "distances", "foot_traffic", "pedestrian_zone"}

STATE_COLS = ["id", "source", "url", "title", "first_seen", "last_seen", "gone_on",
              "price_raw", "price_eur", "price_kind", "area_sqm", "eur_per_sqm",
              "listing_type", "lat", "lon", "image", "district", "plz", "content_hash",
              "record_on"]
ROW_COLS = ["id", "source", "url", "title", "description", "image", "plz", "district",
            "address", "lat", "lon", "price_raw", "price_eur", "negotiable", "price_kind",
            "area_sqm", "area_source", "eur_per_sqm", "listing_type", "foot_traffic",
            "pedestrian_zone", "nearby_json", "distances_json", "first_seen", "last_seen",
            "gone_on", "active", "record_json", "record_on", "content_hash", "updated_at"]
OSM_COLS = ("foot_traffic", "nearby_json", "distances_json")
OBS_COLS = ["listing_id", "seen_on", "content_hash", "run_id", "price_eur", "price_raw",
            "price_kind", "area_sqm", "eur_per_sqm", "negotiable", "nebenkosten_raw",
            "provision_raw", "title", "description"]
EVENT_COLS = ["listing_id", "on_date", "kind", "old", "new"]
RUN_COLS = ["run_id", "source", "started_at", "finished_at", "status", "n_seen",
            "n_new", "n_gone", "n_changed", "baseline", "baseline_reset", "error", "origin"]


def _dumps(v) -> str:
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _hash(v) -> str:
    return hashlib.sha1(_dumps(v).encode()).hexdigest()[:16]


def _squash(v):
    return re.sub(r"\s+", " ", v).strip() if isinstance(v, str) else v


def _num(v) -> str:
    return "" if v is None else f"{v:.2f}".rstrip("0").rstrip(".")


def source_of(ad: dict) -> str:
    return ad.get("source") or "kleinanzeigen"


def content_hash(ad: dict) -> str:
    return _hash([_squash(ad.get(f)) or None for f in CONTENT_FIELDS])


def listing_row(ad: dict, day: str, now: str) -> dict:
    """Database row for an ad that was seen on `day`."""
    osm = bool(ad.get("nearby"))
    return {
        **{c: ad.get(c) for c in ("id", "plz", "district", "address", "image", "lat", "lon",
                                  "description", "price_eur", "price_kind", "area_sqm",
                                  "area_source", "eur_per_sqm", "listing_type")},
        "source": source_of(ad), "url": ad.get("url") or "", "title": ad.get("title") or "",
        "price_raw": ad.get("price"), "negotiable": int(bool(ad.get("negotiable"))),
        "foot_traffic": ad.get("foot_traffic") if osm else None,
        "pedestrian_zone": int(bool(ad.get("pedestrian_zone"))),
        "nearby_json": _dumps(ad["nearby"]) if osm else None,
        "distances_json": _dumps(ad["distances"]) if ad.get("distances") else None,
        "first_seen": min(ad.get("first_seen") or day, day), "last_seen": day,
        "gone_on": None, "active": 1,
        "record_json": _dumps({k: v for k, v in ad.items() if k not in DROP_FROM_RECORD}),
        "record_on": day, "content_hash": content_hash(ad), "updated_at": now,
    }


def upsert_listings(rows: list[dict]):
    sets = []
    for c in ROW_COLS:
        if c in ("id", "source"):
            continue
        if c == "first_seen":
            sets.append("first_seen=MIN(COALESCE(listings.first_seen,excluded.first_seen),excluded.first_seen)")
        elif c in OSM_COLS:          # only enrich.py knows these; a fresh crawl does not
            sets.append(f"{c}=COALESCE(excluded.{c},listings.{c})")
        elif c == "pedestrian_zone":
            sets.append("pedestrian_zone=CASE WHEN excluded.nearby_json IS NULL "
                        "THEN listings.pedestrian_zone ELSE excluded.pedestrian_zone END")
        else:
            sets.append(f"{c}=excluded.{c}")
    return bulk("listings", ROW_COLS, rows, f"(id) DO UPDATE SET {','.join(sets)}")


def change_events(old: dict, ad: dict, day: str) -> list[dict]:
    """Events between the stored facts (record, or bare columns) and the new ad."""
    ev = lambda kind, a="", b="": {"listing_id": ad["id"], "on_date": day, "kind": kind,
                                   "old": a, "new": b}
    out, edited = [], []
    p0, p1 = old.get("price_eur"), ad.get("price_eur")
    if p0 != p1:
        if p0 is not None and p1 is not None and old.get("price_kind") == ad.get("price_kind"):
            out.append(ev("price_drop" if p1 < p0 else "price_rise", _num(p0), _num(p1)))
        else:
            edited.append("price")
    for f in EDIT_FIELDS:
        a, b = _squash(old.get(f)), _squash(ad.get(f))
        if not a or not b or a == b:
            continue                 # learned a detail we did not know, not an edit
        if f == "description" and b.startswith(a.rstrip(" .…")):
            continue                 # list-page teaser replaced by the full text
        edited.append(f)
    if edited:
        out.append(ev("edited", "", ",".join(edited)))
    return out


# ------------------------------------------------------------------ reading

def _pages(db, table: str, cols: list[str], key: str, page: int, where: str = "1=1"):
    last = ""
    while True:
        rows = db.execute(f"SELECT {','.join(cols)} FROM {table} WHERE {key} > ? AND {where} "
                          f"ORDER BY {key} LIMIT {page}", [last]).fetchall()
        yield from rows
        if len(rows) < page:
            return
        last = rows[-1][cols.index(key)]


def load_state(db) -> dict[str, dict]:
    state = {r[0]: dict(zip(STATE_COLS, r), property_id=None)
             for r in _pages(db, "listings", STATE_COLS, "id", 5000)}
    for lid, pid in _pages(db, "listing_property", ["listing_id", "property_id"], "listing_id", 10000):
        if lid in state:
            state[lid]["property_id"] = pid
    return state


READ_COLS = ["id", "record_json", "source", "url", "title", "description", "image", "plz",
             "district", "lat", "lon", "price_raw", "area_sqm", "area_source", "foot_traffic",
             "pedestrian_zone", "nearby_json", "distances_json", "first_seen", "last_seen"]


def _ad_from_row(row) -> dict:
    """The scraped record plus what enrich.py found out; rows written before the
    history store have no record and are rebuilt from their columns."""
    r = dict(zip(READ_COLS, row))
    if r["record_json"]:
        ad = json.loads(r["record_json"])
    else:
        ad = {k: r[k] for k in ("id", "source", "url", "title", "description", "image", "plz",
                                "district", "lat", "lon")}
        ad["price"] = r["price_raw"] or ""
        ad["area_m2"] = (f"{r['area_sqm']:.2f}".rstrip("0").rstrip(".").replace(".", ",")
                         if r["area_sqm"] and r["area_source"] == "listing" else "")
    if r["nearby_json"]:
        ad.update(nearby=json.loads(r["nearby_json"]), foot_traffic=r["foot_traffic"],
                  pedestrian_zone=bool(r["pedestrian_zone"]))
        if r["distances_json"]:
            ad["distances"] = json.loads(r["distances_json"])
    ad["first_seen"], ad["last_seen"] = r["first_seen"], r["last_seen"]
    return ad


def load_previous(db) -> dict[str, dict]:
    """Everything known so far (offline ads too, they may come back), so the
    crawler needs detail pages only for ads it has never seen."""
    require_schema(db)
    return {r[0]: _ad_from_row(r) for r in _pages(db, "listings", READ_COLS, "id", 1000)}


# ------------------------------------------------------------------ 60 % guard

def judge(db, source: str, n_seen: int, day: str, online: int) -> tuple[str, float | None, int, str | None]:
    """(status, baseline, baseline_reset, note) of a complete crawl.

    Baseline: median of the last 7 ok runs (latest run per day), but at least the
    last ok run, so a jump in supply is protected from the next day on. With fewer
    than 3 ok runs, the number of ads stored as online counts as well.
    A lower level is accepted when three days in a row agree within 20 %
    (never for zero ads), or at once with STORE_ACCEPT_LOW=<source>[,<source>].
    """
    rows = db.execute("SELECT substr(started_at,1,10), status, n_seen, baseline_reset FROM runs "
                      "WHERE source=? AND origin='scrape' AND status IN ('ok','suspect') "
                      "AND substr(started_at,1,10) < ? ORDER BY started_at DESC LIMIT 60",
                      [source, day]).fetchall()
    per_day, seen_days = [], set()
    for r in rows:
        if r[0] not in seen_days:
            seen_days.add(r[0])
            per_day.append(r)
    ok = []
    for r in per_day:
        if r[1] == "ok":
            ok.append(r[2])
            if r[3]:
                break                        # older runs belong to the old, higher level
    ok = ok[:GUARD_RUNS]
    candidates = [statistics.median(ok), ok[0]] if ok else []
    if len(ok) < MIN_HISTORY:
        candidates.append(online)
    baseline = max(candidates)
    if n_seen >= GUARD_RATIO * baseline:
        if n_seen == 0 and baseline == 0:
            return "ok", 0, 0, "no ads found"
        return "ok", baseline, 0, None
    if source in os.environ.get("STORE_ACCEPT_LOW", "").split(","):
        return "ok", baseline, 1, "lower level accepted by the owner"
    last = per_day[:2]
    if n_seen and len(last) == 2 and all(
            r[1] == "suspect" and r[2] and abs(r[2] - n_seen) <= 0.2 * max(r[2], n_seen) for r in last):
        return "ok", baseline, 1, "lower level confirmed on three days in a row"
    return "suspect", baseline, 0, f"only {n_seen} ads, expected about {baseline:.0f}"


# ------------------------------------------------------------------ properties

CELL_LAT, CELL_LON = 40 / 111_320, 40 / (111_320 * math.cos(math.radians(52.7)))


def _cell(a):
    return math.floor(a["lat"] / CELL_LAT), math.floor(a["lon"] / CELL_LON)


def assign_properties(ads: list[dict], state: dict[str, dict],
                      online: set[str]) -> tuple[list[dict], list[dict]]:
    """Link ads without a property to the unit of an earlier matching ad.

    The match is dedupe.is_duplicate (38 m, area, €/m²), or same title and same
    area nearby: the same unit offered again at another price. Many Kleinanzeigen
    ads only carry a neighbourhood centre as position; where four or more ads share
    one exact point, the title must match too. Landlords list each unit once, so two ads
    of one landlord are the same unit only if the earlier one is no longer in `online`.
    """
    grid, at_point = defaultdict(list), defaultdict(int)
    usable = lambda a: a.get("lat") is not None and a.get("lon") is not None and a.get("area_sqm")
    for a in state.values():
        if usable(a):
            at_point[a["lat"], a["lon"]] += 1
            if a.get("property_id"):
                grid[_cell(a)].append(a)
    for a in ads:
        if a["id"] not in state and usable(a):
            at_point[a["lat"], a["lon"]] += 1
    props, links = [], []
    for a in ads:
        if not usable(a) or (state.get(a["id"]) or {}).get("property_id"):
            continue
        cy, cx = _cell(a)
        vague = at_point[a["lat"], a["lon"]] >= 4
        title = _squash(a.get("title") or "").lower()
        pid = None
        for b in (b for dy in (-1, 0, 1) for dx in (-1, 0, 1) for b in grid[cy + dy, cx + dx]):
            if b["id"] == a["id"]:
                continue
            landlord = source_of(a) == source_of(b) != "kleinanzeigen"
            if landlord and b["id"] in online:
                continue
            if title and title == _squash(b.get("title") or "").lower():
                # position and area decide; without `source` dedupe.py compares any two ads
                match = is_duplicate({**a, "eur_per_sqm": None, "source": None}, b)
            else:
                match = not vague and not landlord and is_duplicate(a, b)
            if match:
                pid = b["property_id"]
                break
        if pid is None:
            pid = "p_" + a["id"]
            props.append({"property_id": pid, "lat": a["lat"], "lon": a["lon"],
                          "address": a.get("address"), "area_sqm": a["area_sqm"],
                          "first_seen": a.get("first_seen")})
        links.append({"listing_id": a["id"], "property_id": pid})
        grid[cy, cx].append({**a, "property_id": pid})
    return props, links


# ------------------------------------------------------------------ recording

def _seen_elsewhere(ads: list[dict], state: dict[str, dict]) -> set[str]:
    """Known ads that an already merged record lists under `sources`. They are
    online too; only their twin was kept."""
    by_url = {s["url"]: lid for lid, s in state.items() if s.get("url")}
    out = set()
    for ad in ads:
        for s in ad.get("sources") or []:
            lid = by_url.get(s.get("url"))
            if lid and lid != ad["id"]:
                out.add(lid)
    return out


def record(db, runs: list[SourceRun], ads: list[dict], started_at: str,
           origin: str = "scrape") -> list[dict]:
    """Store one crawl. Returns the rows written to `runs`. Safe to repeat."""
    day, now = started_at[:10], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    ads = [normalize(dict(a)) for a in {a["id"]: a for a in ads}.values()]
    state = load_state(db)
    elsewhere = _seen_elsewhere(ads, state)
    report = []
    found = {run.source: [a for a in ads if source_of(a) == run.source
                          and (run.seen is None or a["id"] in run.seen)] for run in runs}
    # across all sources at once: the same unit is often cross-posted on the same day
    mine = [a for group in found.values() for a in group]
    full = {run.source for run in runs if run.status == "complete"}
    online = {a["id"] for a in mine} | {i for i, s in state.items()
                                        if not s["gone_on"] and s["source"] not in full}
    props, links = assign_properties(mine, state, online)
    stmts = [bulk("properties", ["property_id", "lat", "lon", "address", "area_sqm", "first_seen"], props),
             bulk("listing_property", ["listing_id", "property_id"], links)]

    for run in runs:
        mine = found[run.source]
        seen = {a["id"] for a in mine} | (run.seen or set())
        n_seen = len(seen)
        online = {i for i, s in state.items() if s["source"] == run.source and not s["gone_on"]}
        row = {"run_id": f"{run.source}:{started_at}", "source": run.source,
               "started_at": started_at, "n_seen": n_seen,
               "baseline": None, "baseline_reset": 0, "error": run.reason or None, "origin": origin}
        if run.status == "complete":
            status, row["baseline"], row["baseline_reset"], note = judge(
                db, run.source, n_seen, day, len(online))
            row["error"] = note
        else:
            status = "failed" if run.status == "failed" else "partial"

        # ---- ads that were seen
        rows, obs, events, touched, back = [], [], [], [], []
        n_new = n_changed = 0
        for a in mine:
            s = state.get(a["id"])
            if s and (s["last_seen"] or "") > day:
                continue                              # newer data is already stored
            r = listing_row(a, day, now)
            if s is None:
                n_new += 1
                events.append({"listing_id": a["id"], "on_date": day, "kind": "new"})
            elif s["gone_on"] == day:
                back.append(a["id"])                  # an earlier run today was wrong
            elif s["gone_on"]:
                events.append({"listing_id": a["id"], "on_date": day, "kind": "relisted",
                               "old": s["gone_on"]})
            if s is None or s["content_hash"] != r["content_hash"]:
                obs.append({**r, "listing_id": a["id"], "seen_on": day, "run_id": row["run_id"],
                            "nebenkosten_raw": a.get("nebenkosten_raw"),
                            "provision_raw": a.get("provision_raw")})
            if s and s["content_hash"] != r["content_hash"]:
                touched.append(a)
            if (s is None or origin == "backfill" or s["gone_on"] or s["content_hash"] != r["content_hash"]
                    or any(s[c] != r[c] for c in ("url", "image", "lat", "lon", "district", "plz",
                                                  "price_eur", "price_kind", "area_sqm",
                                                  "eur_per_sqm", "listing_type"))):
                rows.append(r)
        stored = _records(db, [a["id"] for a in touched])
        for a in touched:
            s = state[a["id"]]
            old = normalize(stored[a["id"]]) if a["id"] in stored else s    # same parser for both
            ev = change_events(old, a, day)
            n_changed += bool(ev)
            events += ev

        # ---- ads that were not
        gone = []
        if status == "ok":
            gone = sorted(i for i in online - seen - elsewhere if (state[i]["last_seen"] or "") < day)
            events += [{"listing_id": i, "on_date": day, "kind": "gone"} for i in gone]
        for e in events:
            e.setdefault("old", "")
            e.setdefault("new", "")

        written = {r["id"] for r in rows}
        heartbeat = sorted(i for i in (seen | (elsewhere & online)) - written
                           if i in state and (state[i]["last_seen"] or "") < day
                           and not state[i]["gone_on"])

        # history first, current state second: if a request fails in between, a
        # repeat finds the old state and produces the same rows again
        stmts.append(bulk("runs", RUN_COLS, [{**row, "status": "running"}], "DO NOTHING"))
        stmts.append(bulk("events", EVENT_COLS, events))
        stmts.append(bulk("observations", OBS_COLS, obs))
        stmts.append([("DELETE FROM events WHERE kind='gone' AND on_date=? AND listing_id IN "
                       "(SELECT value FROM json_each(?))", [day, c]) for c in json_chunks(back)])
        stmts.append(upsert_listings(rows))
        stmts.append([("UPDATE listings SET last_seen=? WHERE id IN (SELECT value FROM json_each(?))",
                       [day, c]) for c in json_chunks(heartbeat)])
        stmts.append([("UPDATE listings SET gone_on=?, active=0 WHERE gone_on IS NULL AND id IN "
                       "(SELECT value FROM json_each(?))", [day, c]) for c in json_chunks(gone)])
        row.update(status=status, finished_at=now_local(), n_new=n_new, n_gone=len(gone),
                   n_changed=n_changed)
        stmts.append(bulk("runs", RUN_COLS, [row], "(run_id) DO UPDATE SET " + ",".join(
            f"{c}=excluded.{c}" for c in RUN_COLS if c != "run_id")))
        report.append(row)

    db.batch([s for group in stmts for s in group])
    for r in report:
        print(f"  {r['source']}: {r['status']}, {r['n_seen']} seen, +{r['n_new']} new, "
              f"-{r['n_gone']} gone, {r['n_changed']} changed")
        if r["status"] == "suspect":
            warn(f"{r['source']} looks broken ({r['error']}). No ad was marked gone. If the drop is "
                 f"real, rerun with STORE_ACCEPT_LOW={r['source']}")
        elif r["error"] and r["status"] != "ok" and origin == "scrape":
            warn(f"{r['source']} {r['status']}: {r['error']}")
    return report


def _records(db, ids: list[str]) -> dict[str, dict]:
    out = {}
    for i in range(0, len(ids), 500):
        for lid, rec in db.execute(
                "SELECT id, record_json FROM listings WHERE record_json IS NOT NULL AND id IN "
                "(SELECT value FROM json_each(?))", [_dumps(ids[i:i + 500])]).fetchall():
            out[lid] = json.loads(rec)
    return out


# ------------------------------------------------------------------ spool for D1 outages

def spool(runs: list[SourceRun], ads: list[dict], started_at: str) -> Path:
    PENDING.mkdir(parents=True, exist_ok=True)
    f = PENDING / f"{started_at.replace(':', '')}.json.gz"
    body = {"started_at": started_at, "ads": ads,
            "runs": [{**asdict(r), "seen": sorted(r.seen) if r.seen is not None else None} for r in runs]}
    tmp = f.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(body, ensure_ascii=False).encode()))
    tmp.replace(f)
    return f


def flush(db) -> list[dict]:
    """Record spooled crawls, oldest first; a file is removed once it is stored."""
    report = []
    for f in sorted(PENDING.glob("*.json.gz")):
        body = json.loads(gzip.decompress(f.read_bytes()))
        runs = [SourceRun(**{**r, "seen": set(r["seen"]) if r["seen"] is not None else None})
                for r in body["runs"]]
        print(f"recording spooled crawl {f.name}")
        report += record(db, runs, body["ads"], body["started_at"])
        if not db.dry_run:
            f.unlink()
    return report


# ------------------------------------------------------------------ export

def _stale_before() -> str:
    return time.strftime("%Y-%m-%d", time.localtime(time.time() - STALE_DAYS * 86400))


def export(db, path: Path = LISTINGS, force: bool = False) -> int:
    """Write the ads that are online, merged across sources, plus light history:
    price_prev, price_changed_on, relisted_on, times_listed (only when known) and
    stale=true for ads whose source has not shown them for STALE_DAYS, e.g. because
    it is paused: they may or may not still be online."""
    require_schema(db)
    extra: dict[str, dict] = defaultdict(dict)
    for lid, on, kind, old in db.execute(
            "SELECT e.listing_id, e.on_date, e.kind, e.old FROM events e JOIN listings l "
            "ON l.id=e.listing_id WHERE l.gone_on IS NULL AND e.kind IN "
            "('price_drop','price_rise','relisted') ORDER BY e.on_date").fetchall():
        if kind == "relisted":
            extra[lid]["relisted_on"] = on
        else:
            extra[lid].update(price_prev=float(old), price_changed_on=on)
    for lid, n in db.execute(
            "SELECT lp.listing_id, c.n FROM listing_property lp JOIN (SELECT property_id, COUNT(*) n "
            "FROM listing_property GROUP BY property_id HAVING n > 1) c USING(property_id)").fetchall():
        extra[lid]["times_listed"] = n
    ads, limit = [], _stale_before()
    for row in _pages(db, "listings", READ_COLS, "id", 1000, "gone_on IS NULL"):
        ad = {**normalize(_ad_from_row(row)), **extra.get(row[0], {})}
        if (ad["last_seen"] or "") < limit:
            ad["stale"] = True
        ads.append(ad)
    merged = merge_listings(ads)
    old = len(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else 0
    if not force and (not merged or len(merged) < 0.5 * old):
        raise RuntimeError(f"refusing to replace {old} ads by {len(merged)} (use --force)")
    print(f"export: {len(ads)} ads online, {len(merged)} after merging cross-posts -> {path}")
    if not db.dry_run:
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    return len(merged)


# ------------------------------------------------------------------ enriched data

def compact_enriched(rec: dict) -> dict:
    """The assessment without explanatory texts and map geometry (46 KB -> ~4 KB)."""
    pick = lambda d, keys: {k: d[k] for k in keys if d.get(k) is not None}
    plan = rec.get("planning") or {}
    return {
        **{k: rec.get(k) for k in ("zone_class", "zone_label", "kiez", "building", "brw_2026")},
        "bplan": [b.get("planname") or b.get("name") or b.get("gisid")
                  for b in plan.get("bplan_fest") or []],
        "assessments": {u: pick(a, ("status", "confidence"))
                        for u, a in (rec.get("assessments") or {}).items()},
        "founder_decisions": {u: pick(a, ("score", "verdict", "pillars", "rival_count", "economics"))
                              for u, a in (rec.get("founder_decisions") or {}).items()},
        "cafe_decision": pick(rec.get("cafe_decision") or {}, ("score", "verdict", "pillars", "metrics")),
    }


def _upsert_changed(table: str, key: str, cols: list[str], rows: list[dict], ignore=("updated_at",)):
    """Upsert that does not touch (or bill) rows whose values stayed the same."""
    upd = ",".join(f"{c}=excluded.{c}" for c in cols if c != key)
    diff = " OR ".join(f"{table}.{c} IS NOT excluded.{c}" for c in cols if c != key and c not in ignore)
    return bulk(table, cols, rows, f"({key}) DO UPDATE SET {upd} WHERE {diff}")


SIGNALS = ("existing_gastro", "no_gastro", "has_exhaust", "has_terrace", "has_shopfront", "has_ablose")
SIGNAL_COLS = ["listing_id", "space_category", "floor_hint", *SIGNALS, "days_on_market",
               "rail_stations_500m", "nearest_rail_m", "cafes_150m", "cafes_400m", "bakeries_400m",
               "nearest_cafe_m", "supermarkets_400m", "unis_colleges_600m", "nearest_pedestrian_m"]
CAFE_COLS = ["listing_id", "score", "verdict", "demand_score", "competition_score", "space_score",
             "economics_score", "zoning_score", "eps_vs_district_pct", "daily_rent_eur",
             "coffees_per_day_breakeven", "competition_density", "pros_json", "risks_json",
             "questions_json", "updated_at"]
BENCHMARK_COLS = ["district", "listing_count", "retail_count", "median_rent_eur", "median_eps",
                  "p25_eps", "p75_eps", "median_area_sqm", "median_foot_traffic",
                  "median_cafes_400m", "updated_at"]
KIEZ_COLS = ["plr_id", "name", "district", "population", "density_per_km2", "purchasing_power",
             "trend", "brw_eur_sqm", "center_name", "vibe_id", "vibe_label", "cafes_count",
             "fitness_count", "active_listings", "opportunity_json", "updated_at"]


def signal_row(ad: dict) -> dict:
    sig, nb, dist = ad.get("signals") or {}, ad.get("nearby") or {}, ad.get("distances") or {}
    return {"listing_id": ad["id"], "space_category": ad.get("space_category"),
            "floor_hint": ad.get("floor_hint"), **{s: int(bool(sig.get(s))) for s in SIGNALS},
            "days_on_market": ad.get("days_on_market") or 0,
            "rail_stations_500m": nb.get("rail_stations"), "nearest_rail_m": dist.get("nearest_rail_m"),
            "cafes_150m": nb.get("cafes_150m"), "cafes_400m": nb.get("cafes"),
            "bakeries_400m": nb.get("bakeries"), "nearest_cafe_m": dist.get("nearest_cafe_m"),
            "supermarkets_400m": nb.get("supermarkets"), "unis_colleges_600m": nb.get("unis_colleges"),
            "nearest_pedestrian_m": dist.get("nearest_pedestrian_m")}


def cafe_row(lid: str, dec: dict, now: str) -> dict:
    pil, met = dec.get("pillars") or {}, dec.get("metrics") or {}
    return {"listing_id": lid, "score": dec.get("score", 0), "verdict": dec.get("verdict", "unsuitable"),
            **{f"{p}_score": pil.get(p) for p in ("demand", "competition", "space", "economics", "zoning")},
            **{k: met.get(k) for k in ("eps_vs_district_pct", "daily_rent_eur",
                                       "coffees_per_day_breakeven", "competition_density")},
            "pros_json": _dumps(dec.get("pros", [])), "risks_json": _dumps(dec.get("risks", [])),
            "questions_json": _dumps(dec.get("landlord_questions", [])), "updated_at": now}


def kiez_row(pid: str, k: dict, now: str) -> dict:
    vibe = k.get("vibe") or {}
    return {**{c: k.get(c) for c in KIEZ_COLS}, "plr_id": pid, "name": k.get("name", pid),
            "vibe_id": vibe.get("id"),
            "vibe_label": f"{vibe.get('emoji', '')} {vibe.get('label', '')}".strip() or None,
            "opportunity_json": _dumps(k.get("opportunity") or {}), "updated_at": now}


def ingest_enriched(db, data: Path = DATA) -> int:
    """Keep the latest enriched record with each ad. Only ads whose result changed
    are written. Ads that go offline keep their last record."""
    require_schema(db)
    now, day = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), time.strftime("%Y-%m-%d")
    load = lambda n: json.loads((data / n).read_text(encoding="utf-8")) if (data / n).exists() else None
    known = dict(_pages(db, "listings", ["id", "enriched_hash"], "id", 10000))
    rows, sigs, cafes, unknown = [], [], [], 0
    for ad in load("listings.json") or []:
        if ad["id"] not in known:
            unknown += 1
            continue
        f = data / "assess" / f"{ad['id']}.json"
        rec = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        comp = compact_enriched(rec) if rec else None
        osm = {"foot_traffic": ad.get("foot_traffic"), "pedestrian_zone": int(bool(ad.get("pedestrian_zone"))),
               "nearby_json": _dumps(ad["nearby"]) if ad.get("nearby") else None,
               "distances_json": _dumps(ad["distances"]) if ad.get("distances") else None}
        h = _hash([comp, osm])
        if known[ad["id"]] != h and (comp or osm["nearby_json"]):
            rows.append({"id": ad["id"], **osm, "enriched_json": _dumps(comp) if comp else None,
                         "zone_class": rec.get("zone_class"), "zone_label": rec.get("zone_label"),
                         "kiez_plr_id": (rec.get("kiez") or {}).get("plr_id"),
                         "enriched_hash": h, "enriched_on": day})
        sigs.append(signal_row(ad))
        if rec.get("cafe_decision"):
            cafes.append(cafe_row(ad["id"], rec["cafe_decision"], now))
    cols = ["id", "foot_traffic", "pedestrian_zone", "nearby_json", "distances_json", "enriched_json",
            "zone_class", "zone_label", "kiez_plr_id", "enriched_hash", "enriched_on"]
    sets = ",".join(f"{c}=COALESCE(json_extract(j.value,'$[{i}]'),listings.{c})"
                    for i, c in enumerate(cols) if c != "id")
    stmts = [(f"UPDATE listings SET {sets} FROM json_each(?) j WHERE listings.id=json_extract(j.value,'$[0]')",
              [chunk]) for chunk in json_chunks([[r[c] for c in cols] for r in rows])]
    # signals and café scores are also flattened for easy SQL; hash of this table's
    # own values decides, days_on_market alone is no reason to write
    stmts += _upsert_changed("listing_signals", "listing_id", SIGNAL_COLS, sigs, ("days_on_market",))
    stmts += _upsert_changed("cafe_evaluations", "listing_id", CAFE_COLS, cafes)
    stmts += _upsert_changed("district_benchmarks", "district", BENCHMARK_COLS,
                             [{**b, "district": d, "updated_at": now}
                              for d, b in (load("benchmarks.json") or {}).items()])
    stmts += _upsert_changed("kiez_profiles", "plr_id", KIEZ_COLS,
                             [kiez_row(p, k, now) for p, k in (load("kieze.json") or {}).items()])
    stmts += _upsert_changed("business_uses", "id", ["id", "label"],
                             (load("business_uses.json") or {}).get("uses", []))
    db.batch(stmts)
    print(f"ingest-enriched: {len(rows)} of {len(sigs)} ads changed")
    if unknown:
        warn(f"{unknown} ads in listings.json are not in D1 and were skipped")
    return len(rows)


# ------------------------------------------------------------------ git backfill

def git_revisions(repo: Path = HERE) -> list[tuple[str, str, list[dict]]]:
    """[(sha, commit day, ads)] of data/listings.json, oldest first."""
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True,
                                    capture_output=True, text=True).stdout
    out = []
    for line in git("log", "--reverse", "--format=%h %cs", "--", "data/listings.json").splitlines():
        sha, on = line.split()
        try:
            out.append((sha, on, json.loads(git("show", f"{sha}:data/listings.json"))))
        except (subprocess.CalledProcessError, ValueError) as e:
            warn(f"revision {sha} skipped: {type(e).__name__}")
    return out


def backfill(db, revisions) -> dict[str, int]:
    """Replay revisions in memory, then add the result to the store.

    Nobody knows how complete those crawls were, so they are stored as `partial`.
    Only with hindsight is an ad marked gone: when at least two later crawls both
    lack it. Existing rows win: only gaps are filled and first_seen may move back.
    """
    require_schema(db)
    mem = cloudflare.Sqlite()
    migrate(mem)
    crawls, last_sig = [], None
    for sha, on, ads in revisions:
        sig = sorted((a["id"], a.get("title", ""), a.get("price", "")) for a in ads)
        if not ads or sig == last_sig:
            print(f"  {sha}: same crawl as before, only re-processed - skipped")
            continue
        last_sig = sig
        crawls.append((sha, max((a.get("last_seen") or on for a in ads)), ads))
    present = []
    for sha, day, ads in crawls:
        print(f"  {sha} ({day}): {len(ads)} ads")
        for a in ads:
            a.setdefault("source", "kleinanzeigen")
        present.append((day, {a["id"] for a in ads} | _seen_elsewhere(ads, load_state(mem))))
        record(mem, [SourceRun(s, "partial", f"git {sha}") for s in sorted({source_of(a) for a in ads})],
               ads, f"{day}T00:00:00", origin="backfill")
    for lid in load_state(mem):
        last = max(i for i, (_, ids) in enumerate(present) if lid in ids)
        if len(present) - last > 2:
            day = present[last + 1][0]
            mem.batch([("UPDATE listings SET gone_on=?, active=0 WHERE id=?", [day, lid]),
                       ("INSERT INTO events VALUES (?,?,'gone','','')", [lid, day])])
    mem.batch([("UPDATE runs SET n_gone=(SELECT COUNT(*) FROM events e JOIN listings l ON "
                "l.id=e.listing_id WHERE e.kind='gone' AND e.on_date=substr(runs.started_at,1,10) "
                "AND l.source=runs.source)", [])])

    def rows(table, cols):
        return [dict(zip(cols, r)) for r in mem.execute(f"SELECT {','.join(cols)} FROM {table}").fetchall()]

    target = load_state(db)
    had_new = {r[0] for r in db.execute("SELECT listing_id FROM events WHERE kind='new'").fetchall()}
    events = [e for e in rows("events", EVENT_COLS) if not (e["kind"] == "new" and e["listing_id"] in had_new)]
    links = [l for l in rows("listing_property", ["listing_id", "property_id"])
             if not (target.get(l["listing_id"]) or {}).get("property_id")]
    used = {l["property_id"] for l in links}
    pcols = ["property_id", "lat", "lon", "address", "area_sqm", "first_seen"]
    props = [p for p in rows("properties", pcols) if p["property_id"] in used]
    # a listing row may only be completed while the daily runs have not touched it
    free = "listings.record_on IS NULL AND excluded.last_seen >= COALESCE(listings.last_seen,'')"
    sets = ",".join(f"{c}=CASE WHEN {free} THEN excluded.{c} ELSE listings.{c} END"
                    for c in ROW_COLS
                    if c not in ("id", "source", "first_seen", "pedestrian_zone", *OSM_COLS))
    # the live OSM values come from the latest enrich.py run, git has older ones
    sets += "".join(f",{c}=COALESCE(listings.{c},excluded.{c})" for c in OSM_COLS)
    sets += (",pedestrian_zone=CASE WHEN listings.nearby_json IS NULL THEN excluded.pedestrian_zone "
             "ELSE listings.pedestrian_zone END")
    stmts = (bulk("runs", RUN_COLS, rows("runs", RUN_COLS)) + bulk("events", EVENT_COLS, events)
             + bulk("observations", OBS_COLS, rows("observations", OBS_COLS))
             + bulk("properties", pcols, props) + bulk("listing_property", ["listing_id", "property_id"], links)
             + bulk("listings", ROW_COLS, rows("listings", ROW_COLS),
                    f"(id) DO UPDATE SET first_seen=MIN(COALESCE(listings.first_seen,excluded.first_seen),"
                    f"excluded.first_seen),{sets} WHERE ({free}) OR excluded.first_seen < listings.first_seen"))
    db.batch(stmts)
    return {"runs": len(rows("runs", RUN_COLS)), "listings": len(load_state(mem)),
            **dict(mem.execute("SELECT kind, COUNT(*) FROM events GROUP BY kind").fetchall())}


# ------------------------------------------------------------------ stats, backup, restore

def stats(db) -> None:
    require_schema(db)
    q = lambda sql: db.execute(sql).fetchall()
    print("ads by source (not gone / total):")
    for src, on, total, last, stale in q(
            f"SELECT source, SUM(gone_on IS NULL), COUNT(*), MAX(last_seen), SUM(gone_on IS NULL "
            f"AND last_seen < '{_stale_before()}') FROM listings GROUP BY source"):
        print(f"  {src}: {on} / {total}, last seen {last}" + (f", {stale} stale" if stale else ""))
    print("events:", dict(q("SELECT kind, COUNT(*) FROM events GROUP BY kind")))
    print("observations:", q("SELECT COUNT(*) FROM observations")[0][0])
    print("properties with several ads:", q(
        "SELECT COUNT(*) FROM (SELECT 1 FROM listing_property GROUP BY property_id HAVING COUNT(*)>1)")[0][0])
    print("last runs:")
    for r in q("SELECT started_at, source, status, n_seen, n_new, n_gone, error FROM runs "
               "ORDER BY started_at DESC, source LIMIT 12"):
        print("  " + " | ".join("" if v is None else str(v) for v in r))


def _tables(db) -> dict[str, tuple[list[str], list[str]]]:
    """{table: (columns, primary key columns)} of all real tables."""
    out = {}
    for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE "
                              "'sqlite%' AND name NOT LIKE '%cf%KV' ORDER BY name").fetchall():
        info = db.execute(f"SELECT name, pk FROM pragma_table_info('{name}') ORDER BY cid").fetchall()
        out[name] = ([c for c, _ in info], [c for c, pk in sorted(info, key=lambda x: x[1]) if pk])
    return out


def backup(db, r2, day: str | None = None, page: int | None = None) -> dict[str, int]:
    """One gzipped JSONL object per table, then a manifest. No manifest = incomplete."""
    day, counts = day or time.strftime("%Y-%m-%d"), {}
    for table, (cols, pk) in _tables(db).items():
        size = page or (500 if table == "listings" else 5000)
        buf, last, n = io.BytesIO(), None, 0
        with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
            while True:
                where = f"WHERE ({','.join(pk)}) > ({','.join('?' * len(pk))})" if last else ""
                rows = db.execute(f"SELECT {','.join(cols)} FROM {table} {where} "
                                  f"ORDER BY {','.join(pk)} LIMIT {size}", last or []).fetchall()
                for r in rows:
                    gz.write(json.dumps(dict(zip(cols, r)), ensure_ascii=False).encode() + b"\n")
                n += len(rows)
                if len(rows) < size:
                    break
                last = [rows[-1][cols.index(c)] for c in pk]
        counts[table] = n
        print(f"  backups/{day}/{table}.jsonl.gz: {n} rows, {buf.tell() // 1024} KB")
        if not db.dry_run:
            r2.put(f"backups/{day}/{table}.jsonl.gz", buf.getvalue())
    if not db.dry_run:
        r2.put(f"backups/{day}/manifest.json.gz", gzip.compress(json.dumps(
            {"created_at": now_local(), "rows": counts}).encode()))
    return counts


def restore(db, r2, day: str) -> dict[str, int]:
    """Load a backup into a migrated database. Existing rows are left alone."""
    manifest = json.loads(gzip.decompress(r2.get(f"backups/{day}/manifest.json.gz")))["rows"]
    tables = _tables(db)
    frozen = ("price_history", "scrape_runs", "assessments", "founder_evaluations")
    # foreign keys first, the big frozen tables last (they can exceed the daily free quota)
    order = sorted(manifest, key=lambda t: (t in frozen, t not in ("listings", "business_uses")))
    for t in order:
        if t not in tables:
            raise RuntimeError(f"table {t} does not exist: run `store.py migrate` first")
        rows = [json.loads(l) for l in gzip.decompress(r2.get(f"backups/{day}/{t}.jsonl.gz")).splitlines()]
        if len(rows) != manifest[t]:
            raise RuntimeError(f"{t}: {len(rows)} rows, the manifest says {manifest[t]}")
        db.batch(bulk(t, tables[t][0], rows))
        print(f"  {t}: {len(rows)} rows")
    return manifest


def lifecycle_rules(sources=SOURCES, days: int = RAW_DAYS) -> dict:
    """One expiry rule per source prefix. backups/ matches none of them."""
    return {"rules": [{"id": f"raw-{s}-{days}d", "enabled": True, "conditions": {"prefix": f"{s}/"},
                       "deleteObjectsTransition": {"condition": {"type": "Age", "maxAge": days * 86400}}}
                      for s in sources]
            + [{"id": "abort-multipart-7d", "enabled": True, "conditions": {"prefix": ""},
                "abortMultipartUploadsTransition": {"condition": {"type": "Age", "maxAge": 7 * 86400}}}]}


def set_lifecycle(dry_run: bool) -> None:
    body = lifecycle_rules()
    print(json.dumps(body, indent=1))
    if not dry_run:                     # replaces the bucket's whole rule set
        tok = cloudflare.token()
        bucket = os.environ.get("R2_BUCKET") or cloudflare.DEFAULT_BUCKET
        cloudflare.api("PUT", f"/accounts/{cloudflare.account_id(tok)}/r2/buckets/{bucket}/lifecycle",
                       tok, body)
        print("lifecycle rules set")


# ------------------------------------------------------------------ CLI

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dry-run", action="store_true", help="read, but write nothing anywhere")
    common.add_argument("--memory", action="store_true", help="use an empty in-memory database")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("migrate", "backfill-git", "flush", "ingest-enriched", "stats", "backup", "lifecycle"):
        sub.add_parser(name, parents=[common])
    p = sub.add_parser("export", parents=[common])
    p.add_argument("--out", type=Path, default=LISTINGS)
    p.add_argument("--force", action="store_true", help="also when far fewer ads than before")
    p = sub.add_parser("restore", parents=[common])
    p.add_argument("date")
    args = ap.parse_args()

    try:
        if args.cmd == "lifecycle":
            set_lifecycle(args.dry_run or args.memory)
            return 0
        real = connect(args.memory)
        if args.memory:
            migrate(real)
        db = cloudflare.DryRun(real) if args.dry_run else real
        if args.cmd == "migrate":
            migrate(db)
        elif args.cmd == "backfill-git":
            print("replayed:", backfill(db, git_revisions()))
            if args.memory and not args.dry_run:
                stats(db)
        elif args.cmd == "flush":
            flush(db)
        elif args.cmd == "ingest-enriched":
            ingest_enriched(db)
        elif args.cmd == "stats":
            stats(db)
        elif args.cmd == "export":
            export(db, args.out, args.force)
        elif args.cmd == "backup":
            backup(db, None if args.dry_run else cloudflare.R2())
        elif args.cmd == "restore":
            restore(db, cloudflare.R2(), args.date)
        if args.dry_run:
            print(db.report())
        if not args.memory:
            print(f"D1 rows read {real.rows_read}, written {real.rows_written}")
        return 0
    except (CloudflareError, RuntimeError, OSError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

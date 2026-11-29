#!/usr/bin/env python3
"""
Sync the local pipeline output into the Cloudflare D1 database.

Reads data/listings.json, data/assess/<id>.json, data/business_uses.json
and upserts them into D1 (schema: d1/schema.sql). Idempotent — run it after
every scrape/enrich/assess cycle:

  * listings are upserted; ads missing from this scrape are set active=0
    (kept for history, never deleted); first_seen is preserved
  * price_history gets a row only when an ad's price changed
  * assessments are replaced per (listing, use)
  * one scrape_runs row per sync

Stdlib only. Two modes:

    # push via the Cloudflare REST API
    export CF_API_TOKEN=...          # token with "D1: Edit" permission,
                                     # or store it in ~/.config/berlin-gewerbe/cf-api-token
    export CF_ACCOUNT_ID=...         # optional — looked up if missing
    python3 sync_d1.py

    # or just write the SQL batches (e.g. for `wrangler d1 execute --file`)
    python3 sync_d1.py --sql-out d1/out
"""

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "data"
SCHEMA = HERE / "d1" / "schema.sql"
DEFAULT_DB_ID = "c5355ef2-43e9-4911-afa4-2ecb82f0d529"   # berlin-gewerbe
API = "https://api.cloudflare.com/client/v4"
# D1 caps a single SQL statement/request at 100 KB; stay well below
MAX_BATCH_BYTES = 90_000


def q(v) -> str:
    """SQLite literal."""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


LISTING_COLS = [
    "id", "url", "title", "description", "image", "plz", "district", "lat", "lon",
    "price_raw", "price_eur", "negotiable", "price_kind", "area_sqm", "area_source",
    "eur_per_sqm", "listing_type", "foot_traffic", "pedestrian_zone", "nearby_json",
    "zone_class", "zone_label", "first_seen", "last_seen", "active", "updated_at",
]


def listing_row(l: dict, planning: dict, today: str, now: str) -> dict:
    return {
        "id": l["id"], "url": l.get("url", ""), "title": l.get("title", ""),
        "description": l.get("description"), "image": l.get("image"),
        "plz": l.get("plz"), "district": l.get("district"),
        "lat": l.get("lat"), "lon": l.get("lon"),
        "price_raw": l.get("price"), "price_eur": l.get("price_eur"),
        "negotiable": bool(l.get("negotiable")), "price_kind": l.get("price_kind"),
        "area_sqm": l.get("area_sqm"), "area_source": l.get("area_source"),
        "eur_per_sqm": l.get("eur_per_sqm"), "listing_type": l.get("listing_type"),
        "foot_traffic": l.get("foot_traffic"),
        "pedestrian_zone": bool(l.get("pedestrian_zone")),
        "nearby_json": json.dumps(l["nearby"], separators=(",", ":")) if l.get("nearby") else None,
        "zone_class": planning.get("zone_class"), "zone_label": planning.get("zone_label"),
        "first_seen": l.get("first_seen") or today, "last_seen": today,
        "active": True, "updated_at": now,
    }


SIGNAL_COLS = [
    "listing_id", "space_category", "floor_hint", "existing_gastro", "no_gastro",
    "has_exhaust", "has_terrace", "has_shopfront", "has_ablose", "days_on_market",
    "rail_stations_500m", "nearest_rail_m", "cafes_150m", "cafes_400m",
    "bakeries_400m", "nearest_cafe_m", "supermarkets_400m", "unis_colleges_600m",
    "nearest_pedestrian_m",
]

CAFE_EVAL_COLS = [
    "listing_id", "score", "verdict", "demand_score", "competition_score",
    "space_score", "economics_score", "zoning_score", "eps_vs_district_pct",
    "daily_rent_eur", "coffees_per_day_breakeven", "competition_density",
    "pros_json", "risks_json", "questions_json", "updated_at",
]

BENCHMARK_COLS = [
    "district", "listing_count", "retail_count", "median_rent_eur",
    "median_eps", "p25_eps", "p75_eps", "median_area_sqm",
    "median_foot_traffic", "median_cafes_400m", "updated_at",
]

KIEZ_COLS = [
    "plr_id", "name", "district", "population", "density_per_km2",
    "purchasing_power", "trend", "brw_eur_sqm", "center_name",
    "vibe_id", "vibe_label", "cafes_count", "fitness_count",
    "active_listings", "opportunity_json", "updated_at",
]

FOUNDER_EVAL_COLS = [
    "listing_id", "use_id", "score", "verdict", "neighborhood_score",
    "style_fit_score", "competition_score", "capability_score",
    "breakeven_units", "kiez_plr_id", "alkis_building_fn", "brw_eur_sqm", "updated_at",
]


def signal_row(l: dict) -> dict:
    sig = l.get("signals") or {}
    nb = l.get("nearby") or {}
    dist = l.get("distances") or {}
    return {
        "listing_id": l["id"],
        "space_category": l.get("space_category"),
        "floor_hint": l.get("floor_hint"),
        "existing_gastro": bool(sig.get("existing_gastro")),
        "no_gastro": bool(sig.get("no_gastro")),
        "has_exhaust": bool(sig.get("has_exhaust")),
        "has_terrace": bool(sig.get("has_terrace")),
        "has_shopfront": bool(sig.get("has_shopfront")),
        "has_ablose": bool(sig.get("has_ablose")),
        "days_on_market": l.get("days_on_market") or 0,
        "rail_stations_500m": nb.get("rail_stations"),
        "nearest_rail_m": dist.get("nearest_rail_m"),
        "cafes_150m": nb.get("cafes_150m"),
        "cafes_400m": nb.get("cafes"),
        "bakeries_400m": nb.get("bakeries"),
        "nearest_cafe_m": dist.get("nearest_cafe_m"),
        "supermarkets_400m": nb.get("supermarkets"),
        "unis_colleges_600m": nb.get("unis_colleges"),
        "nearest_pedestrian_m": dist.get("nearest_pedestrian_m"),
    }


def cafe_eval_row(lid: str, dec: dict, now: str) -> dict:
    pil = dec.get("pillars") or {}
    met = dec.get("metrics") or {}
    return {
        "listing_id": lid,
        "score": dec.get("score", 0),
        "verdict": dec.get("verdict", "unsuitable"),
        "demand_score": pil.get("demand"),
        "competition_score": pil.get("competition"),
        "space_score": pil.get("space"),
        "economics_score": pil.get("economics"),
        "zoning_score": pil.get("zoning"),
        "eps_vs_district_pct": met.get("eps_vs_district_pct"),
        "daily_rent_eur": met.get("daily_rent_eur"),
        "coffees_per_day_breakeven": met.get("coffees_per_day_breakeven"),
        "competition_density": met.get("competition_density"),
        "pros_json": json.dumps(dec.get("pros", []), ensure_ascii=False),
        "risks_json": json.dumps(dec.get("risks", []), ensure_ascii=False),
        "questions_json": json.dumps(dec.get("landlord_questions", []), ensure_ascii=False),
        "updated_at": now,
    }


def _upsert(table: str, pk: str, cols: list[str], row: dict) -> str:
    vals = ",".join(q(row[c]) for c in cols)
    pks = {p.strip() for p in pk.split(",")}
    upd = ",".join(f"{c}=excluded.{c}" for c in cols if c not in pks)
    return f"INSERT INTO {table}({','.join(cols)}) VALUES ({vals}) ON CONFLICT({pk}) DO UPDATE SET {upd};"


def build_statements(listings, assess, catalog, today, now, with_reasons=True, benchmarks=None, kieze=None):
    stmts = []
    for u in (catalog or {}).get("uses", []):
        stmts.append(
            f"INSERT INTO business_uses(id,label) VALUES ({q(u['id'])},{q(u['label'])}) "
            f"ON CONFLICT(id) DO UPDATE SET label=excluded.label;")

    for district, b in (benchmarks or {}).items():
        brow = {**b, "district": district, "updated_at": now}
        stmts.append(_upsert("district_benchmarks", "district", BENCHMARK_COLS, brow))

    for plr_id, k in (kieze or {}).items():
        vibe = k.get("vibe") or {}
        krow = {
            "plr_id": plr_id,
            "name": k.get("name", plr_id),
            "district": k.get("district"),
            "population": k.get("population"),
            "density_per_km2": k.get("density_per_km2"),
            "purchasing_power": k.get("purchasing_power"),
            "trend": k.get("trend"),
            "brw_eur_sqm": k.get("brw_eur_sqm"),
            "center_name": k.get("center_name"),
            "vibe_id": vibe.get("id"),
            "vibe_label": f"{vibe.get('emoji', '')} {vibe.get('label', '')}".strip() or None,
            "cafes_count": k.get("cafes_count"),
            "fitness_count": k.get("fitness_count"),
            "active_listings": k.get("active_listings"),
            "opportunity_json": json.dumps(k.get("opportunity") or {}, separators=(",", ":")),
            "updated_at": now,
        }
        stmts.append(_upsert("kiez_profiles", "plr_id", KIEZ_COLS, krow))

    per = (assess or {}).get("listings", {})
    upd = ",".join(f"{c}=excluded.{c}" for c in LISTING_COLS
                   if c not in ("id", "first_seen"))
    for l in listings:
        rec = per.get(l["id"], {})
        row = listing_row(l, rec, today, now)
        vals = ",".join(q(row[c]) for c in LISTING_COLS)
        stmts.append(
            f"INSERT INTO listings({','.join(LISTING_COLS)}) VALUES ({vals}) "
            f"ON CONFLICT(id) DO UPDATE SET {upd},"
            f"first_seen=MIN(listings.first_seen, excluded.first_seen);")
        stmts.append(_upsert("listing_signals", "listing_id", SIGNAL_COLS, signal_row(l)))
        lid, raw = q(l["id"]), q(l.get("price"))
        # new price_history row only if the price differs from the latest one
        stmts.append(
            f"INSERT INTO price_history(listing_id,seen_on,price_eur,price_raw) "
            f"SELECT {lid},{q(today)},{q(l.get('price_eur'))},{raw} WHERE NOT EXISTS ("
            f"SELECT 1 FROM price_history WHERE listing_id={lid} AND price_raw IS {raw} "
            f"AND seen_on=(SELECT MAX(seen_on) FROM price_history WHERE listing_id={lid})) "
            f"ON CONFLICT DO NOTHING;")
        for use_id, a in rec.get("assessments", {}).items():
            reasons = json.dumps(a.get("reasons", []), ensure_ascii=False) if with_reasons else None
            stmts.append(
                f"INSERT INTO assessments(listing_id,use_id,status,confidence,reasons_json) "
                f"VALUES ({lid},{q(use_id)},{q(a.get('status'))},{q(a.get('confidence'))},{q(reasons)}) "
                f"ON CONFLICT(listing_id,use_id) DO UPDATE SET status=excluded.status,"
                f"confidence=excluded.confidence,reasons_json=excluded.reasons_json;")
        if rec.get("cafe_decision"):
            stmts.append(_upsert(
                "cafe_evaluations", "listing_id", CAFE_EVAL_COLS,
                cafe_eval_row(l["id"], rec["cafe_decision"], now),
            ))
        k_plr = (rec.get("kiez") or {}).get("plr_id")
        b_fn = (rec.get("building") or {}).get("function")
        brw_v = (rec.get("brw_2026") or {}).get("eur_sqm")
        for use_id, fev in (rec.get("founder_decisions") or {}).items():
            pil = fev.get("pillars") or {}
            frow = {
                "listing_id": l["id"],
                "use_id": use_id,
                "score": fev.get("score", 0),
                "verdict": fev.get("verdict", "unsuitable"),
                "neighborhood_score": pil.get("neighborhood"),
                "style_fit_score": pil.get("style_fit"),
                "competition_score": pil.get("competition"),
                "capability_score": pil.get("capability"),
                "breakeven_units": (fev.get("economics") or {}).get("breakeven_units"),
                "kiez_plr_id": k_plr,
                "alkis_building_fn": b_fn,
                "brw_eur_sqm": brw_v,
                "updated_at": now,
            }
            stmts.append(_upsert("founder_evaluations", "listing_id,use_id", FOUNDER_EVAL_COLS, frow))

    # ads not in this scrape -> inactive; changes() = how many just went away
    stmts.append(f"UPDATE listings SET active=0 WHERE active=1 AND last_seen < {q(today)};")
    stmts.append(
        f"INSERT INTO scrape_runs(run_at,n_active,n_new,n_gone) VALUES ({q(now)},"
        f"(SELECT COUNT(*) FROM listings WHERE active=1),"
        f"(SELECT COUNT(*) FROM listings WHERE first_seen={q(today)}),changes());")
    return stmts


def batches(stmts, limit=MAX_BATCH_BYTES):
    """Group statements into requests below the D1 size limit. The final two
    statements (deactivate + run log) must share a request for changes()."""
    head, tail = stmts[:-2], " ".join(stmts[-2:])
    out, cur, size = [], [], 0
    for s in head:
        n = len(s.encode())
        if cur and size + n > limit:
            out.append(" ".join(cur)); cur, size = [], 0
        cur.append(s); size += n + 1
    if cur and size + len(tail.encode()) <= limit:
        cur.append(tail)
        out.append(" ".join(cur))
    else:
        if cur:
            out.append(" ".join(cur))
        out.append(tail)
    return out


def api(method, path, token, body=None):
    req = urllib.request.Request(
        API + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        res = json.loads(r.read())
    if not res.get("success"):
        raise RuntimeError(res.get("errors"))
    return res["result"]


def load_assessments():
    """Per-listing records written by assess.py (data/assess/<id>.json)."""
    d = DATA / "assess"
    if not d.is_dir():
        return None
    return {"listings": {f.stem: json.loads(f.read_text(encoding="utf-8"))
                         for f in d.glob("*.json")}}


TOKEN_FILE = Path.home() / ".config" / "berlin-gewerbe" / "cf-api-token"


def read_secret(path: Path) -> str | None:
    try:
        return path.read_text().strip() or None
    except OSError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sql-out", help="write SQL batch files here instead of pushing")
    ap.add_argument("--db", default=os.environ.get("D1_DATABASE_ID", DEFAULT_DB_ID))
    ap.add_argument("--no-reasons", action="store_true",
                    help="skip assessment reason texts (much smaller upload)")
    ap.add_argument("--no-schema", action="store_true")
    args = ap.parse_args()

    load = lambda n: json.loads((DATA / n).read_text(encoding="utf-8")) if (DATA / n).exists() else None
    listings = load("listings.json") or []
    today = time.strftime("%Y-%m-%d")
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    stmts = build_statements(listings, load_assessments(), load("business_uses.json"),
                             today, now, with_reasons=not args.no_reasons,
                             benchmarks=load("benchmarks.json"),
                             kieze=load("kieze.json"))
    reqs = ([] if args.no_schema else [SCHEMA.read_text()]) + batches(stmts)
    print(f"{len(listings)} listings -> {len(stmts)} statements in {len(reqs)} requests")

    if args.sql_out:
        out = Path(args.sql_out); out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("batch_*.sql"):
            old.unlink()
        for i, sql in enumerate(reqs):
            (out / f"batch_{i:03d}.sql").write_text(sql, encoding="utf-8")
        print(f"wrote {len(reqs)} files to {out}/")
        return

    token = os.environ.get("CF_API_TOKEN") or read_secret(TOKEN_FILE)
    if not token:
        sys.exit(f"No Cloudflare token: set CF_API_TOKEN or put it in {TOKEN_FILE} "
                 "(or use --sql-out)")
    account = os.environ.get("CF_ACCOUNT_ID") or api("GET", "/accounts", token)[0]["id"]
    for i, sql in enumerate(reqs, 1):
        api("POST", f"/accounts/{account}/d1/database/{args.db}/query", token, {"sql": sql})
        print(f"  [{i}/{len(reqs)}] ok")
    print("D1 sync done")


if __name__ == "__main__":
    main()

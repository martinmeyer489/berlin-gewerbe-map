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


def build_statements(listings, assess, catalog, today, now, with_reasons=True):
    stmts = []
    for u in (catalog or {}).get("uses", []):
        stmts.append(
            f"INSERT INTO business_uses(id,label) VALUES ({q(u['id'])},{q(u['label'])}) "
            f"ON CONFLICT(id) DO UPDATE SET label=excluded.label;")

    per = (assess or {}).get("listings", {})
    upd = ",".join(f"{c}=excluded.{c}" for c in LISTING_COLS
                   if c not in ("id", "first_seen"))
    for l in listings:
        row = listing_row(l, per.get(l["id"], {}), today, now)
        vals = ",".join(q(row[c]) for c in LISTING_COLS)
        stmts.append(
            f"INSERT INTO listings({','.join(LISTING_COLS)}) VALUES ({vals}) "
            f"ON CONFLICT(id) DO UPDATE SET {upd},"
            f"first_seen=MIN(listings.first_seen, excluded.first_seen);")
        lid, raw = q(l["id"]), q(l.get("price"))
        # new price_history row only if the price differs from the latest one
        stmts.append(
            f"INSERT INTO price_history(listing_id,seen_on,price_eur,price_raw) "
            f"SELECT {lid},{q(today)},{q(l.get('price_eur'))},{raw} WHERE NOT EXISTS ("
            f"SELECT 1 FROM price_history WHERE listing_id={lid} AND price_raw IS {raw} "
            f"AND seen_on=(SELECT MAX(seen_on) FROM price_history WHERE listing_id={lid})) "
            f"ON CONFLICT DO NOTHING;")
        for use_id, a in per.get(l["id"], {}).get("assessments", {}).items():
            reasons = json.dumps(a.get("reasons", []), ensure_ascii=False) if with_reasons else None
            stmts.append(
                f"INSERT INTO assessments(listing_id,use_id,status,confidence,reasons_json) "
                f"VALUES ({lid},{q(use_id)},{q(a.get('status'))},{q(a.get('confidence'))},{q(reasons)}) "
                f"ON CONFLICT(listing_id,use_id) DO UPDATE SET status=excluded.status,"
                f"confidence=excluded.confidence,reasons_json=excluded.reasons_json;")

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
                             today, now, with_reasons=not args.no_reasons)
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

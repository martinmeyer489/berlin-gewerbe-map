#!/usr/bin/env python3
"""Short German summary of today's scheduled run, read from the history store.

Printed to stdout; deploy/daily.sh pipes it into notify.py (Telegram).

    python3 daily_summary.py [--exit-status N] [--date YYYY-MM-DD]
"""
import argparse
import datetime as dt
import os
import sqlite3
from pathlib import Path

DB = Path(os.environ.get("GEWERBE_DB", Path(__file__).parent / "data" / "gewerbe.db"))
SITE = "https://gewerbe.martin-agent.win"


def summary(conn: sqlite3.Connection, day: str, exit_status: int = 0) -> str:
    q = lambda sql, *a: conn.execute(sql, a).fetchall()
    lines = [f"Gewerbe-Map {day}"]

    runs = q("SELECT source, status, n_seen, n_new, n_gone FROM runs "
             "WHERE substr(started_at,1,10)=? ORDER BY source", day)
    if not runs:
        lines.append("⚠️ Kein Scrape-Lauf gespeichert.")
    for src, status, seen, new, gone in runs:
        flag = {"ok": "", "suspect": " ⚠️ VERDÄCHTIG (zu wenige Anzeigen, nichts als weg markiert)",
                "failed": " ❌ fehlgeschlagen"}.get(status, f" ({status})")
        lines.append(f"• {src}: {seen or 0} online, +{new or 0} neu, −{gone or 0} weg{flag}")

    active = q("SELECT COUNT(*) FROM listings WHERE gone_on IS NULL")[0][0]
    lines.append(f"Aktiv gesamt: {active}")

    ev = dict(q("SELECT kind, COUNT(*) FROM events WHERE on_date=? GROUP BY kind", day))
    if ev.get("price_drop") or ev.get("relisted"):
        lines.append(f"Preissenkungen: {ev.get('price_drop', 0)}, "
                     f"wieder inseriert: {ev.get('relisted', 0)}")

    # the three biggest relative price drops today
    drops = q("""SELECT l.title, e.old, e.new FROM events e JOIN listings l USING(listing_id)
                 WHERE e.on_date=? AND e.kind='price_drop'
                   AND CAST(e.old AS REAL) > 0 AND CAST(e.new AS REAL) > 0
                 ORDER BY CAST(e.new AS REAL)/CAST(e.old AS REAL) LIMIT 3""", day)
    for title, old, new in drops:
        lines.append(f"  ↓ {title[:50]}: {float(old):.0f} → {float(new):.0f} €")

    if exit_status:
        lines.append(f"❌ Pipeline endete mit Status {exit_status} – siehe data/logs/run-{day}.log")
    lines.append(SITE)
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exit-status", type=int, default=0)
    ap.add_argument("--date", default=dt.date.today().isoformat())
    a = ap.parse_args()
    if not DB.exists():
        print(f"Gewerbe-Map {a.date}: keine Datenbank ({DB}) – Status {a.exit_status}")
        return
    with sqlite3.connect(DB) as conn:
        print(summary(conn, a.date, a.exit_status))


if __name__ == "__main__":
    main()

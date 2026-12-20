#!/usr/bin/env python3
"""Short German summary of today's scheduled run, read from the history store.

Printed to stdout; deploy/daily.sh pipes it into notify.py (Telegram).

    python3 daily_summary.py [--exit-status N] [--date YYYY-MM-DD]
"""
import argparse
import datetime as dt

import store  # Cloudflare D1 backend (store.connect())

SITE = "https://gewerbe.martin-agent.win"


def summary(conn, day: str, exit_status: int = 0) -> str:
    q = lambda sql, *a: conn.execute(sql, a).fetchall()
    lines = [f"Gewerbe-Map {day}"]

    runs = q("SELECT source, status, n_seen, n_new, n_gone, error FROM runs "
             "WHERE substr(started_at,1,10)=? ORDER BY source, started_at", day)
    if not runs:
        lines.append("⚠️ Kein Scrape-Lauf gespeichert.")
    for src, status, seen, new, gone, error in runs:
        flag = {"ok": "", "suspect": " ⚠️ VERDÄCHTIG (zu wenige Anzeigen, nichts als weg markiert)",
                "partial": " (unvollständiger Lauf, nichts als weg markiert)",
                "failed": " ❌ fehlgeschlagen"}.get(status, f" ({status})")
        if error and status != "ok":
            flag += f" [{error[:120]}]"
        lines.append(f"• {src}: {seen or 0} online, +{new or 0} neu, −{gone or 0} weg{flag}")

    active = q("SELECT COUNT(*) FROM listings WHERE gone_on IS NULL")[0][0]
    lines.append(f"Aktiv gesamt: {active}")
    limit = (dt.date.fromisoformat(day) - dt.timedelta(days=store.STALE_DAYS)).isoformat()
    for src, n, last in q("SELECT source, COUNT(*), MAX(last_seen) FROM listings WHERE gone_on IS NULL "
                          "AND last_seen < ? GROUP BY source ORDER BY source", limit):
        lines.append(f"  davon {n} von {src} veraltet (zuletzt gesehen {last})")

    ev = dict(q("SELECT kind, COUNT(*) FROM events WHERE on_date=? GROUP BY kind", day))
    if ev.get("price_drop") or ev.get("relisted"):
        lines.append(f"Preissenkungen: {ev.get('price_drop', 0)}, "
                     f"wieder inseriert: {ev.get('relisted', 0)}")

    # the three biggest relative price drops today
    drops = q("""SELECT l.title, e.old, e.new FROM events e JOIN listings l ON l.id=e.listing_id
                 WHERE e.on_date=? AND e.kind='price_drop'
                   AND COALESCE(l.listing_type,'') NOT IN ('coworking','virtual_office')
                   AND CAST(e.old AS REAL) > 0 AND CAST(e.new AS REAL) > 0
                 ORDER BY CAST(e.new AS REAL)/CAST(e.old AS REAL) LIMIT 3""", day)
    for title, old, new in drops:
        lines.append(f"  ↓ {title[:50]}: {float(old):.0f} → {float(new):.0f} €")

    if exit_status == 3:
        lines.append("❌ D1 war beim Speichern nicht erreichbar. Der Lauf liegt in data/pending/ "
                     "und wird beim nächsten Mal nachgetragen.")
    elif exit_status == 10:
        lines.append("⚠️ Karte aktualisiert, aber mindestens eine Quelle braucht einen Blick.")
    elif exit_status:
        lines.append(f"❌ Pipeline endete mit Status {exit_status} – siehe data/logs/run-{day}.log")
    lines.append(SITE)
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exit-status", type=int, default=0)
    ap.add_argument("--date", default=dt.date.today().isoformat())
    a = ap.parse_args()
    try:
        conn = store.connect()
        print(summary(conn, a.date, a.exit_status))
    except Exception as e:  # D1 unreachable: still report the run status
        print(f"Gewerbe-Map {a.date}: D1 nicht erreichbar ({type(e).__name__}) – Status {a.exit_status}")


if __name__ == "__main__":
    main()

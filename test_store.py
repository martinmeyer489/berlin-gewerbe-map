#!/usr/bin/env python3
"""Offline tests for the history store (in-memory SQLite with D1's limits, no network)."""
import contextlib
import gzip
import io
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cloudflare
import daily_summary
import scrape
import store
from store import SourceRun


def ad(id, price="1.000 €", source="kleinanzeigen", lat=None, lon=13.4, area="50", **kw):
    n = int("".join(c for c in str(id) if c.isdigit()) or 0)
    return {"id": str(id), "source": source, "url": f"https://x/{id}", "title": f"Laden {id}",
            "description": f"Text {id}", "image": "", "plz": "10115", "district": "Mitte",
            "price": price, "area_m2": area, "lat": 52.4 + n * 0.002 if lat is None else lat,
            "lon": lon, **kw}


class Base(unittest.TestCase):
    def setUp(self):
        self.err = io.StringIO()
        for cm in (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(self.err)):
            cm.__enter__()
            self.addCleanup(cm.__exit__, None, None, None)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = cloudflare.Sqlite()
        store.migrate(self.db)

    def q(self, sql, *a):
        return self.db.execute(sql, a).fetchall()

    def crawl(self, day, ads, status="complete", time="04:00:00", source="kleinanzeigen", **kw):
        return store.record(self.db, [SourceRun(source, status, **kw)], ads, f"{day}T{time}")[0]

    def events(self, lid=None):
        sql = "SELECT on_date, kind, old, new FROM events"
        return self.q(sql + " WHERE listing_id=? ORDER BY on_date, kind", lid) if lid else self.q(sql)

    def dump(self):
        """Everything except wall-clock columns."""
        out = {}
        for t, (cols, _) in store._tables(self.db).items():
            cols = [c for c in cols if c not in ("updated_at", "finished_at")]
            out[t] = sorted(map(repr, self.q(f"SELECT {','.join(cols)} FROM {t}")))
        return out


class SchemaTests(Base):
    def test_migrate_keeps_old_rows_and_is_idempotent(self):
        db = cloudflare.Sqlite()
        base = store.SCHEMA.read_text().split("-- =====")[0]
        db.conn.executescript(base)
        db.execute("INSERT INTO listings(id,url,title,updated_at) VALUES ('1','u','t','x'),('wbm_1','u','t','x')")
        db.execute("INSERT INTO price_history VALUES ('1','2026-11-29',5,'5 €')")
        store.migrate(db)
        store.migrate(db)
        self.assertEqual(db.execute("SELECT id,source,gone_on FROM listings ORDER BY id").fetchall(),
                         [("1", "kleinanzeigen", None), ("wbm_1", "wbm", None)])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM price_history").fetchone(), (1,))

    def test_commands_need_the_schema(self):
        with self.assertRaises(cloudflare.CloudflareError):
            store.export(cloudflare.DryRun(cloudflare.Sqlite()))

    def test_first_run_on_a_migrated_snapshot(self):
        # rows as sync_d1.py left them: no record, no hash
        self.db.execute("INSERT INTO listings(id,source,url,title,price_raw,price_eur,price_kind,"
                        "first_seen,last_seen,updated_at) VALUES "
                        "('1','kleinanzeigen','u','Laden 1','1.200 €',1200,'monthly','2026-11-20','2026-11-29','x')")
        self.assertEqual(store.load_previous(self.db)["1"]["price"], "1.200 €")
        r = self.crawl("2026-12-20", [ad(1)])
        self.assertEqual((r["n_new"], r["n_changed"]), (0, 1))
        self.assertEqual(self.events("1"), [("2026-12-20", "price_drop", "1200", "1000")])
        self.assertEqual(self.q("SELECT first_seen,last_seen FROM listings"), [("2026-11-20", "2026-12-20")])


class RecordTests(Base):
    def test_new_price_gone_relisted(self):
        self.crawl("2026-12-01", [ad(1), ad(2)])
        r = self.crawl("2026-12-02", [ad(1, "900 €"), ad(2), ad(3)])
        self.assertEqual((r["status"], r["n_seen"], r["n_new"], r["n_gone"]), ("ok", 3, 1, 0))
        self.assertEqual(self.events("1")[1], ("2026-12-02", "price_drop", "1000", "900"))
        r = self.crawl("2026-12-03", [ad(1, "950 €"), ad(2)])
        self.assertEqual(r["n_gone"], 1)
        self.assertEqual(self.events("1")[-1], ("2026-12-03", "price_rise", "900", "950"))
        self.assertEqual(self.q("SELECT gone_on,active,last_seen FROM listings WHERE id='3'"),
                         [("2026-12-03", 0, "2026-12-02")])
        self.crawl("2026-12-09", [ad(1, "950 €"), ad(2), ad(3)])
        self.assertEqual(self.events("3")[-1], ("2026-12-09", "relisted", "2026-12-03", ""))
        self.assertEqual(self.q("SELECT gone_on,active,first_seen FROM listings WHERE id='3'"),
                         [(None, 1, "2026-12-02")])

    def test_observation_only_on_change(self):
        for d in ("01", "02", "03"):
            self.crawl(f"2026-12-{d}", [ad(1)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM observations"), [(1,)])
        self.crawl("2026-12-04", [ad(1, title="Neuer Titel", description="Anderer Text")])
        self.assertEqual(self.q("SELECT COUNT(*) FROM observations"), [(2,)])
        self.assertEqual(self.events("1")[-1], ("2026-12-04", "edited", "", "title,description"))

    def test_learned_details_are_not_edits(self):
        self.crawl("2026-12-01", [ad(1, description="Schöner Laden in ...")])
        self.crawl("2026-12-02", [ad(1, description="Schöner Laden in  Mitte mit Keller", etage="EG")])
        self.assertEqual([e[1] for e in self.events("1")], ["new"])

    def test_better_parser_is_not_an_edit(self):
        self.crawl("2026-12-01", [ad(1, area="", description="Nutzfläche: 80 m²")])
        real = store.normalize

        def better(a):
            real(a)
            if a["description"].startswith("Nutz"):
                a.update(area_sqm=80.0, price_eur=12.0)
            return a
        with mock.patch.object(store, "normalize", better):
            self.crawl("2026-12-02", [ad(1, area="", description="Nutzfläche: 80 m²")])
            self.crawl("2026-12-03", [ad(1, area="", description="Nutzfläche: 80 m²", etage="EG")])
        self.assertEqual([e[1] for e in self.events("1")], ["new"])
        self.assertEqual(self.q("SELECT area_sqm,price_eur FROM listings"), [(80.0, 12.0)])

    def test_price_on_request_is_no_price_drop(self):
        self.crawl("2026-12-01", [ad(1)])
        self.crawl("2026-12-02", [ad(1, "VB")])
        self.assertEqual(self.events("1")[-1], ("2026-12-02", "edited", "", "price"))

    def test_same_day_rerun_changes_nothing(self):
        self.crawl("2026-12-01", [ad(1), ad(2)])
        self.crawl("2026-12-02", [ad(1, "900 €")])
        before = self.dump()
        self.crawl("2026-12-02", [ad(1, "900 €")])          # same run repeated after a lost reply
        after = self.dump()
        before.pop("runs"), after.pop("runs")
        self.assertEqual(before, after)
        r = self.crawl("2026-12-02", [ad(1, "900 €")], time="18:00:00")
        self.assertEqual((r["n_new"], r["n_gone"], r["n_changed"]), (0, 0, 0))

    def test_same_day_gone_is_taken_back(self):
        self.crawl("2026-12-01", [ad(1), ad(2)])
        self.crawl("2026-12-02", [ad(1)], time="04:00:00")
        self.crawl("2026-12-02", [ad(1), ad(2)], time="10:00:00")
        self.assertEqual([e[1] for e in self.events("2")], ["new"])
        self.crawl("2026-12-02", [ad(1)], time="18:00:00")   # seen today: not gone today
        self.assertEqual(self.q("SELECT gone_on FROM listings WHERE id='2'"), [(None,)])

    def test_interrupted_write_is_repaired(self):
        self.crawl("2026-12-01", [ad(1), ad(2)])
        real, n = self.db.execute, [0]

        def flaky(sql, params=()):
            if sql.startswith("INSERT INTO listings("):
                raise cloudflare.CloudflareError("boom")
            return real(sql, params)
        groups = lambda stmts: ([s] for s in stmts)          # worst case: no transaction at all
        with mock.patch.object(cloudflare, "_groups", groups), \
                mock.patch.object(self.db, "execute", flaky):
            with self.assertRaises(cloudflare.CloudflareError):
                self.crawl("2026-12-02", [ad(1, "900 €"), ad(3)])
        self.assertEqual(self.q("SELECT status FROM runs ORDER BY started_at DESC LIMIT 1"), [("running",)])
        r = self.crawl("2026-12-02", [ad(1, "900 €"), ad(3)])
        self.assertEqual((r["n_new"], r["n_gone"]), (1, 1))
        self.assertEqual(sorted(e[1] for e in self.events()), ["gone", "new", "new", "new", "price_drop"])

    def test_older_crawl_does_not_overwrite_newer(self):
        self.crawl("2026-12-05", [ad(1, "900 €")])
        self.crawl("2026-12-03", [ad(1, "1.000 €")], status="partial")
        self.assertEqual(self.q("SELECT price_eur,last_seen FROM listings"), [(900.0, "2026-12-05")])

    def test_many_rows_stay_within_d1_limits(self):
        ads = [ad(i, description="ü" * 2500) for i in range(1, 700)]
        self.assertEqual(self.crawl("2026-12-01", ads)["n_new"], 699)
        self.assertEqual(len(store.load_previous(self.db)), 699)

    def test_quoting(self):
        t = "O'Brien's \"Laden\"; DROP TABLE listings; -- ?"
        self.crawl("2026-12-01", [ad(1, title=t)])
        self.assertEqual(self.q("SELECT title FROM listings"), [(t,)])


class CoverageTests(Base):
    def setUp(self):
        super().setUp()
        self.ten = [ad(i) for i in range(1, 11)]
        self.crawl("2026-12-01", self.ten + [])
        self.crawl("2026-12-01", [ad("wbm_1", source="wbm")], source="wbm")

    def online(self):
        return self.q("SELECT COUNT(*) FROM listings WHERE gone_on IS NULL")[0][0]

    def test_partial_failed_and_skipped_never_mark_gone(self):
        r = self.crawl("2026-12-02", self.ten[:8], status="partial")
        self.assertEqual((r["status"], r["n_gone"]), ("partial", 0))
        r = self.crawl("2026-12-03", [], status="failed", reason="HTTP 503")
        self.assertEqual((r["status"], r["n_gone"]), ("failed", 0))
        self.assertEqual(self.online(), 11)
        self.crawl("2026-12-05", self.ten[:8])           # wbm not crawled: untouched
        self.assertEqual(self.online(), 9)
        self.assertEqual(self.q("SELECT gone_on FROM listings WHERE id='wbm_1'"), [(None,)])

    def test_suspect_run(self):
        r = self.crawl("2026-12-02", self.ten[:5])
        self.assertEqual((r["status"], r["n_gone"], self.online()), ("suspect", 0, 11))
        self.assertIn("looks broken", self.err.getvalue())
        self.assertEqual(self.crawl("2026-12-03", self.ten[:6])["status"], "ok")

    def test_zero_ads(self):
        for d in range(2, 9):
            self.assertEqual(self.crawl(f"2026-12-0{d}", [])["status"], "suspect")
        self.assertEqual(self.crawl("2026-12-02", [], source="gesobau")["status"], "ok")
        with mock.patch.dict(os.environ, STORE_ACCEPT_LOW="wbm,kleinanzeigen"):
            self.assertEqual(self.crawl("2026-12-09", [])["n_gone"], 10)
        self.assertEqual(self.crawl("2026-12-10", [])["status"], "ok")

    def test_lower_level_is_accepted_after_three_days(self):
        self.assertEqual(self.crawl("2026-12-02", self.ten[:4])["status"], "suspect")
        self.assertEqual(self.crawl("2026-12-02", self.ten[:4], time="09:00:00")["status"], "suspect")
        self.assertEqual(self.crawl("2026-12-03", self.ten[:4])["status"], "suspect")
        r = self.crawl("2026-12-04", self.ten[:4])
        self.assertEqual((r["status"], r["baseline_reset"], r["n_gone"]), ("ok", 1, 6))
        self.assertEqual(self.crawl("2026-12-05", self.ten[:4])["status"], "ok")

    def test_median_baseline_and_jump_in_supply(self):
        for d in range(2, 9):
            self.crawl(f"2026-12-{d:02}", self.ten)
        many = [ad(i) for i in range(1, 41)]
        r = self.crawl("2026-12-09", many)                # new crawler: 4x the ads
        self.assertEqual((r["status"], r["n_new"]), ("ok", 30))
        # the median is still 10, yet falling back to 10 must not mark 30 as gone
        r = self.crawl("2026-12-10", self.ten)
        self.assertEqual((r["status"], r["baseline"], r["n_gone"]), ("suspect", 40, 0))

    def test_backfilled_stock_guards_the_first_run(self):
        self.q("DELETE FROM runs")
        self.assertEqual(self.crawl("2026-12-02", self.ten[:3])["status"], "suspect")


class DedupeTests(Base):
    def setUp(self):
        super().setUp()
        here = dict(lat=52.5, lon=13.4)
        self.ka = ad(1, **here)
        self.wbm = ad("wbm_1", source="wbm", commission_free=True, **here)
        self.runs = [SourceRun("kleinanzeigen", "complete"), SourceRun("wbm", "complete")]

    def test_merged_ad_neither_gone_nor_flapping(self):
        out = self.tmp / "listings.json"
        self.crawl("2026-12-01", [self.ka])
        for d in range(2, 6):
            store.record(self.db, self.runs, [self.ka, self.wbm], f"2026-12-0{d}T04:00:00")
            self.assertEqual(store.export(self.db, out), 1)
        (x,) = json.loads(out.read_text())
        self.assertEqual((x["id"], len(x["sources"]), x["times_listed"]), ("wbm_1", 2, 2))
        self.assertEqual([e[1] for e in self.events()], ["new", "new"])
        self.assertEqual(self.q("SELECT COUNT(DISTINCT property_id) FROM listing_property"), [(1,)])
        # the landlord ad ends: the portal ad takes over on the map, only one is gone
        store.record(self.db, [self.runs[0]], [self.ka], "2026-12-06T04:00:00")
        with mock.patch.dict(os.environ, STORE_ACCEPT_LOW="wbm"):
            store.record(self.db, self.runs, [self.ka], "2026-12-07T04:00:00")
        store.export(self.db, out)
        self.assertEqual([a["id"] for a in json.loads(out.read_text())], ["1"])

    def test_already_merged_input(self):
        self.crawl("2026-12-01", [self.ka, ad(5)])
        merged = {**ad(5), "sources": [{"url": ad(5)["url"]}, {"url": self.ka["url"]}]}
        r = self.crawl("2026-12-02", [merged])
        self.assertEqual((r["status"], r["n_gone"]), ("suspect", 0))
        self.q("DELETE FROM runs WHERE status='suspect'")
        with mock.patch.dict(os.environ, STORE_ACCEPT_LOW="kleinanzeigen"):
            self.assertEqual(self.crawl("2026-12-03", [merged])["n_gone"], 0)

    def test_property_over_time(self):
        pid = lambda i: self.q("SELECT property_id FROM listing_property WHERE listing_id=?", i)[0][0]
        self.crawl("2026-12-01", [ad(1), ad(2, lat=52.6)])
        # same unit again, cheaper (over 10 %) but with the same title
        self.crawl("2027-03-01", [ad(3, "700 €", lat=ad(1)["lat"], title="Laden 1"), ad(4, "700 €", lat=52.6)],
                   status="partial")
        self.assertEqual(pid("3"), pid("1"))
        self.assertNotEqual(pid("4"), pid("2"))

    def test_units_of_one_landlord(self):
        gsg = lambda i, **kw: ad(f"gsg_{i}", source="gsg", lat=52.5, title="Bürofläche", **kw)
        count = lambda: self.q("SELECT COUNT(DISTINCT property_id) FROM listing_property")
        self.crawl("2026-12-01", [gsg(1), gsg(2)], source="gsg")        # two units, both online
        self.assertEqual(count(), [(2,)])
        self.crawl("2026-12-02", [gsg(2), gsg(3)], source="gsg")        # unit 1 offered again
        self.assertEqual(count(), [(2,)])

    def test_vague_position_needs_same_title(self):
        self.crawl("2026-12-01", [ad(i, lat=52.5) for i in range(1, 7)])
        self.assertEqual(self.q("SELECT COUNT(DISTINCT property_id) FROM listing_property"), [(6,)])


class ExportTests(Base):
    def test_shape_and_history_fields(self):
        out = self.tmp / "listings.json"
        self.crawl("2026-12-01", [ad(1), ad(2), ad(3)])
        self.crawl("2026-12-02", [ad(1, "900 €"), ad(2)])
        self.crawl("2026-12-03", [ad(1, "900 €"), ad(2), ad(3)])
        store.export(self.db, out)
        ads = {a["id"]: a for a in json.loads(out.read_text())}
        self.assertEqual((ads["1"]["price_prev"], ads["1"]["price_changed_on"]), (1000.0, "2026-12-02"))
        self.assertEqual(ads["3"]["relisted_on"], "2026-12-03")
        self.assertNotIn("price_prev", ads["2"])
        self.assertEqual((ads["2"]["first_seen"], ads["2"]["last_seen"]), ("2026-12-01", "2026-12-03"))
        for k in ("price", "area_m2", "eur_per_sqm", "signals", "sources", "days_on_market", "listing_type"):
            self.assertIn(k, ads["2"])

    def test_refuses_a_collapse(self):
        out = self.tmp / "listings.json"
        out.write_text(json.dumps([{}] * 10))
        self.crawl("2026-12-01", [ad(1)])
        with self.assertRaises(RuntimeError):
            store.export(self.db, out)
        self.assertEqual(store.export(self.db, out, force=True), 1)

    def test_dry_run_writes_nothing(self):
        out, before = self.tmp / "l.json", self.dump()
        dry = cloudflare.DryRun(self.db)
        store.record(dry, [SourceRun("kleinanzeigen", "complete")], [ad(1)], "2026-12-01T00:00:00")
        store.migrate(dry)
        self.crawl("2026-12-01", [ad(1)])
        with_ad = self.dump()
        store.export(dry, out)
        store.backfill(dry, [("a", "2026-11-01", [ad(1), ad(2)])])
        self.assertEqual(store.backup(dry, None)["listings"], 1)
        self.assertFalse(out.exists())
        self.assertEqual(self.dump(), with_ad)
        self.assertNotEqual(before, with_ad)
        self.assertIn("INSERT INTO listings", dry.report())


class EnrichedTests(Base):
    REC = {"zone_class": "MI", "zone_label": "Gemischt", "kiez": {"plr_id": "0110", "name": "K"},
           "assessments": {"cafe": {"status": "potentially_suitable", "confidence": "high", "reasons": ["x"]}},
           "founder_decisions": {"cafe": {"score": 70, "verdict": "ok", "pillars": {"neighborhood": 5}}},
           "cafe_decision": {"score": 81, "verdict": "recommended", "pillars": {"demand": 85}, "metrics": {}}}

    def ingest(self, ads, rec):
        (self.tmp / "assess").mkdir(exist_ok=True)
        (self.tmp / "listings.json").write_text(json.dumps(ads))
        (self.tmp / "benchmarks.json").write_text(json.dumps({"Mitte": {"listing_count": 1, "retail_count": 1}}))
        for a in ads:
            (self.tmp / "assess" / f"{a['id']}.json").write_text(json.dumps(rec))
        return store.ingest_enriched(self.db, self.tmp)

    def test_gone_ads_keep_kiez_and_scores(self):
        near = {"nearby": {"cafes": 3}, "distances": {"nearest_cafe_m": 9}, "foot_traffic": 44,
                "pedestrian_zone": True}
        self.crawl("2026-12-01", [ad(1), ad(2)])
        self.assertEqual(self.ingest([ad(1, **near), ad(2, **near)], self.REC), 2)
        self.assertEqual(self.ingest([ad(1, **near), ad(2, **near)], self.REC), 0)   # unchanged
        self.crawl("2026-12-02", [ad(1, "900 €"), ad(3)])                         # fresh, unenriched
        self.ingest([ad(1, **near)], {**self.REC, "zone_class": "GE"})
        self.assertEqual(self.q("SELECT id,gone_on,kiez_plr_id,zone_class,foot_traffic,pedestrian_zone "
                                "FROM listings WHERE id<'3' ORDER BY id"),
                         [("1", None, "0110", "GE", 44, 1), ("2", "2026-12-02", "0110", "MI", 44, 1)])
        self.assertEqual(self.q("SELECT use_id,score,verdict FROM v_founder_evaluations WHERE listing_id='2'"),
                         [("cafe", 70, "ok")])
        self.assertEqual(self.q("SELECT status FROM v_assessments WHERE listing_id='1'"),
                         [("potentially_suitable",)])
        self.assertEqual(self.q("SELECT score FROM cafe_evaluations WHERE listing_id='2'"), [(81,)])
        prev = store.load_previous(self.db)["1"]
        self.assertEqual((prev["nearby"], prev["foot_traffic"], prev["distances"]),
                         ({"cafes": 3}, 44, {"nearest_cafe_m": 9}))


class BackfillTests(Base):
    R1 = [{k: v for k, v in ad(i).items() if k not in ("source",)} for i in (1, 2, 3)]   # early shape
    R3 = [ad(1, "900 €"), ad(2), ad(4)]
    R4 = [ad(1, "900 €"), {**ad(4), "sources": [{"url": ad(4)["url"]}, {"url": ad(2)["url"]}]}]
    REVS = [("a", "2026-11-06", R1), ("b", "2026-11-07", [store.normalize(dict(x)) for x in R1]),
            ("c", "2026-11-20", R3), ("d", "2026-11-29", R4)]

    def test_replay(self):
        n = store.backfill(self.db, self.REVS)
        self.assertEqual(n, {"runs": 3, "listings": 4, "new": 4, "price_drop": 1, "gone": 1})
        self.assertEqual(self.q("SELECT id,first_seen,last_seen,gone_on FROM listings ORDER BY id"), [
            ("1", "2026-11-06", "2026-11-29", None), ("2", "2026-11-06", "2026-11-29", None),
            ("3", "2026-11-06", "2026-11-06", "2026-11-20"), ("4", "2026-11-20", "2026-11-29", None)])
        before = self.dump()
        store.backfill(self.db, self.REVS)
        self.assertEqual(before, self.dump())

    def test_absent_once_is_not_gone(self):
        self.assertNotIn("gone", store.backfill(self.db, [self.REVS[0], self.REVS[2]]))

    def test_does_not_overwrite_newer_live_data(self):
        self.crawl("2026-12-20", [ad(1, "800 €"), ad(9)])
        store.backfill(self.db, self.REVS)
        self.assertEqual(self.q("SELECT price_eur,first_seen,last_seen FROM listings WHERE id='1'"),
                         [(800.0, "2026-11-06", "2026-12-20")])
        self.assertEqual(self.q("SELECT COUNT(*) FROM events WHERE kind='new' AND listing_id='1'"), [(1,)])
        before = self.dump()
        store.backfill(self.db, self.REVS)
        self.assertEqual(before, self.dump())
        # backfilled runs say nothing about the usual size of a full crawl
        self.assertEqual(self.crawl("2026-12-21", [ad(1, "800 €"), ad(9), ad(2), ad(4)])["status"], "ok")

    def test_completes_migrated_snapshot(self):
        self.db.execute("INSERT INTO listings(id,source,url,title,foot_traffic,nearby_json,first_seen,last_seen,updated_at) "
                        "VALUES ('1','kleinanzeigen','u','t',77,'{}','2026-11-20','2026-11-29','x')")
        old = [{**a, "nearby": {"cafes": 1}, "foot_traffic": 5} for a in self.R3]
        store.backfill(self.db, [self.REVS[0], ("c", "2026-11-20", old), self.REVS[3]])
        self.assertEqual(self.q("SELECT price_eur,first_seen,foot_traffic,nearby_json FROM listings "
                                "WHERE id<'3' ORDER BY id"),
                         [(900.0, "2026-11-06", 77, "{}"), (1000.0, "2026-11-06", 5, '{"cafes":1}')])

    def test_reads_git(self):
        git = lambda *a: subprocess.run(["git", "-C", str(self.tmp), "-c", "user.name=t", "-c",
                                         "user.email=t@t", "-c", "core.hooksPath=/dev/null", *a],
                                        check=True, capture_output=True)
        git("init", "-q")
        (self.tmp / "data").mkdir()
        for text in ("[]", json.dumps([ad(1)]), "broken"):
            (self.tmp / "data" / "listings.json").write_text(text)
            git("add", "-A")
            git("commit", "-qm", "x")
        self.assertEqual([len(r[2]) for r in store.git_revisions(self.tmp)], [0, 1])


class FakeR2(dict):
    def put(self, key, data, **kw):
        self[key] = data

    def get(self, key):
        return self[key]


class BackupTests(Base):
    def test_backup_and_restore(self):
        self.crawl("2026-12-01", [ad(i) for i in range(1, 8)])
        self.db.execute("INSERT INTO price_history VALUES ('1','2026-11-29',5,'5 €')")
        r2 = FakeR2()
        counts = store.backup(self.db, r2, "2026-12-01", page=3)
        self.assertEqual((counts["listings"], counts["events"], counts["price_history"]), (7, 7, 1))
        self.assertIn("backups/2026-12-01/manifest.json.gz", r2)
        want, self.db = self.dump(), cloudflare.Sqlite()
        store.migrate(self.db)
        store.restore(self.db, r2, "2026-12-01")
        self.assertEqual(self.dump(), want)

    def test_damaged_backup_is_refused(self):
        self.crawl("2026-12-01", [ad(1)])
        r2 = FakeR2()
        store.backup(self.db, r2, "d")
        r2["backups/d/events.jsonl.gz"] = gzip.compress(b"")
        with self.assertRaises(RuntimeError):
            store.restore(self.db, r2, "d")

    def test_lifecycle_never_touches_backups(self):
        for rule in store.lifecycle_rules()["rules"]:
            if "deleteObjectsTransition" in rule:
                self.assertFalse("backups/".startswith(rule["conditions"]["prefix"]))


class ArchiveTests(Base):
    def test_key_and_content(self):
        r2 = FakeR2()
        cloudflare.RawArchive(r2, ["wbm"]).page("wbm", "https://www.wbm.de/gewerbe-berlin/?a=1", "<html>ä")
        ((key, data),) = r2.items()
        self.assertRegex(key, r"^wbm/\d{4}-\d\d-\d\d/list/gewerbe-berlin-[0-9a-f]{8}-\d{6}\.html\.gz$")
        self.assertEqual(gzip.decompress(data).decode(), "<html>ä")

    def test_off_unless_opted_in(self):
        a = cloudflare.RawArchive(r2 := FakeR2(), ["gsg"])
        a.page("kleinanzeigen", "https://x", "x")
        self.assertEqual(r2, {})
        with mock.patch.dict(os.environ, {"RAW_ARCHIVE_SOURCES": ""}), \
                mock.patch.object(cloudflare, "R2") as made:
            cloudflare.RawArchive().enable()
            made.assert_not_called()
            os.environ["RAW_ARCHIVE_SOURCES"] = "gsg, bim"
            (b := cloudflare.RawArchive()).enable()
        self.assertEqual(b.sources, {"gsg", "bim"})

    def test_failures_never_raise_and_switch_off(self):
        r2 = mock.Mock()
        r2.put.side_effect = cloudflare.CloudflareError("down")
        a = cloudflare.RawArchive(r2, ["wbm"])
        for i in range(10):
            a.page("wbm", f"https://x/{i}", "x")
        self.assertEqual((r2.put.call_count, a.saved, a.failed), (3, 0, 3))
        cloudflare.RawArchive().page("wbm", "https://x", "x")     # not enabled: no-op


class D1Tests(Base):
    def test_rest_backend(self):
        sent = []

        def fake(method, path, tok, data=None, *a, **kw):
            sent.append((path, json.loads(data)))
            n = len(sent[-1][1].get("batch", [1]))
            return json.dumps({"success": True, "result": [{"success": True, "meta": {"rows_read": 2, "rows_written": 1},
                               "results": {"columns": ["a", "a"], "rows": [[1, "x"]]}}] * n}).encode()
        with mock.patch.object(cloudflare, "_request", fake), \
                mock.patch.dict(os.environ, {"CF_ACCOUNT_ID": "acc", "CLOUDFLARE_API_TOKEN": "t"}):
            db = store.connect()
            self.assertEqual(db.execute("SELECT ?", (1,)).fetchall(), [(1, "x")])
            db.batch([("X", [1]), ("Y", [])])
        self.assertEqual(sent[0][1], {"sql": "SELECT ?", "params": [1]})
        self.assertEqual(sent[1][1], {"batch": [{"sql": "X", "params": [1]}, {"sql": "Y", "params": []}]})
        self.assertTrue(sent[0][0].endswith("/raw"))
        self.assertEqual((db.rows_read, db.rows_written), (6, 3))

    def test_no_token_is_an_error(self):
        with mock.patch.object(cloudflare, "token", lambda: None), self.assertRaises(cloudflare.CloudflareError):
            store.connect()


class ScrapeTests(Base):
    """The glue in scrape.py, without any crawling."""

    def setUp(self):
        super().setUp()
        for obj, name, val in ((scrape, "OUT_FILE", self.tmp / "listings.json"),
                               (scrape, "CHECKPOINT", self.tmp / "cp.json"),
                               (store, "PENDING", self.tmp / "pending")):
            self.enterContext(mock.patch.object(obj, name, val))

    def finish(self, runs, ads, day, db="ok"):
        with mock.patch.object(store, "connect", side_effect=cloudflare.CloudflareError("down")):
            return scrape.finish(runs, ads, f"{day}T04:00:00", self.db if db == "ok" else None)

    def test_d1_outage_keeps_the_day(self):
        full = [SourceRun("kleinanzeigen", "complete")]
        self.assertEqual(self.finish(full, [ad(1), ad(2)], "2026-12-01"), 0)
        before = scrape.OUT_FILE.read_text()
        self.assertEqual(self.finish([SourceRun("kleinanzeigen", "complete", seen={"1", "2"})],
                                     [ad(1, "900 €"), ad(2)], "2026-12-02", db=None), scrape.EXIT_SPOOLED)
        self.assertEqual(scrape.OUT_FILE.read_text(), before)
        self.assertIn("NOT recorded", self.err.getvalue())
        self.assertEqual(self.finish(full, [ad(1, "900 €"), ad(2)], "2026-12-03"), 0)
        self.assertEqual(self.events("1")[-1][:2], ("2026-12-02", "price_drop"))
        self.assertEqual(list(store.PENDING.iterdir()), [])
        self.assertEqual(self.q("SELECT COUNT(*) FROM runs"), [(3,)])

    def test_exit_codes(self):
        ads = [ad(i) for i in range(1, 11)]
        self.assertEqual(self.finish([SourceRun("kleinanzeigen", "complete")], ads, "2026-12-01"), 0)
        self.assertEqual(self.finish([SourceRun("kleinanzeigen", "complete")], ads[:3], "2026-12-02"), scrape.EXIT_WARN)
        self.assertEqual(len(json.loads(scrape.OUT_FILE.read_text())), 10)      # map keeps all ads
        self.assertEqual(self.finish([SourceRun("kleinanzeigen", "partial")], ads[:3], "2026-12-03"), 0)
        self.assertEqual(self.finish([SourceRun("wbm", "failed", "x")], [], "2026-12-03"), scrape.EXIT_WARN)

    def test_source_runs_from_crawl_status(self):
        listings = [ad(1), ad(2), ad("wbm_1", source="wbm"), ad("gsg_1", source="gsg")]
        status = {"kleinanzeigen": {"status": "partial", "count": 2, "reason": "capped"},
                  "wbm": {"status": "complete", "count": 1, "reason": ""},
                  "gewobag": {"status": "failed", "count": 0, "reason": "HTTP 503"},
                  "degewo": {"status": "skipped", "count": 0, "reason": "terms"}}
        runs = {r.source: (r.status, r.seen) for r in scrape.source_runs(status, listings, {"1"})}
        self.assertEqual(runs, {"kleinanzeigen": ("partial", {"2"}), "wbm": ("complete", {"wbm_1"}),
                                "gewobag": ("failed", set())})
        self.assertIn("ads of gsg are not recorded", self.err.getvalue())

    def test_paused_portal_stays_and_gets_stale(self):
        ka, wbm = [ad(i) for i in range(1, 6)], ad("wbm_1", source="wbm", lat=52.7)
        self.finish([SourceRun("kleinanzeigen", "complete"), SourceRun("wbm", "complete")],
                    ka + [wbm], "2026-06-01")
        # --state-only: copies of the portal ads are in the list, but the portal was not crawled
        status = {"kleinanzeigen": {"status": "skipped", "count": 0, "reason": "--state-only"},
                  "wbm": {"status": "complete", "count": 1, "reason": ""}}
        day = store.now_local()[:10]
        runs = scrape.source_runs(status, ka + [wbm], {a["id"] for a in ka})
        self.assertEqual(self.finish(runs, ka + [wbm], day), 0)
        self.assertEqual(self.q("SELECT COUNT(*), MAX(last_seen) FROM listings WHERE source='kleinanzeigen' "
                                "AND gone_on IS NULL"), [(5, "2026-06-01")])
        out = {a["id"]: a.get("stale") for a in json.loads(scrape.OUT_FILE.read_text())}
        self.assertEqual(out, {**{str(i): True for i in range(1, 6)}, "wbm_1": None})
        self.assertIn("5 von kleinanzeigen veraltet (zuletzt gesehen 2026-06-01)",
                      daily_summary.summary(self.db, day))

    def test_works_without_kleinanzeigen_at_all(self):
        run = [SourceRun("wbm", "complete")]
        self.assertEqual(self.finish(run, [ad("wbm_1", source="wbm")], "2026-12-01"), 0)
        self.assertEqual(self.finish(run, [ad("wbm_1", source="wbm")], "2026-12-02"), 0)
        self.assertEqual(self.finish([], [], "2026-12-03"), scrape.EXIT_WARN)     # nothing crawled

    def test_save_does_not_merge_into_the_raw_ads(self):
        a, b = ad(1, lat=52.5), ad(2, lat=52.5, description="much longer description")
        scrape.save([a, b])
        self.assertEqual(len(json.loads(scrape.OUT_FILE.read_text())), 1)
        self.assertEqual((a["description"], "sources" in a), ("Text 1", False))

    def test_known_ads_from_d1_file_and_checkpoint(self):
        self.crawl("2026-12-01", [ad(1), {**ad(2), "lat": None}])
        scrape.CHECKPOINT.write_text(json.dumps([ad(2), ad(3)]))
        with mock.patch.object(store, "connect", lambda: self.db):
            known, db = scrape.load_known(True)
        self.assertIs(db, self.db)
        self.assertEqual({k: v["lat"] is not None for k, v in known.items()}, {"1": True, "2": True, "3": True})
        scrape.OUT_FILE.write_text(json.dumps([ad(7)]))
        with mock.patch.object(store, "connect", side_effect=cloudflare.CloudflareError("down")):
            known, db = scrape.load_known(True)
        self.assertEqual((sorted(known), db), (["2", "3", "7"], None))


    def test_kleinanzeigen_is_never_contacted_without_consent(self):
        from sources import state_landlords
        self.crawl("2026-06-01", [ad(1), {**ad(2), "lat": None}])     # ad 2 would need a detail page
        for argv in ([], ["--subcategories-only"], ["--refresh-details"]):
            with mock.patch.object(scrape, "fetch", side_effect=AssertionError("contacted")) as fetch, \
                    mock.patch.object(state_landlords, "fetch_all_state_landlords", lambda: []), \
                    mock.patch.object(store, "connect", lambda: self.db), \
                    mock.patch.dict("os.environ"), \
                    mock.patch("sys.argv", ["scrape.py", "--delay", "0", *argv]):
                scrape.os.environ.pop("KLEINANZEIGEN_CONSENT", None)
                scrape.main()
            fetch.assert_not_called()
        self.assertEqual(self.q("SELECT COUNT(*) FROM listings WHERE gone_on IS NULL"), [(2,)])
        self.assertNotIn("wbm", state_landlords.ADAPTERS)

    def test_main_end_to_end(self):
        card = ('<article data-adid="{0}" data-href="/s-anzeige/x/{0}"><script type="application/ld+json">'
                '{{"title":"Laden {0}"}}</script><span>10115 Mitte</span>')
        pages = "".join(card.format(i) + "</article>" for i in (11111111, 22222222))
        detail = ('<meta property="og:latitude" content="52.5"><meta property="og:longitude" content="13.{}">')
        fetched = []

        def fetch(url, retries=3):
            fetched.append(url)
            return detail.format(url[-1]) if "/s-anzeige/" in url else pages
        from sources import state_landlords
        with mock.patch.object(scrape, "fetch", fetch), mock.patch.object(scrape.ARCHIVE, "enable"), \
                mock.patch.object(state_landlords, "fetch_all_state_landlords", lambda: []), \
                mock.patch.object(store, "connect", lambda: self.db), \
                mock.patch.dict(scrape.CRAWL_STATUS, {"kleinanzeigen": {"status": "partial", "count": 2,
                                                                        "reason": "capped"}}), \
                mock.patch.object(scrape, "set_status", mock.Mock(), create=True), \
                mock.patch.dict("os.environ", {"KLEINANZEIGEN_CONSENT": "1"}), \
                mock.patch("sys.argv", ["scrape.py", "--delay", "0"]):
            self.assertEqual(scrape.main(), 0)
            self.assertEqual(sum("/s-anzeige/" in u for u in fetched), 2)
            self.assertEqual(scrape.main(), 0)
        self.assertEqual(sum("/s-anzeige/" in u for u in fetched), 2)      # known: no second detail fetch
        self.assertEqual(len(json.loads(scrape.OUT_FILE.read_text())), 2)
        self.assertEqual(self.q("SELECT DISTINCT status, n_seen FROM runs"), [("partial", 2)])


class SummaryTests(Base):
    def test_summary(self):
        ads = [ad(i) for i in range(1, 11)]
        self.crawl("2026-12-01", ads)
        self.crawl("2026-12-02", [ad(1, "800 €")] + ads[1:3])
        s = daily_summary.summary(self.db, "2026-12-02", 10)
        self.assertIn("kleinanzeigen: 3 online, +0 neu, −0 weg ⚠️ VERDÄCHTIG", s)
        self.assertIn("Aktiv gesamt: 10", s)
        self.assertIn("↓ Laden 1: 1000 → 800 €", s)
        self.assertIn("Karte aktualisiert", s)
        self.assertIn("data/pending", daily_summary.summary(self.db, "2026-12-02", 3))
        self.assertIn("Kein Scrape-Lauf", daily_summary.summary(self.db, "2026-12-05", 0))


if __name__ == "__main__":
    unittest.main()

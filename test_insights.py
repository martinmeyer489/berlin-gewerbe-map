#!/usr/bin/env python3
"""Offline tests for insights.py on the in-memory store (no network)."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import cloudflare
import insights
import store
from store import SourceRun


def day(n, start="2027-01-04"):          # a Monday
    return (date.fromisoformat(start) + timedelta(days=n)).isoformat()


def ad(i, eps=20, area=100, title="Bürofläche", **kw):
    """An office; every id has its own position, a few metres apart from the next."""
    return {"id": str(i), "source": "kleinanzeigen", "url": f"https://x/{i}", "title": f"{title} {i}",
            "description": f"Geheimtext {i}", "image": f"https://img/{i}", "plz": "10115", "district": "Mitte",
            "price": f"{eps * area:.0f} €", "area_m2": str(area), "lat": 52.5 + int(i) * 0.0005,
            "lon": 13.4, **kw}


class Base(unittest.TestCase):
    def setUp(self):
        for cm in (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
            cm.__enter__()
            self.addCleanup(cm.__exit__, None, None, None)
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = cloudflare.Sqlite()
        store.migrate(self.db)

    def crawl(self, on, ads, status="complete", **kw):
        store.record(self.db, [SourceRun("kleinanzeigen", status)], ads, f"{on}T04:00:00", **kw)

    def build(self, today, exported=None):
        self.h = insights.load(self.db, today, self.tmp)
        return insights.build(self.h, exported)

    def listing(self, files, i):
        return files[f"listing/{i}.json"]


class EmptyAndBackfill(Base):
    def test_empty_database(self):
        files = self.build("2027-01-04")
        self.assertEqual(set(files), {"ortsteil/_berlin.json", "notable.json", "meta.json"})
        b = files["ortsteil/_berlin.json"]
        self.assertEqual((b["online"], b["eps"], b["weeks"], b["time_online"]),
                         (0, {"n": 0}, [], {"n_ended": 0, "n": 0}))
        self.assertIsNone(files["meta.json"]["since"])

    def test_incomplete_old_crawls_are_never_measured(self):
        self.crawl("2026-11-06", [ad(1), ad(2)], "partial", origin="backfill")
        self.crawl("2026-11-20", [ad(1, 18), ad(3)], "partial", origin="backfill")
        rest = [ad(i) for i in range(10, 13)]
        self.crawl("2026-12-20", [ad(1, 18)] + rest)          # first complete crawl: 2 and 3 go offline
        files = self.build("2026-12-20")
        one = self.listing(files, 1)
        self.assertEqual((one["first_seen"], one["days_online"]), ("2026-11-06", None))
        self.assertEqual(one["prices"], [{"on": "2026-11-06", "price": 2000}, {"on": "2026-11-20", "price": 1800}])
        self.assertTrue(all(a["days"] is None and not a["end_exact"] for a in self.h.ads.values()))
        b = files["ortsteil/_berlin.json"]
        self.assertEqual((b["time_online"], b["n_weeks"]), ({"n_ended": 0, "n": 0}, 0))
        self.assertNotIn("listing/2.json", files)


class Measuring(Base):
    def test_days_need_a_complete_crawl_before(self):
        self.crawl(day(0), [ad(1)])
        self.crawl(day(1), [ad(1), ad(2)])
        self.crawl(day(9), [ad(1), ad(2), ad(3)])             # long gap: start of 3 unknown
        files = self.build(day(9))
        self.assertEqual([self.listing(files, i)["days_online"] for i in (1, 2, 3)], [None, 8, None])

    def test_short_gap_is_no_new_start_but_a_long_one_is(self):
        self.crawl(day(0), [ad(9)])
        self.crawl(day(1), [ad(9), ad(1), ad(2)])
        for n in range(2, 12):
            self.crawl(day(n), [ad(9)] + ([ad(1)] if n != 4 else []) + ([ad(2)] if n > 9 else []))
        files = self.build(day(11))
        one, two = self.listing(files, 1), self.listing(files, 2)
        self.assertEqual((one["days_online"], one["relisted_on"]), (10, None))
        self.assertEqual((two["days_online"], two["relisted_on"]), (1, day(10)))
        self.assertEqual(self.h.ads["1"]["gone_days"], [])

    def test_unseen_ads_are_not_confirmed(self):
        self.crawl(day(0), [ad(1)])
        files = self.build(day(8))
        self.assertFalse(self.listing(files, 1)["confirmed"])
        self.assertEqual((files["ortsteil/_berlin.json"]["online"],
                          files["ortsteil/_berlin.json"]["unconfirmed"]), (0, 1))

    def test_time_online_counts_running_ads_and_has_thresholds(self):
        mk = lambda d, ended: {"days": d, "end_exact": ended}
        ads = [mk(5, True)] * 10 + [mk(40, False)] * 9
        self.assertEqual(insights.time_online(ads, 10, 30), {"n_ended": 10, "n": 19, "median_days": 5})
        self.assertNotIn("median_days", insights.time_online(ads + [mk(40, False)] * 5, 10, 30))
        self.assertNotIn("median_days", insights.time_online(ads, 11, 30))
        self.assertNotIn("median_days", insights.time_online(ads, 10, 27))
        self.assertEqual(insights.time_online([mk(None, True)] * 50, 10, 30), {"n_ended": 0, "n": 0})

    def test_weeks(self):
        base = [ad(i) for i in range(1, 7)]
        for n in range(21):
            ads = list(base)
            if n >= 8:
                ads.append(ad(7))                              # new in week 2
            if n >= 9:
                ads = ads[1:]                                  # 1 offline in week 2
            if n >= 15:
                ads[0] = ad(2, 10)                             # price cut in week 3
            self.crawl(day(n), ads)
        b = self.build(day(21))["ortsteil/_berlin.json"]
        # crawling began on the Monday of week 1, so that week has no crawl before it
        self.assertEqual([(w["from"], w["new"], w["gone"], w["cuts"], w["median_eps"]) for w in b["weeks"]],
                         [(day(7), 1, 1, 0, 20), (day(14), 0, 0, 1, 20)])
        b = self.build(day(20))["ortsteil/_berlin.json"]       # only one finished week: no trend
        self.assertEqual((b["weeks"], b["n_weeks"]), ([], 1))

    def test_price_on_an_earlier_day(self):
        a = {"eps": 10, "price_eur": 1000, "prices": [("2027-01-10", 1500, 1200), ("2027-01-20", 1200, 1000)]}
        self.assertEqual([insights.eps_on(a, d) for d in ("2027-01-09", "2027-01-10", "2027-01-20")],
                         [15, 12, 10])


class Comparables(Base):
    def offers(self, n, me=20):
        self.crawl(day(0), [ad(100, me)] + [ad(101 + i, 16 + i) for i in range(n)])
        return self.listing(self.build(day(0)), 100)

    def test_below_the_threshold_only_the_sample_size(self):
        r = self.offers(4)
        self.assertEqual((r["comps"]["status"], r["comps"]["n"], r["deal"]), ("few", 4, None))
        self.assertNotIn("median", r["comps"])
        r = self.offers(7)
        self.assertEqual((r["comps"]["status"], r["comps"]["median"], r["deal"]), ("ok", 19, None))

    def test_deal_indicator(self):
        # comparables 16..24: median 20, middle half 18..22
        for eps, verdict, pct in ((17, "low", -15), (20, "usual", 0), (23, "high", 15), (9, "check", -55)):
            with self.subTest(eps=eps):
                self.setUp()
                r = self.offers(9, eps)
                self.assertEqual((r["comps"]["p25"], r["comps"]["median"], r["comps"]["p75"]), (18, 20, 22))
                self.assertEqual(r["deal"], {"verdict": verdict, "eps": eps, "pct": pct, "n": 9})

    def test_no_indicator_when_the_offers_are_too_different(self):
        self.crawl(day(0), [ad(100)] + [ad(101 + i, 10 if i < 5 else 60) for i in range(10)])
        r = self.listing(self.build(day(0)), 100)
        self.assertEqual((r["comps"]["status"], r["comps"]["n"], r["deal"]), ("ok", 10, None))

    def test_only_similar_offers_count_and_each_unit_once(self):
        others = [ad(101, area=140), ad(102, title="Lagerhalle"), ad(103, lat=52.7),
                  ad(104, price="VB"), ad(105), ad(106, lat=52.5 + 105 * 0.0005)]   # 106 = 105 cross-posted
        self.crawl(day(0), [ad(100)] + others)
        self.assertEqual(self.listing(self.build(day(0)), 100)["comps"]["n"], 1)

    def test_price_moves_exclude_coworking_and_changed_offers(self):
        desk = {"title": "Coworking im Loft"}
        self.crawl(day(0), [ad(1), ad(2), ad(3, **desk)])
        self.crawl(day(1), [ad(1, 18), ad(2, 5), ad(3, 18, **desk)])
        files = self.build(day(1))
        self.assertEqual([len(self.listing(files, i)["prices"]) for i in (1, 2, 3)], [2, 0, 0])

    def test_sale_and_missing_area(self):
        self.crawl(day(0), [ad(1, price="90.000 €"), ad(2, area_m2="")])
        files = self.build(day(0))
        self.assertEqual([self.listing(files, i)["comps"] for i in (1, 2)],
                         [{"status": "not_rent"}, {"status": "no_area"}])

    def test_offline_ads_show_facts_only_and_the_unit_is_linked(self):
        old = [ad(i) for i in range(101, 107)]
        self.crawl(day(0), [ad(100)] + old + [ad(120, title="Büro am Park", lat=52.5605)])
        self.crawl(day(1), [ad(100)])                         # 1 of 8 ads: suspect, nothing is gone
        self.db.batch([("UPDATE listings SET gone_on=? WHERE id<>'100'", [day(1)])])
        self.crawl(day(5), [ad(100), {**ad(121, 18, lat=52.5605), "title": "Büro am Park 120"}])
        files = self.build(day(5))
        self.assertEqual([e["last_seen"] for e in self.listing(files, 121)["earlier"]], [day(0)])
        c = self.listing(files, 100)["comps"]
        self.assertEqual((c["n_current"], c["n_earlier"], c["current"]), (1, 6, ["121"]))
        text = json.dumps(files, ensure_ascii=False)
        for i in range(101, 107):
            for secret in (f"Geheimtext {i}", f"https://x/{i}", f"https://img/{i}", f'"{i}"'):
                self.assertNotIn(secret, text)


class Notable(Base):
    def test_needs_enough_measured_quick_and_cheap_offers(self):
        stay = [ad(100 + i, 20 + i % 5) for i in range(12)]
        cheap = [ad(200 + i, 14 + i * 0.1, lat=52.55 + i * 0.0005) for i in range(5)]
        self.crawl(day(0), stay)
        self.crawl(day(1), stay + cheap)
        self.crawl(day(2), stay + cheap[4:])
        n = self.build(day(2))["notable.json"]
        self.assertEqual((n["n"], n["offers"]), (4, []))
        self.crawl(day(3), stay)
        n = self.build(day(3))["notable.json"]
        self.assertEqual((n["n"], len(n["offers"])), (5, 5))
        self.assertEqual(n["offers"][0]["days"], 1)


class Files(Base):
    def test_replaced_as_a_whole_and_only_selects(self):
        out = self.tmp / "insights"
        insights.write({"listing/1.json": {}, "meta.json": {}}, out)
        insights.write({"listing/2.json": {"a": 1}}, out)
        self.assertEqual(sorted(str(p.relative_to(self.tmp)) for p in self.tmp.rglob("*.json")),
                         ["insights/listing/2.json"])
        with self.assertRaises(ValueError):
            insights._select(self.db, "DELETE FROM listings")

    def test_only_exported_ads_get_a_file(self):
        self.crawl(day(0), [ad(1), ad(2), ad(3)])
        files = self.build(day(0), {"2"})
        self.assertEqual([f for f in files if f.startswith("listing/")], ["listing/2.json"])
        self.assertEqual(files["ortsteil/_berlin.json"]["online"], 1)


if __name__ == "__main__":
    unittest.main()

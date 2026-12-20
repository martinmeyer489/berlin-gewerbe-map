"""Tests for seo.py on a small synthetic city: python3 test_seo.py"""
import json
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import seo

SITE = {"base_url": "https://example.org", "name": "Testseite", "legal_pages": False}
TODAY = "2026-12-20"
EVIL = '<script>alert("x")</script>&"\''


def square(i):
    return {"type": "Polygon", "coordinates": [[[i, 0], [i + 1, 0], [i + 1, 1], [i, 1], [i, 0]]]}


def ad(i, box, eps=20.0, **kw):
    return {"id": f"a{i}", "source": "kleinanzeigen", "listing_type": "rent", "district": "Kreuzberg", "lat": .5,
            "lon": box + .5, "eur_per_sqm": eps, "area_sqm": 80.0, "space_category": "office",
            "title": "GEHEIMER TITEL", "description": "GEHEIMER TEXT", "last_seen": TODAY, **kw}


class City(unittest.TestCase):
    """Box 0 = Kreuzberg, 1 = Wedding, 2 = Buch (Pankow)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "layers").mkdir()
        places = ["Kreuzberg", "Wedding", "Buch"]
        self.write("layers/kieze.geojson", {"features": [
            {"geometry": square(i), "properties": {"plr_id": f"0{i}"}} for i in range(3)]})
        self.write("kiez_ortsteil.json", {f"0{i}": p for i, p in enumerate(places)})
        self.write("kieze.json", {f"0{i}": {"name": EVIL if i == 0 else p, "population": 1000, "cafes_count": 3,
                                            "brw_eur_sqm": 2000, "social_status_raw": "mittel"}
                                  for i, p in enumerate(places)})
        self.ads = [ad(i, 0) for i in range(90)] + [ad(100 + i, 1, 10.0 + i) for i in range(19)] \
            + [ad(200 + i, 2) for i in range(4)]

    def write(self, name, obj):
        (self.dir / name).write_text(json.dumps(obj), encoding="utf-8")

    def build(self, state=None, today=TODAY, site=SITE, legal=Path("/nonexistent")):
        self.write("listings.json", self.ads)
        return seo.build(self.dir, state or {}, site, today, legal)


class Thresholds(City):
    def test_page_from_enter_n(self):
        files, state = self.build()
        self.assertIn("gewerbemieten-berlin/kreuzberg.html", files)
        self.assertNotIn("gewerbemieten-berlin/wedding-gesundbrunnen.html", files)  # 19 offers
        self.ads.append(ad(150, 1))
        files, state = self.build()
        self.assertIn("gewerbemieten-berlin/wedding-gesundbrunnen.html", files)

    def test_hysteresis(self):
        pick = lambda n, prev, today=TODAY: seo.choose_districts({"X": n}, prev, today)
        self.assertEqual(pick(19, {}), {})
        on = pick(20, {})
        self.assertIn("X", pick(14, on))
        low = pick(13, on)
        self.assertEqual(low["X"]["below_since"], TODAY)
        self.assertIn("X", pick(13, low, "2027-01-02"))
        self.assertEqual(pick(13, low, "2027-01-03"), {})          # 14 days below
        self.assertIsNone(pick(14, low, "2027-01-02")["X"]["below_since"])  # recovered
        self.assertEqual(pick(7, on), {})

    def test_small_cell_has_no_median(self):
        self.assertIsNone(seo.stats([20.0] * 4))
        self.assertEqual(seo.stats([1, 2, 3, 4, 5])["median"], 3)
        rents = self.build()[0]["gewerbemieten-berlin.html"]
        self.assertRegex(rents, r"Zu wenige Angebote[^<]*Pankow")

    def test_page_below_min_cell_is_impossible(self):
        self.assertGreaterEqual(seo.FLOOR_N, seo.MIN_CELL)   # district_page needs a median

    def test_outliers_desks_old_and_other_types_do_not_count(self):
        n = lambda: seo.Model(self.dir).berlin.n
        self.build()
        before = n()
        self.ads += [ad(900, 0, 0.6), ad(901, 0, 349.0), ad(902, 0, area_sqm=4.0), ad(903, 0, None),
                     ad(904, 0, last_seen="2026-11-01"), ad(905, 0, listing_type="sale"), ad(906, 0, last_seen=None)]
        self.build()
        self.assertEqual(n(), before)

    def test_stale_ads_are_not_current_supply(self):
        self.ads += [ad(900, 0, stale=True, last_seen="2026-12-01"), ad(901, 0, last_seen="2026-12-10")]
        self.build()
        g = seo.Model(self.dir).districts["Kreuzberg"]
        self.assertEqual((g.n, len(g.supply)), (92, 90))

    def test_dominant_landlord_is_disclosed(self):
        for a in self.ads[:30]:
            a["source"] = "gsg"
        self.assertIn("30 der 90 Angebote kommen von GSG Berlin", self.build()[0]["gewerbemieten-berlin/kreuzberg.html"])


class BadData(City):
    def assertRefused(self):
        with self.assertRaises(seo.SeoError):
            self.build()

    def test_empty_listings(self):
        self.ads = []
        self.assertRefused()

    def test_too_few_rents(self):
        self.ads = self.ads[:50]
        self.assertRefused()

    def test_missing_and_broken_files(self):
        self.build()
        (self.dir / "kieze.json").write_text("")
        self.assertRefused()
        (self.dir / "kieze.json").unlink()
        self.assertRefused()

    def test_sparse_ads_and_kieze(self):
        self.ads += [{"id": "x", "listing_type": "rent", "last_seen": TODAY}, ad(901, 0, lat=None, lon=None),
                     ad(902, 0, space_category=None, area_sqm=None, sources=None, district=None)]
        self.write("kieze.json", {"00": {"name": "Leer"}})
        self.assertIn("Leer", self.build()[0]["gewerbemieten-berlin/kreuzberg.html"])

    def test_bad_base_url(self):
        with self.assertRaises(seo.SeoError):
            self.build(site={**SITE, "base_url": "https://example.org/"})


class Output(City):
    def test_data_is_escaped(self):
        for a in self.ads[:90]:
            a["district"] = "Kreuzberg"
        files, _ = self.build()
        page = files["gewerbemieten-berlin/kreuzberg.html"]
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)", page)
        self.assertNotIn("</script>", seo.script_json({"a": EVIL})[35:-9])

    def test_no_ad_texts(self):
        self.assertNotIn("GEHEIM", "".join(self.build()[0].values()))

    def test_sitemap_matches_pages(self):
        files, state = self.build()
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        locs = [u.findtext(ns + "loc") for u in ET.fromstring(files["sitemap.xml"])]
        pages = {"https://example.org/" + f[:-5] for f in files if f.endswith(".html") and f != "404.html"}
        self.assertEqual(sorted(locs), sorted(pages | {"https://example.org/"}))
        self.assertIn("Sitemap: https://example.org/sitemap.xml", files["robots.txt"])
        for f, html in files.items():
            if f.endswith(".html") and f != "404.html":
                self.assertIn(f'<link rel="canonical" href="https://example.org/{f[:-5]}">', html)
        self.assertIn('content="noindex"', files["404.html"])

    def test_lastmod_only_moves_with_content(self):
        _, state = self.build()
        for a in self.ads:
            a["last_seen"] = "2026-12-21"
        _, same = self.build(state, "2026-12-21")
        self.assertEqual(same["lastmod"], state["lastmod"])
        self.ads += [ad(900 + i, 0, 40.0) for i in range(95)]
        _, new = self.build(state, "2026-12-21")
        self.assertEqual(new["lastmod"][seo.RENTS]["date"], "2026-12-21")
        self.assertEqual(new["lastmod"][seo.GUIDE]["date"], TODAY)

    def test_structured_data_is_valid_and_visible(self):
        for name, html in self.build()[0].items():
            for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
                obj = json.loads(block)
                for item in obj.get("itemListElement", []):
                    self.assertIn(f">{seo.e(item['name'])}<", html, name)

    def test_dead_links_are_refused(self):
        page = seo.Page("/x", "X", "x", [], '<h1>x</h1><a href="/gibt-es-nicht">y</a>')
        with self.assertRaises(seo.SeoError):
            seo.check({"x.html": page.body}, [page])

    def test_legal_pages_need_real_content(self):
        on = {**SITE, "legal_pages": True}
        with self.assertRaises(seo.SeoError):
            self.build(site=on, legal=self.dir)
        for slug in ("impressum", "datenschutz"):
            (self.dir / f"{slug}.html").write_text("<h1>x</h1>[[NAME]]")
        with self.assertRaises(seo.SeoError):
            self.build(site=on, legal=self.dir)
        for slug in ("impressum", "datenschutz"):
            (self.dir / f"{slug}.html").write_text("<h1>x</h1>")
        self.assertIn('href="/impressum"', self.build(site=on, legal=self.dir)[0]["404.html"])


class Publish(City):
    def test_switch_and_cleanup(self):
        out = self.dir / "out"
        for i in range(4):
            seo.publish({"a.html": str(i), "d/b.html": "x"}, out)
            self.assertEqual((out / "current" / "a.html").read_text(), str(i))
        self.assertEqual(len(list((out / "releases").iterdir())), 2)

    def test_failed_write_keeps_the_old_pages(self):
        out = self.dir / "out"
        seo.publish({"a.html": "alt"}, out)
        with self.assertRaises(TypeError):
            seo.publish({"a.html": "neu", "b.html": None}, out)
        self.assertEqual((out / "current" / "a.html").read_text(), "alt")
        self.assertEqual(len(list((out / "releases").iterdir())), 1)


class Repo(unittest.TestCase):
    """The committed inputs fit together."""

    def test_every_kiez_has_a_district(self):
        kieze = json.loads((seo.DATA / "kiez_ortsteil.json").read_text(encoding="utf-8"))
        self.assertEqual(len(kieze), 542)
        self.assertFalse(set(kieze.values()) - set(seo.STADTTEIL_OF))

    def test_guide(self):
        html = seo.guide_page().body
        uses = {u["id"] for u in json.loads((seo.DATA / "business_uses.json").read_text(encoding="utf-8"))["uses"]}
        self.assertFalse(set(re.findall(r"#use=(\w+)", html)) - uses)
        self.assertIn("Keine Rechtsberatung", html)
        self.assertIn("geprüft am", html)


if __name__ == "__main__":
    unittest.main()

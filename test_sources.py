#!/usr/bin/env python3
"""Offline tests for the listing adapters and crawl status (python3 test_sources.py).

The HTML below copies the sites' markup, trimmed, with no personal data.
"""
import unittest
from unittest import mock

from dedupe import merge_listings
from normalize import normalize
from sources import bim, common, gsg, howoge, state_landlords
from sources.common import ParseError, PartialCrawl, geocodable, portal_status, run_adapter

GEO = (52.5, 13.4, "Kreuzberg")


def gsg_card(slug, size="184.23", price="14.50", address="Blücherstraße 22, 10961 Berlin / Kreuzberg"):
    return f'''<div class="grid-cell grid-cell--card" data-size="{size}" data-price="{price}" data-type="2">
      <a class="card" href="https://www.gsg.de/immobilie/{slug}/"> <img width="1" src="https://www.gsg.de/a.jpg" alt="" />
      <h3 class="h4 m-t-20">Helle Fläche &amp; Loft</h3> <span class="object__address"> {address}<br> </span>
      <span class="object__type"> Büro & Gewerbe<span class="delimeter">, </span> </span>
      <span class="object__size"> 184 m² </span> </a> </div>'''


def gsg_page(total, *cards):
    return f'<div id="ajax"><h2 class="type">{total} Objekte</h2>{"".join(cards)}</div>'


BIM_PAGE = '''<div id="offersList"><span class="m-offerlist__group-count" aria-label="2 Objekte">2</span>
<article class="m-offer m-offer--property" aria-labelledby="property-title-22"><img src="https://x/a.jpg" alt=""/>
<h4 class="m-offer__title" id="property-title-22">Haus 8 OG 02</h4>
<p class="m-offer__lead">1.191 m² Grundstücksfläche</p><p class="m-offer__address">Beeskowdamm 3-11, 14167 Berlin</p>
<div class="m-offer__links"><a href="/x.pdf" class="m-offer__link">Exposé</a></div>
<div class="m-offer__actions"> <a href="https://www.bim-berlin.de/a/haus-8-og-02" class="b">Mehr</a></div></article>
<article class="m-offer m-offer--property"><h4 class="m-offer__title">Alte Bäckerei</h4>
<p class="m-offer__lead">Gewerbeliegenschaft mit 760 m² Grundstücksfläche</p>
<p class="m-offer__address">Schwanebecker Chaussee 7, 13125 Berlin</p>
<div class="m-offer__actions"><a href="/a/alte-baeckerei" class="b">Mehr</a></div></article></div>'''

HOWOGE_PAGE = '''<table class="other"><tr><td>x</td></tr></table>
<table class="table"><thead><tr><th>Gewerbeart</th><th>Straße</th></tr></thead><tbody>
<tr><td>Büro/Praxis</td><td>Celsiusstraße 62</td><td>12207</td><td>48,40</td><td>12,00 €/m²</td><td><a href="https://www.immobilienscout24.de/expose/146788107#/">Exposé</a></td></tr>
<tr><td>Einzelhandel</td><td>Eichenring 40</td><td>16341</td><td>120,00</td><td>14,00 €/m²</td><td><a href="https://www.immobilienscout24.de/expose/151105606#/">Exposé</a></td></tr>
<tr><td>Stellplatz</td><td>Celsiusstraße 62</td><td>12207</td><td>12,00</td><td>5,00 €/m²</td><td><a href="https://www.immobilienscout24.de/expose/1#/">Exposé</a></td></tr>
</tbody></table>'''


def gewobag_page(ids, next_page=None, title="Bürofläche"):
    cards = "".join(
        f'''<article class="angebot-big-box gw-offer"><h3 class="angebot-title">{title}</h3><address>Danziger Str. 109, 10405 Berlin/Pankow</address>
        <table><tr class="angebot-area"><th>Fläche</th><td>50,85 m²</td></tr><tr class="angebot-kosten-pro-qm"><th>x</th><td>ab 15,00€/m²</td></tr></table>
        <a href="https://www.gewobag.de/fuer-mietinteressentinnen/mietangebote/{i}/">x</a></article>''' for i in ids)
    return cards + (f'<a href="https://www.gewobag.de/fuer-mietinteressentinnen/mietangebote/page/{next_page}/?x">' if next_page else "")


class AdapterTests(unittest.TestCase):
    def setUp(self):
        common.CRAWL_STATUS.clear()
        for module in (state_landlords, gsg, bim, howoge):
            p = mock.patch.object(module, "geocode_berlin_address", return_value=GEO)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(state_landlords.time, "sleep")
        p.start()
        self.addCleanup(p.stop)

    def test_gsg(self):
        items, total = gsg.parse(gsg_page(2, gsg_card("loft-100-m%c2%b2"), gsg_card("loft-2")))
        self.assertEqual((len(items), total), (2, 2))
        l = normalize(items[0])
        self.assertEqual(l["id"], "gsg_loft-100-m2")
        self.assertEqual(l["title"], "Helle Fläche & Loft")
        self.assertEqual((l["plz"], l["district"], l["objektart"]), ("10961", "Kreuzberg", "Büro & Gewerbe"))
        self.assertEqual((l["area_sqm"], l["eur_per_sqm"], l["listing_type"]), (184.23, 14.5, "rent"))

    def test_gsg_completeness(self):
        with mock.patch.object(gsg, "fetch", return_value=gsg_page(3, gsg_card("a"))):
            self.assertEqual(len(run_adapter("gsg", gsg.fetch_gsg, {})), 1)
        self.assertEqual(common.CRAWL_STATUS["gsg"]["status"], "partial")
        with mock.patch.object(gsg, "fetch", return_value=gsg_page(0)):
            run_adapter("gsg", gsg.fetch_gsg, {})
        self.assertEqual(common.CRAWL_STATUS["gsg"], {"status": "complete", "count": 0, "reason": ""})
        with mock.patch.object(gsg, "fetch", return_value="<html>redesign</html>"):
            run_adapter("gsg", gsg.fetch_gsg, {})
        self.assertEqual(common.CRAWL_STATUS["gsg"]["status"], "failed")

    def test_bim(self):
        items, total = bim.parse(BIM_PAGE)
        self.assertEqual((len(items), total), (2, 2))
        self.assertEqual(items[0]["id"], "bim_haus-8-og-02")
        self.assertEqual(normalize(items[0])["area_sqm"], 1191)
        self.assertEqual(normalize(items[1])["area_sqm"], 760)
        self.assertIsNone(items[0]["eur_per_sqm"])
        self.assertEqual(items[1]["url"], "https://www.bim-berlin.de/a/alte-baeckerei")
        with self.assertRaises(ParseError):
            bim.parse("<html></html>")

    def test_howoge_parser(self):
        items = howoge.parse(HOWOGE_PAGE)  # no Panketal, no parking
        self.assertEqual([l["id"] for l in items], ["howoge_146788107"])
        self.assertEqual(normalize(items[0])["eur_per_sqm"], 12)
        self.assertNotIn("howoge", state_landlords.ADAPTERS)

    def test_gewobag_reads_every_page(self):
        pages = [gewobag_page("ab", 2), gewobag_page("bc")]
        with mock.patch.object(state_landlords, "_fetch", side_effect=pages) as f:
            items = state_landlords.fetch_gewobag({})
        self.assertEqual([l["id"] for l in items], ["gewobag_a", "gewobag_b", "gewobag_c"])
        self.assertIn("/page/2/", f.call_args.args[0])

    def test_gewobag_failed_page_is_partial(self):
        with mock.patch.object(state_landlords, "_fetch", side_effect=[gewobag_page("a", 2), OSError("x")]):
            with self.assertRaises(PartialCrawl) as e:
                state_landlords.fetch_gewobag({})
        self.assertEqual(len(e.exception.items), 1)

    def test_gewobag_skips_parking(self):
        with mock.patch.object(state_landlords, "_fetch", return_value=gewobag_page("a", title="Stellplatz 49")):
            self.assertEqual(state_landlords.fetch_gewobag({}), [])

    def test_one_failure_does_not_break_the_others(self):
        def boom(cache):
            raise OSError("down")
        adapters = {"gewobag": boom, "gsg": lambda cache: [{"id": "gsg_1"}]}
        with mock.patch.dict(state_landlords.ADAPTERS, adapters, clear=True), \
                mock.patch.object(state_landlords, "GEOCODE_CACHE", mock.MagicMock(
                    **{"exists.return_value": False})), mock.patch("builtins.print"):
            self.assertEqual(state_landlords.fetch_all_state_landlords(), [{"id": "gsg_1"}])
        self.assertEqual(common.CRAWL_STATUS["gewobag"]["status"], "failed")
        self.assertEqual(common.CRAWL_STATUS["gsg"]["status"], "complete")
        self.assertEqual(common.CRAWL_STATUS["gesobau"]["status"], "skipped")


class StatusTests(unittest.TestCase):
    def test_portal_status(self):
        s = lambda *a, **k: portal_status(*a, **k)[0]
        self.assertEqual(s("last_page", 12, False), "complete")
        self.assertEqual(s("last_page", 12, True), "partial")
        self.assertEqual(s("last_page", 51, False), "partial")  # portal cap, not the end
        self.assertEqual(s("page_limit", 50, False), "partial")
        self.assertEqual(s("error", 7, False), "partial")
        self.assertEqual(s("empty", 7, False), "partial")
        self.assertEqual(s("error", 1, False), "failed")
        self.assertEqual(s("empty", 1, False), "failed")
        self.assertEqual(s("page_limit", 0, True), "partial")

    def test_geocodable(self):
        self.assertEqual(geocodable("Lobeckstr. 30-35, Ritterstr. 24-27, 10969 Berlin / Kreuzberg"),
                         "Lobeckstr. 30, 10969 Berlin")
        self.assertEqual(geocodable("Forster Str. 5-6, 10999 Berlin / Kreuzberg"), "Forster Str. 5, 10999 Berlin")
        self.assertEqual(geocodable("Köpenicker Straße Str.154, 10997 Berlin"), "Köpenicker Straße 154, 10997 Berlin")
        self.assertEqual(geocodable("Waldemarstraße 33 A, 10999 Berlin"), "Waldemarstraße 33 A, 10999 Berlin")

    def test_failed_geocoding_request_is_not_cached(self):
        cache = {}
        with mock.patch.object(common.time, "sleep"), \
                mock.patch.object(common.urllib.request, "urlopen", side_effect=OSError("x")):
            self.assertEqual(common.geocode_berlin_address("Weg 1, 10115 Berlin", cache), (None, None, ""))
        self.assertEqual(cache, {})


class DedupeTests(unittest.TestCase):
    def unit(self, id_, source, area="184,23"):
        return normalize({"id": id_, "source": source, "title": "Büro", "price": "14,50 €", "area_m2": area,
                          "url": id_, "lat": 52.5, "lon": 13.4})

    def test_units_of_one_landlord_stay_separate(self):
        self.assertEqual(len(merge_listings([self.unit("a", "gsg"), self.unit("b", "gsg", "186,00")])), 2)

    def test_portal_copy_merges_into_landlord(self):
        out = merge_listings([self.unit("1", "kleinanzeigen"), self.unit("gsg_a", "gsg")])
        self.assertEqual([l["id"] for l in out], ["gsg_a"])
        self.assertEqual([s["label"] for s in out[0]["sources"]], ["GSG Berlin (Gewerbehöfe)", "Kleinanzeigen"])


if __name__ == "__main__":
    unittest.main()

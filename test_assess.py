#!/usr/bin/env python3
"""Unit tests for the planning lookup + suitability pipeline (offline fixtures).

Run: python3 test_assess.py
"""

import json
import unittest
from pathlib import Path

import assess
import berlin_wfs
import cafe_decision
import decision_engine
import dedupe

HERE = Path(__file__).parent
CATALOG = json.loads((HERE / "data" / "business_uses.json").read_text())
ZONE_CLASSES = CATALOG["zone_classes"]
USE = {u["id"]: u for u in CATALOG["uses"]}


class TestCrs(unittest.TestCase):
    def test_utm_conversion_known_point(self):
        # Brandenburg Gate 52.5163, 13.3777 -> EPSG:25833
        # (cross-checked against pyproj: ~389979 E / 5819620 N)
        x, y = berlin_wfs.wgs84_to_25833(52.5163, 13.3777)
        self.assertAlmostEqual(x, 389980, delta=80)
        self.assertAlmostEqual(y, 5819625, delta=80)

    def test_central_meridian(self):
        x, y = berlin_wfs.wgs84_to_25833(52.0, 15.0)
        self.assertAlmostEqual(x, 500000.0, delta=1)

    def test_inverse_utm_roundtrip(self):
        x, y = berlin_wfs.wgs84_to_25833(52.5163, 13.3777)
        lat, lon = berlin_wfs.epsg25833_to_wgs84(x, y)
        self.assertAlmostEqual(lat, 52.5163, places=4)
        self.assertAlmostEqual(lon, 13.3777, places=4)


class TestGeometry(unittest.TestCase):
    def test_point_in_ring(self):
        ring = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
        self.assertTrue(berlin_wfs.point_in_ring(5, 5, ring))
        self.assertFalse(berlin_wfs.point_in_ring(15, 5, ring))

    def test_containing_and_nearest(self):
        sq = {"_rings": [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]}
        far = {"_rings": [[(20, 0), (30, 0), (30, 10), (20, 10), (20, 0)]]}
        self.assertEqual(berlin_wfs.containing([sq, far], 5, 5), [sq])
        self.assertEqual(berlin_wfs.containing([sq, far], 15, 5), [])
        f, d = berlin_wfs.nearest_all([sq, far], 15, 5, skip_containing=True)[0]
        self.assertIs(f, sq)
        self.assertAlmostEqual(d, 5.0)

    def test_parse_gml(self):
        xml = """<?xml version="1.0"?>
        <wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0"
            xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:fnp_ak="fnp_ak">
          <wfs:member><fnp_ak:fnp_ak_vektor>
            <fnp_ak:gisid>x1</fnp_ak:gisid>
            <fnp_ak:nutzungsart>Wohnbaufläche, W2 (GFZ bis 1,5)</fnp_ak:nutzungsart>
            <fnp_ak:geom><gml:MultiSurface><gml:surfaceMember><gml:Polygon>
              <gml:exterior><gml:LinearRing>
                <gml:posList>0 0 10 0 10 10 0 10 0 0</gml:posList>
              </gml:LinearRing></gml:exterior>
            </gml:Polygon></gml:surfaceMember></gml:MultiSurface></fnp_ak:geom>
          </fnp_ak:fnp_ak_vektor></wfs:member>
        </wfs:FeatureCollection>"""
        feats = berlin_wfs.parse_gml(xml, berlin_wfs.FNP_LAYER)
        self.assertEqual(len(feats), 1)
        self.assertEqual(feats[0]["nutzungsart"], "Wohnbaufläche, W2 (GFZ bis 1,5)")
        self.assertEqual(len(feats[0]["_rings"][0]), 5)


class TestZoneClassification(unittest.TestCase):
    def test_known_categories(self):
        cases = {
            "Wohnbaufläche, W2 (GFZ bis 1,5)": "W",
            "Gemischte Baufläche, M1": "MI",
            "Gewerbliche Baufläche": "GE",
            "Einzelhandelskonzentration": "MK",
            "Sonderbaufläche (entspr. Zweckbestimmung)": "SONDER",
            "Gemeinbedarfsfläche": "PUBLIC",
            "übergeordnete Hauptverkehrsstraße": "TRAFFIC",
            "Bahnfläche": "TRAFFIC",
            "Grünfläche": "GREEN",
            "Wasserfläche": "WATER",
            "Lagesymbol Krankenhaus": "SYMBOL",
        }
        for text, cls in cases.items():
            self.assertEqual(assess.classify_zone(text, ZONE_CLASSES), cls, text)

    def test_unknown_returns_none(self):
        self.assertIsNone(assess.classify_zone("Phantasiefläche", ZONE_CLASSES))
        self.assertIsNone(assess.classify_zone("", ZONE_CLASSES))

    def test_primary_zone_prefers_real_zone_over_symbol(self):
        planning = {"fnp": [
            {"nutzungsart": "Lagesymbol Krankenhaus"},
            {"nutzungsart": "Wohnbaufläche, W1 (GFZ über 1,5)"},
        ]}
        pz = assess.primary_zone(planning, ZONE_CLASSES)
        self.assertEqual(pz["cls"], "W")

    def test_primary_zone_gap_fallback(self):
        planning = {
            "fnp": [{"nutzungsart": "übergeordnete Hauptverkehrsstraße"}],
            "fnp_nearby": [{"nutzungsart": "Gemischte Baufläche, M2",
                            "distance_m": 12.4}],
        }
        pz = assess.primary_zone(planning, ZONE_CLASSES)
        self.assertEqual(pz["cls"], "MI")
        self.assertAlmostEqual(pz["approx_m"], 12.4)
        self.assertEqual(pz["containing_label"], "übergeordnete Hauptverkehrsstraße")


class TestAssessment(unittest.TestCase):
    def _planning(self, zone_text, fest=None, pend=None):
        return {"fnp": [{"nutzungsart": zone_text}],
                "bplan_fest": fest or [], "bplan_pending": pend or [],
                "sources": {"fnp": {"service": "s", "license": "l"},
                            "bplan": {"service": "s", "license": "l"}},
                "retrieved_at": "2026-01-01T00:00:00Z"}

    def test_fitness_in_wohngebiet_change_of_use(self):
        planning = self._planning("Wohnbaufläche, W2 (GFZ bis 1,5)")
        planning["_zone_label"] = "Wohnbaufläche, W2 (GFZ bis 1,5)"
        a = assess.assess_use(USE["fitness_studio"], "W", planning, CATALOG)
        self.assertEqual(a["status"], "potential_change_of_use_required")
        self.assertTrue(a["reasons"])
        self.assertTrue(a["next_steps"])

    def test_warehouse_in_gewerbegebiet_suitable(self):
        planning = self._planning("Gewerbliche Baufläche")
        planning["_zone_label"] = "Gewerbliche Baufläche"
        a = assess.assess_use(USE["warehouse_storage"], "GE", planning, CATALOG)
        self.assertEqual(a["status"], "potentially_suitable")
        self.assertEqual(a["confidence"], "high")

    def test_retail_in_gewerbegebiet_flagged(self):
        # nuance: retail is NOT generally allowed in pure industrial zones
        planning = self._planning("Gewerbliche Baufläche")
        planning["_zone_label"] = "Gewerbliche Baufläche"
        a = assess.assess_use(USE["retail"], "GE", planning, CATALOG)
        self.assertEqual(a["status"], "potential_change_of_use_required")

    def test_no_zone_is_insufficient_not_negative(self):
        planning = {"fnp": [], "bplan_fest": [], "bplan_pending": [],
                    "sources": {}, "retrieved_at": None}
        a = assess.assess_use(USE["cafe"], None, planning, CATALOG)
        self.assertEqual(a["status"], "insufficient_information")
        self.assertEqual(a["confidence"], "low")
        self.assertIn("Keine FNP-Planinformation", a["reasons"][0])

    def test_festgesetzter_bplan_lowers_confidence_and_cites_docs(self):
        fest = [{"planname": "3-29", "planartname": "Qualifizierter B-Plan",
                 "bezirk": "03 - Pankow", "bp_rechtsstand": "In Kraft getreten",
                 "scan_www": "https://example.test/plan.pdf",
                 "grund_www": "https://example.test/begr.pdf", "inhalt": "X"}]
        planning = self._planning("Gemischte Baufläche, M2", fest=fest)
        planning["_zone_label"] = "Gemischte Baufläche, M2"
        a = assess.assess_use(USE["cafe"], "MI", planning, CATALOG)
        self.assertEqual(a["confidence"], "medium")
        self.assertTrue(any("Planzeichnung" in e for e in a["evidence"]))
        self.assertTrue(any("Begründung" in e for e in a["evidence"]))
        # still references the B-Plan rule — never claims final permission
        self.assertTrue(any("maßgeblich" in r for r in a["reasons"]))

    def test_missing_info_lists_requirements(self):
        planning = self._planning("Gemischte Baufläche, M1")
        planning["_zone_label"] = "Gemischte Baufläche, M1"
        a = assess.assess_use(USE["medical_practice"], "MI", planning, CATALOG)
        self.assertTrue(any("genehmigte Nutzung" in m for m in a["missing"]))
        for r in USE["medical_practice"]["requirements"]:
            self.assertTrue(any(r in m for m in a["missing"]))

    def test_never_claims_permit(self):
        # statuses must stay in the cautious vocabulary
        allowed = {"potentially_suitable", "further_investigation_required",
                   "potential_change_of_use_required", "likely_unsuitable",
                   "insufficient_information"}
        for u in CATALOG["uses"]:
            for zc in ZONE_CLASSES:
                planning = self._planning("Gemischte Baufläche, M1")
                planning["_zone_label"] = "x"
                a = assess.assess_use(u, zc, planning, CATALOG)
                self.assertIn(a["status"], allowed)


class TestCafeDecision(unittest.TestCase):
    def test_recommended_cafe_scores_high(self):
        listings = [
            {
                "id": "1", "district": "Kreuzberg", "listing_type": "rent",
                "price_kind": "monthly", "price_eur": 2000.0, "area_sqm": 80.0,
                "eur_per_sqm": 25.0, "negotiable": True, "days_on_market": 30,
                "space_category": "retail_gastro", "floor_hint": "ground",
                "pedestrian_zone": True, "foot_traffic": 85,
                "signals": {"existing_gastro": True, "has_terrace": True,
                            "has_exhaust": True, "has_shopfront": True, "no_gastro": False},
                "nearby": {"rail_stations": 2, "tram_stops": 1, "bus_stops": 4,
                           "retail": 30, "supermarkets": 2, "unis_colleges": 1,
                           "schools_kitas": 2, "culture": 3, "restaurants_bars": 12,
                           "cafes": 3, "cafes_150m": 1, "bakeries": 1},
                "distances": {"nearest_rail_m": 210, "nearest_cafe_m": 110,
                              "nearest_pedestrian_m": 40},
            },
            # peers for district benchmark
            *[{"id": f"p{i}", "district": "Kreuzberg", "listing_type": "rent",
               "price_kind": "monthly", "price_eur": 2400.0, "area_sqm": 80.0,
               "eur_per_sqm": 30.0, "space_category": "retail_gastro"} for i in range(6)],
        ]
        bench = cafe_decision.compute_district_benchmarks(listings)
        self.assertEqual(bench["Kreuzberg"]["median_eps"], 30.0)
        planning = {"fnp": [{"nutzungsart": "Gemischte Baufläche, M1"}],
                    "bplan_fest": [], "bplan_pending": [], "sources": {}, "retrieved_at": "2026-01-01"}
        planning["_zone_label"] = "Gemischte Baufläche, M1"
        ca = assess.assess_use(USE["cafe"], "MI", planning, CATALOG)
        dec = cafe_decision.evaluate_cafe(listings[0], planning, ca, bench)
        self.assertEqual(dec["verdict"], "recommended")
        self.assertGreaterEqual(dec["score"], 75)
        self.assertLess(dec["metrics"]["eps_vs_district_pct"], 0)
        self.assertGreater(dec["metrics"]["coffees_per_day_breakeven"], 0)
        self.assertTrue(dec["pros"])
        self.assertTrue(dec["landlord_questions"])

    def test_no_gastro_or_industrial_is_unsuitable(self):
        bench = {"_berlin": {"median_eps": 20.0}}
        l = {
            "id": "2", "district": "Mitte", "listing_type": "rent",
            "price_kind": "monthly", "price_eur": 3000.0, "area_sqm": 100.0,
            "eur_per_sqm": 30.0, "space_category": "retail_gastro",
            "signals": {"no_gastro": True}, "nearby": {}, "distances": {},
        }
        ca = {"status": "potentially_suitable", "zone_class": "MI"}
        dec = cafe_decision.evaluate_cafe(l, {}, ca, bench)
        self.assertEqual(dec["verdict"], "unsuitable")


class TestUniversalDecisionAndDedupe(unittest.TestCase):
    def test_crossfit_prefers_industrial_over_residential_building(self):
        kiez_ind = {
            "plr_id": "k1", "name": "Gewerbepark", "population": 1500,
            "density_per_km2": 2000, "social_status_raw": "mittel",
            "purchasing_power": "Solide", "trend_raw": "stabil",
            "vibe": {"id": "maker_industrial", "emoji": "🏭", "label": "Gewerbe",
                     "fit": {"gym_crossfit": 96, "cafe": 30}},
        }
        hall = {
            "id": "h1", "district": "Tempelhof", "listing_type": "rent",
            "price_kind": "monthly", "price_eur": 3450.0, "area_sqm": 350.0,
            "eur_per_sqm": 9.8, "space_category": "industrial", "floor_hint": "ground",
            "signals": {"high_ceiling": True, "commission_free": True},
            "nearby": {"rail_stations": 1, "bus_stops": 3, "fitness": 0},
            "distances": {"nearest_rail_m": 400},
        }
        ev_gym = decision_engine.evaluate_for_use(
            "gym_crossfit", hall, {"status": "potentially_suitable"},
            kiez_ind, {"function": "Industrie- und Gewerbegebäude", "floors": 2},
            {"_berlin": {"median_eps": 18.0}},
        )
        ev_cafe = decision_engine.evaluate_for_use(
            "cafe", hall, {"status": "further_investigation_required"},
            kiez_ind, {"function": "Industrie- und Gewerbegebäude", "floors": 2},
            {"_berlin": {"median_eps": 18.0}},
        )
        self.assertEqual(ev_gym["verdict"], "recommended")
        self.assertEqual(ev_gym["economics"]["breakeven_units"], 30)  # 3450 / 115
        self.assertGreater(ev_gym["score"], ev_cafe["score"] + 25)

    def test_cross_source_dedupe_prefers_state_landlord(self):
        gw = {"id": "gewobag_1", "source": "gewobag", "commission_free": True,
              "url": "https://gewobag.test/1", "lat": 52.5200, "lon": 13.4000,
              "area_sqm": 85.0, "eur_per_sqm": 20.0, "title": "Laden"}
        ka = {"id": "999", "source": "kleinanzeigen", "commission_free": False,
              "url": "https://ka.test/999", "lat": 52.5201, "lon": 13.4001,
              "area_sqm": 86.0, "eur_per_sqm": 20.5, "title": "Laden"}
        merged = dedupe.merge_listings([ka, gw])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["id"], "gewobag_1")
        self.assertEqual(len(merged[0]["sources"]), 2)


class PlanningCacheTests(unittest.TestCase):
    def test_shared_address_damaged_file_and_outage(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        import assess
        ads = [{"id": str(i), "lat": 52.5, "lon": 13.4} for i in range(40)]
        big = {"fnp": [], "pad": "x" * 200_000}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(assess, "CACHE_DIR", Path(d)):
            (Path(d) / "52p5000_13p4000.json").write_text("")          # left by a crashed run
            with mock.patch.object(berlin_wfs, "lookup_planning", lambda *a: dict(big)):
                self.assertEqual(len(assess.fetch_planning(ads, workers=8)), 40)
            self.assertEqual([p.name for p in Path(d).iterdir()], ["52p5000_13p4000.json"])
            with mock.patch.object(berlin_wfs, "lookup_planning", side_effect=TimeoutError):
                got = assess.fetch_planning([ads[0], {"id": "new", "lat": 52.6, "lon": 13.4}])
            self.assertEqual(list(got), ["0"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

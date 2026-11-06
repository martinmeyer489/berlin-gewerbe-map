#!/usr/bin/env python3
"""Unit tests for the planning lookup + suitability pipeline (offline fixtures).

Run: python3 test_assess.py
"""

import json
import unittest
from pathlib import Path

import assess
import berlin_wfs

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


if __name__ == "__main__":
    unittest.main(verbosity=2)

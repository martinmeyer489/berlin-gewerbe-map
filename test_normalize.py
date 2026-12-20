#!/usr/bin/env python3
"""Offline tests for normalize.py (python3 test_normalize.py)."""
import unittest

from normalize import area_from_description, area_from_text, classify, normalize, parse_de_number, rent_from_text


def L(title, price="", area=""):
    return normalize({"title": title, "price": price, "area_m2": area})


class ParseTests(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(parse_de_number("2.640 €"), 2640)
        self.assertEqual(parse_de_number("95.000 € VB"), 95000)
        self.assertEqual(parse_de_number("138,92"), 138.92)
        self.assertEqual(parse_de_number("1.000"), 1000)
        self.assertIsNone(parse_de_number("VB"))
        self.assertIsNone(parse_de_number(""))

    def test_area_from_title(self):
        self.assertEqual(area_from_text("3 Gewerberäume (gesamt 45 m²)"), 45)
        self.assertEqual(area_from_text("ca. 1.919 m² Lager"), 1919)
        self.assertEqual(area_from_text('ca. 50 m" RAUM'), 50)
        self.assertIsNone(area_from_text("Büro für 4 Personen"))


class ClassifyTests(unittest.TestCase):
    def test_types(self):
        self.assertEqual(classify("Virtual Office / Geschäftsadresse", 29), "virtual_office")
        self.assertEqual(classify("Gebrauchte Stahlhalle 15 x 25 m", None), "other")
        self.assertEqual(classify("Pizza Imbiss Laden", 95000), "sale")
        self.assertEqual(classify("Kleine Pizzeria zu verkaufen", None), "sale")
        self.assertEqual(classify("Kleiner Laden in der Bahnhofstraße", 1500), "rent")
        self.assertEqual(classify("Döner Imbiss zum Verkauf", None), "sale")
        self.assertEqual(classify("Photovoltaikanlage kaufen – Solar-Investment", None), "other")
        # retail rentals often mention their "Verkaufsfläche" — still rent
        self.assertEqual(classify("Laden mit 80 m² Verkaufsfläche", 2000), "rent")
        self.assertEqual(classify("Hackesche Höfe: Flex Desk & Fix Desk", 350), "coworking")
        self.assertEqual(classify("Privater Büroraum für 4 Person in Regus Bikini", 3249), "coworking")
        self.assertEqual(classify("Bürofläche für 20 Arbeitsplätze in Mitte", 6000), "rent")
        self.assertEqual(classify("Offene Arbeitsplätze 1: Sonniges Office Loft", 300), "coworking")
        self.assertEqual(classify("Helles, möbliertes Büro mit 2 Arbeitsplätzen", 560), "coworking")
        self.assertEqual(classify("Privates Büro | 6-10 Arbeitsplätze | Mitte", None), "rent")


class NormalizeTests(unittest.TestCase):
    def test_monthly_rent(self):
        l = L("Laden", "1.500 €", "40,67")
        self.assertEqual(l["price_kind"], "monthly")
        self.assertAlmostEqual(l["eur_per_sqm"], 36.88, places=2)
        self.assertEqual(l["area_source"], "listing")

    def test_per_sqm_quote(self):
        l = L("Schulungsfläche", "16 €")
        self.assertEqual(l["price_kind"], "per_sqm")
        self.assertEqual(l["eur_per_sqm"], 16)

    def test_sale_has_no_rent_per_sqm(self):
        l = L("Gewerbeloft", "600.000 €", "104,42")
        self.assertEqual(l["listing_type"], "sale")
        self.assertEqual(l["price_kind"], "purchase")
        self.assertIsNone(l["eur_per_sqm"])

    def test_coworking_has_no_per_sqm(self):
        l = L("Flex Desk Mitte", "350 €", "4")
        self.assertEqual(l["listing_type"], "coworking")
        self.assertEqual(l["price_kind"], "monthly")
        self.assertIsNone(l["eur_per_sqm"])

    def test_on_request(self):
        l = L("Büro 306 m² Altbau", "VB")
        self.assertIsNone(l["price_eur"])
        self.assertTrue(l["negotiable"])
        self.assertEqual(l["area_sqm"], 306)
        self.assertEqual(l["area_source"], "title")

    def test_one_euro_placeholder_treated_as_on_request(self):
        l = L("Ladenfläche 110 m²", "1 € VB", "110")
        self.assertIsNone(l["price_eur"])
        self.assertIsNone(l["price_kind"])
        self.assertIsNone(l["eur_per_sqm"])
        self.assertTrue(l["negotiable"])

    def test_idempotent(self):
        l = L("Laden", "1.500 € VB", "40,67")
        before = dict(l)
        self.assertEqual(normalize(l), before)

    def test_cafe_signals_and_floor(self):
        l = normalize({
            "title": "Heller Eckladen für Café / Bistro mit Terrasse",
            "description": "Erdgeschoss, Schaufenster, Abluft vorhanden.",
            "price": "2.400 € VB", "area_m2": "80",
            "first_seen": "2026-10-01", "last_seen": "2026-10-25",
        })
        self.assertEqual(l["space_category"], "retail_gastro")
        self.assertEqual(l["floor_hint"], "ground")
        self.assertTrue(l["signals"]["existing_gastro"])
        self.assertTrue(l["signals"]["has_terrace"])
        self.assertTrue(l["signals"]["has_exhaust"])
        self.assertTrue(l["signals"]["has_shopfront"])
        self.assertFalse(l["signals"]["no_gastro"])
        self.assertEqual(l["days_on_market"], 24)

    def test_office_with_teekuche_not_gastro(self):
        l = normalize({
            "title": "Bürofläche 120 m² im 3. OG",
            "description": "Moderne Büros mit Teeküche.",
            "price": "1.800 €", "area_m2": "120",
        })
        self.assertEqual(l["space_category"], "office")
        self.assertEqual(l["floor_hint"], "upper_or_basement")
        self.assertFalse(l["signals"]["existing_gastro"])


class TextExtractionTests(unittest.TestCase):
    def test_area_from_description(self):
        f = area_from_description
        self.assertEqual(f("Zur Miete steht eine Ladenfläche von ca. 1.152,69 m². - Ladenfläche: ca. 1152,69 m²"), 1152.69)
        self.assertEqual(f("Die Gesamtfläche beträgt 180qm mit gut"), 180)
        # plots, rooms, lower bounds, ranges and conflicting totals are not the size of the offer
        self.assertIsNone(f("auf einem rund 54.666 m² großen Areal"))
        self.assertIsNone(f("Grundstücksfläche: 900 m²"))
        self.assertIsNone(f("mit einem 20m² großen Lagerraum"))
        self.assertIsNone(f("Bürofläche ab 200 m²"))
        self.assertIsNone(f("Bürofläche 200 m² bis 400 m²"))
        self.assertIsNone(f("Nutzfläche: 80 m², Gesamtfläche: 120 m²"))

    def test_rent_from_text(self):
        f = rent_from_text
        self.assertEqual(f("", "Die Nettokaltmiete beträgt 25,00 €/m² zzgl. Nebenkosten von 5,00 €/m²."), (25, "description"))
        self.assertEqual(f("", "Monatliche Miete 3.100 € netto"), (3100, "description"))
        self.assertEqual(f("Büro, 20€/qm", ""), (20, "title"))
        self.assertEqual(f("Büro ab 20 €/m²", ""), (None, None))
        self.assertEqual(f("", "Kaution: 10.000 €, Stellplatzmiete: 100,00 €"), (None, None))
        self.assertEqual(f("", "Kaltmiete: 900 €, Kaltmiete: 1.200 €"), (None, None))

    def test_sources_are_marked(self):
        l = normalize({"title": "Laden", "price": "VB", "area_m2": "",
                       "description": "Ladenfläche von ca. 85 m². Die Nettokaltmiete beträgt 20,00 €/m² zzgl."})
        self.assertEqual((l["eur_per_sqm"], l["price_source"], l["area_source"]), (20, "description", "description"))
        self.assertEqual(L("Laden", "1.500 €", "50")["price_source"], "listing")

    def test_area_range_gives_no_rent_per_sqm(self):
        self.assertIsNone(L("40-150qm Bürofläche", "800 €")["eur_per_sqm"])
        self.assertIsNone(L("Studios ab 18 m²", "395 €")["eur_per_sqm"])
        self.assertEqual(L("Laden ca. 50 m²", "1.000 €")["eur_per_sqm"], 20)

    def test_firmensitz_alone_is_not_virtual(self):
        self.assertEqual(classify("Ihr neuer Firmensitz! Loftfläche in Kreuzberg", 22.5), "rent")
        self.assertEqual(classify("Firmensitz | Geschäftsadresse", 98), "virtual_office")


if __name__ == "__main__":
    unittest.main()

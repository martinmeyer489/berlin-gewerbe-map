#!/usr/bin/env python3
"""Offline tests for sync_d1.py: runs the generated SQL against local SQLite
(D1 is SQLite) across several simulated scrape runs."""
import sqlite3
import unittest

from sync_d1 import SCHEMA, batches, build_statements


def ad(id, price="1.000 €", price_eur=1000.0, title="Laden"):
    return {"id": id, "url": f"https://x/{id}", "title": title, "price": price,
            "price_eur": price_eur, "lat": 52.5, "lon": 13.4, "first_seen": None}


ASSESS = {"listings": {"a": {"zone_class": "MI", "zone_label": "Gemischt",
                             "assessments": {"cafe": {"status": "potentially_suitable",
                                                      "confidence": "high", "reasons": ["it's ok"]}}}}}
CATALOG = {"uses": [{"id": "cafe", "label": "Café"}]}


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(SCHEMA.read_text())

    def run_sync(self, listings, day, limit=90_000):
        stmts = build_statements(listings, ASSESS, CATALOG, day, day + "T00:00:00Z")
        for sql in batches(stmts, limit):
            self.db.executescript(sql)

    def one(self, sql):
        return self.db.execute(sql).fetchone()

    def test_runs_over_time(self):
        self.run_sync([ad("a"), ad("b")], "2026-11-01")
        self.assertEqual(self.one("SELECT n_active,n_new,n_gone FROM scrape_runs"), (2, 2, 0))
        self.assertEqual(self.one("SELECT zone_class FROM listings WHERE id='a'"), ("MI",))
        self.assertEqual(self.one("SELECT status FROM assessments WHERE listing_id='a'"),
                         ("potentially_suitable",))

        # day 2: b gone, a price drop, c new
        self.run_sync([ad("a", "900 €", 900.0), ad("c")], "2026-11-02")
        run = self.one("SELECT n_active,n_new,n_gone FROM scrape_runs ORDER BY id DESC")
        self.assertEqual(run, (2, 1, 1))
        self.assertEqual(self.one("SELECT active FROM listings WHERE id='b'"), (0,))
        self.assertEqual(self.one("SELECT first_seen,last_seen FROM listings WHERE id='a'"),
                         ("2026-11-01", "2026-11-02"))
        self.assertEqual(self.db.execute(
            "SELECT price_eur FROM price_history WHERE listing_id='a' ORDER BY seen_on").fetchall(),
            [(1000.0,), (900.0,)])

        # day 3: unchanged price -> no new history row; b comes back
        self.run_sync([ad("a", "900 €", 900.0), ad("b"), ad("c")], "2026-11-03")
        self.assertEqual(self.one("SELECT COUNT(*) FROM price_history WHERE listing_id='a'"), (2,))
        self.assertEqual(self.one("SELECT active FROM listings WHERE id='b'"), (1,))
        self.assertEqual(self.one("SELECT COUNT(*) FROM scrape_runs"), (3,))

    def test_quoting_and_small_batches(self):
        tricky = ad("q", title="O'Brien's \"Laden\"; DROP TABLE listings; --")
        self.run_sync([tricky] + [ad(str(i)) for i in range(50)], "2026-11-01", limit=2_000)
        self.assertEqual(self.one("SELECT title FROM listings WHERE id='q'"), (tricky["title"],))
        self.assertEqual(self.one("SELECT n_active FROM scrape_runs"), (51,))

    def test_batches_respect_limit(self):
        stmts = build_statements([ad(str(i)) for i in range(200)], None, None, "d", "t")
        for b in batches(stmts, 5_000):
            # a batch only exceeds the limit if it holds a single statement
            self.assertTrue(len(b.encode()) <= 5_000 or b.count(";") <= 2)
        self.assertIn("changes()", batches(stmts, 5_000)[-1])


if __name__ == "__main__":
    unittest.main()

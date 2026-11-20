-- Cloudflare D1 schema for berlin-gewerbe (SQLite dialect).
-- Applied idempotently by sync_d1.py; safe to re-run.

-- One row per Kleinanzeigen ad. `active` = seen in the most recent scrape.
CREATE TABLE IF NOT EXISTS listings (
  id              TEXT PRIMARY KEY,
  url             TEXT NOT NULL,
  title           TEXT NOT NULL,
  description     TEXT,
  image           TEXT,
  plz             TEXT,
  district        TEXT,
  lat             REAL,
  lon             REAL,
  price_raw       TEXT,
  price_eur       REAL,
  negotiable      INTEGER NOT NULL DEFAULT 0,
  price_kind      TEXT,            -- monthly | per_sqm | purchase | NULL
  area_sqm        REAL,
  area_source     TEXT,            -- listing | title | NULL
  eur_per_sqm     REAL,
  listing_type    TEXT,            -- rent | sale | virtual_office | other
  foot_traffic    INTEGER,         -- 0-100 OSM proxy score
  pedestrian_zone INTEGER NOT NULL DEFAULT 0,
  nearby_json     TEXT,            -- {"transit":12,"retail":15,...}
  zone_class      TEXT,            -- FNP zone class (W, MI, GE, MK, ...)
  zone_label      TEXT,
  first_seen      TEXT,            -- YYYY-MM-DD
  last_seen       TEXT,
  active          INTEGER NOT NULL DEFAULT 1,
  updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_listings_active   ON listings(active, listing_type);
CREATE INDEX IF NOT EXISTS idx_listings_district ON listings(district);
CREATE INDEX IF NOT EXISTS idx_listings_price    ON listings(price_eur);

-- One row per observed price change of an ad — price drops become queryable.
CREATE TABLE IF NOT EXISTS price_history (
  listing_id  TEXT NOT NULL REFERENCES listings(id),
  seen_on     TEXT NOT NULL,
  price_eur   REAL,
  price_raw   TEXT,
  PRIMARY KEY (listing_id, seen_on)
);

-- Business-use catalog (labels only; full matrix lives in business_uses.json).
CREATE TABLE IF NOT EXISTS business_uses (
  id     TEXT PRIMARY KEY,
  label  TEXT NOT NULL
);

-- Zoning suitability per ad and business use (from assess.py).
CREATE TABLE IF NOT EXISTS assessments (
  listing_id   TEXT NOT NULL REFERENCES listings(id),
  use_id       TEXT NOT NULL REFERENCES business_uses(id),
  status       TEXT NOT NULL,
  confidence   TEXT,
  reasons_json TEXT,
  PRIMARY KEY (listing_id, use_id)
);
CREATE INDEX IF NOT EXISTS idx_assess_use_status ON assessments(use_id, status);

CREATE TABLE IF NOT EXISTS scrape_runs (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  run_at      TEXT NOT NULL,
  n_active    INTEGER,
  n_new       INTEGER,
  n_gone      INTEGER
);

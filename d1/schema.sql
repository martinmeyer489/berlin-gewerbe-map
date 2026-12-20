-- Cloudflare D1 schema for berlin-gewerbe (SQLite dialect).
-- Applied idempotently by `store.py migrate`; safe to re-run. Additive only.
-- store.py also adds columns to `listings` (see ADDED_COLUMNS there): gone_on,
-- source, the full scraped record and the latest enriched record.

-- One row per ad, never deleted. An ad is online while `gone_on IS NULL`;
-- `active` is a legacy mirror of that, written by store.py only.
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

-- LEGACY (frozen since the history store): see observations / events instead.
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

-- LEGACY (frozen): 14 rows per ad exceed the free write quota on a daily refresh.
-- Use the view v_assessments, which reads listings.enriched_json.
CREATE TABLE IF NOT EXISTS assessments (
  listing_id   TEXT NOT NULL REFERENCES listings(id),
  use_id       TEXT NOT NULL REFERENCES business_uses(id),
  status       TEXT NOT NULL,
  confidence   TEXT,
  reasons_json TEXT,
  PRIMARY KEY (listing_id, use_id)
);
CREATE INDEX IF NOT EXISTS idx_assess_use_status ON assessments(use_id, status);

-- LEGACY (frozen): see runs.
CREATE TABLE IF NOT EXISTS scrape_runs (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  run_at      TEXT NOT NULL,
  n_active    INTEGER,
  n_new       INTEGER,
  n_gone      INTEGER
);

-- Extracted property, gastro-readiness & granular OSM proximity signals per listing.
CREATE TABLE IF NOT EXISTS listing_signals (
  listing_id           TEXT PRIMARY KEY REFERENCES listings(id),
  space_category       TEXT,            -- retail_gastro | office | industrial | other
  floor_hint           TEXT,            -- ground | upper_or_basement | unknown
  existing_gastro      INTEGER NOT NULL DEFAULT 0,
  no_gastro            INTEGER NOT NULL DEFAULT 0,
  has_exhaust          INTEGER NOT NULL DEFAULT 0,
  has_terrace          INTEGER NOT NULL DEFAULT 0,
  has_shopfront        INTEGER NOT NULL DEFAULT 0,
  has_ablose           INTEGER NOT NULL DEFAULT 0,
  days_on_market       INTEGER NOT NULL DEFAULT 0,
  rail_stations_500m   INTEGER,
  nearest_rail_m       INTEGER,
  cafes_150m           INTEGER,
  cafes_400m           INTEGER,
  bakeries_400m        INTEGER,
  nearest_cafe_m       INTEGER,
  supermarkets_400m    INTEGER,
  unis_colleges_600m   INTEGER,
  nearest_pedestrian_m INTEGER
);
CREATE INDEX IF NOT EXISTS idx_signals_cat ON listing_signals(space_category, floor_hint, existing_gastro);

-- Structured café rent decision scores & economic break-even orientation per listing.
CREATE TABLE IF NOT EXISTS cafe_evaluations (
  listing_id                TEXT PRIMARY KEY REFERENCES listings(id),
  score                     INTEGER NOT NULL,
  verdict                   TEXT NOT NULL,  -- recommended | worth_checking | challenging | unsuitable
  demand_score              INTEGER,
  competition_score         INTEGER,
  space_score               INTEGER,
  economics_score           INTEGER,
  zoning_score              INTEGER,
  eps_vs_district_pct       REAL,
  daily_rent_eur            REAL,
  coffees_per_day_breakeven INTEGER,
  competition_density       TEXT,
  pros_json                 TEXT,
  risks_json                TEXT,
  questions_json            TEXT,
  updated_at                TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cafe_eval_verdict ON cafe_evaluations(verdict, score DESC);

-- District-level market benchmarks across active rental listings.
CREATE TABLE IF NOT EXISTS district_benchmarks (
  district            TEXT PRIMARY KEY,
  listing_count       INTEGER NOT NULL,
  retail_count        INTEGER NOT NULL,
  median_rent_eur     REAL,
  median_eps          REAL,
  p25_eps             REAL,
  p75_eps             REAL,
  median_area_sqm     REAL,
  median_foot_traffic REAL,
  median_cafes_400m   REAL,
  updated_at          TEXT NOT NULL
);

-- Berlin's 542 official LOR Planungsräume (Kieze) with socio-economic & vibe profiles.
CREATE TABLE IF NOT EXISTS kiez_profiles (
  plr_id             TEXT PRIMARY KEY,
  name               TEXT NOT NULL,
  district           TEXT,
  population         INTEGER,
  density_per_km2    INTEGER,
  purchasing_power   TEXT,
  trend              TEXT,
  brw_eur_sqm        INTEGER,
  center_name        TEXT,
  vibe_id            TEXT,
  vibe_label         TEXT,
  cafes_count        INTEGER,
  fitness_count      INTEGER,
  active_listings    INTEGER,
  opportunity_json   TEXT,
  updated_at         TEXT NOT NULL
);

-- LEGACY (frozen): use the view v_founder_evaluations.
CREATE TABLE IF NOT EXISTS founder_evaluations (
  listing_id         TEXT NOT NULL REFERENCES listings(id),
  use_id             TEXT NOT NULL REFERENCES business_uses(id),
  score              INTEGER NOT NULL,
  verdict            TEXT NOT NULL,
  neighborhood_score INTEGER,
  style_fit_score    INTEGER,
  competition_score  INTEGER,
  capability_score   INTEGER,
  breakeven_units    INTEGER,
  kiez_plr_id        TEXT,
  alkis_building_fn  TEXT,
  brw_eur_sqm        INTEGER,
  updated_at         TEXT NOT NULL,
  PRIMARY KEY (listing_id, use_id)
);
CREATE INDEX IF NOT EXISTS idx_founder_eval_use ON founder_evaluations(use_id, verdict, score DESC);

-- ===================================================================== history

-- One row per source and crawl.
CREATE TABLE IF NOT EXISTS runs (
  run_id         TEXT PRIMARY KEY,   -- "<source>:<started_at>"
  source         TEXT NOT NULL,
  started_at     TEXT NOT NULL,      -- local time, so substr(1,10) is the run's day
  finished_at    TEXT,
  status         TEXT NOT NULL,      -- running | ok | partial | suspect | failed
  n_seen         INTEGER,
  n_new          INTEGER,
  n_gone         INTEGER,
  n_changed      INTEGER,
  baseline       REAL,               -- expected n_seen used by the 60 % guard
  baseline_reset INTEGER NOT NULL DEFAULT 0,  -- 1 = a lower level was accepted here
  error          TEXT,               -- reason or note
  origin         TEXT NOT NULL DEFAULT 'scrape'   -- scrape | backfill
);

-- The advertised facts, one row only when they changed.
CREATE TABLE IF NOT EXISTS observations (
  listing_id      TEXT NOT NULL,
  seen_on         TEXT NOT NULL,
  content_hash    TEXT NOT NULL,
  run_id          TEXT,
  price_eur       REAL,
  price_raw       TEXT,
  price_kind      TEXT,
  area_sqm        REAL,
  eur_per_sqm     REAL,
  negotiable      INTEGER,
  nebenkosten_raw TEXT,
  provision_raw   TEXT,
  title           TEXT,
  description     TEXT,
  PRIMARY KEY (listing_id, seen_on, content_hash)
) WITHOUT ROWID;

-- old/new are '' when not applicable, so the key also deduplicates re-runs.
CREATE TABLE IF NOT EXISTS events (
  listing_id  TEXT NOT NULL,
  on_date     TEXT NOT NULL,
  kind        TEXT NOT NULL,   -- new | price_drop | price_rise | gone | relisted | edited
  old         TEXT NOT NULL DEFAULT '',
  new         TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (listing_id, on_date, kind, old, new)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_events_date ON events(on_date, kind);

-- A physical unit, across sources and over time.
CREATE TABLE IF NOT EXISTS properties (
  property_id  TEXT PRIMARY KEY,   -- "p_<id of the first ad>"
  lat          REAL,
  lon          REAL,
  address      TEXT,
  area_sqm     REAL,
  first_seen   TEXT
);
CREATE TABLE IF NOT EXISTS listing_property (
  listing_id   TEXT PRIMARY KEY,
  property_id  TEXT NOT NULL
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_listing_property ON listing_property(property_id);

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

-- Universal 4-pillar Founder Scorecard per (listing, use_id) across all business types.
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

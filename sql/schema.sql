-- PostgreSQL 15+. Run inside a transaction as the private data owner.
CREATE SCHEMA IF NOT EXISTS sea;
REVOKE ALL ON SCHEMA sea FROM PUBLIC;

CREATE TABLE IF NOT EXISTS sea.catalog (
    sha256 text PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    local_path text NOT NULL CHECK (local_path <> ''),
    size_bytes bigint NOT NULL CHECK (size_bytes >= 0),
    format text NOT NULL,
    category text NOT NULL,
    region text NOT NULL,
    topic text NOT NULL,
    year_label text NOT NULL,
    source_path text,
    source_title text,
    source_urls text,
    source_review text,
    object_key text UNIQUE NOT NULL
        CHECK (object_key = 'raw/' || left(sha256, 2) || '/' || sha256)
);
CREATE INDEX IF NOT EXISTS catalog_lookup ON sea.catalog (region, category, topic);

-- A planned object_key alone never proves that an object has been stored.
CREATE TABLE IF NOT EXISTS sea.verified_object (
    sha256 text PRIMARY KEY REFERENCES sea.catalog (sha256),
    bucket text NOT NULL CHECK (btrim(bucket) <> ''),
    verified_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS sea.treatment (
    sha256 text NOT NULL REFERENCES sea.catalog (sha256),
    source_record text NOT NULL CHECK (btrim(source_record) <> ''),
    country text NOT NULL CHECK (country IN
        ('BRN','KHM','IDN','LAO','MYS','MMR','PHL','SGP','THA','VNM')),
    year integer NOT NULL CHECK (year BETWEEN 1900 AND 2100),
    material text NOT NULL CHECK (btrim(material) <> ''),
    technology text NOT NULL CHECK (technology IN ('landfill','sanitary_landfill',
        'incineration','open_burning','recycling','composting','anaerobic_digestion','other')),
    basis text NOT NULL CHECK (basis IN ('generated','collected','treated')),
    amount_t numeric NOT NULL,
    total_t numeric NOT NULL,
    evidence text NOT NULL CHECK (evidence IN ('reported','measured')),
    CHECK (total_t > 0 AND total_t < 'Infinity'::numeric AND amount_t BETWEEN 0 AND total_t),
    PRIMARY KEY (sha256, source_record, country, year, material, technology, basis)
);
CREATE INDEX IF NOT EXISTS treatment_lookup ON sea.treatment (country, year, material, basis);

CREATE OR REPLACE VIEW sea.treatment_shares AS
SELECT t.*, amount_t / total_t AS share
FROM sea.treatment t;

-- Separate origins remain separate until a research version is selected.
CREATE TABLE IF NOT EXISTS sea.trade (
    sha256 text NOT NULL REFERENCES sea.catalog (sha256),
    source_record text NOT NULL,
    year integer NOT NULL CHECK (year BETWEEN 1900 AND 2100),
    reporter text NOT NULL CHECK (reporter ~ '^[A-Z]{3}$'),
    partner text NOT NULL CHECK (partner ~ '^[A-Z]{3}$'),
    flow text NOT NULL CHECK (flow IN ('import','export')),
    hs text NOT NULL CHECK (hs ~ '^3915([0-9]{2})?$'),
    net_kg numeric NOT NULL CHECK (net_kg >= 0 AND net_kg < 'Infinity'::numeric),
    PRIMARY KEY (sha256, source_record, year, reporter, partner, flow, hs)
);

CREATE TABLE IF NOT EXISTS sea.facility (
    sha256 text NOT NULL REFERENCES sea.catalog (sha256),
    source_record text NOT NULL,
    facility_id text NOT NULL,
    country text NOT NULL CHECK (country ~ '^[A-Z]{3}$'),
    year integer NOT NULL CHECK (year BETWEEN 1900 AND 2100),
    technology text NOT NULL,
    capacity_t_day numeric CHECK (capacity_t_day >= 0 AND capacity_t_day < 'Infinity'::numeric),
    actual_t_year numeric CHECK (actual_t_year >= 0 AND actual_t_year < 'Infinity'::numeric),
    PRIMARY KEY (sha256, source_record, facility_id, year, technology)
);

-- Published model shares have no reported tonnage. They never enter treatment.
CREATE TABLE IF NOT EXISTS sea.treatment_estimate (
    sha256 text NOT NULL REFERENCES sea.catalog (sha256),
    source_record text NOT NULL CHECK (source_record <> ''),
    country text NOT NULL CHECK (country IN
       ('BRN','KHM','IDN','LAO','MYS','MMR','PHL','SGP','THA','VNM')),
    year integer NOT NULL CHECK (year BETWEEN 1900 AND 2100),
    material text NOT NULL CHECK (material='msw'),
    technology text NOT NULL CHECK (technology IN ('open_dump','controlled_landfill',
        'sanitary_landfill','open_burning','incineration','composting','recycling')),
    basis text NOT NULL CHECK (basis='generated'),
    model text NOT NULL CHECK (model <> ''),
    share numeric NOT NULL CHECK (share BETWEEN 0 AND 1),
    PRIMARY KEY (sha256,country,year,material,technology,basis,model),
    UNIQUE (sha256,source_record)
);

-- Preserve the Comtrade flags independently. Null means not supplied on legacy rows.
ALTER TABLE sea.trade ADD COLUMN IF NOT EXISTS classification text;
ALTER TABLE sea.trade ADD COLUMN IF NOT EXISTS net_estimated boolean;
ALTER TABLE sea.trade ADD COLUMN IF NOT EXISTS is_reported boolean;
ALTER TABLE sea.trade ADD COLUMN IF NOT EXISTS is_aggregate boolean;
CREATE UNIQUE INDEX IF NOT EXISTS trade_source_key ON sea.trade
 (sha256,year,reporter,partner,flow,hs) WHERE classification IS NOT NULL;
CREATE OR REPLACE VIEW sea.trade_import_hs6 AS
SELECT sha256, source_record, year, reporter AS importer, partner AS origin_partner,
       hs, classification, net_kg, net_kg / 1000 AS net_t, net_estimated, is_reported, is_aggregate
  FROM sea.trade WHERE flow='import' AND length(hs)=6 AND classification IS NOT NULL;

-- Normalize a facility report without claiming that a row is a unique physical site.
CREATE TABLE IF NOT EXISTS sea.facility_report (
    sha256 text NOT NULL REFERENCES sea.catalog(sha256),
    source_record text NOT NULL,
    country text NOT NULL CHECK (country ~ '^[A-Z]{3}$'),
    year integer NOT NULL CHECK (year BETWEEN 1900 AND 2100),
    period_code text NOT NULL,
    province text NOT NULL,
    district text NOT NULL,
    site_name text NOT NULL,
    technology text CHECK (technology IN ('open_dump','controlled_landfill','sanitary_landfill')),
    latitude numeric CHECK (latitude BETWEEN -90 AND 90),
    longitude numeric CHECK (longitude BETWEEN -180 AND 180),
    status_code text NOT NULL,
    review_flags text NOT NULL,
    CHECK ((latitude IS NULL) = (longitude IS NULL)),
    PRIMARY KEY (sha256,source_record)
);

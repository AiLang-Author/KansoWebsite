-- sql/025_analytics.sql
-- Privacy-respecting, cookie-free daily engagement counters.
-- Stores no raw IP addresses and no cross-day identifiers.

CREATE TABLE IF NOT EXISTS site_daily_hits (
    day       DATE NOT NULL,
    path      VARCHAR(128) NOT NULL,
    hits      BIGINT NOT NULL DEFAULT 0,
    bot_hits  BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (day, path)
);

ALTER TABLE site_daily_hits
    ADD COLUMN IF NOT EXISTS app_client_hits BIGINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS scraper_hits    BIGINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS bytes_sent      BIGINT NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS site_daily_uniques (
    day           DATE NOT NULL,
    visitor_hash  CHAR(16) NOT NULL,
    PRIMARY KEY (day, visitor_hash)
);

CREATE TABLE IF NOT EXISTS site_daily_installs (
    day           DATE NOT NULL,
    install_hash  CHAR(16) NOT NULL,
    PRIMARY KEY (day, install_hash)
);

CREATE TABLE IF NOT EXISTS site_daily_referrers (
    day     DATE NOT NULL,
    domain  VARCHAR(128) NOT NULL,
    hits    BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (day, domain)
);

CREATE TABLE IF NOT EXISTS site_hourly_hits (
    day           DATE NOT NULL,
    hour          SMALLINT NOT NULL,
    browser_hits  BIGINT NOT NULL DEFAULT 0,
    app_hits      BIGINT NOT NULL DEFAULT 0,
    bot_hits      BIGINT NOT NULL DEFAULT 0,
    scraper_hits  BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (day, hour)
);

CREATE INDEX IF NOT EXISTS idx_site_daily_hits_day
    ON site_daily_hits (day DESC);

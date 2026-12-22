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

CREATE TABLE IF NOT EXISTS site_daily_uniques (
    day           DATE NOT NULL,
    visitor_hash  CHAR(16) NOT NULL,
    PRIMARY KEY (day, visitor_hash)
);

CREATE INDEX IF NOT EXISTS idx_site_daily_hits_day
    ON site_daily_hits (day DESC);

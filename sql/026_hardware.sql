-- sql/026_hardware.sql
-- KansoOS Booted Hardware Compatibility & Testing Database

CREATE TABLE IF NOT EXISTS hardware_reports (
    report_id       SERIAL PRIMARY KEY,
    user_id         INTEGER REFERENCES repo_users(user_id) ON DELETE SET NULL,
    category        VARCHAR(48) NOT NULL,
    brand           VARCHAR(80) NOT NULL,
    model           VARCHAR(160) NOT NULL,
    device_id       VARCHAR(64) NOT NULL DEFAULT '',
    status          VARCHAR(16) NOT NULL CHECK (status IN ('works', 'partial', 'broken')),
    os_version      VARCHAR(64) NOT NULL DEFAULT '2026.4-RC1',
    kernel_version  VARCHAR(64) NOT NULL DEFAULT '',
    linked_issue    INTEGER,
    notes           TEXT NOT NULL DEFAULT '',
    official_verified BOOLEAN NOT NULL DEFAULT FALSE,
    verify_count    INTEGER NOT NULL DEFAULT 1,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS hardware_verifications (
    report_id   INTEGER NOT NULL REFERENCES hardware_reports(report_id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL REFERENCES repo_users(user_id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (report_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_hardware_cat_status
    ON hardware_reports (category, status, brand, model);

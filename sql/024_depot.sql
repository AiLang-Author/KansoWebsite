-- 024_depot.sql
-- Kanso Depot package repository & OS version compatibility registry.
-- Safe to re-run (idempotent).

CREATE TABLE IF NOT EXISTS depot_releases (
    os_version  VARCHAR(32) PRIMARY KEY,
    abi_tag     VARCHAR(32) NOT NULL DEFAULT 'kanso-1',
    status      VARCHAR(24) NOT NULL DEFAULT 'active',
    latest_os   VARCHAR(32) NOT NULL DEFAULT '2026.4',
    notes       TEXT NOT NULL DEFAULT '',
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT depot_release_status_chk CHECK (status IN ('active', 'update_available', 'eol'))
);

INSERT INTO depot_releases (os_version, abi_tag, status, latest_os, notes)
VALUES ('2026.4', 'kanso-1', 'active', '2026.4', 'KansoOS 2026.4 x86_64 signed .kpac package channel.')
ON CONFLICT (os_version) DO NOTHING;

CREATE TABLE IF NOT EXISTS depot_packages (
    pkg_id       SERIAL PRIMARY KEY,
    name         VARCHAR(128) NOT NULL,
    version      VARCHAR(64) NOT NULL,
    os_version   VARCHAR(32) NOT NULL REFERENCES depot_releases(os_version) ON DELETE CASCADE,
    arch         VARCHAR(32) NOT NULL DEFAULT 'x86_64',
    category     VARCHAR(64) NOT NULL DEFAULT 'Applications',
    summary      VARCHAR(300) NOT NULL DEFAULT '',
    description  TEXT NOT NULL DEFAULT '',
    filename     VARCHAR(255) NOT NULL,
    size_bytes   BIGINT NOT NULL DEFAULT 0,
    sha256       CHAR(64) NOT NULL,
    depends      JSONB NOT NULL DEFAULT '[]'::jsonb,
    signature    TEXT NOT NULL DEFAULT '',
    origin_url   TEXT NOT NULL DEFAULT '',
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT depot_pkg_unique UNIQUE (name, os_version, arch)
);

ALTER TABLE depot_packages
    ADD COLUMN IF NOT EXISTS origin_url TEXT NOT NULL DEFAULT '';

ALTER TABLE depot_packages
    ADD COLUMN IF NOT EXISTS provides  JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS requires  JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS conflicts JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS replaces  JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE INDEX IF NOT EXISTS idx_depot_pkg_channel
    ON depot_packages (os_version, arch, category, name);

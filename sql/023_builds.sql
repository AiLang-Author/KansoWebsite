-- 023_builds.sql
-- Lightweight build-bot and AI PR-test-bot job queue & worker registry.
-- Safe to re-run (idempotent).

CREATE TABLE IF NOT EXISTS build_workers (
    worker_id    SERIAL PRIMARY KEY,
    name         VARCHAR(100) NOT NULL UNIQUE,
    token_sha256 VARCHAR(64) NOT NULL UNIQUE,
    capabilities TEXT NOT NULL DEFAULT 'build',
    is_active    BOOLEAN NOT NULL DEFAULT TRUE,
    last_seen_at TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS build_jobs (
    job_id       SERIAL PRIMARY KEY,
    repo_id      INTEGER NOT NULL REFERENCES repo_repositories(repo_id) ON DELETE CASCADE,
    job_type     VARCHAR(32) NOT NULL DEFAULT 'build',
    ref_label    VARCHAR(200) NOT NULL,
    commit_hash  VARCHAR(64),
    staging_id   INTEGER REFERENCES repo_staging(staging_id) ON DELETE SET NULL,
    status       VARCHAR(24) NOT NULL DEFAULT 'queued',
    worker_id    INTEGER REFERENCES build_workers(worker_id) ON DELETE SET NULL,
    summary      TEXT NOT NULL DEFAULT '',
    log_text     TEXT NOT NULL DEFAULT '',
    created_by   INTEGER REFERENCES repo_users(user_id) ON DELETE SET NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at   TIMESTAMPTZ,
    finished_at  TIMESTAMPTZ,
    CONSTRAINT build_job_type_check CHECK (job_type IN ('build', 'test', 'pr_ai_review')),
    CONSTRAINT build_job_status_check CHECK (status IN ('queued', 'running', 'passed', 'failed', 'canceled'))
);

CREATE INDEX IF NOT EXISTS idx_build_jobs_status_created
    ON build_jobs (status, created_at ASC);

CREATE INDEX IF NOT EXISTS idx_build_jobs_repo_created
    ON build_jobs (repo_id, created_at DESC);

# kansovcs/core/builds.py
# Build-bot and future AI PR-test-bot job queue.
# MIT License

from __future__ import annotations

import hashlib
import secrets
from typing import Optional

from . import db, repo as repo_mod, tracker as tk

JOB_TYPES = ("build", "test", "pr_ai_review")
JOB_STATUSES = ("queued", "running", "passed", "failed", "canceled")
MAX_LOG_BYTES = 512_000


class BuildError(ValueError):
    pass


class BuildDenied(PermissionError):
    pass


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_worker(conn, name: str, capabilities: str = "build,test") -> tuple[int, str]:
    clean_name = (name or "").strip()
    if not clean_name or len(clean_name) > 100:
        raise BuildError("Worker name must be 1..100 characters.")
    raw_token = "kb_" + secrets.token_urlsafe(32)
    wid = db.query_scalar(conn, """
        INSERT INTO build_workers (name, token_sha256, capabilities)
        VALUES (%s, %s, %s)
        RETURNING worker_id
    """, (clean_name, _hash_token(raw_token), (capabilities or "build").strip()[:200]))
    conn.commit()
    return wid, raw_token


def list_workers(conn) -> list[dict]:
    return db.query(conn, """
        SELECT worker_id, name, capabilities, is_active, last_seen_at, created_at
          FROM build_workers
         ORDER BY created_at DESC
    """)


def authenticate_worker(conn, token: Optional[str]) -> Optional[dict]:
    if not token:
        return None
    w = db.query_one(conn, """
        SELECT * FROM build_workers
         WHERE token_sha256 = %s AND is_active = TRUE
    """, (_hash_token(token.strip()),))
    if w:
        db.execute(conn, "UPDATE build_workers SET last_seen_at = NOW() WHERE worker_id = %s", (w["worker_id"],))
    return w


def enqueue_job(
    conn,
    user: Optional[dict],
    repo_name: str,
    job_type: str = "build",
    ref_label: str = "main",
    commit_hash: Optional[str] = None,
    staging_id: Optional[int] = None,
) -> int:
    if not user:
        raise BuildDenied("Log in to queue build jobs.")
    r = repo_mod.get_repo(conn, repo_name.strip())
    if not r or not tk.can_view(conn, r, user):
        raise BuildError("Repository not found.")
    if not tk.can_triage(conn, r, user):
        raise BuildDenied("You do not have write/maintainer access to queue builds.")
    if job_type not in JOB_TYPES:
        raise BuildError(f"Unsupported job_type '{job_type}'.")
    clean_ref = (ref_label or "").strip()[:200]
    if not clean_ref:
        raise BuildError("ref_label is required.")

    job_id = db.query_scalar(conn, """
        INSERT INTO build_jobs
            (repo_id, job_type, ref_label, commit_hash, staging_id, status, created_by)
        VALUES (%s, %s, %s, %s, %s, 'queued', %s)
        RETURNING job_id
    """, (r["repo_id"], job_type, clean_ref, (commit_hash or "").strip()[:64] or None, staging_id, user["user_id"]))
    conn.commit()
    return job_id


def claim_next_job(conn, worker: dict, job_type: Optional[str] = None) -> Optional[dict]:
    if not worker:
        raise BuildDenied("Invalid worker token.")
    type_filter = ""
    params: list = []
    if job_type:
        if job_type not in JOB_TYPES:
            raise BuildError("Invalid job_type filter.")
        type_filter = "AND j.job_type = %s"
        params.append(job_type)

    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT j.job_id
              FROM build_jobs j
             WHERE j.status = 'queued' {type_filter}
             ORDER BY j.created_at ASC, j.job_id ASC
             FOR UPDATE SKIP LOCKED
             LIMIT 1
        """, tuple(params))
        row = cur.fetchone()
        if not row:
            conn.commit()
            return None
        job_id = row[0]
        cur.execute("""
            UPDATE build_jobs
               SET status = 'running',
                   worker_id = %s,
                   started_at = NOW()
             WHERE job_id = %s
        """, (worker["worker_id"], job_id))
    conn.commit()
    return get_job(conn, job_id)


def finish_job(
    conn,
    worker: dict,
    job_id: int,
    status: str,
    summary: str = "",
    log_text: str = "",
) -> dict:
    if not worker:
        raise BuildDenied("Invalid worker token.")
    if status not in ("passed", "failed", "canceled"):
        raise BuildError("Final status must be passed, failed, or canceled.")
    job = get_job(conn, job_id)
    if not job:
        raise BuildError("Build job not found.")
    if job["worker_id"] != worker["worker_id"]:
        raise BuildDenied("This job is assigned to a different worker.")
    trimmed_log = (log_text or "")[-MAX_LOG_BYTES:]
    db.execute(conn, """
        UPDATE build_jobs
           SET status = %s,
               summary = %s,
               log_text = %s,
               finished_at = NOW()
         WHERE job_id = %s
    """, (status, (summary or "")[:1000], trimmed_log, job_id))
    return get_job(conn, job_id)


def list_jobs(conn, user: Optional[dict] = None, repo_name: str = "", status: str = "", limit: int = 50) -> list[dict]:
    where = []
    params: list = []
    if repo_name:
        where.append("r.name = %s")
        params.append(repo_name)
    if status and status in JOB_STATUSES:
        where.append("j.status = %s")
        params.append(status)
    if not user or user.get("role") not in ("zeus", "olympian"):
        if user:
            where.append("(r.visibility = 'public' OR r.owner_id = %s)")
            params.append(user["user_id"])
        else:
            where.append("r.visibility = 'public'")
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    params.append(limit)
    return db.query(conn, f"""
        SELECT j.*,
               r.name AS repo_name,
               r.visibility AS repo_visibility,
               w.name AS worker_name,
               u.username AS creator_name
          FROM build_jobs j
          JOIN repo_repositories r ON r.repo_id = j.repo_id
          LEFT JOIN build_workers w ON w.worker_id = j.worker_id
          LEFT JOIN repo_users u ON u.user_id = j.created_by
         {clause}
         ORDER BY j.created_at DESC, j.job_id DESC
         LIMIT %s
    """, tuple(params))


def get_job(conn, job_id: int) -> Optional[dict]:
    return db.query_one(conn, """
        SELECT j.*,
               r.name AS repo_name,
               r.visibility AS repo_visibility,
               w.name AS worker_name,
               u.username AS creator_name
          FROM build_jobs j
          JOIN repo_repositories r ON r.repo_id = j.repo_id
          LEFT JOIN build_workers w ON w.worker_id = j.worker_id
          LEFT JOIN repo_users u ON u.user_id = j.created_by
         WHERE j.job_id = %s
    """, (job_id,))

# kansovcs/web/builds.py
# Build-bot & future AI PR-test-bot web UI and worker JSON API.
# MIT License

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from ..core import builds as bm, db, repo as repo_mod, tracker as tk

router = APIRouter()


def _app():
    from . import app as app_mod
    return app_mod


def get_db():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except bm.BuildDenied as e:
        raise HTTPException(403, str(e))
    except bm.BuildError as e:
        raise HTTPException(400, str(e))


def _require_worker(conn, authorization: Optional[str]) -> dict:
    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    w = bm.authenticate_worker(conn, token)
    if not w:
        raise HTTPException(401, "Invalid or missing worker bearer token.")
    return w


class ClaimRequest(BaseModel):
    job_type: Optional[str] = None


class ReportRequest(BaseModel):
    status: str
    summary: str = ""
    log_text: str = ""


@router.get("/builds", response_class=HTMLResponse)
def builds_page(request: Request, repo: str = "", status: str = "", conn=Depends(get_db)):
    user = _app().get_current_user(request, conn)
    jobs = bm.list_jobs(conn, user=user, repo_name=repo.strip(), status=status.strip(), limit=60)
    repos = repo_mod.list_repos(conn, user["user_id"]) if user else []
    workers = bm.list_workers(conn) if user and user["role"] == "zeus" else []
    return _app().templates.TemplateResponse(request, "builds_list.html", {
        "user": user,
        "jobs": jobs,
        "repos": repos,
        "workers": workers,
        "JOB_TYPES": bm.JOB_TYPES,
        "JOB_STATUSES": bm.JOB_STATUSES,
        "filter_repo": repo.strip(),
        "filter_status": status.strip(),
        "new_worker_token": request.query_params.get("token", ""),
    })


@router.get("/builds/{job_id}", response_class=HTMLResponse)
def build_detail_page(job_id: int, request: Request, conn=Depends(get_db)):
    user = _app().get_current_user(request, conn)
    job = bm.get_job(conn, job_id)
    if not job:
        raise HTTPException(404, "Build job not found.")
    r = repo_mod.get_repo(conn, job["repo_name"])
    if not r or not tk.can_view(conn, r, user):
        raise HTTPException(404, "Build job not found.")
    return _app().templates.TemplateResponse(request, "build_detail.html", {
        "user": user,
        "job": job,
    })


@router.post("/builds/enqueue")
def builds_enqueue_form(
    request: Request,
    repo_name: str = Form(...),
    job_type: str = Form("build"),
    ref_label: str = Form("main"),
    commit_hash: str = Form(""),
    conn=Depends(get_db),
):
    user = _app().get_current_user(request, conn)
    if not user:
        raise HTTPException(401, "Log in first.")
    job_id = _guard(bm.enqueue_job, conn, user, repo_name, job_type, ref_label, commit_hash or None)
    return RedirectResponse(f"/builds/{job_id}", status_code=303)


@router.post("/builds/workers")
def builds_create_worker(
    request: Request,
    name: str = Form(...),
    capabilities: str = Form("build,test"),
    conn=Depends(get_db),
):
    user = _app().get_current_user(request, conn)
    if not user or user["role"] != "zeus":
        raise HTTPException(403, "Only Zeus can register build workers.")
    _wid, raw_token = _guard(bm.create_worker, conn, name, capabilities)
    return _app().templates.TemplateResponse(request, "builds_list.html", {
        "user": user,
        "jobs": bm.list_jobs(conn, user=user, limit=60),
        "repos": repo_mod.list_repos(conn, user["user_id"]),
        "workers": bm.list_workers(conn),
        "JOB_TYPES": bm.JOB_TYPES,
        "JOB_STATUSES": bm.JOB_STATUSES,
        "filter_repo": "",
        "filter_status": "",
        "new_worker_token": raw_token,
        "new_worker_name": name,
    })


@router.post("/api/builds/claim")
def api_builds_claim(
    body: ClaimRequest = ClaimRequest(),
    authorization: Optional[str] = Header(None),
    conn=Depends(get_db),
):
    worker = _require_worker(conn, authorization)
    job = _guard(bm.claim_next_job, conn, worker, body.job_type)
    if not job:
        return JSONResponse({"job": None})
    return JSONResponse({
        "job": {
            "job_id": job["job_id"],
            "repo_name": job["repo_name"],
            "job_type": job["job_type"],
            "ref_label": job["ref_label"],
            "commit_hash": job["commit_hash"],
            "staging_id": job["staging_id"],
            "status": job["status"],
        }
    })


@router.post("/api/builds/{job_id}/report")
def api_builds_report(
    job_id: int,
    body: ReportRequest,
    authorization: Optional[str] = Header(None),
    conn=Depends(get_db),
):
    worker = _require_worker(conn, authorization)
    job = _guard(bm.finish_job, conn, worker, job_id, body.status, body.summary, body.log_text)
    return JSONResponse({
        "job_id": job["job_id"],
        "status": job["status"],
        "summary": job["summary"],
    })

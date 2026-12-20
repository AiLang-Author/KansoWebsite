# kansovcs/web/forum.py
# Lightweight community forum routes with Kanso VCS ticket sidechaining.
# MIT License

from __future__ import annotations

import os
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from ..core import db, forum as fm, objects as obj_store, repo as repo_mod, tracker as tk

router = APIRouter()


def _app():
    from . import app as app_mod
    return app_mod


def _objects_dir() -> str:
    return os.environ.get(
        "KANSOVCS_OBJECTS_DIR",
        os.path.join(os.path.dirname(__file__), "..", "..", "objects"),
    )


def get_db():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def _guard(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except fm.ForumDenied as e:
        raise HTTPException(403, str(e))
    except fm.ForumError as e:
        raise HTTPException(400, str(e))


def _visible_public_repos(conn, user: Optional[dict]) -> list[dict]:
    if user:
        return repo_mod.list_repos(conn, user["user_id"])
    return db.query(conn, "SELECT * FROM repo_repositories WHERE visibility = 'public' ORDER BY name ASC")


@router.get("/forum", response_class=HTMLResponse)
def forum_index(request: Request, cat: str = "", q: str = "", linked: int = 0, conn=Depends(get_db)):
    user = _app().get_current_user(request, conn)
    categories = fm.list_categories(conn)
    threads = fm.list_threads(
        conn,
        category_slug=cat.strip(),
        q=q.strip(),
        linked_only=bool(linked),
        limit=60,
    )
    active_cat_obj = next((c for c in categories if c["slug"] == cat.strip()), None)
    total_threads = sum(c["thread_count"] for c in categories)
    return _app().templates.TemplateResponse(request, "forum_list.html", {
        "user": user,
        "categories": categories,
        "threads": threads,
        "active_cat": cat.strip(),
        "active_cat_obj": active_cat_obj,
        "total_threads": total_threads,
        "linked_only": bool(linked),
        "q": q.strip(),
    })


@router.get("/forum/new", response_class=HTMLResponse)
def forum_new_page(request: Request, cat: str = "general", conn=Depends(get_db)):
    user = _app().get_current_user(request, conn)
    if not user:
        return RedirectResponse("/login", status_code=302)
    categories = fm.list_categories(conn)
    repos = _visible_public_repos(conn, user)
    return _app().templates.TemplateResponse(request, "forum_new.html", {
        "user": user,
        "categories": categories,
        "repos": repos,
        "selected_cat": cat,
    })


@router.post("/forum/new")
async def forum_create(
    request: Request,
    category: str = Form("general"),
    title: str = Form(...),
    body: str = Form(...),
    linked_repo: str = Form(""),
    linked_issue: str = Form(""),
    attachment: Optional[UploadFile] = File(None),
    conn=Depends(get_db),
):
    user = _app().get_current_user(request, conn)
    if not user:
        raise HTTPException(401, "Log in first.")
    issue_num = None
    if linked_issue.strip():
        try:
            issue_num = int(linked_issue.strip().lstrip("#"))
        except ValueError:
            raise HTTPException(400, "Linked ticket number must be an integer.")
    thread_id = _guard(
        fm.create_thread,
        conn, user, category, title, body,
        linked_repo_name=linked_repo,
        linked_issue_number=issue_num,
    )
    if attachment and attachment.filename:
        raw = await attachment.read(fm.MAX_ATTACHMENT_BYTES + 1)
        if raw:
            _guard(
                fm.add_attachment,
                conn, user, thread_id, attachment.filename, raw,
                attachment.content_type or "application/octet-stream",
                _objects_dir(),
            )
    return RedirectResponse(f"/forum/t/{thread_id}", status_code=303)


@router.get("/forum/t/{thread_id}", response_class=HTMLResponse)
def forum_thread_page(thread_id: int, request: Request, conn=Depends(get_db)):
    user = _app().get_current_user(request, conn)
    t = fm.get_thread(conn, thread_id)
    if not t:
        raise HTTPException(404, "Thread not found.")
    # Do not leak private linked repo metadata to users who can't view it
    if t.get("linked_repo_visibility") == "private":
        linked_r = repo_mod.get_repo(conn, t["linked_repo_name"]) if t.get("linked_repo_name") else None
        if not user or not linked_r or not tk.can_view(conn, linked_r, user):
            t["linked_repo_name"] = None
            t["linked_issue_number"] = None
            t["linked_issue_status"] = None
            t["linked_issue_title"] = None
    posts = fm.list_posts(conn, thread_id)
    attachments = fm.list_attachments(conn, thread_id)
    repos = _visible_public_repos(conn, user) if user else []
    return _app().templates.TemplateResponse(request, "forum_thread.html", {
        "user": user,
        "thread": t,
        "posts": posts,
        "attachments": attachments,
        "repos": repos,
        "render_forum_text": lambda txt: fm.render_forum_text(txt, t.get("linked_repo_name")),
    })


@router.post("/forum/t/{thread_id}/reply")
async def forum_reply(
    thread_id: int,
    request: Request,
    body: str = Form(...),
    attachment: Optional[UploadFile] = File(None),
    conn=Depends(get_db),
):
    user = _app().get_current_user(request, conn)
    if not user:
        raise HTTPException(401, "Log in first.")
    post_id = _guard(fm.add_post, conn, user, thread_id, body)
    if attachment and attachment.filename:
        raw = await attachment.read(fm.MAX_ATTACHMENT_BYTES + 1)
        if raw:
            _guard(
                fm.add_attachment,
                conn, user, thread_id, attachment.filename, raw,
                attachment.content_type or "application/octet-stream",
                _objects_dir(),
                post_id=post_id,
            )
    return RedirectResponse(f"/forum/t/{thread_id}", status_code=303)


@router.post("/forum/t/{thread_id}/attach")
async def forum_attach(
    thread_id: int,
    request: Request,
    file: UploadFile = File(...),
    conn=Depends(get_db),
):
    user = _app().get_current_user(request, conn)
    if not user:
        raise HTTPException(401, "Log in first.")
    raw = await file.read(fm.MAX_ATTACHMENT_BYTES + 1)
    _guard(
        fm.add_attachment,
        conn, user, thread_id, file.filename or "attachment.txt", raw,
        file.content_type or "application/octet-stream",
        _objects_dir(),
    )
    return RedirectResponse(f"/forum/t/{thread_id}", status_code=303)


@router.get("/forum/t/{thread_id}/attachments/{attachment_id}")
def forum_attachment_download(thread_id: int, attachment_id: int, conn=Depends(get_db)):
    att = fm.get_attachment(conn, thread_id, attachment_id)
    if not att:
        raise HTTPException(404, "Attachment not found.")
    raw = obj_store.retrieve_blob(att["object_hash"], _objects_dir())
    if raw is None:
        raise HTTPException(404, "Attachment object missing.")
    mime, disp = fm.attachment_disposition(att["filename"])
    return Response(
        content=raw,
        media_type=mime,
        headers={
            "Content-Disposition": disp,
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'",
        },
    )


@router.post("/forum/t/{thread_id}/link-ticket")
def forum_link_ticket(
    thread_id: int,
    request: Request,
    repo_name: str = Form(...),
    issue_number: int = Form(...),
    conn=Depends(get_db),
):
    user = _app().get_current_user(request, conn)
    if not user:
        raise HTTPException(401, "Log in first.")
    _guard(fm.link_ticket, conn, user, thread_id, repo_name, issue_number)
    return RedirectResponse(f"/forum/t/{thread_id}", status_code=303)


@router.post("/forum/t/{thread_id}/promote")
def forum_promote_to_ticket(
    thread_id: int,
    request: Request,
    repo_name: str = Form(...),
    conn=Depends(get_db),
):
    user = _app().get_current_user(request, conn)
    if not user:
        raise HTTPException(401, "Log in first.")
    _guard(fm.promote_to_ticket, conn, user, thread_id, repo_name, _objects_dir())
    return RedirectResponse(f"/forum/t/{thread_id}", status_code=303)


@router.post("/forum/t/{thread_id}/edit")
def forum_edit_thread(
    thread_id: int,
    request: Request,
    title: str = Form(...),
    body: str = Form(...),
    conn=Depends(get_db),
):
    user = _app().get_current_user(request, conn)
    if not user:
        raise HTTPException(401, "Log in first.")
    _guard(fm.edit_thread, conn, user, thread_id, title, body)
    return RedirectResponse(f"/forum/t/{thread_id}", status_code=303)


@router.post("/forum/t/{thread_id}/p/{post_id}/edit")
def forum_edit_post(
    thread_id: int,
    post_id: int,
    request: Request,
    body: str = Form(...),
    conn=Depends(get_db),
):
    user = _app().get_current_user(request, conn)
    if not user:
        raise HTTPException(401, "Log in first.")
    _guard(fm.edit_post, conn, user, thread_id, post_id, body)
    return RedirectResponse(f"/forum/t/{thread_id}#post-{post_id}", status_code=303)

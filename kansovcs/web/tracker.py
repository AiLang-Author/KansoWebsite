# kansovcs/web/tracker.py
# RenkuOS tracker web routes (tickets, board, roadmap, team, timeline).
# MIT License
#
# Mounted from app.py via app.include_router(tracker.router). Business rules
# and permission checks live in core/tracker.py; this module only adapts
# HTTP <-> core and renders templates.

from __future__ import annotations

import os
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from ..core import db, repo as repo_mod, tracker as tk
from ..core import objects as obj_store

router = APIRouter()


def _app():
    # Late import: app.py includes this router at the bottom of its module.
    from . import app as app_mod
    return app_mod


def _objects_dir() -> str:
    return os.environ.get("KANSOVCS_OBJECTS_DIR",
                          os.path.join(os.path.dirname(__file__), "..", "..", "objects"))


def get_db():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def _load(request: Request, conn, name: str, need: str = "view"):
    """Resolve (user, repo, perms). Hidden repos 404 rather than 403 so a
    private repo's existence is not disclosed."""
    user = _app().get_current_user(request, conn)
    r = repo_mod.get_repo(conn, name)
    if not r:
        raise HTTPException(404)
    perms = tk.perms_for(conn, r, user)
    if not perms["view"]:
        raise HTTPException(404)
    if need != "view" and not perms[need]:
        if not user:
            raise HTTPException(401, "Log in first.")
        raise HTTPException(403, "You do not have permission for that.")
    return user, r, perms


def _ticket(conn, r, number: int) -> dict:
    t = tk.get_ticket(conn, r["repo_id"], number)
    if not t:
        raise HTTPException(404)
    return t


def _guard(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except tk.TrackerDenied as e:
        raise HTTPException(403, str(e))
    except (tk.TrackerError, repo_mod.UnsafePathError) as e:
        raise HTTPException(400, str(e))


def _render(request, template, ctx):
    return _app().templates.TemplateResponse(request, template, {**ctx, **_common(ctx)})


def _common(ctx):
    return {
        "STATUSES": tk.STATUSES, "PRIORITIES": tk.PRIORITIES, "TYPES": tk.TYPES,
        "RESOLUTIONS": tk.RESOLUTIONS, "PLATFORMS": tk.PLATFORMS, "REL_TYPES": tk.REL_TYPES,
        "render_text": tk.render_text,
    }


_FILTER_KEYS = ("status", "type", "priority", "resolution", "component", "milestone",
                "version", "owner", "reporter", "keyword", "q", "sort")


# ---------------------------------------------------------------------------
# Ticket list / custom query
# ---------------------------------------------------------------------------
@router.get("/repo/{name}/issues", response_class=HTMLResponse)
def ticket_list(name: str, request: Request, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name)
    f = {k: request.query_params.get(k, "") for k in _FILTER_KEYS}
    # v2 links used status=open
    if f["status"] == "open":
        f["status"] = "active"
    if request.query_params.get("mine") and user:
        f["owner"] = user["username"]
    tickets = tk.query_tickets(conn, r["repo_id"], f)
    return _render(request, "tracker_list.html", {
        "user": user, "repo": r, "perms": perms, "tab": "issues", "sub": "tickets",
        "tickets": tickets, "f": f, "counts": tk.status_counts(conn, r["repo_id"]),
        "vocab": tk.vocab(conn, r["repo_id"]), "users": tk.assignable_users(conn, r),
    })


@router.get("/repo/{name}/issues/new", response_class=HTMLResponse)
def ticket_new_page(name: str, request: Request, file: str = "", line: int = 0,
                    component: str = "", conn=Depends(get_db)):
    user = _app().get_current_user(request, conn)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    user, r, perms = _load(request, conn, name, "report")
    return _render(request, "tracker_new.html", {
        "user": user, "repo": r, "perms": perms, "tab": "issues", "sub": "tickets",
        "vocab": tk.vocab(conn, r["repo_id"]), "users": tk.assignable_users(conn, r),
        "prefill_file": file, "prefill_line": line or "",
        "prefill_component": component,
    })


@router.post("/api/repos/{name}/issues")
async def ticket_create(name: str, request: Request, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name, "report")
    form = await request.form()
    data = {k: form.get(k) for k in form.keys()}
    # v2 form field names
    data.setdefault("type", data.pop("issue_type", None))
    if "assigned_to" in data and "owner" not in data:
        data["owner"] = data.pop("assigned_to")
    number = _guard(tk.create_ticket, conn, r, user, data)
    return {"status": "created", "number": number,
            "url": f"/repo/{r['name']}/issues/{number}"}


# ---------------------------------------------------------------------------
# Ticket detail + mutations
# ---------------------------------------------------------------------------
@router.get("/repo/{name}/issues/{number}", response_class=HTMLResponse)
def ticket_page(name: str, number: int, request: Request, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name)
    t = _ticket(conn, r, number)
    detail = tk.ticket_detail(conn, t)
    watching = bool(user) and any(c["user_id"] == user["user_id"] for c in detail["cc"])
    return _render(request, "tracker_ticket.html", {
        "user": user, "repo": r, "perms": perms, "tab": "issues", "sub": "tickets",
        "t": t, "d": detail, "watching": watching,
        "is_reporter": bool(user) and t["reported_by"] == user["user_id"],
        "vocab": tk.vocab(conn, r["repo_id"]), "users": tk.assignable_users(conn, r),
    })


async def _update(name, number, request, conn):
    user, r, perms = _load(request, conn, name, "report")
    t = _ticket(conn, r, number)
    form = await request.form()
    data = {k: form.get(k) for k in form.keys()}
    if "assigned_to" in data and "owner" not in data:
        data["owner"] = data.pop("assigned_to")
    if "issue_type" in data and "type" not in data:
        data["type"] = data.pop("issue_type")
    comment = (data.pop("comment", None) or "").strip()
    changed = []
    if any(k in data for k in tk._TRIAGE_FIELDS):
        changed = _guard(tk.update_ticket, conn, r, user, t, data)
    if comment:
        _guard(tk.add_comment, conn, r, user, t, comment)
    if not changed and not comment and not any(k in data for k in tk._TRIAGE_FIELDS):
        raise HTTPException(400, "Nothing to update.")
    return {"status": "updated", "changed": changed, "commented": bool(comment)}


@router.patch("/api/repos/{name}/issues/{number}")
async def ticket_patch(name: str, number: int, request: Request, conn=Depends(get_db)):
    return await _update(name, number, request, conn)


@router.post("/api/repos/{name}/issues/{number}/update")
async def ticket_post_update(name: str, number: int, request: Request, conn=Depends(get_db)):
    return await _update(name, number, request, conn)


@router.post("/api/repos/{name}/issues/{number}/comments")
def ticket_comment(name: str, number: int, request: Request,
                   content: str = Form(...), conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name, "report")
    t = _ticket(conn, r, number)
    cid = _guard(tk.add_comment, conn, r, user, t, content)
    return {"status": "added", "comment_id": cid}


@router.post("/api/repos/{name}/issues/{number}/cc")
def ticket_cc(name: str, number: int, request: Request,
              on: str = Form("1"), conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name, "report")
    t = _ticket(conn, r, number)
    _guard(tk.set_cc, conn, r, user, t, on not in ("0", "false", ""))
    return {"status": "ok"}


@router.post("/api/repos/{name}/issues/{number}/relations")
def ticket_relate(name: str, number: int, request: Request,
                  rel_type: str = Form(...), other: str = Form(...),
                  conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name, "triage")
    t = _ticket(conn, r, number)
    _guard(tk.add_relation, conn, r, user, t, rel_type, other)
    return {"status": "ok"}


@router.delete("/api/repos/{name}/issues/{number}/relations/{rel_type}/{other}")
def ticket_unrelate(name: str, number: int, rel_type: str, other: int,
                    request: Request, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name, "triage")
    t = _ticket(conn, r, number)
    _guard(tk.remove_relation, conn, r, user, t, rel_type, other)
    return {"status": "ok"}


@router.post("/api/repos/{name}/issues/{number}/attachments")
async def ticket_attach(name: str, number: int, request: Request,
                        file: UploadFile = File(...), description: str = Form(""),
                        conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name, "report")
    t = _ticket(conn, r, number)
    content = await file.read(tk.MAX_ATTACHMENT_BYTES + 1)
    aid = _guard(tk.add_attachment, conn, r, user, t, file.filename, content,
                 description, _objects_dir())
    return {"status": "ok", "attachment_id": aid}


# Inline-safe types. Everything else downloads. SVG/HTML are never inline.
_INLINE_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".webp": "image/webp",
}
_TEXT_EXT = (".txt", ".log", ".patch", ".diff", ".c", ".cpp", ".h", ".hpp", ".py",
             ".sh", ".md", ".rdef", ".jam", ".cfg", ".ini", ".json", ".xml", ".syslog")


@router.get("/repo/{name}/issues/{number}/attachments/{attachment_id}")
def ticket_attachment(name: str, number: int, attachment_id: int, request: Request,
                      download: int = 0, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name)
    t = _ticket(conn, r, number)
    a = db.query_one(conn, """SELECT * FROM repo_issue_attachments
                               WHERE attachment_id = %s AND issue_id = %s""",
                     (attachment_id, t["issue_id"]))
    if not a:
        raise HTTPException(404)
    content = obj_store.retrieve_blob(a["blob_hash"], _objects_dir())
    if content is None:
        raise HTTPException(404, "Attachment blob missing from object store.")
    ext = os.path.splitext(a["filename"].lower())[1]
    if not download and ext in _INLINE_TYPES:
        media, disp = _INLINE_TYPES[ext], "inline"
    elif not download and (ext in _TEXT_EXT or a["filename"].lower() in ("makefile", "jamfile")):
        media, disp = "text/plain; charset=utf-8", "inline"
    else:
        media, disp = "application/octet-stream", "attachment"
    return Response(content=content, media_type=media, headers={
        "Content-Disposition": f"{disp}; filename*=UTF-8''{quote(a['filename'])}",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'",
        "Cache-Control": "private, max-age=300",
    })


@router.get("/repo/{name}/rev/{rev}")
def rev_redirect(name: str, rev: int, request: Request, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name)
    h = db.query_scalar(conn, "SELECT commit_hash FROM repo_commits WHERE repo_id = %s AND rev = %s",
                        (r["repo_id"], rev))
    if not h:
        raise HTTPException(404)
    return RedirectResponse(url=f"/repo/{quote(r['name'])}/commit/{h}", status_code=302)


# ---------------------------------------------------------------------------
# Planning views
# ---------------------------------------------------------------------------
@router.get("/repo/{name}/board", response_class=HTMLResponse)
def board_page(name: str, request: Request, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name)
    f = {k: request.query_params.get(k, "") for k in ("milestone", "component", "owner", "type", "q")}
    return _render(request, "tracker_board.html", {
        "user": user, "repo": r, "perms": perms, "tab": "issues", "sub": "board",
        "columns": tk.board(conn, r["repo_id"], f), "f": f,
        "vocab": tk.vocab(conn, r["repo_id"]), "users": tk.assignable_users(conn, r),
    })


@router.get("/repo/{name}/roadmap", response_class=HTMLResponse)
def roadmap_page(name: str, request: Request, completed: int = 0, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name)
    return _render(request, "tracker_roadmap.html", {
        "user": user, "repo": r, "perms": perms, "tab": "issues", "sub": "roadmap",
        "milestones": tk.roadmap(conn, r["repo_id"], bool(completed)),
        "show_completed": bool(completed),
    })


@router.get("/repo/{name}/team", response_class=HTMLResponse)
def team_page(name: str, request: Request, days: int = 14, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name)
    days = max(1, min(days, 180))
    people, unowned = tk.team(conn, r["repo_id"], days)
    return _render(request, "tracker_team.html", {
        "user": user, "repo": r, "perms": perms, "tab": "issues", "sub": "team",
        "people": people, "unowned": unowned, "days": days,
    })


@router.get("/repo/{name}/timeline", response_class=HTMLResponse)
def timeline_page(name: str, request: Request, days: int = 30, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name)
    days = max(1, min(days, 365))
    return _render(request, "tracker_timeline.html", {
        "user": user, "repo": r, "perms": perms, "tab": "issues", "sub": "timeline",
        "items": tk.timeline(conn, r["repo_id"], days), "days": days,
    })


@router.get("/repo/{name}/tracker/settings", response_class=HTMLResponse)
def tracker_settings_page(name: str, request: Request, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name, "admin")
    return _render(request, "tracker_settings.html", {
        "user": user, "repo": r, "perms": perms, "tab": "issues", "sub": "settings",
        "vocab": tk.vocab(conn, r["repo_id"]), "users": tk.assignable_users(conn, r),
    })


@router.post("/api/repos/{name}/tracker/{kind}")
async def tracker_vocab_save(name: str, kind: str, request: Request, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name, "admin")
    form = await request.form()
    vid = _guard(tk.save_vocab, conn, r, user, kind, {k: form.get(k) for k in form.keys()})
    return {"status": "ok", "id": vid}


@router.delete("/api/repos/{name}/tracker/{kind}/{vid}")
def tracker_vocab_delete(name: str, kind: str, vid: int, request: Request, conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name, "admin")
    _guard(tk.delete_vocab, conn, r, user, kind, vid)
    return {"status": "ok"}


@router.post("/api/repos/{name}/tracker-autoclose")
def tracker_autoclose(name: str, request: Request, on: str = Form("1"), conn=Depends(get_db)):
    user, r, perms = _load(request, conn, name, "admin")
    db.execute(conn, "UPDATE repo_repositories SET tracker_autoclose = %s WHERE repo_id = %s",
               (on not in ("0", "false", ""), r["repo_id"]))
    return {"status": "ok"}


@router.get("/tracker", response_class=HTMLResponse)
def my_work_page(request: Request, conn=Depends(get_db)):
    user = _app().get_current_user(request, conn)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    return _render(request, "tracker_mine.html", {"user": user, "w": tk.my_work(conn, user)})

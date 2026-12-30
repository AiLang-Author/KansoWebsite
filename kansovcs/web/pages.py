# kansovcs/web/pages.py
# Public landing, documentation, blog, downloads, and SEO routes.
# MIT License

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from ..core import db

router = APIRouter()

_MEDIA_TITLES = {
    "demo-boot.mp4": "Boot Demo",
    "bootsplash.png": "Boot Splash",
    "login.png": "Login Screen",
    "desktop.png": "KansoOS Desktop",
}
_MEDIA_IGNORE = {"beos-hero-bg.jpg", "beos-retro-bg.jpg"}


def _app():
    from . import app as app_mod
    return app_mod


def get_db():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def _list_showcase_media() -> tuple[list[dict], list[dict]]:
    media_dir = os.path.join(_app().STATIC_DIR, "media")
    videos: list[dict] = []
    images: list[dict] = []
    if not os.path.isdir(media_dir):
        return videos, images
    files = sorted(os.listdir(media_dir))
    has_poster = "bootsplash.png" in files
    for fname in files:
        if fname.startswith(".") or fname in _MEDIA_IGNORE:
            continue
        low = fname.lower()
        title = _MEDIA_TITLES.get(fname) or os.path.splitext(fname)[0].replace("-", " ").replace("_", " ").title()
        if low.endswith((".mp4", ".webm")):
            videos.append({
                "title": title,
                "url": f"/static/media/{fname}",
                "ext": low.rsplit(".", 1)[-1].upper(),
                "mime": "video/webm" if low.endswith(".webm") else "video/mp4",
                "poster": "/static/media/bootsplash.png" if has_poster else "",
            })
        elif low.endswith((".png", ".jpg", ".jpeg", ".webp")):
            images.append({
                "title": title,
                "url": f"/static/media/{fname}",
                "ext": low.rsplit(".", 1)[-1].upper(),
            })
    return videos, images


def _human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{size:.1f} GB"


def _render_static(request: Request, conn, template: str):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    return app_mod.templates.TemplateResponse(request, template, {"user": user})


@router.get("/", response_class=HTMLResponse)
def index(request: Request, conn=Depends(get_db)):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    public_repos = db.query(conn, """
        SELECT * FROM repo_repositories
         WHERE visibility = 'public'
         ORDER BY updated_at DESC
         LIMIT 5
    """)
    recent_threads = []
    recent_builds = []
    latest_devlog = None
    try:
        from ..core import forum as fm_core
        recent_threads = fm_core.list_threads(conn, limit=5)
    except Exception:
        pass
    try:
        from ..core import builds as bm_core
        recent_builds = bm_core.list_jobs(conn, user=user, limit=5)
    except Exception:
        pass
    try:
        from ..core import devlog as devlog_core
        latest_devlog = devlog_core.latest_post()
    except Exception:
        pass
    media_videos, media_images = _list_showcase_media()
    return app_mod.templates.TemplateResponse(request, "landing.html", {
        "user": user,
        "public_repos": public_repos,
        "recent_threads": recent_threads,
        "recent_builds": recent_builds,
        "latest_devlog": latest_devlog,
        "media_videos": media_videos,
        "media_images": media_images,
    })


@router.get("/about", response_class=HTMLResponse)
def about_page(request: Request, conn=Depends(get_db)):
    return _render_static(request, conn, "about.html")


@router.get("/compare", response_class=HTMLResponse)
def compare_page(request: Request, conn=Depends(get_db)):
    return _render_static(request, conn, "compare.html")


@router.get("/windows", response_class=HTMLResponse)
def windows_page(request: Request, conn=Depends(get_db)):
    return _render_static(request, conn, "windows.html")


@router.get("/security", response_class=HTMLResponse)
def security_page(request: Request, conn=Depends(get_db)):
    return _render_static(request, conn, "security.html")


@router.get("/plan", response_class=HTMLResponse)
def plan_page(request: Request, conn=Depends(get_db)):
    return _render_static(request, conn, "plan.html")


@router.get("/ui-standards", response_class=HTMLResponse)
def ui_standards_page(request: Request, conn=Depends(get_db)):
    return _render_static(request, conn, "ui_standards.html")


@router.get("/code-standards", response_class=HTMLResponse)
@router.get("/engineering-standards", response_class=HTMLResponse)
def code_standards_page(request: Request, conn=Depends(get_db)):
    return _render_static(request, conn, "code_standards.html")


@router.get("/report", response_class=HTMLResponse)
@router.get("/bugs", response_class=HTMLResponse)
def report_bug_page(request: Request, conn=Depends(get_db)):
    return _render_static(request, conn, "report.html")


@router.get("/privacy", response_class=HTMLResponse)
def privacy_page(request: Request, conn=Depends(get_db)):
    return _render_static(request, conn, "privacy.html")


@router.get("/support", response_class=HTMLResponse)
@router.get("/donate", response_class=HTMLResponse)
def support_page(request: Request, conn=Depends(get_db)):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    stripe = {
        "mo5": os.environ.get("KANSO_STRIPE_5MO", "").strip(),
        "mo15": os.environ.get("KANSO_STRIPE_15MO", "").strip(),
        "mo50": os.environ.get("KANSO_STRIPE_50MO", "").strip(),
        "onetime": os.environ.get("KANSO_STRIPE_ONETIME", "").strip(),
    }
    return app_mod.templates.TemplateResponse(request, "support.html", {"user": user, "stripe": stripe})


@router.get("/google537c69a914eb0fe7.html", response_class=HTMLResponse)
def google_site_verification():
    return HTMLResponse("google-site-verification: google537c69a914eb0fe7.html")


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots_txt():
    return PlainTextResponse(
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /zeus\n"
        "Disallow: /api/\n"
        "Disallow: /login\n"
        "Disallow: /repo/*/issues/new\n"
        "Disallow: /repo/*/edit/\n"
        "Sitemap: https://kansoos.com/sitemap.xml\n"
    )


@router.get("/sitemap.xml")
def sitemap_xml():
    paths = [
        "/", "/downloads", "/depot", "/hardware", "/about", "/security", "/windows",
        "/compare", "/plan", "/ui-standards", "/code-standards", "/report", "/privacy", "/support", "/blog", "/forum", "/repos",
    ]
    urls = "".join(f"  <url><loc>https://kansoos.com{p}</loc></url>\n" for p in paths)
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}"
        "</urlset>\n"
    )
    return Response(content=xml, media_type="application/xml")


@router.get("/blog", response_class=HTMLResponse)
@router.get("/devlog", response_class=HTMLResponse)
def blog_page(request: Request, conn=Depends(get_db)):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    from ..core import devlog as devlog_core
    posts = devlog_core.load_posts()
    essays = devlog_core.load_essays()
    return app_mod.templates.TemplateResponse(request, "blog.html", {"user": user, "posts": posts, "essays": essays})


@router.get("/zeus/devlog", response_class=HTMLResponse)
def zeus_devlog_page(request: Request, edit: str = "", error: str = "", saved: str = "", conn=Depends(get_db)):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    if not user or user["role"] not in ("zeus", "olympian"):
        raise HTTPException(status_code=403)
    from ..core import devlog as devlog_core
    all_essays = devlog_core.load_essays()
    ctx = {
        "user": user,
        "essays": all_essays,
        "error": error,
        "saved": saved,
        "edit_slug": "",
    }
    if edit:
        target = devlog_core.get_essay(edit)
        if target:
            ctx["edit_slug"] = target["slug"]
            ctx["form_title"] = target.get("title", "")
            ctx["form_tag"] = target.get("tag", "Devlog")
            ctx["form_date"] = target.get("date", "")
            ctx["form_subtitle"] = target.get("subtitle", "")
            ctx["form_body"] = devlog_core.essay_to_markdown(target)
    return app_mod.templates.TemplateResponse(request, "zeus_devlog.html", ctx)


@router.post("/zeus/devlog", response_class=HTMLResponse)
async def zeus_devlog_submit(request: Request, conn=Depends(get_db)):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    if not user or user["role"] not in ("zeus", "olympian"):
        raise HTTPException(status_code=403)
    form = await request.form()
    edit_slug = str(form.get("edit_slug", "")).strip()
    title = str(form.get("title", "")).strip()
    tag = str(form.get("tag", "Devlog")).strip()
    subtitle = str(form.get("subtitle", "")).strip()
    date = str(form.get("date", "")).strip()
    body = str(form.get("body", "")).strip()
    from ..core import devlog as devlog_core
    try:
        essay = devlog_core.save_custom_essay(
            title=title,
            tag=tag,
            subtitle=subtitle,
            date=date or None,
            body=body,
            edit_slug=edit_slug or None,
        )
    except ValueError as exc:
        all_essays = devlog_core.load_essays()
        return app_mod.templates.TemplateResponse(
            request,
            "zeus_devlog.html",
            {
                "user": user,
                "essays": all_essays,
                "error": str(exc),
                "saved": "",
                "edit_slug": edit_slug,
                "form_title": title,
                "form_tag": tag,
                "form_subtitle": subtitle,
                "form_date": date,
                "form_body": body,
            },
            status_code=400,
        )
    return RedirectResponse(url=f"/devlog#{essay['slug']}", status_code=303)


@router.post("/zeus/devlog/delete", response_class=HTMLResponse)
async def zeus_devlog_delete(request: Request, conn=Depends(get_db)):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    if not user or user["role"] not in ("zeus", "olympian"):
        raise HTTPException(status_code=403)
    form = await request.form()
    slug = str(form.get("slug", "")).strip()
    from ..core import devlog as devlog_core
    if slug:
        devlog_core.delete_custom_essay(slug)
    return RedirectResponse(url="/zeus/devlog?saved=deleted", status_code=303)


@router.get("/downloads", response_class=HTMLResponse)
def downloads_page(request: Request, conn=Depends(get_db)):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    dl_dir = os.path.join(app_mod.STATIC_DIR, "downloads")
    images = []
    if os.path.isdir(dl_dir):
        files = sorted(os.listdir(dl_dir))
        file_set = set(files)
        for fname in files:
            if fname.lower().endswith((".iso", ".img", ".img.gz", ".img.xz")):
                full_path = os.path.join(dl_dir, fname)
                if not os.path.isfile(full_path):
                    continue
                size_human = _human_size(os.path.getsize(full_path))
                torrent_name = f"{fname}.torrent"
                sha_name = f"{fname}.sha256"
                sha256_val = ""
                if sha_name in file_set:
                    try:
                        with open(os.path.join(dl_dir, sha_name), "r", encoding="utf-8", errors="ignore") as f:
                            sha256_val = f.read().strip().split()[0]
                    except OSError:
                        sha256_val = ""
                images.append({
                    "name": os.path.splitext(fname)[0],
                    "filename": fname,
                    "size_human": size_human,
                    "url": f"/static/downloads/{fname}",
                    "torrent_url": f"/static/downloads/{torrent_name}" if torrent_name in file_set else "",
                    "sha_url": f"/static/downloads/{sha_name}" if sha_name in file_set else "",
                    "sha256": sha256_val,
                })
    return app_mod.templates.TemplateResponse(request, "downloads.html", {"user": user, "images": images})

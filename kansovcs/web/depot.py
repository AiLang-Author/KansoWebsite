# kansovcs/web/depot.py
# Kanso App Store (/depot) web UI, REST API v1, and .kpac file serving.
# MIT License

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

from ..core import db, depot as depot_core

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


@router.get("/depot", response_class=HTMLResponse)
def depot_page(
    request: Request,
    os_version: str = "2026.4",
    arch: str = "x86_64",
    category: str = "",
    tier: str = "",
    q: str = "",
    conn=Depends(get_db),
):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    os_info = depot_core.check_os(conn, os_version=os_version, arch=arch)
    releases = depot_core.list_releases(conn)
    categories = depot_core.list_categories(conn, os_version=os_version, arch=arch)
    all_pkgs = depot_core.list_packages(conn, os_version=os_version, arch=arch, category=category, q=q)
    tier_counts = {"all": len(all_pkgs), "native": 0, "port": 0, "cli": 0, "lib": 0, "flagged": 0}
    for p in all_pkgs:
        t = p.get("ui_tier", "native")
        tier_counts[t] = tier_counts.get(t, 0) + 1
    packages = [p for p in all_pkgs if p.get("ui_tier") == tier] if tier else all_pkgs
    featured_pkgs = depot_core.ordered_featured(packages)
    return app_mod.templates.TemplateResponse(request, "depot.html", {
        "user": user,
        "os_info": os_info,
        "releases": releases,
        "categories": categories,
        "packages": packages,
        "active_cat": category,
        "active_tier": tier,
        "tier_counts": tier_counts,
        "q": q,
        "featured_pkgs": featured_pkgs,
    })


@router.get("/api/depot/v1/check")
def depot_api_check(os_version: str = "2026.4", arch: str = "x86_64", conn=Depends(get_db)):
    return JSONResponse(depot_core.check_os(conn, os_version=os_version, arch=arch))


@router.get("/api/depot/v1/packages")
def depot_api_packages(
    request: Request,
    os_version: str = "2026.4",
    arch: str = "x86_64",
    category: str = "",
    q: str = "",
    conn=Depends(get_db),
):
    info = depot_core.check_os(conn, os_version=os_version, arch=arch)
    etag = info.get("catalog_etag", "")
    if not category and not q and etag and request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    pkgs = depot_core.list_packages(conn, os_version=os_version, arch=arch, category=category, q=q)
    headers = {"ETag": etag} if etag else {}
    return JSONResponse(
        {
            "os_version": os_version,
            "arch": arch,
            "count": len(pkgs),
            "catalog_etag": etag,
            "packages": pkgs,
        },
        headers=headers,
    )


@router.get("/api/depot/v1/packages/{name}")
def depot_api_package_detail(
    name: str,
    os_version: str = "2026.4",
    arch: str = "x86_64",
    conn=Depends(get_db),
):
    pkg = depot_core.get_package(conn, name=name, os_version=os_version, arch=arch)
    if not pkg:
        raise HTTPException(status_code=404, detail="Package not found")
    return JSONResponse(pkg)


def _is_native_app_client(request: Request) -> bool:
    if request.headers.get("x-kanso-install-id"):
        return True
    ua = (request.headers.get("user-agent") or "").strip().lower()
    return ua == "app store" or ua.startswith(("kpac/", "kanso-depot", "kansoos"))


@router.get("/depot/files/{os_version}/{arch}/{filename}")
def depot_file_download(
    os_version: str,
    arch: str,
    filename: str,
    request: Request,
    conn=Depends(get_db),
):
    if not _is_native_app_client(request):
        user = _app().get_current_user(request, conn)
        if not user:
            if "text/html" in (request.headers.get("accept") or "").lower():
                return RedirectResponse("/login", status_code=303)
            raise HTTPException(
                status_code=403,
                detail="Sign in required for direct browser .kpac downloads (native App Store client does not require an account).",
            )
    if any(part in ("..", "/", "\\") or not part for part in (os_version, arch, filename)):
        raise HTTPException(status_code=400, detail="Invalid path")
    base = os.path.abspath(os.path.join(_app().STATIC_DIR, "depot"))
    target = os.path.abspath(os.path.join(base, os_version, arch, filename))
    if not target.startswith(base + os.sep) or not os.path.isfile(target):
        raise HTTPException(status_code=404, detail="Package file not found")
    return FileResponse(target, media_type="application/octet-stream", filename=filename)

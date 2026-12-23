# kansovcs/web/hardware.py
# Booted Hardware Compatibility Database (/hardware) routes.
# MIT License

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..core import db, hardware as hw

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


@router.get("/hardware", response_class=HTMLResponse)
@router.get("/hcl", response_class=HTMLResponse)
def hardware_page(
    request: Request,
    category: str = "",
    brand: str = "",
    status: str = "",
    q: str = "",
    conn=Depends(get_db),
):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    reports = hw.list_reports(conn, category=category, brand=brand, status=status, q=q)
    counts = hw.get_counts(conn)
    brands = sorted(set(hw.list_brands(conn)) | set(hw.COMMON_BRANDS))
    return app_mod.templates.TemplateResponse(request, "hardware.html", {
        "user": user,
        "reports": reports,
        "counts": counts,
        "categories": hw.CATEGORIES,
        "brands": brands,
        "statuses": hw.STATUSES,
        "active_cat": category,
        "active_brand": brand,
        "active_status": status,
        "q": q,
    })


@router.post("/hardware")
def hardware_submit(
    request: Request,
    category: str = Form(...),
    brand: str = Form(...),
    model: str = Form(...),
    device_id: str = Form(""),
    status: str = Form("works"),
    os_version: str = Form("2026.4-RC1"),
    kernel_version: str = Form(""),
    linked_issue: str = Form(""),
    notes: str = Form(""),
    conn=Depends(get_db),
):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    if not user:
        return RedirectResponse("/login", status_code=303)
    app_mod._rate_limit(request, "hardware_submit", max_hits=15, window_sec=3600)
    issue_num: Optional[int] = None
    if linked_issue.strip().lstrip("#").isdigit():
        issue_num = int(linked_issue.strip().lstrip("#"))
    try:
        hw.create_report(
            conn,
            user,
            category=category,
            brand=brand,
            model=model,
            device_id=device_id,
            status=status,
            os_version=os_version,
            kernel_version=kernel_version,
            linked_issue=issue_num,
            notes=notes,
        )
    except hw.HardwareError as e:
        raise HTTPException(400, str(e))
    return RedirectResponse("/hardware", status_code=303)


@router.post("/hardware/{report_id}/verify")
def hardware_verify(report_id: int, request: Request, conn=Depends(get_db)):
    app_mod = _app()
    user = app_mod.get_current_user(request, conn)
    if not user:
        return RedirectResponse("/login", status_code=303)
    try:
        hw.verify_report(conn, user, report_id)
    except hw.HardwareError as e:
        raise HTTPException(404, str(e))
    return RedirectResponse("/hardware", status_code=303)

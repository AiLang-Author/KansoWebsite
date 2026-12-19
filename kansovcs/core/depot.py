"""Kanso Depot — lightweight .hpkg app store catalog & OS version checking."""
from __future__ import annotations

import hashlib
import json
from typing import Optional

from . import db


def _pkg_download_url(os_version: str, arch: str, filename: str) -> str:
    return f"/depot/files/{os_version}/{arch}/{filename}"


def _format_pkg(row: dict) -> dict:
    deps = row.get("depends") or []
    if isinstance(deps, str):
        try:
            deps = json.loads(deps)
        except Exception:
            deps = []
    return {
        "name": row["name"],
        "version": row["version"],
        "os_version": row["os_version"],
        "arch": row["arch"],
        "category": row["category"],
        "summary": row["summary"],
        "description": row["description"],
        "filename": row["filename"],
        "size_bytes": int(row["size_bytes"]),
        "sha256": row["sha256"],
        "depends": deps,
        "signature": row.get("signature") or "",
        "origin_url": row.get("origin_url") or "",
        "download_url": _pkg_download_url(row["os_version"], row["arch"], row["filename"]),
        "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else "",
    }


def list_releases(conn) -> list[dict]:
    return db.query(
        conn,
        "SELECT os_version, abi_tag, status, latest_os, notes FROM depot_releases ORDER BY os_version DESC",
    )


def check_os(conn, os_version: str = "2026.4", arch: str = "x86_64") -> dict:
    rel = db.query_one(
        conn,
        "SELECT os_version, abi_tag, status, latest_os, notes FROM depot_releases WHERE os_version = %s",
        (os_version,),
    )
    if not rel:
        latest = db.query_one(
            conn,
            "SELECT os_version FROM depot_releases WHERE status = 'active' ORDER BY updated_at DESC LIMIT 1",
        )
        return {
            "supported": False,
            "os_version": os_version,
            "arch": arch,
            "status": "unsupported",
            "latest_os": latest["os_version"] if latest else "2026.4",
            "abi_tag": "",
            "package_count": 0,
            "catalog_etag": "",
            "notes": f"Unknown OS release {os_version!r}.",
        }

    stats = db.query_one(
        conn,
        """
        SELECT COUNT(*) AS cnt, MAX(updated_at) AS max_upd
          FROM depot_packages
         WHERE os_version = %s AND arch = %s
        """,
        (os_version, arch),
    )
    cnt = int(stats["cnt"]) if stats else 0
    max_upd = stats["max_upd"].isoformat() if stats and stats["max_upd"] else "empty"
    etag_src = f"{os_version}:{arch}:{rel['status']}:{cnt}:{max_upd}".encode("utf-8")
    etag = f'"{hashlib.sha256(etag_src).hexdigest()[:24]}"'

    return {
        "supported": rel["status"] != "eol",
        "os_version": rel["os_version"],
        "arch": arch,
        "status": rel["status"],
        "latest_os": rel["latest_os"],
        "abi_tag": rel["abi_tag"],
        "package_count": cnt,
        "catalog_etag": etag,
        "notes": rel["notes"],
    }


def list_categories(conn, os_version: str = "2026.4", arch: str = "x86_64") -> list[dict]:
    return db.query(
        conn,
        """
        SELECT category, COUNT(*) AS count
          FROM depot_packages
         WHERE os_version = %s AND arch = %s
         GROUP BY category
         ORDER BY category ASC
        """,
        (os_version, arch),
    )


def list_packages(
    conn,
    os_version: str = "2026.4",
    arch: str = "x86_64",
    category: str = "",
    q: str = "",
) -> list[dict]:
    where = ["os_version = %s", "arch = %s"]
    params: list = [os_version, arch]
    if category:
        where.append("category = %s")
        params.append(category)
    if q:
        where.append("(name ILIKE %s OR summary ILIKE %s)")
        like = f"%{q}%"
        params.extend([like, like])

    sql = f"""
        SELECT name, version, os_version, arch, category, summary, description,
               filename, size_bytes, sha256, depends, signature, origin_url, updated_at
          FROM depot_packages
         WHERE {' AND '.join(where)}
         ORDER BY name ASC
    """
    return [_format_pkg(r) for r in db.query(conn, sql, tuple(params))]


def get_package(conn, name: str, os_version: str = "2026.4", arch: str = "x86_64") -> Optional[dict]:
    row = db.query_one(
        conn,
        """
        SELECT name, version, os_version, arch, category, summary, description,
               filename, size_bytes, sha256, depends, signature, origin_url, updated_at
          FROM depot_packages
         WHERE name = %s AND os_version = %s AND arch = %s
        """,
        (name, os_version, arch),
    )
    return _format_pkg(row) if row else None


def upsert_package(
    conn,
    *,
    name: str,
    version: str,
    os_version: str,
    arch: str,
    category: str,
    summary: str,
    description: str,
    filename: str,
    size_bytes: int,
    sha256: str,
    depends: list[str] | None = None,
    signature: str = "",
    origin_url: str = "",
) -> None:
    db.execute(
        conn,
        """
        INSERT INTO depot_packages
            (name, version, os_version, arch, category, summary, description,
             filename, size_bytes, sha256, depends, signature, origin_url, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, NOW())
        ON CONFLICT (name, os_version, arch) DO UPDATE SET
            version = EXCLUDED.version,
            category = EXCLUDED.category,
            summary = EXCLUDED.summary,
            description = EXCLUDED.description,
            filename = EXCLUDED.filename,
            size_bytes = EXCLUDED.size_bytes,
            sha256 = EXCLUDED.sha256,
            depends = EXCLUDED.depends,
            signature = EXCLUDED.signature,
            origin_url = EXCLUDED.origin_url,
            updated_at = NOW()
        """,
        (
            name,
            version,
            os_version,
            arch,
            category,
            summary[:300],
            description,
            filename,
            size_bytes,
            sha256,
            json.dumps(depends or []),
            signature,
            origin_url,
        ),
    )

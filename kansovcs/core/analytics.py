# kansovcs/core/analytics.py
# Privacy-respecting, cookie-free server-side engagement counters.
# MIT License

from __future__ import annotations

import datetime as dt
import hashlib
import os
import threading
import time

from . import db

_LOCK = threading.Lock()
_HIT_BUF: dict[tuple[dt.date, str], list[int]] = {}
_UNIQ_BUF: set[tuple[dt.date, str]] = set()
_LAST_FLUSH = 0.0
_DAILY_SALT = os.environ.get("KANSOVCS_ANALYTICS_SALT") or os.urandom(16).hex()

_BOT_MARKERS = (
    "bot", "spider", "crawl", "slurp", "curl/", "wget/",
    "python-requests", "httpx", "headless", "lighthouse", "uptime",
)

_SKIP_PREFIXES = (
    "/static/", "/api/notifications", "/api/messages", "/api/auth/",
    "/favicon", "/robots.txt", "/sitemap.xml", "/zeus",
)


def _normalize_path(path: str) -> str | None:
    if not path or any(path.startswith(p) for p in _SKIP_PREFIXES):
        return None
    if path.startswith("/depot/files/"):
        fname = path.rsplit("/", 1)[-1]
        return f"kpac:{fname[:110]}"
    if path.startswith("/repo/"):
        parts = path.strip("/").split("/")
        return f"/repo/{parts[1]}" if len(parts) >= 2 else "/repos"
    if path.startswith("/forum/t/"):
        return "/forum/thread"
    return path[:120]


def _is_bot(ua: str) -> bool:
    low = ua.lower()
    return not low or any(m in low for m in _BOT_MARKERS)


def _visitor_hash(day: dt.date, ip: str, ua: str) -> str:
    raw = f"{day.isoformat()}|{_DAILY_SALT}|{ip}|{ua[:80]}".encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:16]


def flush_locked() -> None:
    global _LAST_FLUSH
    if not _HIT_BUF and not _UNIQ_BUF:
        _LAST_FLUSH = time.monotonic()
        return
    hits_batch = list(_HIT_BUF.items())
    uniq_batch = list(_UNIQ_BUF)
    _HIT_BUF.clear()
    _UNIQ_BUF.clear()
    _LAST_FLUSH = time.monotonic()

    try:
        conn = db.connect()
        try:
            for (day, path), (h, bh) in hits_batch:
                db.execute(
                    conn,
                    """
                    INSERT INTO site_daily_hits (day, path, hits, bot_hits)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (day, path) DO UPDATE SET
                        hits = site_daily_hits.hits + EXCLUDED.hits,
                        bot_hits = site_daily_hits.bot_hits + EXCLUDED.bot_hits
                    """,
                    (day, path, h, bh),
                    commit=False,
                )
            for day, vh in uniq_batch:
                db.execute(
                    conn,
                    """
                    INSERT INTO site_daily_uniques (day, visitor_hash)
                    VALUES (%s, %s)
                    ON CONFLICT (day, visitor_hash) DO NOTHING
                    """,
                    (day, vh),
                    commit=False,
                )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def record_hit(path: str, ip: str, ua: str) -> None:
    norm = _normalize_path(path)
    if not norm:
        return
    today = dt.date.today()
    bot = _is_bot(ua)
    vh = None if bot else _visitor_hash(today, ip, ua)

    with _LOCK:
        entry = _HIT_BUF.setdefault((today, norm), [0, 0])
        if bot:
            entry[1] += 1
        else:
            entry[0] += 1
            if vh:
                _UNIQ_BUF.add((today, vh))
        now = time.monotonic()
        if len(_HIT_BUF) >= 20 or (now - _LAST_FLUSH) >= 10.0:
            flush_locked()


def get_summary(conn, days: int = 7) -> dict:
    with _LOCK:
        flush_locked()
    today = dt.date.today()
    since = today - dt.timedelta(days=days - 1)

    totals = db.query_one(
        conn,
        """
        SELECT
            COALESCE(SUM(CASE WHEN day = %s AND path NOT LIKE 'kpac:%%' THEN hits ELSE 0 END), 0) AS views_today,
            COALESCE(SUM(CASE WHEN path NOT LIKE 'kpac:%%' THEN hits ELSE 0 END), 0) AS views_7d,
            COALESCE(SUM(bot_hits), 0) AS bots_7d,
            COALESCE(SUM(CASE WHEN path LIKE 'kpac:%%' THEN hits ELSE 0 END), 0) AS kpac_dl_7d
          FROM site_daily_hits
         WHERE day >= %s
        """,
        (today, since),
    ) or {}

    uniques_today = db.query_scalar(
        conn, "SELECT COUNT(*) FROM site_daily_uniques WHERE day = %s", (today,)
    ) or 0
    uniques_7d = db.query_scalar(
        conn, "SELECT COUNT(*) FROM site_daily_uniques WHERE day >= %s", (since,)
    ) or 0

    top_pages = db.query(
        conn,
        """
        SELECT path, SUM(hits) AS hits, SUM(bot_hits) AS bot_hits
          FROM site_daily_hits
         WHERE day >= %s AND path NOT LIKE 'kpac:%%'
         GROUP BY path
         ORDER BY hits DESC, bot_hits DESC
         LIMIT 12
        """,
        (since,),
    )
    top_kpacs = db.query(
        conn,
        """
        SELECT SUBSTRING(path FROM 6) AS package, SUM(hits) AS downloads
          FROM site_daily_hits
         WHERE day >= %s AND path LIKE 'kpac:%%'
         GROUP BY path
         ORDER BY downloads DESC
         LIMIT 10
        """,
        (since,),
    )
    return {
        "views_today": int(totals.get("views_today") or 0),
        "views_7d": int(totals.get("views_7d") or 0),
        "bots_7d": int(totals.get("bots_7d") or 0),
        "kpac_dl_7d": int(totals.get("kpac_dl_7d") or 0),
        "uniques_today": int(uniques_today),
        "uniques_7d": int(uniques_7d),
        "top_pages": top_pages,
        "top_kpacs": top_kpacs,
    }

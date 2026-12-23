# kansovcs/core/analytics.py
# Privacy-respecting, cookie-free server-side engagement & traffic classifier.
# MIT License

from __future__ import annotations

import collections
import datetime as dt
import hashlib
import os
import threading
import time
from urllib.parse import urlparse

from . import db

_LOCK = threading.Lock()
# (day, path) -> [browser_hits, bot_hits, app_client_hits, scraper_hits, bytes_sent]
_HIT_BUF: dict[tuple[dt.date, str], list[int]] = {}
_UNIQ_BUF: set[tuple[dt.date, str]] = set()
_INSTALL_BUF: set[tuple[dt.date, str]] = set()
_REF_BUF: dict[tuple[dt.date, str], int] = {}
# (day, hour) -> [browser_hits, app_hits, bot_hits, scraper_hits]
_HOUR_BUF: dict[tuple[dt.date, int], list[int]] = {}
# Sliding window per IP hash for behavioral scraper detection (in-memory only, never persisted)
_IP_WINDOW: dict[str, collections.deque[float]] = {}
_LAST_FLUSH = 0.0

_BASE_SECRET = (
    os.environ.get("KANSOVCS_ANALYTICS_SALT")
    or os.environ.get("KANSOVCS_SECRET_KEY")
    or "kansoos-daily-salt-fallback"
)

_BOT_MARKERS = (
    "bot", "spider", "crawl", "slurp", "curl/", "wget/", "git/",
    "python-requests", "httpx", "go-http-client", "aiohttp", "scrapy",
    "urllib", "headless", "lighthouse", "uptime", "gptbot", "claudebot",
    "bytespider", "ccbot", "amazonbot", "semrush", "ahrefs", "petalbot",
)

_APP_CLIENT_MARKERS = ("app store", "kanso-depot", "kpac/", "kansoos")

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


def _daily_salt(day: dt.date) -> str:
    return hashlib.sha256(f"{_BASE_SECRET}:{day.isoformat()}".encode("utf-8")).hexdigest()[:32]


def _visitor_hash(day: dt.date, ip: str, ua: str) -> str:
    raw = f"{_daily_salt(day)}|{ip}|{ua[:80]}".encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:16]


def _install_hash(day: dt.date, install_id: str, ip: str) -> str:
    src = install_id.strip() if install_id.strip() else f"anon-app:{ip}"
    raw = f"inst|{_daily_salt(day)}|{src[:64]}".encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:16]


def _extract_ref_domain(referer: str) -> str:
    if not referer:
        return ""
    try:
        host = (urlparse(referer).hostname or "").lower().strip(".")
    except Exception:
        return ""
    if not host or host in ("kansoos.com", "www.kansoos.com", "127.0.0.1", "localhost"):
        return ""
    return host[:120]


def _classify(
    *,
    path: str,
    ip: str,
    ua: str,
    referer: str,
    install_id: str,
    has_session: bool,
    now_mono: float,
) -> str:
    low_ua = ua.lower().strip()
    if install_id or any(m in low_ua for m in _APP_CLIENT_MARKERS):
        return "app"
    if not low_ua or any(m in low_ua for m in _BOT_MARKERS):
        return "bot"

    # Behavioral scraper detection for unauthenticated traffic
    if not has_session:
        low_ref = referer.lower()
        if path == "/login" and ("/issues/new" in low_ref or "/repo/" in low_ref):
            return "scraper"
        ref_host = _extract_ref_domain(referer)
        if ref_host and ("cetroocoffee" in ref_host or "scatter-" in ref_host):
            return "scraper"
        if path.startswith("/repo/") or path.startswith("/depot/files/"):
            ip_key = hashlib.sha256(ip.encode("utf-8", errors="ignore")).hexdigest()[:12]
            dq = _IP_WINDOW.setdefault(ip_key, collections.deque())
            cutoff = now_mono - 300.0
            while dq and dq[0] < cutoff:
                dq.popleft()
            dq.append(now_mono)
            if len(dq) > 25:
                return "scraper"
            if len(_IP_WINDOW) > 4096:
                _IP_WINDOW.clear()
    return "browser"


def flush_locked() -> None:
    global _LAST_FLUSH
    if not (_HIT_BUF or _UNIQ_BUF or _INSTALL_BUF or _REF_BUF or _HOUR_BUF):
        _LAST_FLUSH = time.monotonic()
        return

    hits_batch = list(_HIT_BUF.items())
    uniq_batch = list(_UNIQ_BUF)
    inst_batch = list(_INSTALL_BUF)
    ref_batch = list(_REF_BUF.items())
    hour_batch = list(_HOUR_BUF.items())

    _HIT_BUF.clear()
    _UNIQ_BUF.clear()
    _INSTALL_BUF.clear()
    _REF_BUF.clear()
    _HOUR_BUF.clear()
    _LAST_FLUSH = time.monotonic()

    try:
        conn = db.connect()
        try:
            for (day, path), (bh, kh, ah, sh, bsent) in hits_batch:
                db.execute(
                    conn,
                    """
                    INSERT INTO site_daily_hits
                        (day, path, hits, bot_hits, app_client_hits, scraper_hits, bytes_sent)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (day, path) DO UPDATE SET
                        hits            = site_daily_hits.hits + EXCLUDED.hits,
                        bot_hits        = site_daily_hits.bot_hits + EXCLUDED.bot_hits,
                        app_client_hits = site_daily_hits.app_client_hits + EXCLUDED.app_client_hits,
                        scraper_hits    = site_daily_hits.scraper_hits + EXCLUDED.scraper_hits,
                        bytes_sent      = site_daily_hits.bytes_sent + EXCLUDED.bytes_sent
                    """,
                    (day, path, bh, kh, ah, sh, bsent),
                    commit=False,
                )
            for day, vh in uniq_batch:
                db.execute(
                    conn,
                    "INSERT INTO site_daily_uniques (day, visitor_hash) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (day, vh),
                    commit=False,
                )
            for day, ih in inst_batch:
                db.execute(
                    conn,
                    "INSERT INTO site_daily_installs (day, install_hash) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (day, ih),
                    commit=False,
                )
            for (day, domain), cnt in ref_batch:
                db.execute(
                    conn,
                    """
                    INSERT INTO site_daily_referrers (day, domain, hits)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (day, domain) DO UPDATE SET
                        hits = site_daily_referrers.hits + EXCLUDED.hits
                    """,
                    (day, domain, cnt),
                    commit=False,
                )
            for (day, hr), (bh, ah, kh, sh) in hour_batch:
                db.execute(
                    conn,
                    """
                    INSERT INTO site_hourly_hits (day, hour, browser_hits, app_hits, bot_hits, scraper_hits)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (day, hour) DO UPDATE SET
                        browser_hits = site_hourly_hits.browser_hits + EXCLUDED.browser_hits,
                        app_hits     = site_hourly_hits.app_hits + EXCLUDED.app_hits,
                        bot_hits     = site_hourly_hits.bot_hits + EXCLUDED.bot_hits,
                        scraper_hits = site_hourly_hits.scraper_hits + EXCLUDED.scraper_hits
                    """,
                    (day, hr, bh, ah, kh, sh),
                    commit=False,
                )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def record_hit(
    path: str,
    ip: str,
    ua: str,
    *,
    referer: str = "",
    install_id: str = "",
    has_session: bool = False,
    bytes_sent: int = 0,
) -> None:
    norm = _normalize_path(path)
    if not norm:
        return
    now_utc = dt.datetime.now(dt.timezone.utc)
    today = now_utc.date()
    hour = now_utc.hour
    now_mono = time.monotonic()

    with _LOCK:
        kind = _classify(
            path=path,
            ip=ip,
            ua=ua,
            referer=referer,
            install_id=install_id,
            has_session=has_session,
            now_mono=now_mono,
        )
        entry = _HIT_BUF.setdefault((today, norm), [0, 0, 0, 0, 0])
        h_entry = _HOUR_BUF.setdefault((today, hour), [0, 0, 0, 0])

        if kind == "browser":
            entry[0] += 1
            h_entry[0] += 1
            _UNIQ_BUF.add((today, _visitor_hash(today, ip, ua)))
        elif kind == "bot":
            entry[1] += 1
            h_entry[2] += 1
        elif kind == "app":
            entry[2] += 1
            h_entry[1] += 1
            _INSTALL_BUF.add((today, _install_hash(today, install_id, ip)))
        else:  # scraper
            entry[3] += 1
            h_entry[3] += 1

        entry[4] += max(0, int(bytes_sent))

        ref_dom = _extract_ref_domain(referer)
        if ref_dom and kind == "browser":
            _REF_BUF[(today, ref_dom)] = _REF_BUF.get((today, ref_dom), 0) + 1

        if len(_HIT_BUF) >= 20 or (now_mono - _LAST_FLUSH) >= 10.0:
            flush_locked()


def get_summary(conn, days: int = 7) -> dict:
    with _LOCK:
        flush_locked()
    today = dt.datetime.now(dt.timezone.utc).date()
    since = today - dt.timedelta(days=days - 1)

    totals = db.query_one(
        conn,
        """
        SELECT
            COALESCE(SUM(CASE WHEN day = %s AND path NOT LIKE 'kpac:%%' AND path != '/login' THEN hits ELSE 0 END), 0) AS views_today,
            COALESCE(SUM(CASE WHEN path NOT LIKE 'kpac:%%' AND path != '/login' THEN hits ELSE 0 END), 0) AS views_7d,
            COALESCE(SUM(CASE WHEN path NOT LIKE 'kpac:%%' THEN app_client_hits ELSE 0 END), 0) AS app_client_7d,
            COALESCE(SUM(CASE WHEN path LIKE 'kpac:%%' THEN app_client_hits ELSE 0 END), 0) AS pkg_installs_7d,
            COALESCE(SUM(CASE WHEN path LIKE 'kpac:%%' THEN hits ELSE 0 END), 0) AS ext_downloads_7d,
            COALESCE(SUM(bot_hits), 0) AS bots_7d,
            COALESCE(SUM(scraper_hits), 0) AS scrapers_7d,
            COALESCE(SUM(bytes_sent), 0) AS bytes_7d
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
    installs_7d = db.query_scalar(
        conn, "SELECT COUNT(*) FROM site_daily_installs WHERE day >= %s", (since,)
    ) or 0

    top_pages = db.query(
        conn,
        """
        SELECT path,
               SUM(hits) AS hits,
               SUM(bot_hits) AS bot_hits,
               SUM(scraper_hits) AS scraper_hits
          FROM site_daily_hits
         WHERE day >= %s AND path NOT LIKE 'kpac:%%' AND path != '/login'
         GROUP BY path
         ORDER BY hits DESC, bot_hits DESC
         LIMIT 12
        """,
        (since,),
    )
    top_kpacs = db.query(
        conn,
        """
        SELECT SUBSTRING(path FROM 6) AS package,
               SUM(app_client_hits) AS native_installs,
               SUM(hits) AS external_downloads,
               SUM(bytes_sent) AS bytes_sent
          FROM site_daily_hits
         WHERE day >= %s AND path LIKE 'kpac:%%'
         GROUP BY path
         ORDER BY (SUM(app_client_hits) + SUM(hits)) DESC
         LIMIT 12
        """,
        (since,),
    )
    top_referrers = db.query(
        conn,
        """
        SELECT domain, SUM(hits) AS hits
          FROM site_daily_referrers
         WHERE day >= %s
         GROUP BY domain
         ORDER BY hits DESC
         LIMIT 10
        """,
        (since,),
    )
    hourly_today = db.query(
        conn,
        """
        SELECT hour, browser_hits, app_hits, bot_hits, scraper_hits
          FROM site_hourly_hits
         WHERE day = %s
         ORDER BY hour ASC
        """,
        (today,),
    )
    return {
        "views_today": int(totals.get("views_today") or 0),
        "views_7d": int(totals.get("views_7d") or 0),
        "uniques_today": int(uniques_today),
        "uniques_7d": int(uniques_7d),
        "app_client_7d": int(totals.get("app_client_7d") or 0),
        "installs_7d": int(installs_7d),
        "pkg_installs_7d": int(totals.get("pkg_installs_7d") or 0),
        "ext_downloads_7d": int(totals.get("ext_downloads_7d") or 0),
        "bots_7d": int(totals.get("bots_7d") or 0),
        "scrapers_7d": int(totals.get("scrapers_7d") or 0),
        "bytes_mb_7d": round(int(totals.get("bytes_7d") or 0) / (1024.0 * 1024.0), 1),
        "top_pages": top_pages,
        "top_kpacs": top_kpacs,
        "top_referrers": top_referrers,
        "hourly_today": hourly_today,
    }

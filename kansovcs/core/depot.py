"""Kanso Depot — lightweight .kpac app store catalog & OS version checking."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Optional

from . import db


_UI_TIER_LABELS = {
    "native": "Kanso Native",
    "port": "Integrated Port",
    "cli": "CLI / Terminal",
    "lib": "System Library",
    "flagged": "Low Integration",
}

_PORT_PACKAGES = {
    "ardour",
    "iceweasel",
    "libreoffice",
    "mailhound",
    "kanso-sdk",
}

# Essential & Featured on the store page, in that page's order.
# The packages API sends the same set as featured=true.
_FEATURED_ORDER = (
    "icon-o-matic",
    "kasen",
    "mediaplayer",
    "lanterna",
    "localsend",
    "teslaviewer",
    "sotoportego",
    "atomo123",
    "moe",
    "stylededit",
    "cortex",
    "iceweasel",
    "kanso2048",
    "beohms",
)
_FEATURED_PACKAGES = set(_FEATURED_ORDER)

_FLAGGED_PACKAGES: set[str] = set()

_ORIGIN_OVERRIDES = {
    "7zip": "https://7-zip.org/",
    "abook": "/repo/Kanso-App-Store",
    "ardour": "https://ardour.org/",
    "atomo123": "https://github.com/atomozero/Atomo123",
    "btop": "https://github.com/aristocratos/btop",
    "deskbarpreferences": "/repo/KansoOS",
    "dock8": "/repo/Kanso-App-Store",
    "drumku": "/repo/KansoOS",
    "fd": "https://github.com/sharkdp/fd",
    "fzf": "https://github.com/junegunn/fzf",
    "genesiscommander": "/repo/Kanso-App-Store",
    "kanso-sdk": "/repo/Kanso-App-Store",
    "kasen": "/repo/KansoOS",
    "lanterna": "https://github.com/atomozero/LANterna",
    "libreoffice": "https://www.libreoffice.org/",
    "localsend": "https://github.com/atomozero/LocalSend",
    "mailhound": "/repo/Kanso-App-Store",
    "matchingcolumns": "/repo/Kanso-App-Store",
    "moe": "https://github.com/atomozero/Moe-AI",
    "mtr": "https://www.bitwizard.nl/mtr/",
    "namku": "/repo/KansoOS",
    "namp": "/repo/KansoOS",
    "ncdu": "https://dev.yorhel.nl/ncdu",
    "people2vcard": "/repo/KansoOS",
    "physics2d": "/repo/Kanso-App-Store",
    "pow2": "/repo/Kanso-App-Store",
    "rktuner": "/repo/KansoOS",
    "simplebackupqueue": "/repo/KansoOS",
    "sotoportego": "https://github.com/atomozero/Sotoportego",
    "textsearch": "/repo/KansoOS",
    "teslaviewer": "https://github.com/atomozero/TeslaViewer",
    "trackerpreferences": "/repo/KansoOS",
    "vcard2people": "/repo/KansoOS",
}

_SUMMARY_OVERRIDES = {
    "abook": "Address book and personal contact manager",
    "aboutsystem": "Inspect OS version, CPU, memory, and hardware details",
    "activitymonitor": "Live CPU, memory, disk, and network activity graphs",
    "aesaddon": "Tracker add-on for fast AES file encryption",
    "appearance": "Configure system fonts, colors, decorators, and UI look",
    "atomo123": "Office spreadsheet and formula calc",
    "ardour": "Digital audio workstation and multitrack recorder",
    "autoraise": "Automatically raise windows when hovered by the pointer",
    "backgrounds": "Set desktop wallpaper images and per-workspace colors",
    "bafx": "Dual-pane file manager and archive utility",
    "bamkeys": "Keyboard shortcut and hotkey configuration utility",
    "bdhcalc": "Binary, decimal, and hexadecimal programmer calculator",
    "becheckers": "Classic board game of checkers for KansoOS",
    "beostilink": "TI graphing calculator link and transfer utility",
    "bluetooth": "Manage Bluetooth adapters and paired wireless devices",
    "bookmarkconverter": "Convert browser bookmarks between formats",
    "brie": "BeOS/Kanso Resource and Interface Editor",
    "bsnow": "Festive falling snow desktop overlay",
    "charactermap": "Browse and copy Unicode glyphs and special symbols",
    "chart": "Interactive 2D data plotting and charting utility",
    "clipup": "System clipboard history manager and quick-paste tray",
    "clock": "Analog and digital desktop clock",
    "codycam": "Webcam capture and periodic snapshot uploader",
    "colors": "RGB/HSV color picker and screen eyedropper",
    "connect4": "Four-in-a-row strategy board game",
    "conway": "Conway's Game of Life cellular automaton simulator",
    "copynametoclipboard": "Tracker add-on to copy selected file paths",
    "cortex": "Visual audio and media node graph routing studio",
    "datatranslations": "Configure system image and media format translators",
    "debugmonitor": "Inspect live system debug output and syslog streams",
    "deskbarpreferences": "Configure Deskbar position, clock, and tray behavior",
    "deskcalc": "Lightweight scientific and RPN desktop calculator",
    "desknotes": "Sticky notes for the KansoOS desktop",
    "devices": "Hierarchical hardware and PCI/USB device tree viewer",
    "diskprobe": "Low-level disk sector and file attribute hex editor",
    "diskusage": "Treemap and pie-chart disk space analyzer",
    "dock8": "Compact application dock and workspace switcher",
    "drivesetup": "Partition, format, and initialize storage drives",
    "expander": "Extract .tar, .zip, .kpac, and compressed archives",
    "filecropper": "Batch crop and resize images via Tracker",
    "filetypes": "Manage MIME types, icons, and default app bindings",
    "fontdemo": "Preview installed fonts, kerning, and anti-aliasing",
    "fortuna": "Fortune cookie and quote viewer",
    "genesiscommander": "Keyboard-driven dual-pane file commander",
    "gloom3d": "Lightweight 3D maze and retro renderer demo",
    "gradients": "Interactive color gradient generator and previewer",
    "haikuwebsearch": "Quick desktop search launcher for web queries",
    "hdialog": "Scriptable native dialog helper for shell workflows",
    "icon-o-matic": "Vector icon editor for HVIF and SVG system icons",
    "input": "Configure mouse, touchpad, and keyboard preferences",
    "installer": "Graphical .kpac and system installation utility",
    "joystickutilizer": "Test, calibrate, and map game controllers",
    "kanso2048": "Sliding-tile 2048 number puzzle game",
    "keycursor": "Keyboard-driven mouse pointer control utility",
    "keymap": "Configure keyboard layout and dead-key mappings",
    "keymapswitcher": "Deskbar applet to switch active keyboard layouts",
    "lanterna": "See every device on your LAN",
    "launchbox": "Floating quick-launch button pad for favorite apps",
    "libreoffice": "Full-featured office productivity suite",
    "locale": "Configure system language, number, and date formatting",
    "localsend": "Share files with devices on your LAN",
    "magnify": "Screen magnifier and pixel-level color inspector",
    "mailhound": "Full-featured desktop email client",
    "mandelbrot": "Interactive Mandelbrot and Julia fractal explorer",
    "matchingcolumns": "Tile-matching arcade puzzle game",
    "media": "Configure audio/video hardware, mixers, and routing",
    "mediaconverter": "Transcode audio and video files between formats",
    "mediaplayer": "Native audio and video media player",
    "memochip": "Quick desktop memo and reminder utility",
    "midiplayer": "Play standard MIDI files through the system synthesizer",
    "moe": "Desktop mascot that sits on the active window",
    "musiccollection": "Catalog and organize your local music library",
    "network": "Configure Ethernet, Wi-Fi, IPv4/IPv6, and DNS settings",
    "networkstatus": "Deskbar tray applet showing live network link state",
    "nightandday": "World timezone and daylight terminator map",
    "notifications": "Configure desktop notification banners and timeouts",
    "overlayimage": "Composite and watermark images using Tracker add-ons",
    "pad": "Minimalist distraction-free plain text scratchpad",
    "pairs": "Classic memory card-matching game",
    "patchbay": "Connect MIDI inputs, outputs, and software synths",
    "peggy": "Peg solitaire board puzzle game",
    "people": "Contact card viewer and attribute-based address book",
    "people2vcard": "Export People contact files to standard vCard (.vcf)",
    "physics2d": "Interactive 2D rigid-body physics sandbox",
    "playground": "Interactive graphics and drawing API sandbox",
    "poorman": "Simple built-in local HTTP web server",
    "pow2": "Powers-of-two sliding tile puzzle game",
    "powerstatus": "Deskbar battery level and AC power monitor",
    "printers": "Configure local and network printers and print queues",
    "processcontroller": "Deskbar applet to monitor and manage running processes",
    "pulse": "Deskbar CPU core load meter",
    "querywatcher": "Live Tracker query monitor for saved filesystem searches",
    "randomizer": "Random number, dice, and list-shuffling utility",
    "rawaes": "Encrypt and decrypt files with AES from Tracker",
    "remember": "Lightweight task and reminder checklist",
    "rename": "Batch file renaming utility with pattern rules",
    "resedit": "Inspect and edit binary resource (.rsrc) files",
    "romannumbers": "Convert between Arabic and Roman numerals",
    "runprogram": "Quick application and command launcher dialog",
    "screen": "Configure display resolution, refresh rate, and monitors",
    "screenshot": "Capture full screen, window, or region screenshots",
    "serialconnect": "Native serial port terminal for UART and embedded boards",
    "serviceswatcher": "Inspect and control background system services",
    "shortcuts": "Bind custom global keyboard shortcuts to actions",
    "showimage": "Fast native image viewer with slideshow and basic edits",
    "shredder": "Securely overwrite and delete sensitive files",
    "simplebackupqueue": "Queue and run incremental file backup jobs",
    "slayer": "Process inspector and thread manager",
    "soundrecorder": "Record, trim, and play back audio clips",
    "sounds": "Assign audio cues to desktop and system events",
    "sotoportego": "VPN client for OpenVPN, WireGuard, and Tailscale",
    "stylededit": "Lightweight native rich-text and code editor",
    "sudoku": "Classic 9x9 Sudoku logic puzzle",
    "superprefs": "Unified launcher for all system preference panels",
    "switcher": "Quick window and application switcher",
    "systeminfo": "Detailed hardware, kernel, and uptime diagnostics",
    "teslaviewer": "Review Tesla Sentry and dashcam video recordings",
    "textsearch": "Fast grep-powered text search across folders",
    "time": "Configure system date, time, NTP, and timezone",
    "timetracker": "Track project hours and task timers",
    "tipster": "Daily KansoOS and BeOS productivity tips",
    "trackerpreferences": "Configure Tracker file manager views and behavior",
    "universalscroller": "Smooth universal scroll-wheel and trackpad tuning",
    "users": "Manage local user accounts and App Jail permissions",
    "vcard2people": "Import standard vCard (.vcf) contacts into People",
    "virtualmemory": "Configure swap and virtual memory limits",
    "weather": "Desktop weather forecast viewer",
    "webwatch": "Monitor websites for updates and availability",
    "whereismymouse": "Highlight pointer location with an on-screen ring",
    "wordclock": "Typography-based clock displaying time in words",
    "workspacenumber": "Deskbar indicator showing the active workspace",
    "workspaces": "Configure virtual desktop count and grid layout",
    "zookeeper": "Inspect live system objects, ports, and semaphores",
}


def _classify_ui_tier(name: str, category: str) -> str:
    low = name.lower()
    if low in _FLAGGED_PACKAGES:
        return "flagged"
    if category == "System Libraries":
        return "lib"
    if category == "Command-line Tools":
        return "cli"
    if low in _PORT_PACKAGES:
        return "port"
    return "native"


def _parse_json_list(val) -> list:
    if not val:
        return []
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []
    return val if isinstance(val, list) else []


def _pkg_download_url(os_version: str, arch: str, filename: str) -> str:
    return f"/depot/files/{os_version}/{arch}/{filename}"


def _format_pkg(row: dict) -> dict:
    deps = _parse_json_list(row.get("depends"))
    provides = _parse_json_list(row.get("provides"))
    requires = _parse_json_list(row.get("requires"))
    conflicts = _parse_json_list(row.get("conflicts"))
    replaces = _parse_json_list(row.get("replaces"))
    name = row["name"]
    version = row["version"]
    if not provides:
        provides = [{"name": name, "op": "=", "version": version, "expr": f"{name} = {version}"}]
    if not requires and deps:
        requires = [{"name": d, "op": "", "version": "", "expr": d} for d in deps]
    low_name = name.lower()
    raw_summary = (row.get("summary") or "").strip()
    summary = _SUMMARY_OVERRIDES.get(low_name) or raw_summary or name
    scanned_origin = (row.get("origin_url") or "").strip()
    origin_override = _ORIGIN_OVERRIDES.get(low_name, "")
    # The recipe beside moe is Okada Jun's 1.1, not this Moe-AI package.
    if low_name == "moe" and origin_override:
        origin_url = origin_override
    else:
        origin_url = scanned_origin or origin_override
    ui_tier = _classify_ui_tier(name, row["category"])
    return {
        "name": name,
        "version": version,
        "os_version": row["os_version"],
        "arch": row["arch"],
        "category": row["category"],
        "summary": summary,
        "description": row["description"],
        "filename": row["filename"],
        "size_bytes": int(row["size_bytes"]),
        "sha256": row["sha256"],
        "depends": deps,
        "provides": provides,
        "requires": requires,
        "conflicts": conflicts,
        "replaces": replaces,
        "signature": row.get("signature") or "",
        "origin_url": origin_url,
        "ui_tier": ui_tier,
        "ui_tier_label": _UI_TIER_LABELS[ui_tier],
        "featured": low_name in _FEATURED_PACKAGES,
        "download_url": _pkg_download_url(row["os_version"], row["arch"], row["filename"]),
        "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else "",
    }


def ordered_featured(packages: list[dict]) -> list[dict]:
    rank = {name: i for i, name in enumerate(_FEATURED_ORDER)}
    picked = [p for p in packages if p.get("featured")]
    picked.sort(key=lambda p: rank.get(str(p.get("name", "")).lower(), len(rank)))
    return picked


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
               filename, size_bytes, sha256, depends, provides, requires,
               conflicts, replaces, signature, origin_url, updated_at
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
               filename, size_bytes, sha256, depends, provides, requires,
               conflicts, replaces, signature, origin_url, updated_at
          FROM depot_packages
         WHERE name = %s AND os_version = %s AND arch = %s
        """,
        (name, os_version, arch),
    )
    return _format_pkg(row) if row else None


_VERSION_PART = re.compile(r"[0-9]+|[A-Za-z]+|~|\^")
_PART_TILDE = 0
_PART_END = 1
_PART_CARET = 2
_PART_LETTERS = 3
_PART_NUMBER = 4


def _version_parts(text: str) -> tuple:
    parts = []
    for part in _VERSION_PART.findall(text):
        if part == "~":
            parts.append((_PART_TILDE,))
        elif part == "^":
            parts.append((_PART_CARET,))
        elif part.isdigit():
            parts.append((_PART_NUMBER, int(part)))
        else:
            parts.append((_PART_LETTERS, part))
    parts.append((_PART_END,))
    return tuple(parts)


def version_key(version: str) -> tuple:
    """Sort key for package versions, oldest first.

    The order is the one of Kanso's App Store program (libsolv, RPM rules):
    numbers count as numbers, so 1.10 is newer than 1.9. If the site had
    another order, it would offer one version and the PC would want another.
    """
    epoch, colon, rest = version.partition(":")
    if not colon or not epoch.isdigit():
        epoch, rest = "0", version
    main, _, release = rest.partition("-")
    return (int(epoch), _version_parts(main), _version_parts(release))


def newest_packages(packages: list[dict]) -> list[dict]:
    """One entry for each name and architecture, the newest. Sorted by name."""
    newest: dict[tuple, dict] = {}
    for package in packages:
        key = (package["name"], package["arch"])
        current = newest.get(key)
        if current is None or version_key(package["version"]) >= version_key(current["version"]):
            newest[key] = package
    return [newest[key] for key in sorted(newest)]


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
    provides: list[dict] | None = None,
    requires: list[dict] | None = None,
    conflicts: list[dict] | None = None,
    replaces: list[dict] | None = None,
    signature: str = "",
    origin_url: str = "",
) -> None:
    db.execute(
        conn,
        """
        INSERT INTO depot_packages
            (name, version, os_version, arch, category, summary, description,
             filename, size_bytes, sha256, depends, provides, requires,
             conflicts, replaces, signature, origin_url, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, NOW())
        ON CONFLICT (name, os_version, arch) DO UPDATE SET
            version = EXCLUDED.version,
            category = EXCLUDED.category,
            summary = EXCLUDED.summary,
            description = EXCLUDED.description,
            filename = EXCLUDED.filename,
            size_bytes = EXCLUDED.size_bytes,
            sha256 = EXCLUDED.sha256,
            depends = EXCLUDED.depends,
            provides = EXCLUDED.provides,
            requires = EXCLUDED.requires,
            conflicts = EXCLUDED.conflicts,
            replaces = EXCLUDED.replaces,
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
            json.dumps(provides or []),
            json.dumps(requires or []),
            json.dumps(conflicts or []),
            json.dumps(replaces or []),
            signature,
            origin_url,
        ),
    )

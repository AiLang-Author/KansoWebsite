"""Index signed .kpac packages in static/depot/<os_version>/<arch>/ into PostgreSQL.

Reads name, version, architecture, summary, dependencies, and the KSIG Ed25519
signature directly from inside each .kpac binary. Refuses unsigned packages or
packages whose Ed25519 signature fails verification against the trusted public key.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import struct
import sys
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from kansovcs.core import db, depot, objects as obj_store, repo as repo_mod

DEFAULT_PUBKEY_HEX = "d3915ca22cd7fd22d65ea80f34ba43bee48fe344f1691853c8c39b9f10ac20ef"
DEFAULT_PUBKEY_FINGERPRINT = "c59825f50abbdf927df612060c3786b28fd8b043627d2269076065c84424f5c1"
_KPAC_HEADER_SIZE = 176
_KPAC_FLAG_SIG = 0x1
_HOMEPAGE_RE = re.compile(r'^\s*HOMEPAGE\s*=\s*["\']([^"\']+)["\']', re.M)

_CATEGORY_EXACT = {
    # Internet & Networking
    "iceweasel": "Internet & Networking",
    "mailhound": "Internet & Networking",
    "haikuwebsearch": "Internet & Networking",
    "poorman": "Internet & Networking",
    "webwatch": "Internet & Networking",
    "weather": "Internet & Networking",
    "networkstatus": "Internet & Networking",
    "lanterna": "Internet & Networking",
    "localsend": "Internet & Networking",
    "sotoportego": "Internet & Networking",
    # Multimedia & Audio (players, DAWs, amp sims, MIDI)
    "cinema": "Multimedia & Audio",
    "teslaviewer": "Multimedia & Audio",
    "ardour": "Multimedia & Audio",
    "kasen": "Multimedia & Audio",
    "namku": "Multimedia & Audio",
    "mediaplayer": "Multimedia & Audio",
    "mediaconverter": "Multimedia & Audio",
    "midiplayer": "Multimedia & Audio",
    "musiccollection": "Multimedia & Audio",
    "soundrecorder": "Multimedia & Audio",
    "patchbay": "Multimedia & Audio",
    "codycam": "Multimedia & Audio",
    "media": "Multimedia & Audio",
    "sounds": "Multimedia & Audio",
    # Productivity & Office
    "atomo123": "Productivity & Office",
    "libreoffice": "Productivity & Office",
    "stylededit": "Productivity & Office",
    "abook": "Productivity & Office",
    "deskcalc": "Productivity & Office",
    "desknotes": "Productivity & Office",
    "bdhcalc": "Productivity & Office",
    "bookmarkconverter": "Productivity & Office",
    "people": "Productivity & Office",
    "people2vcard": "Productivity & Office",
    "vcard2people": "Productivity & Office",
    "pad": "Productivity & Office",
    "memochip": "Productivity & Office",
    "timetracker": "Productivity & Office",
    "remember": "Productivity & Office",
    "clock": "Productivity & Office",
    "wordclock": "Productivity & Office",
    "romannumbers": "Productivity & Office",
    # Graphics & Design
    "icon-o-matic": "Graphics & Design",
    "showimage": "Graphics & Design",
    "filecropper": "Graphics & Design",
    "colors": "Graphics & Design",
    "gradients": "Graphics & Design",
    "overlayimage": "Graphics & Design",
    "fontdemo": "Graphics & Design",
    "screenshot": "Graphics & Design",
    "magnify": "Graphics & Design",
    "charactermap": "Graphics & Design",
    "peggy": "Graphics & Design",
    # Development & Engineering
    "kanso-sdk": "Development & Engineering",
    "beohms": "Development & Engineering",
    "resedit": "Development & Engineering",
    "debugmonitor": "Development & Engineering",
    "brie": "Development & Engineering",
    "physics2d": "Development & Engineering",
    "mandelbrot": "Development & Engineering",
    "playground": "Development & Engineering",
    "zookeeper": "Development & Engineering",
    # Games
    "kanso2048": "Games",
    "becheckers": "Games",
    "connect4": "Games",
    "conway": "Games",
    "gloom3d": "Games",
    "pairs": "Games",
    "pow2": "Games",
    "sudoku": "Games",
    "fortuna": "Games",
    "bsnow": "Games",
    "matchingcolumns": "Games",
    # System & Utilities
    "moe": "System & Utilities",
}


_PORTS_DIR_MAP = {
    "sys-libs": "System Libraries",
    "dev-libs": "System Libraries",
    "media-libs": "System Libraries",
    "net-libs": "System Libraries",
    "x11-libs": "System Libraries",
    "net-": "Internet & Networking",
    "www-": "Internet & Networking",
    "mail-": "Internet & Networking",
    "media-gfx": "Graphics & Design",
    "media-": "Multimedia & Audio",
    "app-office": "Productivity & Office",
    "app-text": "Productivity & Office",
    "app-editors": "Productivity & Office",
    "dev-": "Development & Engineering",
    "sci-": "Development & Engineering",
    "games-": "Games",
    "app-arch": "System & Utilities",
    "app-admin": "System & Utilities",
    "sys-": "System & Utilities",
}


def _category_from_ports_path(path: str) -> str:
    top = path.split("/", 1)[0].lower()
    for prefix, cat in _PORTS_DIR_MAP.items():
        if top.startswith(prefix):
            return cat
    return ""


def _classify_package(name: str, summary: str, kind: str, repo_category: str = "") -> str:
    if kind == "cli":
        return "Command-line Tools"
    if kind == "lib":
        return "System Libraries"
    low_name = name.lower()
    if low_name in _CATEGORY_EXACT:
        return _CATEGORY_EXACT[low_name]
    if repo_category:
        return repo_category
    if low_name.endswith(("-libs", "-lib", "-devel")) or (
        low_name.startswith("lib") and not low_name.startswith("libre")
    ):
        return "System Libraries"
    low_sum = summary.lower()
    if any(k in low_sum for k in ("browser", "mail", "http", "web ", "irc", "ftp", "ssh")):
        return "Internet & Networking"
    if any(k in low_sum for k in ("audio", "video", "music", "midi", "amp", "daw", "multitrack", "sound", "player")):
        return "Multimedia & Audio"
    if any(k in low_sum for k in ("office", "editor", "note", "calc", "calendar", "contact", "text")):
        return "Productivity & Office"
    if any(k in low_sum for k in ("image", "paint", "draw", "icon", "photo", "color", "font")):
        return "Graphics & Design"
    if any(k in low_sum for k in ("compiler", "sdk", "debug", "resistor", "circuit", "code", "git")):
        return "Development & Engineering"
    if any(k in low_sum for k in ("game", "puzzle", "chess", "sudoku", "2048")):
        return "Games"
    return "System & Utilities"


def _build_origin_index(conn, objects_dir: str) -> tuple[dict[str, str], dict[str, str]]:
    """Build ({pkg: origin_url}, {pkg: category}) from Kanso-Ports recipes and KansoOS."""
    origins: dict[str, str] = {}
    categories: dict[str, str] = {}

    kanso_repo = repo_mod.get_repo(conn, "KansoOS")
    if kanso_repo:
        ktree = repo_mod.get_branch_tree(conn, kanso_repo["repo_id"], "main")
        for path in ktree:
            parts = path.split("/")
            if len(parts) >= 4 and parts[0] == "src" and parts[1] == "kanso" and parts[2] in ("apps", "preferences"):
                app_key = parts[3].lower()
                origins.setdefault(app_key, "/repo/KansoOS")
                if parts[2] == "preferences":
                    categories.setdefault(app_key, "System & Utilities")

    ports_repo = repo_mod.get_repo(conn, "Kanso-Ports")
    if ports_repo and os.path.isdir(objects_dir):
        ptree = repo_mod.get_branch_tree(conn, ports_repo["repo_id"], "master")
        for path, blob_hash in ptree.items():
            if not path.endswith(".recipe"):
                continue
            fname = os.path.basename(path)
            pkg_key = fname.rsplit("-", 1)[0].lower() if "-" in fname else fname[:-7].lower()
            folder_key = os.path.basename(os.path.dirname(path)).lower()
            url = f"/repo/Kanso-Ports/blob/master/{path}"
            try:
                raw = obj_store.read_blob(objects_dir, blob_hash)
                if raw:
                    m = _HOMEPAGE_RE.search(raw.decode("utf-8", errors="ignore"))
                    if m and m.group(1).startswith(("http://", "https://")):
                        url = m.group(1).strip()
            except Exception:
                pass
            origins.setdefault(pkg_key, url)
            origins.setdefault(folder_key, url)
            cat = _category_from_ports_path(path)
            if cat:
                categories.setdefault(pkg_key, cat)
                categories.setdefault(folder_key, cat)

    return origins, categories


def _parse_and_verify_kpac(path: str, pubkey: Ed25519PublicKey, pubkey_hex: str) -> dict:
    with open(path, "rb") as f:
        data = f.read()

    if len(data) < _KPAC_HEADER_SIZE:
        raise ValueError("file smaller than 176-byte KPAC header")

    magic, ver, hdr_size, flags = struct.unpack_from("<4sHHI", data, 0)
    if magic != b"KPAC" or ver != 1 or hdr_size != _KPAC_HEADER_SIZE:
        raise ValueError("invalid KPAC header")
    if (flags & _KPAC_FLAG_SIG) == 0:
        raise ValueError("unsigned package (signature flag clear)")

    res_count, _app_count, res_off, res_bytes = struct.unpack_from("<IIQQ", data, 32)
    id_off, id_bytes, sig_off = struct.unpack_from("<QQQ", data, 72)

    if sig_off > len(data) or len(data) - sig_off < 12:
        raise ValueError("missing or truncated KSIG trailer")
    sig_magic, sig_ver, sig_alg, key_len, sig_len = struct.unpack_from("<4sHHHH", data, sig_off)
    if sig_magic != b"KSIG" or sig_ver != 1 or sig_alg != 1 or key_len > 32 or sig_len != 64:
        raise ValueError("malformed KSIG trailer")
    if sig_off + 12 + key_len + sig_len != len(data):
        raise ValueError("KSIG length mismatch")

    key_id = data[sig_off + 12 : sig_off + 12 + key_len]
    signature = data[sig_off + 12 + key_len :]
    try:
        pubkey.verify(signature, data[:sig_off])
    except InvalidSignature as exc:
        raise ValueError("Ed25519 signature verification failed") from exc

    if id_off != _KPAC_HEADER_SIZE or id_off + id_bytes > len(data):
        raise ValueError("invalid identity span")
    name_len, ver_len, arch_len, sum_len = struct.unpack_from("<HHHH", data, id_off)
    pos = id_off + 8
    end = id_off + id_bytes
    if pos + name_len + ver_len + arch_len + sum_len > end:
        raise ValueError("identity length mismatch")
    name = data[pos : pos + name_len].decode("utf-8", errors="strict")
    pos += name_len
    version = data[pos : pos + ver_len].decode("utf-8", errors="strict")
    pos += ver_len
    arch = data[pos : pos + arch_len].decode("utf-8", errors="strict")
    pos += arch_len
    summary = data[pos : pos + sum_len].decode("utf-8", errors="strict")
    pos += sum_len
    kind = "app"
    if pos != end:
        # Optional tail: u16 length 3 and the bytes "cli" or "lib".
        if end - pos != 5:
            raise ValueError("identity length mismatch")
        tail_len = struct.unpack_from("<H", data, pos)[0]
        tail_bytes = data[pos + 2 : pos + 5]
        if tail_len != 3 or tail_bytes not in (b"cli", b"lib"):
            raise ValueError("identity length mismatch")
        kind = tail_bytes.decode("ascii")

    _OP_MAP = {0: "", 1: "=", 2: ">=", 3: "<=", 4: ">", 5: "<", 6: "!="}
    depends: list[str] = []
    provides: list[dict] = []
    requires: list[dict] = []
    conflicts: list[dict] = []
    replaces: list[dict] = []
    if res_count > 0:
        if res_off + res_bytes > len(data):
            raise ValueError("invalid resolvables span")
        rpos = res_off
        for _ in range(res_count):
            rkind, op_code, rn_len, rv_len, _reserved = struct.unpack_from("<BBHHH", data, rpos)
            rpos += 8
            rname = data[rpos : rpos + rn_len].decode("utf-8", errors="strict")
            rver = data[rpos + rn_len : rpos + rn_len + rv_len].decode("utf-8", errors="strict")
            rpos += rn_len + rv_len
            op_str = _OP_MAP.get(op_code, "")
            expr = f"{rname} {op_str} {rver}".strip() if (rver and op_str) else (f"{rname} {rver}".strip() if rver else rname)
            entry = {"name": rname, "op": op_str, "version": rver, "expr": expr}
            if rkind == 1:
                provides.append(entry)
            elif rkind == 2:
                requires.append(entry)
                depends.append(rname)
            elif rkind == 3:
                conflicts.append(entry)
            elif rkind == 4:
                replaces.append(entry)

    if not any(p["name"] == name for p in provides):
        provides.insert(0, {"name": name, "op": "=", "version": version, "expr": f"{name} = {version}"})

    key_id_str = key_id.decode("utf-8", errors="replace") if key_id else DEFAULT_PUBKEY_FINGERPRINT[:16]
    return {
        "name": name,
        "version": version,
        "arch": arch,
        "summary": summary,
        "kind": kind,
        "depends": depends,
        "provides": provides,
        "requires": requires,
        "conflicts": conflicts,
        "replaces": replaces,
        "key_id": key_id_str,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Scan signed .kpac files into Kanso Depot DB.")
    ap.add_argument("--os-version", default="2026.4")
    ap.add_argument("--arch", default="x86_64")
    ap.add_argument("--dir", default="", help="Override package directory")
    ap.add_argument("--pubkey", default=os.environ.get("KANSO_DEPOT_PUBKEY", DEFAULT_PUBKEY_HEX))
    args = ap.parse_args()

    pubkey_hex = args.pubkey.strip().lower()
    pubkey = Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex))

    pkg_dir = args.dir or os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "static", "depot", args.os_version, args.arch)
    )
    if not os.path.isdir(pkg_dir):
        print(f"[depot] Directory not found: {pkg_dir}")
        return 0

    conn = db.connect()
    indexed = 0
    rejected = 0
    objects_dir = os.environ.get(
        "KANSOVCS_OBJECTS_DIR",
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "objects")),
    )
    try:
        origins, repo_categories = _build_origin_index(conn, objects_dir)
        db.execute(
            conn,
            "INSERT INTO depot_releases (os_version, latest_os) VALUES (%s, %s) ON CONFLICT (os_version) DO NOTHING",
            (args.os_version, args.os_version),
        )
        for fname in sorted(os.listdir(pkg_dir)):
            if not fname.endswith(".kpac"):
                continue
            full_path = os.path.join(pkg_dir, fname)
            if not os.path.isfile(full_path):
                continue

            try:
                info = _parse_and_verify_kpac(full_path, pubkey, pubkey_hex)
            except Exception as exc:
                rejected += 1
                print(f"[depot] REJECTED {fname}: {exc}", file=sys.stderr)
                continue

            origin_url = origins.get(info["name"].lower(), "")
            category = _classify_package(
                info["name"],
                info["summary"],
                info.get("kind", "app"),
                repo_categories.get(info["name"].lower(), ""),
            )
            depot.upsert_package(
                conn,
                name=info["name"],
                version=info["version"],
                os_version=args.os_version,
                arch=info["arch"],
                category=category,
                summary=info["summary"],
                description="",
                filename=fname,
                size_bytes=info["size_bytes"],
                sha256=info["sha256"],
                depends=info["depends"],
                provides=info["provides"],
                requires=info["requires"],
                conflicts=info["conflicts"],
                replaces=info["replaces"],
                signature=info["key_id"],
                origin_url=origin_url,
            )
            indexed += 1
        print(f"[depot] Indexed {indexed} signed package(s), rejected {rejected} for {args.os_version}/{args.arch}")
    finally:
        conn.close()
    return 1 if rejected else 0


if __name__ == "__main__":
    raise SystemExit(main())

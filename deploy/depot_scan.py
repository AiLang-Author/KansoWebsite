"""Index .kpac packages in static/depot/<os_version>/<arch>/ into PostgreSQL."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from kansovcs.core import db, depot

_KPAC_NAME_RE = re.compile(r"^(.+?)-([0-9][A-Za-z0-9.+~_-]*?)(?:-(x86_64|x86|any|source))?\.kpac$")


def _parse_filename(fname: str) -> tuple[str, str]:
    m = _KPAC_NAME_RE.match(fname)
    if m:
        return m.group(1), m.group(2)
    stem = fname[:-5] if fname.endswith(".kpac") else fname
    return stem, "0.0.0"


def _sha256_file(path: str) -> tuple[str, int]:
    h = hashlib.sha256()
    total = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            total += len(chunk)
    return h.hexdigest(), total


def main() -> int:
    ap = argparse.ArgumentParser(description="Scan .kpac files into Kanso Depot DB.")
    ap.add_argument("--os-version", default="1.0.0")
    ap.add_argument("--arch", default="x86_64")
    ap.add_argument("--dir", default="", help="Override package directory")
    args = ap.parse_args()

    pkg_dir = args.dir or os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "static", "depot", args.os_version, args.arch)
    )
    if not os.path.isdir(pkg_dir):
        print(f"[depot] Directory not found: {pkg_dir}")
        return 0

    conn = db.connect()
    count = 0
    try:
        db.execute(
            conn,
            "INSERT INTO depot_releases (os_version) VALUES (%s) ON CONFLICT (os_version) DO NOTHING",
            (args.os_version,),
        )
        for fname in sorted(os.listdir(pkg_dir)):
            if not fname.endswith(".kpac"):
                continue
            full_path = os.path.join(pkg_dir, fname)
            if not os.path.isfile(full_path):
                continue

            name, version = _parse_filename(fname)
            meta = {}
            sidecar = full_path + ".json"
            if os.path.isfile(sidecar):
                with open(sidecar, "r", encoding="utf-8") as f:
                    meta = json.load(f)

            sha256, size_bytes = _sha256_file(full_path)
            depot.upsert_package(
                conn,
                name=meta.get("name", name),
                version=meta.get("version", version),
                os_version=args.os_version,
                arch=args.arch,
                category=meta.get("category", "Applications"),
                summary=meta.get("summary", f"{name} package for KansoOS {args.os_version}"),
                description=meta.get("description", ""),
                filename=fname,
                size_bytes=size_bytes,
                sha256=sha256,
                depends=meta.get("depends", []),
                signature=meta.get("signature", ""),
            )
            count += 1
        print(f"[depot] Indexed {count} package(s) for {args.os_version}/{args.arch}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

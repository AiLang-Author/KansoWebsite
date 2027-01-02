# tests/test_depot_versions.py
# Which file the store offers when several versions of a package are there.
# Needs no database.

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from kansovcs.core import depot

passed = failed = 0


def check(label, got, want):
    global passed, failed
    if got == want:
        passed += 1
        print(f"PASS {label}")
    else:
        failed += 1
        print(f"FAIL {label}: got {got!r}, want {want!r}")


# Older, newer.
PAIRS = [
    ("9.11.0.9", "9.11.0.15"),
    ("2026.4.9", "2026.4.10"),
    ("1.2", "1.2.1"),
    ("1.9", "1.10"),
    ("1.0a", "1.0b"),
    ("1.0~rc1", "1.0"),
    ("1.0", "1.0^git1"),
    ("1.0-1", "1.0-2"),
    ("9.0", "1:1.0"),
    ("1.0rc", "1.0.1"),
]
for older, newer in PAIRS:
    check(f"{older} < {newer}", depot.version_key(older) < depot.version_key(newer), True)
check("leading zeros do not count", depot.version_key("1.01"), depot.version_key("1.1"))


def package(name, version, arch="x86_64"):
    return {"name": name, "version": version, "arch": arch}


# In the order of the file names, as the scanner reads them.
FOUND = [
    package("mediawerks", "9.11.0.15"),
    package("mediawerks", "9.11.0.8"),
    package("mediawerks", "9.11.0.9"),
    package("ncdu", "1.20"),
    package("fonts", "2", "noarch"),
    package("fonts", "1", "x86_64"),
]
offered = [(p["name"], p["version"], p["arch"]) for p in depot.newest_packages(FOUND)]
check("one newest file for each package", offered, [
    ("fonts", "2", "noarch"),
    ("fonts", "1", "x86_64"),
    ("mediawerks", "9.11.0.15", "x86_64"),
    ("ncdu", "1.20", "x86_64"),
])
check("nothing found", depot.newest_packages([]), [])

print(f"\n{passed}/{passed + failed} passed")
sys.exit(1 if failed else 0)

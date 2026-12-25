# tests/test_depot_categories.py
# How the store scanner turns App Store repo paths into categories and links.
# Needs no database.

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from deploy import depot_scan as ds

FILES = {
    "Games/2pow/CMakeLists.txt": "kanso_port_program(Pow2\n    OUTPUT_NAME 2Pow\n)\n",
    "Games/2pow/2pow-1.2.2.recipe": "SUMMARY=x\n",
    "Files-Backup/simplebackup/CMakeLists.txt": "add_subdirectory(queue)\n",
    "Files-Backup/simplebackup/queue/CMakeLists.txt": 'kanso_port_program(Queue OUTPUT_NAME "SimpleBackupQueue")\n',
    "Desktop-Input/plain/plain-1.recipe": "SUMMARY=x\n",
    "Productivity-Office/assistant/README.md": "Assistant\n",
    "Unfinished/vlc/vlc-3.recipe": "",
    "shared/qt6/CMakeLists.txt": "kanso_port_program(Qt)\n",
    "README.md": "",
}
STORE = "/repo/Kanso-App-Store"

origins, cats = ds._index_app_store({p: p for p in FILES}, FILES.__getitem__)
passed = failed = 0


def check(label, got, want):
    global passed, failed
    if got == want:
        passed += 1
        print(f"PASS {label}")
    else:
        failed += 1
        print(f"FAIL {label}: got {got!r}, want {want!r}")


check("folder name", cats.get("2pow"), "Games")
check("program name", cats.get("pow2"), "Games")
check("nested program, quoted name", cats.get("simplebackupqueue"), "Files & Backup")
check("Unfinished is not in the store", "vlc" in cats, False)
check("shared is not in the store", "qt" in cats or "qt6" in cats, False)
check("recipe page", origins.get("pow2"), f"{STORE}/blob/master/Games/2pow/2pow-1.2.2.recipe")
check("recipe by folder name", origins.get("plain"), f"{STORE}/blob/master/Desktop-Input/plain/plain-1.recipe")
check("README when no recipe", origins.get("assistant"), f"{STORE}/blob/master/Productivity-Office/assistant/README.md")
check("repo page when neither", origins.get("simplebackup"), STORE)
check("folder beats guess", ds._classify_package("simplebackup", "music player", "app", cats["simplebackup"]), "Files & Backup")
check("OS app keeps its category", ds._classify_package("sudoku", "", "app"), "Games")
check("cli kind wins", ds._classify_package("2pow", "", "cli", "Games"), "Command-line Tools")

print(f"\n{passed}/{passed + failed} passed")
sys.exit(1 if failed else 0)

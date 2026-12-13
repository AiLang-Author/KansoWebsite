"""Generate the automated KansoOS Week in Review devlog entry."""
from __future__ import annotations

from kansovcs.core import db, devlog


def main() -> int:
    conn = None
    try:
        conn = db.connect()
    except Exception:
        conn = None
    try:
        post = devlog.generate_and_save(conn)
        print(
            f"[devlog] {post['week_key']} ({post['date_range']}): "
            f"{post['total_commits']} commits -> {post['title']}"
        )
    finally:
        if conn is not None:
            conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

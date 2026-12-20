# kansovcs/core/forum.py
# Lightweight forum logic with Kanso VCS tracker sidechaining.
# MIT License

from __future__ import annotations

import html
import os
import re
from typing import Optional

from . import db, objects as obj_store, repo as repo_mod, tracker as tk

MAX_TITLE = 200
MAX_BODY = 64_000
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10 MiB

_TEXT_EXTS = {".txt", ".log", ".crash", ".md", ".diff", ".patch", ".json", ".toml", ".yaml", ".yml", ".cfg", ".ini"}
_IMAGE_MIMES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
_TICKET_REF_RE = re.compile(r"(?:([A-Za-z0-9._-]+))?#(\d+)\b")


class ForumError(ValueError):
    pass


class ForumDenied(PermissionError):
    pass


def _clean_text(value: Optional[str], field: str, max_len: int, required: bool = True) -> str:
    text = (value or "").strip()
    if required and not text:
        raise ForumError(f"{field} is required.")
    if len(text) > max_len:
        raise ForumError(f"{field} exceeds {max_len} characters.")
    return text


def list_categories(conn) -> list[dict]:
    return db.query(conn, """
        SELECT c.*,
               (SELECT COUNT(*) FROM forum_threads t WHERE t.category_id = c.category_id) AS thread_count
          FROM forum_categories c
         ORDER BY c.sort_order ASC, c.category_id ASC
    """)


def get_category_by_slug(conn, slug: str) -> Optional[dict]:
    return db.query_one(conn, "SELECT * FROM forum_categories WHERE slug = %s", (slug,))


def list_threads(conn, category_slug: str = "", q: str = "", linked_only: bool = False, limit: int = 50) -> list[dict]:
    where = []
    params: list = []
    if category_slug:
        where.append("c.slug = %s")
        params.append(category_slug)
    if linked_only:
        where.append("t.linked_issue_id IS NOT NULL AND r.visibility = 'public'")
    if q:
        where.append("(t.title ILIKE %s OR t.body ILIKE %s)")
        like = f"%{q}%"
        params.extend([like, like])
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    params.append(limit)
    return db.query(conn, f"""
        SELECT t.*,
               c.slug AS category_slug,
               c.name AS category_name,
               u.username AS author_name,
               u.role AS author_role,
               CASE WHEN r.visibility = 'public' THEN r.name ELSE NULL END AS linked_repo_name,
               r.visibility AS linked_repo_visibility,
               CASE WHEN r.visibility = 'public' THEN i.number ELSE NULL END AS linked_issue_number,
               CASE WHEN r.visibility = 'public' THEN i.status ELSE NULL END AS linked_issue_status,
               CASE WHEN r.visibility = 'public' THEN i.title ELSE NULL END AS linked_issue_title
          FROM forum_threads t
          JOIN forum_categories c ON c.category_id = t.category_id
          JOIN repo_users u ON u.user_id = t.author_id
          LEFT JOIN repo_repositories r ON r.repo_id = t.linked_repo_id
          LEFT JOIN repo_issues i ON i.issue_id = t.linked_issue_id
         {clause}
         ORDER BY t.pinned DESC, t.updated_at DESC
         LIMIT %s
    """, tuple(params))


def get_thread(conn, thread_id: int) -> Optional[dict]:
    return db.query_one(conn, """
        SELECT t.*,
               c.slug AS category_slug,
               c.name AS category_name,
               u.username AS author_name,
               u.role AS author_role,
               CASE WHEN r.visibility = 'public' THEN r.name ELSE NULL END AS linked_repo_name,
               r.visibility AS linked_repo_visibility,
               CASE WHEN r.visibility = 'public' THEN i.number ELSE NULL END AS linked_issue_number,
               CASE WHEN r.visibility = 'public' THEN i.status ELSE NULL END AS linked_issue_status,
               CASE WHEN r.visibility = 'public' THEN i.title ELSE NULL END AS linked_issue_title,
               i.priority AS linked_issue_priority
          FROM forum_threads t
          JOIN forum_categories c ON c.category_id = t.category_id
          JOIN repo_users u ON u.user_id = t.author_id
          LEFT JOIN repo_repositories r ON r.repo_id = t.linked_repo_id
          LEFT JOIN repo_issues i ON i.issue_id = t.linked_issue_id
         WHERE t.thread_id = %s
    """, (thread_id,))


def list_posts(conn, thread_id: int) -> list[dict]:
    return db.query(conn, """
        SELECT p.*, u.username AS author_name, u.role AS author_role
          FROM forum_posts p
          JOIN repo_users u ON u.user_id = p.author_id
         WHERE p.thread_id = %s
         ORDER BY p.created_at ASC, p.post_id ASC
    """, (thread_id,))


def list_attachments(conn, thread_id: int) -> list[dict]:
    return db.query(conn, """
        SELECT a.*, u.username AS uploader_name
          FROM forum_attachments a
          JOIN repo_users u ON u.user_id = a.uploader_id
         WHERE a.thread_id = %s
         ORDER BY a.created_at ASC, a.attachment_id ASC
    """, (thread_id,))


def get_attachment(conn, thread_id: int, attachment_id: int) -> Optional[dict]:
    return db.query_one(conn, """
        SELECT * FROM forum_attachments
         WHERE thread_id = %s AND attachment_id = %s
    """, (thread_id, attachment_id))


def _resolve_public_issue(conn, user: Optional[dict], repo_name: str, issue_number: int) -> tuple[dict, dict]:
    r = repo_mod.get_repo(conn, repo_name)
    if not r or not tk.can_view(conn, r, user):
        raise ForumError(f"Repository '{repo_name}' not found.")
    issue = tk.get_ticket(conn, r["repo_id"], issue_number)
    if not issue:
        raise ForumError(f"Ticket #{issue_number} not found in '{repo_name}'.")
    return r, issue


def create_thread(
    conn,
    user: dict,
    category_slug: str,
    title: str,
    body: str,
    linked_repo_name: str = "",
    linked_issue_number: Optional[int] = None,
) -> int:
    if not user:
        raise ForumDenied("Log in to start a thread.")
    cat = get_category_by_slug(conn, category_slug)
    if not cat:
        raise ForumError("Invalid forum category.")
    clean_title = _clean_text(title, "Title", MAX_TITLE)
    clean_body = _clean_text(body, "Body", MAX_BODY)

    linked_repo_id = None
    linked_issue_id = None
    if linked_repo_name.strip():
        if linked_issue_number is not None:
            r, issue = _resolve_public_issue(conn, user, linked_repo_name.strip(), linked_issue_number)
            linked_repo_id = r["repo_id"]
            linked_issue_id = issue["issue_id"]
        else:
            r = repo_mod.get_repo(conn, linked_repo_name.strip())
            if not r or not tk.can_view(conn, r, user):
                raise ForumError("Linked repository not found.")
            linked_repo_id = r["repo_id"]

    thread_id = db.query_scalar(conn, """
        INSERT INTO forum_threads
            (category_id, author_id, title, body, linked_repo_id, linked_issue_id)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING thread_id
    """, (cat["category_id"], user["user_id"], clean_title, clean_body, linked_repo_id, linked_issue_id))
    conn.commit()
    return thread_id


def add_post(conn, user: dict, thread_id: int, body: str) -> int:
    if not user:
        raise ForumDenied("Log in to reply.")
    t = get_thread(conn, thread_id)
    if not t:
        raise ForumError("Thread not found.")
    if t["locked"] and user["role"] not in ("zeus", "olympian"):
        raise ForumDenied("This thread is locked.")
    clean_body = _clean_text(body, "Reply", MAX_BODY)
    post_id = db.query_scalar(conn, """
        INSERT INTO forum_posts (thread_id, author_id, body)
        VALUES (%s, %s, %s)
        RETURNING post_id
    """, (thread_id, user["user_id"], clean_body))
    db.execute(conn, """
        UPDATE forum_threads
           SET reply_count = reply_count + 1,
               updated_at = NOW()
         WHERE thread_id = %s
    """, (thread_id,), commit=False)
    conn.commit()
    return post_id


def edit_thread(conn, user: dict, thread_id: int, title: str, body: str) -> None:
    if not user:
        raise ForumDenied("Log in first.")
    t = get_thread(conn, thread_id)
    if not t:
        raise ForumError("Thread not found.")
    if user["user_id"] != t["author_id"] and user["role"] not in ("zeus", "olympian"):
        raise ForumDenied("Only the thread author or maintainers can edit this thread.")
    clean_title = _clean_text(title, "Title", MAX_TITLE)
    clean_body = _clean_text(body, "Body", MAX_BODY)
    db.execute(conn, """
        UPDATE forum_threads
           SET title = %s,
               body = %s,
               updated_at = NOW()
         WHERE thread_id = %s
    """, (clean_title, clean_body, thread_id))


def edit_post(conn, user: dict, thread_id: int, post_id: int, body: str) -> None:
    if not user:
        raise ForumDenied("Log in first.")
    p = db.query_one(conn, """
        SELECT post_id, thread_id, author_id
          FROM forum_posts
         WHERE post_id = %s AND thread_id = %s
    """, (post_id, thread_id))
    if not p:
        raise ForumError("Post not found.")
    if user["user_id"] != p["author_id"] and user["role"] not in ("zeus", "olympian"):
        raise ForumDenied("Only the post author or maintainers can edit this reply.")
    clean_body = _clean_text(body, "Reply", MAX_BODY)
    db.execute(conn, """
        UPDATE forum_posts
           SET body = %s,
               edited_at = NOW()
         WHERE post_id = %s
    """, (clean_body, post_id))


def link_ticket(conn, user: dict, thread_id: int, repo_name: str, issue_number: int) -> None:
    if not user:
        raise ForumDenied("Log in first.")
    t = get_thread(conn, thread_id)
    if not t:
        raise ForumError("Thread not found.")
    if user["user_id"] != t["author_id"] and user["role"] not in ("zeus", "olympian"):
        raise ForumDenied("Only the thread author or maintainers can link a ticket.")
    r, issue = _resolve_public_issue(conn, user, repo_name.strip(), issue_number)
    db.execute(conn, """
        UPDATE forum_threads
           SET linked_repo_id = %s,
               linked_issue_id = %s,
               updated_at = NOW()
         WHERE thread_id = %s
    """, (r["repo_id"], issue["issue_id"], thread_id))


def promote_to_ticket(conn, user: dict, thread_id: int, repo_name: str, objects_dir: str) -> int:
    """Create a tracker ticket from a forum thread and link them together."""
    if not user:
        raise ForumDenied("Log in first.")
    t = get_thread(conn, thread_id)
    if not t:
        raise ForumError("Thread not found.")
    if user["user_id"] != t["author_id"] and user["role"] not in ("zeus", "olympian"):
        raise ForumDenied("Only the thread author or maintainers can promote a thread to a ticket.")
    r = repo_mod.get_repo(conn, repo_name.strip())
    if not r or not tk.can_report(conn, r, user):
        raise ForumDenied("You cannot file tickets in that repository.")

    desc = f"{t['body']}\n\n---\nPromoted from forum thread #{thread_id} (by {t['author_name']})."
    number = tk.create_ticket(conn, r, user, {
        "title": t["title"],
        "description": desc,
        "type": "bug",
        "priority": "normal",
    })
    issue = tk.get_ticket(conn, r["repo_id"], number)
    # Copy thread attachments into ticket attachments (sharing blob_hash in object store).
    for att in list_attachments(conn, thread_id):
        db.execute(conn, """
            INSERT INTO repo_issue_attachments
                (issue_id, filename, blob_hash, size_bytes, description, uploaded_by)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (issue["issue_id"], att["filename"], att["object_hash"],
              att["size_bytes"], f"From forum thread #{thread_id}", user["user_id"]), commit=False)

    db.execute(conn, """
        UPDATE forum_threads
           SET linked_repo_id = %s,
               linked_issue_id = %s,
               updated_at = NOW()
         WHERE thread_id = %s
    """, (r["repo_id"], issue["issue_id"], thread_id), commit=False)
    conn.commit()
    return number


def add_attachment(
    conn,
    user: dict,
    thread_id: int,
    filename: str,
    raw: bytes,
    content_type: str,
    objects_dir: str,
    post_id: Optional[int] = None,
) -> int:
    if not user:
        raise ForumDenied("Log in to upload attachments.")
    t = get_thread(conn, thread_id)
    if not t:
        raise ForumError("Thread not found.")
    if t["locked"] and user["role"] not in ("zeus", "olympian"):
        raise ForumDenied("This thread is locked.")
    if not raw:
        raise ForumError("Empty attachment.")
    if len(raw) > MAX_ATTACHMENT_BYTES:
        raise ForumError("Attachment exceeds 10 MiB limit.")

    clean_name = tk.safe_filename(filename)
    os.makedirs(objects_dir, exist_ok=True)
    obj_hash = obj_store.store_blob(raw, objects_dir)
    mime = (content_type or "application/octet-stream").split(";")[0].strip()[:120]
    att_id = db.query_scalar(conn, """
        INSERT INTO forum_attachments
            (thread_id, post_id, uploader_id, filename, content_type, size_bytes, object_hash)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING attachment_id
    """, (thread_id, post_id, user["user_id"], clean_name, mime, len(raw), obj_hash))
    conn.commit()
    return att_id


def attachment_disposition(filename: str) -> tuple[str, str]:
    """Return (mime_type, content_disposition) safely for download/inline."""
    ext = os.path.splitext(filename.lower())[1]
    if ext in _IMAGE_MIMES:
        return _IMAGE_MIMES[ext], f'inline; filename="{filename}"'
    if ext in _TEXT_EXTS:
        return "text/plain; charset=utf-8", f'inline; filename="{filename}"'
    return "application/octet-stream", f'attachment; filename="{filename}"'


def render_forum_text(text: str, default_repo_name: Optional[str] = None) -> str:
    """Escape HTML first, then linkify repo#123 or #123 ticket references."""
    escaped = html.escape(text or "")

    def _sub(match):
        rname = match.group(1) or default_repo_name
        num = match.group(2)
        if not rname:
            return match.group(0)
        safe_repo = html.escape(rname, quote=True)
        return f'<a href="/repo/{safe_repo}/issues/{num}" class="ticket-ref">{match.group(0)}</a>'

    rendered = _TICKET_REF_RE.sub(_sub, escaped)
    return rendered.replace("\n", "<br>\n")

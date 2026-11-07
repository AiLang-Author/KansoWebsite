# olympusrepo/core/tracker.py
# RenkuOS tracker — Trac-style tickets, planning board, roadmap, team view.
# MIT License
#
# Schema: sql/020_tracker.sql. All writes go through this module so the
# permission rules live in one place. Field-change history is written by
# the trg_issue_log_changes trigger, which reads app.current_user_id; callers
# must have run db.set_session_user() for the acting user (get_current_user
# in the web layer already does).

from __future__ import annotations

import re
from datetime import date

from . import db
from . import repo as repo_mod

# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------
STATUSES = ("new", "assigned", "in_progress", "in_review", "reopened", "closed")
ACTIVE_STATUSES = tuple(s for s in STATUSES if s != "closed")
RESOLUTIONS = ("fixed", "invalid", "wontfix", "duplicate", "worksforme",
               "obsolete", "not_reproducible")
PRIORITIES = ("blocker", "critical", "high", "normal", "low")
TYPES = ("bug", "enhancement", "feature", "task", "plan", "question", "security")
PLATFORMS = ("all", "x86", "x86_64", "arm", "arm64", "riscv64", "sparc", "ppc", "m68k")
REL_TYPES = ("blocks", "duplicate_of", "parent_of", "relates")

# Board columns: status -> column. 'reopened' shares the New column.
BOARD_COLUMNS = (
    ("new",         "New",         ("new", "reopened")),
    ("assigned",    "Assigned",    ("assigned",)),
    ("in_progress", "In Progress", ("in_progress",)),
    ("in_review",   "In Review",   ("in_review",)),
    ("closed",      "Closed",      ("closed",)),
)

PRIORITY_ORDER_SQL = """CASE i.priority WHEN 'blocker' THEN 0 WHEN 'critical' THEN 1
    WHEN 'high' THEN 2 WHEN 'normal' THEN 3 ELSE 4 END"""

MAX_TITLE = 300
MAX_TEXT = 64 * 1024
MAX_KEYWORDS = 20
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024

_KEYWORD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:+\-]{0,39}$")
_FILENAME_BAD = re.compile(r'[\x00-\x1f/\\"<>]')


class TrackerError(ValueError):
    """User-correctable input problem. Web layer maps to HTTP 400."""


class TrackerDenied(PermissionError):
    """Caller lacks permission. Web layer maps to HTTP 403."""


# ---------------------------------------------------------------------------
# Permissions
#
#   view    — anyone who can see the repo (check_visibility)
#   report  — logged in + view: file tickets, comment, CC self, attach
#   triage  — report + (global zeus/olympian, repo owner, or write access):
#             change any field, assign, close, manage relations
#   admin   — global zeus or repo owner: components / milestones / versions
#
# The reporter may additionally edit their own ticket's title, description,
# and keywords, and close their own ticket as invalid/worksforme.
# ---------------------------------------------------------------------------
def can_view(conn, r: dict, user: dict | None) -> bool:
    return repo_mod.check_visibility(conn, r["repo_id"], user["user_id"] if user else None)


def can_report(conn, r: dict, user: dict | None) -> bool:
    return bool(user) and user.get("is_active", True) and can_view(conn, r, user)


def can_triage(conn, r: dict, user: dict | None) -> bool:
    if not can_report(conn, r, user):
        return False
    if user["role"] in ("zeus", "olympian") or r["owner_id"] == user["user_id"]:
        return True
    return repo_mod.check_can_write(conn, r["repo_id"], user["user_id"])


def can_admin(conn, r: dict, user: dict | None) -> bool:
    return bool(user) and (user["role"] == "zeus" or r["owner_id"] == user["user_id"])


def perms_for(conn, r: dict, user: dict | None) -> dict:
    return {
        "view": can_view(conn, r, user),
        "report": can_report(conn, r, user),
        "triage": can_triage(conn, r, user),
        "admin": can_admin(conn, r, user),
    }


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def _clean_text(value, field: str, max_len: int = MAX_TEXT, required=False) -> str | None:
    if value is None:
        if required:
            raise TrackerError(f"{field} is required.")
        return None
    value = str(value).replace("\x00", "").strip()
    if required and not value:
        raise TrackerError(f"{field} is required.")
    if len(value) > max_len:
        raise TrackerError(f"{field} is too long (max {max_len} characters).")
    return value


def _choice(value, allowed, field: str):
    if value is None or value == "":
        return None
    if value not in allowed:
        raise TrackerError(f"Invalid {field}: {value!r}.")
    return value


def parse_keywords(raw) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        parts = raw
    else:
        parts = re.split(r"[\s,]+", str(raw))
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if not _KEYWORD_RE.match(p):
            raise TrackerError(f"Invalid keyword {p!r} (letters, digits, _.:+- only).")
        if p.lower() not in (k.lower() for k in out):
            out.append(p)
    if len(out) > MAX_KEYWORDS:
        raise TrackerError(f"At most {MAX_KEYWORDS} keywords.")
    return out


def _parse_date(raw) -> date | None:
    if raw in (None, ""):
        return None
    try:
        return date.fromisoformat(str(raw))
    except ValueError:
        raise TrackerError("Dates must be YYYY-MM-DD.")


def _repo_vocab_id(conn, table: str, id_col: str, repo_id: int, raw) -> int | None:
    """Resolve a component/milestone/version id and make sure it belongs to repo."""
    if raw in (None, "", "0", 0):
        return None
    try:
        vid = int(raw)
    except (TypeError, ValueError):
        raise TrackerError(f"Invalid {id_col}.")
    # table/id_col are module constants, never user input.
    row = db.query_one(conn, f"SELECT 1 FROM {table} WHERE {id_col} = %s AND repo_id = %s",
                       (vid, repo_id))
    if not row:
        raise TrackerError(f"Unknown {id_col} for this repository.")
    return vid


def _user_id_for(conn, r: dict, raw) -> int | None:
    """Resolve an owner by id or username; owner must be able to view the repo."""
    if raw in (None, "", "0", 0):
        return None
    if isinstance(raw, int) or str(raw).isdigit():
        u = db.get_user(conn, int(raw))
    else:
        u = db.get_user_by_name(conn, str(raw).strip())
    if not u or not u["is_active"]:
        raise TrackerError("Unknown or inactive user.")
    if not repo_mod.check_visibility(conn, r["repo_id"], u["user_id"]):
        raise TrackerError(f"{u['username']} cannot see this repository.")
    return u["user_id"]


# ---------------------------------------------------------------------------
# Vocab listing
# ---------------------------------------------------------------------------
def vocab(conn, repo_id: int) -> dict:
    return {
        "components": db.query(conn, """
            SELECT c.*, u.username AS default_owner_name
              FROM repo_tracker_components c
              LEFT JOIN repo_users u ON u.user_id = c.default_owner
             WHERE c.repo_id = %s ORDER BY c.archived, c.name""", (repo_id,)),
        "milestones": db.query(conn, """
            SELECT * FROM repo_tracker_milestones WHERE repo_id = %s
             ORDER BY completed_at IS NOT NULL, sort_order, due_at NULLS LAST, name""",
            (repo_id,)),
        "versions": db.query(conn, """
            SELECT * FROM repo_tracker_versions WHERE repo_id = %s
             ORDER BY released_at DESC NULLS FIRST, name""", (repo_id,)),
    }


def assignable_users(conn, r: dict) -> list[dict]:
    """Users who could own a ticket in this repo (must be able to see it)."""
    if r["visibility"] in ("public", "internal"):
        return db.query(conn, """SELECT user_id, username, role FROM repo_users
                                  WHERE is_active ORDER BY username""")
    return db.query(conn, """
        SELECT user_id, username, role FROM repo_users
         WHERE is_active AND (user_id = %s OR role = 'zeus' OR user_id IN
               (SELECT user_id FROM repo_access WHERE repo_id = %s))
         ORDER BY username""", (r["owner_id"], r["repo_id"]))


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------
_TICKET_SELECT = """
    SELECT i.*,
           ur.username AS reporter_name,
           ua.username AS owner_name,
           c.name  AS component_name,
           m.name  AS milestone_name,
           v.name  AS version_name,
           (SELECT COUNT(*) FROM repo_issue_comments ic WHERE ic.issue_id = i.issue_id) AS comment_count,
           (SELECT COUNT(*) FROM repo_issue_commits  k  WHERE k.issue_id  = i.issue_id) AS commit_count,
           (SELECT COUNT(*) FROM repo_issue_relations rel
              JOIN repo_issues b ON b.issue_id = rel.src_issue_id
             WHERE rel.dst_issue_id = i.issue_id AND rel.rel_type = 'blocks'
               AND b.status <> 'closed') AS open_blockers
      FROM repo_issues i
      LEFT JOIN repo_users ur ON ur.user_id = i.reported_by
      LEFT JOIN repo_users ua ON ua.user_id = i.assigned_to
      LEFT JOIN repo_tracker_components c ON c.component_id = i.component_id
      LEFT JOIN repo_tracker_milestones m ON m.milestone_id = i.milestone_id
      LEFT JOIN repo_tracker_versions   v ON v.version_id   = i.version_id
"""

SORTS = {
    "priority": f"{PRIORITY_ORDER_SQL}, i.updated_at DESC",
    "updated":  "i.updated_at DESC",
    "created":  "i.created_at DESC",
    "number":   "i.number DESC",
    "due":      "i.due_at NULLS LAST, " + PRIORITY_ORDER_SQL,
}


def query_tickets(conn, repo_id: int, f: dict, limit: int = 500) -> list[dict]:
    """Trac 'custom query'. f keys (all optional):
       status: 'active' | 'closed' | 'all' | one of STATUSES
       type, priority, component, milestone, version, owner, reporter,
       keyword, q (text search in title/description), sort, cc (user_id)."""
    where = ["i.repo_id = %s"]
    params: list = [repo_id]

    status = f.get("status") or "active"
    if status == "active":
        where.append("i.status <> 'closed'")
    elif status == "closed":
        where.append("i.status = 'closed'")
    elif status in STATUSES:
        where.append("i.status = %s"); params.append(status)

    for key, col, allowed in (("type", "i.issue_type", TYPES),
                              ("priority", "i.priority", PRIORITIES),
                              ("resolution", "i.resolution", RESOLUTIONS)):
        val = f.get(key)
        if val in allowed:
            where.append(f"{col} = %s"); params.append(val)

    for key, col in (("component", "i.component_id"), ("milestone", "i.milestone_id"),
                     ("version", "i.version_id")):
        val = f.get(key)
        if val == "none":
            where.append(f"{col} IS NULL")
        elif val and str(val).isdigit():
            where.append(f"{col} = %s"); params.append(int(val))

    owner = f.get("owner")
    if owner == "none":
        where.append("i.assigned_to IS NULL")
    elif owner:
        where.append("ua.username = %s"); params.append(owner)
    if f.get("reporter"):
        where.append("ur.username = %s"); params.append(f["reporter"])
    if f.get("keyword"):
        where.append("%s = ANY(i.keywords)"); params.append(f["keyword"])
    if f.get("cc"):
        where.append("EXISTS (SELECT 1 FROM repo_issue_cc cc WHERE cc.issue_id = i.issue_id AND cc.user_id = %s)")
        params.append(int(f["cc"]))
    q = (f.get("q") or "").strip()
    if q:
        if re.fullmatch(r"#?\d{1,9}", q):
            where.append("i.number = %s"); params.append(int(q.lstrip("#")))
        else:
            like = "%" + q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
            where.append("(i.title ILIKE %s OR i.description ILIKE %s)")
            params += [like, like]

    order = SORTS.get(f.get("sort") or "priority", SORTS["priority"])
    params.append(max(1, min(int(limit), 2000)))
    return db.query(conn, f"{_TICKET_SELECT} WHERE {' AND '.join(where)} ORDER BY {order} LIMIT %s",
                    params)


def status_counts(conn, repo_id: int) -> dict:
    rows = db.query(conn, """SELECT status, COUNT(*) AS n FROM repo_issues
                              WHERE repo_id = %s GROUP BY status""", (repo_id,))
    out = {r["status"]: r["n"] for r in rows}
    out["active"] = sum(v for k, v in out.items() if k != "closed")
    out.setdefault("closed", 0)
    return out


def get_ticket(conn, repo_id: int, number: int) -> dict | None:
    return db.query_one(conn, f"{_TICKET_SELECT} WHERE i.repo_id = %s AND i.number = %s",
                        (repo_id, number))


def ticket_detail(conn, ticket: dict) -> dict:
    iid = ticket["issue_id"]
    comments = db.query(conn, """
        SELECT c.comment_id, c.content, c.created_at, c.edited_at, c.user_id,
               u.username, u.role
          FROM repo_issue_comments c LEFT JOIN repo_users u ON u.user_id = c.user_id
         WHERE c.issue_id = %s ORDER BY c.created_at""", (iid,))
    events = db.query(conn, """
        SELECT e.*, u.username FROM repo_issue_events e
          LEFT JOIN repo_users u ON u.user_id = e.user_id
         WHERE e.issue_id = %s ORDER BY e.created_at, e.event_id""", (iid,))
    commits = db.query(conn, """
        SELECT k.link_type, c.commit_hash, c.rev, c.message, c.author_name,
               c.committed_at, c.is_imported
          FROM repo_issue_commits k JOIN repo_commits c ON c.commit_hash = k.commit_hash
         WHERE k.issue_id = %s ORDER BY c.committed_at DESC NULLS LAST""", (iid,))
    files = db.query(conn, "SELECT * FROM repo_issue_files WHERE issue_id = %s ORDER BY path", (iid,))
    cc = db.query(conn, """
        SELECT u.user_id, u.username FROM repo_issue_cc cc JOIN repo_users u ON u.user_id = cc.user_id
         WHERE cc.issue_id = %s ORDER BY u.username""", (iid,))
    relations = db.query(conn, """
        SELECT 'out' AS dir, r.rel_type, t.number, t.title, t.status, t.resolution
          FROM repo_issue_relations r JOIN repo_issues t ON t.issue_id = r.dst_issue_id
         WHERE r.src_issue_id = %s
        UNION ALL
        SELECT 'in' AS dir, r.rel_type, t.number, t.title, t.status, t.resolution
          FROM repo_issue_relations r JOIN repo_issues t ON t.issue_id = r.src_issue_id
         WHERE r.dst_issue_id = %s
        ORDER BY 2, 3""", (iid, iid))
    attachments = db.query(conn, """
        SELECT a.attachment_id, a.filename, a.size_bytes, a.description, a.uploaded_at,
               u.username FROM repo_issue_attachments a
          LEFT JOIN repo_users u ON u.user_id = a.uploaded_by
         WHERE a.issue_id = %s ORDER BY a.uploaded_at""", (iid,))

    # Merge comments and field changes into one Trac-style change log.
    # Field changes made in the same second by the same user are grouped.
    log = []
    for c in comments:
        log.append({"kind": "comment", "at": c["created_at"], "user": c["username"],
                    "role": c["role"], "comment": c, "changes": []})
    groups: dict = {}
    for e in events:
        if e["field"] == "commit":
            log.append({"kind": "commit", "at": e["created_at"], "user": e["username"],
                        "event": e, "changes": []})
            continue
        key = (e["user_id"], e["created_at"].replace(microsecond=0), e["commit_hash"])
        if key not in groups:
            groups[key] = {"kind": "change", "at": e["created_at"], "user": e["username"],
                           "commit_hash": e["commit_hash"], "changes": []}
            log.append(groups[key])
        groups[key]["changes"].append(e)
    log.sort(key=lambda x: x["at"])

    return {"comments": comments, "commits": commits, "files": files, "cc": cc,
            "relations": relations, "attachments": attachments, "log": log}


# ---------------------------------------------------------------------------
# Mutations
# ---------------------------------------------------------------------------
def _next_number(conn, repo_id: int) -> int:
    # Serialise number allocation per repo by locking the repo row.
    db.query_one(conn, "SELECT repo_id FROM repo_repositories WHERE repo_id = %s FOR UPDATE",
                 (repo_id,))
    return db.query_scalar(conn, "SELECT COALESCE(MAX(number), 0) + 1 FROM repo_issues WHERE repo_id = %s",
                           (repo_id,))


def create_ticket(conn, r: dict, user: dict, data: dict) -> int:
    if not can_report(conn, r, user):
        raise TrackerDenied("You cannot file tickets in this repository.")
    triage = can_triage(conn, r, user)

    title = _clean_text(data.get("title"), "Title", MAX_TITLE, required=True)
    description = _clean_text(data.get("description"), "Description") or ""
    issue_type = _choice(data.get("type"), TYPES, "type") or "bug"
    priority = _choice(data.get("priority"), PRIORITIES, "priority") or "normal"
    platform = _choice(data.get("platform"), PLATFORMS, "platform")
    keywords = parse_keywords(data.get("keywords"))
    component_id = _repo_vocab_id(conn, "repo_tracker_components", "component_id",
                                  r["repo_id"], data.get("component"))
    version_id = _repo_vocab_id(conn, "repo_tracker_versions", "version_id",
                                r["repo_id"], data.get("version"))
    # Planning fields are triage-only, matching Trac's TICKET_CHGPROP split.
    milestone_id = owner_id = due = None
    if triage:
        milestone_id = _repo_vocab_id(conn, "repo_tracker_milestones", "milestone_id",
                                      r["repo_id"], data.get("milestone"))
        owner_id = _user_id_for(conn, r, data.get("owner"))
        due = _parse_date(data.get("due"))
    elif priority in ("blocker", "critical"):
        priority = "high"   # reporters can't page everyone with a blocker

    if owner_id is None and component_id:
        owner_id = db.query_scalar(conn,
            "SELECT default_owner FROM repo_tracker_components WHERE component_id = %s",
            (component_id,))

    try:
        number = _next_number(conn, r["repo_id"])
        issue_id = db.query_scalar(conn, """
            INSERT INTO repo_issues (repo_id, number, title, description, status, priority,
                   issue_type, reported_by, assigned_to, component_id, milestone_id,
                   version_id, keywords, platform, due_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING issue_id""",
            (r["repo_id"], number, title, description,
             "assigned" if owner_id else "new", priority, issue_type, user["user_id"],
             owner_id, component_id, milestone_id, version_id, keywords, platform, due))

        file_path = _clean_text(data.get("file_path"), "File path", 1024)
        if file_path:
            path = repo_mod.normalize_repo_path(file_path)
            ls, le = data.get("line_start"), data.get("line_end")
            db.execute(conn, """INSERT INTO repo_issue_files (issue_id, path, line_start, line_end)
                                VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                       (issue_id, path, int(ls) if ls else None, int(le) if le else None),
                       commit=False)

        db.execute(conn, "INSERT INTO repo_issue_cc (issue_id, user_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                   (issue_id, user["user_id"]), commit=False)
        if owner_id and owner_id != user["user_id"]:
            db.create_notification(conn, owner_id, "issue_assigned",
                f"{user['username']} assigned #{number} to you: {title[:120]}",
                link=f"/repo/{r['name']}/issues/{number}", repo_id=r["repo_id"], commit=False)
        db.audit_log(conn, "issue_create", user_id=user["user_id"], repo_id=r["repo_id"],
                     target_type="issue", target_id=str(number), commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return number


# Fields a triager may change, and how to parse each.
_TRIAGE_FIELDS = ("status", "resolution", "priority", "type", "owner", "component",
                  "milestone", "version", "platform", "due", "title", "description", "keywords",
                  "board_rank")
_REPORTER_FIELDS = ("title", "description", "keywords")


def update_ticket(conn, r: dict, user: dict, ticket: dict, data: dict) -> list[str]:
    """Apply a partial update. Keys absent from data are left alone; an empty
    string clears a nullable field. Returns the list of columns changed."""
    if not can_report(conn, r, user):
        raise TrackerDenied("You cannot modify tickets in this repository.")
    triage = can_triage(conn, r, user)
    is_reporter = ticket["reported_by"] == user["user_id"]

    requested = [k for k in _TRIAGE_FIELDS if k in data]
    if not requested:
        raise TrackerError("Nothing to update.")
    if not triage:
        allowed = set(_REPORTER_FIELDS) if is_reporter else set()
        # Reporters may close their own ticket as invalid / worksforme / duplicate.
        if is_reporter and data.get("status") == "closed" and \
                data.get("resolution") in ("invalid", "worksforme", "duplicate"):
            allowed |= {"status", "resolution"}
        denied = [k for k in requested if k not in allowed]
        if denied:
            raise TrackerDenied("Only maintainers can change: " + ", ".join(denied))

    sets: dict = {}
    if "title" in data:
        sets["title"] = _clean_text(data["title"], "Title", MAX_TITLE, required=True)
    if "description" in data:
        sets["description"] = _clean_text(data["description"], "Description") or ""
    if "keywords" in data:
        sets["keywords"] = parse_keywords(data["keywords"])
    if "priority" in data:
        sets["priority"] = _choice(data["priority"], PRIORITIES, "priority") or "normal"
    if "type" in data:
        sets["issue_type"] = _choice(data["type"], TYPES, "type") or "bug"
    if "platform" in data:
        sets["platform"] = _choice(data["platform"], PLATFORMS, "platform")
    if "due" in data:
        sets["due_at"] = _parse_date(data["due"])
    if "component" in data:
        sets["component_id"] = _repo_vocab_id(conn, "repo_tracker_components", "component_id",
                                              r["repo_id"], data["component"])
    if "milestone" in data:
        sets["milestone_id"] = _repo_vocab_id(conn, "repo_tracker_milestones", "milestone_id",
                                              r["repo_id"], data["milestone"])
    if "version" in data:
        sets["version_id"] = _repo_vocab_id(conn, "repo_tracker_versions", "version_id",
                                            r["repo_id"], data["version"])
    if "owner" in data:
        sets["assigned_to"] = _user_id_for(conn, r, data["owner"])

    status = ticket["status"]
    if "status" in data:
        status = _choice(data["status"], STATUSES, "status") or ticket["status"]
        if status == "closed":
            res = _choice(data.get("resolution"), RESOLUTIONS, "resolution") or "fixed"
            sets["resolution"] = res
        else:
            sets["resolution"] = None
        sets["status"] = status
    elif "resolution" in data and ticket["status"] == "closed":
        sets["resolution"] = _choice(data["resolution"], RESOLUTIONS, "resolution") or "fixed"

    # Assigning a 'new' ticket moves it to 'assigned'; un-assigning an
    # assigned one moves it back, unless the caller set status explicitly.
    if "assigned_to" in sets and "status" not in data:
        if sets["assigned_to"] and ticket["status"] in ("new", "reopened"):
            sets["status"] = "assigned"
        elif not sets["assigned_to"] and ticket["status"] == "assigned":
            sets["status"] = "new"

    if "board_rank" in data:
        try:
            sets["board_rank"] = float(data["board_rank"])
        except (TypeError, ValueError):
            raise TrackerError("Invalid board rank.")

    # Drop no-op assignments so history only records real changes.
    sets = {k: v for k, v in sets.items() if ticket.get(k) != v}
    if not sets:
        return []

    cols = list(sets)  # column names come from the fixed mapping above
    try:
        db.execute(conn,
            f"UPDATE repo_issues SET {', '.join(c + ' = %s' for c in cols)} WHERE issue_id = %s",
            [sets[c] for c in cols] + [ticket["issue_id"]], commit=False)

        new_owner = sets.get("assigned_to")
        if new_owner and new_owner != user["user_id"]:
            db.create_notification(conn, new_owner, "issue_assigned",
                f"{user['username']} assigned #{ticket['number']} to you: {ticket['title'][:120]}",
                link=f"/repo/{r['name']}/issues/{ticket['number']}", repo_id=r["repo_id"],
                commit=False)
        _notify_cc(conn, r, user, ticket,
                   f"{user['username']} updated #{ticket['number']} ({', '.join(cols)})",
                   skip={new_owner})
        db.audit_log(conn, "issue_update", user_id=user["user_id"], repo_id=r["repo_id"],
                     target_type="issue", target_id=str(ticket["number"]),
                     details={"fields": cols}, commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return cols


def _notify_cc(conn, r, actor, ticket, message, skip=()):
    rows = db.query(conn, """
        SELECT user_id FROM repo_issue_cc WHERE issue_id = %s
        UNION SELECT reported_by FROM repo_issues WHERE issue_id = %s AND reported_by IS NOT NULL
        UNION SELECT assigned_to FROM repo_issues WHERE issue_id = %s AND assigned_to IS NOT NULL
    """, (ticket["issue_id"],) * 3)
    for row in rows:
        uid = row["user_id"]
        if uid == actor["user_id"] or uid in skip:
            continue
        if not repo_mod.check_visibility(conn, r["repo_id"], uid):
            continue   # lost access since being CC'd
        db.create_notification(conn, uid, "issue_update", message[:300],
                               link=f"/repo/{r['name']}/issues/{ticket['number']}",
                               repo_id=r["repo_id"], commit=False)


def add_comment(conn, r: dict, user: dict, ticket: dict, content: str) -> int:
    if not can_report(conn, r, user):
        raise TrackerDenied("You cannot comment in this repository.")
    content = _clean_text(content, "Comment", required=True)
    try:
        cid = db.query_scalar(conn, """INSERT INTO repo_issue_comments (issue_id, user_id, content)
                                       VALUES (%s,%s,%s) RETURNING comment_id""",
                              (ticket["issue_id"], user["user_id"], content))
        db.execute(conn, "UPDATE repo_issues SET updated_at = NOW() WHERE issue_id = %s",
                   (ticket["issue_id"],), commit=False)
        db.execute(conn, "INSERT INTO repo_issue_cc (issue_id, user_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                   (ticket["issue_id"], user["user_id"]), commit=False)
        _notify_cc(conn, r, user, ticket,
                   f"{user['username']} commented on #{ticket['number']}: {ticket['title'][:120]}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return cid


def set_cc(conn, r: dict, user: dict, ticket: dict, on: bool) -> None:
    if not can_report(conn, r, user):
        raise TrackerDenied("Log in to follow tickets.")
    if on:
        db.execute(conn, "INSERT INTO repo_issue_cc (issue_id, user_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                   (ticket["issue_id"], user["user_id"]))
    else:
        db.execute(conn, "DELETE FROM repo_issue_cc WHERE issue_id = %s AND user_id = %s",
                   (ticket["issue_id"], user["user_id"]))


def add_relation(conn, r: dict, user: dict, ticket: dict, rel_type: str, other_number) -> None:
    if not can_triage(conn, r, user):
        raise TrackerDenied("Only maintainers can link tickets.")
    rel_type = _choice(rel_type, REL_TYPES, "relation")
    if not rel_type:
        raise TrackerError("Relation type is required.")
    try:
        other_n = int(str(other_number).lstrip("#"))
    except (TypeError, ValueError):
        raise TrackerError("Ticket number required.")
    other = db.query_one(conn, "SELECT issue_id FROM repo_issues WHERE repo_id = %s AND number = %s",
                         (r["repo_id"], other_n))
    if not other:
        raise TrackerError(f"No ticket #{other_n} in this repository.")
    if other["issue_id"] == ticket["issue_id"]:
        raise TrackerError("A ticket cannot relate to itself.")
    if rel_type in ("blocks", "parent_of") and _reaches(conn, other["issue_id"], ticket["issue_id"], rel_type):
        raise TrackerError("That would create a cycle.")
    try:
        db.execute(conn, """INSERT INTO repo_issue_relations (src_issue_id, dst_issue_id, rel_type, created_by)
                            VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                   (ticket["issue_id"], other["issue_id"], rel_type, user["user_id"]), commit=False)
        db.execute(conn, """INSERT INTO repo_issue_events (issue_id, user_id, field, new_value)
                            VALUES (%s,%s,'relation',%s)""",
                   (ticket["issue_id"], user["user_id"], f"{rel_type} #{other_n}"), commit=False)
        if rel_type == "duplicate_of" and ticket["status"] != "closed":
            db.execute(conn, "UPDATE repo_issues SET status='closed', resolution='duplicate' WHERE issue_id=%s",
                       (ticket["issue_id"],), commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _reaches(conn, start_id: int, target_id: int, rel_type: str) -> bool:
    return bool(db.query_scalar(conn, """
        WITH RECURSIVE walk(id) AS (
            SELECT %s::BIGINT
            UNION
            SELECT r.dst_issue_id FROM repo_issue_relations r JOIN walk w ON r.src_issue_id = w.id
             WHERE r.rel_type = %s
        ) SELECT EXISTS (SELECT 1 FROM walk WHERE id = %s)""", (start_id, rel_type, target_id)))


def remove_relation(conn, r: dict, user: dict, ticket: dict, rel_type: str, other_number: int) -> None:
    if not can_triage(conn, r, user):
        raise TrackerDenied("Only maintainers can unlink tickets.")
    db.execute(conn, """
        DELETE FROM repo_issue_relations rel USING repo_issues o
         WHERE o.repo_id = %s AND o.number = %s AND rel.rel_type = %s
           AND ((rel.src_issue_id = %s AND rel.dst_issue_id = o.issue_id)
             OR (rel.dst_issue_id = %s AND rel.src_issue_id = o.issue_id))""",
        (r["repo_id"], int(other_number), rel_type, ticket["issue_id"], ticket["issue_id"]))


def safe_filename(name: str) -> str:
    name = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = _FILENAME_BAD.sub("_", name).strip(" .")
    if not name:
        raise TrackerError("Attachment needs a filename.")
    return name[:255]


def add_attachment(conn, r: dict, user: dict, ticket: dict, filename: str,
                   content: bytes, description: str, objects_dir: str) -> int:
    from . import objects as obj_store
    if not can_report(conn, r, user):
        raise TrackerDenied("You cannot attach files in this repository.")
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise TrackerError(f"Attachments are limited to {MAX_ATTACHMENT_BYTES // (1024*1024)} MB.")
    filename = safe_filename(filename)
    description = _clean_text(description, "Description", 500)
    blob = obj_store.store_blob(content, objects_dir)
    try:
        aid = db.query_scalar(conn, """
            INSERT INTO repo_issue_attachments (issue_id, filename, blob_hash, size_bytes, description, uploaded_by)
            VALUES (%s,%s,%s,%s,%s,%s) RETURNING attachment_id""",
            (ticket["issue_id"], filename, blob, len(content), description, user["user_id"]))
        db.execute(conn, """INSERT INTO repo_issue_events (issue_id, user_id, field, new_value)
                            VALUES (%s,%s,'attachment',%s)""",
                   (ticket["issue_id"], user["user_id"], filename), commit=False)
        db.execute(conn, "UPDATE repo_issues SET updated_at = NOW() WHERE issue_id = %s",
                   (ticket["issue_id"],), commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return aid


# ---------------------------------------------------------------------------
# Vocabulary admin
# ---------------------------------------------------------------------------
_VOCAB = {
    "component": ("repo_tracker_components", "component_id"),
    "milestone": ("repo_tracker_milestones", "milestone_id"),
    "version":   ("repo_tracker_versions",   "version_id"),
}


def save_vocab(conn, r: dict, user: dict, kind: str, data: dict) -> int:
    if not can_admin(conn, r, user):
        raise TrackerDenied("Only the repository owner or Zeus can manage the tracker.")
    if kind not in _VOCAB:
        raise TrackerError("Unknown vocabulary.")
    table, id_col = _VOCAB[kind]
    name = _clean_text(data.get("name"), "Name", 120, required=True)
    vid = data.get("id")
    fields: dict = {"name": name}
    if kind == "component":
        fields["description"] = _clean_text(data.get("description"), "Description", 2000)
        fields["default_owner"] = _user_id_for(conn, r, data.get("default_owner"))
        fields["archived"] = str(data.get("archived", "")).lower() in ("1", "true", "on", "yes")
    elif kind == "milestone":
        fields["description"] = _clean_text(data.get("description"), "Description", 8000)
        fields["due_at"] = _parse_date(data.get("due_at"))
        fields["sort_order"] = int(data.get("sort_order") or 0)
        done = str(data.get("completed", "")).lower() in ("1", "true", "on", "yes")
        fields["completed_at"] = "NOW" if done else None
    else:
        fields["released_at"] = _parse_date(data.get("released_at"))

    cols = list(fields)
    vals = []
    exprs = []
    for c in cols:
        if fields[c] == "NOW":
            exprs.append(f"COALESCE({c}, NOW())" if vid else "NOW()")
        else:
            exprs.append("%s"); vals.append(fields[c])
    try:
        if vid:
            sql = (f"UPDATE {table} SET " + ", ".join(f"{c} = {e}" for c, e in zip(cols, exprs)) +
                   f" WHERE {id_col} = %s AND repo_id = %s RETURNING {id_col}")
            out = db.query_scalar(conn, sql, vals + [int(vid), r["repo_id"]])
            if out is None:
                raise TrackerError("Not found.")
        else:
            sql = (f"INSERT INTO {table} (repo_id, {', '.join(cols)}) VALUES (%s, {', '.join(exprs)}) "
                   f"RETURNING {id_col}")
            out = db.query_scalar(conn, sql, [r["repo_id"]] + vals)
        conn.commit()
    except Exception as e:
        conn.rollback()
        if "unique" in str(e).lower():
            raise TrackerError(f"A {kind} named {name!r} already exists.")
        raise
    return out


def delete_vocab(conn, r: dict, user: dict, kind: str, vid: int) -> None:
    if not can_admin(conn, r, user):
        raise TrackerDenied("Only the repository owner or Zeus can manage the tracker.")
    if kind not in _VOCAB:
        raise TrackerError("Unknown vocabulary.")
    table, id_col = _VOCAB[kind]
    db.execute(conn, f"DELETE FROM {table} WHERE {id_col} = %s AND repo_id = %s", (int(vid), r["repo_id"]))


# ---------------------------------------------------------------------------
# Planning views
# ---------------------------------------------------------------------------
def board(conn, repo_id: int, f: dict) -> list[dict]:
    """Columns of tickets for the kanban board. Closed shows last 14 days only."""
    tickets = query_tickets(conn, repo_id, {**f, "status": "all"}, limit=2000)
    cols = []
    for key, label, statuses in BOARD_COLUMNS:
        items = [t for t in tickets if t["status"] in statuses]
        if key == "closed":
            items = [t for t in items if t["closed_at"] and
                     (t["closed_at"].timestamp() > _now_ts() - 14 * 86400)]
        items.sort(key=lambda t: (t["board_rank"], PRIORITIES.index(t["priority"]), -t["number"]))
        cols.append({"key": key, "label": label, "tickets": items})
    return cols


def _now_ts() -> float:
    import time
    return time.time()


def roadmap(conn, repo_id: int, show_completed: bool = False) -> list[dict]:
    rows = db.query(conn, """
        SELECT m.*,
               COUNT(i.issue_id) AS total,
               COUNT(i.issue_id) FILTER (WHERE i.status = 'closed') AS closed,
               COUNT(i.issue_id) FILTER (WHERE i.status IN ('in_progress','in_review')) AS active,
               COUNT(i.issue_id) FILTER (WHERE i.status <> 'closed' AND i.priority IN ('blocker','critical')) AS urgent
          FROM repo_tracker_milestones m
          LEFT JOIN repo_issues i ON i.milestone_id = m.milestone_id
         WHERE m.repo_id = %s AND (%s OR m.completed_at IS NULL)
         GROUP BY m.milestone_id
         ORDER BY m.completed_at IS NOT NULL, m.sort_order, m.due_at NULLS LAST, m.name""",
        (repo_id, show_completed))
    for m in rows:
        m["pct_closed"] = round(100 * m["closed"] / m["total"]) if m["total"] else 0
        m["pct_active"] = round(100 * m["active"] / m["total"]) if m["total"] else 0
        m["by_component"] = db.query(conn, """
            SELECT COALESCE(c.name, '—') AS name, COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE i.status = 'closed') AS closed
              FROM repo_issues i LEFT JOIN repo_tracker_components c ON c.component_id = i.component_id
             WHERE i.milestone_id = %s GROUP BY 1 ORDER BY 2 DESC LIMIT 12""", (m["milestone_id"],))
    return rows


def team(conn, repo_id: int, days: int = 14) -> list[dict]:
    """Who is working on what: per person, their active tickets and recent commits."""
    people = db.query(conn, """
        SELECT u.user_id, u.username, u.role, u.full_name
          FROM repo_users u
         WHERE u.user_id IN (
                SELECT assigned_to FROM repo_issues
                 WHERE repo_id = %s AND status <> 'closed' AND assigned_to IS NOT NULL
                UNION
                SELECT author_id FROM repo_commits
                 WHERE repo_id = %s AND author_id IS NOT NULL
                   AND committed_at > NOW() - make_interval(days => %s))
         ORDER BY u.username""", (repo_id, repo_id, days))
    for p in people:
        p["tickets"] = query_tickets(conn, repo_id, {"status": "active", "owner": p["username"]}, 100)
        p["in_progress"] = [t for t in p["tickets"] if t["status"] in ("in_progress", "in_review")]
        p["commits"] = db.query(conn, """
            SELECT c.commit_hash, c.rev, c.message, c.committed_at,
                   ARRAY(SELECT i.number FROM repo_issue_commits k JOIN repo_issues i USING (issue_id)
                          WHERE k.commit_hash = c.commit_hash ORDER BY i.number) AS tickets
              FROM repo_commits c
             WHERE c.repo_id = %s AND c.author_id = %s
               AND c.committed_at > NOW() - make_interval(days => %s)
             ORDER BY c.committed_at DESC LIMIT 10""", (repo_id, p["user_id"], days))
    people.sort(key=lambda p: (-len(p["in_progress"]), -len(p["commits"]), p["username"]))
    unowned = query_tickets(conn, repo_id, {"status": "active", "owner": "none"}, 50)
    return people, unowned


def timeline(conn, repo_id: int, days: int = 30, limit: int = 300) -> list[dict]:
    return db.query(conn, """
        SELECT * FROM (
            SELECT 'ticket_new' AS kind, i.created_at AS at, u.username,
                   i.number, i.title, NULL::TEXT AS detail, NULL::TEXT AS commit_hash, NULL::BIGINT AS rev
              FROM repo_issues i LEFT JOIN repo_users u ON u.user_id = i.reported_by
             WHERE i.repo_id = %(r)s AND i.created_at > NOW() - make_interval(days => %(d)s)
            UNION ALL
            SELECT 'ticket_' || e.field, e.created_at, u.username, i.number, i.title,
                   COALESCE(e.old_value, '') || ' → ' || COALESCE(e.new_value, ''), e.commit_hash, NULL
              FROM repo_issue_events e JOIN repo_issues i USING (issue_id)
              LEFT JOIN repo_users u ON u.user_id = e.user_id
             WHERE i.repo_id = %(r)s AND e.field IN ('status','owner','milestone','attachment','relation')
               AND e.created_at > NOW() - make_interval(days => %(d)s)
            UNION ALL
            SELECT 'comment', c.created_at, u.username, i.number, i.title,
                   left(c.content, 200), NULL, NULL
              FROM repo_issue_comments c JOIN repo_issues i USING (issue_id)
              LEFT JOIN repo_users u ON u.user_id = c.user_id
             WHERE i.repo_id = %(r)s AND c.created_at > NOW() - make_interval(days => %(d)s)
            UNION ALL
            SELECT 'commit', c.committed_at, COALESCE(u.username, c.author_name), NULL, NULL,
                   left(c.message, 200), c.commit_hash, c.rev
              FROM repo_commits c LEFT JOIN repo_users u ON u.user_id = c.author_id
             WHERE c.repo_id = %(r)s AND c.committed_at > NOW() - make_interval(days => %(d)s)
        ) t ORDER BY at DESC LIMIT %(l)s""", {"r": repo_id, "d": days, "l": limit})


def my_work(conn, user: dict) -> dict:
    """Cross-repo dashboard for the logged-in user (only repos they can see)."""
    base = """
        SELECT i.number, i.title, i.status, i.priority, i.issue_type, i.updated_at,
               i.due_at, r.name AS repo_name, r.repo_id, m.name AS milestone_name
          FROM repo_issues i JOIN repo_repositories r ON r.repo_id = i.repo_id
          LEFT JOIN repo_tracker_milestones m ON m.milestone_id = i.milestone_id
         WHERE i.status <> 'closed' AND {cond}
         ORDER BY """ + PRIORITY_ORDER_SQL + ", i.updated_at DESC LIMIT 200"
    uid = user["user_id"]
    out = {
        "owned": db.query(conn, base.format(cond="i.assigned_to = %s"), (uid,)),
        "reported": db.query(conn, base.format(cond="i.reported_by = %s"), (uid,)),
        "watching": db.query(conn, base.format(
            cond="i.issue_id IN (SELECT issue_id FROM repo_issue_cc WHERE user_id = %s) "
                 "AND i.reported_by IS DISTINCT FROM %s AND i.assigned_to IS DISTINCT FROM %s"),
            (uid, uid, uid)),
    }
    for k in out:
        out[k] = [t for t in out[k] if repo_mod.check_visibility(conn, t["repo_id"], uid)]
    return out


# ---------------------------------------------------------------------------
# Text rendering: escape, then link #N, hrevN / rN, and commit hashes.
# ---------------------------------------------------------------------------
_LINK_RE = re.compile(
    r"(?<![\w&/])#(\d{1,9})\b"            # ticket
    r"|\b(?:hrev|r)(\d{1,9})\b"           # commit by rev (Haiku hrev style)
    r"|\b([0-9a-f]{12,64})\b"             # commit hash
    r"|(https?://[^\s<>\"']{3,500})"      # bare URL
)


def render_text(text: str | None, repo_name: str) -> str:
    """Return HTML-safe markup for ticket descriptions and comments."""
    from markupsafe import Markup, escape
    if not text:
        return Markup("")
    from urllib.parse import quote
    rn = quote(repo_name, safe="")
    out = []
    pos = 0
    raw = str(text)
    for m in _LINK_RE.finditer(raw):
        out.append(str(escape(raw[pos:m.start()])))
        tok = escape(m.group(0))
        if m.group(1):
            out.append(f'<a href="/repo/{rn}/issues/{m.group(1)}" class="tk-ref">{tok}</a>')
        elif m.group(2):
            out.append(f'<a href="/repo/{rn}/rev/{m.group(2)}" class="tk-rev">{tok}</a>')
        elif m.group(3):
            out.append(f'<a href="/repo/{rn}/commit/{m.group(3)}" class="hash">{tok}</a>')
        else:
            out.append(f'<a href="{tok}" rel="nofollow noopener noreferrer" target="_blank">{tok}</a>')
        pos = m.end()
    out.append(str(escape(raw[pos:])))
    return Markup("".join(out))

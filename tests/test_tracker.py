"""End-to-end tracker test against the scratch Postgres. Run from the fork root."""
import os as _os
if _os.environ.get("OLYMPUSREPO_DESTRUCTIVE_TESTS") != "1":
    raise SystemExit("Refusing to run: this test WIPES repo_users/repo_repositories. "
                     "Point OLYMPUSREPO_DB_* at a throwaway database and set OLYMPUSREPO_DESTRUCTIVE_TESTS=1.")

import os, sys, re
from fastapi.testclient import TestClient
from olympusrepo.core import db
from olympusrepo.web.app import app

conn = db.connect()
cur = conn.cursor()
cur.execute("TRUNCATE repo_users, repo_repositories RESTART IDENTITY CASCADE")
conn.commit()

def mkuser(name, role="mortal"):
    return db.create_user(conn, name, "password123", role)

zeus = mkuser("zeus2", "zeus"); dev = mkuser("dev"); mort = mkuser("mortal"); out = mkuser("outsider")
conn.commit()
cur.execute("INSERT INTO repo_repositories(name, owner_id, visibility) VALUES ('haiku', %s, 'public') RETURNING repo_id", (zeus,))
pub = cur.fetchone()[0]
cur.execute("INSERT INTO repo_repositories(name, owner_id, visibility) VALUES ('secret', %s, 'private') RETURNING repo_id", (zeus,))
priv = cur.fetchone()[0]
cur.execute("INSERT INTO repo_access(repo_id, user_id, access_level, granted_by) VALUES (%s,%s,'write',%s)", (pub, dev, zeus))
conn.commit()

def client(user=None):
    c = TestClient(app, base_url="http://testserver", client=("127.0.0.1", 50000))
    if user:
        r = c.post("/api/auth/login", data={"username": user, "password": "password123"})
        assert r.status_code == 200, r.text
    return c

results = []
def check(label, cond, extra=""):
    results.append((label, bool(cond)))
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  -> {extra}"))

Z, D, M, O, A = client("zeus2"), client("dev"), client("mortal"), client("outsider"), client()

# vocab
for kind, data in [("component", {"name": "Kits/Interface Kit", "default_owner": str(dev)}),
                   ("component", {"name": "Applications/Tracker"}),
                   ("milestone", {"name": "R1/beta6", "due_at": "2027-03-01"}),
                   ("milestone", {"name": "R1"}),
                   ("version", {"name": "R1/beta5", "released_at": "2024-09-13"})]:
    r = Z.post(f"/api/repos/haiku/tracker/{kind}", data=data)
    check(f"zeus creates {kind} {data['name']}", r.status_code == 200, r.text)
r = M.post("/api/repos/haiku/tracker/component", data={"name": "x"})
check("mortal cannot manage components", r.status_code == 403, r.status_code)

comp = db.query_scalar(conn, "SELECT component_id FROM repo_tracker_components WHERE name='Kits/Interface Kit'")
ms = db.query_scalar(conn, "SELECT milestone_id FROM repo_tracker_milestones WHERE name='R1/beta6'")

# create
r = M.post("/api/repos/haiku/issues", data={"title": "BButton draws <b>wrong</b>", "description": "see #2 and hrev1",
                                             "type": "bug", "priority": "blocker", "component": str(comp),
                                             "milestone": str(ms), "keywords": "app_server gcc2"})
check("mortal files ticket", r.status_code == 200, r.text)
t1 = db.query_one(conn, "SELECT * FROM repo_issues WHERE number=1")
check("reporter blocker downgraded to high", t1["priority"] == "high", t1["priority"])
check("reporter cannot set milestone", t1["milestone_id"] is None, t1["milestone_id"])
check("component default owner applied", t1["assigned_to"] == dev and t1["status"] == "assigned", (t1["assigned_to"], t1["status"]))
check("keywords parsed", t1["keywords"] == ["app_server", "gcc2"], t1["keywords"])
r = A.post("/api/repos/haiku/issues", data={"title": "anon"})
check("anon cannot file", r.status_code == 401, r.status_code)
r = O.post("/api/repos/secret/issues", data={"title": "sneaky"})
check("outsider cannot file in private repo (404)", r.status_code == 404, r.status_code)
r = Z.post("/api/repos/haiku/issues", data={"title": "Plan: package kit rework", "type": "plan", "milestone": str(ms),
                                             "owner": "dev", "priority": "blocker", "due": "2027-01-15"})
check("zeus files planned ticket", r.status_code == 200, r.text)
r = Z.post("/api/repos/haiku/issues", data={"title": "x" * 301})
check("title length enforced", r.status_code == 400, r.status_code)
r = Z.post("/api/repos/haiku/issues", data={"title": "bad kw", "keywords": "<script>"})
check("bad keyword rejected", r.status_code == 400, r.status_code)
r = Z.post("/api/repos/haiku/issues", data={"title": "path", "file_path": "../../etc/passwd"})
check("ticket file path traversal rejected", r.status_code == 400, r.status_code)

# updates & permissions
r = M.post("/api/repos/haiku/issues/1/update", data={"priority": "low"})
check("reporter cannot change priority", r.status_code == 403, r.status_code)
r = M.post("/api/repos/haiku/issues/1/update", data={"title": "BButton draws wrong", "comment": "clarified"})
check("reporter can edit own title + comment", r.status_code == 200, r.text)
r = O.post("/api/repos/haiku/issues/1/update", data={"title": "pwned"})
check("non-reporter mortal cannot edit title", r.status_code == 403, r.status_code)
r = O.post("/api/repos/haiku/issues/1/comments", data={"content": "me too"})
check("any user can comment on public", r.status_code == 200, r.text)
r = D.post("/api/repos/haiku/issues/1/update", data={"status": "in_progress"})
check("dev (write access) starts work", r.status_code == 200, r.text)
t1 = db.query_one(conn, "SELECT * FROM repo_issues WHERE number=1")
check("started_at set", t1["started_at"] is not None)
r = D.post("/api/repos/haiku/issues/1/update", data={"owner": "outsider"})
check("dev reassigns to outsider (public)", r.status_code == 200, r.text)
r = Z.post("/api/repos/secret/issues", data={"title": "private bug"})
r = Z.post("/api/repos/secret/issues/1/update", data={"owner": "outsider"})
check("cannot assign private ticket to user without access", r.status_code == 400, r.text)
r = D.post("/api/repos/haiku/issues/1/update", data={"milestone": "999999"})
check("foreign milestone id rejected", r.status_code == 400, r.status_code)
r = D.post("/api/repos/haiku/issues/1/update", data={"status": "bogus"})
check("bad status rejected", r.status_code == 400, r.status_code)

# relations
r = D.post("/api/repos/haiku/issues/2/relations", data={"rel_type": "blocks", "other": "1"})
check("dev links #2 blocks #1", r.status_code == 200, r.text)
r = D.post("/api/repos/haiku/issues/1/relations", data={"rel_type": "blocks", "other": "2"})
check("blocks cycle rejected", r.status_code == 400, r.text)
r = M.post("/api/repos/haiku/issues/1/relations", data={"rel_type": "relates", "other": "2"})
check("mortal cannot link", r.status_code == 403, r.status_code)
t = db.query_one(conn, "SELECT open_blockers FROM (" + __import__('olympusrepo.core.tracker', fromlist=['x'])._TICKET_SELECT + " WHERE i.number=1 AND i.repo_id=%s) q", (pub,))
check("open_blockers counted", t["open_blockers"] == 1, t)

# cc
r = O.post("/api/repos/haiku/issues/2/cc", data={"on": "1"})
check("watch", r.status_code == 200)

# attachments
r = M.post("/api/repos/haiku/issues/1/attachments", files={"file": ("../../evil.html", b"<script>alert(1)</script>", "text/html")},
           data={"description": "repro"})
check("attach file", r.status_code == 200, r.text)
aid = r.json().get("attachment_id")
a = db.query_one(conn, "SELECT filename FROM repo_issue_attachments WHERE attachment_id=%s", (aid,))
check("attachment filename sanitised", a["filename"] == "evil.html", a)
r = A.get(f"/repo/haiku/issues/1/attachments/{aid}")
check("html attachment served as download", r.headers["content-type"] == "application/octet-stream"
      and "attachment" in r.headers["content-disposition"] and "sandbox" in r.headers.get("content-security-policy", ""), dict(r.headers))
r = M.post("/api/repos/haiku/issues/1/attachments", files={"file": ("syslog.txt", b"KERN: panic", "text/plain")})
aid2 = r.json().get("attachment_id")
r = A.get(f"/repo/haiku/issues/1/attachments/{aid2}")
check("text attachment inline as text/plain", r.headers["content-type"].startswith("text/plain") and r.text == "KERN: panic", r.headers)
r = A.get(f"/repo/haiku/issues/2/attachments/{aid}")
check("attachment id bound to its ticket", r.status_code == 404, r.status_code)

# commits close tickets
cur.execute("SELECT set_config('app.current_user_id', %s, false)", (str(dev),))
cur.execute("INSERT INTO repo_commits(commit_hash,repo_id,tree_hash,author_id,author_name,committer_name,message) "
            "VALUES (md5('x'),%s,'t',%s,'dev','dev','Interface Kit: fix BButton drawing.\n\nFixes #1, refs #2')", (pub, dev))
conn.commit()
t1 = db.query_one(conn, "SELECT status, resolution FROM repo_issues WHERE repo_id=%s AND number=1", (pub,))
check("commit 'Fixes #1' closed ticket", (t1["status"], t1["resolution"]) == ("closed", "fixed"), t1)

# pages render
for path in ["/repo/haiku/issues", "/repo/haiku/issues?status=all&q=BButton", "/repo/haiku/issues/1", "/repo/haiku/issues/2",
             "/repo/haiku/board", "/repo/haiku/roadmap?completed=1", "/repo/haiku/team", "/repo/haiku/timeline",
             "/repo/haiku/issues/new"]:
    r = D.get(path)
    check(f"GET {path} renders", r.status_code == 200, r.text[:300])
r = D.get("/repo/haiku/tracker/settings")
check("dev cannot open tracker settings", r.status_code == 403, r.status_code)
r = Z.get("/repo/haiku/tracker/settings")
check("zeus opens tracker settings", r.status_code == 200, r.text[:200])
r = D.get("/tracker")
check("My work renders", r.status_code == 200 and "Plan: package kit rework" in r.text, r.text[:200])
r = A.get("/repo/haiku/issues/1")
check("XSS: title escaped on detail page", "<b>wrong</b>" not in r.text)
check("ticket links rendered", 'href="/repo/haiku/issues/2"' in r.text and 'href="/repo/haiku/rev/1"' in r.text)
check("history shows commit close", "fixed by commit" in r.text or "via" in r.text)
r = O.get("/repo/secret/issues"); check("outsider: private ticket list 404", r.status_code == 404, r.status_code)
r = O.get("/repo/secret/issues/1"); check("outsider: private ticket 404", r.status_code == 404, r.status_code)
r = O.get("/tracker"); check("outsider My work hides private", "private bug" not in r.text)

ok = sum(1 for _, c in results if c)
print(f"\n{ok}/{len(results)} passed")
sys.exit(0 if ok == len(results) else 1)

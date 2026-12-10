# tests/test_kanso_site.py
# End-to-end tests for KansoOS landing/about, forum + ticket sidechaining,
# attachment safety, and build-bot worker API.
# Destructive: run only against a throwaway DB with KANSOVCS_DESTRUCTIVE_TESTS=1.

import os
import sys

if os.environ.get("KANSOVCS_DESTRUCTIVE_TESTS") != "1":
    print("Refusing to run destructive tests without KANSOVCS_DESTRUCTIVE_TESTS=1")
    sys.exit(1)

from fastapi.testclient import TestClient
from kansovcs.core import builds as bm, db, repo as repo_mod
from kansovcs.web.app import app

passed = 0
failed = 0


def check(label, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS {label}")
    else:
        failed += 1
        print(f"FAIL {label}" + (f": {detail}" if detail else ""))


conn = db.connect()
with conn.cursor() as cur:
    cur.execute("TRUNCATE build_jobs, build_workers, forum_attachments, forum_posts, forum_threads, repo_issues, repo_repositories, repo_users RESTART IDENTITY CASCADE")
conn.commit()

zeus_id = db.create_user(conn, "zeus", "StrongPass!123", role="zeus")
alice_id = db.create_user(conn, "alice", "StrongPass!123", role="mortal")
zeus = db.get_user(conn, zeus_id)
alice = db.get_user(conn, alice_id)
repo_mod.create_repo(conn, "kanso-os", zeus_id, description="KansoOS main repo", visibility="public")
repo_mod.create_repo(conn, "kanso-secret", zeus_id, description="Private repo", visibility="private")
conn.close()

client = TestClient(app, client=("127.0.0.1", 1))
anon = TestClient(app, client=("127.0.0.1", 1))

# 1. Public pages + security headers
r = anon.get("/")
check("GET / renders landing for anon", r.status_code == 200 and "Kanso" in r.text)
check("CSP header present on /", "Content-Security-Policy" in r.headers)
r = anon.get("/about")
check("GET /about renders", r.status_code == 200 and "About KansoOS" in r.text)
r = anon.get("/repos")
check("GET /repos renders public repos", r.status_code == 200 and "kanso-os" in r.text and "kanso-secret" not in r.text)

# 2. Login as alice
r = client.post("/api/auth/login", data={"username": "alice", "password": "StrongPass!123"})
check("alice login ok", r.status_code == 200)

# 3. Forum: anon cannot post, alice can create thread with crash log
r = anon.post("/forum/new", data={"category": "support", "title": "t", "body": "b"})
check("anon cannot post forum thread", r.status_code == 401)

r = client.post(
    "/forum/new",
    data={"category": "support", "title": "Boot <script>alert(1)</script> panic", "body": "Kernel panic on boot"},
    files={"attachment": ("kernel_crash.log", b"PANIC: page fault at 0x0", "text/plain")},
    follow_redirects=False,
)
check("alice creates forum thread", r.status_code == 303 and "/forum/t/" in r.headers["location"])
thread_url = r.headers["location"]

r = client.get(thread_url)
check("thread renders escaped XSS", r.status_code == 200 and "<script>alert(1)</script>" not in r.text and "&lt;script&gt;" in r.text)
check("crash log attachment listed", "kernel_crash.log" in r.text)

# Upload HTML attachment and verify forced download
r = client.post(
    f"{thread_url}/attach",
    files={"file": ("evil.html", b"<script>alert(1)</script>", "text/html")},
    follow_redirects=False,
)
check("attach html returns 303", r.status_code == 303)

conn = db.connect()
atts = db.query(conn, "SELECT attachment_id, filename FROM forum_attachments ORDER BY attachment_id ASC")
conn.close()
log_att = [a for a in atts if a["filename"] == "kernel_crash.log"][0]
html_att = [a for a in atts if a["filename"] == "evil.html"][0]

r = anon.get(f"{thread_url}/attachments/{log_att['attachment_id']}")
check("crash log served inline text/plain", r.status_code == 200 and r.headers["content-type"].startswith("text/plain"))
r = anon.get(f"{thread_url}/attachments/{html_att['attachment_id']}")
check("html attachment forced download", r.status_code == 200 and "attachment;" in r.headers.get("content-disposition", ""))

# 4. Promote forum thread to Kanso VCS ticket (sidechain)
r = client.post(f"{thread_url}/promote", data={"repo_name": "kanso-os"}, follow_redirects=False)
check("promote thread to ticket", r.status_code == 303)
r = client.get(thread_url)
check("sidechained ticket badge shown", "kanso-os#1" in r.text)
r = client.get("/repo/kanso-os/issues/1")
check("promoted ticket exists in tracker", r.status_code == 200 and "kernel_crash.log" in r.text)

# 5. Build-bot queue & worker API
zclient = TestClient(app, client=("127.0.0.1", 1))
r = zclient.post("/api/auth/login", data={"username": "zeus", "password": "StrongPass!123"})
check("zeus login ok", r.status_code == 200)

r = zclient.post("/builds/enqueue", data={"repo_name": "kanso-os", "job_type": "pr_ai_review", "ref_label": "staging:1"}, follow_redirects=False)
check("zeus queues pr_ai_review job", r.status_code == 303 and "/builds/" in r.headers["location"])
job_url = r.headers["location"]

conn = db.connect()
wid, worker_token = bm.create_worker(conn, "kanso-bot-1", "build,test,pr_ai_review")
row = db.query_one(conn, "SELECT token_sha256 FROM build_workers WHERE worker_id = %s", (wid,))
conn.close()
check("worker token hashed in DB", row and row["token_sha256"] != worker_token and len(row["token_sha256"]) == 64)

r = anon.post("/api/builds/claim", json={})
check("unauthenticated worker claim rejected", r.status_code == 401)

r = anon.post("/api/builds/claim", json={"job_type": "pr_ai_review"}, headers={"Authorization": f"Bearer {worker_token}"})
check("worker claims job", r.status_code == 200 and r.json()["job"]["ref_label"] == "staging:1")
job_id = r.json()["job"]["job_id"]

r = anon.post(
    f"/api/builds/{job_id}/report",
    json={"status": "passed", "summary": "All checks passed", "log_text": "build ok\ntests ok\n"},
    headers={"Authorization": f"Bearer {worker_token}"},
)
check("worker reports pass", r.status_code == 200 and r.json()["status"] == "passed")

r = anon.get(job_url)
check("build detail renders log", r.status_code == 200 and "build ok" in r.text and "passed" in r.text)

print(f"\n{passed}/{passed + failed} passed")
sys.exit(0 if failed == 0 else 1)

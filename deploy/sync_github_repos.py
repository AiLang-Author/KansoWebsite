"""Sync public KansoOS and Kanso-App-Store repositories from GitHub (shallow tip sync).

Uses `git ls-remote` first so up-to-date repos finish in <1s with zero clone overhead.
When a branch tip advances, clones `--depth=1 --single-branch` into a temporary
directory, imports the tip snapshot via `import_git` + `repo.import_commit_row`,
and advances `refs/heads/<branch>`.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from kansovcs.core import db, import_git, repo as repo_mod

OWNER_USERNAME = os.environ.get("KANSOVCS_SYNC_USER", "SeanC")
OBJECTS_DIR = os.environ.get("KANSOVCS_OBJECTS_DIR", "/opt/kansovcs/objects")

SYNC_TARGETS = [
    {
        "repo": "KansoOS",
        "url": "https://github.com/AiLang-Author/Kanso-Operating-System.git",
        "branch": "main",
    },
    {
        "repo": "Kanso-App-Store",
        "url": "https://github.com/AiLang-Author/Kanso-App-Store.git",
        "branch": "master",
    },
    {
        "repo": "KansoVCS",
        "url": "https://github.com/AiLang-Author/KansoWebsite.git",
        "branch": "master",
    },
]


def _ls_remote_tip(url: str, branch: str) -> str:
    out = subprocess.check_output(
        [
            import_git.GIT_BIN,
            *import_git.GIT_SAFE_ARGS,
            "ls-remote",
            "--heads",
            url,
            f"refs/heads/{branch}",
        ],
        env=import_git.GIT_ENV,
        timeout=60,
        text=True,
    ).strip()
    if not out:
        raise RuntimeError(f"Branch {branch!r} not found at {url}")
    return out.split()[0]


def _sync_target(conn, *, repo_id: int, name: str, url: str, branch: str, user_id: int) -> str:
    ref_name = f"refs/heads/{branch}"
    tip_sha = _ls_remote_tip(url, branch)

    ref_row = db.query_one(
        conn,
        "SELECT commit_hash FROM repo_refs WHERE repo_id = %s AND ref_name = %s",
        (repo_id, ref_name),
    )
    current_sha = ref_row["commit_hash"] if ref_row else None
    if current_sha == tip_sha:
        return f"up to date ({tip_sha[:8]})"

    existing_commit = db.query_one(
        conn,
        "SELECT 1 FROM repo_commits WHERE repo_id = %s AND commit_hash = %s",
        (repo_id, tip_sha),
    )
    if existing_commit:
        repo_mod.set_ref(
            conn,
            repo_id=repo_id,
            ref_name=ref_name,
            commit_hash=tip_sha,
            user_id=user_id,
        )
        return f"fast-forwarded ref to {tip_sha[:8]}"

    tmpdir = tempfile.mkdtemp(prefix=f"kansovcs-sync-{name}-")
    try:
        subprocess.run(
            [
                import_git.GIT_BIN,
                *import_git.GIT_SAFE_ARGS,
                "clone",
                "--depth=1",
                "--single-branch",
                "--branch",
                branch,
                "--quiet",
                "--",
                url,
                tmpdir,
            ],
            check=True,
            env=import_git.GIT_ENV,
            timeout=import_git.GIT_TIMEOUT_SECONDS * 2,
            capture_output=True,
        )

        commits = import_git._get_commits(tmpdir, branch)
        if not commits:
            raise RuntimeError(f"No commits found after shallow clone of {url} ({branch})")
        c = commits[-1]

        already = db.query_one(
            conn,
            "SELECT repo_id FROM repo_commits WHERE commit_hash = %s",
            (c["sha"],),
        )
        if already:
            repo_mod.set_ref(
                conn,
                repo_id=repo_id,
                ref_name=ref_name,
                commit_hash=c["sha"],
                user_id=user_id,
            )
            return f"fast-forwarded ref to {c['sha'][:8]}"

        paths = import_git._list_tree(tmpdir, c["sha"])
        batch = import_git._CatFileBatch(tmpdir)
        try:
            files = []
            for path in paths:
                if import_git._path_is_skipped(path):
                    continue
                blob = batch.read_blob(c["sha"], path)
                if blob is not None:
                    files.append((path, blob))
        finally:
            batch.close()

        repo_mod.import_commit_row(
            conn,
            repo_id=repo_id,
            commit_hash=c["sha"],
            tree_hash=c["tree"],
            parent_hashes=[],
            author_name=c["author_name"],
            author_email=c["author_email"],
            authored_at_epoch=c["author_time"],
            author_tz_offset=c.get("author_tz"),
            committer_name=c["committer_name"],
            committer_email=c["committer_email"],
            committed_at_epoch=c["committer_time"],
            committer_tz_offset=c.get("committer_tz"),
            message=c["message"],
            files=files,
            objects_dir=OBJECTS_DIR,
        )
        repo_mod.set_ref(
            conn,
            repo_id=repo_id,
            ref_name=ref_name,
            commit_hash=c["sha"],
            user_id=user_id,
        )
        return f"synced {len(files)} files at {c['sha'][:8]}"
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def main() -> int:
    conn = db.connect()
    errors = 0
    try:
        owner = db.query_one(
            conn, "SELECT user_id FROM repo_users WHERE username = %s", (OWNER_USERNAME,)
        )
        if not owner:
            print(f"[sync] Owner user not found: {OWNER_USERNAME}", file=sys.stderr)
            return 1
        uid = owner["user_id"]

        for target in SYNC_TARGETS:
            name = target["repo"]
            url = target["url"]
            branch = target["branch"]
            t0 = time.monotonic()

            repo_row = db.query_one(
                conn, "SELECT repo_id FROM repo_repositories WHERE name = %s", (name,)
            )
            if not repo_row:
                print(f"[sync] Skipping {name}: repository not found in DB", file=sys.stderr)
                errors += 1
                continue

            try:
                status = _sync_target(
                    conn,
                    repo_id=repo_row["repo_id"],
                    name=name,
                    url=url,
                    branch=branch,
                    user_id=uid,
                )
                elapsed = time.monotonic() - t0
                print(f"[sync] {name} ({branch}): {status} in {elapsed:.1f}s")
            except Exception as exc:
                conn.rollback()
                errors += 1
                print(f"[sync] ERROR syncing {name} ({branch}): {exc}", file=sys.stderr)
    finally:
        conn.close()

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

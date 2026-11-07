# RenkuOS fork of OlympusRepo

This is the version control and tracking system for the RenkuOS Haiku fork. It keeps OlympusRepo's names, layout and Olympus vocabulary, and adds two things:

1. **A built-in bug tracker and planner**, modelled on Haiku's Trac tracker.
2. **A security hardening pass.** See [docs/SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md).

The infrastructure proposal (hosting, build farm, app store, AI triage, supply-chain defence) is in [docs/renkuos/](docs/renkuos/README.md).

Upstream: `https://github.com/AiLang-Author/OlympusRepo` (remote `upstream`). Branch: `renkuos/main`.

## Tracker

Every repo gets these pages:

| URL | What it is |
|-----|------------|
| `/repo/<name>/issues` | Ticket list with a custom-query builder (status, type, priority, component, milestone, version, owner, reporter, keyword, text). Bookmark a URL to save the query. |
| `/repo/<name>/issues/<n>` | A ticket: properties, description, a change history mixing comments, field changes and commits, the workflow form, CC, related tickets, attachments, and linked commits. |
| `/repo/<name>/board` | Kanban board: New, Assigned, In Progress, In Review, Closed. Maintainers drag cards to change status or order. |
| `/repo/<name>/roadmap` | Milestones with progress bars and a per-component breakdown. |
| `/repo/<name>/team` | Who's working on what: each person's in-progress and queued tickets and recent commits, plus unowned tickets. |
| `/repo/<name>/timeline` | Tickets, comments and commits in one stream. |
| `/repo/<name>/tracker/settings` | Components, milestones, versions, and the auto-close switch. Repo owner or Zeus only. |
| `/tracker` | "My work" across repos: assigned to me, reported by me, watching. |

### Workflow
`new → assigned → in_progress → in_review → closed (resolution)`. A closed ticket can go to `reopened`.

Resolutions: fixed, invalid, wontfix, duplicate, worksforme, obsolete, not_reproducible.

### Who can do what

| Role | Who | Can |
|------|-----|-----|
| view | Anyone who can see the repo | Read tickets |
| report | Logged-in users who can see the repo | File tickets, comment, watch, attach files. A reporter can also edit their own ticket's summary, description and keywords, and close it as invalid, worksforme or duplicate. |
| triage | Repo owner, users with write access, global Zeus or Olympian | Change every field, assign, close, link tickets |
| admin | Repo owner or global Zeus | Edit components, milestones and versions |

### Commit keywords
Put these in any commit message, from any source (CLI, web upload, `git push`, promotion):

```
Fixes #12            Closes #12, #13 and #14     Resolves #7
Refs #3              See #3                      Introduced #9
```

`Fixes`, `Closes` and `Resolves` close the ticket as **fixed** and record the commit in the ticket's history. Imported history is linked but never changes a ticket's state. In ticket text, `#123` links to a ticket, and `hrev456` or `r456` links to a commit by revision.

## Upgrading an existing install

```bash
psql ... -f sql/020_tracker.sql      # maps old statuses: open→new/assigned, resolved/wontfix→closed + resolution
psql ... -f sql/021_security.sql     # disables zeus/changeme, session/PAT revocation, offer policy
```

Behaviour changes to know about:
- **Git remote credentials** are re-encrypted at first startup under a key outside the database (`.olympusrepo/creds.key`, or `OLYMPUSREPO_CREDS_KEY`). Back that file up separately from the database. Check with `olympusrepo creds status`. Revoke and reissue tokens stored before the upgrade, because old dumps contain the old key.
- **Federation offers** now need the signer's public key in `offer_trusted_keys` (set it at `/zeus/config`), or `offer_policy=open`.
- Password-reset tokens issued before the upgrade stop working.
- State-changing requests from other origins are refused. If the UI is served from a second hostname, add it to `OLYMPUSREPO_TRUSTED_ORIGINS`.
- The systemd template binds to `127.0.0.1` by default. Put a TLS reverse proxy in front, and set `OLYMPUSREPO_COOKIE_SECURE=1` and `OLYMPUSREPO_TRUST_FORWARDED_FOR=1`.

## Files added or changed by the fork

```
sql/020_tracker.sql               tracker schema, workflow + history triggers, commit-keyword trigger
sql/021_security.sql              security migration
sql/007_seed.sql                  emptied (no more default admin)
olympusrepo/core/tracker.py       tracker rules and queries
olympusrepo/web/tracker.py        tracker routes
templates/tracker_*.html          tracker pages (old repo_issues / issue_detail / new_issue removed)
templates/_tracker_{head,nav}.html  shared tracker CSS, sub-nav and fetch helper
olympusrepo/core/credbox.py       credential encryption (key outside the DB)
docs/SECURITY_AUDIT.md            audit report
```

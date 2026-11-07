# RenkuOS — Version Control & Bug Tracker

*As of 2026-11-07. Part of the [RenkuOS infrastructure proposal](README.md).*

RenkuOS code and tickets live in one system: a fork of OlympusRepo with a bug tracker modelled on Haiku's Trac built in, so plans, tasks, owners and the commits that fix them are all in one place.

## How changes flow

Maintainers commit directly; everyone else's work enters a staging review queue and reaches the main tree only when a maintainer promotes it.

1. **Contribute.** Through the `olympusrepo` CLI, a web upload, in-browser edits, or plain `git push` to `https://<host>/<repo>.git` with a personal access token.
2. **Stage.** Non-maintainer changes become an *offer* in a staging realm, with a diff view and a required reason.
3. **Review.** A maintainer reviews the diff and promotes it with review notes; later, promotion will also require a green build (see [Build & test infrastructure](build-and-test.md)).
4. **Mirror.** The git bridge keeps a standard git view of every repo, so normal git tools, clones and pushes to GitHub or GitLab mirrors keep working.

Other instances ("Athens" instances) can send signed offers; only signers on the trusted key list are accepted.

## The tracker

Each repo gets a tracker with the fields Haiku developers already know from Trac.

- **Fields:** type (bug, enhancement, feature, task, plan, question, security), priority (blocker → low), component, milestone, version, platform, keywords, owner, CC list, due date.
- **Workflow:** new → assigned → in progress → in review → closed, with a resolution (fixed, invalid, wontfix, duplicate, worksforme, obsolete, not reproducible). Closed tickets can be reopened.
- **Links between tickets:** blocks / blocked by, duplicate of, parent / child, relates to. Circular blocking is refused.
- **Attachments:** patches, syslogs, screenshots. Text files show inline; anything else downloads.
- **History:** every field change, comment and linked commit, in one timeline per ticket.

| Page | What it shows |
| --- | --- |
| Tickets | List with a query builder; any query can be bookmarked |
| Board | Kanban columns by status; maintainers drag cards to move them |
| Roadmap | Each milestone's progress, broken down by component |
| Who's working on what | Each person's in-progress and queued tickets plus their recent commits; the unowned queue |
| Timeline | Tickets, comments and commits in one stream |
| My work | Across all repos: assigned to me, reported by me, watching |

## Who can do what

Private repos are invisible to outsiders: their tickets return "not found", not "forbidden".

| Role | Who | Can |
| --- | --- | --- |
| Viewer | Anyone who can see the repo | Read tickets, history and attachments |
| Reporter | Any logged-in user who can see the repo | File tickets, comment, watch, attach files; edit their own ticket's summary, description and keywords; close their own ticket as invalid, worksforme or duplicate |
| Triager | Repo owner, users with write access, global admins and reviewers | Change any field, assign, close, link tickets, reorder the board |
| Tracker admin | Repo owner or global admin | Manage components, milestones and versions; switch auto-close on or off |

Reporters cannot file a ticket as blocker or critical; it is lowered to high until a triager raises it.

## Commit keywords

A commit message from any source — CLI, web upload, `git push`, or a promoted offer — links tickets automatically.

| Write | Effect |
| --- | --- |
| `Fixes #12`, `Closes #12`, `Resolves #12` | Links the commit and closes #12 as fixed |
| `Fixes #12, #13 and #14` | Same, for each ticket |
| `Refs #3`, `See #3` | Links as related; status unchanged |
| `Introduced #9` | Records the commit that caused the bug |
| a bare `#5` | Links as mentioned |

Imported history is linked but never changes a ticket's status, so importing an old repository cannot mass-close live tickets. In ticket text, `#123` links a ticket and `hrev456` links a commit by revision number.

## Open questions

- [ ] Start with an empty tracker, or import existing RenkuOS tickets first? An importer for Trac CSV exports is not built yet.
- [ ] Which components and milestones do we start with? A Haiku-style list (Kits/Interface Kit, Applications/Tracker, Drivers/Graphics, …) is the obvious default.
- [ ] Who gets triager rights at launch?
- [ ] Open signup, or invite-only? Invite-only is recommended until spam controls are proven.

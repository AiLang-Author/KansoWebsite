# RenkuOS Infrastructure — Overview & Decisions

*As of 2026-11-07. Proposal for review by the RenkuOS team.*

A working RenkuOS fork of OlympusRepo (version control plus a Haiku-style bug tracker) exists today; hosting, the build farm and the app store need decisions from the team before they are built.

## What exists today

The fork lives on branch `renkuos/main` and is tested locally; it is not hosted anywhere yet.

- **Version control.** OlympusRepo: PostgreSQL-backed history, a git bridge (`git clone` / `git push` work), and a staging review queue where contributions wait until a maintainer promotes them.
- **Bug tracker and planner.** Modelled on Haiku's Trac: components, milestones, versions, a new → assigned → in progress → in review → closed workflow, a kanban board, a roadmap, a "who's working on what" page, and commit keywords such as `Fixes #12` that close tickets.
- **Security pass.** 15 issues fixed in the upstream code, including two critical ones; stored git credentials are now encrypted with a key held outside the database.
- **Tests.** 99 automated checks covering the tracker, the security fixes and the credential encryption.

## Decisions needed

Nothing below gets built until the team agrees on the first four rows.

| # | Decision | Options | Details in |
| --- | --- | --- | --- |
| 1 | Where the canonical repo and the app store are hosted, and who pays and administers them | One ~$25/month server for everything; or split repo and build farm | [Build & test infrastructure](build-and-test.md) |
| 2 | Our own app store server or Haiku's | Run our own HaikuDepotServer; or publish a repository into Haiku's | [Package repository & app store](package-repository-and-app-store.md) |
| 3 | Who holds the package-signing key and the admin accounts | Named people, at least two | [Package repository & app store](package-repository-and-app-store.md) |
| 4 | Use the tracker from day one, or import existing tickets first | Start fresh; or import | [Version control & bug tracker](version-control-and-tracker.md) |
| 5 | Whether AI-generated fixes are acceptable, and how they are reviewed | Allowed through the normal review queue; or triage notes only | [Automated failure triage](halbot-failure-triage.md) |
| 6 | Which areas need two approvals before a change is accepted | Build system, package recipes, security code, kernel | [Supply-chain defence](supply-chain-defence.md) |
| 7 | Which architectures we build and test | x86_64 only at first; add x86_gcc2h, riscv64 later | [Build & test infrastructure](build-and-test.md) |

## Documents in this set

Each document ends with its own open questions.

| Document | Covers |
| --- | --- |
| [Version Control & Bug Tracker](version-control-and-tracker.md) | How changes flow, the tracker, permissions, commit keywords |
| [Security Audit of the OlympusRepo Fork](security-audit.md) | What was fixed, credential encryption, deployment defaults, what is still open |
| [Build & Test Infrastructure](build-and-test.md) | What builds where, the pipeline, server requirements and budget |
| [Package Repository & App Store](package-repository-and-app-store.md) | Automatic publishing into HaikuDepot, our own store vs Haiku's |
| [Automated Failure Triage with HalBot](halbot-failure-triage.md) | AI diagnosis and fix proposals on failure, guardrails, cost |
| [Supply-Chain Defence](supply-chain-defence.md) | Detecting backdoors, poisoned changes and known CVEs |

## Proposed order of work

1. Agree on hosting and admin roles (decisions 1 and 3).
2. Stand up the repo and tracker on the server; move RenkuOS code in.
3. Build-and-test scripts plus the review gate: no change is accepted until it builds and boots.
4. Rule-based supply-chain checks on every incoming change.
5. Package repository publishing and the app store.
6. Automated failure triage with HalBot.

Steps 3 and 4 can be developed against a local Haiku VM before the server is chosen.

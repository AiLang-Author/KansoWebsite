# RenkuOS — Security Audit of the OlympusRepo Fork

*As of 2026-11-07. Part of the [RenkuOS infrastructure proposal](README.md). Full technical report: [../SECURITY_AUDIT.md](../SECURITY_AUDIT.md).*

The fork fixes 15 security problems found in upstream OlympusRepo, two of them critical; about ten lower-risk hardening items remain open. Upstream has not received these fixes yet, so other OlympusRepo installs are still affected.

## Findings fixed in the fork

Every fixed item has an automated regression test.

| Severity | Problem | Fix |
| --- | --- | --- |
| Critical | Every install silently created a default admin account with a known password | Seed removed; a migration disables any account still using that password |
| Critical | Notification text (issue titles, offer messages) was rendered as HTML, so any account could run script in an admin's browser | Rendered as plain text; links must be same-site paths; Content-Security-Policy added |
| High | Any logged-in user could read any private repo through the sync API | Real visibility checks; hidden repos return 404 |
| High | File contents from private repos could be fetched by hash through any public repo | A file is served only if it belongs to that repo's history |
| High | Old issue API let any user edit any issue, including in private repos | Replaced by the tracker's single permission model |
| High | Federation offers accepted any self-generated signing key, with no size or rate limit | Trusted-key list by default, size cap before parsing, rate limit, hash check before writing |
| High | Git's password login had no limit on guesses | 429 after 10 failures per IP in 15 minutes |
| High | Uploaded paths like `../x` or `.git/hooks/…` were accepted | One path validator on every route that takes a path |
| Medium | Deactivated users stayed logged in; their access tokens kept working | Sessions and tokens die on deactivation or password change |
| Medium | Password-reset tokens were stored in readable form | Only a SHA-256 digest is stored |
| Medium | Client IP could be spoofed past rate limits behind a proxy | Uses the address the proxy itself saw |
| Medium | No cross-site request check or security headers | Same-origin check on state changes; CSP, frame, sniffing and referrer headers |
| Medium | Cleanup deleted files of contributions still waiting for review | Pending offers and attachments count as in use |
| Medium | The admin config page displayed the credential encryption key | Hidden; and the key is no longer in the database (next section) |
| Medium | Git credential key was stored next to the encrypted credentials | Moved outside the database |

## Credential encryption

Stored git tokens and SSH keys (for mirroring to GitHub and similar) can no longer be decrypted from a database dump or backup.

- **How:** AES-256-GCM in the application; the key and the plaintext never reach PostgreSQL.
- **Where the key lives:** an environment variable, or a key file readable only by the service account. A key file others can read is refused.
- **Tamper-proofing:** each encrypted value is bound to its remote, so copying it to another row or editing it fails.
- **Upgrade:** existing credentials are re-encrypted automatically at first start, all-or-nothing; the old database key is deleted only after every row checks out.
- **Rotation:** one command re-encrypts everything under a new key and keeps the old key file for recovery.

Operators must back up the key file separately from the database, and reissue any tokens stored before the upgrade, because older backups contain the old key.

## Deployment defaults that changed

A fresh install is now private to the machine until someone deliberately exposes it behind TLS.

| Setting | Before | Now |
| --- | --- | --- |
| Service account | Whatever ran the installer, often root | Never root; the installer refuses |
| Listen address | All interfaces | 127.0.0.1, unless the installer opts into LAN |
| Config file with the DB password | World-readable | Owner-only |
| Writable paths | Whole install directory | Object store, mirrors, git gateways, key directory only |
| Process sandbox | Basic | Plus syscall filter, no capabilities, restricted namespaces |
| Federation offers | Any signer | Trusted signers only |

For public hosting: put a TLS reverse proxy in front and turn on secure cookies and proxy-aware client IPs.

## Still open

None of these is exploitable on its own today; each weakens a layer of defence.

| Item | Risk | Suggested fix |
| --- | --- | --- |
| CSP still allows inline scripts | Weaker second layer against script injection | Move inline scripts to static files with nonces |
| Some errors return internal details | Leaks SQL and internals | Log server-side, return a generic message |
| Rate limits live in process memory | Reset on restart; not shared across workers | Store counters in PostgreSQL |
| Import address check is check-then-use | Redirects or DNS tricks could reach internal hosts (admin-only feature) | Pin the resolved address; disable redirects |
| Admins can import any local directory | Reads files the service account can read | Allowlist a base directory |
| SSH remotes trust a host key on first use | First connection can be intercepted | Store known host keys per remote |
| Live chat WebSocket has no origin check | Mitigated by strict cookies | Check the Origin header |
| Dependencies not scanned | Unknown CVEs | `pip-audit` in CI |

**Verification:** 99 automated checks pass against a throwaway PostgreSQL 16 database — 56 for the tracker, 23 for the security fixes, 20 for credential encryption (including a database-dump leak check) — plus a smoke test of the existing pages. The tests are in [`tests/`](../../tests/).

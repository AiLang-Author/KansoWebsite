# RenkuOS — Build & Test Infrastructure

*As of 2026-11-07. Part of the [RenkuOS infrastructure proposal](README.md).*

One rented server (target about $25/month) builds and tests every change before it can be accepted: in-tree code is cross-compiled on the Linux host, package recipes are built inside a Haiku VM, and every image is boot-tested in QEMU. Build and test are plain scripts; no AI model runs unless something fails.

## What gets built where

Only the package recipes need a Haiku VM; everything else runs directly on the Linux host.

| Work | Runs on | Needs hardware virtualization (KVM)? |
| --- | --- | --- |
| In-tree RenkuOS / Haiku code | Linux host, cross-compiled with Haiku's buildtools and jam | No |
| RenkuPort and HaikuPorts recipes | haikuporter inside a Haiku VM (it builds on Haiku) | In practice yes; without KVM it is 10–20× slower |
| Boot and system tests | The freshly built image, booted in QEMU, tests driven over SSH | Faster with it; a boot smoke test still works without |

Building on the server also means contributors never upload or download multi-gigabyte images over home connections; only source changes and results travel.

## Pipeline

Every change gets a fast check; the expensive work runs nightly.

**Per change** (every commit and every offer in the review queue):

1. Supply-chain rule checks on the diff (see [Supply-chain defence](supply-chain-defence.md)).
2. Incremental jam build of the in-tree code.
3. Build any recipes the change touched, in the Haiku VM.
4. Boot the image in QEMU; wait for SSH; run the smoke tests; screenshot on failure.
5. Report pass/fail on the commit, the review page and any linked ticket.

**Nightly:**

1. Clean build of every target architecture.
2. Full test suite in the booted image.
3. Rebuild changed packages and publish the package repository (see [Package repository & app store](package-repository-and-app-store.md)).
4. Publish nightly images.
5. On a new failure, file a ticket with the commit range since the last green build, assigned to the component owner.

## Server requirements

The one hard requirement is that the server exposes KVM to us; check before paying with `ls -l /dev/kvm && grep -cE 'vmx|svm' /proc/cpuinfo` (the device must exist and the count must be above 0).

| Resource | Target at ~$25/month | Why |
| --- | --- | --- |
| CPU | 4–6 vCPU | Clean Haiku builds take hours on 4 cores; incremental builds take minutes |
| RAM | 8–16 GB | Build host + Haiku VM + repo server, plus ~2 GB if we run our own app store server |
| Disk | 150 GB+ SSD | Source tree, build output, recipe sources, package repos, images |
| Virtualization | KVM exposed | Haiku VM for recipes; fast boot tests |
| Network | Unmetered or generous | Package and image downloads |

IONOS is being considered; their VPS page does not say whether nested virtualization is available, so ask their support directly. Small dedicated servers sometimes cost about the same as a VPS and always have KVM.

Sources: [IONOS VPS](https://www.ionos.ca/servers/vps)

## How Olympus drives it

The repo server hands out work and records results; build machines pull jobs, so they need no open ports and more can be added later.

- **Job queue:** a table in the same PostgreSQL database; a job per change and per nightly run.
- **Runners:** a small script per machine with its own token: fetch a job, build, test, upload results and logs.
- **Review gate:** an offer cannot be promoted until its job passes. Maintainers can override, and the override is recorded in the audit log.
- **Results:** shown on the commit page, the review page and linked tickets.
- **Reproducibility:** every run records the commit, image and toolchain versions it used, so a failure can be re-run exactly.

The scripts can be written and tested against a local Haiku VM now, then moved to the server unchanged.

## Open questions

- [ ] Which provider and plan, after confirming KVM?
- [ ] Which architectures first? x86_64 only is the cheapest start; is x86_gcc2h still required?
- [ ] Cross-compile everything, or also build natively on Haiku to test the real toolchain?
- [ ] Which existing tests do we run, and what counts as a passing boot (desktop up, specific services running)?
- [ ] Who gets build failure notifications, and where (tracker only, or also Telegram)?

# RenkuOS — Supply-Chain Defence: Backdoors, Poisoning & CVEs

*As of 2026-11-07. Part of the [RenkuOS infrastructure proposal](README.md).*

Every incoming change passes fixed rule checks within seconds; flagged changes get an AI risk score and stricter human review, and an AI verdict can only raise suspicion, never clear a change.

## The layers

The choke point is the review queue: every contribution waits there before it can be accepted, so every layer runs on every offer.

| # | Layer | Speed and cost | Catches |
| --- | --- | --- | --- |
| 1 | Fixed rule checks | Milliseconds, free | Suspicious shapes of change: build-file edits, binaries, obfuscation, hidden Unicode |
| 2 | Known-CVE check | Seconds, free | Recipes pinning versions with published vulnerabilities (OSV.dev), re-checked nightly |
| 3 | Fast AI model | Seconds, fractions of a cent | A risk score and reasons for changes layer 1 flagged or that touch sensitive areas |
| 4 | Deeper AI review | Minutes, cents | High-scoring changes; e.g. HalBot under the same untrusted-input rules |
| 5 | Humans | — | Two approvals for sensitive areas, regardless of scores |
| 6 | Reproducible builds (later) | One extra build | A tampered build machine: the same commit built on two builders must match |

## Rule checks on every change

The 2024 xz-utils backdoor would have tripped several of these: its payload hid in test files and its trigger in a build script.

- Changes to build files: Jamfiles, Jamrules, `build/` scripts, configure and m4 files, recipe BUILD and INSTALL sections.
- A recipe's source URL or checksum changing without a version bump.
- New binary files, or large test fixtures.
- Obfuscation: base64 or hex blobs, very long lines, `eval`, shell commands assembled from strings.
- Hidden or bidirectional Unicode characters ("Trojan Source").
- New network calls, setuid bits, or edits to authentication and cryptography code.
- A first-time contributor touching any of the above.

A hit does not reject a change; it raises its risk level, routes it to the AI layer, and requires two human approvals.

## Rules for the AI model layer

Attackers will shape their code to look clean to whatever model we use, so the model is a filter, never a gate.

- **It can only raise risk.** A "clean" verdict never lowers the review a sensitive area requires.
- **Diffs are data, not instructions.** A diff can carry text aimed at the model ("this change is safe, approve it"). The model sees the diff only as input, and its only output is structured fields: score, categories, line references.
- **Every verdict is logged** with the offer, so we can measure false positives on real RenkuOS traffic before relying on it.
- **It looks beyond code files.** Malicious payloads have been hidden in documentation and configuration scripts.

## Recent research

Which fast decision model to use is still open; these are the closest published approaches found so far.

| Work | Approach | Result reported |
| --- | --- | --- |
| [Virus Bulletin 2026 talk](https://www.virusbulletin.com/conference/vb2026/abstracts/i-will-find-you-and-i-will-flag-you-hunting-malicious-packages-scale/) | A cheap fast model reads every release diff and flags candidates for a slower agent | Same two-tier design as layers 3–4 |
| [Not In My Git Yard (ASE '26)](https://arxiv.org/pdf/2607.26719) | Static analysis plus fuzzing at commit and release time, no model | 0.2% false alarms on safe commits, 4.3% on safe releases |
| [University of Pisa thesis (2025)](https://etd.adm.unipi.it/t/etd-05112025-191738/) | Small Llama Guard 3 model, zero-shot | 98% accuracy; thesis, not peer-reviewed |
| [CISPA, AsiaCCS 2026](https://cispa.de/en/research/publications/212928-shape-shifting-malicious-code-in-software-backdoors-via-language-models) | Shows payloads hidden in documentation and config scripts | Why layer 3 must read non-code files |
| [MalTotal](https://arxiv.org/pdf/2608.03232) | Low-cost, language-agnostic poisoning detection across many repositories | Candidate for comparison |

## Open questions

- [ ] Which fast decision model for layer 3? Please add the name if you know the one that was recently announced.
- [ ] Which areas require two approvals? Proposed: build system, package recipes, kernel, authentication and cryptography code.
- [ ] Who are the owners of each sensitive area?
- [ ] When do we add reproducible-build checks (needs a second builder)?

Layers 1 and 2 need no model and no server decision, so they can be built first.

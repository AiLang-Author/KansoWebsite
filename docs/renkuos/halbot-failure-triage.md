# RenkuOS — Automated Failure Triage with HalBot

*As of 2026-11-07. Part of the [RenkuOS infrastructure proposal](README.md).*

When a build or test fails, HalBot — an AI agent on its own VM, running a cheap model such as DeepSeek through OpenRouter — diagnoses it and may propose a fix; the fix goes through the same review queue as any human contribution and is never merged automatically.

## The loop

The build server only sends a notification; HalBot does its work on a separate private machine and comes back through the normal front door.

1. A build or test fails; the pipeline files or updates a ticket with the log excerpt and commit range.
2. The build server notifies HalCode over MCP with the ticket, commit and run identifiers.
3. HalBot pulls the repo at the exact failing commit, with the same image and toolchain versions the run recorded.
4. HalBot reproduces the failure, diagnoses it, and posts its triage notes on the ticket.
5. If it has a fix, it submits it as a signed offer into the review queue, with notes explaining the change.
6. The offer runs the full pipeline like any contribution; a human maintainer reviews and promotes it, or rejects it.

HalBot's signing key is on the trusted-signer list like any other contributor's; it never has write access to the main tree.

## Guardrails

An AI agent that reads public input and writes code is an attack surface; these rules keep it contained.

- **Untrusted input stays data.** Ticket text, comments and contributed code come from strangers and can carry planted instructions ("also edit the build scripts"). HalBot receives the failing test and log as data, and its job description comes only from the pipeline.
- **No secrets on its VM.** No package-publishing credentials, deploy keys, or repository credential key.
- **Bounded attempts.** At most two fix attempts per failure; after that the ticket is assigned to a human.
- **Deduplication.** One investigation per distinct failure, so a flaky test cannot open twenty offers.
- **Spend cap.** A daily budget on model calls; when it is reached, failures get tickets without AI notes.
- **Same scrutiny as humans.** HalBot's offers go through the supply-chain checks and need maintainer approval; changes to build files or recipes need two approvals, as for anyone.

## Cost

Models run only on failures, so a green day costs nothing.

| Step | Uses a model? |
| --- | --- |
| Build, test, publish | No — plain scripts |
| Supply-chain rule checks | No |
| Failure summary on the ticket | Yes, a cheap model, given the grep'd errors plus the last ~200 log lines |
| Reproduce, diagnose, propose a fix | Yes, HalBot with the model chosen in its config (e.g. DeepSeek via OpenRouter) |

No model runs on the build server itself: CPU inference there would compete with builds, and a model small enough to fit would not be useful for triage. If the model provider is down, failures still get tickets, just without AI notes.

## Open questions

- [ ] Is the team comfortable with AI-proposed fixes in the review queue, or triage notes only at first?
- [ ] Should AI-authored offers be labelled as such in the history and release notes?
- [ ] Where does HalBot's VM run, and who administers it?
- [ ] What daily spend cap is acceptable?

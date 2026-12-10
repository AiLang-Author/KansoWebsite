# RenkuOS — Package Repository & App Store

*As of 2026-11-07. Part of the [RenkuOS infrastructure proposal](README.md).*

Every package that builds and passes tests should reach users' app store automatically: recipes build nightly, the package repository is regenerated and published, and the app store server is told to import it, with no manual steps.

## How Haiku's app store works

The app store is two parts: the HaikuDepot application users run, and HaikuDepotServer (HDS), which knows what each repository contains.

- **Repository:** a web directory of `.hpkg` packages plus a `repo` catalog file (binary HPKR format), `repo.info` and `repo.sha256`.
- **Import:** HDS periodically downloads each registered repository's catalog to learn what is available; for HaikuPorts this happens about daily.
- **Faster updates:** HDS has an API that tells it to import immediately, which a build script can call right after publishing.
- **New repositories:** HDS supports several; one is added by an HDS administrator registering it.

## Automatic distribution

A recipe change reaches users in six scripted steps, all part of the nightly run.

1. A recipe change is accepted through review (with a green build and the supply-chain checks).
2. The nightly run builds changed recipes in the Haiku VM, producing `.hpkg` files.
3. Packages that pass their tests go into the **testing** repository; `package_repo` regenerates `repo`, `repo.info` and `repo.sha256`.
4. The repository is published over HTTPS.
5. The script calls HDS's import API so the app store updates within minutes instead of a day.
6. After a soak period with no new failures, a maintainer (or a rule) promotes packages from testing to **stable**, repeating steps 3–5 for the stable repository.

If any step fails, nothing is published and a ticket is filed against the recipe's component.

## Our own app store server, or Haiku's?

The two are not exclusive: a RenkuOS store for RenkuOS-specific packages, and recipes upstreamed to HaikuPorts for everything general.

| | Run our own HDS | Publish into Haiku's HDS |
| --- | --- | --- |
| Branding and curation | Ours: RenkuOS store, our ratings and screenshots | Haiku's |
| Server cost | ~1.5–2 GB RAM plus its own PostgreSQL on our server | None |
| Admin work | Updates, backups, moderation | Ask Haiku admins to register our repo |
| Control over import timing | Full | Depends on their setup and API access |
| Reach | RenkuOS users | All Haiku users |

## Managing packages in Olympus

Olympus would be the control panel for what gets published; HDS stays the storefront.

- **Channels:** testing and stable repositories, with promotion recorded in the audit log.
- **Per-package page:** current version in each channel, last build result, linked tickets, and who promoted it.
- **Pull a package:** a maintainer can remove a version from a channel; the next publish drops it from the catalog.
- **Keys and access:** whoever can publish to the repository effectively ships code to every user. Publishing credentials live only on the build server, held outside the database like the git credentials, and only named maintainers can promote to stable.

Whether to add signatures on top of the repository checksum file is an open question for the team.

## Open questions

- [ ] Our own HDS, Haiku's, or both?
- [ ] Which packages are RenkuOS-only, and which go upstream to HaikuPorts?
- [ ] Who can promote packages from testing to stable?
- [ ] How long do packages soak in testing before promotion?
- [ ] Do we sign repositories beyond the checksum file?

## Sources

- [HaikuDepotServer: repositories](https://depot.haiku-os.org/__docs/repositories.html)
- [Haiku blog: Repository Files and Identifiers](https://haiku-os.org/blog/apl/2020-07-11_repository_identification)
- [Haiku forum: How to implement a new HaikuDepot repository](https://discuss.haiku-os.org/t/how-to-implement-a-new-haikudepot-repository/9199)
- [Haiku: Setting up a software repository](https://www.haiku-os.org/node/9579)
- [Haiku dev ticket #14717](https://dev.haiku-os.org/ticket/14717)

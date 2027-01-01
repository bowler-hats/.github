# .github

**The shared pieces of the organization's repositories: the guard, the reusable workflows, the Renovate preset and the starter kit.**

It holds the organization's profile (`profile/`), its default security policy (`SECURITY.md`) and contribution note (`CONTRIBUTING.md`), the guard required on every pull request (`garde/`, `.github/workflows/garde.yml`), the reusable workflows every repository calls (common check, versions, image, delivery: `.github/workflows/`, `release/`), the shared Renovate preset (`renovate-config.json`) and the starter kit of new repositories (`kit/`).

## Use

A repository starts from `kit/template/` (`kit/README.md`) and calls the reusable workflows at a pinned commit that Renovate advances. The guard's rules and its approval page: `garde/README.md`.

## Status

Active. Versions `vX.Y.Z`; what changed in each one: [releases](https://github.com/bowler-hats/.github/releases).

Security problems: see the [security policy](SECURITY.md). Contributions: see the [contribution note](CONTRIBUTING.md).

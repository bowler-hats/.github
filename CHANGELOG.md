# Changelog

Newest version first. Each version: `## vX.Y.Z (YYYY-MM-DD)`, then two sentences.

## v0.2.0 (2026-12-10)
The guard judges a runner choice added alone to a job of a private repository (a computed runs-on, a self-hosted runner), instead of waiting for the owner's approval: it grants no right. In a public repository, a reusable workflow, a workflow with a risky trigger, or with a right, a secret or an environment added, it stays sensitive.

## v0.1.0 (2026-12-10)
Shared reusable workflows for versions (the changie number checked in the pull request, then the tag and an immutable release after the merge), container images (SBOM, provenance, weekly Trivy) and delivery to a deploy branch, and this repository's own versions. Each repository calls them at a pinned commit with this version tag, which Renovate advances, instead of keeping its own release scripts.

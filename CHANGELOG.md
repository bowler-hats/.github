# Changelog

Newest version first. Each version: `## vX.Y.Z (YYYY-MM-DD)`, then two sentences.

## v0.1.0 (2026-12-10)
Shared reusable workflows for versions (the changie number checked in the pull request, then the tag and an immutable release after the merge), container images (SBOM, provenance, weekly Trivy) and delivery to a deploy branch, and this repository's own versions. Each repository calls them at a pinned commit with this version tag, which Renovate advances, instead of keeping its own release scripts.

# Release and Integration Process

Enmesh Studio uses Trunk-Based Development and Conventional Commits for [Enmesh Suite](https://enmesh.app) releases.

## 1. Branching and Integration

- `main` is the single integration branch and must stay green and ready to release.
- Land all changes through short-lived branches (`feat/...`, `fix/...`, `docs/...`, `ci/...`) and squash-merge pull requests whose titles follow [Conventional Commits](../CONTRIBUTING.md#conventional-commits).
- Merge commits and rebase merges are disabled on `enmesh-app/enmesh-studio`.
- GitHub deletes merged head branches automatically.

## 2. Branch and Tag Protection Rulesets

GitHub Repository Rulesets manage protection declaratively via `enmesh-app/infra`:

- Protect `main` branch: requires pull requests (`1` approval, Code Owner review, resolved review threads, linear history) and passing `Conventional PR Title` and `Python Unit Tests` checks, with Repository Admin bypass.
- Protect release tags: blocks deletion and force updates on published `v*` tags.

## 3. Automated SemVer Releases

Enmesh Studio follows [Semantic Versioning 2.0.0](https://semver.org/) with pre-1.0 rules (`0.x.y`) until `1.0.0`:

1. When commits merge to `main`, `.github/workflows/release.yml` runs Release Please (`release-please-config.json` and `.release-please-manifest.json`). The Release PR updates `CHANGELOG.md` and bumps `__version__` in `workbench/__init__.py`.
2. Merging the Release PR creates tag `vX.Y.Z` and publishes the GitHub Release notes.

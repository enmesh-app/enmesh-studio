# Release & Integration Strategy

Enmesh Studio follows the same **Trunk-Based Development** and **Conventional Commits** model used across the [Enmesh Suite](https://enmesh.app).

---

## 1. Branching & Integration

- **`main` is the single integration branch** and must stay green and releasable.
- All changes land via short-lived topic branches (`feat/...`, `fix/...`, `docs/...`, `ci/...`) and **Squash & Merge** pull requests whose titles follow [Conventional Commits](../CONTRIBUTING.md#conventional-commits).
- Merge commits and rebase merges are disabled on `enmesh-app/enmesh-studio`, and merged branches are deleted automatically.

---

## 2. Branch & Tag Protection Rulesets (Managed via `enmesh-app/infra`)

- **`Protect main branch`:** Requires pull requests (`1` approval, dismiss stale reviews, Code Owner review, resolved review threads), linear history, and up-to-date `Conventional PR Title` + `Python Unit Tests` checks (with Repository Admin bypass for maintainers).
- **`Protect release tags`:** Blocks deletion and force-updates on published `v*` tags.

---

## 3. Automated SemVer Releases (Release Please)

Enmesh Studio follows **[Semantic Versioning 2.0.0](https://semver.org/)** with pre-1.0 rules (`0.x.y`) until `1.0.0`:

1. As Conventional Commits merge to `main`, `.github/workflows/release.yml` runs **Release Please** (`release-please-config.json` + `.release-please-manifest.json`), maintaining a living **Release PR** (`chore(release): release X.Y.Z`) that updates `CHANGELOG.md` and bumps `__version__` in `workbench/__init__.py`.
2. Merging the Release PR automatically tags `vX.Y.Z` and publishes the GitHub Release with generated release notes.

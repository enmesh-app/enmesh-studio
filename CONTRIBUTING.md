# Contributing to Enmesh Studio

Enmesh Studio belongs to the [Enmesh Suite](https://enmesh.app). Studio builds on [the original Hermes workflow](https://github.com/PermissionWest9850/hermes-kobra-s1) by PermissionWest9850. Read [LICENSE](LICENSE), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), [AI_POLICY.md](AI_POLICY.md), and [docs/style-guide.md](docs/style-guide.md) first.

## Ways to Contribute

- For a bug, include steps to reproduce it with a synthetic sample. List the operating system and relevant Python, SolidCraft, and slicer versions.
- Open an issue before implementing new printer protocols, slicer integrations, or CAD tools so we can agree on public APIs and test coverage.
- Submit focused pull requests with regression tests in `tests/` and matching updates in `docs/` and `README.md`.

## Verification Before Opening a PR

Install optional OIDC packages and run all unit tests from the repository root:

```bash
python3 -m pip install -r requirements-oidc.txt
python3 -m unittest discover -s tests
```

If you cannot run a hardware test for a printer action, state clearly which printer actions remain untested. Fixture tests establish parser behavior, while physical printer behavior requires hardware observation.

For slicing changes, summarize the source model, output file, review report, slicer version, and selected presets. Strip usernames, printer addresses, serial numbers, API keys, and private models from logs and fixtures. Use synthetic data or public test samples only.

## Conventional Commits

Enmesh Studio requires [Conventional Commits 1.0.0](https://www.conventionalcommits.org/) on all commits and pull request titles. CI blocks non-conforming PR titles.

```text
<type>(<optional-scope>): <short imperative summary>

[optional body explaining why]

[optional footer(s), such as BREAKING CHANGE: ... or Closes #123]
```

### Allowed Types

| Type | When to use |
| :--- | :--- |
| `feat` | A new user feature |
| `fix` | A bug fix |
| `docs` | Documentation, README, or comment updates |
| `style` | CSS or formatting changes that keep behavior identical |
| `refactor` | Code changes with no bug fix or new feature |
| `perf` | Performance improvements |
| `test` | Unit or integration test updates |
| `build` | Dependencies, packaging, or container builds |
| `ci` | GitHub Actions workflows and automation |
| `chore` | Maintenance tasks and repository tooling |
| `revert` | Reverts to a prior commit |

Allowed scopes: `web`, `cad`, `worker`, `orca`, `desktop`, `auth`, `integrations`, `docs`, `ci`, `test`.

Examples:

- `feat(cad): add chamfer operation to conversational modeling schema`
- `fix(orca): resolve inherited filament preset lookup in nested catalogs`
- `docs: clarify reverse-proxy OIDC header rules`
- `ci: add Release Please workflow for automated SemVer tags`

## AI-Assisted Contributions Policy

AI coding tools are welcome under [AI_POLICY.md](AI_POLICY.md) and [AGENTS.md](AGENTS.md):

- You own every line of code, tests, attribution, and license compliance in your PR. Read diffs line by line and run the test suite yourself.
- List any substantially AI-generated files or sections in the pull request template along with what you tested.
- Bulk-generated, unverified, or noisy pull requests will be closed without review.
- Never paste real printer credentials, API keys, private models, or personal information into prompts or commits.

## License, External Tools, and Attribution

- Inherited source retains the original MIT notice in [LICENSE](LICENSE). Preserve notices on all copied or edited files.
- State the origin, commit or version, and license of any external material in your PR and update [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- SolidCraft, OrcaSlicer, and PrusaSlicer run as separate programs. Never commit their binaries, source code, or stock preset files.

## Style, Release, and Security

Follow [docs/style-guide.md](docs/style-guide.md), [docs/release-process.md](docs/release-process.md), and [AGENTS.md](AGENTS.md). Report security vulnerabilities privately under [SECURITY.md](SECURITY.md) rather than public issues.

# Contributing

Thanks for your interest in contributing. This project is part of an active development portfolio; APIs and behavior may change between releases. Issues and PRs are welcome.

## Reporting issues

When opening an issue, please include:

- The version (or commit) you're on
- Your platform / language runtime version
- A minimal reproduction
- What you expected vs. what happened

If you have a fix or workaround, mention it — even partial information helps.

## Pick an issue

- All open work is on the public roadmap board: https://github.com/orgs/cryptuon/projects/1
- Labels: [`good first issue`](https://github.com/cryptuon/mentat/labels/good%20first%20issue) marks small, self-contained items; [`help wanted`](https://github.com/cryptuon/mentat/labels/help%20wanted) marks work the maintainers would welcome; [`agent-ready`](https://github.com/cryptuon/mentat/labels/agent-ready) marks issues that name the files involved and have "Done when" criteria, suitable for a coding agent.
- Comment on an issue to claim it before you start, keep each PR to one issue, and link it with `Fixes #N`.
- Issues without these labels may need a design decision first; the linked RFC discussions are the place to weigh in.
- The org-wide guide is at https://github.com/cryptuon/.github/blob/main/CONTRIBUTING.md and the code of conduct at https://github.com/cryptuon/.github/blob/main/CODE_OF_CONDUCT.md.

## Development setup

[`AGENTS.md`](./AGENTS.md) lists the exact build, lint and test commands for each app (they match CI) and the repository layout. In short: Anchor programs in `apps/solana-programs` (Rust), backend and AI agents in `apps/backend` and `apps/ai-agents` (Python 3.12, uv), web app and indexer in `apps/web` and `apps/indexer` (Node 22).

Ground rules specific to Mentat:

- Never commit keypairs, wallet files or `.env` files, and never deploy to mainnet-beta or use a funded wallet. Localnet and devnet only.
- Do not add performance or security claims to the README or docs without a reproducible benchmark or test in the repo.
- Tests should run offline: no API keys, databases or validators unless clearly marked.

## Pull requests

1. **Fork** the repository and create a feature branch from `main`.
2. **Make focused changes**: keep each PR scoped to one logical change.
3. **Add tests** for new behavior or bug fixes when there's a reasonable place to put them.
4. **Run existing tests** locally and ensure they pass.
5. **Write a clear commit message** that explains *why* the change is needed, not just *what* changed.
6. **Open a PR** with a description that covers motivation, approach, and any tradeoffs.

Smaller, well-described PRs are merged faster than large multi-purpose ones.

## Code style

- Match the existing style in the file you're editing.
- If the repo has a formatter or linter configured (`rustfmt`, `black`, `prettier`, etc.), run it before pushing.
- Add type annotations where the language supports them.
- Avoid drive-by reformatting unrelated code in the same PR.

## Tests

- Add tests for new behavior when there's a reasonable place to put them.
- Update tests that the change breaks rather than deleting them; if behavior is genuinely deprecated, document why in the PR.

## Documentation

- Update the README or docs site (`documentation/`) when public behavior changes.
- New features that are reachable from the public API need at least a one-paragraph note.

## Areas that need help

- Documentation polish and missing examples
- Test coverage on edge cases
- Platform-specific bug reports
- Real-world usage notes

## Releasing

Maintainers only. Move the `[Unreleased]` entries in `CHANGELOG.md` under a new `## [X.Y.Z] - YYYY-MM-DD` heading, bump the app versions if needed, and merge that to `main`.
Then tag the merge commit `vX.Y.Z` and push the tag (`git tag vX.Y.Z && git push origin vX.Y.Z`).
The release workflow creates the GitHub Release with that `CHANGELOG.md` section as its notes, and fails if the section is missing.

## Code of conduct

- Be respectful and constructive.
- Focus on technical merit.
- Help others learn and improve.
- Don't tolerate harassment.

## Questions

Ask in [Q&A discussions](https://github.com/cryptuon/mentat/discussions/categories/q-a) if you're unsure about:

- Whether a contribution is in scope
- How to set up the development environment
- Architecture or design decisions
- Whether a feature is planned

Reaching the maintainers privately: **contact@cryptuon.com**. Security findings go in public issues with the `security` label (they are public on purpose while the project is pre-launch); see [`SECURITY.md`](./SECURITY.md) for the private option.

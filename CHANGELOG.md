# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

No version has been tagged yet. Mentat is a prototype; the Anchor programs are not audited and settlement is partly placeholder code.

### Added

- Wallet sign-in challenges: `POST /api/v1/auth/challenge` issues a short-lived nonce and message, and a shared verifier checks base58 Ed25519 signatures and consumes each challenge atomically (#90).
- AI-assisted market drafting: a Scout / Draft / Validator pipeline on DSPy (OpenAI or Anthropic models).
- Curation workflow: FastAPI backend and a Vue 3 Curator Console with bulk actions, diff view and version history.
- Anchor programs `market-factory` (markets, a per-outcome AMM, liquidity) and `market-settlement` (proof records, resolution, disputes).
- An event indexer scaffold (TypeScript, PostgreSQL, Anchor event parser).
- Phantom and Solflare wallet integration.
- GitHub Actions CI for the Anchor programs, backend, AI agents, web app and indexer.

### Changed

- Drafts stay out of the curator queue until the creator submits them (#23, #44).
- Trading and new liquidity stop at the resolution deadline (#43).
- Agent LLM output is read with tested helpers instead of ad-hoc parsing (#45).
- The governance-token idea was withdrawn; the tokenomics page now covers fees and incentives only.

### Fixed

- Auto-submit now submits the newly created draft. If submission fails, the draft ID remains available for recovery (#77).
- `initialize_market` no longer computes the pool invariant (#47).
- Selling a whole position no longer fails with `DivisionByZero`.
- List endpoints validate sort and paging values (#46).
- The web app builds (missing `apiClient.ts`, npm peer resolution), the indexer type-checks, and the AI agents work on current DSPy.

### Security

- The committed market-settlement program keypair was removed (it must be treated as public).
- The backend refuses unverified wallet login and default secrets outside development.

[Unreleased]: https://github.com/cryptuon/mentat/commits/main

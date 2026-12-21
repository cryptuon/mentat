# AGENTS.md

Notes for coding agents (and humans) working on Mentat, a prototype of AI-drafted, human-curated prediction markets on Solana with zkTLS-based resolution in development. It is a monorepo: Anchor programs (Rust), a FastAPI backend and DSPy agents (Python), a Vue 3 web app and a Solana event indexer (TypeScript).

## Commands

These match `.github/workflows/ci.yml`. Each block runs from the directory named in its heading.

`apps/solana-programs` (Rust stable; clippy warnings fail CI):

```sh
cargo fmt --all -- --check
cargo clippy --all-targets -- -D warnings
cargo test                      # host unit tests (no validator needed)
```

CI does not run `anchor build` or `anchor test` (no Solana toolchain in CI yet). If you have Anchor and the Solana CLI installed, `anchor build` and `anchor test` against a local validator are the next level of checking; never deploy anywhere except localnet or devnet, and never use a funded wallet.

`apps/backend` (Python 3.12, uv):

```sh
uv venv && uv pip install -e ".[dev]"
.venv/bin/ruff check src tests
.venv/bin/pytest -q
```

`apps/ai-agents` (Python 3.12, uv):

```sh
uv venv && uv pip install -r requirements.txt
.venv/bin/ruff check src tests
.venv/bin/pytest -q             # offline; no API keys needed
```

`apps/web` and `apps/indexer` (Node 22):

```sh
npm ci
npm run build                   # web: vite build
npm run typecheck && npm run build   # indexer: tsc --noEmit, then tsc
```

## Layout

- `apps/solana-programs/programs/market-factory/`: markets, a per-outcome AMM, liquidity, market state machine. One file per instruction in `src/instructions/`; account layouts in `src/state.rs`; errors in `src/errors.rs`; events in `src/events.rs`.
- `apps/solana-programs/programs/market-settlement/`: proof records, resolution, disputes, payouts. Same layout. `verify_proof` and `claim_payout` are placeholders today (see open `security` issues).
- `apps/solana-programs/tests/`: Anchor TypeScript tests (need a local validator; not run in CI).
- `apps/backend/src/`: FastAPI app (`main.py`), settings (`config.py`), Tortoise models, Pydantic schemas, routes in `api/v1/`, JWT helpers in `middleware/auth.py`. Tests in `apps/backend/tests/`.
- `apps/ai-agents/src/`: Scout, Draft and Validator agents (`agents/`), the orchestrator, settings and shared types. Tests in `apps/ai-agents/tests/`.
- `apps/web/src/`: Vue 3 app. `services/api.ts` is the real backend client; `services/mockApi.ts` still backs several views. Program IDLs used by the web app are in `src/idl/`.
- `apps/indexer/src/`: log listener, Anchor event parser, PostgreSQL repository and schema (`schema.sql`).
- `apps/proof-service/`: planned zkTLS prover service; empty today.
- `documentation/`: MkDocs source for https://docs.cryptuon.com/mentat/. `docs/`: design notes and historical milestone reports.

## Conventions

- Anchor programs: use checked arithmetic (`checked_*` with a program error), keep pure maths in small functions with `#[cfg(test)]` unit tests next to them, and validate every `AccountInfo` / `CHECK:` account explicitly (owner, PDA seeds, `has_one`).
- Python: Ruff config lives in each `pyproject.toml`. Settings come from `pydantic-settings`; never hard-code secrets or keys, and keep `.env` files out of git (`.env.example` documents variables).
- Both Python apps use a top-level package named `src`, so they cannot be imported into one process by name. Do not add more `sys.path` hacks; see the open issue about it.
- Tests must not need network access, API keys, a database or a Solana validator unless they are explicitly marked and documented.
- Keep GitHub Actions pinned by commit SHA, as in the existing workflow.

## Do not touch

- Program IDs (`declare_id!`, `Anchor.toml`, `.env.example` files) except in the issue that rotates them.
- Keypairs: never commit any keypair JSON, wallet file or `.env`. Never deploy to mainnet-beta or use a funded wallet.
- Performance, latency or security claims in `README.md`, `ROADMAP.md` or `documentation/`. Do not add figures without a reproducible benchmark or test in the repo.
- Lockfiles (`Cargo.lock`, `package-lock.json`, `yarn.lock`) beyond what your change needs.
- `docs/` milestone reports are historical records; correct them only when they mislead about the current state.

## Picking work

- Look for issues labelled [`agent-ready`](https://github.com/cryptuon/mentat/issues?q=is%3Aissue+is%3Aopen+label%3Aagent-ready): they name the files involved and list "Done when" criteria.
- All open work is on the roadmap board: https://github.com/orgs/cryptuon/projects/1
- Comment on the issue to claim it, keep the PR to one issue, and link it with `Fixes #N`.
- Security problems go in public issues with the `security` label by default; private vulnerability reporting is for findings that must stay private (see `SECURITY.md`).
- See `CONTRIBUTING.md` for the PR flow.

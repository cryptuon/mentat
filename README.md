<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/banner-dark.svg">
    <img src=".github/assets/banner-light.svg" alt="Mentat: AI-drafted, human-curated prediction markets on Solana" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/cryptuon/mentat/actions/workflows/ci.yml"><img src="https://github.com/cryptuon/mentat/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/status-prototype-orange" alt="Status: prototype">
  <img src="https://img.shields.io/badge/token-none-lightgrey" alt="Token: none">
  <a href="https://github.com/cryptuon/mentat/issues?q=is%3Aopen+label%3A%22good+first+issue%22"><img src="https://img.shields.io/github/issues/cryptuon/mentat/good%20first%20issue?label=good%20first%20issues" alt="Good first issues"></a>
  <a href="https://github.com/cryptuon/mentat/discussions"><img src="https://img.shields.io/github/discussions/cryptuon/mentat" alt="Discussions"></a>
  <img src="https://img.shields.io/badge/Solana-Anchor-9945FF" alt="Solana / Anchor">
</p>

<p align="center">
  <a href="https://docs.cryptuon.com/mentat/">Docs</a> ·
  <a href="https://mentat.cryptuon.com/">Website</a> ·
  <a href="https://github.com/orgs/cryptuon/projects/1">Roadmap board</a> ·
  <a href="https://github.com/cryptuon/mentat/discussions">Discussions</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="https://github.com/cryptuon/talent">Talent hub</a>
</p>

> **Prototype, not audited.** Mentat is under active development. APIs,
> schemas, and on-chain layouts will change. The Anchor programs have not been
> audited and settlement is still partly placeholder code (see
> [Status](#status)). Do not use it with real funds. Issues and PRs welcome.

## What and why

Mentat is a prototype of **AI-drafted, human-curated prediction markets on Solana, with zkTLS-based resolution in
development.** A Scout → Draft → Validator agent pipeline turns a one-line idea into a fully specified market
(question, outcomes, resolution criteria, candidate data source), and a human curator approves it before it goes live.
The goal is for outcomes to be *resolved from zkTLS attestations* of a named HTTPS source, so settlement rests on a
small, explicit trust assumption instead of a committee or token vote. zkTLS does not remove trust entirely: on-chain,
a notary or attestor signature stands in for the TLS session, so the trust moves to that key
([TLSNotary, June 2026](https://tlsnotary.org/blog/2026/06/17/public-verifiability/)). That resolution path is not built yet.

<p align="center"><img src=".github/assets/terminal.svg" alt="Terminal session: cargo test runs the market-factory program unit tests, 13 passed" width="860"></p>

## Status

| | |
|---|---|
| **Works** | DSPy agent drafting (Scout / Draft / Validator, OpenAI or Anthropic models); FastAPI backend with JWT email/password auth and the curation workflow; Vue 3 Creator Studio and Curator Console (bulk actions, diff view, version history); Anchor `market-factory` and `market-settlement` programs compile and have host unit tests; Phantom and Solflare wallet integration |
| **In progress** | Settlement: `verify_proof` trusts a caller-supplied boolean and any signer can verify proofs and resolve markets; `claim_payout` uses a hard-coded share count and does not transfer lamports; resolution does not update the market account in `market-factory`; the AMM slippage check ignores price; the event indexer is a scaffold (indexing switched off in `apps/indexer/src/index.ts` until IDLs are loaded, no backfill); several web views still read from `mockApi.ts`; `/api/v1/ai/refine-draft` and `/api/v1/ai/validate-draft` return 501; wallet-only login has no signature check, so it is disabled outside `ENVIRONMENT=development` |
| **Planned** | zkTLS prover service (`apps/proof-service/` is empty) and on-chain attestation checks (M4); security audit (M5) |

The Scout agent asks the model for candidate sources; it does not yet check that a source is zkTLS-attestable.
Validator scores are LLM-assigned, not a guarantee, and generation latency has not been benchmarked. See
[`PROJECT-STATUS.md`](./PROJECT-STATUS.md) and the [issue tracker](https://github.com/cryptuon/mentat/issues).

**Token:** none exists, and this repo contains no token code. Whether Mentat ever has a token is for the community to decide by consensus; any token would be earned, never sold.

## How it works

```mermaid
flowchart LR
    idea["Market idea"] --> web["apps/web: Creator Studio"]
    web -->|"HTTP + JWT"| api["apps/backend: FastAPI api/v1"]
    api --> agents["apps/ai-agents: orchestrator"]
    subgraph agentsPipeline["AI agents draft"]
        scout["Scout agent"] --> draft["Draft agent"] --> validator["Validator agent"]
    end
    agents --> scout
    validator -->|"draft + scores"| api
    api --> curator["apps/web: Curator Console"]
    curator -->|"human approves"| factory["market-factory program"]
    factory -->|"AMM trades"| trading["apps/web: TradingPanel"]
    factory -.->|"events"| indexer["apps/indexer (scaffold)"]
    trading --> settlement["market-settlement program"]
    proof["apps/proof-service: zkTLS prover (planned)"] -.->|"attestation"| settlement
    settlement -->|"resolve, dispute, payout"| payout["Claim payout"]

    classDef planned stroke-dasharray: 5 5;
    class proof,indexer planned;
```

Agents draft, curators approve, `market-factory` creates the market and runs a simple per-outcome AMM, and
`market-settlement` records proofs, resolves markets, handles disputes and pays out. Dashed nodes are scaffolded or
planned. Programs live in `apps/solana-programs/programs/`.

## Features

| Feature | Status | Link |
|---|---|---|
| AI-assisted market drafting (Scout / Draft / Validator) | ✅ works | [`apps/ai-agents/src/agents/`](apps/ai-agents/src/agents/) |
| Validation scores (quality, safety, clarity) | ✅ works | [`validator.py`](apps/ai-agents/src/agents/validator.py) |
| Curator Console: bulk claim/approve/reject, diff view, version history, audit trail | ✅ works | [`CuratorConsole.vue`](apps/web/src/views/CuratorConsole.vue) |
| JWT email/password auth | ✅ works | [`apps/backend/src/middleware/auth.py`](apps/backend/src/middleware/auth.py) |
| Market creation, per-outcome AMM, liquidity (`market-factory`) | 🚧 in progress | [`market-factory`](apps/solana-programs/programs/market-factory/) |
| Proofs, resolution, disputes, payouts (`market-settlement`) | 🚧 in progress (placeholder verification) | [`market-settlement`](apps/solana-programs/programs/market-settlement/) |
| Solana event indexer | 🚧 in progress (scaffold) | [`apps/indexer/`](apps/indexer/) |
| Discovery Hub, Market Detail, Account Dashboard on live data | 🚧 in progress (`mockApi.ts`) | [`apps/web/src/views/`](apps/web/src/views/) |
| Iterative AI refinement from curator feedback | 📋 planned | [`ai_generation.py`](apps/backend/src/api/v1/ai_generation.py) |
| zkTLS resolution and automated settlement | 📋 planned | [`ROADMAP.md`](ROADMAP.md) |

## Quick start

Prerequisites: Rust stable, Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 22. PostgreSQL for running the
backend locally. These commands mirror [`.github/workflows/ci.yml`](.github/workflows/ci.yml) and
[`AGENTS.md`](AGENTS.md).

```bash
git clone https://github.com/cryptuon/mentat && cd mentat

# Anchor programs: fmt, clippy, host unit tests (no validator needed)
(cd apps/solana-programs && cargo fmt --all -- --check && cargo clippy --all-targets -- -D warnings && cargo test)

# Backend
(cd apps/backend && uv venv && uv pip install -e ".[dev]" && .venv/bin/ruff check src tests && .venv/bin/pytest -q)

# AI agents (tests are offline; no API keys needed)
(cd apps/ai-agents && uv venv && uv pip install -r requirements.txt && .venv/bin/ruff check src tests && .venv/bin/pytest -q)

# Web app and indexer
(cd apps/web && npm ci && npm run build)
(cd apps/indexer && npm ci && npm run typecheck && npm run build)
```

Run it locally:

```bash
cd apps/backend && uv sync && make upgrade && make dev   # API on http://localhost:8000
cd apps/web && npm install && npm run dev                # UI on http://localhost:5173
cd apps/ai-agents && uv sync && export OPENAI_API_KEY="your-key" && uv run python examples/quickstart.py   # or ANTHROPIC_API_KEY
```

CI does not run `anchor build` / `anchor test`. If you have Anchor and the Solana CLI, run them against a local
validator; never deploy anywhere except localnet or devnet, and never use a funded wallet. More detail in
[`QUICK-START.md`](./QUICK-START.md) and the per-app READMEs under [`apps/`](./apps/).

## Project layout

```
mentat/
├── apps/
│   ├── solana-programs/  # Anchor programs: market-factory, market-settlement (+ TS tests, need a validator)
│   ├── backend/          # FastAPI + TortoiseORM + Aerich migrations; routes in src/api/v1/
│   ├── ai-agents/        # DSPy Scout, Draft, Validator agents and the orchestrator
│   ├── web/              # Vue 3 app: Creator Studio, Curator Console, trading views
│   ├── indexer/          # TypeScript Solana event indexer -> PostgreSQL (scaffold)
│   └── proof-service/    # zkTLS proof service (planned; empty today)
├── documentation/        # MkDocs source for docs.cryptuon.com/mentat
├── docs/                 # Design notes, milestone reports, deep-dives
└── config/, infra/, scripts/, tests/
```

## Contributing

New contributors are very welcome, whether you write Rust, Python, TypeScript or docs.

- Start with a [`good first issue`](https://github.com/cryptuon/mentat/issues?q=is%3Aopen+label%3A%22good+first+issue%22),
  or an [`agent-ready`](https://github.com/cryptuon/mentat/issues?q=is%3Aopen+label%3Aagent-ready) issue (each names
  the files involved and lists "Done when" criteria).
- All open work is on the [roadmap board](https://github.com/orgs/cryptuon/projects/1); ideas and questions go to
  [Discussions](https://github.com/cryptuon/mentat/discussions).
- Read [`CONTRIBUTING.md`](./CONTRIBUTING.md) and [`AGENTS.md`](./AGENTS.md) (exact build, lint and test commands,
  which match CI). Comment on an issue to claim it.
- Looking for longer-term involvement? See the [talent hub](https://github.com/cryptuon/talent).
- Security problems: open an issue with the `security` label (findings are public on purpose while Mentat is
  pre-launch); see [`SECURITY.md`](./SECURITY.md) for the private option.

Cryptuon Research is community-driven, with no company behind it; mainnet deployments and tokens happen only by community consensus ([charter](https://github.com/cryptuon/.github/blob/main/CHARTER.md)).

## Contributors

Thanks to everyone who has contributed. Pick an issue labelled [`good first issue`](https://github.com/cryptuon/mentat/issues?q=is%3Aopen+label%3A%22good+first+issue%22)
or browse the [roadmap board](https://github.com/orgs/cryptuon/projects/1) to join them.

[![Contributors](https://contrib.rocks/image?repo=cryptuon/mentat)](https://github.com/cryptuon/mentat/graphs/contributors)

See the [org-wide contributors wall](https://github.com/cryptuon/.github/blob/main/CONTRIBUTORS.md).

## Reference

### Vision

- **Permissionless creation:** AI agents draft market questions, resolution criteria, and liquidity terms so anyone can launch high-quality markets with minimal friction, and a human curator stays accountable for what ships.
- **Cryptographic settlement:** zkTLS proofs bridge real-world data into Solana smart contracts, replacing trusted arbiters with verifiable outcomes anyone can check.
- **Fanatical usability:** A Polymarket-inspired UX couples rapid deployment with transparent discovery, proof timelines, and curator guardrails.

### How Mentat compares

The Mentat column describes the design target; see [Status](#status) for what is built. The incumbents are live,
liquid and far more mature.

| Dimension | Mentat | Polymarket | Kalshi | Trusted-oracle markets |
|-----------|--------|-----------|--------|------------------------|
| **Market creation** | AI-drafted, human-curated | Team / community proposed | Exchange-listed only | Manual |
| **Resolution** | Planned: zkTLS attestation of an HTTPS source, checked on-chain | UMA optimistic oracle (token-holder vote) | Regulated exchange (CFTC) | Oracle operator / committee |
| **Trusted arbiter?** | Goal: only an explicit notary/attestor key plus a dispute window | Yes, dispute resolution by voters | Yes, the exchange | Yes, the oracle |
| **Chain** | Solana | Polygon | Off-chain / regulated | Various |
| **Liquidity & maturity** | Early, pre-production | Deep, live | Deep, regulated | Varies |
| **Verifiability** | Planned: anyone can re-check the attestation | Depends on the dispute vote | Trust the exchange | Trust the operator |

Tradeoffs to be clear about: zkTLS resolution only works when a market's outcome is attestable from a real-world
HTTPS source, it still trusts the notary or attestor that witnessed the session, and Mentat is early: liquidity,
source coverage, and audits are still ahead of us (see [`ROADMAP.md`](./ROADMAP.md)).

### Roadmap

See [`ROADMAP.md`](./ROADMAP.md) for the full vision, near/mid/long-term milestones, and the cheapest path to production.

- **M1 - Research & Design** (complete): market standard, AI architecture, system integration plan
- **M2 - Creator MVP** (complete): backend API with auth, AI agents, Creator Studio, Curator Console, web-backend integration
- **M3 - On-Chain Prototype** (current; scaffolded, settlement still placeholder): `market-factory`, `market-settlement`, event indexer, wallet integration, trading interface
- **M4 - zkTLS Integration** (next): zkTLS oracle, automated settlement, resolution verification
- **M5 - Production Launch** (planned): security audit, performance work, mobile app, onboarding

### Tech stack

| Layer | Technology |
|-------|-----------|
| **Frontend** | Vue 3, Pinia, TypeScript, Vite |
| **Backend** | FastAPI, TortoiseORM, PostgreSQL, Aerich |
| **AI** | DSPy, OpenAI or Anthropic models |
| **Blockchain** | Solana, Anchor |
| **Indexer** | Node.js, TypeScript, PostgreSQL, WebSocket |
| **Wallets** | Phantom, Solflare |
| **Auth** | JWT, bcrypt |
| **Verification** | zkTLS (planned, M4) |

### Documentation

The published documentation site is [docs.cryptuon.com/mentat](https://docs.cryptuon.com/mentat/); its source lives
in [`documentation/`](./documentation/). A larger archive of design notes and milestone reports is in
[`docs/`](./docs/README.md):

- Implementation: [M2 Completion Summary](./docs/M2-COMPLETION-SUMMARY.md) · [Creator Studio Enhancement](./docs/CREATOR-STUDIO-ENHANCEMENT.md) · [Curator Console Enhancement](./docs/CURATOR-CONSOLE-ENHANCEMENT.md) · [AI Agents Summary](./docs/AI-AGENTS-SUMMARY.md) · [Integration Guide](./docs/INTEGRATION.md)
- Architecture & design: [Product Overview](./docs/product-overview.md) · [AI Architecture](./docs/ai-architecture.md) · [System Integration](./docs/system-integration.md) · [Market Standard](./docs/market-standard.md)
- Blockchain & economics: [Solana Market Schema](./docs/solana-market-schema.md) · [Fee Model](./docs/fee-model.md) · [Fees & incentives](./docs/tokenomics.md) (protocol fees, bonds and bounties; no token)

### Support

[Documentation](https://docs.cryptuon.com/mentat/) · [Website](https://mentat.cryptuon.com/) ·
[GitHub Issues](https://github.com/cryptuon/mentat/issues) · [GitHub Discussions](https://github.com/cryptuon/mentat/discussions)

---

## Part of Cryptuon Research

`mentat` is one of [20 open-source blockchain-infrastructure projects](https://www.cryptuon.com/projects) from **[Cryptuon Research](https://www.cryptuon.com)** — blockchain theory, shipped as protocols.

**Related projects:** [Moby Market](https://mobymarket.cryptuon.com/) · [PolyBot](https://polybot.cryptuon.com/) · [Sarpoy](https://sarpoy.cryptuon.com/)

Docs: [docs.cryptuon.com/mentat](https://docs.cryptuon.com/mentat/) · Contact: [contact@cryptuon.com](mailto:contact@cryptuon.com)

Part of [Cryptuon Research](https://www.cryptuon.com). MIT licensed. See [LICENSE](LICENSE).

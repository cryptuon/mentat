# Mentat Protocol

[![CI](https://github.com/cryptuon/mentat/actions/workflows/ci.yml/badge.svg)](https://github.com/cryptuon/mentat/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/cryptuon/mentat)](LICENSE)

**[🌐 Site](https://mentat.cryptuon.com/) · [📚 Docs](https://docs.cryptuon.com/mentat/) · [🔬 Cryptuon Research](https://github.com/cryptuon)**

> **Prototype, not audited.** Mentat is under active development. APIs,
> schemas, and on-chain layouts will change. The Anchor programs have not been
> audited and settlement is still partly placeholder code (see
> [Current status](#current-status)). Do not use it with real funds.
> Issues and PRs welcome.

**AI-drafted, human-curated prediction markets on Solana, with zkTLS-based
resolution in development.** Markets are *drafted by AI agents* and *curated by
humans*. The goal is for outcomes to be *resolved from zkTLS attestations* of a
named HTTPS source, so settlement depends on a small, explicit trust assumption
instead of a committee or token vote. That resolution path is not built yet.

- Website: [https://mentat.cryptuon.com/](https://mentat.cryptuon.com/)
- Documentation: [https://docs.cryptuon.com/mentat/](https://docs.cryptuon.com/mentat/)
- Source: [https://github.com/cryptuon/mentat](https://github.com/cryptuon/mentat)
- Roadmap: [`ROADMAP.md`](./ROADMAP.md) — including the cheapest path to production

## Why this matters in 2026

Two of the year's defining crypto narratives — **on-chain, verifiable AI** and
**cryptographic attestation of real-world data** — meet directly in the design
of a prediction market. A market is only as trustworthy as the mechanism that
resolves it, and today that mechanism is almost always a trusted oracle or a
human committee. Mentat is an attempt to shrink that trust:

- **Agent-drafted markets.** A Scout → Draft → Validator agent pipeline turns a
  one-line idea into a fully specified market — question, outcomes, resolution
  criteria, and a candidate data source. The Validator agent scores each draft
  for quality, safety, and clarity (LLM-assigned scores, not a guarantee), and
  a human curator approves it before it goes live. Generation latency has not
  been benchmarked yet.
- **zkTLS resolution (in development).** The plan is to settle outcomes from
  zkTLS attestations of what a real-world HTTPS source returned, checked by the
  `market-settlement` program. Note that zkTLS does not remove trust entirely:
  on-chain, a notary or attestor signature stands in for the TLS session, so
  the trust moves to that key
  ([TLSNotary, June 2026](https://tlsnotary.org/blog/2026/06/17/public-verifiability/)).
  Today `verify_proof` is a boolean set by the caller, with no proof check.

## Vision
- **Permissionless creation:** AI agents draft market questions, resolution criteria, and liquidity terms so anyone can launch high-quality markets with minimal friction — and a human curator stays accountable for what ships.
- **Cryptographic settlement:** zkTLS proofs bridge real-world data into Solana smart contracts, replacing trusted arbiters with verifiable outcomes anyone can check.
- **Fanatical usability:** A Polymarket-inspired UX couples rapid deployment with transparent discovery, proof timelines, and curator guardrails.

## How Mentat compares

Positioning against the incumbents. The Mentat column describes the design
target; see [Current status](#current-status) for what is built. The
incumbents are live, liquid and far more mature.

| Dimension | Mentat | Polymarket | Kalshi | Trusted-oracle markets |
|-----------|--------|-----------|--------|------------------------|
| **Market creation** | AI-drafted, human-curated | Team / community proposed | Exchange-listed only | Manual |
| **Resolution** | Planned: zkTLS attestation of an HTTPS source, checked on-chain | UMA optimistic oracle (token-holder vote) | Regulated exchange (CFTC) | Oracle operator / committee |
| **Trusted arbiter?** | Goal: only an explicit notary/attestor key plus a dispute window | Yes — dispute resolution by voters | Yes — the exchange | Yes — the oracle |
| **Chain** | Solana | Polygon | Off-chain / regulated | Various |
| **Liquidity & maturity** | Early, pre-production | Deep, live | Deep, regulated | Varies |
| **Verifiability** | Planned: anyone can re-check the attestation | Depends on the dispute vote | Trust the exchange | Trust the operator |

Tradeoffs to be clear about: zkTLS resolution only works when a market's
outcome is attestable from a real-world HTTPS source, it still trusts the
notary or attestor that witnessed the session, and Mentat is early:
liquidity, source coverage, and audits are still ahead of us (see
[`ROADMAP.md`](./ROADMAP.md)).

## Current Status

Mentat is a working prototype. What exists today:

- **AI-assisted market drafting**: a Scout / Draft / Validator pipeline built
  on DSPy (OpenAI or Anthropic models). The Scout agent asks the model for
  candidate sources; it does not yet check that a source is zkTLS-attestable.
- **Curation workflow**: FastAPI backend and Vue 3 Curator Console with bulk
  actions, diff view and version history.
- **Authentication**: JWT with email/password. Wallet-only login has no
  signature check yet, so it is disabled outside `ENVIRONMENT=development`.
- **Anchor programs**: `market-factory` (markets, a simple per-outcome AMM,
  liquidity) and `market-settlement` (proof records, resolution, disputes).
  They compile and have unit tests for some helpers; there is no end-to-end
  test suite against a local validator in CI yet.
- **Event indexer (scaffold)**: a TypeScript service with a PostgreSQL schema,
  an Anchor event parser and an RPC log subscription. Indexing is switched off
  in `apps/indexer/src/index.ts` until the program IDLs are loaded, and there
  is no backfill after downtime yet.
- **Wallet integration**: Phantom and Solflare via the Solana wallet adapter.

What is placeholder or missing (tracked as issues):

- No zkTLS verification: `verify_proof` trusts a caller-supplied boolean, and
  any signer can verify proofs and resolve markets. `apps/proof-service/` is
  empty.
- `claim_payout` uses a hard-coded share count and does not transfer lamports;
  resolution does not update the market account in `market-factory`.
- The AMM's slippage check ignores price, and the pricing model needs review.
- Several web views (Discovery Hub, Market Detail, Account Dashboard, Proof
  Submission) still read from `mockApi.ts`.
- `/api/v1/ai/refine-draft` and `/api/v1/ai/validate-draft` return 501.

See [`PROJECT-STATUS.md`](./PROJECT-STATUS.md) and the
[issue tracker](https://github.com/cryptuon/mentat/issues) for detail.

**Token:** none exists, and this repo contains no token code. Whether Mentat ever has a token is for the community to decide by consensus; any token would be earned, never sold.

## Quick Start

### Backend Setup
```bash
cd apps/backend
uv sync
make upgrade       # apply database migrations
make dev           # runs on http://localhost:8000
```

### Frontend Setup
```bash
cd apps/web
npm install
npm run dev        # runs on http://localhost:5173
```

### AI Agents Setup
```bash
cd apps/ai-agents
uv sync
export OPENAI_API_KEY="your-key"   # or ANTHROPIC_API_KEY
uv run python examples/quickstart.py
```

For more detail, see [`QUICK-START.md`](./QUICK-START.md) and the per-app
READMEs under [`apps/`](./apps/).

## Architecture

```
┌─────────────┐
│ Web Frontend│  Vue 3 + Pinia + TypeScript
│             │  - Creator Studio (AI-powered)
│             │  - Curator Console (bulk operations)
│             │  - Discovery Hub
└──────┬──────┘
       │ HTTP (JWT)
┌──────▼──────┐
│ Backend API │  FastAPI + TortoiseORM + PostgreSQL
│             │  - Authentication (wallet/email)
│             │  - Market CRUD
│             │  - Curation workflow
│             │  - AI generation endpoints
└──────┬──────┘
       │ Python
┌──────▼──────┐
│  AI Agents  │  DSPy + OpenAI/Anthropic
│             │  - Scout Agent (source research)
│             │  - Draft Agent (market generation)
│             │  - Validator Agent (quality checks)
└─────────────┘
```

## Key Features

### For Creators
- **AI-Assisted Creation**: Describe your market idea, AI generates the full specification
- **Real-Time Progress**: Watch Scout, Draft, and Validator agents work
- **Validation Scores**: See quality, safety, and clarity scores before submission
- **Iterative Refinement** (planned): Request AI improvements based on curator feedback

### For Curators
- **Bulk Operations**: Claim, approve, or reject multiple drafts at once
- **Diff View**: Side-by-side comparison of draft versions
- **Version History**: Track complete revision history
- **Validation Dashboard**: Quality scores and issues at a glance
- **Audit Trail**: Complete history of all curation actions

## Documentation

The published documentation site is at
[**docs.cryptuon.com/mentat**](https://docs.cryptuon.com/mentat/). The raw
source for that site lives in [`documentation/`](./documentation/); a
larger archive of design notes and milestone reports lives in
[`docs/`](./docs/README.md).

### Implementation Guides
- [M2 Completion Summary](./docs/M2-COMPLETION-SUMMARY.md) - Complete milestone overview
- [Creator Studio Enhancement](./docs/CREATOR-STUDIO-ENHANCEMENT.md) - AI-powered market creation
- [Curator Console Enhancement](./docs/CURATOR-CONSOLE-ENHANCEMENT.md) - Bulk actions and diff view
- [AI Agents Summary](./docs/AI-AGENTS-SUMMARY.md) - Scout, Draft, Validator agents
- [Integration Guide](./docs/INTEGRATION.md) - Web-backend integration

### Architecture & Design
- [Product Overview](./docs/product-overview.md) - Vision and user journeys
- [AI Architecture](./docs/ai-architecture.md) - AI agent design
- [System Integration](./docs/system-integration.md) - Component integration
- [Market Standard](./docs/market-standard.md) - Market specification format

### Blockchain & Economics
- [Solana Market Schema](./docs/solana-market-schema.md) - On-chain program design
- [Fee Model](./docs/fee-model.md) - Platform economics
- [Fees & incentives](./docs/tokenomics.md) - Protocol fees, bonds and bounties (no token)

## Roadmap

See [`ROADMAP.md`](./ROADMAP.md) for the full vision, near/mid/long-term
milestones, and the **cheapest path to production**. Milestone summary:

- ✅ **M1 - Research & Design** (Complete)
  - Market standard definition
  - AI architecture design
  - System integration plan

- ✅ **M2 - Creator MVP** (Complete)
  - Backend API with authentication
  - AI agents (Scout, Draft, Validator)
  - Creator Studio with AI generation
  - Curator Console with bulk operations
  - Web-backend integration

- 🚧 **M3 - On-Chain Prototype** (Scaffolded; settlement still placeholder)
  - Solana programs (`market-factory`, `market-settlement`)
  - Event indexer (RPC log subscription to PostgreSQL)
  - Wallet integration (Phantom, Solflare)
  - Trading interface

- 📋 **M4 - zkTLS Integration** (Next)
  - zkTLS oracle implementation
  - Automated settlement
  - Resolution verification

- 📋 **M5 - Production Launch** (Planned)
  - Security audit
  - Performance optimization
  - Mobile app
  - Onboarding and growth

## Tech Stack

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

## Repository Structure

```
mentat/
├── apps/
│   ├── backend/          # FastAPI backend + Aerich migrations
│   ├── web/              # Vue 3 frontend
│   ├── ai-agents/        # DSPy AI agents (Scout, Draft, Validator)
│   ├── indexer/          # Node.js/TypeScript Solana event indexer
│   ├── proof-service/    # zkTLS proof service (planned; empty today)
│   └── solana-programs/  # Anchor programs (market-factory, market-settlement)
├── documentation/        # MkDocs source for docs.cryptuon.com/mentat
├── docs/                 # Design notes, milestone reports, deep-dives
└── README.md             # This file
```

## Contributing

Start with [`CONTRIBUTING.md`](./CONTRIBUTING.md) and
[`AGENTS.md`](./AGENTS.md) (exact build, lint and test commands, which match
CI). Open work is on the [roadmap board](https://github.com/orgs/cryptuon/projects/1);
issues labelled `good first issue`, `help wanted` and `agent-ready` are good
places to start. Comment on an issue to claim it.

Security problems: open an issue with the `security` label (findings are public
on purpose while Mentat is pre-launch); see [`SECURITY.md`](./SECURITY.md) for
the private option.

## Contributors

Thanks to everyone who has contributed. Pick an issue labelled [`good first issue`](https://github.com/cryptuon/mentat/issues?q=is%3Aopen+label%3A%22good+first+issue%22)
or browse the [roadmap board](https://github.com/orgs/cryptuon/projects/1) to join them.

[![Contributors](https://contrib.rocks/image?repo=cryptuon/mentat)](https://github.com/cryptuon/mentat/graphs/contributors)

See the [org-wide contributors wall](https://github.com/cryptuon/.github/blob/main/CONTRIBUTORS.md).

## Support

- **Documentation**: [docs.cryptuon.com/mentat](https://docs.cryptuon.com/mentat/)
- **Website**: [mentat.cryptuon.com](https://mentat.cryptuon.com/)
- **Issues**: [GitHub Issues](https://github.com/cryptuon/mentat/issues)
- **Discussions**: [GitHub Discussions](https://github.com/cryptuon/mentat/discussions)

## License

Mentat is released under the MIT license. See [`LICENSE`](./LICENSE).

---

**Current milestone**: M3 - On-chain prototype (settlement hardening)
**Next milestone**: M4 - zkTLS integration

---

## Part of Cryptuon Research

`mentat` is one of [20 open-source blockchain-infrastructure projects](https://www.cryptuon.com/projects) from **[Cryptuon Research](https://www.cryptuon.com)** — blockchain theory, shipped as protocols.

**Related projects:** [Moby Market](https://mobymarket.cryptuon.com/) · [PolyBot](https://polybot.cryptuon.com/) · [Sarpoy](https://sarpoy.cryptuon.com/)

Docs: [docs.cryptuon.com/mentat](https://docs.cryptuon.com/mentat/) · Contact: [contact@cryptuon.com](mailto:contact@cryptuon.com)

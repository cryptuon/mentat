# Security Policy

Mentat is a prototype. The Anchor programs have not been audited, settlement is partly placeholder code, and nothing here should hold real funds. Known gaps are tracked in public issues labelled [`security`](https://github.com/cryptuon/mentat/labels/security); please still report anything new privately.

## Reporting a vulnerability

Please do **not** open a public issue, discussion or pull request for a vulnerability.

1. **Preferred:** use GitHub private vulnerability reporting. Go to the repository's **Security** tab and click **Report a vulnerability** (https://github.com/cryptuon/mentat/security/advisories/new).
2. **Fallback:** email **contact@cryptuon.com** with "SECURITY: mentat" in the subject.

We aim to acknowledge reports within 48 hours.

When reporting, please include:

- A description of the vulnerability and its potential impact
- Steps to reproduce, or a proof-of-concept where possible
- The affected commit, program ID or component (`apps/solana-programs`, `apps/backend`, `apps/ai-agents`, `apps/web`, `apps/indexer`)
- Any mitigations or workarounds you've identified

## Coordinated disclosure

We'll work with you to understand the issue, assess severity, and prepare a fix. We ask that you:

- Give a reasonable window for a fix to land before any public disclosure
- Test only against your own localnet or devnet deployments, never against other users' funds, accounts or data
- Don't use the vulnerability beyond what's needed to demonstrate it

Once a fix is shipped, we're happy to credit the reporter unless they prefer to remain anonymous.

## Key material

The market-settlement program keypair was committed to this repository in the past and must be treated as public. If you find any other key material in the tree or history, report it privately as above.

## Scope

This policy covers the code in this repository. It does not cover:

- Third-party dependencies (please report those upstream first)
- Issues in user infrastructure caused by misconfiguration
- Vulnerabilities that require physical access to the system

## Supported versions

Only the `main` branch is supported. There are no tagged releases or mainnet deployments.

## Bounties

There is no bug bounty program at this time. Valid findings are credited.

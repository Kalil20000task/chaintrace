# ChainTrace

**Explainable anti-money-laundering (AML) screening for Ethereum and Bitcoin wallets, with tamper-evident reports anchored on-chain.**

An analyst submits a wallet address. ChainTrace follows the money up to N hops, groups addresses owned by the same entity (clustering), matches them against known mixers, sanctioned and illicit addresses, and evaluates a set of pluggable risk rules. It returns a **0–100 risk score in which every point is explained** by the rule that produced it and the transactions behind it. The report's SHA-256 hash is written to a **smart contract**, so an auditor can later prove that the report was never modified.

![Report](docs/screenshots/report-mixer.png)

| Fund-flow graph with wallet clustering | Peel chain from darknet funds |
|---|---|
| ![Graph](docs/screenshots/fund-flow-btc.png) | ![Peel chain](docs/screenshots/peel-chain.png) |
| **Demo scenarios** | **On-chain verification** |
| ![Home](docs/screenshots/home.png) | ![Integrity](docs/screenshots/integrity.png) |

## Features

- **Multi-chain:** Ethereum (account model, via the Etherscan API) and Bitcoin (UTXO model, via Blockstream Esplora), behind one adapter interface
- **Multi-hop tracing** with a configurable hop limit and transaction cap
- **Address clustering:** Bitcoin multi-input and one-time-change heuristics (Meiklejohn et al.); Ethereum deposit-address heuristic (Victor, FC 2020). Clustering never merges through known mixers or exchanges.
- **Five risk rules** (Strategy pattern, configured in [`rules.yaml`](backend/rules.yaml)):
  - **Sanctions proximity:** points decay with each hop; a sanctioned address always scores 100
  - **Mixer exposure:** share of funds received from or sent to mixers
  - **Illicit counterparties:** hacks, scams, darknet markets
  - **Peel chain:** consecutive small payments through fresh addresses
  - **Fast pass-through:** funds forwarded almost entirely within minutes
- **Explainable reports:** every point is linked to a rule, a plain-English explanation and evidence transactions, shown on an interactive fund-flow graph (Cytoscape.js)
- **Tamper-evidence:** reports stay off-chain (no personal data on a public ledger); their hash goes into the write-once `ReportRegistry` contract. *Verify* recomputes the hash and compares it with the chain.
- **Asynchronous processing:** the API answers in milliseconds; a worker runs the pipeline from a Redis queue, retries failed API calls with exponential back-off, and publishes events
- **Offline demo dataset:** 8 reproducible scenarios, so the whole system works without API keys

## Quick start (Docker)

```bash
git clone https://github.com/<you>/chaintrace.git
cd chaintrace
docker compose up --build
```

Open **http://localhost:8080** and click a demo scenario. API docs are at http://localhost:8080/api/docs.

This starts six containers: PostgreSQL, Redis, a local Ethereum node (Hardhat) that deploys `ReportRegistry`, the API, the worker and the web frontend.

**Live blockchain data:** set a free [Etherscan API key](https://etherscan.io/myapikey) before starting (`export ETHERSCAN_API_KEY=...`, or put it in a `.env` file next to `docker-compose.yml`). Bitcoin needs no key. With the default `DATA_SOURCE=auto`, demo addresses come from the dataset and any other address from the live APIs.

## Architecture

```
Browser (React SPA) ──REST──► API (FastAPI) ──enqueue──► Redis ──► Worker ──► Etherscan / Esplora
                                │   ▲                                 │
                                │   └──────── PostgreSQL ◄────────────┤  (reports, jobs, labels, audit log)
                                │                                     │ ScreeningCompleted ──► ReportAnchorer, AuditLogger
                                └─── verify ──► Ethereum node ◄───────┘  (ReportRegistry: write-once hashes)
```

**Screening pipeline (pipe-and-filter):** fetch transactions (Adapter) → cluster addresses (heuristics) → attribute labels (Repository) → evaluate risk rules (Strategy) → score and build the report (Builder) → persist and publish the event (Observer).

| Style / pattern | Where | Quality attribute |
|---|---|---|
| Layered (presentation, application, domain, infrastructure) | `backend/app/{api,application,domain,infrastructure}` | Modifiability, testability |
| Event-driven, job queue | API → Redis/RQ → worker; `ScreeningCompleted` | Performance, availability |
| Pipe-and-filter | `domain/pipeline.py` | Modifiability |
| Blockchain as connector, off-chain data storage | `contracts/ReportRegistry.sol`, `infrastructure/anchor.py` | Integrity, privacy |
| Strategy, Factory Method | `domain/rules/`, `RuleFactory`, `ChainAdapterFactory` | Modifiability |
| Adapter | `infrastructure/adapters/` | Heterogeneous chains, external APIs |
| Facade, Builder, Observer, Repository | `ScreeningService`, `RiskReportBuilder`, `EventBus`, `*Repository` | Separation of concerns |

The architecture decisions (ADRs) and how each quality scenario is verified are in **[docs/architecture.md](docs/architecture.md)**.

**Adding a risk rule:** write one class in `backend/app/domain/rules/rules.py` and add one entry to `rules.yaml`. Nothing else changes, and a test proves it (`test_a_new_rule_plugs_in_without_touching_the_pipeline`).

## Tests

| Part | Command | What is covered |
|---|---|---|
| Backend (72 tests) | `cd backend && pip install -r requirements-dev.txt && pytest` | address validation, heuristics, every rule, all 8 scenarios, explainability, API, retries, queue + worker + events, **anchoring on a real EVM** (py-evm) and tamper detection |
| Smart contract (6 tests) | `cd contracts && npm ci && npx hardhat test` | anchoring, verification, write-once, owner-only, empty hash |
| Frontend | `cd frontend && npm ci && npm run build` | strict TypeScript type check + production build |

GitHub Actions runs all three, plus `docker compose build`, on every push.

## Development without Docker

```bash
# 1. blockchain (optional - anchoring is skipped if ETH_RPC_URL is empty)
cd contracts && npm ci && npx hardhat node                  # terminal 1
npx hardhat run scripts/deploy.js --network localhost       # terminal 2 -> deployments/localhost.json

# 2. API (QUEUE_MODE=inline runs screenings inside the API, so no Redis is needed)
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && cp .env.example .env
uvicorn app.api.main:create_app --factory --reload           # http://localhost:8000/api/docs

# 3. web
cd frontend && npm ci && npm run dev                         # http://localhost:5173
```

## Project structure

```
backend/
  app/api/             REST controllers + DTOs (presentation)
  app/application/     ScreeningService facade, use cases, event subscribers
  app/domain/          models, pipeline, clustering heuristics, risk rules, report builder + hashing
  app/infrastructure/  adapters (Etherscan, Esplora, demo), database, repositories, event bus, anchor client
  app/worker.py        RQ worker
  data/                labels.csv (public mixer contracts), demo_dataset.json
  rules.yaml           active rules and weights
contracts/             ReportRegistry.sol, Hardhat tests, deploy script, node container
frontend/              React + TypeScript + Vite + Cytoscape.js, served by Nginx
docs/                  architecture decisions, quality scenarios, screenshots
```

## Limitations

- Labels are a small built-in set (public Tornado Cash contracts plus the demo dataset). A production deployment would load commercial or OFAC label lists into the `labels` table through `LabelRepository.upsert`.
- The Ethereum adapter reads native ETH transfers; ERC-20 token transfers and internal transactions are not yet traced.
- Clustering heuristics can produce false positives or negatives. That's why every score is explained rather than presented as a verdict.

Built by **Kaleab Gebremariam** for the SAPD course project (Group 48), Politecnico di Bari, 2026. Not legal or compliance advice.

# ChainTrace: architecture notes

This document links the architectural design (SAPD Group 48, "ChainTrace: Architectural Design") to the code.

## Architecture Decision Records

### ADR-1: Modular monolith with a separate worker, not microservices
**Context:** one developer, about six weeks.
**Decision:** one backend codebase with strict layers. The API and the worker are two containers built from the same image (`backend/Dockerfile`; the worker runs `python -m app.worker`).
**Consequences:** low operational cost. Scaling means adding workers (`docker compose up --scale worker=3`). Module boundaries (`api`, `application`, `domain`, `infrastructure`) allow a later split.

### ADR-2: Reports off-chain, only their hash on-chain
**Decision:** the full report is stored in PostgreSQL (`reports.body`). The SHA-256 of its canonical JSON (`domain/report.py: canonical_json`, sorted keys, no whitespace) is written to `ReportRegistry`. The contract is write-once: `anchor()` reverts with `AlreadyAnchored`, and only the owner (the ChainTrace service account) can write.
**Consequences:** no personal data on a public ledger, negligible cost, and verifiable integrity. Availability of the report itself depends on the database.

### ADR-3: Asynchronous screening through a job queue
**Decision:** `POST /api/screenings` validates the input, stores a job, enqueues it in Redis (RQ) and returns `202` with the job id. The worker runs the pipeline and publishes `ScreeningCompleted`. The SPA polls `GET /api/screenings/{id}`. Anchoring is a separate queued job, triggered by the `ReportAnchorer` subscriber, so the analyst never waits for the blockchain.
**Consequences:** the API stays responsive and failures stay isolated. The client handles `queued` and `running` states. For development, `QUEUE_MODE=inline` runs the same use case in the API process.

## Quality attribute scenarios: how each one is verified

| Attribute | Scenario | Evidence in the code / tests |
|---|---|---|
| **Modifiability** (H) | A new rule = one class + one config entry | `RuleFactory.from_config`; `test_a_new_rule_plugs_in_without_touching_the_pipeline`, `test_disabled_rule_is_not_evaluated`. A new chain = one adapter + one case in `ChainAdapterFactory`. |
| **Integrity** (H) | 100% of modifications detected | `test_tampering_with_the_database_is_detected` changes score, rules and address directly in the database, and verification reports `tampered` each time. It runs on a real EVM (py-evm) with the compiled contract. `test_report_hash_is_stable_and_detects_any_change`. Contract: `is write-once`, `only the owner can anchor`. |
| **Explainability** (H) | 100% of score points traceable to a rule and transactions | `test_explainability_every_point_is_traceable_to_a_rule_with_evidence`: for all 8 scenarios the score equals the sum of the fired rules' points, and every fired rule has evidence. |
| **Performance** (M) | Job accepted < 300 ms; report < 60 s for ≤ 1,000 tx | `submit` only validates and writes one row before returning `202` (`test_submit_returns_a_job_immediately`). `MAX_TRANSACTIONS=1000` caps the pipeline. Demo screenings finish in milliseconds. |
| **Availability** (M) | API failure → max 3 retries with back-off, job marked failed | `HttpDataSource.get_json` retries 429/5xx with exponential back-off (`test_retries_with_backoff_then_succeeds`, `test_gives_up_after_max_retries`, `test_client_errors_are_not_retried`). RQ `Retry(max=3)`. `test_failed_data_source_marks_job_failed` checks the API stays responsive. |
| **Security** (M) | 0 invalid addresses reach the pipeline; unauthorised contract calls revert | `domain/address.py` plus the Pydantic DTO (`test_invalid_addresses_rejected_with_422`, `test_invalid_addresses_are_rejected`). `onlyOwner` (`test_only_the_owner_can_anchor`). CORS is restricted, containers run as non-root, and Nginx sets security headers. |
| **Deployability** (M) | `docker compose up` starts everything | `docker-compose.yml` with health checks and start-up ordering; the CI job `docker` builds all images. |

## Patterns: participants in the code

| Pattern | Participants |
|---|---|
| Strategy | `RiskRule` → `MixerExposureRule`, `SanctionsProximityRule`, `IllicitCounterpartyRule`, `PeelChainRule`, `FastPassThroughRule` |
| Adapter | `ChainDataSource` → `EtherscanAdapter`, `EsploraAdapter`, `DemoDatasetAdapter` |
| Factory Method | `ChainAdapterFactory`, `RuleFactory`, `heuristics_for(chain)` |
| Facade | `ScreeningService` (the controllers only call it) |
| Observer | `EventBus` with `ReportAnchorer` and `AuditLogger` subscribers (+ Redis pub/sub channel `chaintrace.events`) |
| Builder | `RiskReportBuilder` |
| Repository | `JobRepository`, `ReportRepository`, `LabelRepository`, `AuditRepository` |
| Off-chain data storage | `ReportRegistry` contract + `AnchorClient` |
| Pipe-and-filter | `ScreeningPipeline` with stages `FetchTransactions` → `ClusterAddresses` → `AttributeLabels` → `EvaluateRules` → `ScoreAndBuild` |

## Scoring

`score = min(100, Σ points of fired rules)`. A sanctioned cluster member always gives 100.
Levels: low < 25 ≤ medium < 50 ≤ high < 75 ≤ critical.
Weights and thresholds are in `backend/rules.yaml`.

## Demo dataset

`python -m scripts.generate_demo_dataset` regenerates `backend/data/demo_dataset.json`. All addresses are derived from a hash of a name, except the public Tornado Cash pool contracts listed in `data/labels.csv`.

| Scenario | Chain | Expected | What it shows |
|---|---|---|---|
| Everyday wallet | ETH | low | deposit-address clustering |
| Mixer withdrawals | ETH | high | mixer exposure, fast pass-through |
| Sanctions proximity | ETH | medium | sanctions at 2 hops (25 points) |
| Exploit proceeds | ETH | critical | hack funds sent on to Tornado Cash |
| Sanctioned address | ETH | critical | always 100 |
| Peel chain | BTC | high | darknet source + peel chain |
| Wallet clustering | BTC | medium | multi-input + change heuristics, CoinJoin funds |
| Savings wallet | BTC | low | clean |

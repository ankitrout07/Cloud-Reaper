# Changelog

All notable changes to the Cloud-Reaper project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased] / Recent Updates

### ⚡ Performance & UX Upgrades
- **Slimmer Inventory Payload**: `GET /api/resources/inventory?detail=summary` now returns only aggregate stats in `data` (per-category buckets skipped) — roughly halves the response for paginated clients. The resource-inventory page uses it and tracks the current page for detail lookups.
- **Parallel Dashboard Stats**: the dashboard now fetches inventory summary, FinOps charts, anomalies, and project scopes concurrently via `Promise.allSettled` instead of 3 sequential + 1 separate waterfall of requests.
- **Render Performance**: `content-visibility: auto` + `contain-intrinsic-size` on `.rec-card` lets the browser skip layout/paint for offscreen cards on long lists.
- **Skeleton Loading**: the resource inventory loading state now renders shimmer skeleton cards (matching the card layout) instead of a spinner — better perceived performance.
- **Dead JS Removed**: `virtual-scroll.js` was lazy-loaded on the inventory page but never instantiated (server-side pagination caps pages at 200 rows) — removed the script and file.

### 🧹 Dead Code Removal & Cleanup
- Removed orphaned modules: `integrations/go_{anomaly,calculator,rag}_bridge.py` (unused Mode-B sidecar clients — the unified Go engine handles those paths), `services/realtime_refresh.py` (superseded by the Go streaming engine), `engine/ai_backends/health.py`, and `engine/db_migration.py` (unreferenced legacy utilities).
- Removed unused imports/variables across `cli.py`, `rag/engine.py`, `rag/enhanced_engine.py`, `performance_benchmark.py`, `background_tasks.py`, `credential_service.py`, and `go_stream_bridge.py`; fixed the `go_stream_bridge` docstring to reference the current architecture. Ruff F401/F811/F841 now reports zero findings.

### 📈 Observability
- **Grafana Dashboard Export**: Added a ready-made Grafana dashboard (`grafana/dashboards/cloud-reaper.json`) visualizing `cloud_reaper_savings` metrics (totals, provider/action/resource breakdowns), node CPU/memory utilization, underutilized-node counts, and Pushgateway health. Served via `GET /api/v1/finops/grafana-dashboard` and downloadable from the Integrations page.
- **Monitoring Compose Profile**: New optional `monitoring` profile in `docker-compose.yml` runs Prometheus + Pushgateway + Grafana with auto-provisioned datasource and dashboard (`grafana/provisioning/`, `docker/monitoring/prometheus.yml`). Prometheus telemetry env vars (`DATA_PUSHER_BACKEND`, `PROMETHEUS_PUSHGATEWAY_URL`, `PROMETHEUS_JOB_NAME`) are now wired into the app services.

### 🕸️ Multi-Cloud Topology Visualizer
- **Provider-Agnostic Topology**: New `src/reaper/engine/telemetry/topology.py` + `topology_router.py` build the Cytoscape.js graph from the `resources` snapshot for **Azure, AWS, GCP, and Kubernetes** — previously the visualizer only rendered Azure via the Go bridge. Hierarchy: provider root → scope (Azure resource group / AWS account / region / k8s namespace) → resource, plus `_reaper_edges` dependency edges. Endpoints: `GET /api/topology/graph?provider=` and `GET /api/topology/providers`.
- **Diagram Export**: Topology page now exports **PNG, SVG (vector), and JSON** (raw graph data) in addition to the existing PNG button.
- **Frontend**: dynamic per-provider layout roots, multi-cloud node coloring (EC2/GCE instances, EBS/persistent disks, S3/GCS buckets, RDS/Cloud SQL, pods), and copy updates noting the live scan remains Azure-only.
- **AWS/GCP Dependency Edges**: Go scrapers now emit `_reaper_edges` — EC2 instances link to their EBS volumes (`BlockDeviceMappings`), GCE instances link to attached persistent disks (`AttachedDisk.Source` ↔ `disk.SelfLink`). AWS volume scans now include in-use volumes as `EBSVolume` resources and GCP scans include attached disks as `PersistentDisk` (previously only unattached/orphaned storage was inventoried), so edge targets exist as real nodes. `IsUnallocated` correctly reflects attachment state.
- **Referenced Stub Nodes**: `build_elements` materializes "Referenced" stub nodes (scoped like their source) for `_reaper_edges` targets missing from the inventory — e.g. Azure NICs/disks that scrapers reference but don't list — so dependency edges always render instead of dangling.

### 🔧 Wiring Fixes
- **Prometheus Backend Actually Engaged**: `DataPusher` now honors `DATA_PUSHER_BACKEND` (previously the env var was documented but never read — the pusher always defaulted to `local`, so `cloud_reaper_savings` never reached Pushgateway).
- **Multi-Cloud Scan API**: `POST /api/resources/scan` no longer rejects AWS/GCP/K8s scans with a `subscription_id` 400 — the requirement is now Azure-only, matching the Go engine which authenticates other providers from stored `cloud_connections` credentials. Provider values are normalized to lowercase.
- **Visualizer Live Scan Multi-Cloud**: the Topology page scan modal now has a provider selector (Azure/AWS/GCP/Kubernetes). Azure keeps the inline Service Principal flow; other providers trigger `/api/resources/scan` with stored credentials and re-render once the background scan reports `resource_scan_status` over the app socket (handles both raw and `*_batch` ws_batcher payloads).
- **Teams Webhook UI + Test**: added a Teams button on the Integrations page wired through `openWebhookModal`/`saveWebhook`/`testWebhook`; new `send_teams_alert` MessageCard sender in `notifier.py`; `/api/v1/finops/test-webhook` now supports `teams` and falls back to `TEAMS_WEBHOOK_URL`. Test sends now use `async_mode=False` so they actually verify delivery instead of returning success from a background thread.
- **CLI**: `main.py --provider` accepts `k8s` (matching Go engine providers).

### 🔒 Credential Security Hardening
- **Encryption at Rest**: New `src/reaper/security/credential_store.py` Fernet-encrypts `CloudConnection.credentials` before SQLite persistence (`enc:v1:` versioned payloads). Key via `REAPER_DATA_ENCRYPTION_KEY` or auto-generated `data/.reaper-master.key` (0600). Legacy plaintext rows pass through on read and re-encrypt on next save.
- **Private Credential Files**: GCP service-account JSON and kubeconfig writes now use owner-only (0600) permissions via `write_private_file`; `credential_service` GCP temp files use `mkstemp` + `atexit`/`clear_credentials` cleanup.
- **Audit Trail**: Credential SET/CLEARED/VALIDATED events recorded as `ActionLog` `CREDENTIAL_EVENT` rows.
- **Masked Provider Status**: `CredentialService.get_provider_status()` returns secret-masked summaries safe for API/UI use; `get_all_providers()` documented as raw-secrets-only.

### 🔔 Interactive Approvals
- **Slack/Teams Approval Actions**: New `src/reaper/services/approvals.py` + `src/reaper/web/approvals_router.py` let FinOps recommendations be approved directly from chat. Slack messages use Block Kit Approve/Reject buttons; Teams uses Office 365 `MessageCard` `HttpPOST` actions. Decisions are token-gated, TTL-bound (`REAPER_APPROVAL_TTL_SEC`, default 1h), atomic under a lock (no double-execution), HMAC-verified for Slack (`SLACK_SIGNING_SECRET`), and execute the same `execute_reap` remediation + `ActionLog`/`ReapAction` audit path as `/api/finops/issues/remediate`.
- **Approval API**: `POST/GET /api/v1/finops/approvals`, `POST /api/v1/finops/approvals/{id}/notify` (fans out to Slack+Teams webhooks), `POST /api/v1/finops/approvals/decision`, plus `/slack/interactions` and `/teams` platform callbacks. `TEAMS_WEBHOOK_URL` support added to Settings → Integrations.
- **Multi-Cloud Provider Awareness**: Approvals carry an optional `provider` field (aws/azure/gcp/k8s) shown in Slack/Teams messages and used to route `execute_reap` to the right collector. AWS/GCP approvals now return structured `manual_action_required` results with console guidance instead of a bare error, since automated reaping is currently Azure-only (still gated by `ENABLE_REMEDIATION`/`DRY_RUN_MODE`).

### 📐 IaC Cost Estimation (Shift-Left)
- **Real IaC Plan Scanning**: New `src/reaper/engine/core/iac_estimator.py` estimates monthly cost deltas from actual infrastructure definitions — Terraform plan JSON (`terraform show -json`), ARM/Bicep templates, and CloudFormation JSON/YAML. Supports CREATE/UPDATE/DELETE/REPLACE actions, per-provider pricing rules (AWS/Azure/GCP compute, disks, databases, app services) with `CostCalculator` price-book lookups and list-price fallbacks, SKU extraction (incl. nested ARM attributes like `hardwareProfile.vmSize`), and honest "unpriced" flagging for unmatched resources.
- **CLI + API**: `python3 bootstrap.py iac-scan plan.json` (new subcommand) and `--iac-scan`/`--pr-simulation <file>` in `reaper.cli`; `POST /api/iac/estimate` (JSON body or multipart upload) and `GET /api/iac/formats` in `iac_router.py`. `--pr-simulation` now produces genuine estimates when handed a real plan file instead of only the demo dataset.

### ☁️ Multi-Provider Web Tier
- **Provider-Agnostic Collector Factory**: Added `get_cloud_collector()` and `GoBackedCollector` (`src/reaper/collectors/providers/generic.py`). AWS/GCP web-tier endpoints now resolve the active provider and serve inventory, regions, and monthly spend from the Go engine's normalized `resources` snapshot instead of failing with `AZURE_SUBSCRIPTION_ID` errors. Azure continues to use the live `AzureCollector`.
- **Graceful Unconfigured State**: New `api_error_response()` helper returns `503 NOT_CONFIGURED` with a "connect a provider" message across all routers when cloud credentials are missing, replacing generic 500s.
- **Provider Selection**: Active provider honored via `REAPER_ACTIVE_PROVIDER` env var or Settings → Cloud Providers (`credential_service.get_active_provider()`).

### 🐛 Bug Fixes & Schema Alignment
- **Go ↔ Python Schema Alignment**: Go engine `resources`/`action_logs` writes now target the Python `CloudResource`/`ActionLog` schema (`provider`, `resource_type`, `cost_attributes` JSON, `last_scanned`), fixing silent `[bridge][warn]` write failures. `db.Connect()` resolves `<repo-root>/data/reaper.db` instead of CWD-relative `./data`.
- **Go Scan Dispatch**: `handleScan` now dispatches to AWS/GCP scrapers instead of always constructing `AzureScraper`.
- **Resource Inventory Contract**: Fixed scan status (`accepted` vs `success`), ISO-8601 snapshot timestamp, persistent dismissal (`cost_attributes.dismissed` + `ActionLog` audit), and server-side CSV/JSON export filters.
- **Inventory Query Pushdown**: Provider/resource-type/status filters pushed into SQL using `ix_resources_lookup`; search uses the DB snapshot.
- **FinOps Endpoint Stubs Implemented**: Budget kill-switch, issue remediation, commitment purchase, policy apply, and simulate now persist `ActionLog`/`CloudCommitment`/`ReapAction`/`BusinessMetric` records; simulate uses live spend instead of a hardcoded $5,000.
- **StructuredLogger Call-Site Fixes**: Replaced printf-style `logger.x("...%s...", arg)` calls (unsupported by `StructuredLogger`, raised `TypeError` inside `except` blocks) with f-strings across `app_async.py`, `finops.py`, `resources.py`, `catalog.py`, `logic.py`, and `cost_optimization_service.py`.
- **Fixed `await` inside sync `def`** in `finops.py` commitment simulation (would have been a SyntaxError).

### 🔒 Security & State Persistence
- **Mutation Auth**: New `require_mutation_auth` dependency gates destructive endpoints (settings updates, security toggles, approve-reap, dismiss, budget/policy mutations) via `REAPER_API_TOKEN` or vault-unlocked session.
- **CORS Hardening**: Restricted `allow_origins` from `*` to loopback origins.
- **Durable Settings**: `settings_state` (currency, idle strategy, subscriptions, tags, webhooks, budget threshold) persisted to new `app_settings` SQLite table via `AppSetting` model; survives restarts and is shared across workers.
- **Non-Blocking `.env` Writes**: `update_security_settings` moved `set_key` off the event loop via `asyncio.to_thread`.

### 🧹 Hygiene & Performance
- **Deduplicated `jsonify`**: Shared shim centralized in `src/reaper/web/compat.py`.
- **Alias Route Consolidation**: Removed 9 frontend alias routes (finops commitment/budget/tag/metrics, settings save/credentials, vault config); JS callers updated to canonical paths.
- **Tracked Background Tasks**: Scan tasks and `WebSocketBatcher` flush tasks tracked for clean shutdown; ~31 `print()` calls in `app_async.py` converted to `logger`.
- **Dependency Resolution**: Capped `tenacity<9.2.0` to satisfy `google-genai>=3.7.0`; full requirements install verified on Python 3.12.

### 🏗️ Architecture & Refactoring
- **Removed Ollama Integration**: Removed all Ollama backend code, tests, and documentation to simplify the AI backend architecture. Project now supports Gemini, OpenAI, and Ensemble modes only.
- **Modular Web Routing**: Refactored the `app_async.py` main application file by splitting monolithic routes into a dedicated `routers/` package. Routes are now logically separated into `settings.py`, `vault.py`, `financial.py`, `finops.py`, `resources.py`, and `cost_optimization.py` for improved maintainability.

### 🛠️ Bug Fixes & Stabilization
- **Logging Improvements**: Replaced `print()` statements with proper `logger.error()` and `logger.info()` in `azure_collector.py` and `resources.py`.
- **Startup Sequence**: Reordered initialization events in `app_async.py` to ensure the credential service initializes before the background metrics worker starts.
- **Testing Fixes**: Dynamically patched `is_first_run` properly in `test_financial_routes.py`.

### 🔒 Security-First Architecture
- **Dry-Run Mode by Default**: Implemented dry-run mode as default behavior to prevent accidental resource modifications in production environments
- **Read-Only IAM Policies**: Updated default IAM policies to use ReadOnlyAccess/ViewOnlyAccess permissions for initial setup
- **Explicit Remediation Toggles**: Added configuration toggles (`ENABLE_REMEDIATION`, `ENABLE_ORCHESTRATION`) that require explicit user consent before enabling active remediation
- **Secondary IAM Role Prompts**: Added UI prompts for secondary IAM role deployment when users enable orchestration mode
- **Configuration Validation**: Implemented validation to prevent enabling remediation/orchestration while dry-run mode is active
- **Security Documentation**: Updated all documentation to emphasize security-first approach and proper IAM configuration

### � Security & Data Integrity
- **Eliminated All Simulated Data**: Removed all simulated/fake data fallbacks from the entire codebase. All API endpoints now fetch real data from cloud providers or return proper error responses.
- **Enhanced Error Handling**: Updated all API endpoints (`/api/finops/budget/data`, `/api/finops/budget/chart`, `/api/finops/commitments/data`, `/api/finops/issues/data`) to return 503 status codes with user-friendly error messages when cloud provider data fetch fails.
- **UI Error Guidance**: Updated frontend error handling to guide users to connect cloud providers in Settings when data fetch fails, preventing confusion about missing data.
- **Removed Placeholder Endpoints**: Deleted `/api/v1/finops/simulate/commitment` and `/api/v1/finops/simulate/policy` endpoints that returned fake simulation data.

### 🧹 Code Cleanup
- **Removed Unused Classes**: Deleted `ProportionalAllocator` class from `economics.py` (placeholder with no implementation).
- **Removed Test-Only Code**: Deleted `PredictiveScalingEngine` class from `workload.py` (only used in test block).
- **Cleaned Up Imports**: Removed unused ARIMA import from `workload.py` after PredictiveScalingEngine removal.
- **Azure Collector Cleanup**: Removed simulated data fallbacks from `get_cost_governance_issues` and `get_active_commitments` methods.
- **Code Reduction**: Removed ~120 lines of unused/simulated code across the codebase.

### �🚀 Performance Improvements
- **Dependency Upgrades**: Upgraded `ruff` linting tool to the latest version to ensure faster and more reliable code linting, formatting, and static analysis across the Python codebase.
- **Project Stabilization**: Extensive stabilization efforts applied across the hybrid Python/Go core, optimizing execution paths, reducing memory footprints, and addressing performance bottlenecks in resource scraping and telemetry ingestion.

### 🛠️ Bug Fixes & Stabilization
- **Cloud Verification Logic**: Iterative improvements to the multi-cloud provider verification mechanisms. This ensures more robust authentication, precise error handling, and highly accurate resource fetching from Azure, AWS, and GCP APIs.
- **Vault Dynamics & Log Retention**: Enhanced the security vault dynamics with improved log retention policies. This solidifies the cryptographic audit trails, ensuring tamper-proof logs are efficiently retained without causing unbounded database growth.
- **Automated Quality Gates**: Continuous auto-fixing of formatting and linting errors via GitHub Actions, maintaining strict code quality standards and preventing syntax-related regressions from reaching the main branch.

### 🎨 UI/UX Enhancements
- **Professional Aesthetic Redesign**: Completely overhauled the Vault and Cloud Provider integration UI. Implemented high-fidelity glassmorphism, dynamic color schematics, and an adaptive light/dark mode for a premium user experience.
- **Color Schematics**: Fine-tuned the color palettes (cyan glows, slate tones) across the dashboard for better contrast, readability, and modern aesthetics.
- **Dashboard Optimization**: Removed excessive and redundant system architecture blocks from the main dashboard (`index.html`) to clean up the interface and focus on core metrics.

### 📝 Documentation
- **Comprehensive Rewrite**: Full rewrite of the project `README.md`, introducing clear architectural diagrams, technology stack breakdowns, Docker deployment guides, and a complete API reference.
- **Feature Documentation**: Added detailed explanations for the Cost-Bounded Performance Copilot, RAG Documentation Search, Cryptographic Audit Trails, and Vault Secret Management.
- **Changelog Tracking**: Introduced a dedicated `CHANGELOG.md` to thoroughly track and explain all project updates, performance optimizations, and bug fixes.

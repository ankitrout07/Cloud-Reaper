# ☁️ Cloud-Reaper

[![CI](https://github.com/ankitrout07/Cloud-Reaper/actions/workflows/ci.yml/badge.svg)](https://github.com/ankitrout07/Cloud-Reaper/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12%2B-blue?logo=python)
![Go](https://img.shields.io/badge/Go-1.26%2B-00ADD8?logo=go)
![FastAPI](https://img.shields.io/badge/FastAPI-ASGI-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-WAL%20Concurrency-003B57?logo=sqlite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Microservices-2496ED?logo=docker&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)
![Tests](https://img.shields.io/badge/Tests-137%20Python%20%2B%20Go-success)

A high-performance **Hybrid FinOps Intelligence Engine** designed to bridge the gap between cloud financial management and automated engineering action.

Cloud-Reaper employs a **Dual-Core Architecture** (FastAPI Python + Go Performance Core) to achieve massive scanning speeds across large-scale multi-cloud environments. It features an **Asynchronous SQLite Snapshot Engine** with Write-Ahead Logging (WAL) concurrency, a **Unified Go Engine** collapsing 7 microservices into a single resident process, shared `AzureCollector` client caching across web handlers, a provider-agnostic `get_cloud_collector()` factory serving AWS/GCP from the Go engine snapshot, parallel retail price scraping with HTTP 429 retry-after backoff, real-time cost reduction recommendations, regional price arbitrage, Q-learning right-sizing, ARIMA budget forecasting, an encrypted credential vault, and a **Cost-Bounded Performance Copilot** powered by Google Gemini 2.5 Flash.

---

## Table of Contents

- [Key Features](#-key-features)
- [Hybrid Architecture](#-hybrid-architecture)
- [Project Structure](#-project-structure)
- [Tech Stack](#-tech-stack)
- [Getting Started](#-getting-started)
- [Database Architecture & Concurrency](#-database-architecture--concurrency)
- [Docker Deployment](#-docker-deployment)
- [Intelligence & ML Models](#-intelligence--ml-models)
- [Cost-Bounded Performance Copilot](#-cost-bounded-performance-copilot)
- [RAG Documentation Search](#-rag-documentation-search)
- [Audit Logging](#-audit-logging)
- [Vault & Secret Management](#-vault--secret-management)
- [Multi-Cloud Provider Support](#-multi-cloud-provider-support)
- [AI Backend Configuration](#-ai-backend-configuration)
- [Database Schema](#-database-schema)
- [API Reference](#-api-reference)
- [CI/CD Pipeline](#-cicd-pipeline)
- [Development Commands](#-development-commands)
- [Configuration](#-configuration)
- [Changelog](#-changelog)
- [Contributing](#-contributing)

---

## 🚀 Key Features

### 🤖 AI Backend Flexibility
- **Multi-Provider Support**: Choose between Gemini or OpenAI cloud models
- **Hybrid Ensemble Mode**: Combine multiple AI backends for improved results
- **Easy Switching**: Change AI backends via simple environment variable configuration

### 📊 Phase 1 — Inform: Visibility & High-Performance Discovery

| Feature | Description |
|---|---|
| **⚡ Unified Go Engine (`--mode unified`)** | Collapses all 7 Go sidecars (Bridge, Task Manager, Rate Limiter, Vector RAG, Cost Calculator, Anomaly Detector, WebSocket Broadcaster) into a single resident process on port 7070 with zero Docker network overhead |
| **⚡ Asynchronous DB Snapshot Engine** | Replaces blocking cloud API roundtrips with sub-millisecond local SQLite snapshot queries (`GET /api/resources/inventory`), composite index lookup (`ix_resources_lookup`), and non-blocking background scans (`POST /api/resources/scan`) |
| **⚡ High-Velocity Go Scanner** | Concurrently scrapes multi-cloud resources (ARM, EC2, Compute Engine) using goroutines and a lockless token-bucket rate limiter with adaptive backoff |
| **🛒 Parallel Price Scraper** | Concurrent multi-service price scraper with pagination controls, page limits, and automatic retry-after parsing for HTTP 429 throttling |
| **🔗 Persistent Pooled IPC Bridge** | Python-to-Go bridge backed by a singleton `httpx.AsyncClient` connection pool (max 10 conns, keepalive 30s) eliminating per-request connection overhead and redundant health checks |
| **🚀 In-Memory Cache** | Thread-safe global memory caching (`threading.Lock`) with custom TTLs for sub-millisecond dashboard rendering |
| **🕸️ Topology Visualizer** | Multi-cloud interactive architecture graph (Azure · AWS · GCP · Kubernetes) built from the resource snapshot, with PNG/SVG/JSON export |
| **🏷️ Hierarchical Virtual Tagging** | Builds nested logical metadata tags to map costs to internal business taxonomies without altering cloud tags |
| **🧠 Unified AI/LLM Token Tracking** | Connects to AI providers (OpenAI, Google Gemini) to track generative AI billing alongside infrastructure costs |
| **🏷️ Tag Health Score** | Automated audit of critical tags (`owner`, `project`) for 100% cost attribution |
| **📈 ARIMA Anomaly Detection** | Seasonal-aware ARIMA(1,1,1) time-series forecasting with Z-score residual analysis (threshold Z=3.0) |
| **🌍 Regional Price Intelligence** | Lazy-cached Azure/AWS/GCP SKU pricing per region via `RegionPriceCache` (SQLite) |

### 📉 Phase 2 — Optimize: Waste & Carbon Reduction

| Feature | Description |
|---|---|
| **📦 Cluster Bin-Packing** | MostAllocated strategy — drains nodes with <20% CPU density, migrating pods to denser nodes |
| **💤 Zero-Downtime Hibernation** | Scales non-production clusters to zero during off-hours, instant spin-up on developer request |
| **🌱 GreenOps Carbon Index** | Live Regional Grid Carbon Intensity estimation (gCO2eq/kWh) with green migration recommendations |
| **🧟 Zombie Hunting** | Heuristic scoring (0–100): unattached disk = +50, <10 IOPS for 7 days = +45; flagged at score ≥ 90 |
| **💎 RI/SP Advisor** | Recommends Reserved Instances and Savings Plans based on actual uptime and inventory patterns |
| **❄️ Cold Storage Identifier** | Scans unused storage and suggests cost-efficient Cool/Archive tier migrations |
| **🤖 AI Regional Arbitrage** | Concurrent worker pool (10 goroutines) for real-time cross-region SKU price comparison |
| **🧠 Cost-Bounded Copilot** | Bounded Knapsack Optimizer backed by **Gemini 2.5 Flash** with 128-entry LRU cache |
| **✨ AI Anomaly Triage** | One-click playbook generation using Gemini to automatically investigate and triage cost deviations |
| **🎮 RL Right-Sizing Agent** | Q-learning agent (α=0.1, γ=0.9) with 81-state space (3⁴) across CPU/Mem/IOPS/Network dimensions |
| **🧩 Workload Personality** | Seasonal decomposition (`WorkloadPersonality`) classifying workloads as `Stable`, `Cyclic/Periodic`, or `Erratic/Bursty` with SKU guidance |
| **🎯 Spot Instance Advisor** | Regional Spot interruption risk (`SpotAdvisor`) + GradientBoosting eviction classifier (`SpotEvictionPredictor`) |
| **📋 Reactive Resource Inventory** | Modern UI with instant client-side search, category tabs (Compute, Storage, Network, Database, etc.), status filters (Active, Idle, Orphaned), and CSV/JSON export |

### ⚖️ Phase 3 — Operate: Governance & Security

| Feature | Description |
|---|---|
| **🛑 Shift-Left Cost Simulation** | `--pr-simulation` CLI mode generates Markdown cost delta tables for GitHub PR comments |
| **🛡️ Policy Guardrails** | Real-time audit against FinOps best practices via Azure Resource Graph |
| **🚨 Budget Kill-Switch** | Automated VM deallocation for sandbox environments on budget breach |
| **🔔 Multi-Channel Alerting** | Webhook-driven alerts via Discord, Slack, and Microsoft Teams |
| **📄 PDF BOM Export** | One-click Bill of Materials export from the AI Architect Estimator (WeasyPrint) |
| **💼 Commitment Tracking** | Centralized tracking of Savings Plans and Reserved Instances across AWS and Azure |
| **☸️ Kubernetes Agent** | Connection monitoring for container cost allocation and cluster bin-packing |
| **📝 Audit Logging** | Persistent `ActionLog` and `ReapAction` records for remediation, kill-switch, and protection events (`/api/activity`) |
| **📊 Grafana Dashboard Export** | Ready-made Grafana dashboard JSON (`grafana/dashboards/cloud-reaper.json`) with Prometheus/Pushgateway provisioning and an optional `monitoring` Docker Compose profile |
| **📐 IaC Cost Estimation** | Shift-left cost deltas from real Terraform plan JSON, ARM/Bicep templates, and CloudFormation (`--iac-scan`, `POST /api/iac/estimate`) |
| **✅ Interactive Approvals** | Slack Block Kit + Teams MessageCard approve/reject actions wired to the remediation pipeline (`/api/v1/finops/approvals`) |
| **🔑 Encrypted Vault** | PBKDF2-HMAC-SHA256 (480K iterations) + Fernet (AES-128-CBC) encryption with Starlette session auto-lock TTL |

---

## 🏗️ Hybrid Architecture

```
                               ┌─────────────────────────────────────────┐
                               │       Multi-Cloud Providers             │
                               │     Azure · AWS · GCP · Kubernetes      │
                               └────────────────────┬────────────────────┘
                                                    │  SDKs / REST APIs
                              ┌─────────────────────▼─────────────────────┐
                              │     Go Performance Core (engine-go)       │
                              │  ┌─────────────────────────────────────┐  │
                              │  │ ⚡ Mode A: Unified Single-Engine     │  │
                              │  │    (:7070 - All Sidecars Collapsed) │  │
                              │  │ ⚡ Mode B: Distributed Mesh          │  │
                              │  │    (7 Dedicated Go Containers)      │  │
                              │  └─────────────────┬───────────────────┘  │
                              │                    │                      │
                              │   ├── azure_scraper (ARM + Monitor)       │
                              │   ├── aws_scraper   (EC2 + EBS + S3)      │
                              │   ├── gcp_scraper   (Compute + GKE)       │
                              │   ├── k8s_scraper   (Metrics API)         │
                              │   ├── parallel_scraper (Concurrent Prices)│
                              │   ├── token_bucket  (Lockless Limiter)    │
                              │   └── db bridge     (Upsert + WAL)        │
                              └────────────────────┬──────────────────────┘
                                                   │
                                                   │ SQLite (WAL + busy_timeout=5000)
                                                   │ <repo-root>/data/reaper.db
                                                   │
                              ┌────────────────────▼──────────────────────┐
                              │      Python Intelligence Layer            │
                              │   ├── collectors/   Azure, AWS, GCP       │
                              │   ├── engine/       ARIMA, Q-RL, Econ     │
                              │   ├── rag/          BM25 + Gemini RRF     │
                              │   ├── integrations/ Persistent Pooled IPC │
                              │   └── web/          FastAPI + SocketIO    │
                              └────────────────────┬──────────────────────┘
                                                   │
                              ┌────────────────────▼──────────────────────┐
                              │      FastAPI / ASGI Dashboard             │
                              │   ├── Snapshot-backed inventory APIs      │
                              │   ├── Non-blocking background scans       │
                              │   ├── Real-time WebSocket telemetry       │
                              │   ├── Glassmorphism Dark Theme UI         │
                              │   └── http://localhost:5001               │
                              └───────────────────────────────────────────┘
```

### Data Flow

1. **Background Cloud Scan**: On schedule or user trigger (`POST /api/resources/scan`), the resident Go engine concurrently scrapes cloud APIs using goroutines, lockless token-bucket rate limiting, and parallel pricing workers.
2. **Normalized Snapshot Persistence**: Resources and price quotes are stored directly into SQLite (`data/reaper.db`) in WAL journal mode with composite indexes (`ix_resources_lookup`).
3. **Instant Inventory Access**: Dashboard views query the local DB snapshot via `GET /api/resources/inventory`, yielding sub-millisecond responses without blocking on remote cloud API latency.
4. **Python Intelligence Layer**: Asynchronously queries the DB snapshot to compute ARIMA anomaly detection, Q-learning right-sizing, GreenOps carbon scoring, and unit economics models via the provider-aware `get_cloud_collector()` factory (live `AzureCollector` for Azure, Go-snapshot-backed `GoBackedCollector` for AWS/GCP).
5. **Real-Time WebSocket Streaming**: Telemetry metrics and pipeline updates stream directly to the browser via Socket.IO.
6. **Audit & Activity Persistence**: Remediation and protection actions are recorded into `action_logs` and `reap_actions` tables and surfaced in the UI via `/api/activity`.

---

## 📂 Project Structure

```text
Cloud-Reaper/
├── .env.example                # Environment configuration template
├── bin/                        # Compiled Go binaries (reaper-engine, microservices)
├── bootstrap.py                # Universal cross-platform one-click setup script (CLI)
├── CHANGELOG.md                # Release and feature change history
├── main.py                     # CLI entry point
├── Makefile                    # Developer shortcuts (install, build, test, lint, fmt)
├── docker-compose.yml          # Root multi-service Compose cluster (App, 7 Go services, Redis)
├── .dockerignore               # Docker build ignore filters
├── docker/
│   ├── Dockerfile              # Multi-stage Docker build (Go builder → Python 3.12 runtime)
│   ├── Dockerfile.go           # Dedicated Go microservices container build
│   ├── Dockerfile.windows      # Windows Server Core container build
│   ├── docker-compose.yml      # Alternative Docker Compose manifest
│   ├── entrypoint.sh           # Container entrypoint & graceful service supervisor
│   └── monitoring/
│       └── prometheus.yml      # Prometheus scrape config (Pushgateway) for monitoring profile
├── pyproject.toml              # Ruff, Mypy, Pytest configuration
├── requirements.txt            # Runtime dependencies (FastAPI, Socket.IO, Azure SDK, AI backends)
├── requirements-dev.txt        # Dev/CI dependencies (Ruff, Mypy, Pytest, Bandit, Safety)
├── HOW_TO_RUN.md               # Full setup & execution guide
├── docs/                       # Project documentation (indexed by RAG engine)
│   ├── README.md               # Documentation hub with navigation
│   ├── SECURITY_IAM_POLICIES.md # Security-first architecture & IAM policies
│   ├── anomaly_explainer_enhancements.md # Anomaly detection documentation
│   └── enhanced_rag_guide.md   # Advanced RAG implementation guide
├── grafana/                    # Grafana dashboard assets
│   ├── dashboards/
│   │   └── cloud-reaper.json   # Ready-made FinOps dashboard (import or auto-provisioned)
│   └── provisioning/           # Grafana datasource & dashboard auto-provisioning
├── src/
│   ├── reaper/                 # Python Intelligence & Web Layer
│   │   ├── cli.py              # CLI runner (scan, --metrics, --enhanced-pipeline, --pr-simulation)
│   │   ├── collectors/         # Multi-cloud scrapers & price clients
│   │   │   ├── providers/            # Cloud provider collectors
│   │   │   │   ├── azure_collector.py    # Core Azure collector + shared per-sub cache
│   │   │   │   └── generic.py            # Provider-agnostic GoBackedCollector + get_cloud_collector() factory
│   │   │   ├── prices/               # Pricing API clients
│   │   │   │   ├── azure.py              # Azure Retail Pricing API client
│   │   │   │   ├── aws.py                # AWS Pricing API client
│   │   │   │   ├── gcp.py                # GCP Pricing API client
│   │   │   │   └── catalog.py            # Unified price catalog
│   │   │   ├── telemetry/            # Telemetry collectors
│   │   │   │   └── prometheus_finops.py  # Prometheus metric bridge
│   │   │   └── utils/                # Utility modules
│   │   │       ├── config_manager.py     # Centralized configuration management
│   │   │       └── auth_check.py         # Azure credential validation
│   │   ├── integrations/       # IPC & Go engine bridges
│   │   │   ├── go_anomaly_bridge.py  # Anomaly microservice client
│   │   │   ├── go_bridge.py          # Persistent pooled HTTP client & non-blocking bridge
│   │   │   ├── go_bridge_base.py     # Abstract bridge interface
│   │   │   ├── go_calculator_bridge.py # Calculator microservice client
│   │   │   ├── go_rag_bridge.py      # Vector RAG microservice client
│   │   │   ├── go_ratelimiter.py     # Token-bucket rate limiter client
│   │   │   ├── go_stream_bridge.py   # Streaming task bridge
│   │   │   ├── go_task_manager.py    # Background task manager client
│   │   │   └── go_websocket.py       # Batched WebSocket emitter client
│   │   ├── remediators/        # Automated remediation actions
│   │   │   └── azure_remediator.py   # Azure resource remediation logic
│   │   ├── engine/             # FinOps models, ML/RL engines, economics
│   │   │   ├── db_migration.py       # Schema migration helpers
│   │   │   ├── price_book.yaml       # Static SKU price reference book
│   │   │   ├── models/               # SQLAlchemy ORM (20 tables, WAL pragmas, composite indexing)
│   │   │   │   └── resources.py      # CloudResource, ActionLog, Budget, Vault, ML models
│   │   │   ├── core/                 # Core FinOps engines
│   │   │   │   ├── architect.py          # AI Architect Estimator (BOM + offline fallback)
│   │   │   │   ├── background_tasks.py   # Async background task manager
│   │   │   │   ├── calculator.py         # CostCalculator, RightsizingAgent, SpotEvictionPredictor
│   │   │   │   ├── cost_optimizer.py     # Advanced cost optimization algorithms
│   │   │   │   ├── cost_reporter.py      # Cost reporting and analysis
│   │   │   │   ├── economics.py          # Unit economics (BusinessCorrelation, RegionalArbitrage)
│   │   │   │   ├── logic.py              # ZombieScorer, BudgetForecaster, AnomalyDetector
│   │   │   │   ├── scheduler.py          # Background job scheduler (FinOpsPipeline)
│   │   │   │   ├── schema.py             # Data validation schemas
│   │   │   │   └── workload.py           # WorkloadPersonality, SpotAdvisor
│   │   │   ├── telemetry/            # Telemetry and benchmarking
│   │   │   │   ├── metrics_analyzer.py   # Telemetry metrics analysis
│   │   │   │   ├── metrics_cli.py        # CLI tool for metrics inspection
│   │   │   │   └── performance_benchmark.py # Python vs Go performance benchmarks
│   │   │   ├── copilot/              # AI Copilot engine
│   │   │   │   ├── engine.py             # KnapsackCopilotEngine (Gemini 2.5 Flash)
│   │   │   │   └── schemas.py            # Pydantic schemas for structured LLM output
│   │   │   ├── ai_backends/          # Multi-provider AI backend management
│   │   │   │   ├── base.py               # Abstract AI backend interface
│   │   │   │   ├── manager.py            # AI backend manager (Gemini, OpenAI, Ensemble)
│   │   │   │   └── health.py             # AI backend health checking
│   │   │   └── notifications/        # Notification system
│   │   │       └── notifier.py           # Multi-channel notification dispatcher
│   │   ├── rag/                # Retrieval-Augmented Generation engines
│   │   │   ├── engine.py             # BM25 + Gemini Embedding hybrid search + RRF
│   │   │   └── enhanced_engine.py    # LearnableRanking (XGBoost/LightGBM), DPP, FAISS, Redis
│   │   ├── security/           # Security and encryption modules
│   │   │   └── vault_crypto.py       # PBKDF2-HMAC-SHA256 + Fernet encryption
│   │   ├── services/           # Background & domain services
│   │   │   ├── cost_optimization_service.py # Cost optimization orchestration service
│   │   │   ├── credential_service.py # Multi-cloud credential management service
│   │   │   ├── log_streamer.py       # WebSocket log streaming service
│   │   │   ├── pusher.py             # Prometheus Pushgateway & metrics pusher
│   │   │   └── realtime_refresh.py   # Real-time dashboard refresh service
│   │   ├── utils/              # Utility modules
│   │   │   └── error_handler.py      # Centralized error handling & logging
│   │   └── web/                # FastAPI app, templates, static assets
│   │       ├── app_async.py          # Main FastAPI/SocketIO application
│   │       ├── routers/              # Modular API routers
│   │       │   ├── settings.py       # Blueprint: /api/settings
│   │       │   ├── vault.py          # Blueprint: /api/vault
│   │       │   ├── financial.py      # Blueprint: /api/financial
│   │       │   ├── finops.py         # Blueprint: /api/finops
│   │       │   ├── resources.py      # Blueprint: /api/resources (Snapshot inventory engine)
│   │       │   └── cost_optimization.py # Blueprint: /api/cost-optimization
│   │       ├── copilot_router.py     # Blueprint: /api/v1/copilot/optimize
│   │       ├── metrics_router.py     # Blueprint: /api/v1/finops/*
│   │       ├── search_router.py      # Blueprint: /api/v1/docs/search
│   │       ├── templates/            # Jinja2 templates (14 pages, incl. finops.html, docs.html, visualizer.html)
│   │       └── static/               # CSS (Glassmorphism Dark Theme), JS (resource-inventory.js, docs.js)
│   └── engine-go/              # Go High-Velocity Performance Core & Microservices
│       ├── cmd/                # Standalone Go microservice servers (:7071 - :7076)
│       │   ├── anomalyserver/        # Time-series anomaly detection (:7076)
│       │   ├── calculatorserver/     # Vectorized cost & amortized pricing (:7075)
│       │   ├── ragserver/            # Vectorized RAG index & retrieval (:7074)
│       │   ├── ratelimitserver/      # Token-bucket rate limiter (:7073)
│       │   ├── taskserver/           # Async background task coordinator (:7071)
│       │   └── websocketserver/      # Batching real-time WebSocket broadcaster (:7072)
│       ├── main.go                   # Desktop entry point
│       ├── main_cli.go               # CLI entry point (modes: unified, serve, scan, prices, arbitrage)
│       ├── main_headless.go          # Headless entry point (build tag: headless)
│       ├── go.mod & go.sum           # Go module dependencies
│       └── internal/                 # Internal packages
│           ├── analytics/, anomaly/, arbitrage/, background/
│           ├── bridge/               # HTTP bridge server & RunUnifiedServer (collapsed sidecars)
│           ├── cache/, calculator/, db/, desktop/, metrics/, ml/, models/, rag/, scoring/, scrapers/, streaming/
│           ├── collectors/           # Multi-cloud resource & parallel price scrapers + unit tests
│           ├── ratelimiter/          # Lockless token-bucket rate limiter + unit tests
│           └── websocket/            # WebSocket broadcaster & batcher + unit tests
├── installer/                # Windows installer packaging
│   ├── CloudReaper.iss           # Inno Setup script (per-user install, no admin)
│   ├── build.ps1                 # One-command build: Go → PyInstaller → Inno Setup
│   └── env.example               # Default .env template shipped with the installer
├── packaging/
│   ├── reaper_launcher.py        # Desktop launcher (Go unified engine + uvicorn)
│   └── cloud_reaper.spec         # PyInstaller spec for the Windows bundle
├── tests/
│   ├── unit/                   # Python unit tests (14 test modules)
│   └── integration/            # Pipeline & standalone Go integration tests
└── .github/
    └── workflows/
        └── ci.yml              # 7-stage parallel CI pipeline
```

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| **Language (Python)** | Python 3.12+ |
| **Language (Go)** | Go 1.26+ |
| **Database** | SQLite 3 (SQLAlchemy 2.0 ORM + aiosqlite driver) |
| **Web Framework** | FastAPI + SocketIO (async WebSocket transport) |
| **AI Copilot** | Google GenAI (`google-genai`) · Gemini 2.5 Flash · Bounded Knapsack Optimizer |
| **AI Architect** | Google Gemini + OpenAI + Anthropic (multi-provider BOM generation + offline fallback) |
| **RAG Search** | BM25 + Gemini Embedding + RRF (`engine.py`) · Optional XGBoost/LightGBM, SentenceTransformers, FAISS, Redis (`enhanced_engine.py`) |
| **ML / Forecasting** | `statsmodels` (ARIMA, seasonal decomposition) · `scikit-learn` (GradientBoosting, regression) |
| **RL Agent** | NumPy Q-learning tabular agent (`RightsizingAgent`, 81-state space, environment-aware tiers) |
| **Data Science** | `numpy` · `pandas` |
| **Frontend** | HTML5, Vanilla JS, CSS (Glassmorphism Dark Theme, Adaptive Light/Dark Mode) |
| **Charting & Topology** | Chart.js (real-time WebSocket-driven telemetry graphs) · Cytoscape.js (topology graph) |
| **PDF Export** | WeasyPrint |
| **Encryption** | PBKDF2-HMAC-SHA256 (480K iterations) + Fernet (AES-128-CBC) |
| **Audit Logging** | SQLAlchemy `ActionLog` & `ReapAction` persistence tables |
| **Python Quality** | Ruff · Mypy · Pytest · Bandit · Safety |
| **Go Quality** | Golangci-lint · go test · go vet |
| **Containerization** | Docker (multi-stage build) · Docker Compose |
| **CI/CD** | GitHub Actions (7-stage parallel pipeline with auto-fix) |

---

## ✅ Project Verification Status

The Cloud-Reaper project has been verified to be correctly wired and fully functional:

- ✅ **Hybrid Architecture**: Python FastAPI intelligence layer + Go performance core integrated seamlessly
- ✅ **Go Unified Engine**: All 7 microservices collapsable into a single resident process (`--mode unified` on `:7070`) with zero container network overhead
- ✅ **Database Reliability**: SQLite Write-Ahead Logging (`WAL`), 5-second busy timeout (`busy_timeout=5000`), connection pool capping, and automatic path resolution
- ✅ **Inventory Snapshot Engine**: Sub-millisecond reads from indexed DB snapshot (`ix_resources_lookup`), fire-and-forget background cloud scanning
- ✅ **Persistent IPC**: Module-level persistent connection pool (`httpx.AsyncClient`) eliminating TCP handshake latency between Python and Go
- ✅ **Parallel Price Scraping**: Concurrency-controlled scraper with pagination limits and HTTP 429 Retry-After backoff
- ✅ **Test Coverage**: 119 passing Python tests (1 skipped) across unit and pipeline suites, plus 8 Go unit tests across `ratelimiter`, `collectors`, and `websocket` packages (standalone `tests/integration/test_go_integration.py` targets live Go servers)
- ✅ **Data Integrity**: Strictly real cloud provider data — zero simulated or fake data fallbacks
- ✅ **Security First**: Dry-run mode enabled by default, read-only IAM policies, explicit remediation toggles
- ⚠️ **AI Features**: Optional API keys for Gemini (`GEMINI_API_KEY`) and OpenAI (`OPENAI_API_KEY`)
- ⚠️ **Cloud Credentials**: Required for live cloud scanning and metrics features

---

## 🔒 Security & IAM Policies

Cloud-Reaper implements a **Security-First Architecture** with blast radius paranoia:

- **🔒 Dry-Run Mode by Default**: All operations run in read-only mode unless explicitly enabled
- **👁️ Read-Only IAM Policies**: Default setup uses ReadOnlyAccess/ViewOnlyAccess permissions
- **⚙️ Explicit Remediation Toggles**: Active remediation requires explicit configuration
- **🔐 Scoped Write Permissions**: Remediation uses separate IAM roles with minimal required permissions
- **📝 Audit Trail**: Remediation and protection actions logged in `action_logs` and `reap_actions`

### Configuration

The following security settings are configured in `.env`:

```env
# Dry-run mode (default: true)
DRY_RUN_MODE=true

# Active remediation (default: false)
ENABLE_REMEDIATION=false

# Orchestration mode (default: false)
ENABLE_ORCHESTRATION=false
```

### IAM Policy Documentation

For detailed IAM policies and security configuration, see [Security & IAM Policies](docs/SECURITY_IAM_POLICIES.md).

---

## ⚡ Getting Started

### Prerequisites

- Python 3.12+
- Go 1.26+
- Azure CLI (`az login`) — for Azure scanning
- Cloud Provider Credentials — Required for metrics and cost optimization features:
  - **Azure**: `AZURE_SUBSCRIPTION_ID`, `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`
  - **AWS**: `AWS_DEFAULT_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`
  - **GCP**: `GOOGLE_CLOUD_PROJECT`, `GOOGLE_APPLICATION_CREDENTIALS`
- **macOS only (optional, for PDF export)**: `brew install pango gdk-pixbuf` — native libraries required by WeasyPrint; the app runs without them but PDF BOM export is disabled
- `GEMINI_API_KEY` — Google AI Studio API key (required for AI Copilot & RAG search)
- `AI_BACKEND` — AI backend selection: `gemini`, `openai`, or `ensemble` (default: `gemini`)
- `REAPER_ACTIVE_PROVIDER` — Active cloud provider for web-tier analytics: `azure` (default), `aws`, or `gcp`. Also selectable in Settings → Cloud Providers.

**⚠️ Security Note**: Cloud-Reaper uses a security-first architecture. Start with read-only IAM policies (Reader/Viewer/ReadOnlyAccess) and dry-run mode enabled. See [Security & IAM Policies](docs/SECURITY_IAM_POLICIES.md) for detailed configuration guidance.

### Windows Installer (Inno Setup)

For end users on Windows, Cloud-Reaper ships as a self-contained installer — no Python, Go, or Docker required on the target machine.

**Building the installer** (on a dev machine with Python 3.12+, Go 1.26+, and [Inno Setup 6](https://jrsoftware.org/isdl.php)):

```powershell
.\installer\build.ps1                 # full build: Go engine → PyInstaller → Inno Setup
.\installer\build.ps1 -SkipGo         # reuse existing bin\reaper-engine.exe
.\installer\build.ps1 -Version 1.1.0  # custom version string
```

This produces **`dist-installer\CloudReaper-Setup-<version>.exe`**.

**Installing on a target machine:**

1. Run `CloudReaper-Setup-<version>.exe` — installs per-user to `%LOCALAPPDATA%\Programs\Cloud-Reaper` (no admin rights required).
2. Launch **Cloud-Reaper** from the Start Menu (or the optional desktop shortcut).
3. The launcher automatically starts the Go unified engine on port `7070` and the dashboard at **http://127.0.0.1:5001**, then opens your browser.

The install includes the bundled Python runtime, the Go performance engine (`bin\reaper-engine.exe`), Jinja templates, static assets, `docs\` for RAG search, and a `.env.example` template — copy it to `.env` in the install directory to configure cloud credentials and AI keys. The SQLite database lives in `<install>\data\reaper.db` and is shared by both runtimes.

> **Note:** Heavy optional dependencies (torch, sentence-transformers, FAISS, xgboost, lightgbm, weasyprint) are excluded from the installer bundle to keep it small — their features degrade gracefully. To include them, remove them from `excludes` in `packaging/cloud_reaper.spec`. Unsigned binaries may be blocked by enterprise App Control/Device Guard policies — contact your IT admin to allow-list or sign them.

### One-Command Setup (`bootstrap.py`)

Cloud-Reaper includes a universal, cross-platform bootstrapper with zero-setup automation for **Linux**, **macOS**, and **Windows**:

```bash
git clone https://github.com/ankitrout07/Cloud-Reaper.git
cd Cloud-Reaper

# Full automated boot (prerequisite check → build Go engine → venv install → launch dashboard)
python3 bootstrap.py
```

#### Bootstrap Subcommands Reference

| Subcommand | Description | Example |
|---|---|---|
| `run` | Full boot sequence: check → build Go binaries → install venv → launch dashboard *(default)* | `python3 bootstrap.py run` |
| `check` | Verify system prerequisites (Python 3.12+, Go 1.26+, Docker, Azure CLI, Git, Port 5001) | `python3 bootstrap.py check` |
| `install` | Create virtual environment and install dependencies (`requirements.txt` + `requirements-dev.txt`) | `python3 bootstrap.py install [--no-dev]` |
| `build` | Compile Go performance engine and microservices into `bin/` | `python3 bootstrap.py build` |
| `web` | Launch FastAPI ASGI web dashboard + Go microservices | `python3 bootstrap.py web [--port 5001]` |
| `scan` | Run the Azure FinOps CLI scan inside the virtual environment | `python3 bootstrap.py scan` |
| `metrics` | Display live FinOps performance metrics | `python3 bootstrap.py metrics` |
| `pr-simulation` | Run PR cost delta simulation for CI/CD pull request comments (real IaC estimate when given a plan file) | `python3 bootstrap.py pr-simulation [plan.json]` |
| `iac-scan` | Estimate monthly cost deltas from a Terraform plan / ARM / CloudFormation file | `python3 bootstrap.py iac-scan plan.json` |
| `clean` | Remove build artifacts, microservices binaries, and cache trees | `python3 bootstrap.py clean [--venv]` |

> **Cross-Platform Assurance:** `bootstrap.py` is fully adapted for Windows (PowerShell / cmd.exe with UTF-8 console output and ANSI escapes), Linux (Ubuntu), and macOS (port 5001 defaults avoid macOS AirPlay Receiver port 5000 conflicts).

> Full setup guide → **[HOW_TO_RUN.md](HOW_TO_RUN.md)**

### Security Architecture

Cloud-Reaper implements a **"Blast Radius Paranoia"** security model by default:

- **Read-Only Default**: Initial setup uses ReadOnlyAccess/ViewOnlyAccess IAM permissions
- **Dry-Run Mode**: Enabled by default - only reports recommendations without executing changes
- **Explicit Orchestration**: Active remediation requires explicit configuration toggle
- **Scoped Permissions**: Remediation uses separate IAM roles with minimal required permissions
- **Credential Encryption at Rest**: `cloud_connections.credentials` (AWS keys, Azure client secrets, GCP service-account JSON) is Fernet-encrypted before hitting SQLite via `REAPER_DATA_ENCRYPTION_KEY` or an auto-generated `data/.reaper-master.key` (0600). Legacy plaintext rows decrypt transparently and re-encrypt on next save.
- **Private Credential Files**: GCP service-account JSON and kubeconfig files are written with owner-only (0600) permissions and cleaned up on exit/credential clear.
- **Credential Audit Trail**: Set / clear / validate events are recorded in `ActionLog` (`CREDENTIAL_EVENT`) for forensic review.
- **Masked Provider Status**: `GET /api/settings/credentials/status`-adjacent surfaces use `get_provider_status()` — secret values are masked (`••••wxyz`) before reaching the UI.

> **Important**: Cloud-Reaper will not execute any changes to your infrastructure by default. You must explicitly enable remediation and orchestration after reviewing recommendations.
> 
> See [Security & IAM Policies Documentation](docs/SECURITY_IAM_POLICIES.md) for detailed security guidance.

### Metrics System

Cloud-Reaper's metrics system provides real-time FinOps intelligence by fetching live data from your cloud providers:

**Key Features**:
- **Real Data Only**: No simulated or fallback data - all metrics are fetched directly from cloud providers
- **Multi-Cloud Support**: Works with Azure, AWS, and GCP (auto-detects from environment)
- **Compute Efficiency**: Right-Sizing Index (RSI), idle VM detection, utilization analysis
- **Storage Optimization**: Orphaned disk detection, cold storage migration recommendations
- **Network Analysis**: Orphaned network resources (IPs, load balancers) identification

**Usage**:
```bash
# Display metrics (auto-detects provider from environment)
python main.py --metrics

# Specify provider explicitly
python main.py --metrics --provider azure
python main.py --metrics --provider aws
python main.py --metrics --provider gcp
```

**Requirements**:
- Cloud provider credentials must be configured in `.env` or environment variables
- For Azure: Azure SDK must be installed (`pip install azure-identity azure-mgmt-compute azure-mgmt-network azure-mgmt-storage azure-mgmt-monitor azure-mgmt-costmanagement`)
- Metrics will fail gracefully with clear error messages if credentials are missing

#### 📊 Grafana Dashboard Export

Cloud-Reaper ships a ready-made **Grafana dashboard** (`grafana/dashboards/cloud-reaper.json`) visualizing pushed FinOps metrics — savings captured, savings by provider/action/resource, node CPU & memory utilization, underutilized-node counts, and Pushgateway health.

**Option A — One-click download**: grab the JSON from `GET /api/v1/finops/grafana-dashboard` (or the **Integrations → Grafana Dashboards** card) and import it via **Grafana → Dashboards → New → Import**.

**Option B — Fully provisioned stack** (Prometheus + Pushgateway + Grafana):

```bash
# 1. Enable Prometheus push in .env
DATA_PUSHER_BACKEND=prometheus
PROMETHEUS_PUSHGATEWAY_URL=pushgateway:9091   # compose service name
PROMETHEUS_JOB_NAME=cloud-reaper

# 2. Start the monitoring profile alongside the app
docker compose --profile monitoring up -d

# 3. Open Grafana at http://localhost:3000 (admin/admin — change via GRAFANA_ADMIN_PASSWORD)
```

The `monitoring` profile mounts `grafana/provisioning/` so the Prometheus datasource and the Cloud-Reaper dashboard are auto-registered — no manual import needed. Node CPU/memory panels expect a node exporter or kube-prometheus-stack scraping your cluster (same source as `FinOpsTelemetryAnalyzer`); add a scrape job to `docker/monitoring/prometheus.yml` if your nodes live outside the compose network.

#### 📐 IaC Cost Scanning (Shift-Left FinOps)

Cloud-Reaper estimates the monthly cost delta of infrastructure changes **before** they are applied — the same job Infracost does, built into the tool. `src/reaper/engine/core/iac_estimator.py` parses three formats and produces per-resource CREATE/UPDATE/DELETE/REPLACE cost breakdowns:

| Format | How to produce the input |
|---|---|
| Terraform plan JSON | `terraform show -json tfplan.binaryplan > plan.json` |
| ARM / Bicep template | `az bicep build --file main.bicep --outfile main.json` |
| CloudFormation | `template.json` or `template.yaml` directly |

```bash
# CLI — prints a Markdown cost-delta table (paste into PR comments)
python3 bootstrap.py iac-scan plan.json
# or directly: python -m reaper.cli --iac-scan plan.json

# HTTP API — JSON body or multipart file upload
curl -X POST http://localhost:5001/api/iac/estimate \
  -H 'Content-Type: application/json' \
  -d '{"plan": <terraform-plan-json>}'
```

Pricing resolves through the local `CostCalculator` price book first, falling back to typical on-demand list-price tables for AWS/Azure/GCP compute, disks, databases, and app services. Resources with no matching rule are reported as **unpriced** rather than silently zeroed, so estimates stay honest. `--pr-simulation <file>` uses the same engine when handed a real plan file, so existing CI cost-gatekeeper workflows get genuine numbers automatically.

#### ✅ Interactive Approvals (Slack / Teams)

Remediation recommendations can be delivered as **actionable chat messages** instead of passive alerts. Create an approval via `POST /api/v1/finops/approvals` (or the `{id}/notify` endpoint to fan out to configured webhooks), and Cloud-Reaper posts:

- **Slack** — Block Kit message with ✅ Approve / ❌ Reject buttons (`action_id`s `reaper_approve`/`reaper_reject`)
- **Teams** — Office 365 connector `MessageCard` with `HttpPOST` actions

Button clicks hit `/api/v1/finops/approvals/slack/interactions` (HMAC signature-verified via `SLACK_SIGNING_SECRET`) or `/api/v1/finops/approvals/teams`, which delegate to `decide_approval` — an atomic, token-gated decision path that executes the same `execute_reap` remediation used by `/api/finops/issues/remediate`, then writes `ActionLog`/`ReapAction` audit records. Approvals carry an unguessable token, expire after `REAPER_APPROVAL_TTL_SEC` (default 1h), and concurrent callbacks are guarded by a lock so a remediation can never run twice. Add `TEAMS_WEBHOOK_URL` in **Settings → Integrations** to enable the Teams channel.

### Manual Setup

```bash
# 1. Python environment
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt

# 2. Environment variables
cp .env.example .env              # Edit with your credentials

# 3. Build Go engine binary
cd src/engine-go && go build -tags cli -o ../../bin/reaper-engine main_cli.go && cd ../..

# 4. Option A: Launch Go Unified Engine (runs all 7 sidecars on port 7070)
./bin/reaper-engine --mode unified --port 7070 &

# 4. Option B: Launch Go Bridge only (scan + price scrapers only)
./bin/reaper-engine --mode serve --port 7070 &

# 5. Launch FastAPI dashboard
PYTHONPATH=src python -m reaper.web.app_async
```

Dashboard is immediately available at **http://localhost:5001**

### CLI Usage

The main CLI provides several operation modes:

```bash
# Standard FinOps scan (Azure mode)
python main.py

# Display live performance metrics (requires cloud credentials)
python main.py --metrics [--provider azure|aws|gcp]

# Enhanced sequential FinOps pipeline with workload differentiation
python main.py --enhanced-pipeline [--provider azure] [--lookback 7]

# PR cost simulation (generates Markdown table for GitHub comments)
python main.py --pr-simulation [optional-plan-file.json]
```

**Important**: The metrics command (`--metrics`) now requires real cloud provider credentials. It will no longer display simulated/fallback data. Ensure your cloud credentials are properly configured in `.env` before running metrics commands.

**Enhanced Pipeline Features**:
- Sequential execution: Telemetry → Rightsizing → Baseline → Commitments
- Workload personality detection (stable, cyclic, bursty)
- RL-based right-sizing recommendations
- Commitment management insights
- Configurable lookback period for analysis

---

## 🗃️ Database Architecture & Concurrency

Cloud-Reaper uses SQLite 3 as its default zero-configuration database, configured with enterprise concurrency primitives to support high-throughput parallel workloads between Python and Go:

### SQLite Concurrency Stack

```
                          ┌────────────────────────┐
                          │   Go Engine Writer     │ (MaxOpenConns = 2)
                          └───────────┬────────────┘
                                      │ Writes
                                      ▼
                        ┌────────────────────────────┐
                        │    reaper.db  (WAL Mode)   │
                        │    - PRAGMA journal_mode=WAL│
                        │    - PRAGMA busy_timeout=5s│
                        │    - PRAGMA sync=NORMAL    │
                        └─────────────▲──────────────┘
                                      │ Reads
                          ┌───────────┴────────────┐
                          │   FastAPI Readers      │ (Pool = 5, 0 overflow)
                          │   (aiosqlite + sync)   │
                          └────────────────────────┘
```

1. **Write-Ahead Logging (WAL)**: `PRAGMA journal_mode=WAL` is automatically configured on all sync and async connection pools. Readers never block writers, and writers never block readers.
2. **Busy Timeout Resilience**: `PRAGMA busy_timeout=5000` instructs connections to wait up to 5 seconds when acquiring a write lock instead of failing with `SQLITE_BUSY` or `database is locked`.
3. **Synchronous Normal**: `PRAGMA synchronous=NORMAL` reduces disk fsync operations with zero integrity risk in WAL mode, achieving 3× write performance.
4. **Connection Pool Tuning**: Because SQLite supports a single simultaneous writer, connection pools are deliberately capped (Go: `maxOpenConns=2`; Python: `pool_size=5, max_overflow=0`). This prevents thread queue contention while allowing concurrent async readers.
5. **Unified Path Resolution**: Both runtimes automatically resolve `<repo-root>/data/reaper.db` when `DATABASE_URL` is omitted, guaranteeing that Go scans and Python API routes hit the exact same database file across platforms.
6. **Composite Indexing**: The `CloudResource` table features a composite index `ix_resources_lookup` on `(provider, resource_type, region, last_scanned)`, enabling sub-millisecond filtering across thousands of cloud resources.

---

## 🐳 Docker Deployment

Cloud-Reaper provides an enterprise-ready, containerized multi-service deployment orchestrating the FastAPI ASGI dashboard, Redis 7 cache, and 7 dedicated high-performance Go microservices.

### Option 1 — Full Microservices Cluster (Recommended)

```bash
# Build and launch all services in detached mode
docker compose up --build -d

# Check live cluster health status
docker compose ps

# View real-time logs from the application layer
docker compose logs -f app
```

#### Architecture & Service Port Map

| Container | Service | Port | Description |
|---|---|---|---|
| `cloud-reaper-app` | FastAPI + Socket.IO | `5001` | ASGI web dashboard, REST APIs, WebSocket real-time events |
| `cloud-reaper-go-bridge` | Go Core Scanner | `7070` | High-velocity multi-cloud scrapers and price arbitrage engine |
| `cloud-reaper-task-server` | Go Task Manager | `7071` | High-throughput asynchronous background job coordinator |
| `cloud-reaper-websocket-server` | Go WebSocket Broadcaster | `7072` | Telemetry batching and metrics event streaming |
| `cloud-reaper-ratelimit-server` | Go Rate Limiter | `7073` | Token-bucket rate limiting for cloud provider API calls |
| `cloud-reaper-rag-server` | Go Vector RAG | `7074` | Hybrid BM25 + dense embedding documentation retrieval |
| `cloud-reaper-calculator-server` | Go Cost Calculator | `7075` | Vectorized cost estimation & amortized pricing engine |
| `cloud-reaper-anomaly-server` | Go Anomaly Detector | `7076` | Time-series Z-score residual anomaly engine |
| `cloud-reaper-redis` | Redis 7 Alpine | `6379` | In-memory cache for RAG results, sessions, and telemetry |

Dashboard available at **http://localhost:5001**

### Option 2 — Standalone All-In-One Container

For lightweight testing without individual microservice containers:

```bash
docker compose --profile standalone up --build app-standalone
```

Or build directly via `docker build`:

```bash
docker build -t cloud-reaper:latest -f docker/Dockerfile .
docker run -p 5001:5001 -p 7070:7070 \
  -e DATABASE_URL=sqlite:////app/data/reaper.db \
  -e AZURE_SUBSCRIPTION_ID=your-sub-id \
  cloud-reaper:latest
```

The Dockerfile uses an optimized multi-stage build:
1. **Stage 1 (`go-builder`)**: Compiles the Go performance engine and microservice binaries using `golang:1.26-alpine`
2. **Stage 2 (`python:3.12-slim`)**: Installs dependencies with C-extension headers, sets up `reaper` user, and executes via supervised entrypoint (`docker/entrypoint.sh`)

---

## 🧬 Intelligence & ML Models

Cloud-Reaper's Python layer is not a threshold-alert system — it runs real statistical models and a Q-learning RL agent on cloud telemetry.

### 🧟 Zombie Hunter — `ZombieScorer` (`logic.py`)

Heuristic scoring model (0–100) to identify orphaned and idle resources:

| Rule | Condition | Score |
|---|---|---|
| Attachment Status | Storage volume is unattached/orphaned | **+50** |
| IOPS History (7-day) | All data points < 10 IOPS for 7 consecutive days | **+45** |
| IOPS Fallback | Single data point with current IOPS < 5 | **+20** |
| **Zombie Threshold** | Cumulative score **≥ 90** | → flagged + Discord alert |

### 📈 Budget Forecaster — `BudgetForecaster` (`logic.py`)

ARIMA(1,1,1) time-series model for End-of-Month spend projection:

- `AR(1)` — captures day-to-day autoregressive spend correlation  
- `I(1)` — integrates trend differences to achieve stationarity  
- `MA(1)` — smooths erratic batch job billing spikes  
- **Confidence levels**: `low` (<5 days), `medium` (5–14 days), `high` (>14 days)  
- **Fallback**: linear rolling average when history < 5 data points

### 📉 Anomaly Detector — `AnomalyDetector` (`logic.py`)

Seasonal-decomposition anomaly detection to eliminate weekday false positives:

- Applies **additive seasonal decomposition** (period = 7) on ≥ 14 days of spend data
- Analyses the **Residual** component only: `Spend = Trend + Seasonal + Residual`
- Flags anomalies where the residual **Z-score > 3.0**
- Fallback: rolling 7-day window Z-score for datasets < 14 days

### 🤖 Q-Learning Right-Sizing Agent — `RightsizingAgent` (`calculator.py`)

Reinforcement learning agent for VM SKU recommendations with environment-aware thresholds:

| Parameter | Value |
|---|---|
| **State space** | (CPU, Mem, IOPS, Network) → 3 tiers each → **81 states** |
| **Tiers (Production)** | Low (<30%), Medium (30–60%), High (≥60%) |
| **Tiers (Dev-Test)** | Low (<20%), Medium (20–50%), High (≥50%) |
| **Actions** | `stay`, `downscale`, `upscale`, `migrate_family` |
| **Learning rate α** | 0.1 |
| **Discount factor γ** | 0.9 |
| **Exploration** | ε-greedy (ε=0.0 during inference for deterministic exploitation) |
| **SLA safety** | High-risk flagged if CPU/Mem >80% (prod) or >70% (dev-test) during family migration |

### 🧩 Workload Personality — `WorkloadPersonality` (`workload.py`)

Additive seasonal decomposition (`period=24` default) to classify workload behavior:

| Personality | Condition | Recommendation |
|---|---|---|
| `Cyclic/Periodic` | Seasonality strength > 0.6 | Burstable (B-Series) for periodic burst handling |
| `Erratic/Bursty` | Residual variance > seasonal variance | Compute-Optimized (F-Series) for unpredictable spikes |
| `Stable` | Low variance across seasonal & residual components | Maintain current tier |

### 🎯 Spot Instance Advisor — `SpotAdvisor` (`workload.py`) & `SpotEvictionPredictor` (`calculator.py`)

Combines regional interruption risk estimation (`SpotAdvisor`) with a GradientBoosting classifier (`SpotEvictionPredictor`: 100 estimators, lr=0.1, depth=3) predicting eviction within 1–4 hours:

- **Features**: `price_volatility`, `demand_index`, `region_capacity`
- **Action**: If eviction probability ≥ 90% → triggers `migrate_gracefully` before forcible reclaim

### 💹 Unit Economics — `BusinessCorrelation` (`economics.py`)

Linear regression (`numpy.polyfit` degree 1) mapping daily infra spend against business KPIs:

- **Slope (dC/dU)** = exact marginal infrastructure cost per additional user
- **Break-even point** = user volume required to cover platform fixed costs
- **ARPU** default = $0.50/user; outputs `EFFICIENT` / `INEFFICIENT` operational signal

---

## 🧠 Cost-Bounded Performance Copilot

The Copilot is a **Bounded Knapsack Optimization Engine** backed by **Gemini 2.5 Flash** (`temperature=0.1`). It translates a free-text workload description and a hard budget cap into a maximum-performance infrastructure blueprint with Terraform HCL.

### API Endpoint

```bash
POST /api/v1/copilot/optimize
```

**Request body:**
```json
{
  "provider": "azure",
  "intent": "high-availability API cluster handling 50k RPM",
  "budget_cap": 1200.00
}
```

**Response schema (Pydantic-validated):**
- `system_architecture_overview` — High-level architecture description
- `infrastructure_components` — Name, SKU, quantity, monthly cost, `perf_factor` justification
- `calculated_total_cost` — Total monthly cost (guaranteed ≤ budget_cap)
- `efficiency_index_score` — Performance-per-dollar score (1–100)
- `production_terraform_hcl` — Ready-to-deploy Terraform with FinOps governance tags

### Features
- **128-entry LRU cache** — composite key (provider + intent + budget); sub-millisecond repeat response
- **Offline fallback** — regex-based rule synthesizer when API key is missing or rate-limited
- **Multi-provider support** — Azure, AWS, GCP with region-specific cost resolution (730 hr/month)
- **Mandatory governance tags** — all generated resources tagged `Env=sandbox`, `Owner=ankit`

> Set `GEMINI_API_KEY` in your `.env` to activate the Copilot.

---

## 🔍 RAG Documentation Search

Cloud-Reaper includes a built-in **Retrieval-Augmented Generation** engine (`src/reaper/rag/engine.py`) for searching the `docs/` directory with hybrid retrieval, plus an optional ML-enhanced engine (`src/reaper/rag/enhanced_engine.py`).

### 4-Stage Pipeline (`engine.py`)

1. **Dense Retrieval** — Gemini Embedding for semantic vector similarity
2. **Sparse Retrieval** — Custom BM25 with IDF smoothing for keyword matching
3. **Reciprocal Rank Fusion (RRF)** — Fuses dense + sparse rankings (k=60)
4. **Cross-Encoder Re-Ranking** — Gemini re-scores top candidates for final relevance

### Features
- **Contextual chunk situating** — Each chunk is prefixed with a document-level summary
- **Sliding window enrichment** — Left/right sentence context for richer retrieval
- **Enhanced ML options (`enhanced_engine.py`)** — Optional XGBoost/LightGBM/sklearn learnable ranking, DPP diversification, SentenceTransformers + FAISS local semantic search, and Redis caching
- **Graceful degradation** — Falls back to Jaccard/overlap scoring when Gemini is unavailable
- Drop any Markdown or text file into `docs/` to make it instantly searchable

```bash
POST /api/v1/docs/search
```

---

## 📝 Audit Logging

Cloud-Reaper persists operational and remediation activity in SQLite/PostgreSQL so every optimization action can be reviewed and audited:

- **`action_logs` (`ActionLog`)**: Records `resource_id`, `action_type` (`REAP`, `KILL`, `PROTECTION_ADD`), `status` (`SUCCESS`, `FAILED`), `details`, and UTC `timestamp`.
- **`reap_actions` (`ReapAction`)**: Records executed `DEALLOCATE` / `DELETE` commands with `authorized_by` attribution and UTC `timestamp`.
- **`GET /api/activity`**: Surfaces recent audit activity in the web dashboard.

---

## 🔑 Vault & Secret Management

Cloud-Reaper includes a built-in encrypted vault for managing cloud credentials and secrets with session-level auto-lock.

### Encryption Stack

| Layer | Algorithm | Details |
|---|---|---|
| **Passcode Verification** | SHA-256 + random salt | 16-byte random salt stored in `vault_settings` |
| **Key Derivation** | PBKDF2-HMAC-SHA256 | **480,000** iterations → 32-byte Fernet key |
| **Symmetric Encryption** | Fernet (AES-128-CBC) | URL-safe base64 encoded tokens |
| **Session Security** | Starlette `SessionMiddleware` | Key stored in signed session; auto-purged after `VAULT_UNLOCK_TTL_SEC` (default `3600`s) |

### Vault API

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/vault/status` | Returns vault configured/unlocked state |
| `POST` | `/api/vault/setup` | Initializes vault with a user passcode (4-char PIN or ≥8-char password) |
| `POST` | `/api/vault/unlock` | Validates passcode and unlocks vault |
| `POST` | `/api/vault/lock` | Purges all keys from session |
| `POST` | `/api/vault/reset` | Full wipe of all entries and settings |
| `GET` | `/api/vault/entries` | Lists secret labels (payloads not returned) |
| `POST` | `/api/vault/entries` | Encrypts and saves a new secret |
| `GET` | `/api/vault/entries/{entry_id}` | Decrypts and returns a specific secret |
| `DELETE` | `/api/vault/entries/{entry_id}` | Deletes a secret from the vault |
| `POST` | `/api/vault/config` | Updates vault configuration |

---

## ☁️ Multi-Cloud Provider Support

| Provider | Go Scanner | Python Collector | Price Client | Features |
|---|---|---|---|---|
| **Azure** | `azure_scraper.go` | `azure_collector.py` (live SDK) | `azure.py` | VMs, Disks, Snapshots, NSGs, Monitor Metrics, Cost Management, RI/SP advice |
| **AWS** | `aws_scraper.go` | `generic.py` (`GoBackedCollector`) | `aws.py` | EC2, EBS, S3 inventory + spend from Go snapshot |
| **GCP** | `gcp_scraper.go` | `generic.py` (`GoBackedCollector`) | `gcp.py` | Compute Engine, Persistent Disks, GCS inventory + spend from Go snapshot |
| **Kubernetes** | `k8s_scraper.go` | — | — | Pod metrics, node utilization, MostAllocated bin-packing |

### Provider-Agnostic Collector Layer

All web-tier endpoints resolve collectors through `get_cloud_collector()` (`src/reaper/collectors/providers/generic.py`), which returns:

- **Azure** → the live `AzureCollector` (full Azure SDK surface)
- **AWS / GCP** → `GoBackedCollector`, which serves the same method surface from the Go engine's normalized `resources` snapshot — real inventory, regions, and monthly spend estimates today; recommendation endpoints (anomalies, RI/SP, orphan analysis) return empty states until Go-side equivalents land

The active provider is selected via `REAPER_ACTIVE_PROVIDER` (`azure` default) or the Settings → Cloud Providers UI. Endpoints return `503 NOT_CONFIGURED` with a clear message when no provider credentials exist, instead of generic 500s.

All non-Azure collectors implement the unified `CloudProvider` interface:

```go
type CloudProvider interface {
    Authenticate(creds map[string]string) error
    ScanResources() ([]models.Resource, error)
    GetHourlyRate(sku string) (float64, error)
}
```

### Go Engine Scan Modes

The compiled `reaper-engine` binary supports 5 dedicated operational modes:

| Mode | Command Flag | Description |
|---|---|---|
| **Unified Server** | `--mode unified [--port 7070]` | Collapses all 7 sidecars (Bridge, Task Manager, Rate Limiter, Vector RAG, Calculator, Anomaly, WebSocket) into a single high-throughput process |
| **Bridge Server** | `--mode serve [--port 7070]` | Runs loopback HTTP bridge for Python non-blocking `/scan`, `/prices`, and `/prices/parallel` calls |
| **Direct Scan** | `--mode scan --subscription <ID>` | Direct multi-cloud scan executing from CLI, dumping JSON output to stdout *(default)* |
| **Retail Prices** | `--mode prices [--provider azure]` | Directly fetches and formats real-time cloud SKU pricing catalog |
| **Arbitrage** | `--mode arbitrage --sku <SKU> --regions <R1,R2>` | Concurrently scans regional price deltas and prints arbitrage rankings |
| **List Subs** | `--list-subs` | Enumerates all accessible Azure subscriptions authenticated via Azure CLI or Graph API |

**Examples:**
```bash
# Launch unified resident engine on port 7070
./bin/reaper-engine --mode unified --port 7070

# Run direct CLI scan against an Azure subscription
./bin/reaper-engine --subscription <AZURE_SUBSCRIPTION_ID>

# Run regional arbitrage analysis for a VM SKU across 3 regions
./bin/reaper-engine --mode arbitrage --sku Standard_D4s_v5 --regions eastus,westeurope,southeastasia
```

---

## 🤖 AI Backend Configuration

Cloud-Reaper supports multiple AI backends for flexibility in cost, performance, and privacy:

### Available Backends

| Backend | Cost | Privacy | Performance | Setup |
|---------|------|---------|-------------|-------|
| **Gemini** | Pay-per-token | Cloud | High | API Key |
| **OpenAI** | Pay-per-token | Cloud | Highest | API Key |
| **Ensemble** | Variable | Hybrid | Best | Multiple configs |

### Configuration

Set the `AI_BACKEND` environment variable:

```env
# Use Google Gemini (default)
AI_BACKEND=gemini

# Use OpenAI
AI_BACKEND=openai

# Use ensemble mode (combine all available)
AI_BACKEND=ensemble
```

For complete documentation, see the [Documentation Hub](docs/README.md).

### Backend Features

| Feature | Gemini | OpenAI |
|---------|--------|--------|
| RAG Search | ✅ | ❌ |
| AI Copilot | ✅ | ❌ |
| AI Architect | ✅ | ✅ |
| Anomaly Triage | ✅ | ❌ |
| JSON Mode | ✅ | ✅ |
| Streaming | ✅ | ✅ |

### AI Backend Module Structure

The `src/reaper/engine/ai_backends/` module provides a unified interface for multiple AI providers:

- **base.py**: Abstract base class defining the AI backend interface
- **manager.py**: Backend manager supporting Gemini, OpenAI, and Ensemble modes
- **health.py**: Health checking for configured AI backends (Gemini, OpenAI, and Claude in ensemble mode)

### Health Check

Check AI backend health:

```python
from reaper.engine.ai_backends.health import check_all_ai_backends

health = check_all_ai_backends()
print(health)
```

### Best Practices

- **Production**: Use cloud APIs for best quality (`AI_BACKEND=gemini` or `openai`)
- **Hybrid**: Use `AI_BACKEND=ensemble` to combine available backends

---

## 🗄️ Database Schema

Cloud-Reaper uses SQLite with **20 managed tables** (auto-initialized via `init_db()`):

| Table | Purpose |
|---|---|
| `resources` | Multi-cloud resource inventory (`CloudResource`) with JSON attributes & `ix_resources_lookup` index |
| `legacy_resources` | Legacy resource table (`Resource`) linked to historical cost/action tables |
| `cost_history` | Historical daily cost data (`ACTUAL` / `AMORTIZED`) |
| `reap_actions` | Reap command execution log (`DEALLOCATE`, `DELETE`, `authorized_by`) |
| `recommendations` | AI-generated rightsizing and GreenOps recommendations |
| `action_logs` | Operational & remediation activity log (`REAP`, `KILL`, `PROTECTION_ADD`) |
| `business_metrics` | Unit economics data (active users, API requests) |
| `region_price_cache` | Lazy-cached multi-cloud SKU pricing per region (`Numeric(15, 6)`) |
| `vault_settings` | Single-row vault config (PBKDF2 salt + passcode verifier) |
| `vault_entries` | Fernet-encrypted secret entries (`credential`, `passcode`, `note`) |
| `cloud_connections` | Multi-cloud provider credential manifests (`JSON`) |
| `budgets` | Cost envelopes by scope (`TAG` / `SUBSCRIPTION` / `PROVIDER`) |
| `budget_alerts` | Notification thresholds + channel configs per budget |
| `cloud_commitments` | Reserved Instance and Savings Plan contracts (AWS + Azure + GCP) |
| `optimization_baselines` | Post-rightsizing baselines used to evaluate commitment coverage |
| `capacity_predictions` | Predictive capacity planning forecasts and confidence intervals |
| `anomaly_explanations` | Root-cause analysis explanations and causal factors for spend anomalies |
| `chat_conversations` | Natural language query history and generated SQL/responses |
| `alert_feedback` | User feedback (`acknowledge`, `dismiss`, `snooze`, `action_taken`) on alerts |
| `alert_optimizations` | Tuned alert thresholds and adjustment rationale |

Schema auto-initializes via `bootstrap.py` or `init_db()`.

---

## 📡 API Reference

### Resource Inventory & Snapshot Engine

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/resources/inventory` | Paginated snapshot query with `category`, `status`, and `search` filters and summary analytics |
| `GET` | `/api/resources/inventory/summary` | Lightweight instant resource counts and category breakdown directly from DB snapshot |
| `POST` | `/api/resources/scan` | Trigger an asynchronous, non-blocking background cloud scan via the Go bridge |
| `GET` | `/api/resources/export/csv` | Stream inventory snapshot as a CSV download |
| `GET` | `/api/resources/export/json` | Stream inventory snapshot as a JSON download |
| `GET` | `/api/resources/search` | Search cloud resources by name, type, resource group, or tag |
| `POST` | `/api/resources/dismiss` | Dismiss a resource recommendation (body payload) |
| `POST` | `/api/resources/{resource_id}/dismiss` | Dismiss a resource recommendation by path ID |
| `GET` | `/resource-inventory` | Interactive Resource Inventory web page |

### Core Scanning & Remediation

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/scan` | Trigger a full multi-cloud resource scan |
| `POST` | `/api/finops/approve-reap` | Execute a reap action on a target resource |
| `GET` | `/api/activity` | Fetch remediation action log |

### Go Unified Engine & Sidecar Endpoints (:7070)

When running the Go performance core in unified mode (`./bin/reaper-engine --mode unified`), all sidecars respond on port 7070:

| Method | Endpoint | Subsystem | Description |
|---|---|---|---|
| `GET` | `/health` | Core | Multi-subsystem health status (bridge, tasks, ratelimiter, RAG, calculator, anomaly, ws) |
| `POST` | `/scan` | Bridge | Concurrently scrape cloud resources and upsert directly into SQLite |
| `GET` | `/prices` | Bridge | Query cloud retail pricing catalog |
| `POST` | `/prices/parallel` | Bridge | Parallel price scraping with concurrency limits and HTTP 429 retry-after backoff |
| `GET` / `POST` | `/api/v1/topology/*` | Topology | Go-bridge topology graph + Azure live-scan (proxied) |
| `GET` | `/api/topology/graph` | Topology | Provider-agnostic topology graph from the resource snapshot (`?provider=aws|azure|gcp|k8s`) |
| `GET` | `/api/topology/providers` | Topology | Providers present in the snapshot with resource counts |
| `ANY` | `/api/tasks/*` | Tasks | High-throughput asynchronous task manager |
| `ANY` | `/api/ratelimit/*` | Rate Limiter | Distributed token-bucket rate limiter inspection and token reservation |
| `POST` | `/api/rag/*` | Vector RAG | Vectorized document indexing and dense/sparse similarity search |
| `POST` | `/api/calculator/*` | Calculator | Vectorized cost estimation & amortized pricing engine |
| `POST` | `/api/anomaly/*` | Anomaly | Time-series Z-score residual anomaly engine |
| `GET` / `POST` | `/ws/metrics`, `/api/ws/*` | Broadcaster | Real-time WebSocket event broadcaster and telemetry batcher |

### Settings & Cloud Connections

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/settings/subscriptions` | List active cloud subscriptions |
| `POST` | `/api/settings/sync` | Sync Azure credentials to local `.env` |
| `POST` | `/api/settings/update` | Update currency, pricebook, rightsizing profile |
| `POST` | `/api/settings/connect-azure` | Validate and save Azure credentials |
| `POST` | `/api/settings/connect-cloud` | Connect AWS / GCP / Kubernetes credentials |
| `POST` | `/api/settings/security` | Update security and remediation settings |
| `GET` | `/api/context/switch?provider=<type>` | Switch active scanning context |

### Financial Intelligence

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/financial` | Financial intelligence dashboard |
| `POST` | `/api/v1/finops/telemetry-insights` | Compute waste index analysis from Prometheus telemetry |
| `GET` | `/api/v1/finops/grafana-dashboard` | Download the bundled Grafana FinOps dashboard JSON |
| `POST` | `/api/iac/estimate` | Estimate monthly cost deltas from a Terraform plan / ARM / CloudFormation doc (JSON body or file upload) |
| `GET` | `/api/iac/formats` | List supported IaC formats and how to produce them |
| `POST` | `/api/v1/finops/approvals` | Create an interactive approval request (auth required) |
| `GET` | `/api/v1/finops/approvals` | List pending approval requests |
| `POST` | `/api/v1/finops/approvals/{id}/notify` | Push an approval to Slack/Teams webhooks (auth required) |
| `POST` | `/api/v1/finops/approvals/decision` | Record an approve/reject decision (token-gated) |
| `POST` | `/api/v1/finops/approvals/slack/interactions` | Slack Block Kit interaction callback |
| `POST` | `/api/v1/finops/approvals/teams` | Teams MessageCard `HttpPOST` callback |
| `POST` | `/api/finops/anomalies/triage` | AI-powered anomaly triage and playbook generation |
| `GET` | `/api/finops/spot-prediction` | Spot interruption risk & GradientBoosting eviction prediction |
| `GET` | `/api/finops/k8s/bin-packing` | Kubernetes/AKS node bin-packing efficiency assessment |
| `GET` | `/api/finops/k8s/hibernation` | Non-production cluster zero-downtime hibernation savings |
| `GET` | `/api/finops/ai-tokens` | Recorded AI backend & conversation token usage summary |

### AI & Search

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/copilot/optimize` | Cost-Bounded Copilot (Gemini 2.5 Flash) |
| `POST` | `/api/v1/docs/search` | RAG documentation search |
| `GET` | `/build-with-ai` | AI Architect Estimator (interactive BOM builder) |

### Infrastructure & UI

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/dashboard` | Executive FinOps overview dashboard |
| `GET` | `/finops` | **FinOps Intelligence** — 3-phase Inform/Optimize/Operate dashboard with Tag Health, Budget Burn-rate, Commitments, Anomaly Triage, Unit Economics, RI Advisor, GreenOps, and Kill-Switch |
| `GET` | `/cost-optimization` | Cost optimization recommendations dashboard |
| `GET` | `/pricing` | Regional price intelligence dashboard |
| `GET` | `/integrations` | Multi-channel alerting hub configuration |
| `GET` | `/monitor` | Real-time monitoring dashboard |
| `GET` | `/visualizer` | Real-time infrastructure topology visualizer (Cytoscape.js) |
| `GET` | `/settings` | Settings & vault management UI |
| `GET` | `/about` | Project info & architecture overview |
| `GET` | `/docs` | In-app RAG-powered documentation browser |

---

## 🧪 CI/CD Pipeline

The GitHub Actions pipeline runs **7 parallel quality gates** on every push/PR to `main`:

```
┌─────────────────────┐
│  auto-lint-format   │  ← Ruff + gofmt + golangci-lint (auto-commits fixes)
└──────────┬──────────┘
     ┌─────▼─────┐    ┌────────────┐
     │test-python │    │  test-go   │    ┌──────────┐
     │ pytest+cov │    │ go test    │    │ security │
     └─────┬─────┘    │ go build   │    │ bandit   │
           │          └─────┬──────┘    │ safety   │
           │                │           └──────────┘
     ┌─────▼────────────────▼─────┐
     │       integration          │  ← DB wiring + engine smoke test
     └────────────┬───────────────┘
     ┌────────────▼───────────────┐
     │       docker-build         │  ← Full Docker image build & verify
     └────────────┬───────────────┘
     ┌────────────▼───────────────┐
     │         summary            │  ← Final CI status report
     └────────────────────────────┘
```

| Job | Depends On | Purpose |
|---|---|---|
| `auto-lint-format` | — | Ruff + Mypy + gofmt + golangci-lint (auto-commits fixes) |
| `test-python` | `auto-lint-format` | Pytest + coverage → Codecov upload |
| `test-go` | `auto-lint-format` | Go tests + binary build → artifact upload |
| `security` | — | Bandit SAST + Safety dependency scan |
| `integration` | `test-python` + `test-go` | Integration smoke test |
| `docker-build` | `integration` | Full multi-stage Docker image build & verify |
| `summary` | `integration` + `docker-build` | Final CI status report |

---

## 🔧 Development Commands

### Using Make
```bash
make help           # Show all available commands
make install        # Install all dependencies (Python & Go) into venv
make build          # Build Go engine binary → bin/reaper-engine
make test           # Run all tests (Python + Go)
make test-python    # Run Python tests only (pytest + coverage)
make test-go        # Run Go tests only (go test -v ./...)
make lint           # Run all linters (Ruff + Mypy + golangci-lint)
make lint-python    # Run Python linters only
make lint-go        # Run Go linter only
make fmt            # Auto-format all code (Ruff + gofmt + golangci-lint --fix)
make run            # Build and run the application
make clean          # Clean build artifacts and caches
```

### Using Bootstrap CLI (Enhanced with Performance Optimizations)
```bash
python bootstrap.py                    # Full boot (install + build + web)
python bootstrap.py run                # Same as above
python bootstrap.py install            # Create venv & install Python dependencies
python bootstrap.py install --no-dev   # Skip dev dependencies
python bootstrap.py build              # Compile Go engine (with parallel builds & caching)
python bootstrap.py build --force      # Force rebuild all Go binaries
python bootstrap.py check              # Verify system prerequisites
python bootstrap.py scan               # Run Azure FinOps scan
python bootstrap.py metrics            # Display live FinOps metrics
python bootstrap.py web                # Start dashboard
python bootstrap.py web --port 8080    # Dashboard on custom port
python bootstrap.py clean              # Remove build artefacts & caches
python bootstrap.py clean --venv       # Also remove venv/
```

**Bootstrap Performance Improvements:**
- **Parallel Builds**: 7 Go microservices built concurrently with ThreadPoolExecutor (4 workers)
- **Build Caching**: Go build cache in `.cache/` directory for faster subsequent builds
- **Incremental Builds**: Only rebuilds binaries when source files are newer
- **Binary Optimization**: Smaller binaries with `-ldflags "-s -w"` (30-40% size reduction)
- **Performance**: Full builds ~60-70% faster, incremental builds ~98% faster

---

## ⚙️ Configuration

Create a `.env` file from the provided template:

```bash
cp .env.example .env
```

| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | No | Database connection string (default: `sqlite:///./data/reaper.db`; PostgreSQL optional) |
| `FLASK_PORT` | No | Dashboard port (default: `5001`) |
| `FLASK_HOST` | No | Dashboard bind host (default: `127.0.0.1`) |
| `FLASK_DEBUG` | No | Enable debug mode (`True` / `False`) |
| `AZURE_SUBSCRIPTION_ID` | **For Azure** | Azure subscription to scan (required for metrics) |
| `AZURE_TENANT_ID` | **For Azure** | Azure AD tenant ID (required for metrics) |
| `AZURE_CLIENT_ID` | **For Azure** | Service Principal app ID (required for metrics) |
| `AZURE_CLIENT_SECRET` | **For Azure** | Service Principal secret (required for metrics) |
| `AWS_ACCESS_KEY_ID` | **For AWS** | AWS IAM access key (required for metrics) |
| `AWS_SECRET_ACCESS_KEY` | **For AWS** | AWS IAM secret key (required for metrics) |
| `AWS_REGION` | **For AWS** | Default AWS region (required for metrics) |
| `GEMINI_API_KEY` | For AI Features | Google AI Studio API key for Copilot & RAG |
| `OPENAI_API_KEY` | For AI Features | OpenAI API key for AI Architect |
| `AI_BACKEND` | No | AI backend mode (`gemini`, `openai`, or `ensemble`; default: `gemini`) |
| `REAPER_METRICS_EMIT_SEC` | No | WebSocket metrics emit interval (default: `8`) |
| `VAULT_UNLOCK_TTL_SEC` | No | Vault session auto-lock TTL (default: `3600`) |
| `DISCORD_WEBHOOK_URL` | Optional | Discord alerting webhook |
| `SLACK_WEBHOOK_URL` | Optional | Slack alerting webhook |
| `TEAMS_WEBHOOK_URL` | Optional | Microsoft Teams alerting webhook |

**Important Notes**:
- Cloud provider credentials are **required** for live metrics functionality
- The system does not display simulated/fallback data — only real cloud data
- Configure at least one cloud provider (Azure, AWS, or GCP) to use metrics features
- AI features require respective API keys but are optional for basic scanning
- For GCP: `GOOGLE_CLOUD_PROJECT` and `GOOGLE_APPLICATION_CREDENTIALS`

---

## 📜 Changelog

Full history in **[CHANGELOG.md](CHANGELOG.md)**.

**Recent Highlights:**
- **Provider-Agnostic Collector Layer**: `get_cloud_collector()` factory + `GoBackedCollector` bring AWS/GCP support to the entire web tier — endpoints resolve the active provider (`REAPER_ACTIVE_PROVIDER`) and serve real inventory/spend from the Go snapshot; unconfigured providers get clean `503 NOT_CONFIGURED` responses.
- **Go ↔ Python Schema Alignment**: Go engine writes now match the Python `CloudResource`/`ActionLog` schema; `handleScan` dispatches to AWS/GCP scrapers; DB path resolves to `<repo-root>/data/reaper.db`.
- **Security Hardening**: Mutation endpoints gated by `require_mutation_auth` (API token or vault session), loopback-only CORS, durable `app_settings` persistence for UI settings.
- **Shared `AzureCollector` Instance Caching**: Added `get_azure_collector()` per-subscription caching across web handlers (`app_async.py`, `financial.py`, `finops.py`, `resources.py`, `cost_optimization_service.py`), avoiding redundant `DefaultAzureCredential` and ~9 management client initializations per request.
- **Windows Desktop Installer**: Added `installer/` (Inno Setup script `CloudReaper.iss`, `build.ps1`, `env.example`) and `packaging/` (`reaper_launcher.py`, `cloud_reaper.spec`) to ship a self-contained per-user Windows installer bundling the Go unified engine and FastAPI dashboard.
- **Dependency & Test Hygiene**: Bumped dependency minimums in `requirements.txt` and `requirements-dev.txt`, marked standalone `tests/integration/test_go_integration.py` (`__test__ = False`), and aligned `test_rag_search.py` with the `docs/*.md` browser.
- **Ollama Removal & Code Cleanup**: Removed Ollama backend code and test-only `PredictiveScalingEngine`; simplified AI backend configuration to Gemini, OpenAI, and Ensemble modes.
- **Unified Go Engine Mode (`--mode unified`)**: Single-binary collapsed execution mode for the Go core on port 7070, housing Bridge, Tasks, Rate Limiting, RAG, Calculator, Anomaly, and WebSocket broadcaster in a single resident process.
- **Asynchronous SQLite Inventory Snapshot Architecture**: Sub-millisecond local SQLite snapshot queries (`GET /api/resources/inventory`), composite index lookup (`ix_resources_lookup`), and background-dispatched scans (`POST /api/resources/scan`).
- **Database Concurrency & WAL Mode**: Hardened SQLite across Python (SQLAlchemy sync + `aiosqlite` async) and Go (`internal/db`) with Write-Ahead Logging (`PRAGMA journal_mode=WAL`), 5-second busy timeout (`PRAGMA busy_timeout=5000`), normal synchronous mode, connection pool capping, and unified path resolution to `<repo-root>/data/reaper.db`.
- **Persistent Connection-Pooled IPC**: Singleton `httpx.AsyncClient` connection pool in `go_bridge.py` eliminating per-request TCP teardown and redundant `/health` roundtrips.
- **Parallel Price Scraper & Lockless Rate Limiter**: Goroutine-pooled parallel retail price scraper with pagination capping and automatic `Retry-After` parsing for HTTP 429 throttling alongside lockless `token_bucket.go`.

---

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Make your changes
4. Run the quality checks (`make lint && make test`)
5. Commit your changes (`git commit -m 'feat: add amazing feature'`)
6. Push to the branch (`git push origin feature/amazing-feature`)
7. Open a Pull Request

The CI pipeline will automatically lint, format, test, and validate your changes.

---

## 📄 License

This project is licensed under the MIT License.

---

<p align="center">
  Built for Cloud-native FinOps engineering.<br>
  <strong>Cloud-Reaper</strong> — Reap the waste, harvest the savings.
</p>

# 📖 How to Run Cloud-Reaper

A comprehensive, workstation-specific guide for setting up and running Cloud-Reaper on **Linux (Ubuntu)**, **macOS**, and **Windows**.

---

## 🪟 Method 0 — Windows Installer (Easiest)

Cloud-Reaper ships as a self-contained Windows installer — **no Python, Go, or Docker required** on the target machine.

### Install

1. Run `CloudReaper-Setup-<version>.exe` (built via `installer\build.ps1` — see below).
2. The installer places the app in `%LOCALAPPDATA%\Programs\Cloud-Reaper` — **no admin rights required**.
3. Launch **Cloud-Reaper** from the Start Menu (or optional desktop shortcut).

The launcher automatically starts the Go unified engine on port `7070` and the dashboard at **http://127.0.0.1:5001**, then opens your browser.

### Configure

- Copy `.env.example` → `.env` in the install directory to set cloud credentials and AI keys (all optional — the app works without them).
- The SQLite database lives at `<install>\data\reaper.db` and is shared by both the Python and Go runtimes.
- Uninstall via Start Menu → Cloud-Reaper → Uninstall (or Windows Settings → Apps).

### Building the installer (dev machines)

```powershell
# Prerequisites: Python 3.12+ venv with requirements installed, Go 1.26+, Inno Setup 6
.\installer\build.ps1                  # full build: Go engine → PyInstaller → Inno Setup
.\installer\build.ps1 -SkipGo          # reuse existing bin\reaper-engine.exe
.\installer\build.ps1 -SkipPyInstaller # reuse existing dist\CloudReaper\
.\installer\build.ps1 -Version 1.1.0   # custom version
```

Output: `dist-installer\CloudReaper-Setup-<version>.exe`

> **Note:** The installer excludes heavy optional dependencies (torch, sentence-transformers, FAISS, xgboost, lightgbm, weasyprint) — local semantic search and PDF BOM export degrade gracefully. Unsigned binaries may be blocked by enterprise App Control/Device Guard policies.

---

## 🛠️ Prerequisites

Install the following before starting:

| Tool | Version | Install |
|---|---|---|
| Python | 3.12+ | [python.org](https://www.python.org/downloads/) |
| Go | 1.26+ | [golang.org/dl](https://golang.org/dl/) |
| Docker | Optional | [docs.docker.com](https://docs.docker.com/get-docker/) |
| Azure CLI | Latest | `brew install azure-cli` / `winget install Microsoft.AzureCLI` |
| Git | Latest | [git-scm.com](https://git-scm.com/) |

Authenticate with Azure before running:
```bash
az login
```

---

## ⚡ Method 1 — Universal Bootstrap (Source Install)

Works on **macOS, Linux, and Windows** with a single command. Use this when running from a source checkout (developers, or platforms without an installer).

```bash
# Clone the repository
git clone https://github.com/ankitrout07/Cloud-Reaper.git
cd Cloud-Reaper

# Run the universal bootstrap script
python bootstrap.py
```

### What `bootstrap.py` does automatically:
1. ✅ Verifies Go is installed
2. ✅ Builds the Go performance engine (`src/engine-go/reaper-engine`)
3. ✅ Creates a Python virtual environment (`./venv`)
4. ✅ Installs all Python dependencies (`requirements.txt` + `requirements-dev.txt`)
5. ✅ Generates a default `.env` file if one doesn't exist
6. ✅ Initializes SQLite database
7. ✅ Launches the dashboard at **http://localhost:5001**

> **macOS note:** Port 5001 is used by default to avoid AirPlay Receiver conflicts on port 5000.
>
> **PDF export (WeasyPrint):** The BOM/PDF export feature needs native Pango/Cairo libraries. On macOS install them once with:
> ```bash
> brew install pango gdk-pixbuf
> ```
> Without them the app still runs — PDF export simply degrades gracefully.

---

## 🔧 Method 2 — Makefile (For Developers)

The `Makefile` provides clean, composable commands for the full development workflow.

```bash
# See all available targets
make help

# Install all Python and Go dependencies
make install

# Build the Go engine binary
make build

# Run all linters (Ruff + Mypy + Golangci-lint)
make lint

# Run all tests (Python + Go)
make test

# Start the application (builds all Go services first, then launches the dashboard)
make run

# Clean all build artifacts and caches
make clean
```

---

## 🛠️ Method 3 — Manual Step-by-Step

For full control or debugging.

### Step 1 — Clone & Enter Directory
```bash
git clone https://github.com/ankitrout07/Cloud-Reaper.git
cd Cloud-Reaper
```

### Step 2 — Set Up Python Environment
```bash
python3 -m venv venv
source venv/bin/activate          # Linux / macOS
# .\venv\Scripts\activate         # Windows (PowerShell)

pip install -r requirements.txt -r requirements-dev.txt
```

### Step 3 — Build the Go Engine
```bash
cd src/engine-go
go build -o reaper-engine .
cd ../..
```

### Step 4 — Configure Environment

Create a `.env` file at the project root:

```env
# App
APP_ENV=development
FLASK_PORT=5001
FLASK_DEBUG=True

# Azure (required for live scans)
AZURE_SUBSCRIPTION_ID=your-subscription-id
AZURE_TENANT_ID=your-tenant-id
AZURE_CLIENT_ID=your-client-id
AZURE_CLIENT_SECRET=your-client-secret

# Database (SQLite - no setup required)
DATABASE_URL=sqlite:///./data/reaper.db

# Security Settings (IMPORTANT: Start with these defaults)
DRY_RUN_MODE=true
ENABLE_REMEDIATION=false
ENABLE_ORCHESTRATION=false

# Notifications (optional)
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/...
```

**⚠️ Security Note**: Cloud-Reaper uses a **Security-First Architecture**:
- **DRY_RUN_MODE=true** (default): Only reports recommendations, no changes made
- **ENABLE_REMEDIATION=false** (default): Active remediation disabled
- **ENABLE_ORCHESTRATION=false** (default): Automated schedules disabled

Start with read-only IAM policies (Reader/Viewer/ReadOnlyAccess) and only enable write permissions after reviewing recommendations. See [Security & IAM Policies](docs/SECURITY_IAM_POLICIES.md) for details.

### Step 6 — Launch the Dashboard
```bash
export PYTHONPATH=$(pwd)/src
python -m reaper.web.app
```

Dashboard: **http://localhost:5001**

### Step 7 — (Optional) CLI Scan Only
```bash
export PYTHONPATH=$(pwd)/src
python main.py
```

---

## 🧪 Quality Gates

Run the full quality suite locally to match the CI pipeline:

### Python Linting (Ruff)
```bash
ruff check src/reaper bootstrap.py main.py
```

### Type Checking (Mypy)
```bash
mypy src/reaper --ignore-missing-imports
```

### Python Tests
```bash
pytest
```

### Go Linting
```bash
cd src/engine-go
golangci-lint run ./...
```

### Go Tests
```bash
cd src/engine-go
go test -v ./...
```

### Security Scan (Bandit + Safety)
```bash
bandit -r src/reaper
safety check --file requirements.txt
```

---

## 📋 Environment Variables Reference

| Variable | Required | Description | Default |
|---|---|---|---|
| `AZURE_SUBSCRIPTION_ID` | ✅ | Target Azure Subscription | — |
| `AZURE_TENANT_ID` | ✅ | Azure AD Tenant | — |
| `AZURE_CLIENT_ID` | ✅ | Service Principal App ID | — |
| `AZURE_CLIENT_SECRET` | ✅ | Service Principal Secret | — |
| `DATABASE_URL` | ❌ | Database connection string (SQLite by default) | `sqlite:///./data/reaper.db` |
| `FLASK_PORT` | ❌ | Dashboard port | `5001` |
| `FLASK_HOST` | ❌ | Dashboard bind address | `127.0.0.1` |
| `FLASK_DEBUG` | ❌ | Enable debug mode | `True` |
| `DRY_RUN_MODE` | ❌ | Dry-run mode (recommended: true) | `true` |
| `ENABLE_REMEDIATION` | ❌ | Enable active remediation (recommended: false) | `false` |
| `ENABLE_ORCHESTRATION` | ❌ | Enable automated schedules (recommended: false) | `false` |
| `DISCORD_WEBHOOK_URL` | ❌ | Budget alert notifications | — |

---

## 🆘 Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: reaper` | `PYTHONPATH` not set | Run with `python -m reaper.web.app` or set `export PYTHONPATH=$(pwd)/src` |
| `Address already in use :5001` | Another process on 5001 | `lsof -i :5001` and kill the process, or set `FLASK_PORT=5002` in `.env` |
| `go: command not found` | Go not in PATH | Add Go to PATH: `export PATH=$PATH:/usr/local/go/bin` |
| `reaper-engine: permission denied` | Binary not executable | `chmod +x src/engine-go/reaper-engine` |
| `az: command not found` | Azure CLI not installed | Follow [Azure CLI install guide](https://learn.microsoft.com/cli/azure/install-azure-cli) |
| `Application Control policy has blocked this file` | Unsigned exe/DLL blocked by org policy (Device Guard / WDAC) | Ask IT to allow-list `CloudReaper.exe` / `reaper-engine.exe`, or sign the binaries |
| `403 Forbidden` on Azure calls | Expired token / wrong subscription | Re-run `az login && az account set --subscription <id>` |

---

## 🚀 Next Steps After Setup

1. Open the dashboard at **http://localhost:5001**
2. Go to **Settings → Azure Subscription** and paste your Subscription ID
3. Run a **Global Scan** to identify optimization opportunities
4. Review **Zombie Resources** and take recommended cleanup actions
5. Set up **Budget Guardrails** to prevent future cost overruns
6. Configure a **Discord Webhook** for real-time budget alerts

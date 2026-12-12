# 360° Garments Factory Executive Dashboard (Multi-Tenant SaaS)

A production-grade, multi-tenant SaaS Executive Command Center & Universal Data Ingestion Hub built specifically for Ready-Made Garment (RMG) factories.

- **Backend (`/backend`)**: FastAPI (Python 3.12+), SQLAlchemy 2.x + Alembic, PostgreSQL (with SQLite fallback for local dev), Pydantic v2, APScheduler, `sqlglot` Read-Only SQL AST Guard.
- **Deterministic Calculation Engine (`/backend/services/modules/`)**: 100% deterministic Python/SQL math across all **11 Garments Dashboard Modules** with division-by-zero guards, weighted monthly efficiency, rule-break alerts, and graceful `PARTIAL` / `MISSING_SOURCE` fallback modes.
- **Two-Layer Hybrid AI Reasoning (`/backend/services/ai/`)**: Strict PII & salary privacy firewall (`SummarySanitizer`), Multi-Provider LLM Adapter (**Gemini**, **Anthropic Claude**, **OpenAI** + grounded deterministic fallback), Morning/Evening Executive Briefings, Read-Only "Ask Your Dashboard" Chat, and Cross-Module "Explain Why (AI)" Alert Correlation.
- **Frontend (`/frontend`)**: Next.js (App Router, TypeScript strict mode, Tailwind CSS, SWR, Recharts) with zero `any` types and zero hardcoded fake data.

---

## One-Command Production Startup (Docker Compose)

Starts **PostgreSQL 16**, **Redis 7**, **FastAPI Backend** (auto-running `alembic upgrade head`), **Dedicated Sync Scheduler Worker**, and **Next.js Frontend**:

```bash
cp .env.example .env && docker compose up --build
```

- **Frontend Executive Dashboard**: `http://localhost:3000`
- **FastAPI Backend & OpenAPI Docs**: `http://localhost:8000/docs`

---

## Local Development Startup (Without Docker)

### 1. Backend (SQLite fallback ready out of the box)
```bash
cd backend
cp .env.example .env
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000
```

### 2. Frontend
```bash
cd frontend
cp .env.local.example .env.local
npm install
npm run dev
```

### 3. Run Full Verification Suite
```bash
# Backend unit, integration, security, isolation, and fallback audit tests
cd backend && .venv/bin/pytest -v

# Frontend strict TypeScript check & production build
cd frontend && npx tsc --noEmit && npm run build
```

---

## Client Onboarding Guide — All 5 Data Connection Options

Every garment factory operates with a different mix of ERPs, biometric databases, Excel print-sheets, and handwritten gate pass books. A single factory can activate **all 5 channels simultaneously** from **`/settings/connections`**.

### Step 0: Create Your Isolated Factory Workspace
1. Open `http://localhost:3000` and click **Onboard New Factory**.
2. Enter your Factory Name, unique Factory Code (e.g., `APEX-BD-01`), and Owner credentials.
3. Configure your business rules under **Settings → Tab 5: Factory Rules & Targets** (`cost_per_minute_bdt`, `standard_monthly_hours`, `ot_multiplier`, `absenteeism_alert_threshold_pct`, `cut_to_ship_alert_pct`, `efficiency_alert_pct`, `currency`, and optional `ai_provider`).

### Option A — Direct External SQL Databases (SQL Server / PostgreSQL / MySQL / Oracle)
*Best for: Attendance/HR biometric databases, ERP read replicas, or on-premise SQL Server.*
1. Go to **`/settings/connections` → Tab 1: External SQL Wizard**.
2. Select your database dialect (`mssql`, `postgresql`, `mysql`, `oracle`), enter Host/Public IP, Port, Database, and **Read-Only** credentials (encrypted at rest via Fernet/AES). Enable **SSH Tunneling** if the DB sits on a private LAN.
3. Click **Test Connection**, then **Save Encrypted Connection**.
4. Click **Browse Tables** to introspect tables/views, select your target module (1 of 11), map your ERP columns using the **Visual Column Mapper**, and click **Save & Sync Read-Only Now**.
5. **Security Guarantee**: Every query passes through the `sqlglot` AST + regex guard rejecting `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `TRUNCATE`, `EXEC`, and stacked statements, and executes inside a read-only transaction.

### Option B — REST API / ERP Webhook Push
*Best for: Real-time push from custom ERPs, cutting/sewing RFID terminals, or Python/Node scripts.*
1. Go to **`/settings/connections` → Tab 3: Webhooks & API Keys**.
2. Select a target module and click **Generate / Rotate API Key & HMAC Secret** (copy both immediately).
3. Push JSON batches to:
   `POST /api/v1/ingest/webhook/{factory_id}/{module_name}`
   with headers `X-API-Key` and `X-Signature-256: sha256=<HMAC_SHA256(secret, raw_body)>`.
4. Copy-paste ready **`curl`** and **`Python`** snippets are generated automatically in Tab 3.

### Option C — Automated Folder / SFTP / Google Drive / Cloud Sync
*Best for: Nightly ERP exports dropped into a shared folder, SFTP server, or cloud bucket.*
1. Go to **`/settings/connections` → Tab 4: Folder / SFTP / Cloud Sync**.
2. Choose `local_folder`, `sftp`, `google_drive`, or `s3`/`gcs`, enter the watch path/credentials, choose target module and sync interval (default `15` minutes).
3. The background scheduler automatically cleans new `.csv`, `.xlsx`, `.xls`, and `.pdf` files, deduplicates via **SHA-256 checksum**, ingests normalized rows, and moves processed files into `archive/`.

### Option D — Drag-and-Drop Messy File Uploader (Zero ERP Changes)
*Best for: Immediate onboarding using real-world garment factory Excel/CSV/PDF print sheets.*
1. Go to **`/settings/connections` → Tab 2: File Upload & OCR Dropzone** (`Messy CSV / Excel / PDF Upload`).
2. Select the target module and drop your factory export.
3. Click **1. Preview Cleaned Data & RMKS** — the **Garment Print-Sheet Cleaner** automatically skips banner rows, merges multi-row headers, forward-fills blank `LINE NO.` / `BUYER` / `STYLE` cells, strips `#DIV/0!` / `#REF!` / `#VALUE!`, filters `TOTAL` / `SUBTOTAL` / `G. TOTAL` / `MONTH WISE GRAND TOTAL` summary rows, normalizes PO/Style join keys & mixed dates, and extracts `extracted_shipped_qty`, `extracted_reject_qty`, `extracted_rewash_qty`, and `is_subcontract` from `RMKS`.
4. Click **2. Commit to Database**.

### Option E — Vision / OCR Document Parser (Handwritten & Scanned Sheets)
*Best for: Handwritten Security Gate Pass books and photographed/scanned NPT sheets.*
1. Go to **`/settings/connections` → Tab 2: File Upload & OCR Dropzone** (`Vision / OCR Gate Pass & NPT Images`).
2. Select `Security Gate Pass` or `NPT / Dashboard Sheet` and drop a `.png`, `.jpg`, `.jpeg`, or scanned `.pdf`.
3. Click **Parse Handwritten / Scanned Preview** — ditto (`"`) marks are automatically resolved from previous rows.
4. Review the structured preview table and click **1-Click Confirm & Commit**.

---

## Security & Privacy Architecture
- **Multi-Tenant Isolation**: Every table, query, connector, alert, and AI context is strictly scoped by `factory_id` with cross-tenant `403 Forbidden` enforcement.
- **Two-Layer Hybrid AI**: The LLM never executes SQL, never sees raw rows, and never receives employee names, biometric punches, or individual salaries — all AI endpoints read strictly from `SummarySanitizer` Layer 1 aggregates.

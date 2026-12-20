# Prodexa — Product Lifecycle & Warranty Intelligence Platform

Prodexa is a full-stack application for managing consumer product ownership, Digital Product Passports, warranties, repairs, maintenance logs, warranty claims, and repair-versus-replace decisions.

---

## Problem Statement

After purchasing electronics or appliances, receipts fade, warranty terms get scattered across emails, maintenance records go untracked, and transferring ownership or preparing a warranty claim becomes manual and error-prone. Prodexa centralizes these records into a structured, owner-isolated platform with verifiable audit trails and transparent rule-based guidance.

---

## Key Features

- **Authentication & Role-Based Access Control (RBAC):** Registration, login, bcrypt password hashing, purpose-separated JWT access tokens (`purpose="access"`), strict user-level data isolation, and admin-protected governance endpoints.
- **Secure Document Upload & AI Bill Scanner:**
  - Magic-byte signature and structural validation for genuine `PNG`, `JPG/JPEG`, `WEBP`, and `PDF` files (up to `10 MB`, bounded chunk reading, filename sanitization, path-traversal protection).
  - Text extraction via `pypdf` (PDFs) and optional `EasyOCR` (images), paired with Gemini (`gemini-3.5-flash-lite`) structured JSON extraction and conservative pattern-matching fallback.
  - Mandatory user review/edit form before saving; missing fields remain `null` and are never invented.
  - Safe deletion with shared-reference protection, failure logging, `DOCUMENT_FILE_CLEANUP_FAILED` audit tracking, and admin-only orphan cleanup (`POST /api/v1/admin/documents/cleanup-orphans`).
- **Digital Product Passport & Two-Step Ownership Transfer:**
  - Unique permanent Product IDs (`PRX-YYYY-XXXXXXXX`) with purchase, warranty, document, repair, maintenance, claim, and ownership timeline events.
  - Two-step recipient-accepted ownership transfer (`Pending` → `Accepted` / `Rejected` / `Cancelled`) with atomic concurrency protection, automatic prior public-share invalidation, and previous-owner access revocation.
  - Owner-approved public passport sharing (`/passport/:shareToken`) that redacts invoice numbers, purchase prices, seller names, owner emails, sensitive events, and private document URLs.
- **Transparent Rule-Based Health Score:** Calculates health score and grade from recorded age, owner-reported condition, repairs, open claims, and maintenance history with explicit explanations and limitations.
- **Warranty Claim Assistant:**
  - Checks recorded warranty dates and document readiness as **preliminary guidance only** (never claims manufacturer approval).
  - Server-signed, time-limited `analysis_token` binds claim analysis to the authenticated user, product, and issue description.
  - Editable claim email draft, claim status lifecycle (`Draft`, `Submitted`, `Under Review`, `Approved`, `Rejected`, `Resolved`), status history timeline, and sample/demo restrictions.
- **Repair vs Replace Advisor & Indicative Resale Estimator:** Currency-consistent comparisons using recorded/user-supplied prices and lifecycle signals without fabricating market valuations.
- **Warranty Expiry Alerts & Official Safety Resources:** Configurable per-user reminder windows (default 30 days, persisted across refresh), duplicate-safe sync, urgent escalation, and informational links to official Indian consumer-safety agencies (CCPA, BIS, Samsung India Support, PIB).
- **Admin Governance Dashboard:** User management, claim moderation, product/passport inspection, manual event & document verification/revocation with sample/demo protection, orphan cleanup, and audit logs.
- **Analytics & Reports:** Database-backed dashboard charts (`Recharts`) covering warranty status, repairs, claims, health scores, and recent activity.

---

## Technology Stack

- **Frontend:** React 18, Vite 6, Tailwind CSS, React Router, Axios, Recharts, Lucide Icons
- **Backend:** Python 3.11+ (tested on 3.14), FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, PyJWT, bcrypt
- **Database:** PostgreSQL 15+ (recommended for production) or SQLite (development/testing)
- **AI / Document Processing:** Google GenAI SDK (`google-genai`, default model `gemini-3.5-flash-lite`), `pypdf`, `Pillow`, optional `EasyOCR`
- **Storage:** Private local upload storage by default; optional Cloudinary integration (`cloudinary` SDK)
- **Testing:** `pytest` (backend), Node built-in test runner `node --test` (frontend units)

---

## Architecture Overview

```text
prodexa/
├── backend/
│   ├── alembic/                 # Database migrations (head: 9c4a1d2e8b31)
│   ├── app/
│   │   ├── core/                # Settings, JWT/RBAC security, recall SSRF guards
│   │   ├── db/                  # SQLAlchemy engine, Base, optional dev seed
│   │   ├── models/              # Normalized ORM models (users, products, warranty_details,
│   │   │                        # documents, passport_events, maintenance_records,
│   │   │                        # repair_records, warranty_claims, claim_status_history,
│   │   │                        # alerts, ownership_transfers, audit_logs)
│   │   ├── routers/             # Modular FastAPI v1 routers + /health
│   │   ├── schemas/             # Pydantic v2 request/response schemas
│   │   ├── services/            # Storage/validation, OCR, Gemini AI, Health Score,
│   │   │                        # Claims, Advisor, Resale, Alerts, Verification guards
│   │   └── main.py              # FastAPI entrypoint, CORS, exception handling
│   ├── scripts/manage_admin.py  # Local CLI for admin provisioning/promotion
│   ├── tests/                   # Pytest security & integration test suite
│   ├── .env.example
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/          # Shared UI components (ProtectedRoute, StatusBadge, Modal)
│   │   ├── hooks/               # AuthContext & ToastContext
│   │   ├── layouts/             # PublicLayout & DashboardLayout
│   │   ├── pages/               # Landing, Auth, Dashboard, Products, Add Product, Passport,
│   │   │                        # Public Passport, Health, Claims, Advisor, Alerts, Reports, Admin
│   │   ├── services/api.js      # Axios client with JWT bearer auth
│   │   └── utils/               # Shared client-side validation & helpers
│   ├── tests/                   # Node unit tests (alert window, safety resources, file validation)
│   ├── .env.example
│   └── package.json
├── .gitignore
└── README.md
```

---

## Environment Setup

Copy the example files and replace placeholders with your own local values. Never commit `.env` files.

### Backend (`backend/.env`)
```powershell
Copy-Item backend\.env.example backend\.env
```
Key variables in `backend/.env`:
- `SECRET_KEY`: strong random secret (minimum 32 characters)
- `DATABASE_URL`: PostgreSQL URI (e.g., `postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/prodexa`) or `sqlite:///./prodexa_dev.db` for local development
- `GEMINI_API_KEY`: optional key from Google AI Studio (`https://aistudio.google.com/apikey`); falls back gracefully when blank
- `GEMINI_MODEL`: defaults to `gemini-3.5-flash-lite`
- `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`: optional Cloudinary credentials; falls back to private local storage when blank
- `RECALL_API_URL`, `RECALL_API_KEY`: optional official recall feed endpoint; leave blank if no live official feed is configured
- `MAX_UPLOAD_SIZE_MB`: defaults to `10`
- `SEED_DEMO_DATA`: defaults to `false`

### Frontend (`frontend/.env`)
```powershell
Copy-Item frontend\.env.example frontend\.env
```
Default:
```text
VITE_API_BASE_URL=http://localhost:8000/api/v1
```

---

## Backend & Database Setup (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Swagger UI: `http://localhost:8000/docs`
- Health Check: `http://localhost:8000/health`

*(Optional: to provision a local admin account without using an HTTP endpoint, run `python -m scripts.manage_admin create --email admin@example.com --name "Admin Name"` inside `backend/`.)*

---

## Frontend Setup (Windows PowerShell)

```powershell
cd frontend
npm install
npm run dev
```

- Application URL: `http://localhost:5173`

---

## Testing & Build Commands

### Backend (`pytest`)
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
*(Latest verified run: **69 passed, 0 failed, 0 skipped** on isolated temporary SQLite databases and upload directories.)*

### Frontend Unit Tests (`node --test`)
```powershell
cd frontend
node --test tests/alertWindow.test.mjs tests/safetyResources.test.mjs tests/fileValidation.test.mjs
```
*(Latest verified run: **7 passed, 0 failed**.)*

### Frontend Production Build (`vite build`)
```powershell
cd frontend
npm run build
```
*(Latest verified run: built cleanly — **2092 modules**.)*

---

## Known Limitations & Honest Notes

- **Automated Recall Verification:** No live government recall feed is connected by default. The backend validates any configured `RECALL_API_URL` against HTTPS, SSRF, and domain allowlist rules and reports unavailable when unconfigured. Official links on the Alerts page are informational resources only.
- **Cloudinary Verification:** Local private storage is exercised end-to-end; Cloudinary upload, signed download, and destroy paths are currently verified with mocked SDK tests rather than live Cloudinary credentials.
- **Browser Testing:** Automated verification covers backend API/unit tests, frontend Node unit tests, and the Vite production build. Automated Playwright/browser E2E testing is not included in this repository.
- **Orphaned Scan Cleanup:** Abandoned unlinked scans (`product_id IS NULL`) can be cleaned up via the admin endpoint `POST /api/v1/admin/documents/cleanup-orphans`; no background scheduler is included.

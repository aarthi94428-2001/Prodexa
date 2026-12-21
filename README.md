# Prodexa — Product Lifecycle & Warranty Intelligence Platform

Prodexa is a full-stack application for tracking consumer product ownership, Digital Product Passports, warranties, documents, repairs, maintenance logs, warranty claims, and repair-versus-replace decisions with strict owner isolation and auditability.

---

## Problem Statement

After buying electronics or appliances, receipts fade, warranty terms get scattered across emails, service history goes untracked, and preparing a warranty claim or transferring ownership becomes manual and error-prone. Prodexa centralizes lifecycle records into a normalized, owner-isolated platform with verifiable audit trails, transparent rule-based scoring, and hardened document handling.

---

## Key Features

- **Authentication & RBAC:** User registration/login, bcrypt password hashing, purpose-separated JWT access tokens (`purpose="access"`), user-level ownership isolation, and admin-protected governance endpoints.
- **AI Bill Scanner & Secure File Uploads:**
  - Magic-byte signature and structural validation for genuine `PNG`, `JPG/JPEG`, `WEBP`, and `PDF` files (bounded chunk reading up to `10 MB`, `MAX_IMAGE_PIXELS` guard, `pypdf` page verification, filename sanitization, path-traversal prevention).
  - Text extraction via `pypdf` (PDFs) and optional `EasyOCR` (images), paired with Google Gemini (`gemini-3.5-flash-lite`) structured JSON extraction and conservative pattern-matching fallback.
  - Mandatory editable review-before-save screen; missing fields remain `null` and are never fabricated.
  - Rollback cleanup on failed DB commits, shared `storage_key` retention until the final reference is removed, failure logging (`DOCUMENT_FILE_CLEANUP_FAILED`), confirmation modal before deletion, and admin-only orphan cleanup (`POST /api/v1/admin/documents/cleanup-orphans`).
- **Digital Product Passport & Two-Step Ownership Transfer:**
  - Permanent Product IDs (`PRX-YYYY-XXXXXXXX`) with timeline events for purchases, warranties, documents, repairs, maintenance, claims, and ownership transfers.
  - Recipient-accepted two-step transfer (`Pending` → `Accepted` / `Rejected` / `Cancelled`) with atomic conditional updates against concurrent acceptance, automatic prior public-share invalidation, and immediate previous-owner access revocation.
  - Public passport sharing (`/passport/:shareToken`) that hides archived products, rotates tokens on re-enable, masks serial numbers, and redacts invoice numbers, prices, seller names, owner emails, and private document URLs.
- **Transparent Rule-Based Product Health Score:** Deterministic 0–100 score and grade from recorded age (future dates safely skipped), owner-reported condition, repairs, open claims, and maintenance history with explicit explanations and limitations.
- **Warranty Claim Assistant:**
  - Evaluates recorded warranty dates and document readiness as **preliminary guidance only** (never claims manufacturer approval).
  - Server-signed, time-limited `analysis_token` binds claim analysis to the user, product, and issue description.
  - Editable claim email draft, draft-edit eligibility recalculation, status workflow (`Draft`, `Submitted`, `Under Review`, `Approved`, `Rejected`, `Resolved`), persistent status history, and sample/demo claim restrictions.
- **Repair vs Replace Advisor & Indicative Resale Estimator:** Currency-consistent (`INR`, `USD`, `EUR`, `GBP`) comparisons using recorded/user-supplied figures without fabricating market prices.
- **Warranty Expiry Alerts & Official Safety Resources:** Configurable per-user reminder windows (default 30 days, persisted across refresh), duplicate-safe sync, urgent escalation, and informational links to Indian consumer-safety portals (CCPA, BIS, Samsung India Support, PIB).
- **Admin Governance Dashboard:** User management, claim moderation, product/passport inspection, manual event & document verification/revocation with server-side sample/demo guards, `skip`/`limit` pagination, eager-loaded queries, orphan cleanup, and audit logs.
- **Analytics & Reports:** Database-backed dashboard charts (`Recharts`) covering warranty status, repairs, claims, health scores, and recent activity.

---

## Technology Stack

- **Frontend:** React 18, Vite 6, Tailwind CSS, React Router, Axios, Recharts, Lucide Icons
- **Backend:** Python 3.11+ (tested on 3.14), FastAPI, SQLAlchemy 2.x, Alembic, Pydantic v2, PyJWT, bcrypt
- **Database:** SQLite (development/testing); PostgreSQL 15+ (target production DB, `psycopg` driver configured)
- **AI & Documents:** `google-genai` (`gemini-3.5-flash-lite`), `pypdf`, `Pillow`, optional `EasyOCR`
- **Storage:** Private local upload directory by default; optional Cloudinary (`cloudinary` SDK, authenticated uploads & signed URLs)
- **Testing:** `pytest` (backend), Node built-in test runner `node --test` (frontend units), Playwright (`@playwright/test`, real Chromium E2E)

---

## System Architecture

```mermaid
flowchart LR
    U["Browser (React + Vite + Tailwind)"] -->|HTTPS / JWT Bearer| API["FastAPI API (/api/v1)"]
    API --> AUTH["Auth & RBAC (PyJWT + bcrypt)"]
    API --> SVC["Domain Services<br/>(OCR, Gemini AI, Health, Claims, Advisor, Alerts, Recall Guards)"]
    API --> DB[("SQLAlchemy 2.x + Alembic<br/>SQLite Dev / PostgreSQL Target")]
    API --> ST["Storage Service<br/>(Magic-Byte + Path Traversal Guards)"]
    ST --> LOC["Private Local Uploads (default fallback)"]
    ST --> CLD["Cloudinary Authenticated Storage (optional)"]
    SVC --> GEM["Google Gemini API (optional)"]
    SVC --> REC["Configured Official Recall Feed (optional / SSRF-guarded)"]
```

---

## Project Folder Structure

```text
prodexa/
├── backend/
│   ├── alembic/versions/        # 4 revisions:
│   │                            #   40cffaf8d628_initial_schema.py
│   │                            #   7f00650a874e_add_claim_status_history.py
│   │                            #   9c4a1d2e8b31_two_step_ownership_transfer.py
│   │                            #   a1b2c3d4e5f6_ensure_claim_status_history.py (head)
│   ├── app/
│   │   ├── core/                # config.py, security.py, recall_security.py
│   │   ├── db/                  # database.py, base.py, seed.py
│   │   ├── models/              # 12 normalized ORM models
│   │   ├── routers/             # auth, products, documents, passport, maintenance,
│   │   │                        # repairs, claims, advisor, alerts, reports, admin, health
│   │   ├── schemas/             # Pydantic v2 schemas
│   │   ├── services/            # storage, ocr, ai_extraction, health_score, claim_assistant,
│   │   │                        # claim_lifecycle, repair_advisor, resale, alert, recall,
│   │   │                        # passport, audit, currency, verification_guard
│   │   └── main.py
│   ├── scripts/manage_admin.py  # Local CLI for admin creation/promotion
│   ├── tests/                   # 9 pytest modules (74 tests)
│   ├── .env.example
│   ├── alembic.ini
│   ├── pytest.ini
│   └── requirements.txt
├── frontend/
│   ├── public/                  # Branded favicon.svg & multi-size favicon.ico
│   ├── src/
│   │   ├── components/          # Modal, ProtectedRoute, StatCard, StatusBadge, LoadingSpinner, EmptyState
│   │   ├── hooks/               # useAuth.jsx, useToast.jsx
│   │   ├── layouts/             # PublicLayout.jsx, DashboardLayout.jsx
│   │   ├── pages/               # Landing, Login, Register, Dashboard, Products, AddProduct,
│   │   │                        # Passport, PublicPassport, HealthInsights, Claims,
│   │   │                        # RepairAdvisor, Alerts, Reports, AdminDashboard
│   │   ├── services/api.js
│   │   └── utils/               # alertWindow, currency, documentDelete, fileValidation, safetyResources
│   ├── tests/
│   │   ├── *.test.mjs           # 4 Node unit test files (11 tests)
│   │   └── e2e/                 # Playwright real-browser spec (4 tests)
│   ├── .env.example
│   ├── index.html
│   ├── package.json
│   └── playwright.config.mjs
├── .gitignore
└── README.md
```

---

## Installation Prerequisites

- **Python** 3.11+ (tested on 3.14)
- **Node.js** 18+ and **npm** 9+
- **Google Chrome** (for Playwright E2E with `channel: 'chrome'`)
- **PostgreSQL 15+** *(optional for production; SQLite is used for local dev and automated tests)*

---

## Backend Setup (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env with your local values (never commit .env)
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
- Health Check: `http://localhost:8000/health` and `http://localhost:8000/api/v1/health`

*(Optional local admin provisioning without an HTTP endpoint: `python -m scripts.manage_admin create --email admin@example.com --name "Admin Name"` inside `backend/`.)*

---

## Frontend Setup (Windows PowerShell)

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

- Application URL: `http://localhost:5173`

---

## Environment Variables (Safe Placeholders Only)

### `backend/.env` (see `backend/.env.example`)
| Variable | Purpose | Default / Example |
|---|---|---|
| `APP_ENV` | Environment mode (`development` or `production`) | `development` |
| `DEBUG` | Must be `false` when `APP_ENV=production` | `false` |
| `SECRET_KEY` | JWT & analysis-token signing key (`32+` unique chars in prod) | `change-this-to-a-long-random-secret-key-min-32-chars` |
| `DATABASE_URL` | SQLAlchemy connection string | `postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/prodexa` |
| `CORS_ORIGINS` | Comma-separated allowed origins | `http://localhost:5173,http://127.0.0.1:5173` |
| `GEMINI_API_KEY` | Optional Google AI Studio key | *(blank)* |
| `GEMINI_MODEL` | Gemini model ID | `gemini-3.5-flash-lite` |
| `ENABLE_EASYOCR` | Enable optional image OCR | `true` |
| `CLOUDINARY_CLOUD_NAME` / `CLOUDINARY_API_KEY` / `CLOUDINARY_API_SECRET` | Optional authenticated cloud storage | *(blank)* |
| `MAX_UPLOAD_SIZE_MB` | Upload size limit enforced on frontend & backend | `10` |
| `LOCAL_UPLOAD_DIR` | Private local upload directory | `uploads` |
| `RECALL_API_URL` / `RECALL_API_KEY` | Optional official recall feed | *(blank)* |
| `SEED_DEMO_DATA` | Optional dev-only demo seeding | `false` |

### `frontend/.env` (see `frontend/.env.example`)
| Variable | Purpose | Default |
|---|---|---|
| `VITE_API_BASE_URL` | Backend API v1 base URL | `http://localhost:8000/api/v1` |

---

## Database & Alembic Migrations

- Four migrations form the chain: `40cffaf8d628` → `7f00650a874e` → `9c4a1d2e8b31` → `a1b2c3d4e5f6` (head).
- Revision `a1b2c3d4e5f6` is an idempotent forward migration that ensures `claim_status_history` and its indexes exist on fresh databases without rewriting history.
- Apply migrations:
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe -m alembic upgrade head
  ```
- Inspect current revision:
  ```powershell
  .\.venv\Scripts\python.exe -m alembic current
  ```

---

## Testing Commands & Verified Results

### Backend Test Suite (`pytest`)
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
- **Latest verified result:** **74 passed, 0 failed, 0 skipped, 1 warning** (`61.71s`) on isolated temporary SQLite databases and upload directories.

### Frontend Unit Tests (`node --test`)
```powershell
cd frontend
node --test tests/alertWindow.test.mjs tests/safetyResources.test.mjs tests/fileValidation.test.mjs tests/documentDelete.test.mjs
```
- **Latest verified result:** **11 passed, 0 failed, 0 skipped** (`130.22ms`).

### Frontend Production Build (`vite build`)
```powershell
cd frontend
npm run build
```
- **Latest verified result:** **Passed** (`2093 modules` transformed in `7.73s`).

### Real-Browser E2E Tests (Playwright + Google Chrome)
```powershell
cd frontend
Remove-Item Env:http_proxy,Env:https_proxy -ErrorAction SilentlyContinue
$env:NO_PROXY = "127.0.0.1,localhost"
npx playwright test
```
- **Latest verified result:** **4 passed, 0 failed, 0 skipped** (`27.7s`) — covers authorized upload/download/delete with confirmation modal (Cancel & Confirm), `/favicon.ico` & `/favicon.svg` HTTP `200`, receipt re-scan File A → File B cleanup, cross-user `403` isolation, unauthenticated `/login` redirect, and desktop (`1280×800`), tablet (`768×1024`), and mobile (`390×844`) zero-overflow checks across 7 routes.

---

## Security Measures

- **JWT Purpose Separation:** Access tokens carry `purpose="access"`; `claim_analysis` tokens cannot be reused as Bearer authentication tokens.
- **Data & Ownership Isolation:** Every product, passport, document, repair, maintenance, claim, and alert endpoint enforces authenticated ownership or admin RBAC; transferred products immediately revoke previous-owner access.
- **Upload Hardening:** Bounded chunk reading (`413`), magic-byte signature verification, Pillow pixel-cap & decode checks, `pypdf` validation, filename sanitization, `target.relative_to(base)` path-traversal defense, `X-Content-Type-Options: nosniff`, and `Cache-Control: private, no-store`.
- **Public Passport Privacy:** Archived products return `404`; disabling and re-enabling sharing rotates the token; invoices, prices, seller names, owner emails, and private document URLs are redacted.
- **Sample/Demo Verification Guards:** Server-side checks prevent sample/demo records from being verified as genuine or submitted as genuine manufacturer claims.
- **SSRF & Secret Safety:** Recall URL validation blocks HTTP, private/local IPs, DNS rebinding, and unapproved domains. Production config rejects default/short `SECRET_KEY` and `DEBUG=True`.

---

## Known Limitations

- **Live PostgreSQL Validation Pending:** Full Alembic parity (`12/12` tables/columns) and downgrade/upgrade were validated on an isolated temporary SQLite DB; live PostgreSQL testing has not yet been executed because PostgreSQL/Docker is not installed locally.
- **Live Cloudinary Validation Pending:** Authenticated upload, signed redirect download, and destroy flows are verified with mocked SDK tests; live network testing awaits real credentials in `backend/.env`.
- **Automated Indian Recall Feed Not Configured:** As of 2026, no unified official machine-readable Indian consumer-appliance recall JSON/REST API exists across CCPA, BIS, Ministry of Consumer Affairs, or PIB. The Alerts page displays informational links to official portals instead of fabricating alerts.
- **No Background Scheduler or Email/Push Delivery:** Warranty alerts sync on request, and stale unlinked scan cleanup runs via the admin endpoint `POST /api/v1/admin/documents/cleanup-orphans`.
- **Not Yet Deployed:** No live public hosting URL is configured.

---

## Future Enhancements

- Execute live end-to-end verification against managed PostgreSQL 15+ and a live Cloudinary account.
- Add an optional scheduled worker for periodic warranty-expiry sync and stale unlinked scan cleanup.
- Add dedicated `PATCH` edit endpoints for maintenance and repair records.
- Expand Playwright E2E coverage to include the admin dashboard workflows.

---

## Deployment Architecture Guidance

No automated deployment has been performed. Recommended target layout:
1. **Database:** Managed PostgreSQL (Neon, Supabase, or Render Postgres) with `postgresql+psycopg://...`.
2. **Backend (Render / Railway):** Root `backend/`, build `pip install -r requirements.txt`, start `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Configure `APP_ENV=production`, `DEBUG=false`, strong `SECRET_KEY`, `DATABASE_URL`, `CORS_ORIGINS`, `GEMINI_API_KEY`, and `CLOUDINARY_*` (required for persistent storage on ephemeral container filesystems).
3. **Frontend (Vercel / Netlify):** Root `frontend/`, build `npm run build`, output `dist/`, env `VITE_API_BASE_URL=https://<backend-domain>/api/v1`.

---

## Resume & Interview Readiness Kit

**Project Title:**
> Prodexa — Full-Stack Product Lifecycle & Warranty Intelligence Platform

**Resume Abstract (2–3 lines):**
> Engineered a full-stack product lifecycle, Digital Product Passport, and warranty-claim platform using React, FastAPI, SQLAlchemy, Alembic, and optional Google Gemini extraction. Implemented strict RBAC, purpose-separated JWTs, two-step atomic ownership transfers, magic-byte file upload security, and transparent rule-based health and repair-vs-replace analytics.

**Five Technical Achievement Bullets:**
- Designed a **12-table normalized relational schema** managed with Alembic migrations (including an idempotent forward migration fixing schema drift on fresh PostgreSQL deployments) and eager-loaded admin endpoints eliminating `2N` N+1 queries.
- Implemented **defense-in-depth file upload security** with bounded chunk reads (`413`), magic-byte signature + Pillow/pypdf structural verification, canonical path-traversal guards (`relative_to`), shared-reference deletion protection, rollback cleanup, and failure-aware audit logging.
- Built a **two-step product ownership transfer workflow** (`Pending` → `Accepted` / `Rejected` / `Cancelled`) using atomic conditional `UPDATE`s to prevent concurrent-acceptance races, automatically invalidating old public-share links and revoking previous-owner access across linked resources.
- Hardened authentication and AI workflows with **purpose-separated JWTs** (`access` vs signed `claim_analysis` tokens bound to user, product, and issue text), server-side sample/demo verification guards, and SSRF/DNS-rebinding protections for optional official recall feeds.
- Automated verification with **74 backend `pytest` tests**, **11 frontend Node unit tests**, and **4 real-browser Playwright E2E tests** (Google Chrome) covering upload/download/delete confirmation, re-scan cleanup, cross-user `403` isolation, favicon serving, and desktop/tablet/mobile zero-overflow layouts.

**ATS-Friendly Tech Stack:**
`React 18 | Vite | Tailwind CSS | JavaScript (ES6+) | Python | FastAPI | SQLAlchemy | Alembic | PostgreSQL | SQLite | Pydantic v2 | PyJWT | bcrypt | Google Gemini API | pypdf | Pillow | Cloudinary | Recharts | pytest | Playwright`

**Short Interview Explanation:**
> "Prodexa solves the post-purchase lifecycle problem—scattered receipts, missed warranty expirations, and messy ownership handoffs. I built the frontend in React/Vite/Tailwind and a modular FastAPI backend backed by 12 normalized SQLAlchemy tables with Alembic migrations. On the engineering side, I prioritized security and honesty over gimmicks: AI receipt extraction leaves missing fields `null` behind a mandatory review screen; uploads are validated by magic bytes and structural parsing rather than extensions; JWTs separate login tokens from signed claim-analysis tokens; ownership transfers use a two-step atomic recipient-acceptance flow that revokes prior owner access immediately; and I backed everything with 74 pytest tests, 11 unit tests, and 4 real-browser Playwright E2E tests. Where external dependencies like live Indian recall APIs or live Cloudinary/PostgreSQL instances aren't available locally, the app degrades gracefully and documents them transparently."

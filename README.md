# ScopeLock

**Turn extra client requests into approved, paid work.**

ScopeLock is a B2B SaaS client change request and approval platform built for the **Volopay Product & Tech Assignment** ("Build a business that runs on Claude, with no AI inside it"). Customers use their own Claude account to interpret informal client requests and invoke ScopeLock's remote Model Context Protocol (MCP) server. ScopeLock contains zero AI inference, zero AI SDKs, and zero AI API keys — it provides the persistent database, manual editor, server-side financial calculations, publishing workflow, and secure public client approval links that keep working after the Claude conversation ends.

![Python](https://img.shields.io/badge/Python-3.12.6-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2.20-092E20?logo=django&logoColor=white)
![MCP](https://img.shields.io/badge/MCP_Python_SDK-2.4.1-4F46E5)
![ASGI](https://img.shields.io/badge/Uvicorn-ASGI-0F172A)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon_Ready-4169E1?logo=postgresql&logoColor=white)
![AI Inside](https://img.shields.io/badge/AI_Inside_App-None_(%E2%82%B90)-16A34A)

- **Live Application URL:** Pending external deployment to Render (see [Deployment](#18-deployment))
- **Remote MCP Endpoint:** `https://<your-render-service>.onrender.com/mcp` (pending deployment)
- **Demo Video:** Not yet recorded

---

## 1. Overview

ScopeLock helps freelancers, independent consultants, and small agencies convert out-of-scope client requests into structured, editable, and trackable change requests that clients can approve or decline via a secure public link without creating an account.

Primary target customers:

- Freelance software developers
- Website development agencies
- UI/UX designers
- Digital marketing agencies
- Freelance video editors
- Small software service companies
- Independent consultants

## 2. Problem Statement

After a project's scope and price are agreed upon, clients regularly ask for "one more feature" over WhatsApp, email, or calls. Handling these informally causes:

- Unpaid additional work and margin erosion
- Scope creep with no clear baseline
- Ambiguous pricing and delivery timelines
- Missing written approvals when billing time arrives
- Client disputes over what was agreed
- Difficulty tracking pending vs. approved extra work
- Revenue leakage across concurrent client projects

## 3. Solution

ScopeLock separates **AI reasoning** (paid for by the customer's existing Claude subscription) from **persistent business infrastructure** (operated by ScopeLock at near-zero marginal cost):

1. A freelancer pastes an informal client message into **Claude.ai** with their ScopeLock connector enabled.
2. **Claude** interprets the request, drafts clear feature descriptions, extracts prices and timelines from the prompt, and calls ScopeLock's `create_change_request` MCP tool.
3. **ScopeLock** validates the structured input, computes the INR total server-side using `Decimal` arithmetic, and saves an editable **Draft** in PostgreSQL/SQLite.
4. The freelancer opens the **ScopeLock dashboard**, reviews the draft, adjusts line items or prices (e.g., ₹7,000 → ₹8,000), and clicks **Publish & Copy Link**.
5. The client opens the secure link (`/approve/<token>/`) without logging in and clicks **Approve** or **Decline**.
6. ScopeLock locks the decision with a timestamp, updates dashboard metrics, and preserves the record permanently — even after the Claude chat is closed.

## 4. Why ScopeLock Instead of Claude Alone?

Claude excels at understanding messy natural language and writing crisp scope documents, but a chat window cannot run a client approval workflow on the internet.

| Capability | Claude (Customer's Account) | ScopeLock (Our Platform) |
|---|---|---|
| Natural language understanding | Yes | No |
| Requirements interpretation | Yes | No |
| Feature description writing | Yes | No |
| Structured MCP tool invocation | Yes | No |
| Persistent database storage | No | Yes |
| Manual review & editing UI | No | Yes |
| Authoritative `Decimal` total calculations | No | Yes |
| Publishing & link locking | No | Yes |
| Unauthenticated public client approval page | No | Yes |
| Lifecycle status management & immutability | No | Yes |
| Timestamped approval history & metrics | No | Yes |

## 5. Key Features

Implemented in this MVP:

- **Remote MCP Server (`/mcp`)**: Official Python MCP SDK (`mcp` 2.4.1) using stateless Streamable HTTP transport with JSON responses and DNS-rebinding Host/Origin validation.
- **Draft Creation Tool (`create_change_request`)**: Typed Pydantic input validation, strict `Decimal` pricing verification, server-side total calculation, atomic database persistence, and structured URLs returned to Claude. Cannot auto-publish.
- **Authenticated Freelancer Dashboard (`/dashboard/`)**: Built-in Django authentication, live database-aggregated KPIs (`Approved Value`, `Pending Value`, `Draft Requests`, `Approved Requests`), status filtering, search (by client, project, title, or `CR-001` reference), quick publish actions, and copyable approval links.
- **Dynamic Request Editor (`/requests/<id>/edit/`)**: ModelForm + inline formset editor with add/remove line items, live client-side INR formatting, dirty-state tracking, authoritative server-side recalculation, and save-before-publish confirmation modal.
- **Public Client Approval Page (`/approve/<token>/`)**: Unguessable 256-bit URL-safe token link requiring no client login, professional proposal layout, confirmation dialog before recording a decision, `same-origin` referrer policy (keeping CSRF origin validation working while hiding the token from external sites), `no-store` cache control, and immutable terminal states (`Approved` / `Declined`).
- **Lifecycle Enforcement**: Strict backend transition guards (`DRAFT → PENDING → APPROVED | DECLINED`), `select_for_update()` row locking against concurrent decisions, and edit locking once published.
- **In-App Onboarding & Commercial Framing**: Interactive **Connect Claude** modal (dynamic MCP URL, copy button, 9-step guide, sample prompt) and **Pricing** modal clearly labeling **In MVP** vs. **Planned** features.
- **Production Readiness**: WhiteNoise static serving (`CompressedManifestStaticFilesStorage`), Neon PostgreSQL support via `dj-database-url` + `psycopg[binary]`, `/health/` endpoint, non-interactive `setup_demo_user` management command, and `render.yaml` deployment blueprint.

## 6. Product Demonstration

End-to-end acceptance scenario supported by the codebase:

1. Connect `https://<deployed-domain>/mcp` in Claude.ai as a custom connector.
2. Ask Claude to create a change request for **ABC Technologies** (`Website Development`) with **Google Login** (₹3,000), **Razorpay Integration** (₹5,000), and **Admin Dashboard** (₹7,000), adding **7 working days**.
3. Claude invokes `create_change_request`; ScopeLock validates the input, calculates **₹15,000**, saves `CR-001` as a `DRAFT`, and returns the `edit_url`.
4. Sign in to ScopeLock and see `CR-001` (₹15,000, `Draft`) on the dashboard.
5. Open the editor, update **Admin Dashboard** from **₹7,000** to **₹8,000**; the total updates to **₹16,000** dynamically and persists server-side on save.
6. Click **Publish & Copy Link**; status moves to `PENDING`, the record locks from editing, and a secure `/approve/<token>/` URL is generated.
7. Open the approval URL in an incognito window (no login required), verify **₹16,000**, and click **Approve ₹16,000** (confirmed via modal).
8. Refresh the freelancer dashboard to verify `CR-001` is `APPROVED`, **Approved Value** reflects **₹16,000**, and the request remains intact after closing Claude.

## 7. System Architecture

A single Django + Starlette ASGI web service serves both normal web traffic and the remote Streamable HTTP MCP endpoint against the same relational database.

```mermaid
flowchart LR
    C["Claude.ai (User's Account)"] -->|Streamable HTTP POST /mcp| M["Python MCP Server (mcp 2.4.1)"]
    F["Freelancer Browser"] -->|HTTPS /dashboard, /requests/...| V["Django Views & Forms"]
    CL["Client Browser (No Login)"] -->|HTTPS /approve/token/| A["Django Approval View"]

    M -->|sync_to_async| S["Shared Business Services (proposals/services.py)"]
    V --> S
    A --> S

    S --> O["Django ORM (Atomic Transactions)"]
    O --> DB[("SQLite (Local) / Neon PostgreSQL (Prod)")]
```

## 8. Request Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Draft : MCP create_change_request()
    Draft --> Draft : Edit items / prices (owner only)
    Draft --> Pending : Publish & generate secure token
    Pending --> Approved : Client approves via token link
    Pending --> Declined : Client declines via token link
    Approved --> [*]
    Declined --> [*]
```

Business rules enforced in `proposals/services.py`:

- `DRAFT` and `PENDING` requests can be edited by the owner before a client decision (edits to a `PENDING` request preserve the approval link and appear immediately to the client).
- Only `DRAFT` requests can transition to `PENDING`.
- `PENDING` requests can transition once to either `APPROVED` or `DECLINED`.
- `APPROVED` and `DECLINED` requests are permanently locked and immutable through normal application operations.
- Totals are always recomputed server-side from positive `Decimal` line-item prices; client- or Claude-supplied totals are ignored.
- Simultaneous approval/decline requests are guarded by `transaction.atomic()` and `select_for_update()`.

## 9. Technology Stack

| Technology | Version | Purpose |
|---|---|---|
| Python | 3.12.6 | Runtime language |
| Django | 5.2.20 | Web framework, ORM, Forms, Templates, Auth, Messages |
| Official MCP Python SDK (`mcp`) | 2.4.1 | `MCPServer` + stateless Streamable HTTP transport |
| Starlette | 1.11.2 | Top-level ASGI router mounting `/mcp` alongside Django |
| Uvicorn | 0.58.0 | Production ASGI server |
| Pydantic | 2.14.4 | Typed MCP tool argument schema validation |
| WhiteNoise | 6.12.0 | Static asset serving with compression & cache busting |
| `psycopg` + `psycopg-binary` | 3.3.11 | PostgreSQL driver for Neon Free PostgreSQL |
| `dj-database-url` | 3.2.0 | `DATABASE_URL` parsing |
| `python-dotenv` | 1.2.5 | Local `.env` loading |
| HTML5 / CSS3 / Vanilla JS | — | Responsive UI, dynamic line items, modals, clipboard copy |
| SQLite / Neon PostgreSQL | — | Local dev DB / production persistent DB |

No React, Node.js, Redis, Celery, Docker, DRF, payment gateways, or AI provider SDKs are used.

## 10. Project Structure

```text
scopelock/
├── manage.py
├── requirements.txt
├── render.yaml
├── .env.example
├── .gitignore
├── README.md
│
├── config/
│   ├── __init__.py
│   ├── settings.py          # Env-driven Django, DB, WhiteNoise & security config
│   ├── urls.py              # Root URL routing (admin + proposals)
│   ├── asgi.py              # Starlette ASGI composition (/mcp + Django)
│   └── wsgi.py              # Standard Django WSGI module
│
├── proposals/
│   ├── __init__.py
│   ├── apps.py
│   ├── admin.py             # Admin configuration with inline items
│   ├── models.py            # ChangeRequest & ChangeRequestItem models
│   ├── services.py          # Shared validation, Decimal math & lifecycle logic
│   ├── mcp_server.py        # MCPServer, create_change_request tool & security
│   ├── forms.py             # ChangeRequestForm & inline item formset
│   ├── views.py             # Auth, dashboard, editor, publish & public approval
│   ├── urls.py              # Application routes
│   ├── tests.py             # Unit, view, approval & MCP Streamable HTTP tests
│   ├── migrations/
│   │   ├── __init__.py
│   │   └── 0001_initial.py
│   ├── templatetags/
│   │   ├── __init__.py
│   │   └── formatting.py    # INR Indian grouping & days_label filters
│   └── management/
│       ├── __init__.py
│       └── commands/
│           ├── __init__.py
│           └── setup_demo_user.py
│
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── dashboard.html
│   ├── edit_request.html
│   ├── approval.html
│   ├── 404.html
│   ├── 500.html
│   └── partials/
│       ├── claude_modal.html
│       └── pricing_modal.html
│
└── static/
    ├── css/
    │   └── style.css        # Responsive B2B SaaS design system
    └── js/
        └── script.js        # Dynamic items, live INR total, modals & copy helper
```

## 11. Database Design

Two relational models live inside the single `proposals` app, linked to Django's built-in User model:

```mermaid
erDiagram
    AUTH_USER ||--o{ CHANGE_REQUEST : owns
    CHANGE_REQUEST ||--|{ CHANGE_REQUEST_ITEM : contains

    AUTH_USER {
        int id PK
        string username
    }

    CHANGE_REQUEST {
        bigint id PK
        int owner_id FK
        string client_name
        string project_name
        string title
        text description
        string currency
        decimal total_amount
        uint additional_days
        string status
        string public_token UK
        datetime created_at
        datetime updated_at
        datetime published_at
        datetime decided_at
    }

    CHANGE_REQUEST_ITEM {
        bigint id PK
        bigint change_request_id FK
        string name
        text description
        decimal price
        uint display_order
    }
```

Key guarantees:

- All monetary values use `DecimalField(max_digits=12, decimal_places=2)` — never floats.
- Display references (`CR-001`, `CR-002`, …) are generated from the database primary key (`f"CR-{self.pk:03d}"`), eliminating `count + 1` race conditions.
- Database `CheckConstraint`s enforce non-negative totals, valid statuses, and strictly positive item prices.
- `public_token` is unique, nullable until publication, indexed, and generated using `secrets.token_urlsafe(32)`.
- Deleting a `ChangeRequest` cascades cleanly to its `ChangeRequestItem` rows.

## 12. MCP Integration

- **SDK:** Official Python MCP SDK (`mcp` 2.4.1) via `mcp.server.mcpserver.MCPServer`
- **Transport:** Stateless Streamable HTTP (`stateless_http=True`, `json_response=True`) — avoids session loss across Render Free restarts/cold starts while supporting full MCP initialization, tool discovery, and tool execution.
- **Endpoint:** `/mcp` (also routed directly on `/mcp/` with `redirect_slashes=False` to prevent 307 redirects)
- **Authentication (MVP Sandbox):** Anonymous draft creation restricted exclusively to the dedicated demo workspace (`DEMO_USERNAME`). No anonymous lookup/read/edit/delete tools are exposed.
- **Rate Limiting:** Single-instance sliding-window per client IP (`MCP_RATE_LIMIT_MAX_REQUESTS` / `MCP_RATE_LIMIT_WINDOW_SECONDS`) for sandbox abuse protection.
- **Transport Security:** DNS-rebinding protection validates `Host` and `Origin` headers dynamically from `ALLOWED_HOSTS`, `APP_BASE_URL`, `CSRF_TRUSTED_ORIGINS`, and `https://claude.ai`.

### Exposed Tool: `create_change_request`

| Argument | Type | Required | Notes |
|---|---|---|---|
| `client_name` | `string` (1–150 chars) | Yes | Client organization name |
| `project_name` | `string` (1–150 chars) | Yes | Existing project name |
| `title` | `string` (1–200 chars) | Yes | Concise change request title |
| `items` | `array` (1–25 objects) | Yes | Each object has `name`, `description` (optional), and positive `price` in INR |
| `additional_days` | `integer` (0–365) | Yes | Additional working days required |
| `description` | `string` (0–5000 chars) | No | Overall professional summary |
| `currency` | `string` | No | Default `"INR"`; only INR is accepted |

**Example Input:**

```json
{
  "client_name": "ABC Technologies",
  "project_name": "Website Development",
  "title": "Additional Website Features",
  "description": "Additional functionality requested outside the original project scope.",
  "items": [
    {
      "name": "Google Login",
      "description": "Enable authentication using Google accounts.",
      "price": 3000
    },
    {
      "name": "Razorpay Integration",
      "description": "Integrate online payment processing.",
      "price": 5000
    },
    {
      "name": "Admin Dashboard",
      "description": "Develop a dashboard for managing website content.",
      "price": 7000
    }
  ],
  "additional_days": 7,
  "currency": "INR"
}
```

**Example Output:**

```json
{
  "success": true,
  "request_reference": "CR-001",
  "client_name": "ABC Technologies",
  "project_name": "Website Development",
  "title": "Additional Website Features",
  "total_amount": "15000.00",
  "currency": "INR",
  "additional_days": 7,
  "status": "draft",
  "item_count": 3,
  "edit_url": "https://<deployed-domain>/requests/1/edit/",
  "dashboard_url": "https://<deployed-domain>/dashboard/",
  "message": "Draft change request CR-001 saved in ScopeLock with server-calculated total ₹15,000. Open edit_url to review, make manual edits, and publish a client approval link."
}
```

Invalid arguments are rejected by both Pydantic schema validation and `proposals.services` domain validation, returning a structured MCP error (`is_error: true`).

## 13. Local Development Setup

### Windows (PowerShell)

```powershell
git clone <your-repo-url>
cd scopelock

python -m venv venv
.\venv\Scripts\Activate.ps1

pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and set a local DEMO_PASSWORD before running setup_demo_user

python manage.py migrate
python manage.py setup_demo_user
python manage.py collectstatic --noinput

uvicorn config.asgi:application --reload
```

### Linux / macOS

```bash
git clone <your-repo-url>
cd scopelock

python3 -m venv venv
source venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
# Edit .env and set DEMO_PASSWORD

python manage.py migrate
python manage.py setup_demo_user
python manage.py collectstatic --noinput

uvicorn config.asgi:application --reload
```

Open `http://127.0.0.1:8000` in your browser and sign in with your configured `DEMO_USERNAME` / `DEMO_PASSWORD`.

The local MCP endpoint is served at `http://127.0.0.1:8000/mcp`.

## 14. Environment Variables

| Variable Name | Purpose | Required | Safe Example Value |
|---|---|---|---|
| `SECRET_KEY` | Django cryptographic signing key (must be set when `DEBUG=False`) | Yes (prod) | `replace-with-long-random-string` |
| `DEBUG` | Toggle debug mode (`False` in production) | Yes | `False` |
| `ALLOWED_HOSTS` | Comma-separated allowed hostnames (Render auto-appends `RENDER_EXTERNAL_HOSTNAME`) | Yes (prod) | `scopelock.onrender.com` |
| `DATABASE_URL` | PostgreSQL connection string (leave blank locally for SQLite) | Yes (prod) | `postgresql://user:pass@host/db?sslmode=require` |
| `APP_BASE_URL` | Canonical public URL without trailing slash (used in MCP responses & approval links) | Yes (prod) | `https://scopelock.onrender.com` |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated HTTPS origins trusted for CSRF | Yes (prod) | `https://scopelock.onrender.com` |
| `TIME_ZONE` | Display timezone (DB always stores UTC) | No | `Asia/Kolkata` |
| `DEMO_USERNAME` | Dedicated demo workspace account used by `setup_demo_user` & MCP | No | `demo` |
| `DEMO_PASSWORD` | Password for the demo account (never committed or logged) | Yes (for login) | `set-via-env-secret` |
| `MCP_ALLOWED_HOSTS` | Optional override for MCP DNS-rebinding Host allowlist | No | `scopelock.onrender.com` |
| `MCP_ALLOWED_ORIGINS` | Optional override for MCP Origin allowlist | No | `https://scopelock.onrender.com,https://claude.ai` |
| `MCP_RATE_LIMIT_MAX_REQUESTS` | Max anonymous MCP creations per IP per window | No | `30` |
| `MCP_RATE_LIMIT_WINDOW_SECONDS` | Sliding rate-limit window duration in seconds | No | `3600` |
| `SECURE_SSL_REDIRECT` | Redirect HTTP → HTTPS when `DEBUG=False` | No | `True` |
| `SECURE_HSTS_SECONDS` | HSTS max-age when `DEBUG=False` | No | `31536000` |

There are intentionally **no** `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GEMINI_API_KEY` variables.

## 15. Claude Connector Setup

1. Open **Claude.ai** and sign in to your account.
2. Navigate to **Settings**.
3. Open **Connectors**.
4. Select **Add custom connector**.
5. Enter **ScopeLock** as the connector name.
6. Paste your deployed MCP URL: `https://<your-render-service>.onrender.com/mcp`.
7. Leave authentication as none / no auth for the evaluation sandbox.
8. Connect and enable **ScopeLock**.
9. Start a new conversation in Claude.
10. Paste the sample prompt below:

```text
Create a change request in ScopeLock for ABC Technologies. The project is Website Development. Add Google login for ₹3,000, Razorpay integration for ₹5,000 and an admin dashboard for ₹7,000. The additional work requires seven working days. Write professional descriptions for each feature.
```

Official guide: https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp

## 16. Application Routes

### Django Web Routes

| Method | Route | Purpose | Access |
|---|---|---|---|
| `GET` | `/` | Redirects to `/dashboard/` or `/login/` | Public |
| `GET` | `/health/` | JSON liveness check (`{"status": "ok"}`) | Public |
| `GET`, `POST` | `/login/` | Sign in with Django authentication | Public |
| `POST` | `/logout/` | Sign out | Authenticated |
| `GET` | `/dashboard/` | Metrics, table, status filters, search, Claude & Pricing modals | Authenticated |
| `GET`, `POST` | `/requests/<id>/edit/` | Edit draft (or inspect locked request) & save-before-publish | Authenticated (Owner) |
| `POST` | `/requests/<id>/publish/` | Publish a saved draft & generate approval token | Authenticated (Owner) |
| `GET`, `POST` | `/approve/<token>/` | Client proposal view & Approve / Decline action | Public (Token) |
| `GET`, `POST` | `/admin/` | Django admin interface | Staff only |

### MCP Protocol Endpoint

| Method | Route | Purpose | Access |
|---|---|---|---|
| `POST` | `/mcp` (and `/mcp/`) | Streamable HTTP JSON-RPC (`initialize`, `tools/list`, `tools/call`) | Public Sandbox (rate-limited, DNS-rebinding protected) |
| `GET` | `/mcp` (and `/mcp/`) | Returns `405 Method Not Allowed` (stateless mode; no redirect) | Public |

## 17. Testing

### Commands Run

```powershell
.\venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\venv\Scripts\python.exe manage.py test --verbosity=2
.\venv\Scripts\python.exe manage.py collectstatic --noinput
.\venv\Scripts\python.exe manage.py check --deploy   # with DEBUG=False and prod env vars
```

### Verified Local Results

- **`manage.py makemigrations --check --dry-run`:** `No changes detected`
- **`manage.py test --verbosity=2`:** `Ran 23 tests in 32.241s — OK`
  - Model & service tests (valid creation, Decimal precision, rejection of negative/zero/NaN/infinite/over-cap/3-decimal prices, empty items, invalid days/currency, unique PK-based references, transaction rollback, INR grouping)
  - Dashboard & editor tests (unauthenticated redirects, real DB metrics, status/search filters, cross-owner isolation returning 404, price edit + item add/remove with server-side recalculation ignoring tampered totals, save-before-publish locking)
  - Public approval tests (invalid and unpublished draft tokens return 404 without leaking data, anonymous approve flow with `Referrer-Policy: no-referrer`, duplicate/conflicting decision prevention, decline flow, dashboard metric sync)
  - MCP Streamable HTTP tests (official `streamable_http_client` + `ClientSession`: `initialize`, `tools/list`, `tools/call` persisting to Django DB and appearing on dashboard, invalid negative price rejected with `is_error=True`, `405` without redirect on `GET /mcp` and `GET /mcp/`, `421` on disallowed `Host` header)
  - Utility tests (`/health/` endpoint and `setup_demo_user` management command)
- **`manage.py collectstatic --noinput`:** `129 static files copied to 'staticfiles', 387 post-processed` (WhiteNoise `CompressedManifestStaticFilesStorage`)
- **`manage.py check --deploy` (simulated prod env):** `System check identified no issues (0 silenced).`
- **Live TCP `uvicorn config.asgi:application --port 8099` smoke test:**
  - `GET /health/` → `200 {"status": "ok"}`
  - `GET /login/` → `200`
  - `GET /static/css/style.css` → `200`
  - Official Python MCP client over HTTP (`http://127.0.0.1:8099/mcp`) initialized `ScopeLock`, discovered `create_change_request`, executed a 3-item request totaling `15000.00` INR, verified persistence directly in SQLite (`CR-001 15000.00 3 draft`), and cleaned up the temporary record.
- **AI-free source audit:** Scanned `config/`, `proposals/`, `templates/`, and `static/` — zero matches for AI API keys or AI SDK imports.

### Manual End-to-End Acceptance Checklist (After Deployment)

- [ ] Connect deployed `https://<domain>/mcp` in Claude.ai
- [ ] Run the ABC Technologies prompt in Claude
- [ ] Confirm `CR-001` appears on `/dashboard/` with total ₹15,000
- [ ] Edit Admin Dashboard from ₹7,000 → ₹8,000 and verify ₹16,000 persists after refresh
- [ ] Publish and copy the `/approve/<token>/` link
- [ ] Open the link in an incognito window (no login), verify ₹16,000, and approve
- [ ] Refresh the dashboard to confirm `APPROVED` status and ₹16,000 in **Approved Value**
- [ ] Confirm editing is blocked and closing Claude does not affect the live record

## 18. Deployment

Prepared for **zero-cost deployment** using **GitHub + Render Free Web Service + Neon Free PostgreSQL** (one single web service hosts both Django and `/mcp`).

### Step 1: Create Neon Free PostgreSQL Database

1. Sign in to https://neon.tech and create a free project & database.
2. Copy the PostgreSQL connection string (it includes `?sslmode=require`).

### Step 2: Push Repository to GitHub

1. Initialize Git (if not already initialized), confirm `.env` and `db.sqlite3` are ignored by `.gitignore`, and push to GitHub.

### Step 3: Deploy on Render

Using the included `render.yaml` Blueprint (or manually configuring the **ScopeLock** Web Service):

- **Service Name:** `ScopeLock` (expected Render URL: `https://scopelock.onrender.com`, MCP URL: `https://scopelock.onrender.com/mcp` — always verify the exact URL shown in Render)
- **Runtime:** Python `3.12.6` (pinned via both `.python-version` and `PYTHON_VERSION` — required because `rpds-py==2026.12.2` needs Python `>=3.12`)
- **Root Directory:** *(leave blank — repo root)*
- **Plan:** Free
- **Build Command:**
  ```bash
  bash build.sh
  ```
  (`build.sh` uses Linux LF line endings, `set -o errexit`, and runs `python -m pip install -r requirements.txt`, `collectstatic --noinput`, `migrate --noinput`, and `ensure_demo_user`.)
- **Start Command:**
  ```bash
  uvicorn config.asgi:application --host 0.0.0.0 --port $PORT
  ```
- **Health Check Path:** `/health/`
- **Environment Variables:** set `DEBUG=False`, a strong random `SECRET_KEY`, `DATABASE_URL` (Neon URL), `APP_BASE_URL` (`https://<your-render-hostname>`), `ALLOWED_HOSTS` (`<your-render-hostname>`), `CSRF_TRUSTED_ORIGINS` (`https://<your-render-hostname>`), `DEMO_USERNAME`, `DEMO_PASSWORD`, and `PYTHON_VERSION=3.12.6`.

### Linux Compatibility & Common Deployment Troubleshooting

- **`No matching distribution found for pywin32==312`**: `requirements.txt` now guards Windows-only packages with `; sys_platform == "win32"` (`pywin32==312` and `colorama==0.4.6`) so local Windows installs keep working while Linux builds skip them cleanly. Do not overwrite `requirements.txt` with an unfiltered `pip freeze`.
- **`rpds-py` / Python version mismatch**: Ensure Render uses Python **`3.12.6`** (configured via `.python-version` and `PYTHON_VERSION`).
- **`ImproperlyConfigured: DATABASE_URL environment variable must be set`**: Production mode (`DEBUG=False` or `RENDER=true`) intentionally refuses to fall back to ephemeral SQLite. Paste your Neon PostgreSQL connection string into `DATABASE_URL` on Render (`sslmode=require` is preserved and enforced automatically).
- **Build script fails with `\r` error**: `build.sh` must use LF line endings (not Windows CRLF).
- **`DEMO_PASSWORD is not set` / `DEMO_USERNAME is not set` build error**: `build.sh` runs `python manage.py ensure_demo_user`, which fails fast if either variable is missing and never logs passwords. Set both in Render's Environment tab and trigger a redeploy.
- **WhiteNoise / static files 404**: Confirm `DEBUG=False` and `build.sh` runs `python manage.py collectstatic --noinput`.
- **MCP `421 Misdirected Request`**: Verify `ALLOWED_HOSTS` (or `RENDER_EXTERNAL_HOSTNAME`) matches the exact Render domain serving `/mcp`.

### Step 4: Verify Production Deployment

- Visit `https://<your-render-hostname>/health/` → expect `{"status": "ok"}`.
- Visit `https://<your-render-hostname>/login/` → confirm styled login page loads via WhiteNoise.
- Connect `https://<your-render-hostname>/mcp` in Claude.ai and run the acceptance scenario.

> **Cold-start note:** Render Free services spin down after inactivity. The first request after sleep can take ~30–60 seconds to wake up. Warm the URL before a live pitch or evaluator test.

## 19. Business Model

ScopeLock is designed as a subscription B2B SaaS product. Billing, checkout, and quota enforcement are **intentionally excluded** from this MVP.

### Proposed Pricing Tiers

| Plan | Monthly Price | Included in Current MVP | Planned Commercial Features |
|---|---|---|---|
| **Free** | ₹0 / month | Claude MCP integration, public approval links, 1 user | 3 requests/month cap, basic history export |
| **Freelancer** | ₹299 / month | Claude MCP integration, public approval links, 1 user | 50 requests/month, full history, custom branding, PDF exports |
| **Agency** | ₹999 / month | Claude MCP integration, public approval links | 250 requests/month, custom branding, PDF exports, up to 5 users |

### Go-To-Market (First 100 Customers)

- Direct outreach in Indian freelancer communities (Indie Hackers, Reddit, LinkedIn, Discord/WhatsApp dev & design groups)
- Founder-led demo video showing WhatsApp scope-creep message → Claude → approved ₹16,000 link in under 2 minutes
- Free tier viral loop: every client approval link carries discreet `"Powered by ScopeLock"` branding

### Operating Cost Assumptions & Projections

> **Disclaimer:** These figures are planning assumptions and projections, not verified customers or realized revenue.

| Metric | Value / Assumption |
|---|---|
| AI inference cost to ScopeLock | ₹0 |
| Initial hosting & DB cost (demo/MVP) | ₹0 within Render + Neon free tiers |
| Illustrative infra budget @ 100 paying customers | ₹1,000 / month |
| Estimated infra cost per paying customer | ₹10 / month |
| Year 1 target customers | 500 paying customers |
| Year 1 assumed average monthly revenue / customer | ₹350 |
| Year 1 target MRR | ₹1,75,000 |
| Year 3 target customers | 5,000 paying customers |
| Year 3 assumed average monthly revenue / customer | ₹450 |
| Year 3 target MRR | ₹22,50,000 |

## 20. AI Cost Architecture

- Customers bring their own **Claude** account; Anthropic bills the customer directly.
- ScopeLock performs **zero** LLM inference, embeddings, or generative API calls.
- No AI provider keys (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`) exist anywhere in the codebase or environment configuration.
- MCP is used strictly as a deterministic structured-input bridge into Django's business logic.
- Hosting costs scale purely with lightweight web requests and small relational database rows.

## 21. Security Considerations

Implemented controls:

- Django built-in authentication protects `/dashboard/`, `/requests/<id>/edit/`, and `/requests/<id>/publish/`.
- Strict ownership checks (`owner=request.user`) return `404` for unauthorized IDs.
- Public approval links use 256-bit `secrets.token_urlsafe(32)` tokens — never sequential IDs.
- Approval responses send `Referrer-Policy: same-origin` and `Cache-Control: no-store`.
- All state-changing actions use CSRF-protected `POST` requests.
- Django auto-escaping protects against XSS; ORM parameterized queries protect against SQL injection.
- Authoritative server-side `Decimal` validation and recalculation ignore manipulated client totals.
- Production mode (`DEBUG=False`) enforces `SECRET_KEY`, `SECURE_SSL_REDIRECT`, secure cookies, HSTS, `X_FRAME_OPTIONS = "DENY"`, and `SECURE_CONTENT_TYPE_NOSNIFF`.
- MCP transport enables DNS-rebinding `Host` and `Origin` validation.

Evaluation sandbox limitation:

- Because this MVP uses unauthenticated remote MCP creation for frictionless evaluator testing, anonymous `create_change_request` calls write only to the single dedicated demo workspace (`DEMO_USERNAME`), with bounded sizes, no read/list/edit/delete exposure, and best-effort in-memory per-IP rate limiting. Production multi-tenant deployments must add OAuth 2.1 authentication on `/mcp`.

## 22. Current Limitations

- **Single demo workspace:** Not a multi-tenant commercial signup system yet; MCP writes exclusively to `DEMO_USERNAME`.
- **No MCP OAuth yet:** Uses an unauthenticated sandbox connector for assignment evaluation.
- **Currency:** INR only in this MVP (`currency` column exists for future expansion).
- **No payments/notifications/PDFs:** Approved value tracks approved scope, not collected payments.
- **Single-instance rate limiter:** In-memory sliding window resets on restart and does not coordinate across multiple workers.
- **Free hosting cold starts:** Render Free sleeps when idle.
- **External verification pending:** Deployment to Render + Neon and live testing from Claude.ai require external account credentials and have not yet been executed from this local workspace.

## 23. Future Roadmap

- Multi-tenant workspaces with user registration and team invitations
- OAuth-based per-user MCP authentication
- PDF proposal & approval certificate exports
- Custom agency branding on public approval pages
- Email and WhatsApp status notifications
- Payment links (e.g., Razorpay/Stripe) upon client approval
- International currency support
- Detailed audit trail and revision history
- Subscription billing and plan quota enforcement

## 24. Author

**Reddy Naresh**  
GitHub: https://github.com/iamnaresh06

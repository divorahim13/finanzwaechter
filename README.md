# FinanzWächter v1.0

[![CI](https://github.com/divorahim13/finanzwaechter/actions/workflows/ci.yml/badge.svg)](https://github.com/divorahim13/finanzwaechter/actions/workflows/ci.yml)

**FinanzWächter** is a bilingual (`DE` / `EN`) full-stack financial transaction reconciliation workbench built with **Python 3.12**, **Django 5.2 LTS**, **Django REST Framework**, **Pandas**, **PostgreSQL 16**, and self-hosted **Bootstrap 5.3**. It reconciles synthetic German bank statements (`Bank-DE.csv`) against general ledger exports (`Hauptbuch-DE.csv`) using exact signed 64-bit integer cent arithmetic (zero IEEE-754 floats) and enforces four-eyes human review workflows (`Vier-Augen-Prinzip`).

> **Scope & Honesty Note:** All included datasets are 100% synthetic (`Mainblick Demo / DEMO-01`, `07.12.–11.12.2026`). This repository completes Milestones **M1–M4** locally and on remote **GitHub Actions CI (Ubuntu + PostgreSQL 16)**, including `Dockerfile` packaging, `AT17`, `AT19`, and `AT20` verification. Public hosting deployment (`AT18`), desktop Excel/LibreOffice spreadsheet re-import verification, and 5-user usability testing are intentionally deferred pending hosting selection.

---

## Core Architecture & Engineering Highlights

- **Exact Integer-Cent DE-1 Validator (`apps/imports/validator.py`):** Parses strict semicolon-delimited German CSVs (`DD.MM.YYYY`, `1.234,56`, `EUR`, max 5 MiB / 10,000 rows, max 31-day window) directly into signed 64-bit integer cents without floating-point conversion. Rejects malformed files atomically before persistence and requires explicit consent for exact duplicates.
- **Pure Pandas FW-1 Engine (`apps/reconciliation/engine.py`):** Groups bank and ledger transactions separately by normalized reference before executing `pd.merge(..., how="outer", validate="one_to_one")` so multi-row references (e.g., `FFM-1006`: 1 bank row vs. 2 ledger rows) are never double-counted. Verifies mandatory arithmetic and row-membership controls before returning results (`1.696,00 €` bank, `1.700,50 €` ledger, `−4,50 €` net delta, `164,50 €` absolute delta across 7 cases).
- **Four-Eyes Human Review & Audit Trail (`apps/reviews/services.py`):** Enforces `OPEN → IN_REVIEW → CLOSED → IN_REVIEW` with separation of duties (case opener cannot close their own case), PostgreSQL row locking (`select_for_update()`), `409 Conflict` optimistic locking that preserves unsaved drafts, 24-hour idempotency keys, and append-only `ReviewEvent` history.
- **Strict 11-Column F04 CSV Export (`apps/reporting/export.py`):** Exports controlled server columns only (`DE-1` `;` and `EN-1` `,`), excluding all free-text notes, filenames, and actor names to prevent spreadsheet formula injection (`=CMD`, `=HYPERLINK`) while preserving full unpaginated filter and sort parity.
- **Scoped REST API v1 & Self-Hosted Swagger UI (`apps/api/`):** Full `/api/v1/` contract with uniform safe error envelopes (`{code, message, trace_id}`), DRF rate throttling (`429`), audience-scoped OpenAPI (`/api/schema/` strips staff paths and component schemas for anonymous visitors), self-hosted Swagger UI (`/api/docs/`), and live progressive-enhancement desktop detail fetch with `textContent` rendering and zero-JS fallback.
- **Security & Accessibility Hardening:** Strict CSP (`default-src 'self'`, zero `unsafe-inline`, zero external CDNs), `X-Frame-Options: DENY`, `HttpOnly` / `SameSite=Lax` / `Secure` cookies, POST-only logout, parameterized ORM queries with sort allowlists, sanitized 8-control public evidence register (`/nachweise/`, `F01–F08`), and **0 WCAG 2.2 AA Axe-core violations** across all views.
- **Production Operations Ready (`Dockerfile`, `scripts/start_prod.sh`, `apps/web/ops_views.py`):** Non-root Python 3.12 container, WhiteNoise `CompressedManifestStaticFilesStorage`, separate `/healthz/` (liveness, no DB) and `/readyz/` (PostgreSQL + baseline check, `503` on failure), `DATABASE_URL` support (direct & Neon `-pooler`), and `manage.py cleanup_expired`.

---

## Verified Milestone 4 Evidence (`AT17`, `AT19`, `AT20`)

| Check | Scope & Method | Measured Result | Status |
|---|---|---|---|
| **AT17 — Remote CI** | GitHub Actions (`ubuntu-latest` + `postgres:16`) — Ruff, mypy, migrations, 39 pytest tests, Bandit, pip-audit, `check --deploy`, WhiteNoise `collectstatic` | Run [`#49376543174`](https://github.com/divorahim13/finanzwaechter/actions/runs/49376543174) — **15/15 steps passed in 40s** (0 warnings, 0 CVEs, 0 Bandit Medium/High) | Verified |
| **AT19 — 1,000 rows/side** | 5 trials on PostgreSQL 16 (2,000 input rows → 1,050 cases) | Validation median **21.2 ms**, Pandas **14.6 ms**, full E2E median **329 ms** (worst **359 ms**), 22 queries, peak RSS **146 MiB** | Passed (`≤ 10s`) |
| **AT19 — 10,000 rows/side** | 5 trials on PostgreSQL 16 (20,000 input rows → 10,500 cases) | Validation median **404.7 ms**, Pandas **156.6 ms**, full E2E median **6.73 s** (worst **6.89 s**), 45 queries, peak RSS **159 MiB** | Passed (`≤ 10s`) |
| **AT19 — Warm Demo p95** | Playwright Chromium, 30 warm navigations to `/?demo=1` (local) | Min **25.8 ms**, median **30.4 ms**, **p95 (29th) 33.3 ms**, max **36.5 ms** (0 console / network errors) | Passed (`≤ 3s`) |
| **AT19 — Rate Limit 429** | Automated DRF `AnonRateThrottle` burst + recovery (`test_m4_01_ops.py`) | Uniform `429 RATE_LIMIT_EXCEEDED` + `Retry-After` header + clean recovery to `200` | Passed |
| **AT20 — Backup & Restore** | Real PostgreSQL 16 `pg_dump` → isolated `createdb` + `psql` restore | **559 ms total** (148 ms dump + 411 ms restore); 25 tables, 238 constraints, baseline totals (`169600`/`170050`/`-450`/`16450`) exact match | Passed (`≤ 60m`) |
| **AT18 — Public TLS / Live** | External production host verification | Deferred by project owner until public hosting is enabled (Neon PostgreSQL 16 Frankfurt ready) | Deferred |
| **Manual Checks** | Desktop Excel/LibreOffice CSV open check & 5-user usability test | Not yet executed manually | Open |

---

## Local Quickstart (PostgreSQL 16 + `uv`)

1. **Start local PostgreSQL 16** (port `55433`, DB `finanzwaechter`, user `fw_dev`):
   ```powershell
   .\scripts\pg_local.ps1 -Action start
   ```
2. **Install locked Python 3.12 dependencies:**
   ```powershell
   uv sync --frozen --python 3.12
   ```
3. **Run migrations and compute the synthetic baseline (`Mainblick Demo`):**
   ```powershell
   uv run python manage.py migrate --noinput
   uv run python manage.py seed_demo
   ```
4. **Start the local server** and open `http://127.0.0.1:8010/?demo=1`:
   ```powershell
   uv run python manage.py runserver 127.0.0.1:8010
   ```
5. **Run the full quality, test, security, and production-readiness gate:**
   ```powershell
   uv run ruff check .
   uv run ruff format --check .
   uv run mypy apps config
   uv run python manage.py makemigrations --check --dry-run --settings=config.settings.test
   uv run pytest -v
   uv run bandit -r apps config -ll
   uv run pip-audit
   ```

## Container Deployment (`Dockerfile`)

The repository includes a production non-root `Dockerfile` and `scripts/start_prod.sh` (`migrate --noinput`, `seed_demo`, `gunicorn`). Required production environment variables:

- `DJANGO_SETTINGS_MODULE=config.settings.production`
- `DJANGO_SECRET_KEY` (strong random 50+ char secret)
- `DATABASE_URL` (`postgresql://user:pass@host:5432/dbname?sslmode=require`)
- `DJANGO_ALLOWED_HOSTS` (comma-separated public hostnames + healthcheck host if required)
- `DJANGO_CSRF_TRUSTED_ORIGINS` (comma-separated `https://...` origins)
- `DJANGO_SECURE_HSTS_SECONDS` (`3600` initial canary, `31536000` steady-state)

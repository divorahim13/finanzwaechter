# FinanzWächter v1.0

[![CI](https://github.com/divorahim13/finanzwaechter/actions/workflows/ci.yml/badge.svg)](https://github.com/divorahim13/finanzwaechter/actions/workflows/ci.yml)

**FinanzWächter** is a bilingual (`DE` / `EN`) full-stack financial transaction reconciliation workbench built with **Python 3.12**, **Django 5.2 LTS**, **Django REST Framework**, **Pandas**, **PostgreSQL 16**, and self-hosted **Bootstrap 5.3** in an institutional dark hairline UI (**Meridian theme**) with self-hosted `Inter` and `JetBrains Mono` typography. It reconciles synthetic German bank statements (`Bank-DE.csv`) against general ledger exports (`Hauptbuch-DE.csv`) using exact signed 64-bit integer cent arithmetic (zero IEEE-754 floats) and enforces four-eyes human review workflows (`Vier-Augen-Prinzip`).

### Live Production Demo (Synthetic Data Only · Zero Login Required)
- **Interactive Demo (`DE` / `EN`):** https://finanzwaechter-production.up.railway.app/?demo=1
- **Public Security Evidence Register (`Nachweise`, F01–F08):** https://finanzwaechter-production.up.railway.app/nachweise/
- **Scoped OpenAPI / Self-Hosted Swagger UI (`/api/docs/`):** https://finanzwaechter-production.up.railway.app/api/docs/
- **Operational Probes:** [`/healthz/`](https://finanzwaechter-production.up.railway.app/healthz/) · [`/readyz/`](https://finanzwaechter-production.up.railway.app/readyz/)

> **Scope & Honesty Note:** All live datasets are 100% synthetic (`Mainblick Demo / DEMO-01`, `07.12.–11.12.2026`). Hosted at €0 extra cost on **Railway Free Plan** (Docker) + **Neon PostgreSQL 16 (AWS Frankfurt `eu-central-1`)**. Items transparently remaining open: Cloudflare Edge WAF / custom domain (unavailable on Railway Free Plan), LibreOffice Calc desktop check (Microsoft Excel 16.0 verified on `DE-1`), and 5-person usability test (`AT16` manual).

---

## Live UI Preview (`DE` / `EN` · Zero CDN)

| Desktop (`1440px`) — `Buchungsabgleich` & Diverging Chart | Mobile (`390px`) — Responsive `EN` Queue |
|---|---|
| ![Buchungsabgleich Desktop DE](docs/screenshots/abgleich-desktop-de.png) | ![Buchungsabgleich Mobile EN](docs/screenshots/abgleich-mobile-en.png) |

---

## Core Architecture & Engineering Highlights

- **Exact Integer-Cent DE-1 Validator (`apps/imports/validator.py`):** Parses strict semicolon-delimited German CSVs (`DD.MM.YYYY`, `1.234,56`, `EUR`, max 5 MiB / 10,000 rows, max 31-day window) directly into signed 64-bit integer cents without floating-point conversion. Rejects malformed files atomically before persistence and requires explicit consent for exact duplicates.
- **Pure Pandas FW-1 Engine (`apps/reconciliation/engine.py`):** Groups bank and ledger transactions separately by normalized reference before executing `pd.merge(..., how="outer", validate="one_to_one")` so multi-row references (e.g., `FFM-1006`: 2 bank rows `B-005`/`B-006` vs. 1 ledger row `H-005`) are never double-counted. Verifies mandatory arithmetic and row-membership controls (`1.696,00 €` bank, `1.700,50 €` ledger, `−4,50 €` net delta, `164,50 €` absolute delta across 7 cases).
- **Four-Eyes Human Review & Audit Trail (`apps/reviews/services.py`):** Enforces `OPEN → IN_REVIEW → CLOSED → IN_REVIEW` with separation of duties (case opener cannot close their own case), PostgreSQL row locking (`select_for_update()`), `409 Conflict` optimistic locking that preserves unsaved drafts, 24-hour idempotency keys, and append-only `ReviewEvent` history.
- **Strict 11-Column F04 CSV Export (`apps/reporting/export.py`):** Exports controlled server columns only (`DE-1` `;` and `EN-1` `,`), excluding all free-text notes, filenames, and actor names to prevent spreadsheet formula injection (`=CMD`, `=HYPERLINK`) while preserving unpaginated filter and sort parity. Verified in desktop **Microsoft Excel 16.0** (`DE-1`: 6 rows × 11 columns, `HAS_FORMULA=False`).
- **Scoped REST API v1 & Self-Hosted Swagger UI (`apps/api/`):** Full `/api/v1/` contract with uniform safe error envelopes (`{code, message, trace_id}`), DRF rate throttling (`429`), audience-scoped OpenAPI (`/api/schema/` strips staff paths and component schemas for anonymous visitors), self-hosted Swagger UI (`/api/docs/`), and live progressive-enhancement desktop detail fetch with `textContent` rendering and zero-JS fallback.
- **Security & Accessibility Hardening:** Forced HTTP→HTTPS `301`, HSTS, strict CSP (`default-src 'self'`, zero `unsafe-inline`, zero external CDNs), `X-Frame-Options: DENY`, `Secure`/`HttpOnly`/`SameSite=Lax` cookies, POST-only logout, parameterized ORM queries with sort allowlists, sanitized 8-control public evidence register (`/nachweise/`), and **0 WCAG 2.2 AA Axe-core violations** across all first-party application views.

---

## Verified Milestone 4 Evidence (`AT17`, `AT18`, `AT19`, `AT20`)

| Check | Scope & Method | Measured Result | Status |
|---|---|---|---|
| **AT17 — Remote CI** | GitHub Actions (`ubuntu-latest` + `postgres:16`) — Ruff, mypy, migrations, 39 pytest tests, Bandit, pip-audit, `check --deploy`, WhiteNoise `collectstatic` | Run [`#49440478371`](https://github.com/divorahim13/finanzwaechter/actions/runs/49440478371) — **15/15 steps passed in 41s** (0 warnings, 0 CVEs, 0 Bandit Medium/High) | Verified |
| **AT18 — Live Production** | Clean browser Playwright + HTTP header audit on `https://finanzwaechter-production.up.railway.app` | HTTP→HTTPS `301`, HSTS, strict CSP, `Secure`/`HttpOnly` cookies, `/healthz/` & `/readyz/` `200`, live DRF `FFM-1006` fetch `200` + diverging bar sync, 11-col F04 CSV `200`, 0 console/network/CDN errors, **0 WCAG 2.2 AA violations** across all 8 first-party views (desktop & 390px mobile) | Verified |
| **AT12 — Excel Desktop Check** | Opened live `DE-1` (`;`) & `EN-1` (`,`) F04 CSV exports in desktop **Microsoft Excel 16.0** | `DE-1`: **6 rows × 11 columns**, `HAS_FORMULA=False` (`FFM-1003` & `FFM-1006` exact); LibreOffice Calc still open | Partially Verified |
| **AT19 — Live Warm p95** | Playwright Chromium, **30 warm navigations** to live `/?demo=1` over public internet | Min **1.10 s**, median **1.13 s**, **p95 (29th) 2.05 s**, max **2.13 s** (0 errors) | Passed (`≤ 3s`) |
| **AT19 — Local Warm p95** | Playwright Chromium, **30 warm navigations** to `http://127.0.0.1:8010/?demo=1` | Min **25.8 ms**, median **30.4 ms**, **p95 (29th) 33.3 ms**, max **36.5 ms** | Passed (`≤ 3s`) |
| **AT19 — 1,000 rows/side** | 5 trials on PostgreSQL 16 (2,000 input rows → 1,050 cases) | Validation median **21.2 ms**, Pandas **14.6 ms**, full E2E median **329 ms** (worst **359 ms**), 22 queries, peak RSS **146 MiB** | Passed (`≤ 10s`) |
| **AT19 — 10,000 rows/side** | 5 trials on PostgreSQL 16 (20,000 input rows → 10,500 cases) | Validation median **404.7 ms**, Pandas **156.6 ms**, full E2E median **6.73 s** (worst **6.89 s**), 45 queries, peak RSS **159 MiB** | Passed (`≤ 10s`) |
| **AT19 — Rate Limit 429** | Automated DRF `AnonRateThrottle` burst + recovery (`test_m4_01_ops.py`) | Uniform `429 RATE_LIMIT_EXCEEDED` + `Retry-After` header + clean recovery to `200` | Passed |
| **AT20 — Backup & Restore** | Real PostgreSQL 16 `pg_dump` → isolated `createdb` + `psql` restore | **559 ms total** (148 ms dump + 411 ms restore); 25 tables, 238 constraints, baseline totals (`169600`/`170050`/`-450`/`16450`) exact match | Passed (`≤ 60m`) |
| **Manual Checks** | LibreOffice Calc open check & 5-user usability test (`AT16`) | Not yet executed manually | Open |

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

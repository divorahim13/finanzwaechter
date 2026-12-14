# FinanzWächter (M1–M3 · Local Complete)

Bilingual (`DE` / `EN`) Django 5.2 LTS + Django REST Framework + Bootstrap 5.3 + Pandas + PostgreSQL 16 reconciliation workbench built strictly to the `FinanzWächter PM v1.0` specification (`FW-1` / `DE-1` / `F04`).

## Scope Implemented Through Milestone 3

- **M1-01..03 (Foundation, Pandas FW-1 Engine, Local Demo UI):** Python 3.12 (`uv.lock`), Django 5.2.20 LTS, PostgreSQL 16.13 schema with signed 64-bit cents & DB constraints, DE-1 CSV validator, pure Pandas FW-1 engine with separate per-side grouping before 1:1 outer merge, strict CSP middleware, and Bootstrap 5.3.3 `DE`/`EN` demo UI (`/?demo=1`).
- **M2-01..03 (Staff Imports, Four-Eyes Human Review, F04 Export & Run Details):** Scoped staff Analyst upload (`/importe/`), 30-min private preview & idempotent confirm, versioned `Review` + append-only `ReviewEvent` with four-eyes SoD & `409` optimistic locking, isolated visitor demo sandbox + reset, strict 11-column `F04` CSV export (`DE-1` `;` & `EN-1` `,`), and Layar D `Ergebnisdetails` clickable bar chart.
- **M3-01 (DRF v1 API, Scoped OpenAPI & Live JS Detail Fetch):** Complete `/api/v1/` contract (`runs`, `cases`, `events`, `export`, `imports`, `confirm`, `reviews`, `demo/reviews`, `demo/reset`) with uniform safe error envelopes (`trace_id`), public vs staff scoped OpenAPI schema (`/api/schema/`), self-hosted Swagger UI (`/api/docs/`, zero CDN), Layar F API Guide (`/api/`), and live desktop detail panel fetching real DRF JSON with safe `textContent` rendering and full no-JS fallback.
- **M3-02 (Public Security Evidence Register `Nachweise`):** Sanitized 8-control register (`/nachweise/`, `F01–F08`) separating proactive verification exercises (`F04`) from observed before/after CVE remediation (`F07`), blocking private findings (`is_public=False`) from public rendering.
- **M3-03 (Bilingual DE/EN Polish, Error States & WCAG 2.2 AA):** Full key parity across all 6 screens, session-expired login notice, open-redirect protection, unsaved-draft guard, safe 403/404/500 templates, and reduced-motion / keyboard / 200%-zoom responsiveness.

## Remaining Scope for Milestone 4

- Staging environment, remote GitHub Actions CI run, p95 / 10,000-row performance benchmarks (`AT19`), backup/recovery drill (`AT20`), manual desktop Excel/LibreOffice CSV check, 5-user usability test, and conditional public publication after Divo's approval.

## Local Setup & Verification

1. Start local PostgreSQL 16 on `127.0.0.1:55433`:
   ```powershell
   .\scripts\pg_local.ps1 -Action start
   ```
2. Install locked Python 3.12 dependencies:
   ```powershell
   uv sync --frozen --python 3.12
   ```
3. Run migrations and compute the synthetic baseline (`Mainblick Demo` / `DEMO-01` / `07.12.–11.12.2026`):
   ```powershell
   uv run python manage.py migrate --noinput
   uv run python manage.py seed_demo
   ```
4. Start the local server and open `http://127.0.0.1:8010/?demo=1`:
   ```powershell
   uv run python manage.py runserver 127.0.0.1:8010
   ```
5. Run the full quality, test, and security verification suite:
   ```powershell
   uv run ruff check .
   uv run ruff format --check .
   uv run mypy apps config
   uv run pytest -v
   uv run bandit -r apps config -ll
   uv run pip-audit
   ```

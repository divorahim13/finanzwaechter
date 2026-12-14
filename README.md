# FinanzWächter (M1 · Local Slice)

Bilingual (`DE` / `EN`) Django 5.2 LTS + Bootstrap 5.3 + Pandas + PostgreSQL 16 reconciliation workbench built strictly to the `FinanzWächter PM v1.0` specification (`FW-1` / `DE-1`).

## Scope Implemented in Milestone 1

- **M1-01 (Foundation & CI):** Python 3.12 (`uv.lock`), Django 5.2 LTS, real PostgreSQL 16 schema with `BigIntegerField` signed 64-bit cents, `PROTECT` foreign keys, unique/check constraints, composite indexes, deny-by-default organization RBAC (`apps.accounts`), strict self-hosted CSP middleware, and GitHub Actions CI (`.github/workflows/ci.yml`).
- **M1-02 (DE-1 Validation & Pandas FW-1 Engine):** Strict German CSV validator (`apps.imports.validator`), zero-float cent parsing, pure duplicate vs `source_id` conflict separation, separate per-side grouping before `pd.merge(..., validate="one_to_one")` (`apps.reconciliation.engine`), arithmetic & row-membership controls, atomic PostgreSQL persistence (`apps.reconciliation.services`), and `manage.py seed_demo`.
- **M1-03 (Bootstrap 5.3 Local Demo UI):** Self-hosted Bootstrap 5.3.3 (`/?demo=1`, no login required), KPI strip + `FW-1` cent control proof, tabs (`Zu prüfen` / `Alle`), reason filter, reference search, sorting, desktop 62/38 split, mobile standalone detail with back-link state & focus restoration, full `DE`/`EN` formatting, and complete operation with JavaScript disabled.

## Explicitly Deferred Beyond M1

- Staff CSV upload UI & preview confirmation (`M2-01`)
- Human review transitions (`OPEN -> IN_REVIEW -> CLOSED -> IN_REVIEW`), optimistic locking & demo sandbox actions (`M2-02`)
- Filtered CSV export (`M2-03`)
- Django REST Framework endpoints & OpenAPI/Swagger UI (`M3-01`)
- Security evidence register page & F04 regression verification (`M3-02`)
- Staging, production deployment, and public publication (`M4`)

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

# FinanzWächter (M1 + M2 · Local Slice)

Bilingual (`DE` / `EN`) Django 5.2 LTS + Bootstrap 5.3 + Pandas + PostgreSQL 16 reconciliation workbench built strictly to the `FinanzWächter PM v1.0` specification (`FW-1` / `DE-1` / `F04`).

## Scope Implemented Through Milestone 2

- **M1-01..03 (Foundation, Pandas FW-1 Engine, Local Demo UI):** Python 3.12 (`uv.lock`), Django 5.2.20 LTS, PostgreSQL 16.13 schema with signed 64-bit cents & DB constraints, DE-1 CSV validator, pure Pandas FW-1 engine with separate per-side grouping before 1:1 outer merge, strict CSP middleware, and Bootstrap 5.3.3 `DE`/`EN` demo UI (`/?demo=1`).
- **M2-01 (Staff CSV Import, Preview & Idempotent Confirm):** Scoped staff Analyst upload (`/importe/`), 30-minute private preview (`/importe/<id>/preview/`), raw file discard after validation, explicit duplicate approval, idempotency keys (`IdempotencyRecord`, 24h), concurrency protection (`409`), expiration (`410`), and sample CSV downloads (`/importe/samples/<name>`).
- **M2-02 (Four-Eyes Human Review, Concurrency Lock & Demo Sandbox):** Versioned `Review` + append-only `ReviewEvent` state machine (`OPEN -> IN_REVIEW -> CLOSED -> IN_REVIEW`) with four-eyes separation of duties (`Analyst` starts; different `Reviewer` closes/reopens), `409` optimistic locking with draft-note preservation, staff `/login/` & POST `/logout/`, multi-org run isolation (`/abgleich/<run_id>/`), and isolated per-session visitor demo simulation (`/demo/cases/<id>/start-review/` & `/demo/reset/`).
- **M2-03 (Strict F04 CSV Export & Run Details):** 11-column structured CSV export (`DE-1` `;` & `EN-1` `,`, zero free-text fields, exact filter/sort parity across all pages) and Layar D `Ergebnisdetails` (`/ergebnis/` & `/abgleich/<run_id>/ergebnis/`) with Pandas runtime, control totals, and clickable accessible horizontal bar chart by reason.

## Explicitly Deferred to M3–M4

- Django REST Framework endpoints & OpenAPI/Swagger UI (`/api/v1/`, `/api/docs/`) (`M3-01`)
- Public security evidence register (`Nachweise`) & F04 regression evidence card (`M3-02`)
- Full error-state & keyboard polish pass (`M3-03`)
- Staging, performance benchmarks (p95 / 10,000 rows), recovery drill, and public deployment (`M4`)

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

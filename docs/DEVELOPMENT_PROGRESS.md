# Progress
- [x] Phase 1: planning docs
- [x] Phase 2: setup and auth (user reports working; Django checks/tests, SQLite migrations, and Tailwind build pass)
- [x] Phase 3: roles, firm scoping, responsive app shell, role dashboards, staff directory, and custom 403/404 pages (12 tests pass)
- [x] Phase 4: client and prospective client management, duplicate warnings, lead conversion, firm-scoped access, and dashboard counts (25 tests pass; SQLite migrations and Tailwind build pass)
- [x] Phase 5: conflict checks with partner review, conflict-gated matter assessment and approval, matter assignments and closure (32 app tests pass; in-memory SQLite migrations apply; migration consistency check passes)
- [x] Phase 6: firm- and matter-scoped hearings, court deadlines, appointments and assigned tasks (37 app tests pass; in-memory SQLite migrations apply; migration consistency check passes)
- [x] Phase 7: matter-scoped documents, immutable numbered versions with SHA-256, protected downloads and append-only download logs (40 app tests pass; in-memory SQLite migrations apply; migration consistency check passes)
- [x] Phase 8: firm-scoped KES invoices, manual partial/full payments with atomic balance checks, and expenses (44 app tests pass; in-memory SQLite migrations apply; migration consistency check passes)
- [x] Phase 9: linked-client portal with own matters, invoices and client-visible documents; client-visible and internal matter messages are separately scoped (47 app tests pass; in-memory SQLite migrations apply; migration consistency check passes)
- [x] Phase 10: private in-app deadline notifications, idempotent reminder generation and a management command to run reminders (50 app tests pass; in-memory SQLite migrations apply; migration consistency check passes)
- [x] Phase 11: firm-scoped research library, PostgreSQL full-text query path and GIN index migration; optional AI provider adapter remains safely unavailable without configuration (53 app tests pass; SQLite fallback and migrations verified; PostgreSQL execution not exercised)
- [x] Phase 12: role-scoped reports with database-derived matter/finance metrics and locally served Chart.js (55 app tests pass; `npm.cmd install` reported 0 vulnerabilities; Tailwind build passed; PostgreSQL-specific behavior not applicable)
- [x] Phase 13: append-only audit events wired into key business services, SQLite/PostgreSQL update/delete triggers, firm-scoped audit viewer and production security headers/cookie settings (58 app tests pass; in-memory SQLite triggers/migrations verified; PostgreSQL triggers not exercised)
- [x] Phase 14: final 60-test suite and migration consistency pass; reviewed indexes and scoped query plans. SQLite plans used `matters_firm_status`, `schedule_firm_type_date`, and `billing_invoice_firm_status`; sorted lists still use temporary sort buffers. Neon query plans and PostgreSQL-only migrations remain unverified.
- [x] Public landing page: responsive platform homepage and mobile navigation, while signed-in users continue to reach their role dashboard at `/`; authenticated sidebar navigation can scroll on short screens.
- [x] Staff provisioning: Super Administrators and Managing Partners can create firm-scoped staff accounts and issue password setup/reset links; new users choose their own password through a single-use link. Account creation and link issuance are audited without recording staff identity or credentials. Staff can receive the link by email when SMTP is configured, with a manual-link fallback.

## Final verification
- `.\.venv\Scripts\python.exe manage.py test apps --settings=config.settings.test` — 67 tests passed.
- `.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.settings.test` — no changes detected.
- `.\.venv\Scripts\python.exe manage.py migrate --noinput --settings=config.settings.test` — all migrations applied to in-memory SQLite.
- `npm.cmd install` — Chart.js installed locally; npm reported 0 vulnerabilities.
- `npm.cmd run build` — Tailwind build passed.
- Production `check --deploy` completed with HSTS subdomain/preload warnings. They remain unset until the deployment's subdomain HTTPS policy and preload intent are confirmed.

## Commands for the configured Neon database
Run from the project directory in PowerShell:
```powershell
.\.venv\Scripts\python.exe manage.py migrate --settings=config.settings.dev
.\.venv\Scripts\python.exe manage.py test apps --settings=config.settings.test
.\.venv\Scripts\python.exe manage.py check --deploy --settings=config.settings.prod
npm.cmd run build
.\.venv\Scripts\python.exe manage.py generate_deadline_reminders --days-ahead 1 --settings=config.settings.dev
.\.venv\Scripts\python.exe manage.py runserver --settings=config.settings.dev
```
The Neon database itself was not contacted during verification. The production deployment check reported the HSTS warnings above; `.env` was not inspected or edited.

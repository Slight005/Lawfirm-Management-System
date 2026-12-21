# LFMS system context

This document describes the current implementation of the Law Firm Management
System (LFMS) for developers and future maintenance. It is based on the Django
apps and templates in this repository; when this document and code disagree,
the code is authoritative.

## What the system does

LFMS is a Django web application for law-firm administration. It brings
firm-scoped users and client records together with prospective-client intake,
conflict checks, legal matters, schedules, documents, billing, client
communications, research, reports, and audit history.

The site has a public landing page at `/`. Authenticated users are sent to the
shared dashboard at `/`; the dashboard title and available data depend on
their role. The app uses Django templates, forms, class-based and function
views, and vanilla JavaScript/CSS (with Tailwind CSS used to build
`static/css/app.css`).

## Main request flow

1. `config/urls.py` routes requests to the relevant app's URL configuration.
2. Django authentication resolves the current user from the session.
3. Views check login and allowed roles. Role-specific selectors also scope
   records to the current user's firm and, where applicable, assigned matters.
4. Forms validate input; service functions enforce business rules and perform
   multi-step writes, often inside a database transaction.
5. Templates render results using the shared authenticated shell in
   `templates/base.html`, or public/login-specific templates.

Hiding a sidebar link is only a navigation aid, not an authorization check.
Views and services must continue to enforce access on the server.

## Django apps and responsibilities

| App | Responsibility |
|---|---|
| `core` | Shared abstract model with UUID primary keys and created/updated timestamps; shared normalization helpers. |
| `firms` | Firm records, currency, and timezone settings. |
| `accounts` | Custom user model, roles, login/dashboard, staff profiles, and password setup/reset links. |
| `clients` | Client and prospective-client records, reference numbers, duplicate warnings, and conversion from lead to client. |
| `conflict_checks` | Conflict-check requests, potential client matches, and partner review. |
| `matters` | Matter assessment, approval/opening, assignment, resolution/closure, and matter access scoping. |
| `scheduling` | Hearings, court deadlines, appointments, and assigned tasks. |
| `documents` | Matter documents, immutable versions with SHA-256 hashes, visibility, and download records. |
| `billing` | Invoices, payments, expenses, and firm/user-scoped finance records. |
| `portal` | Client portal data and matter messages with internal/client-visible options. |
| `notifications` | In-app notifications, currently including court-deadline reminders. |
| `research` | Firm-scoped legal research entries and search; optional AI adapter is unavailable unless configured. |
| `reports` | Role-restricted reports assembled by report selectors. |
| `auditlog` | Firm audit events; entries are designed to be append-only. |

Most business apps separate views, forms, selectors, services, models, URLs,
and tests. Prefer adding business rules to the service layer and record
visibility rules to selectors rather than implementing them only in templates.

## Roles and access model

The role values are defined in `apps/accounts/models.py`:

| Role | Main intended use |
|---|---|
| Super Administrator | System-wide administration and access across firms. |
| Managing Partner | Firm administration, approvals, and firm-wide oversight. |
| Advocate | Assigned legal work and related records. |
| Legal Assistant | Intake, conflict checks, assigned legal work, research, and scheduling support. |
| Secretary / Receptionist | Client intake and scheduling support. |
| Accountant | Firm finance and reports. |
| Client | Client portal and communications for linked client records. |

Current navigation and view permissions are role-dependent. Broadly:

- Super Administrators and Managing Partners have the widest access; only
  these roles manage staff profiles, and Managing Partners are limited to
  their own firm.
- Advocates can read clients and work with matters assigned to them, plus
  documents, matter messages, research, notifications, reports, and schedules.
  They do not have prospective-client, conflict-check, billing, staff-profile,
  or audit-log navigation.
- Legal Assistants can access clients and prospective clients, conflict checks,
  assigned matters, documents, messages, research, notifications, reports, and
  schedules. Billing and staff-profile management are not available to them.
- Secretaries have client/prospective-client and scheduling access.
- Accountants have finance and reports access, with client lookup needed by
  billing.
- Clients use the portal and messages, not staff-side administration.

Exact allowlists live beside the relevant views (for example
`apps/clients/views.py`, `apps/matters/views.py`, and
`apps/scheduling/views.py`). Do not treat this summary or sidebar conditions
as a substitute for checking the destination view and selector.

### Firm and matter scoping

Most records have a firm foreign key. Non-super-admin staff are expected to
belong to a firm; querysets generally return no records when a user has no
firm. Super Administrators may access records across firms. Advocates and
Legal Assistants are further restricted to matters with an active
`MatterAssignment`; Managing Partners can view their firm's matters.
Client-facing portal data depends on a `Client` record linked to the account
through `portal_user`.

## Important workflows

### Staff and account setup

Staff creation is available to Super Administrators and Managing Partners.
The Super Administrator selects or enters a firm name; matching firm names
are reused case-insensitively, otherwise a new firm is created. Managing
Partners create staff within their own firm. Staff accounts initially have no
usable password. An authorized administrator can issue a password setup/reset
link or email it when SMTP is configured. Links expire after three days.
These actions are recorded in the audit log.

Creating a client with an email address creates or links a same-firm client
portal account and emails a password setup link when the account is new or has
no usable password. Existing client records without portal accounts can be
invited from the client detail page. After setting a password and signing in,
clients can sign in with their email address and land directly in their portal
dashboard, which contains only their linked matters and client-visible records.

### Prospective client to matter

1. An authorized user records an enquiry as a prospective client.
2. A conflict check captures possible existing client matches and waits for
   Managing Partner or Super Administrator review.
3. After the check is marked clear, a Managing Partner or Super Administrator
   can create a matter assessment and submit it for engagement approval.
4. The engagement is approved before the matter becomes open.
5. An open matter can be assigned to Advocates or Legal Assistants in the same
   firm. Their matter queries show only active assignments.
6. Authorized administrators can close an open or resolved matter with a
   required reason.

Prospective-client conversion creates a client record and links it back to the
enquiry. Reference codes are generated by a database-backed yearly sequence.

### Scheduling and reminders

Schedule items include hearings, court deadlines, appointments, and tasks.
Tasks require an assignee; hearings and court deadlines require a matter.
The `generate_deadline_reminders` management command creates idempotent
in-app reminders for deadlines in its configured date window, for active
matter assignees and firm Managing Partners.

### Documents

Documents belong to a matter and firm. A document can be marked internal or
client-visible. Each uploaded file is stored as a numbered immutable version
with a SHA-256 hash; versions cannot be overwritten or deleted through the
model. Downloads are logged.

### Billing

Finance users can create invoices and expenses and record invoice payments.
Invoices track total, payments, balance, status, currency, and optional matter.
Data validation ensures related clients and matters belong to the same firm.

## Routes and templates

Top-level routes are defined in `config/urls.py`:

| Route prefix | Area |
|---|---|
| `/` | Public landing page or authenticated dashboard |
| `/login/`, `/logout/` | Authentication |
| `/staff/` | Staff directory, create/edit/deactivate, password setup |
| `/clients/` | Clients and prospective clients |
| `/conflicts/` | Conflict checks |
| `/matters/` | Matters |
| `/schedule/` | Hearings, deadlines, appointments, and tasks |
| `/documents/` | Matter documents and versions |
| `/billing/` | Invoices, payments, and expenses |
| `/portal/` | Client portal and matter messages |
| `/notifications/`, `/research/`, `/reports/`, `/audit/` | Supporting workspace areas |
| `/admin/` | Django administration for authorized staff |

`templates/base.html` is the shared authenticated shell and role-aware
sidebar. `templates/home.html` is the public landing page;
`templates/accounts/dashboard.html` is the shared dashboard layout.
Static assets are in `static/css/` and `static/js/`; source CSS for the
Tailwind build is in `static_src/`.

## Configuration and running locally

The project expects environment-based configuration in `.env`; do not commit
that file or put real credentials in documentation.

- Database: PostgreSQL. `DB_URL` (or `DATABASE_URL`) takes precedence over
  separate `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, and `DB_PORT`.
- Email: `EMAIL_PROVIDER=resend` selects Resend's SMTP relay using
  `RESEND_API_KEY`; verify the sender domain and set `DEFAULT_FROM_EMAIL`.
  `EMAIL_PROVIDER=smtp` preserves generic SMTP configuration through
  `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, TLS/SSL
  flags, and `DEFAULT_FROM_EMAIL`. Delivery failures are surfaced to callers.
- `APP_BASE_URL` optionally sets the public origin used when generating emailed
  account setup links; otherwise the request host is used.
- Timezone: Django defaults to `Africa/Nairobi`; firm records also hold
  currency and timezone values.
- Static files: source assets are under `static/`; collected files go to
  `staticfiles/`.

Typical Windows PowerShell setup and checks:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm install
npm run build
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
.\.venv\Scripts\python.exe manage.py test apps --settings=config.settings.test
```

The test settings use PostgreSQL and a separate test database named
`test_<configured database name>` (overridable with `LFMS_TEST_DB_NAME`), plus
a fast test password hasher. Django creates and drops this database during
tests, so the configured database role must be allowed to create and drop it.
Never run account-creation or database-modification commands against a remote
database unless the target environment and authorization are confirmed.

## Maintenance guidance

- Keep URL names and Django template tags stable unless a routing change is
  explicitly required.
- When changing permissions, update both server-side allowlists/selectors and
  role-aware navigation, then add a focused regression test.
- Preserve firm boundaries in both querysets and write services; validate
  foreign-key relationships across firms.
- Use transactions for multi-record workflows and audit significant
  staff/client/matter/document/research actions.
- Add or update tests under the relevant app's `tests.py` or test package.
- The README contains an older project-status statement that says later
  modules are not built; the app list and code in this repository show that
  those modules are present.

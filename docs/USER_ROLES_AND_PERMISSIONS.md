# Roles (enforced in the backend)
| Role | Scope |
|---|---|
| Super Administrator | Everything |
| Managing Partner | Own firm: approvals, matters, billing, analytics, audit |
| Advocate | Assigned matters |
| Legal Assistant | Support on assigned matters |
| Secretary | Intake, scheduling, non-confidential documents |
| Accountant | Invoices, payments, expenses, financial reports |
| Client | Own portal records only; client-visible items |

Non-super-admins are limited to their firm. Querysets use for_user(user) to prevent IDOR. Scoping arrives in Phase 3.

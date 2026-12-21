# Architecture
Modular Django monolith, server-rendered templates, HTMX + Alpine.js, Tailwind v4, PostgreSQL. No SPA, no payment gateways.
Layers: views (thin), services.py (writes), selectors.py (scoped reads), permissions.py (checks).
Apps (built: core, firms, accounts, clients): conflict_checks, matters, hearings, appointments, tasks, documents, billing, communications, notifications, research, reports, audit.
AI assistant: optional provider adapter; the system runs without API keys.

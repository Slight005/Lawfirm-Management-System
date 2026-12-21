# Law Firm Management System (Kenya)
Status: Phase 2 (setup and authentication). Later modules are not built yet.

## Run locally
    python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    npm install && npm run build
    cp .env.example .env      # edit it; create the PostgreSQL user and database it names
    python manage.py migrate
    python manage.py createsuperuser
    python manage.py runserver

For Neon, set `DB_URL` in `.env` to the PostgreSQL connection URL from your Neon dashboard. `DB_URL` takes precedence over the separate `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, and `DB_PORT` settings. Keep the URL private.

Staff and client password setup links are delivered through Django email. For a no-cost transactional email option, create a [Resend](https://resend.com/) account, verify a sending domain, and create an API key. In `.env`, set `EMAIL_PROVIDER=resend`, `RESEND_API_KEY` to that key, and `DEFAULT_FROM_EMAIL` to an address on the verified domain. This uses Resend's SMTP relay (`smtp.resend.com`, port `587`, STARTTLS); the free plan currently allows up to 3,000 emails/month and 100/day, subject to provider changes. See [Resend SMTP setup](https://resend.com/docs/send-with-smtp) and [pricing](https://resend.com/pricing). Keep the key private.

Set `APP_BASE_URL` to the public HTTPS address of the deployed app so invitation links are reachable by recipients. Without it, links use the host from the request; local `127.0.0.1` links only work on that computer.

To keep using another SMTP provider, set `EMAIL_PROVIDER=smtp` and configure `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` or `EMAIL_USE_SSL`, and `DEFAULT_FROM_EMAIL`. Email delivery errors are reported; when email is unavailable, the password setup link can still be delivered manually.

Tests use PostgreSQL from `DB_URL`/`DATABASE_URL` (or the `DB_*` settings) and
a separate test database named `test_<configured database name>`. The test
runner creates and drops that test database; set `LFMS_TEST_DB_NAME` to
override its name. For Neon, ensure the configured role can create and drop
the test database before running tests:

`python manage.py test apps --settings=config.settings.test`

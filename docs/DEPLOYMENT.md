# Deployment
Set DJANGO_SETTINGS_MODULE=config.settings.prod and the .env variables, then:
    pip install -r requirements.txt && npm install && npm run build
    python manage.py migrate && python manage.py collectstatic --noinput
    python manage.py check --deploy
    gunicorn config.wsgi
Serve behind an HTTPS proxy that sets X-Forwarded-Proto. Back up PostgreSQL and uploaded files. Never serve legal documents from a public path.

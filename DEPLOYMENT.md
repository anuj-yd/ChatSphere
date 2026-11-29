# Deployment guide

This project runs as a Django WSGI application plus a separate scheduled-message worker. The examples below target a single Linux host with HTTPS terminated by a trusted reverse proxy. They do not deploy the app or configure infrastructure for you.

## Requirements

- Python 3.12 or newer, a virtual environment, and a supervisor that restarts both processes.
- A domain and HTTPS certificate, an SMTP provider for registration and email OTP login, and a reverse proxy or hosting platform that serves static and public media files.
- A persistent directory for SQLite, avatars and private chat uploads. The web and worker processes must use the same directory and environment. SQLite is suitable for a single host with modest traffic; use a supported shared database and storage architecture before deploying multiple hosts or replicas.
- Configure a shared, production-grade rate limiter at the proxy or hosting layer for registration, username availability, OTP requests, OTP verification and password login. The app's per-email OTP cooldown alone is not sufficient for a public deployment.

## Environment

Use `.env.example` as a checklist, but provide values through your host's environment or secret manager: this project does not automatically read `.env`. Never commit real credentials. Generate a unique `SECRET_KEY` using Django's `django.core.management.utils.get_random_secret_key()`, and set:

- `DEBUG=False`, `SECRET_KEY`, `ALLOWED_HOSTS` (comma-separated hostnames), and `CSRF_TRUSTED_ORIGINS` (comma-separated HTTPS origins).
- `CHATSPHERE_DATA_DIR` to an existing writable persistent directory outside the source tree. It contains `db.sqlite3`, public avatars in `media/`, and private attachments in `private_uploads/`. Back up all three. Do not expose `private_uploads/` through a web server.
- `STATIC_ROOT` to a separate directory for collected static assets. Serve `/static/` from this directory and `/media/` from the data directory's `media/` subdirectory. Only user avatars are public; private chat files are served by Django after authorization. Apply appropriate upload limits at the proxy.
- `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` and `DEFAULT_FROM_EMAIL` from your provider. OTP delivery will fail without working SMTP. Choose either TLS or SSL as shown in `.env.example`.
- `TRUST_PROXY_HTTPS=true` only if your trusted proxy removes client-supplied `X-Forwarded-Proto` and sets it correctly. Otherwise leave it false and use a server that directly handles HTTPS. Misconfiguration can cause redirect loops or allow spoofed HTTPS headers.
- `WEBRTC_ICE_SERVERS` to a JSON array containing your authorized STUN/TURN services if calls need to work across restrictive networks. TURN credentials sent to browsers must be appropriately scoped and short-lived.

`SECURE_SSL_REDIRECT` defaults to true when `DEBUG=False`; HTTPS must work before enabling traffic. HSTS is off by default. Once HTTPS and all affected domains are verified, configure `SECURE_HSTS_SECONDS` and optionally the subdomain/preload flags to suit your deployment.

## Install and start

From the project directory, after activating the virtual environment and setting the environment variables:

```sh
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy
python manage.py test
gunicorn config.wsgi:application --bind 127.0.0.1:8000
```

Run the scheduled-message worker as a separate supervised service with the same project, database, storage and environment:

```sh
python manage.py run_scheduled_messages
```

The worker polls every 10 seconds by default. It must stay running for automatic delivery; overdue messages are processed when it restarts. For a one-time scheduled job, use `python manage.py run_scheduled_messages --once`. The process supervisor should restart both the web server and worker after failures or machine restarts.

## Before opening access

Verify `check --deploy`, tests, HTTPS and CSRF, SMTP delivery and OTP expiry, static assets including the landing video, avatar uploads, private attachment authorization, chat and call flows, and scheduled delivery with the sender offline. Verify database and upload backups and restore them in a test environment. The current app uses SQLite, local file storage and browser polling, and has not been load-tested for a large or multi-server deployment.

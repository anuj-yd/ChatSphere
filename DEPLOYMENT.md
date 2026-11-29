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

## Prepared server templates and backups

The `deploy/` directory contains examples for the Nginx site, rate-limit zones, web and worker services, and a daily local backup service and timer. They are templates, not installed configuration. Replace the domain, service account and paths with your server's values before use. The examples assume an Ubuntu-style `proxy_params` file, Gunicorn on `127.0.0.1:8000`, and a single server. Put the rate-limit zones in Nginx's `http` context, install the site configuration, run `sudo nginx -t`, then reload only if validation succeeds. The HTTP site is a starting point for certificate provisioning; configure HTTPS with Certbot before allowing logins. Behind a CDN or load balancer, configure trusted client-IP handling before relying on per-IP limits. Test and tune limits for shared networks; app-level OTP attempt limits and a broader abuse-prevention strategy remain important.

Create `/etc/chatsphere/chatsphere.env` as a root-owned, restricted-permission systemd `EnvironmentFile` containing the production settings; values containing spaces must be quoted in systemd syntax. Both services use the same file and must have access to the persistent data directory. Never commit real secrets or post them in chat. Install and enable the service examples only after reviewing the paths, ownership, permissions, SMTP, and HTTPS setup.

To create a local SQLite and upload backup, make an existing protected destination outside `CHATSPHERE_DATA_DIR` and run:

```sh
python manage.py backup_chatsphere --destination /path/to/private-backups
```

The command creates a new restricted directory containing a gzip archive with a consistent SQLite snapshot and any `media/` and `private_uploads/` directories. It does not overwrite or delete old backups. The database and uploaded files are collected at different moments; for a fully coordinated snapshot, temporarily pause writes or use storage snapshots. Archive permissions reduce local exposure, but the archive is **not encrypted** and remains on the same machine. Encrypt and copy it to independent storage, arrange regular execution and retention, monitor failures, and periodically test restoring into a separate environment before relying on the backups.

The optional `chatsphere-backup.service.example` and `chatsphere-backup.timer.example` can run the command daily after their paths are reviewed and installed under those names without `.example`. Create the destination first with permissions for the service account. Enable the timer with `systemctl enable --now chatsphere-backup.timer`, check the timer and service logs, and arrange encrypted off-server copies and retention separately. The timer does not delete old backups or send them off-server.

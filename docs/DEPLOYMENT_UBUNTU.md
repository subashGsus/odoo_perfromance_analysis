# Ubuntu Deployment Guide (no Docker)

Traditional deployment: Nginx → Gunicorn (Django) → PostgreSQL + Redis, Celery workers,
Locust subprocess runners (managed by the platform), Playwright Chromium for browser samples.

## 0. Sizing guidance
- Pilot/dev server: 2 vCPU / 4 GB RAM (20–50 VU runs).
- Serious pilots (200–500 VU): 4+ vCPU / 8 GB, and ideally a **separate runner host** for
  Locust so runner CPU never masquerades as Odoo slowness (results include runner CPU from psutil).
- Disk: PG data + `media/locust_runs/` (purge with `purge_old_runs`) + `media/reports/`.

## 1. System packages & users
```bash
sudo apt update && sudo apt install -y python3-venv python3-dev build-essential \
  postgresql redis-server nginx git curl
sudo useradd -m -s /bin/bash perfplatform
sudo usermod -aG sudo perfplatform
```

## 2. PostgreSQL database
```bash
sudo -u postgres psql
CREATE ROLE perf_platform LOGIN PASSWORD 'CHANGE_ME_STRONG';
CREATE DATABASE odoo_perf_platform OWNER perf_platform;
GRANT ALL ON DATABASE odoo_perf_platform TO perf_platform;
# do NOT grant CREATEDB in production (only local dev tests need it)
\q
```

## 3. Redis
```bash
sudo systemctl enable --now redis-server
redis-cli ping   # expect PONG
```

## 4. Application install
```bash
sudo -iu perfplatform
git clone <your-repo-url> odoo_performance_platform   # or copy the project directory
cd odoo_performance_platform
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m playwright install --with-deps chromium   # browser samples only
cp .env.example .env
nano .env
```
`.env` production values (minimum):
```
DJANGO_SECRET_KEY=<long random>
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=your.domain.com,localhost
POSTGRES_DB=odoo_perf_platform
POSTGRES_USER=perf_platform
POSTGRES_PASSWORD=<same as DB>
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/1
CELERY_RESULT_BACKEND=redis://localhost:6379/2
CELERY_TASK_ALWAYS_EAGER=false
ODOO_BASE_URL=http://localhost:8023        # ← later: https://your.odoo.sh (only this line + restart)
TEST_USER_FILE=/home/perfplatform/odoo_performance_platform/app_password_employee.csv
ENCRYPTION_KEY=<fernet key, see below>
ALLOW_PRODUCTION_WRITES=false
SESSION_COOKIE_SECURE=true
```
Generate keys:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # ENCRYPTION_KEY (save it like a password!)
python -c "import secrets; print(secrets.token_urlsafe(50))"                               # DJANGO_SECRET_KEY
```
Migrate + seed + first platform admin:
```bash
python manage.py migrate --settings=config.settings.production
python manage.py seed_roles --settings=config.settings.production
python manage.py createsuperuser --settings=config.settings.production
python manage.py collectstatic --noinput --settings=config.settings.production
```
Optional data seeds (same commands as local):
```bash
python manage.py seed_test_users --file /path/to/app_password_employee.csv
python manage.py seed_hrms_apis
python manage.py seed_scenarios
```

## 5. Gunicorn (systemd)
`/etc/systemd/system/odoo-perf.service`:
```ini
[Unit]
Description=Odoo Performance Platform (Gunicorn)
After=network.target postgresql.service redis-server.service
[Service]
User=perfplatform
WorkingDirectory=/home/perfplatform/odoo_performance_platform
EnvironmentFile=/home/perfplatform/odoo_performance_platform/.env
ExecStart=/home/perfplatform/odoo_performance_platform/.venv/bin/gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 4 --threads 8 --timeout 120 --access-logfile - --error-logfile -
Restart=always
[Install]
WantedBy=multi-user.target
```
```bash
sudo systemctl daemon-reload && sudo systemctl enable --now odoo-perf
```

## 6. Celery worker + beat (systemd)
`/etc/systemd/system/odoo-perf-celery.service`:
```ini
[Unit]
Description=Odoo Performance Platform (Celery worker)
After=network.target postgresql.service redis-server.service odoo-perf.service
[Service]
User=perfplatform
WorkingDirectory=/home/perfplatform/odoo_performance_platform
EnvironmentFile=/home/perfplatform/odoo_performance_platform/.env
ExecStart=/home/perfplatform/odoo_performance_platform/.venv/bin/celery -A config worker --loglevel=INFO --concurrency=2
Restart=always
[Install]
WantedBy=multi-user.target
```
`/etc/systemd/system/odoo-perf-beat.service` — same but:
```
ExecStart=.../celery -A config beat --loglevel=INFO
```
```bash
sudo systemctl daemon-reload && sudo systemctl enable --now odoo-perf-celery odoo-perf-beat
```
Note: executions launch a supervisor thread + Locust subprocess. On a multi-host setup,
run Gunicorn/beat on the app host and Celery workers on runner hosts (same codebase/.env
DB+Redis shared); `MAX_CONCURRENT_EXECUTIONS` caps simultaneous runs platform-wide.

## 7. Nginx
`/etc/nginx/sites-available/odoo-perf`:
```nginx
server {
    listen 80;
    server_name your.domain.com;
    client_max_body_size 10m;   # test-user imports

    location /static/ {
        alias /home/perfplatform/odoo_performance_platform/staticfiles/;
        expires 7d;
    }
    location /media/ {
        alias /home/perfplatform/odoo_performance_platform/media/;
    }
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_ip;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
    }
}
```
```bash
sudo ln -s /etc/nginx/sites-available/odoo-perf /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
# TLS: sudo apt install certbot python3-certbot-nginx && sudo certbot --nginx -d your.domain.com
```

## 8. Logs, backup, restart
- Logs: `journalctl -u odoo-perf -f`, Celery units likewise; Django file log `logs/platform.log` (rotating).
- Backup (cron daily):
  ```bash
  sudo -u postgres pg_dump odoo_perf_platform | gzip > /var/backups/odoo_perf_$(date +%F).sql.gz
  rsync -a media/reports/ /var/backups/odoo_perf_reports/
  ```
- Restart after deploy/config change:
  ```bash
  sudo systemctl restart odoo-perf odoo-perf-celery odoo-perf-beat
  ```
- Upgrade: `git pull && pip install -r requirements.txt && migrate && collectstatic && restart units`.
- Housekeeping: `python manage.py purge_old_runs` weekly (cron) for raw Locust events.

## 9. Switching local Odoo → odoo.sh (zero code change)
1. Deploy Odoo expense API (§11 commands in `odoo_side/README_DEPLOY.md`).
2. Edit `.env`: `ODOO_BASE_URL=https://<project>.odoo.sh`, restart units.
3. In the platform UI: Environments → the odoo.sh environment already registered (connection
   defaults live only in `odoo_connection/` + `.env`), run **Connection Test** (real auth),
   activate the 4 expense endpoints in API Registry, re-import/seed test users for that env.

## 10. Health checks & troubleshooting
- `curl http://127.0.0.1:8000/api/health/` → `{"success":true,...}`
- Platform wedged by a long run? Executions run in Celery/supervisor threads — Django stays responsive; check `journalctl -u odoo-perf-celery`.
- Locust missing: `.venv/bin/locust --version` (installed via requirements).
- Playwright errors: `python -m playwright install chromium` (and `--with-deps` on fresh Ubuntu).
- `ENCRYPTION_KEY` lost/rotated → stored Odoo credentials undecryptable by design; re-import test users & re-enter connection probes.
- Scheduled runs not firing: beat unit running? `TestSchedule.next_run_at` due? `python manage.py run_due_schedules` manually (add via shell/cron if beat is down).

## 11. Security checklist
Secrets only in `.env` (chmod 600) · `DJANGO_DEBUG=false` · HTTPS + secure cookies ·
`ALLOW_PRODUCTION_WRITES=false` · DB role without CREATEDB/superuser · Redis bound to localhost ·
platform reachable only by the testing team (VPN/IP allowlist recommended) · regular DB backups.

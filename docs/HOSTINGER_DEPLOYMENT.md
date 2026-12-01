# Hostinger deployment notes

These notes describe the confirmed Rosana VPS layout. Do not store SSH
passwords, private keys, Django secrets, or environment-file contents here.

## Server layout

- Application root: `/srv/rosana`
- Git repository: `/srv/rosana/.git`
- Frontend source: `/srv/rosana/frontend`
- Built frontend: `/srv/rosana/frontend/dist`
- Backend source: `/srv/rosana/backend`
- Backend virtual environment: `/srv/rosana/backend/venv`
- Backend environment file: `/srv/rosana/backend/.env`
- Django working directory: `/srv/rosana/backend`

## Services

- Django/Gunicorn systemd service: `rosana.service`
- Gunicorn bind address: `127.0.0.1:8000`
- Nginx configuration: `/etc/nginx/sites-available/rosana`
- Alternate Nginx configuration: `/etc/nginx/sites-available/www.rosana.tech`
- Nginx frontend root: `/srv/rosana/frontend/dist`
- Nginx proxies API and application traffic to `http://127.0.0.1:8000`

## Update sequence

Run these commands over SSH from the server after pushing the intended commit
to the repository's `main` branch:

```bash
cd /srv/rosana
git pull origin main

cd /srv/rosana/frontend
npm ci
npm run build

cd /srv/rosana/backend
source venv/bin/activate
python manage.py migrate
python manage.py collectstatic --noinput

systemctl restart rosana.service
systemctl reload nginx
systemctl status rosana.service --no-pager
```

## Useful diagnostics

```bash
cd /srv/rosana
git status
git remote -v

systemctl status rosana.service --no-pager
SYSTEMD_PAGER=cat systemctl cat rosana.service
nginx -t
systemctl status nginx.service --no-pager
```

If the service fails after an update, inspect recent logs with:

```bash
journalctl -u rosana.service -n 100 --no-pager
```

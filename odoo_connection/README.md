# Odoo Connection Settings (thaniya folder)

Indha folder dhaan Odoo-ku connect panra settings irukura **ore oru idam**.
Vera enga-yum Odoo URL hardcode panna koodathu.

## Files
- `settings.py` — URL, timeout, auth-type defaults (env-la irundhu vaasikkum). **Password indha file-la illa, eppavum poda koodathu.**
- `__init__.py` — `get_odoo_settings()` export.

## Local Odoo (ippo)
Root `.env`-la:
```
ODOO_BASE_URL=http://localhost:8023
```

## Odoo.sh-ku matha (future) — code change illa
1. `.env`-la `ODOO_BASE_URL=https://<your-project>.odoo.sh` nu mathunga.
2. Platform process restart pannunga (Django/Celery/Locust).
3. Platform UI-la Environments page-la odoo.sh environment add panni
   **Connection Test** run pannunga (real authentication check aagum).
4. Mudinju. Code-la vera edhuvum matha venaam.

> Note: Stage 3-la irundhu ovvoru environment-oda (local / odoo.sh)
> settings-um platform DB-la store aagum, passwords Fernet encrypt panni.
> Indha folder defaults = modhal (local) environment-ku bootstrap value mattum.

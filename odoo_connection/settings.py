"""Odoo connection settings — the ONE dedicated folder for Odoo connectivity.

Deliberately kept separate from Django settings (config/settings/) so the
connection defaults live in one predictable place:

* To switch from local Odoo to odoo.sh later: change ONLY the
  `ODOO_BASE_URL` value in `.env` (see README.md in this folder).
  No code change anywhere.

Rules:
* This file reads configuration from environment variables only.
* NO passwords/secrets here — secrets live in `.env` and, at runtime,
  encrypted (Fernet) in the platform DB per-environment (Stage 3).
* Per-environment records created in the platform UI (Stage 3,
  `OdooEnvironment`/`OdooConnection`) override these defaults at runtime;
  these defaults are the bootstrap values for the first/local environment.
"""
from dataclasses import dataclass
import os


@dataclass(frozen=True)
class OdooConnectionSettings:
    base_url: str = "http://localhost:8023"          # -> https://<your>.odoo.sh later, via .env only
    db_name: str = ""                                  # optional; odoo.sh database name if needed
    default_auth_type: str = "employee_token"          # employee_token | web_session | json2 | custom
    connect_timeout_seconds: float = 5.0
    read_timeout_seconds: float = 10.0                 # env REQUEST_TIMEOUT_SECONDS overrides
    verify_tls: bool = True

    def __post_init__(self):
        object.__setattr__(self, "base_url", self.base_url.rstrip("/"))

    @classmethod
    def from_env(cls) -> "OdooConnectionSettings":
        def _bool(name, default):
            raw = os.environ.get(name)
            return default if raw is None else raw.strip().lower() in ("1", "true", "yes")

        return cls(
            base_url=os.environ.get("ODOO_BASE_URL", cls.base_url),
            db_name=os.environ.get("ODOO_DB", cls.db_name),
            default_auth_type=os.environ.get("ODOO_DEFAULT_AUTH_TYPE", cls.default_auth_type),
            connect_timeout_seconds=float(os.environ.get("ODOO_CONNECT_TIMEOUT", cls.connect_timeout_seconds)),
            read_timeout_seconds=float(os.environ.get("REQUEST_TIMEOUT_SECONDS", cls.read_timeout_seconds)),
            verify_tls=_bool("ODOO_VERIFY_TLS", cls.verify_tls),
        )


_cached = None


def get_odoo_settings() -> OdooConnectionSettings:
    """Process-wide cached settings (re-reads env once; restart process after .env change)."""
    global _cached
    if _cached is None:
        _cached = OdooConnectionSettings.from_env()
    return _cached

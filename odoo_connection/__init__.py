"""Dedicated Odoo connection settings package.

Single place that knows HOW to reach Odoo (URL/timeouts/auth default).
All other code must import get_odoo_settings() from here — never
hardcode an Odoo URL anywhere else. See README.md in this folder.
"""
from .settings import OdooConnectionSettings, get_odoo_settings

__all__ = ["OdooConnectionSettings", "get_odoo_settings"]

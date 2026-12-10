"""Auth adapter registry (factory). Import adapters from here."""
from .base import AdapterError, AuthSession, BaseOdooAdapter
from .custom_api import CustomApiAdapter
from .hrms_token import EmployeeTokenAdapter
from .json2 import Json2Adapter
from .web_session import WebSessionAdapter

ADAPTER_CLASSES = {
    "employee_token": EmployeeTokenAdapter,
    "web_session": WebSessionAdapter,
    "json2": Json2Adapter,
    "custom_api": CustomApiAdapter,
}


def get_adapter(auth_type, base_url, config=None, timeout=10.0, verify_tls=True, transport=None):
    cls = ADAPTER_CLASSES.get(auth_type)
    if cls is None:
        raise AdapterError(f"Unknown auth type '{auth_type}'.", "config_missing")
    return cls(base_url, config=config, timeout=timeout, verify_tls=verify_tls, transport=transport)


__all__ = [
    "AdapterError", "AuthSession", "BaseOdooAdapter",
    "EmployeeTokenAdapter", "WebSessionAdapter", "Json2Adapter", "CustomApiAdapter",
    "ADAPTER_CLASSES", "get_adapter",
]

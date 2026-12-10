"""Endpoint discovery: (1) static @http.route scan, (2) OpenAPI JSON import.

Discovered endpoints are created INACTIVE (drafts for review) — they can
never execute until a human activates them and binds them to an approved
test case / scenario step (Stage 4/5 safety rule).
"""
import ast
import json
from pathlib import Path

from modules.api_registry.models import APIEndpoint

_CATEGORY_KEYWORDS = [
    ("Auth", ("auth", "login", "logout")),
    ("Attendance", ("attendance", "punch")),
    ("Leave", ("leave", "holiday")),
    ("Permission", ("permission",)),
    ("OD", ("onduty", "on-duty", "on_duty")),
    ("Expense", ("expense",)),
    ("Payroll", ("payslip", "payroll")),
    ("Manufacturing", ("mrp", "manufacturing", "workorder", "production")),
    ("Inventory", ("stock", "inventory")),
    ("Purchase", ("purchase",)),
    ("Sales", ("sale",)),
    ("Quality", ("quality",)),
    ("Maintenance", ("maintenance",)),
    ("Employee", ("hrms", "employee", "profile")),
]


def guess_category(path):
    lowered = (path or "").lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(k in lowered for k in keywords):
            return category
    return "Custom"


def guess_auth_method(path, auth_value):
    if "/api/v1/hrms/" in (path or ""):
        return "none" if (path or "").endswith("/auth/login") else "employee_token"
    if (auth_value or "") in ("user", "public"):
        return "web_session"
    return "web_session"


# AST-based @http.route extraction (robust vs decorator formatting).
def scan_source_file(source_path: Path):
    found = []
    try:
        tree = ast.parse(source_path.read_text(encoding="utf-8", errors="ignore"))
    except SyntaxError:
        return found
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue
            func = decorator.func
            is_route = (
                (isinstance(func, ast.Attribute) and func.attr == "route")
                or (isinstance(func, ast.Name) and func.id == "route")
            )
            if not is_route:
                continue
            if not decorator.args or not isinstance(decorator.args[0], ast.Constant):
                continue
            route_path = str(decorator.args[0].value)
            kwargs = {kw.arg: kw.value for kw in decorator.keywords if kw.arg}
            methods = ["GET"]
            if "methods" in kwargs and isinstance(kwargs["methods"], (ast.List, ast.Tuple)):
                methods = [elt.value for elt in kwargs["methods"].elts
                           if isinstance(elt, ast.Constant) and isinstance(elt.value, str)]
            auth_value = ""
            if "auth" in kwargs and isinstance(kwargs["auth"], ast.Constant):
                auth_value = str(kwargs["auth"].value)
            for method in methods:
                found.append({
                    "path": route_path, "method": method.upper(),
                    "name": f"{method.upper()} {route_path} ({source_path.name}:{node.name})",
                    "auth_method": guess_auth_method(route_path, auth_value),
                    "module": guess_category(route_path),
                })
    return found


def scan_addon_directory(root):
    """Walk a directory tree of .py files; return de-duplicated route dicts."""
    root = Path(root)
    results = {}
    for py_file in sorted(root.rglob("*.py")):
        if "__pycache__" in py_file.parts or py_file.name == "__manifest__.py":
            continue
        for entry in scan_source_file(py_file):
            results[(entry["method"], entry["path"])] = entry
    return list(results.values())


def _upsert_discovered(entries, environment, source):
    created = updated = 0
    for entry in entries:
        defaults = {
            "name": entry["name"][:200], "module": entry.get("module", "Custom"),
            "auth_method": entry.get("auth_method", "web_session"),
            "source": source, "is_active": False,  # drafts until reviewed/activated
        }
        qs = APIEndpoint.objects.filter(path=entry["path"], method=entry["method"], is_deleted=False)
        qs = qs.filter(environment=environment) if environment else qs.filter(environment__isnull=True)
        existing = qs.first()
        if existing:
            for key, value in defaults.items():
                setattr(existing, key, value)
            existing.save(update_fields=list(defaults) + ["updated_at"])
            updated += 1
        else:
            APIEndpoint.objects.create(
                environment=environment, path=entry["path"], method=entry["method"], **defaults)
            created += 1
    return {"created": created, "updated": updated, "found": len(entries)}


def discover_from_source(root, environment=None):
    return _upsert_discovered(scan_addon_directory(root), environment, "discovery-static")


def import_openapi_json(data: bytes, environment=None, filename="openapi.json"):
    try:
        spec = json.loads(data.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError(f"OpenAPI file is not valid JSON: {exc}") from exc
    paths = spec.get("paths") if isinstance(spec, dict) else None
    if not isinstance(paths, dict):
        raise ValueError("OpenAPI JSON has no 'paths' object.")
    entries = []
    for path, operations in paths.items():
        if not isinstance(operations, dict):
            continue
        for method, operation in operations.items():
            if method.upper() not in ("GET", "POST", "PATCH", "PUT", "DELETE"):
                continue
            label = ""
            if isinstance(operation, dict):
                label = operation.get("summary") or operation.get("operationId") or ""
            entries.append({
                "path": path, "method": method.upper(),
                "name": (label or f"{method.upper()} {path}")[:200],
                "auth_method": "web_session", "module": guess_category(path),
            })
    result = _upsert_discovered(entries, environment, "discovery-openapi")
    result["file"] = filename
    return result

"""Uniform platform API envelope: {"success", "message", "data", "errors"}.

Every APIView returns through these helpers (or the paginator / exception
handler in this package) — never hand-built response shapes.
"""
from rest_framework.response import Response


def success_response(message="OK", data=None, status=200):
    return Response(
        {"success": True, "message": message, "data": data if data is not None else {}, "errors": None},
        status=status,
    )


def error_response(message="Request failed.", errors=None, status=400):
    return Response(
        {"success": False, "message": message, "data": {}, "errors": errors if errors is not None else {"detail": message}},
        status=status,
    )

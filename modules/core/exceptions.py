"""Centralized exception handling -> uniform envelope.

DRF errors, Django ValidationError, PermissionDenied and Http404 are all
mapped here so APIViews never hand-build error responses.
"""
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


def _envelope(status, message, errors):
    return Response(
        {"success": False, "message": message, "data": {}, "errors": errors},
        status=status,
    )


def custom_exception_handler(exc, context):
    if isinstance(exc, Http404):
        return _envelope(404, "Not found.", {"detail": "Not found."})
    if isinstance(exc, PermissionDenied):
        return _envelope(403, "Permission denied.", {"detail": "Permission denied."})
    if isinstance(exc, ValidationError):
        messages = list(exc.messages) if hasattr(exc, "messages") else [str(exc)]
        return _envelope(400, "Validation failed.", {"detail": messages})

    response = drf_exception_handler(exc, context)
    if response is None:
        if isinstance(exc, APIException):
            return _envelope(exc.status_code, str(exc.detail), {"detail": str(exc.detail)})
        return None  # unhandled -> Django 500 handling (logged server-side)

    detail = response.data
    if isinstance(detail, dict) and "detail" in detail and len(detail) == 1:
        message = str(detail["detail"])
        errors = {"detail": message}
    elif isinstance(detail, dict):
        first = next(iter(detail.values()), "Request failed.")
        message = str(first[0]) if isinstance(first, list) and first else str(first)
        errors = detail
    else:
        message = "Request failed."
        errors = {"detail": str(detail)}
    response.data = {"success": False, "message": message, "data": {}, "errors": errors}
    return response

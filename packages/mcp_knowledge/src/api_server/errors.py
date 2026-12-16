# Copyright 2026 NXP
#
# NXP Proprietary. This software is owned or controlled by NXP and may
# only be used strictly in accordance with the applicable license terms.
# By expressly accepting such terms or by downloading, installing,
# activating and/or otherwise using the software, you are agreeing that
# you have read, and that you agree to comply with and are bound by,
# such license terms.  If you do not agree to be bound by the applicable
# license terms, then you may not retain, install, activate or otherwise
# use the software.

"""Centralized mapping from internal exceptions to HTTP responses."""
from __future__ import annotations

from fastapi import HTTPException, status

from .operations.registry import UnknownOperationError
from .operations.store import InvalidTransitionError, OperationNotFoundError


def to_http_exception(exc: Exception) -> HTTPException:
    """Translate a known internal exception into an :class:`HTTPException`.

    Unknown exception types fall back to ``500 Internal Server Error`` with
    the exception message - callers should still log the original traceback
    before calling this.
    """
    if isinstance(exc, UnknownOperationError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, OperationNotFoundError):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown operation_id: {exc.args[0]!r}",
        )
    if isinstance(exc, InvalidTransitionError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, (ValueError, FileNotFoundError)):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))

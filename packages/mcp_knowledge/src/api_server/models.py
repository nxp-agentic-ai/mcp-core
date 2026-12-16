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

"""Pydantic request/response models and the operation lifecycle enum.

These models are transport-level only; they never embed LanceDB/embedding
business logic. See ``operations/`` for the transport-independent runtime
(:class:`OperationContext`, :class:`OperationStore`).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class OperationState(str, Enum):
    """Lifecycle states of an asynchronous operation.

    Allowed transitions (enforced by :class:`~api_server.operations.store.OperationStore`):

    * ``PENDING``   -> ``RUNNING`` | ``CANCELLED``
    * ``RUNNING``   -> ``SUCCEEDED`` | ``FAILED`` | ``CANCELLED``
    * ``SUCCEEDED``, ``FAILED``, ``CANCELLED`` are terminal: no further
      transition is permitted out of them.
    """

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"

    @property
    def is_terminal(self) -> bool:
        return self in (
            OperationState.SUCCEEDED,
            OperationState.FAILED,
            OperationState.CANCELLED,
        )


# Transition table: current state -> set of states it may move to.
ALLOWED_TRANSITIONS: dict[OperationState, frozenset[OperationState]] = {
    OperationState.PENDING: frozenset(
        {OperationState.RUNNING, OperationState.CANCELLED}
    ),
    OperationState.RUNNING: frozenset(
        {
            OperationState.SUCCEEDED,
            OperationState.FAILED,
            OperationState.CANCELLED,
        }
    ),
    OperationState.SUCCEEDED: frozenset(),
    OperationState.FAILED: frozenset(),
    OperationState.CANCELLED: frozenset(),
}


def new_operation_id() -> str:
    """Return a new unique operation id."""
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OperationError(BaseModel):
    """Structured error payload attached to a failed operation."""

    type: str = Field(..., description="Exception class name.")
    message: str = Field(..., description="Human-readable error message.")
    detail: str | None = Field(
        default=None, description="Optional extended detail / traceback summary."
    )


class OperationRecord(BaseModel):
    """Full lifecycle record of an operation (sync or async).

    This is the canonical, transport-independent representation stored in
    an :class:`~api_server.operations.store.OperationStore` and returned by
    the ``GET /api/operations/{operation_id}`` endpoint.
    """

    operation_id: str
    operation_name: str
    state: OperationState = OperationState.PENDING
    status_message: str | None = None
    progress: float | None = Field(
        default=None, ge=0.0, le=1.0, description="Optional progress in [0.0, 1.0]."
    )
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    params: dict[str, Any] = Field(
        default_factory=dict, description="Parameters the operation was started with."
    )
    result: Any | None = None
    error: OperationError | None = None

    model_config = {"arbitrary_types_allowed": True}


class OperationRequest(BaseModel):
    """Request body for both the sync and async execution endpoints."""

    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Keyword arguments forwarded to the registered operation function.",
    )


class SyncOperationResponse(BaseModel):
    """Response body for ``POST /api/operations/{name}/sync``."""

    operation_id: str
    operation_name: str
    state: OperationState
    result: Any | None = None
    error: OperationError | None = None


class AsyncOperationAccepted(BaseModel):
    """Response body for ``POST /api/operations/{name}/async``."""

    operation_id: str
    operation_name: str
    state: OperationState


class CancelResponse(BaseModel):
    """Response body for ``POST /api/operations/{operation_id}/cancel``."""

    operation_id: str
    state: OperationState
    cancellation_requested: bool

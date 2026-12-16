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

"""HTTP routes for the sync/async operation execution model.

Routes:

* ``POST /api/operations/{name}/sync``        - execute and return the result inline.
* ``POST /api/operations/{name}/async``       - start the operation, return an operation_id immediately.
* ``GET  /api/operations/{operation_id}``     - poll for the latest state/status/progress/result.
* ``POST /api/operations/{operation_id}/cancel`` - request cooperative cancellation.

Both the sync and async routes resolve the operation function from the same
:class:`~api_server.operations.registry.OperationRegistry`, so there is only
ever one implementation of each operation.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter


from ..errors import to_http_exception
from ..models import (
    AsyncOperationAccepted,
    CancelResponse,
    OperationError,
    OperationRecord,
    OperationRequest,
    OperationState,
    SyncOperationResponse,
    new_operation_id,
)
from ..operations.context import OperationCancelledError
from ..operations.registry import OperationRegistry
from ..operations.runner import OperationRunner
from ..operations.store import OperationStore
from nxp.mcp.knowledge.metadata import MCP_SERVER_NAME

logger = logging.getLogger(f"{MCP_SERVER_NAME}.api")


def build_operations_router(
    registry: OperationRegistry,
    store: OperationStore,
    runner: OperationRunner,
) -> APIRouter:
    """Build the ``/api/operations`` router wired to the given components."""
    router = APIRouter(prefix="/api/operations", tags=["operations"])

    @router.post("/{name}/sync", response_model=SyncOperationResponse)
    async def run_sync(name: str, body: OperationRequest | None = None) -> SyncOperationResponse:
        params = (body or OperationRequest()).params
        try:
            spec = registry.get(name)
        except Exception as exc:  # noqa: BLE001
            raise to_http_exception(exc) from exc

        operation_id = new_operation_id()
        store.create(operation_id, name, params)
        try:
            result = await runner.run_sync(operation_id, spec, params)
        except OperationCancelledError:
            record = store.get(operation_id)
            return SyncOperationResponse(
                operation_id=operation_id,
                operation_name=name,
                state=record.state,
            )
        except Exception as exc:  # noqa: BLE001
            record = store.get(operation_id)
            return SyncOperationResponse(
                operation_id=operation_id,
                operation_name=name,
                state=record.state,
                error=record.error
                or OperationError(type=type(exc).__name__, message=str(exc)),
            )
        return SyncOperationResponse(
            operation_id=operation_id,
            operation_name=name,
            state=OperationState.SUCCEEDED,
            result=result,
        )

    @router.post(
        "/{name}/async",
        response_model=AsyncOperationAccepted,
        status_code=202,
    )
    async def run_async(name: str, body: OperationRequest | None = None) -> AsyncOperationAccepted:
        params = (body or OperationRequest()).params
        try:
            spec = registry.get(name)
        except Exception as exc:  # noqa: BLE001
            raise to_http_exception(exc) from exc

        operation_id = new_operation_id()
        store.create(operation_id, name, params)
        runner.schedule_async(operation_id, spec, params)
        return AsyncOperationAccepted(
            operation_id=operation_id, operation_name=name, state=OperationState.PENDING
        )

    @router.get("", response_model=list[OperationRecord])
    async def list_operations(
        name: str | None = None, state: str | None = None
    ) -> list[OperationRecord]:
        """List operations, optionally filtered by name and/or state.

        ``state`` may be a comma-separated list (e.g. ``PENDING,RUNNING``).
        """
        states = {s.strip().upper() for s in state.split(",")} if state else None
        records = store.list()
        if name:
            records = [r for r in records if r.operation_name == name]
        if states:
            records = [r for r in records if r.state.value in states]
        return sorted(records, key=lambda r: r.created_at)

    @router.get("/{operation_id}", response_model=OperationRecord)
    async def get_operation(operation_id: str) -> OperationRecord:
        try:
            return store.get(operation_id)
        except Exception as exc:  # noqa: BLE001
            raise to_http_exception(exc) from exc

    @router.post("/{operation_id}/cancel", response_model=CancelResponse)
    async def cancel_operation(operation_id: str) -> CancelResponse:
        try:
            record = store.get(operation_id)
        except Exception as exc:  # noqa: BLE001
            raise to_http_exception(exc) from exc
        requested = store.request_cancellation(operation_id)
        return CancelResponse(
            operation_id=operation_id,
            state=record.state,
            cancellation_requested=requested,
        )

    return router

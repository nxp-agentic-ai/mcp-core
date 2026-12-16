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

"""Executes registered operations without ever blocking the event loop.

Both the ``/sync`` and ``/async`` routes go through :class:`OperationRunner`
so they share identical execution semantics:

* A plain ``def`` operation is always executed in a worker thread
  (``anyio.to_thread.run_sync`` under the hood, which FastAPI/Starlette
  already depends on) so a slow/blocking call (e.g. embedding generation,
  LanceDB I/O) never stalls the asyncio event loop.
* An ``async def`` operation is awaited directly on the event loop.

For the ``/sync`` endpoint the call is awaited inline and the HTTP response
only returns once it completes. For the ``/async`` endpoint the same call is
scheduled as a background ``asyncio`` task; the operation record is updated
as the task progresses and the HTTP response returns immediately with the
``operation_id``.
"""
from __future__ import annotations

import asyncio
import logging
import time
import traceback

import anyio

from ..models import OperationError, OperationState
from .context import OperationCancelledError, OperationContext
from .registry import OperationSpec
from .store import OperationStore
from nxp.mcp.knowledge.metadata import MCP_SERVER_NAME

logger = logging.getLogger(f"{MCP_SERVER_NAME}.api")


class OperationRunner:
    """Runs :class:`OperationSpec` callables against an :class:`OperationStore`."""

    def __init__(self, store: OperationStore) -> None:
        self._store = store

    # ------------------------------------------------------------------
    # Shared call helper
    # ------------------------------------------------------------------

    async def _call(self, spec: OperationSpec, params: dict, ctx: OperationContext | None):
        kwargs = dict(params)
        if spec.accepts_ctx:
            kwargs["ctx"] = ctx
        if spec.is_coroutine:
            return await spec.func(**kwargs)
        # Plain sync function: never block the event loop.
        return await anyio.to_thread.run_sync(lambda: spec.func(**kwargs))

    @staticmethod
    def _error_payload(exc: Exception) -> OperationError:
        return OperationError(
            type=type(exc).__name__,
            message=str(exc),
            detail="".join(traceback.format_exception_only(type(exc), exc)).strip(),
        )

    # ------------------------------------------------------------------
    # Synchronous execution mode
    # ------------------------------------------------------------------

    async def run_sync(self, operation_id: str, spec: OperationSpec, params: dict):
        """Execute *spec* inline and return its result (or raise).

        The operation record transitions PENDING -> RUNNING -> (SUCCEEDED |
        FAILED | CANCELLED) exactly as it would for the async path; the
        caller just also gets the result back in the same HTTP response.
        """
        ctx = OperationContext(operation_id, self._store) if spec.accepts_ctx else None
        self._store.update(operation_id, state=OperationState.RUNNING)
        t0 = time.monotonic()
        logger.debug("Operation %r (%s) started [sync] params=%s", spec.name, operation_id, repr(params)[:200])
        try:
            result = await self._call(spec, params, ctx)
        except OperationCancelledError:
            logger.debug("Operation %r (%s) cancelled after %.2fs", spec.name, operation_id, time.monotonic() - t0)
            self._store.update(operation_id, state=OperationState.CANCELLED)
            raise
        except Exception as exc:  # noqa: BLE001 - surfaced as a structured error
            logger.exception("Operation %r (%s) failed", spec.name, operation_id)
            self._store.update(
                operation_id, state=OperationState.FAILED, error=self._error_payload(exc)
            )
            raise
        else:
            logger.debug("Operation %r (%s) succeeded in %.2fs", spec.name, operation_id, time.monotonic() - t0)
            self._store.update(
                operation_id, state=OperationState.SUCCEEDED, result=result, progress=1.0
            )
            return result

    # ------------------------------------------------------------------
    # Asynchronous (background) execution mode
    # ------------------------------------------------------------------

    def schedule_async(self, operation_id: str, spec: OperationSpec, params: dict) -> None:
        """Fire-and-track *spec* as a background asyncio task.

        Safe to call from an async route handler: creates the task on the
        currently running event loop and returns immediately without
        awaiting it.
        """
        task = asyncio.ensure_future(self._run_background(operation_id, spec, params))
        # Prevent "Task exception was never retrieved" warnings; errors are
        # already captured into the operation record inside _run_background.
        task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)

    async def _run_background(self, operation_id: str, spec: OperationSpec, params: dict) -> None:
        ctx = OperationContext(operation_id, self._store) if spec.accepts_ctx else None
        t0 = time.monotonic()
        try:
            self._store.update(operation_id, state=OperationState.RUNNING)
            logger.debug("Operation %r (%s) started [async] params=%s", spec.name, operation_id, repr(params)[:200])
            result = await self._call(spec, params, ctx)
        except OperationCancelledError:
            logger.debug("Operation %r (%s) cancelled after %.2fs", spec.name, operation_id, time.monotonic() - t0)
            self._store.update(operation_id, state=OperationState.CANCELLED)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Operation %r (%s) failed", spec.name, operation_id)
            self._store.update(
                operation_id, state=OperationState.FAILED, error=self._error_payload(exc)
            )
        else:
            logger.debug("Operation %r (%s) succeeded in %.2fs", spec.name, operation_id, time.monotonic() - t0)
            self._store.update(
                operation_id, state=OperationState.SUCCEEDED, result=result, progress=1.0
            )


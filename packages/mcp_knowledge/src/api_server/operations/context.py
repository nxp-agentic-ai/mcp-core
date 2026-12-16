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

"""Transport-independent :class:`OperationContext`.

``OperationContext`` is the only thing an operation function needs to know
about in order to report progress and observe cooperative cancellation. It
has no dependency on FastAPI, Starlette, or HTTP of any kind, so the same
operation functions can be reused from a CLI, a test, or (as today) the
FastMCP tools in ``nxp.mcp.knowledge.tools`` - only the adapter that calls
them needs to pass a context.

Usage inside an existing / new operation function::

    def ingest_path(path: str, corpus: str | None = None, ctx: OperationContext | None = None):
        if ctx:
            ctx.set_status("Opening LanceDB table")
        ...
        for i, file in enumerate(files):
            if ctx and ctx.is_cancelled():
                raise OperationCancelledError()
            if ctx:
                ctx.update(status=f"Processing document {i + 1} of {len(files)}", progress=(i + 1) / len(files))
            ...

Passing ``ctx`` is entirely optional: the
:class:`~api_server.operations.registry.OperationRegistry` introspects the
target callable's signature and only supplies ``ctx`` when the function
declares a parameter literally named ``ctx``. Plain functions with no such
parameter work unchanged - this is how existing LanceDB-backed functions
(e.g. :meth:`nxp.mcp.knowledge.ingestion.pipeline.IngestionPipeline.ingest_path`)
can be called through the same registry without modification.
"""
from __future__ import annotations

from .store import OperationStore


class OperationCancelledError(Exception):
    """Raised by cooperative operations to signal they honored a cancel request.

    The runner catches this exception and transitions the operation to
    ``CANCELLED`` instead of ``FAILED``.
    """


class OperationContext:
    """Handle passed into an operation function to report progress / status.

    Args:
        operation_id: Id of the operation this context is bound to.
        store:        The :class:`OperationStore` backing this operation.
    """

    __slots__ = ("_operation_id", "_store")

    def __init__(self, operation_id: str, store: OperationStore) -> None:
        self._operation_id = operation_id
        self._store = store

    @property
    def operation_id(self) -> str:
        return self._operation_id

    def set_status(self, message: str) -> None:
        """Record a new human-readable status message (e.g. "Generating embeddings")."""
        self._store.update(self._operation_id, status_message=message)

    def set_progress(self, value: float) -> None:
        """Record a new progress value.

        Args:
            value: Progress in the inclusive range [0.0, 1.0].
        """
        if not (0.0 <= value <= 1.0):
            raise ValueError(f"progress must be in [0.0, 1.0], got {value}")
        self._store.update(self._operation_id, progress=value)

    def update(self, status: str | None = None, progress: float | None = None) -> None:
        """Record a status message and/or progress value in a single call."""
        if progress is not None and not (0.0 <= progress <= 1.0):
            raise ValueError(f"progress must be in [0.0, 1.0], got {progress}")
        self._store.update(self._operation_id, status_message=status, progress=progress)

    def is_cancelled(self) -> bool:
        """Return True if a cancellation has been requested for this operation.

        Cooperative only: the operation function must check this itself at
        reasonable intervals (e.g. once per document / per batch) and stop
        on its own - the runner never force-terminates a running thread.
        """
        return self._store.is_cancellation_requested(self._operation_id)

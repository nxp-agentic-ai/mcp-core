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

"""Thread-safe operation store abstraction.

``OperationStore`` is the single place that owns operation state. No other
module in this package should keep its own dict of operations - routers,
the runner, and :class:`~api_server.operations.context.OperationContext`
all go through this interface so that the storage backend can be swapped
(e.g. for a Redis- or database-backed implementation) without touching
calling code.

Limitations of :class:`InMemoryOperationStore` (documented here, and in
``api_server/README.md``):

* State is lost on process restart - there is no persistence.
* State is **not** shared across multiple worker processes. If the server
  is run with more than one uvicorn/gunicorn worker, a poll for an
  operation created on worker A may 404 on worker B. Run with a single
  worker process for now (see README), or implement a shared backend
  (Redis, a database table, ...) behind this same :class:`OperationStore`
  interface before scaling horizontally.
"""
from __future__ import annotations

import threading
from abc import ABC, abstractmethod

from ..models import ALLOWED_TRANSITIONS, OperationError, OperationRecord, OperationState, utcnow


class _Unset:
    """Type of the :data:`UNSET` sentinel (separates "not given" from ``None``)."""

    def __repr__(self) -> str:
        return "UNSET"


UNSET = _Unset()


class OperationNotFoundError(KeyError):
    """Raised when an operation id is not present in the store."""


class InvalidTransitionError(ValueError):
    """Raised when an illegal lifecycle state transition is attempted."""

    def __init__(self, current: OperationState, requested: OperationState) -> None:
        super().__init__(
            f"Cannot transition operation from {current.value!r} to {requested.value!r}"
        )
        self.current = current
        self.requested = requested


class OperationStore(ABC):
    """Abstract contract for storing and mutating :class:`OperationRecord`."""

    @abstractmethod
    def create(
        self, operation_id: str, operation_name: str, params: dict | None = None
    ) -> OperationRecord:
        """Create and persist a new PENDING operation record."""

    @abstractmethod
    def get(self, operation_id: str) -> OperationRecord:
        """Return the current record for *operation_id*.

        Raises:
            OperationNotFoundError: if no such operation exists.
        """

    @abstractmethod
    def update(
        self,
        operation_id: str,
        *,
        state: OperationState | None = None,
        status_message: str | None = None,
        progress: float | None = None,
        result=UNSET,
        error: OperationError | None | _Unset = UNSET,
    ) -> OperationRecord:
        """Apply a partial update to an operation record.

        ``result`` and ``error`` default to the :data:`UNSET` sentinel, so an
        explicit ``None`` is stored (e.g. an operation that returns ``None``).

        Only the fields explicitly given are mutated; everything else is
        retained. When *state* is supplied and differs from the current
        state, the transition is validated against
        :data:`~api_server.models.ALLOWED_TRANSITIONS` and
        :class:`InvalidTransitionError` is raised if illegal (including any
        attempt to move out of a terminal state).

        Raises:
            OperationNotFoundError: if no such operation exists.
            InvalidTransitionError: if the requested state transition is
                not permitted.
        """

    @abstractmethod
    def request_cancellation(self, operation_id: str) -> bool:
        """Flag *operation_id* for cooperative cancellation.

        Returns:
            ``True`` if the flag was set (operation existed and was not
            already terminal), ``False`` otherwise. Does not itself change
            the recorded lifecycle state - the running operation must
            observe the flag via
            :meth:`~api_server.operations.context.OperationContext.is_cancelled`
            and transition itself to ``CANCELLED``.
        """

    @abstractmethod
    def is_cancellation_requested(self, operation_id: str) -> bool:
        """Return whether cancellation has been requested for *operation_id*."""

    @abstractmethod
    def list(self) -> list[OperationRecord]:
        """Return a snapshot list of every stored operation record."""


class InMemoryOperationStore(OperationStore):
    """In-process, thread-safe :class:`OperationStore` backed by a dict.

    Safe to share across the asyncio event loop and worker threads within a
    single server process. See the module docstring for the limitations of
    this backend regarding restarts and multiple worker processes.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict[str, OperationRecord] = {}
        self._cancel_flags: dict[str, bool] = {}

    def create(
        self, operation_id: str, operation_name: str, params: dict | None = None
    ) -> OperationRecord:
        record = OperationRecord(
            operation_id=operation_id,
            operation_name=operation_name,
            state=OperationState.PENDING,
            params=dict(params or {}),
        )
        with self._lock:
            if operation_id in self._records:
                raise ValueError(f"Operation id already exists: {operation_id!r}")
            self._records[operation_id] = record
            self._cancel_flags[operation_id] = False
        return record.model_copy()

    def get(self, operation_id: str) -> OperationRecord:
        with self._lock:
            record = self._records.get(operation_id)
            if record is None:
                raise OperationNotFoundError(operation_id)
            return record.model_copy()

    def update(
        self,
        operation_id: str,
        *,
        state: OperationState | None = None,
        status_message: str | None = None,
        progress: float | None = None,
        result=UNSET,
        error: OperationError | None | _Unset = UNSET,
    ) -> OperationRecord:
        with self._lock:
            record = self._records.get(operation_id)
            if record is None:
                raise OperationNotFoundError(operation_id)

            if state is not None and state != record.state:
                allowed = ALLOWED_TRANSITIONS.get(record.state, frozenset())
                if state not in allowed:
                    raise InvalidTransitionError(record.state, state)
                record.state = state

            if status_message is not None:
                record.status_message = status_message
            if progress is not None:
                record.progress = progress
            if result is not UNSET:
                record.result = result
            if error is not UNSET:
                record.error = error
            record.updated_at = utcnow()

            self._records[operation_id] = record
            return record.model_copy()

    def request_cancellation(self, operation_id: str) -> bool:
        with self._lock:
            record = self._records.get(operation_id)
            if record is None:
                return False
            if record.state.is_terminal:
                return False
            self._cancel_flags[operation_id] = True
            return True

    def is_cancellation_requested(self, operation_id: str) -> bool:
        with self._lock:
            return self._cancel_flags.get(operation_id, False)

    def list(self) -> list[OperationRecord]:
        with self._lock:
            return [r.model_copy() for r in self._records.values()]

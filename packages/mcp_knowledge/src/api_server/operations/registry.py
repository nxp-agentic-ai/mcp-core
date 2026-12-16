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

"""Shared operation registry.

A single :class:`OperationRegistry` instance is used by both the ``/sync``
and ``/async`` routes, so the exact same Python callables run regardless of
which execution mode the client chose. Operations may be implemented either
as a normal ``def`` function or as an ``async def`` function; both are
supported transparently (see :mod:`api_server.operations.runner`).
"""
from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Any, Callable


class UnknownOperationError(KeyError):
    """Raised when an operation name is not registered."""


@dataclass(frozen=True, slots=True)
class OperationSpec:
    """A registered operation: its callable plus pre-computed call metadata."""

    name: str
    func: Callable[..., Any]
    is_coroutine: bool
    accepts_ctx: bool
    description: str | None = None


def _accepts_ctx_param(func: Callable[..., Any]) -> bool:
    """Return True if *func* declares a parameter literally named ``ctx``."""
    try:
        sig = inspect.signature(func)
    except (TypeError, ValueError):
        return False
    return "ctx" in sig.parameters


class OperationRegistry:
    """Maps operation names to callables, shared across sync and async routes."""

    def __init__(self) -> None:
        self._specs: dict[str, OperationSpec] = {}

    def register(
        self,
        name: str,
        func: Callable[..., Any],
        *,
        description: str | None = None,
    ) -> OperationSpec:
        """Register *func* under *name*.

        *func* may be a regular function or an ``async def`` coroutine
        function. Its signature is introspected once at registration time to
        determine whether it accepts an optional ``ctx`` keyword argument.
        """
        spec = OperationSpec(
            name=name,
            func=func,
            is_coroutine=inspect.iscoroutinefunction(func),
            accepts_ctx=_accepts_ctx_param(func),
            description=description or inspect.getdoc(func),
        )
        self._specs[name] = spec
        return spec

    def get(self, name: str) -> OperationSpec:
        spec = self._specs.get(name)
        if spec is None:
            raise UnknownOperationError(
                f"Unknown operation {name!r}. Registered: {sorted(self._specs)}"
            )
        return spec

    def names(self) -> list[str]:
        return sorted(self._specs)

    def __contains__(self, name: str) -> bool:
        return name in self._specs

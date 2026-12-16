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

"""Abstract provider classes for the install layer.

Provides the provider contract and a command-execution base. Concrete
installer types (exe, p2, ...) live in their own modules and own their options.

A product package contributes a provider by subclassing one of the
bases below and declaring class constants plus ``offers()``; it never
writes subprocess, property-file or command-construction code of its own.

Hierarchy (from most abstract to most concrete):

* :class:`InstallProvider`       - contract every provider implements.
* :class:`CommandProvider`       - installs by running an external command.
* :class:`GuidanceProvider`      - returns instructions when automation
  is not possible.
"""

from __future__ import annotations

import logging
import os
import subprocess
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, ClassVar, Generic, Sequence, TypeVar, cast

from ..models.enums import InstallDelivery, InstallMethod, InstallStatus
from ..models.framework import (
    InstallOffer,
    InstallRequest,
    InstallResult,
)
from ..models.framework.command import InstallCommand, ResultCommand
from ..models.framework.context import InstallContext, InstallRoute
from ..source import SourceLookup
from ..admin import (
    ADMIN_PROMPT_WARNING,
    UAC_DECLINED_CODE,
    UAC_DECLINED_ERROR,
    elevated_command,
    is_elevated,
)
from ..platform import ALL_PLATFORMS

logger = logging.getLogger(__name__)

# How much captured output to keep in the result envelope.
_OUTPUT_TAIL_CHARS = 4000


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not delete temporary file. path=%s", path)


def _tail(text: str | None) -> str:
    if not text:
        return ""
    return text[-_OUTPUT_TAIL_CHARS:]


# ---------------------------------------------------------------------------
# Type variables for the generic provider contract
# ---------------------------------------------------------------------------

TReq = TypeVar("TReq", bound=InstallRequest)
TRes = TypeVar("TRes", bound=InstallResult)


class InstallProvider(ABC, Generic[TReq, TRes]):
    """Abstract contract every install provider implements.

    Subclasses declare what component(s) they handle, how they deliver
    them, and implement ``offers()`` and ``install()``.
    """

    # ClassVar cannot hold type variables; subclasses narrow these to TReq / TRes.
    REQUEST_TYPE: ClassVar[type[InstallRequest]] = InstallRequest
    RESULT_TYPE: ClassVar[type[InstallResult]] = InstallResult

    PROVIDER: str = ""
    DISPLAY_NAME: str = ""
    DOWNLOAD_URL: str = ""
    NOTES: str = ""
    METHOD: InstallMethod = InstallMethod.GUIDANCE_ONLY
    DELIVERY: InstallDelivery = InstallDelivery.STANDALONE

    ARTIFACT_PATTERNS: tuple[str, ...] = ()
    REQUIRES_ELEVATION: bool = False

    # -- platform / delivery metadata ---------------------------------------

    PLATFORMS: ClassVar[frozenset[str]] = ALL_PLATFORMS

    def __init__(self, *, source_lookup: SourceLookup | None = None) -> None:
        if not self.PROVIDER:
            raise ValueError(f"{type(self).__name__} must define PROVIDER")
        self.source_lookup = source_lookup or (lambda *a, **kw: ([], "", ""))

    @abstractmethod
    def offers(self) -> tuple[InstallOffer, ...]:
        """Declare which components this provider can deliver, and how."""

    @abstractmethod
    def install(self, request: TReq) -> TRes:
        """Perform (or plan) one install and return the uniform envelope."""

    def uninstall(self, request: TReq) -> TRes:
        return self._result(
            request,
            InstallStatus.UNSUPPORTED,
            error=f"{self.DISPLAY_NAME or self.PROVIDER} does not support uninstall.",
        )

    @classmethod
    def recognises(cls, filename: str) -> bool:
        lowered = filename.lower()
        return any(p.lower() in lowered for p in cls.ARTIFACT_PATTERNS)

    # Option keys this provider reads from ``InstallContext.options``.
    OPTIONS: ClassVar[frozenset[str]] = frozenset()
    REJECT_UNKNOWN_OPTIONS: ClassVar[bool] = False
    # Used for an installer no other provider recognises.
    FALLBACK_FOR_UNKNOWN_EXE: ClassVar[bool] = False
    # Component that must already be installed; the install goes into it.
    HOST_COMPONENT: ClassVar[str] = ""

    def create(self, ctx: InstallContext, route: InstallRoute) -> InstallCommand[TRes]:
        """Turn a call into a ready-to-execute command; never raises on bad input."""

        base = InstallRequest(component=route.component, provider=self.PROVIDER)
        unknown = sorted(set(ctx.options) - self.OPTIONS) if self.REJECT_UNKNOWN_OPTIONS else []
        if unknown:
            return self._rejected(base, f"does not support: {', '.join(unknown)}.")
        try:
            request = cast(TReq, self.REQUEST_TYPE(**self._request_fields(ctx, route)))
        except (ValueError, TypeError) as exc:
            return self._rejected(base, str(exc))
        return ProviderCommand(self, request)

    def _rejected(self, request: InstallRequest, reason: str) -> InstallCommand[TRes]:
        name = self.DISPLAY_NAME or self.PROVIDER
        error = reason if reason[:1].isupper() else f"{name} {reason}"
        return ResultCommand(self._result(request, InstallStatus.UNSUPPORTED, error=error))

    def _request_fields(self, ctx: InstallContext, route: InstallRoute) -> dict[str, Any]:
        return {
            "component": route.component,
            "provider": self.PROVIDER,
            "wait": ctx.wait,
            "timeout_ms": ctx.timeout_ms,
            "confirm": ctx.confirm,
            "dry_run": ctx.dry_run,
        }

    # -- helpers shared by all providers ------------------------------------

    def needs_admin_prompt(self) -> bool:
        return os.name == "nt" and self.REQUIRES_ELEVATION and not is_elevated()

    def _wrong_request(self, request: InstallRequest) -> TRes | None:
        if isinstance(request, self.REQUEST_TYPE):
            return None
        return self._result(
            request,
            InstallStatus.UNSUPPORTED,
            error=(
                f"{self.DISPLAY_NAME or self.PROVIDER} expects {self.REQUEST_TYPE.__name__}, "
                f"got {type(request).__name__}."
            ),
        )

    def _result(
        self,
        request: InstallRequest,
        status: InstallStatus,
        **fields: Any,
    ) -> TRes:
        if self.needs_admin_prompt():
            fields.setdefault("warning", ADMIN_PROMPT_WARNING)
        return cast(
            TRes,
            self.RESULT_TYPE(
                status=status,
                component=request.component,
                provider=self.PROVIDER,
                method=self.METHOD,
                delivery=self.DELIVERY,
                **fields,
            ),
        )

    @property
    def supported_options(self) -> tuple[str, ...]:
        return ()


class ProviderCommand(InstallCommand[TRes], Generic[TReq, TRes]):
    """Binds a typed request to the provider that knows how to run it."""

    def __init__(self, provider: InstallProvider[TReq, TRes], request: TReq) -> None:
        self.provider = provider
        self.request = request

    @property
    def artifact(self) -> str:
        return self.request.artifact

    def execute(self) -> TRes:
        return self.provider.install(self.request)


class CommandProvider(InstallProvider[TReq, TRes]):
    """Abstract provider that installs by executing an external command."""

    def _run(
        self,
        request: TReq,
        command: Sequence[str],
        *,
        installed_path: str | None = None,
        properties_path: str | None = None,
        properties_text: str | None = None,
    ) -> TRes:
        """Execute a fully built command, honoring dry_run / confirm / wait."""

        common: dict[str, Any] = {
            "command": tuple(command),
            "properties_path": properties_path,
            "properties_text": properties_text,
        }

        if request.dry_run:
            return self._result(request, InstallStatus.REQUIRES_CONFIRMATION, **common)
        if not request.confirm:
            return self._result(
                request,
                InstallStatus.REQUIRES_CONFIRMATION,
                error=(
                    "Refusing to install without explicit confirmation. Review the "
                    "command and properties, then retry with confirm=true."
                ),
                **common,
            )

        prompt = self.needs_admin_prompt()
        launch = elevated_command(command) if prompt else list(command)
        start = time.monotonic()
        try:
            if request.wait:
                completed = subprocess.run(
                    launch,
                    capture_output=True,
                    text=True,
                    timeout=max(0, request.timeout_ms) / 1000.0,
                    check=False,
                )
                elapsed = int((time.monotonic() - start) * 1000)
                status = (
                    InstallStatus.INSTALLED
                    if completed.returncode == 0
                    else InstallStatus.FAILED
                )
                return self._result(
                    request,
                    status,
                    return_code=completed.returncode,
                    elapsed_ms=elapsed,
                    stdout=_tail(completed.stdout),
                    stderr=_tail(completed.stderr),
                    installed_path=installed_path if status is InstallStatus.INSTALLED else None,
                    error=(
                        ""
                        if status is InstallStatus.INSTALLED
                        else UAC_DECLINED_ERROR
                        if prompt and completed.returncode == UAC_DECLINED_CODE
                        else f"Installer exited with code {completed.returncode}."
                    ),
                    **common,
                )

            subprocess.Popen(
                launch,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
            return self._result(
                request,
                InstallStatus.STARTED,
                elapsed_ms=int((time.monotonic() - start) * 1000),
                error="Installer started detached; completion was not awaited.",
                **common,
            )
        except subprocess.TimeoutExpired:
            return self._result(
                request,
                InstallStatus.FAILED,
                elapsed_ms=int((time.monotonic() - start) * 1000),
                error=(
                    f"Installer did not finish within {request.timeout_ms} ms"
                    + (", or the administrator prompt was not answered." if prompt else ".")
                ),
                **common,
            )
        except OSError as exc:
            return self._result(
                request,
                InstallStatus.FAILED,
                elapsed_ms=int((time.monotonic() - start) * 1000),
                error=f"Failed to launch installer: {exc}",
                **common,
            )


class GuidanceProvider(InstallProvider[InstallRequest, InstallResult]):
    """Provider that returns instructions when automation is not possible."""

    METHOD = InstallMethod.GUIDANCE_ONLY

    # -- platform / delivery metadata ---------------------------------------

    PLATFORMS: ClassVar[frozenset[str]] = ALL_PLATFORMS

    def install(self, request: InstallRequest) -> InstallResult:
        guidance = self.NOTES or (
            f"{self.DISPLAY_NAME or self.PROVIDER} must be installed manually."
        )
        if self.DOWNLOAD_URL:
            guidance = f"{guidance} Download: {self.DOWNLOAD_URL}"
        return self._result(request, InstallStatus.GUIDANCE_ONLY, guidance=guidance)

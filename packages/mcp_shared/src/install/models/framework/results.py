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

"""Framework-level result envelopes.

Every provider returns an :class:`InstallResult` (or subclass) regardless of
the install method, so an agent can reason about *what* happened without
knowing *which* provider was used.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..enums import InstallDelivery, InstallMethod, InstallStatus
from .interaction import InstallQuestion
from .offers import SourceCandidate


@dataclass(frozen=True, slots=True)
class InstallResult:
    """Outcome envelope common to every provider and method.

    Method-specific fields live in subclasses; ``to_dict`` is extended by each
    of them so the serialised envelope stays uniform at the top level.
    """

    status: InstallStatus
    component: str
    provider: str
    method: InstallMethod
    delivery: InstallDelivery | None = None
    elapsed_ms: int = 0
    guidance: str = ""
    error: str = ""
    # Non-blocking notice, e.g. that Windows will show an administrator prompt.
    warning: str = ""
    # Choices for REQUIRES_INSTALLER_FILE / REQUIRES_SELECTION: matching
    # installers, or the installable units an update site publishes.
    candidates: tuple[str, ...] = ()
    # Populated with REQUIRES_SOURCE: locations the user could supply. These are
    # suggestions only and are never acted on without the user choosing one.
    suggested_sources: tuple[str, ...] = ()
    # Labelled download locations for the same situation, carrying where each
    # came from and whether it needs authentication.
    sources: tuple[SourceCandidate, ...] = ()
    # What the user has to answer for this call to be retried successfully.
    questions: tuple[InstallQuestion, ...] = ()
    # One sentence telling the agent what to do with the answers.
    next_step: str = ""

    @property
    def success(self) -> bool:
        return self.status is InstallStatus.INSTALLED

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "status": str(self.status),
            "component": self.component,
            "provider": self.provider,
            "method": str(self.method),
            "elapsedMs": self.elapsed_ms,
        }
        if self.delivery is not None:
            payload["delivery"] = str(self.delivery)
        if self.guidance:
            payload["guidance"] = self.guidance
        if self.candidates:
            payload["candidates"] = list(self.candidates)
        if self.suggested_sources:
            payload["suggestedSources"] = list(self.suggested_sources)
        if self.sources:
            payload["sources"] = [c.to_dict() for c in self.sources]
        if self.questions:
            payload["questions"] = [q.to_dict() for q in self.questions]
        if self.next_step:
            payload["nextStep"] = self.next_step
        if self.warning:
            payload["warning"] = self.warning
        if self.error:
            payload["error"] = self.error
        return payload


@dataclass(frozen=True, slots=True)
class CommandResult(InstallResult):
    """Result of a provider that runs an external command."""

    command: tuple[str, ...] = ()
    properties_path: str | None = None
    properties_text: str | None = None
    return_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    installed_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = InstallResult.to_dict(self)
        if self.command:
            payload["command"] = list(self.command)
        if self.properties_path:
            payload["propertiesPath"] = self.properties_path
        if self.properties_text is not None:
            payload["propertiesText"] = self.properties_text
        if self.return_code is not None:
            payload["returnCode"] = self.return_code
        if self.stdout:
            payload["stdout"] = self.stdout
        if self.stderr:
            payload["stderr"] = self.stderr
        if self.installed_path:
            payload["installedPath"] = self.installed_path
        return payload


@dataclass(frozen=True, slots=True)
class InstallResponse:
    """Standardized response from a provider execute call.

    Wraps an :class:`InstallResult` with metadata about which provider handled
    the request, whether it was a fallback choice, and what the full attempt
    chain was when routing tried several providers.
    """

    result: InstallResult
    provider_name: str = ""
    was_fallback: bool = False
    attempts: tuple[dict[str, str], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        payload = self.result.to_dict()
        payload["providerName"] = self.provider_name
        if self.was_fallback:
            payload["wasFallback"] = True
        if self.attempts:
            payload["attempts"] = list(self.attempts)
        return payload

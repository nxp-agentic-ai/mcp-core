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

"""Installer-specific result subtypes.

These sit alongside their parameter models in :mod:`installer` so the
dependency direction flows: framework → installer → provider.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..enums import InstallMethod, InstallDelivery
from ..framework.offers import SkippedUnit
from ..framework.results import CommandResult


@dataclass(frozen=True, slots=True)
class P2InstallResult(CommandResult):
    """Result of :data:`InstallMethod.P2_UPDATE_SITE`."""

    installed_ius: tuple[str, ...] = ()
    skipped_ius: tuple[SkippedUnit, ...] = ()
    retried_missing_only: bool = False
    first_attempt_error: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload = CommandResult.to_dict(self)
        if self.installed_ius:
            payload["installedIus"] = list(self.installed_ius)
        if self.skipped_ius:
            payload["skippedIus"] = [unit.to_dict() for unit in self.skipped_ius]
        if self.retried_missing_only:
            payload["retriedMissingOnly"] = True
        if self.first_attempt_error:
            payload["firstAttemptError"] = self.first_attempt_error
        return payload


@dataclass(frozen=True, slots=True)
class ExeInstallResult(CommandResult):
    """Result of :data:`InstallMethod.EXE_INSTALLER`."""


@dataclass(frozen=True, slots=True)
class InstallAnywhereInstallResult(ExeInstallResult):
    """Result of an InstallAnywhere installer."""


@dataclass(frozen=True, slots=True)
class NsisInstallResult(ExeInstallResult):
    """Result of an NSIS installer."""

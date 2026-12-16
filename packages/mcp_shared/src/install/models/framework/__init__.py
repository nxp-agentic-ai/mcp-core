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

"""Framework-level install contracts.

These define the common envelope that every install provider produces and
consumes. Installer-specific parameters live in :mod:`installer` models.
"""

from .interaction import InstallQuestion
from .offers import InstalledSnapshot, InstallOffer, InstallPlan, SkippedUnit, SourceCandidate
from .requests import InstallRequest
from .results import (
    CommandResult,
    InstallResponse,
    InstallResult,
)

__all__ = [
    "InstallQuestion",
    "InstalledSnapshot",
    "InstallOffer",
    "InstallPlan",
    "SkippedUnit",
    "SourceCandidate",
    "InstallRequest",
    "CommandResult",
    "InstallResponse",
    "InstallResult",
]

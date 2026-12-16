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

"""Data models for the shared install layer.

Split into three logical tiers:

* **enums** — pure enumerations, no imports
* **framework** — common envelopes (InstallRequest, InstallResult, InstallOffer)
* **installer** — installer-specific parameters (GenericInstallRequest, P2InstallRequest)
               and results (ExeInstallResult, P2InstallResult)

All public names are re-exported at the top level so existing callers
continue to work.
"""

from . import enums
from .enums import (
    ArtifactKind,
    InstallDelivery,
    InstallMethod,
    InstallMode,
    InstallSource,
    InstallStatus,
    QuestionKind,
    S32DSComponent,
)
from .framework import (
    CommandResult,
    InstallOffer,
    InstallPlan,
    InstallQuestion,
    InstallRequest,
    InstallResponse,
    InstallResult,
    InstalledSnapshot,
    SkippedUnit,
    SourceCandidate,
)
from .installer import (
    ExeInstallResult,
    GenericInstallRequest,
    IaOptions,
    InstallAnywhereInstallRequest,
    InstallAnywhereInstallResult,
    IA_OPTION_NAMES,
    IA_OPTIONS_PARAM,
    NSIS_COMPONENT,
    NSIS_PROVIDER,
    NsisInstallResult,
    NsisResult,
    P2InstallRequest,
    P2InstallResult,
)
from .framework.command import InstallCommand, ResultCommand
from .framework.context import InstallContext, InstallRoute

# Keep old top-level aliases for compatibility — these are deprecated.
# Installer parameter models (legacy names):
ExeInstallRequest = GenericInstallRequest


__all__ = [
    # Enums
    "ArtifactKind",
    "InstallDelivery",
    "InstallMethod",
    "InstallMode",
    "InstallSource",
    "InstallStatus",
    "QuestionKind",
    "S32DSComponent",
    # Framework — requests
    "InstallRequest",
    "GenericInstallRequest",
    "ExeInstallRequest",  # deprecated alias
    "P2InstallRequest",
    # Framework — results
    "InstallResult",
    "InstallResponse",
    "CommandResult",
    "InstallAnywhereInstallResult",
    "NsisInstallResult",
    "ExeInstallResult",
    "P2InstallResult",  # deprecated alias (is CommandResult)
    # Framework — offers
    "InstallOffer",
    "InstallPlan",
    "SkippedUnit",
    "SourceCandidate",
    "InstalledSnapshot",
    # Framework — interaction
    "InstallQuestion",
    # Installer params
    "IaOptions",
    "InstallAnywhereInstallRequest",
    "IA_OPTION_NAMES",
    "IA_OPTIONS_PARAM",
    "InstallCommand",
    "InstallContext",
    "ResultCommand",
    "InstallRoute",
    "NSIS_COMPONENT",
    "NSIS_PROVIDER",
    "NsisResult",
    # Module reference
    "enums",
]

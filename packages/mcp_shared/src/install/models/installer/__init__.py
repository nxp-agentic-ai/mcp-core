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

"""Installer-specific parameter and result models.

Import these when building a provider that targets a specific installer
type.  The framework layer (:mod:`framework`) has the common envelope;
this layer adds installer-specific fields.
"""

from .exe import GenericInstallRequest
from .installanywhere import (
    IA_OPTION_NAMES,
    IA_OPTIONS_PARAM,
    IaOptions,
    InstallAnywhereInstallRequest,
)
from .nsis import (
    ACCEPT_LICENSE_PARAM,
    NSIS_COMPONENT,
    NSIS_PROVIDER,
    NsisInstallRequest,
    NsisResult,
)
from .p2 import P2InstallRequest
from .results import (
    ExeInstallResult,
    InstallAnywhereInstallResult,
    NsisInstallResult,
    P2InstallResult,
)

__all__ = [
    "P2InstallResult",
    # Generic EXE parameters
    "GenericInstallRequest",
    # InstallAnywhere parameters
    "IA_OPTION_NAMES",
    "IA_OPTIONS_PARAM",
    "IaOptions",
    "InstallAnywhereInstallRequest",
    # NSIS parameters and constants
    "ACCEPT_LICENSE_PARAM",
    "NSIS_COMPONENT",
    "NSIS_PROVIDER",
    "NsisInstallRequest",
    "NsisResult",
    # p2 parameters
    "P2InstallRequest",
    # Installer results
    "ExeInstallResult",
    "InstallAnywhereInstallResult",
    "NsisInstallResult",
]

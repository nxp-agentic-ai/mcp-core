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

"""NSIS-specific parameters.

NSIS extends :class:`GenericInstallRequest` with license acceptance, which
maps to the ``--accept_license_agreement`` installer flag.
"""

from __future__ import annotations

from dataclasses import dataclass

from .exe import GenericInstallRequest

NSIS_COMPONENT = "nsis-installer"
NSIS_PROVIDER = "nsis"
ACCEPT_LICENSE_PARAM = "acceptLicense"


class NsisResult:
    """Namespace for NSIS-specific result data."""

    ACCEPT_LICENSE_ARG = "--accept_license_agreement"
    LICENSE_ACCEPTED_WARNING = (
        f"The license agreement was accepted on the user's behalf "
        f"({ACCEPT_LICENSE_ARG}). Pass {ACCEPT_LICENSE_PARAM}=false to opt out."
    )


@dataclass(frozen=True, slots=True)
class NsisInstallRequest(GenericInstallRequest):
    accept_license: bool = True

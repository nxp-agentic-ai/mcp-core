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

"""Parameters specific to generic executable installers.

This is the shared superset of parameters for all EXE_INSTALLER providers
(NSIS, InstallAnywhere, etc.). Installer-specific extras go in their own
modules (e.g. :mod:`installanywhere`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from ..enums import InstallMode
from ..framework.requests import InstallRequest


@dataclass(frozen=True, slots=True)
class GenericInstallRequest(InstallRequest):
    """Parameters for a generic executable installer install."""

    installer_path: str | None = None
    install_dir: str | None = None
    mode: InstallMode = InstallMode.TYPICAL
    components: Mapping[str, bool] = field(default_factory=dict)
    extra_properties: Mapping[str, str] = field(default_factory=dict)
    installer_args: tuple[str, ...] = ()
    artifact_pattern: str = ""

    @property
    def artifact(self) -> str:
        return self.installer_path or ""

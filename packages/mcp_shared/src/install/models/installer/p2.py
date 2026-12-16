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

"""Parameters for installing an Eclipse p2 update site into S32 Design Studio."""

from __future__ import annotations

from dataclasses import dataclass

from ..framework.requests import InstallRequest


@dataclass(frozen=True, slots=True)
class P2InstallRequest(InstallRequest):
    """Inputs of :data:`InstallMethod.P2_UPDATE_SITE`."""

    s32ds_path: str | None = None
    repository: str | None = None
    # Subset to install. Empty means every root feature the site publishes.
    iu_ids: tuple[str, ...] = ()
    # Return the site's installable units for review instead of installing them.
    select_ius: bool = False

    @property
    def artifact(self) -> str:
        return self.repository or ""

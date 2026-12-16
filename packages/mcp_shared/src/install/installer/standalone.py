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

"""Base for tools that are installed into S32DS by default but also ship standalone."""

from __future__ import annotations

from ..models.enums import InstallDelivery, InstallMethod
from ..models.framework import InstallOffer
from .installanywhere import BaseInstallAnywhereProvider


class OptionalStandaloneProvider(BaseInstallAnywhereProvider):
    """Standalone route that ranks below the p2 update site."""

    COMPONENT: str = ""
    USES_PROPERTIES_FILE = False
    DISCOVER_IN_DOWNLOADS = True

    def offers(self) -> tuple[InstallOffer, ...]:
        return (
            InstallOffer(
                component=self.COMPONENT,
                provider=self.PROVIDER,
                method=InstallMethod.EXE_INSTALLER,
                delivery=InstallDelivery.STANDALONE,
                display_name=self.DISPLAY_NAME,
                supplies=frozenset({self.COMPONENT}),
                requires_elevation=True,
                download_url=self.DOWNLOAD_URL,
                notes=(
                    f"Optional standalone {self.DISPLAY_NAME} install. The default is the "
                    "S32 Design Studio update site; use this only when the user asks for "
                    "the standalone tool or no update site is available. Looks in "
                    "~/Downloads when no installer path is given."
                ),
                rank=90,
                supported_options=self.supported_options,
            ),
        )

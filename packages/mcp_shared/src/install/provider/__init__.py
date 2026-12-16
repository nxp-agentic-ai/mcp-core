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

"""Provider base classes and shared utilities.

Every product contributes an install provider by subclassing one of the
bases defined here and implementing ``offers()`` plus the provider-specific
lifecycle method.

Shared platform and elevation helpers are re-exported for convenience.
"""

from ..admin import (
    ADMIN_PROMPT_WARNING,
    UAC_DECLINED_CODE,
    UAC_DECLINED_ERROR,
    elevated_command,
    is_elevated,
)
from ..platform import (
    ALL_PLATFORMS,
    LINUX_ONLY,
    WINDOWS_ONLY,
    current_platform,
    downloads_dir,
)
from .base import CommandProvider, GuidanceProvider, InstallProvider, ProviderCommand
from .exe import ExeInstallerProvider
from .p2 import P2UpdateSiteProvider

__all__ = [
    "ADMIN_PROMPT_WARNING",
    "ALL_PLATFORMS",
    "LINUX_ONLY",
    "WINDOWS_ONLY",
    "UAC_DECLINED_CODE",
    "UAC_DECLINED_ERROR",
    "CommandProvider",
    "ExeInstallerProvider",
    "GuidanceProvider",
    "InstallProvider",
    "P2UpdateSiteProvider",
    "ProviderCommand",
    "current_platform",
    "downloads_dir",
    "elevated_command",
    "is_elevated",
]

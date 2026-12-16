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

"""Product-specific installer providers (NSIS, InstallAnywhere, optional standalone).

These classes implement ``build_command()`` and ``offers()`` for specific
installer types.  They inherit from :mod:`provider` bases.
"""

from .installanywhere import BaseInstallAnywhereProvider, IaOptions
from .nsis import NsisProvider
from .standalone import OptionalStandaloneProvider

__all__ = [
    "BaseInstallAnywhereProvider",
    "IaOptions",
    "NsisProvider",
    "OptionalStandaloneProvider",
]

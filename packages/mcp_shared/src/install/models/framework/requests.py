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

"""Framework-level request contracts.

Requests are plain typed commands: they carry data only and never parse raw
action parameters. A provider builds its own request from an
:class:`InstallContext` in ``InstallProvider.create``, which wraps it in an
:class:`InstallCommand`.
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_TIMEOUT_MS = 30 * 60 * 1000  # 30 minutes


@dataclass(frozen=True, slots=True)
class InstallRequest:
    """Base contract for every install request.

    ``dry_run`` (or an explicit ``confirm=False``) returns
    :data:`InstallStatus.REQUIRES_CONFIRMATION` instead of running the install.
    """

    component: str
    provider: str | None = None
    wait: bool = True
    timeout_ms: int = DEFAULT_TIMEOUT_MS
    confirm: bool = True
    dry_run: bool = False

    @property
    def artifact(self) -> str:
        return ""

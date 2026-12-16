# Copyright 2026 NXP
#
# NXP Proprietary. This software is owned or controlled by NXP and may
# only be used strictly in accordance with the applicable license terms.
# By expressly accepting such terms or by downloading, installing,
# activating and/or otherwise using the software, you are agreeing that
# you have read, and that you agree to comply with and are bound by,
# such license terms.
"""Windows-specific admin/UAC helpers for install providers.

Provides elevation detection and a command-wrapper that launches with
administrator rights via ``RunAs``.  On non-Windows hosts the functions
are still importable but always report ``True`` (always elevated).
"""

from __future__ import annotations

import ctypes
import os
import subprocess
from typing import Sequence

__all__ = [
    "ADMIN_PROMPT_WARNING",
    "UAC_DECLINED_CODE",
    "UAC_DECLINED_ERROR",
    "is_elevated",
    "elevated_command",
]

ADMIN_PROMPT_WARNING = (
    "This installer needs administrator rights. Windows will show an "
    "administrator prompt (UAC); accept it to continue."
)
UAC_DECLINED_CODE = 1223
UAC_DECLINED_ERROR = "Administrator rights were declined at the Windows prompt."


def _ps_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def is_elevated() -> bool:
    """Whether this process has Windows administrator rights.

    Always ``True`` on other platforms, where no UAC prompt exists.
    """

    if os.name != "nt":
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return True


def elevated_command(command: Sequence[str]) -> list[str]:
    """Wrap ``command`` so Windows requests administrator rights."""

    exe, *args = list(command)
    argument_list = f" -ArgumentList {_ps_quote(subprocess.list2cmdline(args))}" if args else ""
    script = (
        f"$p = Start-Process -FilePath {_ps_quote(exe)}{argument_list} "
        "-Verb RunAs -Wait -PassThru; exit $p.ExitCode"
    )
    return ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]

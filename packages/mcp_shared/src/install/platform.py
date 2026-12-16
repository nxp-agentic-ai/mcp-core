# Copyright 2026 NXP
#
# NXP Proprietary. This software is owned or controlled by NXP and may
# only be used strictly in accordance with the applicable license terms.
# By expressly accepting such terms or by downloading, installing,
# activating and/or otherwise using the software, you are agreeing that
# you have read, and that you agree to comply with and are bound by,
# such license terms.
"""Platform-neutral constants and helpers for the install layer.

Provides platform applicability tokens, a ``current_platform()`` shortcut, and
the default downloads directory.  These are shared by install providers that
need to express per-platform constraints or locate local artifacts.
"""

from __future__ import annotations

import os
from pathlib import Path

__all__ = [
    "ALL_PLATFORMS",
    "WINDOWS_ONLY",
    "LINUX_ONLY",
    "current_platform",
    "downloads_dir",
]

# Platform tokens used in COMPONENT_MAP and other product-specific mappings.
ALL_PLATFORMS = frozenset({"windows", "linux"})
WINDOWS_ONLY  = frozenset({"windows"})
LINUX_ONLY    = frozenset({"linux"})


def current_platform() -> str:
    """Return ``'windows'`` or ``'linux'`` for the current host."""

    return "windows" if os.name == "nt" else "linux"


def downloads_dir() -> Path:
    """The user's Downloads directory."""

    return Path.home() / "Downloads"

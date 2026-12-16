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

"""Core enumerations for the install layer.

These enums are the *only* shared type vocabulary across framework and
installer layers — they have no imports outside this file.
"""

from enum import StrEnum


class InstallMethod(StrEnum):
    """How a provider delivers a component."""

    EXE_INSTALLER = "exe_installer"
    P2_UPDATE_SITE = "p2_update_site"
    GUIDANCE_ONLY = "guidance_only"


class InstallDelivery(StrEnum):
    """Where the component ends up."""

    STANDALONE = "standalone"
    INTO_S32DS = "into_s32ds"


class InstallStatus(StrEnum):
    """Terminal or intermediate state of an install attempt."""

    INSTALLED = "installed"
    STARTED = "started"
    RUNNING = "running"
    REQUIRES_CONFIRMATION = "requires_confirmation"
    REQUIRES_INSTALLER_FILE = "requires_installer_file"
    REQUIRES_EXISTING_S32DS = "requires_existing_s32ds"
    REQUIRES_SOURCE = "requires_source"
    REQUIRES_SELECTION = "requires_selection"
    GUIDANCE_ONLY = "guidance_only"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"


class InstallMode(StrEnum):
    """Installer property preset for EXE_INSTALLER."""

    TYPICAL = "typical"
    CUSTOM = "custom"
    UPGRADE = "upgrade"


class QuestionKind(StrEnum):
    """Shape of an answer to an :class:`InstallQuestion`."""

    PATH = "path"
    CHOICE = "choice"
    MULTI_CHOICE = "multi_choice"
    CONFIRM = "confirm"


class InstallSource(StrEnum):
    """Origin of an artifact location."""

    UNKNOWN = "unknown"
    UNRESOLVED = "unresolved"
    EXPLICIT = "explicit"
    PROVIDER = "provider"
    FILE = "file"
    DIRECTORY = "directory"
    URL = "url"
    REMOTE_FILE = "remote_file"
    REPOSITORY = "repository"


class ArtifactKind(StrEnum):
    """Classification of an artifact passed to the install layer."""

    EXE = "exe"
    INSTALLER_DIR = "installer_dir"
    P2_ZIP = "p2_zip"
    P2_DIR = "p2_dir"
    REMOTE_REPOSITORY = "remote_repository"
    REMOTE_FILE = "remote_file"
    UNKNOWN = "unknown"


class S32DSComponent(StrEnum):
    """Known S32 Design Studio component name used by detection/install."""

    S32DS = "s32ds"

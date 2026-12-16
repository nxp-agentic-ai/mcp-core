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

"""InstallAnywhere-specific parameters, options, and result model.

InstallAnywhere extends :class:`GenericInstallRequest` with IA CLI options
(-D variables, -f response file, -r record, -l locale, LAX_VM, JVM heap).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from .exe import GenericInstallRequest

logger = logging.getLogger(__name__)

IA_OPTIONS_PARAM = "iaOptions"

IA_OPTION_NAMES = (
    "variables",
    "properties_path",
    "record_path",
    "locale",
    "lax_vm",
    "jvm_xms",
    "jvm_xmx",
)

_VARIABLE_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")
_JVM_SIZE = re.compile(r"^\d+[kKmMgG]?$")
_LOCALE = re.compile(r"^[A-Za-z]{2,3}([_-][A-Za-z0-9]{2,8})?$")
_BAD_CHARS = ("\r", "\n", "\0")
_RESERVED_VARIABLES = frozenset(
    {"USER_INSTALL_DIR", "UPGRADE_INSTALL", "INSTALLER_UI", "TYPICAL", "CUSTOM"}
)


@dataclass(frozen=True, slots=True)
class IaOptions:
    """InstallAnywhere command-line options (-D, -f, -r, -l, LAX_VM, -jvmxms, -jvmxmx)."""

    variables: Mapping[str, str] = field(default_factory=dict)
    properties_path: str | None = None
    record_path: str | None = None
    locale: str | None = None
    lax_vm: str | None = None
    jvm_xms: str | None = None
    jvm_xmx: str | None = None

    @classmethod
    def from_raw(cls, raw: "IaOptions | Mapping[str, Any] | None") -> "IaOptions | None":
        if isinstance(raw, IaOptions):
            return raw
        if not raw:
            return None
        return cls(
            variables=dict(raw.get("variables") or {}),
            properties_path=raw.get("propertiesPath"),
            record_path=raw.get("recordPath"),
            locale=raw.get("locale"),
            lax_vm=raw.get("laxVm"),
            jvm_xms=raw.get("jvmXms"),
            jvm_xmx=raw.get("jvmXmx"),
        )

    def used(self) -> tuple[str, ...]:
        return tuple(name for name in IA_OPTION_NAMES if getattr(self, name))


@dataclass(frozen=True, slots=True)
class InstallAnywhereInstallRequest(GenericInstallRequest):
    """Generic executable request plus IA command-line options."""

    ia_options: IaOptions | None = None

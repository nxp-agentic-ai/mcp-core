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

"""Installer-agnostic view of a ``tool.install`` call.

:class:`InstallContext` holds only what every install has. Everything else is
kept verbatim in ``options``; each provider reads the options it declares and
nothing in the framework knows what they mean.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .requests import DEFAULT_TIMEOUT_MS

COMPONENT_PARAM = "component"
PROVIDER_PARAM = "provider"
REPOSITORY_PARAM = "repository"
INSTALL_DIR_PARAM = "installDir"
S32DS_PATH_PARAM = "s32dsPath"
INSTALLED_PARAM = "installed"
DRY_RUN_PARAM = "dryRun"
CONFIRM_PARAM = "confirm"
WAIT_PARAM = "wait"
TIMEOUT_MS_PARAM = "timeoutMs"
WAIT_MS_PARAM = "waitMs"
SOURCE_PARAMS = ("sourceComponent", "installer", "path", "installerPath")

_COMMON_PARAMS = frozenset(
    {
        COMPONENT_PARAM,
        PROVIDER_PARAM,
        REPOSITORY_PARAM,
        INSTALL_DIR_PARAM,
        S32DS_PATH_PARAM,
        INSTALLED_PARAM,
        DRY_RUN_PARAM,
        CONFIRM_PARAM,
        WAIT_PARAM,
        TIMEOUT_MS_PARAM,
        WAIT_MS_PARAM,
        *SOURCE_PARAMS,
    }
)


@dataclass(frozen=True, slots=True)
class InstallContext:
    component: str = ""
    provider: str = ""
    source: str | None = None
    repository: str | None = None
    install_dir: str | None = None
    s32ds_path: str | None = None
    installed: Mapping[str, str | None] | None = None
    dry_run: bool = False
    confirm: bool = True
    wait: bool = True
    timeout_ms: int = DEFAULT_TIMEOUT_MS
    wait_ms: int | None = None
    options: Mapping[str, Any] = field(default_factory=dict)

    @property
    def target(self) -> str | None:
        return self.install_dir or self.s32ds_path

    @classmethod
    def from_params(cls, params: Mapping[str, Any]) -> "InstallContext":
        def get(key: str, default: Any = None) -> Any:
            value = params.get(key)
            return default if value is None else value

        wait_ms = get(WAIT_MS_PARAM)
        return cls(
            component=str(get(COMPONENT_PARAM, "")),
            provider=str(get(PROVIDER_PARAM, "")),
            source=next((params[k] for k in SOURCE_PARAMS if params.get(k)), None),
            repository=get(REPOSITORY_PARAM),
            install_dir=get(INSTALL_DIR_PARAM),
            s32ds_path=get(S32DS_PATH_PARAM),
            installed=get(INSTALLED_PARAM),
            dry_run=bool(get(DRY_RUN_PARAM, False)),
            confirm=bool(get(CONFIRM_PARAM, True)),
            wait=bool(get(WAIT_PARAM, True)),
            timeout_ms=int(get(TIMEOUT_MS_PARAM, DEFAULT_TIMEOUT_MS)),
            wait_ms=None if wait_ms is None else int(wait_ms),
            options={
                k: v for k, v in params.items() if k not in _COMMON_PARAMS and v is not None
            },
        )


@dataclass(frozen=True, slots=True)
class InstallRoute:
    """Where the coordinator decided the install comes from and goes to."""

    component: str
    installer_path: str | None = None
    repository: str | None = None
    s32ds_path: str | None = None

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

"""Generic executable installer; owns the exe-specific ``tool.install`` options."""

from __future__ import annotations

import dataclasses
import logging
from abc import abstractmethod
from pathlib import Path
from typing import Any, ClassVar

from ..models.enums import InstallDelivery, InstallMethod, InstallMode, InstallStatus
from ..models.framework.context import InstallContext, InstallRoute
from ..models.installer import ExeInstallResult, GenericInstallRequest
from ..platform import ALL_PLATFORMS, current_platform, downloads_dir
from ..source import (
    ArtifactKind,
    InstallSource as _InstallSource,
    fetch_to_temp,
    installer_suffix,
    is_remote,
    resolve_installer,
    resolve_source,
)
from .base import CommandProvider, TReq, _unlink_quietly

logger = logging.getLogger(__name__)

PLACEHOLDER_ARG_PREFIX = "<TODO"

_BAD_CHARS = ("\r", "\n", "\0")
MODE_PARAM = "mode"
COMPONENT_SELECTIONS_PARAM = "componentSelections"
EXTRA_PROPERTIES_PARAM = "extraProperties"
INSTALLER_ARGS_PARAM = "installerArgs"
ARTIFACT_PATTERN_PARAM = "artifactPattern"


def check_text(*values: Any) -> None:
    for value in values:
        if not isinstance(value, str):
            raise ValueError(f"installerArgs and artifactPattern must be strings, got {value!r}.")
        if any(ch in value for ch in _BAD_CHARS):
            raise ValueError(f"Argument {value!r} contains a line break or NUL character.")




class ExeInstallerProvider(CommandProvider[TReq, ExeInstallResult]):
    """Generic executable installer base.

    Subclasses implement :meth:`build_command`, :meth:`run_installer` and
    :meth:`offers`.
    """

    METHOD = InstallMethod.EXE_INSTALLER
    DELIVERY = InstallDelivery.STANDALONE
    REQUEST_TYPE = GenericInstallRequest
    RESULT_TYPE = ExeInstallResult

    DEFAULT_INSTALL_DIR: str = ""
    SILENT_ARGS: tuple[str, ...] = ()
    DISCOVER_IN_DOWNLOADS: bool = False
    OPTIONS: ClassVar[frozenset[str]] = frozenset(
        {
            MODE_PARAM,
            COMPONENT_SELECTIONS_PARAM,
            EXTRA_PROPERTIES_PARAM,
            INSTALLER_ARGS_PARAM,
            ARTIFACT_PATTERN_PARAM,
        }
    )
    REJECT_UNKNOWN_OPTIONS: ClassVar[bool] = True

    # -- platform / delivery metadata ---------------------------------------

    PLATFORMS: ClassVar[frozenset[str]] = ALL_PLATFORMS

    def _request_fields(self, ctx: InstallContext, route: InstallRoute) -> dict[str, Any]:
        options = ctx.options
        installer_args = tuple(options.get(INSTALLER_ARGS_PARAM) or ())
        artifact_pattern = options.get(ARTIFACT_PATTERN_PARAM) or ""
        check_text(*installer_args, artifact_pattern)
        return {
            **super()._request_fields(ctx, route),
            "installer_path": route.installer_path or ctx.source,
            "install_dir": ctx.install_dir,
            "mode": InstallMode(options.get(MODE_PARAM) or InstallMode.TYPICAL),
            "components": dict(options.get(COMPONENT_SELECTIONS_PARAM) or {}),
            "extra_properties": dict(options.get(EXTRA_PROPERTIES_PARAM) or {}),
            "installer_args": installer_args,
            "artifact_pattern": artifact_pattern,
        }

    def find_in_downloads(self) -> tuple[Path, ...]:
        folder = downloads_dir()
        if not folder.is_dir():
            return ()
        suffix = installer_suffix(current_platform())
        return tuple(
            sorted(
                entry
                for entry in folder.iterdir()
                if entry.is_file()
                and entry.suffix.lower() == suffix
                and self.recognises(entry.name)
            )
        )

    def install(self, request: TReq) -> ExeInstallResult:
        wrong = self._wrong_request(request)
        if wrong is not None:
            return wrong

        if not request.installer_path and self.DISCOVER_IN_DOWNLOADS:
            found = self.find_in_downloads()
            if len(found) > 1:
                return self._result(
                    request,
                    InstallStatus.REQUIRES_INSTALLER_FILE,
                    candidates=tuple(str(p) for p in found),
                    error=f"Several {self.DISPLAY_NAME} installers found in {downloads_dir()}.",
                )
            if found:
                request = dataclasses.replace(request, installer_path=str(found[0]))

        resolved, suggestions = resolve_source(
            request.installer_path,
            component=request.component,
            provider_location=self.DOWNLOAD_URL if is_remote(self.DOWNLOAD_URL) else "",
            lookup=self.source_lookup,
            platform=current_platform(),
        )
        if resolved.origin is _InstallSource.UNRESOLVED:
            return self._result(
                request,
                InstallStatus.REQUIRES_SOURCE,
                suggested_sources=suggestions,
                error=(
                    f"{resolved.error} Pass installer_path pointing at the installer, a "
                    "folder containing it, or a download URL."
                    + (f" See {self.DOWNLOAD_URL}" if self.DOWNLOAD_URL else "")
                ),
            )
        if not resolved.ok:
            return self._result(request, InstallStatus.REQUIRES_INSTALLER_FILE, error=resolved.error)

        downloaded: Path | None = None
        if resolved.kind is ArtifactKind.REMOTE_FILE:
            if not (request.confirm or request.dry_run):
                return self._result(
                    request,
                    InstallStatus.REQUIRES_CONFIRMATION,
                    guidance=f"Would download {resolved.url} and install it silently.",
                    error="Retry with confirm=true to download and install.",
                )
            if request.dry_run:
                return self._result(
                    request,
                    InstallStatus.REQUIRES_CONFIRMATION,
                    guidance=f"Would download {resolved.url} and install it silently.",
                )
            fetched = fetch_to_temp(resolved.url)
            if not fetched.ok or fetched.path is None:
                return self._result(
                    request, InstallStatus.REQUIRES_SOURCE, error=fetched.error
                )
            logger.info(
                "Downloaded %s (%d bytes in %d ms).",
                resolved.url,
                fetched.bytes_written,
                fetched.elapsed_ms,
            )
            downloaded = fetched.path
            resolved = resolve_installer(fetched.path, platform=current_platform())

        try:
            return self._install_resolved(request, resolved)
        finally:
            # A detached installer may still be reading the download.
            if downloaded is not None and request.wait:
                _unlink_quietly(downloaded)

    def _install_resolved(self, request: TReq, resolved: Any) -> ExeInstallResult:
        if not resolved.ok or resolved.path is None:
            return self._result(request, InstallStatus.REQUIRES_INSTALLER_FILE, error=resolved.error)

        if not request.dry_run and any(
            arg.startswith(PLACEHOLDER_ARG_PREFIX) for arg in self.SILENT_ARGS
        ):
            return self._result(
                request,
                InstallStatus.UNSUPPORTED,
                command=(str(resolved.path), *self.SILENT_ARGS),
                error=f"The {self.DISPLAY_NAME} silent installer command is not configured yet.",
            )

        problem = self.validate_request(request)
        if problem:
            return self._result(request, InstallStatus.UNSUPPORTED, error=problem)

        return self.run_installer(request, resolved.path)

    @abstractmethod
    def run_installer(self, request: TReq, installer: Path) -> ExeInstallResult:
        """Run an installer already resolved on disk."""

    @abstractmethod
    def build_command(self, request: TReq, installer: Path) -> list[str]:
        """Full command line for an installer already resolved on disk."""

    def validate_request(self, request: TReq) -> str:
        return ""

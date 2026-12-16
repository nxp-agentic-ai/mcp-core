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

"""Base for products shipped as InstallAnywhere (IA) executables.

The installer is always run
silently; ``-f`` comes from the rendered properties file and the remaining
switches from :class:`IaOptions`, passed as the ``iaOptions`` provider option.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Mapping

from ..models.enums import InstallMode, InstallStatus
from ..models.framework import InstallOffer
from ..models.installer.installanywhere import (
    _BAD_CHARS,
    _JVM_SIZE,
    _LOCALE,
    _RESERVED_VARIABLES,
    _VARIABLE_KEY,
    IA_OPTION_NAMES,
    IA_OPTIONS_PARAM,
    IaOptions,
    InstallAnywhereInstallRequest,
)
from ..models.installer.results import InstallAnywhereInstallResult
from ..provider import ExeInstallerProvider

logger = logging.getLogger(__name__)


class BaseInstallAnywhereProvider(ExeInstallerProvider[InstallAnywhereInstallRequest]):
    """InstallAnywhere executable installer base."""

    SILENT_ARGS = ("-i", "silent")
    SUPPORTED_IA_OPTIONS: tuple[str, ...] = IA_OPTION_NAMES

    COMPONENT_MAP: Mapping[str, tuple[str, frozenset[str]]] = {}
    UPGRADE_MIN_VERSION: str = ""
    USES_PROPERTIES_FILE: bool = True
    REQUEST_TYPE = InstallAnywhereInstallRequest
    OPTIONS = ExeInstallerProvider.OPTIONS | {IA_OPTIONS_PARAM}

    @property
    def supported_options(self) -> tuple[str, ...]:
        return self.SUPPORTED_IA_OPTIONS

    def _request_fields(self, ctx, route) -> dict:
        return {
            **super()._request_fields(ctx, route),
            "ia_options": IaOptions.from_raw(ctx.options.get(IA_OPTIONS_PARAM)),
        }

    def validate_request(self, request: InstallAnywhereInstallRequest) -> str:
        options = request.ia_options
        if options is None:
            return ""
        unsupported = sorted(set(options.used()) - set(self.SUPPORTED_IA_OPTIONS))
        if unsupported:
            return (
                f"{self.DISPLAY_NAME} does not support IA option(s): {', '.join(unsupported)}. "
                f"Supported: {', '.join(self.SUPPORTED_IA_OPTIONS) or 'none'}."
            )
        return _validate_values(options)

    def build_command(
        self,
        request: InstallAnywhereInstallRequest,
        installer: Path,
        properties_path: str | None = None,
    ) -> list[str]:
        options = request.ia_options or IaOptions()
        command = [str(installer)]
        if options.lax_vm:
            command += ["LAX_VM", options.lax_vm]
        command += list(self.SILENT_ARGS)
        if options.locale:
            command += ["-l", options.locale]
        if properties_path:
            command += ["-f", properties_path]
        if options.record_path:
            command += ["-r", options.record_path]
        for key, value in sorted(options.variables.items()):
            command.append(f"-D{key}={value}")
        if options.jvm_xms:
            command += ["-jvmxms", options.jvm_xms]
        if options.jvm_xmx:
            command += ["-jvmxmx", options.jvm_xmx]
        return command

    def run_installer(
        self,
        request: InstallAnywhereInstallRequest,
        installer: Path,
    ) -> InstallAnywhereInstallResult:
        installed_path = request.install_dir or self.DEFAULT_INSTALL_DIR or None
        options = request.ia_options or IaOptions()

        if not self.USES_PROPERTIES_FILE:
            return self._run(
                request,
                self.build_command(request, installer, options.properties_path),
                installed_path=installed_path,
                properties_path=options.properties_path,
            )

        try:
            properties_text = self.render_properties(request)
            path, is_temporary = _materialize_properties(properties_text, options.properties_path)
        except ValueError as exc:
            return self._result(request, InstallStatus.FAILED, error=str(exc))
        try:
            return self._run(
                request,
                self.build_command(request, installer, str(path)),
                installed_path=installed_path,
                properties_path=str(path),
                properties_text=properties_text,
            )
        finally:
            # A detached installer may still be reading the file.
            if is_temporary and (request.wait or request.dry_run or not request.confirm):
                _unlink_quietly(path)

    def render_properties(self, request: InstallAnywhereInstallRequest) -> str:
        mode = InstallMode(request.mode)
        install_dir = request.install_dir or self.DEFAULT_INSTALL_DIR

        if mode is InstallMode.UPGRADE and not install_dir:
            hint = (
                f" It must point at an existing {self.UPGRADE_MIN_VERSION}+ installation."
                if self.UPGRADE_MIN_VERSION
                else ""
            )
            raise ValueError(
                "Upgrade mode requires install_dir naming the installation to upgrade." + hint
            )

        lines: list[str] = []
        if install_dir:
            lines.append(f"USER_INSTALL_DIR={_escape_install_dir(install_dir)}")
        lines.append(f"UPGRADE_INSTALL={1 if mode is InstallMode.UPGRADE else 0}")
        lines.append("INSTALLER_UI=silent")

        if mode is InstallMode.CUSTOM:
            lines.append("TYPICAL=0")
            lines.append("CUSTOM=1")
        else:
            lines.append("TYPICAL=1")

        selections = dict(request.components or {})
        if selections and mode is InstallMode.TYPICAL:
            raise ValueError(
                "Component selections require custom or upgrade mode; "
                "typical mode installs the predefined component set."
            )
        lines.extend(self._render_component_flags(selections))

        extras = request.extra_properties or {}
        self._validate_extra_properties(extras)
        for key, value in sorted(extras.items()):
            lines.append(f"{key}={value}")

        return "\n".join(lines) + "\n"

    def _validate_extra_properties(self, extras: Mapping[str, object]) -> None:
        for key, value in extras.items():
            if any(ch in f"{key}{value}" for ch in _BAD_CHARS):
                raise ValueError(
                    f"Extra property {key!r} contains a line break or NUL character."
                )

    def _render_component_flags(self, selections: Mapping[str, bool]) -> list[str]:
        from ..platform import current_platform

        platform = current_platform()

        unknown = sorted(set(selections) - set(self.COMPONENT_MAP))
        if unknown:
            raise ValueError(
                f"Unknown component(s) for provider '{self.PROVIDER}': {', '.join(unknown)}. "
                f"Known: {', '.join(sorted(self.COMPONENT_MAP))}."
            )

        lines: list[str] = []
        for name in sorted(selections):
            key, platforms = self.COMPONENT_MAP[name]
            if platform not in platforms:
                logger.info(
                    "Dropping component '%s' (%s): not applicable on %s.", name, key, platform
                )
                continue
            lines.append(f"{key}={1 if selections[name] else 0}")
        return lines


def _validate_values(options: IaOptions) -> str:
    for key, value in options.variables.items():
        key_text, value_text = str(key), str(value)
        if not _VARIABLE_KEY.match(key_text):
            return f"Invalid IA variable name: {key_text!r}."
        if key_text.upper() in _RESERVED_VARIABLES or key_text.upper().startswith("INSTALL_"):
            return f"IA variable {key_text} is reserved; use mode, installDir or componentSelections."
        if any(ch in value_text for ch in _BAD_CHARS):
            return f"IA variable {key_text} contains a line break or NUL character."
    if options.locale and not _LOCALE.match(options.locale):
        return f"Invalid locale: {options.locale!r}."
    for name, size in (("jvmXms", options.jvm_xms), ("jvmXmx", options.jvm_xmx)):
        if size and not _JVM_SIZE.match(size):
            return f"Invalid {name}: {size!r}. Use digits with an optional k, m or g suffix."
    for name, text in (
        ("propertiesPath", options.properties_path),
        ("recordPath", options.record_path),
        ("laxVm", options.lax_vm),
    ):
        if text and any(ch in text for ch in _BAD_CHARS):
            return f"{name} contains a line break or NUL character."
    return _validate_properties_path(options.properties_path)


_PROPERTIES_SUFFIX = ".properties"


def _validate_properties_path(explicit_path: str | None) -> str:
    if explicit_path and Path(explicit_path).suffix.lower() != _PROPERTIES_SUFFIX:
        return f"propertiesPath must end with {_PROPERTIES_SUFFIX}: {explicit_path!r}."
    return ""


def _materialize_properties(text: str, explicit_path: str | None) -> tuple[Path, bool]:
    if explicit_path:
        # The path may come from agent input; never overwrite an existing file.
        problem = _validate_properties_path(explicit_path)
        if problem:
            raise ValueError(problem)
        path = Path(explicit_path).resolve()
        temp_root = Path(tempfile.gettempdir()).resolve()
        if not path.is_relative_to(temp_root):
            raise ValueError(f"propertiesPath must be under {str(temp_root)!r}: {explicit_path!r}.")
        if not path.parent.is_dir():
            raise ValueError(f"propertiesPath folder does not exist: {str(path.parent)!r}.")
        try:
            with path.open("x", encoding="utf-8") as handle:
                handle.write(text)
        except FileExistsError as exc:
            raise ValueError(
                f"propertiesPath already exists and will not be overwritten: {explicit_path!r}."
            ) from exc
        return path, False

    handle = tempfile.NamedTemporaryFile(
        mode="w", suffix=".properties", prefix="nxp_installer_", delete=False, encoding="utf-8"
    )
    with handle:
        handle.write(text)
    return Path(handle.name), True


def _escape_install_dir(path: str) -> str:
    if "\\" not in path or "\\\\" in path:
        return path
    return path.replace("\\", "\\\\")


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass

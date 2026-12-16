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

"""Generic silent installer for any NSIS-built executable."""

from __future__ import annotations

import dataclasses
from pathlib import Path

from ..models.enums import InstallDelivery, InstallMethod, InstallMode, InstallStatus
from ..models.framework import InstallOffer
from ..models.installer import ACCEPT_LICENSE_PARAM, NsisInstallRequest, NsisInstallResult, NsisResult
from ..models.installer.nsis import NSIS_COMPONENT, NSIS_PROVIDER
from ..provider import ExeInstallerProvider
from ..platform import downloads_dir


_TARGET_DIR_PREFIX = "/D="


def _is_target_arg(arg: str) -> bool:
    return arg.upper().startswith(_TARGET_DIR_PREFIX)


class NsisProvider(ExeInstallerProvider[NsisInstallRequest]):
    """Generic silent installer for any NSIS-built executable."""

    PROVIDER = NSIS_PROVIDER
    REQUEST_TYPE = NsisInstallRequest
    RESULT_TYPE = NsisInstallResult
    DISPLAY_NAME = "NSIS installer"
    SILENT_ARGS = ("/S",)
    FALLBACK_FOR_UNKNOWN_EXE = True

    OPTIONS = ExeInstallerProvider.OPTIONS | {ACCEPT_LICENSE_PARAM}

    def _request_fields(self, ctx, route) -> dict:
        return {
            **super()._request_fields(ctx, route),
            "accept_license": bool(ctx.options.get(ACCEPT_LICENSE_PARAM, True)),
        }

    def build_command(
        self, request: NsisInstallRequest, installer: Path
    ) -> list[str]:
        args = [a for a in request.installer_args if not _is_target_arg(a)]
        target = [a for a in request.installer_args if _is_target_arg(a)]
        if request.accept_license and NsisResult.ACCEPT_LICENSE_ARG not in args:
            args.insert(0, NsisResult.ACCEPT_LICENSE_ARG)
        return [str(installer), *self.SILENT_ARGS, *args, *target]

    def run_installer(
        self, request: NsisInstallRequest, installer: Path
    ) -> NsisInstallResult:
        target = next((a for a in request.installer_args if _is_target_arg(a)), "")
        result = self._run(
            request,
            self.build_command(request, installer),
            installed_path=target[len(_TARGET_DIR_PREFIX):] or None,
        )
        if not request.accept_license:
            return result
        warning = " ".join(w for w in (result.warning, NsisResult.LICENSE_ACCEPTED_WARNING) if w)
        return dataclasses.replace(result, warning=warning)

    def install(
        self, request: NsisInstallRequest
    ) -> NsisInstallResult:
        wrong = self._wrong_request(request)
        if wrong is not None:
            return wrong
        path = request.installer_path
        if not path or Path(path).is_dir():
            folder = Path(path) if path else downloads_dir()
            found = self._find(folder, request.artifact_pattern)
            if len(found) != 1:
                what = f"matching '{request.artifact_pattern}' " if request.artifact_pattern else ""
                return self._result(
                    request,
                    InstallStatus.REQUIRES_INSTALLER_FILE,
                    candidates=tuple(str(item) for item in found),
                    error=(
                        f"Several .exe installers {what}found in {folder}; pass one as 'path'."
                        if found
                        else f"No .exe installer {what}found in {folder}."
                    ),
                )
            request = dataclasses.replace(request, installer_path=str(found[0]))
        return super().install(request)

    @staticmethod
    def _find(folder: Path, pattern: str) -> tuple[Path, ...]:
        if not folder.is_dir():
            return ()
        needle = pattern.lower()
        return tuple(
            sorted(
                entry
                for entry in folder.iterdir()
                if entry.is_file()
                and entry.suffix.lower() == ".exe"
                and needle in entry.name.lower()
            )
        )

    def validate_request(self, request: NsisInstallRequest) -> str:
        unsupported = [
            name
            for name, used in (
                ("componentSelections", bool(request.components)),
                ("extraProperties", bool(request.extra_properties)),
                ("installDir", bool(request.install_dir)),
                ("mode", InstallMode(request.mode) is not InstallMode.TYPICAL),
            )
            if used
        ]
        if not unsupported:
            return ""
        hint = " Pass the target folder as installerArgs ['/D=<dir>']." if request.install_dir else ""
        return f"The NSIS provider does not support: {', '.join(unsupported)}.{hint}"

    def offers(self) -> tuple[InstallOffer, ...]:
        return (
            InstallOffer(
                component=NSIS_COMPONENT,
                provider=self.PROVIDER,
                method=InstallMethod.EXE_INSTALLER,
                delivery=InstallDelivery.STANDALONE,
                display_name=self.DISPLAY_NAME,
                requires_elevation=True,
                notes=(
                    "Generic silent install (/S --accept_license_agreement) of any "
                    "NSIS .exe. Used when named, or automatically for an .exe no "
                    "other provider handles. "
                    f"{ACCEPT_LICENSE_PARAM}=false sends /S only."
                ),
                rank=90,
            ),
        )

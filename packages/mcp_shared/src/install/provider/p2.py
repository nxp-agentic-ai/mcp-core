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

"""Eclipse p2 director installer; owns the p2-specific ``tool.install`` options."""

from __future__ import annotations

import dataclasses
import logging
import re
import subprocess
from pathlib import Path
from typing import Any, ClassVar, Sequence

from ...detect import DETECTORS, S32DS_COMPONENT
from ..models.enums import InstallDelivery, InstallMethod, InstallStatus
from ..models.framework import SkippedUnit
from ..models.framework.context import InstallContext, InstallRoute
from ..models.installer import P2InstallRequest, P2InstallResult
from ..platform import ALL_PLATFORMS
from ..source import InstallSource as _InstallSource, resolve_source
from .base import CommandProvider, _tail

logger = logging.getLogger(__name__)

IU_IDS_PARAM = "iuIds"
SELECT_IUS_PARAM = "selectIus"


class P2UpdateSiteProvider(
    CommandProvider[P2InstallRequest, P2InstallResult]
):
    """Provider that installs via the Eclipse p2 director."""

    REQUEST_TYPE = P2InstallRequest
    RESULT_TYPE = P2InstallResult
    METHOD = InstallMethod.P2_UPDATE_SITE
    DELIVERY = InstallDelivery.INTO_S32DS

    REPOSITORY: str = ""
    IU_IDS: tuple[str, ...] = ()
    P2_APPLICATION = "org.eclipse.equinox.p2.director"
    _LAUNCHER_NAMES = ("s32dsc.exe", "s32dsc")
    _IU_LINE = re.compile(r"^(?P<id>[A-Za-z0-9_.\-]+)=(?P<version>[A-Za-z0-9_.\-]+)$")
    _ROOT_MARKER_SUFFIX = ".root.feature_root"
    _INSTALLABLE_SUFFIX = ".root.feature.feature.group"
    _FEATURE_GROUP_SUFFIX = ".feature.group"
    _DISCOVERY_TIMEOUT_S = 300.0
    _INSTALLED_LINE = re.compile(
        r"^(?P<id>[A-Za-z0-9_.\-]+)/(?P<version>[A-Za-z0-9_.\-]+)$"
    )
    _FEATURE_DIR = re.compile(
        r"^(?P<id>.+?)_(?P<version>\d[A-Za-z0-9_.\-]*?)(?:\.jar)?$"
    )
    _CONFLICT_MARKERS = (
        "conflicting dependency",
        "only one of the following can be installed at once",
        "cannot satisfy dependency",
        "cannot complete the install because",
    )

    # -- platform / delivery metadata ---------------------------------------

    PLATFORMS: ClassVar[frozenset[str]] = ALL_PLATFORMS

    OPTIONS: ClassVar[frozenset[str]] = frozenset({IU_IDS_PARAM, SELECT_IUS_PARAM})
    HOST_COMPONENT: ClassVar[str] = S32DS_COMPONENT

    def _request_fields(self, ctx: InstallContext, route: InstallRoute) -> dict[str, Any]:
        return {
            **super()._request_fields(ctx, route),
            "s32ds_path": route.s32ds_path or ctx.s32ds_path,
            "repository": (
                route.repository or route.installer_path or ctx.repository or ctx.source
            ),
            "iu_ids": tuple(ctx.options.get(IU_IDS_PARAM) or ()),
            "select_ius": bool(ctx.options.get(SELECT_IUS_PARAM, False)),
        }

    def install(self, request: P2InstallRequest) -> P2InstallResult:
        wrong = self._wrong_request(request)
        if wrong is not None:
            return wrong
        launcher = self._resolve_launcher(request.s32ds_path)
        if launcher is None:
            return self._result(
                request,
                InstallStatus.REQUIRES_EXISTING_S32DS,
                error=(
                    f"No S32 Design Studio launcher found under {request.s32ds_path}. "
                    "Set installDir to an existing S32 Design Studio installation."
                    if request.s32ds_path
                    else "No single S32 Design Studio installation could be chosen. "
                    "Install S32 Design Studio first, or set installDir to an existing "
                    "installation."
                ),
            )

        resolved, suggestions = resolve_source(
            request.repository,
            component=request.component,
            provider_location=self.REPOSITORY,
            lookup=self.source_lookup,
        )
        if not resolved.repository:
            status = (
                InstallStatus.REQUIRES_SOURCE
                if resolved.origin is _InstallSource.UNRESOLVED
                else InstallStatus.FAILED
            )
            return self._result(
                request,
                status,
                suggested_sources=suggestions,
                error=(
                    f"{resolved.error or 'No p2 update site provided.'} Pass the "
                    "update-site zip, folder, or URL."
                ),
            )
        repository = resolved.repository

        iu_ids = tuple(request.iu_ids) or self.IU_IDS
        discovered: tuple[str, ...] = ()
        if not iu_ids:
            discovered, error = self.discover_root_ius(launcher, repository)
            if error:
                return self._result(request, InstallStatus.FAILED, error=error)
            if not discovered:
                return self._result(
                    request,
                    InstallStatus.FAILED,
                    error=(
                        f"No installable root features found in {repository}. Pass "
                        "iu_ids explicitly if the site publishes none."
                    ),
                )
            if request.select_ius:
                return self._result(
                    request,
                    InstallStatus.REQUIRES_SELECTION,
                    candidates=discovered,
                    error=(
                        f"{repository} publishes {len(discovered)} installable "
                        "products. Choose the ones to install and pass them as "
                        "iu_ids."
                    ),
                )
            iu_ids = discovered

        result = self._install_ius(request, launcher, repository, iu_ids)
        if discovered and result.status is InstallStatus.REQUIRES_CONFIRMATION:
            result = dataclasses.replace(
                result,
                candidates=discovered,
                error=(
                    f"{repository} publishes {len(discovered)} features: "
                    f"{', '.join(discovered)}. Retry with confirm=true to install "
                    "them all, or pass iu_ids to install a subset."
                ),
            )
        elif discovered and result.status is not InstallStatus.FAILED:
            note = (
                f"Installed all {len(discovered)} features published by the "
                f"site: {', '.join(discovered)}."
            )
            result = dataclasses.replace(
                result, guidance=f"{result.guidance} {note}".strip()
            )
        if result.status is InstallStatus.FAILED and self._is_conflict(result):
            result = self._retry_missing_only(request, launcher, repository, iu_ids, result)
        return result

    def _install_ius(
        self,
        request: P2InstallRequest,
        launcher: Path,
        repository: str,
        iu_ids: Sequence[str],
    ) -> P2InstallResult:
        command = [
            str(launcher),
            "-application",
            self.P2_APPLICATION,
            "-repository",
            repository,
            "-installIU",
            ",".join(iu_ids),
            "-noSplash",
        ]
        result = self._run(request, command, installed_path=str(launcher.parent))
        return dataclasses.replace(
            result, installed_ius=tuple(iu_ids) if result.success else ()
        )

    # -- conflict recovery --------------------------------------------------

    @classmethod
    def _is_conflict(cls, result: P2InstallResult) -> bool:
        text = f"{result.stdout}\n{result.stderr}".lower()
        return any(m in text for m in cls._CONFLICT_MARKERS)

    def _retry_missing_only(
        self,
        request: P2InstallRequest,
        launcher: Path,
        repository: str,
        iu_ids: Sequence[str],
        failed: P2InstallResult,
    ) -> P2InstallResult:
        """Retry once with the units S32DS does not already have."""

        first_error = f"{failed.error} {_tail(failed.stderr) or _tail(failed.stdout)}".strip()
        installed = self.list_installed_ius(launcher)
        listing, _ = self._list_site(launcher, repository)
        site_versions = self._parse_unit_versions(listing)
        missing: list[str] = []
        skipped: list[SkippedUnit] = []
        for iu in iu_ids:
            hit = installed.get(iu)
            if hit is None:
                missing.append(iu)
            else:
                skipped.append(
                    SkippedUnit(
                        id=iu,
                        site_version=site_versions.get(iu, ""),
                        installed_version=hit[0],
                        found_by=hit[1],
                    )
                )

        if not skipped or not missing:
            reason = (
                "every requested feature is already installed"
                if not missing
                else "none of the requested features is installed yet, so the "
                "conflict is not caused by an existing feature"
            )
            return dataclasses.replace(
                failed,
                skipped_ius=tuple(skipped),
                first_attempt_error=first_error,
                guidance=f"{failed.guidance} Conflict detected; no retry because {reason}.".strip(),
            )

        retry = self._install_ius(
            dataclasses.replace(request, confirm=True), launcher, repository, missing
        )
        summary = (
            f"Full install conflicted with features already in S32DS; retried once "
            f"with the {len(missing)} missing features and skipped {len(skipped)}: "
            + ", ".join(
                f"{unit.id} (site {unit.site_version or '?'}, installed "
                f"{unit.installed_version or '?'}, via {unit.found_by})"
                for unit in skipped
            )
            + "."
        )
        if not retry.success:
            summary += " The retry failed as well; not retrying again."
        return dataclasses.replace(
            retry,
            skipped_ius=tuple(skipped),
            retried_missing_only=True,
            first_attempt_error=first_error,
            guidance=f"{retry.guidance} {summary}".strip(),
        )

    def list_installed_ius(self, launcher: Path) -> dict[str, tuple[str, str]]:
        installed: dict[str, tuple[str, str]] = {}
        command = [
            str(launcher),
            "-application",
            self.P2_APPLICATION,
            "-listInstalledRoots",
            "-noSplash",
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=self._DISCOVERY_TIMEOUT_S,
                check=False,
            )
            installed.update(self._parse_installed_roots(completed.stdout))
        except (subprocess.TimeoutExpired, OSError) as exc:
            logger.warning("listInstalledRoots failed: %s", exc)

        for iu, version in self._scan_features_folder(launcher.parent / "features").items():
            installed.setdefault(iu, (version, "features_folder"))
        return installed

    @classmethod
    def _parse_installed_roots(cls, listing: str) -> dict[str, tuple[str, str]]:
        found: dict[str, tuple[str, str]] = {}
        for line in (listing or "").splitlines():
            match = cls._INSTALLED_LINE.match(line.strip())
            if match is not None:
                found[match.group("id")] = (match.group("version"), "installed_roots")
        return found

    @classmethod
    def _scan_features_folder(cls, folder: Path) -> dict[str, str]:
        found: dict[str, str] = {}
        try:
            entries = list(folder.iterdir())
        except OSError:
            return found
        for entry in entries:
            match = cls._FEATURE_DIR.match(entry.name)
            if match is None:
                continue
            iu = f"{match.group('id')}{cls._FEATURE_GROUP_SUFFIX}"
            version = match.group("version")
            if iu not in found or version > found[iu]:
                found[iu] = version
        return found

    # -- installable-unit discovery ----------------------------------------

    def discover_root_ius(
        self, launcher: Path, repository: str
    ) -> tuple[tuple[str, ...], str]:
        listing, error = self._list_site(launcher, repository)
        if error:
            return (), error
        return self._parse_root_ius(listing), ""

    def _list_site(self, launcher: Path, repository: str) -> tuple[str, str]:
        command = [
            str(launcher),
            "-application",
            self.P2_APPLICATION,
            "-repository",
            repository,
            "-list",
            "-noSplash",
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=self._DISCOVERY_TIMEOUT_S,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return "", f"Listing {repository} timed out."
        except OSError as exc:
            return "", f"Could not list {repository}: {exc}"

        if completed.returncode != 0:
            return "", (
                f"Listing {repository} failed with exit code {completed.returncode}. "
                f"{_tail(completed.stderr) or _tail(completed.stdout)}"
            )
        return completed.stdout or "", ""

    @classmethod
    def _parse_unit_versions(cls, listing: str) -> dict[str, str]:
        versions: dict[str, str] = {}
        for line in (listing or "").splitlines():
            match = cls._IU_LINE.match(line.strip())
            if match is not None:
                versions[match.group("id")] = match.group("version")
        return versions

    @classmethod
    def _parse_root_ius(cls, listing: str) -> tuple[str, ...]:
        units: list[str] = []
        markers: list[str] = []
        for line in (listing or "").splitlines():
            match = cls._IU_LINE.match(line.strip())
            if match is None:
                continue
            unit_id = match.group("id")
            if unit_id not in units:
                units.append(unit_id)
            if unit_id.endswith(cls._ROOT_MARKER_SUFFIX):
                markers.append(unit_id)

        if not markers:
            return tuple(u for u in units if u.endswith(cls._FEATURE_GROUP_SUFFIX))

        installable: list[str] = []
        for marker in markers:
            prefix = marker[: -len(cls._ROOT_MARKER_SUFFIX)]
            candidate = f"{prefix}{cls._INSTALLABLE_SUFFIX}"
            if candidate in units and candidate not in installable:
                installable.append(candidate)
            elif candidate not in units:
                logger.warning(
                    "Update site marks %s as a root feature but does not publish %s; "
                    "skipping it.",
                    marker,
                    candidate,
                )
        return tuple(installable)

    # -- resolution helpers -------------------------------------------------

    def _resolve_launcher(self, s32ds_path: str | None) -> Path | None:
        if not s32ds_path:
            detected = DETECTORS.find_all(S32DS_COMPONENT)
            if len(detected) != 1:
                return None
            s32ds_path = detected[0].root
        try:
            root = Path(s32ds_path).resolve(strict=False)
        except (OSError, ValueError):
            return None

        for base in (root, root / "eclipse"):
            for name in self._LAUNCHER_NAMES:
                candidate = base / name
                if candidate.is_file():
                    return candidate
        logger.debug("No p2 launcher found under %s", root)
        return None

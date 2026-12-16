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

"""Framework-level offer, plan, and source-candidate models.

These describe *what* can be installed, not *how* — installer specifics live
in the installer models.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from ..enums import InstallDelivery, InstallMethod


# Component name -> install root of an existing install, or None when absent.
# Produced by the detection layer; kept as a plain mapping so the install layer
# does not depend on it.
InstalledSnapshot = Mapping[str, str | None]


@dataclass(frozen=True, slots=True)
class SourceCandidate:
    """A place the user can obtain an install artifact from.

    Candidates are presented, never fetched: the user downloads the installer or
    update-site zip and passes back a local path. ``manual_download`` is true for
    everything coming out of the catalog, because a product download page is a
    page, not an artifact.
    """

    url: str
    label: str = ""
    origin: str = "catalog"
    kind: str = "page"
    manual_download: bool = True
    requires_auth: bool = False
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "url": self.url,
            "label": self.label,
            "origin": self.origin,
            "kind": self.kind,
            "manualDownload": self.manual_download,
        }
        if self.requires_auth:
            payload["requiresAuth"] = True
        if self.notes:
            payload["notes"] = self.notes
        return payload


@dataclass(frozen=True, slots=True)
class InstallOffer:
    """One way to obtain one component.

    A component may have several offers - e.g. a debugger available both as a
    standalone product and bundled in the S32 Design Studio installer. The
    registry ranks them; it never silently picks one.
    """

    component: str
    provider: str
    method: InstallMethod
    delivery: InstallDelivery | None = None
    display_name: str = ""
    supplies: frozenset[str] = field(default_factory=frozenset)
    requires_elevation: bool = False
    requires_installer_file: bool = False
    requires_existing_s32ds: bool = False
    download_url: str = ""
    sources: tuple[SourceCandidate, ...] = ()
    installer_glob: tuple[str, ...] = ()
    notes: str = ""
    rank: int = 100
    supported_options: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "component": self.component,
            "provider": self.provider,
            "displayName": self.display_name,
            "method": str(self.method),
            "delivery": str(self.delivery) if self.delivery is not None else None,
            "supplies": sorted(self.supplies),
            "requiresElevation": self.requires_elevation,
            "requiresInstallerFile": self.requires_installer_file,
            "requiresExistingS32DS": self.requires_existing_s32ds,
            "downloadUrl": self.download_url,
            "installerGlob": list(self.installer_glob),
            "notes": self.notes,
            "rank": self.rank,
            "supportedOptions": list(self.supported_options),
        }


@dataclass(frozen=True, slots=True)
class SkippedUnit:
    """A site feature left out of a retry because S32DS already has it."""

    id: str
    site_version: str = ""
    installed_version: str = ""
    found_by: str = "installed_roots"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "siteVersion": self.site_version,
            "installedVersion": self.installed_version,
            "foundBy": self.found_by,
        }


@dataclass(frozen=True, slots=True)
class InstallPlan:
    """Ordered set of offers that together satisfy the requested components."""

    requested: tuple[str, ...]
    steps: tuple[InstallOffer, ...]
    rationale: str = ""
    blocking: tuple[str, ...] = ()
    unresolved: tuple[str, ...] = ()

    @property
    def executable(self) -> bool:
        return bool(self.steps) and not self.blocking and not self.unresolved

    def to_dict(self) -> dict[str, Any]:
        return {
            "requested": list(self.requested),
            "steps": [step.to_dict() for step in self.steps],
            "rationale": self.rationale,
            "blocking": list(self.blocking),
            "unresolved": list(self.unresolved),
            "executable": self.executable,
        }

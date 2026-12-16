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

"""Shared, non-interactive tool-provisioning layer.

This package has been restructured into subpackages. The module-level
imports below are kept for backward compatibility: existing callers can
continue importing from ``install`` while the internal organisation
moves to :mod:`install.models`, :mod:`install.provider`,
:mod:`install.installer`, :mod:`install.routing`, :mod:`install.source`
and :mod:`install.detect`.
"""

# ── re-exports from the new structure ───────────────────────────────────

from ..detect.scan import (  # noqa: F401
    default_scan_roots,
    iter_install_dirs,
    parse_s32ds_version,
)
from .action import (  # noqa: F401
    build_install_action,
    build_install_actions,
    build_install_offers_action,
    build_install_status_action,
)
from .provider import (  # noqa: F401
    ALL_PLATFORMS,
    LINUX_ONLY,
    WINDOWS_ONLY,
    CommandProvider,
    ExeInstallerProvider,
    GuidanceProvider,
    InstallProvider,
    P2UpdateSiteProvider,
    current_platform,
    downloads_dir,
    elevated_command,
    is_elevated,
)
from .routing.coordinator import InstallCoordinator  # noqa: F401
from .source.guide import (  # noqa: F401
    next_step_for,
    questions_for,
    with_guidance,
)
from .installer.installanywhere import (  # noqa: F401
    BaseInstallAnywhereProvider,
    IaOptions,
)
from .models import (  # noqa: F401
    CommandResult,
    ExeInstallRequest,
    ExeInstallResult,
    InstallDelivery,
    InstallMethod,
    InstallMode,
    InstallOffer,
    InstallPlan,
    InstallQuestion,
    InstallRequest,
    InstallResponse,
    InstallResult,
    InstallStatus,
    P2InstallRequest,
    P2InstallResult,
    QuestionKind,
    SourceCandidate,
)
from .installer.nsis import (  # noqa: F401
    NSIS_COMPONENT,
    NsisProvider,
)
from .routing.registry import (  # noqa: F401
    INSTALL_PROVIDERS,
    S32DS_COMPONENT,
    ArtifactMatch,
    InstallProviderRegistry,
)
from .models import ArtifactKind, InstallSource  # noqa: F401
from .models.installer import NSIS_PROVIDER  # noqa: F401
from .source import (  # noqa: F401
    FetchResult,
    ResolvedSource,
    SourceLookup,
    classify_artifact,
    fetch_to_temp,
    installer_suffix,
    is_remote,
    looks_like_update_site,
    normalise_repository,
    resolve_installer,
    resolve_source,
)
from .source.sources_catalog import (  # noqa: F401
    DEFAULT_SOURCES,
    P2_REQUIRES_S32DS_NOTE,
    PACKAGE_MANAGER,
    S32DS_PRODUCT_PAGE,
    SOFTWARE_CATALOG,
    SOURCE_CATALOG,
    candidates_for,
    catalog_urls_for,
)
from .installer.standalone import OptionalStandaloneProvider  # noqa: F401

__all__ = [
    "ALL_PLATFORMS",
    "DEFAULT_SOURCES",
    "INSTALL_PROVIDERS",
    "LINUX_ONLY",
    "P2_REQUIRES_S32DS_NOTE",
    "PACKAGE_MANAGER",
    "S32DS_COMPONENT",
    "S32DS_PRODUCT_PAGE",
    "SOFTWARE_CATALOG",
    "SOURCE_CATALOG",
    "WINDOWS_ONLY",
    "ArtifactKind",
    "ArtifactMatch",
    "BaseInstallAnywhereProvider",
    "CommandProvider",
    "CommandResult",
    "ExeInstallerProvider",
    "ExeInstallRequest",
    "ExeInstallResult",
    "FetchResult",
    "GuidanceProvider",
    "IaOptions",
    "InstallCoordinator",
    "InstallDelivery",
    "InstallMethod",
    "InstallMode",
    "InstallOffer",
    "InstallPlan",
    "InstallProvider",
    "InstallProviderRegistry",
    "InstallQuestion",
    "InstallRequest",
    "InstallResponse",
    "InstallResult",
    "InstallSource",
    "InstallStatus",
    "NSIS_COMPONENT",
    "NSIS_PROVIDER",
    "NsisProvider",
    "OptionalStandaloneProvider",
    "P2InstallRequest",
    "P2InstallResult",
    "P2UpdateSiteProvider",
    "QuestionKind",
    "ResolvedSource",
    "SourceCandidate",
    "SourceLookup",
    "build_install_action",
    "build_install_actions",
    "build_install_offers_action",
    "build_install_status_action",
    "candidates_for",
    "catalog_urls_for",
    "classify_artifact",
    "current_platform",
    "default_scan_roots",
    "downloads_dir",
    "elevated_command",
    "fetch_to_temp",
    "is_elevated",
    "is_remote",
    "iter_install_dirs",
    "looks_like_update_site",
    "next_step_for",
    "normalise_repository",
    "parse_s32ds_version",
    "questions_for",
    "resolve_installer",
    "resolve_source",
    "with_guidance",
]

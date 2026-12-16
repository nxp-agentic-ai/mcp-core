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

"""Install-source resolution, fetching, and catalog."""

from .guide import next_step_for, questions_for, with_guidance
from .source import (
    ArtifactKind,
    FetchResult,
    InstallSource,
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
from .sources_catalog import (
    DEFAULT_SOURCES,
    P2_REQUIRES_S32DS_NOTE,
    PACKAGE_MANAGER,
    S32DS_PRODUCT_PAGE,
    SOFTWARE_CATALOG,
    SOURCE_CATALOG,
    candidates_for,
    catalog_urls_for,
)

__all__ = [
    "ArtifactKind",
    "FetchResult",
    "InstallSource",
    "ResolvedSource",
    "SourceLookup",
    "DEFAULT_SOURCES",
    "P2_REQUIRES_S32DS_NOTE",
    "PACKAGE_MANAGER",
    "S32DS_PRODUCT_PAGE",
    "SOFTWARE_CATALOG",
    "SOURCE_CATALOG",
    "candidates_for",
    "catalog_urls_for",
    "classify_artifact",
    "fetch_to_temp",
    "installer_suffix",
    "is_remote",
    "looks_like_update_site",
    "normalise_repository",
    "resolve_installer",
    "resolve_source",
    "next_step_for",
    "questions_for",
    "with_guidance",
]

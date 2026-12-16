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

"""Download location catalog for install artifacts."""

from __future__ import annotations

from ..models.framework import SourceCandidate

PACKAGE_MANAGER_URL = (
    "https://www.nxp.com/design/design-center/software/automotive-software/"
    "automotive-software-package-manager:AUTO-SW-PACKAGE-MANAGER"
)
SOFTWARE_CATALOG_URL = "https://www.nxp.com/design/design-center/software/automotive-software:ATOSFTWR"
S32DS_PRODUCT_PAGE_URL = (
    "https://www.nxp.com/design/design-center/software/automotive-software-and-tools/s32-design-studio-ide:S32-DESIGN-STUDIO-IDE"
)

PACKAGE_MANAGER = SourceCandidate(
    url=PACKAGE_MANAGER_URL, label="NXP Automotive Software Package Manager",
    origin="official", kind="package_manager", requires_auth=True,
    notes="Serves bundles: versions validated against each other.",
)
SOFTWARE_CATALOG = SourceCandidate(
    url=SOFTWARE_CATALOG_URL, label="NXP software catalog",
    origin="official", kind="component_catalog", requires_auth=True,
    notes="Serves individual software components.",
)
S32DS_PRODUCT_PAGE = SourceCandidate(
    url=S32DS_PRODUCT_PAGE_URL, label="S32 Design Studio IDE product page",
    origin="official", kind="product_page", requires_auth=True,
    notes="S32DS downloads, one version at a time.",
)

DEFAULT_SOURCES: tuple[SourceCandidate, ...] = (PACKAGE_MANAGER, SOFTWARE_CATALOG)

P2_REQUIRES_S32DS_NOTE = (
    "Components delivered as an Eclipse update site are installed by an existing S32 "
    "Design Studio. With no Design Studio on the machine, install that first."
)

SOURCE_CATALOG: dict[str, tuple[SourceCandidate, ...]] = {
    "s32ds": (PACKAGE_MANAGER, S32DS_PRODUCT_PAGE, SOFTWARE_CATALOG),
}


def candidates_for(component: str) -> tuple[SourceCandidate, ...]:
    return SOURCE_CATALOG.get(component) or DEFAULT_SOURCES


def catalog_urls_for(component: str) -> tuple[str, ...]:
    return tuple(c.url for c in candidates_for(component) if c.url)

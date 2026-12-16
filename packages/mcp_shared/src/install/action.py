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

"""MCP action adapters for the install layer.

tool.install now has a minimal surface: ``sourceComponent``, ``installDir``,
``component``, and ``dryRun``.  Everything else is internal to the provider
(exe silent args, IA options, p2 IU discovery) and never exposed on the
action contract.
"""

from __future__ import annotations

import asyncio
from typing import Any

from ..action.models import ActionContract, ActionExecutable, ActionParameter
from .routing import InstallCoordinator
from .routing.registry import InstallProviderRegistry


# -- action builders --------------------------------------------------------

def build_install_offers_action(coord: InstallCoordinator) -> ActionExecutable:

    def _execute(params: dict[str, Any]) -> dict[str, Any]:
        component = params.get("component")
        components = params.get("components")
        installed = params.get("installed")
        if component:
            return coord.install_offers(components=[component], installed=installed)
        return coord.install_offers(components=components, installed=installed)

    return ActionExecutable(
        contract=ActionContract(
            name="tool.install_offers",
            description="List install offers, plans and sources for NXP tools.",
            params=(
                ActionParameter(name="component", required=False, schema={"type": "string", "description": "Single component."}),
                ActionParameter(name="components", required=False, schema={"type": "array", "items": {"type": "string"}, "description": "Several components."}),
                ActionParameter(name="installed", required=False, schema={"type": "object", "additionalProperties": {"type": ["string", "null"]}, "description": "Detection snapshot."}),
            ),
            category="install_tool",
            related_actions=("tool.install",),
        ),
        handler=lambda params: asyncio.to_thread(_execute, params or {}),
    )


def build_install_action(coord: InstallCoordinator) -> ActionExecutable:
    """Return the ``tool.install`` action with a minimal 4-param contract."""

    return ActionExecutable(
        contract=ActionContract(
            name="tool.install",
            description="Install, upgrade or provision one NXP tool component.",
            params=(
                ActionParameter(name="sourceComponent", required=False, schema={"type": "string", "description": "What to install: installer exe, update-site zip or URL, or a folder of candidates."}),
                ActionParameter(name="installDir", required=False, schema={"type": "string", "description": "Target directory. For p2 update sites: the existing S32 Design Studio installation to install into."}),
                ActionParameter(name="component", required=False, schema={"type": "string", "description": "Component to install."}),
                ActionParameter(name="dryRun", required=False, schema={"type": "boolean", "description": "Preview the command without running it."}),
            ),
            category="install_tool",
            preconditions=("Installer file must be on disk.", "On Windows the MCP server must be elevated."),
            related_actions=("tool.install_offers", "tool.install_status"),
        ),
        handler=lambda params: asyncio.to_thread(coord.install_blocking, params or {}),
    )


def build_install_status_action(coord: InstallCoordinator) -> ActionExecutable:
    return ActionExecutable(
        contract=ActionContract(
            name="tool.install_status",
            description="Poll an install that returned status='running'.",
            params=(
                ActionParameter(name="jobId", required=True, schema={"type": "string", "description": "jobId from tool.install."}),
                ActionParameter(name="waitMs", required=False, schema={"type": "integer", "minimum": 0, "description": "How long to wait for completion."}),
            ),
            category="install_tool",
            related_actions=("tool.install",),
        ),
        handler=lambda params: asyncio.to_thread(coord.install_status, params or {}),
    )


# -- entry point ------------------------------------------------------------

def build_install_actions(
    *providers: type,
    registry: "InstallProviderRegistry | None" = None,
) -> tuple[ActionExecutable, ...]:
    """Register ``providers`` and build the install actions.

    Defaults to the process-wide registry, which the gateway shares across
    product packages for cross-package routing (e.g. p2 into S32DS).
    """
    from .routing import INSTALL_PROVIDERS

    target = registry if registry is not None else INSTALL_PROVIDERS
    target.add(*providers)
    coord = InstallCoordinator(registry=target)

    return (
        build_install_offers_action(coord),
        build_install_action(coord),
        build_install_status_action(coord),
    )

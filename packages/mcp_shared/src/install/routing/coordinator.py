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

"""Install coordinator: routing, fallback chain, async jobs, and guidance."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

from ...detect import DETECTORS, S32DS_COMPONENT
from ..models.enums import InstallDelivery, InstallMethod, InstallStatus, QuestionKind
from ..models.framework import (
    InstallOffer,
    InstallQuestion,
    InstallResponse,
)
from ..models.framework.command import InstallCommand
from ..models.framework.context import InstallContext, InstallRoute
from ..source.guide import with_guidance
from ..source.source import looks_like_update_site
from ..source.sources_catalog import P2_REQUIRES_S32DS_NOTE, candidates_for
from ..provider import InstallProvider
from .jobs import JobTracker
from .registry import INSTALL_PROVIDERS, InstallProviderRegistry

_FALL_THROUGH = frozenset(
    {InstallStatus.REQUIRES_SOURCE, InstallStatus.REQUIRES_INSTALLER_FILE}
)

_DEFAULT_WAIT_MS = 45_000
_ADMIN_PROMPT_WAIT_MS = 120_000
_ACTION_NAME = "tool.install"
_INSTALLER_PARAM = "sourceComponent"


def _unsupported(component: str, provider: str, error: str, **extra: Any) -> dict[str, Any]:
    return {
        "status": str(InstallStatus.UNSUPPORTED),
        "component": component,
        "provider": provider,
        "error": error,
        **extra,
    }


def _route_path(path, patterns):
    if not path:
        return "", None, ()
    target = Path(path)
    if target.is_file():
        if target.suffix.lower() == ".zip":
            return str(target), None, ()
        return "", str(target), ()
    if not target.is_dir():
        return "", path, ()
    if looks_like_update_site(target):
        return str(target), None, ()
    zips = sorted(
        str(item)
        for item in target.glob("*.zip")
        if patterns and any(p.lower() in item.name.lower() for p in patterns)
    )
    if len(zips) > 1:
        return "", None, tuple(zips)
    return (zips[0] if zips else ""), str(target), ()




def _host_candidates(component: str) -> tuple[str, ...]:
    return tuple(tool.root for tool in DETECTORS.find_all(component))


def _snapshot(ctx: InstallContext | None = None) -> dict[str, str | None]:
    if ctx is not None and ctx.installed:
        return dict(ctx.installed)
    return DETECTORS.snapshot()


def _parse_quietly(params: dict[str, Any]) -> InstallContext:
    try:
        return InstallContext.from_params(params)
    except (ValueError, TypeError):
        return InstallContext(component=str(params.get("component") or ""))


def _build_fallback_chain(
    offers: list[InstallOffer],
    host_offer: InstallOffer | None = None,
) -> list[InstallOffer]:
    usable = [
        offer
        for offer in offers
        if not (
            offer.method is InstallMethod.EXE_INSTALLER
            and offer.delivery is InstallDelivery.INTO_S32DS
        )
    ] or list(offers)
    if host_offer is not None and not any(
        o.method is InstallMethod.P2_UPDATE_SITE for o in usable
    ):
        usable.append(host_offer)
    return sorted(usable, key=lambda o: (0 if o.method is InstallMethod.P2_UPDATE_SITE else 1, o.rank))


def _needs_admin_prompt(registry: InstallProviderRegistry, ctx: InstallContext) -> bool:
    name = Path(str(ctx.source or "")).name
    for provider_name in registry.list_providers():
        provider = registry.get(provider_name)
        if provider is None or not provider.needs_admin_prompt():
            continue
        if any(o.component == ctx.component for o in provider.offers()) or (
            name and provider.recognises(name)
        ):
            return True
    return False


class InstallCoordinator:
    """Owns routing, fallback, and async tracking for tool.install."""

    def __init__(
        self,
        registry: InstallProviderRegistry | None = None,
        jobs: JobTracker | None = None,
    ) -> None:
        self.registry = registry or INSTALL_PROVIDERS
        self.jobs = jobs or JobTracker()

    # -- public API ---------------------------------------------------------

    def install_offers(
        self,
        components: list[str] | None = None,
        installed: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        if not components:
            return {
                "components": sorted(self.registry.components()),
                "providers": self.registry.list_providers(),
                "offers": [o.to_dict() for o in self.registry.list_offers()],
                "installed": _snapshot(),
            }

        installed_snapshot = installed or _snapshot()
        plan = self.registry.plan(components, installed=installed_snapshot)
        return {
            "plan": plan.to_dict(),
            "installed": installed_snapshot,
            "missing": sorted(c for c in components if not installed_snapshot.get(c)),
            "offersByComponent": {
                c: [o.to_dict() for o in self.registry.offers_of(c, installed=installed_snapshot)]
                for c in components
            },
            "sourcesByComponent": {
                c: [candidate.to_dict() for candidate in candidates_for(c)]
                for c in components
            },
            "sourceGuidance": P2_REQUIRES_S32DS_NOTE,
        }

    def install(self, params: dict[str, Any]) -> dict[str, Any]:
        try:
            ctx = InstallContext.from_params(params)
        except (ValueError, TypeError) as exc:
            return _unsupported(
                str(params.get("component") or ""), str(params.get("provider") or ""), str(exc)
            )

        component = ctx.component
        if not component and ctx.source:
            return self._install_from_artifact(ctx)

        site, installer_path, ambiguous = _route_path(
            ctx.source,
            () if component == S32DS_COMPONENT else self.registry.patterns_for(component),
        )
        if ambiguous:
            return {
                "status": str(InstallStatus.REQUIRES_SELECTION),
                "component": component,
                "provider": "",
                "candidates": list(ambiguous),
                "error": f"Several update sites in {ctx.source} match {component}.",
                "nextStep": "Call tool.install again with the chosen zip as 'path'.",
            }
        site = ctx.repository or site

        if ctx.provider:
            return self._install_with_named_provider(ctx, installer_path, site)
        return self._install_with_fallback(ctx, installer_path, site)

    def install_status(self, params: dict[str, Any]) -> dict[str, Any]:
        return self.jobs.poll(params.get("jobId", ""), wait_s=_wait_s(params.get("waitMs")))

    def install_blocking(self, params: dict[str, Any]) -> dict[str, Any]:
        """Run install on the job pool; blocks the caller for at most waitMs.

        Meant to be called from a worker thread (asyncio.to_thread). Returns
        status='running' with a jobId if the install outlives the wait budget.
        """
        ctx = _parse_quietly(params)
        default_ms = (
            _ADMIN_PROMPT_WAIT_MS
            if _needs_admin_prompt(self.registry, ctx)
            else _DEFAULT_WAIT_MS
        )
        return self.jobs.submit(
            lambda: self.install(params),
            wait_s=_wait_s(ctx.wait_ms, default_ms),
            component=ctx.component,
            artifact=ctx.source or ctx.repository or "",
        )

    # -- routing ------------------------------------------------------------

    def _install_with_named_provider(
        self, ctx: InstallContext, installer_path: str | None, site: str
    ) -> dict[str, Any]:
        provider = self.registry.get(ctx.provider)
        if provider is None:
            known = ", ".join(self.registry.list_providers()) or "none"
            return _unsupported(
                ctx.component,
                ctx.provider,
                f"Unknown install provider '{ctx.provider}'. Known: {known}.",
            )
        route = self._route_for(ctx, provider, installer_path, site)
        return self._run_guided(provider, ctx, route)

    def _route_for(
        self,
        ctx: InstallContext,
        provider: InstallProvider,
        installer_path: str | None,
        site: str,
        component: str | None = None,
    ) -> InstallRoute:
        component = ctx.component if component is None else component
        host = provider.HOST_COMPONENT
        if not host:
            return InstallRoute(component=component, installer_path=installer_path)
        return InstallRoute(
            component=component,
            repository=site or None,
            s32ds_path=ctx.target or next(iter(_host_candidates(host)), None),
        )

    def _install_with_fallback(
        self, ctx: InstallContext, installer_path: str | None, site: str
    ) -> dict[str, Any]:
        component = ctx.component
        offers = self.registry.offers_of(component, installed=_snapshot(ctx))

        if ctx.source and not site:
            offers = [o for o in offers if o.method is not InstallMethod.P2_UPDATE_SITE]

        host_offer = None
        if site and component != S32DS_COMPONENT:
            host_offer = self.registry.p2_offer_for(component)

        chain = _build_fallback_chain(offers, host_offer)

        if not chain and not site:
            nsis = self.registry.fallback_for(installer_path)
            if nsis is not None:
                return self._run_guided(
                    nsis, ctx, InstallRoute(component=component, installer_path=installer_path)
                )

        if not chain:
            known = ", ".join(sorted(self.registry.components())) or "none"
            return _unsupported(
                component,
                "",
                f"No install provider is registered for component '{component}'. Known components: {known}.",
            )

        attempts: list[dict[str, str]] = []
        response: InstallResponse | None = None
        command: InstallCommand | None = None

        for idx, offer in enumerate(chain):
            provider = self.registry.get(offer.provider)
            if provider is None:
                continue
            command = provider.create(ctx, self._route_for(ctx, provider, installer_path, site))
            result = command.execute()
            response = InstallResponse(
                result=result, provider_name=provider.PROVIDER, was_fallback=idx > 0
            )
            attempts.append({
                "provider": offer.provider,
                "status": str(result.status),
                "error": result.error,
            })
            if result.status not in _FALL_THROUGH:
                break

        if response is None:
            return _unsupported("", "", "No usable install provider for this component.")

        response = self._apply_guidance(response)
        if response.result.status is InstallStatus.REQUIRES_EXISTING_S32DS:
            response = self._ask_for_standalone(response, chain)

        payload = self._enrich_payload(response.to_dict(), command)
        if len(attempts) > 1:
            payload["attempts"] = attempts
        return payload

    @staticmethod
    def _ask_for_standalone(
        response: InstallResponse, chain: list[InstallOffer]
    ) -> InstallResponse:
        standalone = tuple(
            o.provider
            for o in chain
            if o.method is InstallMethod.EXE_INSTALLER
            and o.delivery is InstallDelivery.STANDALONE
        )
        if not standalone:
            return response
        question = InstallQuestion(
            id="standalone_provider",
            prompt=(
                "No S32 Design Studio was found to install the update site into. "
                "Use the standalone installer instead?"
            ),
            kind=QuestionKind.CHOICE,
            param="provider",
            choices=standalone,
            why="Answer either this question or s32ds_path, not both.",
        )
        return dataclasses.replace(
            response,
            result=dataclasses.replace(
                response.result,
                questions=(*response.result.questions, question),
            ),
        )

    def _install_from_artifact(self, ctx: InstallContext) -> dict[str, Any]:
        from ..source import classify_artifact

        location = ctx.source or ""
        source = classify_artifact(location)
        if not source.ok:
            return _unsupported("", "", source.error, artifactKind=str(source.kind))

        match = self.registry.match_artifact(location, installed=_snapshot(ctx))
        if not match.ok or match.offer is None or match.provider is None:
            nsis = self.registry.fallback_for(location)
            if nsis is not None:
                return self._run_guided(
                    nsis,
                    ctx,
                    InstallRoute(component=Path(location).stem, installer_path=location),
                )
            return _unsupported("", "", match.error, artifactKind=str(source.kind))

        host = match.provider.HOST_COMPONENT
        route = InstallRoute(
            component=match.offer.component,
            installer_path=None if host else str(match.source.path),
            repository=match.source.repository or None,
            s32ds_path=(
                ctx.target
                or (ctx.installed or {}).get(host)
                or next(iter(_host_candidates(host)), None)
                if host
                else None
            ),
        )
        payload = self._run_guided(match.provider, ctx, route)
        payload["artifactKind"] = str(source.kind)
        if source.repository:
            payload["repository"] = source.repository
        return payload

    # -- execution ----------------------------------------------------------

    def _run_guided(
        self, provider: InstallProvider, ctx: InstallContext, route: InstallRoute
    ) -> dict[str, Any]:
        command = provider.create(ctx, route)
        result = command.execute()
        response = self._apply_guidance(
            InstallResponse(result=result, provider_name=provider.PROVIDER, was_fallback=False)
        )
        return self._enrich_payload(response.to_dict(), command)

    @staticmethod
    def _apply_guidance(response: InstallResponse) -> InstallResponse:
        guided = with_guidance(
            response.result,
            action_name=_ACTION_NAME,
            installer_param=_INSTALLER_PARAM,
            s32ds_candidates=_host_candidates(S32DS_COMPONENT),
        )
        return dataclasses.replace(response, result=guided)

    @staticmethod
    def _enrich_payload(
        payload: dict[str, Any], command: InstallCommand | None
    ) -> dict[str, Any]:
        if command is not None:
            payload["artifact"] = command.artifact
        return payload


def _wait_s(wait_ms: Any, default_ms: int = _DEFAULT_WAIT_MS) -> float:
    return max(0, int(default_ms if wait_ms is None else wait_ms)) / 1000.0

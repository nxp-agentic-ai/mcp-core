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

"""Turns a blocked install result into the questions that would unblock it."""

from __future__ import annotations

import dataclasses

from ..models.enums import InstallStatus, QuestionKind
from ..models.framework import InstallQuestion, InstallResult, SourceCandidate
from .sources_catalog import candidates_for

_ACTIONABLE = frozenset(
    {
        InstallStatus.REQUIRES_SOURCE,
        InstallStatus.REQUIRES_INSTALLER_FILE,
        InstallStatus.REQUIRES_EXISTING_S32DS,
        InstallStatus.REQUIRES_SELECTION,
    }
)


def questions_for(
    result: InstallResult,
    *,
    installer_param: str = "sourceComponent",
    s32ds_candidates: tuple[str, ...] = (),
) -> tuple[InstallQuestion, ...]:
    status = result.status

    if status is InstallStatus.REQUIRES_SOURCE:
        return (
            InstallQuestion(
                id="source",
                prompt=f"Download {result.component} from one of the locations listed in 'sources'.",
                kind=QuestionKind.PATH,
                param=installer_param,
                why="The artifact has to be downloaded by hand.",
            ),
        )

    if status is InstallStatus.REQUIRES_INSTALLER_FILE and result.candidates:
        return (
            InstallQuestion(
                id="installer_path",
                prompt="Several matching installers were found. Which one should be used?",
                kind=QuestionKind.CHOICE,
                param=installer_param,
                choices=result.candidates,
                why=result.error or "More than one installer matches.",
            ),
        )

    if status is InstallStatus.REQUIRES_INSTALLER_FILE:
        return (
            InstallQuestion(
                id="installer_path",
                prompt="Provide the path to the installer executable, or to a folder containing exactly one.",
                kind=QuestionKind.PATH,
                param=installer_param,
                why=result.error or "The supplied location is not a usable installer.",
            ),
        )

    if status is InstallStatus.REQUIRES_EXISTING_S32DS:
        return (
            InstallQuestion(
                id="s32ds_path",
                prompt=(
                    "Which S32 Design Studio installation should this be installed into?"
                    if s32ds_candidates
                    else (
                        "No S32 Design Studio was found. Install one first, or give the "
                        "path of an existing installation."
                    )
                ),
                kind=QuestionKind.CHOICE if s32ds_candidates else QuestionKind.PATH,
                param="installDir",
                choices=s32ds_candidates,
                default=s32ds_candidates[0] if len(s32ds_candidates) == 1 else "",
                why="An update site is installed by an existing S32 Design Studio.",
            ),
        )

    if status is InstallStatus.REQUIRES_SELECTION:
        return (
            InstallQuestion(
                id="iu_ids",
                prompt="This update site publishes several products. Which ones should be installed?",
                kind=QuestionKind.MULTI_CHOICE,
                param="iuIds",
                choices=result.candidates,
                why="Selection was requested; without it the whole site is installed.",
            ),
        )

    return ()


def next_step_for(result: InstallResult, *, action_name: str = "") -> str:
    if result.status not in _ACTIONABLE:
        return ""
    target = action_name or "the same action"
    return (
        f"Ask the questions below, then call {target} again with the answers filled "
        "into the named parameters."
    )


def with_guidance(
    result: InstallResult,
    *,
    action_name: str = "",
    installer_param: str = "sourceComponent",
    s32ds_candidates: tuple[str, ...] = (),
    sources: tuple[SourceCandidate, ...] | None = None,
) -> InstallResult:
    if result.status not in _ACTIONABLE:
        return result

    candidates = sources if sources is not None else candidates_for(result.component)
    return dataclasses.replace(
        result,
        questions=questions_for(result, installer_param=installer_param, s32ds_candidates=s32ds_candidates),
        next_step=next_step_for(result, action_name=action_name),
        sources=candidates if result.status in (InstallStatus.REQUIRES_SOURCE, InstallStatus.REQUIRES_INSTALLER_FILE) else result.sources,
    )



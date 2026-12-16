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

"""Stateless question/answer primitive.

Questions are derived from the status of a completed call, so guidance is
stateless: the agent re-invokes the same action with the answer filled in,
and the server keeps no session.

``param`` names the action parameter the answer belongs in, which is what
lets an agent apply an answer without a lookup table.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..enums import QuestionKind


@dataclass(frozen=True, slots=True)
class InstallQuestion:
    """One thing the user must answer before an install can continue."""

    id: str
    prompt: str
    kind: QuestionKind
    param: str = ""
    choices: tuple[str, ...] = ()
    default: str = ""
    why: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "prompt": self.prompt,
            "kind": str(self.kind),
            "param": self.param or self.id,
        }
        if self.choices:
            payload["choices"] = list(self.choices)
        if self.default:
            payload["default"] = self.default
        if self.why:
            payload["why"] = self.why
        return payload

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

"""Command contract: the framework only ever calls ``execute()``."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Generic, TypeVar

from .results import InstallResult


TRes = TypeVar("TRes", bound=InstallResult, covariant=True)


class InstallCommand(ABC, Generic[TRes]):
    @property
    def artifact(self) -> str:
        return ""

    @abstractmethod
    def execute(self) -> TRes: ...


class ResultCommand(InstallCommand[InstallResult]):
    """A command whose outcome is already known, e.g. rejected input."""

    def __init__(self, result: InstallResult, artifact: str = "") -> None:
        self._result = result
        self._artifact = artifact

    @property
    def artifact(self) -> str:
        return self._artifact

    def execute(self) -> InstallResult:
        return self._result

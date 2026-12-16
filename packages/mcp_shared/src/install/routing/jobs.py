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

"""Tracks install jobs that outlive the initial wait budget."""

from __future__ import annotations

import dataclasses
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any, Callable

from ..models.enums import InstallStatus

EXECUTOR_WORKERS = 4
JOB_TTL_S = 3600.0
_JOB_ID_LEN = 12
RUNNING_NEXT_STEP = (
    "The install is still running. Call tool.install_status with this "
    "jobId until the status is no longer 'running'. Do not start it again."
)


@dataclasses.dataclass(frozen=True, slots=True)
class _Job:
    future: Future
    created: float
    component: str
    artifact: str

    def running_payload(self, job_id: str) -> dict[str, Any]:
        return {
            "status": str(InstallStatus.RUNNING),
            "jobId": job_id,
            "component": self.component,
            "artifact": self.artifact,
            "nextStep": RUNNING_NEXT_STEP,
        }


class JobTracker:
    """Runs jobs on a pool and keeps the ones still running after the wait budget.

    Finished but never polled jobs are evicted after ``ttl_s`` on every public call.
    """

    def __init__(
        self,
        executor: ThreadPoolExecutor | None = None,
        *,
        ttl_s: float = JOB_TTL_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._executor = executor or ThreadPoolExecutor(
            max_workers=EXECUTOR_WORKERS, thread_name_prefix="install-cmd"
        )
        self._ttl_s = ttl_s
        self._clock = clock
        self._jobs: dict[str, _Job] = {}
        self._lock = threading.Lock()

    def submit(
        self,
        fn: Callable[[], dict[str, Any]],
        *,
        wait_s: float,
        component: str,
        artifact: str,
    ) -> dict[str, Any]:
        self.evict_stale()
        future = self._executor.submit(fn)
        try:
            return future.result(timeout=wait_s)
        except FutureTimeout:
            job_id = uuid.uuid4().hex[:_JOB_ID_LEN]
            job = _Job(future=future, created=self._clock(), component=component, artifact=artifact)
            with self._lock:
                self._jobs[job_id] = job
            return job.running_payload(job_id)

    def poll(self, job_id: str, *, wait_s: float) -> dict[str, Any]:
        self.evict_stale()
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            return {
                "status": str(InstallStatus.UNSUPPORTED),
                "jobId": job_id,
                "error": f"Unknown jobId '{job_id}'. It finished and was already reported, or the server restarted.",
            }
        try:
            payload = job.future.result(timeout=wait_s)
        except FutureTimeout:
            return job.running_payload(job_id)
        except Exception as exc:  # noqa: BLE001
            payload = {"status": str(InstallStatus.FAILED), "error": str(exc)}
        with self._lock:
            self._jobs.pop(job_id, None)
        return {**payload, "jobId": job_id}

    def evict_stale(self) -> None:
        cutoff = self._clock() - self._ttl_s
        with self._lock:
            stale = [
                job_id
                for job_id, job in self._jobs.items()
                if job.future.done() and job.created < cutoff
            ]
            for job_id in stale:
                del self._jobs[job_id]

    def __len__(self) -> int:
        with self._lock:
            return len(self._jobs)

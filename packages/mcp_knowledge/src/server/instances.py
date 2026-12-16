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

"""Registry of running knowledge MCP server instances based on OS file locks.

Several MCP server processes (one per stdio client, or gateway-hosted ones)
can share the same configuration file. They do not know each other, so each
process writes a small JSON file ``<pid>.json`` once, at startup, into an
``.instances`` directory next to the configuration file (or next to the
database directory when no configuration file is known), and keeps an
exclusive OS lock on that file for its whole lifetime.

The operating system releases the lock when the process ends, even when it
crashes or is killed, so liveness is exact and needs no heartbeat thread, no
timeouts and no PID-reuse guessing. The reader probes the lock without
blocking: lock held -> instance running; lock free -> process gone.

Each instance deletes only its own file on a clean exit (atexit). Nobody ever
deletes another instance's file: leftovers of crashed processes are reported
as stale and hidden from the listing once older than ``HIDE_DEAD_AFTER_S``.

Lock implementation:

* POSIX   - ``fcntl.flock`` (advisory, whole file; reading stays possible).
* Windows - ``msvcrt.locking`` on one byte placed far beyond the end of the
  file. Windows locks are mandatory, so locking a region outside the JSON
  content keeps the file readable by other processes.

Definitions:

* running          - the instance lock is held by a live process.
* stale            - metadata file exists but nobody holds the lock (the
                     process ended or crashed).
* unknown          - the file exists but cannot be inspected (typically
                     owned by another OS user without read permission).
* restart_required - the configuration file hash stored at instance startup
                     differs from the hash of the file on disk now.

All functions here are best effort and never raise to the caller.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import logging
import os
import socket
import sys
import threading
import time
from datetime import datetime, timezone

from nxp.mcp.knowledge.metadata import MCP_SERVER_NAME, MCP_SERVER_VERSION

logger = logging.getLogger(MCP_SERVER_NAME)

INSTANCES_DIR_NAME = ".instances"
HIDE_DEAD_AFTER_S = 24 * 3600.0

# Windows only: byte offset of the lock region (outside the JSON content).
_WIN_LOCK_OFFSET = 1 << 30

_IS_WINDOWS = sys.platform == "win32"

if _IS_WINDOWS:
    import msvcrt
else:
    import fcntl


# ---------------------------------------------------------------------------
# lock primitives
# ---------------------------------------------------------------------------

def _try_lock(fd: int) -> bool:
    """Take a non-blocking exclusive lock on *fd*. True when acquired."""
    try:
        if _IS_WINDOWS:
            os.lseek(fd, _WIN_LOCK_OFFSET, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            finally:
                os.lseek(fd, 0, os.SEEK_SET)
        else:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(fd: int) -> None:
    try:
        if _IS_WINDOWS:
            os.lseek(fd, _WIN_LOCK_OFFSET, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            finally:
                os.lseek(fd, 0, os.SEEK_SET)
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass


def _lock_is_held(path: str) -> bool | None:
    """True if another holder owns the lock, False if free, None if unknown."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except OSError:
        return None
    try:
        if _try_lock(fd):
            _unlock(fd)
            return False
        return True
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def instances_dir(config_file_path: str | None, db_path: str | None) -> str | None:
    """Directory holding the instance files, or None if nothing is known."""
    if config_file_path:
        base = os.path.dirname(os.path.abspath(str(config_file_path)))
    elif db_path:
        base = os.path.dirname(os.path.abspath(str(db_path)))
    else:
        return None
    return os.path.join(base, INSTANCES_DIR_NAME)


def config_hash(path: str | None) -> str | None:
    """sha256 (hex, first 16 chars) of the configuration file, None if unreadable."""
    if not path:
        return None
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    except OSError:
        return None


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# writer (runs inside each MCP server process)
# ---------------------------------------------------------------------------

class InstanceRegistration:
    """Owns ``<dir>/<pid>.json`` and holds its lock until the process ends."""

    def __init__(
        self,
        directory: str,
        config_file_path: str | None,
        db_path: str | None,
        ui_enabled: bool = False,
    ) -> None:
        self._dir = directory
        self._config_path = os.path.abspath(config_file_path) if config_file_path else None
        self._db_path = os.path.abspath(str(db_path)) if db_path else None
        self._ui_enabled = ui_enabled
        self._pid = os.getpid()
        self._started = time.time()
        # Hash of the configuration this process actually loaded at startup.
        self._loaded_hash = config_hash(self._config_path)
        self.file = os.path.join(directory, f"{self._pid}.json")
        self._fd: int | None = None

    def _payload(self) -> dict:
        return {
            "pid": self._pid,
            "host": socket.gethostname(),
            "server": MCP_SERVER_NAME,
            "version": MCP_SERVER_VERSION or None,
            "started_at": self._started,
            "config_path": self._config_path,
            "db_path": self._db_path,
            "loaded_config_hash": self._loaded_hash,
            "ui_enabled": self._ui_enabled,
        }

    def acquire(self) -> bool:
        """Create the file, write metadata once and take the lifetime lock."""
        os.makedirs(self._dir, exist_ok=True)
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
        fd = os.open(self.file, flags, 0o644)
        try:
            if not _try_lock(fd):
                # Same pid already registered by this very process; nothing to do.
                os.close(fd)
                return False
            os.ftruncate(fd, 0)
            os.write(fd, json.dumps(self._payload()).encode("utf-8"))
            try:
                os.fsync(fd)
            except OSError:
                pass
        except BaseException:
            os.close(fd)
            raise
        # The descriptor stays open on purpose: closing it (or process exit)
        # is what releases the lock.
        self._fd = fd
        atexit.register(self.release)
        logger.info("Instance file created: %s", self.file)
        return True

    def release(self) -> None:
        """Release the lock and delete this instance's own file (only its own)."""
        fd, self._fd = self._fd, None
        if fd is None:
            return
        _unlock(fd)
        try:
            os.close(fd)  # must be closed before unlink on Windows
        except OSError:
            pass
        try:
            os.unlink(self.file)
            logger.info("Instance file deleted: %s", self.file)
        except OSError:
            logger.info("Instance file could not be deleted (left as stale): %s", self.file)


_REG: InstanceRegistration | None = None
_REG_LOCK = threading.Lock()


def register_instance(config) -> bool:
    """Register this process once. Never raises; True when registered."""
    global _REG
    with _REG_LOCK:
        if _REG is not None:
            return True
        try:
            s = config.settings
            directory = instances_dir(s.config_file_path, s.db_path)
            if directory is None:
                return False
            reg = InstanceRegistration(
                directory, s.config_file_path, s.db_path, ui_enabled=bool(s.ui_server.enabled)
            )
            if not reg.acquire():
                return False
            _REG = reg
            return True
        except Exception:  # noqa: BLE001
            logger.exception("Failed to register instance")
            return False


# ---------------------------------------------------------------------------
# reader (used by the UI backend)
# ---------------------------------------------------------------------------

def list_instances(
    directory: str | None,
    config_file_path: str | None,
    now: float | None = None,
    hide_dead_after: float = HIDE_DEAD_AFTER_S,
) -> dict:
    """Return all known instances with their status and summary counts."""
    now = time.time() if now is None else now
    current_hash = config_hash(config_file_path)
    my_pid = os.getpid()
    items: list[dict] = []
    names: list[str] = []
    if directory and os.path.isdir(directory):
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            names = []
    for name in names:
        if not name.endswith(".json"):
            continue
        full = os.path.join(directory, name)  # type: ignore[arg-type]
        held = _lock_is_held(full)
        try:
            with open(full, "r", encoding="utf-8") as fh:
                d = json.load(fh)
            pid = int(d["pid"])
            started = float(d["started_at"])
        except PermissionError:
            # Another OS user's file we may not read: report, do not guess.
            stem = name[: -len(".json")]
            items.append(
                {
                    "pid": int(stem) if stem.isdigit() else 0,
                    "host": None,
                    "version": None,
                    "status": "unknown",
                    "restart_required": False,
                    "started_at": "",
                    "uptime_s": 0,
                    "loaded_config_hash": None,
                    "ui_enabled": False,
                    "is_ui_host": False,
                }
            )
            continue
        except (OSError, ValueError, KeyError, TypeError):
            continue

        if held is None:
            status = "unknown"
        elif held or pid == my_pid and _REG is not None:
            status = "running"
        else:
            status = "stale"
        if status == "stale" and now - started > hide_dead_after:
            continue  # hidden, never deleted

        loaded = d.get("loaded_config_hash")
        restart = bool(
            status == "running"
            and current_hash is not None
            and loaded is not None
            and loaded != current_hash
        )
        items.append(
            {
                "pid": pid,
                "host": d.get("host"),
                "version": d.get("version"),
                "status": status,
                "restart_required": restart,
                "started_at": _iso(started),
                "uptime_s": round(max(0.0, now - started), 0) if status == "running" else 0,
                "loaded_config_hash": loaded,
                "ui_enabled": bool(d.get("ui_enabled", False)),
                "is_ui_host": pid == my_pid,
            }
        )
    order = {"running": 0, "unknown": 1, "stale": 2}
    items.sort(key=lambda i: (order[i["status"]], i["pid"]))
    return {
        "directory": directory,
        "config_path": config_file_path,
        "current_config_hash": current_hash,
        "running": sum(1 for i in items if i["status"] == "running"),
        "stale": sum(1 for i in items if i["status"] == "stale"),
        "unknown": sum(1 for i in items if i["status"] == "unknown"),
        "restart_required": sum(1 for i in items if i["restart_required"]),
        "instances": items,
    }

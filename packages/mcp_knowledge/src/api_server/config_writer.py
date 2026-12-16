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

"""Comment-preserving editor for the knowledge server YAML configuration.

The corpora list lives under ``settings.corpora`` (standalone config) or
``server.knowledge.settings.corpora`` (gateway config). PyYAML would drop
every comment on a round trip, so the file is edited as text: only the lines
of the affected list item are inserted or removed.

Future database-configuration fields can be added here as further
``update_*`` helpers reusing :func:`_locate_corpora`.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
from datetime import datetime
import threading

import yaml

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]*$")
_SECTION_PATHS = (("settings",), ("servers", "knowledge", "settings"), ("server", "knowledge", "settings"))
_lock = threading.Lock()


class ConfigWriteError(ValueError):
    """Raised when the configuration cannot be updated."""


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _is_content(line: str) -> bool:
    s = line.strip()
    return bool(s) and not s.startswith("#")


def _find_key(lines: list[str], key: str, start: int, end: int, parent_indent: int) -> int | None:
    """Find ``key:`` as a direct child (first deeper indent) of a block."""
    child_indent: int | None = None
    for i in range(start, end):
        line = lines[i]
        if not _is_content(line):
            continue
        ind = _indent(line)
        if ind <= parent_indent:
            return None
        if child_indent is None:
            child_indent = ind
        if ind == child_indent and re.match(rf"^\s*{re.escape(key)}\s*:", line):
            return i
    return None


def _block_end(lines: list[str], idx: int) -> int:
    """Exclusive end of the block owned by the key at *idx*."""
    base = _indent(lines[idx])
    for j in range(idx + 1, len(lines)):
        if _is_content(lines[j]) and _indent(lines[j]) <= base:
            return j
    return len(lines)


def _locate_corpora(lines: list[str]) -> tuple[int, int, int, int]:
    """Return (corpora_line, items_start, items_end, item_indent)."""
    data = yaml.safe_load("".join(lines)) or {}
    path = None
    for cand in _SECTION_PATHS:
        node = data
        for k in cand:
            node = node.get(k) if isinstance(node, dict) else None
        if isinstance(node, dict):
            path = cand
            break
    if path is None:
        raise ConfigWriteError("No 'settings' or 'server->knowledge->settings' section found")

    start, end, parent_indent = 0, len(lines), -1
    idx = -1
    for key in (*path, "corpora"):
        found = _find_key(lines, key, start, end, parent_indent)
        if found is None:
            raise ConfigWriteError(f"Key {key!r} not found in configuration file")
        idx = found
        parent_indent = _indent(lines[idx])
        start, end = idx + 1, _block_end(lines, idx)

    # Locate list items inside [idx+1, end).
    first = next((i for i in range(idx + 1, end) if _is_content(lines[i])), None)
    if first is None or not lines[first].lstrip().startswith("-"):
        raise ConfigWriteError("'corpora' is empty or is not a block-style list; edit manually")
    return idx, first, end, _indent(lines[first])


def _items(lines: list[str], first: int, end: int, item_indent: int) -> list[tuple[int, int, str | None]]:
    """List of (start, end_exclusive, name) for each list item."""
    starts = [
        i
        for i in range(first, end)
        if _is_content(lines[i]) and _indent(lines[i]) == item_indent and lines[i].lstrip().startswith("-")
    ]
    out = []
    for n, s in enumerate(starts):
        limit = starts[n + 1] if n + 1 < len(starts) else end
        e = s + 1
        for j in range(s, limit):
            if _is_content(lines[j]):
                e = j + 1
        chunk = "".join(lines[s:e])
        name = None
        try:
            parsed = yaml.safe_load(chunk)
            if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
                name = parsed[0].get("name")
        except yaml.YAMLError:
            pass
        out.append((s, e, name))
    return out


def _read(path: str) -> tuple[list[str], str]:
    with open(path, "r", encoding="utf-8", newline="") as fh:
        text = fh.read()
    eol = "\r\n" if "\r\n" in text else "\n"
    return text.splitlines(keepends=True), eol


def _backup(path: str) -> str | None:
    """Copy *path* to ``<path>.<YYYYMMDD>.<N>.bak`` using the next free N."""
    if not os.path.isfile(path):
        return None
    stamp = datetime.now().strftime("%Y%m%d")
    n = 1
    while os.path.exists(f"{path}.{stamp}.{n}.bak"):
        n += 1
    dest = f"{path}.{stamp}.{n}.bak"
    shutil.copy2(path, dest)
    return dest


_BACKUP_RE = re.compile(r"^\d{8}\.\d+\.bak$")


def list_backups(path: str) -> list[str]:
    """Return the backup files created by :func:`_backup` for *path*."""
    folder = os.path.dirname(os.path.abspath(path))
    prefix = os.path.basename(path) + "."
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in sorted(names):
        if name.startswith(prefix) and _BACKUP_RE.match(name[len(prefix):]):
            full = os.path.join(folder, name)
            if os.path.isfile(full):
                out.append(full)
    return out



def _write(path: str, lines: list[str]) -> None:
    text = "".join(lines)
    yaml.safe_load(text)  # refuse to write a file that no longer parses
    _backup(path)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def to_config_path(config_file: str, value: str) -> str:
    """Return *value* in the form to store in the config file.

    Absolute paths on the same drive/root as the config file are stored
    relative to the config file's folder (POSIX separators); absolute paths
    that cannot be expressed relatively are kept absolute. Relative input is
    assumed to already be relative to the config folder and kept as is.
    """
    value = (value or "").strip()
    if not value:
        return value
    if not os.path.isabs(value):
        return value.replace("\\", "/")
    base = os.path.dirname(os.path.abspath(config_file))
    try:
        rel = os.path.relpath(os.path.normpath(value), base)
    except ValueError:  # different drives on Windows
        return os.path.normpath(value).replace("\\", "/")
    return rel.replace("\\", "/")


def _fmt_scalar(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    s = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


_VALUE_RE = re.compile(r"""^(?P<head>\s*[^:#\s][^:]*:\s*)(?P<val>"(?:[^"\\]|\\.)*"|'[^']*'|[^#]*?)(?P<tail>\s*(?:\s#.*)?)$""")


def update_setting(path: str, keys: tuple[str, ...] | list[str], value) -> None:
    """Set a scalar under the settings section (e.g. ``("embedder", "cache")``).

    Only the value is replaced; indentation and trailing comments are kept.
    Path-like values are the caller's responsibility (see :func:`to_config_path`).
    """
    with _lock:
        lines, eol = _read(path)
        data = yaml.safe_load("".join(lines)) or {}
        section = None
        for cand in _SECTION_PATHS:
            node = data
            for k in cand:
                node = node.get(k) if isinstance(node, dict) else None
            if isinstance(node, dict):
                section = cand
                break
        if section is None:
            raise ConfigWriteError("No 'settings' or 'server->knowledge->settings' section found")
        start, end, parent_indent = 0, len(lines), -1
        idx = -1
        for key in (*section, *keys):
            found = _find_key(lines, key, start, end, parent_indent)
            if found is None:
                raise ConfigWriteError(f"Key {key!r} not found in configuration file; edit manually")
            idx = found
            parent_indent = _indent(lines[idx])
            start, end = idx + 1, _block_end(lines, idx)
        raw = lines[idx].rstrip("\r\n")
        m = _VALUE_RE.match(raw)
        if not m or not m.group("val").strip():
            raise ConfigWriteError(f"Setting {'.'.join(keys)!r} is not a simple scalar; edit manually")
        tail = m.group("tail")
        lines[idx] = f"{m.group('head')}{_fmt_scalar(value)}{tail if tail.strip() else ''}{eol}"
        # keep a gap before an inline comment
        if tail.strip():
            lines[idx] = f"{m.group('head')}{_fmt_scalar(value)}  {tail.strip()}{eol}"
        _write(path, lines)


def update_corpus(path: str, name: str, group: str | None, dirs: list[str]) -> None:
    """Replace group and dirs of an existing corpus entry."""
    group = (group or "").strip() or None
    if group and not _NAME_RE.match(group):
        raise ConfigWriteError(f"Invalid group name {group!r}: use letters, digits, '_' and '-'")
    dirs = [to_config_path(path, d) for d in dirs if d and d.strip()]
    with _lock:
        lines, eol = _read(path)
        _, first, end, ind = _locate_corpora(lines)
        for s, e, n in _items(lines, first, end, ind):
            if n == name:
                pad = " " * ind
                new = [f'{pad}- name: "{name}"{eol}']
                if group:
                    new.append(f'{pad}  group: "{group}"{eol}')
                if dirs:
                    new.append(f"{pad}  dirs:{eol}")
                    new.extend(f'{pad}    - "{d}"{eol}' for d in dirs)
                else:
                    new.append(f"{pad}  dirs: []{eol}")
                if not lines[e - 1].endswith(("\n", "\r")):
                    new[-1] = new[-1].rstrip("\r\n")
                lines[s:e] = new
                _write(path, lines)
                return
        raise ConfigWriteError(f"Corpus {name!r} is not in the configuration")


def add_corpus(path: str, name: str, group: str | None = None, dirs: list[str] | None = None) -> None:
    """Append a corpus entry to ``settings.corpora``."""
    group = (group or "").strip() or None
    dirs = [to_config_path(path, d) for d in dirs] if dirs else dirs
    if not _NAME_RE.match(name or ""):
        raise ConfigWriteError(f"Invalid corpus name {name!r}")
    if group and not _NAME_RE.match(group):
        raise ConfigWriteError(f"Invalid group name {group!r}: use letters, digits, '_' and '-'")
    with _lock:
        lines, eol = _read(path)
        _, first, end, ind = _locate_corpora(lines)
        items = _items(lines, first, end, ind)
        if any(n == name for _, _, n in items):
            raise ConfigWriteError(f"Corpus {name!r} is already in the configuration")
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += eol
        pad = " " * ind
        new = [f'{pad}- name: "{name}"{eol}']
        if group:
            new.append(f'{pad}  group: "{group}"{eol}')
        if dirs:
            new.append(f"{pad}  dirs:{eol}")
            new.extend(f'{pad}    - "{d}"{eol}' for d in dirs)
        else:
            new.append(f"{pad}  dirs: []{eol}")
        at = items[-1][1]
        lines[at:at] = new
        _write(path, lines)


def remove_corpus(path: str, name: str) -> None:
    """Remove a corpus entry from ``settings.corpora``."""
    with _lock:
        lines, _ = _read(path)
        _, first, end, ind = _locate_corpora(lines)
        for s, e, n in _items(lines, first, end, ind):
            if n == name:
                del lines[s:e]
                _write(path, lines)
                return
        raise ConfigWriteError(f"Corpus {name!r} is not in the configuration")

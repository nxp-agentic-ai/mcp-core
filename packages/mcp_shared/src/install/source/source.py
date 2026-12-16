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

"""Install-source resolution, fetching and p2 repository normalisation."""

from __future__ import annotations

import dataclasses
import logging
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from ..models.enums import ArtifactKind, InstallSource

logger = logging.getLogger(__name__)

_REMOTE_PREFIXES = ("http://", "https://")
_URI_PREFIXES = ("jar:", "file:", *_REMOTE_PREFIXES)
_INSTALLER_SUFFIX = {"windows": ".exe", "linux": ".bin", "darwin": ".dmg"}
_SITE_MARKERS = (
    "p2.index", "content.jar", "content.xml", "artifacts.jar", "artifacts.xml",
    "compositeContent.jar", "compositeContent.xml",
    "compositeArtifacts.jar", "compositeArtifacts.xml",
)
_DOWNLOAD_TIMEOUT_S = 1800.0
_DOWNLOAD_CHUNK = 1 << 20

SourceLookup = Callable[[str], Sequence[str]]


@dataclass(frozen=True, slots=True)
class ResolvedSource:
    """Outcome of resolving one artifact location."""

    kind: ArtifactKind
    path: Path | None = None
    repository: str = ""
    url: str = ""
    origin: InstallSource = InstallSource.EXPLICIT
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error

    @property
    def is_remote(self) -> bool:
        return self.kind in (ArtifactKind.REMOTE_REPOSITORY, ArtifactKind.REMOTE_FILE)


@dataclass(frozen=True, slots=True)
class FetchResult:
    """Outcome of downloading a remote artifact."""

    path: Path | None = None
    url: str = ""
    bytes_written: int = 0
    elapsed_ms: int = 0
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error and self.path is not None


def is_remote(location: str | Path) -> bool:
    return str(location).strip().lower().startswith(_REMOTE_PREFIXES)


def normalise_repository(location: str | Path) -> str:
    text = str(location).strip()
    if text.startswith(_URI_PREFIXES):
        return text
    path = Path(text).resolve(strict=False)
    if not path.exists():
        raise ValueError(f"Update site not found: {path}")
    if path.is_dir():
        return path.as_uri()
    if path.suffix.lower() == ".zip":
        return f"jar:{path.as_uri()}!/"
    raise ValueError(f"Not a p2 update site: {path}")


def installer_suffix(platform: str) -> str:
    return _INSTALLER_SUFFIX.get(platform, ".exe")


def resolve_installer(location: str | Path, *, platform: str) -> ResolvedSource:
    suffix = installer_suffix(platform)
    try:
        path = Path(str(location)).resolve(strict=False)
    except (OSError, ValueError) as exc:
        return ResolvedSource(ArtifactKind.UNKNOWN, error=f"Invalid path: {exc}")

    if not path.exists():
        return ResolvedSource(ArtifactKind.UNKNOWN, error=f"Path not found: {path}")

    if path.is_file():
        if path.suffix.lower() != suffix:
            return ResolvedSource(ArtifactKind.UNKNOWN, error=f"{path.name} is not an installer for {platform}.")
        return ResolvedSource(ArtifactKind.EXE, path=path)

    candidates = sorted(c for c in path.iterdir() if c.is_file() and c.suffix.lower() == suffix)
    if not candidates:
        return ResolvedSource(ArtifactKind.UNKNOWN, error=f"No {suffix} installer found in {path}.")
    if len(candidates) > 1:
        names = ", ".join(c.name for c in candidates)
        return ResolvedSource(ArtifactKind.UNKNOWN, error=f"{path} contains several {suffix} files ({names}).")
    return ResolvedSource(ArtifactKind.INSTALLER_DIR, path=candidates[0])


def classify_artifact(location: str | Path, *, platform: str | None = None) -> ResolvedSource:
    platform = platform or ("windows" if os.name == "nt" else "linux")
    text = str(location).strip()

    if text.lower().startswith(_REMOTE_PREFIXES):
        if text.lower().endswith(".zip") or text.lower().endswith(installer_suffix(platform)):
            return ResolvedSource(ArtifactKind.REMOTE_FILE, url=text)
        return ResolvedSource(ArtifactKind.REMOTE_REPOSITORY, url=text, repository=text)

    if text.startswith(("jar:", "file:")):
        return ResolvedSource(ArtifactKind.P2_DIR, repository=text)

    try:
        path = Path(text).resolve(strict=False)
    except (OSError, ValueError) as exc:
        return ResolvedSource(ArtifactKind.UNKNOWN, error=f"Invalid path: {exc}")

    if not path.exists():
        return ResolvedSource(ArtifactKind.UNKNOWN, error=f"Path not found: {path}")

    if path.is_file() and path.suffix.lower() == ".zip":
        return ResolvedSource(ArtifactKind.P2_ZIP, path=path, repository=normalise_repository(path))

    if path.is_dir() and looks_like_update_site(path):
        return ResolvedSource(ArtifactKind.P2_DIR, path=path, repository=normalise_repository(path))

    return resolve_installer(path, platform=platform)


def resolve_source(
    location: str | Path | None,
    *,
    component: str = "",
    provider_location: str = "",
    lookup: SourceLookup | None = None,
    platform: str | None = None,
) -> tuple[ResolvedSource, tuple[str, ...]]:
    if location:
        resolved = classify_artifact(location, platform=platform)
        return dataclasses.replace(resolved, origin=InstallSource.EXPLICIT), ()

    if provider_location:
        resolved = classify_artifact(provider_location, platform=platform)
        return dataclasses.replace(resolved, origin=InstallSource.PROVIDER), ()

    suggestions: tuple[str, ...] = ()
    if lookup is not None and component:
        try:
            suggestions = tuple(dict.fromkeys(str(i) for i in lookup(component) if i))
        except Exception as exc:
            logger.warning("Source lookup for %r failed: %s", component, exc)

    return (
        ResolvedSource(
            ArtifactKind.UNKNOWN,
            origin=InstallSource.UNRESOLVED,
            error=f"No location known for {component or 'this component'}. Provide a local path or a URL.",
        ),
        suggestions,
    )


def fetch_to_temp(
    url: str,
    *,
    timeout_s: float = _DOWNLOAD_TIMEOUT_S,
    suggested_name: str = "",
) -> FetchResult:
    import httpx

    name = suggested_name or Path(url.split("?", 1)[0]).name or "download"
    suffix = Path(name).suffix or ".bin"
    start = time.monotonic()
    handle = tempfile.NamedTemporaryFile(prefix="nxp_download_", suffix=suffix, delete=False)
    target = Path(handle.name)
    written = 0
    try:
        with handle:
            with httpx.stream("GET", url, timeout=timeout_s, follow_redirects=True) as response:
                if response.status_code in (401, 403):
                    return FetchResult(url=url, error=f"{url} requires authentication. Download manually and pass the local path.")
                response.raise_for_status()
                for chunk in response.iter_bytes(_DOWNLOAD_CHUNK):
                    handle.write(chunk)
                    written += len(chunk)
    except httpx.HTTPStatusError as exc:
        _unlink_quietly(target)
        return FetchResult(url=url, error=f"Download failed with HTTP {exc.response.status_code}: {url}")
    except httpx.HTTPError as exc:
        _unlink_quietly(target)
        return FetchResult(url=url, error=f"Could not download {url}: {exc}")
    except OSError as exc:
        _unlink_quietly(target)
        return FetchResult(url=url, error=f"Could not write the download: {exc}")

    if written == 0:
        _unlink_quietly(target)
        return FetchResult(url=url, error=f"{url} returned an empty response.")

    return FetchResult(path=target, url=url, bytes_written=written, elapsed_ms=int((time.monotonic() - start) * 1000))


def looks_like_update_site(path: Path) -> bool:
    return any((path / marker).is_file() for marker in _SITE_MARKERS)


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass

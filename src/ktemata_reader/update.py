"""Self-updates using wheels attached to GitHub releases."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib import error, request

from . import __repository__, __version__

_API_ROOT = "https://api.github.com"
_TIMEOUT_SECONDS = 30
_VERSION_RE = re.compile(
    r"^[vV]?"
    r"(0|[1-9][0-9]*)\."
    r"(0|[1-9][0-9]*)\."
    r"(0|[1-9][0-9]*)"
    r"(?:-((?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*))*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)


@dataclass(frozen=True)
class _SemanticVersion:
    core: tuple[int, int, int]
    prerelease: tuple[str, ...]


def _parse_version(value: str) -> _SemanticVersion:
    match = _VERSION_RE.fullmatch(value.strip())
    if match is None:
        raise ValueError(f"not a semantic version: {value!r}")
    prerelease = tuple(match.group(4).split(".")) if match.group(4) else ()
    return _SemanticVersion(
        core=tuple(int(part) for part in match.group(1, 2, 3)),
        prerelease=prerelease,
    )


def _compare_versions(left: _SemanticVersion, right: _SemanticVersion) -> int:
    """Return a negative, zero, or positive value using SemVer precedence."""
    if left.core != right.core:
        return (left.core > right.core) - (left.core < right.core)
    if left.prerelease == right.prerelease:
        return 0
    if not left.prerelease:
        return 1
    if not right.prerelease:
        return -1

    for left_part, right_part in zip(left.prerelease, right.prerelease):
        if left_part == right_part:
            continue
        left_numeric = left_part.isascii() and left_part.isdigit()
        right_numeric = right_part.isascii() and right_part.isdigit()
        if left_numeric and right_numeric:
            return (int(left_part) > int(right_part)) - (
                int(left_part) < int(right_part)
            )
        if left_numeric != right_numeric:
            return -1 if left_numeric else 1
        return (left_part > right_part) - (left_part < right_part)

    return (len(left.prerelease) > len(right.prerelease)) - (
        len(left.prerelease) < len(right.prerelease)
    )


def _urlopen(url: str):
    headers = {"User-Agent": "ktemata-reader-updater"}
    if url.startswith(_API_ROOT + "/"):
        headers.update(
            {
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
        )
    return request.urlopen(
        request.Request(url, headers=headers), timeout=_TIMEOUT_SECONDS
    )


class Updater:
    """Check the repository's latest release and install its Python wheel."""

    def __init__(
        self,
        current_version: str = __version__,
        repository: str = __repository__,
    ) -> None:
        self.current_version = current_version
        self.repository = repository

    def check_and_install(self) -> str | None:
        """Install a newer release wheel, or return ``None`` if up to date."""
        try:
            current = _parse_version(self.current_version)
        except ValueError as exc:
            raise RuntimeError(f"Invalid current version: {exc}") from exc

        release = self._fetch_latest_release()
        tag = release.get("tag_name")
        if not isinstance(tag, str) or not tag.strip():
            raise RuntimeError("The latest GitHub release has no valid tag_name")
        try:
            latest = _parse_version(tag)
        except ValueError as exc:
            raise RuntimeError(f"Invalid latest release version: {exc}") from exc

        if _compare_versions(latest, current) <= 0:
            return None

        new_version = tag.strip()
        if new_version[0] in "vV":
            new_version = new_version[1:]
        wheel = self._select_wheel(release.get("assets"), new_version)

        with tempfile.TemporaryDirectory(prefix="ktemata-reader-update-") as directory:
            wheel_path = Path(directory) / Path(wheel["name"]).name
            self._download_wheel(wheel["browser_download_url"], wheel_path)
            self._install_wheel(wheel_path)
        return new_version

    def _fetch_latest_release(self) -> dict[str, Any]:
        url = f"{_API_ROOT}/repos/{self.repository}/releases/latest"
        try:
            with _urlopen(url) as response:
                release = json.loads(response.read())
        except (error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Could not fetch the latest GitHub release: {exc}") from exc
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise RuntimeError(f"GitHub returned an invalid release response: {exc}") from exc
        if not isinstance(release, dict):
            raise RuntimeError("GitHub returned an invalid release response")
        return release

    @staticmethod
    def _select_wheel(assets: Any, version: str) -> dict[str, str]:
        if not isinstance(assets, list):
            raise RuntimeError("The latest GitHub release has no asset list")
        expected_name = f"ktemata_reader-{version}-py3-none-any.whl"
        for asset in assets:
            if (
                isinstance(asset, dict)
                and asset.get("name") == expected_name
                and isinstance(asset.get("browser_download_url"), str)
                and asset["browser_download_url"]
            ):
                return asset
        raise RuntimeError(
            f"Release {version} has no downloadable wheel named {expected_name}"
        )

    @staticmethod
    def _download_wheel(url: str, destination: Path) -> None:
        try:
            with _urlopen(url) as response, destination.open("wb") as wheel_file:
                shutil.copyfileobj(response, wheel_file)
        except (error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Could not download the update wheel: {exc}") from exc

    @staticmethod
    def _install_wheel(wheel_path: Path) -> None:
        command = [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--upgrade",
            str(wheel_path),
        ]
        try:
            subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
            )
        except subprocess.CalledProcessError as exc:
            details = (exc.stderr or exc.stdout or "").strip()
            message = "Could not install the update with pip"
            if details:
                message = f"{message}: {details}"
            raise RuntimeError(message) from exc
        except OSError as exc:
            raise RuntimeError(f"Could not run pip to install the update: {exc}") from exc

"""Where releases come from: the Bandit/UnifiOptimizer GitHub repository.

This project is maintained in that fork, not on PyPI (the ``unifioptimizer``
name there is the upstream project's). A release is a ``vX.Y.Z`` tag with a
GitHub release carrying the wheel, UI bundled, that ``.github/workflows/
release.yml`` builds. The version check, the release link and the self-upgrade
download all come from here, so the repository is named in one place.
"""

from __future__ import annotations

from typing import Optional

#: The repository releases are published from, ``owner/name``.
RELEASE_REPO = "Bandit/UnifiOptimizer"

REPO_URL = f"https://github.com/{RELEASE_REPO}"

#: GitHub's "latest release" endpoint: the newest non-draft, non-prerelease.
LATEST_RELEASE_API = f"https://api.github.com/repos/{RELEASE_REPO}/releases/latest"

#: The distribution name the wheel is built under.
DIST_NAME = "unifioptimizer"


def release_page_url(version: str) -> str:
    """The release's page on GitHub."""
    return f"{REPO_URL}/releases/tag/v{version}"


def wheel_url(version: str) -> str:
    """The release's wheel asset (pure Python, so one file for every platform)."""
    return f"{REPO_URL}/releases/download/v{version}/{DIST_NAME}-{version}-py3-none-any.whl"


def version_from_tag(tag: object) -> Optional[str]:
    """``"v0.9.2"`` -> ``"0.9.2"``; None for anything that is not a string."""
    if not isinstance(tag, str):
        return None
    tag = tag.strip()
    return tag[1:] if tag[:1] in ("v", "V") else tag


__all__ = [
    "DIST_NAME",
    "LATEST_RELEASE_API",
    "RELEASE_REPO",
    "REPO_URL",
    "release_page_url",
    "version_from_tag",
    "wheel_url",
]

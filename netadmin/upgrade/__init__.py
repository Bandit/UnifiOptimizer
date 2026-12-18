"""Self-update foundation: install-method detection + release version check
(docs/ARCHITECTURE.md section 23).

This package currently holds the *foundation* only: detecting how the daemon
was installed (:mod:`netadmin.upgrade.detect`) and a background job that checks
GitHub for a newer release (:mod:`netadmin.upgrade.checker`). The API routes, the
web banner, and the pip self-upgrade runner are later phases of the same
design and are not implemented here.
"""

from netadmin.upgrade.checker import (
    LATEST_RELEASE_API,
    VersionChecker,
    VersionStatus,
    build_version_checker,
    parse_version,
)
from netadmin.upgrade.detect import InstallInfo, InstallMethod, UpdateVariant, detect_install_method

__all__ = [
    "LATEST_RELEASE_API",
    "VersionChecker",
    "VersionStatus",
    "build_version_checker",
    "parse_version",
    "InstallInfo",
    "InstallMethod",
    "UpdateVariant",
    "detect_install_method",
]

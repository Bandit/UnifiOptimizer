"""Suite-wide test setup that must run before any ``netadmin`` module logs.

``netadmin.logging.get_logger`` configures the package logger on first use with
a rotating file under ``data/logs`` and a ``RichHandler(rich_tracebacks=True)``
console. In tests that is wrong twice over: it writes log files into the
checkout, and every ``logger.exception`` renders a syntax-highlighted traceback
through pygments -- ~0.1 s each. The storage-outage tests log hundreds of them,
and that rendering was most of the suite's wall time (one test: 87 s, of which
pygments was 85%).

So the package logger is marked configured, given no handlers of its own, and
left to propagate to the root logger, where pytest's capture records it (shown
on failure, visible to ``caplog``). Production logging is untouched.
"""

from __future__ import annotations

import logging

import pytest

import netadmin.logging as netadmin_logging


def _quiet_package_logger() -> None:
    root = logging.getLogger("netadmin")
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    root.setLevel(logging.INFO)
    root.propagate = True
    netadmin_logging._configured = True


_quiet_package_logger()


@pytest.fixture(autouse=True)
def _reset_package_logging():
    """Undo a ``configure_logging()`` a test triggered (e.g. by running the CLI)."""
    yield
    if logging.getLogger("netadmin").handlers or not logging.getLogger("netadmin").propagate:
        _quiet_package_logger()

"""Home Assistant Ingress: serving the dashboard under the Supervisor's proxy path.

With Ingress, Home Assistant serves the app at
``https://<home-assistant>/api/hassio_ingress/<token>/`` and proxies to the
app with that prefix stripped, telling it the prefix in the ``X-Ingress-Path``
header. The server never needs the prefix to route (it sees ``/api/...`` and
``/issues/42`` as usual), but the page in the browser does: every URL it builds
(its scripts, API calls, the ``/ws`` socket, router links) must carry it, or it
resolves against Home Assistant's root and misses.

So the server writes the prefix into ``index.html`` as a ``<base href>``, and
the web app reads it back from ``document.baseURI`` (``web/src/api/base.ts``).
Served directly on the app's own port, the base is ``/`` and nothing changes.

Trust: a request that came through Ingress has passed Home Assistant's login
already. :func:`is_trusted_ingress` lets the API treat it like one that
presented the API token, but only when its direct peer is the address named in
``NETADMIN_INGRESS_PEER``, which the add-on sets to the Supervisor's fixed
address on the internal ``hassio`` network. Outside Home Assistant the variable
is unset and nothing is trusted; a client on the LAN cannot borrow the trust by
sending the header, because its peer address is its own.
"""

from __future__ import annotations

import html
import os
import re
from typing import Any, Optional

__all__ = [
    "INGRESS_PATH_HEADER",
    "INGRESS_PEER_ENV",
    "ingress_path",
    "render_index",
    "is_trusted_ingress",
]

INGRESS_PATH_HEADER = b"x-ingress-path"
INGRESS_PEER_ENV = "NETADMIN_INGRESS_PEER"

# The Supervisor's prefix: /api/hassio_ingress/<token>, the token URL-safe.
# Anything else is ignored rather than echoed into the page.
_INGRESS_PATH_RE = re.compile(r"^/api/hassio_ingress/[A-Za-z0-9_\-]{1,256}$")


def _header(scope: Any, name: bytes) -> Optional[str]:
    for key, value in scope.get("headers", []) or []:
        if key.lower() == name:
            return value.decode("latin-1")
    return None


def ingress_path(scope: Any) -> str:
    """The Ingress prefix this request was served under, or ``""``.

    ``""`` when there is no ``X-Ingress-Path`` header or it is not the
    Supervisor's shape, so a malformed or hostile value never reaches the page.
    """
    raw = (_header(scope, INGRESS_PATH_HEADER) or "").strip().rstrip("/")
    return raw if _INGRESS_PATH_RE.match(raw) else ""


def render_index(template: str, base_path: str) -> str:
    """``index.html`` with a ``<base href>`` for ``base_path`` (``""`` = the root).

    The tag goes first in ``<head>`` so every relative URL after it (the built
    scripts and styles, the favicon) resolves against it.
    """
    href = html.escape((base_path or "") + "/", quote=True)
    tag = f'<base href="{href}" />'
    match = re.search(r"<head[^>]*>", template, flags=re.IGNORECASE)
    if match is None:
        return tag + template
    return template[: match.end()] + "\n    " + tag + template[match.end() :]


def is_trusted_ingress(scope: Any) -> bool:
    """Whether this request came through Home Assistant's Ingress proxy.

    Both must hold: the direct peer is the configured Supervisor address (the
    kernel supplies it; a caller cannot forge it), and the request carries a
    well-formed ``X-Ingress-Path``. With ``NETADMIN_INGRESS_PEER`` unset,
    nothing is trusted.
    """
    peer = os.environ.get(INGRESS_PEER_ENV, "").strip()
    if not peer:
        return False
    client = scope.get("client")
    if not client or client[0] != peer:
        return False
    return bool(ingress_path(scope))

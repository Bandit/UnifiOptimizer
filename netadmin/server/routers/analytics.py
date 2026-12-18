"""Analytics router: ``GET /api/analytics/wifi-history``.

The live detectors' roam and disconnect rules replayed over stored events
(:mod:`netadmin.analytics.wifi_history`), so a backfilled event log is judged
rather than only stored. Read-only: nothing here opens, resolves or alerts.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Query, Request

from netadmin.analytics.wifi_history import wifi_history
from netadmin.server.serialize import get_store

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

#: The local event retention (events are pruned at about 30 days).
_MAX_WINDOW_S = 30 * 86_400


@router.get("/wifi-history")
async def get_wifi_history(
    request: Request,
    window_s: int = Query(default=_MAX_WINDOW_S, ge=3600, le=_MAX_WINDOW_S),
) -> dict[str, Any]:
    """Every hour in the window where a roam/disconnect rule would have fired.

    Per client: roam-quality, ping-pong and flaky-client episodes with their
    evidence. Site-wide: where roams land (AP and band, and the share that
    landed worse), the AP pairs clients move between, band changes, and where
    disconnects happen. Thresholds are the live detectors', including overrides.
    """
    store = get_store(request)
    settings = getattr(request.app.state, "settings", None)
    now = int(time.time())
    result = wifi_history(store, now - window_s, now, settings=settings)
    result["window_s"] = window_s
    return result


__all__ = ["router"]

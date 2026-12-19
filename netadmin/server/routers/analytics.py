"""Analytics router: ``GET /api/analytics/wifi-history``.

The live detectors' roam and disconnect rules replayed over stored events
(:mod:`netadmin.analytics.wifi_history`), so a backfilled event log is judged
rather than only stored. Read-only: nothing here opens, resolves or alerts.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Query, Request

from netadmin.analytics.change_outcomes import change_outcomes
from netadmin.analytics.wifi_history import wifi_history
from netadmin.server.serialize import entity_ref_map, get_store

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


@router.get("/change-outcomes")
async def get_change_outcomes(
    request: Request,
    window_s: int = Query(default=_MAX_WINDOW_S, ge=3600, le=_MAX_WINDOW_S),
) -> dict[str, Any]:
    """Every recorded settings change in the window, with what happened after it.

    Radio power, channel, width and minimum RSSI, Wi-Fi network settings and
    firmware, grouped into changes made together; each with failed connections,
    disconnects, weak connections, roams and radio satisfaction before and after,
    for the changed radios and the whole network, and a verdict.
    """
    store = get_store(request)
    result = change_outcomes(store, int(time.time()), window_s=window_s)
    names = entity_ref_map(
        store, [it["entity_id"] for c in result["changes"] for it in c["changes"]]
    )
    for c in result["changes"]:
        for it in c["changes"]:
            it["entity"] = names.get(it["entity_id"])
    return result


__all__ = ["router"]

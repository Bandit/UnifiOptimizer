"""Network ``v2`` system-log: the event log on consoles that removed ``stat/event``.

UniFi Network 9+ on UniFi OS dropped the classic ``stat/event`` route (404) and
its ``list/event`` stand-in answers only to a body it will not accept over GET.
What the Network UI's own activity timeline reads instead is::

    POST /proxy/network/v2/api/site/{site}/system-log/all
    {"timestampFrom": ms, "timestampTo": ms, "categories": [...],
     "pageNumber": 0, "pageSize": N}
    -> {"data": [entry, ...], "page_number": n, "total_page_count": m, ...}

It is a *search*, not a write (the POST only carries the query), it is served to
an API key, and it is the only event source an API-key-only install has -- the
events WebSocket needs a password session. The client allows exactly this one
POST (``READ_QUERY_ENDPOINTS`` in :mod:`.client`).

An entry looks like (LIVE-VALIDATED on Network 11.1, UDR7; values invented)::

    {"id": "<uuid>", "key": "CLIENT_ROAMED_2", "event": "CLIENT_ROAMED",
     "category": "CLIENT_DEVICES", "timestamp": 1797571935000,
     "message_raw": "{CLIENT} roamed from {DEVICE_FROM} to {DEVICE_TO}. ...",
     "parameters": {
        "CLIENT": {"id": "<client mac>", "name": "<alias>", "hostname": "<host>"},
        "DEVICE_FROM": {"id": "<ap mac>", "name": "<ap>", "model": "U7-Lite"},
        "DEVICE_TO": {"id": "<ap mac>", "name": "<ap>", "model": "UDR7"},
        "SIGNAL_STRENGTH": {"id": "<client mac>", "name": "-79"},
        "PREVIOUS_SIGNAL_STRENGTH": {"id": "<client mac>", "name": "-82"},
        "CHANNEL": {"id": "<client mac>", "name": "9"}, "RADIO_BAND": {"name": "ng"},
        "WLAN": {"id": "<uuid>", "name": "<ssid>"}, ...}}

Object parameters (CLIENT, DEVICE*) carry their MAC in ``id``. Scalar parameters
carry their value in ``name`` -- and on roams their ``id`` is the *client's MAC*,
so a scalar is never read from ``id``. Connect and disconnect name the AP as
``DEVICE``; a disconnect adds ``DURATION`` (``id`` = seconds connected). A roam's
``DEVICE_FROM``/``DEVICE_TO`` may be a console with built-in radios (a UDR7),
which inventory holds as a gateway, not an AP.

:func:`to_events` maps entries onto the classic :class:`Event` shape the rest of
ingest already understands (``EVT_WU_Roam`` with ``user``/``ap``/``time``...), so
normalizing, dedupe, entity resolution, coverage accounting and every detector
that reads roams and disconnects work unchanged. v2 entries carry no 802.11
reason code, so a mapped disconnect has none; ``client.flaky`` weighs a code-less
disconnect at its default weight.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional

from netadmin.domain.event_messages import render_message
from netadmin.logging import get_logger

from .models import Event

logger = get_logger("ingest.unifi.system_log")

#: The v2 endpoint, relative to ``/v2/api/site/{site}/``.
SYSTEM_LOG_ENDPOINT = "system-log/all"

#: Categories requested. ``CLIENT_DEVICES`` carries client connect, disconnect
#: and roam -- the stream the WiFi detectors consume. The server rejects
#: unknown category names with a 400, so only values it is known to accept.
SYSTEM_LOG_CATEGORIES: tuple[str, ...] = ("CLIENT_DEVICES",)

#: Entries per page. 3000 is live-validated (a console's whole ~9-day retention
#: of client events fit in one page); the server reports the page count.
SYSTEM_LOG_PAGE_SIZE = 3000

#: Hard stop on pages per read, so a misbehaving page count cannot spin forever.
SYSTEM_LOG_MAX_PAGES = 100

# v2 keys carry a schema-version suffix (``CLIENT_ROAMED_2``); the stem decides.
_VERSION_SUFFIX = re.compile(r"_\d+$")

#: v2 key stem -> classic event key.
KEY_MAP: dict[str, str] = {
    "CLIENT_ROAMED": "EVT_WU_Roam",
    "CLIENT_CONNECTED_WIRELESS": "EVT_WU_Connected",
    "CLIENT_DISCONNECTED_WIRELESS": "EVT_WU_Disconnected",
    "CLIENT_CONNECTED_WIRED": "EVT_LU_Connected",
    "CLIENT_DISCONNECTED_WIRED": "EVT_LU_Disconnected",
}

_MAC = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")


def classic_key(v2_key: Optional[str]) -> Optional[str]:
    """Map a v2 key to its classic ``EVT_*`` key; unknown keys pass through."""
    if not v2_key:
        return None
    return KEY_MAP.get(_VERSION_SUFFIX.sub("", v2_key), v2_key)


def _param(params: dict[str, Any], name: str) -> Any:
    """A scalar parameter's value: its ``name`` (never ``id``, see module doc)."""
    value = params.get(name)
    if isinstance(value, dict):
        got = value.get("name")
        return None if got in (None, "") else got
    return value


def _mac(params: dict[str, Any], name: str) -> Optional[str]:
    """An object parameter's MAC address (its ``id``), lower-cased, or None."""
    value = params.get(name)
    candidate = value.get("id") if isinstance(value, dict) else value
    if isinstance(candidate, str) and _MAC.match(candidate.strip().lower()):
        return candidate.strip().lower()
    return None


def _int(value: Any) -> Optional[int]:
    try:
        return int(str(value).strip().split()[0])
    except (TypeError, ValueError, IndexError):
        return None


def to_event(entry: dict[str, Any]) -> Optional[Event]:
    """Map one system-log entry to a classic :class:`Event`; None if unusable."""
    key = classic_key(entry.get("key"))
    ts = entry.get("timestamp")
    if not key or not isinstance(ts, (int, float)) or isinstance(ts, bool):
        return None
    params = entry.get("parameters")
    params = params if isinstance(params, dict) else {}

    payload: dict[str, Any] = {
        "key": key,
        "time": int(ts),
        "msg": render_message(entry.get("message_raw") or entry.get("title_raw"), params),
        "subsystem": "wlan" if key.startswith("EVT_WU_") else "lan",
        "source": "system-log",
        "v2_key": entry.get("key"),
    }
    if entry.get("id"):
        payload["_id"] = str(entry["id"])

    client = _mac(params, "CLIENT")
    if client:
        payload["user"] = client
        info = params.get("CLIENT")
        if isinstance(info, dict):
            if info.get("hostname"):
                payload["hostname"] = info["hostname"]
            if info.get("name"):
                payload["client_name"] = info["name"]

    # A roam names both ends; connect/disconnect name the AP as DEVICE.
    ap_to = _mac(params, "DEVICE_TO") or _mac(params, "DEVICE")
    ap_from = _mac(params, "DEVICE_FROM")
    if key.startswith("EVT_LU_"):
        if ap_to:
            payload["sw"] = ap_to
    else:
        if ap_to:
            payload["ap"] = ap_to
        if ap_from:
            payload["ap_from"] = ap_from
            # Kept as data too: when an end is a console with built-in radios it
            # resolves as no AP entity, and pingpong counts APs from these MACs.
            payload["ap_to"] = ap_to

    for field, param in (
        ("channel", "CHANNEL"),
        ("rssi", "SIGNAL_STRENGTH"),
        ("prev_rssi", "PREVIOUS_SIGNAL_STRENGTH"),
        ("prev_channel", "PREVIOUS_CHANNEL"),
        ("channel_width", "CHANNEL_WIDTH"),
    ):
        number = _int(_param(params, param))
        if number is not None:
            payload[field] = number
    for field, param in (
        ("radio", "RADIO_BAND"),
        ("prev_radio", "PREVIOUS_RADIO_BAND"),
        ("ssid", "WLAN"),
        ("ip", "IP"),
        ("wifi_stats", "WIFI_STATS"),
    ):
        text = _param(params, param)
        if text not in (None, ""):
            payload[field] = str(text)
    duration = params.get("DURATION")
    if isinstance(duration, dict):
        seconds = _int(duration.get("id"))
        if seconds is not None:
            payload["duration_s"] = seconds

    try:
        return Event.model_validate(payload)
    except Exception:  # noqa: BLE001 - one odd entry must not sink the page
        logger.debug("system-log entry %r not mappable; skipped", entry.get("id"))
        return None


def to_events(entries: Iterable[Any]) -> list[Event]:
    """Map a page of entries, skipping any that do not carry a key and time."""
    events: list[Event] = []
    for entry in entries:
        if isinstance(entry, dict):
            event = to_event(entry)
            if event is not None:
                events.append(event)
    return events


__all__ = [
    "KEY_MAP",
    "SYSTEM_LOG_CATEGORIES",
    "SYSTEM_LOG_ENDPOINT",
    "SYSTEM_LOG_MAX_PAGES",
    "SYSTEM_LOG_PAGE_SIZE",
    "classic_key",
    "to_event",
    "to_events",
]

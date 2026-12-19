"""Network ``v2`` WiFi connectivity events: failed connections and failed roams.

The Network UI's Connectivity view (Insights) lists every client attempt that
failed and the step it failed at -- association, authentication, DHCP, DNS. No
other source carries these: a client that never connects leaves nothing in the
system-log, which records only connects, disconnects and roams. The view reads::

    POST /proxy/network/v2/api/site/{site}/wifi-connectivity/events
    {"eventTypes": ["FAILED_CONNECTION", "FAILED_ROAMING"],
     "timestampFrom": ms, "timestampTo": ms, "pageNumber": 0, "pageSize": N,
     ...empty filter lists...}
    -> {"data": [entry, ...], "has_next": bool, "total_page_count": m, ...}

Like the system-log it is a search, not a write: the POST only carries the query,
and the client allows it by name (``READ_QUERY_ENDPOINTS`` in :mod:`.client`).

A failed connection looks like (LIVE-VALIDATED on Network 11.1; values
invented)::

    {"id": "<uuid>", "type": "FAILED_CONNECTION", "time": 1797672208000,
     "status": "AUTHENTICATION_FAILURE", "failure_step": "AUTHENTICATION",
     "client": {"mac": "<client mac>", "name": "<alias>", "hostname": "<host>"},
     "endpoint": {"device_mac": "<ap mac>", "device_name": "<ap>", "band": "na",
                  "channel": 149, "channel_width": 80, "rssi": -57,
                  "wlan_name": "<ssid>"},
     "statistics": {"total_attempts": 1, ...}}

A failed roam carries ``from_endpoint``/``to_endpoint`` instead of ``endpoint``,
plus ``fast_roaming`` and ``disconnection_duration_seconds``. The AP may be a
console with built-in radios, which inventory holds as a gateway.

:func:`to_events` maps entries onto the classic :class:`Event` shape, as
:mod:`.system_log` does, so storage, dedupe and entity linking work unchanged.
"""

from __future__ import annotations

from typing import Any, Iterable, Optional

from netadmin.logging import get_logger

from .models import Event

logger = get_logger("ingest.unifi.wifi_connectivity")

#: The v2 endpoint, relative to ``/v2/api/site/{site}/``.
WIFI_CONNECTIVITY_ENDPOINT = "wifi-connectivity/events"

#: Only the failures: successful roams already arrive from the system-log.
FAILURE_EVENT_TYPES: tuple[str, ...] = ("FAILED_CONNECTION", "FAILED_ROAMING")

#: Entries per page; the Network UI's own page size.
WIFI_CONNECTIVITY_PAGE_SIZE = 100

#: Hard stop on pages per read, so a misbehaving page count cannot spin forever.
WIFI_CONNECTIVITY_MAX_PAGES = 50

#: Classic-style keys the failures are stored under.
KEY_CONNECT_FAILED = "EVT_WU_ConnectFailed"
KEY_ROAM_FAILED = "EVT_WU_RoamFailed"
FAILURE_KEYS: frozenset[str] = frozenset({KEY_CONNECT_FAILED, KEY_ROAM_FAILED})

_KEYS = {"FAILED_CONNECTION": KEY_CONNECT_FAILED, "FAILED_ROAMING": KEY_ROAM_FAILED}

_BANDS = {"ng": "2.4 GHz", "na": "5 GHz", "6e": "6 GHz"}

# Statuses whose plain-words rendering would read badly.
_STATUS_WORDS = {
    "WPA_AUTHENTICATION_FAILURE": "WPA handshake failure",
    "DNS_TIMEOUT": "DNS timeout",
    "DHCP_TIMEOUT": "DHCP timeout",
}


def query_body(timestamp_from_ms: int, timestamp_to_ms: int, page: int = 0) -> dict[str, Any]:
    """The search body, as the Network UI sends it, for failures in a window."""
    return {
        "wlanIds": [],
        "clientMacs": [],
        "clientGroups": [],
        "clientVendors": [],
        "sourceDeviceMacs": [],
        "destinationDeviceMacs": [],
        "deviceTags": [],
        "sourceRadioBands": [],
        "destinationRadioBands": [],
        "sourceChannelWidths": [],
        "destinationChannelWidths": [],
        "sourceSignalMin": -120,
        "sourceSignalMax": 0,
        "destinationSignalMin": -120,
        "destinationSignalMax": 0,
        "eventTypes": list(FAILURE_EVENT_TYPES),
        "fastRoaming": False,
        "triggeredByRoamingAssistant": False,
        "triggeredByMinimalRssi": False,
        "timestampFrom": int(timestamp_from_ms),
        "timestampTo": int(timestamp_to_ms),
        "pageNumber": int(page),
        "pageSize": WIFI_CONNECTIVITY_PAGE_SIZE,
    }


def status_words(status: Optional[str]) -> Optional[str]:
    """``AUTHENTICATION_FAILURE`` -> ``authentication failure``."""
    if not status:
        return None
    return _STATUS_WORDS.get(status, status.replace("_", " ").lower())


def _mac(value: Any) -> Optional[str]:
    if isinstance(value, str) and value.strip():
        return value.strip().lower()
    return None


def _int(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _where(end: dict[str, Any]) -> str:
    """``Hallway AP (5 GHz, -57 dBm)`` from an endpoint."""
    name = end.get("device_name") or end.get("device_mac") or "an AP"
    bits = [b for b in (_BANDS.get(str(end.get("band"))), _dbm(end.get("rssi"))) if b]
    return f"{name} ({', '.join(bits)})" if bits else str(name)


def _dbm(value: Any) -> Optional[str]:
    n = _int(value)
    return f"{n} dBm" if n is not None else None


def to_event(entry: dict[str, Any]) -> Optional[Event]:
    """Map one connectivity entry to a classic :class:`Event`; None if unusable."""
    key = _KEYS.get(str(entry.get("type")))
    ts = _int(entry.get("time"))
    if key is None or ts is None:
        return None
    client = entry.get("client") if isinstance(entry.get("client"), dict) else {}
    who = client.get("name") or client.get("hostname") or client.get("mac") or "A client"

    payload: dict[str, Any] = {
        "key": key,
        "time": ts,
        "subsystem": "wlan",
        "source": "wifi-connectivity",
        "v2_key": entry.get("type"),
    }
    if entry.get("id"):
        payload["_id"] = str(entry["id"])
    mac = _mac(client.get("mac"))
    if mac:
        payload["user"] = mac
    if client.get("hostname"):
        payload["hostname"] = client["hostname"]
    if client.get("name"):
        payload["client_name"] = client["name"]

    if key == KEY_CONNECT_FAILED:
        end = entry.get("endpoint") if isinstance(entry.get("endpoint"), dict) else {}
        status = entry.get("status")
        words = status_words(status) or "unknown reason"
        payload["msg"] = f"{who} failed to connect to {_where(end)}: {words}."
        _endpoint_fields(payload, end, prefix="")
        if status:
            payload["status"] = str(status)
        if entry.get("failure_step"):
            payload["failure_step"] = str(entry["failure_step"])
    else:
        src = entry.get("from_endpoint") if isinstance(entry.get("from_endpoint"), dict) else {}
        dst = entry.get("to_endpoint") if isinstance(entry.get("to_endpoint"), dict) else {}
        payload["msg"] = f"{who} failed to roam from {_where(src)} to {_where(dst)}."
        _endpoint_fields(payload, dst, prefix="")
        _endpoint_fields(payload, src, prefix="prev_")
        ap_from = _mac(src.get("device_mac"))
        if ap_from:
            payload["ap_from"] = ap_from
            payload["ap_to"] = payload.get("ap")
        gap = _int(entry.get("disconnection_duration_seconds"))
        if gap is not None:
            payload["disconnected_s"] = gap
    if isinstance(entry.get("fast_roaming"), bool):
        payload["fast_roaming"] = entry["fast_roaming"]

    try:
        return Event.model_validate(payload)
    except Exception:  # noqa: BLE001 - one odd entry must not sink the page
        logger.debug("wifi-connectivity entry %r not mappable; skipped", entry.get("id"))
        return None


def _endpoint_fields(payload: dict[str, Any], end: dict[str, Any], *, prefix: str) -> None:
    """Copy an endpoint's AP, band, channel, signal and SSID onto the payload."""
    if not prefix:
        ap = _mac(end.get("device_mac"))
        if ap:
            payload["ap"] = ap
        if end.get("wlan_name"):
            payload["ssid"] = str(end["wlan_name"])
    if end.get("band"):
        payload[f"{prefix}radio"] = str(end["band"])
    for field, src in (
        ("channel", "channel"),
        ("rssi", "rssi"),
        ("channel_width", "channel_width"),
    ):
        n = _int(end.get(src))
        if n is not None:
            payload[f"{prefix}{field}"] = n


def to_events(entries: Iterable[Any]) -> list[Event]:
    """Map a page of entries, skipping any that are not a known failure."""
    events: list[Event] = []
    for entry in entries:
        if isinstance(entry, dict):
            event = to_event(entry)
            if event is not None:
                events.append(event)
    return events


__all__ = [
    "FAILURE_EVENT_TYPES",
    "FAILURE_KEYS",
    "KEY_CONNECT_FAILED",
    "KEY_ROAM_FAILED",
    "WIFI_CONNECTIVITY_ENDPOINT",
    "WIFI_CONNECTIVITY_MAX_PAGES",
    "WIFI_CONNECTIVITY_PAGE_SIZE",
    "query_body",
    "status_words",
    "to_event",
    "to_events",
]

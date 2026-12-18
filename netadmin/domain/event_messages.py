"""Event messages as people read them: UniFi's ``{PARAMETER}`` templates, filled in.

The Network v2 system-log describes each event with a template
(``"{CLIENT} roamed from {DEVICE_FROM} to {DEVICE_TO}. ..."``) plus the values for
its placeholders. :func:`render_message` fills one from the entry's parameters at
ingest; :func:`render_stored_message` fills a template that was stored unfilled
(events ingested before messages were rendered) from the fields kept in the
event's data. Pure functions, importable from any layer.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Optional

#: A ``{PARAMETER}`` placeholder in a v2 ``message_raw`` template.
_TOKEN = re.compile(r"\{([A-Z][A-Z0-9_]*)\}")

#: Shown for a placeholder whose value is not known (never the raw ``{TOKEN}``).
UNKNOWN_VALUE = "?"

#: Where one sentence of a template ends and the next begins.
_SENTENCE_BREAK = re.compile(r"(?<=\.)\s+")


def _display(params: dict[str, Any], name: str) -> Optional[str]:
    """How the controller's own UI shows a parameter: its ``name``.

    A client without an alias falls back to its hostname, then its MAC; every
    other object or scalar shows its ``name`` (``"29m 59s"``, ``"10.55 MB"``,
    ``"-79"``, the AP's name). None when the entry does not carry it.
    """
    value = params.get(name)
    if isinstance(value, dict):
        for field in ("name", "hostname", "id") if name == "CLIENT" else ("name",):
            got = value.get(field)
            if got not in (None, ""):
                return str(got)
        return None
    return None if value in (None, "") else str(value)


def render_message(template: Optional[str], params: dict[str, Any]) -> Optional[str]:
    """Fill a ``message_raw`` template's ``{PARAMETER}`` placeholders.

    ``"{CLIENT} roamed from {DEVICE_FROM} to {DEVICE_TO}."`` becomes ``"Phone
    roamed from Hallway to Attic."``. A placeholder the entry carries no value for
    becomes ``?`` rather than leaking the raw token into the UI, and a later
    sentence with no known value at all is dropped.
    """
    if not template:
        return template
    return _fill(template, lambda name: _display(params, name))


def _fill(template: str, value_of: Callable[[str], Any]) -> str:
    """Fill every placeholder, dropping a trailing sentence that would say nothing.

    A sentence after the first whose placeholders are *all* unknown (``"Data Used:
    ? (up) / ? (down)."``) is left out. The first sentence is the event itself and
    is always kept, and a sentence with at least one known value keeps ``?`` for
    the rest.
    """

    def known(name: str) -> Optional[str]:
        value = value_of(name)
        return None if value in (None, "") else str(value)

    kept = []
    for index, sentence in enumerate(_SENTENCE_BREAK.split(template)):
        names = _TOKEN.findall(sentence)
        if index and names and not any(known(name) for name in names):
            continue
        kept.append(_TOKEN.sub(lambda m: known(m.group(1)) or UNKNOWN_VALUE, sentence))
    return " ".join(kept)


def _duration_text(seconds: int) -> str:
    """``1799`` -> ``29m 59s``, the controller's own duration format."""
    days, rest = divmod(max(seconds, 0), 86_400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [f"{days}d"] if days else []
    if hours or days:
        parts.append(f"{hours}h")
    if minutes or hours or days:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def render_stored_message(
    msg: Optional[str], data: Any, names: Optional[dict[str, str]] = None
) -> Optional[str]:
    """Render a stored event's message if it is still an unfilled v2 template.

    Events ingested before messages were rendered at ingest kept the raw
    template. Their parameters are gone, but the fields mapped from them are in
    ``data``; ``names`` maps a device or client MAC to its current name. Any
    message without a placeholder is returned untouched, so this is safe on
    every event row, from any source.
    """
    if not msg or not _TOKEN.search(msg):
        return msg
    data = data if isinstance(data, dict) else {}
    names = names or {}

    def named(mac: Any) -> Optional[str]:
        if not isinstance(mac, str) or not mac:
            return None
        return names.get(mac.lower()) or mac

    duration = data.get("duration_s")
    values: dict[str, Any] = {
        "CLIENT": data.get("client_name") or named(data.get("user")) or data.get("hostname"),
        "WLAN": data.get("ssid"),
        "DEVICE": named(data.get("ap") or data.get("sw")),
        "DEVICE_TO": named(data.get("ap")),
        "DEVICE_FROM": named(data.get("ap_from")),
        "WIFI_STATS": data.get("wifi_stats"),
        "SIGNAL_STRENGTH": data.get("rssi"),
        "PREVIOUS_SIGNAL_STRENGTH": data.get("prev_rssi"),
        "CHANNEL": data.get("channel"),
        "PREVIOUS_CHANNEL": data.get("prev_channel"),
        "IP": data.get("ip"),
        "DURATION": (
            _duration_text(duration)
            if isinstance(duration, int) and not isinstance(duration, bool)
            else None
        ),
    }

    return _fill(msg, values.get)


__all__ = ["UNKNOWN_VALUE", "render_message", "render_stored_message"]

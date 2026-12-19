"""v2 wifi-connectivity entry -> classic Event mapping (ingest/unifi/wifi_connectivity.py).

``fixtures/wifi_connectivity_events.json`` mirrors the structure of a real Network
11.1 response, with every identifying value invented (MACs, names, IPs, SSIDs,
ids): failed connections at the authentication, WPA and DNS steps, a failed
roam, a failure on a console's own radio, and one successful roam, which the
mapper skips because the system-log already records it.
"""

from __future__ import annotations

import pytest

from netadmin.ingest.unifi.client import READ_QUERY_ENDPOINTS
from netadmin.ingest.unifi.wifi_connectivity import (
    KEY_CONNECT_FAILED,
    KEY_ROAM_FAILED,
    WIFI_CONNECTIVITY_ENDPOINT,
    query_body,
    status_words,
    to_event,
    to_events,
)

from .conftest import load_fixture

READER = "02:aa:bb:cc:dd:11"
PHONE = "02:aa:bb:cc:dd:12"
HALL = "02:aa:bb:cc:00:01"
KITCHEN = "02:aa:bb:cc:00:02"
CONSOLE = "02:aa:bb:cc:00:03"


def _entries() -> list[dict]:
    return load_fixture("wifi_connectivity_events.json")["data"]


def test_the_search_is_an_allowlisted_read_query() -> None:
    assert WIFI_CONNECTIVITY_ENDPOINT in READ_QUERY_ENDPOINTS


def test_failures_map_and_the_successful_roam_is_skipped() -> None:
    events = to_events(_entries())
    assert [e.key for e in events] == [
        KEY_CONNECT_FAILED,
        KEY_CONNECT_FAILED,
        KEY_ROAM_FAILED,
        KEY_CONNECT_FAILED,
        KEY_CONNECT_FAILED,
    ]
    assert len({e.id for e in events}) == 5  # each keeps the controller id for dedupe


def test_failed_connection_carries_client_ap_radio_and_reason() -> None:
    event = to_event(_entries()[0])
    assert event is not None
    assert event.key == KEY_CONNECT_FAILED
    assert event.time == 1797672208000
    assert event.id == "00000000-0000-4000-8000-0000000000a1"
    assert event.user == READER and event.ap == HALL
    assert event.channel == 149 and event.ssid == "Home"
    extra = event.model_extra
    assert extra["radio"] == "na" and extra["rssi"] == -57 and extra["channel_width"] == 80
    assert extra["status"] == "AUTHENTICATION_FAILURE"
    assert extra["failure_step"] == "AUTHENTICATION"
    assert extra["client_name"] == "Reader" and extra["source"] == "wifi-connectivity"
    assert event.msg == (
        "Reader failed to connect to Hallway AP (5 GHz, -57 dBm): authentication failure."
    )


def test_failed_roam_names_both_ends() -> None:
    event = to_event(_entries()[3])
    assert event is not None and event.key == KEY_ROAM_FAILED
    assert event.user == PHONE and event.ap == KITCHEN
    extra = event.model_extra
    assert extra["ap_from"] == HALL and extra["ap_to"] == KITCHEN
    assert extra["rssi"] == -78 and extra["prev_rssi"] == -83
    assert extra["radio"] == "ng" and extra["prev_radio"] == "ng"
    assert extra["prev_channel"] == 11 and event.channel == 6
    assert extra["disconnected_s"] == 4 and extra["fast_roaming"] is False
    assert event.msg == (
        "Phone failed to roam from Hallway AP (2.4 GHz, -83 dBm) "
        "to Kitchen AP (2.4 GHz, -78 dBm)."
    )


def test_failure_on_a_consoles_own_radio_names_the_console() -> None:
    event = to_event(_entries()[5])
    assert event is not None and event.ap == CONSOLE
    assert "Console (5 GHz, -60 dBm)" in (event.msg or "")


@pytest.mark.parametrize(
    "status, words",
    [
        ("AUTHENTICATION_FAILURE", "authentication failure"),
        ("WPA_AUTHENTICATION_FAILURE", "WPA handshake failure"),
        ("DNS_TIMEOUT", "DNS timeout"),
        ("ASSOCIATION_REJECTED", "association rejected"),
        (None, None),
    ],
)
def test_status_words(status, words) -> None:
    assert status_words(status) == words


def test_reason_appears_in_the_message() -> None:
    by_id = {e.id[-2:]: e for e in to_events(_entries())}
    assert by_id["a3"].msg.endswith(": WPA handshake failure.")
    assert by_id["a5"].msg.endswith(": DNS timeout.")


@pytest.mark.parametrize(
    "entry",
    [
        {"type": "SUCCESS_ROAMING", "time": 1},
        {"type": "FAILED_CONNECTION"},  # no time
        {"type": "FAILED_CONNECTION", "time": True},
        {"type": "SOMETHING_NEW", "time": 1},
    ],
)
def test_unusable_entries_are_skipped(entry) -> None:
    assert to_event(entry) is None


def test_sparse_failure_still_maps() -> None:
    event = to_event({"type": "FAILED_CONNECTION", "time": 5, "client": {}, "endpoint": {}})
    assert event is not None and event.user is None and event.ap is None
    assert event.msg == "A client failed to connect to an AP: unknown reason."
    assert to_events(["not a dict", {"type": "FAILED_ROAMING", "time": 6}])[0].key == (
        KEY_ROAM_FAILED
    )


def test_query_body_asks_for_failures_in_the_window() -> None:
    body = query_body(1_000, 2_000, page=3)
    assert body["eventTypes"] == ["FAILED_CONNECTION", "FAILED_ROAMING"]
    assert (body["timestampFrom"], body["timestampTo"], body["pageNumber"]) == (1_000, 2_000, 3)
    assert body["pageSize"] == 100 and body["clientMacs"] == []

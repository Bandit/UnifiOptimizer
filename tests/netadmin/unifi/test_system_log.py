"""v2 system-log entry -> classic Event mapping (ingest/unifi/system_log.py).

``fixtures/system_log_client_devices.json`` is a real Network 11.1 response with
every identifying value replaced (MACs, names, hostnames, IPs, SSIDs, ids) and
the structure untouched -- including the quirk that matters most: on roams the
scalar parameters' ``id`` is the client's MAC, their value is in ``name``.
"""

from __future__ import annotations

from netadmin.ingest.unifi.system_log import classic_key, to_event, to_events

from .conftest import load_fixture

CLIENT = "02:aa:bb:cc:dd:01"
AP_A = "02:aa:bb:cc:00:01"
AP_B = "02:aa:bb:cc:00:02"


def _recorded() -> dict:
    """The recorded entries by (key, ordinal): connect, disconnect, roam, roam-to-console."""
    entries = load_fixture("system_log_client_devices.json")["data"]
    by_key: dict = {}
    for e in entries:
        by_key.setdefault(e["key"], []).append(e)
    return by_key


def _entry(key: str, **params) -> dict:
    return {"id": "e1", "key": key, "timestamp": 1_797_571_935_000, "parameters": params}


def test_classic_key_maps_versioned_v2_keys_and_passes_unknown_through() -> None:
    assert classic_key("CLIENT_ROAMED_2") == "EVT_WU_Roam"
    assert classic_key("CLIENT_ROAMED_3") == "EVT_WU_Roam"  # future schema version
    assert classic_key("CLIENT_DISCONNECTED_WIRELESS_2") == "EVT_WU_Disconnected"
    assert classic_key("CLIENT_CONNECTED_WIRELESS_2") == "EVT_WU_Connected"
    assert classic_key("CLIENT_DISCONNECTED_WIRED_2") == "EVT_LU_Disconnected"
    assert classic_key("SOMETHING_NEW_1") == "SOMETHING_NEW_1"
    assert classic_key(None) is None and classic_key("") is None


def test_recorded_roam_reads_scalars_from_name_not_the_client_mac_in_id() -> None:
    roam = to_event(_recorded()["CLIENT_ROAMED_2"][0])
    assert roam is not None and roam.key == "EVT_WU_Roam"
    assert roam.user == "02:00:5e:00:00:15"
    assert roam.model_extra["ap_from"] == "02:00:5e:00:00:18"  # the console's radio
    assert roam.ap == "02:00:5e:00:00:19" and roam.model_extra["ap_to"] == roam.ap
    assert roam.channel == 9 and roam.model_extra["prev_channel"] == 1
    assert roam.model_extra["rssi"] == -79 and roam.model_extra["prev_rssi"] == -82
    assert roam.model_extra["radio"] == "ng" and roam.ssid == "ssid-15"
    assert roam.model_extra["client_name"] == "client-13"
    assert roam.id and roam.id.startswith("00000000-0000-4000-8000-")
    assert isinstance(roam.time, int) and roam.time >= 1_700_000_000_000


def test_recorded_roam_onto_a_console_keeps_both_ends_as_data() -> None:
    roam = to_event(_recorded()["CLIENT_ROAMED_2"][1])
    assert roam is not None
    assert roam.ap == "02:00:5e:00:00:18"  # DEVICE_TO: the UDR7's built-in radio
    assert roam.model_extra["ap_from"] == "02:00:5e:00:00:19"
    assert roam.channel == 37 and roam.model_extra["channel_width"] == 320
    assert roam.model_extra["radio"] == "6e" and roam.model_extra["hostname"] == "host-20"


def test_recorded_connect_and_disconnect() -> None:
    rec = _recorded()
    conn = to_event(rec["CLIENT_CONNECTED_WIRELESS_2"][0])
    disc = to_event(rec["CLIENT_DISCONNECTED_WIRELESS_2"][0])
    assert conn is not None and disc is not None
    assert conn.key == "EVT_WU_Connected" and disc.key == "EVT_WU_Disconnected"
    for ev in (conn, disc):
        assert ev.user == "02:00:5e:00:00:03" and ev.ap == "02:00:5e:00:00:04"
        assert "ap_from" not in ev.model_extra and ev.subsystem == "wlan"
    assert conn.model_extra["ip"] == "198.51.100.14" and conn.model_extra["rssi"] == -55
    assert disc.model_extra["duration_s"] == 1799 and disc.model_extra["rssi"] == -54
    assert "reason" not in disc.model_extra  # v2 carries no 802.11 reason code


def test_whole_recorded_page_maps() -> None:
    entries = load_fixture("system_log_client_devices.json")["data"]
    events = to_events(entries)
    assert len(events) == len(entries) == 4
    assert all(e.model_extra["source"] == "system-log" for e in events)


def test_a_mac_is_only_read_from_id() -> None:
    ev = to_event(_entry("CLIENT_CONNECTED_WIRELESS_2", CLIENT=CLIENT, DEVICE={"name": AP_A}))
    assert ev is not None and ev.user == CLIENT  # a bare scalar MAC is accepted
    assert ev.ap is None  # a MAC in ``name`` is a label, not an identity
    ev = to_event(_entry("CLIENT_ROAMED_2", CLIENT={"id": CLIENT.upper()}, DEVICE={"id": AP_B}))
    assert ev is not None and ev.user == CLIENT and ev.ap == AP_B  # lower-cased


def test_wired_events_attach_to_the_switch_not_an_ap() -> None:
    ev = to_event(_entry("CLIENT_DISCONNECTED_WIRED_2", CLIENT={"id": CLIENT}, DEVICE={"id": AP_A}))
    assert ev is not None and ev.key == "EVT_LU_Disconnected"
    assert ev.sw == AP_A and ev.ap is None and ev.subsystem == "lan"


def test_unusable_entries_and_values_are_skipped() -> None:
    assert to_event({"key": "CLIENT_ROAMED_2"}) is None  # no timestamp
    assert to_event({"timestamp": 1}) is None  # no key
    assert to_event({"key": "CLIENT_ROAMED_2", "timestamp": True}) is None
    events = to_events(
        [
            "junk",
            {"key": "CLIENT_ROAMED_2", "timestamp": 5, "parameters": "not-a-dict"},
            _entry(
                "CLIENT_ROAMED_2",
                SIGNAL_STRENGTH={"name": "n/a"},
                CHANNEL={"id": CLIENT, "name": ""},
                DURATION={"id": "?"},
            ),
        ]
    )
    assert len(events) == 2
    odd = events[1]
    assert "rssi" not in odd.model_extra and odd.channel is None
    assert "duration_s" not in odd.model_extra

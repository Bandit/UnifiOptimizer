"""Settings changes grouped and measured before and after (analytics/change_outcomes.py)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator, Optional

import pytest

from netadmin.analytics.change_outcomes import (
    MATCH_OFFSET_S,
    _before_window,
    change_outcomes,
    compare_rates,
    group_changes,
    rate_p_value,
)
from netadmin.domain.entities import Entity
from netadmin.domain.settings import band_label, setting_label, value_label
from netadmin.domain.types import EntityType
from netadmin.store.repository import Repository, SampleReading

DAY = 86_400
HALL = "02:aa:bb:cc:00:01"
KITCHEN = "02:aa:bb:cc:00:02"
CHANGE = 1_797_000_000
INSTALL = CHANGE - 10 * DAY


# --------------------------------------------------------------------------- #
# Statistics
# --------------------------------------------------------------------------- #
def test_equal_rates_are_not_significant_and_a_big_drop_is() -> None:
    assert rate_p_value(20, 3600, 20, 3600) > 0.5
    assert rate_p_value(40, 3600, 4, 3600) < 0.001
    # Unequal windows: 20 in 2 h against 10 in 1 h is the same rate.
    assert rate_p_value(20, 7200, 10, 3600) > 0.5
    # Large counts take the normal approximation and still agree.
    assert rate_p_value(3000, 3600, 3000, 3600) > 0.5
    assert rate_p_value(3000, 3600, 2500, 3600) < 0.001


@pytest.mark.parametrize(
    "before, after, better, status",
    [
        (40, 4, "lower", "better"),
        (4, 40, "lower", "worse"),
        (4, 40, "higher", "better"),
        (40, 4, None, "down"),
        (25, 24, "lower", "no_change"),
        (3, 1, "lower", "insufficient"),
        (5, 0, "lower", "insufficient"),  # significant, but too few to call
        (0, 0, "lower", "none"),
    ],
)
def test_compare_rates_status(before: int, after: int, better: Optional[str], status: str) -> None:
    assert compare_rates(before, DAY, after, DAY, better)["status"] == status


def test_compare_rates_reports_hourly_rates_and_change() -> None:
    out = compare_rates(48, 2 * DAY, 12, DAY, "lower")
    assert (out["before_per_h"], out["after_per_h"]) == (1.0, 0.5)
    assert out["change_pct"] == -50
    assert compare_rates(1, 0, 1, DAY, "lower")["status"] == "insufficient"


# --------------------------------------------------------------------------- #
# Grouping and windows
# --------------------------------------------------------------------------- #
def _row(rid: int, ts: int, entity: int, attr: str, old: Optional[str], new: str) -> dict[str, Any]:
    return {
        "id": rid,
        "ts": ts,
        "entity_id": entity,
        "attr": attr,
        "old_value": old,
        "new_value": new,
        "entity_type": "radio",
        "native_id": f"{HALL}:na",
        "name": "wifi1",
        "parent_id": None,
    }


def test_changes_close_together_are_one_and_first_observations_join_their_entity() -> None:
    rows = [
        _row(1, 1000, 7, "tx_power_mode", "auto", "custom"),
        _row(2, 1060, 7, "tx_power_set", None, "20"),  # first seen with the change
        _row(3, 1060, 8, "width", None, "80"),  # first seen, entity never changed
        _row(4, 1000 + 25 * 60, 9, "channel", "36", "44"),
        _row(5, 1000 + 25 * 60 + 31 * 60, 7, "tx_power_set", "20", "18"),
    ]
    first, second = group_changes(rows)
    assert (first.start_ts, first.end_ts) == (1000, 1000 + 25 * 60)
    assert sorted(r["id"] for r in first.rows) == [1, 2, 4]
    assert [r["id"] for r in second.rows] == [5]
    assert first.id == "c1000"


def test_before_window_prefers_the_same_hours_a_week_earlier() -> None:
    after = (CHANGE, CHANGE + DAY)
    assert _before_window(CHANGE, after, INSTALL, None) == (
        CHANGE - MATCH_OFFSET_S,
        CHANGE + DAY - MATCH_OFFSET_S,
        "matched",
    )
    # Not on record a week back: the hours just before, at most as long as after.
    assert _before_window(CHANGE, after, CHANGE - 2 * DAY, None) == (
        CHANGE - DAY,
        CHANGE,
        "adjacent",
    )
    # Another change inside the matched window: adjacent, and not past that change.
    prev = CHANGE - 10 * 3600
    assert _before_window(CHANGE, after, INSTALL, prev) == (prev + 1, CHANGE, "adjacent")
    # Too little clean history either way.
    assert _before_window(CHANGE, after, CHANGE - 3600, None) is None
    assert _before_window(CHANGE, after, None, None) is None


def test_labels() -> None:
    assert value_label("tx_power_mode", "custom") == "Custom"
    assert value_label("tx_power_set", "20") == "20 dBm"
    assert value_label("width", "80") == "80 MHz"
    assert value_label("roaming_assistant_6e_rssi", "-88") == "-88 dBm"
    assert setting_label("roaming_assistant_6e_rssi") == "6 GHz roaming assistant level"
    assert value_label("fast_roaming_enabled", "True") == "on"
    assert value_label("minrate_ng_data_rate_kbps", "5500") == "5.5 Mbps"
    assert value_label("channel", None) == "unset"
    assert setting_label("fast_roaming_enabled") == "fast roaming"
    assert setting_label("something_new") == "something new"
    assert band_label("na") == "5 GHz" and band_label("xx") == "xx" and band_label(None) is None


# --------------------------------------------------------------------------- #
# End to end against a store
# --------------------------------------------------------------------------- #
@pytest.fixture
def repo(tmp_path: Path) -> Iterator[Repository]:
    r = Repository.open(tmp_path / "netadmin.db")
    try:
        yield r
    finally:
        r.close()


def _network(repo: Repository) -> dict[str, int]:
    ids: dict[str, int] = {}
    for name, mac in (("Hallway AP", HALL), ("Kitchen AP", KITCHEN)):
        ap = repo.upsert_entity(
            Entity(entity_type=EntityType.AP, native_id=mac, name=name), ts=INSTALL
        )
        ids[name] = ap
        for band in ("ng", "na"):
            radio = repo.upsert_entity(
                Entity(
                    entity_type=EntityType.RADIO,
                    native_id=f"{mac}:{band}",
                    name="wifi0" if band == "ng" else "wifi1",
                    parent_id=ap,
                ),
                ts=INSTALL,
            )
            ids[f"{name} {band}"] = radio
            repo.sync_entity_state(
                radio,
                {"tx_power_mode": "auto", "channel_setting": "auto", "channel": 36},
                ts=INSTALL,
            )
    ids["phone"] = repo.upsert_entity(
        Entity(entity_type=EntityType.CLIENT, native_id="02:aa:bb:cc:dd:01", name="Phone"),
        ts=INSTALL,
    )
    # What is on record from install: the system log and the failure search.
    repo.record_event(ts=INSTALL, key="EVT_WU_Connected", data={"ap": KITCHEN, "radio": "ng"})
    repo.record_event(ts=INSTALL, key="EVT_WU_ConnectFailed", data={"ap": KITCHEN, "radio": "ng"})
    return ids


def _events(
    repo: Repository, key: str, start: int, count: int, ap: str, radio: str, **data: Any
) -> None:
    for i in range(count):
        repo.record_event(
            ts=start + 600 + i * 1200,
            key=key,
            native_id=f"{key}-{ap}-{radio}-{start}-{i}",
            entity_id=data.pop("entity_id", None) if i == 0 else None,
            data={"ap": ap, "radio": radio, **data},
        )


def _lower_hallway_power(repo: Repository, ids: dict[str, int]) -> None:
    repo.record_state_change(ids["Hallway AP na"], "tx_power_mode", "custom", ts=CHANGE)
    repo.record_state_change(ids["Hallway AP na"], "tx_power_set", 20, ts=CHANGE + 60)


def test_a_power_change_that_cut_failures_on_its_radio_is_better(repo: Repository) -> None:
    ids = _network(repo)
    _lower_hallway_power(repo, ids)
    before = CHANGE - MATCH_OFFSET_S + 60
    _events(repo, "EVT_WU_ConnectFailed", before, 30, HALL, "na")
    _events(repo, "EVT_WU_ConnectFailed", CHANGE + 60, 2, HALL, "na")
    # Same on the other AP before and after: not the changed radio.
    _events(repo, "EVT_WU_ConnectFailed", before, 10, KITCHEN, "na")
    _events(repo, "EVT_WU_ConnectFailed", CHANGE + 60, 10, KITCHEN, "na")
    # The changed AP's 2.4 GHz radio is a different radio.
    _events(repo, "EVT_WU_Disconnected", before, 40, HALL, "ng")
    _events(repo, "EVT_WU_Disconnected", CHANGE + 60, 40, HALL, "ng")

    out = change_outcomes(repo, CHANGE + 2 * DAY)
    (report,) = out["changes"]
    assert report["id"] == f"c{CHANGE}" and report["origin"] == "settings"
    assert report["summary"] == "Hallway AP 5 GHz: power Auto → Custom, custom power 20 dBm"
    assert [c["setting"] for c in report["changes"]] == ["tx_power_mode", "tx_power_set"]
    assert report["after"]["hours"] == 48.0

    radios, network = report["scopes"]
    assert radios["kind"] == "radios" and radios["label"] == "Hallway AP 5 GHz"
    failed = next(m for m in radios["metrics"] if m["key"] == "failed_connections")
    assert (failed["before_count"], failed["after_count"]) == (30, 2)
    assert failed["status"] == "better" and failed["basis"] == "matched"
    disconnects = next(m for m in radios["metrics"] if m["key"] == "disconnects")
    assert disconnects["after_count"] == 0  # the 2.4 GHz radio's do not count
    net_failed = next(m for m in network["metrics"] if m["key"] == "failed_connections")
    assert (net_failed["before_count"], net_failed["after_count"]) == (40, 12)

    assert report["verdict"]["status"] == "better"
    assert report["verdict"]["better"] == ["failed_connections"]
    assert report["verdict"]["guardrails_worse"] == []
    assert [c["after_s"] for c in report["checkpoints"]] == [DAY]
    assert out["coverage"]["failures_since_ts"] == INSTALL


def test_worse_elsewhere_on_the_network_makes_it_mixed(repo: Repository) -> None:
    ids = _network(repo)
    _lower_hallway_power(repo, ids)
    before = CHANGE - MATCH_OFFSET_S + 60
    _events(repo, "EVT_WU_ConnectFailed", before, 30, HALL, "na")
    _events(repo, "EVT_WU_Disconnected", CHANGE + 60, 40, KITCHEN, "na")
    (report,) = change_outcomes(repo, CHANGE + 2 * DAY)["changes"]
    assert report["verdict"]["status"] == "mixed"
    assert report["verdict"]["guardrails_worse"] == ["disconnects"]


def test_a_client_pushed_to_the_edge_makes_it_mixed(repo: Repository) -> None:
    ids = _network(repo)
    _lower_hallway_power(repo, ids)
    before = CHANGE - MATCH_OFFSET_S + 60
    _events(repo, "EVT_WU_ConnectFailed", before, 30, HALL, "na")
    for start, rssi in ((before, -60), (CHANGE + 60, -80)):
        for i in range(4):
            repo.record_event(
                ts=start + 300 + i * 3600,
                key="EVT_WU_Connected",
                native_id=f"conn-{start}-{i}",
                entity_id=ids["phone"],
                data={"ap": HALL, "radio": "na", "rssi": rssi},
            )

    (report,) = change_outcomes(repo, CHANGE + 2 * DAY)["changes"]
    (client,) = report["clients"]
    assert client["name"] == "Phone"
    assert (client["before_median_dbm"], client["after_median_dbm"], client["edge"]) == (
        -60,
        -80,
        True,
    )
    assert report["verdict"]["status"] == "mixed"
    assert "edge_clients" in report["verdict"]["guardrails_worse"]


def test_under_a_day_is_too_early(repo: Repository) -> None:
    ids = _network(repo)
    _lower_hallway_power(repo, ids)
    (report,) = change_outcomes(repo, CHANGE + 3 * 3600)["changes"]
    assert report["verdict"]["status"] == "too_early" and report["checkpoints"] == []


def test_a_channel_move_on_an_auto_radio_is_automatic(repo: Repository) -> None:
    ids = _network(repo)
    repo.record_state_change(ids["Kitchen AP na"], "channel", 44, ts=CHANGE)
    (report,) = change_outcomes(repo, CHANGE + DAY)["changes"]
    assert report["origin"] == "automatic"
    assert report["confounders"][0]["kind"] == "automatic"


def test_the_next_change_ends_the_window_and_install_is_not_a_change(repo: Repository) -> None:
    ids = _network(repo)
    _lower_hallway_power(repo, ids)
    repo.record_state_change(ids["Hallway AP na"], "tx_power_set", 18, ts=CHANGE + 2 * DAY)
    repo.record_state_change(ids["Hallway AP"], "state", 1, ts=INSTALL)
    repo.record_state_change(ids["Hallway AP"], "state", 0, ts=CHANGE + 3600)

    out = change_outcomes(repo, CHANGE + 5 * DAY)
    newer, older = out["changes"]  # newest first; install's first observations are not one
    assert newer["summary"] == "Hallway AP 5 GHz: custom power 20 dBm → 18 dBm"
    assert older["after"]["end_ts"] == CHANGE + 2 * DAY
    kinds = [n["kind"] for n in older["confounders"]]
    assert "next_change" in kinds and "device_state" in kinds
    # The second change's matched week-earlier window holds the first change.
    assert "adjacent_baseline" in [n["kind"] for n in newer["confounders"]]
    assert (
        change_outcomes(repo, CHANGE + 5 * DAY, change_id=older["id"])["changes"][0]["id"]
        == older["id"]
    )


def test_wifi_network_and_firmware_changes_are_measured_network_wide(repo: Repository) -> None:
    ids = _network(repo)
    wlan = repo.upsert_entity(
        Entity(entity_type=EntityType.WLAN, native_id="w1", name="Home"), ts=INSTALL
    )
    repo.sync_entity_state(wlan, {"fast_roaming_enabled": True}, ts=INSTALL)
    repo.record_state_change(wlan, "fast_roaming_enabled", False, ts=CHANGE)
    repo.sync_entity_state(ids["Kitchen AP"], {"firmware": "8.0.1"}, ts=INSTALL)
    repo.record_state_change(ids["Kitchen AP"], "firmware", "8.0.2", ts=CHANGE + 2 * DAY)

    firmware, network = change_outcomes(repo, CHANGE + 4 * DAY)["changes"]
    assert network["summary"] == "Wi-Fi network Home: fast roaming on → off"
    assert [s["kind"] for s in network["scopes"]] == ["network"]
    assert firmware["summary"] == "Kitchen AP: firmware 8.0.1 → 8.0.2"
    assert [s["kind"] for s in firmware["scopes"]] == ["device", "network"]


def test_an_empty_store_has_no_changes(repo: Repository) -> None:
    out = change_outcomes(repo, CHANGE)
    assert out["changes"] == [] and out["coverage"]["events_since_ts"] is None


def test_radio_satisfaction_is_compared_when_scores_exist(repo: Repository) -> None:
    ids = _network(repo)
    _lower_hallway_power(repo, ids)
    radio = ids["Hallway AP na"]
    readings = [
        SampleReading(entity_id=radio, metric="satisfaction", ts=t, value=v)
        for start, v in ((CHANGE - MATCH_OFFSET_S, 80.0), (CHANGE, 95.0))
        for t in range(start + 60, start + 60 + 40 * 60, 60)
    ]
    readings.append(SampleReading(entity_id=radio, metric="satisfaction", ts=CHANGE + 30, value=-1))
    repo.record_samples(readings)
    (report,) = change_outcomes(repo, CHANGE + 2 * DAY)["changes"]
    sat = next(m for m in report["scopes"][0]["metrics"] if m["key"] == "satisfaction")
    assert (sat["before_mean"], sat["after_mean"], sat["status"]) == (80.0, 95.0, "better")
    assert sat["basis"] == "matched" and sat["after_samples"] == 40  # the -1 is not a score


def test_no_satisfaction_row_without_scores(repo: Repository) -> None:
    ids = _network(repo)
    _lower_hallway_power(repo, ids)
    (report,) = change_outcomes(repo, CHANGE + 2 * DAY)["changes"]
    assert "satisfaction" not in [m["key"] for m in report["scopes"][0]["metrics"]]

"""Wi-Fi history: the live roam/disconnect rules replayed over stored events."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

import pytest

from netadmin.analytics.wifi_history import (
    MAX_EPISODES_LISTED,
    Thresholds,
    analyse_events,
    wifi_history,
)
from netadmin.domain.entities import Entity
from netadmin.domain.types import EntityType
from netadmin.store.repository import Repository

T0 = 1_700_000_000
HALL, ATTIC, CONSOLE = "02:00:00:00:a0:01", "02:00:00:00:a0:02", "02:00:00:00:c0:01"
LAPTOP, PHONE = "02:00:00:00:00:11", "02:00:00:00:00:22"
APS = {
    HALL: {"entity_id": 1, "name": "Hallway"},
    ATTIC: {"entity_id": 2, "name": "Attic"},
    CONSOLE: {"entity_id": 3, "name": "Console"},
}


def roam(
    ts: int,
    prev: Optional[int],
    rssi: Optional[int],
    *,
    entity_id: Optional[int] = 10,
    user: str = LAPTOP,
    frm: str = HALL,
    to: str = ATTIC,
    radio: str = "na",
    prev_radio: str = "na",
) -> dict[str, Any]:
    data: dict[str, Any] = {"user": user, "ap": to, "ap_from": frm, "radio": radio}
    data["prev_radio"] = prev_radio
    if prev is not None:
        data["prev_rssi"] = prev
    if rssi is not None:
        data["rssi"] = rssi
    return {"ts": ts, "key": "EVT_WU_Roam", "entity_id": entity_id, "data": json.dumps(data)}


def disconnect(ts: int, *, entity_id: Optional[int] = 10, **extra: Any) -> dict[str, Any]:
    data = {"user": LAPTOP, "ap": HALL, "radio": "ng", **extra}
    return {"ts": ts, "key": "EVT_WU_Disconnected", "entity_id": entity_id, "data": data}


def client_of(out: dict[str, Any], name: str) -> dict[str, Any]:
    return next(c for c in out["clients"] if c["client"]["name"] == name)


def run(rows: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
    return analyse_events(rows, client_names={10: "Laptop", 20: "Phone"}, ap_refs=APS, **kw)


# --------------------------------------------------------------------------- #
# roam quality
# --------------------------------------------------------------------------- #
def test_two_bad_roams_in_an_hour_make_one_episode_with_its_worst_roam() -> None:
    out = run([roam(T0, -58, -81, to=CONSOLE, radio="6e"), roam(T0 + 300, -60, -72)])
    c = client_of(out, "Laptop")
    assert c["bad_roams"] == 2 and c["roam_quality_episodes"] == 1
    (ep,) = c["roam_quality"]
    assert (ep["start_ts"], ep["end_ts"], ep["bad_roams"]) == (T0, T0 + 300, 2)
    worst = ep["worst"]
    assert (worst["from_rssi"], worst["to_rssi"], worst["delta_db"]) == (-58, -81, -23)
    assert worst["to_ap"]["name"] == "Console" and worst["from_ap"]["name"] == "Hallway"
    assert worst["radio"] == "6e"


def test_bad_roams_more_than_an_hour_apart_are_not_an_episode() -> None:
    out = run([roam(T0, -58, -81), roam(T0 + 3601, -60, -78)])
    c = client_of(out, "Laptop")
    assert c["bad_roams"] == 2 and c["roam_quality_episodes"] == 0


def test_good_and_unjudged_roams_never_count_as_bad() -> None:
    out = run(
        [
            roam(T0, -82, -60),  # better
            roam(T0 + 10, -60, -69),  # 9 dB worse: under the 10 dB bar
            roam(T0 + 20, None, -90),  # no decision reading: unjudged
            roam(T0 + 30, -60, 7),  # implausible dBm: unjudged
        ]
    )
    c = client_of(out, "Laptop")
    assert c["roams"] == 4 and c["judged_roams"] == 2 and c["bad_roams"] == 0
    assert out["summary"]["judged_roams"] == 2


def test_disjoint_episodes_are_counted_and_the_listing_is_capped() -> None:
    rows = []
    for h in range(MAX_EPISODES_LISTED + 5):
        base = T0 + h * 7200
        rows += [roam(base, -55, -80), roam(base + 60, -55, -80)]
    c = client_of(run(rows), "Laptop")
    assert c["roam_quality_episodes"] == MAX_EPISODES_LISTED + 5
    assert len(c["roam_quality"]) == MAX_EPISODES_LISTED
    assert c["roam_quality"][-1]["start_ts"] == T0 + (MAX_EPISODES_LISTED + 4) * 7200  # the latest


# --------------------------------------------------------------------------- #
# ping-pong
# --------------------------------------------------------------------------- #
def test_roam_rate_tiers_and_the_two_ap_burst() -> None:
    suspicious = [roam(T0 + i * 600, -60, -60) for i in range(5)]  # 5 in an hour
    definite = [
        roam(T0 + 20_000 + i * 200, -60, -60, frm=(HALL, CONSOLE)[i % 2]) for i in range(12)
    ]
    burst = [  # 4 roams 5 s apart between exactly two APs, nothing else that hour
        roam(T0 + 50_000 + i * 5, -60, -60, frm=(HALL, ATTIC)[i % 2], to=(ATTIC, HALL)[i % 2])
        for i in range(4)
    ]
    c = client_of(run(suspicious + definite + burst), "Laptop")
    levels = [p["level"] for p in c["pingpong"]]
    assert levels == ["suspicious", "definite", "burst"]
    assert c["max_roams_per_hour"] == 12


def test_a_fast_run_across_three_aps_is_not_a_burst() -> None:
    aps = [HALL, ATTIC, CONSOLE, HALL]
    rows = [roam(T0 + i * 5, -60, -60, frm=aps[i], to=aps[(i + 1) % 4]) for i in range(4)]
    assert client_of(run(rows), "Laptop")["pingpong"] == []


def test_burst_inside_a_rate_episode_is_not_listed_twice() -> None:
    rows = [roam(T0 + i * 5, -60, -60, frm=(HALL, ATTIC)[i % 2]) for i in range(6)]
    c = client_of(run(rows), "Laptop")
    assert [p["level"] for p in c["pingpong"]] == ["suspicious"]


# --------------------------------------------------------------------------- #
# flaky client
# --------------------------------------------------------------------------- #
def test_codeless_disconnects_weigh_half_and_reason_codes_are_honoured() -> None:
    nine = [disconnect(T0 + i * 60) for i in range(9)]  # 4.5 < 5
    assert client_of(run(nine), "Laptop")["flaky_episodes"] == 0
    ten = [disconnect(T0 + i * 60) for i in range(10)]  # 5.0
    (ep,) = client_of(run(ten), "Laptop")["flaky"]
    assert (ep["disconnects"], ep["weighted"]) == (10, 5.0)
    pathological = [disconnect(T0 + i * 60, reason=15) for i in range(5)]
    assert client_of(run(pathological), "Laptop")["flaky_episodes"] == 1
    benign = [disconnect(T0 + i * 60, reason_code=8) for i in range(40)]
    assert client_of(run(benign), "Laptop")["flaky_episodes"] == 0


def test_disconnect_context_after_bad_roam_short_session_and_weak_signal() -> None:
    rows = [
        roam(T0, -55, -80),
        disconnect(T0 + 300, rssi=-79, duration_s=120),  # 5 min after a bad roam
        disconnect(T0 + 5000, rssi=-50, duration_s=4000),
    ]
    out = run(rows)
    c = client_of(out, "Laptop")
    assert c["disconnects_after_bad_roam"] == 1 and c["short_sessions"] == 1
    (slot,) = out["disconnects_at"]
    assert slot["ap"]["name"] == "Hallway" and slot["radio"] == "ng"
    assert (slot["disconnects"], slot["weak"]) == (2, 1)


# --------------------------------------------------------------------------- #
# site-wide breakdowns, identity, ordering, thresholds
# --------------------------------------------------------------------------- #
def test_landing_paths_and_band_changes() -> None:
    rows = [
        roam(T0, -55, -80, frm=ATTIC, to=HALL, radio="ng", prev_radio="na"),
        roam(T0 + 10, -55, -60, frm=ATTIC, to=HALL, radio="ng", prev_radio="na"),
        roam(T0 + 20, -70, -50, frm=HALL, to=ATTIC, radio="na", prev_radio="ng"),
    ]
    out = run(rows)
    top = out["landing"][0]
    assert (top["ap"]["name"], top["radio"], top["roams"], top["bad_roams"]) == (
        "Hallway",
        "ng",
        2,
        1,
    )
    assert top["bad_share"] == 0.5 and top["weak_landings"] == 1
    path = next(p for p in out["paths"] if p["from_ap"]["name"] == "Attic")
    assert (path["to_ap"]["name"], path["roams"], path["bad_roams"]) == ("Hallway", 2, 1)
    assert {(b["from_radio"], b["to_radio"]): b["roams"] for b in out["band_changes"]} == {
        ("na", "ng"): 2,
        ("ng", "na"): 1,
    }
    assert out["summary"]["weak_landings"] == 1


def test_an_unknown_ap_mac_is_reported_by_mac() -> None:
    out = run([roam(T0, -60, -60, to="02:00:00:00:ff:ff")])
    assert out["landing"][0]["ap"] == {
        "entity_id": None,
        "mac": "02:00:00:00:ff:ff",
        "name": "02:00:00:00:ff:ff",
    }


def test_unlinked_clients_are_keyed_by_mac_and_named_from_the_event() -> None:
    rows = [
        roam(T0, -60, -60, entity_id=None, user=PHONE),
        {
            "ts": T0 + 5,
            "key": "EVT_WU_Connected",
            "entity_id": None,
            "data": {"user": PHONE, "client_name": "Guest phone"},
        },
        {"ts": T0 + 6, "key": "EVT_WU_Connected", "entity_id": None, "data": {}},  # no identity
        {"ts": T0 + 7, "key": "EVT_SW_PoeOverload", "entity_id": 10, "data": {}},  # not Wi-Fi
    ]
    out = run(rows)
    (c,) = out["clients"]
    assert c["client"] == {"entity_id": None, "mac": PHONE, "name": PHONE}
    assert c["roams"] == 1 and c["connects"] == 1
    assert out["events"] == {"roams": 1, "disconnects": 0, "connects": 1}


def test_clients_are_ranked_by_episodes_then_bad_roams() -> None:
    rows = [roam(T0 + i, -60, -60, entity_id=20, user=PHONE) for i in range(3)]
    rows += [roam(T0, -55, -80), roam(T0 + 60, -55, -80)]
    out = run(rows)
    assert [c["client"]["name"] for c in out["clients"]] == ["Laptop", "Phone"]
    assert out["summary"]["clients_with_roam_quality"] == 1
    assert (out["first_event_ts"], out["last_event_ts"]) == (T0, T0 + 60)


def test_detector_threshold_overrides_apply() -> None:
    settings = SimpleNamespace(
        thresholds={
            "wifi.roam_quality": {"worse_than_db": 20, "min_bad_roams": 1},
            "wifi.pingpong_roamer": {"suspicious_rate_per_h": "bad"},  # ignored, not fatal
            "analytics.wifi_history": {"weak_signal_dbm": -85},
        }
    )
    th = Thresholds.from_settings(settings)
    assert (th.worse_than_db, th.min_bad_roams, th.weak_signal_dbm) == (20.0, 1, -85)
    assert th.suspicious_rate_per_h == 5.0
    out = run([roam(T0, -58, -81), roam(T0 + 7200, -60, -75)], thresholds=th)
    c = client_of(out, "Laptop")
    assert c["bad_roams"] == 1 and c["roam_quality_episodes"] == 1
    assert out["summary"]["weak_landings"] == 0
    assert out["thresholds"]["worse_than_db"] == 20.0
    assert Thresholds.from_settings(None) == Thresholds()


# --------------------------------------------------------------------------- #
# store wrapper
# --------------------------------------------------------------------------- #
@pytest.fixture
def repo(tmp_db_path: Path) -> Repository:
    r = Repository.open(tmp_db_path)
    yield r
    r.close()


def test_wifi_history_reads_the_store_and_names_consoles_as_aps(repo: Repository) -> None:
    laptop = repo.upsert_entity(
        Entity(entity_type=EntityType.CLIENT, native_id=LAPTOP, name="Laptop"), ts=T0
    )
    repo.upsert_entity(Entity(entity_type=EntityType.AP, native_id=HALL, name="Hallway"), ts=T0)
    repo.upsert_entity(
        Entity(entity_type=EntityType.GATEWAY, native_id=CONSOLE, name="Console"), ts=T0
    )
    for i, (prev, rssi) in enumerate(((-58, -81), (-60, -79))):
        repo.record_event(
            ts=T0 + i * 60,
            key="EVT_WU_Roam",
            entity_id=laptop,
            data={
                "user": LAPTOP,
                "ap": CONSOLE,
                "ap_from": HALL,
                "prev_rssi": prev,
                "rssi": rssi,
            },
        )
    repo.record_event(ts=T0 + 30, key="EVT_SW_PoeOverload", data={})
    repo.record_event(ts=T0 + 99_999, key="EVT_WU_Roam", entity_id=laptop, data={})  # outside

    out = wifi_history(repo, T0 - 10, T0 + 3600)
    (c,) = out["clients"]
    assert c["client"]["name"] == "Laptop" and c["roam_quality_episodes"] == 1
    assert out["landing"][0]["ap"] == {"entity_id": 3, "mac": CONSOLE, "name": "Console"}
    assert out["events"]["roams"] == 2
    assert (out["start_ts"], out["end_ts"]) == (T0 - 10, T0 + 3600)

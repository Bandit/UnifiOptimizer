"""An issue's evidence names the APs and clients it holds by MAC.

Detectors record an AP by its MAC, the stable identity. The detail endpoint adds
``evidence_names`` (MAC -> name) so the page can show the AP's name, and puts
names into the narrated confounder sentences, while ``evidence`` stays exactly
as the detector wrote it.
"""

from __future__ import annotations

from typing import Any, Iterator

import httpx
import pytest

from netadmin.config import Settings
from netadmin.domain.entities import Entity
from netadmin.domain.types import EntityType
from netadmin.server.main import DaemonComponents, create_app
from netadmin.server.routers.issues import _evidence_names, _macs_in, _name_macs
from netadmin.store.repository import Repository

from ..conftest import BASE_TS

AP_FAR = "02:00:00:00:0a:01"
AP_NEAR = "02:00:00:00:0b:01"
CLIENT = "02:00:00:00:c0:01"
UNKNOWN = "02:00:00:00:ff:ff"


@pytest.fixture
def names_store(settings: Settings) -> Iterator[Repository]:
    store = Repository.open(settings.db_path, site_id=settings.site_id)
    store.upsert_entity(
        Entity(entity_type=EntityType.AP, native_id=AP_FAR, name="ap-garage"), ts=BASE_TS
    )
    store.upsert_entity(
        Entity(entity_type=EntityType.AP, native_id=AP_NEAR, name="ap-hallway"), ts=BASE_TS
    )
    client = store.upsert_entity(
        Entity(entity_type=EntityType.CLIENT, native_id=CLIENT, name="laptop"), ts=BASE_TS
    )
    store.sticky_issue = store.insert_issue(  # type: ignore[attr-defined]
        fingerprint="fp-sticky",
        detector_key="wifi.sticky_client",
        severity="p3",
        state="active",
        first_seen_ts=BASE_TS,
        last_seen_ts=BASE_TS + 600,
        title="laptop is stuck on a distant AP",
        entity_id=client,
        evidence={
            "current_ap": AP_FAR.upper(),
            "median_rssi": -78.5,
            "better_ap": AP_NEAR,
            "better_ap_median_rssi": -40.0,
            "better_ap_samples": 2444,
            "seen_on": [AP_FAR, UNKNOWN],
            "confounders_checked": ["better_ap_exists"],
        },
    )
    yield store
    store.close()


@pytest.fixture
def names_app(settings: Settings, names_store: Repository) -> Any:
    return create_app(settings=settings, store=names_store, components=DaemonComponents())


async def _detail(app: Any, issue_id: int) -> dict[str, Any]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.get(f"/api/issues/{issue_id}")
    assert resp.status_code == 200
    return resp.json()


@pytest.mark.asyncio
async def test_detail_names_every_known_mac_in_the_evidence(
    names_app: Any, names_store: Repository
) -> None:
    body = await _detail(names_app, names_store.sticky_issue)  # type: ignore[attr-defined]

    assert body["evidence_names"] == {AP_FAR: "ap-garage", AP_NEAR: "ap-hallway"}
    # The evidence itself is untouched: the MAC is still there, as recorded.
    assert body["evidence"]["current_ap"] == AP_FAR.upper()
    assert body["evidence"]["better_ap"] == AP_NEAR


@pytest.mark.asyncio
async def test_confounder_note_names_the_ap_rather_than_its_mac(
    names_app: Any, names_store: Repository
) -> None:
    body = await _detail(names_app, names_store.sticky_issue)  # type: ignore[attr-defined]

    note = body["confounder_notes"]["better_ap_exists"]
    assert "ap-hallway" in note
    assert AP_NEAR not in note


def test_only_whole_mac_values_count() -> None:
    evidence = {
        "ap": AP_FAR,
        "detail": f"roamed from {AP_NEAR} twice",  # prose: left alone
        "rows": [{"bssid": f" {CLIENT.upper()} "}],
        "radio": f"{AP_FAR}:na",  # a radio id, not a MAC
        "count": 3,
    }
    assert _macs_in(evidence) == {AP_FAR, CLIENT}


def test_names_cover_only_macs_with_a_name() -> None:
    names = {AP_FAR: "ap-garage"}
    assert _evidence_names({"a": AP_FAR, "b": UNKNOWN}, names) == {AP_FAR: "ap-garage"}
    assert _evidence_names("not a dict", names) == {}


def test_name_macs_keeps_an_unknown_mac() -> None:
    names = {AP_FAR: "ap-garage"}
    text = f"Moved from {AP_FAR.upper()} to {UNKNOWN}."
    assert _name_macs(text, names) == f"Moved from ap-garage to {UNKNOWN}."

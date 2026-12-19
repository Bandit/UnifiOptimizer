"""ASGI-transport tests for ``GET /api/analytics/wifi-history``."""

from __future__ import annotations

import time

import httpx
import pytest

from netadmin.domain.entities import Entity
from netadmin.domain.types import EntityType

pytestmark = pytest.mark.asyncio


async def _client(app: object) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_wifi_history_replays_stored_roams(app, seeded_store) -> None:
    now = int(time.time())
    laptop = seeded_store.upsert_entity(
        Entity(entity_type=EntityType.CLIENT, native_id="02:00:00:00:00:11", name="Laptop"),
        ts=now,
    )
    for i, (prev, rssi) in enumerate(((-58, -81), (-60, -79))):
        seeded_store.record_event(
            ts=now - 7200 + i * 120,
            key="EVT_WU_Roam",
            entity_id=laptop,
            data={"ap": "aa:bb:cc:00:00:01", "prev_rssi": prev, "rssi": rssi, "radio": "ng"},
        )
    async with await _client(app) as c:
        resp = await c.get("/api/analytics/wifi-history")
        short = await c.get("/api/analytics/wifi-history", params={"window_s": 3600})
        bad = await c.get("/api/analytics/wifi-history", params={"window_s": 60})
    assert resp.status_code == 200
    body = resp.json()
    assert body["window_s"] == 30 * 86_400
    (client,) = body["clients"]
    assert client["client"]["name"] == "Laptop" and client["roam_quality_episodes"] == 1
    assert body["landing"][0]["ap"]["name"] == "ap-office"  # resolved from inventory
    assert body["thresholds"]["worse_than_db"] == 10.0
    # A one-hour window ending now does not reach roams from two hours ago.
    assert short.status_code == 200 and short.json()["clients"] == []
    assert bad.status_code == 422


async def test_wifi_history_on_an_empty_store(app) -> None:
    async with await _client(app) as c:
        body = (await c.get("/api/analytics/wifi-history")).json()
    assert body["clients"] == [] and body["events"] == {"roams": 0, "disconnects": 0, "connects": 0}
    assert body["first_event_ts"] is None


async def test_change_outcomes_lists_recorded_settings_changes(app, seeded_store) -> None:
    now = int(time.time())
    ap = seeded_store.upsert_entity(
        Entity(entity_type=EntityType.AP, native_id="02:aa:bb:cc:00:09", name="Hallway AP"), ts=now
    )
    radio = seeded_store.upsert_entity(
        Entity(
            entity_type=EntityType.RADIO,
            native_id="02:aa:bb:cc:00:09:na",
            name="wifi1",
            parent_id=ap,
        ),
        ts=now,
    )
    seeded_store.record_state_change(radio, "tx_power_mode", "auto", ts=now - 3 * 86_400)
    seeded_store.record_state_change(radio, "tx_power_mode", "custom", ts=now - 7200)
    async with await _client(app) as c:
        resp = await c.get("/api/analytics/change-outcomes")
        bad = await c.get("/api/analytics/change-outcomes", params={"window_s": 60})
    assert resp.status_code == 200 and bad.status_code == 422
    (change,) = resp.json()["changes"]
    assert change["summary"] == "Hallway AP 5 GHz: power Auto → Custom"
    assert change["verdict"]["status"] == "too_early"
    assert change["changes"][0]["entity"]["entity_id"] == radio

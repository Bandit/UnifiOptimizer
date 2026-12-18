"""Wi-Fi history: the live detectors' roam and disconnect rules, replayed over stored events.

The live detectors judge a rolling window that ends *now* (one hour by default),
so everything the first event catch-up backfills -- about nine days on a UniFi
console's v2 system-log -- would otherwise never be judged at all. This module
runs the same three event-driven rules over any stored span and reports every
hour in which one of them would have fired:

* **Roam quality** (``wifi.roam_quality``): ``min_bad_roams`` or more roams in an
  hour that each landed ``worse_than_db`` or more below the signal they left.
  Judged from the controller's own decision reading on the event (``prev_rssi``
  -> ``rssi``, recorded on every v2 system-log roam). Roams without one are
  counted as unjudged: polled RSSI only exists from install onwards, so the
  live detector's polled fallback has nothing to work with over a backfill.
* **Ping-pong** (``wifi.pingpong_roamer``): ``suspicious_rate_per_h`` or more
  roams in an hour (``definite_rate_per_h`` for the definite level), or a burst
  of ``burst_min_roams`` roams each within ``burst_max_gap_s`` of the last
  between exactly two APs.
* **Flaky client** (``client.flaky``): disconnects in an hour whose reason-code
  weights sum to ``weighted_threshold`` (a code-less disconnect, which is all the
  v2 log carries, weighs ``default_weight``).

Thresholds are read from ``settings.thresholds`` under the detectors' own keys,
so an operator's tuning applies here exactly as it does live.

This is analysis, not issue tracking: nothing here opens, resolves or alerts.
Replaying past hours into the issue engine would page someone about a problem
that ended days ago. Episodes are disjoint hours (each starts at the first event
that begins a qualifying hour), which is how an operator reads "it happened
twenty times this week".

Alongside the per-client episodes it reports where roams land (AP and band, with
the share that landed worse), which AP pairs clients move between, how often they
change band, and where disconnects happen -- the site-wide view that points at a
radio rather than a client.

Pure over its inputs: :func:`analyse_events` takes event rows and two name maps
and returns plain data. :func:`wifi_history` is the store wrapper, reading through
existing repository methods only (section 4: no SQL outside the repository).
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional

from netadmin.detect.detectors.client import (
    BENIGN_REASON_CODES,
    KEY_FLAKY,
    PATHOLOGICAL_REASON_CODES,
)
from netadmin.detect.detectors.wifi import KEY_PINGPONG_ROAMER, KEY_ROAM_QUALITY
from netadmin.domain.types import EntityType

#: Threshold section for this analysis's own tunables.
KEY_WIFI_HISTORY = "analytics.wifi_history"

ROAM_KEYS = frozenset({"EVT_WU_Roam", "EVT_WU_RoamRadio"})
DISCONNECT_KEYS = frozenset({"EVT_WU_Disconnected", "EVT_LU_Disconnected"})
CONNECT_KEYS = frozenset({"EVT_WU_Connected", "EVT_LU_Connected"})
WIFI_HISTORY_KEYS = ROAM_KEYS | DISCONNECT_KEYS | CONNECT_KEYS

#: Most episodes listed per client and rule (the latest); counts are always exact.
MAX_EPISODES_LISTED = 50

_PLAUSIBLE_DBM = (-120, -10)


@dataclass(frozen=True)
class Thresholds:
    """The detector thresholds this replay applies, defaults matching the detectors."""

    window_s: int = 3600
    worse_than_db: float = 10.0
    min_bad_roams: int = 2
    suspicious_rate_per_h: float = 5.0
    definite_rate_per_h: float = 12.0
    burst_min_roams: int = 4
    burst_max_gap_s: int = 10
    weighted_threshold: float = 5.0
    default_weight: float = 0.5
    benign_weight: float = 0.1
    weak_signal_dbm: int = -75

    @classmethod
    def from_settings(cls, settings: Any) -> "Thresholds":
        raw = getattr(settings, "thresholds", None)
        raw = raw if isinstance(raw, Mapping) else {}

        def pick(key: str, name: str, default: Any) -> Any:
            section = raw.get(key)
            if isinstance(section, Mapping) and name in section:
                try:
                    return type(default)(section[name])
                except (TypeError, ValueError):
                    return default
            return default

        d = cls()
        return cls(
            window_s=pick(KEY_ROAM_QUALITY, "window_s", d.window_s),
            worse_than_db=pick(KEY_ROAM_QUALITY, "worse_than_db", d.worse_than_db),
            min_bad_roams=pick(KEY_ROAM_QUALITY, "min_bad_roams", d.min_bad_roams),
            suspicious_rate_per_h=pick(
                KEY_PINGPONG_ROAMER, "suspicious_rate_per_h", d.suspicious_rate_per_h
            ),
            definite_rate_per_h=pick(
                KEY_PINGPONG_ROAMER, "definite_rate_per_h", d.definite_rate_per_h
            ),
            burst_min_roams=pick(KEY_PINGPONG_ROAMER, "burst_min_roams", d.burst_min_roams),
            burst_max_gap_s=pick(KEY_PINGPONG_ROAMER, "burst_max_gap_s", d.burst_max_gap_s),
            weighted_threshold=pick(KEY_FLAKY, "weighted_threshold", d.weighted_threshold),
            default_weight=pick(KEY_FLAKY, "default_weight", d.default_weight),
            benign_weight=pick(KEY_FLAKY, "benign_weight", d.benign_weight),
            weak_signal_dbm=pick(KEY_WIFI_HISTORY, "weak_signal_dbm", d.weak_signal_dbm),
        )

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def _data(row: Any) -> dict[str, Any]:
    try:
        raw = row["data"]
    except (KeyError, IndexError, TypeError):
        return {}
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        decoded = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return decoded if isinstance(decoded, dict) else {}


def _dbm(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if _PLAUSIBLE_DBM[0] <= number <= _PLAUSIBLE_DBM[1] else None


def _mac(value: Any) -> Optional[str]:
    return value.strip().lower() if isinstance(value, str) and value.strip() else None


def _reason_weight(data: dict[str, Any], th: Thresholds) -> float:
    for name in ("reason", "reason_code", "reasonCode"):
        value = data.get(name)
        if isinstance(value, bool):
            continue
        try:
            code = int(value)
        except (TypeError, ValueError):
            continue
        if code in BENIGN_REASON_CODES:
            return th.benign_weight
        if code in PATHOLOGICAL_REASON_CODES:
            return 1.0
        return th.default_weight
    return th.default_weight


def _hour_episodes(
    ts: list[int], weights: Optional[list[float]], need: float, window_s: int
) -> list[tuple[int, int, int, float]]:
    """Disjoint windows whose summed weight reaches ``need``.

    Greedy from the earliest event: a window opens at an event and spans every
    event within ``window_s`` of it. If it qualifies it becomes an episode and the
    scan resumes after its last event; if not, the scan moves one event on. With
    no ``weights`` every event weighs 1. Returns (start, end, count, weight).
    """
    out: list[tuple[int, int, int, float]] = []
    i, n = 0, len(ts)
    while i < n:
        j, total = i, 0.0
        while j < n and ts[j] - ts[i] <= window_s:
            total += 1.0 if weights is None else weights[j]
            j += 1
        if total >= need:
            out.append((ts[i], ts[j - 1], j - i, total))
            i = j
        else:
            i += 1
    return out


def _max_in_window(ts: list[int], window_s: int) -> int:
    best, j = 0, 0
    for i, t in enumerate(ts):
        while ts[j] < t - window_s:
            j += 1
        best = max(best, i - j + 1)
    return best


# --------------------------------------------------------------------------- #
# the analysis
# --------------------------------------------------------------------------- #
@dataclass
class _Client:
    key: str
    entity_id: Optional[int]
    mac: Optional[str]
    name: Optional[str]
    roams: list[tuple[int, dict[str, Any]]] = field(default_factory=list)
    disconnects: list[tuple[int, dict[str, Any]]] = field(default_factory=list)
    connects: int = 0


def analyse_events(
    rows: Iterable[Any],
    *,
    thresholds: Optional[Thresholds] = None,
    client_names: Optional[Mapping[int, str]] = None,
    ap_refs: Optional[Mapping[str, dict[str, Any]]] = None,
    start_ts: Optional[int] = None,
    end_ts: Optional[int] = None,
) -> dict[str, Any]:
    """Replay the roam/disconnect rules over event rows (see module doc).

    ``rows`` are stored event rows (mappings with ``ts``, ``key``, ``entity_id``
    and a ``data`` JSON blob). ``client_names`` maps client entity ids to names;
    ``ap_refs`` maps AP/console MACs to ``{"entity_id", "name"}``.
    """
    th = thresholds or Thresholds()
    client_names = client_names or {}
    ap_refs = ap_refs or {}

    def ap_ref(mac: Optional[str]) -> Optional[dict[str, Any]]:
        if not mac:
            return None
        ref = ap_refs.get(mac)
        return {
            "entity_id": ref.get("entity_id") if ref else None,
            "mac": mac,
            "name": (ref or {}).get("name") or mac,
        }

    clients: dict[str, _Client] = {}
    counts: Counter[str] = Counter()
    first_ts: Optional[int] = None
    last_ts: Optional[int] = None

    for row in sorted(rows, key=lambda r: int(r["ts"])):
        key = row["key"]
        if key not in WIFI_HISTORY_KEYS:
            continue
        ts = int(row["ts"])
        data = _data(row)
        entity_id = row["entity_id"]
        mac = _mac(data.get("user")) or _mac(data.get("client"))
        ckey = f"e{entity_id}" if entity_id is not None else (f"m{mac}" if mac else None)
        if ckey is None:
            continue
        first_ts = ts if first_ts is None else first_ts
        last_ts = ts
        c = clients.get(ckey)
        if c is None:
            name = client_names.get(int(entity_id)) if entity_id is not None else None
            c = clients[ckey] = _Client(
                key=ckey,
                entity_id=int(entity_id) if entity_id is not None else None,
                mac=mac,
                name=name or data.get("client_name") or data.get("hostname"),
            )
        if key in ROAM_KEYS:
            c.roams.append((ts, data))
            counts["roams"] += 1
        elif key in DISCONNECT_KEYS:
            c.disconnects.append((ts, data))
            counts["disconnects"] += 1
        else:
            c.connects += 1
            counts["connects"] += 1

    landing: dict[tuple[Optional[str], Optional[str]], Counter[str]] = defaultdict(Counter)
    paths: dict[tuple[Optional[str], Optional[str]], Counter[str]] = defaultdict(Counter)
    bands: Counter[tuple[Optional[str], Optional[str]]] = Counter()
    disc_at: dict[tuple[Optional[str], Optional[str]], Counter[str]] = defaultdict(Counter)
    totals: Counter[str] = Counter()
    client_out: list[dict[str, Any]] = []

    for c in clients.values():
        bad_ts: list[int] = []
        judged = 0
        worst_by_ts: dict[int, dict[str, Any]] = {}
        for ts, d in c.roams:
            before, after = _dbm(d.get("prev_rssi")), _dbm(d.get("rssi"))
            to_ap, from_ap = _mac(d.get("ap")), _mac(d.get("ap_from"))
            radio, prev_radio = d.get("radio"), d.get("prev_radio")
            land = landing[(to_ap, radio)]
            land["roams"] += 1
            if radio or prev_radio:
                bands[(prev_radio, radio)] += 1
            if from_ap or to_ap:
                paths[(from_ap, to_ap)]["roams"] += 1
            if after is not None and after <= th.weak_signal_dbm:
                land["weak"] += 1
                totals["weak_landings"] += 1
            if before is None or after is None:
                continue
            judged += 1
            delta = after - before
            if delta <= -th.worse_than_db:
                bad_ts.append(ts)
                land["bad"] += 1
                if from_ap or to_ap:
                    paths[(from_ap, to_ap)]["bad"] += 1
                worst_by_ts[ts] = {
                    "ts": ts,
                    "from_rssi": before,
                    "to_rssi": after,
                    "delta_db": delta,
                    "from_ap": ap_ref(from_ap),
                    "to_ap": ap_ref(to_ap),
                    "radio": radio,
                }
        totals["judged_roams"] += judged
        totals["bad_roams"] += len(bad_ts)

        rq = [
            {
                "start_ts": s,
                "end_ts": e,
                "bad_roams": n,
                "worst": min(
                    (worst_by_ts[t] for t in bad_ts if s <= t <= e),
                    key=lambda w: w["delta_db"],
                ),
            }
            for s, e, n, _ in _hour_episodes(bad_ts, None, th.min_bad_roams, th.window_s)
        ]

        roam_ts = [ts for ts, _ in c.roams]
        window_h = th.window_s / 3600.0
        pingpong = []
        for s, e, n, _ in _hour_episodes(
            roam_ts, None, th.suspicious_rate_per_h * window_h, th.window_s
        ):
            level = "definite" if n >= th.definite_rate_per_h * window_h else "suspicious"
            pingpong.append({"start_ts": s, "end_ts": e, "roams": n, "level": level})
        pingpong += [
            b
            for b in _bursts(c.roams, th)
            if not any(p["start_ts"] <= b["start_ts"] <= p["end_ts"] for p in pingpong)
        ]
        pingpong.sort(key=lambda p: p["start_ts"])

        disc_ts = [ts for ts, _ in c.disconnects]
        weights = [_reason_weight(d, th) for _, d in c.disconnects]
        flaky = [
            {"start_ts": s, "end_ts": e, "disconnects": n, "weighted": round(w, 2)}
            for s, e, n, w in _hour_episodes(disc_ts, weights, th.weighted_threshold, th.window_s)
        ]
        after_bad = 0
        short = 0
        for ts, d in c.disconnects:
            ap, radio = _mac(d.get("ap")), d.get("radio")
            slot = disc_at[(ap, radio)]
            slot["disconnects"] += 1
            rssi = _dbm(d.get("rssi"))
            if rssi is not None and rssi <= th.weak_signal_dbm:
                slot["weak"] += 1
            if any(0 <= ts - b <= 600 for b in bad_ts):
                after_bad += 1
            duration = d.get("duration_s")
            if isinstance(duration, int) and not isinstance(duration, bool) and duration < 600:
                short += 1

        if rq:
            totals["clients_roam_quality"] += 1
        if pingpong:
            totals["clients_pingpong"] += 1
        if flaky:
            totals["clients_flaky"] += 1
        client_out.append(
            {
                "client": {"entity_id": c.entity_id, "mac": c.mac, "name": c.name or c.mac},
                "roams": len(c.roams),
                "judged_roams": judged,
                "bad_roams": len(bad_ts),
                "max_roams_per_hour": _max_in_window(roam_ts, th.window_s) if roam_ts else 0,
                "disconnects": len(c.disconnects),
                "disconnects_after_bad_roam": after_bad,
                "short_sessions": short,
                "connects": c.connects,
                "roam_quality_episodes": len(rq),
                "pingpong_episodes": len(pingpong),
                "flaky_episodes": len(flaky),
                "roam_quality": rq[-MAX_EPISODES_LISTED:],
                "pingpong": pingpong[-MAX_EPISODES_LISTED:],
                "flaky": flaky[-MAX_EPISODES_LISTED:],
            }
        )

    client_out.sort(
        key=lambda x: (
            -(x["roam_quality_episodes"] + x["pingpong_episodes"] + x["flaky_episodes"]),
            -x["bad_roams"],
            -x["roams"],
            -x["disconnects"],
            str(x["client"]["name"]),
        )
    )

    def ratio(part: int, whole: int) -> Optional[float]:
        return round(part / whole, 3) if whole else None

    return {
        "start_ts": start_ts,
        "end_ts": end_ts,
        "first_event_ts": first_ts,
        "last_event_ts": last_ts,
        "thresholds": th.as_dict(),
        "events": {k: counts[k] for k in ("roams", "disconnects", "connects")},
        "summary": {
            "clients": len(clients),
            "judged_roams": totals["judged_roams"],
            "bad_roams": totals["bad_roams"],
            "weak_landings": totals["weak_landings"],
            "clients_with_roam_quality": totals["clients_roam_quality"],
            "clients_with_pingpong": totals["clients_pingpong"],
            "clients_with_flaky": totals["clients_flaky"],
        },
        "clients": client_out,
        "landing": sorted(
            (
                {
                    "ap": ap_ref(ap),
                    "radio": radio,
                    "roams": cnt["roams"],
                    "bad_roams": cnt["bad"],
                    "bad_share": ratio(cnt["bad"], cnt["roams"]),
                    "weak_landings": cnt["weak"],
                }
                for (ap, radio), cnt in landing.items()
            ),
            key=lambda x: (-x["bad_roams"], -x["roams"]),
        ),
        "paths": sorted(
            (
                {
                    "from_ap": ap_ref(a),
                    "to_ap": ap_ref(b),
                    "roams": cnt["roams"],
                    "bad_roams": cnt["bad"],
                    "bad_share": ratio(cnt["bad"], cnt["roams"]),
                }
                for (a, b), cnt in paths.items()
            ),
            key=lambda x: -x["roams"],
        ),
        "band_changes": [
            {"from_radio": a, "to_radio": b, "roams": n} for (a, b), n in bands.most_common()
        ],
        "disconnects_at": sorted(
            (
                {
                    "ap": ap_ref(ap),
                    "radio": radio,
                    "disconnects": cnt["disconnects"],
                    "weak": cnt["weak"],
                }
                for (ap, radio), cnt in disc_at.items()
            ),
            key=lambda x: -x["disconnects"],
        ),
    }


def _bursts(roams: list[tuple[int, dict[str, Any]]], th: Thresholds) -> list[dict[str, Any]]:
    """Meraki-style bursts: >= burst_min_roams roams, gaps <= burst_max_gap_s, two APs."""
    out: list[dict[str, Any]] = []
    run: list[tuple[int, dict[str, Any]]] = []

    def close() -> None:
        if len(run) >= th.burst_min_roams:
            aps = {
                m
                for _, d in run
                for m in (_mac(d.get("ap")), _mac(d.get("ap_from")))
                if m is not None
            }
            if len(aps) == 2:
                out.append(
                    {
                        "start_ts": run[0][0],
                        "end_ts": run[-1][0],
                        "roams": len(run),
                        "level": "burst",
                    }
                )

    for item in roams:
        if run and item[0] - run[-1][0] > th.burst_max_gap_s:
            close()
            run = []
        run.append(item)
    close()
    return out


def wifi_history(repo: Any, start_ts: int, end_ts: int, *, settings: Any = None) -> dict[str, Any]:
    """Run :func:`analyse_events` over the store's events in ``[start_ts, end_ts)``."""
    rows = [r for r in repo.read_events(start_ts, end_ts) if r["key"] in WIFI_HISTORY_KEYS]
    client_names = {
        int(r["entity_id"]): r["name"] for r in repo.list_entities(EntityType.CLIENT) if r["name"]
    }
    ap_refs: dict[str, dict[str, Any]] = {}
    # A console with built-in radios is a gateway in inventory, and
    # clients roam to and from it like any AP.
    for etype in (EntityType.GATEWAY, EntityType.AP):
        for r in repo.list_entities(etype):
            mac = _mac(r["native_id"])
            if mac:
                ap_refs[mac] = {"entity_id": int(r["entity_id"]), "name": r["name"]}
    return analyse_events(
        rows,
        thresholds=Thresholds.from_settings(settings),
        client_names=client_names,
        ap_refs=ap_refs,
        start_ts=start_ts,
        end_ts=end_ts,
    )


__all__ = [
    "KEY_WIFI_HISTORY",
    "MAX_EPISODES_LISTED",
    "Thresholds",
    "WIFI_HISTORY_KEYS",
    "analyse_events",
    "wifi_history",
]

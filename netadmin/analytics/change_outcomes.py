"""What happened after a change: settings changes, grouped and measured before and after.

A recommendation is only as good as what happens when someone follows it, and
most changes are made in the UniFi UI, not by UnifiOptimizer. So the collector
records the settings themselves (``netadmin.domain.settings``) and this module
works from what it saw change:

1. **Group.** Setting changes within :data:`GROUP_GAP_S` of each other are one
   change (six channel and power edits over five minutes are one decision). A
   group made only of a radio moving channel while its channel setting is Auto
   is marked ``automatic``: the controller did it.
2. **Measure.** "After" runs from the change until now, :data:`AFTER_MAX_S`, or
   the next change, whichever comes first. "Before" is the same hours a week
   earlier, so the household's routine is the same on both sides. When that
   window is not on record, or another change falls inside it, the hours just
   before the change are used instead, marked ``adjacent``.
3. **Judge.** Each metric's rate is compared with an exact (or, for large
   counts, normal) test of two Poisson rates. A metric is ``better`` or
   ``worse`` only when the difference is both significant and at least
   :data:`MIN_EFFECT`; otherwise ``no_change`` when there was enough to tell, or
   ``insufficient``. Verdicts are given at one day, three days and a week.

Metrics are read for two scopes: the changed radios (or device), and the whole
network as a guardrail, since a fix to one radio can push clients somewhere
worse. Per client, the median signal of connections and roams onto the changed
radios is compared, to catch an edge device stranded by lower power.

Pure analysis: nothing here opens issues or alerts. Reads go through repository
methods only (section 4: no SQL outside the repository).
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from statistics import mean, median
from typing import Any, Iterable, Mapping, Optional, Sequence

from netadmin.domain.settings import (
    DEVICE_SETTING_ATTRS,
    RADIO_SETTING_ATTRS,
    WLAN_SETTING_ATTRS,
    band_label,
    setting_label,
    value_label,
)
from netadmin.domain.types import EntityType

#: Changes this close together are one change.
GROUP_GAP_S = 30 * 60
#: The longest "after" window, and the checkpoints a verdict is given at.
AFTER_MAX_S = 7 * 86_400
CHECKPOINTS_S = (86_400, 3 * 86_400, 7 * 86_400)
#: Before this much "after", a verdict is too early (the numbers still show).
TOO_EARLY_S = 86_400
#: The matched "before" window is this far back: same hours, same weekday.
MATCH_OFFSET_S = 7 * 86_400
#: An adjacent "before" window shorter than this (or the after window) is too short.
MIN_ADJACENT_S = 6 * 3600
#: A connection or roam landing at or below this is weak.
WEAK_RSSI_DBM = -75
#: A difference counts only when significant at this level and at least this big.
SIGNIFICANCE_P = 0.05
MIN_EFFECT = 0.2
#: With this many events across both windows and no significant difference, call
#: it no change; with fewer, there is not enough to tell.
MIN_EVENTS_FOR_NO_CHANGE = 20
#: Fewer events than this across both windows is never called better or worse.
MIN_EVENTS_FOR_CHANGE = 6
#: Radio satisfaction must move this many points to count, with this many samples
#: on each side (raw samples land about once a minute).
SATISFACTION_MIN_DELTA = 3.0
MIN_SAMPLES = 30
#: A client's median landing signal must move this much to be listed, with at
#: least this many landings on each side.
CLIENT_MIN_DELTA_DB = 5.0
CLIENT_MIN_LANDINGS = 3
#: Changes older than this are not reported (events and state are pruned at ~30 d).
DEFAULT_WINDOW_S = 30 * 86_400

KEY_CONNECT_FAILED = "EVT_WU_ConnectFailed"
KEY_ROAM_FAILED = "EVT_WU_RoamFailed"
KEY_DISCONNECTED = "EVT_WU_Disconnected"
ROAM_KEYS = frozenset({"EVT_WU_Roam", "EVT_WU_RoamRadio"})
LANDING_KEYS = frozenset({"EVT_WU_Connected"}) | ROAM_KEYS
FAILURE_KEYS = frozenset({KEY_CONNECT_FAILED, KEY_ROAM_FAILED})
LOG_KEYS = LANDING_KEYS | {KEY_DISCONNECTED}
ALL_KEYS = LOG_KEYS | FAILURE_KEYS

_DEVICE_TYPES = (EntityType.AP, EntityType.GATEWAY, EntityType.SWITCH)


@dataclass(frozen=True)
class EventMetric:
    """A per-hour event rate, and which direction is better (None: context only)."""

    key: str
    label: str
    keys: frozenset[str]
    coverage_keys: frozenset[str]
    better: Optional[str]
    weak_only: bool = False


EVENT_METRICS: tuple[EventMetric, ...] = (
    EventMetric(
        "failed_connections",
        "Failed connections",
        frozenset({KEY_CONNECT_FAILED}),
        FAILURE_KEYS,
        "lower",
    ),
    EventMetric(
        "failed_roams", "Failed roams", frozenset({KEY_ROAM_FAILED}), FAILURE_KEYS, "lower"
    ),
    EventMetric("disconnects", "Disconnects", frozenset({KEY_DISCONNECTED}), LOG_KEYS, "lower"),
    EventMetric(
        "weak_landings",
        f"Connections and roams at {WEAK_RSSI_DBM} dBm or weaker",
        LANDING_KEYS,
        LOG_KEYS,
        "lower",
        weak_only=True,
    ),
    EventMetric("roams", "Roams", ROAM_KEYS, LOG_KEYS, None),
)


# --------------------------------------------------------------------------- #
# Statistics
# --------------------------------------------------------------------------- #
def _binom_two_sided(k: int, n: int, p: float) -> float:
    """Two-sided exact binomial p-value: the mass of outcomes no likelier than ``k``."""
    if n == 0:
        return 1.0
    if p <= 0.0 or p >= 1.0:
        return 0.0 if (p <= 0.0 and k > 0) or (p >= 1.0 and k < n) else 1.0
    log_p, log_q = math.log(p), math.log1p(-p)
    lg_n = math.lgamma(n + 1)

    def logpmf(i: int) -> float:
        return lg_n - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * log_p + (n - i) * log_q

    observed = logpmf(k)
    total = sum(math.exp(logpmf(i)) for i in range(n + 1) if logpmf(i) <= observed + 1e-9)
    return min(1.0, total)


def rate_p_value(before: int, before_s: float, after: int, after_s: float) -> float:
    """p-value for "the two windows share one event rate" (conditional binomial test).

    Given ``n = before + after`` events, the after count is Binomial(n, p) with
    ``p = after_s / (before_s + after_s)`` under equal rates. Exact up to 2000
    events, normal approximation above.
    """
    n = before + after
    if n == 0 or before_s <= 0 or after_s <= 0:
        return 1.0
    p = after_s / (before_s + after_s)
    if n <= 2000:
        return _binom_two_sided(after, n, p)
    sd = math.sqrt(n * p * (1 - p))
    z = abs(after - n * p) / sd if sd > 0 else 0.0
    return math.erfc(z / math.sqrt(2))


def compare_rates(
    before: int, before_s: float, after: int, after_s: float, better: Optional[str]
) -> dict[str, Any]:
    """Rates per hour on each side, the change, the p-value and a status."""
    out: dict[str, Any] = {
        "before_count": before,
        "after_count": after,
        "before_per_h": round(before / before_s * 3600, 2) if before_s > 0 else None,
        "after_per_h": round(after / after_s * 3600, 2) if after_s > 0 else None,
        "change_pct": None,
        "p_value": None,
    }
    if before_s <= 0 or after_s <= 0:
        out["status"] = "insufficient"
        return out
    n = before + after
    if n == 0:
        out["status"] = "none"
        return out
    rb, ra = before / before_s, after / after_s
    if rb > 0:
        out["change_pct"] = round((ra - rb) / rb * 100)
    p = rate_p_value(before, before_s, after, after_s)
    out["p_value"] = round(p, 4)
    effect = abs(ra - rb) / max(rb, ra)
    if p < SIGNIFICANCE_P and effect >= MIN_EFFECT and n >= MIN_EVENTS_FOR_CHANGE:
        if better is None:
            out["status"] = "up" if ra > rb else "down"
        else:
            improved = (ra < rb) if better == "lower" else (ra > rb)
            out["status"] = "better" if improved else "worse"
    elif n >= MIN_EVENTS_FOR_NO_CHANGE:
        out["status"] = "no_change"
    else:
        out["status"] = "insufficient"
    return out


# --------------------------------------------------------------------------- #
# Grouping
# --------------------------------------------------------------------------- #
def _attrs_by_type() -> dict[str, list[str]]:
    by_type: dict[str, list[str]] = {
        EntityType.RADIO.value: list(RADIO_SETTING_ATTRS),
        EntityType.WLAN.value: list(WLAN_SETTING_ATTRS),
    }
    for etype in _DEVICE_TYPES:
        by_type[etype.value] = list(DEVICE_SETTING_ATTRS)
    return by_type


@dataclass
class ChangeGroup:
    """One decision: the setting changes made together."""

    start_ts: int
    end_ts: int
    rows: list[Mapping[str, Any]] = field(default_factory=list)

    @property
    def id(self) -> str:
        return f"c{self.start_ts}"


def group_changes(rows: Sequence[Mapping[str, Any]], gap_s: int = GROUP_GAP_S) -> list[ChangeGroup]:
    """Cluster real changes (``old_value`` set) and attach their first observations.

    A first observation (``old_value`` NULL) is not a change: it is the first
    time a value was seen, as on install or when a device is adopted. It is kept
    only when its entity also really changed in the group -- a radio switched to
    custom power records its custom level for the first time at that moment.
    """
    real = [r for r in rows if r["old_value"] is not None and r["old_value"] != r["new_value"]]
    groups: list[ChangeGroup] = []
    for row in sorted(real, key=lambda r: (int(r["ts"]), int(r["id"]))):
        ts = int(row["ts"])
        if groups and ts - groups[-1].end_ts <= gap_s:
            groups[-1].rows.append(row)
            groups[-1].end_ts = ts
        else:
            groups.append(ChangeGroup(start_ts=ts, end_ts=ts, rows=[row]))
    firsts = [r for r in rows if r["old_value"] is None]
    for group in groups:
        changed = {int(r["entity_id"]) for r in group.rows}
        for row in firsts:
            ts = int(row["ts"])
            if int(row["entity_id"]) in changed and group.start_ts <= ts <= group.end_ts + gap_s:
                group.rows.append(row)
    return groups


# --------------------------------------------------------------------------- #
# Naming
# --------------------------------------------------------------------------- #
def _radio_key(native_id: str) -> tuple[str, str]:
    mac, _, band = str(native_id).rpartition(":")
    return mac.lower(), band


def _describe(
    group: ChangeGroup, parents: Mapping[int, Mapping[str, Any]]
) -> tuple[list[dict[str, Any]], str]:
    """The group's changes as operator-readable items, and a one-line summary."""
    items: list[dict[str, Any]] = []
    for row in sorted(group.rows, key=lambda r: (int(r["ts"]), int(r["id"]))):
        etype = str(row["entity_type"])
        if etype == EntityType.RADIO.value:
            parent = parents.get(int(row["parent_id"])) if row["parent_id"] is not None else None
            device = (parent["name"] if parent is not None else None) or "Radio"
            target = f"{device} {band_label(_radio_key(row['native_id'])[1])}"
        elif etype == EntityType.WLAN.value:
            target = f"Wi-Fi network {row['name'] or ''}".strip()
        else:
            target = row["name"] or etype
        attr = str(row["attr"])
        items.append(
            {
                "ts": int(row["ts"]),
                "entity_id": int(row["entity_id"]),
                "entity_type": etype,
                "target": target,
                "setting": attr,
                "setting_label": setting_label(attr),
                "from": row["old_value"],
                "to": row["new_value"],
                "from_label": None
                if row["old_value"] is None
                else value_label(attr, row["old_value"]),
                "to_label": value_label(attr, row["new_value"]),
            }
        )
    by_target: dict[str, list[str]] = defaultdict(list)
    for it in items:
        if it["from"] is None:
            text = f"{it['setting_label']} {it['to_label']}"
        else:
            text = f"{it['setting_label']} {it['from_label']} → {it['to_label']}"
        by_target[it["target"]].append(text)
    parts = [f"{t}: {', '.join(v)}" for t, v in by_target.items()]
    summary = "; ".join(parts[:3]) + (f"; and {len(parts) - 3} more" if len(parts) > 3 else "")
    return items, summary


# --------------------------------------------------------------------------- #
# Measuring
# --------------------------------------------------------------------------- #
@dataclass
class _Scope:
    kind: str  # "radios" | "device" | "network"
    label: str
    radios: frozenset[tuple[str, str]] = frozenset()  # (ap mac, band)
    devices: frozenset[str] = frozenset()  # ap macs, any band
    radio_entity_ids: tuple[int, ...] = ()

    def matches(self, data: Mapping[str, Any]) -> bool:
        if self.kind == "network":
            return True
        ap = str(data.get("ap") or "").lower()
        if not ap:
            return False
        if self.kind == "device":
            return ap in self.devices
        return (ap, str(data.get("radio") or "")) in self.radios


@dataclass
class _Event:
    ts: int
    key: str
    entity_id: Optional[int]
    data: Mapping[str, Any]

    @property
    def rssi(self) -> Optional[float]:
        value = self.data.get("rssi")
        return (
            float(value)
            if isinstance(value, (int, float)) and not isinstance(value, bool)
            else None
        )


def _count(events: Iterable[_Event], metric: EventMetric, scope: _Scope, lo: int, hi: int) -> int:
    n = 0
    for e in events:
        if not (lo <= e.ts < hi) or e.key not in metric.keys or not scope.matches(e.data):
            continue
        if metric.weak_only:
            rssi = e.rssi
            if rssi is None or rssi > WEAK_RSSI_DBM:
                continue
        n += 1
    return n


def _before_window(
    change_start: int,
    after: tuple[int, int],
    coverage_ts: Optional[int],
    prev_change_end: Optional[int],
    *,
    allow_matched: bool = True,
) -> Optional[tuple[int, int, str]]:
    """The "before" window for one metric: matched a week back, else adjacent, else None."""
    a0, a1 = after
    length = a1 - a0
    if coverage_ts is None or length <= 0:
        return None
    m0, m1 = a0 - MATCH_OFFSET_S, a1 - MATCH_OFFSET_S
    clean_since = prev_change_end if prev_change_end is not None else -1
    if allow_matched and m0 >= coverage_ts and m0 > clean_since and m1 <= change_start:
        return m0, m1, "matched"
    lo = max(change_start - length, coverage_ts, clean_since + 1)
    if change_start - lo >= min(MIN_ADJACENT_S, length):
        return lo, change_start, "adjacent"
    return None


def _sample_means(
    repo: Any, entity_ids: Sequence[int], metric: str, window: tuple[int, int]
) -> tuple[Optional[float], int]:
    values: list[float] = []
    for eid in entity_ids:
        series = repo.get_series(eid, metric)
        if series is None:
            continue
        values.extend(
            float(r["value"])
            for r in repo.read_raw(series, *window)
            # UniFi reports -1 for "no satisfaction score yet" (no clients).
            if r["value"] is not None and r["value"] >= 0
        )
    return (mean(values) if values else None), len(values)


def _assess(
    *,
    repo: Any,
    group: ChangeGroup,
    scopes: Sequence[_Scope],
    events: Sequence[_Event],
    after: tuple[int, int],
    coverage: Mapping[frozenset[str], Optional[int]],
    prev_change_end: Optional[int],
) -> dict[str, Any]:
    """Every metric for every scope over one after window, and a verdict."""
    scope_reports: list[dict[str, Any]] = []
    for scope in scopes:
        metrics: list[dict[str, Any]] = []
        for metric in EVENT_METRICS:
            window = _before_window(
                group.start_ts, after, coverage.get(metric.coverage_keys), prev_change_end
            )
            entry: dict[str, Any] = {
                "key": metric.key,
                "label": metric.label,
                "better": metric.better,
            }
            if window is None:
                entry.update({"status": "insufficient", "before": None, "basis": None})
                entry.update(compare_rates(0, 0, 0, 0, metric.better))
                entry["status"] = "insufficient"
            else:
                b0, b1, basis = window
                before_n = _count(events, metric, scope, b0, b1)
                after_n = _count(events, metric, scope, *after)
                entry.update(
                    compare_rates(before_n, b1 - b0, after_n, after[1] - after[0], metric.better)
                )
                entry.update({"before": {"start_ts": b0, "end_ts": b1}, "basis": basis})
            metrics.append(entry)
        if scope.radio_entity_ids:
            sat = _satisfaction(repo, group, scope, after, prev_change_end)
            if sat is not None:
                metrics.append(sat)
        scope_reports.append({"kind": scope.kind, "label": scope.label, "metrics": metrics})

    clients = _client_signal(group, scopes[0], events, after, coverage, prev_change_end)
    verdict = _verdict(scope_reports, clients, after)
    return {
        "after": {
            "start_ts": after[0],
            "end_ts": after[1],
            "hours": round((after[1] - after[0]) / 3600, 1),
        },
        "verdict": verdict,
        "scopes": scope_reports,
        "clients": clients,
    }


def _satisfaction(
    repo: Any,
    group: ChangeGroup,
    scope: _Scope,
    after: tuple[int, int],
    prev_change_end: Optional[int],
) -> Optional[dict[str, Any]]:
    """Mean radio satisfaction before and after: matched window first, else adjacent."""
    after_mean, after_n = _sample_means(repo, scope.radio_entity_ids, "satisfaction", after)
    for allow_matched in (True, False):
        window = _before_window(
            group.start_ts, after, 0, prev_change_end, allow_matched=allow_matched
        )
        if window is None:
            continue
        b0, b1, basis = window
        before_mean, before_n = _sample_means(
            repo, scope.radio_entity_ids, "satisfaction", (b0, b1)
        )
        if before_n >= MIN_SAMPLES or not allow_matched:
            break
    else:
        return None
    if before_mean is None and after_mean is None:
        return None  # no scores on either side (UniFi reports none without clients)
    entry: dict[str, Any] = {
        "key": "satisfaction",
        "label": "Radio satisfaction",
        "better": "higher",
        "before_mean": None if before_mean is None else round(before_mean, 1),
        "after_mean": None if after_mean is None else round(after_mean, 1),
        "before_samples": before_n,
        "after_samples": after_n,
        "before": {"start_ts": b0, "end_ts": b1},
        "basis": basis,
    }
    if before_mean is None or after_mean is None or min(before_n, after_n) < MIN_SAMPLES:
        entry["status"] = "insufficient"
    elif abs(after_mean - before_mean) >= SATISFACTION_MIN_DELTA:
        entry["status"] = "better" if after_mean > before_mean else "worse"
    else:
        entry["status"] = "no_change"
    return entry


def _client_signal(
    group: ChangeGroup,
    scope: _Scope,
    events: Sequence[_Event],
    after: tuple[int, int],
    coverage: Mapping[frozenset[str], Optional[int]],
    prev_change_end: Optional[int],
) -> list[dict[str, Any]]:
    """Clients whose median landing signal on the scope moved by CLIENT_MIN_DELTA_DB or more."""
    window = _before_window(group.start_ts, after, coverage.get(LOG_KEYS), prev_change_end)
    if window is None:
        return []
    b0, b1, _ = window
    before: dict[int, list[float]] = defaultdict(list)
    later: dict[int, list[float]] = defaultdict(list)
    for e in events:
        if e.key not in LANDING_KEYS or e.entity_id is None or e.rssi is None:
            continue
        if not scope.matches(e.data):
            continue
        if b0 <= e.ts < b1:
            before[e.entity_id].append(e.rssi)
        elif after[0] <= e.ts < after[1]:
            later[e.entity_id].append(e.rssi)
    out: list[dict[str, Any]] = []
    for eid in set(before) & set(later):
        if min(len(before[eid]), len(later[eid])) < CLIENT_MIN_LANDINGS:
            continue
        mb, ma = median(before[eid]), median(later[eid])
        if abs(ma - mb) >= CLIENT_MIN_DELTA_DB:
            out.append(
                {
                    "entity_id": eid,
                    "before_median_dbm": round(mb),
                    "after_median_dbm": round(ma),
                    "change_db": round(ma - mb),
                    "landings_before": len(before[eid]),
                    "landings_after": len(later[eid]),
                    "edge": ma <= WEAK_RSSI_DBM,
                }
            )
    out.sort(key=lambda c: c["change_db"])
    return out


_VERDICT_METRICS = (
    "failed_connections",
    "failed_roams",
    "disconnects",
    "weak_landings",
    "satisfaction",
)


def _verdict(
    scope_reports: Sequence[Mapping[str, Any]],
    clients: Sequence[Mapping[str, Any]],
    after: tuple[int, int],
) -> dict[str, Any]:
    """Targets are the first scope's metrics; the network scope, when separate, is the guardrail."""
    target = scope_reports[0]
    guard = scope_reports[1] if len(scope_reports) > 1 else None

    def statuses(report: Optional[Mapping[str, Any]]) -> dict[str, str]:
        if report is None:
            return {}
        return {m["key"]: m["status"] for m in report["metrics"] if m["key"] in _VERDICT_METRICS}

    t, g = statuses(target), statuses(guard)
    better = [k for k, s in t.items() if s == "better"]
    worse = [k for k, s in t.items() if s == "worse"]
    guard_worse = [k for k, s in g.items() if s == "worse"]
    stranded = [c for c in clients if c["edge"] and c["change_db"] < 0]
    if stranded:
        guard_worse.append("edge_clients")
    if after[1] - after[0] < TOO_EARLY_S:
        status = "too_early"
    elif worse and better:
        status = "mixed"
    elif worse:
        status = "worse"
    elif better and guard_worse:
        status = "mixed"
    elif better:
        status = "better"
    elif guard_worse:
        status = "worse"
    elif all(s in ("insufficient", "none") for s in t.values()):
        status = "insufficient"
    else:
        status = "no_change"
    return {"status": status, "better": better, "worse": worse, "guardrails_worse": guard_worse}


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def _event_rows(repo: Any, start_ts: int, end_ts: int) -> list[_Event]:
    rows = repo.query_events(
        since_ts=start_ts, until_ts=end_ts, keys=sorted(ALL_KEYS), limit=1_000_000
    )
    out: list[_Event] = []
    for r in rows:
        try:
            data = json.loads(r["data"]) if r["data"] else {}
        except (TypeError, ValueError):
            data = {}
        out.append(
            _Event(
                ts=int(r["ts"]),
                key=str(r["key"]),
                entity_id=None if r["entity_id"] is None else int(r["entity_id"]),
                data=data if isinstance(data, dict) else {},
            )
        )
    out.reverse()
    return out


def _scopes(group: ChangeGroup, parents: Mapping[int, Mapping[str, Any]]) -> list[_Scope]:
    radios: dict[tuple[str, str], int] = {}
    devices: set[str] = set()
    labels: list[str] = []
    for row in group.rows:
        etype = str(row["entity_type"])
        if etype == EntityType.RADIO.value:
            key = _radio_key(row["native_id"])
            if key not in radios:
                radios[key] = int(row["entity_id"])
                parent = (
                    parents.get(int(row["parent_id"])) if row["parent_id"] is not None else None
                )
                labels.append(
                    f"{(parent['name'] if parent is not None else None) or 'Radio'} {band_label(key[1])}"
                )
        elif etype in {t.value for t in _DEVICE_TYPES}:
            devices.add(str(row["native_id"]).lower())
            labels.append(row["name"] or etype)
    network = _Scope(kind="network", label="Whole network")
    if radios:
        return [
            _Scope(
                kind="radios",
                label=", ".join(dict.fromkeys(labels)),
                radios=frozenset(radios),
                radio_entity_ids=tuple(radios.values()),
            ),
            network,
        ]
    if devices:
        return [
            _Scope(
                kind="device", label=", ".join(dict.fromkeys(labels)), devices=frozenset(devices)
            ),
            network,
        ]
    return [network]


def _confounders(
    repo: Any,
    group: ChangeGroup,
    next_group: Optional[ChangeGroup],
    after_end: int,
    report: Mapping[str, Any],
    automatic: bool,
) -> list[dict[str, Any]]:
    notes: list[dict[str, Any]] = []
    if automatic:
        notes.append(
            {
                "kind": "automatic",
                "text": "The controller changed channel on its own (channel set to Auto); nobody changed a setting.",
            }
        )
    if next_group is not None and next_group.start_ts <= after_end:
        notes.append(
            {
                "kind": "next_change",
                "ts": next_group.start_ts,
                "text": "Another change followed, so this one is measured only until then.",
            }
        )
    bases = {m.get("basis") for s in report["scopes"] for m in s["metrics"]}
    if "adjacent" in bases:
        notes.append(
            {
                "kind": "adjacent_baseline",
                "text": (
                    "For some numbers there was no clean week-earlier window on record, so they"
                    " are compared with the hours just before the change, which may differ in"
                    " time of day."
                ),
            }
        )
    lo = min(
        [m["before"]["start_ts"] for s in report["scopes"] for m in s["metrics"] if m.get("before")]
        or [group.start_ts]
    )
    restarts = [
        r
        for r in repo.list_state_changes(lo, after_end, attr="state", limit=500)
        if r["old_value"] is not None
    ]
    if restarts:
        ids = {int(r["entity_id"]) for r in restarts}
        names = [row["name"] for row in repo.entities_by_ids(ids).values() if row["name"]]
        notes.append(
            {
                "kind": "device_state",
                "count": len(restarts),
                "text": (
                    f"{len(restarts)} device state change(s) (restarts or going offline) in the"
                    f" measured windows: {', '.join(sorted(names)[:5]) or 'unnamed devices'}."
                ),
            }
        )
    return notes


def change_outcomes(
    repo: Any, now: int, *, window_s: int = DEFAULT_WINDOW_S, change_id: Optional[str] = None
) -> dict[str, Any]:
    """Every settings change in the window, newest first, with what happened after it."""
    rows = [dict(r) for r in repo.list_setting_changes(now - window_s, now + 1, _attrs_by_type())]
    groups = group_changes(rows)
    parent_ids = {int(r["parent_id"]) for r in rows if r["parent_id"] is not None}
    parents = repo.entities_by_ids(parent_ids) if parent_ids else {}
    radio_ids = [int(r["entity_id"]) for r in rows if r["entity_type"] == EntityType.RADIO.value]
    states = repo.current_states_bulk(sorted(set(radio_ids))) if radio_ids else {}
    coverage = {
        LOG_KEYS: repo.min_event_ts(sorted(LOG_KEYS)),
        FAILURE_KEYS: repo.min_event_ts(sorted(FAILURE_KEYS)),
    }

    reports: list[dict[str, Any]] = []
    for i, group in enumerate(groups):
        if change_id is not None and group.id != change_id:
            continue
        prev_end = groups[i - 1].end_ts if i > 0 else None
        next_group = groups[i + 1] if i + 1 < len(groups) else None
        cap = group.end_ts + AFTER_MAX_S
        if next_group is not None:
            cap = min(cap, next_group.start_ts)
        after_end = max(group.end_ts, min(now, cap))
        items, summary = _describe(group, parents)
        scopes = _scopes(group, parents)
        span_start = group.start_ts - MATCH_OFFSET_S - AFTER_MAX_S
        events = _event_rows(repo, span_start, after_end)

        def assess(end: int) -> dict[str, Any]:
            return _assess(
                repo=repo,
                group=group,
                scopes=scopes,
                events=events,
                after=(group.end_ts, end),
                coverage=coverage,
                prev_change_end=prev_end,
            )

        report = assess(after_end)
        checkpoints = []
        for at in CHECKPOINTS_S:
            end = group.end_ts + at
            if end <= after_end:
                checkpoints.append({"after_s": at, "verdict": assess(end)["verdict"]})
        automatic = all(
            it["setting"] == "channel"
            and it["entity_type"] == EntityType.RADIO.value
            and (states.get(it["entity_id"], {}).get("channel_setting") == "auto")
            for it in items
        )
        client_ids = [c["entity_id"] for c in report["clients"]]
        names = repo.entities_by_ids(client_ids) if client_ids else {}
        for c in report["clients"]:
            row = names.get(c["entity_id"])
            c["name"] = (row["name"] if row is not None else None) or (
                row["native_id"] if row is not None else None
            )
        reports.append(
            {
                "id": group.id,
                "start_ts": group.start_ts,
                "end_ts": group.end_ts,
                "origin": "automatic" if automatic else "settings",
                "summary": summary,
                "changes": items,
                **report,
                "checkpoints": checkpoints,
                "confounders": _confounders(repo, group, next_group, after_end, report, automatic),
            }
        )
    reports.sort(key=lambda r: r["start_ts"], reverse=True)
    return {
        "now": now,
        "window_s": window_s,
        "coverage": {
            "events_since_ts": coverage[LOG_KEYS],
            "failures_since_ts": coverage[FAILURE_KEYS],
        },
        "changes": reports,
    }


__all__ = [
    "ChangeGroup",
    "EVENT_METRICS",
    "change_outcomes",
    "compare_rates",
    "group_changes",
    "rate_p_value",
]

<h1><img src="docs/img/Unifi-Optimizer-Logo.svg" alt="UnifiOptimizer" width="360"></h1>

**The incident engine for UniFi, as a Home Assistant app.** A UniFi controller
discards its fine-grained stats after about a day. UnifiOptimizer keeps that
history and turns it into tracked issues: it notices when something starts
misbehaving, rules out the obvious false alarms, names the root cause, scores how
much your users actually felt it, and proposes a fix you approve and can revert in
one click.

Ask it "when did this start" and it answers, because it was watching.

It runs as an app on your Home Assistant server, next to everything else that
watches your home. Add this repository to Home Assistant, install the app, paste a
UniFi API key, and it starts building history.

[![Add this repository to your Home Assistant.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FBandit%2FUnifiOptimizer)

Maintained at [Bandit/UnifiOptimizer](https://github.com/Bandit/UnifiOptimizer), a fork of
[gneitzke/UnifiOptimizer](https://github.com/gneitzke/UnifiOptimizer). MIT licensed.

![A walkthrough: the dashboard with an 87/100 health score and six service-level trends, the tracked issue list, then one issue opened to show its evidence, the confounders that were ruled out, and its full lifecycle from detected through fix applied to verified.](docs/img/demo.gif)

Every issue carries its whole history: when it was first detected, when it got worse,
what was ruled out, the fix that was applied, and whether it held.

---

## Install in Home Assistant

**You need**

- **Home Assistant OS** (or a Supervised install). Apps need the Supervisor, so a
  Home Assistant Container or Core install has no Apps menu.
- A 64-bit host: **amd64** (Intel/AMD) or **aarch64** (Raspberry Pi 4/5, Home
  Assistant Green and Yellow).
- A **UniFi console** (UDM/UDR/UCG gateways, a CloudKey, or a self-hosted Network
  application) that Home Assistant can reach on your LAN.
- A **UniFi API key**, or an admin account on an older controller. Read-only
  controller accounts do not expose the stats and events UnifiOptimizer needs.

**Steps**

1. **Add the repository.** Click the button above. Or go to **Settings → Apps →
   Install app**, open the **⋮** menu, choose **Repositories**, and add
   `https://github.com/Bandit/UnifiOptimizer`.
2. **Install UnifiOptimizer** from the list that appears.
3. **Optional: set the options** on the **Configuration** tab. Setting
   `gateway_ip` to your router's LAN address is worth doing, because it turns on
   the DNS and round-trip probes. This is also where entities, alerts and your
   internet plan's speed are switched on. Every option is described in the app's
   **Documentation** tab ([`addon/DOCS.md`](addon/DOCS.md)).
4. **Start it**, then turn on **Show in sidebar** on the app's **Info** tab and open
   **UnifiOptimizer** from Home Assistant's sidebar. It is also on
   `http://<home-assistant>:8765/`.
5. **Connect your controller.** The first-run screen asks for your console's address
   (or scans the network for it) and an API key. The key is written to the app's
   own storage, never shown in the browser or sent anywhere else.

To create the API key, sign in to your console and go to **Settings → Control
Plane → Integrations → Create API Key**. Ubiquiti moves that screen between
firmware versions; [`docs/CONTROLLER_SETUP.md`](docs/CONTROLLER_SETUP.md) covers
each console and older controllers that need an admin account instead.

Once connected it backfills whatever the controller still holds, then polls every
60 seconds. Issues start appearing as soon as the detectors have enough history
to judge.

### Updating

New versions are published as [GitHub releases](https://github.com/Bandit/UnifiOptimizer/releases).
When one is out, Home Assistant offers the update under **Settings → Updates** and
on the app's own page, just like any other app, and shows what changed since your
version. Updates download a prebuilt image for amd64 or aarch64, so nothing is
compiled on your Home Assistant machine. The dashboard also shows a banner when a
newer release exists. The full history is in [`CHANGELOG.md`](CHANGELOG.md).

Everything the app stores lives in its own data folder: the history database,
the controller credential and its settings. Updates keep it, and Home Assistant
backups include it. The app stops for the minute a backup takes, so the database
is copied in a consistent state.

### On your network

The dashboard is published on port **8765** of your Home Assistant host, on every
interface, because Home Assistant offers no loopback-only option for apps. Reading
the dashboard and API needs no login, so anyone on your LAN can see your network
inventory. Anything that changes your network is refused until you set
`api_token`, and the Claude endpoint stays switched off until you set `mcp_token`.
To stop publishing the port, clear it on the **Configuration** tab under
**Network**.

The sidebar panel goes through Home Assistant's own login (Ingress), so it works
without the port. Actions taken in the panel don't ask for `api_token`, because
Home Assistant has already checked who you are; turn off `trust_ingress` to be
asked anyway. See [`docs/HOME_ASSISTANT_APP.md`](docs/HOME_ASSISTANT_APP.md).

---

## Why UnifiOptimizer

UniFi tooling mostly comes in three shapes, and all three are useful:

- **Metrics pipelines** like [unpoller](https://github.com/unpoller/unpoller) remember
  everything and interpret nothing. You get raw series in InfluxDB or Prometheus, a
  Grafana stack to run, and you supply the meaning.
- **Live-query tools** (the controller's own views, the UniFi MCP servers, WiFiman)
  interpret the present well but inherit the controller's amnesia. They cannot tell you
  when something started, because that data is already gone.
- **Snapshot reporters** run once and print a picture of right now.

UnifiOptimizer is the fourth shape: it keeps the history *and* attaches meaning to it.

- **33 detectors** across wifi, wired, WAN, client, network and infrastructure, each with
  confounder checks so a busy AP is not reported as a broken one.
- **One issue per fingerprint**, not a new alert every poll. Issues move through pending,
  active, resolving and resolved, and reopen if the fault refires.
- **Root cause, not a wall of alarms.** Correlation groups a cause with its symptoms, so a
  failing mesh uplink reads as one incident instead of six unrelated complaints.
- **Health you can argue with.** Every score traces to failed client-minutes attributed to
  exactly one cause on one device, so "84/100" always has a receipt. A device's own downtime
  is tracked separately and never added to that total, because minutes a box spent dark are
  not minutes a person spent waiting.
- **Fixes you approve.** Dry-run by default, before/after snapshots, one-click revert.
- **Bring your own model.** The investigator compiles a dossier you can hand to any LLM, or
  run through the Copilot CLI or the Anthropic API. No API key required to use the tool.

Where the others are ahead, plainly: [NetworkOptimizer](https://github.com/Ozark-Connect/NetworkOptimizer)
covers far more ground (security auditing, RF heatmaps, SNMP, multi-site, WAN steering);
[unpoller](https://github.com/unpoller/unpoller) is the better raw metrics pipeline; and
[UI Toolkit](https://github.com/Crosstalk-Solutions/unifi-toolkit) has per-device Wi-Fi
tracking and IDS views. They solve different problems, and running more than one is
reasonable. [`docs/COMPARISON.md`](docs/COMPARISON.md) is the full side-by-side,
including what this project deliberately will not do.

Architecture and design decisions are documented in full at
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), with a plain-language walkthrough at
[`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md).

---

## Use it from Claude

The app serves a read-only MCP server at `/mcp`. It gives Claude memory of your
network: when something started, whether it has happened before, what changed just
before it broke.

Set `mcp_token` on the app's **Configuration** tab to a long random string, restart
the app, then add it to Claude Code:

```bash
claude mcp add --transport http unifioptimizer http://<home-assistant>:8765/mcp \
  --header "Authorization: Bearer <mcp_token>"
```

Claude Desktop's custom connector, Claude Code's `.mcp.json`, the `npx mcp-remote`
fallback, and a table of what each error code means are in
[`docs/MCP_REMOTE.md`](docs/MCP_REMOTE.md).

That token is separate from `api_token` and can only read history, so a Claude
config copied to a laptop never carries the authority to change your network.
Without it, `/mcp` returns 404. There is no TLS on port 8765, so keep it on a
network you trust.

It never writes to the store and never talks to your controller. Every tool, its
parameters and when to reach for it are in
[`docs/MCP_REFERENCE.md`](docs/MCP_REFERENCE.md); the design and safety model are in
[`docs/MCP_SERVER.md`](docs/MCP_SERVER.md).

---

## Home Assistant entities and push alerts

Both are off by default and switched on from the app's **Configuration** tab.

- **Entities.** Turn on `mqtt_discovery` and the app publishes a health sensor,
  per-severity issue counts, and a binary sensor per active P1/P2 issue that
  clears on resolve, so automations can notify you about a new critical issue.
  It uses the broker Home Assistant already has (the Mosquitto broker app), so
  there is no host or password to enter.
- **Webhook alerts.** Add a channel under `alerts` with a name, a type (Discord,
  Slack, ntfy or a generic webhook) and its webhook URL. You get one message when
  an issue is confirmed and one when it clears, not one per re-fire. Set
  `min_severity` to `p1` for only the worst, or `p3` for everything.

---

## What it does

UnifiOptimizer is one Python process that runs a collector, a detection engine, an
issue-lifecycle tracker, a health model, and a small web/API server on the same
event loop.

- **Collects history into a local store.** Every 60 seconds it pulls device,
  client, and health stats over the controller's REST API, listens to the event
  WebSocket in real time, and runs its own DNS and ICMP probes for the timing the
  controller does not report. Everything lands in one SQLite file in the app's
  data folder. On a small home network that file sits around 20 MB after a day
  with a few hundred thousand samples. Counters are stored as per-interval rates,
  gaps are recorded rather than papered over with zeros, and old data rolls up
  hourly then daily so year-over-year comparisons stay possible.

- **Detects problems, with the false-alarm checks written down.** Detectors are
  deterministic rules, not a black box: static thresholds plus rolling
  quantile bands off each series' own baseline. A cable detector that fires on a
  gigabit port stuck at 100 Mbps first confirms the port is genuinely
  gigabit-capable and the attached device is not a known 100 Mbps class, and it
  records those checks alongside the finding. That audit trail is what separates
  an admin from an alarm generator. The catalog covers wired faults (bad cable,
  duplex, port flapping, PoE budget, STP loops, SFP degradation), WiFi
  (sticky clients, ping-pong roamers, channel plan, DFS, airtime saturation,
  mesh backhaul), clients (flaky disconnects with reason-code weighting, DHCP
  failures), and WAN (ISP degradation, bufferbloat, DNS slowness, WAN flapping).

- **Tracks each issue's whole life.** A finding does not become a fresh alert
  every poll. It gets a fingerprint, and one open issue exists per fingerprint.
  An issue moves `pending -> active -> resolving -> resolved`, carries a
  "still occurring, day 5" clock, reopens the same row if it refires within a day
  instead of spawning a duplicate, and gets suppressed when a bigger fault
  explains it (a downed switch mutes its own ports' issues). Every state change
  is logged, so nothing about an issue is untraceable.

- **Scores health honestly (Mist-style SLE).** Each five-minute bucket, each
  active client contributes minutes judged pass or fail per service-level
  expectation (coverage, roaming, capacity, connect, WAN, infrastructure). Every
  failed minute is pinned to exactly one cause on one device. The headline health
  number and its explanation are the same query, so "88.6% overall, coverage
  84%, 138 failed client-minutes, top offender the Living Room AP" is one click from
  the score. An idle client with bad signal contributes zero failed minutes,
  which is what keeps the number impact-weighted instead of theatrical.

- **Proposes fixes you approve.** When a fix maps cleanly to a controller config
  change (channel plan, transmit power step-down, removing a misapplied min-RSSI,
  cycling a PoE port), UnifiOptimizer can render the exact API payload, show you a
  full before-state, and apply it only when you click. It then watches for a
  verification window to confirm the issue actually cleared. Nothing applies on
  its own. See [Safety model](#safety-model).

- **Explains, when you want a second opinion.** For any issue, UnifiOptimizer compiles
  a markdown dossier: the issue trail, the evidence windows as compact tables,
  related issues on the same segment, the confounders already ruled out, and the
  relevant playbook entry. You can hand that to any model yourself (the default,
  no API key needed), pipe it through GitHub Copilot CLI, or wire an Anthropic
  key. The investigator explains and correlates; it never applies anything.

---

## How it works

The one idea behind UnifiOptimizer is memory. A controller throws away its
fine-grained stats after about a day, so UnifiOptimizer keeps its own history and reads
everything else (detection, health, issue tracking) from that. The full
walkthrough is in [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md); the short of it:

**It watches, remembers, then tells you.**

![How UnifiOptimizer watches: the UniFi controller feeds a 60-second collector and DNS/ICMP probes; everything lands in one SQLite store that rolls up hourly then daily; detectors and the health model read from it and feed the issue engine, which reaches you over web and Home Assistant. Fixes loop back to the controller only on your approval.](docs/img/how-netadmin-watches.png)

**One issue per fingerprint, not a new alert every poll.**

![The life of an issue: many repeated findings collapse into one fingerprint that moves through pending, active, resolving, and resolved. A refire within a day reopens the same row, a fire during resolving snaps back to active, and a bigger fault mutes the smaller ones it explains.](docs/img/life-of-an-issue.png)

**Health you can argue with.**

![Health as user-minutes: each active client-minute is judged pass or fail, each failed minute is pinned to one cause on one device, and an idle client with bad signal contributes zero failed minutes. The score and its explanation are the same query.](docs/img/health-sle.png)

---

## The interface

The dashboard renders in light and dark. Every screenshot here is from the built-in
demo network: fictional devices, fabricated MACs, documentation-range IPs, so
nothing below is a real network.

The issues view is the triage surface: every open finding with its severity, the
detector that raised it, the affected device, and how long it has been going.

![The issues list: fifteen findings ranked by severity, each with its state (active or resolving), the detector that raised it (port flapping, weak mesh backhaul, DNS slow, sticky client, legacy-rate client), the affected entity, and its duration.](docs/img/screenshots/issues-light.png)

Open one and it carries its whole lifecycle: the evidence, the false alarms ruled
out, and a proposed fix you approve before anything touches the controller.

![An issue detail page showing a resolved channel-plan issue with its evidence, the confounders that were ruled out, the lifecycle trail, and a fix that was proposed, applied, and verified.](docs/img/screenshots/issue-fix-light.png)

When you need to hand someone the whole picture, **Export report** renders a
print-ready network assessment: executive summary, topology, per-service health,
RF and client analysis, and a walkthrough of every finding. It states its own data
window and poll coverage up front, and every number traces to a stored query.
There is no sample or projected data.

![The exported assessment's executive summary: an overall health score, findings counted by severity, and the highest-impact findings in plain language with the client-hours each one cost.](docs/img/screenshots/report-exec-light.png)

First run points UnifiOptimizer at your console. Type the address, or let it scan
the network for you, and the API key is written to the app's storage, never shown
in the browser or sent anywhere else.

![The UnifiOptimizer first-run screen in dark mode: a "Connect your network" heading, a controller-address field with a "Scan my network" option, a "Detect" button, and a note that the API key is written only to the daemon.](docs/img/screenshots/setup-dark.png)

---

## Safety model

**Read-only by default.** UnifiOptimizer talks to the controller with GETs and a
small set of documented read-query POSTs. There is no automatic mutation anywhere
in the collector or the daemon.

When the fix engine is enabled, it holds to hard rules:

- **It never applies on its own.** Every apply is a deliberate human action, a
  button in the dashboard. There is no scheduler job or callback that applies a
  fix.
- **Dry-run is the default.** A dry-run renders the exact API payload without
  sending it. Applying requires an explicit confirmation.
- **Configuration changes are revertible.** An apply captures the full
  before-state, records the change to the store, and reverts in one click. (A PoE
  power-cycle is momentary and has no state to restore; it is marked as such.)
- **Blast radius is capped.** No more than a configured number of devices change
  per apply, and mesh-uplink APs' min-RSSI is never touched except to remove a
  misapplied one.
- **Nothing changes without `api_token`.** Until you set it on the app's
  Configuration tab, every endpoint that could change your network is refused.

The plan appears under Proposed fix on the issue page: an Apply button behind a
confirmation modal, and Revert on any change already applied. The confirm token
binds each apply to the exact plan you reviewed, so a device that changed since
you looked is refused rather than applied blind.

Full policy in [`SECURITY.md`](SECURITY.md).

---

## What it can and cannot do

Honesty about limits is part of the design.

- **Physical faults it flags but cannot fix.** A bad cable, a mesh AP with a
  −81 dBm backhaul, a coverage hole with no better AP for the affected clients:
  UnifiOptimizer identifies these with evidence and tells you where to look, but the
  fix is your hands on hardware. The fix engine only changes controller config.

- **WAN detection needs your plan rate, and Starlink is noisy.** Saturation and
  bufferbloat detectors compare throughput against your configured plan rate;
  leave `wan_plan_*_mbps` null and they abstain rather than guess. Starlink and
  other variable-rate or CGNAT links make "plan rate" fuzzy and the WAN latency
  baseline drift, so those detectors lean on trend over absolute thresholds and
  will be less confident on such links than on a fixed-rate connection. Set
  `wan_plan_down_mbps` and `wan_plan_up_mbps` on the app's Configuration tab.

- **Controller version changes what is available.** On Network 9.x the `stat/event`
  history endpoint was removed; events now come only from the live WebSocket and
  the v2 system log, which means no historical event backlog before the app first
  started watching. Unofficial v2 endpoints are probed at startup and used only
  when present. When evidence is thin, detectors return UNKNOWN instead of guessing.

- **Thermal health is only as good as the sensor in the box.** Chassis
  temperature, fan level, and the controller's own overheating flag are read from
  hardware that reports them, which in practice means switches. Every UniFi AP
  reports `has_temperature: false` and carries no thermal data at all, so no AP is
  ever judged on temperature; the detector skips it rather than read silence as a
  cool chassis. Per-sensor CPU and PHY temperatures exist only on UniFi gateways
  (UDM, UXG), so a site without one gets no CPU-temperature detection.

- **Optical monitoring needs an optic installed.** When an SFP module is seated,
  its full DOM block is tracked: rx and tx power, module temperature, voltage,
  bias current, and the rx/tx fault latches. An empty SFP cage reports
  `sfp_found: false` and produces no readings, so those ports stay silent instead
  of charting zeros. The controller never exposes the module's DOM alarm
  thresholds, and safe bias-current limits are vendor-specific, so a climbing
  laser bias is judged against that module's own history rather than an invented
  absolute. ONT and fiber-line optical levels are not visible through the
  controller at all.

- **Some things are out of scope, stated plainly.** No late-collision detection
  (no counter exposed), no ARP-conflict visibility, no confident non-WiFi
  interferer identification or hidden-node detection, no client-side downlink
  RSSI. UnifiOptimizer infers "unexplained airtime utilization" but will not name the
  microwave.

- **PoE port power-cycle is not revertible.** Cycling power to a port is a
  momentary action with no before-state to restore, so that one fix template is
  marked non-revertible. Every configuration change (channel, power, min-RSSI)
  captures its full before-state and reverts in one click.

---

## Running outside Home Assistant

The Home Assistant app is the supported way to run UnifiOptimizer. The same daemon
also runs in Docker or straight from a source checkout, which is how it is
developed and the way to reach settings the app has no option for, such as
collector cadences, retention and detector thresholds.

- **Docker.** `docker compose up -d` from a clone, then open
  <http://127.0.0.1:8765/>. [`docs/CONTAINER.md`](docs/CONTAINER.md) covers
  Compose, plain `docker run`, multi-architecture builds and the tokens.
- **Source checkout**, for development (Python 3.11+, Node.js 18+ to build the
  dashboard):

  ```bash
  git clone https://github.com/Bandit/UnifiOptimizer.git
  cd UnifiOptimizer
  pip install -e ".[test]"         # console scripts, runtime and test deps
  python tools/build_web.py        # compile and bundle the dashboard
  netadmin daemon                  # binds 127.0.0.1:8765
  ```

  `./install.sh` does the same in a fresh venv. To try it without a controller,
  seed the fictional demo network and point the daemon at it:

  ```bash
  netadmin demo-seed --out data/netadmin-demo.db --now $(( $(date +%s) / 300 * 300 ))
  NETADMIN_DB_PATH=data/netadmin-demo.db netadmin daemon
  ```

Outside the app, settings live in three files under `data/` (or
`NETADMIN_DATA_DIR`): `secrets.env` for the controller credential, MQTT broker and
alert webhook URLs; `config.yaml` for structural settings such as collector
cadences, retention, probe targets, the WAN plan rate, alert channels and the
`ha:` MQTT block; and an optional `wifi_device_capabilities.json`
([`docs/DEVICE_DATABASE.md`](docs/DEVICE_DATABASE.md)). Every key is optional and
falls back to the defaults in `netadmin/config.py`.

The `netadmin` command also has tools that are handy during development:
`netadmin status` and `netadmin doctor --offline` check a daemon and its store,
`netadmin detect --host <console>` prints where to create an API key on that
console, `netadmin visit --lookback-days 3` runs one pass over what the controller
still holds and exits, and `netadmin fix <id>` renders a fix plan (add
`--apply --confirm` to apply it).

---

## Testing

```bash
python -m pytest tests/netadmin -q
```

The pure-logic layers (issue engine, baselines, SLE, detectors) have exhaustive
unit tests including confounder cases, controller payloads are replayed from
sanitized recorded fixtures, and an end-to-end test drives a synthetic bad week
(a cable degrades, a client flaps, firmware regresses) through ingest, detection,
and the issue lifecycle. No test ever touches a live controller; every mutating
path is exercised against mocks and dry-run rendering only.

---

## Documentation

- [`addon/DOCS.md`](addon/DOCS.md): the app's own page in Home Assistant, with
  every option.
- [`CHANGELOG.md`](CHANGELOG.md): what changed in each release.
- [`docs/CONTROLLER_SETUP.md`](docs/CONTROLLER_SETUP.md): creating the API key on
  each kind of console.
- [`docs/HOME_ASSISTANT_APP.md`](docs/HOME_ASSISTANT_APP.md): how the app is built
  and released, why the port is published, and how the sidebar panel works.
- [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md): a plain-language, hand-drawn
  walkthrough of the whole thing.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): the full design. Data model,
  detector catalog, issue engine, SLE model, fix engine, the whole spine.
- [`docs/MCP_REMOTE.md`](docs/MCP_REMOTE.md) and
  [`docs/MCP_REFERENCE.md`](docs/MCP_REFERENCE.md): connecting Claude, and the
  tools it gets.
- [`docs/BACKUP.md`](docs/BACKUP.md): backing up and restoring the database.
- [`docs/DEVICE_DATABASE.md`](docs/DEVICE_DATABASE.md): the device-capability
  database that tells 2.4-GHz-only IoT chips from coverage faults.
- [`docs/CONTAINER.md`](docs/CONTAINER.md): running in Docker instead.
- [`docs/DESIGN_FOUNDATION.md`](docs/DESIGN_FOUNDATION.md): the web UI design
  contract.
- [`SECURITY.md`](SECURITY.md): credential handling and the safety model.

---

## License

MIT. Originally written by Gary Neitzke as
[gneitzke/UnifiOptimizer](https://github.com/gneitzke/UnifiOptimizer); this fork
reshapes it as a Home Assistant app.

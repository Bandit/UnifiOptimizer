# Changelog

All notable changes to UnifiOptimizer are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- An issue's evidence shows APs and clients by name instead of by MAC: "Current AP"
  on a sticky-client issue, for example, read as a bare MAC address. The MAC is still
  there when you hover over the name, and the narrated checks name the AP too.

## [0.9.7] — 2026-12-20

### Added

- A new check, `wifi.radio_refusing`, flags a radio that stays up and broadcasting but
  turns every client away. It fires when, since the radio's last successful join, at least
  three connections at usable signal have failed from two or more clients over an hour or
  more, and at least one of those clients got on another radio, so the passphrase is
  right. The first successful join clears it. Nothing else caught this, because clients
  quietly fall back to another radio and nobody is disconnected.
- The 6 GHz roaming assistant setting and its level are recorded as dated changes,
  alongside the 5 GHz ones.
- The dashboard can sit in Home Assistant's sidebar. The app now runs with Ingress:
  turn on **Show in sidebar** on its Info tab. The panel is behind Home Assistant's
  login, so actions in it don't ask for `api_token` (the new `trust_ingress`
  option, on by default, controls this). Port 8765 still works as before, and is
  still where MCP clients connect.

## [0.9.6] — 2026-12-20

### Changed

- The logo is redrawn without its drop shadow, so it stays crisp at small sizes
  and on dark backgrounds. The web UI's sidebar shows the full logo (the mark
  and the name) when expanded, and the mark alone when collapsed. The README and
  the Home Assistant app's Info tab use the new logo; the app card's icon is
  unchanged.

## [0.9.5] — 2026-12-19

### Added

- Failed Wi-Fi connections and failed roams are recorded. They come from the
  controller's Connectivity view (the v2 `wifi-connectivity/events` search,
  read-only like the system log) and show in the timeline, the activity ticker and
  each client's journey with the AP, band, signal and the step that failed, such
  as an authentication failure. Before, a client that never connected left no
  trace.
- Changes are followed up. Changes to radio power, channel, width and minimum
  RSSI, to a Wi-Fi network's settings (fast roaming, minimum data rates, WPA3 and
  more) and to firmware are recorded with their time, wherever they were made.
  The Changes page shows what happened after each one: failed connections,
  disconnects, weak connections, roams and radio satisfaction, for the changed
  radios and the whole network, against the same hours a week earlier. Each gets
  a verdict at one day, three days and a week, the clients whose signal moved,
  and notes on anything that could muddy the result. The new
  `netadmin_change_outcomes` MCP tool answers "did that change help?".

### Changed

- Wi-Fi network settings are read every 15 minutes instead of daily (still a
  read-only GET), so a change to them is dated closely enough to measure.
- The "2.4/5 GHz power imbalance" issue needs evidence, not just the two power
  settings. It is raised only when dual-band clients keep dropping off that
  2.4 GHz radio at weak signal (three or more drops at -75 dBm or weaker in 7
  days). It holds back when a 2.4 GHz-only client drops off it weak too, since
  turning 2.4 GHz down would cut that client off.
- CI and release workflows use the Node 24 releases of the GitHub and Docker
  actions, which clears GitHub's Node 20 deprecation warnings. The web UI now
  builds on Node 24 in CI, the release workflow and the standalone Dockerfile.

### Fixed

- Issues on a gateway's built-in Wi-Fi (a UDR, UX or Express) name the gateway, as
  in "Router / wifi0", instead of a bare "wifi0". The loud-power and min-RSSI
  checks also count that gateway as one of the site's APs, so one AP plus a Wi-Fi
  gateway is no longer treated as a single-AP site.
- Wi-Fi events on a gateway's built-in radio link to the gateway as their AP. They
  were stored with no AP, so the gateway was missing from a client's timeline and
  from per-AP disconnect counts. Events already stored are linked on the next
  reconcile pass.

## [0.9.4] — 2026-12-19

### Added

- Home Assistant app options for what used to need files in the app's private
  storage:
  - `mqtt_discovery` publishes the health score, issue counts and active P1/P2
    issues as Home Assistant entities, using the broker Home Assistant already
    has (the Mosquitto broker app), with nothing to type;
  - `alerts` takes a list of Discord, Slack, ntfy or webhook channels, each with
    its URL (masked like a password), an optional token and a minimum severity;
  - `wan_plan_down_mbps` and `wan_plan_up_mbps` arm the WAN saturation and
    bufferbloat detectors.
- The app has an icon on its Home Assistant card and a logo on its Info tab,
  instead of the generic puzzle piece.
- The new logo: the dashboard's favicon, sidebar, first-run and sign-in screens
  show the mark instead of a "UO" badge, and the README opens with the full logo.
- An app changelog, `addon/CHANGELOG.md`, which Home Assistant shows in the
  update dialog, trimmed to the releases since the installed version.

### Changed

- The dashboard's code passes ESLint again: helpers that shared a file with a
  component moved to their own files, and the Changes page expands a
  deep-linked change while rendering instead of in an effect.
- The Home Assistant app installs and updates from a prebuilt image,
  `ghcr.io/bandit/unifioptimizer-{arch}`, instead of building on the Home
  Assistant machine, which took a long time on low-powered hardware. The
  Release workflow builds the amd64 and aarch64 images from the release wheel
  on native runners, pushes them on a version tag, and builds them without
  pushing on every pull request. The pinned source commit and the second
  release commit that set it are gone.
- The documentation treats the Home Assistant app as the way to run
  UnifiOptimizer. The README opens with installing it, with a button that adds
  the repository to Home Assistant, and covers updating, network exposure and
  connecting Claude in app terms. Installing a release wheel with pip is no
  longer documented; Docker and a source checkout move to a "Running outside
  Home Assistant" section. The app's Documentation tab now lists the
  `gateway_ip` option and says the dashboard port is published by default.
  The app's build and release notes move to `docs/HOME_ASSISTANT_APP.md`, and
  `docs/CONTAINER.md` covers Docker only. Wording follows Home Assistant's
  rename of add-ons to apps, including the dashboard's update instructions.
- Home Assistant now stops the app while it takes a backup (`backup: cold`), so
  the SQLite database and its write-ahead log are copied in a consistent state.
  Polling pauses for about a minute, recorded as a gap.

## [0.9.3] — 2026-12-19

### Changed

- The project is now maintained in the Bandit/UnifiOptimizer fork, not
  upstream. The update check reads the fork's latest GitHub release instead of
  PyPI, where `unifioptimizer` is the upstream project's package. The release
  link opens the GitHub release, and the pip self-upgrade downloads that
  release's wheel. A pip install from a release wheel can still self-upgrade.
  The release workflow publishes a GitHub release with the wheel on a `v*` tag
  instead of publishing to PyPI. The README, the add-on page, the container
  guide, the architecture notes and the package metadata all point at the fork (#7).

### Fixed

- A filled-in event message no longer shows a sentence it has no values for:
  disconnects stored before 0.9.2 read "Data Used: ? (up) / ? (down)", and that
  sentence is now left out (#6).
- Cable, mesh-uplink and PoE advice named the port or radio by its MAC-based id
  (`aa:bb:cc:00:00:02:5`). It now names the device and port, or the device and
  band (`Hallway Switch, Port 5`, `Attic AP 5 GHz`) (#6).

## [0.9.2] — 2026-12-18

### Added

- Fix recommendations. An issue with no automatic fix now shows its detector's
  own remediation in the Proposed fix panel (the same text the report uses)
  instead of a generic "remediate manually". Wi-Fi history adds a
  Recommendations card worked out from the history's own numbers: lower the
  transmit power of a radio that leaves roaming clients 10+ dB weaker,
  ping-pong clients grouped by the AP pair they bounce between, band steering
  when many roams drop to 2.4 GHz, and coverage versus device causes for flaky
  clients. None of them suggests minimum RSSI, which disconnects clients rather
  than steering them (#5).
- `scripts/dev.sh` runs the app from a checkout with live reload, for trying a
  change without a release (#5).

### Fixed

- Client events from the v2 system-log showed the controller's raw template
  (`{CLIENT} roamed from {DEVICE_FROM} to {DEVICE_TO}...`) in Recent activity,
  the timeline and client journeys. Messages are now filled in at ingest, and
  events already stored that way are filled in when shown (#5).

### Changed

- `wifi.roam_quality`'s fix guidance names the lever: lower the transmit power
  of the radio clients land on worse, with 802.11k/v and band steering.

## [0.9.1] — 2026-12-18

### Added

- Wi-Fi history: the roam-quality, ping-pong and flaky-client rules replayed
  over every stored event, so the history the first event catch-up backfills is
  judged rather than only stored. It lists each hour in which a rule would have
  fired, per client, with the live detectors' thresholds (overrides included),
  and shows site-wide where roams land (AP and band, and the share that landed
  10+ dB worse), which APs clients move between, and where disconnects happen.
  Analysis only: it opens no issues and sends no alerts. On the Offenders page
  as a third surface, **Wi-Fi history**, and at
  `GET /api/analytics/wifi-history` (#4).

## [0.9.0] — 2026-12-18

The first release from the Bandit fork. The headline: an install that connects
with only an API key now gets client roam, connect and disconnect history on
Network 9+ consoles, where it previously had none.

### Added

- Client events from the Network v2 system-log. Network 9+ removed `stat/event`,
  and `list/event` will not answer a GET, so an API-key-only install had no
  event history and the roam-quality, ping-pong and flaky-client detectors saw
  nothing. Event catch-up now falls back to `v2 system-log/all`, a search the
  console serves to an API key. It is the one POST the collector may send: an
  allowlisted read query, with every other non-GET still refused. The first
  catch-up backfills everything the console retains (about 9 days on a UDR7).
- `wifi.roam_quality` judges a roam by the controller's own before/after signal
  when the event carries it (the system-log records both on every roam), and
  falls back to settled polled RSSI otherwise.
- Home Assistant add-on: a `gateway_ip` option for the DNS and round-trip probe
  target, and the dashboard port is published by default.

### Changed

- The add-on builds from the fork's source at a pinned commit instead of
  installing a wheel from PyPI.
- `events_catchup` reports `unavailable` instead of Healthy when a console
  serves no event log, and the settings page explains the WebSocket and event
  states with tooltips.
- The setup instructions point to Integrations (the plug icon) in the Network
  app's sidebar, where current versions keep API keys.
- The test suite runs in about 35 seconds instead of about 24 minutes, in
  parallel with `pytest-xdist`. Tests no longer render rich tracebacks or write
  log files into the checkout.

### Fixed

- The add-on was dropped from the Home Assistant store because `image` and
  `codenotary` were set to null in its config.
- `wired.bad_cable` reported a cable fault on unplugged ports: a UDR7 reports an
  empty SFP+ cage or an unused port as link down at 10 Mbps, which read as a
  10G or 2.5G port downshifted to 10 Mbps. Ports with no link are skipped.
- `infra.device_down` raised a P1 "gateway probe target is down" on healthy
  sites, by judging the prober's synthetic placeholder gateway, which is never
  polled once the real gateway is found.
- `/api/health` and the web UI stopped answering for about 36 seconds every
  5 minutes on a large store. The `baseline` analysis pass ran its database work
  on the event-loop thread the API server shares, so every request waited for the
  whole pass, and an external health probe with a timeout read the daemon as
  down. Two causes, both fixed:
  - Finding which series have new samples used a `JOIN ... GROUP BY` that stepped
    every row of `samples` (7 s idle, about 36 s live on a 44M-row store). It now
    asks each series for its newest sample through the primary key, which costs
    the same at any retention (0.016 s on the same store).
  - The pass now runs in its own worker process with its own connection, as
    ARCHITECTURE.md section 3 always said heavy analysis should run off the
    loop. A worker thread was tried first and was not enough: the fold is
    pure-Python number work that holds the GIL, so health still took 1.1 to
    1.4 s during every pass. The pass also folds the whole cycle in memory
    first and writes it in one short transaction, so the collector's
    every-minute writes no longer wait behind it either.

## [0.8.2] — 2026-09-23

### Changed

- The package author and add-on maintainer contact is now a GitHub noreply
  address. No code changes.

## [0.8.1] — 2026-09-06

A reliability release. Six failures found by running the daemon against a real
network for a week — not by the test suite — where a large, long-lived store
exposed scheduling and coercion edges that small fixtures never reach. All are
backward compatible.

### Fixed

- The daily detection pass (`detect_daily`) crashed every night with
  `ValueError: 'rogue_bss' is not a valid EntityType`. The rogue-AP scanner stores
  neighbour BSSes as `rogue_bss` inventory rows that are deliberately not an
  `EntityType`; the daily config audit enumerates every entity type and choked
  coercing the first such row. The detector's entity view now skips inventory-only
  rows (and logs any genuinely unknown type) instead of aborting the whole pass.
- The same crash had a second site in the issue-engine reconciliation step that
  only running the real daily pass against a live store surfaced: the
  "Foreign AP broadcasting our SSID" issues are keyed to those `rogue_bss` rows,
  so the parentage-inhibition lookup (`get_entity`) coerced the type and failed
  the pass *after* every detector had already produced findings. An issue
  legitimately references its `rogue_bss` entity, so the lookup now returns the
  row with its raw type (as the collector stores it) rather than excluding it.
- `sle_minutes` and `anomalies` silently stopped running on a busy daemon. Both
  jobs were being dropped by APScheduler's 1-second misfire window whenever a
  detect/correlate pass held the single event loop a few seconds past their fire
  time — on a large store, every run. Jobs now carry a generous misfire grace, so
  a slipped run executes once when the loop frees instead of vanishing.
- `retention_prune` reported `UNKNOWN` in `/api/health` forever: the nightly prune
  ran but never recorded a `poll_runs` row, so health could not tell a prune that
  ran from one that never fired. It now records each run.
- `/api/health` now reports *why* a job is failing (`last_error` / `last_failure_ts`
  from the most recent failed run), and the dashboard's source-health panel shows
  that reason inline. Previously the surface said a job was "failing" but the cause
  was only readable by shelling into the host and querying the database.
- The container image pinned `mcp>=1.2` with no upper bound, so a fresh build
  resolved mcp 2.0 and the `/mcp` mount died at import (`'Server' object has no
  attribute 'list_tools'`, a 503). Pinned to `mcp>=1.2,<2` to match the packaging
  extra until the server is ported to the 2.x API.

## [0.8.0] — 2026-09-06

A safety and correctness release. Every controller-facing and incident-facing
path was audited and hardened; the changes are backward compatible (the CLI, API,
and on-disk layout are unchanged, and the schema upgrades in place on first run).

### Added

- `netadmin doctor --offline` — a store-only health check that never touches the
  controller: it reports whether the database is present and migratable, the schema
  version, whether credentials are configured, the age of the last successful poll
  per collector, and any detected collection gaps, with stable exit codes for
  scripting.
- Incident UI: fix outcomes now render their real state (`applying` / `failed` /
  `unknown` / `applied` / `reverted`) with per-step results; the timeline and
  collector strip show where the collectors had no visibility (so a gap never
  reads as "nothing happened"); a resolved incident shows how long it lasted and
  preserves its whole story including cleared symptoms; the change ledger is
  filterable and its revert control opens a real approval diff.

### Fixed

Controller safety
- Data collection is strictly GET-only; report/event/session reads that used POST
  are GET or reported unavailable, and only the approved, revertible fix writer
  ever issues a non-GET.
- A mutation is never auto-retried: an uncertain outcome (lost response, connection
  reset, unparseable or timing-out reply) is reported as *unknown*, never replayed
  and never mislabeled as failed or applied.
- Authenticated controller requests no longer follow cross-origin redirects, so the
  API key cannot leak to another host; concurrent auth failures honor the
  controller's `Retry-After` cooldown.

Fixes you apply
- One-way actions (PoE power-cycle, min-RSSI removal) are advisory — surfaced as a
  recommendation, never executed — because they cannot be reverted.
- A revert restores only the fields the original change touched, rebuilt from fresh
  live state, and refuses if the device drifted; apply and revert serialize per
  device and re-check eligibility, so concurrent operators cannot clobber each other.
- Verification arms only for confirmed-successful steps; a failed apply is no longer
  recorded as applied.

History you can trust
- An incident keeps its full membership history (append-only, with joined/cleared
  timestamps) while its current severity and symptom counts reflect only what is
  still open — consistently across the dashboard, issue pages, MCP, and the LLM
  dossier.
- Event-based detectors freeze to *unknown* during an event-feed outage instead of
  falsely clearing a real issue; event catch-up and metric backfill track observed
  coverage so a gap is retried rather than silently lost.
- Four wired root-cause rules (port flapping, bad cable, STP loop, broadcast storm)
  that never fired in production now do, because feeder-port topology derived from
  GET inventory reaches the correlation graph.

Accuracy
- Historical SLE minutes attribute to the AP a client was actually on at the time,
  split correctly across roams.
- Metric history uses the real retention clock and aligns retention tiers so each
  interval is counted exactly once.
- First-run setup is serialized, so concurrent requests cannot overwrite
  configuration or disclose the owner's token.

### Changed

- Schema migrations `0010`–`0013` run automatically on first start (incident
  membership history, the event-source coverage ledger, per-AP SLE attribution, and
  event-repair fairness). Upgrades are forward-only and preserve existing data.

[0.9.7]: https://github.com/Bandit/UnifiOptimizer/compare/v0.9.6...v0.9.7
[0.9.6]: https://github.com/Bandit/UnifiOptimizer/compare/v0.9.5...v0.9.6
[0.9.5]: https://github.com/Bandit/UnifiOptimizer/compare/v0.9.4...v0.9.5
[0.9.4]: https://github.com/Bandit/UnifiOptimizer/compare/v0.9.3...v0.9.4
[0.9.3]: https://github.com/Bandit/UnifiOptimizer/compare/111b056...v0.9.3
[0.9.2]: https://github.com/Bandit/UnifiOptimizer/compare/26b796c...111b056
[0.9.1]: https://github.com/Bandit/UnifiOptimizer/compare/95905b2...26b796c
[0.9.0]: https://github.com/Bandit/UnifiOptimizer/compare/37dab8e...95905b2
[0.8.2]: https://github.com/gneitzke/UnifiOptimizer/releases/tag/v0.8.2
[0.8.1]: https://github.com/gneitzke/UnifiOptimizer/releases/tag/v0.8.1
[0.8.0]: https://github.com/gneitzke/UnifiOptimizer/releases/tag/v0.8.0

# Changelog

## 0.9.7

- UnifiOptimizer can sit in Home Assistant's sidebar: turn on **Show in
  sidebar** on the Info tab. The panel is behind your Home Assistant login, so
  actions in it don't ask for `api_token`; the new `trust_ingress` option turns
  that off. Port 8765 still works, and is still where Claude connects.
- A new issue flags a radio that stays up but turns every device away, so
  clients quietly fall back to another radio. It clears as soon as one device
  gets on again.
- The 6 GHz roaming assistant setting is recorded as a dated change, so the
  Changes page can show what happened after you change it.

## 0.9.6

- A redrawn logo, crisp at small sizes and on dark backgrounds. The dashboard's
  sidebar shows the full logo, and the Info tab uses the new one.

## 0.9.5

- The Changes page shows what happened after each change to your network:
  radio power, channel, width and minimum RSSI, Wi-Fi network settings and
  firmware, wherever you made it. Failed connections, disconnects, weak
  connections and roams are compared with the same hours a week earlier, with
  a verdict after a day, three days and a week.
- Failed Wi-Fi connections and failed roams are recorded, with the AP, signal
  and the step that failed (such as an authentication failure). They show in
  the timeline and in each device's history.
- Wi-Fi on a gateway with built-in radios (UDR, UX, Express) is named after the
  gateway, and its events are linked to it.
- The "2.4/5 GHz power imbalance" issue appears only when devices actually
  keep dropping off the 2.4 GHz radio at weak signal.

## 0.9.4

- Updates now download a ready-made image instead of building the app on
  your Home Assistant machine, so an update takes a minute or two rather than
  a long build.
- New options on the Configuration tab:
  - `mqtt_discovery` publishes the health score, issue counts and active P1/P2
    issues as Home Assistant entities, through the Mosquitto broker app.
  - `alerts` sends issues to Discord, Slack, ntfy or a webhook.
  - `wan_plan_down_mbps` and `wan_plan_up_mbps` (under "Show unused optional
    configuration options") turn on the WAN saturation and bufferbloat checks.
- Home Assistant stops the app briefly while it takes a backup, so the
  database is copied cleanly. The dashboard shows a short gap in polling.
- The app has its own icon and logo, and the dashboard uses the new logo.
- The Documentation tab is rewritten and covers every option.

## 0.9.3

- Update checks and release links point at this repository.
- Cable, mesh-uplink and PoE advice names the device and port instead of a
  MAC-based id.
- Disconnect messages no longer show "Data Used: ? (up) / ? (down)".

## 0.9.2

- Issues without an automatic fix show the detector's own advice in the
  Proposed fix panel.
- Wi-Fi history adds a Recommendations card: transmit-power, ping-pong, band
  steering and flaky-client advice worked out from your own history.
- Recent activity shows filled-in event messages instead of raw templates
  such as `{CLIENT} roamed from {DEVICE_FROM}...`.

## 0.9.1

- Wi-Fi history (under Offenders) replays the roam-quality, ping-pong and
  flaky-client rules over all stored events, and shows where clients roam and
  disconnect.

## 0.9.0

- Client roam, connect and disconnect history on Network 9+ consoles with only
  an API key, backfilled with everything the console keeps (about 9 days).
- New `gateway_ip` option for the DNS and round-trip probes. The dashboard
  port is published by default.
- Fixed false cable-fault reports on unused ports, a false "gateway probe
  target is down" P1, and the dashboard pausing for about half a minute every
  five minutes on large databases.
- The app appears in the store again (it had dropped out over a manifest
  error).

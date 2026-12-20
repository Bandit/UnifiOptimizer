# UnifiOptimizer

Keeps the history your UniFi controller throws away and turns it into tracked,
root-caused issues. It polls your controller read-only every 60 seconds, notices
when something starts misbehaving, rules out the obvious false alarms, and
proposes fixes you approve and can revert.

## Getting started

1. Optionally set `gateway_ip` on the **Configuration** tab (see the options
   below), then **Start** the app.
2. Turn on **Show in sidebar** on the **Info** tab and open **UnifiOptimizer**
   from the sidebar, or open `http://<home-assistant>:8765/`.
3. On the first-run screen, enter your UniFi console's address (or let it scan
   your network) and paste an API key.

To create the API key, sign in to your console and go to **Settings → Control
Plane → Integrations → Create API Key**. Create it while signed in as a full
admin: a read-only admin's key cannot see the stats UnifiOptimizer needs. Older
and self-hosted controllers use an admin account instead; the first-run screen
tells you which your console needs.

It then backfills whatever the controller still holds and starts polling. Issues
appear once the detectors have enough history to judge.

## Options

| Option | Default | What it does |
| --- | --- | --- |
| `log_level` | `info` | How much the app writes to its log. |
| `gateway_ip` | empty | Your router's LAN address, for example `192.168.1.1`. The DNS and round-trip probes measure against it, and they stay idle until it is set. |
| `api_token` | empty | Allows fixes to be applied and reverted from the dashboard. Without it, anything that would change your network is refused and everything else still works. |
| `mcp_token` | empty | Turns on the read-only Claude endpoint at `/mcp`. Separate from `api_token`; without it `/mcp` answers 404. |
| `controller_host` | empty | Controller URL, for example `https://192.168.1.1`. Skips the first-run screen. |
| `controller_api_key` | empty | Controller API key, used with `controller_host`. |
| `wan_plan_down_mbps` | unset | Your internet plan's download speed in Mbps. Turns on the WAN saturation and bufferbloat detectors, which abstain without it. |
| `wan_plan_up_mbps` | unset | Your plan's upload speed in Mbps. |
| `mqtt_discovery` | off | Publishes Home Assistant entities over MQTT (see below). |
| `trust_ingress` | on | Actions in the sidebar panel don't ask for `api_token`, because Home Assistant has already checked who you are. Off: the panel asks, like the port. |
| `alerts` | none | Webhook channels for Discord, Slack, ntfy or anything else (see below). |

Leaving the two controller options empty is the normal path: the first-run
screen saves the credential for you. Set them only if you would rather keep the
credential in the app's configuration. The two plan speeds are listed under
**Show unused optional configuration options**. Restart the app after changing
any option.

Use a long random string for each token, for example the output of
`openssl rand -base64 32`.

## Network access

The dashboard is published on port 8765 of your Home Assistant host. Home
Assistant publishes app ports on every interface and has no loopback-only
option, and reading the dashboard needs no login, so anyone on your LAN can see
your network inventory. Changes to your network still need `api_token`, and
`/mcp` still needs `mcp_token`.

To use a different port, or to stop publishing it, change or clear `8765/tcp`
under **Network** on the **Configuration** tab.

### The sidebar panel

The panel is served through Home Assistant (Ingress), behind your Home Assistant
login, so it works even with the port cleared. Because Home Assistant has
already checked who you are, actions in the panel don't ask for `api_token`.
Set `trust_ingress` to off if you want the panel to ask for it too. The Claude
endpoint (`/mcp`) isn't served through the panel; clients connect to the port.

## Home Assistant entities

Turn on `mqtt_discovery` and restart the app. A **UnifiOptimizer** device
appears in the MQTT integration with:

- a network health score sensor;
- open issue counts by severity;
- a binary sensor for each active P1 or P2 issue, which clears when the issue
  resolves.

Use them in automations, for example to notify your phone when a critical issue
opens. The app uses the broker Home Assistant already knows about, so install
the **Mosquitto broker** app and set up the MQTT integration first; there is no
host or password to enter here. If no broker is found, the app logs a warning
and carries on without entities.

## Webhook alerts

Each entry under `alerts` is one channel:

| Field | What it is |
| --- | --- |
| `name` | Lowercase letters, digits and underscores, unique per channel, for example `discord_ops`. |
| `type` | `discord`, `slack`, `ntfy` or `webhook` (a generic JSON POST). |
| `url` | The webhook URL. Treat it like a password: anyone with it can post to your channel. |
| `token` | Optional bearer token, for ntfy access tokens or an authenticated webhook. |
| `min_severity` | `p1`, `p2` (default) or `p3`: the least severe issue that triggers a message. |

In YAML mode it looks like this:

```yaml
alerts:
  - name: discord_ops
    type: discord
    url: https://discord.com/api/webhooks/...
    min_severity: p2
```

A channel sends one message when an issue is confirmed and one when it clears,
not one per re-fire. Each channel's delivery count and last error are at
`http://<home-assistant>:8765/api/health`.

## Connecting Claude

Set `mcp_token`, restart the app, then in Claude Code:

```bash
claude mcp add --transport http unifioptimizer http://<home-assistant>:8765/mcp \
  --header "Authorization: Bearer <mcp_token>"
```

Claude Desktop and other clients are covered in the repository's
`docs/MCP_REMOTE.md`. The endpoint only reads history; it cannot change your
network or talk to your controller.

## Updates and backups

When a new release is published, Home Assistant offers it under **Settings →
Updates** and on this page, with what changed since your version. An update
downloads a ready-made image for your machine, so it takes a minute or two;
nothing is built on your Home Assistant hardware. The dashboard also shows a
banner when a newer release exists.

Everything the app stores lives in its private data folder: the history
database, the controller credential, its settings and its logs. Updates keep it,
and Home Assistant backups include it. The app stops while a backup is taken, for
about a minute, so the database is copied in a consistent state; the dashboard
shows that minute as a gap. Uninstalling the app deletes it.

## Safety

The app talks to your controller with GETs and a small set of documented read
queries. Nothing on your network changes unless you click Apply on a proposed
fix, and that is refused until you set `api_token`. Every configuration change
records its before-state and reverts in one click.

Source, issues and changelog: <https://github.com/Bandit/UnifiOptimizer>

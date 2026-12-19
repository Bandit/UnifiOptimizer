# UnifiOptimizer

Keeps the history your UniFi controller throws away and turns it into tracked,
root-caused issues. It polls your controller read-only every 60 seconds, notices
when something starts misbehaving, rules out the obvious false alarms, and
proposes fixes you approve and can revert.

## Getting started

1. Optionally set `gateway_ip` on the **Configuration** tab (see the options
   below), then **Start** the app.
2. Open `http://<home-assistant>:8765/`.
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

Leaving the two controller options empty is the normal path: the first-run
screen saves the credential for you. Set them only if you would rather keep the
credential in the app's configuration. Restart the app after changing any option.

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

There is no sidebar panel yet. The dashboard requests absolute `/api` and `/ws`
paths, which miss under Home Assistant's ingress proxy path, so enabling ingress
today would show a blank page.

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
Updates** and on this page. The dashboard also shows a banner when a newer
release exists.

Everything the app stores lives in its private data folder: the history
database, the controller credential, its settings and its logs. Updates keep it,
and Home Assistant backups include it. Uninstalling the app deletes it.

## Not yet available as options

MQTT discovery (Home Assistant entities for health and open issues), webhook
alerts (Discord, Slack, ntfy), and the WAN plan rate used by the saturation and
bufferbloat detectors are configured in files in the app's data folder, which
the app does not expose yet.

## Safety

The app talks to your controller with GETs and a small set of documented read
queries. Nothing on your network changes unless you click Apply on a proposed
fix, and that is refused until you set `api_token`. Every configuration change
records its before-state and reverts in one click.

Source, issues and changelog: <https://github.com/Bandit/UnifiOptimizer>

# The Home Assistant app

How the app in `addon/` is put together, built and released. For installing and
using it, see the [README](../README.md#install-in-home-assistant) and
[`addon/DOCS.md`](../addon/DOCS.md), which Home Assistant shows on the app's
Documentation tab.

Home Assistant renamed add-ons to apps in 2026.2. The Supervisor's file formats
did not change, so the folder is still `addon/` and the repository manifest is
still `repository.yaml`.

---

## Files

| File | What it is |
| --- | --- |
| `repository.yaml` (repo root) | Makes the GitHub URL usable as an app repository. |
| `addon/config.yaml` | The app manifest: name, version, architectures, the published port, and the options and their schema. |
| `addon/build.yaml` | The base image for each architecture. |
| `addon/Dockerfile` | Builds the package from this repository at a pinned commit. |
| `addon/run.sh` | Entrypoint: turns the options into environment variables and starts the daemon. |
| `netadmin/addon_options.py` | Translates the structured options (alert channels, plan speeds, the MQTT switch) for `run.sh`. Part of the package, so it ships with the pinned commit. |
| `addon/DOCS.md` | The Documentation tab. |
| `addon/icon.png`, `addon/logo.png` | The square image on the app's card and the wide one on its Info tab. Rendered from `icon.svg` and `logo.svg` beside them; the render command is in each SVG. |

## How it is built

`addon/Dockerfile` builds the package from this repository at one pinned commit
(`UNIFIOPTIMIZER_COMMIT`), because the Home Assistant builder only hands the
build the `addon/` directory. It fetches that commit with git and fails unless
HEAD is exactly it, builds the dashboard and the wheel in throwaway stages, and
installs only the wheel plus its `[mcp]` extra, so neither Node nor git nor the
source tree reaches the image. The wheel's version, `addon/config.yaml`'s
`version`, and `pyproject.toml`'s `version` are held equal by
`tests/netadmin/test_container_packaging.py`.

`addon/build.yaml` maps each architecture to a Home Assistant Python base image.
Those are Alpine, so every wheel has to be musllinux. All eleven runtime
dependencies publish musllinux wheels for x86_64 and aarch64, including the
compiled ones (`pydantic-core`, `uvloop`, `httptools`, `watchfiles`), and the
`--only-binary=:all:` flag in the Dockerfile makes a missing wheel fail the
build loudly instead of starting a source compile the image has no toolchain
for. Re-run a real build before bumping a base image tag.

`addon/run.sh` reads `/data/options.json` through bashio and execs the daemon.
It reads every option behind a `bashio::config.has_value` guard so that an unset
option, or a Supervisor API that is briefly unreachable, falls back to the
default instead of killing the app at startup. It also sets
`NETADMIN_INSTALL_METHOD=addon`, so the dashboard's update banner points at
Home Assistant instead of a host command.

The options never touch a file. Every one becomes an environment variable that
`netadmin.config.Settings` already reads, which outranks `/data/secrets.env` and
`/data/config.yaml`:

| Option | Variable |
| --- | --- |
| `log_level` | `LOG_LEVEL` |
| `api_token`, `mcp_token` | `NETADMIN_API_TOKEN`, `NETADMIN_MCP_TOKEN` |
| `controller_host`, `controller_api_key` | `UNIFI_HOST`, `UNIFI_API_KEY` |
| `gateway_ip` | `PROBE__GATEWAY_IP` |
| `wan_plan_down_mbps`, `wan_plan_up_mbps` | `WAN_PLAN_DOWN_MBPS`, `WAN_PLAN_UP_MBPS` |
| `mqtt_discovery` | `HA__ENABLED`, plus `HA_MQTT_HOST`/`_PORT`/`_USERNAME`/`_PASSWORD` from the Supervisor's MQTT service |
| `alerts` | `ALERTS__ENABLED`, `ALERTS__CHANNELS` (JSON, no URLs) and one `ALERT_URLS__<NAME>` (and `ALERT_TOKENS__<NAME>`) per channel |

The first five are read in `run.sh` through bashio. The structured ones are
translated by `python3 -m netadmin.addon_options /data/options.json`, which
prints shell-quoted `export` lines that `run.sh` evaluates; that module is unit
tested, where shell is not. `config.yaml` declares `services: [mqtt:want]`, so
the Supervisor lends the broker's details without requiring a broker to be
installed.

Because the module lives in the package, a `run.sh` that calls it needs a pinned
commit that contains it: change the two together in one release.

## Backups

`config.yaml` sets `backup: cold`, so Home Assistant stops the app while it takes
a backup. The SQLite store is in WAL mode and written every few seconds, and a
hot copy of `/data` could catch the database and its write-ahead log at different
moments. The cost is about a minute of polling, recorded as a gap.

## Releasing

Home Assistant offers an update when `version` in `addon/config.yaml` changes, so
a release is what users see. A commit cannot name itself, which is why the pin
lands in a second commit:

1. On the release branch, bump the version everywhere it appears
   (`pyproject.toml`, `Dockerfile.netadmin`, `addon/Dockerfile`,
   `addon/config.yaml`) and add the `CHANGELOG.md` section. The packaging tests
   fail if any of them disagree.
2. Merge it once CI passes. That merge commit is the release commit.
3. On `main`, set `UNIFIOPTIMIZER_COMMIT` in `addon/Dockerfile` to the release
   commit's full SHA and push.
4. Tag the release commit and push the tag:
   `git tag -a vX.Y.Z <release-commit> -m X.Y.Z && git push origin vX.Y.Z`.
   The Release workflow builds the GitHub release with that version's changelog
   section as its notes, and the dashboard's update check reads it.

A change merged between releases reaches an installed app only through
**Rebuild** on the app's page, because the version, and so the update prompt,
has not moved.

## Why the port is published

`config.yaml` maps `8765/tcp` to host port 8765, so the dashboard is reachable
as soon as the app starts. Home Assistant publishes a mapped app port on every
interface and offers no loopback-only option, and GET reads are open by design
once configured, so the whole inventory is readable from the LAN. State-changing
routes fail closed without `api_token`, and `/mcp` answers 404 without
`mcp_token`. A user who does not want the port can clear it under Network on the
Configuration tab.

## Why no ingress

Ingress would be the better answer, and it does not work yet. Home Assistant
serves an app under `/api/hassio_ingress/<token>/` and strips that prefix
before proxying. The dashboard is a Vite SPA built with the default base of `/`,
and its API client requests absolute `/api/...` and `/ws` paths
(`web/src/api/client.ts`, `web/src/api/useWebSocket.ts`). Under an ingress prefix
the browser resolves those against the Home Assistant root instead of the
app, so assets, API calls, and the WebSocket all miss.

Fixing it is a frontend change, not an app change: the SPA needs a runtime
base path, `vite.config.ts` needs a matching `base`, and the API client and
WebSocket URL builder need to prepend it. Until that lands, the port is the
honest surface, and `ingress: false` is a statement of fact rather than a
default nobody revisited.

## Testing the image locally

The Home Assistant builder normally supplies `BUILD_FROM`. To build it by hand,
pass one from `addon/build.yaml`:

```bash
docker build -t unifioptimizer-addon:test \
  --build-arg BUILD_FROM=ghcr.io/home-assistant/amd64-base-python:3.12-alpine3.19 \
  addon/
```

Running it outside Home Assistant works, with bashio logging one error about not
reaching the Supervisor API before falling back to defaults:

```bash
mkdir -p /tmp/addon-data
echo '{"log_level":"info"}' > /tmp/addon-data/options.json
docker run --rm -v /tmp/addon-data:/data -p 127.0.0.1:8765:8765 unifioptimizer-addon:test
```

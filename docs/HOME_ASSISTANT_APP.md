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
| `addon/config.yaml` | The app manifest: name, version, the prebuilt image, architectures, the published port, and the options and their schema. |
| `addon/build.yaml` | The base image for each architecture. |
| `addon/Dockerfile` | Installs the release wheel into that base. Built in CI, not by Home Assistant. |
| `.github/workflows/release.yml` | Builds the wheel and both images; on a tag, pushes the images to ghcr.io and publishes the GitHub release. |
| `addon/run.sh` | Entrypoint: turns the options into environment variables and starts the daemon. |
| `netadmin/addon_options.py` | Translates the structured options (alert channels, plan speeds, the MQTT switch) for `run.sh`. Part of the package, so it ships in the wheel. |
| `addon/DOCS.md` | The Documentation tab. |
| `addon/CHANGELOG.md` | The changelog Home Assistant shows in the update dialog. |
| `addon/icon.png`, `addon/logo.png` | The square image on the app's card and the wide one on its Info tab. `tools/render_app_images.sh` renders the icon from `docs/img/logo-source.png` and copies the logo from `docs/img/Unifi-Optimizer-Logo@2x.png`, the 2x export of `Unifi-Optimizer-Logo.svg`; change those and re-run the script rather than editing the PNGs here. The web UI's sidebar shows the same logo from a copy, `web/src/assets/logo-full.svg`. |

## How it is built

Home Assistant does not build the app. `addon/config.yaml` names an `image`,
`ghcr.io/bandit/unifioptimizer-{arch}`, so the Supervisor pulls the image for
its architecture, tagged with `version`, the way it does for most published
apps. Building on the Home Assistant machine used to take a long time on
Raspberry Pi-class hardware; a pull takes a minute or two.

The Release workflow makes those images. Its `build` job builds the dashboard
and the wheel once, the same wheel the GitHub release ships. Its `image` job
then builds `addon/Dockerfile` for amd64 and aarch64, each on a native runner,
with `addon/` plus that wheel as the context. The Dockerfile installs only the
wheel and its `[mcp]` extra, so neither Node nor git nor the source tree is in
the image. Before pushing, the job runs the image to check it carries the
expected version and the modules `run.sh` needs. The wheel's version,
`addon/config.yaml`'s `version`, and `pyproject.toml`'s `version` are held equal
by `tests/netadmin/test_container_packaging.py`, and the workflow refuses a tag
that does not match them.

On a pull request the workflow builds both images without pushing anything, so
a change that breaks the image fails the PR instead of a release.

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

`run.sh` and the module ship in the same image, built from the same commit, so
they always change together.

## Backups

`config.yaml` sets `backup: cold`, so Home Assistant stops the app while it takes
a backup. The SQLite store is in WAL mode and written every few seconds, and a
hot copy of `/data` could catch the database and its write-ahead log at different
moments. The cost is about a minute of polling, recorded as a gap.

## Releasing

Home Assistant offers an update as soon as `version` in `addon/config.yaml`
changes on `main`, so a release is what users see:

1. On the release branch, bump the version everywhere it appears
   (`pyproject.toml`, `Dockerfile.netadmin`, `addon/Dockerfile`,
   `addon/config.yaml`). Add the version's section to `CHANGELOG.md`, and a
   short, user-facing one to `addon/CHANGELOG.md` under a bare `## X.Y.Z`
   heading. The packaging tests fail if any of these disagree or the app entry
   is missing.
2. Merge it once CI passes. That merge commit is the release commit.
3. Tag it straight away and push the tag:
   `git tag -a vX.Y.Z <release-commit> -m X.Y.Z && git push origin vX.Y.Z`.
   The Release workflow builds and pushes both images, checks they can be pulled
   without credentials, then publishes the GitHub release with the wheel and the
   version's `CHANGELOG.md` section as its notes.

Between steps 2 and 3, and until the images are up, Home Assistant can already
see the new version without its image, and an update tried in that window
fails to pull. The Supervisor refreshes the store every three hours, so tag
promptly and the window rarely matters. If the image job fails, fix it and
re-run the job; until then the update keeps failing.

The ghcr.io packages must be public. A package GitHub creates on the first push
may start private, and the workflow's anonymous pull check then fails with
instructions: make it public under the profile's **Packages** tab and re-run the
job. That is needed once per architecture.

Home Assistant shows `addon/CHANGELOG.md` in the update dialog. When it finds a
`# <version>` heading for both the installed and the offered version, it shows
only the entries in between, so keep the headings bare and the newest on top.

A change merged between releases does not reach an installed app at all: the
image is only rebuilt for a release.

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

Build the wheel, copy it into `addon/` (ignored by git), and pass a base from
`addon/build.yaml`:

```bash
python tools/build_web.py && python -m build --wheel
cp dist/unifioptimizer-*.whl addon/
docker build -t unifioptimizer-app:test \
  --build-arg BUILD_FROM=ghcr.io/home-assistant/amd64-base-python:3.12-alpine3.19 \
  addon/
```

Running it outside Home Assistant works, with bashio logging one error about not
reaching the Supervisor API before falling back to defaults:

```bash
mkdir -p /tmp/app-data
echo '{"log_level":"info"}' > /tmp/app-data/options.json
docker run --rm -v /tmp/app-data:/data -p 127.0.0.1:8765:8765 unifioptimizer-app:test
```

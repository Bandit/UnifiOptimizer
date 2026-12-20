"""The container install paths: docker-compose.yml and the Home Assistant add-on.

These files are shipped as install surface but nothing imports them, so a typo
or a well-meaning "simplification" would otherwise only be caught by a user.
Every assertion here stands for a property that was verified against a real
build and run (docs/CONTAINER.md), and that silently breaks a deployment if it
regresses:

* the API is unauthenticated for reads, so a published port that is not pinned
  to loopback hands the network inventory to the whole LAN,
* the SQLite store and ``secrets.env`` must land on a mount, or an image rebuild
  discards a user's entire history,
* ``NETADMIN_DATA_DIR`` must be pinned, or a working-directory change silently
  relocates the database,
* the add-on installs one exact published wheel, so three version strings in
  three files have to agree.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = REPO_ROOT / "docker-compose.yml"
DAEMON_DOCKERFILE = REPO_ROOT / "Dockerfile.netadmin"
ADDON_DIR = REPO_ROOT / "addon"
ADDON_CONFIG = ADDON_DIR / "config.yaml"
ADDON_BUILD = ADDON_DIR / "build.yaml"
ADDON_DOCKERFILE = ADDON_DIR / "Dockerfile"
ADDON_RUN = ADDON_DIR / "run.sh"
REPOSITORY_YAML = REPO_ROOT / "repository.yaml"

DATA_MOUNTPOINT = "/app/data"
DAEMON_PORT = 8765


def _load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


@pytest.fixture(scope="module")
def compose() -> dict:
    return _load_yaml(COMPOSE_FILE)


@pytest.fixture(scope="module")
def service(compose: dict) -> dict:
    services = compose["services"]
    assert len(services) == 1, "one daemon process, one service (ARCHITECTURE.md 2)"
    return next(iter(services.values()))


@pytest.fixture(scope="module")
def addon() -> dict:
    return _load_yaml(ADDON_CONFIG)


# --------------------------------------------------------------------------
# docker-compose.yml
# --------------------------------------------------------------------------


def test_compose_file_exists_and_parses(compose):
    assert isinstance(compose, dict)
    assert "services" in compose


def test_compose_builds_the_existing_daemon_dockerfile(service):
    """It reuses Dockerfile.netadmin rather than forking a second image."""
    build = service["build"]
    assert build["dockerfile"] == "Dockerfile.netadmin"
    assert (REPO_ROOT / build["dockerfile"]).is_file()


def test_compose_publishes_only_to_loopback(service):
    """Reads are unauthenticated; a bare "8765:8765" would expose the LAN.

    Verified live: with this mapping the daemon answers on 127.0.0.1 and the
    host's LAN address refuses the connection.
    """
    ports = service["ports"]
    assert ports, "the daemon has to be reachable somehow"
    for entry in ports:
        assert isinstance(entry, str), "long-form port syntax hides the host_ip check"
        host_ip = entry.rsplit(":", 2)[0]
        assert host_ip in ("127.0.0.1", "localhost"), (
            f"port mapping {entry!r} does not pin the host interface to loopback; "
            "the API is unauthenticated for reads and must never default to the LAN"
        )
        assert entry.endswith(f":{DAEMON_PORT}")


def test_compose_persists_data_on_a_volume(compose, service):
    """secrets.env, config.yaml and the SQLite store outlive the container."""
    mounts = service["volumes"]
    targets = [entry.split(":")[1] for entry in mounts]
    assert DATA_MOUNTPOINT in targets, f"nothing mounted at {DATA_MOUNTPOINT}"

    source = next(e.split(":")[0] for e in mounts if e.split(":")[1] == DATA_MOUNTPOINT)
    if not source.startswith((".", "/", "~")):
        assert source in (
            compose.get("volumes") or {}
        ), f"named volume {source!r} is used but never declared under top-level `volumes:`"


def test_compose_pins_the_data_dir_to_the_mount(service):
    """NETADMIN_DATA_DIR must point at the mount, not merely default to it."""
    assert service["environment"]["NETADMIN_DATA_DIR"] == DATA_MOUNTPOINT


def test_compose_restarts_and_healthchecks(service):
    assert service["restart"] in ("unless-stopped", "always")
    probe = " ".join(service["healthcheck"]["test"])
    assert "/api/health" in probe
    # python:3.12-slim carries no curl or wget; the probe has to use the interpreter.
    assert "python" in probe


def test_compose_bakes_in_no_secrets(service):
    """Credentials belong in the volume or the process env, never in a tracked file."""
    rendered = json.dumps(service).lower()
    for marker in ("unifi_password", "unifi_api_key", "unifi_username"):
        assert marker not in rendered, f"{marker} must not appear in a tracked compose file"


def test_compose_has_a_commented_mcp_token_passthrough():
    """NETADMIN_MCP_TOKEN is a separate credential from NETADMIN_API_TOKEN
    (Gitea #29/#30) and needs the same opt-in passthrough the API token has,
    or a Compose user has no way to configure the remote MCP mount."""
    text = COMPOSE_FILE.read_text(encoding="utf-8")
    assert "# NETADMIN_MCP_TOKEN: ${NETADMIN_MCP_TOKEN:-}" in text
    assert (
        "NETADMIN_API_TOKEN" in text
    ), "the API token passthrough this mirrors must still be present"


# --------------------------------------------------------------------------
# Dockerfile.netadmin
# --------------------------------------------------------------------------


def test_daemon_dockerfile_installs_the_mcp_extra():
    """Both container paths ship the optional MCP SDK (docs/MCP_SERVER.md) so
    /mcp works without a rebuild once NETADMIN_MCP_TOKEN is set. It must stay
    an extra, never inflate the pinned 11-dependency core list elsewhere. The
    ``<2`` upper bound is load-bearing: mcp 2.0 dropped the low-level
    ``Server.list_tools()`` API the server registers, so an unbounded install
    resolves 2.0 on a fresh build and /mcp 503s at import."""
    text = DAEMON_DOCKERFILE.read_text(encoding="utf-8")
    assert '"mcp>=1.2,<2"' in text


# --------------------------------------------------------------------------
# Home Assistant add-on
# --------------------------------------------------------------------------


def test_addon_skeleton_is_complete():
    for path in (
        ADDON_CONFIG,
        ADDON_BUILD,
        ADDON_DOCKERFILE,
        ADDON_RUN,
        ADDON_DIR / "DOCS.md",
        ADDON_DIR / "CHANGELOG.md",
    ):
        assert path.is_file(), f"missing add-on file: {path.relative_to(REPO_ROOT)}"


def _png_size(path):
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a PNG"
    return int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")


def test_addon_has_a_card_icon_and_a_logo():
    """Without icon.png the app card shows a generic puzzle piece. The icon
    must be square; the logo is the wide image on the Info tab."""
    width, height = _png_size(ADDON_DIR / "icon.png")
    assert width == height >= 128
    width, height = _png_size(ADDON_DIR / "logo.png")
    assert width > height
    # Both are rendered from sources in the repo by a script, so they can be
    # re-made.
    assert (REPO_ROOT / "docs" / "img" / "logo-source.png").is_file()
    assert (REPO_ROOT / "docs" / "img" / "Unifi-Optimizer-Logo.svg").is_file()
    exported = REPO_ROOT / "docs" / "img" / "Unifi-Optimizer-Logo@2x.png"
    assert (
        ADDON_DIR / "logo.png"
    ).read_bytes() == exported.read_bytes(), (
        "addon/logo.png is not the current 2x export; run tools/render_app_images.sh"
    )
    script = REPO_ROOT / "tools" / "render_app_images.sh"
    assert script.stat().st_mode & 0o111, "render_app_images.sh must be executable"


def test_web_sidebar_logo_is_the_current_design():
    """The sidebar shows the full logo from a copy inside web/ (the web build's
    context); it must not drift from the design in docs/img."""
    design = REPO_ROOT / "docs" / "img" / "Unifi-Optimizer-Logo.svg"
    copy = REPO_ROOT / "web" / "src" / "assets" / "logo-full.svg"
    assert (
        copy.read_bytes() == design.read_bytes()
    ), "web/src/assets/logo-full.svg is out of date; copy docs/img/Unifi-Optimizer-Logo.svg"


def test_addon_repository_manifest_present():
    """Without repository.yaml at the root the GitHub URL is not an add-on repo."""
    repo = _load_yaml(REPOSITORY_YAML)
    assert repo["name"]
    assert repo["url"].endswith("UnifiOptimizer")


def test_addon_config_has_required_supervisor_keys(addon):
    for key in ("name", "version", "slug", "description", "arch", "startup", "boot"):
        assert addon.get(key), f"add-on config.yaml is missing {key!r}"
    assert addon["slug"] == "unifioptimizer"


def test_addon_publishes_the_dashboard_port_by_default(addon):
    """The port is mapped to the same host port by default so the dashboard is
    reachable without a manual mapping. Home Assistant publishes it on every
    interface and reads are unauthenticated, so the port description has to
    keep saying so."""
    ports = addon["ports"]
    assert ports[f"{DAEMON_PORT}/tcp"] == DAEMON_PORT
    description = addon["ports_description"][f"{DAEMON_PORT}/tcp"]
    assert "unauthenticated" in description


def test_addon_serves_the_dashboard_in_the_sidebar_through_ingress(addon):
    """Ingress puts the dashboard in Home Assistant's sidebar. It works because
    the daemon writes the Ingress prefix into the page as <base href> and the
    web app builds every URL from it; the build must keep its asset URLs
    relative for that, and the port Ingress proxies to is the daemon's."""
    assert addon["ingress"] is True
    assert addon["ingress_port"] == DAEMON_PORT
    assert addon["panel_title"] == "UnifiOptimizer"
    assert addon["panel_icon"].startswith("mdi:")
    vite = (REPO_ROOT / "web" / "vite.config.ts").read_text(encoding="utf-8")
    assert "base: command === 'build' ? './' : '/'" in vite


def test_addon_trusts_only_the_supervisors_ingress_proxy(addon):
    """run.sh names the Supervisor's fixed hassio-network address as the one
    peer whose Ingress requests count as authenticated, unless trust_ingress is
    off. The option ships on, and is in the schema."""
    run = ADDON_RUN.read_text(encoding="utf-8")
    assert "bashio::config.false 'trust_ingress'" in run
    assert "export NETADMIN_INGRESS_PEER=172.30.32.2" in run
    assert addon["options"]["trust_ingress"] is True
    assert addon["schema"]["trust_ingress"] == "bool"


def test_addon_uses_the_supervisor_data_dir(addon):
    """/data is provided and preserved by the Supervisor, so no extra maps."""
    assert addon.get("map") in (None, [], {})
    run = ADDON_RUN.read_text(encoding="utf-8")
    assert "NETADMIN_DATA_DIR=/data" in run
    assert "DB_PATH=/data/" in run


def test_addon_run_script_is_executable_and_execs_the_daemon():
    assert ADDON_RUN.stat().st_mode & 0o111, "run.sh must be executable"
    run = ADDON_RUN.read_text(encoding="utf-8")
    assert run.startswith("#!/usr/bin/with-contenv bashio")
    assert "exec netadmin daemon" in run


def test_addon_reads_every_option_behind_a_has_value_guard():
    """`set -e` plus a bare `bashio::config` call kills the add-on when the
    Supervisor API blips. Each option read has to sit behind a has_value guard,
    whose non-zero return inside an `if` is exempt from `set -e`."""
    run = ADDON_RUN.read_text(encoding="utf-8")
    guarded = run.count("bashio::config.has_value")
    reads = run.count("$(bashio::config '")
    assert guarded >= reads, "an option is read without a has_value guard"


def test_addon_config_has_mcp_token_option(addon):
    """mcp_token is a SEPARATE credential from api_token (Gitea #29/#30) --
    without it the add-on has no way to configure the remote MCP mount."""
    assert addon["options"]["mcp_token"] == ""
    assert addon["schema"]["mcp_token"] == "password?"


def test_addon_run_maps_mcp_token_behind_a_has_value_guard():
    run = ADDON_RUN.read_text(encoding="utf-8")
    assert "bashio::config.has_value 'mcp_token'" in run
    assert "NETADMIN_MCP_TOKEN" in run
    assert "export NETADMIN_MCP_TOKEN" in run


def test_addon_config_has_gateway_ip_option(addon):
    """gateway_ip feeds the DNS/RTT probes; empty keeps auto-discovery, and the
    schema otherwise only accepts a dotted IPv4 address (dnspython needs an IP
    resolver)."""
    assert addon["options"]["gateway_ip"] == ""
    schema = addon["schema"]["gateway_ip"]
    assert schema.startswith("match(") and schema.endswith(")?")
    pattern = re.compile(schema[len("match(") : -len(")?")])
    assert pattern.fullmatch("198.51.100.1")
    # The shipped default is "", and Supervisor validates it against this
    # pattern too: rejecting it would make the add-on's own defaults invalid.
    assert pattern.fullmatch(addon["options"]["gateway_ip"])
    for bad in ("router.local", "198.51.100", "198.51.100.1/24"):
        assert not pattern.fullmatch(bad), bad


def test_addon_run_maps_gateway_ip_behind_a_has_value_guard():
    run = ADDON_RUN.read_text(encoding="utf-8")
    assert "bashio::config.has_value 'gateway_ip'" in run
    assert "export PROBE__GATEWAY_IP" in run


def test_probe_gateway_ip_env_reaches_settings(monkeypatch):
    """run.sh's PROBE__GATEWAY_IP must land on Settings.probe.gateway_ip, or the
    add-on option silently does nothing."""
    from netadmin.config import Settings

    monkeypatch.setenv("PROBE__GATEWAY_IP", "198.51.100.1")
    assert Settings(_env_file=None).probe.gateway_ip == "198.51.100.1"


def test_addon_pulls_a_prebuilt_image_instead_of_building(addon):
    """With `image` set the Supervisor pulls instead of building on the Home
    Assistant machine. It must be a per-arch template on ghcr.io (the Release
    workflow pushes one image per arch, tagged with the version), never null:
    a null `image` drops the app from the store."""
    image = addon["image"]
    assert isinstance(image, str)
    assert image.startswith("ghcr.io/") and image.endswith("-{arch}")
    # Registry paths must be lowercase, or the pull fails.
    assert image == image.lower()


def test_addon_dockerfile_installs_the_release_wheel():
    """The image installs the release wheel (dashboard already bundled), built
    once by the workflow, instead of fetching and building the source."""
    text = ADDON_DOCKERFILE.read_text(encoding="utf-8")
    assert "ARG BUILD_FROM" in text and "FROM ${BUILD_FROM}" in text
    assert len(re.findall(r"^FROM ", text, re.M)) == 1, "one stage: nothing is built in the image"
    assert "COPY unifioptimizer-*.whl /tmp/wheels/" in text
    # Exactly this version's wheel, checked for the dashboard, with [mcp] so
    # /mcp works out of the box (docs/MCP_SERVER.md).
    assert 'wheel="/tmp/wheels/unifioptimizer-${NETADMIN_VERSION}-py3-none-any.whl"' in text
    assert '"netadmin/_webui/index.html" in names' in text
    assert '"${wheel}[mcp]"' in text
    # On musl a missing wheel would otherwise start a source build in an image
    # with no toolchain. Fail the build instead.
    assert "--only-binary=:all:" in text
    assert "NETADMIN_DATA_DIR=/data" in text
    for tool in ("npm", "git ", "apk add", "UNIFIOPTIMIZER_COMMIT"):
        assert tool not in text.split("ARG BUILD_FROM", 1)[1], tool


def test_release_workflow_builds_and_publishes_the_app_image():
    """The image the manifest names has to come from somewhere: the Release
    workflow builds every declared arch, pushes only on a tag, and holds the
    GitHub release back until the images are up."""
    workflow = _load_yaml(REPO_ROOT / ".github" / "workflows" / "release.yml")
    # PyYAML reads the bare `on:` key as True.
    triggers = workflow.get("on", workflow.get(True))
    assert "pull_request" in triggers and triggers["push"]["tags"] == ["v*"]
    jobs = workflow["jobs"]
    image = jobs["image"]
    assert image["needs"] == "build"
    assert image["permissions"]["packages"] == "write"
    archs = {entry["arch"] for entry in image["strategy"]["matrix"]["include"]}
    addon = _load_yaml(ADDON_CONFIG)
    assert archs == set(addon["arch"])
    push = next(step for step in image["steps"] if step.get("name", "").startswith("Push"))
    assert push["if"] == "startsWith(github.ref, 'refs/tags/')"
    text = "\n".join(step.get("run", "") for step in image["steps"])
    assert "addon/build.yaml" in text and "addon/config.yaml" in text
    assert "io.hass.version" in text and "io.hass.arch" in text
    assert set(jobs["publish"]["needs"]) == {"build", "image"}


def test_addon_wheel_in_the_build_context_is_ignored():
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "addon/*.whl" in gitignore.splitlines()


def test_addon_changelog_leads_with_this_version(addon):
    """Home Assistant shows addon/CHANGELOG.md in the update dialog. It trims
    the file to the entries between the installed and the new version only when
    it finds `# <version>` for both, so headings must be bare versions, the
    newest first, and the release being offered must have one."""
    text = (ADDON_DIR / "CHANGELOG.md").read_text(encoding="utf-8")
    assert text.startswith("# Changelog\n")
    headings = re.findall(r"^## (.+)$", text, re.M)
    assert headings, "no version entries"
    assert headings[0] == addon["version"], "the release being offered has no entry"
    for heading in headings:
        assert re.fullmatch(r"\d+\.\d+\.\d+", heading), f"not a bare version: {heading!r}"
    as_tuples = [tuple(map(int, h.split("."))) for h in headings]
    assert as_tuples == sorted(as_tuples, reverse=True), "newest first"
    # Every app release is a project release too.
    project = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    for heading in headings:
        assert f"## [{heading}]" in project, heading


def test_addon_build_covers_every_declared_arch(addon):
    build = _load_yaml(ADDON_BUILD)
    assert set(build["build_from"]) == set(addon["arch"]), (
        "config.yaml `arch` and build.yaml `build_from` disagree; the Release "
        "workflow has no base image for the difference"
    )
    for base in build["build_from"].values():
        assert base.startswith("ghcr.io/home-assistant/")


def test_addon_version_matches_the_package_version(addon):
    """The app installs one exact wheel and its image is tagged with the
    version, so these three must not drift."""
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    package_version = next(
        line.split("=", 1)[1].strip().strip('"')
        for line in pyproject.splitlines()
        if line.startswith("version =")
    )
    assert addon["version"] == package_version

    dockerfile = ADDON_DOCKERFILE.read_text(encoding="utf-8")
    assert f"ARG NETADMIN_VERSION={package_version}" in dockerfile


def test_addon_config_carries_no_secret_defaults(addon):
    """Credential options ship empty; the first-run web setup writes them."""
    for key in ("api_token", "controller_api_key"):
        assert addon["options"][key] == ""
        assert addon["schema"][key] == "password?"


def test_addon_offers_the_structured_options(addon):
    """MQTT discovery and alerts start off; the WAN plan rates start unset (in
    the schema only), so the detectors that need them abstain by default."""
    assert addon["options"]["mqtt_discovery"] is False
    assert addon["options"]["alerts"] == []
    assert "wan_plan_down_mbps" not in addon["options"]
    assert "wan_plan_up_mbps" not in addon["options"]
    schema = addon["schema"]
    assert schema["mqtt_discovery"] == "bool"
    assert schema["wan_plan_down_mbps"].endswith("?")
    assert schema["wan_plan_up_mbps"].endswith("?")
    (channel,) = schema["alerts"]
    assert set(channel) == {"name", "type", "url", "token", "min_severity"}
    # A webhook URL is a credential: masked in the UI like the tokens.
    assert channel["url"] == "password"
    assert channel["token"] == "password?"


def test_addon_channel_name_pattern_matches_the_settings_model(addon):
    """A name the app accepts but the settings reject would crash the daemon."""
    from netadmin.config import _ALERT_NAME_PATTERN

    schema = addon["schema"]["alerts"][0]["name"]
    pattern = re.compile(schema[len("match(") : -len(")")])
    settings_pattern = re.compile(_ALERT_NAME_PATTERN)
    for name in ("discord_ops", "ntfy", "a" * 64, "Phone", "two words", "a" * 65, ""):
        assert bool(pattern.fullmatch(name)) == bool(
            settings_pattern.fullmatch(name) and len(name) <= 64
        ), name


def test_addon_asks_for_the_supervisor_mqtt_service(addon):
    assert "mqtt:want" in addon["services"]
    run = ADDON_RUN.read_text(encoding="utf-8")
    assert "bashio::services.available 'mqtt'" in run
    for name in ("HA_MQTT_HOST", "HA_MQTT_PORT", "HA_MQTT_USERNAME", "HA_MQTT_PASSWORD"):
        assert name in run


def test_addon_backups_are_cold(addon):
    """A hot copy of a live WAL-mode SQLite store can be inconsistent."""
    assert addon["backup"] == "cold"


def test_addon_run_translates_structured_options_through_the_package():
    run = ADDON_RUN.read_text(encoding="utf-8")
    assert 'app_env="$(python3 -m netadmin.addon_options /data/options.json)"' in run
    assert 'eval "${app_env}"' in run
    assert run.index('eval "${app_env}"') < run.index("exec netadmin daemon")

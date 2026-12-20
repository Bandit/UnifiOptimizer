#!/usr/bin/with-contenv bashio
# shellcheck shell=bash
#
# Add-on entrypoint. Turns the Supervisor's /data/options.json into environment
# variables and hands off to the daemon.
#
# Nothing here is written to disk. Settings reads the process environment at a
# higher priority than /data/secrets.env (netadmin/config.py), so an option set
# in the add-on UI wins for this run without ever touching the credentials file
# the first-run web setup owns. Leave the credential options empty and the
# daemon starts unconfigured, serving the setup flow, which is the intended
# path for most installs.
set -euo pipefail

export NETADMIN_DATA_DIR=/data
export DB_PATH=/data/netadmin.db

# No windowing system in a container, and nothing to open a browser onto.
export NETADMIN_NO_BROWSER=1

# Baked in, not detected: self-update (docs/ARCHITECTURE.md section 23) must
# tell an app user to update from Home Assistant, never
# a pip self-upgrade (there is no writable venv here to upgrade) or a bare
# "container" host command (Home Assistant owns this container's lifecycle).
export NETADMIN_INSTALL_METHOD=addon

# Every option is read through `bashio::config.has_value` first. That guard is
# not decoration: a non-zero return inside an `if` condition is exempt from
# `set -e`, so an unset option, or a Supervisor API that is briefly unreachable,
# leaves the default in place instead of killing the add-on at startup.
LOG_LEVEL=info
if bashio::config.has_value 'log_level'; then
  LOG_LEVEL="$(bashio::config 'log_level')"
fi
export LOG_LEVEL

# Gates fix apply/revert over HTTP. Absent, reads still work and every mutating
# endpoint is refused, which is the safe default.
if bashio::config.has_value 'api_token'; then
  NETADMIN_API_TOKEN="$(bashio::config 'api_token')"
  export NETADMIN_API_TOKEN
fi

# Gates the remote MCP mount at /mcp (docs/MCP_SERVER.md). A SEPARATE
# credential from api_token, with no fallback either direction: api_token
# authorizes controller mutations, this one only gates read-only MCP tool
# calls. Absent, /mcp answers 404 -- the feature is simply not there, not
# merely unauthenticated.
if bashio::config.has_value 'mcp_token'; then
  NETADMIN_MCP_TOKEN="$(bashio::config 'mcp_token')"
  export NETADMIN_MCP_TOKEN
fi

# Optional shortcut past the web setup flow for people who would rather keep
# credentials in the add-on configuration.
if bashio::config.has_value 'controller_host'; then
  UNIFI_HOST="$(bashio::config 'controller_host')"
  export UNIFI_HOST
fi
if bashio::config.has_value 'controller_api_key'; then
  UNIFI_API_KEY="$(bashio::config 'controller_api_key')"
  export UNIFI_API_KEY
fi

# The DNS and round-trip probes' target (netadmin/config.py ProbeConfig, read
# from the environment with "__" as the nesting delimiter). Auto-discovery from
# the gateway entity never yields an address (as of 0.9.4) -- the gateway's own
# IP is not recorded -- so without this the gateway probes never run. The DNS probe
# uses the same address as its resolver unless probe.gateway_resolver is set.
if bashio::config.has_value 'gateway_ip'; then
  PROBE__GATEWAY_IP="$(bashio::config 'gateway_ip')"
  export PROBE__GATEWAY_IP
fi

# MQTT discovery uses the broker the Supervisor already knows about (the
# Mosquitto broker app), so the user types no host or credentials.
# `bashio::config.true` and `bashio::services.available` both return non-zero
# rather than failing when the answer is no, and both sit inside an `if`, so
# `set -e` leaves them alone.
if bashio::config.true 'mqtt_discovery'; then
  if bashio::services.available 'mqtt'; then
    HA_MQTT_HOST="$(bashio::services 'mqtt' 'host')"
    HA_MQTT_PORT="$(bashio::services 'mqtt' 'port')"
    HA_MQTT_USERNAME="$(bashio::services 'mqtt' 'username')"
    HA_MQTT_PASSWORD="$(bashio::services 'mqtt' 'password')"
    export HA_MQTT_HOST HA_MQTT_PORT HA_MQTT_USERNAME HA_MQTT_PASSWORD
    bashio::log.info "MQTT discovery on, using the broker at ${HA_MQTT_HOST}:${HA_MQTT_PORT}"
  else
    bashio::log.warning "mqtt_discovery is on but Home Assistant has no MQTT broker; install the Mosquitto broker app. No entities will be published."
  fi
fi

# The structured options (alert channels, the WAN plan rate, the MQTT discovery
# switch) are translated by netadmin/addon_options.py, which reads options.json
# itself and prints shell-quoted `export` lines. Captured in a variable first:
# an assignment carries the command's exit status into `set -e`, where a bare
# `eval "$(...)"` would swallow a failure.
# Requests through Home Assistant's Ingress (the sidebar panel) have already
# passed Home Assistant's login. Trust them like a request carrying the API
# token, but only from the Supervisor's fixed address on the internal hassio
# network, which is where the Ingress proxy connects from. Turn off with the
# trust_ingress option to be asked for the token in the panel too.
if bashio::config.false 'trust_ingress'; then
  bashio::log.info "Ingress requests must present the API token (trust_ingress is off)"
else
  export NETADMIN_INGRESS_PEER=172.30.32.2
fi

app_env="$(python3 -m netadmin.addon_options /data/options.json)"
eval "${app_env}"

bashio::log.info "Starting UnifiOptimizer, data directory ${NETADMIN_DATA_DIR}"

# 0.0.0.0 binds inside the add-on's own network namespace only. Whether that is
# reachable from the LAN is decided entirely by the port mapping in the add-on
# Network settings, which config.yaml maps to host port 8765 by default.
exec netadmin daemon --host 0.0.0.0 --port 8765

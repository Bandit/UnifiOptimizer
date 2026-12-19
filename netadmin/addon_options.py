"""Turn the Home Assistant app's list and number options into environment variables.

``addon/run.sh`` maps the app's simple options itself, through bashio. The ones
here are structured (a list of alert channels) or feed nested settings, so they
are translated in Python where they can be tested: ``run.sh`` runs

    python3 -m netadmin.addon_options /data/options.json

and ``eval``s the ``export`` lines it prints. Every value is ``shlex``-quoted, so
nothing in an option can escape into the shell.

The variables are the ones :class:`netadmin.config.Settings` already reads
(``env_nested_delimiter="__"``), so the app adds no new configuration path:

* ``wan_plan_down_mbps`` / ``wan_plan_up_mbps`` -> ``WAN_PLAN_DOWN_MBPS`` / ``WAN_PLAN_UP_MBPS``
* ``mqtt_discovery`` -> ``HA__ENABLED`` (the broker comes from the Supervisor's
  MQTT service, which ``run.sh`` reads)
* ``alerts`` -> ``ALERTS__ENABLED``, ``ALERTS__CHANNELS`` (JSON, structure only)
  and one ``ALERT_URLS__<NAME>`` (plus optional ``ALERT_TOKENS__<NAME>``) per
  channel, keeping each webhook URL out of the structural block as the settings
  model requires.

Nothing is written to disk. The Supervisor validates options against the schema
in ``addon/config.yaml`` before the app starts; anything malformed that still
arrives is skipped with a message on stderr rather than stopping the app, and
the settings model validates what is passed on.
"""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path
from typing import Any

#: Structural keys passed through to ``AlertChannelConfig``. The URL and token are
#: credentials and travel separately.
_CHANNEL_KEYS = ("name", "type", "min_severity")


def _warn(message: str) -> None:
    print(f"addon options: {message}", file=sys.stderr)


def _plan_rate(options: dict[str, Any], key: str) -> str | None:
    value = options.get(key)
    if value in (None, ""):
        return None
    try:
        rate = float(value)
    except (TypeError, ValueError):
        _warn(f"{key} is not a number; ignored")
        return None
    if rate <= 0:
        _warn(f"{key} must be above zero; ignored")
        return None
    return f"{rate:g}"


def _alert_env(channels: Any) -> dict[str, str]:
    if not channels:
        return {}
    if not isinstance(channels, list):
        _warn("alerts is not a list; ignored")
        return {}
    structure: list[dict[str, str]] = []
    env: dict[str, str] = {}
    for index, channel in enumerate(channels):
        if not isinstance(channel, dict) or not channel.get("name") or not channel.get("url"):
            _warn(f"alert channel {index + 1} needs a name and a url; skipped")
            continue
        name = str(channel["name"]).strip().lower()
        structure.append(
            {key: str(channel[key]).strip() for key in _CHANNEL_KEYS if channel.get(key)}
            | {"name": name}
        )
        env[f"ALERT_URLS__{name.upper()}"] = str(channel["url"]).strip()
        if channel.get("token"):
            env[f"ALERT_TOKENS__{name.upper()}"] = str(channel["token"]).strip()
    if not structure:
        return {}
    return {
        "ALERTS__ENABLED": "true",
        "ALERTS__CHANNELS": json.dumps(structure, separators=(",", ":")),
        **env,
    }


def env_from_options(options: dict[str, Any]) -> dict[str, str]:
    """The environment variables for these app options; empty when none apply."""
    env: dict[str, str] = {}
    for key in ("wan_plan_down_mbps", "wan_plan_up_mbps"):
        rate = _plan_rate(options, key)
        if rate is not None:
            env[key.upper()] = rate
    if options.get("mqtt_discovery") is True:
        env["HA__ENABLED"] = "true"
    env.update(_alert_env(options.get("alerts")))
    return env


def render_exports(env: dict[str, str]) -> str:
    """``export NAME=value`` lines, each value shell-quoted."""
    return "".join(f"export {name}={shlex.quote(value)}\n" for name, value in env.items())


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m netadmin.addon_options /data/options.json", file=sys.stderr)
        return 2
    try:
        options = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _warn(f"cannot read {args[0]} ({exc.__class__.__name__}); no options applied")
        return 0
    if not isinstance(options, dict):
        _warn("options are not a JSON object; no options applied")
        return 0
    sys.stdout.write(render_exports(env_from_options(options)))
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())

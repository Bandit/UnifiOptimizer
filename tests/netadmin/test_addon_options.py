"""The Home Assistant app's structured options become the settings' env vars."""

from __future__ import annotations

import json
import shlex

import pytest

from netadmin.addon_options import env_from_options, main, render_exports
from netadmin.config import Settings

WEBHOOK = "https://hooks.example.test/discord/abc"


def _apply(monkeypatch, env):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return Settings(_env_file=None)


def test_defaults_produce_nothing():
    assert env_from_options({"mqtt_discovery": False, "alerts": []}) == {}
    assert env_from_options({}) == {}


def test_plan_rates_reach_settings(monkeypatch):
    env = env_from_options({"wan_plan_down_mbps": 300, "wan_plan_up_mbps": 99.5})
    assert env == {"WAN_PLAN_DOWN_MBPS": "300", "WAN_PLAN_UP_MBPS": "99.5"}
    settings = _apply(monkeypatch, env)
    assert settings.wan_plan_down_mbps == 300
    assert settings.wan_plan_up_mbps == 99.5


@pytest.mark.parametrize("value", [0, -5, "fast", "", None])
def test_a_plan_rate_that_is_not_positive_is_ignored(value):
    assert env_from_options({"wan_plan_down_mbps": value}) == {}


def test_mqtt_discovery_turns_on_the_ha_block(monkeypatch):
    env = env_from_options({"mqtt_discovery": True})
    assert env == {"HA__ENABLED": "true"}
    assert _apply(monkeypatch, env).ha.enabled is True


def test_alert_channels_reach_settings_with_urls_kept_apart(monkeypatch):
    env = env_from_options(
        {
            "alerts": [
                {"name": "discord_ops", "type": "discord", "url": WEBHOOK, "min_severity": "p1"},
                {
                    "name": "phone",
                    "type": "ntfy",
                    "url": "https://ntfy.example.test/t",
                    "token": "tk",
                },
            ]
        }
    )
    channels = json.loads(env["ALERTS__CHANNELS"])
    assert channels == [
        {"name": "discord_ops", "type": "discord", "min_severity": "p1"},
        {"name": "phone", "type": "ntfy"},
    ]
    assert "url" not in env["ALERTS__CHANNELS"]

    settings = _apply(monkeypatch, env)
    assert settings.alerts.enabled is True
    assert [c.name for c in settings.alerts.channels] == ["discord_ops", "phone"]
    assert settings.alerts.channels[0].min_severity == "p1"
    assert settings.alerts.channels[1].min_severity == "p2"  # the model's default
    assert settings.alert_secrets.url_for("discord_ops") == WEBHOOK
    assert settings.alert_secrets.token_for("phone") == "tk"
    assert settings.alert_secrets.token_for("discord_ops") is None


def test_a_channel_without_a_url_is_skipped():
    env = env_from_options({"alerts": [{"name": "half", "type": "slack"}]})
    assert env == {}


def test_exports_survive_hostile_values():
    """Every value is quoted, so an option cannot inject shell."""
    nasty = "https://x.test/$(touch /tmp/pwned)?a=1&b='2'\"`id`"
    text = render_exports({"ALERT_URLS__X": nasty, "HA__ENABLED": "true"})
    lines = text.splitlines()
    assert shlex.split(lines[0]) == ["export", f"ALERT_URLS__X={nasty}"]
    assert shlex.split(lines[1]) == ["export", "HA__ENABLED=true"]


def test_main_prints_exports_for_an_options_file(tmp_path, capsys):
    options = tmp_path / "options.json"
    options.write_text(json.dumps({"mqtt_discovery": True, "wan_plan_up_mbps": 20}))
    assert main([str(options)]) == 0
    assert capsys.readouterr().out == "export WAN_PLAN_UP_MBPS=20\nexport HA__ENABLED=true\n"


@pytest.mark.parametrize("content", ["not json", "[1, 2]"])
def test_main_applies_nothing_rather_than_stopping_the_app(tmp_path, capsys, content):
    options = tmp_path / "options.json"
    options.write_text(content)
    assert main([str(options)]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "no options applied" in captured.err


def test_main_needs_exactly_one_path(capsys):
    assert main([]) == 2

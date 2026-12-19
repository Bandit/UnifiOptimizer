"""The settings UnifiOptimizer records as dated changes, and how to name them.

Each is a tracked attribute (``state_changes``), so a change made in the UniFi UI
is recorded with its time and its old and new values, and
:mod:`netadmin.analytics.change_outcomes` can measure what happened afterwards.
The collector (``ingest/mapping.py`` and ``ingest/collector.py``) writes them and
the analytics, API and MCP layers read them, so the vocabulary lives here, in the
domain layer that all of them may import.
"""

from __future__ import annotations

from typing import Optional

#: Radio settings, from ``stat/device`` ``radio_table`` (the config table).
#: ``channel`` is the channel the radio is actually on (it moves on its own when
#: ``channel_setting`` is auto); the rest are only ever changed by an operator.
RADIO_SETTING_ATTRS: dict[str, str] = {
    "channel": "channel",
    "channel_setting": "channel setting",
    "width": "channel width",
    "tx_power_mode": "power",
    "tx_power_set": "custom power",
    "min_rssi_enabled": "minimum RSSI",
    "min_rssi": "minimum RSSI level",
}

#: Wi-Fi network settings, from ``rest/wlanconf``, keyed by the controller's own
#: field names (the collector copies them across as they are).
WLAN_SETTING_ATTRS: dict[str, str] = {
    "enabled": "enabled",
    "security": "security",
    "wpa_mode": "WPA mode",
    "wpa3_support": "WPA3",
    "wpa3_transition": "WPA2/WPA3 transition",
    "wpa3_fast_roaming": "WPA3 fast roaming",
    "pmf_mode": "protected management frames",
    "fast_roaming_enabled": "fast roaming",
    "bss_transition": "BSS transition",
    "wlan_band": "bands",
    "no2ghz_oui": "band steering to 5 GHz",
    "minrate_ng_enabled": "2.4 GHz minimum data rate",
    "minrate_ng_data_rate_kbps": "2.4 GHz minimum rate",
    "minrate_na_enabled": "5 GHz minimum data rate",
    "minrate_na_data_rate_kbps": "5 GHz minimum rate",
    "roaming_assistant_na_enabled": "5 GHz roaming assistant",
    "roaming_assistant_na_rssi": "5 GHz roaming assistant level",
    "roaming_assistant_6e_enabled": "6 GHz roaming assistant",
    "roaming_assistant_6e_rssi": "6 GHz roaming assistant level",
    "uapsd_enabled": "U-APSD",
    "mcastenhance_enabled": "multicast enhancement",
    "dtim_ng": "2.4 GHz DTIM",
    "dtim_na": "5 GHz DTIM",
    "dtim_6e": "6 GHz DTIM",
    "group_rekey": "group rekey interval",
    "mlo_enabled": "MLO",
    "enhanced_iot": "enhanced IoT connectivity",
    "hide_ssid": "hidden SSID",
    "l2_isolation": "client isolation",
    "proxy_arp": "proxy ARP",
}

#: Device attributes that count as a change to the network (a confounder for
#: anything measured across it), as opposed to state such as online/offline.
DEVICE_SETTING_ATTRS: dict[str, str] = {"firmware": "firmware"}

_BANDS = {"ng": "2.4 GHz", "na": "5 GHz", "6e": "6 GHz"}


def band_label(band: Optional[str]) -> Optional[str]:
    """``"5 GHz"`` for ``"na"``; unknown codes pass through."""
    if band is None:
        return None
    return _BANDS.get(band, band)


def setting_label(attr: str) -> str:
    """The human name of a tracked setting, falling back to the attribute."""
    for table in (RADIO_SETTING_ATTRS, WLAN_SETTING_ATTRS, DEVICE_SETTING_ATTRS):
        if attr in table:
            return table[attr]
    return attr.replace("_", " ")


def value_label(attr: str, value: Optional[str]) -> str:
    """A stored value as an operator reads it: ``Auto``, ``20 dBm``, ``80 MHz``, ``on``."""
    if value is None:
        return "unset"
    if value in ("True", "true"):
        return "on"
    if value in ("False", "false"):
        return "off"
    if attr == "tx_power_set" or attr in (
        "min_rssi",
        "roaming_assistant_na_rssi",
        "roaming_assistant_6e_rssi",
    ):
        return f"{value} dBm"
    if attr == "width":
        return f"{value} MHz"
    if attr.endswith("_kbps"):
        try:
            return f"{int(value) / 1000:g} Mbps"
        except ValueError:
            return value
    if attr in ("tx_power_mode", "channel_setting", "security", "wpa_mode", "pmf_mode"):
        return value[:1].upper() + value[1:]
    return value

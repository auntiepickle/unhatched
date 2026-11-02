"""Unhatched: Home Assistant integration for a Hatch Rest (2nd gen) running the Unhatched ESPHome firmware.

Step 4 of docs/hacs-plan.md: pick the device, a Playback sensor from the firmware's own `Now Playing`, a `stop`
service, and Hatch Studio served and registered from here. It runs next to the existing YAML without touching it.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import voluptuous as vol

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_DEVICE_ID,
    CONF_PANEL,
    DOMAIN,
    PANEL_ELEMENT,
    PANEL_URL_PATH,
    STATIC_URL,
    STOP_TAG,
)
from .entities import find_entities

PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
STOP_SCHEMA = vol.Schema({vol.Optional("config_entry_id"): cv.string})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    hass.data[DOMAIN] = {"panel_owner": None, "static": False}

    async def stop(call: ServiceCall) -> None:
        wanted = call.data.get("config_entry_id")
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state is not ConfigEntryState.LOADED or (wanted and entry.entry_id != wanted):
                continue
            ents = find_entities(hass, entry.data[CONF_DEVICE_ID])
            if card := ents.get("card_play"):
                await hass.services.async_call(
                    "text", "set_value", {"entity_id": card, "value": f"STOP#{STOP_TAG}"}, blocking=True
                )
            if player := ents.get("media_player"):
                await hass.services.async_call("media_player", "media_stop", {"entity_id": player}, blocking=True)

    hass.services.async_register(DOMAIN, "stop", stop, schema=STOP_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ents = find_entities(hass, entry.data[CONF_DEVICE_ID])
    if "now_playing" not in ents:
        raise ConfigEntryNotReady("The Hatch's Now Playing sensor is not in the entity registry yet")
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if entry.options.get(CONF_PANEL, True) and hass.data[DOMAIN]["panel_owner"] is None:
        await _register_panel(hass, ents["now_playing"])
        hass.data[DOMAIN]["panel_owner"] = entry.entry_id
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and hass.data[DOMAIN]["panel_owner"] == entry.entry_id:
        frontend.async_remove_panel(hass, PANEL_URL_PATH)
        hass.data[DOMAIN]["panel_owner"] = None
    return unloaded


def _file_tag(path: Path) -> str:
    """Cache-buster for the panel's module URL: changes whenever the file does."""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def panel_prefix(now_playing_entity_id: str) -> str:
    """Hatch Studio finds entities as <domain>.<prefix><suffix>; derive the prefix from the registry's entity id."""
    object_id = now_playing_entity_id.split(".", 1)[1]
    return object_id[: -len("now_playing")] if object_id.endswith("now_playing") else ""


async def _register_panel(hass: HomeAssistant, now_playing_entity_id: str) -> None:
    data = hass.data[DOMAIN]
    if not data["static"]:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "www"), True)]
        )
        data["static"] = True
    www = Path(__file__).parent / "www"
    version = await hass.async_add_executor_job(_file_tag, www / "hatch-portal.js")
    prefix = panel_prefix(now_playing_entity_id)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_ELEMENT,
        sidebar_title="Hatch Studio",
        sidebar_icon="mdi:weather-night",
        module_url=f"{STATIC_URL}/hatch-portal.js?v={version}",
        config={"prefix": prefix} if prefix else {},
        require_admin=False,
    )

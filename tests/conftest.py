"""Fixtures: a fake ESPHome Hatch in the device and entity registries."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

pytest_plugins = "pytest_homeassistant_custom_component"

MAC = "aa:bb:cc:dd:ee:ff"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def deps_loaded(hass):
    """Pretend the manifest dependencies are loaded; the tests don't need the real ESPHome, HTTP or frontend."""
    hass.config.components.update({"esphome", "http", "frontend", "panel_custom"})
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    with patch("homeassistant.components.panel_custom.async_register_panel", AsyncMock()) as reg, patch(
        "homeassistant.components.frontend.async_remove_panel"
    ) as rem:
        yield {"register": reg, "remove": rem}


def make_device(hass, *, with_entities=True, name="Nursery Hatch"):
    """An ESPHome device; with_entities adds the firmware's Now Playing, Card Play and the speaker."""
    esphome_entry = MockConfigEntry(domain="esphome", title=name, unique_id=MAC)
    esphome_entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=esphome_entry.entry_id,
        connections={(dr.CONNECTION_NETWORK_MAC, MAC)},
        name=name,
    )
    if with_entities:
        reg = er.async_get(hass)
        for domain, uid, original, object_id in (
            ("sensor", "now_playing", "Now Playing", "nursery_hatch_now_playing"),
            ("text", "card_play", "Card Play", "nursery_hatch_card_play"),
            ("media_player", "speaker", "Speaker", "nursery_hatch_speaker"),
        ):
            reg.async_get_or_create(
                domain, "esphome", f"{MAC}-{uid}", device_id=device.id, config_entry=esphome_entry,
                original_name=original, suggested_object_id=object_id,
            )
    return device

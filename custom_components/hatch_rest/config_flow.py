"""Config flow: pick the ESPHome device that runs the Unhatched firmware."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.selector import BooleanSelector, DeviceSelector, DeviceSelectorConfig

from .const import CONF_DEVICE_ID, CONF_PANEL, DOMAIN
from .entities import find_entities


class UnhatchedConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one Hatch Rest."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            device_id = user_input[CONF_DEVICE_ID]
            found = find_entities(self.hass, device_id)
            if "now_playing" not in found or "card_play" not in found:
                errors["base"] = "not_a_hatch"
            else:
                await self.async_set_unique_id(device_id)
                self._abort_if_unique_id_configured()
                device = dr.async_get(self.hass).async_get(device_id)
                title = (device.name_by_user or device.name) if device else None
                return self.async_create_entry(
                    title=title or "Hatch Rest",
                    data={CONF_DEVICE_ID: device_id},
                    options={CONF_PANEL: user_input.get(CONF_PANEL, True)},
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICE_ID): DeviceSelector(DeviceSelectorConfig(integration="esphome")),
                vol.Optional(CONF_PANEL, default=True): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

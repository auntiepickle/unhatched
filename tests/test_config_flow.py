from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.hatch_rest.const import CONF_DEVICE_ID, CONF_PANEL, DOMAIN

from .conftest import make_device


async def test_not_a_hatch(hass, deps_loaded):
    device = make_device(hass, with_entities=False)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_DEVICE_ID: device.id})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "not_a_hatch"}


async def test_create_and_no_duplicate(hass, deps_loaded):
    device = make_device(hass)
    hass.states.async_set("sensor.nursery_hatch_now_playing", "idle")
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_DEVICE_ID: device.id, CONF_PANEL: False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Nursery Hatch"
    assert result["data"] == {CONF_DEVICE_ID: device.id}
    assert result["options"] == {CONF_PANEL: False}
    await hass.async_block_till_done()

    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    again = await hass.config_entries.flow.async_configure(again["flow_id"], {CONF_DEVICE_ID: device.id})
    assert again["type"] is FlowResultType.ABORT
    assert again["reason"] == "already_configured"

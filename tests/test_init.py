from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.hatch_rest import panel_prefix
from custom_components.hatch_rest.const import CONF_DEVICE_ID, CONF_PANEL, DOMAIN, STOP_TAG

from .conftest import make_device

NOW = "sensor.nursery_hatch_now_playing"
PLAYBACK = "sensor.nursery_hatch_playback"


async def setup_entry(hass, device, panel=False):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=device.id, data={CONF_DEVICE_ID: device.id},
                            options={CONF_PANEL: panel}, title="Nursery Hatch")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_playback_follows_the_device(hass, deps_loaded):
    device = make_device(hass)
    hass.states.async_set(NOW, "loop|Water")
    await setup_entry(hass, device)
    st = hass.states.get(PLAYBACK)
    assert st.state == "loop" and st.attributes["sound"] == "Water"

    hass.states.async_set(NOW, "card|Stories/x.wav|30|s1n1")
    await hass.async_block_till_done()
    st = hass.states.get(PLAYBACK)
    assert st.state == "card" and st.attributes["path"] == "Stories/x.wav" and st.attributes["offset_s"] == 30.0
    assert st.attributes["tag"] == "s1n1"

    hass.states.async_set(NOW, "unavailable")
    await hass.async_block_till_done()
    assert hass.states.get(PLAYBACK).state == "unavailable"


async def test_stop_service(hass, deps_loaded):
    device = make_device(hass)
    hass.states.async_set(NOW, "stream|PLAYING")
    await setup_entry(hass, device)
    set_value = async_mock_service(hass, "text", "set_value")
    media_stop = async_mock_service(hass, "media_player", "media_stop")
    await hass.services.async_call(DOMAIN, "stop", {}, blocking=True)
    assert set_value[0].data == {"entity_id": ["text.nursery_hatch_card_play"], "value": f"STOP#{STOP_TAG}"} or \
        set_value[0].data == {"entity_id": "text.nursery_hatch_card_play", "value": f"STOP#{STOP_TAG}"}
    assert len(media_stop) == 1


async def test_panel_registered_and_removed(hass, deps_loaded):
    device = make_device(hass)
    hass.states.async_set(NOW, "idle")
    entry = await setup_entry(hass, device, panel=True)
    kw = deps_loaded["register"].call_args.kwargs
    assert kw["frontend_url_path"] == "unhatched" and kw["webcomponent_name"] == "hatch-portal"
    assert kw["module_url"].startswith("/hatch_rest_static/hatch-portal.js?v=")
    assert kw["config"] == {"prefix": "nursery_hatch_"}
    hass.http.async_register_static_paths.assert_awaited_once()
    assert await hass.config_entries.async_unload(entry.entry_id)
    deps_loaded["remove"].assert_called_once()


async def test_not_ready_without_now_playing(hass, deps_loaded):
    device = make_device(hass, with_entities=False)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=device.id, data={CONF_DEVICE_ID: device.id})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state.name == "SETUP_RETRY"


def test_prefix():
    assert panel_prefix("sensor.nursery_hatch_now_playing") == "nursery_hatch_"
    assert panel_prefix("sensor.something_else") == ""

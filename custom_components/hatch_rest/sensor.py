"""Playback sensor: the firmware's own `Now Playing`, parsed into a kind plus attributes."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from . import nowplaying
from .const import CONF_DEVICE_ID
from .entities import find_entities


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    device_id = entry.data[CONF_DEVICE_ID]
    source = find_entities(hass, device_id)["now_playing"]
    device = dr.async_get(hass).async_get(device_id)
    info = DeviceInfo(identifiers=device.identifiers, connections=device.connections) if device else None
    async_add_entities([PlaybackSensor(entry, source, info)])


class PlaybackSensor(SensorEntity):
    """What the Hatch itself says it is playing: idle, card, loop or stream."""

    _attr_has_entity_name = True
    _attr_translation_key = "playback"
    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = nowplaying.KINDS

    def __init__(self, entry: ConfigEntry, source: str, device_info: DeviceInfo | None) -> None:
        self._source = source
        self._attr_unique_id = f"{entry.unique_id}-playback"
        self._attr_device_info = device_info
        self._attr_available = False

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_track_state_change_event(self.hass, [self._source], self._changed))
        self._apply(self.hass.states.get(self._source))

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        self._apply(event.data["new_state"])
        self.async_write_ha_state()

    @callback
    def _apply(self, state: State | None) -> None:
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            self._attr_available = False
            self._attr_native_value = None
            self._attr_extra_state_attributes = {}
            return
        parsed = nowplaying.parse(state.state)
        self._attr_available = True
        self._attr_native_value = parsed.pop("kind")
        self._attr_extra_state_attributes = {"raw": state.state, **parsed}

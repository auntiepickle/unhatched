"""Find the firmware's entities on a device through the entity registry."""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CARD_PLAY, NOW_PLAYING


def find_entities(hass: HomeAssistant, device_id: str) -> dict[str, str]:
    """Return {'now_playing', 'card_play', 'media_player'} -> entity_id for the entities this device has."""
    found: dict[str, str] = {}
    for ent in er.async_entries_for_device(er.async_get(hass), device_id):
        name = (ent.original_name or "").casefold()
        if (ent.domain, name) == (NOW_PLAYING[0], NOW_PLAYING[1].casefold()):
            found["now_playing"] = ent.entity_id
        elif (ent.domain, name) == (CARD_PLAY[0], CARD_PLAY[1].casefold()):
            found["card_play"] = ent.entity_id
        elif ent.domain == "media_player":
            found.setdefault("media_player", ent.entity_id)
    return found

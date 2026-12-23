"""Constants for the Unhatched integration."""

DOMAIN = "hatch_rest"

CONF_DEVICE_ID = "device_id"
CONF_PANEL = "panel"

PANEL_URL_PATH = "unhatched"
PANEL_ELEMENT = "hatch-portal"
STATIC_URL = "/hatch_rest_static"

# Firmware entity names (ESPHome `name:`), matched against the entity registry's original_name, so entity id
# renames don't matter. ESPHome text sensors are Home Assistant `sensor` entities.
NOW_PLAYING = ("sensor", "Now Playing")
CARD_PLAY = ("text", "Card Play")

STOP_TAG = "unhatched-stop"

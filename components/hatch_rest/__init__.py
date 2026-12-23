"""Hatch Rest 2nd gen board support, header-only.

- hatch_sd.h: the SD-card WAV loop player that shares the I2S speaker with the media player
- hatch_card.h: Card Sync, the Playtime library copied onto the card (writes only under /Playtime/)
- hatch_osd.h: on-screen feedback on the 4-digit clock
- display_art.h: clock-art animations for the Display select

Load it with a top-level ``hatch_rest:`` key. ESPHome includes every header of a loaded component in the
generated main file, so the YAML's lambdas can use the hatch_sd, hatch_card, hatch_osd and display_art
namespaces directly.
"""
import esphome.config_validation as cv
import esphome.final_validate as fv

CODEOWNERS = []
DEPENDENCIES = ["esp32", "web_server_base"]
CONFIG_SCHEMA = cv.Schema({})


def _require_hatch_led(config):
    # hatch_ota.h holds the hatch_led light driver during an update (#54). A light platform does not count for
    # DEPENDENCIES, so check the final config for it instead.
    lights = fv.full_config.get().get("light", [])
    if not any(light.get("platform") == "hatch_led" for light in lights):
        raise cv.Invalid("hatch_rest needs a 'hatch_led' light: updates take over its LEDs (hatch_ota.h)")
    return config


FINAL_VALIDATE_SCHEMA = _require_hatch_led


async def to_code(config):
    pass

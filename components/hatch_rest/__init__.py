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

CODEOWNERS = []
DEPENDENCIES = ["esp32"]
CONFIG_SCHEMA = cv.Schema({})


async def to_code(config):
    pass

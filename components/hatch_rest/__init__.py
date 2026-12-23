"""Hatch Rest 2nd gen board support, header-only.

- hatch_sd.h: the SD-card WAV loop player that shares the I2S speaker with the media player
- hatch_card.h: Card Sync, the Playtime library copied onto the card (writes only under /Playtime/)
- hatch_osd.h: on-screen feedback on the 4-digit clock
- hatch_evening.h: the schedule's lights, the sleep timer, the clock's brightness, the ring at night
- display_art.h: clock-art animations for the Display select
- hatch_setup.h: the page on the Hatch's own network, setup.html, where a new Hatch gets its Wi-Fi
- hatch_web.h: the web page's own addresses; lamp.pack holds its pictures (made by scripts/lamp/pack.py)

Load it with a top-level ``hatch_rest:`` key. ESPHome includes every header of a loaded component in the
generated main file, so the YAML's lambdas can use the hatch_sd, hatch_card, hatch_osd and display_art
namespaces directly.
"""
import gzip
from pathlib import Path

import esphome.codegen as cg
import esphome.config_validation as cv
import esphome.final_validate as fv

CODEOWNERS = []
DEPENDENCIES = ["esp32", "web_server_base", "captive_portal"]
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
    pack = (Path(__file__).parent / "lamp.pack").read_bytes()
    cg.add_global(cg.RawExpression(f"extern const uint8_t HATCH_LAMP_PACK[{len(pack)}] = {{{','.join(map(str, pack))}}}"))
    cg.add_global(cg.RawExpression(f"extern const size_t HATCH_LAMP_PACK_SIZE = {len(pack)}"))
    page = gzip.compress((Path(__file__).parent / "setup.html").read_bytes(), mtime=0)
    cg.add_global(cg.RawExpression(f"extern const uint8_t HATCH_SETUP_PAGE[{len(page)}] = {{{','.join(map(str, page))}}}"))
    cg.add_global(cg.RawExpression(f"extern const size_t HATCH_SETUP_PAGE_SIZE = {len(page)}"))

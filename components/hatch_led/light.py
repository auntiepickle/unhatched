"""Light platform that drives the Hatch Rest's four LED channels with the stock firmware's
brightness mapping (see notes/stock-led-mapping.md)."""
import esphome.codegen as cg
from esphome.components import light, output
import esphome.config_validation as cv
from esphome.const import (
    CONF_BLUE, CONF_CHANNEL, CONF_FREQUENCY, CONF_GREEN, CONF_ID, CONF_INVERTED, CONF_MAX_POWER, CONF_MIN_POWER,
    CONF_OUTPUT_ID, CONF_PIN, CONF_PLATFORM, CONF_POWER_SUPPLY, CONF_RED, CONF_WHITE,
)
from esphome.core import CORE
import esphome.final_validate as fv

DEPENDENCIES = ["output"]
CONF_CURVE = "curve"

hatch_led_ns = cg.esphome_ns.namespace("hatch_led")
HatchLightOutput = hatch_led_ns.class_("HatchLightOutput", light.LightOutput, cg.Component)

CONFIG_SCHEMA = light.RGB_LIGHT_SCHEMA.extend(
    {
        cv.GenerateID(CONF_OUTPUT_ID): cv.declare_id(HatchLightOutput),
        cv.Required(CONF_RED): cv.use_id(output.FloatOutput),
        cv.Required(CONF_GREEN): cv.use_id(output.FloatOutput),
        cv.Required(CONF_BLUE): cv.use_id(output.FloatOutput),
        cv.Required(CONF_WHITE): cv.use_id(output.FloatOutput),
        # Exponent of the intensity curve. Stock default is 2.0 (cloud key "bG" could override it).
        cv.Optional(CONF_CURVE, default=2.0): cv.float_range(min=1.0, max=3.0),
    }
).extend(cv.COMPONENT_SCHEMA)


# The driver writes the LEDC duty registers itself (1/16-step duty, see hatch_led_output.h), and the update feedback
# (components/hatch_rest/hatch_ota.h) takes over high-speed channels 0-3 in this order. So the four outputs must be
# `ledc` outputs on exactly those channels, 12-bit, not inverted and without min_power.
COLOURS = (CONF_RED, CONF_GREEN, CONF_BLUE, CONF_WHITE)
# The stock firmware's duty ceilings (notes/stock-led-mapping.md): the driver scales by max_power, so it must be set
# and never above these (a missing max_power would mean full duty, 2-4 times the stock drive).
STOCK_MAX = {CONF_RED: 0.4997, CONF_GREEN: 0.3747, CONF_BLUE: 0.2497, CONF_WHITE: 0.2497}


def _output_conf(full, ref):
    for conf in full.get("output", []):
        if conf.get(CONF_ID) is not None and conf[CONF_ID].id == ref.id:
            return conf
    return None


def _check_outputs(config):
    full = fv.full_config.get()
    for want, key in enumerate(COLOURS):
        conf = _output_conf(full, config[key])
        if conf is None or conf.get(CONF_PLATFORM) != "ledc":
            raise cv.Invalid(f"hatch_led: '{key}' must be a ledc output", path=[key])
        if conf.get(CONF_CHANNEL) != want:
            raise cv.Invalid(f"hatch_led: the {key} ledc output needs 'channel: {want}' (the order the update feedback uses)", path=[key])
        if conf[CONF_PIN].get(CONF_INVERTED, False) or conf.get(CONF_INVERTED, False) or conf.get(CONF_MIN_POWER, 0) != 0 \
                or CONF_POWER_SUPPLY in conf:
            raise cv.Invalid(f"hatch_led: the {key} ledc output can't be inverted or have min_power or a power_supply", path=[key])
        if CONF_MAX_POWER not in conf or conf[CONF_MAX_POWER] > STOCK_MAX[key] + 1e-6:
            raise cv.Invalid(f"hatch_led: the {key} ledc output needs max_power at most {STOCK_MAX[key]:.2%} (the stock ceiling)", path=[key])
        freq = float(conf[CONF_FREQUENCY])
        if not 80e6 / 8192 < freq <= 80e6 / 4096:
            raise cv.Invalid(f"hatch_led: the {key} ledc output needs a frequency that gives 12-bit duty (9766-19531 Hz)", path=[key])
    return config


FINAL_VALIDATE_SCHEMA = _check_outputs


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_OUTPUT_ID])
    await cg.register_component(var, config)
    await light.register_light(var, config)
    for key, setter in ((CONF_RED, "set_red"), (CONF_GREEN, "set_green"), (CONF_BLUE, "set_blue"), (CONF_WHITE, "set_white")):
        out = await cg.get_variable(config[key])
        cg.add(getattr(var, setter)(out))
    cg.add(var.set_curve(config[CONF_CURVE]))
    chans = [_output_conf(CORE.config, config[key])[CONF_CHANNEL] for key in COLOURS]
    cg.add(var.set_channels(*chans))

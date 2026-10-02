"""Light platform that drives the Hatch Rest's four LED channels with the stock firmware's
brightness mapping (see notes/stock-led-mapping.md)."""
import esphome.codegen as cg
from esphome.components import light, output
import esphome.config_validation as cv
from esphome.const import CONF_BLUE, CONF_GREEN, CONF_OUTPUT_ID, CONF_RED, CONF_WHITE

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


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_OUTPUT_ID])
    await cg.register_component(var, config)
    await light.register_light(var, config)
    for key, setter in ((CONF_RED, "set_red"), (CONF_GREEN, "set_green"), (CONF_BLUE, "set_blue"), (CONF_WHITE, "set_white")):
        out = await cg.get_variable(config[key])
        cg.add(getattr(var, setter)(out))
    cg.add(var.set_curve(config[CONF_CURVE]))

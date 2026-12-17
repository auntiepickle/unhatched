"""cspot Spotify Connect library — ESP-IDF component wrapper.

Compiles cspot + bell as a single ESP-IDF component. Patches ESPHome's
CMake template so EXTRA_COMPONENT_DIRS includes our component directory
and the src component can link against cspot_lib.
"""
import os
import esphome.codegen as cg
import esphome.config_validation as cv
import esphome.build_gen.espidf as _espidf

CODEOWNERS = []
DEPENDENCIES = ["esp32"]
CONFIG_SCHEMA = cv.Schema({})

_COMPONENTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# Patch get_available_components to always include cspot_lib
_orig_get_available = _espidf.get_available_components


def _patched_get_available():
    result = _orig_get_available()
    if result is not None and "cspot_lib" not in result:
        result.append("cspot_lib")
    return result


_espidf.get_available_components = _patched_get_available

# Patch the generate function to add our component directory
_orig_get_cmakelists = _espidf.get_project_cmakelists


def _patched_get_cmakelists(*args, **kwargs):
    content = _orig_get_cmakelists(*args, **kwargs)
    extra_line = f'list(APPEND EXTRA_COMPONENT_DIRS "{_COMPONENTS_DIR}")\n'
    marker = "include($ENV{IDF_PATH}/tools/cmake/project.cmake)"
    if _COMPONENTS_DIR not in content:
        content = content.replace(marker, extra_line + marker)
    return content


_espidf.get_project_cmakelists = _patched_get_cmakelists


async def to_code(config):
    cg.add_define("BELL_CODEC_VORBIS")
    cg.add_define("PB_ENABLE_MALLOC")
    cg.add_define("FMT_HEADER_ONLY")
    cg.add_build_flag("-fexceptions")

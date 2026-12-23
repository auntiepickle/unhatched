#pragma once
#include "esp_timer.h"
#include <cstdint>
namespace esphome { inline uint32_t millis() { return (uint32_t) (esp_timer_get_time() / 1000); } }

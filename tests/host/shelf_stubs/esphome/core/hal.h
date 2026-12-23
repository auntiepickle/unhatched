#pragma once
#include <cstdint>
namespace esphome { inline uint32_t fake_ms = 1000; inline uint32_t millis() { return fake_ms; } }

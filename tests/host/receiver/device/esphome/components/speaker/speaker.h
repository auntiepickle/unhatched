#pragma once
#include <functional>
#include <cstdint>
#include <cstddef>
#include "esphome/core/hal.h"
namespace esphome { namespace audio { struct AudioStreamInfo { AudioStreamInfo(int, int, int) {} }; }
namespace speaker { struct Speaker {      // drains in real time, stops 0.5 s after it has run empty
  std::function<void(uint32_t, int64_t)> cb; double level = 0; uint32_t at = 0, empty_at = 0; bool on = false;
  void drain() { uint32_t n = millis(); double d = (n - at) * 96.0; at = n; if (!on) return; if (d > level) d = level; level -= d; if (cb) cb((uint32_t) (d / 2), 0); if (level > 1) empty_at = n; else if (n - empty_at > 500) on = false; }
  size_t play(const uint8_t *, size_t n) { if (level + n > 288000) return 0; level += n; if (!on) { on = true; empty_at = millis(); } return n; }
  bool is_stopped() { return !on; }
  void add_audio_output_callback(std::function<void(uint32_t, int64_t)> f) { cb = f; }
  void set_audio_stream_info(const audio::AudioStreamInfo &) {} }; } }

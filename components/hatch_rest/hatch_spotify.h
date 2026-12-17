#pragma once
#include <string>
#include "esphome/core/log.h"

namespace hatch_spotify {
static const char *const TAG = "hatch_spotify";

// Spotify Connect state
static bool available_ = false;
static bool playing_ = false;
static std::string device_name_;

inline void setup(const char *name) {
  device_name_ = name;
  ESP_LOGI(TAG, "Spotify Connect stub initialized as '%s'", name);
  ESP_LOGI(TAG, "cspot integration pending — zeroconf advertisement, Vorbis decode, PCM sink");
  // TODO: initialize cspot, start mDNS advertisement, register PCM sink
  // 1. cspot::Session — authenticate via zeroconf (no credentials needed)
  // 2. cspot::Player — Vorbis OGG → PCM samples
  // 3. PCM sink → ESPHome speaker ring buffer (i2s_speaker)
  // 4. mDNS: _spotify-connect._tcp, device_name_
  available_ = true;
}

inline bool is_available() { return available_; }
inline bool is_playing() { return playing_; }
inline const std::string &device_name() { return device_name_; }

}  // namespace hatch_spotify

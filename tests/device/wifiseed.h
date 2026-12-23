#pragma once
// Test code, never in a release. Stores this unit's Wi-Fi name and password where a RELEASE image looks for them,
// so that a release image flashed onto the maintainer's unit joins the home network by itself, as on a tester's
// unit that was set up through the hotspot. A release image has no network compiled in and loads
// wifi::SavedWifiSettings from the fixed preference key 88491487 (wifi_component.cpp, WiFiComponent::start); a build
// with a network compiled in, like hatch-rest.yaml, uses another key and never reads this one.
// The values come from tests/device/wifi_seed.gen.h (gen_wifi_seed.py, from secrets.yaml; not in git).

#include <cstring>

#include "esphome/components/wifi/wifi_component.h"
#include "esphome/core/log.h"
#include "esphome/core/preferences.h"
#include "wifi_seed.gen.h"

namespace wifiseed {

static const char *const TAG = "wifiseed";

inline void store() {
  using namespace esphome;
  auto pref = global_preferences->make_preference<wifi::SavedWifiSettings>(88491487UL, true);
  wifi::SavedWifiSettings want{};
  strncpy(want.ssid, WIFI_SEED_SSID, sizeof(want.ssid) - 1);
  strncpy(want.password, WIFI_SEED_PASSWORD, sizeof(want.password) - 1);

  wifi::SavedWifiSettings have{};
  const bool had = pref.load(&have);
  if (!had || memcmp(&have, &want, sizeof(want)) != 0) {
    pref.save(&want);
    global_preferences->sync();
  }
  wifi::SavedWifiSettings check{};
  const bool ok = pref.load(&check) && memcmp(&check, &want, sizeof(want)) == 0;
  if (ok) {
    ESP_LOGI(TAG, "RESULT: Wi-Fi settings for a release image are stored and read back (%s; name of %u characters, password of %u)",
             had ? "a record existed" : "new record", (unsigned) strlen(want.ssid), (unsigned) strlen(want.password));
  } else {
    ESP_LOGE(TAG, "RESULT: FAILED to store the Wi-Fi settings for a release image: do NOT flash a release image");
  }
}

}  // namespace wifiseed

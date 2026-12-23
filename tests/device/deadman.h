#pragma once
// Test code, never in a release (unhatched.updatetest-generic.yaml). A release-like build on the maintainer's unit,
// with nobody near it: unless someone presses "Keep This Build" within six minutes of a boot, the unit boots the
// image in its other slot again (the build it ran before, which has the home network compiled in). So a build that
// does not come up on the network, or comes up where it cannot be found, undoes itself.

#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"

namespace deadman {

static const char *const TAG = "deadman";
static const uint32_t LIMIT_MS = 6 * 60 * 1000;
static bool kept = false;

inline void keep() {
  kept = true;
  ESP_LOGI(TAG, "RESULT: kept: this build stays until its next boot");
}

inline void check() {
  if (kept || esphome::millis() < LIMIT_MS)
    return;
  const esp_partition_t *other = esp_ota_get_next_update_partition(nullptr);
  esp_err_t err = other == nullptr ? ESP_FAIL : esp_ota_set_boot_partition(other);
  if (err != ESP_OK) {
    ESP_LOGE(TAG, "nobody kept this build, but the other slot cannot be booted (%d); staying", (int) err);
    kept = true;  // do not retry every pass
    return;
  }
  ESP_LOGE(TAG, "nobody kept this build within six minutes: booting the previous build again");
  esphome::delay(300);
  esp_restart();
}

}  // namespace deadman

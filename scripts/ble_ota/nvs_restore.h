// Writes a raw NVS partition image back onto the device's "nvs" partition, to
// restore the Hatch's original cloud identity (NVSC: certs / OWN / WiFi creds).
//
// Flow: OTA a MINIMAL ESPHome build that calls hatch_nvs_restore::restore() once
// at boot, confirm the log line, then push stock over OTA. Stock then boots
// provisioned and brings its cloud shadow up — the state the wireless de-cloud
// unlock needs.
//
// IMPORTANT timing: after this raw partition write, ESPHome's in-RAM NVS cache is
// stale. Do NOT let ESPHome write any preference afterward (it would corrupt the
// image). Use a stripped config — wifi + ota + this lambda only, no entities that
// persist state — and push stock promptly once the restore log appears.
//
// Needs the generated image header (contains secrets; gitignored):
//   python3 gen_nvs_restore_header.py ../../backups/nvs-stock-20261001.bin
#pragma once

#include <cstring>
#include "esp_partition.h"
#include "esp_log.h"
#include "nvs_image.gen.h"  // defines HATCH_NVS_IMG[] and HATCH_NVS_IMG_LEN

namespace hatch_nvs_restore {

inline void restore() {
  static const char *const TAG = "nvs_restore";
  const esp_partition_t *p = esp_partition_find_first(
      ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_NVS, "nvs");
  if (p == nullptr) {
    ESP_LOGE(TAG, "no 'nvs' partition found; aborting");
    return;
  }
  if (HATCH_NVS_IMG_LEN > p->size) {
    ESP_LOGE(TAG, "image %u > partition %u; aborting",
             (unsigned) HATCH_NVS_IMG_LEN, (unsigned) p->size);
    return;
  }
  ESP_LOGW(TAG, "erasing nvs partition at 0x%06x (size %u)",
           (unsigned) p->address, (unsigned) p->size);
  esp_err_t e = esp_partition_erase_range(p, 0, p->size);
  if (e != ESP_OK) {
    ESP_LOGE(TAG, "erase failed: %d", (int) e);
    return;
  }
  e = esp_partition_write(p, 0, HATCH_NVS_IMG, HATCH_NVS_IMG_LEN);
  if (e != ESP_OK) {
    ESP_LOGE(TAG, "write failed: %d", (int) e);
    return;
  }
  // Read back the first 32 bytes as a sanity check (no secrets logged — only a
  // match/mismatch verdict).
  uint8_t chk[32];
  bool ok = (esp_partition_read(p, 0, chk, sizeof(chk)) == ESP_OK) &&
            (memcmp(chk, HATCH_NVS_IMG, sizeof(chk)) == 0);
  ESP_LOGW(TAG, "nvs restore wrote %u bytes, readback %s. PUSH STOCK NOW; "
                "do not let this build persist any preference.",
           (unsigned) HATCH_NVS_IMG_LEN, ok ? "OK" : "MISMATCH");
}

}  // namespace hatch_nvs_restore

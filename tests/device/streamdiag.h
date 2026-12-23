#pragma once
// Test builds only (hatch-rest.streamtest.yaml, never released): stream diagnostics for #56 and #60.
//  - A sampler on core 0 notices when the main loop (core 1) has not come round for 120 ms and, until it does, notes
//    every 2 ms which task core 1 is running. A hold of 150 ms or more is logged with the tasks that ran:
//    "[W][streamdiag] Main loop held 412 ms; core 1 ran: med_read 88%, loopTask 9%, IDLE1 3%". The loop's own
//    components (loopTask) and anything that preempts it are told apart.
//  - beat() is called every loop pass (an interval in the YAML).
//  - The stream reader's test hook and counters live in components/speaker/media_player/hatch_stream_reader.h; the
//    reader placement switch (#56 A/B) in audio_pipeline.h.

#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include "esphome/components/speaker/media_player/audio_pipeline.h"

#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include <cstdio>
#include <cstring>

namespace streamdiag {

static const char *const TAG = "streamdiag";
inline volatile uint32_t loop_beat_ms = 0;
inline volatile uint32_t holds = 0;           // holds of 150 ms or more since boot
inline volatile uint32_t longest_hold_ms = 0;

inline void beat() { loop_beat_ms = esphome::millis(); }

struct Slot {
  TaskHandle_t handle;
  char name[configMAX_TASK_NAME_LEN];
  uint32_t n;
};

inline void sampler(void *) {
  static Slot slots[10];
  uint32_t total = 0, start = 0;
  bool holding = false;
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(2));
    uint32_t beat_ms = loop_beat_ms;
    if (beat_ms == 0)
      continue;  // not started
    uint32_t now = esphome::millis();
    if (now - beat_ms > 120) {
      if (!holding) {
        holding = true;
        start = beat_ms;
        total = 0;
        memset(slots, 0, sizeof(slots));
      }
      TaskHandle_t h = xTaskGetCurrentTaskHandleForCore(1);
      total++;
      for (auto &s : slots) {
        if (s.handle == h) {
          s.n++;
          break;
        }
        if (s.handle == nullptr) {
          s.handle = h;
          const char *nm = h != nullptr ? pcTaskGetName(h) : "?";
          strncpy(s.name, nm != nullptr ? nm : "?", sizeof(s.name) - 1);
          s.n = 1;
          break;
        }
      }
    } else if (holding) {
      holding = false;
      uint32_t held = beat_ms - start;
      if (held < 150 || total == 0)
        continue;
      holds = holds + 1;
      if (held > longest_hold_ms)
        longest_hold_ms = held;
      // the three busiest
      char out[160];
      size_t used = 0;
      out[0] = '\0';
      bool taken[10] = {false};
      for (int k = 0; k < 3; k++) {
        int best = -1;
        for (int i = 0; i < 10; i++) {
          if (slots[i].handle != nullptr && !taken[i] && (best < 0 || slots[i].n > slots[best].n))
            best = i;
        }
        if (best < 0)
          break;
        taken[best] = true;
        int w = snprintf(out + used, sizeof(out) - used, "%s%s %u%%", k ? ", " : "", slots[best].name,
                         (unsigned) (slots[best].n * 100 / total));
        if (w < 0 || (size_t) w >= sizeof(out) - used)
          break;
        used += w;
      }
      ESP_LOGW(TAG, "Main loop held %u ms; core 1 ran: %s", (unsigned) held, out);
    }
  }
}

inline void start() {
  static bool started = false;
  if (started)
    return;
  started = true;
  // core 0, above Wi-Fi (23): it only looks, every 2 ms
  xTaskCreatePinnedToCore(sampler, "streamdiag", 3072, nullptr, configMAX_PRIORITIES - 1, nullptr, 0);
}

}  // namespace streamdiag

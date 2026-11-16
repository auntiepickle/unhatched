// Update feedback (the maintainer, 11-02: the update looked too static). While an update installs, the main loop is
// busy receiving and ESPHome reports progress about once a second, so:
//  - the light breathes blue: a 50 Hz ramp on its own timer, so it stays smooth while the main loop is busy receiving.
//    The light driver is held meanwhile (hatch_led hold()): nothing else writes the LEDs during an update. rc.6 used
//    the LEDC hardware fade here instead; its fade lock raced the light driver's dither timer on the other core and
//    an update with the light dimly lit crashed (docs/ISSUES.md #54). The fade service is no longer installed;
//  - the clock shows a spinner on the first digit beside the percentage, one step per progress call;
//  - after the update reboot, in the daytime, a short two-note chime plays from the card.
// Levels stay far below the stock LED ceilings (blue peaks at 400 of 4096; the firmware's own cap is 1023).
#pragma once
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <sys/stat.h>
#include "driver/ledc.h"
#include "esp_timer.h"
#include "esphome/components/hatch_led/hatch_led_output.h"
#include "esphome/core/hal.h"
#include "hatch_card.h"
#include "hatch_sd.h"

namespace hatch_ota {
// LEDC channels as the light's outputs claim them (unhatched.yaml order): 0 red, 1 green, 2 blue, 3 warm white.
static const ledc_mode_t MODE = LEDC_HIGH_SPEED_MODE;
static const ledc_channel_t BLUE = LEDC_CHANNEL_2;
static const ledc_channel_t OTHERS[3] = {LEDC_CHANNEL_0, LEDC_CHANNEL_1, LEDC_CHANNEL_3};
static const uint32_t DIM = 30, BRIGHT = 400;        // 12-bit duty
static const uint32_t PERIOD_MS = 1900, STEP_MS = 20; // one breath (dim, bright, dim); 50 steps a second
static std::atomic<bool> active{false}, in_tick{false};
static int spin = 0;
static uint32_t phase = 0;
static esp_timer_handle_t timer = nullptr;

// esp_timer task: a triangle between DIM and BRIGHT. Only this timer writes the LEDs while the update runs.
static void tick(void *) {
  in_tick = true;                                    // set before reading active: stop_light() waits on it
  if (active) {
    phase = (phase + STEP_MS) % PERIOD_MS;
    const uint32_t half = PERIOD_MS / 2, p = phase < half ? phase : PERIOD_MS - phase;
    ledc_set_duty(MODE, BLUE, DIM + (BRIGHT - DIM) * p / half);
    ledc_update_duty(MODE, BLUE);
  }
  in_tick = false;
}

inline void begin() {
  esphome::hatch_led::HatchLightOutput::hold(true);  // the light driver lets go of the LEDs first
  if (timer != nullptr) esp_timer_stop(timer);       // an earlier update that failed without a reboot
  for (auto c : OTHERS) { ledc_set_duty(MODE, c, 0); ledc_update_duty(MODE, c); }
  ledc_set_duty(MODE, BLUE, DIM); ledc_update_duty(MODE, BLUE);
  phase = 0; spin = 0; active = true;
  if (timer == nullptr) {
    esp_timer_create_args_t a{};
    a.callback = &tick; a.dispatch_method = ESP_TIMER_TASK; a.name = "hatch_ota_breath";
    esp_timer_create(&a, &timer);
  }
  if (timer != nullptr) esp_timer_start_periodic(timer, STEP_MS * 1000);
}

// The update ended (failed, or done and about to reboot): the light driver gets the LEDs back and shows the light as
// it was. esp_timer_stop() does not wait for a tick already running, so wait for it here (a few microseconds; the
// bound only matters if the tick is preempted for long).
inline void stop_light() {
  if (!active) return;
  active = false;
  if (timer != nullptr) esp_timer_stop(timer);
  for (int k = 0; in_tick && k < 2500; k++) esphome::delayMicroseconds(4);
  ledc_set_duty(MODE, BLUE, 0); ledc_update_duty(MODE, BLUE);
  esphome::hatch_led::HatchLightOutput::hold(false);
}

// TM1652 frame: spinner (the six outer segments in turn) on digit 1, the percentage on digits 3-4.
inline void progress_frame(uint8_t fr[6], int pct) {
  static const uint8_t F[10] = {0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F};
  static const uint8_t SPIN[6] = {0x01, 0x02, 0x04, 0x08, 0x10, 0x20};
  if (pct < 0) pct = 0;
  if (pct > 99) pct = 99;
  fr[0] = 0x08; fr[1] = SPIN[spin++ % 6]; fr[2] = 0x00;
  fr[3] = pct >= 10 ? F[pct / 10] : 0x00; fr[4] = F[pct % 10]; fr[5] = 0x00;
}

// The chime lives on the card under /Playtime (the only place the firmware writes). Generated once: 16 kHz mono,
// A5 then E6, each with a soft attack and a bell-like decay, 0.7 s, peak at 35 % of full scale.
static const char *const CHIME = "sfx/unhatched_chime.wav";
inline bool ensure_chime() {
  char path[96]; snprintf(path, sizeof path, "%s/%s", hatch_card::ROOT, CHIME);
  struct stat st;
  if (stat(path, &st) == 0 && st.st_size > 1000) return true;
  if (!hatch_sd::mount()) return false;
  hatch_card::mkdirs(path);
  FILE *f = fopen(path, "wb");
  if (!f) return false;
  const uint32_t rate = 16000, n = rate * 7 / 10, bytes = n * 2;
  uint8_t h[44];
  auto u32 = [&](int o, uint32_t v) { h[o] = v; h[o + 1] = v >> 8; h[o + 2] = v >> 16; h[o + 3] = v >> 24; };
  auto u16 = [&](int o, uint16_t v) { h[o] = v; h[o + 1] = v >> 8; };
  memcpy(h, "RIFF", 4); u32(4, 36 + bytes); memcpy(h + 8, "WAVEfmt ", 8); u32(16, 16); u16(20, 1); u16(22, 1);
  u32(24, rate); u32(28, rate * 2); u16(32, 2); u16(34, 16); memcpy(h + 36, "data", 4); u32(40, bytes);
  bool ok = fwrite(h, 1, 44, f) == 44;
  int16_t buf[256]; uint32_t k = 0;
  for (uint32_t i = 0; i < n && ok; i++) {
    float t = (float) i / rate, s = 0.0f;
    const float notes[2][2] = {{0.0f, 880.0f}, {0.16f, 1318.5f}};
    for (const auto &nt : notes) {
      float u = t - nt[0];
      if (u < 0) continue;
      float env = (u < 0.006f ? u / 0.006f : 1.0f) * expf(-u / 0.14f);
      s += env * sinf(2.0f * (float) M_PI * nt[1] * u);
    }
    buf[k++] = (int16_t) lroundf(s * 0.35f * 32767.0f / 1.3f);
    if (k == 256 || i == n - 1) { ok = fwrite(buf, 2, k, f) == k; k = 0; }
  }
  fclose(f);
  if (!ok) remove(path);
  return ok;
}
}  // namespace hatch_ota

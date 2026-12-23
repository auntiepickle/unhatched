#pragma once
// Device test for the light driver's 1/16-step duty (components/hatch_led, #55): measures the real PWM high times on
// one LED pin with the MCPWM capture unit, whose timer counts the same 80 MHz APB clock as the LEDC counter, so one
// capture tick = one duty step. Capture only reads the pin (input enable + GPIO-matrix input); the LEDC output on it
// is untouched. Used by hatch-rest.ledcheck.yaml (a test build, never released).
#include <cstdint>
#include "driver/mcpwm_cap.h"
#include "esp_timer.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include "soc/ledc_struct.h"

namespace ledcheck {

static constexpr int N = 96;
static volatile uint32_t pos_[N], neg_[N];
static volatile int np_ = 0, nn_ = 0;

static bool IRAM_ATTR on_pos(mcpwm_cap_channel_handle_t, const mcpwm_capture_event_data_t *e, void *) {
  int i = np_; if (i < N) { pos_[i] = e->cap_value; np_ = i + 1; } return false;
}
static bool IRAM_ATTR on_neg(mcpwm_cap_channel_handle_t, const mcpwm_capture_event_data_t *e, void *) {
  int i = nn_; if (i < N) { neg_[i] = e->cap_value; nn_ = i + 1; } return false;
}

// Logs: the duty register (steps + sixteenths) and the high times of up to N-1 consecutive periods as a histogram.
// Two capture channels on the same pin (rising, falling) so a pulse of a few ticks keeps both edges.
inline void run(int gpio, int channel) {
  static const char *const TAG = "ledcheck";
  const uint32_t reg = LEDC.channel_group[0].channel[channel].duty.duty;
  mcpwm_cap_timer_handle_t t = nullptr;
  mcpwm_cap_channel_handle_t cp = nullptr, cn = nullptr;
  mcpwm_capture_timer_config_t tc = {};
  tc.group_id = 0;
  tc.clk_src = MCPWM_CAPTURE_CLK_SRC_DEFAULT;
  if (mcpwm_new_capture_timer(&tc, &t) != ESP_OK) { ESP_LOGE(TAG, "no capture timer"); return; }
  mcpwm_capture_channel_config_t cc = {};
  cc.gpio_num = gpio; cc.prescale = 1; cc.flags.pos_edge = 1; cc.flags.neg_edge = 0;
  esp_err_t e1 = mcpwm_new_capture_channel(t, &cc, &cp);
  cc.flags.pos_edge = 0; cc.flags.neg_edge = 1;
  esp_err_t e2 = mcpwm_new_capture_channel(t, &cc, &cn);
  if (e1 != ESP_OK || e2 != ESP_OK) {
    ESP_LOGE(TAG, "no capture channels");
    if (cp) mcpwm_del_capture_channel(cp);
    if (cn) mcpwm_del_capture_channel(cn);
    mcpwm_del_capture_timer(t); return;
  }
  mcpwm_capture_event_callbacks_t cb = {};
  cb.on_cap = on_pos; mcpwm_capture_channel_register_event_callbacks(cp, &cb, nullptr);
  cb.on_cap = on_neg; mcpwm_capture_channel_register_event_callbacks(cn, &cb, nullptr);
  np_ = 0; nn_ = 0;
  uint32_t hz = 0; mcpwm_capture_timer_get_resolution(t, &hz);
  mcpwm_capture_channel_enable(cp); mcpwm_capture_channel_enable(cn);
  mcpwm_capture_timer_enable(t); mcpwm_capture_timer_start(t);
  const int64_t t0 = esp_timer_get_time();
  while ((np_ < N || nn_ < N) && esp_timer_get_time() - t0 < 50000) esphome::delayMicroseconds(200);   // ~5 ms
  mcpwm_capture_timer_stop(t); mcpwm_capture_timer_disable(t);
  mcpwm_capture_channel_disable(cp); mcpwm_capture_channel_disable(cn);
  mcpwm_del_capture_channel(cp); mcpwm_del_capture_channel(cn); mcpwm_del_capture_timer(t);

  // Pair each rising edge with the first falling edge after it, within one PWM period (4096 ticks at 80 MHz).
  // An edge latched before the capture timer started reads 0 (11-23 H1: one or two 0-width "pulses" per run made the
  // narrowest width 0 and every real one "wider"): those are skipped.
  uint32_t lo = UINT32_MAX, hi = 0, periods = 0, cnt[8] = {0}, other = 0;
  uint32_t width[N];
  int j = 0;
  for (int i = 0; i < np_; i++) {
    if (pos_[i] == 0) continue;
    while (j < nn_ && (neg_[j] == 0 || (int32_t) (neg_[j] - pos_[i]) < 0)) j++;
    if (j >= nn_) break;
    const uint32_t w = neg_[j] - pos_[i];
    if (w == 0 || w >= 4096) continue;
    width[periods++] = w;
    if (w < lo) lo = w;
    if (w > hi) hi = w;
  }
  for (uint32_t k = 0; k < periods; k++) {
    if (width[k] - lo < 8) cnt[width[k] - lo]++; else other++;
  }
  ESP_LOGI(TAG, "ch%d reg %u = %u + %u/16 steps; capture %u Hz, %d rising %d falling; %u periods: %u ticks x%u, %u x%u, "
           "%u x%u, wider %u (max %u)", channel, (unsigned) reg, (unsigned) (reg >> 4), (unsigned) (reg & 15),
           (unsigned) hz, np_, nn_, (unsigned) periods, (unsigned) lo, (unsigned) cnt[0], (unsigned) lo + 1,
           (unsigned) cnt[1], (unsigned) lo + 2, (unsigned) cnt[2], (unsigned) (other + cnt[3] + cnt[4] + cnt[5] + cnt[6] + cnt[7]),
           (unsigned) hi);
  // The pattern of the first 32 periods (which ones are one tick longer), for the 16-period cycle.
  char pat[40] = {0};
  for (uint32_t k = 0; k < periods && k < 32; k++) pat[k] = width[k] == lo ? '.' : width[k] == lo + 1 ? '+' : '#';
  ESP_LOGI(TAG, "ch%d pattern %s", channel, pat);
}

}  // namespace ledcheck

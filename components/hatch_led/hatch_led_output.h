#pragma once

#include <atomic>
#include <cmath>

#include "esp_timer.h"

#include "esphome/components/light/light_output.h"
#include "esphome/components/light/light_state.h"
#include "esphome/components/output/float_output.h"
#include "esphome/core/component.h"
#include "esphome/core/helpers.h"

// Drives the Hatch Rest's R/G/B/W LEDC channels the way the stock firmware does
// (reverse-engineered, notes/stock-led-mapping.md):
//
//   out = colour * ( k + (1 - k) * intensity^G )        colour stays LINEAR, the curve is on intensity only
//
// with G = 2.0 and a per-channel floor k, so the lowest brightness is still visibly on. The result
// (0..1) goes to the four float outputs, whose max_power carries the stock scale factors
// (R 1/2, G 3/8, B 1/4, W 1/4 of full duty) - those are the most the stock firmware ever drives.
//
// ESPHome's generic rgbw light instead applies gamma 2.8 to colour*brightness with no floor, which made
// 15 % look like stock's 1 % and crushed the weaker component of every mixed colour.
namespace esphome::hatch_led {

class HatchLightOutput final : public light::LightOutput, public Component {
 public:
  void set_red(output::FloatOutput *o) { this->red_ = o; }
  void set_green(output::FloatOutput *o) { this->green_ = o; }
  void set_blue(output::FloatOutput *o) { this->blue_ = o; }
  void set_white(output::FloatOutput *o) { this->white_ = o; }
  void set_curve(float g) { this->curve_ = g; }

  light::LightTraits get_traits() override {
    auto traits = light::LightTraits();
    // Colour OR warm white, never both (separate emitters; same behaviour as before).
    traits.set_supported_color_modes({light::ColorMode::RGB, light::ColorMode::WHITE});
    return traits;
  }

  void setup_state(light::LightState *state) override { this->state_ = state; }

  void setup() override {
    esp_timer_create_args_t a{};
    a.callback = &HatchLightOutput::dither_tick_;
    a.arg = this;
    a.dispatch_method = ESP_TIMER_TASK;
    a.name = "hatch_dither";
    esp_timer_create(&a, &this->timer_);
    instance_ = this;
  }

  // While an update installs, it owns the LEDs (components/hatch_rest/hatch_ota.h): this driver writes nothing until
  // hold(false). The dither timer stops and a tick in progress is waited out first, so the update's writes never run
  // beside this driver's (rc.6 crashed in an update with the light dimly lit: docs/ISSUES.md #54). The update's own
  // breathing timer runs in the same esp_timer task as the dither, so the two never run at the same time anyway.
  // hold(false) writes the light's current levels again at once.
  static void hold(bool h) {
    held_ = h;
    auto *self = instance_;
    if (self == nullptr) return;
    bool got = false;
    for (int k = 0; !(got = !self->busy_.exchange(true)) && k < 2000; k++) delayMicroseconds(4);
    if (h && self->timer_ != nullptr) { esp_timer_stop(self->timer_); self->dithering_ = false; }
    if (!h) {
      // The update wrote the LEDC channels directly, so the outputs' remembered duties are stale and an unchanged
      // level would be skipped: zero them through the outputs first, then write the real levels.
      output::FloatOutput *outs[4] = {self->red_, self->green_, self->blue_, self->white_};
      for (auto *o : outs) if (o != nullptr) o->set_level(0.0f);
      // The update's last write left duty_start pending on blue; ESPHome skips a write until that latches at the end of
      // the PWM period (about 51 us), so wait one period or the repaint's blue would be dropped.
      delayMicroseconds(60);
      self->apply_();
    }
    if (got) self->busy_ = false;                      // never release a flag a running tick still owns
  }

  void write_state(light::LightState *state) override {
    this->state_ = state;
    const auto &v = state->current_values;
    float i = v.get_state() * v.get_brightness();      // get_state() fades 0..1 on turn on/off
    float r = 0, g = 0, b = 0, w = 0;
    if (v.get_color_mode() == light::ColorMode::WHITE) {
      w = v.get_white();
    } else {
      const float cb = v.get_color_brightness();
      r = v.get_red() * cb; g = v.get_green() * cb; b = v.get_blue() * cb;
    }
    const bool with_blue = b > 0.0f;
    // Stock floors, in 1/65535 of the channel value (red and green are raised when blue is lit).
    this->target_[0] = this->map_(r, i, with_blue ? 333.0f : 203.0f);
    this->target_[1] = this->map_(g, i, with_blue ? 273.0f : 238.0f);
    this->target_[2] = this->map_(b, i, 405.0f);
    this->target_[3] = this->map_(w, i, 355.0f);
    // The dither timer may be mid-update; wait for it (it holds the flag for a few microseconds at most).
    for (int k = 0; this->busy_.exchange(true) && k < 500; k++) delayMicroseconds(4);
    if (!held_) this->apply_();                        // held: keep the targets, write them after the update
    this->busy_ = false;
  }

  // Low levels are only a few dozen duty steps of 4095, so one step is a visible jump (3-5 %). While any
  // channel is that low, a 1 kHz timer alternates between the two neighbouring steps (first-order sigma-delta,
  // far above flicker frequencies), which gives fractional steps and smooth dimming. It used to run the whole
  // main loop flat out (HighFrequencyLoopRequester); with an effect and animations that took a full core at
  // inherited priority 18-23 and starved audio decoding (docs/ISSUES.md #21). rc.7 moved it to a task on core 1
  // (#55); stream starts then stalled the main loop for up to 3 s (#56), so 0.1.0 and the 0.1.1 line keep this
  // timer (core 0), and #55 is open again for card MP3s.
  static void dither_tick_(void *arg) {
    auto *self = static_cast<HatchLightOutput *>(arg);
    if (self->busy_.exchange(true)) return;            // write_state is updating; the next tick catches up
    if (!held_ && self->dithering_) self->apply_();
    self->busy_ = false;
  }
  float get_setup_priority() const override { return setup_priority::HARDWARE; }

  // Extra multiplier (0..1) on the light output, for effects that want to dim the LEDs without
  // touching the light's state (Audio Reactive). 1.0 = no change.
  void set_modulation(float m) {
    if (m < 0.0f) m = 0.0f;
    if (m > 1.0f) m = 1.0f;
    if (m == this->modulation_) return;
    this->modulation_ = m;
    if (this->state_ != nullptr) this->write_state(this->state_);
  }
  float get_modulation() const { return this->modulation_; }

 protected:
  float map_(float colour, float intensity, float floor16) const {
    if (colour <= 0.0f || intensity <= 0.0f) return 0.0f;
    const float k = floor16 / 65535.0f;
    float out = colour * (k + (1.0f - k) * powf(intensity, this->curve_));
    const float lowest = colour * k;                   // modulation never goes below the stock floor
    out *= this->modulation_;
    return out < lowest ? lowest : out;
  }

  void apply_() {
    output::FloatOutput *outs[4] = {this->red_, this->green_, this->blue_, this->white_};
    bool need = false;
    for (int c = 0; c < 4; c++) {
      const float cap = outs[c]->get_max_power();     // stock scale factor; the output applies it
      const float counts = this->target_[c] * cap * MAX_DUTY;
      if (counts <= 0.0f || counts >= DITHER_BELOW || cap <= 0.0f) {
        this->acc_[c] = 0.0f;
        outs[c]->set_level(this->target_[c]);
        continue;
      }
      need = true;
      float n = floorf(counts);
      this->acc_[c] += counts - n;
      if (this->acc_[c] >= 1.0f) { this->acc_[c] -= 1.0f; n += 1.0f; }
      float level = n / (cap * MAX_DUTY);             // pre-cap level that lands exactly on duty step n
      outs[c]->set_level(level > 1.0f ? 1.0f : level);
    }
    if (need != this->dithering_ && this->timer_ != nullptr) {
      this->dithering_ = need;
      if (need) esp_timer_start_periodic(this->timer_, 1000); else esp_timer_stop(this->timer_);
    }
  }

  static constexpr float MAX_DUTY = 4095.0f;          // 12-bit LEDC
  static constexpr float DITHER_BELOW = 400.0f;       // above ~10 % duty one step is < 0.25 %: not visible
  float target_[4] = {0, 0, 0, 0};
  float acc_[4] = {0, 0, 0, 0};
  std::atomic<bool> dithering_{false};
  esp_timer_handle_t timer_{nullptr};
  std::atomic<bool> busy_{false};
  static inline std::atomic<bool> held_{false};
  static inline HatchLightOutput *instance_{nullptr};

  output::FloatOutput *red_{nullptr};
  output::FloatOutput *green_{nullptr};
  output::FloatOutput *blue_{nullptr};
  output::FloatOutput *white_{nullptr};
  light::LightState *state_{nullptr};
  float curve_{2.0f};
  float modulation_{1.0f};
};

}  // namespace esphome::hatch_led

#pragma once

#include <atomic>
#include <cmath>

#include "hal/ledc_ll.h"
#include "soc/ledc_struct.h"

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
// (0..1) is scaled by the four outputs' max_power, the stock scale factors (R 1/2, G 3/8, B 1/4, W 1/4 of
// full duty) - those are the most the stock firmware ever drives - and written to the LEDC channels in 1/16 steps.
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

  // The LEDC channels (high-speed group, unhatched.yaml order; light.py checks the outputs are those channels).
  void set_channels(uint8_t r, uint8_t g, uint8_t b, uint8_t w) {
    this->chan_[0] = r; this->chan_[1] = g; this->chan_[2] = b; this->chan_[3] = w;
  }

  // After the LEDC outputs (HARDWARE), before the light state (HARDWARE - 1), which writes the first state.
  float get_setup_priority() const override { return setup_priority::HARDWARE - 0.5f; }

  void setup() override {
    instance_ = this;
    this->ready_ = true;
    this->apply_();
  }

  // While an update installs, it owns the LEDs (components/hatch_rest/hatch_ota.h): this driver writes nothing until
  // hold(false), so the update's writes never run beside this driver's (rc.6 crashed in an update with the light
  // dimly lit, its dither timer writing on the other core: docs/ISSUES.md #54). There is no timer any more; every
  // write comes from the main loop, as the update's do. hold(false) writes the light's current levels again at once.
  static void hold(bool h) {
    held_ = h;
    auto *self = instance_;
    if (self == nullptr || h) return;
    for (int c = 0; c < 4; c++) self->last_[c] = UINT32_MAX;   // the update wrote the channels: write all four again
    self->apply_();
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
    this->apply_();                                    // held: keeps the targets, written after the update
  }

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

  // Low levels are only a few dozen duty steps of 4095, so one step is a visible jump (3-5 %). The LEDC duty
  // register has four fraction bits below the 12-bit step (ESP32 TRM, LEDC_HSCHn_DUTY_REG: "the least four bits ...
  // represent the decimal part"): the hardware lengthens k of every 16 PWM periods by one step, so the output averages
  // n + k/16 steps, repeating at 19531 / 16 = 1.2 kHz, far above flicker. ESP-IDF's ledc_set_duty() always writes
  // those bits as zero, so this driver writes the channel registers itself (the same sequence as
  // ledc_set_duty_with_hpoint() + ledc_update_duty(), keeping ESPHome's hpoint) and the outputs only keep their
  // max_power (the stock scale factors). History of the smoothing: the main loop ran flat out
  // (HighFrequencyLoopRequester), which starved audio decoding (#21); then a 1 kHz esp_timer alternated whole
  // steps, which on core 0 slowed the card's MP3 decoder below real time with the light dim (#55); rc.7's task on
  // core 1 instead came with stream-start stalls of the main loop up to 3 s (#56). Now nothing runs between writes.
  void apply_() {
    if (!this->ready_ || held_) return;
    output::FloatOutput *outs[4] = {this->red_, this->green_, this->blue_, this->white_};
    for (int c = 0; c < 4; c++) {
      const float cap = outs[c]->get_max_power();     // the stock scale factor
      float sixteenths = roundf(this->target_[c] * cap * MAX_DUTY * 16.0f);
      const float most = floorf(cap * MAX_DUTY) * 16.0f;
      if (!(sixteenths >= 0.0f)) sixteenths = 0.0f;   // also NaN: never an undefined cast into the register
      if (sixteenths > most) sixteenths = most;
      const auto duty = static_cast<uint32_t>(sixteenths);
      if (duty == this->last_[c]) continue;
      write_duty_(this->chan_[c], duty);
      this->last_[c] = duty;
    }
  }

  // One channel: duty in 1/16 steps (register bits 24:4 = steps, 3:0 = sixteenths). Waits for a previous update to
  // latch first (duty_start clears at the end of the PWM period, about 51 us); bounded, since a stopped LEDC timer
  // would never clear it.
  static void write_duty_(uint8_t channel, uint32_t duty) {
    auto &ch = LEDC.channel_group[LEDC_HIGH_SPEED_MODE].channel[channel];
    for (int k = 0; ch.conf1.duty_start && k < 120; k++) delayMicroseconds(1);
    ch.duty.duty = duty;
    ledc_ll_set_fade_param(&LEDC, LEDC_HIGH_SPEED_MODE, static_cast<ledc_channel_t>(channel), 1, 1, 0, 1);
    ch.conf0.sig_out_en = 1;
    ch.conf1.duty_start = 1;
  }

  static constexpr float MAX_DUTY = 4095.0f;          // 12-bit LEDC
  float target_[4] = {0, 0, 0, 0};
  uint32_t last_[4] = {UINT32_MAX, UINT32_MAX, UINT32_MAX, UINT32_MAX};
  uint8_t chan_[4] = {0, 1, 2, 3};
  bool ready_{false};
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

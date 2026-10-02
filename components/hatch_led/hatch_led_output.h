#pragma once

#include <cmath>

#include "esphome/components/light/light_output.h"
#include "esphome/components/light/light_state.h"
#include "esphome/components/output/float_output.h"
#include "esphome/core/component.h"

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

class HatchLightOutput final : public light::LightOutput {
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
    this->red_->set_level(this->map_(r, i, with_blue ? 333.0f : 203.0f));
    this->green_->set_level(this->map_(g, i, with_blue ? 273.0f : 238.0f));
    this->blue_->set_level(this->map_(b, i, 405.0f));
    this->white_->set_level(this->map_(w, i, 355.0f));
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

  output::FloatOutput *red_{nullptr};
  output::FloatOutput *green_{nullptr};
  output::FloatOutput *blue_{nullptr};
  output::FloatOutput *white_{nullptr};
  light::LightState *state_{nullptr};
  float curve_{2.0f};
  float modulation_{1.0f};
};

}  // namespace esphome::hatch_led

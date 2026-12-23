// Stereo 16-bit PCM at any rate -> 48 kHz mono, linear interpolation. The speaker plays 44.1 kHz at half
// speed on this hardware, so everything is brought to 48 kHz before it gets there.
// Plain C++ with no platform headers: tests/host builds it.
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace hatch_resample {

class StereoToMono48 {
 public:
  explicit StereoToMono48(uint32_t in_rate = 44100, int32_t gain_q15 = 32768) { configure(in_rate, gain_q15); }

  void configure(uint32_t in_rate, int32_t gain_q15) {
    step_ = ((uint64_t) in_rate << 32) / 48000u;
    gain_ = gain_q15;
    reset();
  }
  void reset() { pos_ = 0; prev_ = 0; }

  // Largest number of output samples `frames` input frames can produce.
  size_t max_out(size_t frames) const { return (size_t) ((((uint64_t) frames << 32) / step_) + 2); }

  // `in`: interleaved L,R. Returns the number of mono samples written to `out`.
  size_t process(const int16_t *in, size_t frames, int16_t *out, size_t out_cap) {
    size_t n = 0;
    if (frames == 0) return 0;
    // A position in [k, k+1) lies between input sample k-1 and k; sample -1 is the last one of the previous call.
    while (n < out_cap) {
      const uint64_t idx = pos_ >> 32;
      if (idx >= frames) break;
      const int32_t a = idx == 0 ? prev_ : mono(in, (size_t) idx - 1);
      const int32_t b = mono(in, (size_t) idx);
      const int32_t frac = (int32_t) ((pos_ & 0xffffffffu) >> 17);        // Q15
      int32_t v = a + (((b - a) * frac) >> 15);
      v = (v * gain_) >> 15;
      out[n++] = (int16_t) (v > 32767 ? 32767 : v < -32768 ? -32768 : v);
      pos_ += step_;
    }
    if ((pos_ >> 32) >= frames) {
      pos_ -= (uint64_t) frames << 32;
      prev_ = mono(in, frames - 1);
    }
    return n;
  }

 private:
  static int32_t mono(const int16_t *in, size_t i) { return ((int32_t) in[2 * i] + (int32_t) in[2 * i + 1]) >> 1; }
  uint64_t step_ = 0, pos_ = 0;
  int32_t prev_ = 0, gain_ = 32768;
};

}  // namespace hatch_resample

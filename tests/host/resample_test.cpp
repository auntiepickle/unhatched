#include "hatch_resample.h"
#include <cmath>
#include <cstdio>
#include <vector>
int main() {
  int fails = 0;
  for (int chunk : {1, 7, 256, 441, 1000}) {
    hatch_resample::StereoToMono48 rs(44100, 32768);
    const int secs = 2, total = 44100 * secs;
    std::vector<int16_t> out; std::vector<int16_t> in(chunk * 2), o(rs.max_out(chunk));
    for (int pos = 0; pos < total; pos += chunk) {
      int n = pos + chunk > total ? total - pos : chunk;
      for (int i = 0; i < n; i++) { int16_t v = (int16_t) lrint(12000 * sin(2 * M_PI * 1000.0 * (pos + i) / 44100.0)); in[2*i] = v; in[2*i+1] = v; }
      size_t w = rs.process(in.data(), n, o.data(), o.size());
      if (w > rs.max_out(n)) { printf("overflow\n"); fails++; }
      out.insert(out.end(), o.begin(), o.begin() + w);
    }
    // length: 2 s -> 96000 samples; tone: 1 kHz at 48 kHz, compare against the ideal (one input sample of delay)
    double err = 0; int cnt = 0;
    for (size_t k = 100; k < out.size(); k++) { double t = (double) k / 48000.0 - 1.0 / 44100.0; double e = out[k] - 12000 * sin(2 * M_PI * 1000.0 * t); err += e * e; cnt++; }
    double rms = sqrt(err / cnt);
    bool ok = llabs((long long) out.size() - 96000) <= 2 && rms < 60;
    printf("chunk %4d: %zu samples (want 96000), rms error %.1f of 12000 -> %s\n", chunk, out.size(), rms, ok ? "ok" : "FAIL");
    if (!ok) fails++;
  }
  // small out_cap: input must not be lost (caller retries with the rest) -> here just check no overrun and continuity of count
  { hatch_resample::StereoToMono48 rs(44100, 16384); int16_t in[512] = {0}, o[4]; size_t w = rs.process(in, 256, o, 4); printf("capped: %zu\n", w); if (w != 4) fails++; }
  // gain 0.5 and stereo downmix
  { hatch_resample::StereoToMono48 rs(48000, 16384); int16_t in[8] = {1000, 3000, 1000, 3000, 1000, 3000, 1000, 3000}, o[8]; size_t w = rs.process(in, 4, o, 8); printf("48k passthrough: %zu samples, last %d (want 1000)\n", w, o[w-1]); if (w != 4 || o[w-1] != 1000) fails++; }
  printf(fails ? "FAILED\n" : "ALL OK\n");
  return fails;
}

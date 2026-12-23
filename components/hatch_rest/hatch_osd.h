// On-screen feedback for the Hatch's 4-digit display: any change (volume, brightness,
// colour, effect, sound, display mode, gestures, toots, messages from HA) shows briefly, then the display goes
// back to whatever it was doing. Short texts (<= 4 chars) show still and centred; longer ones scroll once.
#pragma once
#include <cmath>
#include <string>
#include "esphome/core/hal.h"

namespace hatch_osd {
// Everything for the clock's chip goes through here: it takes a frame only after some idle time (3 ms).
// One that comes too soon is lost, and after a lost brightness frame the clock can stay dark.
template<typename Uart> void send(Uart *uart, const uint8_t *frame, size_t n) {
  static uint32_t sent = 0;
  const uint32_t since = esphome::micros() - sent;
  if (since < 5000) esphome::delay((5000 - since) / 1000 + 1);
  uart->write_array(frame, n); uart->flush();
  sent = esphome::micros();
}
static std::string text;            // what to show
static uint32_t start_ms = 0, until_ms = 0;
static uint32_t boot_quiet_until = 8000;   // ignore the burst of state restores right after boot

// 7-segment ASCII font, index = c - 32; DP bit dropped.
static const uint8_t FONT[96] = {
    0x00, 0x86, 0x22, 0x7e, 0x6d, 0xd2, 0x46, 0x20, 0x29, 0x0b, 0x21, 0x70, 0x10, 0x40, 0x80, 0x52,
    0x3f, 0x06, 0x5b, 0x4f, 0x66, 0x6d, 0x7d, 0x07, 0x7f, 0x6f, 0x09, 0x0d, 0x61, 0x48, 0x43, 0xd3,
    0x5f, 0x77, 0x7c, 0x39, 0x5e, 0x79, 0x71, 0x3d, 0x76, 0x30, 0x1e, 0x75, 0x38, 0x15, 0x37, 0x3f,
    0x73, 0x6b, 0x33, 0x6d, 0x78, 0x3e, 0x3e, 0x2a, 0x76, 0x6e, 0x5b, 0x39, 0x64, 0x0f, 0x23, 0x08,
    0x02, 0x5f, 0x7c, 0x58, 0x5e, 0x7b, 0x71, 0x6f, 0x74, 0x10, 0x0c, 0x75, 0x30, 0x14, 0x54, 0x5c,
    0x73, 0x67, 0x50, 0x6d, 0x78, 0x1c, 0x1c, 0x14, 0x76, 0x6e, 0x5b, 0x46, 0x30, 0x70, 0x01, 0x00};

static const uint32_t STEP_MS = 280;   // scroll speed

inline void show(const std::string &t, uint32_t hold_ms = 1500) {
  uint32_t now = esphome::millis();
  if (now < boot_quiet_until || t.empty()) return;
  text = t; start_ms = now;
  uint32_t scroll = t.size() > 4 ? (uint32_t) (t.size() + 1) * STEP_MS : 0;
  until_ms = now + hold_ms + scroll;
}
inline bool active() { return (int32_t) (esphome::millis() - until_ms) < 0; }

// Fill a TM1652 frame (0x08 + 4 digits + colon byte) with the current text. Returns false when nothing to show.
inline bool frame(uint8_t fr[6]) {
  if (!active()) return false;
  std::string t = text; size_t off = 0;
  if (t.size() > 4) {                                  // scroll: hold the start briefly, then move one char per step
    uint32_t el = esphome::millis() - start_ms;
    off = el < 600 ? 0 : (el - 600) / STEP_MS;
    if (off > t.size() - 4) off = t.size() - 4;
  }
  fr[0] = 0x08; fr[5] = 0;
  size_t n = t.size() - off < 4 ? t.size() - off : 4;
  int pad = t.size() > 4 ? 0 : (4 - (int) n) / 2;
  for (int k = 0; k < 4; k++) fr[1 + k] = 0;
  for (size_t k = 0; k < n; k++) {
    unsigned char ch = (unsigned char) t[off + k];
    if (ch >= 'a' && ch <= 'z') ch = ch - 'a' + 'A';
    fr[1 + pad + k] = (ch >= 32 && ch < 128) ? (FONT[ch - 32] & 0x7F) : 0;
  }
  return true;
}

inline std::string pct(char letter, float v) {        // "U 40", "b 30", "U100"
  int p = (int) lroundf(v * 100.0f); if (p < 0) p = 0; if (p > 100) p = 100;
  char b[8]; snprintf(b, sizeof b, p >= 100 ? "%c%d" : "%c %d", letter, p); return b;
}

// A short colour name for the display from an RGB colour (hue buckets), or WARM for warm white.
inline std::string colour_name(float r, float g, float b, bool white) {
  if (white) return "WARM";
  float mx = fmaxf(r, fmaxf(g, b)), mn = fminf(r, fminf(g, b));
  if (mx <= 0) return "OFF";
  if (mx - mn < 0.12f * mx) return "WHIT";
  float h;
  if (mx == r) h = 60.0f * fmodf((g - b) / (mx - mn), 6.0f);
  else if (mx == g) h = 60.0f * ((b - r) / (mx - mn) + 2.0f);
  else h = 60.0f * ((r - g) / (mx - mn) + 4.0f);
  if (h < 0) h += 360.0f;
  if (h < 15 || h >= 345) return "RED";
  if (h < 45) return "ORNG";
  if (h < 70) return "YELO";
  if (h < 150) return "GRN";
  if (h < 195) return "TEAL";
  if (h < 250) return "BLUE";
  if (h < 290) return "LAV";
  return "PINK";
}
}  // namespace hatch_osd

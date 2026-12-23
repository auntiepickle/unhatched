// The lights of the schedule, the sleep timer, the clock's brightness and the ring at night. Plain C++, tested on a computer
// (tests/host/evening_run.sh); unhatched.yaml does what they say.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <initializer_list>

namespace hatch_evening {

// A light as the schedule keeps it: "15 ff4d8c" (percent, color), "30 white", and with "off " in front no light, so that the
// choice is still there when it is switched on again.
struct Light {
  bool on, white;
  int percent;
  float r, g, b;                                           // 0..1
};
inline bool read_light(const char *text, Light *out) {
  Light l{true, false, 0, 1, 1, 1};
  if (strncmp(text, "off ", 4) == 0) { l.on = false; text += 4; }
  char colour[8];
  int end = 0;
  unsigned rgb;
  if (sscanf(text, "%3d %7s%n", &l.percent, colour, &end) != 2 || text[end] || l.percent < 1 || l.percent > 100) return false;
  if (strcmp(colour, "white") == 0) {
    l.white = true;
  } else {
    if (strlen(colour) != 6 || strspn(colour, "0123456789abcdefABCDEF") != 6 || sscanf(colour, "%x", &rgb) != 1 || rgb == 0) return false;
    l.r = (rgb >> 16) / 255.0f; l.g = (rgb >> 8 & 255) / 255.0f; l.b = (rgb & 255) / 255.0f;
  }
  *out = l;
  return true;
}
// What the text says; when it says nothing usable, the light the schedule has always had.
inline Light light_or(const char *text, const char *usual) {
  Light l{};
  if (!read_light(text, &l)) read_light(usual, &l);
  return l;
}

// "Off in 30 minutes". It runs here and not on the phone, so the phone may go to sleep, too.
class Timer {
 public:
  enum Step { NOTHING, SHOW, END, DROP };                  // SHOW: another minute has passed. DROP: there is nothing left to turn off

  void set(int minutes, uint32_t now) { on_ = minutes > 0; end_ = now + (uint32_t) minutes * 60000u; shown_ = minutes; used_ = set_ = now; }
  int left(uint32_t now) const {                           // minutes, rounded up
    const int32_t ms = (int32_t) (end_ - now);
    return !on_ || ms <= 0 ? 0 : (int) ((ms + 59999) / 60000);
  }
  // Every second. `in_use`: something is on that the timer will turn off.
  Step tick(uint32_t now, bool in_use) {
    for (At *a : {&dark_, &sound_}) if (now - a->ms > 60000) a->known = false;      // or it would count again when millis() comes round
    if (!on_) return NOTHING;
    if ((int32_t) (end_ - now) <= 0) { on_ = false; return in_use ? END : DROP; }
    // Turned off by hand: the timer must not cut off what is started an hour later. Two minutes, because a playlist
    // needs a while to start.
    if (in_use) used_ = now;
    else if (now - used_ > 120000) { on_ = false; return DROP; }
    if (left(now) == shown_) return NOTHING;
    shown_ = left(now);
    return SHOW;
  }

  // The clock is told to go dark (it may be already: a nap, and nobody turned it on again) and a sound begins, within a minute of
  // each other: a night or a nap, whoever started it (a scene, Home Assistant, a hand). A timer from the evening must not cut
  // that off. One of the last ten minutes stays: it was set for it, or after it, and a lullaby that hands over to the night's
  // sound five minutes later says both things once more. True: end the timer.
  bool dark(uint32_t now) { dark_ = {true, now}; return night(sound_, now); }
  bool sound(uint32_t now) { sound_ = {true, now}; return night(dark_, now); }

 private:
  struct At { bool known = false; uint32_t ms = 0; };
  bool night(At other, uint32_t now) const { return on_ && other.known && now - other.ms < 60000 && now - set_ > 600000; }
  bool on_ = false;
  uint32_t end_ = 0, used_ = 0, set_ = 0;
  At dark_, sound_;
  int shown_ = 0;
};
inline Timer timer;

// The clock chip's brightness steps, dimmest first .
inline uint8_t clock_step(float percent) {
  static const uint8_t STEP[21] = {0x88, 0x84, 0x8c, 0x82, 0x8a, 0x86, 0x8e, 0x4e, 0xce, 0x2e, 0xae, 0x6e, 0xee, 0x1e, 0x9e, 0x5e, 0xde, 0x3e, 0xbe, 0x7e, 0xfe};
  const int i = (int) (percent / 5.0f + 0.5f);
  return STEP[!(percent > 0) ? 0 : i > 20 ? 20 : i];
}

// Double tap, triple tap and hold on the ring. While the clock is dark they do nothing, so that nobody skips or stops the night's
// sound by accident, unless the family wants them then, too. What turns the clock on again always works: it is dark then,
// and whoever turned it off with the ring could not get it back.
inline bool ring_works(const char *action, bool clock_on, bool at_night) {
  return clock_on || at_night || strcmp(action, "Clock On/Off") == 0 || strcmp(action, "Wake Up") == 0;
}

}  // namespace hatch_evening

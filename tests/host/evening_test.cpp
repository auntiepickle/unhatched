// Host test for components/hatch_rest/hatch_evening.h. Run: tests/host/evening_run.sh
#include "hatch_evening.h"
#include <cmath>
#include <cstdlib>
#include <string>
using namespace hatch_evening;
static int bad = 0;
static void ok(const char *what, bool good) { if (!good) bad++; printf("%s %s\n", good ? "ok  " : "FAIL", what); }
int main() {
  Light l;
  ok("a color", read_light("15 ff4d8c", &l) && l.on && !l.white && l.percent == 15 && l.r == 1.0f && l.g > 0.30f && l.g < 0.31f && l.b > 0.54f && l.b < 0.56f);
  ok("white", read_light("30 white", &l) && l.on && l.white && l.percent == 30);
  ok("off keeps the choice", read_light("off 100 00FF00", &l) && !l.on && l.percent == 100 && l.g == 1.0f && l.r == 0);
  for (const char *t : {"", "off", "off ", "15", "0 white", "101 white", "-5 white", "15 000000", "15 ff4d8", "15 ff4d8c0", "15 ff4d8c x", "15 whitee", "15 gg0000", "x", "15  ", "999999999999 white", "15 0xff00", "15 -ff000", "off off 15 white"})
    if (read_light(t, &l)) { bad++; printf("FAIL takes \"%s\"\n", t); }
  srand(1);
  for (int i = 0; i < 200000; i++) { std::string t; for (int n = rand() % 20; n > 0; n--) t += "off 0123white\xff%s"[rand() % 16]; if (read_light(t.c_str(), &l) && (l.percent < 1 || l.percent > 100)) bad++; }
  ok("nonsense gives the usual light", light_or("nonsense", "15 ff4d8c").percent == 15 && light_or("", "30 white").white && light_or("20 white", "15 ff4d8c").percent == 20);

  for (uint32_t t0 : {5000u, 0xFFFFFFFFu - 600000u, 0x7FFFFFFFu - 600000u}) {
    Timer t; uint32_t now = t0; int shows = 0, ended = -1, dropped = -1;
    ok("not set: nothing", t.tick(now, true) == Timer::NOTHING && t.left(now) == 0);
    auto run = [&](int seconds, int off_from = 1 << 30, int on_from = 1 << 30) { shows = 0; ended = dropped = -1; const uint32_t start = now; for (int s = 0; s < seconds; s++, now += 1000) { auto r = t.tick(now, s < off_from || s >= on_from); if (r == Timer::SHOW) shows++; if (r == Timer::END && ended < 0) ended = (now - start) / 1000; if (r == Timer::DROP && dropped < 0) dropped = (now - start) / 1000; } };
    t.set(30, now); ok("30 minutes are shown as 30", t.left(now) == 30);
    run(4000); ok("it ends once, after 30 minutes, and counts each minute", ended == 1800 && dropped < 0 && shows == 29 && t.left(now) == 0);
    t.set(480, now); run(28900); ok("eight hours", ended == 28800);
    t.set(30, now); run(600); t.set(60, now); run(4000); ok("set again: from now on", ended == 3600);
    t.set(30, now); run(600); t.set(0, now); run(4000); ok("taken back", ended < 0 && dropped < 0);
    t.set(30, now); run(4000, 300); ok("turned off by hand: it goes away", ended < 0 && dropped >= 420 && dropped <= 422);
    t.set(30, now); run(4000, 300, 400); ok("another sound after a moment: it stays", ended == 1800);
    t.set(1, now); run(100, 30); ok("nothing on at the end", ended < 0 && dropped == 60);
  }
  for (uint32_t t0 : {1000000u, 0xFFFFFFFFu - 3000000u, 0x7FFFFFFFu - 3000000u}) {
    const uint32_t m = 60000;
    { Timer t; ok("a start with a dark clock is no night", !t.dark(t0) && !t.sound(t0 + 5000)); }
    { Timer t; t.set(60, t0); ok("the night's sound, then the clock is told to go dark: the old timer ends", !t.sound(t0 + 35 * m) && t.dark(t0 + 35 * m + 12000)); }
    { Timer t; t.set(60, t0); ok("the clock first, then the sound", !t.dark(t0 + 35 * m) && t.sound(t0 + 35 * m + 20000)); }
    { Timer t; t.dark(t0); t.set(90, t0 + 330 * m); ok("dark since the nap: the night counts all the same", !t.sound(t0 + 380 * m) && t.dark(t0 + 380 * m + 12000)); }
    { Timer t; t.set(60, t0); ok("only the clock goes dark: the timer stays", !t.dark(t0 + 35 * m) && !t.sound(t0 + 37 * m)); }
    { Timer t; t.set(60, t0); ok("only another sound: the timer stays", !t.sound(t0 + 10 * m) && !t.sound(t0 + 20 * m)); }
    { Timer t; t.set(30, t0); ok("a timer set just before is meant for the night", !t.sound(t0 + m) && !t.dark(t0 + m + 3000)); }
    { Timer t; t.sound(t0); t.dark(t0 + 12000); t.set(60, t0 + m); ok("set after bedtime: the lullaby's hand-over does not end it", !t.sound(t0 + 320000) && !t.dark(t0 + 321000)); }
    { Timer t; ok("no timer, nothing to end", !t.sound(t0 + 35 * m) && !t.dark(t0 + 35 * m)); }
    for (uint32_t days : {20, 30, 45, 49, 50}) {
      Timer t; t.dark(t0); t.tick(t0 + 2 * m, false);
      const uint32_t later = t0 + days * 86400000u; t.set(60, later); ok("weeks after the last dark clock, a new sound ends nothing", !t.sound(later + 20 * m));
    }
  }
  ok("the clock's steps", clock_step(1) == 0x88 && clock_step(0) == 0x88 && clock_step(50) == 0xae && clock_step(100) == 0xfe && clock_step(500) == 0xfe && clock_step(NAN) == 0x88);
  ok("the ring by day", ring_works("Next Sound", true, false) && ring_works("Everything Off", true, true));
  ok("the ring at night", !ring_works("Next Sound", false, false) && !ring_works("Everything Off", false, false) && !ring_works("", false, false) && ring_works("Pause/Resume", false, true));
  ok("the way out of the night", ring_works("Clock On/Off", false, false) && ring_works("Wake Up", false, false) && !ring_works("Start Bedtime", false, false));
  puts(bad ? "FAIL" : "all right");
  return bad ? 1 : 0;
}

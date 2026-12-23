// Host test for the Spotify receiver: the real hatch_spotify_cspot.cc, SpircHandler, TrackQueue and TrackPlayer against a pretend
// Spotify (receiver/fake.cpp) whose tracks are tones of eight seconds. It shows what is played, for how long and when the end
// is reported, with tracks that cannot be had, skips, pauses and lists that overlap. Threads of this computer, so not the
// device's timing. Run: tests/host/receiver_run.sh [scenario ...]
#include <cstdio>
#include <cstring>
#include <functional>
#include <thread>
#include "esp_timer.h"
#include "receiver/fake.h"
#include "hatch_spotify_cspot.h"
#include "hatch_spotify_lists.h"
static uint32_t ms() { return (uint32_t) (esp_timer_get_time() / 1000); }
static uint32_t t0;
static void sink(int level, const char *m) { if (level <= 3) printf("%7.2f  %s\n", (ms() - t0) / 1000.0, m); }
static void say(const std::string &m) { printf("%7.2f  >>> %s\n", (ms() - t0) / 1000.0, m.c_str()); }
static std::map<std::string, std::string> names;           // the title Spotify gives a track -> its number here
static std::string track(char c, int n) {
  char id[23];
  snprintf(id, sizeof id, "1111111111111111111%c%02d", c, n);
  auto b = hatch_lists::id_bytes(id);
  const std::string hex = hatch_lists::hex(b.data(), b.size());
  names["Track " + hex.substr(28)] = std::to_string(n);
  if (c == '6') fake_unavailable.insert(hex);
  return id;
}
static std::string good(int n) { return track('5', n); }
static std::string gone(int n) { return track('6', n); }   // taken down, or not in this country
static const std::string A = std::string(21, '7') + "A", B = std::string(21, '7') + "B";

struct Expect { std::string tracks; double heard_from, heard_to; int ends, frames; int state; };

int main(int argc, char **argv) {
  extern int64_t fake_t0;
  setvbuf(stdout, nullptr, _IOLBF, 0);
  fake_t0 = esp_timer_get_time() - 100000000; t0 = ms();
  const std::string what = argc > 1 ? argv[1] : "";
  const double at = argc > 2 ? atof(argv[2]) : 0;
  std::vector<std::pair<double, std::function<void()>>> script;
  auto when = [&](double t, const char *words, std::function<void()> f) { script.push_back({t, [=] { say(words); f(); }}); };
  auto play_b = [] { hatch_spotify_cspot_play_list(B.c_str()); };
  auto pause = [] { hatch_spotify_cspot_cancel_list(); hatch_spotify_cspot_request_pause(); };
  auto next = [] { hatch_spotify_cspot_skip(true); };
  double length = 30;
  // tracks heard, seconds of sound, ends reported, frames sent to Spotify at most, the state at the end (2 connected, 3 playing)
  Expect e{"1 2", 15.5, 16.5, 1, 12, 2};
  if (what == "all-good") fake_lists[A] = {good(1), good(2)};
  else if (what == "second-gone") { fake_lists[A] = {good(1), gone(2), good(3)}; e.tracks = "1 3"; length = 35; }
  else if (what == "first-gone") { fake_lists[A] = {gone(1), gone(2), good(3)}; e = {"3", 7.5, 8.5, 1, 12, 2}; }
  else if (what == "middle-gone") { fake_lists[A] = {good(1), good(2), good(3), gone(4), good(5), good(6)}; e = {"1 2 3 5 6", 39.5, 40.5, 1, 18, 2}; length = 50; }
  else if (what == "all-gone") { fake_lists[A] = {gone(1), gone(2)}; e = {"", 0, 0, -1, 12, 2}; }
  else if (what == "last-gone") { fake_lists[A] = {good(1), gone(2)}; fake_lists[B] = {good(3), good(4)}; when(24, "list B is tapped", play_b); e = {"1 3 4", 23.5, 24.5, 2, 18, 2}; length = 47; }
  else if (what == "ends-while-loading") { fake_lists[A] = {good(1)}; fake_lists[B] = {good(3), good(4)}; fake_resolve_ms = 2500; when(12, "list B is tapped", play_b); e = {"1 3 4", 23.5, 24.5, -1, 18, 2}; length = 45; }      // whether A's end is still told depends on the moment
  else if (what == "second-list") { fake_lists[A] = {good(1)}; fake_lists[B] = {good(3)}; when(1.5, "list B is tapped while A loads", play_b); e = {"3", 7.5, 8.5, 1, 12, 2}; }
  else if (what == "list-over") { fake_lists[A] = {good(1), good(2), good(3)}; fake_lists[B] = {good(4), good(5), good(6)}; when(at, "list B is tapped", play_b); e = {"?4 5 6", 0, 99, 1, 20, 2}; length = at + 32; }
  else if (what == "app-changes-list") { fake_lists[A] = {good(1), good(2), good(3)}; when(at, "the app puts 7 and 8 after 1", [=] { fake_app_load({good(1), good(7), good(8)}, 0); }); e = {"1 7 8", 22.5, 25.5, 1, 20, 2}; length = 40; }
  else if (what == "back-at-end") { fake_lists[A] = {good(1), good(2)}; when(17, "back", [] { hatch_spotify_cspot_skip(false); }); e = {"1 2", 19, 21.5, 1, 14, 2}; length = 40; }
  else if (what == "next-on-last") { fake_lists[A] = {good(1)}; when(8, "next, on the last track", next); e = {"1", 3, 4.5, 1, 10, 2}; }
  else if (what == "skip-onto") { fake_lists[A] = {good(1), good(2), gone(3), good(4)}; when(8, "next, and the one after it is gone", next); e = {"1 2 4", 19, 20.5, 1, 14, 2}; length = 40; }
  else if (what == "skip-slow") { fake_lists[A] = {good(1), good(2), gone(3), good(4), good(5)}; when(8, "next, on a slow network", [=] { fake_open_ms = 3500; next(); }); e = {"1 2 4 5", 26.5, 28.5, 1, 16, 2}; length = 48; }
  else if (what == "pause-blocked") { fake_lists[A] = {good(1), good(2), good(3)}; when(8, "pause, and sending to Spotify hangs", [=] { fake_send_block_ms = 25000; pause(); }); e = {"1", 3, 4, 0, 10, 2}; length = 36; }
  else if (what == "pause-loading") { fake_lists[A] = {good(1), good(2), good(3)}; fake_lists[B] = {good(4)}; fake_resolve_ms = 2500; when(8, "list B is tapped", play_b); when(9, "pause while it loads", pause); e = {"1", 3, 4.5, 0, 12, 2}; length = 25; }
  else if (what == "stop-after") { fake_lists[A] = {good(1), good(2), good(3)}; when(8, "stop after this track", [] { hatch_spotify_cspot_stop_after_track(); }); e = {"1 2", 7.5, 8.6, 1, 14, 2}; }
  else if (what == "app-second-gone") { fake_lists[A] = {good(1), good(2)}; fake_open_ms = 2600; when(10, "the app starts 7, 8 (gone), 9", [] { fake_app_load({good(7), gone(8), good(9)}); }); e = {"1 7 9", 19, 25, 1, 16, 2}; length = 42; }
  else if (what == "app-last-gone") { fake_lists[A] = {good(1)}; when(8, "the app starts 7, 8 (gone)", [] { fake_app_load({good(7), gone(8)}); }); e = {"1 7", 10, 14, 1, 16, 2}; length = 40; }
  else if (what == "stop-slow") { fake_lists[A] = {good(1), good(2)}; fake_send_block_ms = 300; when(at, "Stop, while the start is still being reported", [=] { fake_send_block_ms = 0; pause(); }); e = {"?", 0, 1.3, 0, 10, 2}; length = at + 5; }
  else if (what == "stop-at") { fake_lists[A] = {good(1), good(2)}; when(at, "Stop", pause); e = {"?", 0, 0, 0, 10, 2}; length = at + 5; }
  else { puts("no such scenario"); return 2; }

  hatch_lists::Login l; l.user = "u"; l.kind = 1; l.secret = {1, 2, 3};
  auto p = hatch_lists::pack(l);
  hatch_spotify_cspot_setup("H", 80, 0, sink);
  hatch_spotify_cspot_give_login(p.data(), p.size());
  when(0.3, "list A is started", [] { hatch_spotify_cspot_play_list(A.c_str()); });
  int state = -1, list = -1, ends = 0;
  uint32_t heard = 0, heard_after_cancel = 0, read_at = ms(), sound_at = 0;
  std::string title, tracks;
  bool audible = false;
  static uint8_t buf[960000];
  for (double t = 0; t < length; t = (ms() - t0) / 1000.0) {
    usleep(10000);
    for (auto &s : script) if (s.second && t > s.first) { auto f = std::move(s.second); s.second = nullptr; f(); }
    const uint32_t now = ms();
    if (hatch_spotify_cspot_state() == HATCH_SPOTIFY_PLAYING) {      // the main loop, 96 bytes a millisecond
      const size_t n = hatch_spotify_cspot_read_pcm(buf, (now - read_at) * 96);
      heard += n;
      if (what == "stop-at" && t > at + 0.05) heard_after_cancel += n;
      if (n && !audible) { audible = true; say("  [sound]"); }
      if (n) sound_at = now;
    }
    read_at = now;
    if (audible && now - sound_at > 700) { audible = false; say("  [silence]"); }
    if (int s = hatch_spotify_cspot_state(); s != state) say("  state " + std::to_string(state = s));
    if (int s = hatch_spotify_cspot_list_state(); s != list) say("  list state " + std::to_string(list = s));
    char name[96];
    if (hatch_spotify_cspot_track(name, sizeof name) && title != name) { title = name; if (!title.empty()) { tracks += (tracks.empty() ? "" : " ") + names[title]; say("  now " + names[title]); } }
    if (hatch_spotify_cspot_take_ended()) { ends++; say("  ended"); }
  }
  const double seconds = (what == "stop-at" ? heard_after_cancel : heard) / 96000.0;
  const bool ends_so = e.tracks[0] == '?' && tracks.size() + 1 >= e.tracks.size() && tracks.compare(tracks.size() + 1 - e.tracks.size(), std::string::npos, e.tracks, 1) == 0;      // "?4 5": at the end 4 and 5
  const bool ok = (tracks == e.tracks || ends_so) && seconds >= e.heard_from && seconds <= e.heard_to && (e.ends < 0 || ends == e.ends) && fake_notifies <= e.frames && state == e.state;
  printf("%s %s%s: tracks %s, %.1f s of sound, %d ends, %d frames, state %d\n", ok ? "ok  " : "FAIL", what.c_str(), argc > 2 ? argv[2] : "", tracks.c_str(), seconds, ends, (int) fake_notifies, state);
  fflush(stdout);
  _exit(ok ? 0 : 1);
}

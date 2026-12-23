// Host test for the speaker's whole way: the real receiver (against the pretend Spotify of receiver_test.cpp), the real
// hatch_spotify.h and hatch_shelf.h, put together as unhatched.yaml does it. The card's loop, the speaker and the Sound select
// are models, below. It shows who has the speaker at the end. Run: tests/host/receiver_run.sh night-...
#include <cstdio>
#include <cstring>
#include <functional>
#include <map>
#include <unistd.h>
#include "receiver/fake.h"
#include "hatch_spotify.h"
#include "hatch_shelf.h"
static uint32_t ms() { return (uint32_t) (esp_timer_get_time() / 1000); }
static uint32_t t0;
static double T() { return (ms() - t0) / 1000.0; }
static void sink(int level, const char *m) { if (level <= 3) printf("%7.2f  %s\n", T(), m); }
static void say(const std::string &m) { printf("%7.2f  >>> %s\n", T(), m.c_str()); }
static std::string track(char c, int n) { char id[23]; snprintf(id, sizeof id, "1111111111111111111%c%02d", c, n); auto b = hatch_lists::id_bytes(id); if (c == '6') fake_unavailable.insert(hatch_lists::hex(b.data(), b.size())); return id; }
static const std::string A = std::string(21, '7') + "A", B = std::string(21, '7') + "B";
static esphome::speaker::Speaker spk;
// ---- sd_sound + sd_takeover + hatch_sd::player, as in unhatched.yaml ----
static std::string sound = "Off", pending, story;      // story: what happened, in letters: S Spotify takes the speaker, W Water, Q quiet by hand
 static bool card = false, fading = false, stream = false; static double water_at = 0; static uint32_t pend_at = 0, fade_at = 0;
static void set_sound(const std::string &o) { sound = o; say("Sound = " + o); if (o != "Off") hatch_shelf::chosen(); else hatch_shelf::turned_off(); if (o == "Off") { pending.clear(); if (card) { fading = true; fade_at = ms(); } } else { pending = o; pend_at = ms(); } }
static void card_step() {
  if (!pending.empty() && (card || spk.is_stopped() || ms() - pend_at > 1500)) { pending.clear(); card = true; fading = false; story += "W"; water_at = T(); say("  [card loop on]"); }
  if (card && fading && ms() - fade_at > 1500) { card = fading = false; say("  [card loop off]"); }
  if (card) { static uint8_t z[960]; spk.play(z, sizeof z); }
}
int main(int argc, char **argv) {
  extern int64_t fake_t0; setvbuf(stdout, nullptr, _IOLBF, 0);
  fake_t0 = esp_timer_get_time() - 100000000; t0 = ms();
  const std::string what = argc > 1 ? argv[1] : ""; double length = 24;
  std::vector<std::pair<double, std::function<void()>>> script;
  auto when = [&](double t, const char *w, std::function<void()> f) { script.push_back({t, [=] { say(w); f(); }}); };
  auto tap = [](const std::string &id) { return [id] { hatch_spotify_cspot_play_list(id.c_str()); }; };
  auto stop = [] { hatch_shelf::chosen(); if (hatch_spotify::owns_speaker()) hatch_spotify_cspot_request_pause(); set_sound("Off"); };
  fake_lists[A] = {track('5', 1), track('5', 2), track('5', 3)}; fake_lists[B] = {track('5', 4), track('5', 5)};
  if (what == "night-tap-over-list") { when(0.3, "tap A", tap(A)); fake_resolve_ms = 2500; when(9, "tap B", tap(B)); when(argc > 2 ? atof(argv[2]) : 9.5, "choose Water while B loads", [] { set_sound("Water"); }); }
  else if (what == "night-tap-tap-stop") { fake_resolve_ms = 2500; when(0.3, "tap A", tap(A)); when(1.5, "tap B", tap(B)); when(2.0, "Stop", stop); }
  else if (what == "night-tap-tap-water") { fake_resolve_ms = 2500; when(0.3, "tap A", tap(A)); when(1.5, "tap B", tap(B)); when(2.0, "choose Water", [] { set_sound("Water"); }); }
  // on_announcement: the script sound_cut_off
  auto stream_on = [] { stream = true; pending.clear(); if (card) { card = fading = false; say("  [card loop off, at once]"); } const std::string was = sound; hatch_shelf::by_stream = true; set_sound("Off"); hatch_shelf::by_stream = false; hatch_shelf::cut_off(was.c_str(), true); };
  auto stream_off = [] { stream = false; };
  const double arg = argc > 2 ? atof(argv[2]) : 0;
  auto bedtime = [] { hatch_shelf::bedtime = B; if (hatch_shelf::begin_night()) set_sound("Off"); else set_sound("Water"); };
  if (what == "night-over-music") { hatch_shelf::minutes = 0; when(0.3, "tap A", tap(A)); when(9, "BEDTIME, list B", bedtime); length = 45; }
  else if (what == "night-empty-over-music") { hatch_shelf::minutes = 0; for (int i = 10; i < 30; i++) fake_lists[A].push_back(track('5', i)); fake_lists[B] = {}; when(0.3, "tap A", tap(A)); when(9, "BEDTIME, list B is empty", bedtime); length = 45; }
  else if (what == "night-water-in-fade") { when(0.3, "tap A", tap(A)); fake_resolve_ms = 2500; when(9, "tap B", tap(B)); when(9.4, "BEDTIME without a list: Water", [] { set_sound("Water"); }); length = 40; }
  else if (what == "night-pause-in-stall") { hatch_shelf::minutes = 0; when(0.3, "BEDTIME, list B", bedtime); when(4.9, "the network gets very slow", [] { fake_open_ms = 60000; }); when(argc > 2 ? atof(argv[2]) : 30, "paused by hand", [] { hatch_spotify_cspot_request_pause(); }); length = 55; }
  else if (what == "night-announcement") { hatch_shelf::minutes = 0; when(0.3, "BEDTIME, list B", bedtime); when(12, "an announcement plays for 2 s", stream_on); when(14, "it is over", stream_off); length = 30; }
  else if (what == "night-two-announcements") { hatch_shelf::minutes = 0; when(0.3, "BEDTIME, list B", bedtime); when(12, "an announcement plays for 2 s", stream_on); when(14, "it is over", stream_off); when(14 + arg, "another one, 3 s", stream_on); when(17 + arg, "it is over", stream_off); length = 26 + arg; }
  else if (what == "night-other-list") { hatch_shelf::minutes = 0; for (int i = 10; i < 30; i++) fake_lists[B].push_back(track('5', i)); when(0.3, "BEDTIME, list B", bedtime); when(63, "tap A on the page", tap(A)); length = 76; }
  else if (what == "night-again-over-story") { hatch_shelf::minutes = 0; when(0.3, "BEDTIME, list B", bedtime); when(12, "a story begins", stream_on); when(20, "BEDTIME again, which stops the story", [=] { bedtime(); }); when(20.3, "the story has stopped", stream_off); length = 35; }
  else if (what == "night-water-at-start") { fake_send_block_ms = argc > 3 ? atoi(argv[3]) : 300; when(0.3, "tap A", tap(A)); when(arg, "choose Water while A begins", [] { set_sound("Water"); }); length = arg + 6; }
  else if (what == "night-late-list") { hatch_shelf::minutes = 0; fake_open_ms = atoi(argv[2]); fake_send_block_ms = argc > 3 ? atoi(argv[3]) : 300; when(0.3, "BEDTIME, list B, a very slow network", bedtime); length = 68; }
  hatch_lists::Login l; l.user = "u"; l.kind = 1; l.secret = {1, 2, 3}; auto p = hatch_lists::pack(l);
  spk.add_audio_output_callback([](uint32_t f, int64_t) { hatch_spotify::player.played += f; });
  hatch_spotify_cspot_setup("H", 80, 0, sink); hatch_spotify_cspot_give_login(p.data(), p.size());
  int state = -1, st = -1; uint32_t slow = 0;
  while (T() < length) {
    usleep(10000);
    for (auto &s : script) if (s.second && T() > s.first) { auto f = std::move(s.second); s.second = nullptr; f(); }
    spk.drain(); card_step();
    if (!card && sound != "Off" && pending.empty()) set_sound("Off");
    if (auto back = hatch_shelf::cut_tick(true, card || stream || hatch_spotify_cspot_state() == HATCH_SPOTIFY_PLAYING); !back.empty()) set_sound(back);
    switch (hatch_spotify::player.tick(&spk, card || stream)) {
      case hatch_spotify::TAKE: story += "S"; say("  *** Spotify TAKES the speaker"); pending.clear(); if (card) { card = fading = false; say("  [card loop off, at once]"); } if (sound != "Off") set_sound("Off"); break;
      case hatch_spotify::RELEASE: say("  release"); break; default: break; }
    if (int s = hatch_spotify_cspot_state(); s != state) say("  receiver state " + std::to_string(state = s));
    if (hatch_spotify::player.st != st) { static const char *N[] = {"IDLE", "TAKING", "ACTIVE", "LINGER", "YIELDED"}; st = hatch_spotify::player.st; say(std::string("  player ") + N[st]); }
    if (ms() - slow >= 250) { slow = ms(); auto w = hatch_shelf::night_tick(hatch_spotify_cspot_state() == HATCH_SPOTIFY_PLAYING, card || stream); if (w == hatch_shelf::SOUND) { say("  === night: SOUND"); set_sound("Water"); } if (w == hatch_shelf::QUIET) { story += "Q"; say("  === night: QUIET"); } }
  }
  // ---- what should have happened: the story, then Water on or off, then whether Spotify still plays ----
  static const std::map<std::string, std::string> EXPECT = {
      {"night-tap-over-list", "SW on -"}, {"night-tap-tap-stop", " off -"}, {"night-tap-tap-water", "W on -"}, {"night-over-music", "SW on -"}, {"night-empty-over-music", "SW on -"},
      {"night-water-in-fade", "SW on -"}, {"night-pause-in-stall", "SQ off -"}, {"night-announcement", "SW on -"},
      {"night-two-announcements", "SWW on -"}, {"night-other-list", "S off Spotify"}, {"night-again-over-story", "SS off Spotify"}, {"night-water-at-start", "*W on -"}, {"night-late-list", "*W on -"}};
  const std::string is = story + (card ? " on " : " off ") + (hatch_spotify_cspot_state() == HATCH_SPOTIFY_PLAYING ? "Spotify" : "-");
  const auto want = EXPECT.find(what);
  const bool whole = what != "night-over-music" || (water_at > 28.5 && water_at < 32);      // both tracks of the list, 8 s each, from 12.7 on
  const bool in_time = what == "night-late-list" && is == "S off Spotify" && sound == "Off";      // the list came before the minute was over: fine, too
  const bool good = in_time || whole && want != EXPECT.end() && (want->second == is || want->second[0] == '*' && is.size() >= want->second.size() - 1 && is.compare(is.size() + 1 - want->second.size(), std::string::npos, want->second, 1) == 0) && (card ? sound == "Water" : sound == "Off");
  printf("%s %s%s: %s (Sound %s)\n", good ? "ok  " : "FAIL", what.c_str(), argc > 2 ? argv[2] : "", is.c_str(), sound.c_str());
  fflush(stdout); _exit(good ? 0 : 1);
}

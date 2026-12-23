// Host test for components/hatch_rest/hatch_shelf.h: the nights, the page's requests and what is kept, against a pretend
// receiver and a pretend flash. Run: tests/host/shelf_run.sh
#include "hatch_shelf.h"
#include <cstdlib>
#include <functional>
using esphome::fake_ms;

// ---- the receiver, as hatch_spotify_cspot.cc behaves ----
static struct { bool ready, login; int state; std::string now, ids; bool playing, ended, cancelled, stop_after; uint32_t audio, starts_at, track_ends_at; int on_start; std::string news, account; uint32_t version; std::vector<uint8_t> login_out; int login_what; } R;
extern "C" {
bool hatch_spotify_cspot_play_list(const char *id) { if (!R.ready || !hatch_lists::is_id(id)) return false; if (!R.login) { R.state = HATCH_LIST_NO_LOGIN; return true; } R.state = HATCH_LIST_CONNECTING; R.now = id; R.cancelled = false; return true; }
int hatch_spotify_cspot_list_state(void) { return R.cancelled ? HATCH_LIST_IDLE : R.state; }
void hatch_spotify_cspot_cancel_list(void) { if (R.state == HATCH_LIST_CONNECTING || R.state == HATCH_LIST_LOADING) R.cancelled = true; }
void hatch_spotify_cspot_skip(bool) {}
bool hatch_spotify_cspot_now(char *id, size_t n) { snprintf(id, n, "%s", R.playing ? R.now.c_str() : ""); return R.playing; }
void hatch_spotify_cspot_stop_after_track(void) { R.stop_after = R.playing; }
bool hatch_spotify_cspot_take_ended(void) { bool e = R.ended; R.ended = false; return e; }
uint32_t hatch_spotify_cspot_last_audio_ms(void) { return R.audio; }
void hatch_spotify_cspot_want_library(void) {}
void hatch_spotify_cspot_give_shelf(const char *ids) { R.ids = ids; }
char *hatch_spotify_cspot_dup_news(uint32_t *v) { if (*v == R.version) return nullptr; *v = R.version; return strdup(R.news.c_str()); }
char *hatch_spotify_cspot_dup_account(void) { return R.account.empty() ? nullptr : strdup(R.account.c_str()); }
void hatch_spotify_cspot_give_login(const uint8_t *, size_t n) { R.login = n > 0; }
int hatch_spotify_cspot_take_login(uint8_t *out, size_t, size_t *n) { int w = R.login_what; R.login_what = 0; if (w == 1) { memcpy(out, R.login_out.data(), R.login_out.size()); *n = R.login_out.size(); } return w; }
bool hatch_spotify_cspot_has_login(void) { return R.login; }
void hatch_spotify_cspot_forget(void) { R.login = false; R.login_what = 2; }
void hatch_spotify_cspot_request_pause(void) { R.playing = false; }
}
static int bad = 0;
static void ok(const char *what, bool good) { if (!good) bad++; printf("%s %s\n", good ? "ok  " : "FAIL", what); }

// ---- one night: the firmware's 250 ms loop, with something happening at given seconds ----
struct Result { int sound_at = -1, quiet_at = -1; bool list_heard = false, list_on_at_end = false; };
static int other_from = -1, other_to = -1;               // seconds in which something else plays, and Spotify pauses for it
static Result night(std::function<void(int)> each_second, int seconds, int starts_after = 12, bool other = false, bool was_playing = false) {
  R.state = 0; R.playing = was_playing; R.ended = R.cancelled = R.stop_after = false; R.audio = was_playing ? fake_ms : 0; R.starts_at = 0;
  Result out; bool loop_on = false;
  fake_ms += 100000;
  if (was_playing) R.audio = fake_ms - 50;
  const uint32_t t0 = fake_ms;
  if (!hatch_shelf::begin_night()) { out.sound_at = 0; loop_on = true; }      // the YAML starts the sound at once
  for (int tick = 0; tick < seconds * 4; tick++) {
    const int s = tick / 4;
    if (tick % 4 == 0) each_second(s);
    if (starts_after >= 0 && s == starts_after && tick % 4 == 0 && (R.state == HATCH_LIST_CONNECTING || R.state == HATCH_LIST_LOADING)) { R.state = 0; if (!R.cancelled) { R.playing = true; R.ended = false; } R.cancelled = false; }
    if (R.playing && !(R.audio == 1)) R.audio = fake_ms;
    if (R.stop_after && s % 300 == 299) { R.stop_after = false; R.playing = false; R.ended = true; }      // a story ends every five minutes
    const bool also = s >= other_from && s < other_to;
    if (also) R.playing = false;
    auto w = hatch_shelf::night_tick(R.playing, other || also || loop_on);
    if (w == hatch_shelf::SOUND) { if (out.sound_at < 0) out.sound_at = s; loop_on = true; }
    if (w == hatch_shelf::QUIET) out.quiet_at = s;
    if (R.playing && s >= starts_after) out.list_heard = true;
    fake_ms += 250;
  }
  (void) t0;
  out.list_on_at_end = R.playing;
  hatch_shelf::night = false; hatch_shelf::night_tick(false, false);
  return out;
}

static int request(http_method m, std::map<std::string, std::string> args, std::string *body = nullptr, bool header = true) {
  AsyncWebServerRequest r; r.m = m; r.path = "/playlists"; r.args = std::move(args); if (header) r.headers["X-Hatch"] = "1";
  esphome::web_server_base::fake_base.handler->handleRequest(&r);
  if (body) *body = r.body;
  return r.code;
}

int main() {
  const std::string a(22, 'a'), b(22, 'b'), c(22, 'c'), pic(40, 'f');
  R.ready = true;
  hatch_shelf::setup();
  // ---- the page ----
  std::string body;
  ok("an empty shelf", request(HTTP_GET, {}, &body) == 200 && body == "{\"login\":false,\"state\":\"\",\"now\":\"\",\"bedtime\":\"\",\"minutes\":30,\"max\":24,\"lists\":[]}");
  ok("a page from elsewhere is refused", request(HTTP_POST, {{"do", "forget"}}, nullptr, false) == 403);
  ok("nonsense is refused", request(HTTP_POST, {{"do", "add"}, {"id", "short"}, {"name", "x"}}) == 400 && request(HTTP_POST, {{"do", "add"}, {"id", a}}) == 400 && request(HTTP_POST, {}) == 400 && request(HTTP_POST, {{"do", "bedtime"}, {"id", b}, {"minutes", "30"}}) == 400 && request(HTTP_PUT, {}) == 405);
  ok("a list is added", request(HTTP_POST, {{"do", "add"}, {"id", a}, {"name", "Say \"hi\"\n"}, {"image", pic}}, &body) == 200 && body.find("{\"id\":\"" + a + "\",\"name\":\"Say \\\"hi\\\" \",\"image\":\"" + pic + "\"}") != std::string::npos);
  ok("a bad cover is left out", request(HTTP_POST, {{"do", "add"}, {"id", c}, {"name", "C"}, {"image", "\"><script>"}}, &body) == 200 && body.find("script") == std::string::npos);
  request(HTTP_POST, {{"do", "bedtime"}, {"id", a}, {"minutes", "0"}});
  hatch_shelf::loop(); const int writes = fake_writes; hatch_shelf::loop();
  ok("written once", writes == 2 && fake_writes == 2 && R.ids == a + c);
  hatch_shelf::shelf.clear(); hatch_shelf::bedtime.clear(); hatch_shelf::minutes = 30; hatch_shelf::setup();
  ok("still there after a restart", hatch_shelf::shelf.size() == 2 && hatch_shelf::bedtime == a && hatch_shelf::minutes == 0);
  R.news = hatch_lists::to_lines({{b, "Hatch: B", "", false}}); R.version++; hatch_shelf::loop();
  ok("a list named for the Hatch comes by itself", hatch_shelf::shelf.size() == 3 && hatch_shelf::shelf[2].by_name && R.ids == a + c + b);
  request(HTTP_POST, {{"do", "bedtime"}, {"id", b}, {"minutes", "30"}});
  R.login = true; request(HTTP_POST, {{"do", "forget"}}); hatch_shelf::loop();
  ok("signed out: it goes, what was picked stays, and so does the sound at bedtime", hatch_shelf::shelf.size() == 2 && hatch_shelf::bedtime.empty() && !fake_flash.count("login"));
  R.login_out = {1, 2, 3}; R.login_what = 1; hatch_shelf::loop();
  ok("a login goes to flash", fake_flash["login"] == std::string("\1\2\3"));
  for (int i = 0; i < 30; i++) request(HTTP_POST, {{"do", "add"}, {"id", std::string(20, 'x') + char('A' + i / 10) + char('0' + i % 10)}, {"name", std::string(80, 'n')}, {"image", pic}}, &body);
  ok("no more than there is room for", hatch_shelf::shelf.size() == 24 && request(HTTP_POST, {{"do", "add"}, {"id", b}, {"name", "B"}}) == 409);
  request(HTTP_GET, {}, &body); ok("a full shelf fits the room made for it", body.size() < 200 + hatch_lists::json_room(hatch_shelf::shelf));
  ok("the account is not known yet", request(HTTP_GET, {{"all", "1"}}, &body) == 200 && body == "{\"known\":false,\"lists\":[]}");

  // ---- the nights ----
  hatch_shelf::bedtime = a; hatch_shelf::minutes = 30; R.login = true;
  auto nothing = [](int) {};
  Result r = night(nothing, 3000);
  ok("30 minutes of stories, the last one to its end, then the sound", r.list_heard && r.sound_at >= 1800 && r.sound_at < 2110);
  r = night(nothing, 120, -1); ok("the list never starts: the sound within about a minute", !r.list_heard && r.sound_at >= 60 && r.sound_at <= 62);
  r = night([](int s) { if (s == 5) R.state = HATCH_LIST_NO_ANSWER; }, 60, -1); ok("Spotify is away: the sound at once", r.sound_at == 5);
  r = night([](int s) { if (s == 7) R.state = HATCH_LIST_EMPTY; }, 60, -1); ok("the list is gone: the sound at once", r.sound_at == 7);
  R.login = false; r = night(nothing, 60); ok("nobody signed in: the sound at once", r.sound_at == 0);
  R.login = true; R.ready = false; r = night(nothing, 60); ok("just plugged in: the sound at once", r.sound_at == 0); R.ready = true;
  r = night([](int s) { if (s == 40) R.state = HATCH_LIST_LOADING; }, 200, 90); ok("the list comes too late: the sound stays, and the list keeps quiet", r.sound_at >= 60 && r.sound_at <= 62 && !r.list_heard && !r.list_on_at_end);
  r = night([](int s) { if (s == 600) { R.playing = false; R.ended = true; } }, 900); ok("the list ends: the sound", r.sound_at == 600);
  r = night([](int s) { if (s == 600) R.audio = 1; }, 900); ok("the network goes away in a story: the sound", r.sound_at >= 600 && r.sound_at <= 622 && !r.list_on_at_end);
  r = night([](int s) { if (s == 600) R.playing = false; }, 900); ok("paused by hand: quiet, and it stays quiet", r.sound_at < 0 && r.quiet_at >= 615 && r.quiet_at <= 617);
  r = night([](int s) { if (s == 600) R.playing = false; if (s == 605) R.playing = true; }, 3000); ok("paused for a moment: it goes on, and the sound comes", r.quiet_at < 0 && r.sound_at >= 1800);
  r = night([](int s) { if (s == 20) hatch_shelf::chosen(); }, 100, 30); ok("another choice while it is starting: neither list nor sound", r.sound_at < 0 && !r.list_heard);
  r = night(nothing, 100, 12, true); ok("a story from the card goes on: no list beside it", r.sound_at < 0 && !r.list_heard);
  r = night([](int s) { if (s == 1) R.state = HATCH_LIST_LOADING; if (s == 8) R.playing = false; }, 3000, 40, false, true); ok("Spotify was on already: the list, then the sound", r.list_heard && r.quiet_at < 0 && r.sound_at >= 1800);
  r = night([](int s) { if (s == 1) R.state = HATCH_LIST_LOADING; if (s == 8) { R.playing = false; R.ended = true; } }, 3000, 40, false, true); ok("what was on ends while the list loads: the list, not both", r.list_heard && r.sound_at >= 1800);
  r = night([](int s) { if (s == 1) R.state = HATCH_LIST_LOADING; if (s == 8) R.playing = false; if (s == 12) R.state = HATCH_LIST_NO_ANSWER; }, 200, -1, false, true); ok("what was on is paused, and the list fails: the sound", r.sound_at == 12 && r.quiet_at < 0);
  r = night([](int s) { if (s == 1) R.state = HATCH_LIST_LOADING; if (s == 12) { R.playing = false; R.ended = true; R.state = HATCH_LIST_EMPTY; } }, 200, -1, false, true); ok("what was on ends, and the list is empty: the sound", r.sound_at == 12);
  hatch_shelf::minutes = 0;
  other_from = 40; other_to = 44; r = night(nothing, 300); ok("an announcement in the middle of the list: the sound follows it", r.sound_at == 44 && r.quiet_at < 0);
  other_from = 10; other_to = 13; r = night(nothing, 300); ok("an announcement while it loads: the sound follows it", r.sound_at == 13 && !r.list_heard);
  other_from = 40; other_to = 240; r = night(nothing, 600); ok("a story started from Home Assistant: that was somebody's choice, and a power cut brings nothing back", r.sound_at < 0 && r.quiet_at >= 100 && r.quiet_at < 102);
  other_from = 40; other_to = 44; r = night([](int s) { if (s == 42) hatch_shelf::chosen(); }, 300); ok("stopped by hand during the announcement: quiet", r.sound_at < 0);
  other_from = other_to = -1;
  r = night([](int s) { if (s == 300) R.state = HATCH_LIST_LOADING; if (s == 310) R.state = 0; }, 900); ok("another playlist picked in the night: it plays, not the sound", r.sound_at < 0 && r.list_on_at_end);
  r = night([](int s) { if (s == 300) { R.state = HATCH_LIST_LOADING; R.playing = false; } }, 900); ok("another playlist picked, and it never comes: the sound, after a minute", r.sound_at >= 359 && r.sound_at <= 362);
  hatch_shelf::minutes = 1; r = night([](int s) { if (s == 100) { R.stop_after = false; hatch_shelf::begin_night(); R.state = 0; } if (s == 155 && R.stop_after) R.playing = false; }, 250); ok("bedtime once more: its minutes count from there", R.stop_after); hatch_shelf::minutes = 0;
  // An announcement over the night's sound from the card.
  {
    auto over = [](bool dark, int from, int to, int again_from, int again_to, std::function<void(int)> at = nullptr) {
      fake_ms += 100000; hatch_shelf::cut.clear(); std::string on = "Water"; int back = -1;
      for (int tick = 0; tick < 200 * 4; tick++, fake_ms += 250) {
        const int s = tick / 4; const bool stream = (s >= from && s < to) || (s >= again_from && s < again_to);
        if (tick % 4 == 0 && (s == from || s == again_from)) { hatch_shelf::cut_off(on.c_str(), dark); on = "Off"; }
        if (tick % 4 == 0 && at) at(s);
        auto b = hatch_shelf::cut_tick(dark, stream); if (!b.empty()) { on = b; back = s; }
      }
      return on == "Water" ? back : -1; };
    ok("an announcement at night: the sound comes back", over(true, 10, 14, -1, -1) == 17);
    ok("two in a row: it comes back after the second", over(true, 10, 12, 13, 16) == 19);
    ok("a second one after it is back: it comes back again", over(true, 10, 12, 30, 34) == 37);
    ok("a stream of more than a minute: that was wanted", over(true, 10, 80, -1, -1) == -1);
    ok("by day it stays off", over(false, 10, 14, -1, -1) == -1);
    ok("stopped by hand meanwhile: it stays off", over(true, 10, 14, -1, -1, [](int s) { if (s == 12) hatch_shelf::chosen(); }) == -1);
    ok("turned to Off meanwhile: it stays off", over(true, 10, 14, -1, -1, [](int s) { if (s == 15) hatch_shelf::turned_off(); }) == -1);
    ok("morning meanwhile: it stays off", over(true, 10, 14, -1, -1, [](int s) { if (s == 12) hatch_shelf::end_night(); }) == -1);
  }
  r = night([](int s) { if (s == 1) R.state = HATCH_LIST_LOADING; if (s == 12) R.state = HATCH_LIST_EMPTY; }, 200, -1, false, true); ok("the list is empty and the day's music plays on: the sound at once", r.sound_at == 12);
  r = night([](int s) { if (s == 1) R.state = HATCH_LIST_LOADING; if (s == 12) R.state = 0; if (s == 60) R.state = HATCH_LIST_NO_ANSWER; }, 200, -1, false, true); ok("it has begun, and another one fails later: it plays on", r.sound_at < 0 && r.list_on_at_end);
  hatch_shelf::minutes = 0; r = night(nothing, 9000); ok("the whole list: no limit", r.sound_at < 0 && r.list_on_at_end);
  R.state = 0; R.ended = false; R.playing = false; hatch_shelf::begin_night(); R.state = 0; R.playing = true; R.audio = fake_ms; hatch_shelf::end_night(); ok("the morning ends the list", !R.playing && hatch_shelf::night_tick(false, false) == hatch_shelf::NOTHING);
  hatch_shelf::bedtime.clear(); r = night(nothing, 10); ok("no list at bedtime: the sound at once", r.sound_at == 0);
  fake_ms = 0xFFFFFFFF - 20000; hatch_shelf::bedtime = a; hatch_shelf::minutes = 30; r = night(nothing, 3000); ok("the same when the clock of milliseconds starts over", r.list_heard && r.sound_at >= 1800 && r.sound_at < 2110);
  return bad ? 1 : 0;
}

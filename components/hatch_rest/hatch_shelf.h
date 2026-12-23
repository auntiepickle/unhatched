// The shelf: Spotify playlists the Hatch shows beside its own sounds and starts by itself (receiver: hatch_spotify_cspot.h).
//   GET  /playlists        -> {login, state, now, bedtime, minutes, max, lists:[{id, name, image, auto}]}
//   GET  /playlists?all=1  -> {known, lists:[...]}: the playlists of the account, as last read
//   POST /playlists        do=play|bedtime|add|remove&id=, add with name= and image=, bedtime with minutes=;
//                          do=next|back|refresh|forget
// A POST needs the header X-Hatch: a page from somewhere else cannot send one along without asking, and is not allowed to.
// The web server's task changes the lists in memory; the main loop writes them, and the login, to flash. Both run on internal
// memory, of which about 40 KB are free: the account's playlists (there can be hundreds) stay with the receiver, in PSRAM.
#pragma once
#include <cstring>
#include <mutex>
#include <string>
#include <vector>
#include "esphome/components/web_server_base/web_server_base.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include "nvs.h"

#include "hatch_spotify_cspot.h"
#include "hatch_spotify_lists.h"

namespace hatch_shelf {
static const char *const TAG = "shelf";
static const size_t MAX = 24;

static std::mutex mutex;                                   // guards everything below down to `dirty`
static std::vector<hatch_lists::Playlist> shelf;
static std::string bedtime;                                // the list that starts at bedtime, or empty: the bedtime sound does
static int minutes = 30;                                   // then the bedtime sound takes over; 0: when the list has ended
static bool dirty = false;

static bool night = false;                                 // main loop only: the bedtime list is on
static uint32_t night_since = 0, audio_before = 0;          // when it began, and the last audio before it

static bool write(const char *key, const void *data, size_t n) {      // n = 0: gone. Main loop only.
  nvs_handle_t h = 0;
  if (nvs_open("hatch_shelf", NVS_READWRITE, &h) != ESP_OK) return false;
  esp_err_t err = n ? nvs_set_blob(h, key, data, n) : nvs_erase_key(h, key);
  if (err == ESP_ERR_NVS_NOT_FOUND) err = ESP_OK;
  if (err == ESP_OK) err = nvs_commit(h);
  nvs_close(h);
  if (err != ESP_OK) ESP_LOGW(TAG, "%s was not kept: %s", key, esp_err_to_name(err));
  return err == ESP_OK;
}
static std::vector<uint8_t> read(const char *key) {
  std::vector<uint8_t> out;
  nvs_handle_t h = 0;
  size_t n = 0;
  if (nvs_open("hatch_shelf", NVS_READONLY, &h) != ESP_OK) return out;
  if (nvs_get_blob(h, key, nullptr, &n) == ESP_OK && n > 0 && n <= 8192) {
    out.resize(n);
    if (nvs_get_blob(h, key, out.data(), &n) != ESP_OK) out.clear();
  }
  nvs_close(h);
  return out;
}

static const char *state() {
  switch (hatch_spotify_cspot_list_state()) {
    case HATCH_LIST_CONNECTING: return "connecting";
    case HATCH_LIST_LOADING: return "loading";
    case HATCH_LIST_NO_LOGIN: return "no-login";
    case HATCH_LIST_NO_ANSWER: return "no-answer";
    case HATCH_LIST_EMPTY: return "empty";
    default: return "";
  }
}

class Handler : public AsyncWebHandler {
 public:
  bool canHandle(AsyncWebServerRequest *request) const override {
    std::array<char, AsyncWebServerRequest::URL_BUF_SIZE> buf;
    return request->url_to(buf) == "/playlists";
  }
  void handleRequest(AsyncWebServerRequest *request) override {
    if (request->method() == HTTP_GET) { answer(request); return; }
    if (request->method() != HTTP_POST) { request->send(405, "text/plain", "GET or POST"); return; }
    if (!request->get_header("X-Hatch").has_value()) { request->send(403, "text/plain", "not from this page"); return; }
    const std::string what = request->arg("do"), id = request->arg("id");
    bool ok = true;
    if (what == "play") ok = hatch_spotify_cspot_play_list(id.c_str());
    else if (what == "next" || what == "back") hatch_spotify_cspot_skip(what == "next");
    else if (what == "refresh") hatch_spotify_cspot_want_library();
    else if (what == "forget") hatch_spotify_cspot_forget();
    else if (what == "bedtime") {
      const int m = atoi(request->arg("minutes").c_str());
      std::lock_guard<std::mutex> lock(mutex);
      ok = (id.empty() || find(id)) && m >= 0 && m <= 240;
      if (ok) { bedtime = id; minutes = m; dirty = true; }
    } else if (what == "add") {
      hatch_lists::Playlist one{id, hatch_lists::clean(request->arg("name"), 80), request->arg("image")};
      if (!hatch_lists::is_image(one.image)) one.image.clear();
      std::lock_guard<std::mutex> lock(mutex);
      if (auto *have = find(id)) { have->by_name = have->by_name && hatch_lists::shows_by_itself(have->name); }
      else if (!hatch_lists::is_id(id) || one.name.empty()) ok = false;
      else if (shelf.size() >= MAX) { request->send(409, "text/plain", "full"); return; }
      else { shelf.push_back(std::move(one)); dirty = true; }
    } else if (what == "remove") {
      std::lock_guard<std::mutex> lock(mutex);
      for (size_t i = 0; i < shelf.size(); i++) if (shelf[i].id == id) { shelf.erase(shelf.begin() + i); dirty = true; break; }
      if (bedtime == id) bedtime.clear();
    } else ok = false;
    if (!ok) { request->send(400, "text/plain", "no"); return; }
    answer(request);
  }

 private:
  static hatch_lists::Playlist *find(const std::string &id) { for (auto &l : shelf) if (l.id == id) return &l; return nullptr; }
  static void answer(AsyncWebServerRequest *request) {
    if (request->method() == HTTP_GET && request->hasArg("all")) {
      char *all = hatch_spotify_cspot_dup_account();
      request->send(200, "application/json", all ? all : "{\"known\":false,\"lists\":[]}");
      free(all);
      return;
    }
    char now[24];
    hatch_spotify_cspot_now(now, sizeof now);
    std::string out;
    {
      std::lock_guard<std::mutex> lock(mutex);
      out.reserve(200 + hatch_lists::json_room(shelf));
      out += hatch_spotify_cspot_has_login() ? "{\"login\":true,\"state\":\"" : "{\"login\":false,\"state\":\"";
      out += state(); out += "\",\"now\":\""; out += now;
      out += "\",\"bedtime\":\""; out += bedtime;
      out += "\",\"minutes\":"; out += std::to_string(minutes);
      out += ",\"max\":"; out += std::to_string(MAX);
      out += ",\"lists\":";
      hatch_lists::add_json(&out, shelf);
      out += '}';
    }
    request->send(200, "application/json", out.c_str());
  }
};

static void tell_ids() {                                   // with the mutex held: which lists the receiver should look for
  std::string ids;
  ids.reserve(shelf.size() * 22);
  for (auto &l : shelf) ids += l.id;
  hatch_spotify_cspot_give_shelf(ids.c_str());
}

inline void setup() {                                      // after hatch_spotify::setup
  auto lists = read("lists");
  auto night_list = read("bedtime");
  {
    std::lock_guard<std::mutex> lock(mutex);
    shelf = hatch_lists::from_lines(std::string_view((const char *) lists.data(), lists.size()));
    if (night_list.size() == 1 + 22) { minutes = night_list[0]; bedtime.assign((const char *) night_list.data() + 1, 22); if (!hatch_lists::is_id(bedtime)) bedtime.clear(); }
    tell_ids();
  }
  auto login = read("login");
  hatch_spotify_cspot_give_login(login.data(), login.size());
  if (auto *base = esphome::web_server_base::global_web_server_base) base->add_handler(new Handler());
  ESP_LOGI(TAG, "%u playlists, %s", (unsigned) shelf.size(), hatch_spotify_cspot_has_login() ? "login kept" : "no login");
}

// Main loop, every 250 ms.
inline void loop() {
  static uint32_t version = 0;
  if (char *text = hatch_spotify_cspot_dup_news(&version)) {
    auto news = hatch_lists::from_lines(text);
    free(text);
    std::lock_guard<std::mutex> lock(mutex);
    if (hatch_lists::merge(&shelf, news, MAX)) dirty = true;
    bool there = false;
    for (auto &l : shelf) there |= l.id == bedtime;
    if (!there && !bedtime.empty()) { bedtime.clear(); dirty = true; }
  }
  uint8_t login[600];
  size_t n = 0;
  const int what = hatch_spotify_cspot_take_login(login, sizeof login, &n);
  if (what == 1) write("login", login, n);
  if (what == 2) {
    write("login", nullptr, 0);
    std::lock_guard<std::mutex> lock(mutex);
    // What showed by itself came from the account that is gone. What was picked stays.
    for (size_t i = shelf.size(); i-- > 0;) if (shelf[i].by_name) { if (bedtime == shelf[i].id) bedtime.clear(); shelf.erase(shelf.begin() + i); dirty = true; }
  }
  memset(login, 0, sizeof login);

  std::string lists, at_night;
  {
    std::lock_guard<std::mutex> lock(mutex);
    if (!dirty) return;
    dirty = false;
    tell_ids();
    lists = hatch_lists::to_lines(shelf);
    if (!bedtime.empty()) at_night = std::string(1, (char) minutes) + bedtime;
  }
  write("lists", lists.data(), lists.size());
  write("bedtime", at_night.data(), at_night.size());
}

// What this night has been through. A new one starts with none of it.
struct Course { bool asked = false, begun = false; uint32_t quiet_since = 0, other_since = 0, loading_since = 0; };
static Course course;

// Bedtime. True: a list was asked for, and night_tick() starts the bedtime sound when its turn comes, or when the list does not.
inline bool begin_night() {
  hatch_spotify_cspot_take_ended();                        // an end from before does not count
  std::string id;
  { std::lock_guard<std::mutex> lock(mutex); id = bedtime; }
  night = !id.empty() && hatch_spotify_cspot_play_list(id.c_str()) && hatch_spotify_cspot_list_state() != HATCH_LIST_NO_LOGIN;
  night_since = esphome::millis();
  course = {};
  audio_before = hatch_spotify_cspot_last_audio_ms();
  if (!id.empty()) ESP_LOGI(TAG, night ? "bedtime: starting the playlist" : "bedtime: no playlist possible, the sound starts");
  return night;
}

// An announcement (any stream) ends the card's sound. In the dark that would be the end of the night's sound, so it comes back
// when the stream was over within a minute. For longer, somebody wanted it.
static std::string cut;
static uint32_t cut_since = 0, cut_quiet = 0;
static bool by_stream = false;                             // the Sound select goes to Off because of a stream, not by a hand
inline void turned_off() { if (!by_stream) cut.clear(); }
inline void cut_off(const char *sound, bool dark) {
  if (!dark || strcmp(sound, "Off") == 0) return;
  cut = sound; cut_since = esphome::millis(); cut_quiet = 0;
}
// Main loop. The sound that comes back, once. Three seconds of quiet first: the next one may follow at once.
inline std::string cut_tick(bool dark, bool playing) {
  if (cut.empty()) return "";
  const uint32_t now = esphome::millis();
  if (!dark || (playing && now - cut_since > 60000)) { cut.clear(); return ""; }
  if (playing) { cut_quiet = 0; return ""; }
  if (!cut_quiet) { cut_quiet = now | 1; return ""; }
  if ((int32_t) (now - cut_quiet) < 3000) return "";
  std::string back;
  back.swap(cut);
  return back;
}

inline void end_night() {                                  // morning
  if (night) hatch_spotify_cspot_request_pause();
  night = false;
  cut.clear();
}

inline void chosen() {                                     // somebody chose another sound, or none
  hatch_spotify_cspot_cancel_list();
  hatch_spotify_cspot_request_pause();                     // a list that has begun this very moment does not have the speaker yet
  night = false;
  cut.clear();
}
enum Night { NOTHING, SOUND, QUIET };
// Main loop. SOUND, once: now start the bedtime sound. QUIET, once: the night has no sound any more, by somebody's choice, and
// nothing comes back by itself. Whatever goes wrong with the list, the sound must follow: silence wakes a child as surely as noise.
inline Night night_tick(bool playing, bool other_sound) {
  if (!night) return NOTHING;
  Course &c = course;
  const uint32_t now = esphome::millis(), for_ms = now - night_since;
  // Something else plays (a sound that was chosen has ended the night already, see chosen()). For less than a minute it was an
  // announcement, and the bedtime sound follows; for longer, somebody wanted it. Not in the first seconds: what played
  // before bedtime is still on its way out.
  if (other_sound && for_ms > 8000) {
    if (!c.other_since) { c.other_since = now | 1; hatch_spotify_cspot_cancel_list(); }
    else if ((int32_t) (now - c.other_since) > 60000) { chosen(); return QUIET; }
    return NOTHING;
  }
  if (c.other_since) { night = false; return SOUND; }
  const int s = hatch_spotify_cspot_list_state();
  const bool on_its_way = s == HATCH_LIST_CONNECTING || s == HATCH_LIST_LOADING;      // the night's list, or one picked later
  if (!on_its_way) c.loading_since = 0;
  else if (!c.loading_since) c.loading_since = now | 1;
  if (!on_its_way && s < HATCH_LIST_NO_LOGIN) c.begun = true;
  // An end while the list is still loading is that of what played before.
  if (hatch_spotify_cspot_take_ended() && !on_its_way) { night = false; return SOUND; }

  const uint32_t audio = hatch_spotify_cspot_last_audio_ms();
  const bool heard = audio != audio_before;
  // It can take half a minute to start; a child should not wait longer than one. Later, 20 s without a sound are too many.
  const bool failed = on_its_way ? (int32_t) (now - c.loading_since) > 60000
                    : !heard ? for_ms > 60000 || s >= HATCH_LIST_NO_LOGIN
                    : playing && c.begun ? now - audio > 20000 : s >= HATCH_LIST_NO_LOGIN;      // not begun: what plays is still the day's music
  if (failed) {
    ESP_LOGW(TAG, "bedtime: the playlist %s (%s), the sound does", heard ? "does not go on" : "did not start", state());
    hatch_spotify_cspot_cancel_list();
    hatch_spotify_cspot_request_pause();
    night = false;
    return SOUND;
  }
  if (on_its_way || !heard) return NOTHING;

  int limit;
  { std::lock_guard<std::mutex> lock(mutex); limit = minutes; }
  if (limit > 0 && !c.asked && for_ms > (uint32_t) limit * 60000u) { c.asked = true; hatch_spotify_cspot_stop_after_track(); }
  // Paused by hand, on the ring or in the app: silence was wanted.
  if (playing) c.quiet_since = 0;
  else if (!c.quiet_since) c.quiet_since = now | 1;
  else if (now - c.quiet_since > 15000) { night = false; return QUIET; }
  return NOTHING;
}

}  // namespace hatch_shelf

// Spotify Connect on the device itself (cspot): the ESPHome side.
//
// The receiver lives in cspot_lib/hatch_spotify_cspot.cc and runs on its own tasks. This header holds the two
// places where it meets the firmware:
//   - /spotify_info, the endpoint a Spotify app on the same network uses to find the device and log in to it;
//   - tick(), called from the main loop every 10 ms, which shares the one speaker with the card player and
//     the stream player and feeds it the decoded audio (48 kHz mono, see hatch_resample.h).
// Sharing rule, the same as everywhere else in the firmware: whoever started last owns the speaker. Spotify
// starting takes it (TAKE: the YAML stops the others and switches the amp on); another source starting while
// Spotify plays pauses Spotify, so the app shows it paused.
#pragma once
#include "esphome/components/speaker/speaker.h"
#include "esphome/components/web_server_base/web_server_base.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include "esp_heap_caps.h"

#include "hatch_spotify_cspot.h"

namespace hatch_spotify {
static const char *const TAG = "spotify";

// The receiver starts this long after boot: past the 60 s in which a crash would make the bootloader roll an
// update back, so a fault in it can never look like a bad update. After a crash it stays off (see setup there).
static const uint32_t START_DELAY_MS = 75000;
// Audio handed to the speaker but not played yet is kept to this, so pause and skip act within about half a
// second although the speaker's own buffer holds 3 s. The 2 s network reserve sits in the receiver's ring.
static const uint32_t MAX_AHEAD_FRAMES = 48000 * 6 / 10;

static void log_sink(int level, const char *msg) { esphome::esp_log_printf_(level, TAG, 0, "%s", msg); }

class InfoHandler : public AsyncWebHandler {
 public:
  bool canHandle(AsyncWebServerRequest *request) const override {
    std::array<char, AsyncWebServerRequest::URL_BUF_SIZE> buf;
    return request->url_to(buf) == "/spotify_info";
  }

  // Runs on the web server's task (4 KB stack): only copies strings. The work happens on the receiver's task.
  void handleRequest(AsyncWebServerRequest *request) override {
    if (request->method() == HTTP_GET) {
      char *json = hatch_spotify_cspot_dup_info();
      if (!json) { request->send(503, "text/plain", "not ready"); return; }
      request->send(200, "application/json", json);
      free(json);
      return;
    }
    if (request->method() == HTTP_POST) {
      bool ok;
      {
        std::string user = request->arg("userName"), blob = request->arg("blob"), key = request->arg("clientKey"),
                    dev = request->arg("deviceName");
        // Newer apps can name another kind of credential; this receiver announces "default" and reads only that.
        std::string kind = request->arg("tokenType");
        if (!kind.empty()) ESP_LOGD(TAG, "login request names the credential kind '%.20s'", kind.c_str());
        ok = !user.empty() && !blob.empty() && !key.empty() &&
             hatch_spotify_cspot_post_credentials(user.c_str(), blob.c_str(), key.c_str(), dev.c_str());
      }
      request->send(200, "application/json",
                    ok ? R"({"status":101,"spotifyError":0,"statusString":"ERROR-OK"})"
                       : R"({"status":202,"spotifyError":0,"statusString":"ERROR-INVALID-ARGUMENTS"})");
      return;
    }
    request->send(405, "text/plain", "GET or POST");
  }
};

enum Action { NONE, TAKE, RELEASE };

struct Player {
  enum { IDLE, TAKING, ACTIVE, LINGER, YIELDED } st = IDLE;
  volatile uint32_t played = 0;                 // frames that reached the DAC (speaker task)
  uint32_t pushed = 0, played_base = 0, since = 0, stall_played = 0, stall_since = 0;
  uint8_t buf[1920];                            // 20 ms
  size_t have = 0, off = 0;
  bool other_was_active = false;
  void (*on_audio)(const uint8_t *, size_t) = nullptr;   // light sync (hatch_level::push)

  bool owns_speaker() const { return st == TAKING || st == ACTIVE || st == LINGER; }

  void feed(esphome::speaker::Speaker *spk) {
    const uint32_t now = esphome::millis();
    for (int i = 0; i < 8; i++) {
      if (off >= have) {
        uint32_t done = played - played_base;
        uint32_t ahead = (int32_t) (pushed - done) > 0 ? pushed - done : 0;
        if (ahead >= MAX_AHEAD_FRAMES) {
          // The count of played frames should keep moving. If it does not for 1.5 s (frames dropped by a
          // speaker restart), start counting again instead of waiting for ever.
          if (done != stall_played) { stall_played = done; stall_since = now; }
          else if (now - stall_since > 1500) { pushed = 0; played_base = played; stall_since = now; }
          return;
        }
        stall_played = done; stall_since = now;
        have = hatch_spotify_cspot_read_pcm(buf, sizeof(buf)); off = 0;
        if (have == 0) return;
      }
      size_t w = spk->play(buf + off, have - off);
      if (w > 0 && on_audio) on_audio(buf + off, w);
      off += w; pushed += w / 2;
      if (off < have) return;                   // speaker busy or starting: next tick
    }
  }

  // other_active: the card player or the stream player is using (or about to use) the speaker.
  Action tick(esphome::speaker::Speaker *spk, bool other_active) {
    const bool playing = hatch_spotify_cspot_state() == HATCH_SPOTIFY_PLAYING;
    const uint32_t now = esphome::millis();
    // Something else begins while a playlist is on its way: the later choice counts.
    if (other_active && !other_was_active) hatch_spotify_cspot_cancel_list();
    other_was_active = other_active;
    switch (st) {
      case IDLE:
        if (playing) { st = TAKING; since = now; return TAKE; }
        break;
      case TAKING:                              // the others were told to stop: wait for the speaker to be free
        if (!playing) { st = IDLE; return RELEASE; }
        if ((!other_active && spk->is_stopped()) || now - since > 4000) {
          spk->set_audio_stream_info(esphome::audio::AudioStreamInfo(16, 1, 48000));
          pushed = 0; played_base = played; have = off = 0; stall_since = now; stall_played = 0;
          st = ACTIVE;
          ESP_LOGI(TAG, "playing on the speaker (free internal RAM %u, largest block %u)",
                   (unsigned) heap_caps_get_free_size(MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL),
                   (unsigned) heap_caps_get_largest_free_block(MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL));
        }
        break;
      case ACTIVE:
        if (!playing) { st = LINGER; since = now; break; }
        if (other_active) {                     // something else started: Spotify pauses, the other keeps the speaker
          hatch_spotify_cspot_request_pause();
          st = YIELDED; since = now;
          ESP_LOGI(TAG, "paused: another sound started");
          break;
        }
        feed(spk);
        break;
      case LINGER:                              // between two tracks, or just paused: keep the speaker for a moment
        if (other_active) { st = IDLE; return NONE; }          // the other source has it and looks after the amp
        if (playing) { st = ACTIVE; stall_since = now; break; }
        if (now - since > 3000) {               // really stopped; the speaker has run empty and stopped by itself
          st = IDLE;
          ESP_LOGI(TAG, "stopped");
          return RELEASE;
        }
        break;
      case YIELDED:
        if (!playing) { st = IDLE; break; }
        if (now - since > 1000) { hatch_spotify_cspot_request_pause(); since = now; }
        break;
    }
    return NONE;
  }
};
static Player player;

inline void setup(const char *name, esphome::speaker::Speaker *speaker) {
  auto *base = esphome::web_server_base::global_web_server_base;
  if (!base) {
    ESP_LOGE(TAG, "no web server: Spotify stays off");
    return;
  }
  speaker->add_audio_output_callback([](uint32_t frames, int64_t) { player.played += frames; });
  // No login for this one path: a Spotify app cannot send the web page's user name and password.
  base->add_handler_without_auth(new InfoHandler());
  hatch_spotify_cspot_setup(name, base->get_port(), START_DELAY_MS, log_sink);
}

inline bool owns_speaker() { return player.owns_speaker(); }
inline bool playing() { return hatch_spotify_cspot_state() == HATCH_SPOTIFY_PLAYING; }
inline const char *state_name() {
  if (hatch_spotify_cspot_held_back()) return "off-after-crash";
  switch (hatch_spotify_cspot_state()) {
    case HATCH_SPOTIFY_READY: return "ready";
    case HATCH_SPOTIFY_CONNECTED: return "connected";
    case HATCH_SPOTIFY_PLAYING: return "playing";
    default: return "starting";
  }
}

// Volume, both ways. `device` is the speaker's volume 0..1; returns the app's new volume in percent or -1.
inline int sync_volume(float device) {
  hatch_spotify_cspot_report_volume((int) (device * 65535.0f + 0.5f));
  int v = hatch_spotify_cspot_take_volume();
  return v < 0 ? -1 : (v * 100 + 32767) / 65535;
}

}  // namespace hatch_spotify

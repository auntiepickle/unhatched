// C-linkage bridge between cspot (compiled in cspot_lib) and the ESPHome side (hatch_rest/hatch_spotify.h).
// No ESPHome or cspot headers here. Everything below is safe to call from the main loop or the web
// server task: the heavy work (key exchange, login, decoding) runs on cspot's own tasks.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

enum {
  HATCH_SPOTIFY_OFF = 0,        // not started (start delay, or held back after a crash)
  HATCH_SPOTIFY_READY = 1,      // advertised, waiting for someone to pick the device
  HATCH_SPOTIFY_CONNECTED = 2,  // logged in, nothing playing (or paused)
  HATCH_SPOTIFY_PLAYING = 3,    // audio wanted on the speaker
};

// Log sink (the firmware's logger; levels as ESPHome's: 1 error, 2 warning, 3 info, 5 debug). Called from any task.
typedef void (*hatch_spotify_log_fn)(int level, const char *msg);

// Starts the receiver `start_delay_ms` after boot. Does nothing if the last boot ended in a crash.
void hatch_spotify_cspot_setup(const char *name, int web_port, uint32_t start_delay_ms, hatch_spotify_log_fn log);
int hatch_spotify_cspot_state(void);
bool hatch_spotify_cspot_held_back(void);
// "Title - Artist" of the current track into `out` (empty when unknown). Returns true if it changed since the last call.
bool hatch_spotify_cspot_track(char *out, size_t n);

// Zeroconf endpoint (/spotify_info). The GET answer is a malloc'd JSON string (caller frees), NULL until ready.
char *hatch_spotify_cspot_dup_info(void);
bool hatch_spotify_cspot_post_credentials(const char *user_name, const char *blob, const char *client_key,
                                          const char *device_name);

// Audio for the speaker: 48 kHz mono 16-bit. Returns bytes copied (0 = nothing yet).
size_t hatch_spotify_cspot_read_pcm(uint8_t *out, size_t max_bytes);

// Volume, 0..65535. take: a change made in the Spotify app (-1 = none). report: the device's own volume.
int hatch_spotify_cspot_take_volume(void);
void hatch_spotify_cspot_report_volume(int volume);
// Another sound source took the speaker: pause playback.
void hatch_spotify_cspot_request_pause(void);

// Playlists without the Spotify app. The Hatch logs in with the login it keeps when it is asked for something, and leaves
// again after a quarter of an hour without music.
enum {
  HATCH_LIST_IDLE = 0,
  HATCH_LIST_CONNECTING = 1,
  HATCH_LIST_LOADING = 2,
  HATCH_LIST_NO_LOGIN = 3,      // nobody has picked the Hatch in the Spotify app yet, or Spotify no longer takes the login
  HATCH_LIST_NO_ANSWER = 4,     // Spotify could not be reached
  HATCH_LIST_EMPTY = 5,         // no tracks: the list is gone, or not for this account
};
bool hatch_spotify_cspot_play_list(const char *id);        // false: not a playlist's id, or the receiver is off
int hatch_spotify_cspot_list_state(void);                  // of the last play_list
void hatch_spotify_cspot_cancel_list(void);                // something else was chosen before the list began
void hatch_spotify_cspot_skip(bool forward);
bool hatch_spotify_cspot_now(char *id, size_t n);          // the playlist that is on, whoever started it (n: 23 or more)
void hatch_spotify_cspot_stop_after_track(void);           // stop when the track that is playing is over
bool hatch_spotify_cspot_take_ended(void);                 // true once after the music came to its end by itself (not: paused)
uint32_t hatch_spotify_cspot_last_audio_ms(void);          // when the speaker last got audio (millis); 0: never
void hatch_spotify_cspot_want_library(void);               // ask Spotify for the account's playlists
void hatch_spotify_cspot_give_shelf(const char *ids);      // the ids on the shelf, one after the other
// What the account's playlists mean for the shelf (hatch_spotify_lists.h: news_for, from_lines); NULL if nothing new since *version.
// All of them as JSON for the page; NULL if not known. Both are copies in PSRAM (caller frees).
char *hatch_spotify_cspot_dup_news(uint32_t *version);
char *hatch_spotify_cspot_dup_account(void);

// The login, as bytes nobody but this component looks into. The main loop keeps them in flash: the receiver's own tasks have
// their stacks in PSRAM and must not write there. take: a login to keep (0: none, 1: *out has *n bytes, 2: forget the kept one).
void hatch_spotify_cspot_give_login(const uint8_t *data, size_t n);
int hatch_spotify_cspot_take_login(uint8_t *out, size_t max, size_t *n);
bool hatch_spotify_cspot_has_login(void);
void hatch_spotify_cspot_forget(void);

#ifdef __cplusplus
}
#endif

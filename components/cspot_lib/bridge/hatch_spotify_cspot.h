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

#ifdef __cplusplus
}
#endif

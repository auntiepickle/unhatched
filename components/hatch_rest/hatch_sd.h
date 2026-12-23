// SD-card WAV playback for the Hatch Rest (ESPHome include). The stock tracks on the card are plain PCM WAVs;
// this mounts the card (SDMMC slot 1, 1-bit: CLK 14 / CMD 15 / D0 2) and loops a WAV into the I2S speaker.
#pragma once
#include <cstdio>
#include <cstring>
#include <string>
#include "esp_vfs_fat.h"
#include "sdmmc_cmd.h"
#include "driver/sdmmc_host.h"
#include "esphome/components/speaker/speaker.h"
#include "esphome/components/audio/audio.h"
#include "esphome/core/log.h"
#include <cmath>
#include "hatch_sd_producer.h"   // MP3 and 44.1 kHz WAV from the stock folders (decoder task + resampler)
#include "stock_sounds.h"        // stock_sound_path(): file paths for the card's other loops


// ---- Audio level tap (for the audio-reactive light effects and the Talk face) ------------------
// Both audio paths report the PCM they hand to the speaker: the SD loop below and the media pipeline
// (HATCH PATCH in components/speaker). Each 10 ms block of AUDIO gets a level, an onset strength and a due
// time; the light reads a block back when that audio actually reaches the amplifier. The due time comes
// from the speaker's own output callback (frames handed in minus frames the DAC has played), so the light
// stays locked to the sound however full the speaker buffer is (weak Wi-Fi, stream start, a 3 s buffer).
namespace hatch_level {
static const int N = 512;                     // ring of (due time, level, onset) entries, 10 ms of audio apart
static volatile uint32_t due_ms[N];
static volatile uint16_t peak[N];
static volatile uint16_t onset_q[N];          // onset strength x 1000
static volatile uint32_t head = 0;            // written by the audio producer
static uint32_t tail = 0;                     // read by the main loop
static esphome::speaker::Speaker *spk = nullptr;
static volatile uint32_t pushed_frames = 0, played_frames = 0;   // since the last reset (wrap-safe differences)

// Speaker output callback: frames that reached the DAC.
inline void on_played(uint32_t frames, int64_t) { played_frames += frames; }
// A new stream or card track starts with an empty speaker buffer.
inline void reset() { pushed_frames = 0; played_frames = 0; }
inline void attach(esphome::speaker::Speaker *s) {
  spk = s; s->add_audio_output_callback([](uint32_t frames, int64_t t) { on_played(frames, t); });
}

// 3-band onset detector (validated offline against the songs; the offline tool is scripts/conductor/beatmap.py): two one-pole
// low-passes split each sample into low (<200 Hz), mid (200 Hz-2 kHz) and high; per block the onset strength is
// the weighted sum of positive rises of each band's log energy over its own ~60 ms running mean.
static float lp1 = 0, lp2 = 0, a1 = 0, a2 = 0; static uint32_t a_rate = 0;
static float e_lo = 0, e_mid = 0, e_hi = 0, ref_lo = 0, ref_mid = 0, ref_hi = 0;
static uint32_t acc_sum = 0, acc_n = 0, blk_frames = 0;

inline void push(const uint8_t *data, size_t len, uint8_t channels) {
  const int16_t *s = (const int16_t *) data;
  if (channels < 1) channels = 1;
  size_t frames = len / 2 / channels;
  uint32_t rate = spk ? spk->get_audio_stream_info().get_sample_rate() : 48000;
  if (rate == 0) rate = 48000;
  if (rate != a_rate) { a_rate = rate; a1 = expf(-2.0f * 3.14159265f * 200.0f / rate); a2 = expf(-2.0f * 3.14159265f * 2000.0f / rate); }
  const uint32_t blk = rate / 100;
  for (size_t i = 0; i < frames; i++) {
    float x = s[i * channels] / 32768.0f;
    lp1 = (1 - a1) * x + a1 * lp1; lp2 = (1 - a2) * x + a2 * lp2;
    float lo = lp1, mid = lp2 - lp1, hi = x - lp2;
    e_lo += lo * lo; e_mid += mid * mid; e_hi += hi * hi;
    if ((i & 3) == 0) { int v = s[i * channels]; acc_sum += (uint32_t) (v < 0 ? -v : v); acc_n++; }
    pushed_frames++;
    if (++blk_frames >= blk) {
      float El = logf(e_lo / blk_frames + 1e-9f), Em = logf(e_mid / blk_frames + 1e-9f), Eh = logf(e_hi / blk_frames + 1e-9f);
      float on = 1.5f * fmaxf(0, El - ref_lo) + 1.0f * fmaxf(0, Em - ref_mid) + 0.7f * fmaxf(0, Eh - ref_hi);
      ref_lo = 0.15f * El + 0.85f * ref_lo; ref_mid = 0.15f * Em + 0.85f * ref_mid; ref_hi = 0.15f * Eh + 0.85f * ref_hi;
      uint32_t buffered = pushed_frames - played_frames;                  // frames still ahead of the DAC
      if (buffered > rate * 5) buffered = rate * 5;
      uint32_t h = head % N, p = acc_n ? acc_sum / acc_n : 0;
      due_ms[h] = esphome::millis() + (uint32_t) ((uint64_t) buffered * 1000 / rate);
      peak[h] = (uint16_t) (p > 32767 ? 32767 : p);
      onset_q[h] = (uint16_t) (on * 1000 > 65535 ? 65535 : on * 1000);
      head = head + 1; acc_sum = acc_n = 0; e_lo = e_mid = e_hi = 0; blk_frames = 0;
    }
  }
}

// Beat detection on the due blocks: adaptive threshold (running mean + k x mean deviation, ~0.5 s), 110 ms hold-off.
static volatile float sens = 0.5f;            // set by the Beat effect (Beat Sensitivity / 100)
static uint32_t hits = 0, last_hit_ms = 0;    // read by the Beat effect and the display animations
static float hit_strength = 0, flux_now = 0;  // flux_now: latest onset strength (kept for older callers)
static float o_mean = 0, o_dev = 0;

// Level (mean |sample|, 0..1) of the audio coming out of the speaker now; decays to 0 when nothing plays.
// Also runs the beat detector over every block that became due. Safe to call from several places per loop.
inline float current() {
  static float lvl = 0; static uint32_t last = 0;
  uint32_t now = esphome::millis(); float got = -1;
  if (head - tail > (uint32_t) N) tail = head - N;
  while (tail != head && (int32_t) (now - due_ms[tail % N]) >= 0) {
    got = peak[tail % N] / 32767.0f; float o = onset_q[tail % N] / 1000.0f; tail++;
    float k = 2.6f - 1.6f * sens;
    if (o > o_mean + k * o_dev && o > 0.6f && now - last_hit_ms > 110) {
      hits++; last_hit_ms = now; hit_strength = o_dev > 0 ? (o - o_mean) / (k * o_dev) : 1.0f;
    }
    o_mean += (o - o_mean) * 0.02f; o_dev += (fabsf(o - o_mean) - o_dev) * 0.02f;
    flux_now = o;
  }
  if (got >= 0) { lvl = got; last = now; } else if (now - last > 300) { lvl *= 0.95f; }
  return lvl;
}
}  // namespace hatch_level

extern "C" void hatch_audio_tap(const uint8_t *data, size_t len, uint8_t channels) { hatch_level::push(data, len, channels); }

namespace hatch_sd {
// The file of a Sound option, relative to the card's root; nullptr for "Off" and unknown names.
inline const char *sound_path(const std::string &name) {
  static const struct { const char *name, *path; } REST[] = {      // the twelve sounds of the Rest itself
    {"Water", "Rest_Sounds/WAV/002_waterstreamsmallclose16.wav"}, {"White Noise", "Rest_Sounds/WAV/003_pinknoise16.wav"},
    {"Ocean", "Rest_Sounds/WAV/005_oceanwaves16.wav"}, {"Rain", "Rest_Sounds/WAV/007_rain16.wav"},
    {"Wind", "Rest_Sounds/WAV/006_wind16.wav"}, {"Crickets", "Rest_Sounds/WAV/010_crickets16.wav"},
    {"Heartbeat", "Rest_Sounds/WAV/001_heartbeat.wav"}, {"Dryer", "Rest_Sounds/WAV/004_dryerclothes16.wav"},
    {"Birds", "Rest_Sounds/WAV/009_birdschorus16.wav"}, {"Brahms", "Rest_Sounds/WAV/011_brahms16.wav"},
    {"Twinkle", "Rest_Sounds/WAV/013_twinkle16.wav"}, {"Rock-a-bye", "Rest_Sounds/WAV/014_rockabye16.wav"}};
  for (const auto &s : REST) if (name == s.name) return s.path;
  return stock_sound_path(name);
}

static const char *const TAG = "hatch_sd";
static sdmmc_card_t *card = nullptr;
static bool mounted = false;

inline bool mount() {
  if (mounted) return true;
  sdmmc_host_t host = SDMMC_HOST_DEFAULT();
  host.slot = SDMMC_HOST_SLOT_1;
  host.max_freq_khz = SDMMC_FREQ_DEFAULT;          // 20 MHz is enough
  sdmmc_slot_config_t slot = SDMMC_SLOT_CONFIG_DEFAULT();
  slot.width = 1;                                   // 1-bit bus
  slot.flags |= SDMMC_SLOT_FLAG_INTERNAL_PULLUP;
  esp_vfs_fat_sdmmc_mount_config_t cfg = {};
  cfg.format_if_mount_failed = false;               // NEVER format the card
  cfg.max_files = 4;
  esp_err_t err = esp_vfs_fat_sdmmc_mount("/sdcard", &host, &slot, &cfg, &card);
  if (err != ESP_OK) { ESP_LOGE(TAG, "SD mount failed: %s", esp_err_to_name(err)); return false; }
  mounted = true;
  ESP_LOGI(TAG, "SD mounted: %s, %llu MB", card->cid.name, ((uint64_t) card->csd.capacity) * card->csd.sector_size / (1024 * 1024));
  return true;
}

struct Player {
  FILE *f = nullptr;
  bool proc = false;                                 // this track runs through the producer (MP3 / 44.1 kHz WAV)
  long data_start = 0, data_len = 0, remaining = 0;
  uint8_t buf[4096];
  size_t have = 0, off = 0;
  bool playing = false;
  std::string path;                                  // track currently looping
  uint32_t loops = 0;
  // Fades: every start ramps in, every stop/switch requested through request()/fade_out() ramps out first.
  float gain = 0.0f; uint32_t rate_ = 32000; uint16_t ch_ = 1;
  bool fading_out = false, fade_done = false, draining = false, stop_sent = false; uint32_t drain_since = 0;
  std::string next_path;                             // track to start once the fade-out has drained
  static constexpr float FADE_S = 1.5f;
  // Play-once mode (Playtime from the card, /Playtime/...): no loop, a 30 ms fade-in so the first word of a joke
  // isn't swallowed, the stream path's half-scale gain (so card and stream copies sound the same), optional start offset.
  bool once = false; float fade_s = FADE_S;
  // For the Card Ack / Now Playing sensors: why the last start failed, whether the last play-once file ran to its
  // end (as opposed to being stopped or failing), and the offset it started at.
  const char *error = nullptr; bool finished = false; bool read_error = false; float start_offset = 0.0f;
  // Playback gain: mono files at 50 %, stereo files at 64 %, with extra cuts for the loudest/bassiest
  // tracks, so that all tracks sit at a similar loudness and nothing above about -6 dBFS reaches the amp.
  float track_gain = 0.5f;
  static float stock_gain(const std::string &p, uint16_t ch) {
    float g = ch == 1 ? 0.50f : 0.64f;
    static const struct { const char *name; float pct; } OVERRIDES[] = {
        {"003_pinknoise16.wav", 0.50f}, {"004_dryerclothes16.wav", 0.70f}, {"001_heartbeat.wav", 0.55f}, {"Thunderstorm_20210412.wav", 0.70f}};
    for (const auto &o : OVERRIDES) if (p.size() >= strlen(o.name) && p.compare(p.size() - strlen(o.name), strlen(o.name), o.name) == 0) g *= o.pct;
    return g;
  }

  void stop(esphome::speaker::Speaker *spk) {
    if (f) { fclose(f); f = nullptr; }
    if (proc) { producer.halt(); proc = false; }
    if (playing) { spk->stop(); ESP_LOGI(TAG, "stopped"); }
    playing = false; have = off = 0; path.clear();
    fading_out = fade_done = draining = stop_sent = false; next_path.clear(); gain = 0.0f;
  }

  // Parse RIFF chunks (handles the JUNK/fact/bext chunks some stock files carry), then start looping.
  bool start(esphome::speaker::Speaker *spk, const std::string &path, bool play_once = false, float offset_s = 0.0f) {
    stop(spk);
    error = "bad-wav"; finished = false; read_error = false; start_offset = offset_s > 0 ? offset_s : 0.0f;
    if (!mount()) { error = "no-card"; return false; }
    f = fopen(path.c_str(), "rb");
    if (!f) { ESP_LOGE(TAG, "cannot open %s", path.c_str()); error = "not-found"; return false; }
    if (ends_with_ci(path, ".mp3")) return start_mp3(spk, path, play_once);
    uint8_t h[12];
    if (fread(h, 1, 12, f) != 12 || memcmp(h, "RIFF", 4) != 0 || memcmp(h + 8, "WAVE", 4) != 0) { ESP_LOGE(TAG, "not a WAV: %s", path.c_str()); stop(spk); return false; }
    uint16_t fmt = 0, ch = 0, bits = 0; uint32_t rate = 0; bool got_fmt = false;
    fseek(f, 0, SEEK_END); long fsize = ftell(f); fseek(f, 12, SEEK_SET);
    for (int chunks = 0; ; chunks++) {
      if (chunks > 32) { ESP_LOGE(TAG, "too many chunks"); stop(spk); return false; }
      uint8_t c[8];
      if (fread(c, 1, 8, f) != 8) { ESP_LOGE(TAG, "no data chunk"); stop(spk); return false; }
      uint32_t n = c[4] | (c[5] << 8) | (c[6] << 16) | ((uint32_t) c[7] << 24);
      bool is_data = memcmp(c, "data", 4) == 0;
      if (!is_data && (n > (uint32_t) fsize || (memcmp(c, "fmt ", 4) == 0 && n < 16))) { ESP_LOGE(TAG, "corrupt chunk size"); stop(spk); return false; }
      if (memcmp(c, "fmt ", 4) == 0) {
        uint8_t fb[16]; if (fread(fb, 1, 16, f) != 16) { stop(spk); return false; }
        fmt = fb[0] | (fb[1] << 8); ch = fb[2] | (fb[3] << 8); rate = fb[4] | (fb[5] << 8) | (fb[6] << 16) | ((uint32_t) fb[7] << 24); bits = fb[14] | (fb[15] << 8);
        got_fmt = true; fseek(f, (long) (n - 16) + (n & 1), SEEK_CUR);
      } else if (memcmp(c, "data", 4) == 0) {
        data_start = ftell(f); data_len = (long) n; break;
      } else {
        fseek(f, (long) n + (n & 1), SEEK_CUR);
      }
    }
    if (!got_fmt || fmt != 1 || bits != 16 || ch < 1 || ch > 2) { ESP_LOGE(TAG, "unsupported WAV fmt=%u ch=%u bits=%u", fmt, ch, bits); stop(spk); return false; }
    if (data_len <= 0 || data_len > fsize - data_start) data_len = fsize - data_start;   // truncated or streamed WAV: clamp to the file
    data_len -= data_len % (ch * 2);                 // whole frames only
    if (data_len < ch * 2 || rate == 0) { ESP_LOGE(TAG, "empty or invalid WAV"); stop(spk); return false; }
    if (rate % 11025 == 0) {                           // 44.1 kHz family: plays at half speed directly
      long skip = offset_s > 0 ? (long) (offset_s * rate) * ch * 2 : 0;
      if (!producer.begin(f, false, data_start, data_len, skip, rate, ch, !play_once)) {
        error = producer.err ? producer.err : "no-memory"; stop(spk); return false;
      }
      f = nullptr; proc = true;
      return started(spk, path, play_once, ch, data_len / (double) (rate * ch * 2), "WAV", rate);
    }
    remaining = data_len; have = off = 0; loops = 0;
    if (offset_s > 0) {                                // resume part-way (toot / pause in Playtime)
      long skip = (long) (offset_s * rate) * ch * 2; if (skip >= data_len) skip = data_len - ch * 2;
      fseek(f, data_start + skip, SEEK_SET); remaining = data_len - skip;
    }
    spk->set_audio_stream_info(esphome::audio::AudioStreamInfo(bits, ch, rate));
    hatch_level::reset();                                    // new track: empty speaker buffer (light sync)
    once = play_once; fade_s = once ? 0.03f : FADE_S;
    playing = true; this->path = path; rate_ = rate; ch_ = ch; gain = 0.0f; track_gain = once ? 0.5f : stock_gain(path, ch);
    error = nullptr;
    ESP_LOGI(TAG, "playing %s: %u Hz, %u ch, %ld bytes (%.1f s), %s", path.c_str(), (unsigned) rate, ch, data_len, data_len / (double) (rate * ch * 2), once ? "once" : "looping");
    return true;
  }

  // MP3 (stock files): probe the first frame here so a bad file fails at once, then hand the file to the producer.
  // An offset seeks by the first frame's bitrate (exact for the stock files, which are constant-bitrate).
  bool start_mp3(esphome::speaker::Speaker *spk, const std::string &path, bool play_once) {
#if defined(HATCH_SD_MP3) && defined(HATCH_SD_RESAMPLE)
    Mp3Info mi;
    if (!mp3_probe(f, mi)) { ESP_LOGE(TAG, "no MP3 frames in %s", path.c_str()); error = "bad-mp3"; stop(spk); return false; }
    fseek(f, 0, SEEK_END); long len = ftell(f) - mi.audio_start;
    long skip = start_offset > 0 ? (long) (start_offset * mi.kbps * 125.0f) : 0;
    if (skip > len) skip = len;
    if (!producer.begin(f, true, mi.audio_start, len, skip, mi.rate, mi.ch, !play_once)) {
      error = producer.err ? producer.err : "no-memory"; stop(spk); return false;
    }
    f = nullptr; proc = true;
    return started(spk, path, play_once, mi.ch, mi.kbps ? len / (mi.kbps * 125.0) : 0, "MP3", mi.rate);
#else
    ESP_LOGE(TAG, "MP3 playback not built in: %s", path.c_str()); error = "unsupported"; stop(spk); return false;
#endif
  }
  // Common start for producer tracks: 48 kHz mono out, same fades and gains as a plain WAV.
  bool started(esphome::speaker::Speaker *spk, const std::string &p, bool play_once, uint16_t src_ch, double secs,
               const char *kind, uint32_t src_rate) {
    remaining = 0; have = off = 0; loops = 0;
    spk->set_audio_stream_info(esphome::audio::AudioStreamInfo(16, 1, OUT_RATE));
    hatch_level::reset();
    once = play_once; fade_s = once ? 0.03f : FADE_S;
    playing = true; this->path = p; rate_ = OUT_RATE; ch_ = 1; gain = 0.0f;
    track_gain = once ? 0.5f : stock_gain(p, src_ch);
    error = nullptr;
    ESP_LOGI(TAG, "playing %s: %s %u Hz, %u ch -> 48 kHz mono (%.1f s), %s", p.c_str(), kind, (unsigned) src_rate, src_ch, secs,
             once ? "once" : "looping");
    return true;
  }

  // Soft stop: ramp the loop down, let the speaker play out what is buffered, then stop (playing goes false).
  // A switch that is already draining keeps draining but forgets its next track, so Off always ends in silence (#43).
  void fade_out() { if (!playing) return; next_path.clear(); if (!draining) fading_out = true; }

  // Soft start / switch: start `p` now if idle, otherwise fade the current loop out first. Asking for the
  // track that is already looping (even mid fade-out) just keeps or brings it back, with no gap.
  bool request(esphome::speaker::Speaker *spk, const std::string &p) {
    if (!playing) return start(spk, p);
    if (!draining && !fade_done && path == p) { fading_out = false; next_path.clear(); return true; }
    next_path = p; fading_out = true;
    return true;
  }

  // Play a file once from the start (or offset), replacing whatever the card is playing without a fade.
  bool play_once(esphome::speaker::Speaker *spk, const std::string &p, float offset_s = 0.0f) { return start(spk, p, true, offset_s); }

  // Gain ramp (per sample, so there are no steps): towards 1 normally, towards 0 while fading out.
  void apply_gain(size_t bytes) {
    int16_t *s = (int16_t *) buf; size_t n = bytes / 2;
    if (gain < 1.0f || fading_out) {
      const float step = 1.0f / (fade_s * (float) rate_ * (float) ch_);
      for (size_t k = 0; k < n; k++) {
        gain += fading_out ? -step : step;
        if (gain > 1.0f) gain = 1.0f;
        if (gain < 0.0f) gain = 0.0f;
        s[k] = (int16_t) ((float) s[k] * gain * track_gain);
      }
      if (fading_out && gain <= 0.0f) fade_done = true;
    } else {
      const int32_t q = (int32_t) (track_gain * 32768.0f);       // steady state: fixed-point, no float per sample
      for (size_t k = 0; k < n; k++) s[k] = (int16_t) (((int32_t) s[k] * q) >> 15);
    }
  }

  // Called from the main loop every few ms: top up the speaker's buffer, rewind at the end (seamless loop).
  void pump(esphome::speaker::Speaker *spk) {
    if (!playing) return;
    if (draining) {                                  // fade-out written; wait for the speaker to play it out
      uint32_t t = esphome::millis() - drain_since;
      if (!spk->is_stopped()) {
        if (t < 3000) return;                        // the buffered tail is still playing out
        if (!stop_sent) { spk->stop(); stop_sent = true; }
        if (t < 4500) return;                        // let the I2S driver release the bus before the next start (#43)
      }
      std::string nxt = next_path;
      if (f) { fclose(f); f = nullptr; }
      if (proc) { producer.halt(); proc = false; }
      playing = false; draining = fading_out = fade_done = stop_sent = false; next_path.clear(); path.clear(); have = off = 0;
      ESP_LOGI(TAG, "faded out");
      if (!nxt.empty()) start(spk, nxt);
      return;
    }
    if (!f && !proc) return;
    for (int i = 0; i < 6; i++) {
      if (off >= have && fade_done) { spk->finish(); draining = true; stop_sent = false; drain_since = esphome::millis(); return; }
      if (off >= have && proc) {                     // producer track: take what the task has decoded
        // State first: END/FAIL are stored after the task's last write, so an empty read after seeing them really
        // means the track is over (read first, and a last block written in between looked like a failure).
        int st = producer.state.load();
        have = producer.ring.read(buf, sizeof(buf)); off = 0;
        if (have == 0) {
          if (st == Producer::END && once) { fade_done = true; finished = true; continue; }
          if (st == Producer::FAIL || st == Producer::END) {
            error = producer.err ? producer.err : "read";
            ESP_LOGE(TAG, "card decode failed (%s), stopping", error);
            stop(spk); read_error = true; return;
          }
          return;                                    // nothing decoded yet: come back next tick
        }
        apply_gain(have);
      } else if (off >= have) {
        if (remaining <= 0 && once) { fade_done = true; finished = true; continue; }   // end of a play-once file: drain and stop
        if (remaining <= 0) { fseek(f, data_start, SEEK_SET); remaining = data_len; loops++; }
        size_t want = remaining < (long) sizeof(buf) ? (size_t) remaining : sizeof(buf);
        have = fread(buf, 1, want, f); off = 0;
        if (have == 0) { ESP_LOGE(TAG, "read error, stopping"); stop(spk); read_error = true; error = "read"; return; }
        remaining -= (long) have;
        apply_gain(have);
      }
      size_t w = spk->play(buf + off, have - off);
      if (w > 0) hatch_level::push(buf + off, w, ch_);
      off += w;
      if (off < have) return;                        // speaker buffer full, come back next tick
    }
  }
};
static Player player;
}  // namespace hatch_sd

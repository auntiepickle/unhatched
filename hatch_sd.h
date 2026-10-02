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


// ---- Audio level tap (for the audio-reactive light effect) -------------------------------------
// Both audio paths report the PCM they hand to the speaker: the SD loop below and the media
// pipeline (HATCH PATCH in components/speaker). The speaker buffers ~1 s, so levels are queued
// with a due time and read back when the sound actually comes out.
namespace hatch_level {
static const int N = 256;                     // ring of (due time, level, flux) entries, ~10 ms apart
static volatile uint32_t due_ms[N];
static volatile uint16_t peak[N];
static volatile uint16_t flux_q[N];
static volatile uint32_t head = 0;            // written by the audio producer
static uint32_t tail = 0;                     // read by the light effect (main loop)
static volatile uint32_t delay_ms = 1000;     // speaker buffer_duration
// Per ~10 ms block: mean |sample| (level, far steadier than the peak) and mean |x[i] - x[i-1]| (flux: the
// first difference stresses attacks and highs, so drum hits stand out of vocals and bass for the Beat effect).
static uint32_t acc_sum = 0, acc_flux = 0, acc_n = 0, acc_start = 0;

inline void push(const uint8_t *data, size_t len, uint8_t channels) {
  const int16_t *s = (const int16_t *) data; size_t n = len / 2;
  for (size_t i = 1; i < n; i += 4) {
    int v = s[i]; if (v < 0) v = -v; acc_sum += (uint32_t) v;
    int d = s[i] - s[i - 1]; if (d < 0) d = -d; acc_flux += (uint32_t) d; acc_n++;
  }
  uint32_t now = esphome::millis();
  if (acc_start == 0) acc_start = now;
  if (now - acc_start >= 10 && acc_n > 0) {
    uint32_t p = acc_sum / acc_n, fx = acc_flux / acc_n;
    uint32_t h = head % N;
    due_ms[h] = now + delay_ms; peak[h] = (uint16_t) (p > 32767 ? 32767 : p); flux_q[h] = (uint16_t) (fx > 65535 ? 65535 : fx);
    head = head + 1; acc_sum = 0; acc_flux = 0; acc_n = 0; acc_start = now;
  }
}

static float flux_now = 0;                    // flux of the block due now; updated by current()

// Level (mean |sample|, 0..1) of the audio that is coming out of the speaker now; decays to 0 when nothing plays.
// Also refreshes flux_now. Call once per effect tick.
inline float current() {
  static float lvl = 0; static uint32_t last = 0;
  uint32_t now = esphome::millis(); float got = -1, gotf = 0;
  if (head - tail > (uint32_t) N) tail = head - N;
  while (tail != head && (int32_t) (now - due_ms[tail % N]) >= 0) {
    got = peak[tail % N] / 32767.0f; float f = flux_q[tail % N] / 32767.0f; if (f > gotf) gotf = f; tail++;
  }
  if (got >= 0) { lvl = got; flux_now = gotf; last = now; } else if (now - last > 300) { lvl *= 0.95f; flux_now *= 0.95f; }
  return lvl;
}
}  // namespace hatch_level

extern "C" void hatch_audio_tap(const uint8_t *data, size_t len, uint8_t channels) { hatch_level::push(data, len, channels); }

namespace hatch_sd {
static const char *const TAG = "hatch_sd";
static sdmmc_card_t *card = nullptr;
static bool mounted = false;

inline bool mount() {
  if (mounted) return true;
  sdmmc_host_t host = SDMMC_HOST_DEFAULT();
  host.slot = SDMMC_HOST_SLOT_1;
  host.max_freq_khz = SDMMC_FREQ_DEFAULT;          // 20 MHz (stock runs 40 MHz; no need)
  sdmmc_slot_config_t slot = SDMMC_SLOT_CONFIG_DEFAULT();
  slot.width = 1;                                   // 1-bit bus, like stock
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
  long data_start = 0, data_len = 0, remaining = 0;
  uint8_t buf[4096];
  size_t have = 0, off = 0;
  bool playing = false;
  std::string path;                                  // track currently looping
  uint32_t loops = 0;
  // Fades: every start ramps in, every stop/switch requested through request()/fade_out() ramps out first.
  float gain = 0.0f; uint32_t rate_ = 32000; uint16_t ch_ = 1;
  bool fading_out = false, fade_done = false, draining = false; uint32_t drain_since = 0;
  std::string next_path;                             // track to start once the fade-out has drained
  static constexpr float FADE_S = 1.5f;
  // Stock playback gain (notes/stock-audio-analysis.md): the built-in files are peak-normalised to 0 dBFS and
  // the stock firmware plays mono files at 50 % and stereo at 64 %, with extra cuts for the loudest/bassiest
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
    if (playing) { spk->stop(); ESP_LOGI(TAG, "stopped"); }
    playing = false; have = off = 0; path.clear();
    fading_out = fade_done = draining = false; next_path.clear(); gain = 0.0f;
  }

  // Parse RIFF chunks (handles the JUNK/fact/bext chunks some stock files carry), then start looping.
  bool start(esphome::speaker::Speaker *spk, const std::string &path) {
    stop(spk);
    if (!mount()) return false;
    f = fopen(path.c_str(), "rb");
    if (!f) { ESP_LOGE(TAG, "cannot open %s", path.c_str()); return false; }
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
    remaining = data_len; have = off = 0; loops = 0;
    spk->set_audio_stream_info(esphome::audio::AudioStreamInfo(bits, ch, rate));
    playing = true; this->path = path; rate_ = rate; ch_ = ch; gain = 0.0f; track_gain = stock_gain(path, ch);
    ESP_LOGI(TAG, "playing %s: %u Hz, %u ch, %ld bytes (%.1f s), looping", path.c_str(), (unsigned) rate, ch, data_len, data_len / (double) (rate * ch * 2));
    return true;
  }

  // Soft stop: ramp the loop down, let the speaker play out what is buffered, then stop (playing goes false).
  void fade_out() { if (playing && !draining) { fading_out = true; next_path.clear(); } }

  // Soft start / switch: start `p` now if idle, otherwise fade the current loop out first. Asking for the
  // track that is already looping (even mid fade-out) just keeps or brings it back, with no gap.
  bool request(esphome::speaker::Speaker *spk, const std::string &p) {
    if (!playing) return start(spk, p);
    if (!draining && !fade_done && path == p) { fading_out = false; next_path.clear(); return true; }
    next_path = p; fading_out = true;
    return true;
  }

  // Called from the main loop every few ms: top up the speaker's buffer, rewind at the end (seamless loop).
  void pump(esphome::speaker::Speaker *spk) {
    if (!playing) return;
    if (draining) {                                  // fade-out written; wait for the speaker to play it out
      if (!spk->is_stopped() && esphome::millis() - drain_since < 3000) return;
      if (!spk->is_stopped()) spk->stop();
      std::string nxt = next_path;
      if (f) { fclose(f); f = nullptr; }
      playing = false; draining = fading_out = fade_done = false; next_path.clear(); path.clear(); have = off = 0;
      ESP_LOGI(TAG, "faded out");
      if (!nxt.empty()) start(spk, nxt);
      return;
    }
    if (!f) return;
    for (int i = 0; i < 6; i++) {
      if (off >= have && fade_done) { spk->finish(); draining = true; drain_since = esphome::millis(); return; }
      if (off >= have) {
        if (remaining <= 0) { fseek(f, data_start, SEEK_SET); remaining = data_len; loops++; }
        size_t want = remaining < (long) sizeof(buf) ? (size_t) remaining : sizeof(buf);
        have = fread(buf, 1, want, f); off = 0;
        if (have == 0) { ESP_LOGE(TAG, "read error, stopping"); stop(spk); return; }
        remaining -= (long) have;
        // Gain ramp (per sample, so there are no steps): towards 1 normally, towards 0 while fading out.
        {
          int16_t *s = (int16_t *) buf; size_t n = have / 2;
          if (gain < 1.0f || fading_out) {
            const float step = 1.0f / (FADE_S * (float) rate_ * (float) ch_);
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
      }
      size_t w = spk->play(buf + off, have - off);
      if (w > 0) hatch_level::push(buf + off, w, 1);
      off += w;
      if (off < have) return;                        // speaker buffer full, come back next tick
    }
  }
};
static Player player;
}  // namespace hatch_sd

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

  void stop(esphome::speaker::Speaker *spk) {
    if (f) { fclose(f); f = nullptr; }
    if (playing) { spk->stop(); ESP_LOGI(TAG, "stopped"); }
    playing = false; have = off = 0; path.clear();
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
    playing = true; this->path = path;
    ESP_LOGI(TAG, "playing %s: %u Hz, %u ch, %ld bytes (%.1f s), looping", path.c_str(), (unsigned) rate, ch, data_len, data_len / (double) (rate * ch * 2));
    return true;
  }

  // Called from the main loop every few ms: top up the speaker's buffer, rewind at the end (seamless loop).
  void pump(esphome::speaker::Speaker *spk) {
    if (!playing || !f) return;
    for (int i = 0; i < 6; i++) {
      if (off >= have) {
        if (remaining <= 0) { fseek(f, data_start, SEEK_SET); remaining = data_len; loops++; }
        size_t want = remaining < (long) sizeof(buf) ? (size_t) remaining : sizeof(buf);
        have = fread(buf, 1, want, f); off = 0;
        if (have == 0) { ESP_LOGE(TAG, "read error, stopping"); stop(spk); return; }
        remaining -= (long) have;
      }
      size_t w = spk->play(buf + off, have - off);
      off += w;
      if (off < have) return;                        // speaker buffer full, come back next tick
    }
  }
};
static Player player;
}  // namespace hatch_sd

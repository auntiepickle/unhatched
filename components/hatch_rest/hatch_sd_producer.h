// Stock-file decoding for the card player (components/hatch_rest/hatch_sd.h): MP3 and 44.1 kHz WAV in, 48 kHz mono
// 16-bit out through a lock-free ring. Kept free of ESPHome's speaker and SD code so tests/host/run.sh can build it.
#pragma once
#include <algorithm>
#include <atomic>
#include <cctype>
#include <cstdio>
#include <cstring>
#include <memory>
#include <string>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_heap_caps.h"
#include "esphome/core/defines.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
// Needs ESPHome's audio libraries: the resampler (esp-audio-libs, always there with the speaker media player) and the
// MP3 decoder (there when the media player declares MP3 support). Without them those files answer "error:unsupported".
#if __has_include(<resampler.h>)
#include <resampler.h>
#define HATCH_SD_RESAMPLE 1
#endif
#if defined(USE_AUDIO_MP3_SUPPORT) && __has_include(<micro_mp3/mp3_decoder.h>)
#include <micro_mp3/mp3_decoder.h>
#define HATCH_SD_MP3 1
#endif

namespace hatch_sd {
static const char *const PTAG = "hatch_sd";

// ---- Stock files: MP3 and 44.1 kHz WAV ------------------------------------------------------------------------
// The stock card also carries the other Hatch products' audio (/Sleep_Sounds, /RestMini_Sounds, /Restore_Sounds,
// /Downloaded): about 117 hours, mostly 44.1 kHz MP3 and 44.1 kHz stereo WAV. The output plays 44.1 kHz at half
// speed (docs/audio.md) and an MP3 costs about a third of a core to decode here, so these files go through a
// producer task on core 0: read -> decode (MP3) -> mono -> resample to 48 kHz -> a lock-free ring in PSRAM. The
// main loop's pump() drains the ring with the same fades and gains as the plain-WAV path. Plain WAVs at the other
// rates (the Rest sounds, everything in /Playtime) never touch this code: pump() still reads them itself.
static const uint32_t OUT_RATE = 48000;

// One producer (the task), one consumer (the main loop). Byte counters wrap at 2^32; CAP is a power of two, so
// they stay continuous across the wrap (a loop can run all night).
struct PcmRing {
  static constexpr size_t CAP = 65536;               // 0.68 s at 48 kHz mono; the speaker's own buffer holds 3 s
  uint8_t *buf = nullptr;
  std::atomic<uint32_t> w{0}, r{0};
  bool ready() {
    if (!buf) buf = (uint8_t *) heap_caps_malloc(CAP, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    return buf != nullptr;
  }
  size_t used() const { return w.load(std::memory_order_acquire) - r.load(std::memory_order_acquire); }
  size_t write(const uint8_t *d, size_t n) {
    uint32_t wi = w.load(std::memory_order_relaxed);
    size_t space = CAP - (size_t) (wi - r.load(std::memory_order_acquire));
    if (n > space) n = space;
    size_t at = wi & (CAP - 1), a = n < CAP - at ? n : CAP - at;
    memcpy(buf + at, d, a); memcpy(buf, d + a, n - a);
    w.store(wi + (uint32_t) n, std::memory_order_release);
    return n;
  }
  size_t read(uint8_t *d, size_t n) {
    uint32_t ri = r.load(std::memory_order_relaxed);
    size_t avail = (size_t) (w.load(std::memory_order_acquire) - ri);
    if (n > avail) n = avail;
    size_t at = ri & (CAP - 1), a = n < CAP - at ? n : CAP - at;
    memcpy(d, buf + at, a); memcpy(d + a, buf, n - a);
    r.store(ri + (uint32_t) n, std::memory_order_release);
    return n;
  }
  void reset() { w.store(0); r.store(0); }           // only while the producer is idle
};

// MPEG audio Layer III frame header: length in bytes (or -1), sample rate, channels, bitrate.
inline int mp3_frame_len(const uint8_t *h, uint32_t &rate, uint16_t &ch, uint32_t &kbps) {
  if (h[0] != 0xFF || (h[1] & 0xE0) != 0xE0) return -1;
  int ver = (h[1] >> 3) & 3, layer = (h[1] >> 1) & 3;    // ver: 3 MPEG1, 2 MPEG2, 0 MPEG2.5; layer 1 = Layer III
  int bi = (h[2] >> 4) & 15, si = (h[2] >> 2) & 3, pad = (h[2] >> 1) & 1;
  if (ver == 1 || layer != 1 || bi == 0 || bi == 15 || si == 3) return -1;
  static const uint16_t BR1[15] = {0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320};
  static const uint16_t BR2[15] = {0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160};
  static const uint32_t SR[3] = {44100, 48000, 32000};
  kbps = ver == 3 ? BR1[bi] : BR2[bi];
  rate = SR[si] >> (ver == 3 ? 0 : ver == 2 ? 1 : 2);
  ch = ((h[3] >> 6) & 3) == 3 ? 1 : 2;
  return (int) ((ver == 3 ? 144 : 72) * kbps * 1000 / rate) + pad;
}

// First audio frame after an optional ID3v2 tag, confirmed by the header of the frame after it.
struct Mp3Info { long audio_start = -1; uint32_t rate = 0; uint16_t ch = 0; uint32_t kbps = 0; };
inline bool mp3_probe(FILE *f, Mp3Info &mi) {
  static uint8_t scan[4096 + 4];
  uint8_t h[10]; long pos = 0;
  fseek(f, 0, SEEK_SET);
  if (fread(h, 1, 10, f) == 10 && memcmp(h, "ID3", 3) == 0)
    pos = 10 + (((long) (h[6] & 0x7F) << 21) | ((long) (h[7] & 0x7F) << 14) | ((h[8] & 0x7F) << 7) | (h[9] & 0x7F)) +
          ((h[5] & 0x10) ? 10 : 0);
  for (long base = pos; base < pos + 65536; base += 4096) {
    fseek(f, base, SEEK_SET);
    size_t n = fread(scan, 1, sizeof scan, f);
    if (n < 4) return false;
    for (size_t i = 0; i + 4 <= n; i++) {
      uint32_t r1, r2, k1, k2; uint16_t c1, c2; uint8_t nx[4];
      int len = mp3_frame_len(scan + i, r1, c1, k1);
      if (len <= 0) continue;
      long here = base + (long) i;
      fseek(f, here + len, SEEK_SET);
      if (fread(nx, 1, 4, f) == 4 && mp3_frame_len(nx, r2, c2, k2) > 0 && r2 == r1) {
        mi.audio_start = here; mi.rate = r1; mi.ch = c1; mi.kbps = k1;
        return true;
      }
    }
  }
  return false;
}

inline bool ends_with_ci(const std::string &s, const char *suf) {
  size_t n = strlen(suf);
  if (s.size() < n) return false;
  for (size_t i = 0; i < n; i++) if (tolower((unsigned char) s[s.size() - n + i]) != suf[i]) return false;
  return true;
}

// The producer task (core 0, priority 5 like the media pipeline's decoder; the two never run at once).
struct Producer {
  enum : int { IDLE = 0, RUN = 1, END = 2, FAIL = 3 };
  std::atomic<int> state{IDLE};
  std::atomic<bool> stop_req{false};
  TaskHandle_t task = nullptr;
  PcmRing ring;
  // The job, written by the main loop while the task is idle. The task owns `f` from begin() until it finishes.
  FILE *f = nullptr; bool mp3 = false, loop = false;
  long start = 0, len = 0, seek = 0;                 // WAV: data chunk; MP3: first frame to end of file; seek: bytes
  uint32_t rate = 0; uint16_t ch = 1;
  const char *err = nullptr;
  uint32_t decode_errors = 0;
  static constexpr size_t IN_BYTES = 4096, MAX_FRAMES = 1152, OUT_FRAMES = 1400;
  uint8_t *in = nullptr; int16_t *pcm = nullptr, *mono = nullptr, *out = nullptr;
#ifdef HATCH_SD_RESAMPLE
  std::unique_ptr<esp_audio_libs::resampler::Resampler> rs;
#endif
  uint32_t cur_rate = 0;

  static void *ps(size_t n) {
    void *p = heap_caps_malloc(n, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    return p ? p : heap_caps_malloc(n, MALLOC_CAP_8BIT);
  }
  bool ensure() {
    if (!ring.ready()) return false;
    if (!in) in = (uint8_t *) ps(IN_BYTES);
    if (!pcm) pcm = (int16_t *) ps(MAX_FRAMES * 2 * sizeof(int16_t));
    if (!mono) mono = (int16_t *) ps(MAX_FRAMES * sizeof(int16_t));
    if (!out) out = (int16_t *) ps(OUT_FRAMES * sizeof(int16_t));
    if (!in || !pcm || !mono || !out) return false;
    if (!task) xTaskCreatePinnedToCore(&Producer::entry, "hatch_sd_dec", 6144, this, 5, &task, 0);
    return task != nullptr;
  }

  // Main loop: start a job. On false the caller still owns (and closes) the file.
  bool begin(FILE *file, bool is_mp3, long s, long l, long sk, uint32_t r, uint16_t c, bool lp) {
    if (!ensure()) { err = "no-memory"; return false; }
    if (state.load() == RUN && stop_req.load()) { err = "busy"; return false; }   // a stop already timed out: don't wait again
    halt();
    if (state.load() == RUN) { err = "busy"; return false; }
    f = file; mp3 = is_mp3; start = s; len = l; seek = sk; rate = r; ch = c; loop = lp; err = nullptr; decode_errors = 0;
    ring.reset(); stop_req.store(false); state.store(RUN);
    xTaskNotifyGive(task);
    return true;
  }
  // Main loop: stop the job (the task closes the file) and empty the ring. Waits at most 500 ms; a frame takes ~10.
  void halt() {
    if (state.load() == RUN) {
      stop_req.store(true);
      uint32_t t0 = esphome::millis();
      while (state.load() == RUN && esphome::millis() - t0 < 500) vTaskDelay(1);
      if (state.load() == RUN) { ESP_LOGE(PTAG, "decoder did not stop"); return; }
    }
    state.store(IDLE); stop_req.store(false); ring.reset();
  }

  static void entry(void *arg) {
    auto *p = (Producer *) arg;
    for (;;) {
      ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
      if (p->state.load() == RUN) p->run();
    }
  }
  void run() {
    cur_rate = 0;
    bool ok = mp3 ? run_mp3() : run_wav();
#ifdef HATCH_SD_RESAMPLE
    rs.reset();
#endif
    if (f) { fclose(f); f = nullptr; }
    if (decode_errors) ESP_LOGW(PTAG, "%u MP3 frames skipped", (unsigned) decode_errors);
#ifdef ESP_PLATFORM
    ESP_LOGI(PTAG, "decoder %s (stack: %u bytes never used)", stop_req.load() ? "stopped" : ok ? "done" : "failed",
             (unsigned) uxTaskGetStackHighWaterMark(nullptr));
#endif
    state.store(stop_req.load() ? IDLE : ok ? END : FAIL);
  }

  bool set_rate(uint32_t r) {
    if (r == cur_rate) return true;
    cur_rate = r;
#ifdef HATCH_SD_RESAMPLE
    rs.reset();
    if (r == OUT_RATE) return true;
    rs.reset(new esp_audio_libs::resampler::Resampler(MAX_FRAMES, OUT_FRAMES));
    // ESPHome's own settings for its resampler speaker: 16 taps, 32 filters, no extra filter when upsampling.
    esp_audio_libs::resampler::ResamplerConfiguration cfg = {(float) r, (float) OUT_RATE, 16, 16, 1, r > OUT_RATE, false, 16, 32};
    if (!rs->initialize(cfg)) { rs.reset(); err = "no-memory"; return false; }
    return true;
#else
    if (r == OUT_RATE) return true;
    err = "unsupported"; return false;
#endif
  }
  // Mono 48 kHz into the ring; waits while it is full. False once a stop is requested.
  bool emit(const int16_t *s, size_t frames) {
    const uint8_t *p = (const uint8_t *) s; size_t n = frames * 2;
    while (n > 0) {
      if (stop_req.load()) return false;
      size_t w = ring.write(p, n); p += w; n -= w;
      if (n > 0) vTaskDelay(pdMS_TO_TICKS(10));
    }
    return true;
  }
  // `frames` interleaved frames (at most MAX_FRAMES) at cur_rate -> mono -> 48 kHz -> ring.
  bool process(const int16_t *s, size_t frames, uint16_t chans) {
    const int16_t *m = s;
    if (chans == 2) {
      for (size_t i = 0; i < frames; i++) mono[i] = (int16_t) (((int32_t) s[2 * i] + s[2 * i + 1]) >> 1);
      m = mono;
    }
#ifdef HATCH_SD_RESAMPLE
    if (!rs) return emit(m, frames);
    size_t pos = 0;
    while (pos < frames) {
      auto res = rs->resample((const uint8_t *) (m + pos), (uint8_t *) out, frames - pos, OUT_FRAMES, 0.0f);
      pos += res.frames_used;
      if (res.frames_generated && !emit(out, res.frames_generated)) return false;
      if (!res.frames_used && !res.frames_generated) break;
    }
    return !stop_req.load();
#else
    return emit(m, frames);
#endif
  }

  bool run_wav() {
    if (!set_rate(rate)) return false;
    const long fb = (long) ch * 2;
    long pos = seek < len ? seek - seek % fb : len;
    fseek(f, start + pos, SEEK_SET);
    long remaining = len - pos;
    while (!stop_req.load()) {
      if (remaining <= 0) {
        if (!loop) return true;
        fseek(f, start, SEEK_SET); remaining = len;          // seamless: the resampler keeps its history
      }
      size_t want = (size_t) std::min((long) MAX_FRAMES * fb, remaining);
      size_t got = fread(pcm, 1, want, f);
      if (got == 0) { err = "read"; return false; }
      remaining -= (long) got;
      if (!process(pcm, got / fb, ch)) return true;
    }
    return true;
  }

  bool run_mp3() {
#ifdef HATCH_SD_MP3
    std::unique_ptr<micro_mp3::Mp3Decoder> dec(new micro_mp3::Mp3Decoder());
    if (!set_rate(rate)) return false;
    fseek(f, start + seek, SEEK_SET);
    size_t have = 0, off = 0; uint16_t c = ch; uint32_t frames = 0, stuck = 0; bool eof = false;
    while (!stop_req.load()) {
      if (off >= have) {
        if (eof) {
          if (frames == 0 && seek == 0) { err = "bad-mp3"; return false; }   // not one decodable frame
          if (!loop) return true;
          // reset(): the bit reservoir must not reach across the seam. It frees the decoder's memory and the next
          // decode() allocates it again; nothing loops an MP3 today (Sound lists WAVs only, Card Play plays once).
          fseek(f, start, SEEK_SET); dec->reset(); eof = false; frames = 0; seek = 0; continue;
        }
        have = fread(in, 1, IN_BYTES, f); off = 0;
        if (have == 0) { if (ferror(f)) { err = "read"; return false; } eof = true; continue; }
      }
      size_t used = 0, samples = 0;
      auto r = dec->decode(in + off, have - off, (uint8_t *) pcm, MAX_FRAMES * 2 * sizeof(int16_t), used, samples);
      off += used;
      if (r == micro_mp3::MP3_STREAM_INFO_READY || r == micro_mp3::MP3_STREAM_INFO_CHANGED) {
        c = dec->get_channels();
        if (c < 1 || c > 2 || !set_rate(dec->get_sample_rate())) { if (!err) err = "bad-mp3"; return false; }
        continue;
      }
      if (r == micro_mp3::MP3_NEED_MORE_DATA) {        // used == 0: the decoder shifted its own buffer; call again
        if (used == 0 && ++stuck > 64) { off = have; stuck = 0; }   // (it always moves on; this is only a backstop)
        continue;
      }
      stuck = 0;
      if (r == micro_mp3::MP3_DECODE_ERROR) { decode_errors++; if (used == 0) off++; continue; }
      if (r < 0) { err = r == micro_mp3::MP3_ALLOCATION_FAILED ? "no-memory" : "bad-mp3"; return false; }
      if (samples > 0) {
        frames++;
        if (samples > MAX_FRAMES) samples = MAX_FRAMES;
        if (!process(pcm, samples, c)) return true;
      }
    }
    return true;
#else
    err = "unsupported";
    return false;
#endif
  }
};
static Producer producer;
}  // namespace hatch_sd

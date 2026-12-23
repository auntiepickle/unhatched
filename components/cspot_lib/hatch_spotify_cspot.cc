// Spotify Connect receiver for the Hatch, on cspot. Compiled inside cspot_lib; no ESPHome headers here.
//
// Who runs what:
//   web server task   GET /spotify_info copies a cached string; POST hands four strings over. Nothing else:
//                     its stack is 4 KB, and JSON or key exchange there crashed the device (2026-12-21).
//   "spotify" task    key exchange, login, the session's packet loop. 24 KB stack in PSRAM.
//   cspot's own tasks network reader, track queue, Vorbis decoder (stacks in PSRAM). The decoder calls on_pcm().
//   main loop         hatch_spotify_cspot_read_pcm() and the small state getters (hatch_rest/hatch_spotify.h).
// Tasks with a PSRAM stack allocate from PSRAM (hatch_psram_alloc.c); they must never write to flash.
//
// Audio: Spotify delivers 44.1 kHz stereo, which this hardware plays at half speed, so
// on_pcm() turns it into 48 kHz mono before it goes into the ring the main loop reads.
#include "hatch_spotify_cspot.h"

#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <exception>
#include <functional>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <variant>
#include <vector>

#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "esp_memory_utils.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "mbedtls/base64.h"
#include "mdns.h"

#include <BellLogger.h>
#include <CSpotContext.h>
#include <LoginBlob.h>
#include <SpircHandler.h>
#include <TrackPlayer.h>

#include "hatch_resample.h"

extern "C" void hatch_psram_alloc_take_slowest(uint32_t *us, uint32_t *size);
void hatch_cspot_token_reset();     // cspot_patched/AccessKeyFetcher.cpp
bool hatch_cspot_token_refused();

namespace {

enum { LOG_E = 1, LOG_W = 2, LOG_I = 3, LOG_D = 5 };
hatch_spotify_log_fn log_fn_ = nullptr;

void vlogf(int level, const char *fmt, va_list ap) {
  if (!log_fn_) return;
  char buf[320];
  vsnprintf(buf, sizeof buf, fmt, ap);
  log_fn_(level, buf);
}
void logf(int level, const char *fmt, ...) __attribute__((format(printf, 2, 3)));
void logf(int level, const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  vlogf(level, fmt, ap);
  va_end(ap);
}

// cspot logs through this (its default logger is never created: without one, its first log line is a null call).
class Logger : public bell::AbstractLogger {
 public:
  void debug(std::string, int, std::string, const char *, ...) override {}
  void error(std::string, int, std::string, const char *format, ...) override {
    va_list ap;
    va_start(ap, format);
    vlogf(LOG_W, format, ap);
    va_end(ap);
  }
  void info(std::string, int, std::string, const char *format, ...) override {
    if (strncmp(format, "Received packet", 15) == 0) return;   // one per network packet
    va_list ap;
    va_start(ap, format);
    vlogf(LOG_D, format, ap);
    va_end(ap);
  }
};

// Byte ring in PSRAM. One writer (the decoder), one reader (the main loop), cleared from a third task.
class Ring {
 public:
  bool init(size_t cap) {
    buf_ = (uint8_t *) heap_caps_malloc(cap, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    m_ = xSemaphoreCreateMutex();
    cap_ = buf_ ? cap : 0;
    return buf_ && m_;
  }
  size_t size() { lock(); size_t n = count_; unlock(); return n; }
  size_t space() { lock(); size_t n = cap_ - count_; unlock(); return n; }
  uint32_t read_total() { lock(); uint32_t n = rd_total_; unlock(); return n; }
  uint32_t write_total() { lock(); uint32_t n = wr_total_; unlock(); return n; }
  bool write(const uint8_t *d, size_t n) {            // all or nothing
    lock();
    bool ok = n <= cap_ - count_;
    if (ok) {
      size_t head = (tail_ + count_) % cap_, first = n < cap_ - head ? n : cap_ - head;
      memcpy(buf_ + head, d, first);
      memcpy(buf_, d + first, n - first);
      count_ += n; wr_total_ += n;
    }
    unlock();
    return ok;
  }
  size_t read(uint8_t *out, size_t n, size_t *left) {
    lock();
    if (n > count_) n = count_;
    size_t first = n < cap_ - tail_ ? n : cap_ - tail_;
    memcpy(out, buf_ + tail_, first);
    memcpy(out + first, buf_, n - first);
    tail_ = (tail_ + n) % cap_; count_ -= n; rd_total_ += n;
    *left = count_;
    unlock();
    return n;
  }
  void clear() { lock(); rd_total_ += count_; tail_ = count_ = 0; unlock(); }

 private:
  void lock() { xSemaphoreTake(m_, portMAX_DELAY); }
  void unlock() { xSemaphoreGive(m_); }
  uint8_t *buf_ = nullptr;
  size_t cap_ = 0, tail_ = 0, count_ = 0;
  uint32_t rd_total_ = 0, wr_total_ = 0;               // bytes ever read / written (wrap-safe differences)
  SemaphoreHandle_t m_ = nullptr;
};

// 6 s of 48 kHz mono. The decoder stops for about 2 s at every track change (cspot opens the next track's
// stream only then) and for a second or more when a packet is lost on the way; 2 s of ring was left with 0.35 s
// at each change (measured 2026-12-21). Pause, skip and seek do not wait for the ring: they drop it.
const size_t RING_BYTES = 576 * 1024;
const uint32_t TASK_STACK = 24 * 1024;
const size_t MAX_USER = 29;                             // cspot's login message has room for 30 bytes with the end mark

std::string device_name_;
int web_port_ = 80;
uint32_t start_delay_ms_ = 0;

SemaphoreHandle_t mtx_ = nullptr;                       // guards info_json_, pending_, track_
std::string info_json_;
struct Creds { std::string user, blob, key, dev; };
std::unique_ptr<Creds> pending_;
std::string track_;
bool track_dirty_ = false;

std::atomic<bool> held_back_{false}, ready_{false}, session_up_{false};
std::atomic<bool> started_{false}, playing_{false}, depleted_{false}, rs_reset_{false}, pause_req_{false};
std::atomic<bool> mark_pending_{false};
std::atomic<uint32_t> mark_{0};
std::atomic<int> vol_from_app_{-1}, vol_to_app_{-1}, device_volume_{0};

std::atomic<uint32_t> alloc_fails_{0}, alloc_fail_size_{0};
void on_alloc_failed(size_t size, uint32_t caps, const char *) {
  // A failed PSRAM-first attempt of hatch_psram_alloc.c is not a failure (internal RAM is tried next).
  if (caps & MALLOC_CAP_SPIRAM) return;
  alloc_fails_++; alloc_fail_size_ = size;
}

// Diagnostic: the longest time each core kept a high-priority task waiting (a 5 ms sleeper above the speaker
// task's priority). The speaker task loses step with the DAC when it is held up for about 50 ms.
std::atomic<uint32_t> stall_us_[2];
std::atomic<int> decoder_prio_{0};
std::atomic<uint32_t> last_pcm_ms_{0};                  // when the decoder last offered audio
// "Playing", and the decoder has offered nothing for this long: the session is stuck (the network is away, or
// cspot's queue lost its place). It is ended, so that the Hatch is "ready" again instead of silent for ever.
const uint32_t STUCK_MS = 120000;
// Less decoded audio than this, and the address of a track that is not needed yet is not asked for (see
// hatch_cspot_buffer_low() below): two seconds.
const size_t PRELOAD_MIN_BYTES = 192 * 1000;
// Health of the audio supply, for the statistics line: the least the ring held since the last line, and how
// often the speaker went 0.6 s without audio in the middle of the music (a gap that is heard).
std::atomic<uint32_t> ring_low_{UINT32_MAX}, ran_empty_{0};
std::atomic<bool> had_audio_{false};                    // the speaker got audio since the ring was last dropped
void stall_probe(void *arg) {
  const int core = (int) (intptr_t) arg;
  int64_t last = esp_timer_get_time();
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(5));
    const int64_t now = esp_timer_get_time();
    const uint32_t gap = (uint32_t) (now - last) - 5000;
    last = now;
    if ((int32_t) gap > 0 && gap > stall_us_[core].load()) stall_us_[core] = gap;
  }
}

Ring ring_;
hatch_resample::StereoToMono48 rs_(44100, 32768);
// Track bookkeeping. Spotify must be told once, when the first audio of another track reaches the speaker:
// last_ = the track last decoded, heard_ = the track last reported, mark_hash_ = the one a report is owed for.
std::atomic<size_t> last_track_hash_{0}, heard_hash_{0}, mark_hash_{0};

struct Lock {
  Lock() { xSemaphoreTake(mtx_, portMAX_DELAY); }
  ~Lock() { xSemaphoreGive(mtx_); }
};

// Decoder task: 16-bit stereo 44.1 kHz in. Returning 0 makes cspot wait 50 ms and offer the same data again.
size_t on_pcm(uint8_t *data, size_t bytes, std::string_view track_id) {
  static int16_t out[320];
  decoder_prio_ = (int) uxTaskPriorityGet(nullptr);     // diagnostic: must stay at its own (3), see cspot_patched/README.md
  last_pcm_ms_ = (uint32_t) (esp_timer_get_time() / 1000);   // the decoder has audio to give (for the watchdog)
  if (!playing_.load()) return 0;
  size_t frames = bytes / 4;
  if (frames == 0) return bytes;
  if (frames > 256) frames = 256;
  if (ring_.space() < rs_.max_out(frames) * 2) return 0;
  if (rs_reset_.exchange(false)) rs_.reset();
  size_t h = std::hash<std::string_view>()(track_id);
  if (h == 0) h = 1;
  if (h != last_track_hash_.load()) {
    last_track_hash_ = h;
    if (h == heard_hash_.load()) {
      mark_pending_ = false;                             // back in the track that is playing (a seek near its end)
    } else {                                             // first audio of another track: tell Spotify when it is heard
      mark_ = ring_.write_total();
      mark_hash_ = h;
      mark_pending_ = true;
    }
  }
  size_t n = rs_.process((const int16_t *) data, frames, out, sizeof(out) / sizeof(out[0]));
  ring_.write((const uint8_t *) out, n * 2);
  return frames * 4;
}

void drop_audio() {
  had_audio_ = false;
  ring_.clear();
  rs_reset_ = true;
  // What was dropped is never heard: a report that is still owed is for the next audio that is written.
  if (mark_pending_.load()) mark_ = ring_.write_total();
}

// Called by cspot from its own tasks.
void on_event(std::unique_ptr<cspot::SpircHandler::Event> ev) {
  using ET = cspot::SpircHandler::EventType;
  switch (ev->eventType) {
    case ET::PLAYBACK_START:
      drop_audio();
      depleted_ = false; last_track_hash_ = 0; heard_hash_ = 0; started_ = true;   // a loaded track is always reported
      logf(LOG_I, "track loading");
      break;
    case ET::PLAY_PAUSE:
      if (auto *p = std::get_if<bool>(&ev->data)) {
        playing_ = started_.load() && !*p;
        logf(LOG_I, "%s", *p ? "paused" : "playing");
      }
      break;
    case ET::FLUSH: case ET::SEEK: case ET::NEXT: case ET::PREV:
      drop_audio();
      break;
    case ET::DISC:                                       // another device took over
      playing_ = false; started_ = false;
      drop_audio();
      logf(LOG_I, "playback moved to another device");
      break;
    case ET::DEPLETED:
      depleted_ = true;
      break;
    case ET::VOLUME:
      if (auto *v = std::get_if<int>(&ev->data)) vol_from_app_ = *v;
      break;
    case ET::TRACK_INFO:
      if (auto *t = std::get_if<cspot::TrackInfo>(&ev->data)) {
        Lock l;
        track_ = t->name + (t->artist.empty() ? "" : " - " + t->artist);
        track_dirty_ = true;
      }
      break;
    default:
      break;
  }
}

std::unique_ptr<Creds> take_pending() {
  Lock l;
  return std::move(pending_);
}

size_t b64_len(const std::string &s) {
  size_t n = 0;
  mbedtls_base64_decode(nullptr, 0, &n, (const unsigned char *) s.data(), s.size());
  return n;
}

// Checks a login request and loads it into the blob. False (logged): not a usable login, and nothing has
// changed, so a session that is running goes on. The endpoint is open to the whole LAN.
bool load_login(const std::shared_ptr<cspot::LoginBlob> &blob, std::unique_ptr<Creds> creds) {
  auto user = blob->username;                            // a running session reconnects with these
  auto auth = blob->authData;
  int type = blob->authType;
  try {
    if (creds->user.empty() || creds->user.size() > MAX_USER || b64_len(creds->key) != 96 || b64_len(creds->blob) < 64)
      throw std::runtime_error("malformed");
    std::map<std::string, std::string> q = {
        {"userName", creds->user}, {"blob", creds->blob}, {"clientKey", creds->key}, {"deviceName", creds->dev}};
    blob->loadZeroconfQuery(q);                          // throws unless the request is signed for our key
    // cspot copies these into fixed fields of 30 and 512 bytes without looking (AuthChallenges.cpp).
    if (blob->username.size() > MAX_USER || blob->authData.empty() || blob->authData.size() > 512)
      throw std::runtime_error("credentials do not fit");
    return true;
  } catch (const std::exception &e) {
    logf(LOG_W, "login request refused: %s", e.what());
  } catch (...) {
    logf(LOG_W, "login request refused");
  }
  blob->username = user; blob->authData = auth; blob->authType = type;
  return false;
}

// Ends the session's tasks on every way out of run_session, exceptions included. Without it an exception
// left cspot's tasks running and its destructors waiting for them for ever.
struct SessionGuard {
  std::shared_ptr<cspot::Context> ctx;
  std::shared_ptr<cspot::SpircHandler> handler;
  ~SessionGuard() {
    session_up_ = false; playing_ = false; started_ = false;
    try {
      if (handler) handler->disconnect(); else ctx->session->disconnect();
    } catch (...) {
    }
    drop_audio();
  }
};

// One login and its session. Returns when another login has been loaded into the blob; throws on a login or
// connection error.
void run_session(std::shared_ptr<cspot::LoginBlob> blob) {
  auto ctx = cspot::Context::createFromBlob(blob);
  ctx->config.audioFormat = AudioFormat::AudioFormat_OGG_VORBIS_160;
  ctx->config.volume = device_volume_.load();

  // Spotify names a server per attempt, and cspot gives up at the first address that refuses: about one
  // attempt in three failed that way on 2026-12-21. A new attempt gets another server.
  for (int attempt = 1;; attempt++) {
    try {
      ctx->session->connectWithRandomAp();
      break;
    } catch (const std::exception &e) {
      if (attempt >= 4) throw;
      logf(LOG_W, "no connection (%s), trying again", e.what());
      vTaskDelay(pdMS_TO_TICKS(500));
    }
  }
  auto token = ctx->session->authenticate(blob);
  if (token.empty()) throw std::runtime_error("login refused");
  logf(LOG_I, "logged in");
  // Lengths only: enough to tell the kinds of credential apart when a token is refused (see cspot_patched/README.md).
  logf(LOG_D, "login: user name of %u characters, credential of type %d and %u B from the app, of %u B from Spotify",
       (unsigned) blob->username.size(), (int) blob->authType, (unsigned) blob->authData.size(), (unsigned) token.size());
  hatch_cspot_token_reset();

  if (!ctx->session->startTask()) throw std::runtime_error("no memory for the session's task");
  SessionGuard guard{ctx, nullptr};
  auto handler = guard.handler = std::make_shared<cspot::SpircHandler>(ctx);
  handler->getTrackPlayer()->setDataCallback(on_pcm);
  handler->setEventHandler(on_event);
  handler->subscribeToMercury();
  session_up_ = true;

  TickType_t stats_at = xTaskGetTickCount();
  uint32_t alive_ms = (uint32_t) (esp_timer_get_time() / 1000);   // last time nothing was owed, or audio came
  while (true) {
    const uint32_t now_ms = (uint32_t) (esp_timer_get_time() / 1000);
    if (!playing_.load()) {
      alive_ms = now_ms;
    } else {
      const uint32_t pcm_ms = last_pcm_ms_.load();
      if ((int32_t) (pcm_ms - alive_ms) > 0) alive_ms = pcm_ms;
    }
    // Signed: the decoder (a higher priority) can set last_pcm_ms_ after now_ms was read here, and alive_ms is
    // then a millisecond ahead of now_ms. Unsigned, that difference was 49 days, and the session was ended in
    // the middle of the music (12-21, run 14).
    if ((int32_t) (now_ms - alive_ms) > (int32_t) STUCK_MS)
      throw std::runtime_error("playing, but no audio for two minutes");
    if (hatch_cspot_token_refused())
      throw std::runtime_error("Spotify refused this login for playback (token: invalid credentials)");
    if (auto creds = take_pending()) {                   // checked first: a bad request must not end this session
      if (load_login(blob, std::move(creds))) return;
    }
    ctx->session->handlePacket();                        // waits up to 200 ms for a packet
    if (xTaskGetTickCount() - stats_at > pdMS_TO_TICKS(10000)) {   // memory is the scarce thing on this board
      stats_at = xTaskGetTickCount();
      // 8BIT: without it the count includes a 23 KB block of instruction RAM that ordinary allocations cannot use.
      const uint32_t caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
      uint32_t slow_us, slow_size;
      hatch_psram_alloc_take_slowest(&slow_us, &slow_size);
      const uint32_t ring_now = ring_.size(), ring_low = ring_low_.exchange(UINT32_MAX);
      logf(LOG_D, "stats: %s, ring %u B (lowest %u, ran empty %u), internal RAM free %u (lowest %u), "
           "alloc failures %u (last %u B); "
           "longest stall core0 %u ms, core1 %u ms; slowest alloc %u us (%u B); task priority decoder %d, session %d",
           playing_.load() ? "playing" : "idle", (unsigned) ring_now,
           (unsigned) (ring_low < ring_now ? ring_low : ring_now), (unsigned) ran_empty_.load(),
           (unsigned) heap_caps_get_free_size(caps),
           (unsigned) heap_caps_get_minimum_free_size(caps), (unsigned) alloc_fails_.load(),
           (unsigned) alloc_fail_size_.load(), (unsigned) (stall_us_[0].exchange(0) / 1000),
           (unsigned) (stall_us_[1].exchange(0) / 1000), (unsigned) slow_us, (unsigned) slow_size,
           decoder_prio_.load(), (int) uxTaskPriorityGet(nullptr));
    }
    if (pause_req_.exchange(false) && playing_.load()) handler->setPause(true);
    int v = vol_to_app_.exchange(-1);
    if (v >= 0) handler->setRemoteVolume(v);
    // "> 0", not ">= 0": after the ring was dropped, the read count equals the mark with nothing of the new
    // track decoded yet, and the report must wait for that track's first audio to be taken by the speaker.
    if (mark_pending_.load() && (int32_t) (ring_.read_total() - mark_.load()) > 0) {
      mark_pending_ = false;
      heard_hash_ = mark_hash_.load();
      handler->notifyAudioReachedPlayback();
    }
    if (depleted_.load() && ring_.size() == 0) {         // the last track has played out
      depleted_ = false; playing_ = false; started_ = false;
      handler->notifyAudioEnded();
      logf(LOG_I, "end of queue");
    }
  }
}

void end_session_state() {
  session_up_ = false; playing_ = false; started_ = false; depleted_ = false; mark_pending_ = false;
  last_track_hash_ = 0; heard_hash_ = 0;
  ring_.clear();
  Lock l;
  track_.clear(); track_dirty_ = true;
}

// An exception nobody caught, in a Spotify task: stop that task instead of restarting the whole device.
void on_terminate() {
  if (esp_ptr_external_ram(__builtin_frame_address(0))) {
    logf(LOG_E, "uncaught exception in task '%s': task stopped, Spotify is off until the next restart",
         pcTaskGetName(nullptr));
    held_back_ = true; ready_ = false; session_up_ = false; playing_ = false;
    while (true) vTaskSuspend(nullptr);
  }
  abort();
}

// The receiver's task body. Not the task's entry function itself: the unwinder on this chip treats a task's
// entry function as the end of the stack before it looks at its handlers, so a try/catch written there
// never catches and the throw ends in std::terminate (found the hard way, 2026-12-21).
__attribute__((noinline)) void run() {
  vTaskDelay(pdMS_TO_TICKS(start_delay_ms_));
  std::set_terminate(on_terminate);

  static Logger logger;
  bell::bellGlobalLogger = &logger;

  if (!ring_.init(RING_BYTES)) {
    logf(LOG_E, "no memory for the audio ring; Spotify stays off");
    return;
  }

  std::shared_ptr<cspot::LoginBlob> blob;
  try {
    blob = std::make_shared<cspot::LoginBlob>(device_name_);   // generates the key pair
    std::string json = blob->buildZeroconfInfo();
    Lock l;
    info_json_ = std::move(json);
  } catch (const std::exception &e) {
    logf(LOG_E, "start failed: %s", e.what());
    return;
  }

  mdns_service_add(device_name_.c_str(), "_spotify-connect", "_tcp", web_port_, nullptr, 0);
  mdns_txt_item_t txt[] = {
      {(char *) "VERSION", (char *) "1.0"}, {(char *) "CPath", (char *) "/spotify_info"}, {(char *) "Stack", (char *) "SP"}};
  mdns_service_txt_set("_spotify-connect", "_tcp", txt, 3);
  ready_ = true;
  logf(LOG_I, "ready as '%s' (stack left %u, free internal RAM %u, largest block %u)", device_name_.c_str(),
       (unsigned) uxTaskGetStackHighWaterMark(nullptr),
       (unsigned) heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
       (unsigned) heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));

  bool loaded = false;                                   // a login is in the blob, ready to connect
  while (true) {
    if (!loaded) {
      auto creds = take_pending();
      if (!creds) { vTaskDelay(pdMS_TO_TICKS(200)); continue; }
      if (!load_login(blob, std::move(creds))) continue;
    }
    loaded = false;
    try {
      logf(LOG_I, "login request accepted, connecting");
      run_session(blob);
      loaded = true;
      logf(LOG_I, "session closed for a new login");
    } catch (const std::exception &e) {
      logf(LOG_W, "session ended: %s", e.what());
    } catch (...) {
      logf(LOG_W, "session ended (unknown error)");
    }
    end_session_state();
    logf(LOG_D, "stack left %u, heap %u", (unsigned) uxTaskGetStackHighWaterMark(nullptr),
         (unsigned) esp_get_free_heap_size());
  }
}

void task_main(void *) {
  run();
  vTaskDelete(nullptr);
}

}  // namespace

// For cspot_patched/TrackQueue.cpp: true while less than two seconds of decoded audio are buffered.
// The decoder is only a little faster than the music and shares its core with the queue's TLS handshakes, so
// a handshake for a track that is not needed yet waits until the buffer can pay for it. Playing or not: after
// a skip the first track's stream is opened before the receiver reports "playing", and a handshake beside
// that made the skip take 6 s instead of 3 to 4.
bool hatch_cspot_buffer_low() { return ring_.size() < PRELOAD_MIN_BYTES; }

extern "C" {

void hatch_spotify_cspot_setup(const char *name, int web_port, uint32_t start_delay_ms, hatch_spotify_log_fn log) {
  device_name_ = name;
  web_port_ = web_port;
  start_delay_ms_ = start_delay_ms;
  log_fn_ = log;
  mtx_ = xSemaphoreCreateMutex();
  heap_caps_register_failed_alloc_callback(on_alloc_failed);

  // A boot that follows a crash leaves Spotify off: if the receiver was the cause, the device stays up
  // (and keeps playing its sound) instead of crashing again. The next normal restart brings it back.
  esp_reset_reason_t why = esp_reset_reason();
  if (why == ESP_RST_PANIC || why == ESP_RST_INT_WDT || why == ESP_RST_TASK_WDT || why == ESP_RST_WDT) {
    held_back_ = true;
    logf(LOG_W, "last boot ended in a crash (reset reason %d): Spotify stays off until the next restart", (int) why);
    return;
  }

  xTaskCreatePinnedToCore(stall_probe, "stall0", 2048, (void *) 0, 20, nullptr, 0);
  xTaskCreatePinnedToCore(stall_probe, "stall1", 2048, (void *) 1, 20, nullptr, 1);

  // Stack in PSRAM (CONFIG_FREERTOS_TASK_CREATE_ALLOW_EXT_MEM): internal RAM is too scarce for 24 KB.
  auto *stack = (StackType_t *) heap_caps_malloc(TASK_STACK, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  auto *tcb = (StaticTask_t *) heap_caps_malloc(sizeof(StaticTask_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  if (!stack || !tcb || !mtx_ ||
      // Core 0, low priority, like cspot's own tasks (cspot_patched/): the main loop on core 1 feeds the
      // speaker and must not wait for a login or a TLS handshake.
      !xTaskCreateStaticPinnedToCore(task_main, "spotify", TASK_STACK, nullptr, 2, stack, tcb, 0)) {
    logf(LOG_E, "could not start the Spotify task");
    held_back_ = true;
  }
}

int hatch_spotify_cspot_state(void) {
  if (!ready_.load()) return HATCH_SPOTIFY_OFF;
  if (!session_up_.load()) return HATCH_SPOTIFY_READY;
  return playing_.load() ? HATCH_SPOTIFY_PLAYING : HATCH_SPOTIFY_CONNECTED;
}

bool hatch_spotify_cspot_held_back(void) { return held_back_.load(); }

bool hatch_spotify_cspot_track(char *out, size_t n) {
  if (!mtx_ || n == 0) return false;
  Lock l;
  bool changed = track_dirty_;
  track_dirty_ = false;
  // Cut at a character, not inside one: half a UTF-8 character makes Home Assistant's connection drop the message
  // and itself with it.
  size_t len = track_.size();
  if (len > n - 1) {
    len = n - 1;
    while (len > 0 && ((unsigned char) track_[len] & 0xC0) == 0x80) len--;
  }
  memcpy(out, track_.data(), len);
  out[len] = 0;
  return changed;
}

char *hatch_spotify_cspot_dup_info(void) {
  if (!ready_.load()) return nullptr;
  Lock l;
  return strdup(info_json_.c_str());
}

bool hatch_spotify_cspot_post_credentials(const char *user_name, const char *blob, const char *client_key,
                                          const char *device_name) {
  if (!ready_.load() || !user_name || !blob || !client_key) return false;
  // Cheap checks here (this runs on the web server's small stack); the signature is checked by the session task.
  if (user_name[0] == 0 || strlen(user_name) > MAX_USER || strlen(blob) > 2048 || strlen(client_key) > 256) return false;
  auto c = std::make_unique<Creds>();
  c->user = user_name; c->blob = blob; c->key = client_key; c->dev = device_name ? device_name : "";
  if (c->dev.size() > 64) c->dev.resize(64);
  if (b64_len(c->key) != 96 || b64_len(c->blob) < 64) return false;
  Lock l;
  pending_ = std::move(c);
  return true;
}

// Main loop only.
size_t hatch_spotify_cspot_read_pcm(uint8_t *out, size_t max_bytes) {
  static uint32_t last_audio_ms = 0, last_log_ms = 0;
  static bool gap_open = false;
  if (!playing_.load()) { had_audio_ = false; return 0; }
  size_t left = 0;
  size_t n = ring_.read(out, max_bytes & ~(size_t) 1, &left);
  const uint32_t now = (uint32_t) (esp_timer_get_time() / 1000);
  if (n > 0) {
    had_audio_ = true; gap_open = false; last_audio_ms = now;
    if (left < ring_low_.load()) ring_low_ = left;
  } else if (had_audio_.load() && !gap_open && !depleted_.load() && now - last_audio_ms > 600) {
    // An empty ring alone means nothing (the speaker has up to 0.6 s queued, and at a start it takes all there
    // is). 0.6 s with nothing to give it, in the middle of the music, is a gap that was heard.
    gap_open = true;
    uint32_t count = ++ran_empty_;
    if (last_log_ms == 0 || now - last_log_ms > 30000) {
      last_log_ms = now ? now : 1;
      logf(LOG_W, "the music had a gap (%u since boot): the network or the decoder fell behind", (unsigned) count);
    }
  }
  return n;
}

int hatch_spotify_cspot_take_volume(void) { return vol_from_app_.exchange(-1); }

void hatch_spotify_cspot_report_volume(int volume) {
  if (volume < 0) volume = 0;
  if (volume > 65535) volume = 65535;
  if (device_volume_.exchange(volume) != volume && session_up_.load()) vol_to_app_ = volume;
}

void hatch_spotify_cspot_request_pause(void) {
  if (playing_.load()) pause_req_ = true;
}

}  // extern "C"

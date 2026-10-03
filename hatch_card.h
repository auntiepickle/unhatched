// Card Sync: copies the Playtime library from Home Assistant onto the SD card (docs/issues/sd-library.md).
// Rules (Chris, 2026-10-03): write ONLY under /sdcard/Playtime/, never touch Rest_Sounds, never format; write only
// while no audio plays (the task pauses itself), to "<name>.part", fsync, verify size + CRC32, then rename.
// Source: <base>/index.txt with lines "<path>\t<bytes>\t<crc32 hex>"; files at <base>/<path>.
#pragma once
#include <cstdio>
#include <cerrno>
#include <cstring>
#include <map>
#include <mutex>
#include <string>
#include <vector>
#include <sys/stat.h>
#include <unistd.h>
#include "esp_http_client.h"
#include "esp_rom_crc.h"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esphome/core/log.h"

namespace hatch_card {
static const char *const TAG = "hatch_card";
static const char *const ROOT = "/sdcard/Playtime";
static volatile bool audio_busy = false;     // set by the main loop: card or stream playing
static volatile bool running = false, stop_req = false;
static std::mutex mtx;
static std::string status = "idle";
static volatile bool status_dirty = true;
static std::string base_url;
static volatile int n_total = 0, n_done = 0, n_present = 0;

inline void set_status(const std::string &s) { std::lock_guard<std::mutex> l(mtx); status = s; status_dirty = true; ESP_LOGI(TAG, "%s", s.c_str()); }
inline std::string get_status() { std::lock_guard<std::mutex> l(mtx); status_dirty = false; return status; }

struct Entry { std::string path; long size; uint32_t crc; };

inline bool safe_rel(const std::string &p) {            // relative, no "..", no absolute paths, only under Playtime
  return !p.empty() && p[0] != '/' && p.find("..") == std::string::npos && p.find('\\') == std::string::npos;
}
inline void mkdirs(const std::string &file_path) {      // create parent directories of a file under ROOT
  for (size_t i = strlen(ROOT) + 1; i < file_path.size(); i++)
    if (file_path[i] == '/') {
      std::string d = file_path.substr(0, i); struct stat st;
      if (stat(d.c_str(), &st) == 0) continue;
      if (mkdir(d.c_str(), 0775) != 0) ESP_LOGW(TAG, "mkdir %s: errno %d (%s)", d.c_str(), errno, strerror(errno));
    }
}
inline void wait_idle() { while (audio_busy && !stop_req) vTaskDelay(pdMS_TO_TICKS(500)); }

// GET url; if dst is empty, collect the body into out; else stream to dst (+ CRC). Pauses while audio plays.
inline bool fetch(const std::string &url, const std::string &dst, std::string *out, uint32_t *crc_out, long *bytes_out) {
  esp_http_client_config_t cfg = {};
  cfg.url = url.c_str(); cfg.timeout_ms = 20000; cfg.buffer_size = 4096;
  esp_http_client_handle_t c = esp_http_client_init(&cfg);
  if (!c) return false;
  bool ok = false; FILE *f = nullptr; uint32_t crc = 0; long total = 0;
  static uint8_t *buf = nullptr;                       // 16 KB in PSRAM (internal RAM is scarce)
  if (!buf) buf = (uint8_t *) heap_caps_malloc(16384, MALLOC_CAP_SPIRAM);
  if (!buf) { esp_http_client_cleanup(c); return false; }
  esp_err_t oe = esp_http_client_open(c, 0);
  int64_t hl = oe == ESP_OK ? esp_http_client_fetch_headers(c) : -1;
  int code = oe == ESP_OK ? esp_http_client_get_status_code(c) : 0;
  if (oe != ESP_OK || hl < 0 || code != 200) ESP_LOGW(TAG, "GET %s: open=%s headers=%lld status=%d", url.c_str(), esp_err_to_name(oe), (long long) hl, code);
  if (oe == ESP_OK && hl >= 0 && code == 200) {
    if (!dst.empty()) { f = fopen(dst.c_str(), "wb"); if (!f) ESP_LOGW(TAG, "fopen %s: errno %d (%s)", dst.c_str(), errno, strerror(errno)); }
    if (dst.empty() || f) {
      ok = true;
      while (true) {
        if (stop_req) { ok = false; break; }
        if (audio_busy) { wait_idle(); }
        int r = esp_http_client_read(c, (char *) buf, 16384);
        if (r < 0) { ok = false; break; }
        if (r == 0) break;
        crc = esp_rom_crc32_le(crc, buf, r); total += r;
        if (f) { if (fwrite(buf, 1, r, f) != (size_t) r) { ok = false; break; } }
        else if (out) out->append((char *) buf, r);
        vTaskDelay(1);                                   // stay polite: let the main loop and audio run
      }
    }
  }
  if (f) { fflush(f); fsync(fileno(f)); fclose(f); }
  esp_http_client_close(c); esp_http_client_cleanup(c);
  if (crc_out) *crc_out = crc;
  if (bytes_out) *bytes_out = total;
  return ok;
}

inline std::vector<Entry> parse(const std::string &txt) {
  std::vector<Entry> v; size_t p = 0;
  while (p < txt.size()) {
    size_t e = txt.find('\n', p); if (e == std::string::npos) e = txt.size();
    std::string line = txt.substr(p, e - p); p = e + 1;
    size_t t1 = line.find('\t'), t2 = line.find('\t', t1 + 1);
    if (t1 == std::string::npos || t2 == std::string::npos) continue;
    Entry en{line.substr(0, t1), atol(line.substr(t1 + 1, t2 - t1 - 1).c_str()), (uint32_t) strtoul(line.substr(t2 + 1).c_str(), nullptr, 16)};
    if (safe_rel(en.path) && en.size > 0) v.push_back(en);
  }
  return v;
}

inline void task(void *) {
  running = true; stop_req = false;
  set_status("fetching index");
  std::string idx;
  if (!fetch(base_url + "/index.txt", "", &idx, nullptr, nullptr) || idx.empty()) { set_status("error: no index"); running = false; vTaskDelete(nullptr); return; }
  auto want = parse(idx);
  n_total = want.size(); n_done = 0; n_present = 0;
  { struct stat st; int r = stat(ROOT, &st);
    if (r != 0 && mkdir(ROOT, 0775) != 0) ESP_LOGW(TAG, "mkdir %s: errno %d (%s)", ROOT, errno, strerror(errno));
    struct stat s2; ESP_LOGI(TAG, "card root: /sdcard %s, %s %s", stat("/sdcard", &s2) == 0 ? "ok" : "MISSING", ROOT, stat(ROOT, &st) == 0 ? "ok" : "MISSING"); }
  // What the card already has (verified on a previous sync): <ROOT>/index.txt with the same format.
  std::map<std::string, uint32_t> have;
  if (FILE *fi = fopen((std::string(ROOT) + "/index.txt").c_str(), "r")) {
    std::string t; char b[512]; size_t r; while ((r = fread(b, 1, sizeof b, fi)) > 0) t.append(b, r); fclose(fi);
    for (auto &e : parse(t)) have[e.path] = e.crc;
  }
  int errors = 0; std::string done_txt;
  for (auto &e : want) {
    if (stop_req) break;
    std::string dst = std::string(ROOT) + "/" + e.path;
    struct stat st;
    if (have.count(e.path) && have[e.path] == e.crc && stat(dst.c_str(), &st) == 0 && st.st_size == e.size) {
      n_present++; n_done++;
      char h[12]; snprintf(h, sizeof h, "%08x", (unsigned) e.crc);
      done_txt += e.path + "\t" + std::to_string(e.size) + "\t" + h + "\n";
      continue;
    }
    wait_idle();
    mkdirs(dst);
    std::string part = dst + ".part";
    uint32_t crc = 0; long bytes = 0;
    char msg[96]; snprintf(msg, sizeof msg, "syncing %d/%d", n_done + 1, n_total); set_status(msg);
    bool ok = fetch(base_url + "/" + e.path, part, nullptr, &crc, &bytes);
    if (ok && bytes == e.size && crc == e.crc) {
      remove(dst.c_str()); rename(part.c_str(), dst.c_str());
      char h[12]; snprintf(h, sizeof h, "%08x", (unsigned) e.crc);
      done_txt += e.path + "\t" + std::to_string(e.size) + "\t" + h + "\n";
      n_present++;
    } else {
      remove(part.c_str()); errors++;
      ESP_LOGW(TAG, "failed %s (ok=%d bytes=%ld/%ld crc=%08x/%08x)", e.path.c_str(), ok, bytes, e.size, (unsigned) crc, (unsigned) e.crc);
    }
    n_done++;
  }
  // Record what is verifiably on the card (temp + rename).
  std::string ip = std::string(ROOT) + "/index.txt";
  if (FILE *fo = fopen((ip + ".part").c_str(), "w")) { fwrite(done_txt.data(), 1, done_txt.size(), fo); fflush(fo); fsync(fileno(fo)); fclose(fo); remove(ip.c_str()); rename((ip + ".part").c_str(), ip.c_str()); }
  char msg[96];
  if (stop_req) snprintf(msg, sizeof msg, "stopped: %d/%d on card", n_present, n_total);
  else if (errors) snprintf(msg, sizeof msg, "done with %d errors: %d/%d on card", errors, n_present, n_total);
  else snprintf(msg, sizeof msg, "done: %d/%d on card", n_present, n_total);
  set_status(msg);
  running = false; vTaskDelete(nullptr);
}

inline void start(const std::string &url) {
  if (running) return;
  if (!hatch_sd::mount()) { set_status("error: SD card not mounted"); return; }   // mounted lazily otherwise
  base_url = url;
  xTaskCreate(task, "card_sync", 8192, nullptr, 2, nullptr);   // below audio (5) and the speaker (19)
}
inline void stop() { stop_req = true; }
}  // namespace hatch_card

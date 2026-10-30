// Card Sync: copies the Playtime library from Home Assistant onto the SD card (docs/issues/sd-library.md).
// Rules (the maintainer, 2026-10-03): write ONLY under /sdcard/Playtime/, never touch Rest_Sounds, never format; write only
// while no audio plays, to "<name>.part", fsync, verify size + CRC32, then rename.
// Source: <base>/index.txt with lines "<path>\t<bytes>\t<crc32 hex>"; files at <base>/<path>.
//
// Memory (10-06 crash: internal heap fell from 157 KB to 36 KB during a sync and the firmware aborted):
// every list, string and buffer here lives in PSRAM, nothing grows in internal RAM, and the HTTP connection
// (lwIP buffers are internal RAM) is CLOSED whenever audio plays; the file resumes later with an HTTP Range request.
#pragma once
#include <cstdio>
#include <cerrno>
#include <cstring>
#include <cstdlib>
#include <mutex>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include "esp_http_client.h"
#include "esp_rom_crc.h"
#include "esp_heap_caps.h"
#include "hatch_sd.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esphome/core/log.h"

namespace hatch_card {
static const char *const TAG = "hatch_card";
static const char *const ROOT = "/sdcard/Playtime";
static const size_t MIN_INTERNAL_FREE = 60 * 1024;   // never download while internal RAM is below this
static volatile bool audio_busy = false;     // set by the main loop: card or stream playing
static volatile bool running = false, stop_req = false;
static std::mutex mtx;
static std::string status = "idle";
static volatile bool status_dirty = true;
static std::string base_url;
static volatile int n_total = 0, n_done = 0, n_present = 0;

inline void set_status(const char *s) { std::lock_guard<std::mutex> l(mtx); status = s; status_dirty = true; ESP_LOGI(TAG, "%s", s); }
inline std::string get_status() { std::lock_guard<std::mutex> l(mtx); status_dirty = false; return status; }

struct Entry { char path[128]; long size; uint32_t crc; };   // fixed size, in a PSRAM array

inline void *ps_alloc(size_t n) { return heap_caps_malloc(n, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT); }
inline bool safe_rel(const char *p) {            // relative, no "..", no absolute paths, only under Playtime
  return p[0] && p[0] != '/' && !strstr(p, "..") && !strchr(p, '\\');
}
inline void mkdirs(const char *file_path) {      // create parent directories of a file under ROOT
  char d[192];
  for (size_t i = strlen(ROOT) + 1; file_path[i]; i++)
    if (file_path[i] == '/' && i < sizeof d) {
      memcpy(d, file_path, i); d[i] = 0; struct stat st;
      if (stat(d, &st) == 0) continue;
      if (mkdir(d, 0775) != 0) ESP_LOGW(TAG, "mkdir %s: errno %d (%s)", d, errno, strerror(errno));
    }
}
inline bool quiet() { return !audio_busy && heap_caps_get_free_size(MALLOC_CAP_INTERNAL) >= MIN_INTERNAL_FREE; }
inline void wait_quiet() { while (!quiet() && !stop_req) vTaskDelay(pdMS_TO_TICKS(500)); }

// Parse index text (NUL-terminated, in PSRAM) into a PSRAM array. Returns the count; *out must be freed.
inline int parse(char *txt, Entry **out) {
  int lines = 1; for (char *p = txt; *p; p++) if (*p == '\n') lines++;
  Entry *v = (Entry *) ps_alloc(sizeof(Entry) * lines); int n = 0;
  if (!v) { *out = nullptr; return 0; }
  for (char *line = txt; line && *line;) {
    char *nl = strchr(line, '\n'); if (nl) *nl = 0;
    char *t1 = strchr(line, '\t'), *t2 = t1 ? strchr(t1 + 1, '\t') : nullptr;
    if (t1 && t2 && (size_t) (t1 - line) < sizeof(Entry::path)) {
      Entry &e = v[n]; memcpy(e.path, line, t1 - line); e.path[t1 - line] = 0;
      e.size = atol(t1 + 1); e.crc = (uint32_t) strtoul(t2 + 1, nullptr, 16);
      if (safe_rel(e.path) && e.size > 0) n++;
    }
    line = nl ? nl + 1 : nullptr;
  }
  *out = v; return n;
}

// Small GET into a PSRAM buffer (the index). Returns malloc'd NUL-terminated text or nullptr.
inline char *fetch_text(const std::string &url, size_t max) {
  wait_quiet(); if (stop_req) return nullptr;
  esp_http_client_config_t cfg = {}; cfg.url = url.c_str(); cfg.timeout_ms = 20000; cfg.buffer_size = 2048;
  esp_http_client_handle_t c = esp_http_client_init(&cfg); if (!c) return nullptr;
  char *buf = (char *) ps_alloc(max + 1); size_t len = 0; bool ok = false;
  if (buf && esp_http_client_open(c, 0) == ESP_OK && esp_http_client_fetch_headers(c) >= 0 && esp_http_client_get_status_code(c) == 200) {
    ok = true;
    while (len < max) { int r = esp_http_client_read(c, buf + len, max - len); if (r < 0) { ok = false; break; } if (r == 0) break; len += r; }
  }
  esp_http_client_close(c); esp_http_client_cleanup(c);
  if (!ok) { free(buf); return nullptr; }
  buf[len] = 0; return buf;
}

// Download url into part, resuming from its current size (HTTP Range). Closes the connection whenever audio
// starts or internal RAM runs low, waits, then resumes. *crc is the running CRC of the whole part file.
inline bool fetch_file(const std::string &url, const char *part, long want, uint32_t *crc) {
  static uint8_t *buf = nullptr;                       // 16 KB in PSRAM
  if (!buf) buf = (uint8_t *) ps_alloc(16384);
  if (!buf) return false;
  long have = 0; *crc = 0;
  if (FILE *f = fopen(part, "rb")) {                   // resume: CRC what is already there
    size_t r; while ((r = fread(buf, 1, 16384, f)) > 0) { *crc = esp_rom_crc32_le(*crc, buf, r); have += r; }
    fclose(f);
    if (have > want) { remove(part); have = 0; *crc = 0; }
  }
  int failures = 0;
  while (have < want && !stop_req) {
    wait_quiet(); if (stop_req) break;
    esp_http_client_config_t cfg = {}; cfg.url = url.c_str(); cfg.timeout_ms = 20000; cfg.buffer_size = 4096;
    esp_http_client_handle_t c = esp_http_client_init(&cfg); if (!c) return false;
    char range[40]; snprintf(range, sizeof range, "bytes=%ld-", have);
    if (have > 0) esp_http_client_set_header(c, "Range", range);
    bool got_any = false;
    if (esp_http_client_open(c, 0) == ESP_OK && esp_http_client_fetch_headers(c) >= 0) {
      int code = esp_http_client_get_status_code(c);
      if (code == 200 && have > 0) { have = 0; *crc = 0; }  // server ignored Range: start over
      if (code == 200 || code == 206) {
        if (FILE *f = fopen(part, have ? "ab" : "wb")) {
          while (have < want && quiet() && !stop_req) {      // the connection closes as soon as audio starts
            int r = esp_http_client_read(c, (char *) buf, 16384);
            if (r <= 0) break;
            if (fwrite(buf, 1, r, f) != (size_t) r) { ESP_LOGW(TAG, "write failed: %s", part); break; }
            *crc = esp_rom_crc32_le(*crc, buf, r); have += r; got_any = true;
            vTaskDelay(1);
          }
          fflush(f); fsync(fileno(f)); fclose(f);
        } else ESP_LOGW(TAG, "fopen %s: errno %d (%s)", part, errno, strerror(errno));
      } else ESP_LOGW(TAG, "GET %s: status %d", url.c_str(), code);
    } else ESP_LOGW(TAG, "GET %s: no connection", url.c_str());
    esp_http_client_close(c); esp_http_client_cleanup(c);
    if (got_any) failures = 0;
    else if (quiet()) {                                   // a real error, not a pause: back off, give up after 3
      if (++failures >= 3) return false;
      vTaskDelay(pdMS_TO_TICKS(3000 * failures));
    }
  }
  return have == want;
}

inline void task(void *) {
  running = true; stop_req = false;
  set_status("fetching index");
  char *idx = fetch_text(base_url + "/index.txt", 256 * 1024);
  Entry *want = nullptr; int n_want = idx ? parse(idx, &want) : 0;
  free(idx);
  if (!n_want) { free(want); set_status(stop_req ? "stopped: 0/0 on card" : "error: no index"); running = false; vTaskDelete(nullptr); return; }
  n_total = n_want; n_done = 0; n_present = 0;
  { struct stat st; if (stat(ROOT, &st) != 0 && mkdir(ROOT, 0775) != 0) ESP_LOGW(TAG, "mkdir %s: errno %d (%s)", ROOT, errno, strerror(errno)); }
  // What the card already has (verified on a previous sync): <ROOT>/index.txt with the same format.
  // Also index.txt.part: the previous run's progress if it was cut off (reboot) before it could finish.
  Entry *have = nullptr; int n_have = 0;
  {
    std::string all;
    for (const char *nm : {"/index.txt", "/index.txt.part"})
      if (FILE *fi = fopen((std::string(ROOT) + nm).c_str(), "r")) {
        fseek(fi, 0, SEEK_END); long sz = ftell(fi); fseek(fi, 0, SEEK_SET);
        size_t at = all.size(); all.resize(at + sz);
        size_t r = fread(&all[at], 1, sz, fi); all.resize(at + r); all += "\n"; fclose(fi);
      }
    char *t = (char *) ps_alloc(all.size() + 1);
    if (t) { memcpy(t, all.data(), all.size()); t[all.size()] = 0; std::string().swap(all); n_have = parse(t, &have); free(t); }
  }
  // The new card index is written line by line as files are verified (no growing string in RAM).
  std::string ip = std::string(ROOT) + "/index.txt";
  FILE *fo = fopen((ip + ".new").c_str(), "w");
  int errors = 0; char msg[96];
  for (int i = 0; i < n_want; i++) {                 // after a stop: keep listing what is already on the card
    Entry &e = want[i];
    char dst[192]; snprintf(dst, sizeof dst, "%s/%s", ROOT, e.path);
    bool ok = false; struct stat st;
    for (int j = 0; j < n_have; j++)
      if (have[j].crc == e.crc && strcmp(have[j].path, e.path) == 0) { ok = stat(dst, &st) == 0 && st.st_size == e.size; break; }
    if (!ok && !stop_req) {
      mkdirs(dst);
      char part[200]; snprintf(part, sizeof part, "%s.part", dst);
      // The card is nearly full (old 16 GB partition): free the outdated copy and any stale partial first.
      // (Range-resume still works within this run, across audio pauses.)
      remove(dst); remove(part);
      snprintf(msg, sizeof msg, "syncing %d/%d", n_done + 1, n_total); set_status(msg);
      uint32_t crc = 0;
      if (fetch_file(base_url + "/" + e.path, part, e.size, &crc) && crc == e.crc) {
        remove(dst); rename(part, dst); ok = true;
      } else if (!stop_req) {
        remove(part); errors++;
        ESP_LOGW(TAG, "failed %s (crc=%08x/%08x)", e.path, (unsigned) crc, (unsigned) e.crc);
      }
    }
    if (ok) {
      n_present++;
      if (fo) { fprintf(fo, "%s\t%ld\t%08x\n", e.path, e.size, (unsigned) e.crc); fflush(fo); fsync(fileno(fo)); }
      if (FILE *fp = fopen((ip + ".part").c_str(), "a")) {   // survives a reboot (read back above)
        fprintf(fp, "%s\t%ld\t%08x\n", e.path, e.size, (unsigned) e.crc); fflush(fp); fsync(fileno(fp)); fclose(fp);
      }
    }
    n_done++;
  }
  free(want); free(have);
  if (fo) { fflush(fo); fsync(fileno(fo)); fclose(fo); remove(ip.c_str()); rename((ip + ".new").c_str(), ip.c_str()); remove((ip + ".part").c_str()); }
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

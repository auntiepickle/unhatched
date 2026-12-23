#pragma once
// Test code, never in a release (hatch-rest.updatetest.yaml). Downloads the published update image the way ESPHome's
// updater does (the same HTTP client, and the read loop of http_request/ota/ota_http_request.cpp), checks its MD5
// against the manifest and writes nothing: the maintainer's unit must never install the release image, which has no
// credentials and would take the unit off its Wi-Fi and its Home Assistant link.
//
// Like the real update it runs in the main loop and holds it for the length of the download (turn the sound off first).

#include <cstring>
#include <string>

#include "esp_heap_caps.h"
#include "esphome/components/http_request/http_request.h"
#include "esphome/components/json/json_util.h"
#include "esphome/components/md5/md5.h"
#include "esphome/core/application.h"
#include "esphome/core/hal.h"
#include "esphome/core/log.h"

namespace updatetest {

static const char *const TAG = "updatetest";

inline uint32_t free_ram() { return heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT); }
inline uint32_t largest_block() { return heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT); }

inline void run(esphome::http_request::HttpRequestComponent *http, const std::string &source) {
  using namespace esphome;
  using namespace esphome::http_request;

  ESP_LOGI(TAG, "start: free internal RAM %u, largest block %u", (unsigned) free_ram(), (unsigned) largest_block());

  // 1. The manifest, as http_request/update/http_request_update.cpp reads it.
  uint32_t t0 = millis();
  auto mc = http->get(source);
  if (mc == nullptr || mc->status_code != HTTP_STATUS_OK) {
    ESP_LOGE(TAG, "RESULT: FAILED at the manifest (status %d)", mc == nullptr ? -1 : mc->status_code);
    if (mc != nullptr)
      mc->end();
    return;
  }
  const size_t mlen = mc->content_length;
  if (mlen == 0 || mlen > 4096) {
    ESP_LOGE(TAG, "RESULT: FAILED at the manifest (length %u)", (unsigned) mlen);
    mc->end();
    return;
  }
  std::string body(mlen, '\0');
  auto rr = http_read_fully(mc.get(), (uint8_t *) body.data(), mlen, 256, http->get_timeout());
  mc->end();
  mc.reset();
  if (rr.status != HttpReadStatus::OK) {
    ESP_LOGE(TAG, "RESULT: FAILED reading the manifest (%s, code %d)",
             rr.status == HttpReadStatus::TIMEOUT ? "timeout" : "error", rr.error_code);
    return;
  }

  std::string version, path, md5_expected;
  json::parse_json((const uint8_t *) body.data(), body.size(), [&](JsonObject root) -> bool {
    const char *v = root["version"];
    const char *p = root["builds"][0]["ota"]["path"];
    const char *m = root["builds"][0]["ota"]["md5"];
    if (v != nullptr)
      version = v;
    if (p != nullptr)
      path = p;
    if (m != nullptr)
      md5_expected = m;
    return true;
  });
  if (version.empty() || path.empty() || md5_expected.size() != 32) {
    ESP_LOGE(TAG, "RESULT: FAILED: the manifest lacks version, image path or MD5");
    return;
  }
  ESP_LOGI(TAG, "manifest: version %s, image %s, %u B in %u ms", version.c_str(), path.c_str(), (unsigned) mlen,
           (unsigned) (millis() - t0));

  // 2. The image address, merged as the updater merges it.
  std::string url = path;
  if (url.find("http") == std::string::npos)
    url = source.substr(0, source.rfind('/') + 1) + path;

  // 3. The download, with the updater's loop; the bytes go into the MD5 and nowhere else.
  uint32_t t1 = millis();
  auto c = http->get(url);
  if (c == nullptr || c->status_code != HTTP_STATUS_OK) {
    ESP_LOGE(TAG, "RESULT: FAILED opening the image (status %d)", c == nullptr ? -1 : c->status_code);
    if (c != nullptr)
      c->end();
    return;
  }
  const size_t total = c->content_length;
  ESP_LOGI(TAG, "image: %u B announced, connected in %u ms (free internal RAM %u, largest block %u)",
           (unsigned) total, (unsigned) (millis() - t1), (unsigned) free_ram(), (unsigned) largest_block());

  md5::MD5Digest md5;
  md5.init();
  uint8_t buf[256 + 1];  // the updater's chunk size (HTTP_RECV_BUFFER)
  uint32_t last_data_time = millis();
  const uint32_t read_timeout = http->get_timeout();
  uint32_t lowest_ram = free_ram();
  uint32_t last_progress = millis();
  const char *failure = nullptr;

  while (c->get_bytes_read() < total) {
    int n = c->read(buf, 256);
    App.feed_wdt();
    yield();
    auto result = http_read_loop_result(n, last_data_time, read_timeout, c->is_read_complete());
    if (result == HttpReadLoopResult::RETRY)
      continue;
    if (result == HttpReadLoopResult::COMPLETE)
      break;
    if (result != HttpReadLoopResult::DATA) {
      failure = result == HttpReadLoopResult::TIMEOUT ? "timeout" : "read error";
      break;
    }
    md5.add(buf, (size_t) n);
    uint32_t now = millis();
    if (now - last_progress > 2000) {
      last_progress = now;
      uint32_t f = free_ram();
      if (f < lowest_ram)
        lowest_ram = f;
      ESP_LOGD(TAG, "image: %u of %u B", (unsigned) c->get_bytes_read(), (unsigned) total);
    }
  }
  const size_t got = c->get_bytes_read();
  c->end();
  const uint32_t took = millis() - t1;

  if (failure != nullptr || got != total) {
    ESP_LOGE(TAG, "RESULT: FAILED in the download (%s) after %u of %u B and %u ms",
             failure != nullptr ? failure : "short", (unsigned) got, (unsigned) total, (unsigned) took);
    return;
  }
  md5.calculate();
  char hex[33];
  md5.get_hex(hex);
  hex[32] = '\0';
  const bool match = strncmp(hex, md5_expected.c_str(), 32) == 0;
  if (match) {
    ESP_LOGI(TAG, "RESULT: PASS: %s, %u B in %u ms, MD5 matches the manifest; lowest free internal RAM %u; nothing written",
             version.c_str(), (unsigned) got, (unsigned) took, (unsigned) lowest_ram);
  } else {
    ESP_LOGE(TAG, "RESULT: FAILED: MD5 of the download does not match the manifest (%u B in %u ms)", (unsigned) got,
             (unsigned) took);
  }
}

}  // namespace updatetest

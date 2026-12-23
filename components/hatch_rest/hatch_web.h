// Web endpoints for the SD card file browser and audio preview.
//   GET /card-list?path=<relative>   -> JSON array of {name, type:"dir"|"file", size}
//   GET /card-file?path=<relative>   -> streams the file (audio/wav, audio/mpeg, etc.)
//   GET /sound-path?name=<name>      -> {path:"..."} for a stock sound
//   GET /lamp?v=<version>            -> lamp.pack, the pictures of the lamp for the web page
// All paths are relative to /sdcard/. Safety: ".." is rejected.
#pragma once
#include <cstdio>
#include <cstring>
#include <dirent.h>
#include <sys/stat.h>
#include <string>
#include "esp_http_server.h"
#include "esphome/components/web_server_base/web_server_base.h"
#include "esphome/core/log.h"
#include "hatch_sd.h"
#include "stock_sounds.h"

// lamp.pack, put into the firmware by __init__.py
extern const uint8_t HATCH_LAMP_PACK[];
extern const size_t HATCH_LAMP_PACK_SIZE;

namespace hatch_web {
static const char *const TAG = "hatch_web";

inline bool safe_path(const std::string &p) {
  return p.find("..") == std::string::npos && (p.empty() || p[0] != '/');
}

inline std::string json_escape(const char *s) {
  std::string out;
  for (; *s; ++s) {
    if (*s == '"') out += "\\\"";
    else if (*s == '\\') out += "\\\\";
    else out += *s;
  }
  return out;
}

inline const char *content_type(const char *path) {
  const char *dot = strrchr(path, '.');
  if (!dot) return "application/octet-stream";
  if (strcasecmp(dot, ".wav") == 0) return "audio/wav";
  if (strcasecmp(dot, ".mp3") == 0) return "audio/mpeg";
  if (strcasecmp(dot, ".flac") == 0) return "audio/flac";
  if (strcasecmp(dot, ".opus") == 0) return "audio/opus";
  if (strcasecmp(dot, ".ogg") == 0) return "audio/ogg";
  return "application/octet-stream";
}

class CardListHandler : public AsyncWebHandler {
 public:
  bool canHandle(AsyncWebServerRequest *request) const override {
    std::array<char, AsyncWebServerRequest::URL_BUF_SIZE> buf;
    return request->url_to(buf) == "/card-list" && request->method() == HTTP_GET;
  }
  void handleRequest(AsyncWebServerRequest *request) override {
    if (!hatch_sd::mounted) { request->send(503, "application/json", "[]"); return; }

    std::string rel;
    auto *p = request->getParam("path");
    if (p) rel = p->value();
    if (!safe_path(rel)) { request->send(400, "application/json", "[]"); return; }

    std::string abs = "/sdcard";
    if (!rel.empty()) { abs += "/"; abs += rel; }

    DIR *d = opendir(abs.c_str());
    if (!d) { request->send(200, "application/json", "[]"); return; }

    std::string json = "[";
    bool first = true;
    struct dirent *e;
    while ((e = readdir(d)) != nullptr) {
      if (e->d_name[0] == '.') continue;
      bool is_dir = (e->d_type == DT_DIR);
      long sz = 0;
      if (!is_dir) {
        struct stat st;
        std::string full = abs + "/" + e->d_name;
        if (stat(full.c_str(), &st) == 0) sz = st.st_size;
      }
      if (!first) json += ",";
      first = false;
      json += "{\"name\":\"";
      json += json_escape(e->d_name);
      json += "\",\"type\":\"";
      json += is_dir ? "dir" : "file";
      json += "\",\"size\":";
      char nb[16]; snprintf(nb, sizeof nb, "%ld", sz);
      json += nb;
      json += "}";
    }
    closedir(d);
    json += "]";
    request->send(200, "application/json", json.c_str());
  }
};

class CardFileHandler : public AsyncWebHandler {
 public:
  bool canHandle(AsyncWebServerRequest *request) const override {
    std::array<char, AsyncWebServerRequest::URL_BUF_SIZE> buf;
    return request->url_to(buf) == "/card-file" && request->method() == HTTP_GET;
  }
  void handleRequest(AsyncWebServerRequest *request) override {
    if (!hatch_sd::mounted) { request->send(503, "text/plain", "SD not mounted"); return; }

    std::string rel;
    auto *p = request->getParam("path");
    if (p) rel = p->value();
    if (rel.empty() || !safe_path(rel)) { request->send(400, "text/plain", "bad path"); return; }

    std::string abs = std::string("/sdcard/") + rel;
    struct stat st;
    if (stat(abs.c_str(), &st) != 0 || S_ISDIR(st.st_mode)) {
      request->send(404, "text/plain", "not found");
      return;
    }
    FILE *f = fopen(abs.c_str(), "rb");
    if (!f) { request->send(500, "text/plain", "read error"); return; }

    httpd_req_t *raw = *request;
    httpd_resp_set_type(raw, content_type(abs.c_str()));
    httpd_resp_set_hdr(raw, "Cache-Control", "no-cache");
    httpd_resp_set_hdr(raw, "Accept-Ranges", "bytes");

    // Phones ask for a piece of a sound first ("bytes=0-1") and play nothing from a server that sends all of it, or that
    // does not say how long the piece is. This is the web server's only task: while it sends, nobody can stop a sound. So
    // whoever asks for "everything from here" gets a piece, and asks again for the next one.
    static constexpr long PIECE = 65536;
    long left = st.st_size;
    bool whole = true;
    char range[64];
    if (auto want = request->get_header("Range")) {
      long from = 0, to = st.st_size - 1;
      const int got = sscanf(want->c_str(), "bytes=%ld-%ld", &from, &to);
      if (got >= 1 && from < 0) { from = std::max(0L, (long) st.st_size + from); to = st.st_size - 1; }      // "bytes=-500": the end
      if (got >= 1) {
        to = std::min(to, (long) st.st_size - 1);
        if (got == 1 && from >= 0 && want->back() == '-') to = std::min(to, from + PIECE - 1);
        if (from > to || fseek(f, from, SEEK_SET) != 0) {
          fclose(f);
          snprintf(range, sizeof range, "bytes */%ld", (long) st.st_size);
          httpd_resp_set_status(raw, "416 Range Not Satisfiable");
          httpd_resp_set_hdr(raw, "Content-Range", range);
          httpd_resp_send(raw, nullptr, 0);
          return;
        }
        left = to - from + 1;
        whole = false;
        // httpd_resp_send_chunk() cannot name a length, so this answer is written out here.
        char head[256];
        const int len = snprintf(head, sizeof head,
                                 "HTTP/1.1 206 Partial Content\r\nContent-Type: %s\r\nContent-Length: %ld\r\nContent-Range: bytes %ld-%ld/%ld\r\n"
                                 "Accept-Ranges: bytes\r\nCache-Control: no-cache\r\n\r\n",
                                 content_type(abs.c_str()), left, from, to, (long) st.st_size);
        if (!send_all(raw, head, len)) left = 0;
      }
    }

    char buf[1024];
    size_t n;
    while (left > 0 && (n = fread(buf, 1, std::min(left, (long) sizeof buf), f)) > 0) {
      if (whole ? httpd_resp_send_chunk(raw, buf, n) != ESP_OK : !send_all(raw, buf, n)) break;
      left -= n;
    }
    fclose(f);
    if (whole) httpd_resp_send_chunk(raw, nullptr, 0);
    else if (left > 0) httpd_sess_trigger_close(raw->handle, httpd_req_to_sockfd(raw));      // less than was promised
  }

 private:
  static bool send_all(httpd_req_t *raw, const char *data, size_t len) {
    while (len > 0) {
      const int sent = httpd_send(raw, data, len);
      if (sent <= 0) return false;
      data += sent;
      len -= sent;
    }
    return true;
  }
};

class SoundPathHandler : public AsyncWebHandler {
 public:
  bool canHandle(AsyncWebServerRequest *request) const override {
    std::array<char, AsyncWebServerRequest::URL_BUF_SIZE> buf;
    return request->url_to(buf) == "/sound-path" && request->method() == HTTP_GET;
  }
  void handleRequest(AsyncWebServerRequest *request) override {
    std::string name;
    auto *p = request->getParam("name");
    if (p) name = p->value();
    const char *path = hatch_sd::sound_path(name);
    if (path) {
      std::string json = "{\"path\":\"";
      json += path;
      json += "\"}";
      request->send(200, "application/json", json.c_str());
    } else {
      request->send(404, "application/json", "{\"error\":\"not found\"}");
    }
  }
};

// The version in the address changes with the pictures, so a browser may keep them.
class LampHandler : public AsyncWebHandler {
 public:
  bool canHandle(AsyncWebServerRequest *request) const override {
    std::array<char, AsyncWebServerRequest::URL_BUF_SIZE> buf;
    return request->url_to(buf) == "/lamp" && request->method() == HTTP_GET;
  }
  void handleRequest(AsyncWebServerRequest *request) override {
    auto *response = request->beginResponse(200, "application/octet-stream", HATCH_LAMP_PACK, HATCH_LAMP_PACK_SIZE);
    response->addHeader("Cache-Control", "private, max-age=31536000, immutable");
    request->send(response);
  }
};

inline void setup() {
  auto *base = esphome::web_server_base::global_web_server_base;
  if (!base) { ESP_LOGW(TAG, "no web_server_base"); return; }
  base->add_handler(new CardListHandler());
  base->add_handler(new CardFileHandler());
  base->add_handler(new SoundPathHandler());
  base->add_handler(new LampHandler());
  ESP_LOGI(TAG, "card-list, card-file, sound-path handlers registered");
}

}  // namespace hatch_web

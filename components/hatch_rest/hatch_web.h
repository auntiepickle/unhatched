// Web endpoints for the SD card file browser and audio preview.
//   GET /card-list?path=<relative>   -> JSON array of {name, type:"dir"|"file", size}
//   GET /card-file?path=<relative>   -> streams the file (audio/wav, audio/mpeg, etc.)
//   GET /sound-path?name=<name>      -> {path:"..."} for a stock sound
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
    const char *ct = content_type(abs.c_str());
    httpd_resp_set_type(raw, ct);
    httpd_resp_set_hdr(raw, "Cache-Control", "no-cache");

    uint8_t buf[1024];
    size_t n;
    while ((n = fread(buf, 1, sizeof buf, f)) > 0) {
      if (httpd_resp_send_chunk(raw, (const char *) buf, n) != ESP_OK) break;
    }
    fclose(f);
    httpd_resp_send_chunk(raw, nullptr, 0);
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
    const char *path = hatch_sd::stock_sound_path(name);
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

inline void setup() {
  auto *base = esphome::web_server_base::global_web_server_base;
  if (!base) { ESP_LOGW(TAG, "no web_server_base"); return; }
  base->add_handler(new CardListHandler());
  base->add_handler(new CardFileHandler());
  base->add_handler(new SoundPathHandler());
  ESP_LOGI(TAG, "card-list, card-file, sound-path handlers registered");
}

}  // namespace hatch_web

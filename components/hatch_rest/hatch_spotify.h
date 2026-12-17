// Spotify Connect via cspot. The device advertises _spotify-connect._tcp,
// serves the zeroconf endpoint on ESPHome's web server, and plays audio
// through the shared I2S speaker (same path as hatch_sd).
//
// Flow: mDNS ad → Spotify app taps device → POST /spotify_info (credentials)
//     → LoginBlob → Session → SpircHandler → TrackPlayer (Vorbis decode)
//     → PCM data callback → ESPHome speaker::play()
#pragma once
#include <atomic>
#include <cstring>
#include <map>
#include <memory>
#include <string>
#include "esp_http_server.h"
#include "esphome/components/speaker/speaker.h"
#include "esphome/components/web_server_base/web_server_base.h"
#include "esphome/core/log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "mdns.h"

#include <CSpotContext.h>
#include <LoginBlob.h>
#include <SpircHandler.h>
#include <TrackPlayer.h>
#include "BellTask.h"
#include "CircularBuffer.h"

namespace hatch_spotify {
static const char *const TAG = "hatch_spotify";

static esphome::speaker::Speaker *spk_ = nullptr;
static std::string device_name_;
static std::atomic<bool> running_{false};
static std::atomic<bool> playing_{false};
static std::shared_ptr<cspot::LoginBlob> blob_;
static std::atomic<bool> got_blob_{false};
static TaskHandle_t session_task_ = nullptr;

static std::string url_decode(const std::string &src) {
  std::string out;
  out.reserve(src.size());
  for (size_t i = 0; i < src.size(); ++i) {
    if (src[i] == '%' && i + 2 < src.size()) {
      int hi = 0, lo = 0;
      auto hex = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
      };
      hi = hex(src[i + 1]);
      lo = hex(src[i + 2]);
      if (hi >= 0 && lo >= 0) { out += (char)((hi << 4) | lo); i += 2; continue; }
    }
    if (src[i] == '+') { out += ' '; continue; }
    out += src[i];
  }
  return out;
}

static std::map<std::string, std::string> parse_form(const char *body, size_t len) {
  std::map<std::string, std::string> params;
  std::string s(body, len);
  size_t pos = 0;
  while (pos < s.size()) {
    size_t amp = s.find('&', pos);
    if (amp == std::string::npos) amp = s.size();
    size_t eq = s.find('=', pos);
    if (eq < amp) {
      params[url_decode(s.substr(pos, eq - pos))] = url_decode(s.substr(eq + 1, amp - eq - 1));
    }
    pos = amp + 1;
  }
  return params;
}

class SpotifyInfoHandler : public AsyncWebHandler {
 public:
  bool canHandle(AsyncWebServerRequest *request) const override {
    std::array<char, AsyncWebServerRequest::URL_BUF_SIZE> buf;
    auto url = request->url_to(buf);
    return url == "/spotify_info";
  }

  void handleRequest(AsyncWebServerRequest *request) override {
    httpd_req_t *raw = *request;

    if (request->method() == HTTP_GET) {
      std::string json = blob_->buildZeroconfInfo();
      httpd_resp_set_type(raw, "application/json");
      httpd_resp_send(raw, json.c_str(), json.size());
      return;
    }

    if (request->method() == HTTP_POST) {
      char body_buf[2048];
      int len = httpd_req_recv(raw, body_buf, sizeof(body_buf) - 1);
      if (len > 0) {
        body_buf[len] = '\0';
        auto params = parse_form(body_buf, len);
        blob_->loadZeroconfQuery(params);
        got_blob_ = true;
        ESP_LOGI(TAG, "Spotify credentials received from '%s'", blob_->getUserName().c_str());
      }
      const char *resp = R"({"status":101,"spotifyError":0,"statusString":"ERROR-OK"})";
      httpd_resp_set_type(raw, "application/json");
      httpd_resp_send(raw, resp, strlen(resp));
      return;
    }

    httpd_resp_send_err(raw, HTTPD_405_METHOD_NOT_ALLOWED, "GET or POST only");
  }
};

static void session_loop(void *) {
  while (!got_blob_) {
    vTaskDelay(pdMS_TO_TICKS(500));
  }

  ESP_LOGI(TAG, "Credentials received, connecting to Spotify...");
  auto ctx = cspot::Context::createFromBlob(blob_);
  ctx->config.audioFormat = AudioFormat::AudioFormat_OGG_VORBIS_160;

  ctx->session->connectWithRandomAp();
  auto token = ctx->session->authenticate(blob_);

  if (token.empty()) {
    ESP_LOGE(TAG, "Authentication failed");
    running_ = false;
    vTaskDelete(nullptr);
    return;
  }
  ESP_LOGI(TAG, "Authenticated as '%s'", ctx->config.username.c_str());

  ctx->session->startTask();
  auto handler = std::make_shared<cspot::SpircHandler>(ctx);

  auto circ = std::make_unique<bell::CircularBuffer>(1024 * 64);

  handler->getTrackPlayer()->setDataCallback(
      [&circ](uint8_t *data, size_t bytes, std::string_view) -> size_t {
        size_t written = 0;
        while (written < bytes) {
          size_t w = circ->write(data + written, bytes - written);
          if (w == 0) { vTaskDelay(pdMS_TO_TICKS(5)); continue; }
          written += w;
        }
        return written;
      });

  handler->setEventHandler(
      [&circ](std::unique_ptr<cspot::SpircHandler::Event> event) {
        switch (event->eventType) {
          case cspot::SpircHandler::EventType::PLAY_PAUSE:
            playing_ = !std::get<bool>(event->data);
            ESP_LOGI(TAG, "Spotify %s", playing_.load() ? "playing" : "paused");
            break;
          case cspot::SpircHandler::EventType::PLAYBACK_START:
            playing_ = true;
            if (spk_) {
              spk_->set_audio_stream_info(esphome::audio::AudioStreamInfo(16, 2, 44100));
            }
            circ->emptyBuffer();
            ESP_LOGI(TAG, "Track started");
            break;
          case cspot::SpircHandler::EventType::FLUSH:
          case cspot::SpircHandler::EventType::SEEK:
            circ->emptyBuffer();
            break;
          case cspot::SpircHandler::EventType::VOLUME: {
            int vol = std::get<int>(event->data);
            float fvol = (float)vol / 65535.0f;
            if (spk_) spk_->set_volume(fvol);
            break;
          }
          case cspot::SpircHandler::EventType::DISC:
            playing_ = false;
            if (spk_) spk_->stop();
            ESP_LOGI(TAG, "Disconnected");
            break;
          default:
            break;
        }
      });

  handler->subscribeToMercury();

  std::vector<uint8_t> pcm_buf(1024);
  running_ = true;

  while (running_) {
    ctx->session->handlePacket();

    if (playing_ && spk_) {
      size_t avail = circ->read(pcm_buf.data(), pcm_buf.size());
      if (avail > 0) {
        size_t off = 0;
        while (off < avail) {
          size_t w = spk_->play(pcm_buf.data() + off, avail - off);
          if (w == 0) { vTaskDelay(pdMS_TO_TICKS(5)); continue; }
          off += w;
        }
      }
    } else {
      vTaskDelay(pdMS_TO_TICKS(50));
    }
  }

  handler->disconnect();
  vTaskDelete(nullptr);
}

inline void setup(const char *name, esphome::speaker::Speaker *speaker) {
  device_name_ = name;
  spk_ = speaker;
  blob_ = std::make_shared<cspot::LoginBlob>(name);

  auto *base = esphome::web_server_base::global_web_server_base;
  if (!base) {
    ESP_LOGE(TAG, "No web server — cannot register Spotify endpoint");
    return;
  }

  int port = base->get_port();
  base->add_handler(new SpotifyInfoHandler());

  mdns_service_add(name, "_spotify-connect", "_tcp", port, NULL, 0);
  mdns_txt_item_t txt[] = {
    {(char *)"VERSION", (char *)"1.0"},
    {(char *)"CPath",   (char *)"/spotify_info"},
    {(char *)"Stack",   (char *)"SP"},
  };
  mdns_service_txt_set("_spotify-connect", "_tcp", txt, 3);

  xTaskCreatePinnedToCore(session_loop, "spotify", 12 * 1024, nullptr, 3, &session_task_, 1);

  ESP_LOGI(TAG, "Spotify Connect: '%s' on port %d, waiting for Spotify app...", name, port);
}

inline bool is_playing() { return playing_; }

}  // namespace hatch_spotify

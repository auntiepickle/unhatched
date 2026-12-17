// Spotify Connect zeroconf advertisement and discovery endpoint.
// The device appears in Spotify's device picker via mDNS (_spotify-connect._tcp).
// When a Spotify client selects the device, it POSTs credentials to /spotify_info.
// Audio playback requires the cspot library (pending integration); this component
// handles discovery and authentication handshake only.
#pragma once
#include <cstring>
#include <string>
#include "esp_http_server.h"
#include "esphome/components/web_server_base/web_server_base.h"
#include "esphome/core/log.h"
#include "mdns.h"

namespace hatch_spotify {
static const char *const TAG = "hatch_spotify";

static std::string device_name_;
static std::string device_id_;
static bool credentials_received_ = false;
static int zeroconf_port_ = 0;

inline std::string make_device_id(const char *name) {
  uint32_t hash = 0;
  for (const char *p = name; *p; ++p)
    hash = hash * 31 + (uint8_t)*p;
  char buf[17];
  snprintf(buf, sizeof(buf), "%08x%08x", hash, hash ^ 0xdeadbeef);
  return std::string(buf);
}

inline std::string zeroconf_info_json() {
  std::string json = "{";
  json += "\"status\":101,";
  json += "\"statusString\":\"ERROR-OK\",";
  json += "\"spotifyError\":0,";
  json += "\"version\":\"2.7.1\",";
  json += "\"deviceID\":\"" + device_id_ + "\",";
  json += "\"remoteName\":\"" + device_name_ + "\",";
  json += "\"activeUser\":\"\",";
  json += "\"publicKey\":\"\",";
  json += "\"deviceType\":\"SPEAKER\",";
  json += "\"libraryVersion\":\"0.1.1\",";
  json += "\"accountReq\":\"PREMIUM\",";
  json += "\"brandDisplayName\":\"ESPHome\",";
  json += "\"modelDisplayName\":\"Hatch Rest\",";
  json += "\"resolverVersion\":\"0\",";
  json += "\"groupStatus\":\"NONE\",";
  json += "\"tokenType\":\"default\",";
  json += "\"clientID\":\"\",";
  json += "\"productID\":0,";
  json += "\"scope\":\"streaming\",";
  json += "\"availability\":\"\",";
  json += "\"supported_capabilities\":1,";
  json += "\"supported_drm_media_formats\":[]";
  json += "}";
  return json;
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
      std::string json = zeroconf_info_json();
      httpd_resp_set_type(raw, "application/json");
      httpd_resp_send(raw, json.c_str(), json.size());
      ESP_LOGI(TAG, "Zeroconf info served to Spotify client");
      return;
    }

    if (request->method() == HTTP_POST) {
      ESP_LOGI(TAG, "Spotify client sent credentials (addUser)");
      credentials_received_ = true;
      // TODO: parse form-urlencoded body for userName, blob, clientKey
      // and pass to cspot LoginBlob::loadZeroconfQuery()
      std::string resp = "{\"status\":101,\"spotifyError\":0,\"statusString\":\"ERROR-OK\"}";
      httpd_resp_set_type(raw, "application/json");
      httpd_resp_send(raw, resp.c_str(), resp.size());
      return;
    }

    httpd_resp_send_err(raw, HTTPD_405_METHOD_NOT_ALLOWED, "GET or POST only");
  }
};

inline void setup(const char *name) {
  device_name_ = name;
  device_id_ = make_device_id(name);

  auto *base = esphome::web_server_base::global_web_server_base;
  if (!base) {
    ESP_LOGE(TAG, "No web server base — cannot register Spotify endpoint");
    return;
  }

  zeroconf_port_ = base->get_port();
  base->add_handler(new SpotifyInfoHandler());

  mdns_service_add(name, "_spotify-connect", "_tcp", zeroconf_port_, NULL, 0);

  mdns_txt_item_t txt[] = {
    {(char *)"VERSION", (char *)"1.0"},
    {(char *)"CPath",   (char *)"/spotify_info"},
    {(char *)"Stack",   (char *)"SP"},
  };
  mdns_service_txt_set("_spotify-connect", "_tcp", txt, 3);

  ESP_LOGI(TAG, "Spotify Connect: '%s' advertised on port %d (id=%s)",
           name, zeroconf_port_, device_id_.c_str());
}

inline bool credentials_received() { return credentials_received_; }
inline const std::string &device_name() { return device_name_; }

}  // namespace hatch_spotify

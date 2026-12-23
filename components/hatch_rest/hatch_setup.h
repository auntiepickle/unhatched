// The page on the Hatch's own network, where a new Hatch gets its Wi-Fi: setup.html in place of ESPHome's.
// Registered before the captive portal and the web server, so it is asked first; ESPHome's portal still lists the
// networks (/config.json) and saves the choice (/wifisave).
#pragma once
#include <array>
#include "esphome/components/captive_portal/captive_portal.h"
#include "esphome/components/web_server_base/web_server_base.h"

// setup.html, compressed and put into the firmware by __init__.py
extern const uint8_t HATCH_SETUP_PAGE[];
extern const size_t HATCH_SETUP_PAGE_SIZE;

namespace hatch_setup {
class PageHandler : public AsyncWebHandler {
 public:
  bool canHandle(AsyncWebServerRequest *request) const override {
    auto *portal = esphome::captive_portal::global_captive_portal;
    if (portal == nullptr || !portal->is_active() || request->method() != HTTP_GET) return false;
    std::array<char, AsyncWebServerRequest::URL_BUF_SIZE> buf;
    const auto url = request->url_to(buf);
    return url != "/config.json" && url != "/wifisave";
  }
  void handleRequest(AsyncWebServerRequest *request) override {
    auto *response = request->beginResponse(200, "text/html", HATCH_SETUP_PAGE, HATCH_SETUP_PAGE_SIZE);
    response->addHeader("Content-Encoding", "gzip");
    response->addHeader("Cache-Control", "no-store");      // the same address shows the Hatch's own page later
    request->send(response);
  }
};

inline void setup() {
  // No login: nobody on this network has one yet.
  if (auto *base = esphome::web_server_base::global_web_server_base) base->add_handler_without_auth(new PageHandler());
}
}  // namespace hatch_setup

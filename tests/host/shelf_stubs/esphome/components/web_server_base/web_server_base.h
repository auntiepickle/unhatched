#pragma once
#include <array>
#include <map>
#include <optional>
#include <string>
enum http_method { HTTP_GET, HTTP_POST, HTTP_PUT };
struct AsyncWebServerRequest {
  static constexpr size_t URL_BUF_SIZE = 64;
  http_method m = HTTP_GET; std::string path; std::map<std::string, std::string> args, headers; int code = 0; std::string body;
  http_method method() const { return m; }
  std::string url_to(std::array<char, URL_BUF_SIZE> &) const { return path; }
  bool hasArg(const char *n) { return args.count(n); }
  std::string arg(const char *n) { return args.count(n) ? args[n] : ""; }
  std::optional<std::string> get_header(const char *n) const { auto i = headers.find(n); return i == headers.end() ? std::nullopt : std::optional<std::string>(i->second); }
  void send(int c, const char *, const char *b) { code = c; body = b; }
};
struct AsyncWebHandler { virtual ~AsyncWebHandler() = default; virtual bool canHandle(AsyncWebServerRequest *) const = 0; virtual void handleRequest(AsyncWebServerRequest *) = 0; };
namespace esphome::web_server_base { struct WebServerBase { AsyncWebHandler *handler = nullptr; int get_port() { return 80; } void add_handler_without_auth(AsyncWebHandler *) {} void add_handler(AsyncWebHandler *h) { handler = h; } }; inline WebServerBase fake_base; inline WebServerBase *global_web_server_base = &fake_base; }

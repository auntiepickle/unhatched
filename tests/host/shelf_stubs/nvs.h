#pragma once
#include <cstdint>
#include <cstring>
#include <map>
#include <string>
typedef int esp_err_t; typedef int nvs_handle_t;
enum { ESP_OK = 0, ESP_ERR_NVS_NOT_FOUND = 1, NVS_READWRITE, NVS_READONLY };
inline std::map<std::string, std::string> fake_flash; inline int fake_writes = 0;
inline int nvs_open(const char *, int, int *) { return ESP_OK; }
inline int nvs_set_blob(int, const char *k, const void *d, size_t n) { fake_writes++; fake_flash[k] = std::string((const char *) d, n); return ESP_OK; }
inline int nvs_erase_key(int, const char *k) { return fake_flash.erase(k) ? ESP_OK : ESP_ERR_NVS_NOT_FOUND; }
inline int nvs_commit(int) { return ESP_OK; }
inline void nvs_close(int) {}
inline int nvs_get_blob(int, const char *k, void *out, size_t *n) { auto i = fake_flash.find(k); if (i == fake_flash.end()) return ESP_ERR_NVS_NOT_FOUND; if (out) memcpy(out, i->second.data(), i->second.size()); *n = i->second.size(); return ESP_OK; }
inline const char *esp_err_to_name(int) { return "?"; }

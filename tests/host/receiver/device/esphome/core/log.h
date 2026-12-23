#pragma once
#include <cstdio>
#include <cstdarg>
inline void fake_log(const char *t, const char *f, ...) { va_list a; va_start(a, f); printf("          [%s] ", t); vprintf(f, a); printf("\n"); va_end(a); }
#define ESP_LOGI(t, ...) fake_log(t, __VA_ARGS__)
#define ESP_LOGW ESP_LOGI
#define ESP_LOGE ESP_LOGI
#define ESP_LOGD(...)
namespace esphome { inline void esp_log_printf_(int, const char *, int, const char *, ...) {} }

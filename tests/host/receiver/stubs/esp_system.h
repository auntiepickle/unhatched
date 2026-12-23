#pragma once
typedef enum { ESP_RST_POWERON, ESP_RST_PANIC, ESP_RST_INT_WDT, ESP_RST_TASK_WDT, ESP_RST_WDT } esp_reset_reason_t;
static inline esp_reset_reason_t esp_reset_reason() { return ESP_RST_POWERON; }
static inline unsigned esp_get_free_heap_size() { return 1; }

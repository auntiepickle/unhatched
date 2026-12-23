#pragma once
#include <stdlib.h>
#include <stdint.h>
#include <stddef.h>
#define MALLOC_CAP_SPIRAM 1
#define MALLOC_CAP_8BIT 2
#define MALLOC_CAP_INTERNAL 4
static inline void *heap_caps_malloc(size_t n, uint32_t) { return malloc(n); }
static inline size_t heap_caps_get_free_size(uint32_t) { return 40000; }
static inline size_t heap_caps_get_minimum_free_size(uint32_t) { return 40000; }
static inline size_t heap_caps_get_largest_free_block(uint32_t) { return 20000; }
typedef void (*esp_alloc_failed_hook_t)(size_t, uint32_t, const char *);
static inline int heap_caps_register_failed_alloc_callback(esp_alloc_failed_hook_t) { return 0; }

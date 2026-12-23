// Allocation policy for the Spotify receiver (linked with -Wl,--wrap=malloc/calloc/realloc, see CMakeLists.txt).
//
// The firmware runs with CONFIG_SPIRAM_USE_CAPS_ALLOC: malloc() and operator new only ever use the ~50 KB of
// internal heap that is left, and the 4 MB of PSRAM is used by explicit request. cspot (Vorbis decoder, TLS,
// protobuf, JSON) needs far more than that. Rule: a task whose STACK lives in PSRAM allocates from PSRAM first.
// Only the Spotify tasks have such stacks, so every other task behaves exactly as before.
#include <stddef.h>
#include "esp_attr.h"
#include "esp_heap_caps.h"
#include "esp_memory_utils.h"

void *__real_malloc(size_t size);
void *__real_calloc(size_t n, size_t size);
void *__real_realloc(void *ptr, size_t size);

#define PS_CAPS (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)

static inline __attribute__((always_inline)) bool on_psram_stack(void) {
  return esp_ptr_external_ram(__builtin_frame_address(0));
}

// Diagnostic: the slowest single allocation call made from a PSRAM-stack task since it was last read, and its size.
// A long call matters because the heap holds a spinlock (interrupts off on that core) for its whole duration.
#include "esp_timer.h"
static volatile uint32_t slow_us, slow_size;
static inline __attribute__((always_inline)) void note(int64_t t0, size_t size) {
  uint32_t us = (uint32_t) (esp_timer_get_time() - t0);
  if (us > slow_us) { slow_us = us; slow_size = (uint32_t) size; }
}
void hatch_psram_alloc_take_slowest(uint32_t *us, uint32_t *size) {
  *us = slow_us; *size = slow_size; slow_us = 0; slow_size = 0;
}

void *IRAM_ATTR __wrap_malloc(size_t size) {
  if (on_psram_stack()) {
    int64_t t0 = esp_timer_get_time();
    void *p = heap_caps_malloc(size, PS_CAPS);
    note(t0, size);
    if (p) return p;
  }
  return __real_malloc(size);
}

void *IRAM_ATTR __wrap_calloc(size_t n, size_t size) {
  if (on_psram_stack()) {
    int64_t t0 = esp_timer_get_time();
    void *p = heap_caps_calloc(n, size, PS_CAPS);
    note(t0, n * size);
    if (p) return p;
  }
  return __real_calloc(n, size);
}

void *IRAM_ATTR __wrap_realloc(void *ptr, size_t size) {
  if (on_psram_stack()) {
    int64_t t0 = esp_timer_get_time();
    void *p = heap_caps_realloc(ptr, size, PS_CAPS);
    note(t0, size);
    if (p || size == 0) return p;
  }
  return __real_realloc(ptr, size);
}

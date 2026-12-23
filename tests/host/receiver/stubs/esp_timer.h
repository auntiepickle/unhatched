#pragma once
#include <stdint.h>
#include <time.h>
static inline int64_t esp_timer_get_time() { static struct timespec z; struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); if (!z.tv_sec) z = t; extern int64_t fake_t0; return (int64_t) t.tv_sec * 1000000 + t.tv_nsec / 1000 - fake_t0; }

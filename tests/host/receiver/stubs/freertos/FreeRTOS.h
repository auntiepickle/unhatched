#pragma once
#include <stdint.h>
#include <pthread.h>
#include <unistd.h>
#include <mutex>
#include <thread>
#include "esp_timer.h"
typedef uint32_t TickType_t; typedef uint8_t StackType_t; struct StaticTask_t { int x; }; typedef void *TaskHandle_t; typedef std::mutex *SemaphoreHandle_t;
#define portMAX_DELAY 0xffffffff
#define pdMS_TO_TICKS(x) (x)
static inline SemaphoreHandle_t xSemaphoreCreateMutex() { return new std::mutex; }
static inline int xSemaphoreTake(SemaphoreHandle_t m, uint32_t) { m->lock(); return 1; }
static inline int xSemaphoreGive(SemaphoreHandle_t m) { m->unlock(); return 1; }
static inline void vTaskDelay(uint32_t ms) { usleep(ms * 1000); }
static inline TickType_t xTaskGetTickCount() { return (uint32_t) (esp_timer_get_time() / 1000); }
static inline int uxTaskPriorityGet(TaskHandle_t) { return 3; }
static inline const char *pcTaskGetName(TaskHandle_t) { return "t"; }
static inline void vTaskSuspend(TaskHandle_t) { sleep(1000); }
static inline void vTaskDelete(TaskHandle_t) {}
static inline unsigned uxTaskGetStackHighWaterMark(TaskHandle_t) { return 1; }
static inline int xTaskCreatePinnedToCore(void (*)(void *), const char *, int, void *, int, TaskHandle_t *, int) { return 1; }
static inline TaskHandle_t xTaskCreateStaticPinnedToCore(void (*f)(void *), const char *, int, void *a, int, StackType_t *, StaticTask_t *, int) { std::thread(f, a).detach(); return (void *) 1; }

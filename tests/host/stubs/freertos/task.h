// Host stub: tasks are std::threads; notifications are a counting semaphore per task; 1 tick = 1 ms.
#pragma once
#include "FreeRTOS.h"
#include <chrono>
#include <condition_variable>
#include <mutex>
#include <thread>
struct HostTask { std::mutex m; std::condition_variable cv; uint32_t count = 0; std::thread th; };
inline thread_local HostTask *host_current_task = nullptr;
inline BaseType_t xTaskCreatePinnedToCore(TaskFunction_t fn, const char *, uint32_t, void *arg, UBaseType_t, TaskHandle_t *out, BaseType_t) {
  auto *t = new HostTask();
  t->th = std::thread([t, fn, arg]() { host_current_task = t; fn(arg); });
  t->th.detach();
  if (out) *out = t;
  return pdTRUE;
}
inline uint32_t ulTaskNotifyTake(BaseType_t clear, TickType_t) {
  HostTask *t = host_current_task;
  std::unique_lock<std::mutex> l(t->m);
  t->cv.wait(l, [t] { return t->count > 0; });
  uint32_t c = t->count; t->count = clear ? 0 : c - 1; return c;
}
inline void xTaskNotifyGive(TaskHandle_t h) {
  auto *t = (HostTask *) h;
  { std::lock_guard<std::mutex> l(t->m); t->count++; }
  t->cv.notify_one();
}
inline void vTaskDelay(TickType_t ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }

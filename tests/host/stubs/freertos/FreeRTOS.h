// Host stub (tests/host): just enough FreeRTOS for components/hatch_rest/hatch_sd_producer.h.
#pragma once
#include <cstdint>
typedef void *TaskHandle_t;
typedef void (*TaskFunction_t)(void *);
typedef uint32_t TickType_t;
typedef int BaseType_t;
typedef unsigned UBaseType_t;
#define pdTRUE 1
#define pdFALSE 0
#define portMAX_DELAY 0xFFFFFFFFu
#define pdMS_TO_TICKS(ms) ((TickType_t) (ms))

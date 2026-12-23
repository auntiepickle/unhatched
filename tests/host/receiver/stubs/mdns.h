#pragma once
#include <stddef.h>
struct mdns_txt_item_t { char *k, *v; };
static inline int mdns_service_add(const char *, const char *, const char *, int, void *, int) { return 0; }
static inline int mdns_service_txt_set(const char *, const char *, mdns_txt_item_t *, int) { return 0; }

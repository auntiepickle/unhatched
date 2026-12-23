#pragma once
#include <stddef.h>
static inline int mbedtls_base64_decode(unsigned char *, size_t, size_t *n, const unsigned char *, size_t l) { *n = l * 3 / 4; return 0; }

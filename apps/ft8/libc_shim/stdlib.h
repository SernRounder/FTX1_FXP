#ifndef FT8_LIBC_SHIM_STDLIB_H
#define FT8_LIBC_SHIM_STDLIB_H
#include "compat_libc.h"
#ifndef abs
static inline int abs(int x) { return x < 0 ? (int)(0u - (unsigned)x) : x; }
#endif
static inline int atoi(const char *s)
{
    int neg = 0;
    uint32_t v = 0u;
    if (!s) return 0;
    while (*s == ' ' || *s == '\t') s++;
    if (*s == '-') { neg = 1; s++; }
    else if (*s == '+') { s++; }
    const uint32_t limit = neg ? 2147483648u : 2147483647u;
    while (*s >= '0' && *s <= '9') {
        uint32_t d = (uint32_t)(*s - '0');
        if (v > (limit - d) / 10u) {
            v = limit;
            while (*s >= '0' && *s <= '9') s++;
            break;
        }
        v = v * 10u + d;
        s++;
    }
    return neg ? (int)(0u - v) : (int)v;
}
#endif

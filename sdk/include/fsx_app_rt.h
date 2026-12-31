#ifndef FSX_APP_RT_H
#define FSX_APP_RT_H

/* Compiler support for apps: memory copies, struct initialisers, and integer division.
 * Apps link without a C library. Include this header in exactly one C file. */

#include <stddef.h>
#include <stdint.h>

#define FSX_RT __attribute__((used, noinline))

FSX_RT void *memcpy(void *dst, const void *src, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    while (n-- != 0u)
        *d++ = *s++;
    return dst;
}

FSX_RT void *memmove(void *dst, const void *src, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    if (d <= s)
        return memcpy(dst, src, n);
    while (n-- != 0u)
        d[n] = s[n];
    return dst;
}

FSX_RT void *memset(void *dst, int value, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    while (n-- != 0u)
        *d++ = (uint8_t)value;
    return dst;
}

FSX_RT void __aeabi_memcpy(void *d, const void *s, size_t n) { (void)memcpy(d, s, n); }
FSX_RT void __aeabi_memcpy4(void *d, const void *s, size_t n) { (void)memcpy(d, s, n); }
FSX_RT void __aeabi_memcpy8(void *d, const void *s, size_t n) { (void)memcpy(d, s, n); }
FSX_RT void __aeabi_memmove(void *d, const void *s, size_t n) { (void)memmove(d, s, n); }
FSX_RT void __aeabi_memmove4(void *d, const void *s, size_t n) { (void)memmove(d, s, n); }
FSX_RT void __aeabi_memmove8(void *d, const void *s, size_t n) { (void)memmove(d, s, n); }
FSX_RT void __aeabi_memset(void *d, size_t n, int c) { (void)memset(d, c, n); }
FSX_RT void __aeabi_memset4(void *d, size_t n, int c) { (void)memset(d, c, n); }
FSX_RT void __aeabi_memset8(void *d, size_t n, int c) { (void)memset(d, c, n); }
FSX_RT void __aeabi_memclr(void *d, size_t n) { (void)memset(d, 0, n); }
FSX_RT void __aeabi_memclr4(void *d, size_t n) { (void)memset(d, 0, n); }
FSX_RT void __aeabi_memclr8(void *d, size_t n) { (void)memset(d, 0, n); }

/* Division by zero returns quotient 0 and the dividend as remainder. */
FSX_RT uint64_t fsx_rt_udivmod64(uint64_t n, uint64_t d, uint64_t *rem)
{
    uint64_t q = 0u, r = 0u;
    if (d == 0u) {
        *rem = n;
        return 0u;
    }
    for (int bit = 63; bit >= 0; --bit) {
        const uint32_t carry = (uint32_t)(r >> 63);
        r = (r << 1) | ((n >> bit) & 1u);
        if (carry != 0u || r >= d) {
            r -= d;
            q |= (uint64_t)1u << bit;
        }
    }
    *rem = r;
    return q;
}

FSX_RT uint64_t fsx_rt_sdivmod64(int64_t n, int64_t d, uint64_t *rem)
{
    uint64_t r;
    uint64_t q = fsx_rt_udivmod64(n < 0 ? 0u - (uint64_t)n : (uint64_t)n,
                                  d < 0 ? 0u - (uint64_t)d : (uint64_t)d, &r);
    *rem = n < 0 ? 0u - r : r;
    return ((n < 0) != (d < 0)) ? 0u - q : q;
}

/* The 32-bit helpers return the quotient in r0 and the remainder in r1. */
FSX_RT uint64_t __aeabi_uidivmod(uint32_t n, uint32_t d)
{
    uint32_t q = 0u, r = 0u;
    if (d == 0u)
        return (uint64_t)n << 32;
    for (int bit = 31; bit >= 0; --bit) {
        const uint32_t carry = r >> 31;
        r = (r << 1) | ((n >> bit) & 1u);
        if (carry != 0u || r >= d) {
            r -= d;
            q |= 1u << bit;
        }
    }
    return ((uint64_t)r << 32) | q;
}

FSX_RT uint32_t __aeabi_uidiv(uint32_t n, uint32_t d) { return (uint32_t)__aeabi_uidivmod(n, d); }

FSX_RT uint64_t __aeabi_idivmod(int32_t n, int32_t d)
{
    const uint64_t qr = __aeabi_uidivmod(n < 0 ? 0u - (uint32_t)n : (uint32_t)n,
                                         d < 0 ? 0u - (uint32_t)d : (uint32_t)d);
    uint32_t q = (uint32_t)qr, r = (uint32_t)(qr >> 32);
    if ((n < 0) != (d < 0)) q = 0u - q;
    if (n < 0) r = 0u - r;
    return ((uint64_t)r << 32) | q;
}

FSX_RT int32_t __aeabi_idiv(int32_t n, int32_t d) { return (int32_t)(uint32_t)__aeabi_idivmod(n, d); }

/* The 64-bit helpers return the quotient in r0:r1 and the remainder in r2:r3. */
#define FSX_RT_DIVMOD64(name, worker)                                              \
    __attribute__((used, naked)) void name(void)                                   \
    {                                                                              \
        __asm__ volatile("push {r11, lr}\n sub sp, sp, #16\n add r12, sp, #8\n"    \
                         "str r12, [sp]\n bl " #worker "\n ldrd r2, r3, [sp, #8]\n" \
                         "add sp, sp, #16\n pop {r11, pc}\n");                     \
    }
FSX_RT_DIVMOD64(__aeabi_uldivmod, fsx_rt_udivmod64)
FSX_RT_DIVMOD64(__aeabi_ldivmod, fsx_rt_sdivmod64)

#endif

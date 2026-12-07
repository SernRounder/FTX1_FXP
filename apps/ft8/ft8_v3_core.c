#include "ft8_v3_app.h"
#include "ft8_v3_strings.h"
#if FT8_HAS_JS8
#include "js8_codec.h"
#endif

#include <stdarg.h>
#if defined(FT8_TX_DIAG_LOG) && !defined(FT8_SIM_TEST)
#include "fsx_tx.h"
#endif

const fsx_v3_ctx *K = NULL;
struct ft8_app   *S = NULL;

/* Static cacheable B0 BSS arenas (zero heap / zero uncached VRAM for UI/app & hot deep DSP) */
static struct ft8_app g_app;
static uint8_t        g_wf_vis[FT8_WF_VIS_ROWS * FT8_WF_VIS_BINS];
static uint16_t       g_blit_buf[FT8_WF_W * FT8_BLIT_STRIP_H];
static uint8_t __attribute__((aligned(16))) g_b0_fast_arena[FT8_B0_FAST_ARENA_BYTES];

const struct ft8_mode_spec ft8_modes[MODE_COUNT] = {
    [MODE_FT8] = { "FT8", FT8_PERIOD_MS, 12800, 500, FT8_SYMBOL_SAMPLES, FT8_TX_SYMBOLS },
    [MODE_FT4] = { "FT4",          7500,  6000, 452,                384, FT8_MAX_TX_SYMBOLS },
    [MODE_JS8] = { "JS8",         15000, 14000, 500, FT8_SYMBOL_SAMPLES, FT8_TX_SYMBOLS },
};

struct ft8_band_def { uint64_t hz; const char *label; };
static const struct ft8_band_def BANDS[MODE_COUNT][10] = {
    [MODE_FT8] = {
        { 1840000ull,  "160m 1.840" },
        { 3573000ull,  "80m 3.573"  },
        { 7074000ull,  "40m 7.074"  },
        { 10136000ull, "30m 10.136" },
        { 14074000ull, "20m 14.074" },
        { 18100000ull, "17m 18.100" },
        { 21074000ull, "15m 21.074" },
        { 24915000ull, "12m 24.915" },
        { 28074000ull, "10m 28.074" },
        { 50313000ull, "6m 50.313"  },
    },
    [MODE_FT4] = {
        { 0ull,        ""            },
        { 3575000ull,  "80m 3.575"   },
        { 7047500ull,  "40m 7.0475"  },
        { 10140000ull, "30m 10.140"  },
        { 14080000ull, "20m 14.080"  },
        { 18104000ull, "17m 18.104"  },
        { 21140000ull, "15m 21.140"  },
        { 24919000ull, "12m 24.919"  },
        { 28180000ull, "10m 28.180"  },
        { 50318000ull, "6m 50.318"   },
    },
    [MODE_JS8] = {
        { 1843500ull,  "160m 1.8435" },
        { 3578000ull,  "80m 3.578"   },
        { 7078000ull,  "40m 7.078"   },
        { 10130000ull, "30m 10.130"  },
        { 14078000ull, "20m 14.078"  },
        { 18104000ull, "17m 18.104"  },
        { 21078000ull, "15m 21.078"  },
        { 24922000ull, "12m 24.922"  },
        { 28078000ull, "10m 28.078"  },
        { 50318000ull, "6m 50.318"   },
    },
};

#ifdef FT8_SIM_TEST
enum { FT8_SIM_TX_CAP = 131072u };
static int16_t  g_sim_tx_pcm[FT8_SIM_TX_CAP];
static size_t   g_sim_tx_count = 0u;
static uint32_t g_sim_sample_rate = 0u;
static uint16_t g_sim_filter_hz = 0u;
static uint8_t  g_sim_sync_deep = 1u;

double ft8_sim_wall_ms(void) { return (double)ft8_app_now_ms(); }
void   ft8_sim_trace(const char *fmt, ...) { (void)fmt; }
#endif

/* ============================================================================
 * Freestanding libc-free utilities
 * ============================================================================ */

void *ft8_rt_memset(void *dst, int val, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    uint8_t v = (uint8_t)val;
    while (n && (((uintptr_t)d) & 3u)) {
        *d++ = v;
        --n;
    }
    uint32_t w = (uint32_t)v | ((uint32_t)v << 8) | ((uint32_t)v << 16) | ((uint32_t)v << 24);
    uint32_t *dw = (uint32_t *)d;
    while (n >= 4u) {
        *dw++ = w;
        n -= 4u;
    }
    d = (uint8_t *)dw;
    while (n--)
        *d++ = v;
    return dst;
}

void *ft8_rt_memcpy(void *dst, const void *src, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    if ((((uintptr_t)d | (uintptr_t)s) & 3u) == 0u) {
        uint32_t *dw = (uint32_t *)d;
        const uint32_t *sw = (const uint32_t *)s;
        while (n >= 4u) {
            *dw++ = *sw++;
            n -= 4u;
        }
        d = (uint8_t *)dw;
        s = (const uint8_t *)sw;
    }
    while (n--)
        *d++ = *s++;
    return dst;
}

void *ft8_rt_memmove(void *dst, const void *src, size_t n)
{
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    if (d == s || n == 0u)
        return dst;
    if (d < s) {
        for (size_t i = 0u; i < n; ++i)
            d[i] = s[i];
    } else {
        for (size_t i = n; i > 0u; --i)
            d[i - 1u] = s[i - 1u];
    }
    return dst;
}

int ft8_rt_memcmp(const void *a, const void *b, size_t n)
{
    const uint8_t *pa = (const uint8_t *)a;
    const uint8_t *pb = (const uint8_t *)b;
    for (size_t i = 0u; i < n; ++i) {
        if (pa[i] != pb[i])
            return (int)pa[i] - (int)pb[i];
    }
    return 0;
}

#if defined(__arm__) && !defined(FT8_SIM_TEST)
void *memset(void *dst, int val, size_t n)            { return ft8_rt_memset(dst, val, n); }
void *memcpy(void *dst, const void *src, size_t n)    { return ft8_rt_memcpy(dst, src, n); }
void *memmove(void *dst, const void *src, size_t n)   { return ft8_rt_memmove(dst, src, n); }
int   memcmp(const void *a, const void *b, size_t n)  { return ft8_rt_memcmp(a, b, n); }
void __aeabi_memcpy(void *d, const void *s, size_t n) { (void)ft8_rt_memcpy(d, s, n); }
void __aeabi_memcpy4(void *d, const void *s, size_t n){ (void)ft8_rt_memcpy(d, s, n); }
void __aeabi_memcpy8(void *d, const void *s, size_t n){ (void)ft8_rt_memcpy(d, s, n); }
void __aeabi_memmove(void *d, const void *s, size_t n){ (void)ft8_rt_memmove(d, s, n); }
void __aeabi_memmove4(void *d, const void *s, size_t n){ (void)ft8_rt_memmove(d, s, n); }
void __aeabi_memmove8(void *d, const void *s, size_t n){ (void)ft8_rt_memmove(d, s, n); }
void __aeabi_memset(void *d, size_t n, int v)         { (void)ft8_rt_memset(d, v, n); }
void __aeabi_memset4(void *d, size_t n, int v)        { (void)ft8_rt_memset(d, v, n); }
void __aeabi_memset8(void *d, size_t n, int v)        { (void)ft8_rt_memset(d, v, n); }
void __aeabi_memclr(void *d, size_t n)                { (void)ft8_rt_memset(d, 0, n); }
void __aeabi_memclr4(void *d, size_t n)               { (void)ft8_rt_memset(d, 0, n); }
void __aeabi_memclr8(void *d, size_t n)               { (void)ft8_rt_memset(d, 0, n); }
#endif

size_t ft8_rt_strlen(const char *s)
{
    size_t n = 0u;
    while (s && s[n])
        ++n;
    return n;
}

size_t ft8_rt_strnlen(const char *s, size_t max_len)
{
    size_t n = 0u;
    while (s && n < max_len && s[n])
        ++n;
    return n;
}

char *ft8_rt_strcpy(char *dst, const char *src)
{
    char *p = dst;
    if (!dst) return NULL;
    if (src) {
        while (*src)
            *p++ = *src++;
    }
    *p = '\0';
    return dst;
}

char *ft8_rt_stpcpy(char *dst, const char *src)
{
    if (!dst) return NULL;
    if (src) {
        while (*src)
            *dst++ = *src++;
    }
    *dst = '\0';
    return dst;
}

char *ft8_rt_strncpy(char *dst, const char *src, size_t n)
{
    size_t i = 0u;
    if (src) {
        for (; i < n && src[i]; ++i)
            dst[i] = src[i];
    }
    for (; i < n; ++i)
        dst[i] = '\0';
    return dst;
}

size_t ft8_rt_strlcpy(char *dst, const char *src, size_t cap)
{
    size_t slen = ft8_rt_strlen(src);
    if (!dst || cap == 0u)
        return slen;
    size_t n = (slen < cap - 1u) ? slen : (cap - 1u);
    if (n > 0u)
        ft8_rt_memcpy(dst, src, n);
    dst[n] = '\0';
    return slen;
}

int ft8_rt_strcmp(const char *a, const char *b)
{
    if (!a && !b) return 0;
    if (!a) return -1;
    if (!b) return 1;
    while (*a && *a == *b) {
        ++a;
        ++b;
    }
    return (int)(uint8_t)*a - (int)(uint8_t)*b;
}

int ft8_rt_strcasecmp(const char *a, const char *b)
{
    if (!a && !b) return 0;
    if (!a) return -1;
    if (!b) return 1;
    while (*a || *b) {
        uint8_t ca = (uint8_t)*a;
        uint8_t cb = (uint8_t)*b;
        if (ca >= 'a' && ca <= 'z') ca = (uint8_t)(ca - ('a' - 'A'));
        if (cb >= 'a' && cb <= 'z') cb = (uint8_t)(cb - ('a' - 'A'));
        if (ca != cb)
            return (int)ca - (int)cb;
        if (!*a)
            break;
        ++a;
        ++b;
    }
    return 0;
}

int ft8_rt_strncmp(const char *a, const char *b, size_t n)
{
    for (size_t i = 0u; i < n; ++i) {
        uint8_t ca = a ? (uint8_t)a[i] : 0u;
        uint8_t cb = b ? (uint8_t)b[i] : 0u;
        if (ca != cb || ca == 0u)
            return (int)ca - (int)cb;
    }
    return 0;
}

char *ft8_rt_strchr(const char *s, int c)
{
    if (!s) return NULL;
    char ch = (char)c;
    while (*s) {
        if (*s == ch)
            return (char *)s;
        ++s;
    }
    return (ch == '\0') ? (char *)s : NULL;
}

char *ft8_rt_strstr(const char *hay, const char *needle)
{
    if (!hay || !needle) return NULL;
    if (!*needle) return (char *)hay;
    size_t nlen = ft8_rt_strlen(needle);
    for (const char *p = hay; *p; ++p) {
        if (*p == *needle && ft8_rt_strncmp(p, needle, nlen) == 0)
            return (char *)p;
    }
    return NULL;
}

static void fmt_out_ch(char *buf, size_t cap, size_t *pos, char ch)
{
    if (buf && *pos + 1u < cap)
        buf[*pos] = ch;
    ++(*pos);
}

static uint64_t u64_divmod_u32(uint64_t num, uint32_t den, uint32_t *rem_out)
{
    if (den == 0u) {
        if (rem_out) *rem_out = 0u;
        return 0ull;
    }
    uint64_t q = 0ull, r = 0ull;
    for (int i = 63; i >= 0; --i) {
        r = (r << 1) | ((num >> (unsigned)i) & 1ull);
        if (r >= (uint64_t)den) {
            r -= (uint64_t)den;
            q |= (1ull << (unsigned)i);
        }
    }
    if (rem_out)
        *rem_out = (uint32_t)r;
    return q;
}

static void fmt_uint(char *buf, size_t cap, size_t *pos, uint64_t v,
                     uint32_t base, int upper, int neg, int plus,
                     int width, char pad, int left)
{
    static const char dl[] = "0123456789abcdef";
    static const char du[] = "0123456789ABCDEF";
    const char *digs = upper ? du : dl;
    char tmp[32];
    int n = 0;
    do {
        uint32_t rem = 0u;
        v = u64_divmod_u32(v, base, &rem);
        tmp[n++] = digs[rem];
    } while (v != 0ull && n < (int)sizeof(tmp));

    char sign = neg ? '-' : (plus ? '+' : '\0');
    int total = n + (sign ? 1 : 0);
    int pad_cnt = (width > total) ? (width - total) : 0;

    if (!left && pad == ' ') {
        for (int i = 0; i < pad_cnt; ++i)
            fmt_out_ch(buf, cap, pos, ' ');
    }
    if (sign)
        fmt_out_ch(buf, cap, pos, sign);
    if (!left && pad == '0') {
        for (int i = 0; i < pad_cnt; ++i)
            fmt_out_ch(buf, cap, pos, '0');
    }
    for (int i = n - 1; i >= 0; --i)
        fmt_out_ch(buf, cap, pos, tmp[i]);
    if (left) {
        for (int i = 0; i < pad_cnt; ++i)
            fmt_out_ch(buf, cap, pos, ' ');
    }
}

int ft8_rt_snprintf(char *buf, size_t cap, const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    size_t pos = 0u;
    for (const char *p = fmt; p && *p; ++p) {
        if (*p != '%') {
            fmt_out_ch(buf, cap, &pos, *p);
            continue;
        }
        ++p;
        if (*p == '%') {
            fmt_out_ch(buf, cap, &pos, '%');
            continue;
        }
        int left = 0, plus = 0, width = 0, prec = -1, lmod = 0;
        char pad = ' ';
        while (*p == '-' || *p == '+' || *p == '0') {
            if (*p == '-') left = 1;
            else if (*p == '+') plus = 1;
            else if (*p == '0') pad = '0';
            ++p;
        }
        while (*p >= '0' && *p <= '9') {
            width = width * 10 + (*p - '0');
            ++p;
        }
        if (*p == '.') {
            ++p;
            prec = 0;
            while (*p >= '0' && *p <= '9') {
                prec = prec * 10 + (*p - '0');
                ++p;
            }
        }
        if (*p == 'l') {
            lmod = 1;
            ++p;
            if (*p == 'l') { lmod = 2; ++p; }
        } else if (*p == 'z') {
            lmod = 1;
            ++p;
        }
        if (*p == 'd' || *p == 'i') {
            int64_t sv = (lmod >= 2) ? va_arg(ap, long long) :
                         (lmod == 1) ? (int64_t)va_arg(ap, long) : (int64_t)va_arg(ap, int);
            int neg = sv < 0;
            uint64_t uv = neg ? (uint64_t)(-(sv + 1)) + 1ull : (uint64_t)sv;
            fmt_uint(buf, cap, &pos, uv, 10u, 0, neg, plus, width, pad, left);
        } else if (*p == 'u') {
            uint64_t uv = (lmod >= 2) ? va_arg(ap, unsigned long long) :
                          (lmod == 1) ? (uint64_t)va_arg(ap, unsigned long) : (uint64_t)va_arg(ap, unsigned int);
            fmt_uint(buf, cap, &pos, uv, 10u, 0, 0, plus, width, pad, left);
        } else if (*p == 'x' || *p == 'X') {
            uint64_t uv = (lmod >= 2) ? va_arg(ap, unsigned long long) :
                          (lmod == 1) ? (uint64_t)va_arg(ap, unsigned long) : (uint64_t)va_arg(ap, unsigned int);
            fmt_uint(buf, cap, &pos, uv, 16u, (*p == 'X'), 0, 0, width, pad, left);
        } else if (*p == 'c') {
            char ch = (char)va_arg(ap, int);
            fmt_out_ch(buf, cap, &pos, ch);
        } else if (*p == 's') {
            const char *s = va_arg(ap, const char *);
            if (!s) s = "";
            size_t slen = ft8_rt_strlen(s);
            if (prec >= 0 && (size_t)prec < slen)
                slen = (size_t)prec;
            int pad_cnt = (width > (int)slen) ? (width - (int)slen) : 0;
            if (!left) {
                for (int i = 0; i < pad_cnt; ++i)
                    fmt_out_ch(buf, cap, &pos, ' ');
            }
            for (size_t i = 0u; i < slen; ++i)
                fmt_out_ch(buf, cap, &pos, s[i]);
            if (left) {
                for (int i = 0; i < pad_cnt; ++i)
                    fmt_out_ch(buf, cap, &pos, ' ');
            }
        } else if (!*p) {
            break;
        }
    }
    if (buf && cap > 0u) {
        size_t end = (pos < cap - 1u) ? pos : (cap - 1u);
        buf[end] = '\0';
    }
    va_end(ap);
    return (int)pos;
}

/* ============================================================================
 * Memory Pool & Timing / Radio / Beep Wrappers
 * ============================================================================ */

void *ft8_mem_alloc_fast(size_t bytes, size_t align)
{
    if (!S) return NULL;
    void *p = NULL;
    if (S->has_fast_pool)
        p = ft8_tlsf_alloc(&S->fast_pool, bytes, align);
    if (!p)
        p = ft8_tlsf_alloc(&S->bulk_pool, bytes, align);
    return p;
}

void *ft8_mem_alloc_bulk(size_t bytes, size_t align)
{
    if (!S) return NULL;
    void *p = ft8_tlsf_alloc(&S->bulk_pool, bytes, align);
    if (!p && S->has_fast_pool)
        p = ft8_tlsf_alloc(&S->fast_pool, bytes, align);
    return p;
}

static int ptr_in_pool(const struct ft8_tlsf_pool *pool, const void *ptr)
{
    uintptr_t a = (uintptr_t)ptr;
    for (uint32_t i = 0u; i < pool->region_count; ++i) {
        if (a >= pool->regions[i].start && a < pool->regions[i].end)
            return 1;
    }
    return 0;
}

void ft8_mem_free(void *ptr)
{
    if (!S || !ptr)
        return;
    if (S->has_fast_pool && ptr_in_pool(&S->fast_pool, ptr))
        ft8_tlsf_free(&S->fast_pool, ptr);
    else if (ptr_in_pool(&S->bulk_pool, ptr))
        ft8_tlsf_free(&S->bulk_pool, ptr);
}

uint32_t ft8_app_now_ms(void)
{
    if (!K) return 0u;
    if (K->utc.version > 0u && K->utc.now_ms)
        return K->utc.now_ms();
    if (K->time.uptime_ticks)
        return K->time.uptime_ticks() * 10u;
    return 0u;
}

uint32_t ft8_app_now_us(void)
{
    if (!K) return 0u;
    if (K->utc.version > 0u && K->utc.now_us)
        return K->utc.now_us();
    return ft8_app_now_ms() * 1000u;
}

static uint8_t bcd_to_u8(uint8_t b)
{
    return (uint8_t)(((b >> 4) & 0x0Fu) * 10u + (b & 0x0Fu));
}

static uint64_t days_from_civil(int y, unsigned m, unsigned d)
{
    y -= (m <= 2u) ? 1 : 0;
    int era = (y >= 0 ? y : y - 399) / 400;
    unsigned yoe = (unsigned)(y - era * 400);
    unsigned doy = (153u * (m + (m > 2u ? -3u : 9u)) + 2u) / 5u + d - 1u;
    unsigned doe = yoe * 365u + yoe / 4u - yoe / 100u + doy;
    int64_t days = (int64_t)era * 146097ll + (int64_t)doe - 719468ll;
    return (days > 0) ? (uint64_t)days : 0ull;
}

void ft8_utc_us_to_datetime(uint64_t utc_us, struct ft8_datetime *out)
{
    if (!out) return;
    ft8_rt_memset(out, 0, sizeof(*out));
    uint32_t rem_us = 0u;
    uint64_t total_sec = u64_divmod_u32(utc_us, 1000000u, &rem_us);
    uint32_t sod = 0u;
    uint64_t days = u64_divmod_u32(total_sec, 86400u, &sod);

    out->ms   = (uint16_t)(rem_us / 1000u);
    out->hour = (uint8_t)(sod / 3600u);
    out->min  = (uint8_t)((sod % 3600u) / 60u);
    out->sec  = (uint8_t)(sod % 60u);

    /* Civil date from Unix days (Howard Hinnant algorithm) */
    int64_t z = (int64_t)days + 719468ll;
    int64_t era = (z >= 0 ? z : z - 146096ll) / 146097ll;
    uint32_t doe = (uint32_t)(z - era * 146097ll);
    uint32_t yoe = (doe - doe / 1460u + doe / 36524u - doe / 146096u) / 365u;
    int64_t y = (int64_t)yoe + era * 400ll;
    uint32_t doy = doe - (365u * yoe + yoe / 4u - yoe / 100u);
    uint32_t mp = (5u * doy + 2u) / 153u;
    uint32_t d = doy - (153u * mp + 2u) / 5u + 1u;
    uint32_t m = mp + (mp < 10u ? 3u : (uint32_t)-9);
    y += (m <= 2u) ? 1 : 0;

    out->year  = (uint16_t)y;
    out->month = (uint8_t)m;
    out->day   = (uint8_t)d;
}

int ft8_app_get_utc_sync(fsx_v3_time_sync_t *out)
{
    if (!out) return -1;
    ft8_rt_memset(out, 0, sizeof(*out));
    if (!K) return -1;
    if (S && S->has_utc && K->utc.get_utc_sync) {
        if (K->utc.get_utc_sync(out) == FSX_V3_OK && out->utc_us > 0ull)
            return 0;
    }
    if (K->time.rtc_bcd) {
        uint8_t bcd[7];
        ft8_rt_memset(bcd, 0, sizeof(bcd));
        if (K->time.rtc_bcd(bcd) != 0u) {
            unsigned yr = 2000u + (unsigned)bcd_to_u8(bcd[0]);
            unsigned mo = (unsigned)bcd_to_u8(bcd[1]);
            unsigned dy = (unsigned)bcd_to_u8(bcd[2]);
            unsigned hh = (unsigned)bcd_to_u8(bcd[4]);
            unsigned mm = (unsigned)bcd_to_u8(bcd[5]);
            unsigned ss = (unsigned)bcd_to_u8(bcd[6]);
            if (mo >= 1u && mo <= 12u && dy >= 1u && dy <= 31u && hh < 24u && mm < 60u && ss < 60u) {
                uint64_t days = days_from_civil((int)yr, mo, dy);
                uint64_t secs = days * 86400ull + (uint64_t)hh * 3600ull + (uint64_t)mm * 60ull + (uint64_t)ss;
                out->utc_us = secs * 1000000ull + (uint64_t)(ft8_app_now_ms() % 1000u) * 1000ull;
                out->mono_us = ft8_app_now_us();
                return 0;
            }
        }
    }
    return -1;
}

void ft8_app_get_utc_adjusted(struct ft8_datetime *out, int tz_min)
{
    fsx_v3_time_sync_t ts;
    ft8_rt_memset(&ts, 0, sizeof(ts));
    (void)ft8_app_get_utc_sync(&ts);
    int64_t adj = (int64_t)tz_min * 60000000ll;
    uint64_t u = (adj < 0 && ts.utc_us < (uint64_t)(-adj)) ? 0ull : (uint64_t)((int64_t)ts.utc_us + adj);
    ft8_utc_us_to_datetime(u, out);
}

void ft8_app_beep(uint32_t type)
{
    if (!K || !K->input.beep)
        return;
    if (S && type == FSX_V3_BEEP_CLICK) {
        uint32_t now = ft8_app_now_ms();
        if ((uint32_t)(now - S->last_beep_ms) < 40u)
            return;
        S->last_beep_ms = now;
    }
    (void)K->input.beep(type);
}

static void mark_dirty_if_radio_changed(const fsx_v3_radio_state_ex_t *prev,
                                        const fsx_v3_radio_state_ex_t *cur)
{
    if (!S) return;
    int ds = (int)cur->s_meter_raw - (int)prev->s_meter_raw;
    if (ds < 0) ds = -ds;
    int dp = (int)cur->po_meter_raw - (int)prev->po_meter_raw;
    if (dp < 0) dp = -dp;
    if (cur->vfo_a_hz != prev->vfo_a_hz ||
        cur->vfo_b_hz != prev->vfo_b_hz ||
        cur->active_vfo != prev->active_vfo ||
        cur->mode != prev->mode ||
        cur->filter_hz != prev->filter_hz ||
        cur->is_tx != prev->is_tx ||
        cur->tx_power_deciwatts != prev->tx_power_deciwatts ||
        cur->split_enabled != prev->split_enabled ||
        cur->po_meter_valid != prev->po_meter_valid ||
        cur->gps_valid != prev->gps_valid ||
        ds >= 2 || dp >= 2) {
        S->ui_dirty = 1u;
    }
}

void ft8_app_refresh_radio(void)
{
    if (!K || !S) return;
    fsx_v3_radio_state_ex_t prev = S->radio;
    uint8_t was_valid = S->radio_valid;
    if (K->radio.version > 0u && K->radio.get_state_ex) {
        fsx_v3_radio_state_ex_t st;
        if (K->radio.get_state_ex(&st) == FSX_V3_OK) {
            S->radio = st;
            S->radio_valid = 1u;
            if (!was_valid) S->ui_dirty = 1u;
            else mark_dirty_if_radio_changed(&prev, &S->radio);
            return;
        }
    }
    if (K->radio.version > 0u && K->radio.snapshot) {
        fsx_v3_radio_state_t sn;
        ft8_rt_memset(&sn, 0, sizeof(sn));
        if (K->radio.snapshot(&sn) != 0u && sn.valid) {
            S->radio.vfo_a_hz = sn.main_freq_hz;
            S->radio.vfo_b_hz = sn.sub_freq_hz;
            S->radio.active_vfo = (uint8_t)(sn.active_vfo & 1u);
            S->radio.is_tx = sn.tx_active ? 1u : 0u;
            S->radio.s_meter_raw = sn.main_s_raw;
            S->radio.s_dbm = (int16_t)(-127 + (int)(sn.main_s_raw / 2u));
            S->radio_valid = 1u;
            if (!was_valid) S->ui_dirty = 1u;
            else mark_dirty_if_radio_changed(&prev, &S->radio);
        }
    }
}

int ft8_app_radio_set_freq(uint8_t vfo, uint64_t hz)
{
    if (!K || !S || !S->has_radio_ctrl || !K->radio.set_freq_hz) {
        ft8_app_toast_str(FT8_STR_TOAST_NO_LINK, 1200u);
        return -1;
    }
    if (K->radio.set_freq_hz(vfo, hz) != FSX_V3_OK)
        return -1;
    if ((vfo & 1u) == 0u) S->radio.vfo_a_hz = hz;
    else S->radio.vfo_b_hz = hz;
    return 0;
}

int ft8_app_radio_set_mode(uint8_t vfo, uint8_t mode)
{
    if (!K || !S || !S->has_radio_ctrl || !K->radio.set_mode)
        return -1;
    if (K->radio.set_mode(vfo, mode) != FSX_V3_OK)
        return -1;
    S->radio.mode = mode;
    return 0;
}

int ft8_app_radio_set_filter(uint16_t hz)
{
    if (!K || !S || !S->has_radio_ctrl || !K->radio.set_filter_hz)
        return -1;
    if (K->radio.set_filter_hz(hz) != FSX_V3_OK)
        return -1;
    S->radio.filter_hz = hz;
#ifdef FT8_SIM_TEST
    g_sim_filter_hz = hz;
#endif
    return 0;
}

int ft8_app_radio_set_tx_power_dw(uint16_t dw)
{
    if (!K || !S || !S->has_radio_ctrl || !K->radio.set_tx_power_dw) {
        ft8_app_toast_str(FT8_STR_TOAST_NO_LINK, 1200u);
        return -1;
    }
    if (K->radio.set_tx_power_dw(dw) != FSX_V3_OK)
        return -1;
    S->radio.tx_power_deciwatts = dw;
    return 0;
}

int ft8_app_radio_set_split(int enabled, uint64_t tx_vfo_hz)
{
    if (!K || !S || !S->has_radio_ctrl || !K->radio.set_split_hz)
        return -1;
    if (K->radio.set_split_hz(enabled ? 1 : 0, tx_vfo_hz) != FSX_V3_OK)
        return -1;
    S->radio.split_enabled = enabled ? 1u : 0u;
    if (enabled)
        S->radio.tx_vfo_hz = tx_vfo_hz;
    return 0;
}

/* ============================================================================
 * Configuration, Band, Message & Slot Helpers
 * ============================================================================ */

static char *put_str(char *p, const char *s)
{
    while (*s) *p++ = *s++;
    *p = '\0';
    return p;
}

static void init_default_cfg(struct ft8_config *c)
{
    ft8_rt_memset(c, 0, sizeof(*c));
    c->magic = FT8_APP_MAGIC;
    c->tx_offset_hz = FT8_TX_DEFAULT_HZ;
    c->auto_qso = 1u;
    c->retries = 5u;
    c->cq_rounds = 4;
    c->end_with_rr73 = 1u;
    c->deep_decode = 1u; /* Enabled by default for FT8, FT4, and JS8 */
    c->full_target_mode = 0u;
    c->full_chase_rr73 = 1u;
    c->full_auto_cq = 1u;
    ft8_rt_strlcpy(c->my_call, "N0CALL", sizeof(c->my_call));
    ft8_rt_strlcpy(c->my_grid, "PM01", sizeof(c->my_grid));
    ft8_rt_strlcpy(c->free_text, "73 GL", sizeof(c->free_text));
}

void ft8_app_toast(const char *msg, uint32_t duration_ms)
{
    if (!K || !S || !msg)
        return;
    ft8_rt_strlcpy(S->toast_msg, msg, sizeof(S->toast_msg));
    S->toast_until_ms = ft8_app_now_ms() + duration_ms;
    S->ui_dirty = 1u;
    S->ui_urgent = 1u;
}

void ft8_app_toast_str(uint32_t str_id, uint32_t duration_ms)
{
    if (!S) return;
    ft8_app_toast(ft8_str(S->lang, str_id), duration_ms);
}

void ft8_app_get_band_def(unsigned idx, uint64_t *out_hz, const char **out_label)
{
    if (idx >= 10u) idx = 4u;
    const struct ft8_band_def *band = &BANDS[S->mode][idx];
    if (out_hz) *out_hz = band->hz;
    if (out_label) *out_label = band->label;
}

void ft8_app_band_label(uint64_t hz, char *out, size_t cap)
{
    for (unsigned i = 0u; i < 10u; ++i) {
        const struct ft8_band_def *band = &BANDS[S->mode][i];
        if (band->hz && hz >= band->hz - 5000ull && hz <= band->hz + 5000ull) {
            ft8_rt_strlcpy(out, band->label, cap);
            return;
        }
    }
    uint32_t khz = (uint32_t)u64_divmod_u32(hz, 1000u, NULL);
    ft8_rt_snprintf(out, cap, "%u.%03u", (unsigned)(khz / 1000u), (unsigned)(khz % 1000u));
}

static void format_signed_rst(int8_t snr, char *out, size_t cap)
{
    char buf[8];
    char *p = buf;
    *p++ = (snr >= 0) ? '+' : '-';
    int a = (snr < 0) ? -snr : snr;
    *p++ = (char)('0' + (a / 10) % 10);
    *p++ = (char)('0' + a % 10);
    *p = '\0';
    ft8_rt_strlcpy(out, buf, cap);
}

int ft8_app_build_std_msg(unsigned idx, char *out, size_t cap)
{
    const char *dx = S->dx_call[0] ? S->dx_call : "CQ";
    const char *my = S->cfg.my_call[0] ? S->cfg.my_call : "N0CALL";
    const char *gr = S->cfg.my_grid[0] ? S->cfg.my_grid : "PM01";
    char buf[FT8_MESSAGE_CHARS];
    char *p = buf;
    if (idx == FT8_TX_CQ) {
        p = put_str(p, "CQ "); p = put_str(p, my); *p++ = ' '; put_str(p, gr);
    } else if (idx == FT8_TX_FREE) {
        ft8_rt_strlcpy(out, S->mode == MODE_JS8 ? S->js8_text : S->cfg.free_text, cap);
        return 0;
    } else {
        p = put_str(p, dx); *p++ = ' '; p = put_str(p, my); *p++ = ' ';
        if (idx == FT8_TX_1) {
            put_str(p, gr);
        } else if (idx == FT8_TX_2) {
            char rbuf[8];
            format_signed_rst((int8_t)(S->tx_report - FT8_REPORT_BIAS), rbuf, sizeof(rbuf));
            put_str(p, rbuf);
        } else if (idx == FT8_TX_3) {
            char rbuf[8];
            format_signed_rst((int8_t)(S->tx_report - FT8_REPORT_BIAS), rbuf, sizeof(rbuf));
            *p++ = 'R';
            put_str(p, rbuf);
        } else if (idx == FT8_TX_4) {
            put_str(p, S->cfg.end_with_rr73 ? "RR73" : "RRR");
        } else {
            put_str(p, "73");
        }
    }
    ft8_rt_strlcpy(out, buf, cap);
    return 0;
}

static void stamp_col_slot_start(uint64_t slot);

static void ft8_resync_slot_after_clock_change(void)
{
    fsx_v3_time_sync_t ts;
    ft8_rt_memset(&ts, 0, sizeof(ts));
    (void)ft8_app_get_utc_sync(&ts);
    uint64_t now_ms = u64_divmod_u32(ts.utc_us, 1000u, NULL);
    uint32_t period = ft8_modes[S->mode].period_ms;
    uint32_t elapsed = 0u;
    S->last_slot = u64_divmod_u32(now_ms, period, &elapsed);
    S->slot_elapsed_ms = (uint16_t)elapsed;
    uint32_t sec_mod = 0u;
    (void)u64_divmod_u32(u64_divmod_u32(now_ms, 1000u, NULL), 60u, &sec_mod);
    S->rtc_prev_sec = (int)sec_mod;
    S->slot_parity = (uint8_t)(S->last_slot & 1u);
    S->slot_sealed = 0u;
    ft8_dsp_begin_slot(S->dsp, ft8_loc_parse(S->cfg.my_grid), (enum ft8_mode)S->mode);
    stamp_col_slot_start(S->last_slot);
}

static void ft8_align_cancel(int show_toast)
{
    __atomic_store_n(&S->align_active, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&S->align_edge_ready, 0u, __ATOMIC_RELEASE);
    S->align_cand_active = 0u;
    if (S->align_state == ALIGN_WAIT) {
        S->align_state = ALIGN_IDLE;
        if (show_toast)
            ft8_app_toast_str(FT8_STR_TOAST_ALIGN_CANCEL, 1200u);
        S->ui_dirty = 1u;
    }
}

void ft8_app_align_toggle(void)
{
    if (S->align_state == ALIGN_WAIT) {
        ft8_align_cancel(1);
        return;
    }
    S->align_win_energy = 0ull;
    S->align_win_samples = 0u;
    S->align_win_count = 0u;
    S->align_prev_pwr = 0u;
    S->align_older_pwr = 0u;
    S->align_cand_active = 0u;
    S->align_cand_rising = 0u;
    S->align_last_rem_s = -1;
    __atomic_store_n(&S->align_edge_ready, 0u, __ATOMIC_RELEASE);
    S->align_start_ms = ft8_app_now_ms();
    S->align_state = ALIGN_WAIT;
    __atomic_store_n(&S->align_active, 1u, __ATOMIC_RELEASE);
    ft8_app_toast_str(FT8_STR_TOAST_ALIGN_LISTEN, 1400u);
    S->ui_dirty = 1u;
}

static void ft8_align_feed_pcm(const int16_t *pcm, size_t samples)
{
    const struct ft8_mode_spec *mode = &ft8_modes[S->mode];
    for (size_t i = 0u; i < samples; ++i) {
        int32_t s = pcm[i];
        S->align_win_energy += (uint64_t)(s * s);
        S->align_win_samples++;
        if (S->align_win_samples < FT8_ALIGN_WIN_SAMPLES)
            continue;

        uint32_t power = (uint32_t)u64_divmod_u32(S->align_win_energy, FT8_ALIGN_WIN_SAMPLES, NULL);
        S->align_win_energy = 0ull;
        S->align_win_samples = 0u;

        fsx_v3_time_sync_t ts;
        ft8_rt_memset(&ts, 0, sizeof(ts));
        (void)ft8_app_get_utc_sync(&ts);
        uint64_t event_utc_us = (ts.utc_us >= 50000ull) ? (ts.utc_us - 50000ull) : 0ull;

        if (S->align_cand_active) {
            int held = S->align_cand_rising
                     ? ((power / 2u) > S->align_cand_bg)
                     : (power < (S->align_cand_bg / 2u));
            S->align_cand_active = 0u;
            if (held) {
                S->align_edge_boundary_utc_us = S->align_cand_boundary_utc_us;
                __atomic_store_n(&S->align_edge_ready, 1u, __ATOMIC_RELEASE);
                __atomic_store_n(&S->align_active, 0u, __ATOMIC_RELEASE);
                S->align_older_pwr = S->align_prev_pwr;
                S->align_prev_pwr = power;
                S->align_win_count++;
                return;
            }
        }

        uint32_t prev = S->align_prev_pwr;
        uint32_t older = S->align_older_pwr;
        uint32_t bg = prev ? prev : 1u;
        uint32_t sustained = (prev < older) ? prev : older;
        if (S->align_win_count >= 1u && power >= (FT8_ALIGN_MIN_PWR * 4u) && (power / 4u) > bg) {
            S->align_cand_active = 1u;
            S->align_cand_rising = 1u;
            S->align_cand_bg = bg;
            uint64_t lead_us = (uint64_t)mode->signal_ms * 1000ull;
            S->align_cand_boundary_utc_us = event_utc_us >= lead_us ? event_utc_us - lead_us : 0ull;
        } else if (S->align_win_count >= 2u && sustained >= (FT8_ALIGN_MIN_PWR * 4u) &&
                   (sustained / 4u) > (power ? power : 1u)) {
            S->align_cand_active = 1u;
            S->align_cand_rising = 0u;
            S->align_cand_bg = sustained;
            unsigned signal_end = mode->signal_ms + mode->symbols * mode->symbol_samples / 8u;
            S->align_cand_boundary_utc_us = event_utc_us + (uint64_t)(mode->period_ms - signal_end) * 1000ull;
        }

        S->align_older_pwr = S->align_prev_pwr;
        S->align_prev_pwr = power;
        S->align_win_count++;
    }
}

void ft8_app_save_cfg(int show_toast)
{
    if (!S) return;
    if (show_toast) {
        int rc = ft8_cfg_save(&S->cfg);
        if (rc == 0)
            S->cfg_dirty = 0u;
        ft8_app_toast_str(rc == 0 ? FT8_STR_TOAST_CFG_SAVED : FT8_STR_TOAST_CFG_ERR, 1200u);
    } else {
        /* Debounce auto-saves: coalesce rapid stepper taps and flush during idle non-TX window. */
        S->cfg_dirty = 1u;
        S->cfg_dirty_since_ms = ft8_app_now_ms();
    }
}

void ft8_app_adjust_utc_ms(int32_t delta_ms)
{
    if (!K || !S) return;
    if (S->has_utc && K->utc.adjust_utc_ms)
        (void)K->utc.adjust_utc_ms(delta_ms);
    int32_t new_off = (int32_t)S->cfg.time_offset_ms + delta_ms;
    while (new_off > 7500) new_off -= FT8_PERIOD_MS;
    while (new_off < -7500) new_off += FT8_PERIOD_MS;
    S->cfg.time_offset_ms = (int16_t)new_off;
    S->cfg.offset_configured = 1u;
    ft8_resync_slot_after_clock_change();
    S->ui_dirty = 1u;
}

void ft8_app_apply_avg_dt(void)
{
    ft8_align_cancel(0);
    if (!S->has_avg_dt) {
        ft8_app_toast_str(FT8_STR_TOAST_NO_AVG_DT, 1200u);
        return;
    }
    ft8_app_adjust_utc_ms((int32_t)(-S->avg_dt_ms));
    ft8_app_toast_str(FT8_STR_TOAST_UTC_APPLIED, 1200u);
}

void ft8_app_apply_offset_delta(int32_t new_offset_ms)
{
    if (new_offset_ms > 7500) new_offset_ms = 7500;
    if (new_offset_ms < -7500) new_offset_ms = -7500;
    ft8_align_cancel(0);
    int32_t delta = new_offset_ms - (int32_t)S->cfg.time_offset_ms;
    if (S->has_utc && K->utc.adjust_utc_ms)
        (void)K->utc.adjust_utc_ms(delta);
    S->cfg.time_offset_ms = (int16_t)new_offset_ms;
    S->cfg.offset_configured = 1u;
    ft8_resync_slot_after_clock_change();
    S->ui_dirty = 1u;
}

void ft8_app_reset_offset(void)
{
    ft8_align_cancel(0);
    if (S->has_utc && K->utc.adjust_utc_ms && S->cfg.time_offset_ms != 0)
        (void)K->utc.adjust_utc_ms((int32_t)(-S->cfg.time_offset_ms));
    S->cfg.time_offset_ms = 0;
    S->cfg.offset_configured = 1u;
    ft8_resync_slot_after_clock_change();
    S->ui_dirty = 1u;
}

void ft8_app_reset_defaults(void)
{
    int32_t old_off = (int32_t)S->cfg.time_offset_ms;
    ft8_align_cancel(0);
    if (old_off != 0 && S->has_utc && K->utc.adjust_utc_ms)
        (void)K->utc.adjust_utc_ms(-old_off);
    init_default_cfg(&S->cfg);
    S->deep_decode = S->cfg.deep_decode;
    ft8_resync_slot_after_clock_change();
    ft8_app_toast_str(FT8_STR_TOAST_DEF_RESTORED, 1200u);
    S->ui_dirty = 1u;
}

static int band_popup_item_valid(unsigned idx)
{
    if (idx < 10u)
        return BANDS[S->mode][idx].hz != 0ull;
    return (idx == 10u || idx == 11u);
}

void ft8_app_band_popup_open_toggle(void)
{
    if (!K || !S) return;
    if (S->band_popup_open) {
        S->band_popup_open = 0u;
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
        return;
    }
    if (__atomic_load_n(&S->tx_phase, __ATOMIC_ACQUIRE) != FT8_TX_IDLE) {
        ft8_app_toast_str(FT8_STR_TOAST_HALT_FOR_BAND, 1200u);
        return;
    }
    S->popup_id = FT8_POPUP_NONE;
    S->log_detail_open = 0u;
    S->js8_detail[0] = '\0';
    ft8_app_refresh_radio();
    uint64_t cur_hz = ft8_radio_active_hz(&S->radio);
    uint8_t sel = 11u;
    for (unsigned i = 0u; i < 10u; ++i) {
        uint64_t bhz = BANDS[S->mode][i].hz;
        if (!bhz) continue;
        if (sel == 11u) sel = (uint8_t)i;
        if (cur_hz >= bhz - 5000ull && cur_hz <= bhz + 5000ull) {
            sel = (uint8_t)i;
            break;
        }
    }
    S->band_popup_sel = sel;
    S->band_popup_open = 1u;
    ft8_app_beep(FSX_V3_BEEP_CLICK);
    S->ui_dirty = 1u;
}

static void band_popup_step(int delta)
{
    if (!K || !S || !delta) return;
    int dir = (delta > 0) ? 1 : -1;
    int steps = (delta > 0) ? delta : -delta;
    if (steps > 12) steps = 12;
    int cur = (int)S->band_popup_sel;
    for (int s = 0; s < steps; ++s) {
        for (int tries = 0; tries < 12; ++tries) {
            cur = (cur + dir + 12) % 12;
            if (band_popup_item_valid((unsigned)cur))
                break;
        }
    }
    S->band_popup_sel = (uint8_t)cur;
    ft8_app_beep(FSX_V3_BEEP_CLICK);
    S->ui_dirty = 1u;
}

void ft8_app_select_band(unsigned idx)
{
    if (idx >= 10u || !BANDS[S->mode][idx].hz)
        return;
    if (__atomic_load_n(&S->tx_phase, __ATOMIC_ACQUIRE) != FT8_TX_IDLE || S->radio.is_tx) {
        ft8_app_toast_str(FT8_STR_TOAST_HALT_FOR_BAND, 1400u);
        return;
    }
    uint8_t vfo = ft8_radio_active_vfo(&S->radio);
    if (ft8_app_radio_set_freq(vfo, BANDS[S->mode][idx].hz) == 0) {
        (void)ft8_app_radio_set_mode(vfo, FSX_V3_MODE_DATA_U);
        (void)ft8_app_radio_set_filter(3000u);
        /* Clear stale band auto-QSO/Full-Auto queue & reset slot PCM so old-band peers never TX. */
        S->full_enabled = 0u;
        S->auto_state = AUTO_OFF;
        S->auto_tries = 0u;
        S->auto_final_tx = 0u;
        S->auto_log_on_done = 0u;
        S->full_count = 0u;
        S->pending_call[0] = '\0';
        S->pending_grid[0] = '\0';
        if (S->dsp)
            ft8_dsp_begin_slot(S->dsp, ft8_loc_parse(S->cfg.my_grid), (enum ft8_mode)S->mode);
        ft8_app_refresh_row_flags();
    }
    S->band_popup_open = 0u;
    S->ui_dirty = 1u;
}

void ft8_app_band_popup_activate(unsigned idx)
{
    if (!K || !S) return;
    if (idx < 10u) {
        if (!BANDS[S->mode][idx].hz) return;
        ft8_app_select_band(idx);
        ft8_app_beep(FSX_V3_BEEP_CONFIRM);
    } else if (idx == 10u) {
        if (__atomic_load_n(&S->tx_phase, __ATOMIC_ACQUIRE) != FT8_TX_IDLE || S->radio.is_tx) {
            ft8_app_toast_str(FT8_STR_TOAST_HALT_FOR_BAND, 1200u);
        } else if (S->has_radio_ctrl) {
            uint8_t vfo = ft8_radio_active_vfo(&S->radio);
            (void)ft8_app_radio_set_mode(vfo, FSX_V3_MODE_DATA_U);
            (void)ft8_app_radio_set_filter(3000u);
            ft8_app_toast_str(FT8_STR_TOAST_DATAU_SET, 1100u);
        } else {
            ft8_app_toast_str(FT8_STR_TOAST_NO_LINK, 1200u);
        }
        S->band_popup_open = 0u;
        ft8_app_beep(FSX_V3_BEEP_CONFIRM);
        S->ui_dirty = 1u;
    } else {
        S->band_popup_open = 0u;
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
    }
}

void ft8_app_toggle_tx_slot(void)
{
    S->cfg.tx_slot ^= 1u;
    S->ui_dirty = 1u;
}

unsigned ft8_app_tx_offset_hz(void)
{
    if (S->mode == MODE_JS8 && S->tx_phase != FT8_TX_IDLE)
        return S->js8_tx_offset_hz;
    return S->cfg.tx_offset_hz;
}

void ft8_app_toggle_view_mode(void)
{
    S->cfg.view_mode ^= 1u;
    S->focus_row = -1;
    S->ui_dirty = 1u;
}

/* ============================================================================
 * Controlled V3.0.1 Audio TX 8-State Machine & Fake-It Split
 * ============================================================================ */

#if defined(FT8_TX_DIAG_LOG) && !defined(FT8_SIM_TEST)
#define FT8_TX_DIAG_REG8(addr)  (*(const volatile uint8_t *)(uintptr_t)(addr))
#define FT8_TX_DIAG_REG16(addr) (*(const volatile uint16_t *)(uintptr_t)(addr))
#define FT8_TX_DIAG_REG32(addr) (*(const volatile uint32_t *)(uintptr_t)(addr))
#define FT8_TX_DIAG_MAGIC       0x31545846u /* "FXT1" */
#define FT8_TX_DIAG_SCAN_START  0x606C0000u
#define FT8_TX_DIAG_SCAN_END    0x606D8000u
#define FT8_TX_DIAG_ZH_HINT     0x606CBF5Cu
#define FT8_TX_DIAG_FAT_MOUNT   0x607C0078u /* FAT_MOUNT_FLAGS */
#define FT8_TX_DIAG_LOG_PATH    "I:\\FTX-1\\TXDBG.TXT"

typedef struct { uint32_t lo; uint32_t hi; } ft8_tx_diag_u64_w_t;

/* Exact mirror of resident fsx_tx_rt_t in impl/fsx_tx.c (verified by _Static_assert). */
typedef struct {
    fsx_tx_shared_t s;
    uint32_t magic;
    uint8_t  link_active_mode;
    uint8_t  mode_report;
    uint8_t  rf_status;
    uint8_t  tx_status_token;
    uint8_t  tx_started_by_us;
    uint8_t  link_pumping;
    uint8_t  utc_anchored;
    uint8_t  utc_last_bcd_sec;
    uint8_t  utc_source;
    uint8_t  utc_locked;
    uint8_t  last_tz_idx;
    uint8_t  po_meter_native;

    uint16_t tx_hang_ms;
    uint16_t tx_swr_limit;
    uint16_t tx_ptt_lead_ms;
    uint8_t  ui_tid;
    uint8_t  uart_busy_tracking;
    volatile uint8_t dimmer_wake_needed;
    uint8_t  pad1[3];

    uint32_t uart_busy_since_ms;
    uint32_t last_dimmer_wake_ms;

    uint32_t prev_us;
    uint32_t us_rem;
    uint32_t ms_now;

    uint32_t tx_lease_ms;
    uint32_t tx_lease_until_ms;
    uint32_t tx_key_req_ms;
    uint32_t tx_stop_start_ms;
    uint32_t tx_stop_retry_ms;
    uint32_t tx_hang_until_ms;
    uint32_t tx_cooldown_until_ms;
    uint32_t tx_high_swr_ms;
    uint32_t tx_status_ms;
    uint32_t last_hb_ms;
    uint32_t last_rtc_ms;
    uint32_t po_meter_ms;
    ft8_tx_diag_u64_w_t tx_target_utc_w;

    volatile uint32_t utc_seq;
    ft8_tx_diag_u64_w_t utc_base_w;
    uint32_t utc_anchor_mono_us;
    ft8_tx_diag_u64_w_t utc_offset_w;

    uint32_t tx_dma_state;
    const fsx_tx_frame_t *tx_borrowed;

    uint32_t cat_cw_seq_mask;
    volatile uint8_t cat_busy;
    uint8_t  cat_next_seq;
    volatile uint8_t cat_wait_active;
    uint8_t  cat_wait_seq;
    volatile uint8_t cat_resp_done;
    uint8_t  cat_resp_err;
    uint8_t  cat_resp_len;
    uint8_t  cat_pad;
    char     cat_resp_buf[FSX_CAT_MAX_RESP + 4u];

    uint32_t link_p0_wr, link_p0_rd;
    uint32_t link_p1_wr, link_p1_rd;
    uint32_t link_p2_wr, link_p2_rd;
    uint8_t  link_p0[FSX_LINK_P0_CAP][FSX_LINK_BYTES];
    uint8_t  link_p1[FSX_LINK_P1_CAP][FSX_LINK_BYTES];
    uint8_t  link_p2[FSX_LINK_P2_CAP][FSX_LINK_BYTES];
} ft8_tx_rt_mirror_t;

_Static_assert(sizeof(fsx_tx_shared_t) == 0x80u, "fsx_tx_shared_t size");
_Static_assert(offsetof(fsx_tx_shared_t, sample_rate_hz) == 0x0Cu, "sample_rate_hz");
_Static_assert(offsetof(fsx_tx_shared_t, tx_underruns) == 0x18u, "tx_underruns");
_Static_assert(offsetof(fsx_tx_shared_t, tx_wr) == 0x34u, "tx_wr");
_Static_assert(offsetof(fsx_tx_shared_t, tx_rd) == 0x38u, "tx_rd");
_Static_assert(offsetof(fsx_tx_shared_t, swr_x100) == 0x50u, "swr_x100");
_Static_assert(offsetof(fsx_tx_shared_t, link_token) == 0x56u, "link_token");
_Static_assert(offsetof(fsx_tx_shared_t, tx_phase) == 0x57u, "tx_phase");
_Static_assert(offsetof(fsx_tx_shared_t, tx_lease_state) == 0x58u, "tx_lease_state");
_Static_assert(offsetof(fsx_tx_shared_t, tx_fault) == 0x59u, "tx_fault");
_Static_assert(offsetof(fsx_tx_shared_t, split_enabled) == 0x66u, "split_enabled");
_Static_assert(offsetof(fsx_tx_shared_t, swr_open) == 0x68u, "swr_open");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, magic) == 0x80u, "magic");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, link_active_mode) == 0x84u, "link_active_mode");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, mode_report) == 0x85u, "mode_report");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, rf_status) == 0x86u, "rf_status");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, tx_status_token) == 0x87u, "tx_status_token");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, tx_started_by_us) == 0x88u, "tx_started_by_us");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, link_pumping) == 0x89u, "link_pumping");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, ui_tid) == 0x96u, "ui_tid");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, ms_now) == 0xACu, "ms_now");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, tx_key_req_ms) == 0xB8u, "tx_key_req_ms");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, tx_status_ms) == 0xD0u, "tx_status_ms");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, last_hb_ms) == 0xD4u, "last_hb_ms");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, tx_dma_state) == 0x100u, "tx_dma_state");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, tx_borrowed) == 0x104u, "tx_borrowed");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, link_p0_wr) == 0x154u, "link_p0_wr");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, link_p0_rd) == 0x158u, "link_p0_rd");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, link_p1_wr) == 0x15Cu, "link_p1_wr");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, link_p1_rd) == 0x160u, "link_p1_rd");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, link_p2_wr) == 0x164u, "link_p2_wr");
_Static_assert(offsetof(ft8_tx_rt_mirror_t, link_p2_rd) == 0x168u, "link_p2_rd");
_Static_assert(sizeof(ft8_tx_rt_mirror_t) == 0x31Cu, "ft8_tx_rt_mirror_t size");
_Static_assert(_Alignof(ft8_tx_rt_mirror_t) == 4u, "ft8_tx_rt_mirror_t align");

static uint32_t g_tx_diag_polls = 0u;
static uint32_t g_tx_diag_last_poll_ms = 0u;
static char     g_tx_diag_line[512];

static int ft8_tx_diag_match_rt(uintptr_t addr)
{
    const volatile ft8_tx_rt_mirror_t *cand = (const volatile ft8_tx_rt_mirror_t *)addr;
    if (cand->magic != FT8_TX_DIAG_MAGIC)
        return 0;
    uint32_t sr = cand->s.sample_rate_hz;
    return (sr == 8000u || sr == 12000u || sr == 16000u) ? 1 : 0;
}

static const volatile ft8_tx_rt_mirror_t *ft8_tx_diag_locate_rt(void)
{
    static const volatile ft8_tx_rt_mirror_t *cached = NULL;
    if (cached && ft8_tx_diag_match_rt((uintptr_t)cached))
        return cached;
    if (ft8_tx_diag_match_rt((uintptr_t)FT8_TX_DIAG_ZH_HINT)) {
        cached = (const volatile ft8_tx_rt_mirror_t *)(uintptr_t)FT8_TX_DIAG_ZH_HINT;
        return cached;
    }
    const uintptr_t limit = (uintptr_t)FT8_TX_DIAG_SCAN_END - sizeof(ft8_tx_rt_mirror_t);
    for (uintptr_t addr = (uintptr_t)FT8_TX_DIAG_SCAN_START; addr <= limit; addr += 4u) {
        if (ft8_tx_diag_match_rt(addr)) {
            cached = (const volatile ft8_tx_rt_mirror_t *)addr;
            return cached;
        }
    }
    return NULL;
}

/* UI-thread-only single-line TX hardware diagnostic append to I:\FTX-1\TXDBG.TXT. */
static __attribute__((noinline)) void ft8_tx_diag_dump(const char *tag, int32_t extra_rc, uint32_t extra_u32)
{
    if (!K || !K->fs.open || !K->fs.write || !K->fs.close)
        return;
    if (K->fs.mounted && K->fs.mounted() == 0u)
        return;

    uint32_t now_ms = ft8_app_now_ms();
    const volatile ft8_tx_rt_mirror_t *rt = ft8_tx_diag_locate_rt();
    uint32_t rt_addr = (uint32_t)(uintptr_t)rt;
    uint32_t rt_now  = rt ? rt->ms_now : now_ms;

    uint32_t abusy =
        ((FT8_TX_DIAG_REG8(0x607C0091u) != 0u) ? (1u << 0) : 0u) |
        ((FT8_TX_DIAG_REG8(0x607C0092u) != 0u) ? (1u << 1) : 0u) |
        ((FT8_TX_DIAG_REG8(0x607C07C2u) != 0u) ? (1u << 2) : 0u) |
        ((FT8_TX_DIAG_REG8(0x607C07C3u) != 0u) ? (1u << 3) : 0u) |
        ((FT8_TX_DIAG_REG8(0x607C07C4u) != 0u) ? (1u << 4) : 0u);

    uint32_t cur_hz = S ? (uint32_t)ft8_radio_active_hz(&S->radio) : 0u;
    int n = ft8_rt_snprintf(
        g_tx_diag_line, sizeof(g_tx_diag_line),
        "%s rt=%08x now=%u kr=%u st=%u hb=%u rc=%d u32=%u "
        "ls=%u flt=%u ph=%u rf=%02x mr=%02x lt=%u tt=%u by=%u lm=%u lp=%u tid=%u/%u "
        "p0=%u/%u p1=%u/%u p2=%u/%u "
        "bd=%02x be=%02x bf=%02x c4=%02x d4=%x a1=%02x "
        "dma3=%x dmast=%u borr=%x txrw=%u/%u und=%u r4012=%04x abusy=%02x sdm=%x "
        "mode=%u avfo=%u hz=%u is_tx=%u swr=%u swrop=%u split=%u\n",
        tag ? tag : "?",
        (unsigned)rt_addr,
        (unsigned)rt_now,
        (unsigned)(rt ? rt->tx_key_req_ms : 0u),
        (unsigned)(rt ? rt->tx_status_ms : 0u),
        (unsigned)(rt ? rt->last_hb_ms : 0u),
        (int)extra_rc,
        (unsigned)extra_u32,
        (unsigned)(rt ? rt->s.tx_lease_state : 0u),
        (unsigned)(rt ? rt->s.tx_fault : 0u),
        (unsigned)(rt ? rt->s.tx_phase : 0u),
        (unsigned)(rt ? rt->rf_status : 0u),
        (unsigned)(rt ? rt->mode_report : 0u),
        (unsigned)(rt ? rt->s.link_token : 0u),
        (unsigned)(rt ? rt->tx_status_token : 0u),
        (unsigned)(rt ? rt->tx_started_by_us : 0u),
        (unsigned)(rt ? rt->link_active_mode : 0u),
        (unsigned)(rt ? rt->link_pumping : 0u),
        (unsigned)(rt ? rt->ui_tid : 0u),
        (unsigned)FT8_TX_DIAG_REG8(0x608BFE10u),
        (unsigned)(rt ? rt->link_p0_rd : 0u),
        (unsigned)(rt ? rt->link_p0_wr : 0u),
        (unsigned)(rt ? rt->link_p1_rd : 0u),
        (unsigned)(rt ? rt->link_p1_wr : 0u),
        (unsigned)(rt ? rt->link_p2_rd : 0u),
        (unsigned)(rt ? rt->link_p2_wr : 0u),
        (unsigned)FT8_TX_DIAG_REG8(0x607C02BDu),
        (unsigned)FT8_TX_DIAG_REG8(0x607C02BEu),
        (unsigned)FT8_TX_DIAG_REG8(0x607C02BFu),
        (unsigned)FT8_TX_DIAG_REG8(0x607C02C4u),
        (unsigned)FT8_TX_DIAG_REG32(0x607C02D4u),
        (unsigned)FT8_TX_DIAG_REG8(0x608AE2A1u),
        (unsigned)FT8_TX_DIAG_REG32(0xE82000E4u),
        (unsigned)(rt ? rt->tx_dma_state : 0u),
        (unsigned)(rt ? (uint32_t)(uintptr_t)rt->tx_borrowed : 0u),
        (unsigned)(rt ? rt->s.tx_rd : 0u),
        (unsigned)(rt ? rt->s.tx_wr : 0u),
        (unsigned)(rt ? rt->s.tx_underruns : 0u),
        (unsigned)FT8_TX_DIAG_REG16(0x607C4012u),
        (unsigned)abusy,
        (unsigned)FT8_TX_DIAG_REG32(FT8_TX_DIAG_FAT_MOUNT),
        (unsigned)(S ? S->radio.mode : 0u),
        (unsigned)(S ? ft8_radio_active_vfo(&S->radio) : 0u),
        (unsigned)cur_hz,
        (unsigned)(S ? S->radio.is_tx : 0u),
        (unsigned)(rt ? rt->s.swr_x100 : (S ? S->radio.swr_x100 : 0u)),
        (unsigned)(rt ? rt->s.swr_open : 0u),
        (unsigned)(rt ? rt->s.split_enabled : (S ? S->radio.split_enabled : 0u)));
    if (n <= 0)
        return;

    uint32_t len = ((size_t)n >= sizeof(g_tx_diag_line))
                   ? (uint32_t)(sizeof(g_tx_diag_line) - 1u)
                   : (uint32_t)n;
    fsx_v3_file_t f = K->fs.open(FT8_TX_DIAG_LOG_PATH, "a");
    if (f == 0u)
        return;
    uint32_t wr = 0u;
    (void)K->fs.write(f, g_tx_diag_line, len, &wr);
    (void)K->fs.close(f);
}
#endif

static void report_tx_fault_toast(void)
{
    int32_t reason = (K && K->tx.fault_reason) ? K->tx.fault_reason() : FSX_V3_TX_FAULT_NONE;
#if defined(FT8_TX_DIAG_LOG) && !defined(FT8_SIM_TEST)
    ft8_tx_diag_dump("FAULT", reason, (K && K->tx.state) ? (uint32_t)K->tx.state() : 0u);
#endif
    if (reason == FSX_V3_TX_FAULT_HIGH_SWR)
        ft8_app_toast_str(FT8_STR_TOAST_TX_FAULT_SWR, 1800u);
    else if (reason == FSX_V3_TX_FAULT_HEARTBEAT_TIMEOUT)
        ft8_app_toast_str(FT8_STR_TOAST_TX_FAULT_HB, 1800u);
    else if (reason == FSX_V3_TX_FAULT_MAIN_LOST_LOCK)
        ft8_app_toast_str(FT8_STR_TOAST_TX_FAULT_LOCK, 1800u);
    else if (reason != FSX_V3_TX_FAULT_NONE)
        ft8_app_toast_str(FT8_STR_TOAST_TX_FAULT, 1800u);
}

/* Poll hardware TX driver until FSX_V3_TX_IDLE (clearing any fault once lease returns to IDLE).
 * Returns 1 when confirmed FSX_V3_TX_IDLE, 0 if still draining/cooling down after max_wait_ms. */
static int tx_wait_or_clear_idle(uint32_t max_wait_ms)
{
    if (!S->has_audio_tx || !K->tx.state)
        return 1;
    uint32_t waited = 0u;
    for (;;) {
        int32_t tst = K->tx.state();
        if (tst == FSX_V3_TX_IDLE)
            return 1;
        if (tst == FSX_V3_TX_FAULT) {
            if (!S->tx_fault_reported) {
                report_tx_fault_toast();
                S->tx_fault_reported = 1u;
            }
            if (K->tx.clear_fault) {
                int32_t crc = K->tx.clear_fault();
                if (crc == FSX_V3_OK && K->tx.state() == FSX_V3_TX_IDLE)
                    return 1;
            }
        }
        if (waited >= max_wait_ms || !K->time.delay_ticks)
            return 0;
        K->time.delay_ticks(1);
        waited += 10u;
    }
}

static void finish_tx_stop(int wait_idle)
{
    int idle = 1;
    if (S->has_audio_tx && K->tx.state) {
        int32_t tst = K->tx.state();
        if (tst != FSX_V3_TX_IDLE && tst != FSX_V3_TX_FAULT &&
            tst != FSX_V3_TX_DRAINING && tst != FSX_V3_TX_COOLDOWN && K->tx.end) {
            (void)K->tx.end();
        }
        idle = tx_wait_or_clear_idle(wait_idle ? 500u : 0u);
    }
    if (!idle) {
        /* Keep FT8_TX_DRAINING so Split & clear_fault complete only after FSX_V3_TX_IDLE. */
        __atomic_store_n(&S->tx_phase, FT8_TX_DRAINING, __ATOMIC_RELEASE);
        S->ui_dirty = 1u;
        return;
    }
    if (S->tx_split_active) {
        (void)ft8_app_radio_set_split(0, S->tx_split_rx_hz);
        S->tx_split_active = 0u;
    }
    S->tx_fault_reported = 0u;
    S->tx_halted = 0u;
    __atomic_store_n(&S->tx_phase, FT8_TX_IDLE, __ATOMIC_RELEASE);
    S->ui_dirty = 1u;
    S->ui_urgent = 1u;
}

void ft8_app_halt_tx(void)
{
    S->full_enabled = 0u;
    S->auto_state = AUTO_OFF;
    S->auto_tries = 0u;
    S->auto_final_tx = 0u;
    S->auto_log_on_done = 0u;
    S->tx_halted = 1u;
    uint8_t prev = __atomic_load_n(&S->tx_phase, __ATOMIC_ACQUIRE);
    uint8_t next_p = (prev == FT8_TX_SENDING || prev == FT8_TX_DRAINING) ? FT8_TX_DRAINING : FT8_TX_IDLE;
    __atomic_store_n(&S->tx_phase, next_p, __ATOMIC_RELEASE);
    /* Stage barrier: wait for ft8-aud to leave TX sample pump before aborting lease. */
    for (unsigned i = 0u; i < 10u && __atomic_load_n(&S->aud_in_tx_pump, __ATOMIC_ACQUIRE); ++i) {
        if (K->time.delay_ticks)
            K->time.delay_ticks(1);
    }
    if ((prev == FT8_TX_SENDING || prev == FT8_TX_DRAINING) && S->has_audio_tx && K->tx.abort)
        K->tx.abort();
    finish_tx_stop(1);
}

static void start_tx_transmission(uint64_t target_utc_us)
{
    ft8_app_refresh_radio();
    const fsx_v3_radio_state_ex_t *rs = &S->radio;
    uint64_t cur_hz = ft8_radio_active_hz(rs);

    if (S->mode == MODE_JS8) {
        if (S->js8_tx_frame != 0u && cur_hz != S->js8_tx_vfo_hz) {
            finish_tx_stop(1);
            ft8_app_toast_str(FT8_STR_TOAST_JS8_VFO_CHG, 1500u);
            return;
        }
        S->js8_tx_vfo_hz = cur_hz;
    }

    if (!S->has_audio_tx || !K->tx.available || !K->tx.start) {
        __atomic_store_n(&S->tx_phase, FT8_TX_IDLE, __ATOMIC_RELEASE);
        ft8_app_toast_str(FT8_STR_TOAST_NO_LINK, 1500u);
        return;
    }

    if (!tx_wait_or_clear_idle(200u)) {
        __atomic_store_n(&S->tx_phase, FT8_TX_IDLE, __ATOMIC_RELEASE);
        ft8_app_toast_str(FT8_STR_TOAST_TX_UNAVAIL, 1500u);
        return;
    }

    if (rs->tx_inhibited || K->tx.available() == 0) {
        __atomic_store_n(&S->tx_phase, FT8_TX_IDLE, __ATOMIC_RELEASE);
        ft8_app_toast_str(FT8_STR_TOAST_TX_UNAVAIL, 1500u);
        return;
    }

    unsigned tx_hz = ft8_app_tx_offset_hz();
    if (tx_hz < FT8_TX_MIN_HZ) tx_hz = FT8_TX_MIN_HZ;
    if (tx_hz > FT8_TX_MAX_HZ) tx_hz = FT8_TX_MAX_HZ;

    /* Fake-It Split keeping TX audio cleanly in [1500, 2000) Hz */
    int32_t d = (int32_t)tx_hz - 1500;
    int32_t q = (d >= 0) ? (d / 500) : ((d - 499) / 500);
    int32_t shift_hz = q * 500;
    uint16_t eff_audio_hz = (uint16_t)(tx_hz - shift_hz);

    if (shift_hz != 0 && cur_hz >= 30000ull) {
        uint64_t tx_vfo = (uint64_t)((int64_t)cur_hz + (int64_t)shift_hz);
        if (ft8_app_radio_set_split(1, tx_vfo) != 0) {
            finish_tx_stop(1);
            ft8_app_toast_str(FT8_STR_TOAST_TX_SPLIT_FAIL, 1500u);
            return;
        }
        S->tx_split_rx_hz = cur_hz;
        S->tx_split_active = 1u;
        S->tx_split_seen_ever = 1u;
    } else {
        S->tx_split_active = 0u;
    }

    S->tx_audio_hz = eff_audio_hz;
    S->tx_frame_freq_hz = (uint32_t)u64_divmod_u32(cur_hz, 1000u, NULL);
    S->tx_frame_pwr_dw = rs->tx_power_deciwatts;

    fsx_v3_tx_params_t tp;
    ft8_rt_memset(&tp, 0, sizeof(tp));
    tp.ptt_lead_ms = 20u;
    tp.hang_ms = 0u;
    tp.max_swr_x100 = 300u;
    tp.max_lease_ms = (uint32_t)ft8_modes[S->mode].symbols * ft8_modes[S->mode].symbol_samples / 8u +
                      (uint32_t)ft8_modes[S->mode].signal_ms + 1500u;
    /* Schedule hardware UTC boundary start when target_utc_us is still ahead of now + ptt_lead. */
    if (target_utc_us > 0ull) {
        fsx_v3_time_sync_t now_ts;
        if (ft8_app_get_utc_sync(&now_ts) == 0 &&
            target_utc_us > now_ts.utc_us + (uint64_t)tp.ptt_lead_ms * 1000ull) {
            tp.target_utc_us = target_utc_us;
        }
    }
    uint32_t tok = 0u;
#if defined(FT8_TX_DIAG_LOG) && !defined(FT8_SIM_TEST)
    g_tx_diag_polls = 0u;
    g_tx_diag_last_poll_ms = ft8_app_now_ms();
    ft8_tx_diag_dump("PRE", (int32_t)tp.max_lease_ms, (uint32_t)(tp.target_utc_us > 0ull ? 1u : 0u));
#endif
    int32_t start_rc = K->tx.start(&tp, &tok);
#if defined(FT8_TX_DIAG_LOG) && !defined(FT8_SIM_TEST)
    ft8_tx_diag_dump("POST", start_rc, tok);
    g_tx_diag_last_poll_ms = ft8_app_now_ms();
#endif
    if (start_rc != FSX_V3_OK) {
        finish_tx_stop(1);
        ft8_app_toast_str(FT8_STR_TOAST_TX_START_FAIL, 1500u);
        return;
    }

#ifdef FT8_SIM_TEST
    g_sim_tx_count = 0u;
#endif
    const uint8_t *tones = (S->mode == MODE_JS8) ? S->js8_tx_tones[S->js8_tx_frame] : S->tx_tones;
    ft8_dsp_tx_start(S->dsp, (enum ft8_mode)S->mode, tones, eff_audio_hz);
    S->js8_next_slot = S->last_slot + 1ull;
    S->tx_lead_rem = 160u; /* 20 ms lead silence @ 8 kHz */
    S->tx_pcm_size = S->tx_pcm_sent = 0u;
    S->tx_start_ms = ft8_app_now_ms();
    S->tx_fault_reported = 0u;
    S->tx_halted = 0u;
    __atomic_store_n(&S->tx_ever_keyed, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&S->tx_phase, FT8_TX_SENDING, __ATOMIC_RELEASE);
    if (S->aud_flg != 0u && K->rtos.flg_set)
        (void)K->rtos.flg_set(S->aud_flg, FT8_AUD_FLG_WAKE);
    S->ui_dirty = 1u;
    S->ui_urgent = 1u;
}

static int arm_tx_internal(unsigned sel)
{
    if (sel >= FT8_TX_MESSAGES || S->tx_phase == FT8_TX_SENDING || S->tx_phase == FT8_TX_DRAINING)
        return -1;
    if (S->mode == MODE_JS8 && sel != FT8_TX_FREE)
        return -1;
    if (!S->has_audio_tx) {
        ft8_app_toast_str(FT8_STR_TOAST_NO_LINK, 1300u);
        return -1;
    }
    char text[FT8_MESSAGE_CHARS];
    ft8_app_build_std_msg(sel, text, sizeof(text));
    if (S->mode == MODE_JS8) {
#if FT8_HAS_JS8
        uint8_t tones[JS8_TX_FRAMES][FT8_TX_SYMBOLS];
        int count = js8_encode_text(text, tones);
        if (count < 0) {
            ft8_app_toast_str(FT8_STR_TOAST_JS8_BAD_TEXT, 1500u);
            return -1;
        }
        ft8_rt_memcpy(S->js8_tx_tones, tones, (size_t)count * FT8_TX_SYMBOLS);
        S->js8_tx_frames = (uint8_t)count;
        S->js8_tx_frame = 0u;
        S->js8_tx_offset_hz = S->cfg.tx_offset_hz;
#else
        return -1;
#endif
    } else {
        if (ft8_dsp_tx_encode((enum ft8_mode)S->mode, text, sel == FT8_TX_FREE, S->tx_tones) != 0) {
            ft8_app_toast_str(FT8_STR_TOAST_BAD_TX_MSG, 1500u);
            return -1;
        }
    }
    S->tx_selection = (uint8_t)sel;
    ft8_rt_strlcpy(S->tx_text, text, sizeof(S->tx_text));
    __atomic_store_n(&S->tx_phase, FT8_TX_ARMED, __ATOMIC_RELEASE);
    S->tx_arm_ms = ft8_app_now_ms();
    S->ui_dirty = 1u;
    S->ui_urgent = 1u;
    return 0;
}

void ft8_app_arm_tx(unsigned sel)
{
    if (arm_tx_internal(sel) != 0)
        return;
    if (S->mode != MODE_JS8 && (S->cfg.auto_qso || S->full_enabled)) {
        S->auto_tries = 0u;
        if (sel == FT8_TX_CQ) {
            S->auto_state = AUTO_CQ;
            S->auto_final_tx = 0u;
            S->auto_log_on_done = 0u;
        } else if (sel <= FT8_TX_5) {
            S->auto_state = AUTO_ACTIVE;
            S->auto_final_tx = (sel == FT8_TX_5 || (sel == FT8_TX_4 && S->cfg.end_with_rr73)) ? 1u : 0u;
            S->auto_log_on_done = (sel == FT8_TX_4 && S->cfg.end_with_rr73) ? 1u : 0u;
            if (S->dx_call[0] && ft8_rt_strcmp(S->pending_call, S->dx_call) != 0) {
                ft8_rt_strlcpy(S->pending_call, S->dx_call, sizeof(S->pending_call));
                ft8_rt_strlcpy(S->pending_grid, S->dx_grid, sizeof(S->pending_grid));
                format_signed_rst((int8_t)(S->tx_report - FT8_REPORT_BIAS),
                                  S->pending_rst_sent, sizeof(S->pending_rst_sent));
                S->pending_rst_rcvd[0] = '\0';
            }
        } else {
            S->auto_state = AUTO_OFF;
            S->auto_final_tx = 0u;
            S->auto_log_on_done = 0u;
        }
    }
}

/* ============================================================================
 * Auto QSO & Full Auto State Machine (100% v2.1 Interaction Semantics)
 * ============================================================================ */

enum rx_extra_kind {
    RX_EXTRA_NONE = 0,
    RX_EXTRA_GRID,
    RX_EXTRA_R_GRID,
    RX_EXTRA_REPORT,
    RX_EXTRA_R_REPORT,
    RX_EXTRA_RR73,
    RX_EXTRA_RRR,
    RX_EXTRA_73,
};

static void extract_token_at(const char *s, size_t off, char *out, size_t cap)
{
    size_t i = 0u;
    if (!out || !cap) return;
    if (s) {
        const char *p = s + off;
        while (*p && *p != ' ' && i + 1u < cap)
            out[i++] = *p++;
    }
    out[i] = '\0';
}

static void extract_extra_token(const struct ft8_rx_row *r, char *out, size_t cap)
{
    if (!out || !cap) return;
    out[0] = '\0';
    if (!r) return;
    const char *p = r->text + r->sender;
    while (*p && *p != ' ') p++;
    while (*p == ' ') p++;
    size_t i = 0u;
    while (*p && *p != ' ' && i + 1u < cap)
        out[i++] = *p++;
    out[i] = '\0';
}

static enum rx_extra_kind classify_extra(const struct ft8_rx_row *r, const char *extra)
{
    if (!extra || !extra[0]) return RX_EXTRA_NONE;
    if (ft8_rt_strcmp(extra, "RR73") == 0) return RX_EXTRA_RR73;
    if (ft8_rt_strcmp(extra, "RRR") == 0 || ft8_rt_strcmp(extra, "RR") == 0) return RX_EXTRA_RRR;
    if (ft8_rt_strcmp(extra, "73") == 0) return RX_EXTRA_73;
    if (extra[0] == 'R' && extra[1] == '\0' && r && r->grid[0])
        return RX_EXTRA_R_GRID;
    if (extra[0] == 'R' && (extra[1] == '+' || extra[1] == '-') &&
        extra[2] >= '0' && extra[2] <= '9')
        return RX_EXTRA_R_REPORT;
    if ((extra[0] == '+' || extra[0] == '-') && extra[1] >= '0' && extra[1] <= '9')
        return RX_EXTRA_REPORT;
    if (r && r->grid[0])
        return RX_EXTRA_GRID;
    return RX_EXTRA_NONE;
}

static int row_is_addressed_to_me(const struct ft8_rx_row *r)
{
    if (!r || r->is_sep || r->is_cq || !S->cfg.my_call[0])
        return 0;
    char rcp[14], snd[14];
    extract_token_at(r->text, r->recipient, rcp, sizeof(rcp));
    extract_token_at(r->text, r->sender, snd, sizeof(snd));
    return (ft8_rt_strcmp(rcp, S->cfg.my_call) == 0 &&
            snd[0] && ft8_rt_strcmp(snd, S->cfg.my_call) != 0);
}

static void log_pending_qso_now(uint64_t freq_hz, uint16_t pwr_dw, const char *fallback_grid)
{
    if (!S->pending_call[0])
        return;
    const char *g = S->dx_grid[0] ? S->dx_grid : (S->pending_grid[0] ? S->pending_grid : fallback_grid);
    ft8_log_record_qso(S->pending_call, g ? g : "", freq_hz,
                       S->pending_rst_sent, S->pending_rst_rcvd, pwr_dw, S->cfg.my_grid);
    S->pending_call[0] = '\0';
    S->pending_grid[0] = '\0';
}

static void skip_list_add(const char *call)
{
    if (!call || !call[0]) return;
    uint64_t until = S->last_slot + 20ull;
    for (unsigned i = 0u; i < 16u; ++i) {
        if (S->skip_calls[i][0] && ft8_rt_strcmp(S->skip_calls[i], call) == 0) {
            S->skip_until_slot[i] = until;
            return;
        }
    }
    unsigned idx = S->skip_wr % 16u;
    ft8_rt_strlcpy(S->skip_calls[idx], call, sizeof(S->skip_calls[idx]));
    S->skip_until_slot[idx] = until;
    S->skip_wr = (uint8_t)((idx + 1u) % 16u);
}

static int skip_list_has(const char *call)
{
    if (!call || !call[0]) return 0;
    for (unsigned i = 0u; i < 16u; ++i) {
        if (S->skip_calls[i][0] && ft8_rt_strcmp(S->skip_calls[i], call) == 0) {
            if (S->last_slot < S->skip_until_slot[i])
                return 1;
            S->skip_calls[i][0] = '\0';
            return 0;
        }
    }
    return 0;
}

static void full_auto_dispatch(void);

static void sync_tx_follow_hz(uint16_t hz)
{
    if (!S || S->cfg.tx_hold)
        return;
    if (hz < FT8_TX_MIN_HZ) hz = FT8_TX_MIN_HZ;
    if (hz > FT8_TX_MAX_HZ) hz = FT8_TX_MAX_HZ;
    S->cfg.tx_offset_hz = hz;
}

static int auto_qso_step_for_row(const struct ft8_rx_row *r, const fsx_v3_radio_state_ex_t *rs)
{
    char extra[16];
    extract_extra_token(r, extra, sizeof(extra));
    enum rx_extra_kind kind = classify_extra(r, extra);
    uint64_t active_hz = ft8_radio_active_hz(rs);

    S->tx_report = (uint8_t)(r->snr_db + FT8_REPORT_BIAS);
    format_signed_rst(r->snr_db, S->pending_rst_sent, sizeof(S->pending_rst_sent));
    if (r->grid[0]) {
        ft8_rt_strlcpy(S->dx_grid, r->grid, sizeof(S->dx_grid));
        ft8_rt_strlcpy(S->pending_grid, r->grid, sizeof(S->pending_grid));
    }

    if (kind == RX_EXTRA_73) {
        log_pending_qso_now(active_hz, rs->tx_power_deciwatts, r->grid);
        if (S->full_enabled) S->full_done++;
        S->auto_state = AUTO_OFF;
        S->auto_tries = 0u;
        S->auto_final_tx = 0u;
        S->auto_log_on_done = 0u;
        if (S->tx_phase == FT8_TX_ARMED)
            __atomic_store_n(&S->tx_phase, FT8_TX_IDLE, __ATOMIC_RELEASE);
        if (S->full_enabled)
            full_auto_dispatch();
        S->ui_dirty = 1u;
        return 1;
    }
    if (kind == RX_EXTRA_RR73 || kind == RX_EXTRA_RRR) {
        log_pending_qso_now(active_hz, rs->tx_power_deciwatts, r->grid);
        S->auto_state = AUTO_ACTIVE;
        S->auto_tries = 0u;
        S->auto_final_tx = 1u;
        S->auto_log_on_done = 0u;
        arm_tx_internal(FT8_TX_5);
        return 1;
    }
    if (kind == RX_EXTRA_R_REPORT || kind == RX_EXTRA_R_GRID) {
        if (kind == RX_EXTRA_R_REPORT)
            ft8_rt_strlcpy(S->pending_rst_rcvd, extra + 1, sizeof(S->pending_rst_rcvd));
        S->auto_state = AUTO_ACTIVE;
        S->auto_tries = 0u;
        S->auto_final_tx = S->cfg.end_with_rr73 ? 1u : 0u;
        S->auto_log_on_done = S->cfg.end_with_rr73 ? 1u : 0u;
        arm_tx_internal(FT8_TX_4);
        return 1;
    }
    if (kind == RX_EXTRA_REPORT) {
        ft8_rt_strlcpy(S->pending_rst_rcvd, extra, sizeof(S->pending_rst_rcvd));
        S->auto_state = AUTO_ACTIVE;
        S->auto_tries = 0u;
        S->auto_final_tx = 0u;
        S->auto_log_on_done = 0u;
        arm_tx_internal(FT8_TX_3);
        return 1;
    }
    S->auto_state = AUTO_ACTIVE;
    S->auto_tries = 0u;
    S->auto_final_tx = 0u;
    S->auto_log_on_done = 0u;
    arm_tx_internal(FT8_TX_2);
    return 1;
}

void ft8_app_on_row_select(const struct ft8_rx_row *row, int auto_trigger)
{
    if (!row) return;
    S->rx_offset_hz = row->frequency_hz;
    sync_tx_follow_hz(row->frequency_hz);
    S->cfg.tx_slot = (uint8_t)(row->slot_parity ^ 1u);
    if (S->mode == MODE_JS8) {
        ft8_rt_strlcpy(S->js8_detail, row->text, sizeof(S->js8_detail));
        S->ui_dirty = 1u;
        return;
    }
    char sender[14];
    extract_token_at(row->text, row->sender, sender, sizeof(sender));

    if (sender[0] && ft8_rt_strcmp(sender, S->cfg.my_call) != 0) {
        if (ft8_rt_strcmp(S->dx_call, sender) != 0)
            S->dx_grid[0] = '\0';
        ft8_rt_strlcpy(S->dx_call, sender, sizeof(S->dx_call));
        if (row->grid[0]) {
            ft8_rt_strlcpy(S->dx_grid, row->grid, sizeof(S->dx_grid));
        } else if (!S->dx_grid[0]) {
            char cached[5];
            if (ft8_call_grid_lookup(sender, cached))
                ft8_rt_strlcpy(S->dx_grid, cached, sizeof(S->dx_grid));
        }
    }

    S->tx_report = (uint8_t)(row->snr_db + FT8_REPORT_BIAS);

    if (auto_trigger) {
        ft8_rt_strlcpy(S->pending_call, S->dx_call, sizeof(S->pending_call));
        ft8_rt_strlcpy(S->pending_grid, S->dx_grid, sizeof(S->pending_grid));
        format_signed_rst(row->snr_db, S->pending_rst_sent, sizeof(S->pending_rst_sent));
        S->pending_rst_rcvd[0] = '\0';
        if (row_is_addressed_to_me(row)) {
            ft8_app_refresh_radio();
            auto_qso_step_for_row(row, &S->radio);
        } else {
            ft8_app_arm_tx(FT8_TX_1);
        }
    } else {
        S->ui_dirty = 1u;
    }
}

static void append_col_row(uint8_t col, const struct ft8_rx_row *r)
{
    if (S->slot_total[col] < FT8_MAX_RESULTS) {
        S->slot_rows[col][S->slot_total[col]++] = *r;
    } else {
        ft8_rt_memmove(&S->slot_rows[col][0], &S->slot_rows[col][1],
                       (FT8_MAX_RESULTS - 1u) * sizeof(struct ft8_rx_row));
        S->slot_rows[col][FT8_MAX_RESULTS - 1u] = *r;
        if (S->slot_last_start[col] > 0u) S->slot_last_start[col]--;
        if (S->slot_scroll[col] > 0) S->slot_scroll[col]--;
        if (S->cfg.view_mode == 0u && S->focus_row >= 0 &&
            (uint8_t)(S->focus_row / FT8_MAX_RESULTS) == col) {
            int idx = S->focus_row % FT8_MAX_RESULTS;
            S->focus_row = (idx > 0) ? (int16_t)(col * FT8_MAX_RESULTS + idx - 1) : -1;
        }
    }
    int max_sc = (int)S->slot_total[col] - FT8_SPLIT_ROWS;
    if (max_sc < 0) max_sc = 0;
    if (S->slot_follow[col])
        S->slot_scroll[col] = (int16_t)max_sc;
    else if (S->slot_scroll[col] > max_sc)
        S->slot_scroll[col] = (int16_t)max_sc;
}

static void append_wide_row(const struct ft8_rx_row *r)
{
    if (S->wide_count < FT8_MAX_RESULTS * 2u) {
        S->wide_rows[S->wide_count++] = *r;
    } else {
        ft8_rt_memmove(&S->wide_rows[0], &S->wide_rows[1],
                       (FT8_MAX_RESULTS * 2u - 1u) * sizeof(struct ft8_rx_row));
        S->wide_rows[FT8_MAX_RESULTS * 2u - 1u] = *r;
        if (S->wide_scroll > 0) S->wide_scroll--;
        if (S->cfg.view_mode != 0u && S->focus_row >= 0)
            S->focus_row = (S->focus_row > 0) ? (int16_t)(S->focus_row - 1) : -1;
    }
    int max_sc = (int)S->wide_count - FT8_WIDE_ROWS;
    if (max_sc < 0) max_sc = 0;
    if (S->wide_follow)
        S->wide_scroll = (int16_t)max_sc;
    else if (S->wide_scroll > max_sc)
        S->wide_scroll = (int16_t)max_sc;
}

static void format_slot_sep(uint64_t slot, uint8_t col, struct ft8_rx_row *sep)
{
    ft8_rt_memset(sep, 0, sizeof(*sep));
    sep->is_sep = 1u;
    sep->slot_parity = col;
    uint64_t base_us = slot * (uint64_t)ft8_modes[S->mode].period_ms * 1000ull;
    int64_t tz_us = (int64_t)S->cfg.utc_tz_min * 60000000ll;
    uint64_t adj_us = (tz_us < 0 && base_us < (uint64_t)(-tz_us)) ? 0ull : (uint64_t)((int64_t)base_us + tz_us);
    struct ft8_datetime dt;
    ft8_utc_us_to_datetime(adj_us, &dt);
    ft8_rt_snprintf(sep->text, sizeof(sep->text), "%02u:%02u:%02u%s",
                    (unsigned)dt.hour, (unsigned)dt.min, (unsigned)dt.sec,
                    S->cfg.utc_tz_min == 0 ? "Z" : "");
}

static void stamp_col_slot_start(uint64_t slot)
{
    uint8_t col = (uint8_t)(slot & 1u);
    struct ft8_rx_row sep;
    format_slot_sep(slot, col, &sep);
    if (S->slot_total[col] > 0u && S->slot_rows[col][S->slot_total[col] - 1u].is_sep)
        S->slot_rows[col][S->slot_total[col] - 1u] = sep;
    else
        append_col_row(col, &sep);
    S->slot_last_start[col] = S->slot_total[col];
    S->slot_last_count[col] = 0u;
    S->ui_dirty = 1u;
}

static void enrich_row_meta(struct ft8_rx_row *r, uint64_t freq_hz, uint32_t my_loc)
{
    if (!r || r->is_sep) return;
    r->has_my = (S->cfg.my_call[0] && ft8_rt_strstr(r->text, S->cfg.my_call) != NULL) ? 1u : 0u;
    r->worked = 0u;
    r->is_new_grid_hot = 0u;
    r->cc[0] = '\0';
    if (S->mode == MODE_JS8)
        return;

    char call[14];
    size_t j = 0u;
    const char *cp = r->text + r->sender;
    while (*cp && *cp != ' ' && j + 1u < sizeof(call))
        call[j++] = *cp++;
    call[j] = '\0';

    if (call[0]) {
        r->worked = (uint8_t)ft8_log_is_worked(call, freq_hz);
        ft8_call_country(call, r->cc);
        if (r->grid[0]) {
            ft8_call_grid_remember(call, r->grid);
        } else {
            char cached[5];
            if (ft8_call_grid_lookup(call, cached))
                ft8_rt_memcpy(r->grid, cached, 5u);
        }
    }
    if (r->grid[0] && my_loc) {
        uint32_t rg = ft8_loc_parse(r->grid);
        if (rg)
            r->distance_km = ft8_loc_distance_km(my_loc, rg);
    }
    if (!r->worked && r->grid[0] && (r->is_cq || r->is_rr_or_73) && !ft8_log_is_grid_worked(r->grid))
        r->is_new_grid_hot = 1u;
}

static int peer_better(const struct ft8_full_peer *a, const struct ft8_full_peer *b)
{
    if (a->calling_me != b->calling_me)
        return a->calling_me > b->calling_me;
    if (S->cfg.sort_mode == FT8_SORT_DB) {
        if (a->db != b->db) return a->db > b->db;
        if (a->is_new_grid != b->is_new_grid) return a->is_new_grid > b->is_new_grid;
        return a->is_rr73 < b->is_rr73;
    }
    if (S->cfg.sort_mode == FT8_SORT_KM) {
        uint16_t ka = (a->km == FT8_DISTANCE_UNKNOWN) ? 0u : a->km;
        uint16_t kb = (b->km == FT8_DISTANCE_UNKNOWN) ? 0u : b->km;
        if (ka != kb) return ka > kb;
        if (a->is_new_grid != b->is_new_grid) return a->is_new_grid > b->is_new_grid;
        return a->db > b->db;
    }
    if (a->is_new_grid != b->is_new_grid) return a->is_new_grid > b->is_new_grid;
    if (a->is_rr73 != b->is_rr73) return a->is_rr73 < b->is_rr73;
    return a->db > b->db;
}

static void full_queue_sort(void)
{
    for (uint8_t i = 1u; i < S->full_count; ++i) {
        struct ft8_full_peer key = S->full_queue[i];
        int j = (int)i - 1;
        while (j >= 0 && peer_better(&key, &S->full_queue[j])) {
            S->full_queue[j + 1] = S->full_queue[j];
            j--;
        }
        S->full_queue[j + 1] = key;
    }
}

static void full_queue_prune(uint64_t freq_hz)
{
    uint8_t wr = 0u;
    for (uint8_t i = 0u; i < S->full_count; ++i) {
        struct ft8_full_peer *p = &S->full_queue[i];
        if (ft8_log_is_worked(p->call, freq_hz)) continue;
        if (!p->calling_me && skip_list_has(p->call)) continue;
        if (!p->calling_me && p->is_rr73 && !S->cfg.full_chase_rr73) continue;
        p->is_new_grid = (p->grid[0] && !ft8_log_is_grid_worked(p->grid)) ? 1u : 0u;
        if (!p->calling_me && S->cfg.full_target_mode == 1u && !p->is_new_grid) continue;
        if (wr != i)
            S->full_queue[wr] = *p;
        wr++;
    }
    S->full_count = wr;
    full_queue_sort();
}

static void full_queue_consider_row(const struct ft8_rx_row *r, uint64_t freq_hz)
{
    if (!r || r->is_sep || S->mode == MODE_JS8 || r->worked) return;
    char call[14];
    extract_token_at(r->text, r->sender, call, sizeof(call));
    if (!call[0] || (S->cfg.my_call[0] && ft8_rt_strcmp(call, S->cfg.my_call) == 0)) return;
    if (ft8_log_is_worked(call, freq_hz)) return;

    int calling_me = row_is_addressed_to_me(r);
    if (!calling_me && skip_list_has(call)) return;
    int is_rr = (r->is_rr_or_73 && S->cfg.full_chase_rr73) ? 1 : 0;
    if (!calling_me && !r->is_cq && !is_rr) return;

    int is_new_grid = (r->grid[0] && !ft8_log_is_grid_worked(r->grid)) ? 1 : 0;
    if (!calling_me && S->cfg.full_target_mode == 1u && !is_new_grid) return;

    if (S->auto_state == AUTO_ACTIVE && S->dx_call[0] && ft8_rt_strcmp(S->dx_call, call) == 0)
        return;

    struct ft8_full_peer cand;
    ft8_rt_memset(&cand, 0, sizeof(cand));
    ft8_rt_strlcpy(cand.call, call, sizeof(cand.call));
    ft8_rt_strlcpy(cand.grid, r->grid, sizeof(cand.grid));
    cand.hz = r->frequency_hz;
    cand.km = r->distance_km;
    cand.db = r->snr_db;
    cand.parity = r->slot_parity & 1u;
    cand.is_new_grid = (uint8_t)is_new_grid;
    cand.is_rr73 = (uint8_t)(!calling_me && !r->is_cq && is_rr);
    cand.calling_me = (uint8_t)calling_me;

    for (uint8_t i = 0u; i < S->full_count; ++i) {
        if (ft8_rt_strcmp(S->full_queue[i].call, call) == 0) {
            if (!cand.grid[0] && S->full_queue[i].grid[0])
                ft8_rt_strlcpy(cand.grid, S->full_queue[i].grid, sizeof(cand.grid));
            S->full_queue[i] = cand;
            full_queue_sort();
            return;
        }
    }
    if (S->full_count < FT8_FULL_PREVIEW) {
        S->full_queue[S->full_count++] = cand;
        full_queue_sort();
    } else if (peer_better(&cand, &S->full_queue[FT8_FULL_PREVIEW - 1u])) {
        S->full_queue[FT8_FULL_PREVIEW - 1u] = cand;
        full_queue_sort();
    }
}

void ft8_app_full_rebuild_queue(void)
{
    if (!K || !S) return;
    ft8_app_refresh_radio();
    S->full_count = 0u;
    if (S->mode == MODE_JS8) return;
    for (int c = 0; c < 2; ++c) {
        for (uint8_t i = S->slot_last_start[c]; i < S->slot_total[c]; ++i)
            full_queue_consider_row(&S->slot_rows[c][i], S->radio.vfo_a_hz);
    }
    full_queue_prune(S->radio.vfo_a_hz);
    S->ui_dirty = 1u;
}

static void full_auto_dispatch(void)
{
    if (!K || !S || !S->full_enabled || S->mode == MODE_JS8) return;
    if (S->tx_phase == FT8_TX_SENDING || S->tx_phase == FT8_TX_DRAINING) return;
    ft8_app_refresh_radio();
    full_queue_prune(ft8_radio_active_hz(&S->radio));

    if (S->full_count > 0u) {
        struct ft8_full_peer p = S->full_queue[0];
        if (S->full_count > 1u)
            ft8_rt_memmove(&S->full_queue[0], &S->full_queue[1],
                           (size_t)(S->full_count - 1u) * sizeof(struct ft8_full_peer));
        S->full_count--;

        ft8_rt_strlcpy(S->dx_call, p.call, sizeof(S->dx_call));
        ft8_rt_strlcpy(S->dx_grid, p.grid, sizeof(S->dx_grid));
        if (!S->dx_grid[0]) {
            char cached[5];
            if (ft8_call_grid_lookup(p.call, cached))
                ft8_rt_strlcpy(S->dx_grid, cached, sizeof(S->dx_grid));
        }
        S->rx_offset_hz = p.hz;
        sync_tx_follow_hz(p.hz);
        S->cfg.tx_slot = (uint8_t)(p.parity ^ 1u);
        S->tx_report = (uint8_t)(p.db + FT8_REPORT_BIAS);

        ft8_rt_strlcpy(S->pending_call, S->dx_call, sizeof(S->pending_call));
        ft8_rt_strlcpy(S->pending_grid, S->dx_grid, sizeof(S->pending_grid));
        format_signed_rst(p.db, S->pending_rst_sent, sizeof(S->pending_rst_sent));
        S->pending_rst_rcvd[0] = '\0';

        S->auto_state = AUTO_ACTIVE;
        S->auto_tries = 0u;
        S->auto_final_tx = 0u;
        S->auto_log_on_done = 0u;
        S->full_cq_left = S->cfg.cq_rounds;
        arm_tx_internal(p.calling_me ? FT8_TX_2 : FT8_TX_1);
        S->ui_dirty = 1u;
        return;
    }

    if (S->cfg.full_auto_cq && (S->cfg.cq_rounds <= 0 || S->full_cq_left > 0)) {
        S->auto_state = AUTO_CQ;
        S->auto_tries = 0u;
        S->auto_final_tx = 0u;
        S->auto_log_on_done = 0u;
        arm_tx_internal(FT8_TX_CQ);
    } else {
        S->auto_state = AUTO_OFF;
        if (S->tx_phase == FT8_TX_ARMED)
            __atomic_store_n(&S->tx_phase, FT8_TX_IDLE, __ATOMIC_RELEASE);
    }
    S->ui_dirty = 1u;
}

void ft8_app_toggle_full_auto(void)
{
    if (!S || S->mode == MODE_JS8) {
        ft8_app_toast_str(FT8_STR_TOAST_FT8_FT4_ONLY, 1200u);
        return;
    }
    if (S->full_enabled) {
        ft8_app_halt_tx();
        ft8_app_toast_str(FT8_STR_TOAST_FULL_STOP, 1200u);
    } else {
        if (!S->has_audio_tx) {
            ft8_app_toast_str(FT8_STR_TOAST_NO_LINK, 1300u);
            return;
        }
        S->full_enabled = 1u;
        S->full_cq_left = S->cfg.cq_rounds;
        ft8_app_full_rebuild_queue();
        if (S->auto_state != AUTO_ACTIVE && S->tx_phase != FT8_TX_SENDING && S->tx_phase != FT8_TX_DRAINING)
            full_auto_dispatch();
        ft8_app_toast_str(FT8_STR_TOAST_FULL_START, 1200u);
    }
    S->ui_dirty = 1u;
}

static void auto_qso_on_decode(const struct ft8_rx_row *r, const fsx_v3_radio_state_ex_t *rs)
{
    if (!r || r->is_sep || S->mode == MODE_JS8) return;
    if (!row_is_addressed_to_me(r)) return;

    char call[14];
    extract_token_at(r->text, r->sender, call, sizeof(call));
    if (!call[0]) return;

    if (S->auto_state == AUTO_ACTIVE && S->dx_call[0] && ft8_rt_strcmp(call, S->dx_call) == 0) {
        if (S->cfg.auto_qso || S->full_enabled) {
            S->rx_offset_hz = r->frequency_hz;
            sync_tx_follow_hz(r->frequency_hz);
            S->cfg.tx_slot = (uint8_t)(r->slot_parity ^ 1u);
            auto_qso_step_for_row(r, rs);
            return;
        }
    }

    if (!S->cfg.auto_qso && !S->full_enabled) {
        char extra[16];
        extract_extra_token(r, extra, sizeof(extra));
        enum rx_extra_kind k = classify_extra(r, extra);
        if (S->pending_call[0] && ft8_rt_strcmp(call, S->pending_call) == 0 &&
            (k == RX_EXTRA_RR73 || k == RX_EXTRA_RRR || k == RX_EXTRA_73)) {
            log_pending_qso_now(ft8_radio_active_hz(rs), rs->tx_power_deciwatts, r->grid);
        }
        return;
    }

    if ((S->auto_state == AUTO_CQ || S->full_enabled) && S->auto_state != AUTO_ACTIVE) {
        if (S->full_enabled && r->worked) return;
        ft8_rt_strlcpy(S->dx_call, call, sizeof(S->dx_call));
        ft8_rt_strlcpy(S->dx_grid, r->grid, sizeof(S->dx_grid));
        if (!S->dx_grid[0]) {
            char cached[5];
            if (ft8_call_grid_lookup(call, cached))
                ft8_rt_strlcpy(S->dx_grid, cached, sizeof(S->dx_grid));
        }
        S->rx_offset_hz = r->frequency_hz;
        sync_tx_follow_hz(r->frequency_hz);
        S->cfg.tx_slot = (uint8_t)(r->slot_parity ^ 1u);
        ft8_rt_strlcpy(S->pending_call, S->dx_call, sizeof(S->pending_call));
        ft8_rt_strlcpy(S->pending_grid, S->dx_grid, sizeof(S->pending_grid));
        S->pending_rst_rcvd[0] = '\0';
        auto_qso_step_for_row(r, rs);
    }
}

static void on_tx_completed(void)
{
    if (!K || !S || S->mode == MODE_JS8) return;
    ft8_app_refresh_radio();
    uint64_t active_hz = ft8_radio_active_hz(&S->radio);

    if (S->auto_state == AUTO_ACTIVE) {
        if (S->auto_final_tx) {
            if (S->auto_log_on_done)
                log_pending_qso_now(active_hz, S->radio.tx_power_deciwatts, "");
            if (S->full_enabled) S->full_done++;
            S->auto_state = AUTO_OFF;
            S->auto_tries = 0u;
            S->auto_final_tx = 0u;
            S->auto_log_on_done = 0u;
            if (S->full_enabled)
                full_auto_dispatch();
            return;
        }
        if (S->cfg.auto_qso || S->full_enabled) {
            S->auto_tries++;
            unsigned max_r = S->cfg.retries ? (unsigned)S->cfg.retries : 1u;
            if (S->auto_tries < max_r) {
                arm_tx_internal(S->tx_selection);
            } else {
                skip_list_add(S->dx_call);
                S->auto_state = AUTO_OFF;
                S->auto_tries = 0u;
                S->pending_call[0] = '\0';
                S->pending_grid[0] = '\0';
                ft8_app_toast_str(FT8_STR_TOAST_QSO_TIMEOUT, 1200u);
                if (S->full_enabled)
                    full_auto_dispatch();
            }
        }
        return;
    }

    if (S->auto_state == AUTO_CQ && S->full_enabled) {
        full_queue_prune(active_hz);
        if (S->full_count > 0u) {
            full_auto_dispatch();
            return;
        }
        if (S->cfg.full_auto_cq) {
            if (S->cfg.cq_rounds <= 0) {
                arm_tx_internal(FT8_TX_CQ);
            } else if (S->full_cq_left > 1) {
                S->full_cq_left--;
                arm_tx_internal(FT8_TX_CQ);
            } else {
                S->full_cq_left = 0;
                S->auto_state = AUTO_OFF;
            }
        } else {
            S->auto_state = AUTO_OFF;
        }
    }
}

void ft8_app_refresh_row_flags(void)
{
    if (!K || !S) return;
    ft8_app_refresh_radio();
    uint64_t active_hz = ft8_radio_active_hz(&S->radio);
    uint32_t my_loc = ft8_loc_parse(S->cfg.my_grid);
    for (int c = 0; c < 2; ++c)
        for (uint8_t i = 0u; i < S->slot_total[c]; ++i)
            enrich_row_meta(&S->slot_rows[c][i], active_hz, my_loc);
    for (uint8_t i = 0u; i < S->wide_count; ++i)
        enrich_row_meta(&S->wide_rows[i], active_hz, my_loc);
    full_queue_prune(active_hz);
    S->ui_dirty = 1u;
}

static void ingest_decoded_results(void)
{
    uint8_t parity = 0u;
    int first_batch = 0;
    size_t n = ft8_dsp_take_decoded(S->dsp, S->rx_tmp_rows, FT8_MAX_RESULTS, &parity, &first_batch);
    if (!n) return;

    ft8_app_refresh_radio();
    uint64_t active_hz = ft8_radio_active_hz(&S->radio);
    uint32_t my_loc = ft8_loc_parse(S->cfg.my_grid);
    uint8_t col = parity & 1u;
    if (first_batch) {
        S->slot_dt_sum = 0;
        S->slot_dt_cnt = 0u;
        struct ft8_rx_row wsep;
        format_slot_sep(S->active_job_slot, col, &wsep);
        append_wide_row(&wsep);
    }
    for (size_t i = 0u; i < n; ++i) {
        struct ft8_rx_row r = S->rx_tmp_rows[i];
        r.is_sep = 0u;
        enrich_row_meta(&r, active_hz, my_loc);
        append_col_row(col, &r);
        append_wide_row(&r);
        if (S->slot_last_count[col] < 255u)
            S->slot_last_count[col]++;
        S->slot_dt_sum += r.dt_ms;
        S->slot_dt_cnt++;
        auto_qso_on_decode(&r, &S->radio);
        full_queue_consider_row(&r, active_hz);
    }
    if (S->slot_dt_cnt > 0u) {
        S->avg_dt_ms = (int16_t)(S->slot_dt_sum / (int32_t)S->slot_dt_cnt);
        S->has_avg_dt = 1u;
    }
    full_queue_prune(active_hz);
    if (S->full_enabled && S->auto_state != AUTO_ACTIVE && S->full_count > 0u &&
        S->tx_phase != FT8_TX_SENDING && S->tx_phase != FT8_TX_DRAINING) {
        full_auto_dispatch();
    }
    S->ui_dirty = 1u;
}

static void poll_perf_log(void)
{
    struct ft8_perf_stats perf;
    if (ft8_dsp_take_perf(S->dsp, &perf) && S->cfg.perf_log)
        ft8_log_record_perf(&perf);
}

static void trigger_decode_job(uint32_t budget_ms)
{
    ingest_decoded_results();
    poll_perf_log();
    struct ft8_deep_qso_ctx qso;
    ft8_rt_memset(&qso, 0, sizeof(qso));
    ft8_rt_strlcpy(qso.my_call, S->cfg.my_call, sizeof(qso.my_call));
    ft8_rt_strlcpy(qso.dx_call, S->dx_call, sizeof(qso.dx_call));
    qso.rx_hz = S->rx_offset_hz;
    qso.tx_hz = S->cfg.tx_offset_hz;
    qso.parity = S->slot_parity;
    if (S->tx_selection == FT8_TX_1 || S->tx_selection == FT8_TX_2)
        qso.qso_stage = 1u;
    else if (S->tx_selection == FT8_TX_3 || S->tx_selection == FT8_TX_4)
        qso.qso_stage = 2u;
    else if (S->tx_selection == FT8_TX_5)
        qso.qso_stage = 3u;

    int allow_deep = (S->dec_task != 0u);
#ifdef FT8_SIM_TEST
    if (g_sim_sync_deep)
        allow_deep = 1;
#endif
    uint8_t use_deep = (S->deep_decode && allow_deep) ? 1u : 0u;
    if (ft8_dsp_prepare_decode(S->dsp, S->slot_parity, use_deep,
                               budget_ms, S->slot_elapsed_ms, S->cfg.perf_log, &qso) != 0)
        return;

    uint8_t col = S->slot_parity & 1u;
    S->slot_last_start[col] = S->slot_total[col];
    S->slot_last_count[col] = 0u;
    S->slot_dt_sum = 0;
    S->slot_dt_cnt = 0u;
    S->active_job_slot = S->last_slot;
    S->slot_sealed = 1u;
    S->ui_dirty = 1u;

    if (S->dec_task != 0u && S->dec_flg != 0u && K->rtos.flg_set) {
        __atomic_store_n(&S->dec_pending, 1u, __ATOMIC_RELEASE);
        (void)K->rtos.flg_set(S->dec_flg, FT8_DEC_FLG_WAKE);
    } else {
        ft8_dsp_run_decode(S->dsp, &S->stop_req);
        __atomic_fetch_add(&S->decode_runs, 1u, __ATOMIC_RELEASE);
        ingest_decoded_results();
        poll_perf_log();
        S->ui_dirty = 1u;
    }
}

/* ============================================================================
 * Audio RX/TX Worker & Decode Worker (V3.0.1 Cooperative RTOS Tasks)
 * ============================================================================ */

static void pump_audio_rx_and_tx(struct ft8_app *app)
{
    const fsx_v3_ctx *k = app->k;
    if (app->has_audio_ring && k->audio.rx_read) {
        for (int iter = 0; iter < 8; ++iter) {
            uint32_t got = k->audio.rx_read(app->rx_audio_tmp, 1024u, NULL, NULL);
            if (got == 0u)
                break;
            uint8_t phase = __atomic_load_n(&app->tx_phase, __ATOMIC_ACQUIRE);
            if (phase == FT8_TX_SENDING || phase == FT8_TX_DRAINING)
                continue;
            if (__atomic_load_n(&app->align_active, __ATOMIC_ACQUIRE))
                ft8_align_feed_pcm(app->rx_audio_tmp, (size_t)got);
            int new_blk = 0;
            ft8_dsp_push_pcm(app->dsp, app->rx_audio_tmp, (size_t)got, &new_blk);
            if (new_blk && app->cur_page == PAGE_OPERATE &&
                app->kb_target == KB_NONE && !app->band_popup_open &&
                app->popup_id == FT8_POPUP_NONE && !app->js8_detail[0])
                app->ui_dirty = 1u;
        }
    }

    __atomic_store_n(&app->aud_in_tx_pump, 1u, __ATOMIC_RELEASE);
    if (__atomic_load_n(&app->tx_phase, __ATOMIC_ACQUIRE) == FT8_TX_SENDING &&
        app->has_audio_tx && k->tx.state && k->tx.space && k->tx.write) {
        int32_t tst = k->tx.state();
        if (tst == FSX_V3_TX_KEYED) {
            __atomic_store_n(&app->tx_ever_keyed, 1u, __ATOMIC_RELEASE);
            while (__atomic_load_n(&app->tx_phase, __ATOMIC_ACQUIRE) == FT8_TX_SENDING &&
                   k->tx.space() >= 128u) {
                uint32_t cap = k->tx.space();
                if (cap > 512u) cap = 512u;
                if (app->tx_pcm_sent == app->tx_pcm_size) {
                    size_t written = 0u;
                    while (written < (size_t)cap && app->tx_lead_rem > 0u) {
                        app->tx_audio_tmp[written++] = 0;
                        app->tx_lead_rem--;
                    }
                    if (written < (size_t)cap)
                        written += ft8_dsp_tx_next(app->dsp, app->tx_audio_tmp + written, (size_t)cap - written);
                    app->tx_pcm_size = (uint16_t)written;
                    app->tx_pcm_sent = 0u;
                }
                size_t pending = (size_t)(app->tx_pcm_size - app->tx_pcm_sent);
                size_t write_count = pending < (size_t)cap ? pending : (size_t)cap;
                if (write_count == 0u)
                    break;
                const int16_t *pcm = app->tx_audio_tmp + app->tx_pcm_sent;
                uint32_t sent = k->tx.write(pcm, (uint32_t)write_count);
                app->tx_pcm_sent += (uint16_t)sent;
#ifdef FT8_SIM_TEST
                if (sent > 0u && g_sim_tx_count < FT8_SIM_TX_CAP) {
                    size_t room = FT8_SIM_TX_CAP - g_sim_tx_count;
                    size_t cpy = ((size_t)sent < room) ? (size_t)sent : room;
                    ft8_rt_memcpy(g_sim_tx_pcm + g_sim_tx_count, pcm, cpy * sizeof(int16_t));
                    g_sim_tx_count += cpy;
                }
#endif
                if (sent < (uint32_t)write_count)
                    break;
            }
            uint8_t expected = FT8_TX_SENDING;
            if (app->tx_lead_rem == 0u && app->tx_pcm_size == app->tx_pcm_sent &&
                ft8_dsp_tx_done(app->dsp) &&
                __atomic_compare_exchange_n(&app->tx_phase, &expected, FT8_TX_DRAINING,
                                            0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
                if (k->tx.end)
                    (void)k->tx.end();
                app->ui_dirty = 1u;
            }
        } else if (tst == FSX_V3_TX_FAULT ||
                   (tst == FSX_V3_TX_IDLE && (uint32_t)(ft8_app_now_ms() - app->tx_start_ms) > 500u)) {
            uint8_t expected = FT8_TX_SENDING;
            (void)__atomic_compare_exchange_n(&app->tx_phase, &expected, FT8_TX_DRAINING,
                                              0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
            app->ui_dirty = 1u;
        }
    }
    __atomic_store_n(&app->aud_in_tx_pump, 0u, __ATOMIC_RELEASE);
}

static void ft8_audio_task(void *arg)
{
    struct ft8_app *app = (struct ft8_app *)arg;
    const fsx_v3_ctx *k = app->k;
    while (!__atomic_load_n(&app->stop_req, __ATOMIC_ACQUIRE) &&
           (app->aud_task == 0u || !k->rtos.task_should_stop ||
            k->rtos.task_should_stop(app->aud_task) == 0u)) {
        uint32_t to = (__atomic_load_n(&app->tx_phase, __ATOMIC_ACQUIRE) == FT8_TX_SENDING) ? 10u : 20u;
        if (app->aud_flg != 0u && k->rtos.flg_wait) {
            uint32_t ptn = 0u;
            int32_t rc = k->rtos.flg_wait(app->aud_flg, FT8_AUD_FLG_WAKE | FT8_AUD_FLG_STOP,
                                          FSX_V3_TWF_ORW, &ptn, to);
            if (rc == FSX_V3_OK && k->rtos.flg_clear)
                (void)k->rtos.flg_clear(app->aud_flg, ~ptn);
            else if (rc != FSX_V3_OK && rc != FSX_V3_E_TIMEOUT && k->time.delay_ticks)
                k->time.delay_ticks(1);
        } else if (k->time.delay_ticks) {
            k->time.delay_ticks(to >= 20u ? 2 : 1);
        }
        if (__atomic_load_n(&app->stop_req, __ATOMIC_ACQUIRE))
            break;
        pump_audio_rx_and_tx(app);
    }
}

static void ft8_decode_task(void *arg)
{
    struct ft8_app *app = (struct ft8_app *)arg;
    const fsx_v3_ctx *k = app->k;
    while (!__atomic_load_n(&app->stop_req, __ATOMIC_ACQUIRE) &&
           (app->dec_task == 0u || !k->rtos.task_should_stop ||
            k->rtos.task_should_stop(app->dec_task) == 0u)) {
        if (app->dec_flg != 0u && k->rtos.flg_wait) {
            uint32_t ptn = 0u;
            int32_t rc = k->rtos.flg_wait(app->dec_flg, FT8_DEC_FLG_WAKE | FT8_DEC_FLG_STOP,
                                          FSX_V3_TWF_ORW, &ptn, 50u);
            if (rc == FSX_V3_OK && k->rtos.flg_clear)
                (void)k->rtos.flg_clear(app->dec_flg, ~ptn);
            else if (rc != FSX_V3_OK && rc != FSX_V3_E_TIMEOUT && k->time.delay_ticks)
                k->time.delay_ticks(2);
        } else if (k->time.delay_ticks) {
            k->time.delay_ticks(5);
        }
        if (__atomic_load_n(&app->stop_req, __ATOMIC_ACQUIRE))
            break;
        if (__atomic_exchange_n(&app->dec_pending, 0u, __ATOMIC_ACQ_REL)) {
            ft8_dsp_run_decode(app->dsp, &app->stop_req);
            __atomic_fetch_add(&app->decode_runs, 1u, __ATOMIC_RELEASE);
            app->ui_dirty = 1u;
        }
    }
}

/* ============================================================================
 * V3.0.1 Memory Leasing (Cacheable Fast Pool + Inactive FB Bulk Pool)
 * ============================================================================ */

static void release_all_leases(void)
{
    if (!K || !S || !K->mem.release)
        return;
    for (uint8_t i = 0u; i < S->lease_count; ++i) {
        if (S->lease_tokens[i] != 0u) {
            (void)K->mem.release(S->lease_tokens[i]);
            S->lease_tokens[i] = 0u;
        }
    }
    S->lease_count = 0u;
}

static int init_memory_pools(const fsx_v3_ctx *k, struct ft8_app *app)
{
    if (!k || !k->mem.regions || !k->mem.lease)
        return -1;
    (void)ft8_tlsf_init(&app->fast_pool, NULL, 0u);
    (void)ft8_tlsf_init(&app->bulk_pool, NULL, 0u);
    app->has_fast_pool = 0u;
    app->lease_count = 0u;

    /* Seed cacheable fast_pool with static zero-wait B0 SRAM arena so all hot deep-DSP
     * structures (ft8_deep, spec, fft_buf, channel, twiddles) stay out of uncached SO VRAM. */
    if (ft8_tlsf_add_region(&app->fast_pool, g_b0_fast_arena, sizeof(g_b0_fast_arena)) == 0)
        app->has_fast_pool = 1u;

    fsx_v3_mem_region_t regs[12];
    uint32_t count = k->mem.regions(regs, 12u);
    if (count > 12u) count = 12u;
    uint32_t back = k->gfx.backbuffer ? k->gfx.backbuffer() : 0u;
    uintptr_t canvas = k->gfx.canvas_acquire ? (uintptr_t)k->gfx.canvas_acquire() : 0u;

    for (uint32_t i = 0u; i < count && app->lease_count < FT8_MAX_LEASES; ++i) {
        uint32_t fl = regs[i].flags;
        if ((fl & (FSX_V3_MEM_READ | FSX_V3_MEM_WRITE)) != (FSX_V3_MEM_READ | FSX_V3_MEM_WRITE) ||
            (fl & FSX_V3_MEM_CODE) != 0u ||
            regs[i].size < 4096u)
            continue;
        uint32_t is_fb = (fl & FSX_V3_MEM_FRAMEBUFFER) ? 1u : 0u;
        uint32_t is_cache = (fl & FSX_V3_MEM_CACHEABLE) ? 1u : 0u;
        if (is_fb && (regs[i].base == back || (canvas != 0u && (uintptr_t)regs[i].base == canvas)))
            continue;

        /* Align size down to 16 bytes for clean lease */
        uint32_t req = regs[i].size & ~15u;
        if (req < 4096u) continue;
        fsx_v3_mem_lease_t lease;
        ft8_rt_memset(&lease, 0, sizeof(lease));
        if (k->mem.lease(i, req, 16u, &lease) != FSX_V3_OK || !lease.base) {
            /* Retry with slightly smaller size if alignment trimmed head */
            if (req > 4112u) {
                if (k->mem.lease(i, req - 16u, 16u, &lease) != FSX_V3_OK || !lease.base)
                    continue;
            } else {
                continue;
            }
        }
        app->lease_tokens[app->lease_count++] = lease.token;
        if (is_cache && !is_fb) {
            if (ft8_tlsf_add_region(&app->fast_pool, lease.base, lease.size) == 0)
                app->has_fast_pool = 1u;
        } else {
            (void)ft8_tlsf_add_region(&app->bulk_pool, lease.base, lease.size);
        }
    }

    if (app->bulk_pool.region_count == 0u && app->has_fast_pool) {
        app->bulk_pool = app->fast_pool;
        (void)ft8_tlsf_init(&app->fast_pool, NULL, 0u);
        app->has_fast_pool = 0u;
    }
    return (app->bulk_pool.region_count > 0u) ? 0 : -1;
}

/* ============================================================================
 * List Scrolling & Input Routing (Encoders, Keys, BACK, Touch)
 * ============================================================================ */

static int find_selectable_row(const struct ft8_rx_row *rows, int total, int from_idx, int dir)
{
    if (total <= 0) return -1;
    if (from_idx < 0) from_idx = 0;
    if (from_idx >= total) from_idx = total - 1;
    for (int i = from_idx; i >= 0 && i < total; i += dir)
        if (!rows[i].is_sep)
            return i;
    return -1;
}

static void ensure_scroll_visible(const struct ft8_rx_row *rows, int total, int vis_rows,
                                  int idx, int16_t *scroll_io, uint8_t *follow_io)
{
    int max_sc = (total > vis_rows) ? (total - vis_rows) : 0;
    int sc = (int)(*scroll_io);
    if (idx >= 0) {
        if (idx < sc) {
            sc = idx;
            if (sc > 0 && rows[sc - 1].is_sep)
                sc--;
        } else if (idx >= sc + vis_rows) {
            sc = idx - vis_rows + 1;
        }
    }
    if (sc < 0) sc = 0;
    if (sc > max_sc) sc = max_sc;
    *scroll_io = (int16_t)sc;
    int last_sel = find_selectable_row(rows, total, total - 1, -1);
    *follow_io = (sc >= max_sc || (last_sel >= 0 && idx >= last_sel)) ? 1u : 0u;
}

static void scroll_decode_list(int delta)
{
    if (delta == 0) return;
    int dir = (delta > 0) ? 1 : -1;
    int steps = (delta > 0) ? delta : -delta;

    const struct ft8_rx_row *rows;
    int total, vis_rows, cur = -1;
    int16_t *scroll_p;
    uint8_t *follow_p;
    int base = 0;

    if (S->cfg.view_mode == 0u) {
        uint8_t c = S->focus_col & 1u;
        if (find_selectable_row(S->slot_rows[c], (int)S->slot_total[c], 0, 1) < 0 &&
            find_selectable_row(S->slot_rows[c ^ 1u], (int)S->slot_total[c ^ 1u], 0, 1) >= 0) {
            c ^= 1u;
            S->focus_col = c;
            S->focus_row = -1;
        }
        rows = S->slot_rows[c];
        total = (int)S->slot_total[c];
        vis_rows = FT8_SPLIT_ROWS;
        scroll_p = &S->slot_scroll[c];
        follow_p = &S->slot_follow[c];
        base = (int)c * FT8_MAX_RESULTS;
        if (S->focus_row >= base && S->focus_row < base + total)
            cur = (int)S->focus_row - base;
    } else {
        rows = S->wide_rows;
        total = (int)S->wide_count;
        vis_rows = FT8_WIDE_ROWS;
        scroll_p = &S->wide_scroll;
        follow_p = &S->wide_follow;
        if (S->focus_row >= 0 && S->focus_row < total)
            cur = (int)S->focus_row;
    }

    if (total <= 0) return;

    int next = cur;
    int rem_steps = steps;
    if (next < 0) {
        int anchor = (int)(*scroll_p) + vis_rows - 1;
        if (anchor >= total) anchor = total - 1;
        next = find_selectable_row(rows, total, anchor, -1);
        if (next < 0) next = find_selectable_row(rows, total, 0, 1);
        rem_steps = steps - 1;
    }
    if (next >= 0) {
        for (int s = 0; s < rem_steps; ++s) {
            int cand = find_selectable_row(rows, total, next + dir, dir);
            if (cand < 0) {
                if (S->cfg.view_mode == 0u) {
                    uint8_t oc = (S->focus_col & 1u) ^ 1u;
                    int ototal = (int)S->slot_total[oc];
                    int ocand = (dir > 0)
                              ? find_selectable_row(S->slot_rows[oc], ototal, 0, 1)
                              : find_selectable_row(S->slot_rows[oc], ototal, ototal - 1, -1);
                    if (ocand >= 0) {
                        S->focus_col = oc;
                        rows = S->slot_rows[oc];
                        total = ototal;
                        scroll_p = &S->slot_scroll[oc];
                        follow_p = &S->slot_follow[oc];
                        base = (int)oc * FT8_MAX_RESULTS;
                        next = ocand;
                        continue;
                    }
                }
                break;
            }
            next = cand;
        }
    }

    if (next >= 0) {
        S->focus_row = (int16_t)(base + next);
        ensure_scroll_visible(rows, total, vis_rows, next, scroll_p, follow_p);
        if (dir < 0 && find_selectable_row(rows, total, next - 1, -1) < 0 && next > 0 && rows[next - 1].is_sep)
            *scroll_p = (int16_t)(next - 1);
    } else {
        int max_sc = (total > vis_rows) ? (total - vis_rows) : 0;
        int sc = (int)(*scroll_p) + delta;
        if (sc < 0) sc = 0;
        if (sc > max_sc) sc = max_sc;
        *scroll_p = (int16_t)sc;
        *follow_p = (sc >= max_sc) ? 1u : 0u;
    }
    S->ui_dirty = 1u;
}

static void trigger_selected_qso(void)
{
    if (S->focus_row < 0) return;
    const struct ft8_rx_row *row = NULL;
    if (S->cfg.view_mode == 0u) {
        int c = S->focus_row / FT8_MAX_RESULTS;
        int idx = S->focus_row % FT8_MAX_RESULTS;
        if (c == (int)S->focus_col && idx >= 0 && idx < (int)S->slot_total[c] &&
            !S->slot_rows[c][idx].is_sep)
            row = &S->slot_rows[c][idx];
    } else if (S->focus_row < (int)S->wide_count && !S->wide_rows[S->focus_row].is_sep) {
        row = &S->wide_rows[S->focus_row];
    }
    if (row) {
        ft8_app_on_row_select(row, 1);
        ft8_app_beep(FSX_V3_BEEP_CONFIRM);
        S->ui_dirty = 1u;
    }
}

static void handle_back_action(void)
{
    if (ft8_ui_handle_back()) {
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
        return;
    }
    if (S->cur_page != PAGE_OPERATE) {
        S->cur_page = PAGE_OPERATE;
        ft8_ui_reset_focus();
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
    } else if (S->tx_phase != FT8_TX_IDLE) {
        ft8_app_halt_tx();
        ft8_app_beep(FSX_V3_BEEP_CLICK);
    } else {
        S->running = 0u;
    }
}

static __attribute__((noinline)) void process_input_events(void)
{
    if (!K || !S) return;
    int had_input = 0;

    /* 1. Claimed rotary encoders: SUB_DIAL (UI focus) & SUB_DSP (list scroll) */
    if (K->input.poll_encoder) {
        int32_t d_nav = K->input.poll_encoder(FT8_ENC_SUB_DIAL);
        if (d_nav != 0) {
            had_input = 1;
            if (d_nav > 8) d_nav = 8;
            if (d_nav < -8) d_nav = -8;
            if (S->band_popup_open) {
                band_popup_step((int)d_nav);
            } else if (S->kb_target == KB_NONE && !S->js8_detail[0]) {
                ft8_ui_nav_step((int)d_nav);
            }
        }
        int32_t d_aux = K->input.poll_encoder(FT8_ENC_SUB_DSP);
        if (d_aux != 0) {
            had_input = 1;
            if (d_aux > 8) d_aux = 8;
            if (d_aux < -8) d_aux = -8;
            if (S->band_popup_open) {
                band_popup_step((int)d_aux);
            } else if (S->popup_id != FT8_POPUP_NONE) {
                ft8_ui_nav_step((int)d_aux);
            } else if (S->kb_target == KB_NONE && !S->js8_detail[0]) {
                int step = (int)d_aux;
                if (S->cur_page == PAGE_OPERATE) {
                    scroll_decode_list(step);
                } else if (S->cur_page == PAGE_LOG) {
                    ft8_log_scroll_sel(step);
                } else if (S->cur_page == PAGE_TX && S->mode != MODE_JS8) {
                    int nxt = ((int)S->tx_selection + step) % (int)FT8_TX_MESSAGES;
                    if (nxt < 0) nxt += (int)FT8_TX_MESSAGES;
                    S->tx_selection = (uint8_t)nxt;
                    S->ui_dirty = 1u;
                }
            }
        }
    }

    /* 2. Key event ring */
    if (K->input.pop_key_event) {
        uint16_t code = 0u;
        uint8_t subtype = 0u;
        while (K->input.pop_key_event(&code, &subtype) != 0u) {
            had_input = 1;
            if (code == FT8_KEY_BACK) {
                if (subtype == FSX_V3_KEY_PRESS)
                    handle_back_action();
            } else if (code == FT8_KEY_BAND && subtype == FSX_V3_KEY_PRESS) {
                if (S->kb_target == KB_NONE)
                    ft8_app_band_popup_open_toggle();
            } else if (code == FT8_KEY_SUB_DIAL) {
                if (subtype == FSX_V3_KEY_PRESS) {
                    if (S->band_popup_open) {
                        ft8_app_band_popup_activate(S->band_popup_sel);
                    } else if (S->js8_detail[0]) {
                        S->js8_detail[0] = '\0';
                        ft8_app_beep(FSX_V3_BEEP_CLICK);
                        S->ui_dirty = 1u;
                    } else if (S->kb_target == KB_NONE) {
                        ft8_ui_nav_confirm();
                    }
                } else if (subtype == FSX_V3_KEY_LONG_PRESS) {
                    handle_back_action();
                }
            } else if (code == FT8_KEY_SUB_DSP) {
                if (subtype == FSX_V3_KEY_PRESS) {
                    if (S->band_popup_open) {
                        ft8_app_band_popup_activate(S->band_popup_sel);
                    } else if (S->js8_detail[0]) {
                        S->js8_detail[0] = '\0';
                        ft8_app_beep(FSX_V3_BEEP_CLICK);
                        S->ui_dirty = 1u;
                    } else if (S->popup_id != FT8_POPUP_NONE) {
                        ft8_ui_nav_confirm();
                    } else if (S->kb_target == KB_NONE) {
                        if (S->cur_page == PAGE_OPERATE) {
                            trigger_selected_qso();
                        } else if (S->cur_page == PAGE_LOG) {
                            if (S->log_detail_open) {
                                S->log_detail_open = 0u;
                            } else if (ft8_log_filtered_count(S->log_band_filter) > 0u) {
                                S->log_detail_open = 1u;
                                S->log_detail_focus = 3u;
                            }
                            ft8_app_beep(FSX_V3_BEEP_CLICK);
                            S->ui_dirty = 1u;
                        } else if (S->cur_page == PAGE_TX) {
                            ft8_app_arm_tx(S->tx_selection);
                            ft8_app_beep(FSX_V3_BEEP_CLICK);
                        }
                    }
                } else if (subtype == FSX_V3_KEY_LONG_PRESS) {
                    handle_back_action();
                }
            }
        }
    }

    /* 3. Resistive touchscreen edge + debounced TAP synthesis */
    if (K->input.poll_touch) {
        int32_t tx = 0, ty = 0;
        uint32_t down = K->input.poll_touch(&tx, &ty);
        if (down != 0u) {
            if (!S->touch_down) {
                had_input = 1;
                S->touch_down = 1u;
                S->touch_start_x = tx;
                S->touch_start_y = ty;
                S->touch_last_x = tx;
                S->touch_last_y = ty;
                ft8_ui_handle_touch(FT8_TOUCH_DOWN, (int)tx, (int)ty);
            } else if (tx != S->touch_last_x || ty != S->touch_last_y) {
                had_input = 1;
                S->touch_last_x = tx;
                S->touch_last_y = ty;
                ft8_ui_handle_touch(FT8_TOUCH_MOVE, (int)tx, (int)ty);
            }
        } else if (S->touch_down) {
            had_input = 1;
            S->touch_down = 0u;
            int32_t lx = S->touch_last_x;
            int32_t ly = S->touch_last_y;
            ft8_ui_handle_touch(FT8_TOUCH_UP, (int)lx, (int)ly);
            int32_t dx = lx - S->touch_start_x;
            int32_t dy = ly - S->touch_start_y;
            if (dx < 0) dx = -dx;
            if (dy < 0) dy = -dy;
            if (dx <= 28 && dy <= 28)
                ft8_ui_handle_touch(FT8_TOUCH_TAP, (int)lx, (int)ly);
        }
    }

    if (had_input && S->ui_dirty)
        S->ui_urgent = 1u;
}

/* ============================================================================
 * Slot Scheduler, Smart Pre-TX Deep Budget & Auto-Align
 * ============================================================================ */

static void service_slot_and_align(uint32_t now_ms)
{
    const struct ft8_mode_spec *mode = &ft8_modes[S->mode];
    if (S->align_state == ALIGN_WAIT) {
        if (__atomic_load_n(&S->align_edge_ready, __ATOMIC_ACQUIRE)) {
            __atomic_store_n(&S->align_edge_ready, 0u, __ATOMIC_RELEASE);
            uint64_t boundary_utc_ms = u64_divmod_u32(S->align_edge_boundary_utc_us, 1000u, NULL);
            uint32_t rem = 0u;
            (void)u64_divmod_u32(boundary_utc_ms, mode->period_ms, &rem);
            int32_t phase_ms = (int32_t)rem;
            if (phase_ms > (int32_t)(mode->period_ms / 2u))
                phase_ms -= (int32_t)mode->period_ms;
            int32_t adj_ms = -phase_ms;
            if (S->has_utc && K->utc.adjust_utc_ms)
                (void)K->utc.adjust_utc_ms(adj_ms);
            int32_t new_off = (int32_t)S->cfg.time_offset_ms + adj_ms;
            while (new_off > 7500) new_off -= FT8_PERIOD_MS;
            while (new_off < -7500) new_off += FT8_PERIOD_MS;
            S->cfg.time_offset_ms = (int16_t)new_off;
            S->cfg.offset_configured = 1u;
            S->align_state = ALIGN_SET;
            ft8_resync_slot_after_clock_change();
            ft8_app_toast_str(FT8_STR_TOAST_ALIGN_LOCKED, 1400u);
            S->ui_dirty = 1u;
        } else {
            uint32_t elapsed = (uint32_t)(now_ms - S->align_start_ms);
            if (elapsed >= FT8_ALIGN_TIMEOUT_MS) {
                __atomic_store_n(&S->align_active, 0u, __ATOMIC_RELEASE);
                S->align_state = ALIGN_MISS;
                ft8_app_toast_str(FT8_STR_TOAST_ALIGN_NOSIG, 1500u);
                S->ui_dirty = 1u;
            } else {
                int32_t rem_s = (int32_t)((FT8_ALIGN_TIMEOUT_MS - elapsed + 999u) / 1000u);
                if (rem_s != S->align_last_rem_s) {
                    S->align_last_rem_s = rem_s;
                    S->ui_dirty = 1u;
                }
            }
        }
    }

    fsx_v3_time_sync_t ts;
    if (ft8_app_get_utc_sync(&ts) != 0)
        return;
    uint64_t utc_ms = u64_divmod_u32(ts.utc_us, 1000u, NULL);
    uint32_t sec_mod = 0u;
    (void)u64_divmod_u32(u64_divmod_u32(utc_ms, 1000u, NULL), 60u, &sec_mod);
    uint32_t elapsed_u32 = 0u;
    uint64_t slot = u64_divmod_u32(utc_ms, mode->period_ms, &elapsed_u32);
    uint8_t parity = (uint8_t)(slot & 1u);
    uint16_t elapsed_ms = (uint16_t)elapsed_u32;
    S->slot_elapsed_ms = elapsed_ms;

    if ((int)sec_mod != S->rtc_prev_sec) {
        S->rtc_prev_sec = (int)sec_mod;
        S->ui_dirty = 1u;
    }

    ingest_decoded_results();
    poll_perf_log();

    uint64_t slot_start_utc_us = slot * (uint64_t)mode->period_ms * 1000ull;
    uint64_t sym0_utc_us = slot_start_utc_us + (uint64_t)mode->signal_ms * 1000ull;

    if (slot != S->last_slot) {
        if (slot == S->last_slot + 1ull && !S->slot_sealed && !ft8_dsp_worker_busy(S->dsp)) {
            int tx_now = (S->tx_phase == FT8_TX_ARMED || S->full_enabled ||
                          S->auto_state == AUTO_ACTIVE || S->auto_state == AUTO_CQ) &&
                         (S->cfg.tx_slot == parity);
            uint32_t budget_ms;
            if (tx_now) {
                budget_ms = (mode->signal_ms > elapsed_ms + 180u) ? (mode->signal_ms - elapsed_ms - 150u) : 100u;
            } else {
                budget_ms = (S->mode == MODE_FT4) ? 2500u :
                            (S->mode == MODE_FT8) ? 1800u : 4500u;
            }
            trigger_decode_job(budget_ms);
        }
        S->last_slot = slot;
        S->slot_parity = parity;
        S->slot_sealed = 0u;
        stamp_col_slot_start(slot);
        ft8_dsp_begin_slot(S->dsp, ft8_loc_parse(S->cfg.my_grid), (enum ft8_mode)S->mode);
        if (S->mode == MODE_FT8 && ft8_dsp_worker_busy(S->dsp))
            S->tx_grace_slot = slot;
        else
            S->tx_grace_slot = 0ull;
        if (S->mode == MODE_FT8 && S->tx_phase == FT8_TX_ARMED && S->cfg.tx_slot == parity &&
            elapsed_ms < 2000u && S->align_state != ALIGN_WAIT) {
            S->tx_grace_slot = 0ull;
            start_tx_transmission(sym0_utc_us);
        }
    }
    if (S->mode == MODE_FT8 && S->tx_grace_slot == slot) {
        if (S->tx_phase == FT8_TX_ARMED && S->cfg.tx_slot == parity &&
            elapsed_ms < 350u && S->align_state != ALIGN_WAIT) {
            S->tx_grace_slot = 0ull;
            start_tx_transmission(sym0_utc_us);
        } else if (elapsed_ms >= 350u || !ft8_dsp_worker_busy(S->dsp)) {
            S->tx_grace_slot = 0ull;
        }
    }
    if (S->mode != MODE_FT8 && S->tx_phase == FT8_TX_ARMED && S->align_state != ALIGN_WAIT) {
        int continuation = (S->mode == MODE_JS8 && S->js8_tx_frame > 0u);
        if (continuation && (slot > S->js8_next_slot ||
            (slot == S->js8_next_slot && elapsed_ms >= mode->signal_ms + 80u))) {
            finish_tx_stop(1);
            ft8_app_toast_str(FT8_STR_TOAST_JS8_MISSED, 1500u);
        } else if ((continuation ? slot == S->js8_next_slot : S->cfg.tx_slot == parity) &&
                   elapsed_ms < mode->signal_ms + 80u) {
            /* Arm hardware UTC timer early in slot so UI/SD stalls cannot miss the TX window. */
            start_tx_transmission(sym0_utc_us);
        }
    }

    if (ft8_dsp_slot_ready(S->dsp) && !S->slot_sealed && !ft8_dsp_worker_busy(S->dsp)) {
        uint32_t rem_in_t = (elapsed_ms < mode->period_ms) ? (mode->period_ms - elapsed_ms) : 0u;
        int tx_next_slot = (S->tx_phase == FT8_TX_ARMED || S->full_enabled ||
                            S->auto_state == AUTO_ACTIVE || S->auto_state == AUTO_CQ) ? 1 : 0;
        uint32_t budget_ms;
        if (S->mode == MODE_FT8) {
            /* Hard pre-15.0 s deadline (14.90 s cutoff) when TX may follow; <=2.1s otherwise. */
            uint32_t pre_tx = (elapsed_ms < 14900u) ? (14900u - elapsed_ms) : 100u;
            budget_ms = tx_next_slot ? pre_tx : (pre_tx + 300u);
        } else if (S->mode == MODE_FT4) {
            /* Hard pre-TX deadline before next slot's signal_ms when TX/auto QSO active. */
            uint32_t pre_tx = (rem_in_t + mode->signal_ms > 200u) ? (rem_in_t + mode->signal_ms - 180u) : 100u;
            budget_ms = tx_next_slot ? pre_tx : (rem_in_t + 2500u);
        } else {
            /* JS8 Normal: hard pre-TX deadline when armed/auto; bounded deep decode otherwise. */
            uint32_t pre_tx = (rem_in_t + mode->signal_ms > 200u) ? (rem_in_t + mode->signal_ms - 180u) : 100u;
            budget_ms = tx_next_slot ? pre_tx : (rem_in_t + 4500u);
        }
        trigger_decode_job(budget_ms);
    }

    uint8_t phase = __atomic_load_n(&S->tx_phase, __ATOMIC_ACQUIRE);
    uint32_t tx_timeout_ms = (uint32_t)mode->symbols * mode->symbol_samples / 8u +
                             (uint32_t)mode->signal_ms + 2500u;
    if ((phase == FT8_TX_SENDING || phase == FT8_TX_DRAINING) &&
        (int32_t)(now_ms - S->tx_start_ms) >= (int32_t)tx_timeout_ms) {
        ft8_app_halt_tx();
        if (__atomic_load_n(&S->tx_phase, __ATOMIC_ACQUIRE) != FT8_TX_IDLE) {
            /* MAIN did not settle to IDLE after abort+500ms wait; force IDLE to avoid infinite timeout loop. */
            if (S->tx_split_active) {
                (void)ft8_app_radio_set_split(0, S->tx_split_rx_hz);
                S->tx_split_active = 0u;
            }
            S->tx_fault_reported = 0u;
            S->tx_halted = 0u;
            __atomic_store_n(&S->tx_phase, FT8_TX_IDLE, __ATOMIC_RELEASE);
            S->ui_dirty = 1u;
        }
        ft8_app_toast_str(FT8_STR_TOAST_TX_TIMEOUT, 1500u);
    } else if (phase == FT8_TX_DRAINING) {
        int32_t tst = (S->has_audio_tx && K->tx.state) ? K->tx.state() : FSX_V3_TX_IDLE;
        if (tst == FSX_V3_TX_FAULT) {
            if (!S->tx_fault_reported) {
                report_tx_fault_toast();
                S->tx_fault_reported = 1u;
            }
            if (K->tx.clear_fault && K->tx.clear_fault() == FSX_V3_OK)
                tst = K->tx.state();
        }
        if (tst == FSX_V3_TX_IDLE) {
            int ok = !S->tx_fault_reported && !S->tx_halted &&
                     __atomic_load_n(&S->tx_ever_keyed, __ATOMIC_ACQUIRE);
            int next_js8 = (S->mode == MODE_JS8 && ok &&
                            S->tx_pcm_size == S->tx_pcm_sent && ft8_dsp_tx_done(S->dsp) &&
                            S->js8_tx_frame + 1u < S->js8_tx_frames);
            finish_tx_stop(0);
            if (next_js8) {
                ++S->js8_tx_frame;
                __atomic_store_n(&S->tx_phase, FT8_TX_ARMED, __ATOMIC_RELEASE);
            } else if (ok && S->mode != MODE_JS8) {
                on_tx_completed();
            }
        }
    }
}

/* ============================================================================
 * Core Init / Step / Shutdown (Shared by app_main & FT8_SIM_TEST)
 * ============================================================================ */

static int ft8_core_init(const fsx_v3_ctx *k, int spawn_tasks)
{
    if (!k || k->abi_version != FSX_V3_ABI_VERSION ||
        k->struct_size < sizeof(fsx_v3_ctx) ||
        !k->gfx.backbuffer || !k->gfx.present || !k->gfx.fill_rect ||
        !k->gfx.draw_text_aa)
        return FSX_V3_E_INVALID;

    K = k;
    S = &g_app;
    ft8_rt_memset(&g_app, 0, sizeof(g_app));
    ft8_rt_memset(g_wf_vis, 0, sizeof(g_wf_vis));
    ft8_rt_memset(g_blit_buf, 0, sizeof(g_blit_buf));

    S->k = k;
    S->lang = (k->sys.lang && k->sys.lang() == FSX_V3_LANG_ZH) ? FSX_V3_LANG_ZH : FSX_V3_LANG_EN;
    S->is_zh = (S->lang == FSX_V3_LANG_ZH) ? 1u : 0u;
    S->wf_vis = g_wf_vis;
    S->blit_buf = g_blit_buf;

    /* Probe runtime capabilities cleanly for graceful degradation */
    S->has_audio_ring = ((k->capabilities & FSX_V3_CAP_AUDIO_RING) != 0u &&
                         k->audio.rx_ring_enable && k->audio.rx_read) ? 1u : 0u;
    S->has_radio_ctrl = ((k->capabilities & FSX_V3_CAP_RADIO_CONTROL) != 0u &&
                         k->radio.set_freq_hz != NULL) ? 1u : 0u;
    S->has_cat_rpc    = ((k->capabilities & FSX_V3_CAP_CAT_RPC) != 0u &&
                         k->radio.cat_rpc != NULL) ? 1u : 0u;
    S->has_audio_tx   = ((k->capabilities & FSX_V3_CAP_TX) != 0u &&
                         k->tx.struct_size >= sizeof(k->tx) &&
                         k->tx.version == FSX_V3_TX_API_VERSION &&
                         k->tx.start != NULL) ? 1u : 0u;
    S->has_rtos_tasks = ((k->capabilities & FSX_V3_CAP_RTOS_TASKS) != 0u &&
                         k->rtos.version > 0u && k->rtos.task_create != NULL) ? 1u : 0u;
    S->has_rtos_sync  = ((k->capabilities & FSX_V3_CAP_RTOS_SYNC) != 0u &&
                         k->rtos.sem_create != NULL && k->rtos.flg_create != NULL) ? 1u : 0u;
    S->has_utc        = (k->utc.version > 0u && k->utc.get_utc_sync != NULL) ? 1u : 0u;

    if (init_memory_pools(k, S) != 0) {
        release_all_leases();
        S = NULL;
        K = NULL;
        return FSX_V3_E_FULL;
    }

    if (S->has_rtos_sync) {
        (void)k->rtos.flg_create(0u, &S->aud_flg);
        (void)k->rtos.flg_create(0u, &S->dec_flg);
        (void)k->rtos.sem_create(1, 1, &S->state_sem);
    }

    void *aud_stack = ft8_mem_alloc_fast(FT8_AUDIO_STACK_BYTES, 16u);
    void *dec_stack = ft8_mem_alloc_fast(FT8_DECODE_STACK_BYTES, 16u);
    ft8_ui_init_lut(S->wf_lut);

    S->dsp = ft8_dsp_init(k, S->spec_live, S->wf_vis, &S->wf_vis_head, S->state_sem);
    if (!S->dsp) {
        if (S->aud_flg != 0u && k->rtos.flg_delete)   (void)k->rtos.flg_delete(S->aud_flg);
        if (S->dec_flg != 0u && k->rtos.flg_delete)   (void)k->rtos.flg_delete(S->dec_flg);
        if (S->state_sem != 0u && k->rtos.sem_delete) (void)k->rtos.sem_delete(S->state_sem);
        release_all_leases();
        S = NULL;
        K = NULL;
        return FSX_V3_E_FULL;
    }

    init_default_cfg(&S->cfg);
    if (ft8_cfg_load(&S->cfg) != 0 || S->cfg.magic != FT8_APP_MAGIC)
        init_default_cfg(&S->cfg);
    S->deep_decode = S->cfg.deep_decode;

    ft8_app_refresh_radio();
    if (S->radio.my_call[0] && ft8_rt_strcmp(S->cfg.my_call, "N0CALL") == 0)
        ft8_rt_strlcpy(S->cfg.my_call, S->radio.my_call, sizeof(S->cfg.my_call));

    fsx_v3_time_sync_t ts;
    if (ft8_app_get_utc_sync(&ts) == 0 && ts.source == 0u && !ts.locked &&
        S->cfg.offset_configured && S->cfg.time_offset_ms != 0 &&
        S->has_utc && k->utc.adjust_utc_ms) {
        (void)k->utc.adjust_utc_ms((int32_t)S->cfg.time_offset_ms);
    }

    S->cur_page = PAGE_OPERATE;
    S->mode = (uint8_t)FT8_DEFAULT_MODE;
    ft8_ui_reset_focus();
    S->tx_selection = (S->mode == MODE_JS8) ? FT8_TX_FREE : FT8_TX_CQ;
    S->tx_report = (uint8_t)(FT8_REPORT_BIAS - 10);
    S->rx_offset_hz = S->cfg.tx_offset_hz;
    S->slot_follow[0] = S->slot_follow[1] = 1u;
    S->wide_follow = 1u;
    S->focus_col = 0u;
    S->focus_row = -1;
    S->align_last_rem_s = -1;
    S->running = 1u;
    S->ui_dirty = 1u;

    ft8_log_refresh_recent();
    ft8_resync_slot_after_clock_change();

    /* Configure V3.0.1 input routing: short BACK to app, S-DX/PWR_LOCK/FAST passthrough, claim SUB_DIAL + SUB_DSP */
    if (k->input.set_back_mode)
        (void)k->input.set_back_mode(FSX_V3_BACK_MODE_KEY);
    if (k->input.set_key_passthrough) {
        uint32_t mask = (1u << (FT8_KEY_SDX - 0x0300u)) |
                        (1u << (FT8_KEY_PWR_LOCK - 0x0300u)) |
                        (1u << (FT8_KEY_FAST - 0x0300u));
        (void)k->input.set_key_passthrough(mask);
    }
    if (k->input.encoder_claim)
        (void)k->input.encoder_claim((1u << FT8_ENC_SUB_DIAL) | (1u << FT8_ENC_SUB_DSP));

    if (S->has_audio_ring) {
        if (k->audio.set_sample_rate)
            (void)k->audio.set_sample_rate(FT8_SAMPLE_RATE);
        (void)k->audio.rx_ring_enable(1u);
    }
#ifdef FT8_SIM_TEST
    g_sim_sample_rate = FT8_SAMPLE_RATE;
#endif
    if (S->has_radio_ctrl) {
        uint8_t vfo = ft8_radio_active_vfo(&S->radio);
        (void)ft8_app_radio_set_mode(vfo, FSX_V3_MODE_DATA_U);
        (void)ft8_app_radio_set_filter(3000u);
    }

    if (spawn_tasks && S->has_rtos_tasks) {
        if (aud_stack) {
            if (k->rtos.task_create(ft8_audio_task, S, aud_stack, FT8_AUDIO_STACK_BYTES,
                                    5u, "ft8-aud", &S->aud_task) != FSX_V3_OK)
                S->aud_task = 0u;
        }
        if (dec_stack) {
            if (k->rtos.task_create(ft8_decode_task, S, dec_stack, FT8_DECODE_STACK_BYTES,
                                    8u, "ft8-dec", &S->dec_task) != FSX_V3_OK)
                S->dec_task = 0u;
        }
    }

    return FSX_V3_OK;
}

static void ft8_core_render_and_present(void)
{
    uint32_t fb = K->gfx.backbuffer();
    if (fb == 0u) return;
    S->fb_addr = fb;
    ft8_ui_draw_frame(S, fb);
    (void)K->gfx.present(0u, FSX_V3_SCREEN_H);
}

static void ft8_core_step(void)
{
    uint32_t now_ms = ft8_app_now_ms();
    if (!S->radio_valid || (uint32_t)(now_ms - S->last_radio_poll_ms) >= 100u) {
        S->last_radio_poll_ms = now_ms;
        ft8_app_refresh_radio();
    }
    if (S->aud_task == 0u)
        pump_audio_rx_and_tx(S);

    process_input_events();

    now_ms = ft8_app_now_ms();
    service_slot_and_align(now_ms);

    if (S->toast_msg[0] && (int32_t)(now_ms - S->toast_until_ms) >= 0) {
        S->toast_msg[0] = '\0';
        S->ui_dirty = 1u;
    }

    /* Debounced SD config flush: coalesce rapid stepper taps during idle non-TX window. */
    if (S->cfg_dirty &&
        __atomic_load_n(&S->tx_phase, __ATOMIC_ACQUIRE) == FT8_TX_IDLE &&
        !ft8_dsp_worker_busy(S->dsp) &&
        (uint32_t)(now_ms - S->cfg_dirty_since_ms) >= 1500u) {
        S->cfg_dirty = 0u;
        (void)ft8_cfg_save(&S->cfg);
    }

    /* Dirty-driven redraw with 800 ms coalesced + proactive refresh during active decode:
     * keeps UI visibly alive and responsive to user input while avoiding ~127 ms per-station
     * uncached VRAM full-screen repaints preempting ft8-dec. */
    uint8_t worker_busy = (uint8_t)(ft8_dsp_worker_busy(S->dsp) ? 1u : 0u);
    if (S->prev_worker_busy && !worker_busy) {
        S->ui_dirty = 1u;
        S->ui_urgent = 1u;
    }
    S->prev_worker_busy = worker_busy;

    uint8_t cur_tx = __atomic_load_n(&S->tx_phase, __ATOMIC_ACQUIRE);
#if defined(FT8_TX_DIAG_LOG) && !defined(FT8_SIM_TEST)
    if ((cur_tx == FT8_TX_SENDING || cur_tx == FT8_TX_DRAINING) &&
        g_tx_diag_polls < 10u &&
        (uint32_t)(now_ms - g_tx_diag_last_poll_ms) >= 100u) {
        g_tx_diag_last_poll_ms = now_ms;
        ++g_tx_diag_polls;
        int32_t tst = (S->has_audio_tx && K->tx.state) ? K->tx.state() : -1;
        ft8_tx_diag_dump("POLL", tst, g_tx_diag_polls);
    }
#endif
    int tx_anim = (cur_tx == FT8_TX_SENDING || cur_tx == FT8_TX_DRAINING || S->align_state == ALIGN_WAIT);
    uint32_t draw_age = (uint32_t)(now_ms - S->last_draw_ms);
    int need_draw;
    if (worker_busy) {
        need_draw = S->ui_urgent || (draw_age >= FT8_DECODE_UI_THROTTLE_MS);
    } else {
        need_draw = S->ui_dirty || S->ui_urgent || (tx_anim && draw_age >= 200u);
    }
    if (S->running && need_draw) {
        S->ui_dirty = 0u;
        S->ui_urgent = 0u;
        ft8_core_render_and_present();
        S->last_draw_ms = ft8_app_now_ms();
    }
}

static void ft8_core_shutdown(void)
{
    if (!K || !S) return;

    if (S->has_audio_ring && K->audio.rx_ring_enable)
        (void)K->audio.rx_ring_enable(0u);

    /* Signal stop first so any in-flight decode or audio loop aborts immediately. */
    __atomic_store_n(&S->stop_req, 1, __ATOMIC_RELEASE);
    uint8_t prev_tx = __atomic_exchange_n(&S->tx_phase, FT8_TX_IDLE, __ATOMIC_ACQ_REL);
    if (prev_tx != FT8_TX_IDLE ||
        (S->has_audio_tx && K->tx.state && K->tx.state() != FSX_V3_TX_IDLE)) {
        if (S->has_audio_tx && K->tx.abort)
            K->tx.abort();
    }

    if (S->aud_task != 0u && K->rtos.task_request_stop)
        (void)K->rtos.task_request_stop(S->aud_task);
    if (S->dec_task != 0u && K->rtos.task_request_stop)
        (void)K->rtos.task_request_stop(S->dec_task);
    if (S->aud_flg != 0u && K->rtos.flg_set)
        (void)K->rtos.flg_set(S->aud_flg, FT8_AUD_FLG_WAKE | FT8_AUD_FLG_STOP);
    if (S->dec_flg != 0u && K->rtos.flg_set)
        (void)K->rtos.flg_set(S->dec_flg, FT8_DEC_FLG_WAKE | FT8_DEC_FLG_STOP);

    int aud_joined = (S->aud_task == 0u);
    int dec_joined = (S->dec_task == 0u);
    if (!aud_joined && K->rtos.task_wait)
        aud_joined = (K->rtos.task_wait(S->aud_task, 5000u) == FSX_V3_OK);
    if (!dec_joined && K->rtos.task_wait)
        dec_joined = (K->rtos.task_wait(S->dec_task, 5000u) == FSX_V3_OK);

    if (K->input.encoder_claim)
        (void)K->input.encoder_claim(0u);
    if (K->input.set_key_passthrough)
        (void)K->input.set_key_passthrough(0u);
    if (K->input.set_back_mode)
        (void)K->input.set_back_mode(FSX_V3_BACK_MODE_EXIT);

    /* Never touch shared SD/sync/leases or null S/K if a worker task failed to join. */
    if (aud_joined && dec_joined) {
        (void)tx_wait_or_clear_idle(500u);
        if (S->tx_split_active) {
            (void)ft8_app_radio_set_split(0, S->tx_split_rx_hz);
            S->tx_split_active = 0u;
        }
        if (S->cfg_dirty) {
            (void)ft8_cfg_save(&S->cfg);
            S->cfg_dirty = 0u;
        }
#if FT8_HAS_JS8
        js8_dict_cache_reset();
#endif
        if (S->aud_flg != 0u && K->rtos.flg_delete)   (void)K->rtos.flg_delete(S->aud_flg);
        if (S->dec_flg != 0u && K->rtos.flg_delete)   (void)K->rtos.flg_delete(S->dec_flg);
        if (S->state_sem != 0u && K->rtos.sem_delete) (void)K->rtos.sem_delete(S->state_sem);
        release_all_leases();
        S = NULL;
        K = NULL;
    }
}

/* ============================================================================
 * FSX V3.0.1 Entry Point
 * ============================================================================ */

int app_main(const fsx_v3_ctx *k)
{
    int rc = ft8_core_init(k, 1);
    if (rc != FSX_V3_OK)
        return rc;

    /* Drain any residual touch from launcher icon tap (max 80 ms) */
    if (k->input.poll_touch && k->time.delay_ticks) {
        int32_t tx = 0, ty = 0;
        for (int i = 0; i < 8; ++i) {
            if (k->input.poll_touch(&tx, &ty) == 0u)
                break;
            k->time.delay_ticks(1);
        }
    }

    ft8_core_render_and_present();
    S->last_draw_ms = ft8_app_now_ms();
    S->ui_dirty = 0u;
    S->ui_urgent = 0u;

    while (S->running && (!k->sys.exit_requested || k->sys.exit_requested() == 0u)) {
        ft8_core_step();
        if (S->running && k->time.delay_ticks)
            k->time.delay_ticks(2); /* ~20 ms frame cadence */
    }

    ft8_core_shutdown();
    return FSX_V3_OK;
}

/* ============================================================================
 * Host Simulator / Verifier Harness Exports
 * ============================================================================ */

#ifdef FT8_SIM_TEST
int ft8_sim_init(const fsx_v3_ctx *k)
{
    int rc = ft8_core_init(k, 0);
    if (rc == FSX_V3_OK) {
        ft8_core_render_and_present();
        S->last_draw_ms = ft8_app_now_ms();
        S->ui_dirty = 0u;
        S->ui_urgent = 0u;
    }
    return rc;
}

void ft8_sim_step(void)
{
    if (K && S && S->running)
        ft8_core_step();
}

void ft8_sim_draw(uint32_t fb)
{
    if (!K || !S) return;
    S->fb_addr = fb;
    ft8_ui_draw_frame(S, fb);
}

void ft8_sim_shutdown(void)
{
    ft8_core_shutdown();
}

void ft8_sim_set_lang(uint32_t lang)
{
    if (!S) return;
    S->lang = (lang == FSX_V3_LANG_ZH) ? FSX_V3_LANG_ZH : FSX_V3_LANG_EN;
    S->is_zh = (S->lang == FSX_V3_LANG_ZH) ? 1u : 0u;
    S->ui_dirty = 1u;
}

unsigned ft8_sim_decode_count(int col)
{
    if (!S || col < 0 || col > 1) return 0u;
    unsigned cnt = 0u;
    for (unsigned i = S->slot_last_start[col]; i < S->slot_total[col]; ++i)
        if (!S->slot_rows[col][i].is_sep)
            ++cnt;
    return cnt;
}

int ft8_sim_decode_row(int col, unsigned idx, char *out_text, size_t cap, int *out_snr, unsigned *out_hz)
{
    if (!S || col < 0 || col > 1) return -1;
    unsigned seen = 0u;
    for (unsigned i = S->slot_last_start[col]; i < S->slot_total[col]; ++i) {
        const struct ft8_rx_row *r = &S->slot_rows[col][i];
        if (r->is_sep) continue;
        if (seen++ == idx) {
            if (out_text && cap) ft8_rt_strlcpy(out_text, r->text, cap);
            if (out_snr) *out_snr = r->snr_db;
            if (out_hz) *out_hz = r->frequency_hz;
            return 0;
        }
    }
    return -1;
}

void ft8_sim_inject_rx(const char *text, int snr_db, unsigned hz, int parity)
{
    if (!K || !S || !text || !text[0]) return;
    struct ft8_rx_row r;
    ft8_rt_memset(&r, 0, sizeof(r));
    ft8_rt_strlcpy(r.text, text, sizeof(r.text));
    r.snr_db = (int8_t)snr_db;
    r.frequency_hz = (uint16_t)hz;
    r.slot_parity = (uint8_t)(parity & 1);
    r.distance_km = FT8_DISTANCE_UNKNOWN;

    size_t offs[4] = { 0u, 0u, 0u, 0u };
    char tok[4][14];
    ft8_rt_memset(tok, 0, sizeof(tok));
    int nt = 0;
    const char *p = r.text;
    while (*p && nt < 4) {
        while (*p == ' ') p++;
        if (!*p) break;
        offs[nt] = (size_t)(p - r.text);
        size_t j = 0u;
        while (*p && *p != ' ' && j + 1u < sizeof(tok[0]))
            tok[nt][j++] = *p++;
        tok[nt][j] = '\0';
        nt++;
    }
    if (nt >= 2 && ft8_rt_strcmp(tok[0], "CQ") == 0) {
        r.is_cq = 1u;
        int snd_i = (nt == 4 || (nt == 3 && (ft8_rt_strcmp(tok[1], "DX") == 0 || ft8_rt_strcmp(tok[1], "POTA") == 0))) ? 2 : 1;
        r.sender = (uint8_t)offs[snd_i];
        if (snd_i + 1 < nt && ft8_rt_strcmp(tok[snd_i + 1], "RR73") != 0 && ft8_loc_parse(tok[snd_i + 1]))
            ft8_rt_strlcpy(r.grid, tok[snd_i + 1], sizeof(r.grid));
    } else if (nt >= 2) {
        r.recipient = (uint8_t)offs[0];
        r.sender = (uint8_t)offs[1];
        if (nt >= 3) {
            if (ft8_rt_strcmp(tok[2], "RR") == 0 || ft8_rt_strcmp(tok[2], "RRR") == 0 || ft8_rt_strcmp(tok[2], "RR73") == 0)
                r.is_rr_or_73 = 1u;
            else if (ft8_loc_parse(tok[2]))
                ft8_rt_strlcpy(r.grid, tok[2], sizeof(r.grid));
        }
    }

    ft8_app_refresh_radio();
    uint32_t my_loc = ft8_loc_parse(S->cfg.my_grid);
    enrich_row_meta(&r, S->radio.vfo_a_hz, my_loc);
    uint8_t col = r.slot_parity & 1u;
    append_col_row(col, &r);
    append_wide_row(&r);
    auto_qso_on_decode(&r, &S->radio);
    full_queue_consider_row(&r, S->radio.vfo_a_hz);
    full_queue_prune(S->radio.vfo_a_hz);
    if (S->full_enabled && S->auto_state != AUTO_ACTIVE && S->full_count > 0u &&
        S->tx_phase != FT8_TX_SENDING && S->tx_phase != FT8_TX_DRAINING) {
        full_auto_dispatch();
    }
    S->ui_dirty = 1u;
}

int      ft8_sim_running(void)        { return S ? (int)S->running : 0; }
int      ft8_sim_mode(void)           { return S ? (int)S->mode : -1; }
int      ft8_sim_cur_page(void)       { return S ? (int)S->cur_page : 0; }
int      ft8_sim_tx_phase(void)       { return S ? (int)S->tx_phase : -1; }
int      ft8_sim_auto_state(void)     { return S ? (int)S->auto_state : -1; }
int      ft8_sim_full_enabled(void)   { return S ? (int)S->full_enabled : 0; }
int      ft8_sim_full_count(void)     { return S ? (int)S->full_count : 0; }
int      ft8_sim_full_done(void)      { return S ? (int)S->full_done : 0; }
int      ft8_sim_deep_enabled(void)   { return S ? (int)S->deep_decode : 0; }
int      ft8_sim_deep_avail(void)     { return S ? ft8_dsp_deep_available(S->dsp) : 0; }
int      ft8_sim_band_popup(void)     { return S ? (int)S->band_popup_open : 0; }
int      ft8_sim_popup_id(void)       { return S ? (int)S->popup_id : 0; }
int      ft8_sim_kb_target(void)      { return S ? (int)S->kb_target : 0; }
int      ft8_sim_log_count(void)      { return S ? (int)S->total_logged : 0; }
int      ft8_sim_worked_check(const char *call, uint64_t hz) { return ft8_log_is_worked(call, hz); }
int      ft8_sim_split_seen(void)     { return S ? (int)S->tx_split_seen_ever : 0; }
int      ft8_sim_split_active(void)   { return S ? (int)S->tx_split_active : 0; }
unsigned ft8_sim_rx_hz(void)          { return S ? (unsigned)S->rx_offset_hz : 0u; }
unsigned ft8_sim_tx_hz(void)          { return S ? (unsigned)S->cfg.tx_offset_hz : 0u; }
unsigned ft8_sim_filter_hz(void)      { return (unsigned)g_sim_filter_hz; }
unsigned ft8_sim_sample_rate(void)    { return (unsigned)g_sim_sample_rate; }
uint32_t ft8_sim_decode_runs(void)    { return S ? __atomic_load_n(&S->decode_runs, __ATOMIC_ACQUIRE) : 0u; }
uint64_t ft8_sim_utc_ms(void)
{
    fsx_v3_time_sync_t ts;
    if (ft8_app_get_utc_sync(&ts) != 0) return 0ull;
    return u64_divmod_u32(ts.utc_us, 1000u, NULL);
}
size_t         ft8_sim_tx_capture_count(void) { return g_sim_tx_count; }
const int16_t *ft8_sim_tx_capture_ptr(void)   { return g_sim_tx_pcm; }
const char    *ft8_sim_dx_call(void)          { return S ? S->dx_call : ""; }
const char    *ft8_sim_my_call(void)          { return S ? S->cfg.my_call : ""; }
const char    *ft8_sim_tx_text(void)          { return S ? S->tx_text : ""; }
const char    *ft8_sim_toast_msg(void)        { return S ? S->toast_msg : ""; }
void           ft8_sim_set_deep(int on)       { if (S) { S->deep_decode = on ? 1u : 0u; S->cfg.deep_decode = S->deep_decode; } }
void           ft8_sim_set_my_call(const char *call) { if (S && call) ft8_rt_strlcpy(S->cfg.my_call, call, sizeof(S->cfg.my_call)); }
void           ft8_sim_set_js8_text(const char *txt) { if (S && txt) ft8_rt_strlcpy(S->js8_text, txt, sizeof(S->js8_text)); }
void           ft8_sim_arm_tx(unsigned sel)   { if (S) ft8_app_arm_tx(sel); }
void           ft8_sim_halt_tx(void)          { if (S) ft8_app_halt_tx(); }
size_t         ft8_sim_fast_pool_avail(void)  { return (S && S->has_fast_pool) ? ft8_tlsf_avail(&S->fast_pool) : 0u; }
size_t         ft8_sim_fast_pool_used(void)   { return (S && S->has_fast_pool) ? ft8_tlsf_used(&S->fast_pool) : 0u; }
int            ft8_sim_ptr_in_fast(const void *p) { return (S && S->has_fast_pool && p) ? ptr_in_pool(&S->fast_pool, p) : 0; }
int            ft8_sim_deep_in_fast(void)
{
    extern int ft8_dsp_sim_deep_in_fast(const struct ft8_dsp_ctx *d);
    return (S && S->dsp) ? ft8_dsp_sim_deep_in_fast(S->dsp) : 0;
}
void           ft8_sim_set_worker_busy(int busy)
{
    extern void ft8_dsp_sim_set_worker_busy(struct ft8_dsp_ctx *d, int busy);
    if (S && S->dsp)
        ft8_dsp_sim_set_worker_busy(S->dsp, busy);
}
void           ft8_sim_mark_ui_dirty(void)    { if (S) S->ui_dirty = 1u; }
#endif

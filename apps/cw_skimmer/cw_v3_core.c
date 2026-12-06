#include "cw_v3_app.h"

#include <stdarg.h>

const fsx_v3_ctx *K = NULL;
struct cw_app *S = NULL;

/* Static cacheable B0 BSS arenas (zero heap / zero uncached VRAM for DSP!) */
static struct cw_app     g_app;
static struct cw_skimmer g_skimmer;
static int16_t           g_rx_ring[CW_RX_RING_CAP];
static uint8_t           g_wf_ring[CW_AF_WF_MAX_W * CW_WF_BINS];
static uint8_t           g_rf_wf_ring[CW_RF_WF_MAX_W * CW_RF_WF_H];
static uint16_t          g_blit_buf[CW_BLIT_STRIP_W * CW_BLIT_STRIP_H];

static const uint8_t TX_WPM_PRESETS[CW_WPM_PRESET_COUNT] = {
    12u, 15u, 18u, 20u, 24u, 28u
};

static const struct {
    uint8_t     ss_code;
    uint32_t    span_hz;
    const char *lbl;
} RF_SPANS[CW_RF_SPAN_COUNT] = {
    { 2u,   5000u, "5k"   },
    { 3u,  10000u, "10k"  },
    { 4u,  20000u, "20k"  },
    { 5u,  50000u, "50k"  },
    { 6u, 100000u, "100k" },
};

static const uint16_t CW_SH_TABLE[22] = {
    500u, 50u, 100u, 150u, 200u, 250u, 300u, 350u, 400u, 450u, 500u,
    600u, 800u, 1200u, 1400u, 1700u, 2000u, 2400u, 3000u, 3200u, 3500u, 4000u
};

#define M_ENC(len, pat) ((uint16_t)(((len) << 8) | (pat)))
static const struct {
    char     ch;
    uint16_t code;
} MORSE_U16[] = {
    {'A', M_ENC(2, 2)},  {'B', M_ENC(4, 1)},  {'C', M_ENC(4, 5)},  {'D', M_ENC(3, 1)},
    {'E', M_ENC(1, 0)},  {'F', M_ENC(4, 4)},  {'G', M_ENC(3, 3)},  {'H', M_ENC(4, 0)},
    {'I', M_ENC(2, 0)},  {'J', M_ENC(4, 14)}, {'K', M_ENC(3, 5)},  {'L', M_ENC(4, 2)},
    {'M', M_ENC(2, 3)},  {'N', M_ENC(2, 1)},  {'O', M_ENC(3, 7)},  {'P', M_ENC(4, 6)},
    {'Q', M_ENC(4, 11)}, {'R', M_ENC(3, 2)},  {'S', M_ENC(3, 0)},  {'T', M_ENC(1, 1)},
    {'U', M_ENC(3, 4)},  {'V', M_ENC(4, 8)},  {'W', M_ENC(3, 6)},  {'X', M_ENC(4, 9)},
    {'Y', M_ENC(4, 13)}, {'Z', M_ENC(4, 3)},  {'0', M_ENC(5, 31)}, {'1', M_ENC(5, 30)},
    {'2', M_ENC(5, 28)}, {'3', M_ENC(5, 24)}, {'4', M_ENC(5, 16)}, {'5', M_ENC(5, 0)},
    {'6', M_ENC(5, 1)},  {'7', M_ENC(5, 3)},  {'8', M_ENC(5, 7)},  {'9', M_ENC(5, 15)},
    {'/', M_ENC(5, 9)},  {'?', M_ENC(6, 12)}, {'.', M_ENC(6, 42)}, {',', M_ENC(6, 51)},
    {'-', M_ENC(6, 33)}, {'+', M_ENC(5, 10)}, {'=', M_ENC(5, 17)}, {'@', M_ENC(6, 22)},
};

#ifdef CW_SIM_TEST
enum { CW_SIM_TX_CAP = 131072u };
static int16_t  g_sim_tx_pcm[CW_SIM_TX_CAP];
static size_t   g_sim_tx_count = 0u;
static char     g_sim_hw_cw_text[CW_TX_MAX_CHARS + 1];
static uint8_t  g_sim_hw_cw_wpm = 0u;
static uint32_t g_sim_hw_send_count = 0u;
static uint32_t g_sim_hw_abort_count = 0u;
#endif

/* ---- Freestanding libc-free utilities ---------------------------------- */

void cw_memset(void *dst, int val, size_t n)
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
}

void cw_memcpy(void *dst, const void *src, size_t n)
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
}

#if defined(__arm__) && !defined(CW_SIM_TEST)
void *memset(void *dst, int val, size_t n)
{
    cw_memset(dst, val, n);
    return dst;
}
void *memcpy(void *dst, const void *src, size_t n)
{
    cw_memcpy(dst, src, n);
    return dst;
}
void __aeabi_memcpy(void *dst, const void *src, size_t n) { cw_memcpy(dst, src, n); }
void __aeabi_memcpy4(void *dst, const void *src, size_t n) { cw_memcpy(dst, src, n); }
void __aeabi_memcpy8(void *dst, const void *src, size_t n) { cw_memcpy(dst, src, n); }
void __aeabi_memset(void *dst, size_t n, int val) { cw_memset(dst, val, n); }
void __aeabi_memset4(void *dst, size_t n, int val) { cw_memset(dst, val, n); }
void __aeabi_memset8(void *dst, size_t n, int val) { cw_memset(dst, val, n); }
void __aeabi_memclr(void *dst, size_t n) { cw_memset(dst, 0, n); }
void __aeabi_memclr4(void *dst, size_t n) { cw_memset(dst, 0, n); }
void __aeabi_memclr8(void *dst, size_t n) { cw_memset(dst, 0, n); }
#endif

size_t cw_strlen(const char *s)
{
    size_t n = 0u;
    while (s && s[n])
        ++n;
    return n;
}

int cw_strcmp(const char *a, const char *b)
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

size_t cw_strlcpy(char *dst, const char *src, size_t cap)
{
    size_t slen = cw_strlen(src);
    if (!dst || cap == 0u)
        return slen;
    size_t n = (slen < cap - 1u) ? slen : (cap - 1u);
    if (n > 0u)
        cw_memcpy(dst, src, n);
    dst[n] = '\0';
    return slen;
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
    uint64_t q = 0ull;
    uint64_t r = 0ull;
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

int cw_snprintf(char *buf, size_t cap, const char *fmt, ...)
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
        int left = 0, plus = 0, width = 0, lmod = 0;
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
        if (*p == 'l') {
            lmod = 1;
            ++p;
            if (*p == 'l') {
                lmod = 2;
                ++p;
            }
        }
        char spec = *p;
        if (!spec)
            break;
        if (spec == 's') {
            const char *s = va_arg(ap, const char *);
            if (!s) s = "(null)";
            size_t slen = cw_strlen(s);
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
        } else if (spec == 'c') {
            fmt_out_ch(buf, cap, &pos, (char)va_arg(ap, int));
        } else if (spec == 'd' || spec == 'i') {
            int64_t sv = (lmod == 2) ? va_arg(ap, long long)
                       : (lmod == 1) ? (int64_t)va_arg(ap, long)
                                     : (int64_t)va_arg(ap, int);
            int neg = (sv < 0);
            uint64_t uv = neg ? ((uint64_t)(-(sv + 1)) + 1ull) : (uint64_t)sv;
            fmt_uint(buf, cap, &pos, uv, 10u, 0, neg, plus, width, pad, left);
        } else if (spec == 'u' || spec == 'x' || spec == 'X') {
            uint64_t uv = (lmod == 2) ? va_arg(ap, unsigned long long)
                        : (lmod == 1) ? (uint64_t)va_arg(ap, unsigned long)
                                      : (uint64_t)va_arg(ap, unsigned int);
            fmt_uint(buf, cap, &pos, uv, (spec == 'u') ? 10u : 16u,
                     spec == 'X', 0, 0, width, pad, left);
        } else {
            fmt_out_ch(buf, cap, &pos, spec);
        }
    }
    va_end(ap);
    if (buf && cap > 0u)
        buf[(pos < cap) ? pos : (cap - 1u)] = '\0';
    return (int)pos;
}

/* ---- Core sync, time, beep & radio helpers ----------------------------- */

int cw_app_lock(void)
{
    if (K && S && S->state_sem != 0u && K->rtos.sem_wait)
        return (K->rtos.sem_wait(S->state_sem, 250u) == FSX_V3_OK) ? 1 : 0;
    return 1;
}

void cw_app_unlock(int locked)
{
    if (locked && K && S && S->state_sem != 0u && K->rtos.sem_signal)
        (void)K->rtos.sem_signal(S->state_sem);
}

uint32_t cw_app_now_ms(void)
{
    if (!K)
        return 0u;
    if (K->utc.version > 0u && K->utc.now_ms)
        return K->utc.now_ms();
    if (K->time.uptime_ticks)
        return K->time.uptime_ticks() * 10u;
    return 0u;
}

void cw_app_beep(uint32_t beep_type)
{
    if (K && K->input.beep)
        (void)K->input.beep(beep_type);
}

static uint8_t bcd_to_u8(uint8_t b)
{
    return (uint8_t)(((b >> 4) & 0x0Fu) * 10u + (b & 0x0Fu));
}

int cw_app_get_utc_hms(uint8_t *h, uint8_t *m, uint8_t *s)
{
    if (!K)
        return 0;
    if (K->utc.version > 0u && K->utc.get_utc_sync) {
        fsx_v3_time_sync_t ts;
        cw_memset(&ts, 0, sizeof(ts));
        if (K->utc.get_utc_sync(&ts) == FSX_V3_OK && ts.utc_us > 0ull) {
            uint32_t rem_us = 0u;
            uint64_t total_sec = u64_divmod_u32(ts.utc_us, 1000000u, &rem_us);
            uint32_t sod = 0u;
            (void)u64_divmod_u32(total_sec, 86400u, &sod);
            if (h) *h = (uint8_t)(sod / 3600u);
            if (m) *m = (uint8_t)((sod % 3600u) / 60u);
            if (s) *s = (uint8_t)(sod % 60u);
            return 1;
        }
    }
    if (K->time.rtc_bcd) {
        uint8_t bcd[7];
        cw_memset(bcd, 0, sizeof(bcd));
        if (K->time.rtc_bcd(bcd) != 0u) {
            uint8_t hh = bcd_to_u8(bcd[4]);
            uint8_t mm = bcd_to_u8(bcd[5]);
            uint8_t ss = bcd_to_u8(bcd[6]);
            if (hh < 24u && mm < 60u && ss < 60u) {
                if (h) *h = hh;
                if (m) *m = mm;
                if (s) *s = ss;
                return 1;
            }
        }
    }
    return 0;
}

static void read_radio_state(fsx_v3_radio_state_ex_t *out)
{
    cw_memset(out, 0, sizeof(*out));
    out->vfo_a_hz = 14025000ull;
    out->vfo_b_hz = 7025000ull;
    out->tx_vfo_hz = 14025000ull;
    out->filter_hz = 500u;
    out->cw_pitch_hz = 700u;
    out->swr_x100 = 110u;
    out->mode = FSX_V3_MODE_CW_U;
    out->cw_wpm = 20u;
    out->vdd_deci_volts = 120u;
    cw_strlcpy(out->my_call, "FTX1", sizeof(out->my_call));

    if (!K)
        return;
    if (K->radio.get_state_ex && K->radio.get_state_ex(out) == FSX_V3_OK)
        return;
    if (K->radio.snapshot) {
        fsx_v3_radio_state_t snap;
        cw_memset(&snap, 0, sizeof(snap));
        if (K->radio.snapshot(&snap) != 0u && snap.valid) {
            out->vfo_a_hz = snap.main_freq_hz ? (uint64_t)snap.main_freq_hz : 14025000ull;
            out->vfo_b_hz = snap.sub_freq_hz ? (uint64_t)snap.sub_freq_hz : 7025000ull;
            out->active_vfo = snap.active_vfo ? 1u : 0u;
            out->tx_vfo_hz = out->active_vfo ? out->vfo_b_hz : out->vfo_a_hz;
            out->is_tx = snap.tx_active ? 1u : 0u;
            uint8_t m = out->active_vfo ? snap.sub_mode : snap.main_mode;
            out->mode = (m < 12u) ? m : FSX_V3_MODE_CW_U;
            out->s_meter_raw = out->active_vfo ? snap.sub_s_raw : snap.main_s_raw;
            out->s_dbm = (int16_t)(-127 + (int)(out->s_meter_raw / 2u));
        }
    }
}

void cw_app_refresh_radio(void)
{
    if (!S)
        return;
    read_radio_state(&S->radio);
    S->radio_valid = 1u;
}

static uint64_t active_vfo_hz(const fsx_v3_radio_state_ex_t *rs)
{
    return rs->active_vfo ? rs->vfo_b_hz : rs->vfo_a_hz;
}

/* ---- Persistent config & log storage (short-lived handles <= 1 open) --- */

struct cw_cfg_blob {
    uint32_t         magic;
    uint16_t         schema_ver;
    uint16_t         payload_sz;
    uint32_t         crc32;
    struct cw_config cfg;
};

static uint32_t crc32_calc(const void *data, size_t len)
{
    const uint8_t *p = (const uint8_t *)data;
    uint32_t c = 0xFFFFFFFFu;
    for (size_t i = 0u; i < len; ++i) {
        c ^= p[i];
        for (int b = 0; b < 8; ++b)
            c = (c & 1u) ? ((c >> 1) ^ 0xEDB88320u) : (c >> 1);
    }
    return ~c;
}

static void init_default_cfg(struct cw_config *c)
{
    cw_memset(c, 0, sizeof(*c));
    c->magic = CW_APP_MAGIC;
    c->tx_tone_hz = 700u;
    c->tx_wpm_idx = 3u; /* 20 WPM */
    c->tx_follow_ch = 0u;
    c->gain_mode = 0u;
    c->view_mode = CW_VIEW_DUAL;
    c->rf_span_idx = 1u; /* 10 kHz */
    c->rf_snap = 1u;
}

static void ensure_data_dirs(void)
{
    if (!K || !K->fs.mkdir)
        return;
    (void)K->fs.mkdir(CW_DATA_ROOT_APP);
    (void)K->fs.mkdir(CW_DATA_ROOT_DATA);
    (void)K->fs.mkdir(CW_DATA_DIR);
}

static __attribute__((noinline)) int cw_cfg_load(struct cw_config *cfg)
{
    if (!K || !cfg || !K->fs.open || !K->fs.read || !K->fs.close)
        return -1;
    if (K->fs.mounted && K->fs.mounted() == 0u)
        return -1;
    fsx_v3_file_t f = K->fs.open(CW_CFG_PATH, "rb");
    if (f == 0u)
        return -1;
    struct cw_cfg_blob blob;
    uint32_t got = 0u;
    int32_t rc = K->fs.read(f, &blob, (uint32_t)sizeof(blob), &got);
    (void)K->fs.close(f);
    if (rc != FSX_V3_OK || got != (uint32_t)sizeof(blob))
        return -1;
    if (blob.magic != CW_APP_MAGIC || blob.schema_ver != CW_CFG_SCHEMA_VER ||
        blob.payload_sz != (uint16_t)sizeof(struct cw_config))
        return -1;
    if (crc32_calc(&blob.cfg, sizeof(blob.cfg)) != blob.crc32)
        return -1;

    *cfg = blob.cfg;
    if (cfg->tx_tone_hz < 300u || cfg->tx_tone_hz > 2700u)
        cfg->tx_tone_hz = 700u;
    if (cfg->tx_wpm_idx >= CW_WPM_PRESET_COUNT)
        cfg->tx_wpm_idx = 3u;
    cfg->gain_mode &= 3u;
    if (cfg->view_mode >= CW_VIEW_COUNT)
        cfg->view_mode = CW_VIEW_DUAL;
    if (cfg->rf_span_idx >= CW_RF_SPAN_COUNT)
        cfg->rf_span_idx = 1u;
    cfg->rf_snap = cfg->rf_snap ? 1u : 0u;
    cfg->tx_text[CW_TX_MAX_CHARS] = '\0';
    return 0;
}

static __attribute__((noinline)) int cw_cfg_save(const struct cw_config *cfg)
{
    if (!K || !cfg || !K->fs.open || !K->fs.write || !K->fs.close)
        return -1;
    if (K->fs.mounted && K->fs.mounted() == 0u)
        return -1;
    ensure_data_dirs();

    struct cw_cfg_blob blob;
    blob.magic = CW_APP_MAGIC;
    blob.schema_ver = CW_CFG_SCHEMA_VER;
    blob.payload_sz = (uint16_t)sizeof(struct cw_config);
    blob.cfg = *cfg;
    blob.crc32 = crc32_calc(&blob.cfg, sizeof(blob.cfg));

    if (K->fs.rename) {
        fsx_v3_file_t f = K->fs.open(CW_CFG_TMP_PATH, "wb");
        if (f != 0u) {
            uint32_t wr = 0u;
            int32_t wrc = K->fs.write(f, &blob, (uint32_t)sizeof(blob), &wr);
            int32_t crc = K->fs.close(f);
            if (wrc == FSX_V3_OK && wr == (uint32_t)sizeof(blob) && crc == FSX_V3_OK) {
                if (K->fs.remove)
                    (void)K->fs.remove(CW_CFG_PATH);
                if (K->fs.rename(CW_CFG_TMP_PATH, CW_CFG_PATH) == FSX_V3_OK)
                    return 0;
            }
            if (K->fs.remove)
                (void)K->fs.remove(CW_CFG_TMP_PATH);
        }
    }

    fsx_v3_file_t f = K->fs.open(CW_CFG_PATH, "wb");
    if (f == 0u)
        return -1;
    uint32_t wr = 0u;
    int32_t wrc = K->fs.write(f, &blob, (uint32_t)sizeof(blob), &wr);
    int32_t crc = K->fs.close(f);
    return (wrc == FSX_V3_OK && wr == (uint32_t)sizeof(blob) && crc == FSX_V3_OK) ? 0 : -1;
}

/* ---- Morse & CW TX helpers --------------------------------------------- */

uint16_t cw_morse_code_of(char c)
{
    if (c >= 'a' && c <= 'z')
        c = (char)(c - ('a' - 'A'));
    for (size_t i = 0u; i < sizeof(MORSE_U16) / sizeof(MORSE_U16[0]); ++i) {
        if (MORSE_U16[i].ch == c)
            return MORSE_U16[i].code;
    }
    return 0u;
}

void cw_sanitize_text(char *dst, const char *src, size_t cap)
{
    if (!dst || !cap)
        return;
    size_t out = 0u;
    int prev_sp = 1;
    for (size_t i = 0u; src && src[i] && out + 1u < cap; ++i) {
        char c = src[i];
        if (c >= 'a' && c <= 'z')
            c = (char)(c - ('a' - 'A'));
        if (c == ' ') {
            if (!prev_sp) {
                dst[out++] = ' ';
                prev_sp = 1;
            }
        } else if (cw_morse_code_of(c)) {
            dst[out++] = c;
            prev_sp = 0;
        }
    }
    if (out && dst[out - 1u] == ' ')
        --out;
    dst[out] = '\0';
}

uint16_t cw_app_current_tx_hz(void)
{
    if (!S)
        return 700u;
    if (S->cfg.tx_follow_ch && S->slots[S->selected_slot].active &&
        S->slots[S->selected_slot].hz >= 150u && S->slots[S->selected_slot].hz <= 2900u)
        return S->slots[S->selected_slot].hz;
    uint16_t hz = S->cfg.tx_tone_hz;
    if (hz < 300u) hz = 300u;
    if (hz > 2700u) hz = 2700u;
    return hz;
}

uint32_t cw_app_current_tx_wpm(void)
{
    if (!S)
        return 20u;
    return TX_WPM_PRESETS[S->cfg.tx_wpm_idx % CW_WPM_PRESET_COUNT];
}

uint32_t cw_app_rf_span_hz(uint8_t span_idx)
{
    if (span_idx >= CW_RF_SPAN_COUNT)
        span_idx = 1u;
    return RF_SPANS[span_idx].span_hz;
}

const char *cw_app_rf_span_label(uint8_t span_idx)
{
    if (span_idx >= CW_RF_SPAN_COUNT)
        span_idx = 1u;
    return RF_SPANS[span_idx].lbl;
}

/* ---- Toast helpers ----------------------------------------------------- */

void cw_app_toast(const char *msg, uint32_t duration_ms)
{
    if (!S || !msg)
        return;
    cw_strlcpy(S->toast_msg, msg, sizeof(S->toast_msg));
    S->toast_until_ms = cw_app_now_ms() + duration_ms;
    S->ui_dirty = 1u;
}

void cw_app_toast_id(uint8_t toast_id, uint32_t arg, uint32_t duration_ms)
{
    if (!S)
        return;
    char msg[64];
    msg[0] = '\0';
    cw_ui_format_toast(toast_id, arg, msg, sizeof(msg));
    if (msg[0])
        cw_app_toast(msg, duration_ms);
}

/* ---- RF Waterfall & CAT Scope helpers ---------------------------------- */

static void cw_rf_clear_locked(void)
{
    if (S->rf_wf_ring)
        cw_memset(S->rf_wf_ring, 0, (size_t)CW_RF_WF_MAX_W * CW_RF_WF_H);
    cw_memset(S->rf_spec_live, 0, sizeof(S->rf_spec_live));
    S->rf_wf_head = 0u;
}

static void cw_rf_shift_vfo_locked(uint64_t new_vfo_hz)
{
    if (!S->rf_wf_ring || !S->rf_last_vfo_hz || new_vfo_hz == S->rf_last_vfo_hz) {
        S->rf_last_vfo_hz = new_vfo_hz;
        return;
    }
    int64_t df = (int64_t)new_vfo_hz - (int64_t)S->rf_last_vfo_hz;
    uint32_t span = cw_app_rf_span_hz(S->rf_span_idx);
    S->rf_last_vfo_hz = new_vfo_hz;
    if (df >= (int64_t)(span / 2u) || df <= -(int64_t)(span / 2u)) {
        cw_rf_clear_locked();
        return;
    }
    int64_t abs_df = (df >= 0) ? df : -df;
    uint32_t dy_u = (uint32_t)u64_divmod_u32(
        (uint64_t)abs_df * (uint64_t)(CW_RF_WF_H - 1u) + (uint64_t)(span / 2u),
        span, NULL);
    int dy = (df >= 0) ? (int)dy_u : -(int)dy_u;
    if (dy == 0)
        return;
    if (dy >= (int)CW_RF_WF_H || dy <= -(int)CW_RF_WF_H) {
        cw_rf_clear_locked();
        return;
    }
    for (int col = 0; col < (int)CW_RF_WF_MAX_W; ++col) {
        uint8_t *c = S->rf_wf_ring + (size_t)col * CW_RF_WF_H;
        if (dy > 0) {
            for (int r = (int)CW_RF_WF_H - 1; r >= dy; --r)
                c[r] = c[r - dy];
            for (int r = 0; r < dy; ++r)
                c[r] = 0u;
        } else {
            int s = -dy;
            for (int r = 0; r < (int)CW_RF_WF_H - s; ++r)
                c[r] = c[r + s];
            for (int r = (int)CW_RF_WF_H - s; r < (int)CW_RF_WF_H; ++r)
                c[r] = 0u;
        }
    }
    if (dy > 0) {
        for (int r = (int)CW_RF_WF_H - 1; r >= dy; --r)
            S->rf_spec_live[r] = S->rf_spec_live[r - dy];
        for (int r = 0; r < dy; ++r)
            S->rf_spec_live[r] = 0u;
    } else {
        int s = -dy;
        for (int r = 0; r < (int)CW_RF_WF_H - s; ++r)
            S->rf_spec_live[r] = S->rf_spec_live[r + s];
        for (int r = (int)CW_RF_WF_H - s; r < (int)CW_RF_WF_H; ++r)
            S->rf_spec_live[r] = 0u;
    }
}

static void cw_send_scope_span_cat(uint8_t span_idx)
{
    if (!K || !S || !S->has_cat_rpc || !K->radio.cat_rpc || span_idx >= CW_RF_SPAN_COUNT)
        return;
    char cmd[12];
    cmd[0] = 'S'; cmd[1] = 'S'; cmd[2] = '0'; cmd[3] = '5';
    cmd[4] = (char)('0' + RF_SPANS[span_idx].ss_code);
    cmd[5] = '0'; cmd[6] = '0'; cmd[7] = '0'; cmd[8] = '0';
    cmd[9] = ';'; cmd[10] = '\0';
    (void)K->radio.cat_rpc(cmd, NULL, 0u, 0u);
}

static void cw_send_scope_center_cat(void)
{
    if (!K || !S || !S->has_cat_rpc || !K->radio.cat_rpc)
        return;
    (void)K->radio.cat_rpc("SS0640000;", NULL, 0u, 0u);
}

/* ---- Control actions --------------------------------------------------- */

void cw_app_set_view_mode(uint8_t mode)
{
    if (!S)
        return;
    if (!S->has_scope || mode >= CW_VIEW_COUNT)
        mode = CW_VIEW_DUAL;
    if (S->view_mode == mode)
        return;
    S->view_mode = mode;
    S->cfg.view_mode = mode;
    if (S->has_scope) {
        cw_send_scope_center_cat();
        cw_send_scope_span_cat(S->rf_span_idx);
    }
    S->ui_dirty = 1u;
}

void cw_app_cycle_view_mode(void)
{
    if (!S)
        return;
    if (!S->has_scope) {
        cw_app_toast_id(CW_TOAST_AF_ONLY, 0u, 1000u);
        return;
    }
    uint8_t next = (uint8_t)((S->view_mode + 1u) % CW_VIEW_COUNT);
    cw_app_set_view_mode(next);
    cw_app_toast_id(next == CW_VIEW_DUAL ? CW_TOAST_VIEW_DUAL : CW_TOAST_VIEW_RF, 0u, 1000u);
}

void cw_app_set_rf_span_idx(uint8_t idx, int show_toast)
{
    if (!S)
        return;
    if (idx >= CW_RF_SPAN_COUNT)
        idx = (uint8_t)(CW_RF_SPAN_COUNT - 1u);
    S->rf_span_idx = idx;
    S->cfg.rf_span_idx = idx;
    int lk = cw_app_lock();
    cw_rf_clear_locked();
    cw_app_unlock(lk);
    cw_send_scope_span_cat(idx);
    if (show_toast)
        cw_app_toast_id(CW_TOAST_RF_SPAN, (uint32_t)idx, 1000u);
    S->ui_dirty = 1u;
}

void cw_app_step_rf_span(int delta)
{
    if (!S || !delta)
        return;
    int nxt = (int)S->rf_span_idx + (delta > 0 ? 1 : -1);
    if (nxt < 0) nxt = 0;
    if (nxt >= (int)CW_RF_SPAN_COUNT) nxt = (int)CW_RF_SPAN_COUNT - 1;
    if ((uint8_t)nxt != S->rf_span_idx)
        cw_app_set_rf_span_idx((uint8_t)nxt, 1);
}

void cw_app_toggle_rf_snap(void)
{
    if (!S)
        return;
    S->rf_snap = S->rf_snap ? 0u : 1u;
    S->cfg.rf_snap = S->rf_snap;
    cw_app_toast_id(S->rf_snap ? CW_TOAST_SNAP_ON : CW_TOAST_SNAP_OFF, 0u, 900u);
    S->ui_dirty = 1u;
}

void cw_app_step_gain_mode(int delta)
{
    if (!S)
        return;
    uint8_t cur = __atomic_load_n(&S->gain_mode, __ATOMIC_ACQUIRE);
    int nxt = ((int)cur + (delta >= 0 ? 1 : -1)) & 3;
    __atomic_store_n(&S->gain_mode, (uint8_t)nxt, __ATOMIC_RELEASE);
    S->cfg.gain_mode = (uint8_t)nxt;
    S->ui_dirty = 1u;
}

void cw_app_step_tx_wpm(int delta)
{
    if (!S || __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE) {
        cw_app_beep(FSX_V3_BEEP_ERROR);
        return;
    }
    int nxt = ((int)S->cfg.tx_wpm_idx + (delta >= 0 ? 1 : -1) + (int)CW_WPM_PRESET_COUNT)
              % (int)CW_WPM_PRESET_COUNT;
    S->cfg.tx_wpm_idx = (uint8_t)nxt;
    S->ui_dirty = 1u;
}

void cw_app_step_tx_tone(int delta_hz)
{
    if (!S || __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE) {
        cw_app_beep(FSX_V3_BEEP_ERROR);
        return;
    }
    int hz = (int)S->cfg.tx_tone_hz + delta_hz;
    if (hz < 300) hz = 300;
    if (hz > 2700) hz = 2700;
    S->cfg.tx_tone_hz = (uint16_t)hz;
    S->ui_dirty = 1u;
}

void cw_app_toggle_tx_follow(void)
{
    if (!S || __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE) {
        cw_app_beep(FSX_V3_BEEP_ERROR);
        return;
    }
    S->cfg.tx_follow_ch ^= 1u;
    S->ui_dirty = 1u;
}

void cw_app_step_filter_bw(int delta)
{
    if (!K || !S || !delta)
        return;
    if (!S->has_radio_ctrl && !S->has_cat_rpc) {
        cw_app_toast_id(CW_TOAST_NO_LINK, 0u, 1000u);
        return;
    }
    /* Find nearest entry in CW_SH_TABLE[1..18] (50..3000 Hz) */
    int idx = 10; /* 500 Hz */
    int best_d = 10000;
    for (int i = 1; i <= 18; ++i) {
        int d = (int)CW_SH_TABLE[i] - (int)S->filter_hz;
        if (d < 0) d = -d;
        if (d < best_d) {
            best_d = d;
            idx = i;
        }
    }
    idx += (delta > 0) ? 1 : -1;
    if (idx < 1) idx = 1;
    if (idx > 18) idx = 18;
    uint16_t new_hz = CW_SH_TABLE[idx];
    S->filter_hz = new_hz;
    if (S->has_cat_rpc && K->radio.cat_rpc) {
        char cmd[10];
        cw_snprintf(cmd, sizeof(cmd), "SH00%02u;", (unsigned)idx);
        (void)K->radio.cat_rpc(cmd, NULL, 0u, 0u);
    } else if (S->has_radio_ctrl && K->radio.set_filter_hz) {
        (void)K->radio.set_filter_hz(new_hz);
    }
    cw_app_toast_id(CW_TOAST_FILTER_HZ, (uint32_t)new_hz, 900u);
    S->ui_dirty = 1u;
}

void cw_app_toggle_apf(void)
{
    if (!K || !S)
        return;
    if (!S->has_cat_rpc || !K->radio.cat_rpc) {
        cw_app_toast_id(CW_TOAST_NO_LINK, 0u, 1000u);
        return;
    }
    S->apf_on ^= 1u;
    (void)K->radio.cat_rpc(S->apf_on ? "CO020001;" : "CO020000;", NULL, 0u, 0u);
    cw_app_toast_id(S->apf_on ? CW_TOAST_APF_ON : CW_TOAST_APF_OFF, 0u, 900u);
    S->ui_dirty = 1u;
}

void cw_app_set_radio_mode(uint8_t mode)
{
    if (!K || !S)
        return;
    if (!S->has_radio_ctrl || !K->radio.set_mode) {
        cw_app_toast_id(CW_TOAST_NO_LINK, 0u, 1000u);
        return;
    }
    if (K->radio.set_mode(S->radio.active_vfo, mode) == FSX_V3_OK) {
        S->radio.mode = mode;
        cw_app_request_discontinuity();
        S->ui_dirty = 1u;
    }
}

void cw_app_step_tx_power(int delta_watts)
{
    if (!K || !S || !delta_watts)
        return;
    if (!S->has_radio_ctrl || !K->radio.set_tx_power_dw) {
        cw_app_toast_id(CW_TOAST_NO_LINK, 0u, 1000u);
        return;
    }
    int maxw = S->radio.spa_present ? 100 : 10;
    int cur_w = (int)((S->radio.tx_power_deciwatts + 5u) / 10u);
    if (cur_w < 1) cur_w = 1;
    int nxt = cur_w + delta_watts;
    if (nxt < 1) nxt = 1;
    if (nxt > maxw) nxt = maxw;
    if (K->radio.set_tx_power_dw((uint16_t)(nxt * 10)) == FSX_V3_OK) {
        S->radio.tx_power_deciwatts = (uint16_t)(nxt * 10);
        S->ui_dirty = 1u;
    }
}

void cw_app_adjust_utc_ms(int32_t delta_ms)
{
    if (!K || !S || K->utc.version == 0u || !K->utc.adjust_utc_ms)
        return;
    (void)K->utc.adjust_utc_ms(delta_ms);
    S->ui_dirty = 1u;
}

static int cw_set_vfo_freq_hz(uint8_t vfo, uint64_t hz)
{
    if (!K || !S)
        return -1;
    if (S->has_radio_ctrl && K->radio.set_freq_hz)
        return (K->radio.set_freq_hz(vfo, hz) == FSX_V3_OK) ? 0 : -1;
    if (S->has_cat_rpc && K->radio.cat_rpc) {
        uint32_t f32 = (hz > 999999999ull) ? 999999999u : (uint32_t)hz;
        char cmd[16];
        cw_snprintf(cmd, sizeof(cmd), "F%c%09u;", vfo ? 'B' : 'A', (unsigned)f32);
        return (K->radio.cat_rpc(cmd, NULL, 0u, 0u) >= 0) ? 0 : -1;
    }
    cw_app_toast_id(CW_TOAST_NO_LINK, 0u, 1000u);
    return -1;
}

void cw_app_rf_qsy_at_row(int row, int total_rows)
{
    if (!K || !S || __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE)
        return;
    if (total_rows < 2)
        total_rows = (int)CW_RF_WF_H;
    if (row < 0) row = 0;
    if (row >= total_rows) row = total_rows - 1;

    /* Map UI row into internal CW_RF_WF_H coordinates */
    int rf_row = (row * (int)(CW_RF_WF_H - 1u)) / (total_rows - 1);

    if (S->rf_snap) {
        int lk = cw_app_lock();
        int lo = rf_row - 6;
        int hi = rf_row + 6;
        if (lo < 0) lo = 0;
        if (hi >= (int)CW_RF_WF_H) hi = (int)CW_RF_WF_H - 1;
        int best_r = rf_row;
        uint8_t best_v = S->rf_spec_live[rf_row];
        uint8_t min_v = best_v;
        for (int r = lo; r <= hi; ++r) {
            uint8_t v = S->rf_spec_live[r];
            if (v > best_v) {
                best_v = v;
                best_r = r;
            }
            if (v < min_v)
                min_v = v;
        }
        cw_app_unlock(lk);
        if ((int)best_v >= (int)min_v + 24)
            rf_row = best_r;
    }

    uint32_t span = cw_app_rf_span_hz(S->rf_span_idx);
    int64_t num = (int64_t)((int)(CW_RF_WF_H - 1u) - 2 * rf_row) * (int64_t)span;
    uint32_t den = 2u * (CW_RF_WF_H - 1u);
    uint64_t abs_num = (uint64_t)(num >= 0 ? num : -num);
    int64_t df = (int64_t)u64_divmod_u32(abs_num, den, NULL);
    if (num < 0)
        df = -df;

    cw_app_refresh_radio();
    uint64_t cur = active_vfo_hz(&S->radio);
    int64_t pitch = (int64_t)(S->radio.cw_pitch_hz ? S->radio.cw_pitch_hz : 700u);
    int64_t target = (int64_t)cur + df;
    if (S->radio.mode == FSX_V3_MODE_USB || S->radio.mode == FSX_V3_MODE_DATA_U)
        target -= pitch;
    else if (S->radio.mode == FSX_V3_MODE_LSB || S->radio.mode == FSX_V3_MODE_DATA_L)
        target += pitch;

    uint32_t step = (span <= 10000u) ? 10u : (span <= 50000u ? 50u : 100u);
    if (target < 30000ll)
        target = 30000ll;
    uint64_t rounded = u64_divmod_u32((uint64_t)target + (step / 2u), step, NULL) * (uint64_t)step;
    if (rounded < 30000ull)
        rounded = 30000ull;

    if (cw_set_vfo_freq_hz(S->radio.active_vfo, rounded) == 0) {
        S->last_vfo_hz = rounded;
        int lk = cw_app_lock();
        cw_rf_shift_vfo_locked(rounded);
        cw_app_unlock(lk);
        cw_app_request_discontinuity();
        uint32_t hz10 = (uint32_t)u64_divmod_u32(rounded, 10u, NULL);
        cw_app_toast_id(CW_TOAST_QSY_HZ, hz10, 1200u);
    }
}

int cw_app_zerobeat_delta_hz(int *out_has_sig)
{
    if (!S) {
        if (out_has_sig) *out_has_sig = 0;
        return 0;
    }
    int pitch = S->last_pitch_hz ? (int)S->last_pitch_hz : 700;
    int lk = cw_app_lock();
    struct cw_ui_slot sl = S->slots[S->selected_slot];
    int has_slot = (sl.active && sl.hz >= 150u && sl.hz <= 2900u);
    int best_bin = -1;
    uint8_t best_v = 0u;
    if (!has_slot) {
        int lo = (pitch > 350) ? ((pitch - 250) * 256 / 3000) : 12;
        int hi = (pitch < 2650) ? ((pitch + 250) * 256 / 3000) : 250;
        if (lo < 8) lo = 8;
        if (hi >= (int)CW_WF_BINS) hi = (int)CW_WF_BINS - 1;
        for (int b = lo; b <= hi; ++b) {
            if (S->spec_live[b] > best_v) {
                best_v = S->spec_live[b];
                best_bin = b;
            }
        }
    }
    cw_app_unlock(lk);

    if (has_slot) {
        if (out_has_sig) *out_has_sig = 1;
        return (int)sl.hz - pitch;
    }
    if (best_bin >= 0 && best_v >= 64u) {
        if (out_has_sig) *out_has_sig = 1;
        int peak_hz = (best_bin * (int)CW_SKIMMER_FS) / (int)CW_SKIMMER_FFT_N;
        return peak_hz - pitch;
    }
    if (out_has_sig) *out_has_sig = 0;
    return 0;
}

void cw_app_zerobeat_qsy(void)
{
    if (!K || !S || __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE)
        return;
    int has_sig = 0;
    int delta = cw_app_zerobeat_delta_hz(&has_sig);
    if (!has_sig) {
        cw_app_toast_id(CW_TOAST_ZB_NO_SIG, 0u, 900u);
        return;
    }
    cw_app_refresh_radio();
    int lower = (S->radio.mode == FSX_V3_MODE_LSB ||
                 S->radio.mode == FSX_V3_MODE_CW_L ||
                 S->radio.mode == FSX_V3_MODE_DATA_L);
    uint64_t cur = active_vfo_hz(&S->radio);
    int64_t nxt = (int64_t)cur + (lower ? -delta : delta);
    if (nxt < 30000ll)
        nxt = 30000ll;
    if (cw_set_vfo_freq_hz(S->radio.active_vfo, (uint64_t)nxt) == 0) {
        S->last_vfo_hz = (uint64_t)nxt;
        int lk = cw_app_lock();
        cw_rf_shift_vfo_locked((uint64_t)nxt);
        cw_app_unlock(lk);
        cw_app_request_discontinuity();
        uint32_t hz10 = (uint32_t)u64_divmod_u32((uint64_t)nxt, 10u, NULL);
        cw_app_toast_id(CW_TOAST_QSY_HZ, hz10, 1200u);
    }
}

void cw_app_set_macro_cq(void)
{
    if (!S)
        return;
    cw_app_refresh_radio();
    char raw[CW_TX_MAX_CHARS + 1];
    const char *call = S->radio.my_call[0] ? S->radio.my_call : "FTX1";
    cw_snprintf(raw, sizeof(raw), "CQ CQ DE %s K", call);
    cw_sanitize_text(S->cfg.tx_text, raw, sizeof(S->cfg.tx_text));
    S->ui_dirty = 1u;
}

void cw_app_request_discontinuity(void)
{
    if (!S)
        return;
    __atomic_store_n(&S->reset_req, 1u, __ATOMIC_RELEASE);
    if (S->dec_flg != 0u && K && K->rtos.flg_set)
        (void)K->rtos.flg_set(S->dec_flg, CW_DEC_FLG_RESET);
}

void cw_app_request_preferred_hz(uint16_t hz)
{
    if (!S)
        return;
    __atomic_store_n(&S->pref_hz_req, hz, __ATOMIC_RELEASE);
    __atomic_store_n(&S->pref_hz_dirty, 1u, __ATOMIC_RELEASE);
    if (S->dec_flg != 0u && K && K->rtos.flg_set)
        (void)K->rtos.flg_set(S->dec_flg, CW_DEC_FLG_DATA);
}

/* ---- CW TX waveform & state machine ------------------------------------ */

static inline uint32_t sym_len_at(uint16_t code, unsigned idx, uint32_t unit)
{
    return ((code >> idx) & 1u) ? (3u * unit) : unit;
}

static uint32_t compute_tx_total_samples(const char *msg, uint32_t unit)
{
    uint32_t total = 1600u; /* 50 ms lead + 50 ms tail */
    size_t len = cw_strlen(msg);
    for (size_t i = 0u; i < len; ++i) {
        uint16_t code = cw_morse_code_of(msg[i]);
        unsigned mlen = code >> 8;
        if (!mlen)
            continue;
        for (unsigned k = 0u; k < mlen; ++k)
            total += sym_len_at(code, k, unit) + (k + 1u < mlen ? unit : 0u);
        if (i + 1u < len) {
            if (msg[i + 1u] == ' ') {
                total += 7u * unit;
                ++i;
            } else {
                total += 3u * unit;
            }
        }
    }
    return total;
}

static int advance_tx_segment(void)
{
    const uint32_t unit = 19200u / cw_app_current_tx_wpm();
    uint16_t code;
    unsigned mlen;
    if (S->tx_seg == CW_TX_SEG_LEAD) {
        S->tx_char_idx = 0u;
        S->tx_pat_idx = 0u;
    } else if (S->tx_seg == CW_TX_SEG_MARK) {
        code = cw_morse_code_of(S->tx_send_buf[S->tx_char_idx]);
        mlen = code >> 8;
        if (S->tx_pat_idx + 1u < mlen) {
            ++S->tx_pat_idx;
            S->tx_seg = CW_TX_SEG_INTRA;
            S->tx_el_len = unit;
            return 0;
        }
        if ((uint32_t)S->tx_char_idx + 1u < S->tx_total_chars) {
            int sp = (S->tx_send_buf[S->tx_char_idx + 1u] == ' ');
            S->tx_seg = sp ? CW_TX_SEG_WORD : CW_TX_SEG_CHAR;
            S->tx_el_len = (sp ? 7u : 3u) * unit;
        } else {
            S->tx_char_idx = S->tx_total_chars;
            S->tx_seg = CW_TX_SEG_TAIL;
            S->tx_el_len = 800u;
            S->ui_dirty = 1u;
        }
        return 0;
    } else if (S->tx_seg == CW_TX_SEG_INTRA) {
        code = cw_morse_code_of(S->tx_send_buf[S->tx_char_idx]);
        if (!(code >> 8))
            return 1;
        S->tx_seg = CW_TX_SEG_MARK;
        S->tx_el_len = sym_len_at(code, S->tx_pat_idx, unit);
        return 0;
    } else if (S->tx_seg == CW_TX_SEG_CHAR || S->tx_seg == CW_TX_SEG_WORD) {
        S->tx_char_idx = (uint8_t)(S->tx_char_idx + (S->tx_seg == CW_TX_SEG_WORD ? 2u : 1u));
        S->tx_pat_idx = 0u;
    } else {
        return 1;
    }

    while (S->tx_char_idx < S->tx_total_chars && S->tx_send_buf[S->tx_char_idx] == ' ')
        ++S->tx_char_idx;
    if (S->tx_char_idx >= S->tx_total_chars) {
        S->tx_seg = CW_TX_SEG_TAIL;
        S->tx_el_len = 800u;
        S->ui_dirty = 1u;
        return 0;
    }
    code = cw_morse_code_of(S->tx_send_buf[S->tx_char_idx]);
    if (!(code >> 8))
        return 1;
    S->tx_seg = CW_TX_SEG_MARK;
    S->tx_el_len = sym_len_at(code, 0u, unit);
    S->ui_dirty = 1u;
    return 0;
}

static size_t cw_tx_gen_pcm(int16_t *pcm_out, size_t max_samples)
{
    if (!S || !pcm_out || S->tx_stream_done)
        return 0u;
    const float two_pi = 6.283185307f;
    const float pi_f = 3.141592654f;
    const float dphi = (two_pi * (float)S->tx_active_hz) / 16000.0f;
    size_t n = 0u;
    while (n < max_samples) {
        if (S->tx_el_pos >= S->tx_el_len) {
            S->tx_el_pos = 0u;
            if (advance_tx_segment()) {
                __atomic_store_n(&S->tx_stream_done, 1u, __ATOMIC_RELEASE);
                break;
            }
        }
        int16_t sv = 0;
        if (S->tx_seg == CW_TX_SEG_MARK) {
            float env = 1.0f;
            uint32_t rem = (S->tx_el_len - 1u) - S->tx_el_pos;
            uint32_t edge = (S->tx_el_pos < 80u) ? S->tx_el_pos : (rem < 80u ? rem : 80u);
            if (edge < 80u)
                env = 0.5f * (1.0f - cw_dsp_fast_cosf(pi_f * (float)edge * (1.0f / 80.0f)));
            sv = (int16_t)(14000.0f * env * cw_dsp_fast_sinf(S->tx_phase_rad));
            S->tx_phase_rad += dphi;
            if (S->tx_phase_rad >= two_pi)
                S->tx_phase_rad -= two_pi;
        } else {
            S->tx_phase_rad = 0.0f;
        }
        pcm_out[n++] = sv;
        ++S->tx_el_pos;
        S->tx_done_samples = S->tx_done_samples + 1u;
    }
    return n;
}

static void finish_tx_cleanup(uint8_t toast_id)
{
    __atomic_store_n(&S->tx_state, CW_TX_IDLE, __ATOMIC_RELEASE);
    __atomic_store_n(&S->tx_stream_done, 0u, __ATOMIC_RELEASE);
    if (K && K->tx.state && K->tx.state() == FSX_V3_TX_FAULT && K->tx.clear_fault)
        (void)K->tx.clear_fault();
    S->ui_dirty = 1u;
    if (toast_id != CW_TOAST_NONE)
        cw_app_toast_id(toast_id, 0u, 1200u);
}

void cw_app_abort_tx(int show_toast)
{
    if (!K || !S)
        return;
    uint8_t st = __atomic_exchange_n(&S->tx_state, CW_TX_IDLE, __ATOMIC_ACQ_REL);
    if (st == CW_TX_IDLE)
        return;
    if (st == CW_TX_HW_CW) {
        if (K->tx.cw_abort)
            K->tx.cw_abort();
#ifdef CW_SIM_TEST
        g_sim_hw_abort_count++;
#endif
    } else {
        if (K->tx.abort)
            K->tx.abort();
    }
    finish_tx_cleanup(show_toast ? CW_TOAST_TX_ABORTED : CW_TOAST_NONE);
}

void cw_app_handle_send(void)
{
    if (!K || !S)
        return;
    if (__atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE) {
        cw_app_abort_tx(1);
        return;
    }
    cw_sanitize_text(S->tx_send_buf, S->cfg.tx_text, sizeof(S->tx_send_buf));
    if (!S->tx_send_buf[0]) {
        cw_app_toast_id(CW_TOAST_ENTER_MSG, 0u, 1200u);
        return;
    }

    cw_app_refresh_radio();
    if (S->radio.tx_inhibited) {
        cw_app_toast_id(CW_TOAST_TX_INHIBITED, 0u, 1200u);
        return;
    }

    S->tx_total_chars = (uint8_t)cw_strlen(S->tx_send_buf);
    S->tx_active_hz = cw_app_current_tx_hz();
    uint32_t wpm = cw_app_current_tx_wpm();
    uint32_t total = compute_tx_total_samples(S->tx_send_buf, 19200u / wpm);
    uint32_t now = cw_app_now_ms();
    S->tx_start_ms = now;
    S->last_tx_draw_ms = now;
    S->tx_char_idx = 0u;
    S->tx_done_samples = 0u;
    S->tx_total_samples = total;

    if (S->radio.mode == FSX_V3_MODE_CW_U || S->radio.mode == FSX_V3_MODE_CW_L) {
        if (!S->has_hw_cw || !K->tx.cw_send_text) {
            cw_app_toast_id(CW_TOAST_NO_LINK, 0u, 1200u);
            return;
        }
        if (K->tx.cw_send_text(S->tx_send_buf, (uint8_t)wpm) != FSX_V3_OK) {
            cw_app_toast_id(CW_TOAST_CW_BUSY, 0u, 1200u);
            return;
        }
#ifdef CW_SIM_TEST
        cw_strlcpy(g_sim_hw_cw_text, S->tx_send_buf, sizeof(g_sim_hw_cw_text));
        g_sim_hw_cw_wpm = (uint8_t)wpm;
        g_sim_hw_send_count++;
#endif
        S->hw_cw_ever_used = 1u;
        S->tx_wait_until_ms = now + (total >> 4) + 350u;
        S->focus_id = CW_FOC_SK_SEND;
        __atomic_store_n(&S->tx_state, CW_TX_HW_CW, __ATOMIC_RELEASE);
        cw_app_toast_id(CW_TOAST_HW_CW_TX, 0u, 1000u);
        return;
    }

    if (K->tx.state && K->tx.state() == FSX_V3_TX_FAULT && K->tx.clear_fault)
        (void)K->tx.clear_fault();

    if (S->radio.mode != FSX_V3_MODE_DATA_U && S->radio.mode != FSX_V3_MODE_USB &&
        S->radio.mode != FSX_V3_MODE_DATA_L && S->radio.mode != FSX_V3_MODE_LSB) {
        cw_app_toast_id(CW_TOAST_TX_UNAVAIL, 0u, 1200u);
        return;
    }
    if (!S->has_audio_tx || !K->tx.available || !K->tx.start) {
        cw_app_toast_id(CW_TOAST_NO_LINK, 0u, 1200u);
        return;
    }
    if (!K->tx.available()) {
        cw_app_toast_id(CW_TOAST_TX_DENIED, 0u, 1200u);
        return;
    }

    S->tx_phase_rad = 0.0f;
    S->tx_seg = CW_TX_SEG_LEAD;
    S->tx_el_pos = 0u;
    S->tx_el_len = 800u;
    __atomic_store_n(&S->tx_stream_done, 0u, __ATOMIC_RELEASE);

#ifdef CW_SIM_TEST
    g_sim_tx_count = 0u;
#endif

    fsx_v3_tx_params_t params;
    cw_memset(&params, 0, sizeof(params));
    params.ptt_lead_ms = 30u;
    params.hang_ms = 250u;
    params.max_lease_ms = 60000u;
    params.max_swr_x100 = 300u;

    uint32_t token = 0u;
    if (K->tx.start(&params, &token) != FSX_V3_OK) {
        cw_app_toast_id(CW_TOAST_TX_DENIED, 0u, 1200u);
        return;
    }
    S->focus_id = CW_FOC_SK_SEND;
    __atomic_store_n(&S->tx_state, CW_TX_STREAM, __ATOMIC_RELEASE);
    if (S->aud_flg != 0u && K->rtos.flg_set)
        (void)K->rtos.flg_set(S->aud_flg, CW_AUD_FLG_TX);
    cw_app_toast_id(CW_TOAST_AUDIO_CW_TX, 0u, 1000u);
}

static void cw_app_service_tx(uint32_t now_ms)
{
    uint8_t st = __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE);
    if (st == CW_TX_IDLE)
        return;

    if (st == CW_TX_HW_CW) {
        uint32_t est = S->tx_total_samples >> 4;
        uint32_t el = now_ms - S->tx_start_ms;
        if (est && S->tx_total_chars) {
            uint32_t ch = (el * S->tx_total_chars) / est;
            S->tx_char_idx = (uint8_t)(ch > S->tx_total_chars ? S->tx_total_chars : ch);
            S->tx_done_samples = el < est ? (el << 4) : S->tx_total_samples;
        }
        if ((int32_t)(now_ms - S->tx_wait_until_ms) >= 0) {
            if (K->tx.cw_abort)
                K->tx.cw_abort();
#ifdef CW_SIM_TEST
            g_sim_hw_abort_count++;
#endif
            finish_tx_cleanup(CW_TOAST_TX_DONE);
        } else if ((uint32_t)(now_ms - S->last_tx_draw_ms) >= 120u) {
            S->last_tx_draw_ms = now_ms;
            S->ui_dirty = 1u;
        }
        return;
    }

    if (st == CW_TX_STREAM || st == CW_TX_DRAINING) {
        int32_t tst = K->tx.state ? K->tx.state() : FSX_V3_TX_IDLE;
        if (tst == FSX_V3_TX_FAULT) {
            int32_t reason = K->tx.fault_reason ? K->tx.fault_reason() : FSX_V3_TX_FAULT_NONE;
            if (K->tx.abort)
                K->tx.abort();
            finish_tx_cleanup(reason == FSX_V3_TX_FAULT_HIGH_SWR ?
                              CW_TOAST_TX_FAULT_SWR : CW_TOAST_TX_FAULT);
            return;
        }
        uint32_t tx_limit_ms = (S->tx_total_samples >> 4) + 3000u;
        if (st == CW_TX_DRAINING) {
            if (tst == FSX_V3_TX_IDLE) {
                finish_tx_cleanup(CW_TOAST_TX_DONE);
            } else if ((uint32_t)(now_ms - S->tx_start_ms) > tx_limit_ms) {
                if (K->tx.abort)
                    K->tx.abort();
                finish_tx_cleanup(CW_TOAST_TX_TIMEOUT);
            }
        } else {
            if (tst == FSX_V3_TX_IDLE && (uint32_t)(now_ms - S->tx_start_ms) > 500u) {
                finish_tx_cleanup(CW_TOAST_TX_DONE);
                return;
            }
            if ((uint32_t)(now_ms - S->tx_start_ms) > tx_limit_ms) {
                __atomic_store_n(&S->tx_state, CW_TX_IDLE, __ATOMIC_RELEASE);
                if (K->tx.abort)
                    K->tx.abort();
                finish_tx_cleanup(CW_TOAST_TX_TIMEOUT);
                return;
            }
            if ((uint32_t)(now_ms - S->last_tx_draw_ms) >= 120u) {
                S->last_tx_draw_ms = now_ms;
                S->ui_dirty = 1u;
            }
        }
    }
}

/* ---- Skimmer decode -> UI slot & FFT waterfall sync -------------------- */

static uint16_t channel_hz(const struct cw_channel *c)
{
    uint32_t hz = ((uint32_t)c->matcher.ibin * CW_SKIMMER_FS) / CW_SKIMMER_FFT_N;
    return (uint16_t)(hz > 4000u ? 4000u : hz);
}

static uint8_t channel_wpm(const struct cw_channel *c)
{
    if (c->extractor.stats.first_batch)
        return 0u;
    const struct cw_stats *st = &c->extractor.stats;
    float den = 0.58f * cw_test_expf(st->mu[0]) +
                0.42f * cw_test_expf(st->mu[1]) +
                0.65f * cw_test_expf(st->mu[2]);
    if (den <= 0.0f)
        return 0u;
    int wpm = (int)(281.25f / den + 0.5f);
    return (wpm < 0) ? 0u : (wpm > 99 ? 99u : (uint8_t)wpm);
}

static void push_fft_to_visuals(const float *spec, int push_wf_col)
{
    float sum = 0.0f;
    int cnt = 0;
    for (int b = 26; b <= 204; b += 3) {
        if (spec[b] > 1e-6f) {
            sum += cw_dsp_fast_log10f(spec[b]);
            ++cnt;
        }
    }
    static const float gain_db[4] = { 0.0f, 0.6f, 1.2f, -0.6f };
    uint8_t gm = __atomic_load_n(&S->gain_mode, __ATOMIC_RELAXED) & 3u;
    float fl = (cnt ? sum / (float)cnt : -4.34f) + 0.282f - gain_db[gm];
    uint8_t *col = push_wf_col ? (S->wf_ring + (size_t)S->wf_head * CW_WF_BINS) : NULL;
    for (int b = 0; b < (int)CW_WF_BINS; ++b) {
        float mag = (cw_dsp_fast_log10f(spec[b] > 1e-9f ? spec[b] : 1e-9f) - fl) * (1.0f / 1.824f);
        int m8 = (mag <= 0.0f) ? 0 : (mag >= 1.0f ? 255 : (int)(mag * 255.0f));
        if (col)
            col[b] = (uint8_t)m8;
        S->spec_live[b] = (uint8_t)(((int)S->spec_live[b] * 55 + m8 * 45) / 100);
    }
    if (push_wf_col)
        S->wf_head = (S->wf_head + 1u) % CW_AF_WF_MAX_W;
}

static void sync_slots_from_skimmer(uint32_t now_ms)
{
    uint8_t hh = 0u, mm = 0u, ss = 0u;
    int has_hms = cw_app_get_utc_hms(&hh, &mm, &ss);

    for (int i = 0; i < (int)CW_MAX_SLOTS; ++i) {
        struct cw_ui_slot *sl = &S->slots[i];
        if (!sl->active)
            continue;
        int alive = 0;
        for (int k = 0; k < CW_SKIMMER_MAX_CH; ++k) {
            if (S->sk->ch[k].used && S->sk->ch[k].state != 3 && S->sk->ch[k].id == sl->ch_id) {
                alive = 1;
                break;
            }
        }
        if (!alive) {
            sl->live_key = 0u;
            if ((uint32_t)(now_ms - sl->last_update_ms) > CW_SLOT_STALE_MS)
                sl->active = 0u;
        }
    }

    for (int k = 0; k < CW_SKIMMER_MAX_CH; ++k) {
        const struct cw_channel *c = &S->sk->ch[k];
        if (!c->used || c->state == 3 || !c->msg_count)
            continue;
        uint16_t hz = channel_hz(c);
        if (hz < 120u || hz > 3000u)
            continue;

        int slot_idx = -1, oldest = -1;
        uint32_t best_age = 0u;
        for (int i = 0; i < (int)CW_MAX_SLOTS; ++i) {
            if (S->slots[i].active && S->slots[i].ch_id == c->id) {
                slot_idx = i;
                break;
            }
            if (!S->slots[i].active && slot_idx < 0)
                slot_idx = i;
            if ((uint8_t)i != S->selected_slot &&
                (uint32_t)(now_ms - S->slots[i].last_update_ms) >= best_age) {
                best_age = now_ms - S->slots[i].last_update_ms;
                oldest = i;
            }
        }
        if (slot_idx < 0)
            slot_idx = oldest;
        if (slot_idx < 0)
            continue;

        struct cw_ui_slot *sl = &S->slots[slot_idx];
        if (!sl->active || sl->ch_id != c->id) {
            cw_memset(sl, 0, sizeof(*sl));
            sl->active = 1u;
            sl->ch_id = c->id;
            sl->last_drop_cols = c->msg_drop_cols;
            S->snr_px[slot_idx] = 18u;
        }
        sl->hz = hz;
        uint8_t w = channel_wpm(c);
        if (w)
            sl->wpm = w;
        sl->live_key = c->envelope.active[1] ? 1u : 0u;
        if (sl->live_key) {
            S->key_glow[slot_idx] = 255u;
            S->ui_dirty = 1u;
        }
        int pr = (int)((S->sk->peak_ratio[c->matcher.ibin] - 1.5f) * 6.75f);
        S->snr_px[slot_idx] = (uint8_t)(pr < 9 ? 9 : (pr > 54 ? 54 : pr));

        if (c->msg_drop_cols > sl->last_drop_cols) {
            uint32_t d = c->msg_drop_cols - sl->last_drop_cols;
            sl->split_pos = (d < sl->split_pos) ? (uint8_t)(sl->split_pos - d) : 0u;
            sl->last_drop_cols = c->msg_drop_cols;
        }

        char buf[CW_TEXT_CAP];
        size_t p = 0u;
        for (int i = 0; i < (int)c->msg_count && p + 2u < sizeof(buf); ++i) {
            buf[p++] = c->msg_chars[i].ch;
            if (c->msg_chars[i].break_kind && i + 1 < (int)c->msg_count && p + 2u < sizeof(buf))
                buf[p++] = ' ';
        }
        buf[p] = '\0';

        if (cw_strcmp(buf, sl->text) != 0) {
            cw_strlcpy(sl->text, buf, sizeof(sl->text));
            sl->text_len = (uint8_t)p;
            if (sl->split_pos > sl->text_len)
                sl->split_pos = 0u;
            sl->last_update_ms = now_ms;
            if (has_hms) {
                sl->rtc_h = hh;
                sl->rtc_m = mm;
                sl->rtc_s = ss;
                sl->has_rtc = 1u;
            }
            int ovf = 0;
            while ((unsigned)(sl->text_len - sl->split_pos) > CW_LIVE_COLS) {
                sl->split_pos = (uint8_t)(sl->split_pos + 14u);
                ovf = 1;
            }
            if (ovf) {
                sl->scroll_off = (sl->split_pos > CW_HIST_COLS) ? (uint8_t)(sl->split_pos - CW_HIST_COLS) : 0u;
                sl->pause_until_ms = now_ms + CW_PAUSE_ON_OVERFLOW_MS;
                sl->last_scroll_ms = sl->pause_until_ms;
            }
            S->ui_dirty = 1u;
        }
    }
}

/* ---- Audio & Decode worker loops --------------------------------------- */

static void pump_audio_rx_and_tx(void)
{
    if (S->has_audio_ring && K->audio.rx_read) {
        for (int iter = 0; iter < 8; ++iter) {
            uint32_t got = K->audio.rx_read(S->aud_rx_tmp, 1024u, NULL, NULL);
            if (got == 0u)
                break;
            if (__atomic_load_n(&S->hold, __ATOMIC_ACQUIRE) ||
                __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE)
                continue;

            unsigned pk = 0u;
            for (uint32_t i = 0u; i < got; ++i) {
                int16_t s = S->aud_rx_tmp[i];
                unsigned v = (unsigned)(s < 0 ? -(int)s : (int)s);
                if (v > pk)
                    pk = v;
            }
            S->rx_peak = (uint16_t)((S->rx_peak * 3u + (pk > 65535u ? 65535u : pk)) >> 2);
            unsigned px = (S->rx_peak * 160u) / 24000u;
            if (px > 160u)
                px = 160u;
            __atomic_store_n(&S->af_smooth_px, (uint8_t)px, __ATOMIC_RELAXED);
            if (px >= S->af_peak_px)
                S->af_peak_px = (uint8_t)px;

            uint32_t wr = __atomic_load_n(&S->rx_wr, __ATOMIC_RELAXED);
            uint32_t rd = __atomic_load_n(&S->rx_rd, __ATOMIC_ACQUIRE);
            uint32_t free_sp = CW_RX_RING_CAP - (wr - rd);
            uint32_t push_n = got < free_sp ? got : free_sp;
            for (uint32_t i = 0u; i < push_n; ++i)
                S->rx_ring[(wr + i) & CW_RX_RING_MASK] = S->aud_rx_tmp[i];
            if (push_n > 0u) {
                __atomic_store_n(&S->rx_wr, wr + push_n, __ATOMIC_RELEASE);
                if (S->dec_flg != 0u && K->rtos.flg_set)
                    (void)K->rtos.flg_set(S->dec_flg, CW_DEC_FLG_DATA);
            }
        }
    }

    if (__atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) == CW_TX_STREAM &&
        S->has_audio_tx && K->tx.state && K->tx.space && K->tx.write) {
        int32_t tst = K->tx.state();
        if (tst == FSX_V3_TX_KEYED) {
            while (K->tx.space() >= 256u && !__atomic_load_n(&S->tx_stream_done, __ATOMIC_ACQUIRE)) {
                uint32_t cap = K->tx.space();
                if (cap > 512u)
                    cap = 512u;
                size_t n = cw_tx_gen_pcm(S->tx_pcm_tmp, (size_t)cap);
                if (n == 0u)
                    break;
                uint32_t sent = K->tx.write(S->tx_pcm_tmp, (uint32_t)n);
#ifdef CW_SIM_TEST
                if (sent > 0u && g_sim_tx_count < CW_SIM_TX_CAP) {
                    size_t room = CW_SIM_TX_CAP - g_sim_tx_count;
                    size_t cpy = sent < room ? sent : room;
                    cw_memcpy(g_sim_tx_pcm + g_sim_tx_count, S->tx_pcm_tmp, cpy * sizeof(int16_t));
                    g_sim_tx_count += cpy;
                }
#endif
                if (sent < (uint32_t)n)
                    break;
            }
            if (__atomic_load_n(&S->tx_stream_done, __ATOMIC_ACQUIRE)) {
                uint8_t expected = CW_TX_STREAM;
                if (__atomic_compare_exchange_n(&S->tx_state, &expected, CW_TX_DRAINING,
                                                0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
                    if (K->tx.end)
                        (void)K->tx.end();
                    S->ui_dirty = 1u;
                }
            }
        }
    }
}

static void cw_audio_task(void *arg)
{
    (void)arg;
    while (!__atomic_load_n(&S->stop_req, __ATOMIC_ACQUIRE) &&
           (S->aud_task == 0u || !K->rtos.task_should_stop ||
            K->rtos.task_should_stop(S->aud_task) == 0u)) {
        uint32_t to = (__atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) == CW_TX_STREAM) ? 10u : 20u;
        if (S->aud_flg != 0u && K->rtos.flg_wait) {
            uint32_t ptn = 0u;
            int32_t rc = K->rtos.flg_wait(S->aud_flg, CW_AUD_FLG_TX | CW_AUD_FLG_STOP,
                                          FSX_V3_TWF_ORW | 4u, &ptn, to);
            if (rc != FSX_V3_OK && rc != FSX_V3_E_TIMEOUT && K->time.delay_ticks)
                K->time.delay_ticks(1);
        } else if (K->time.delay_ticks) {
            K->time.delay_ticks(to >= 20u ? 2 : 1);
        }
        if (__atomic_load_n(&S->stop_req, __ATOMIC_ACQUIRE))
            break;
        pump_audio_rx_and_tx();
    }
}

static void process_decode_step(void)
{
    if (__atomic_exchange_n(&S->reset_req, 0u, __ATOMIC_ACQ_REL)) {
        cw_skimmer_discontinuity(S->sk);
        int lk = cw_app_lock();
        cw_memset(S->slots, 0, sizeof(S->slots));
        cw_memset(S->spec_live, 0, sizeof(S->spec_live));
        cw_app_unlock(lk);
        S->ui_dirty = 1u;
    }

    if (__atomic_exchange_n(&S->pref_hz_dirty, 0u, __ATOMIC_ACQ_REL))
        cw_skimmer_set_preferred(S->sk, __atomic_load_n(&S->pref_hz_req, __ATOMIC_ACQUIRE));

    fsx_v3_radio_state_ex_t rs;
    read_radio_state(&rs);
    uint64_t vfo = active_vfo_hz(&rs);
    uint16_t pitch = rs.cw_pitch_hz ? rs.cw_pitch_hz : 700u;
    if (rs.mode != S->last_mode ||
        (vfo > S->last_vfo_hz ? vfo - S->last_vfo_hz : S->last_vfo_hz - vfo) > 3000ull) {
        cw_skimmer_discontinuity(S->sk);
        S->last_vfo_hz = vfo;
        S->last_mode = rs.mode;
    }
    if ((rs.mode == FSX_V3_MODE_CW_L || rs.mode == FSX_V3_MODE_CW_U) && pitch != S->last_pitch_hz)
        cw_skimmer_set_preferred(S->sk, pitch);
    S->last_pitch_hz = pitch;

    for (int iter = 0; iter < 4; ++iter) {
        uint32_t rd = __atomic_load_n(&S->rx_rd, __ATOMIC_RELAXED);
        uint32_t wr = __atomic_load_n(&S->rx_wr, __ATOMIC_ACQUIRE);
        uint32_t avail = wr - rd;
        if (avail == 0u)
            break;
        size_t chunk = avail > 512u ? 512u : (size_t)avail;
        for (size_t i = 0u; i < chunk; ++i)
            S->dec_rx_tmp[i] = S->rx_ring[(rd + (uint32_t)i) & CW_RX_RING_MASK];
        __atomic_store_n(&S->rx_rd, rd + (uint32_t)chunk, __ATOMIC_RELEASE);

        int32_t pf = S->sk->frame_cnt;
        cw_skimmer_feed(S->sk, S->dec_rx_tmp, (unsigned)chunk, NULL);
        if (S->sk->frame_cnt > pf) {
            int lk = cw_app_lock();
            for (int32_t f = pf; f < S->sk->frame_cnt; ++f)
                push_fft_to_visuals(S->sk->spec_hist[f & 15], (f & 1) == 0);
            sync_slots_from_skimmer(cw_app_now_ms());
            cw_app_unlock(lk);
            __atomic_fetch_add(&S->rx_frames, (uint32_t)(S->sk->frame_cnt - pf), __ATOMIC_RELEASE);
            S->ui_dirty = 1u;
        }
        if (__atomic_load_n(&S->stop_req, __ATOMIC_ACQUIRE))
            break;
    }
}

static void cw_decode_task(void *arg)
{
    (void)arg;
    while (!__atomic_load_n(&S->stop_req, __ATOMIC_ACQUIRE) &&
           (S->dec_task == 0u || !K->rtos.task_should_stop ||
            K->rtos.task_should_stop(S->dec_task) == 0u)) {
        if (S->dec_flg != 0u && K->rtos.flg_wait) {
            uint32_t ptn = 0u;
            int32_t rc = K->rtos.flg_wait(S->dec_flg,
                                          CW_DEC_FLG_DATA | CW_DEC_FLG_RESET | CW_DEC_FLG_STOP,
                                          FSX_V3_TWF_ORW | 4u, &ptn, 40u);
            if (rc != FSX_V3_OK && rc != FSX_V3_E_TIMEOUT && K->time.delay_ticks)
                K->time.delay_ticks(2);
        } else if (K->time.delay_ticks) {
            K->time.delay_ticks(4);
        }
        if (__atomic_load_n(&S->stop_req, __ATOMIC_ACQUIRE))
            break;
        process_decode_step();
    }
}

/* ---- Scope Tap pumping & CAT init sync --------------------------------- */

static void cw_rf_push_frame_locked(const fsx_v3_scope_frame_t *fr)
{
    if (!S->rf_wf_ring || !fr)
        return;
    uint8_t *col = S->rf_wf_ring + (size_t)S->rf_wf_head * CW_RF_WF_H;
    uint32_t sum = 0u;
    uint8_t raw_max = 0u;
    for (int row = 0; row < (int)CW_RF_WF_H; ++row) {
        int b0 = (((int)CW_RF_WF_H - 1 - row) * (int)FSX_V3_SCOPE_BINS) / (int)CW_RF_WF_H;
        int b1 = (((int)CW_RF_WF_H - row) * (int)FSX_V3_SCOPE_BINS) / (int)CW_RF_WF_H;
        if (b1 <= b0) b1 = b0 + 1;
        if (b1 > (int)FSX_V3_SCOPE_BINS) b1 = (int)FSX_V3_SCOPE_BINS;
        uint8_t mx = 0u;
        for (int b = b0; b < b1; ++b) {
            uint8_t v = fr->bins[b];
            if (v > mx) mx = v;
        }
        col[row] = mx;
        sum += mx;
        if (mx > raw_max) raw_max = mx;
    }
    if (raw_max == 0u) {
        for (int row = 0; row < (int)CW_RF_WF_H; ++row)
            S->rf_spec_live[row] = (uint8_t)(((int)S->rf_spec_live[row] * 55) / 100);
        S->rf_wf_head = (S->rf_wf_head + 1u) % CW_RF_WF_MAX_W;
        return;
    }
    static const int gain_off[4] = { 0, -18, -36, 18 };
    uint8_t gm = __atomic_load_n(&S->gain_mode, __ATOMIC_RELAXED) & 3u;
    int fl = (int)(sum / CW_RF_WF_H) - 10 + gain_off[gm];
    if (fl < 0) fl = 0;
    for (int row = 0; row < (int)CW_RF_WF_H; ++row) {
        int v = ((int)col[row] - fl) * 3 / 2;
        if (v < 0) v = 0;
        if (v > 255) v = 255;
        col[row] = (uint8_t)v;
        S->rf_spec_live[row] = (uint8_t)(((int)S->rf_spec_live[row] * 55 + v * 45) / 100);
    }
    S->rf_wf_head = (S->rf_wf_head + 1u) % CW_RF_WF_MAX_W;
}

static void cw_pump_scope(void)
{
    if (!K || !S || !S->has_scope || !K->scope.rx_read)
        return;
    uint64_t vfo = active_vfo_hz(&S->radio);
    if (vfo != S->rf_last_vfo_hz) {
        int lk = cw_app_lock();
        cw_rf_shift_vfo_locked(vfo);
        cw_app_unlock(lk);
        S->ui_dirty = 1u;
    }

    int got_any = 0;
    for (int iter = 0; iter < 8 && K->scope.rx_read(&S->scope_tmp) > 0; ++iter) {
        if (__atomic_load_n(&S->hold, __ATOMIC_ACQUIRE) ||
            __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE)
            continue;
        int lk = cw_app_lock();
        cw_rf_push_frame_locked(&S->scope_tmp);
        cw_app_unlock(lk);
        __atomic_fetch_add(&S->rf_frames, 1u, __ATOMIC_RELEASE);
        got_any = 1;
    }
    if (got_any)
        S->ui_dirty = 1u;
}

static void cw_cat_init_sync(void)
{
    if (!K || !S || S->cat_init_done)
        return;
    S->cat_init_done = 1u;
    if (!S->has_cat_rpc || !K->radio.cat_rpc)
        return;

    char resp[32];
    int got_span = 0, got_mode = 0;
    if (K->radio.cat_rpc("SS05;", resp, sizeof(resp), 80u) >= 5 &&
        resp[0] == 'S' && resp[1] == 'S' && resp[2] == '0' && resp[3] == '5' &&
        resp[4] >= '0' && resp[4] <= '9') {
        S->orig_scope_span = (uint8_t)(resp[4] - '0');
        got_span = 1;
    }
    if (K->radio.cat_rpc("SS06;", resp, sizeof(resp), 80u) >= 5 &&
        resp[0] == 'S' && resp[1] == 'S' && resp[2] == '0' && resp[3] == '6' &&
        ((resp[4] >= '0' && resp[4] <= '9') || (resp[4] >= 'A' && resp[4] <= 'B'))) {
        S->orig_scope_mode = (uint8_t)resp[4];
        got_mode = 1;
    }
    if (got_span && got_mode)
        S->orig_scope_valid = 1u;

    if (K->radio.cat_rpc("SH0;", resp, sizeof(resp), 80u) >= 6 &&
        resp[0] == 'S' && resp[1] == 'H' && resp[2] == '0' && resp[3] == '0' &&
        resp[4] >= '0' && resp[4] <= '9' && resp[5] >= '0' && resp[5] <= '9') {
        uint32_t idx = (uint32_t)((resp[4] - '0') * 10 + (resp[5] - '0'));
        if ((S->radio.mode == FSX_V3_MODE_CW_L || S->radio.mode == FSX_V3_MODE_CW_U) && idx < 22u)
            S->filter_hz = CW_SH_TABLE[idx];
        else if (idx >= 1u && idx <= 23u)
            S->filter_hz = (uint16_t)(idx * 150u);
        S->ui_dirty = 1u;
    }

    if (S->has_scope) {
        cw_send_scope_center_cat();
        cw_send_scope_span_cat(S->rf_span_idx);
    }
}

/* ---- Softbar & Utility actions ----------------------------------------- */

void cw_app_handle_qsy(void)
{
    if (!K || !S)
        return;
    if (__atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE)
        return;

    int lk = cw_app_lock();
    struct cw_ui_slot sl = S->slots[S->selected_slot];
    cw_app_unlock(lk);

    if (!sl.active || !sl.hz) {
        cw_app_toast_id(CW_TOAST_NO_CH, 0u, 1000u);
        return;
    }
    cw_app_refresh_radio();
    int32_t delta = (int32_t)sl.hz - (int32_t)(S->radio.cw_pitch_hz ? S->radio.cw_pitch_hz : 700u);
    int lower = (S->radio.mode == FSX_V3_MODE_LSB ||
                 S->radio.mode == FSX_V3_MODE_CW_L ||
                 S->radio.mode == FSX_V3_MODE_DATA_L);
    uint64_t cur = active_vfo_hz(&S->radio);
    int64_t nxt = (int64_t)cur + (lower ? -delta : delta);
    if (nxt < 30000ll)
        nxt = 30000ll;
    if (cw_set_vfo_freq_hz(S->radio.active_vfo, (uint64_t)nxt) == 0) {
        S->last_vfo_hz = (uint64_t)nxt;
        int lk = cw_app_lock();
        cw_rf_shift_vfo_locked((uint64_t)nxt);
        cw_app_unlock(lk);
        cw_app_request_discontinuity();
        uint32_t hz10 = (uint32_t)u64_divmod_u32((uint64_t)nxt, 10u, NULL);
        cw_app_toast_id(CW_TOAST_QSY_HZ, hz10, 1200u);
    }
}

void cw_app_handle_hold(void)
{
    if (!S)
        return;
    uint8_t next = (uint8_t)(!__atomic_load_n(&S->hold, __ATOMIC_ACQUIRE));
    __atomic_store_n(&S->hold, next, __ATOMIC_RELEASE);
    S->ui_dirty = 1u;
}

void cw_app_handle_clear(void)
{
    if (!S)
        return;
    cw_app_request_discontinuity();
    S->ui_dirty = 1u;
}

void cw_app_handle_save_txt(void)
{
    if (!K || !S || !K->fs.open || !K->fs.write || !K->fs.close) {
        cw_app_toast_id(CW_TOAST_SD_ERR, 0u, 1200u);
        return;
    }
    if (K->fs.mounted && K->fs.mounted() == 0u) {
        cw_app_toast_id(CW_TOAST_SD_ERR, 0u, 1200u);
        return;
    }
    ensure_data_dirs();

    fsx_v3_file_t f = K->fs.open(CW_LOG_PATH, "ab");
    if (f == 0u) {
        cw_app_toast_id(CW_TOAST_SD_ERR, 0u, 1200u);
        return;
    }
    uint32_t khz = (uint32_t)u64_divmod_u32(active_vfo_hz(&S->radio), 1000u, NULL);
    int saved = 0;

    for (int i = 0; i < (int)CW_MAX_SLOTS; ++i) {
        char line[224];
        size_t len = 0u;
        int lk = cw_app_lock();
        const struct cw_ui_slot *sl = &S->slots[i];
        if (sl->active && sl->text_len) {
            int n = cw_snprintf(line, sizeof(line), "[%02u:%02u:%02u] CH%u %u+%uHz: %s\r\n",
                                (unsigned)sl->rtc_h, (unsigned)sl->rtc_m, (unsigned)sl->rtc_s,
                                (unsigned)(i + 1), (unsigned)khz, (unsigned)sl->hz, sl->text);
            if (n > 0) {
                len = (size_t)n;
                if (len >= sizeof(line))
                    len = sizeof(line) - 1u;
            }
        }
        cw_app_unlock(lk);
        if (len > 0u) {
            uint32_t wr = 0u;
            if (K->fs.write(f, line, (uint32_t)len, &wr) == FSX_V3_OK && wr == (uint32_t)len)
                ++saved;
        }
    }

    (void)K->fs.close(f);
    cw_app_toast_id(saved ? CW_TOAST_SAVED_LOG : CW_TOAST_NO_TEXT, 0u, 1200u);
}

void cw_app_request_screenshot(void)
{
    if (!K || !S || !K->gfx.screenshot_request) {
        cw_app_toast_id(CW_TOAST_SCREENSHOT_ERR, 0u, 1000u);
        return;
    }
    int32_t rc = K->gfx.screenshot_request();
    cw_app_toast_id(rc == FSX_V3_OK ? CW_TOAST_SCREENSHOT_OK : CW_TOAST_SCREENSHOT_ERR, 0u, 1000u);
}

void cw_app_request_exit(void)
{
    if (!S)
        return;
    S->running = 0u;
    if (K && K->sys.request_exit)
        K->sys.request_exit();
}

/* ---- Input polling (Touch debounce + Encoders + Key ring + BACK) ------- */

static void handle_back_action(void)
{
    if (cw_ui_handle_back()) {
        S->ui_dirty = 1u;
        return;
    }
    if (__atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE) {
        cw_app_abort_tx(1);
    } else {
        cw_app_request_exit();
    }
}

static __attribute__((noinline)) int process_input_events(void)
{
    if (!K || !S)
        return 0;
    int had_input = 0;

    /* 1. Claimed rotary encoders: SUB_DIAL (focus nav, multi-detent), SUB_DSP (aux step) */
    if (K->input.poll_encoder) {
        int32_t d_nav = K->input.poll_encoder(CW_ENC_SUB_DIAL);
        if (d_nav != 0) {
            int dir = (d_nav > 0) ? 1 : -1;
            int steps = (d_nav > 0) ? (int)d_nav : (int)(-d_nav);
            if (steps > 6) steps = 6;
            for (int i = 0; i < steps; ++i)
                cw_ui_focus_step(dir);
            had_input = 1;
        }
        int32_t d_aux = K->input.poll_encoder(CW_ENC_SUB_DSP);
        if (d_aux != 0) {
            int dir = (d_aux > 0) ? 1 : -1;
            int steps = (d_aux > 0) ? (int)d_aux : (int)(-d_aux);
            if (steps > 3) steps = 3;
            for (int i = 0; i < steps; ++i)
                cw_ui_aux_step(dir);
            had_input = 1;
        }
    }

    /* 2. Key event ring (short BACK, SUB_DIAL click, SUB_DSP click) */
    if (K->input.pop_key_event) {
        uint16_t code = 0u;
        uint8_t subtype = 0u;
        while (K->input.pop_key_event(&code, &subtype) != 0u) {
            had_input = 1;
            if (code == CW_KEY_BACK) {
                if (subtype == FSX_V3_KEY_PRESS)
                    handle_back_action();
            } else if (code == CW_KEY_SUB_DIAL) {
                if (subtype == FSX_V3_KEY_PRESS)
                    cw_ui_focus_activate();
                else if (subtype == FSX_V3_KEY_LONG_PRESS)
                    handle_back_action();
            } else if (code == CW_KEY_SUB_DSP) {
                if (subtype == FSX_V3_KEY_PRESS)
                    cw_ui_aux_click();
                else if (subtype == FSX_V3_KEY_LONG_PRESS)
                    handle_back_action();
            }
        }
    }

    /* 3. Resistive touchscreen edge + debounced TAP synthesis */
    if (K->input.poll_touch) {
        int32_t tx = 0, ty = 0;
        uint32_t down = K->input.poll_touch(&tx, &ty);
        if (down != 0u) {
            if (!S->touch_down) {
                S->touch_down = 1u;
                S->touch_start_x = tx;
                S->touch_start_y = ty;
                S->touch_last_x = tx;
                S->touch_last_y = ty;
                cw_ui_handle_touch(CW_TOUCH_DOWN, (int)tx, (int)ty);
                had_input = 1;
            } else if (tx != S->touch_last_x || ty != S->touch_last_y) {
                S->touch_last_x = tx;
                S->touch_last_y = ty;
                cw_ui_handle_touch(CW_TOUCH_MOVE, (int)tx, (int)ty);
                had_input = 1;
            }
        } else if (S->touch_down) {
            S->touch_down = 0u;
            int32_t lx = S->touch_last_x;
            int32_t ly = S->touch_last_y;
            cw_ui_handle_touch(CW_TOUCH_UP, (int)lx, (int)ly);
            int32_t dx = lx - S->touch_start_x;
            int32_t dy = ly - S->touch_start_y;
            if (dx < 0) dx = -dx;
            if (dy < 0) dy = -dy;
            if (dx <= 28 && dy <= 28)
                cw_ui_handle_touch(CW_TOUCH_TAP, (int)lx, (int)ly);
            had_input = 1;
        }
    }
    return had_input;
}

static void animate_ui(uint32_t now_ms)
{
    if (__atomic_load_n(&S->hold, __ATOMIC_ACQUIRE) ||
        (uint32_t)(now_ms - S->last_anim_ms) < 50u)
        return;
    S->last_anim_ms = now_ms;

    if (S->af_peak_px > 2u) {
        S->af_peak_px = (uint8_t)((S->af_peak_px * 15u) >> 4);
        S->ui_dirty = 1u;
    }

    int lk = cw_app_lock();
    for (int i = 0; i < (int)CW_MAX_SLOTS; ++i) {
        if (!S->slots[i].live_key && S->key_glow[i] > 15u) {
            S->key_glow[i] = (uint8_t)((S->key_glow[i] * 4u) / 5u);
            S->ui_dirty = 1u;
        }
        struct cw_ui_slot *sl = &S->slots[i];
        if (sl->active && sl->split_pos > CW_HIST_COLS &&
            (int32_t)(now_ms - sl->pause_until_ms) >= 0 &&
            (uint32_t)(now_ms - sl->last_scroll_ms) >= CW_MARQUEE_STEP_MS) {
            unsigned mx = sl->split_pos - CW_HIST_COLS;
            sl->scroll_off = (sl->scroll_off < mx) ? (uint8_t)(sl->scroll_off + 1u) : 0u;
            sl->last_scroll_ms = now_ms;
            S->ui_dirty = 1u;
        }
    }
    cw_app_unlock(lk);
}

/* ---- Stack leasing for V3.0.1 RTOS tasks ------------------------------- */

static void *lease_task_stack(uint32_t bytes, uint32_t *out_token)
{
    if (!K || !K->mem.regions || !K->mem.lease || !out_token)
        return NULL;
    *out_token = 0u;
    fsx_v3_mem_region_t regs[8];
    uint32_t count = K->mem.regions(regs, 8u);
    if (count > 8u) count = 8u;
    uint32_t back = K->gfx.backbuffer ? K->gfx.backbuffer() : 0u;

    /* Pass 0: cacheable non-CODE non-FRAMEBUFFER (B1 pool);
       Pass 1: inactive framebuffer; Pass 2: any writable non-CODE region */
    for (uint32_t pass = 0u; pass < 3u; ++pass) {
        for (uint32_t i = 0u; i < count; ++i) {
            uint32_t fl = regs[i].flags;
            if ((fl & (FSX_V3_MEM_READ | FSX_V3_MEM_WRITE)) !=
                    (FSX_V3_MEM_READ | FSX_V3_MEM_WRITE) ||
                (fl & FSX_V3_MEM_CODE) != 0u ||
                regs[i].size < bytes)
                continue;
            uint32_t is_fb = (fl & FSX_V3_MEM_FRAMEBUFFER) ? 1u : 0u;
            uint32_t is_cache = (fl & FSX_V3_MEM_CACHEABLE) ? 1u : 0u;
            if (is_fb && regs[i].base == back)
                continue;
            if (pass == 0u && (!is_cache || is_fb))
                continue;
            if (pass == 1u && !is_fb)
                continue;
            fsx_v3_mem_lease_t lease;
            if (K->mem.lease(i, bytes, 16u, &lease) == FSX_V3_OK) {
                *out_token = lease.token;
                return lease.base;
            }
        }
    }
    return NULL;
}

/* ---- Core init / step / shutdown (shared by app_main & CW_SIM_TEST) ---- */

static int cw_core_init(const fsx_v3_ctx *k, int spawn_tasks)
{
    if (!k || k->abi_version != FSX_V3_ABI_VERSION ||
        k->struct_size < sizeof(fsx_v3_ctx) ||
        !k->gfx.backbuffer || !k->gfx.present || !k->gfx.fill_rect ||
        !k->gfx.draw_text_aa)
        return FSX_V3_E_INVALID;

    K = k;
    S = &g_app;
    cw_memset(&g_app, 0, sizeof(g_app));
    cw_memset(&g_skimmer, 0, sizeof(g_skimmer));
    cw_memset(g_rx_ring, 0, sizeof(g_rx_ring));
    cw_memset(g_wf_ring, 0, sizeof(g_wf_ring));
    cw_memset(g_rf_wf_ring, 0, sizeof(g_rf_wf_ring));
    cw_memset(g_blit_buf, 0, sizeof(g_blit_buf));

    S->k = k;
    S->lang = (k->sys.lang && k->sys.lang() == FSX_V3_LANG_ZH) ? FSX_V3_LANG_ZH : FSX_V3_LANG_EN;
    S->is_zh = (S->lang == FSX_V3_LANG_ZH) ? 1u : 0u;
    S->sk = &g_skimmer;
    S->rx_ring = g_rx_ring;
    S->wf_ring = g_wf_ring;
    S->rf_wf_ring = g_rf_wf_ring;
    S->blit_buf = g_blit_buf;

    /* Probe runtime capabilities cleanly for graceful RX-only degradation */
    S->has_audio_ring = ((k->capabilities & FSX_V3_CAP_AUDIO_RING) != 0u &&
                         k->audio.rx_ring_enable && k->audio.rx_read) ? 1u : 0u;
    S->has_scope      = ((k->capabilities & FSX_V3_CAP_SCOPE) != 0u &&
                         k->scope.version > 0u && k->scope.rx_enable && k->scope.rx_read) ? 1u : 0u;
    S->has_radio_ctrl = ((k->capabilities & FSX_V3_CAP_RADIO_CONTROL) != 0u &&
                         k->radio.set_freq_hz != NULL) ? 1u : 0u;
    S->has_cat_rpc    = ((k->capabilities & FSX_V3_CAP_CAT_RPC) != 0u &&
                         k->radio.cat_rpc != NULL) ? 1u : 0u;
    S->has_hw_cw      = ((k->capabilities & FSX_V3_CAP_CW) != 0u &&
                         k->tx.version == FSX_V3_TX_API_VERSION &&
                         k->tx.cw_send_text != NULL) ? 1u : 0u;
    S->has_audio_tx   = ((k->capabilities & FSX_V3_CAP_TX) != 0u &&
                         k->tx.version == FSX_V3_TX_API_VERSION &&
                         k->tx.start != NULL) ? 1u : 0u;
    S->has_rtos_tasks = ((k->capabilities & FSX_V3_CAP_RTOS_TASKS) != 0u &&
                         k->rtos.version > 0u && k->rtos.task_create != NULL) ? 1u : 0u;
    S->has_rtos_sync  = ((k->capabilities & FSX_V3_CAP_RTOS_SYNC) != 0u &&
                         k->rtos.sem_create != NULL && k->rtos.flg_create != NULL) ? 1u : 0u;

    if (S->has_rtos_sync) {
        (void)k->rtos.flg_create(0u, &S->aud_flg);
        (void)k->rtos.flg_create(0u, &S->dec_flg);
        (void)k->rtos.sem_create(1, 1, &S->state_sem);
    }

    cw_ui_init_tables(S);
    cw_skimmer_init(S->sk);

    init_default_cfg(&S->cfg);
    if (cw_cfg_load(&S->cfg) != 0 || S->cfg.magic != CW_APP_MAGIC)
        init_default_cfg(&S->cfg);
    S->gain_mode = S->cfg.gain_mode & 3u;
    S->view_mode = (S->has_scope && S->cfg.view_mode < CW_VIEW_COUNT) ? S->cfg.view_mode : CW_VIEW_DUAL;
    S->rf_span_idx = S->cfg.rf_span_idx < CW_RF_SPAN_COUNT ? S->cfg.rf_span_idx : 1u;
    S->rf_snap = S->cfg.rf_snap ? 1u : 0u;
    S->focus_id = CW_FOC_SK_SEND;

    cw_app_refresh_radio();
    S->last_vfo_hz = active_vfo_hz(&S->radio);
    S->rf_last_vfo_hz = S->last_vfo_hz;
    S->last_mode = S->radio.mode;
    S->last_pitch_hz = S->radio.cw_pitch_hz ? S->radio.cw_pitch_hz : 700u;
    S->filter_hz = S->radio.filter_hz ? S->radio.filter_hz : 500u;
    if (S->cfg.tx_tone_hz < 300u || S->cfg.tx_tone_hz > 2700u)
        S->cfg.tx_tone_hz = S->last_pitch_hz;
    if (!S->cfg.tx_text[0])
        cw_app_set_macro_cq();
    if (S->radio.mode == FSX_V3_MODE_CW_L || S->radio.mode == FSX_V3_MODE_CW_U)
        cw_skimmer_set_preferred(S->sk, S->last_pitch_hz);

    /* Configure V3.0.1 input routing: short BACK to app, S-DX passthrough, claim SUB_DIAL + SUB_DSP */
    if (k->input.set_back_mode)
        (void)k->input.set_back_mode(FSX_V3_BACK_MODE_KEY);
    if (k->input.set_key_passthrough)
        (void)k->input.set_key_passthrough(1u << (CW_KEY_SDX - 0x0300u));
    if (k->input.encoder_claim)
        (void)k->input.encoder_claim((1u << CW_ENC_SUB_DIAL) | (1u << CW_ENC_SUB_DSP));

    if (S->has_audio_ring) {
        if (k->audio.set_sample_rate)
            (void)k->audio.set_sample_rate(16000u);
        (void)k->audio.rx_ring_enable(1u);
    }
    if (S->has_scope)
        (void)k->scope.rx_enable(1u);

    if (spawn_tasks && S->has_rtos_tasks) {
        void *aud_stk = lease_task_stack(CW_AUD_STACK_BYTES, &S->aud_stack_lease);
        if (aud_stk) {
            if (k->rtos.task_create(cw_audio_task, S, aud_stk, CW_AUD_STACK_BYTES,
                                    5u, "cw-aud", &S->aud_task) != FSX_V3_OK) {
                S->aud_task = 0u;
                (void)k->mem.release(S->aud_stack_lease);
                S->aud_stack_lease = 0u;
            }
        }
        void *dec_stk = lease_task_stack(CW_DEC_STACK_BYTES, &S->dec_stack_lease);
        if (dec_stk) {
            if (k->rtos.task_create(cw_decode_task, S, dec_stk, CW_DEC_STACK_BYTES,
                                    8u, "cw-dec", &S->dec_task) != FSX_V3_OK) {
                S->dec_task = 0u;
                (void)k->mem.release(S->dec_stack_lease);
                S->dec_stack_lease = 0u;
            }
        }
    }

    S->running = 1u;
    S->ui_dirty = 1u;
    return FSX_V3_OK;
}

static void cw_core_render_and_present(void)
{
    uint32_t fb = K->gfx.backbuffer();
    if (fb == 0u)
        return;
    S->fb_addr = fb;
    cw_ui_draw_frame(S, fb);
    (void)K->gfx.present(0u, FSX_V3_SCREEN_H);
}

static void cw_core_step(void)
{
    uint64_t prev_vfo = active_vfo_hz(&S->radio);
    uint8_t prev_mode = S->radio.mode;
    uint8_t prev_tx = S->radio.is_tx;
    cw_app_refresh_radio();
    int urgent = (active_vfo_hz(&S->radio) != prev_vfo ||
                  S->radio.mode != prev_mode ||
                  S->radio.is_tx != prev_tx) ? 1 : 0;

    if (!S->cat_init_done)
        cw_cat_init_sync();
    if (S->aud_task == 0u)
        pump_audio_rx_and_tx();
    if (S->dec_task == 0u)
        process_decode_step();
    cw_pump_scope();
    if (process_input_events())
        urgent = 1;

    uint32_t now_ms = cw_app_now_ms();
    cw_app_service_tx(now_ms);
    animate_ui(now_ms);

    if (S->toast_msg[0] && (int32_t)(now_ms - S->toast_until_ms) >= 0) {
        S->toast_msg[0] = '\0';
        urgent = 1;
    }

    uint32_t since_draw = (uint32_t)(now_ms - S->last_draw_ms);
    int should_draw = 0;
    if (urgent)
        should_draw = 1;
    else if (S->ui_dirty && since_draw >= 60u)
        should_draw = 1;
    else if (since_draw >= 250u)
        should_draw = 1;

    if (S->running && should_draw) {
        S->ui_dirty = 0u;
        cw_core_render_and_present();
        S->last_draw_ms = now_ms;
    }
}

static void cw_core_shutdown(void)
{
    if (!K || !S)
        return;

    if (S->has_audio_ring && K->audio.rx_ring_enable)
        (void)K->audio.rx_ring_enable(0u);
    if (S->has_scope && K->scope.rx_enable)
        (void)K->scope.rx_enable(0u);

    if (S->orig_scope_valid && S->has_cat_rpc && K->radio.cat_rpc) {
        char cmd[12];
        cmd[0] = 'S'; cmd[1] = 'S'; cmd[2] = '0'; cmd[3] = '5';
        cmd[4] = (char)('0' + (S->orig_scope_span % 10u));
        cmd[5] = '0'; cmd[6] = '0'; cmd[7] = '0'; cmd[8] = '0';
        cmd[9] = ';'; cmd[10] = '\0';
        (void)K->radio.cat_rpc(cmd, NULL, 0u, 0u);
        cmd[3] = '6';
        cmd[4] = (char)S->orig_scope_mode;
        (void)K->radio.cat_rpc(cmd, NULL, 0u, 0u);
    }

    uint8_t cur_tx = __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE);
    if (cur_tx == CW_TX_STREAM || cur_tx == CW_TX_DRAINING ||
        (K->tx.state && K->tx.state() != FSX_V3_TX_IDLE)) {
        if (K->tx.abort)
            K->tx.abort();
    }
    if (cur_tx == CW_TX_HW_CW || S->hw_cw_ever_used) {
        if (K->tx.cw_abort)
            K->tx.cw_abort();
#ifdef CW_SIM_TEST
        g_sim_hw_abort_count++;
#endif
    }

    __atomic_store_n(&S->stop_req, 1, __ATOMIC_RELEASE);
    if (S->aud_task != 0u && K->rtos.task_request_stop)
        (void)K->rtos.task_request_stop(S->aud_task);
    if (S->dec_task != 0u && K->rtos.task_request_stop)
        (void)K->rtos.task_request_stop(S->dec_task);
    if (S->aud_flg != 0u && K->rtos.flg_set)
        (void)K->rtos.flg_set(S->aud_flg, CW_AUD_FLG_STOP);
    if (S->dec_flg != 0u && K->rtos.flg_set)
        (void)K->rtos.flg_set(S->dec_flg, CW_DEC_FLG_STOP);

    int aud_joined = (S->aud_task == 0u);
    int dec_joined = (S->dec_task == 0u);
    if (!aud_joined && K->rtos.task_wait)
        aud_joined = (K->rtos.task_wait(S->aud_task, 5000u) == FSX_V3_OK);
    if (!dec_joined && K->rtos.task_wait)
        dec_joined = (K->rtos.task_wait(S->dec_task, 5000u) == FSX_V3_OK);

    if (aud_joined && dec_joined) {
        if (S->aud_flg != 0u && K->rtos.flg_delete)
            (void)K->rtos.flg_delete(S->aud_flg);
        if (S->dec_flg != 0u && K->rtos.flg_delete)
            (void)K->rtos.flg_delete(S->dec_flg);
        if (S->state_sem != 0u && K->rtos.sem_delete)
            (void)K->rtos.sem_delete(S->state_sem);
        if (S->aud_stack_lease != 0u && K->mem.release)
            (void)K->mem.release(S->aud_stack_lease);
        if (S->dec_stack_lease != 0u && K->mem.release)
            (void)K->mem.release(S->dec_stack_lease);
    }

    S->cfg.gain_mode = S->gain_mode & 3u;
    S->cfg.view_mode = S->view_mode;
    S->cfg.rf_span_idx = S->rf_span_idx;
    S->cfg.rf_snap = S->rf_snap;
    (void)cw_cfg_save(&S->cfg);

    if (K->input.encoder_claim)
        (void)K->input.encoder_claim(0u);
    if (K->input.set_key_passthrough)
        (void)K->input.set_key_passthrough(0u);
    if (K->input.set_back_mode)
        (void)K->input.set_back_mode(FSX_V3_BACK_MODE_EXIT);

    S = NULL;
    K = NULL;
}

/* ---- V3.0.1 Entry Point ------------------------------------------------ */

int app_main(const fsx_v3_ctx *k)
{
    int rc = cw_core_init(k, 1);
    if (rc != FSX_V3_OK)
        return rc;

    /* Drain any residual touch from launcher icon tap (max 250 ms) */
    if (k->input.poll_touch && k->time.delay_ticks) {
        int32_t tx = 0, ty = 0;
        for (int i = 0; i < 25; ++i) {
            if (k->input.poll_touch(&tx, &ty) == 0u)
                break;
            k->time.delay_ticks(1);
        }
    }

    cw_core_render_and_present();
    S->last_draw_ms = cw_app_now_ms();
    S->ui_dirty = 0u;

    while (S->running && (!k->sys.exit_requested || k->sys.exit_requested() == 0u)) {
        cw_core_step();
        if (S->running && k->time.delay_ticks)
            k->time.delay_ticks(1); /* ~10 ms = 100 Hz input polling cadence */
    }

    cw_core_shutdown();
    return FSX_V3_OK;
}

/* ---- Host Simulator / Verifier Harness Exports ------------------------- */

#ifdef CW_SIM_TEST
int cw_sim_init(const fsx_v3_ctx *k)
{
    int rc = cw_core_init(k, 0);
    if (rc == FSX_V3_OK) {
        cw_core_render_and_present();
        S->last_draw_ms = cw_app_now_ms();
        S->ui_dirty = 0u;
    }
    return rc;
}

void cw_sim_step(void)
{
    if (K && S && S->running)
        cw_core_step();
}

void cw_sim_draw(uint32_t fb)
{
    if (!K || !S)
        return;
    S->fb_addr = fb;
    cw_ui_draw_frame(S, fb);
}

void cw_sim_shutdown(void)
{
    cw_core_shutdown();
}

int cw_sim_slot_info(int idx, int *out_active, int *out_hz, int *out_wpm, char *out_text, size_t cap)
{
    if (!S || idx < 0 || idx >= (int)CW_MAX_SLOTS)
        return -1;
    int lk = cw_app_lock();
    const struct cw_ui_slot *sl = &S->slots[idx];
    if (out_active) *out_active = (int)sl->active;
    if (out_hz) *out_hz = (int)sl->hz;
    if (out_wpm) *out_wpm = (int)sl->wpm;
    if (out_text && cap)
        cw_strlcpy(out_text, sl->text, cap);
    cw_app_unlock(lk);
    return 0;
}

void cw_sim_set_lang(uint32_t lang)
{
    if (!S)
        return;
    S->lang = (lang == FSX_V3_LANG_ZH) ? FSX_V3_LANG_ZH : FSX_V3_LANG_EN;
    S->is_zh = (S->lang == FSX_V3_LANG_ZH) ? 1u : 0u;
    S->ui_dirty = 1u;
}

void cw_sim_open_settings(void) { cw_ui_open_settings(); }
void cw_sim_open_kb(void)       { cw_ui_open_kb(); }
void cw_sim_close_modals(void)  { cw_ui_close_modals(); }

int      cw_sim_running(void)       { return S ? (int)S->running : 0; }
int      cw_sim_selected_slot(void) { return S ? (int)S->selected_slot : -1; }
int      cw_sim_hold(void)          { return S ? (int)S->hold : 0; }
int      cw_sim_gain_mode(void)     { return S ? (int)S->gain_mode : 0; }
int      cw_sim_view_mode(void)     { return S ? (int)S->view_mode : -1; }
int      cw_sim_rf_span_idx(void)   { return S ? (int)S->rf_span_idx : -1; }
int      cw_sim_rf_snap(void)       { return S ? (int)S->rf_snap : 0; }
uint32_t cw_sim_rf_frames(void)     { return S ? __atomic_load_n(&S->rf_frames, __ATOMIC_ACQUIRE) : 0u; }
int      cw_sim_focus_id(void)      { return S ? (int)S->focus_id : -1; }
unsigned cw_sim_filter_hz(void)     { return S ? (unsigned)S->filter_hz : 0u; }
int      cw_sim_apf_on(void)        { return S ? (int)S->apf_on : 0; }
int      cw_sim_kb_open(void)       { return S ? (int)S->kb_open : 0; }
int      cw_sim_popup_id(void)      { return S ? (int)S->popup_id : 0; }
int      cw_sim_settings_open(void) { return S ? (int)S->settings_open : 0; }
int      cw_sim_tx_state(void)      { return S ? (int)__atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) : 0; }
unsigned cw_sim_tx_wpm(void)        { return S ? (unsigned)cw_app_current_tx_wpm() : 0u; }
unsigned cw_sim_tx_hz(void)         { return S ? (unsigned)cw_app_current_tx_hz() : 0u; }
uint32_t cw_sim_rx_frames(void)     { return S ? __atomic_load_n(&S->rx_frames, __ATOMIC_ACQUIRE) : 0u; }
const char *cw_sim_tx_text(void)    { return S ? S->cfg.tx_text : ""; }
const char *cw_sim_toast_msg(void)  { return S ? S->toast_msg : ""; }

size_t          cw_sim_tx_capture_count(void) { return g_sim_tx_count; }
const int16_t  *cw_sim_tx_capture_ptr(void)   { return g_sim_tx_pcm; }
const char     *cw_sim_hw_cw_text(void)       { return g_sim_hw_cw_text; }
unsigned        cw_sim_hw_cw_wpm(void)        { return (unsigned)g_sim_hw_cw_wpm; }
uint32_t        cw_sim_hw_send_count(void)    { return g_sim_hw_send_count; }
uint32_t        cw_sim_hw_abort_count(void)   { return g_sim_hw_abort_count; }
void            cw_sim_reset_hw_counters(void)
{
    g_sim_hw_cw_text[0] = '\0';
    g_sim_hw_cw_wpm = 0u;
    g_sim_hw_send_count = 0u;
    g_sim_hw_abort_count = 0u;
    g_sim_tx_count = 0u;
}
#endif

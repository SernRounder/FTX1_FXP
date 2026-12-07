/* SPDX-License-Identifier: MIT */
/* Deep FT8/FT4/JS8 decoder for the FTX-1 (Cortex-A9 + NEON): WSJT-X "-d 3" recipe
 * (sync + coherent demod + LDPC BP + order-2 pruned OSD + QSO AP 1..6 + a7 + subtract)
 * engineered for low stack (<1 KiB/frame), shared RAM (~440 KiB), and high speed. */
#include "ft8_deep.h"
#include "js8_codec.h"
#include <ft8/constants.h>
#include <ft8/crc.h>
#include <ft8/encode.h>
#include <ft8/message.h>

#if defined(__ARM_NEON) || defined(__ARM_NEON__)
#include <arm_neon.h>
#define FT8_USE_NEON 1
#else
#define FT8_USE_NEON 0
#endif

#define TWO_PI   6.28318530717959f
#define BAUD     6.25f
#define FT4_BAUD (8000.0f / 384.0f)

#ifdef FT8_SIM_TEST
#define FT8_TRACE(...) ft8_sim_trace(__VA_ARGS__)
static uint32_t deep_stat[8];
#define DEEP_STAT(i) (++deep_stat[i])
void ft8_sim_deep_stat_impl(int *out)
{
    for (unsigned i = 0; i < 8; ++i) out[i] = (int)deep_stat[i];
    ft8_rt_memset(deep_stat, 0, sizeof(deep_stat));
}
static int DEEP_DBG_SYND, DEEP_DBG_NCHECK;
#define DEEP_DBG_RESET() (DEEP_DBG_SYND = 0, DEEP_DBG_NCHECK = 0)
#else
#define FT8_TRACE(...) ((void)0)
#define DEEP_STAT(i) ((void)0)
#define DEEP_DBG_RESET() ((void)0)
#endif

enum {
    FS = FT8_SAMPLE_RATE,
    /* Channelizer geometry (8 kHz -> 125 Hz, 20 samples/symbol). */
    BLK = 16384,
    BLK_CPLX = BLK / 2,
    BLK_HOP = 13312,
    BLK_OUT = 256,
    BLK_KEEP = 24,
    BLK_VALID = 208,
    MAX_BLOCKS = 9,
    SPEC_LO_BIN = 307,                  /* 150.0 Hz */
    SPEC_HI_BIN = 6225,                 /* 3039.6 Hz */
    SPEC_BINS = SPEC_HI_BIN - SPEC_LO_BIN + 1,
    CH_RATE = 125,
    SPS = 20,
    CH_PREROLL = 325,                   /* 2.6 s before t=0 */
    CH_CAP = CH_PREROLL + 15 * CH_RATE + 8 * BLK_VALID,
    SLICE = 256,
    TAPER = 32,
    /* FT4 channelizer geometry (8 kHz -> 250 Hz, 12 samples/symbol @ 48 ms). */
    FT4_CH_RATE = 250,
    FT4_SPS_CH = 12,
    FT4_CH_PREROLL = 500,               /* 2.0 s before t=0 */
    FT4_SLICE = 512,
    FT4_TAPER = 64,
    FT4_BLK_KEEP = 48,
    FT4_BLK_VALID = 416,
    SLICE_MAX = FT4_SLICE,
    TAPER_MAX = FT4_TAPER,
    /* Waterfall geometry: FT8/JS8 80 ms steps, 3.125 Hz bins. */
    WF_MIN_BIN = 64,                    /* 200 Hz */
    WF_FREQS = 883,                     /* candidate tones 0 .. 2956 Hz */
    WF_EXTENT = WF_FREQS + 14,
    WF_LAG_MIN = -12,
    WF_LAG_MAX = 36,
    WF_NEAR_SPAN = 23,
    WF_WINDOW_MS = 80,
    WF_TIME_OSR = 2,
    WF_FREQ_OSR = 2,
    WF_MIN_F_IDX = 64,
    /* FT4 waterfall geometry: 24 ms steps, 10.417 Hz bins. */
    FT4_WF_MIN_BIN = 10,
    FT4_WF_NUM_BINS = 135,
    FT4_WF_EXTENT = FT4_WF_NUM_BINS * 2,
    FT4_WF_FREQS = FT4_WF_EXTENT - 6,
    FT4_WF_LAG_MIN = -21,
    FT4_WF_LAG_MAX = 103,
    FT4_WF_NEAR_LO = -5,
    FT4_WF_NEAR_HI = 45,
    /* Decoder gates (aligned with WSJT-X ft8b / decode174_91 / osd174_91). */
    HITS_GATE = 7,                      /* WSJT-X ft8b: bail out when nsync <= 6 */
    HITS_COHERENT = 9,                  /* enable nsym=2,3 coherent LLR passes */
    HITS_AP = 9,                        /* enable CQ/MyCall AP passes on weak DX */
    HITS_RETRY = 10,                    /* neighboring +/-0.5 Hz / +/-8 ms retry */
    FT4_HITS_GATE = 7,                  /* FT4 has 16 Costas symbols (4-FSK) */
    FT4_HITS_COHERENT = 8,
    FT4_HITS_AP = 8,
    FT4_HITS_RETRY = 9,
    BP_ITERS = 30,
    BP_OSD_SKIP_NCHECK = 42,            /* skip OSD on hopeless non-QSO noise */
    OSD_NT = 40,
    OSD_NTHETA = 14,                    /* WSJT-X ndeep=2: order-1 unpruned, order-2 pruned */
    MAX_HARD_ERRORS = 36,               /* WSJT-X ft8b.f90:422 false-decode guard */
    JS8_MAX_HARD_ERRORS = 33,           /* tighter guard for JS8 12-bit CRC */
    JS8_OSD_MAX_HARD = 30,
    WORDS64 = 3,                        /* 3 * 64 = 192 >= 174 */
    EDGES = 581,
    JS8_LDPC_K = 87,
    JS8_LDPC_M = 87,
    JS8_EDGES = 522,
    MAX_LDPC_M = JS8_LDPC_M,
    QSO_AP_WIN_HZ = 25,                 /* +/-25 Hz priority & full QSO AP window */
    /* Fast decimated subtraction (FT8/JS8: 100 Hz gain tracking; FT4: 250 Hz). */
    TX_SPS = FT8_SYMBOL_SAMPLES,
    FRAME = FT8_TX_SYMBOLS * TX_SPS,    /* 101,120 samples */
    FT4_TX_SPS = 384,
    FT4_FRAME = FT4_NN * FT4_TX_SPS,    /* 40,320 samples */
    EDGE_CAP = 1800,
    /* Cross-slot a7 memory (previous same-parity slot). */
    A7_CAP = 32,
};

struct deep_cand {
    float f, x, s;
    uint8_t prio;
};

struct a7_entry {
    float freq_hz;
    int32_t start_sample;
    char call1[14];
    char call2[14];
    char grid4[6];
    uint8_t active;
    uint8_t matched;
};

struct deep_cand_scratch {
    float near_max[WF_FREQS], full_max[WF_FREQS];
    int8_t near_lag[WF_FREQS], full_lag[WF_FREQS];
    float acc_e[WF_FREQS], acc_t[WF_FREQS];
    float acc_e_bc[WF_FREQS], acc_t_bc[WF_FREQS];
    float row[WF_EXTENT], sorted[WF_FREQS];
    struct deep_cand cands[EDGE_CAP];
    uint16_t taken_key[FT8_DEEP_MAX_CANDS];
};

struct fast_sub_scratch {
    float sym_re[FT4_NN];
    float sym_im[FT4_NN];
    uint32_t sym_ph0[FT4_NN];
    uint32_t sym_ph_core[FT4_NN];
    uint32_t tone_inc[8];
    float tone_c0[8][4];
    float tone_s0[8][4];
    float tone_fc4[8];
    float tone_fs4[8];
    float tone_fc[8];
    float tone_fs[8];
};

_Static_assert(sizeof(struct deep_cand_scratch) <= BLK * sizeof(float),
               "deep_cand_scratch must fit inside fft_buf");
_Static_assert(sizeof(struct fast_sub_scratch) <= BLK * sizeof(float),
               "fast_sub_scratch must fit inside fft_buf");

struct ft8_deep {
    const int16_t *pcm;
    uint32_t length;
    uint32_t nblocks;

    uint8_t mode;                       /* MODE_FT8, MODE_FT4, MODE_JS8 */
    uint8_t ldpc_is_js8;                /* 0 = LDPC(174,91), 1 = LDPC(174,87) */
    uint8_t ldpc_k;
    uint8_t ldpc_m;
    uint16_t ldpc_edges;

    int16_t *spec;                      /* [MAX_BLOCKS][SPEC_BINS] interleaved I,Q */
    float inv_scale[MAX_BLOCKS];
    float *fft_buf;                     /* BLK floats (64 KiB, shared with cand/sub scratch) */
    int16_t *tw_c, *tw_s;               /* Q15 twiddles, 8192-pt complex FFT (shared with IFFT) */
    int16_t *rtw_c, *rtw_s;             /* Q15 real-FFT unpack twiddles (SPEC_BINS) */
    float taper[TAPER_MAX];
    float tone_ref[8][11][SPS * 2];             /* FT8/JS8: e^(-j2*pi*(tone*6.25+delf)*n/125) */
    float tone_ref_ft4[4][11][FT4_SPS_CH * 2];  /* FT4: e^(-j2*pi*(tone*20.833+delf)*n/250) */
    float ref_cur[8][SPS * 2];                  /* active demod reference (off stack) */
    float ref_f_off;                            /* current ref_cur frequency offset (Hz) */
    float slice_re[SLICE_MAX], slice_im[SLICE_MAX]; /* extract_channel scratch (off stack) */
    float *channel;

    /* Demodulation, BP & OSD scratch (all off stack -> <1 KiB stack frames). */
    union {
        float cs[FT8_NN][8 * 2];
        float cs4[FT4_NN][4 * 2];
    };
    float llr[FTX_LDPC_N], llr_ap[FTX_LDPC_N];
    float bmet_tmp[FTX_LDPC_N];
    float s2_tmp[512];
    float prod_tmp[MAX_LDPC_M];
    float t_tmp[EDGES];
    uint8_t nz_tmp[MAX_LDPC_M];
    float tov[EDGES];
    uint16_t edge_check[EDGES], edge_bit[EDGES];
    uint16_t bit_edges[FTX_LDPC_N][3];
    uint8_t rows[MAX_LDPC_M];
    float zsave[2][FTX_LDPC_N];
    float zn[FTX_LDPC_N], zsum[FTX_LDPC_N];
    uint8_t cw[FTX_LDPC_N];
    uint8_t apmask[FTX_LDPC_N];

    /* 64-bit packed OSD tables & scratch. */
    uint64_t gen[FTX_LDPC_K][WORDS64];
    uint64_t g[FTX_LDPC_K][WORDS64];
    uint64_t p40[FTX_LDPC_K];
    uint16_t order_tmp[FTX_LDPC_N];
    uint16_t cols[FTX_LDPC_N];
    uint8_t apmask_col[FTX_LDPC_N];
    float rel[FTX_LDPC_N];
    uint64_t c0[WORDS64];

    /* QSO-aware AP configuration & cross-slot a7 history. */
    uint16_t qso_rx_hz;
    uint16_t qso_tx_hz;
    uint8_t qso_stage;
    uint8_t has_my_ap;
    uint8_t has_dx_ap;
    uint8_t ap_my_bits[29];
    uint8_t ap_dx_bits[29];
    struct a7_entry a7_prev[2][A7_CAP];
    struct a7_entry a7_curr[2][A7_CAP];
    uint8_t a7_prev_cnt[2];
    uint8_t a7_curr_cnt[2];

    /* Fast decimated subtraction tables. */
    const float *sin_lut;
    uint32_t sin_lut_mask;
    int32_t pulse_l_inc[240];
    int32_t pulse_r_inc[240];
    int32_t pulse_l_sum;
    int32_t pulse_r_sum;
    int32_t pulse4_l_inc[128];
    int32_t pulse4_r_inc[128];
    int32_t pulse4_l_sum;
    int32_t pulse4_r_sum;
    const volatile int *abort_flag;
    uint32_t deadline_ms;
    uint8_t has_deadline;
    uint8_t spec_valid;                 /* 1 while d->spec holds valid channelizer spectra */
    uint16_t cand_limit;                /* 0 = FT8_DEEP_MAX_CANDS */
    uint8_t prof_en;
    struct ft8_deep_prof prof;
};

static inline uint32_t prof_now_us(const struct ft8_deep *d)
{
    return (d && d->prof_en && K) ? ft8_app_now_us() : 0u;
}

static inline int deep_aborted(const struct ft8_deep *d)
{
    if (!d)
        return 0;
    if (d->abort_flag && __atomic_load_n(d->abort_flag, __ATOMIC_ACQUIRE) != 0)
        return 1;
    if (d->has_deadline && K &&
        (int32_t)(d->deadline_ms - ft8_app_now_ms()) <= 0)
        return 1;
    return 0;
}

/* WSJT-X exact AP bit templates (ft8b.f90:39-46). */
static const uint8_t k_ap_cq[29] = {
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,1,0,0
};
static const uint8_t k_ap_rrr[19] = {
    0,1,1,1,1,1,1,0,1,0,0,1,0,0,1,0,0,0,1
};
static const uint8_t k_ap_73[19] = {
    0,1,1,1,1,1,1,0,1,0,0,1,0,1,0,0,0,0,1
};
static const uint8_t k_ap_rr73[19] = {
    0,1,1,1,1,1,1,0,1,0,0,1,0,0,1,1,0,0,1
};

static inline float fmaxf(float a, float b) { return a > b ? a : b; }
static inline float fabsf_fast(float x) { return x < 0.0f ? -x : x; }
static inline int iround(float x) { return (int)(x >= 0.0f ? x + 0.5f : x - 0.5f); }

/* Accurate sine/cosine for one-time table generation (range reduction + Taylor). */
static void sincos_precise(float x, float *c, float *s)
{
    const float pi = 3.14159265358979f, half = 1.57079632679490f;
    const float inv_two_pi = 0.15915494309190f;
    if (!(x >= -1.0e7f && x <= 1.0e7f)) {
        *c = 1.0f;
        *s = 0.0f;
        return;
    }
    x -= TWO_PI * ft8_dsp_floorf((x + pi) * inv_two_pi);
    if (x > pi) x -= TWO_PI;
    else if (x < -pi) x += TWO_PI;
    float neg_cos = 1.0f;
    if (x > half) { x = pi - x; neg_cos = -1.0f; }
    else if (x < -half) { x = -pi - x; neg_cos = -1.0f; }
    float x2 = x * x;
    float sn = x * (1.0f + x2 * (-1.0f / 6.0f + x2 * (1.0f / 120.0f + x2 * (-1.0f / 5040.0f + x2 * (1.0f / 362880.0f)))));
    float cs = 1.0f + x2 * (-0.5f + x2 * (1.0f / 24.0f + x2 * (-1.0f / 720.0f + x2 * (1.0f / 40320.0f + x2 * (-1.0f / 3628800.0f)))));
    *c = neg_cos * cs;
    *s = sn;
}

static inline float deep_sqrtf(float x)
{
    return ft8_dsp_sqrtf(x);
}

static inline float lut_sin(const struct ft8_deep *d, float x)
{
    float p = (x + 402.12385966f) * ((float)(d->sin_lut_mask + 1u) / TWO_PI);
    uint32_t whole = (uint32_t)p;
    float frac = p - (float)whole;
    float a = d->sin_lut[whole & d->sin_lut_mask];
    float b = d->sin_lut[(whole + 1u) & d->sin_lut_mask];
    return a + (b - a) * frac;
}

static inline float lut_cos(const struct ft8_deep *d, float x)
{
    return lut_sin(d, x + TWO_PI * 0.25f);
}

static float erf_approx(float x)
{
    float sgn = x < 0.0f ? -1.0f : 1.0f;
    float ax = x < 0.0f ? -x : x;
    float t = 1.0f / (1.0f + 0.3275911f * ax);
    float u = ax * ax, e = 0.0f;
    if (u < 28.0f) {
        float r = 1.0f - u * (1.0f / 256.0f);
        for (int i = 0; i < 8; ++i) r *= r;
        e = r;
    }
    return sgn * (1.0f - (((((1.061405429f * t - 1.453152027f) * t + 1.421413741f) * t - 0.284496736f) * t + 0.254829592f) * t) * e);
}

/* ---- FFTs (NEON-accelerated on Cortex-A9) ---------------------------------- */

static void fft_cpx(float *re, float *im, unsigned n, const int16_t *tw_c, const int16_t *tw_s, int inverse)
{
    unsigned bits = 0;
    while ((1u << bits) < n) ++bits;
    for (unsigned i = 0; i < n; ++i) {
        unsigned r = 0;
        for (unsigned b = 0; b < bits; ++b) r = (r << 1) | ((i >> b) & 1u);
        if (r > i) {
            float t = re[i]; re[i] = re[r]; re[r] = t;
            t = im[i]; im[i] = im[r]; im[r] = t;
        }
    }
    const float sc_r = 1.0f / 32768.0f;
    const float sc_i = (inverse ? -1.0f : 1.0f) / 32768.0f;
    for (unsigned len = 2; len <= n; len <<= 1u) {
        unsigned half = len >> 1, step = BLK_CPLX / len;
        if (half == 1u) {
            for (unsigned base = 0; base < n; base += 2u) {
                float vr = re[base + 1u], vi = im[base + 1u];
                re[base + 1u] = re[base] - vr;
                im[base + 1u] = im[base] - vi;
                re[base] += vr;
                im[base] += vi;
            }
            continue;
        }
        for (unsigned base = 0; base < n; base += len) {
            unsigned j = 0;
#if FT8_USE_NEON
            const float32x4_t v_scr = vdupq_n_f32(sc_r);
            const float32x4_t v_sci = vdupq_n_f32(sc_i);
            for (; j + 4u <= half; j += 4u) {
                unsigned t0 = j * step;
                float wr_a[4] = { (float)tw_c[t0], (float)tw_c[t0 + step],
                                  (float)tw_c[t0 + 2u * step], (float)tw_c[t0 + 3u * step] };
                float wi_a[4] = { (float)tw_s[t0], (float)tw_s[t0 + step],
                                  (float)tw_s[t0 + 2u * step], (float)tw_s[t0 + 3u * step] };
                float32x4_t wr = vmulq_f32(vld1q_f32(wr_a), v_scr);
                float32x4_t wi = vmulq_f32(vld1q_f32(wi_a), v_sci);
                unsigned a = base + j, b = a + half;
                float32x4_t ar = vld1q_f32(re + a), ai = vld1q_f32(im + a);
                float32x4_t br = vld1q_f32(re + b), bi = vld1q_f32(im + b);
                float32x4_t vr = vmlsq_f32(vmulq_f32(br, wr), bi, wi);
                float32x4_t vi = vmlaq_f32(vmulq_f32(br, wi), bi, wr);
                vst1q_f32(re + a, vaddq_f32(ar, vr));
                vst1q_f32(im + a, vaddq_f32(ai, vi));
                vst1q_f32(re + b, vsubq_f32(ar, vr));
                vst1q_f32(im + b, vsubq_f32(ai, vi));
            }
#endif
            for (; j < half; ++j) {
                unsigned t = j * step;
                float wr = (float)tw_c[t] * sc_r;
                float wi = (float)tw_s[t] * sc_i;
                unsigned a = base + j, b = a + half;
                float xr = re[b], xi = im[b];
                float vr = xr * wr - xi * wi, vi = xr * wi + xi * wr;
                re[b] = re[a] - vr;
                im[b] = im[a] - vi;
                re[a] += vr;
                im[a] += vi;
            }
        }
    }
}

static void fft_real_16k(struct ft8_deep *d, const int16_t *src, uint32_t count)
{
    float *zr = d->fft_buf, *zi = d->fft_buf + BLK_CPLX;
    uint32_t pairs = count / 2u < BLK_CPLX ? count / 2u : BLK_CPLX;
    if ((((uintptr_t)src) & 3u) == 0u) {
        const uint32_t *s32 = (const uint32_t *)src;
        for (uint32_t k = 0; k < pairs; ++k) {
            uint32_t w = s32[k];
            zr[k] = (float)(int16_t)(w & 0xFFFFu);
            zi[k] = (float)(int16_t)(w >> 16);
        }
        for (uint32_t k = pairs; k < BLK_CPLX; ++k) {
            zr[k] = 0.0f;
            zi[k] = 0.0f;
        }
    } else {
        for (uint32_t k = 0; k < BLK_CPLX; ++k) {
            zr[k] = k < pairs ? (float)src[2u * k] : 0.0f;
            zi[k] = k < pairs ? (float)src[2u * k + 1u] : 0.0f;
        }
    }
    fft_cpx(zr, zi, BLK_CPLX, d->tw_c, d->tw_s, 0);
    /* Unpack using precomputed Q15 twiddles (zero runtime sincos calls). */
    const float sc = 1.0f / 32767.0f;
    for (uint32_t k = SPEC_LO_BIN; k <= SPEC_HI_BIN; ++k) {
        uint32_t k1 = (BLK_CPLX - k) & (BLK_CPLX - 1u);
        if (k > BLK_CPLX / 2u && k1 >= SPEC_LO_BIN)
            continue;
        float zkr = zr[k], zki = zi[k], z1r = zr[k1], z1i = zi[k1];
        for (int pass = 0; pass < 2; ++pass) {
            uint32_t b = pass ? k1 : k;
            float ar, ai, br, bi;
            if (pass) { ar = z1r; ai = z1i; br = zkr; bi = zki; }
            else { ar = zkr; ai = zki; br = z1r; bi = z1i; }
            float er = 0.5f * (ar + br), ei = 0.5f * (ai - bi);
            float fr = 0.5f * (ar - br), fi = 0.5f * (ai + bi);
            uint32_t ti = b - SPEC_LO_BIN;
            float c = (float)d->rtw_c[ti] * sc;
            float s = (float)d->rtw_s[ti] * sc;
            zr[b] = er + (c * fi - s * fr);
            zi[b] = ei - (c * fr + s * fi);
            if (k1 == k || k1 < SPEC_LO_BIN || k1 > SPEC_HI_BIN)
                break;
        }
    }
}

/* ---- one-time tables ------------------------------------------------------- */

static void init_tables(struct ft8_deep *d)
{
    for (unsigned k = 0; k < BLK_CPLX / 2; ++k) {
        float c, s;
        sincos_precise(TWO_PI * (float)k / (float)BLK_CPLX, &c, &s);
        d->tw_c[k] = (int16_t)iround(32767.0f * c);
        d->tw_s[k] = (int16_t)iround(-32767.0f * s);
    }
    for (unsigned b = SPEC_LO_BIN; b <= SPEC_HI_BIN; ++b) {
        float c, s;
        sincos_precise(TWO_PI * (float)b / (float)BLK, &c, &s);
        d->rtw_c[b - SPEC_LO_BIN] = (int16_t)iround(32767.0f * c);
        d->rtw_s[b - SPEC_LO_BIN] = (int16_t)iround(32767.0f * s);
    }
    for (unsigned j = 0; j < TAPER_MAX; ++j)
        d->taper[j] = 0.5f * (1.0f - lut_cos(d, TWO_PI * (float)j / (2.0f * (float)TAPER_MAX)));
    for (unsigned t = 0; t < 8; ++t)
        for (unsigned j = 0; j < 11; ++j) {
            float delf = 0.5f * (float)((int)j - 5);
            for (unsigned n = 0; n < SPS; ++n) {
                float c, s;
                sincos_precise(TWO_PI * (BAUD * (float)t + delf) * (float)n / (float)CH_RATE, &c, &s);
                d->tone_ref[t][j][2u * n] = c;
                d->tone_ref[t][j][2u * n + 1u] = -s;
            }
        }
    for (unsigned t = 0; t < 4; ++t)
        for (unsigned j = 0; j < 11; ++j) {
            float delf = 1.0f * (float)((int)j - 5);
            for (unsigned n = 0; n < FT4_SPS_CH; ++n) {
                float c, s;
                sincos_precise(TWO_PI * (FT4_BAUD * (float)t + delf) * (float)n / (float)FT4_CH_RATE, &c, &s);
                d->tone_ref_ft4[t][j][2u * n] = c;
                d->tone_ref_ft4[t][j][2u * n + 1u] = -s;
            }
        }
    /* GFSK frequency pulse edge phase increments over [0, 3) symbols: FT8 bt=2, FT4 bt=1. */
    const float cp8 = 10.67312867f;
    const float fscale = 4294967296.0f / (float)FS;
    int32_t lsum = 0, rsum = 0;
    for (unsigned r = 0u; r < 240u; ++r) {
        float tl = ((float)(2u * TX_SPS + r) - 1.5f * (float)TX_SPS) / (float)TX_SPS;
        float tr = ((float)(1040u + r) - 1.5f * (float)TX_SPS) / (float)TX_SPS;
        float pl = 0.5f * (erf_approx(cp8 * (tl + 0.5f)) - erf_approx(cp8 * (tl - 0.5f)));
        float pr = 0.5f * (erf_approx(cp8 * (tr + 0.5f)) - erf_approx(cp8 * (tr - 0.5f)));
        int32_t li = iround(BAUD * pl * fscale);
        int32_t ri = iround(BAUD * pr * fscale);
        d->pulse_l_inc[r] = li;
        d->pulse_r_inc[r] = ri;
        lsum += li;
        rsum += ri;
    }
    d->pulse_l_sum = lsum;
    d->pulse_r_sum = rsum;
    const float cp4 = 5.33656434f;
    int32_t lsum4 = 0, rsum4 = 0;
    for (unsigned r = 0u; r < 128u; ++r) {
        float tl = ((float)(2u * FT4_TX_SPS + r) - 1.5f * (float)FT4_TX_SPS) / (float)FT4_TX_SPS;
        float tr = ((float)(256u + r) - 1.5f * (float)FT4_TX_SPS) / (float)FT4_TX_SPS;
        float pl = 0.5f * (erf_approx(cp4 * (tl + 0.5f)) - erf_approx(cp4 * (tl - 0.5f)));
        float pr = 0.5f * (erf_approx(cp4 * (tr + 0.5f)) - erf_approx(cp4 * (tr - 0.5f)));
        int32_t li = iround(FT4_BAUD * pl * fscale);
        int32_t ri = iround(FT4_BAUD * pr * fscale);
        d->pulse4_l_inc[r] = li;
        d->pulse4_r_inc[r] = ri;
        lsum4 += li;
        rsum4 += ri;
    }
    d->pulse4_l_sum = lsum4;
    d->pulse4_r_sum = rsum4;
}

static void init_ldpc(struct ft8_deep *d, int is_js8)
{
#if !FT8_HAS_JS8
    is_js8 = 0;
#elif !FT8_HAS_FTX
    is_js8 = 1;
#endif
    d->ldpc_is_js8 = (uint8_t)(is_js8 ? 1u : 0u);
    d->ldpc_k = is_js8 ? JS8_LDPC_K : FTX_LDPC_K;
    d->ldpc_m = is_js8 ? JS8_LDPC_M : FTX_LDPC_M;
    d->ldpc_edges = is_js8 ? JS8_EDGES : EDGES;

    ft8_rt_memset(d->gen, 0, sizeof(d->gen));
    for (unsigned r = 0; r < d->ldpc_k; ++r) {
        d->gen[r][r >> 6] = 1ull << (r & 63u);
        for (unsigned c = 0; c < d->ldpc_m; ++c) {
            uint8_t byte = 0u;
#if FT8_HAS_JS8
            if (is_js8) byte = js8_generator[c][r / 8u];
#endif
#if FT8_HAS_FTX
            if (!is_js8) byte = kFTX_LDPC_generator[c][r / 8u];
#endif
            if (byte & (0x80u >> (r % 8u))) {
                unsigned p = (unsigned)d->ldpc_k + c;
                d->gen[r][p >> 6] |= 1ull << (p & 63u);
            }
        }
    }

    unsigned e = 0;
    for (unsigned b = 0; b < FTX_LDPC_N; ++b)
        d->bit_edges[b][0] = d->bit_edges[b][1] = d->bit_edges[b][2] = 0xffffu;
    for (unsigned m = 0; m < d->ldpc_m; ++m) {
        uint8_t row_w = 0u;
#if FT8_HAS_JS8
        if (is_js8) row_w = js8_checks[m][0];
#endif
#if FT8_HAS_FTX
        if (!is_js8) row_w = kFTX_LDPC_Num_rows[m];
#endif
        d->rows[m] = row_w;
        for (unsigned j = 0; j < d->rows[m]; ++j, ++e) {
            unsigned bit = 0u;
#if FT8_HAS_JS8
            if (is_js8) {
                unsigned raw = js8_checks[m][j + 1u];
                /* Remap JS8 parity-first [0..86 | 87..173] to systematic [info | parity]. */
                bit = (raw < JS8_LDPC_K) ? (raw + JS8_LDPC_K) : (raw - JS8_LDPC_K);
            }
#endif
#if FT8_HAS_FTX
            if (!is_js8)
                bit = kFTX_LDPC_Nm[m][j] - 1u;
#endif
            unsigned slot = 0;
            while (slot < 3u && d->bit_edges[bit][slot] != 0xffffu) ++slot;
            d->edge_check[e] = (uint16_t)m;
            d->edge_bit[e] = (uint16_t)bit;
            d->bit_edges[bit][slot] = (uint16_t)e;
        }
    }
    d->ldpc_edges = (uint16_t)e;
}

struct ft8_deep *ft8_deep_create(const float *sin_lut, uint32_t sin_lut_size)
{
    /* Place ALL hot deep-decoder structures & working buffers in cacheable WB fast_pool
     * (B0 static SRAM arena + B1 + A_TAIL) in descending size order to avoid uncached SO VRAM. */
    int16_t *spec = (int16_t *)ft8_mem_alloc_fast((size_t)MAX_BLOCKS * SPEC_BINS * 2u * sizeof(int16_t), 16u);
    float *fft_buf = (float *)ft8_mem_alloc_fast(BLK * sizeof(float), 16u);
    struct ft8_deep *d = (struct ft8_deep *)ft8_mem_alloc_fast(sizeof(*d), 16u);
    if (!spec || !fft_buf || !d) {
        ft8_mem_free(fft_buf);
        ft8_mem_free(spec);
        ft8_mem_free(d);
        return NULL;
    }
    ft8_rt_memset(d, 0, sizeof(*d));
    d->spec = spec;
    d->fft_buf = fft_buf;
    d->sin_lut = sin_lut;
    d->sin_lut_mask = sin_lut_size - 1u;
    d->channel = (float *)ft8_mem_alloc_fast(CH_CAP * 2u * sizeof(float), 16u);
    d->rtw_c = (int16_t *)ft8_mem_alloc_fast(SPEC_BINS * sizeof(int16_t), 16u);
    d->rtw_s = (int16_t *)ft8_mem_alloc_fast(SPEC_BINS * sizeof(int16_t), 16u);
    d->tw_c = (int16_t *)ft8_mem_alloc_fast((BLK_CPLX / 2) * sizeof(int16_t), 16u);
    d->tw_s = (int16_t *)ft8_mem_alloc_fast((BLK_CPLX / 2) * sizeof(int16_t), 16u);
    if (!d->channel || !d->rtw_c || !d->rtw_s || !d->tw_c || !d->tw_s) {
        ft8_mem_free(d->tw_s);
        ft8_mem_free(d->tw_c);
        ft8_mem_free(d->rtw_s);
        ft8_mem_free(d->rtw_c);
        ft8_mem_free(d->channel);
        ft8_mem_free(fft_buf);
        ft8_mem_free(spec);
        ft8_mem_free(d);
        return NULL;
    }
    init_tables(d);
    d->mode = (uint8_t)FT8_DEFAULT_MODE;
    init_ldpc(d, FT8_DEFAULT_MODE == MODE_JS8);
    return d;
}

void ft8_deep_set_mode(struct ft8_deep *d, enum ft8_mode mode)
{
    if (!d)
        return;
    if (d->mode != (uint8_t)mode) {
        d->mode = (uint8_t)mode;
        d->a7_prev_cnt[0] = d->a7_prev_cnt[1] = 0u;
        d->a7_curr_cnt[0] = d->a7_curr_cnt[1] = 0u;
    }
    int want_js8 = (mode == MODE_JS8);
    if ((int)d->ldpc_is_js8 != want_js8)
        init_ldpc(d, want_js8);
}

float *ft8_deep_fft_scratch(struct ft8_deep *deep)
{
    return deep ? deep->fft_buf : NULL;
}

static int encode_call_29bits(const char *call1, const char *call2, uint8_t out_c1[29], uint8_t out_c2[29])
{
#if FT8_HAS_FTX
    if (!call1 || !call1[0] || ft8_rt_strcmp(call1, "N0CALL") == 0)
        return 0;
    const char *c2 = (call2 && call2[0] && ft8_rt_strcmp(call2, "N0CALL") != 0) ? call2 : "K1JT";
    char buf[40];
    ft8_rt_snprintf(buf, sizeof(buf), "%s %s R-10", call1, c2);
    ftx_message_t msg;
    ft8_rt_memset(&msg, 0, sizeof(msg));
    if (ftx_message_encode(&msg, NULL, buf) != FTX_MESSAGE_RC_OK)
        return 0;
    /* Verify standard message i3 == 1 (bits 74..76 == 0,0,1) and genuine standard 28-bit calls
     * (n28 >= NTOKENS + MAX22 = 6257896) so modifiers like "POTA"/"DX" cannot hash as call2. */
    uint8_t i3 = (uint8_t)(((msg.payload[9] >> 3) & 7u));
    if (i3 != 1u)
        return 0;
    uint32_t n28_1 = 0u, n28_2 = 0u;
    for (unsigned i = 0; i < 28u; ++i) {
        n28_1 = (n28_1 << 1) | ((msg.payload[i / 8u] >> (7u - i % 8u)) & 1u);
        unsigned b = 29u + i;
        n28_2 = (n28_2 << 1) | ((msg.payload[b / 8u] >> (7u - b % 8u)) & 1u);
    }
    if (n28_1 < 6257896u || n28_2 < 6257896u)
        return 0;
    if (out_c1)
        for (unsigned i = 0; i < 29u; ++i)
            out_c1[i] = (msg.payload[i / 8u] >> (7u - i % 8u)) & 1u;
    if (out_c2)
        for (unsigned i = 0; i < 29u; ++i) {
            unsigned b = 29u + i;
            out_c2[i] = (msg.payload[b / 8u] >> (7u - b % 8u)) & 1u;
        }
    return 1;
#else
    (void)call1; (void)call2; (void)out_c1; (void)out_c2;
    return 0;
#endif
}

void ft8_deep_set_qso(struct ft8_deep *d, const struct ft8_deep_qso_ctx *qso)
{
    if (!d)
        return;
    d->qso_rx_hz = qso ? qso->rx_hz : 0u;
    d->qso_tx_hz = qso ? qso->tx_hz : 0u;
    d->qso_stage = qso ? qso->qso_stage : 0u;
    d->has_my_ap = 0u;
    d->has_dx_ap = 0u;
    if (qso) {
        uint8_t p = qso->parity & 1u;
        /* Promote previous current-slot a7 list into prev for this parity when starting a new slot. */
        ft8_rt_memcpy(d->a7_prev[p], d->a7_curr[p], sizeof(d->a7_prev[p]));
        d->a7_prev_cnt[p] = d->a7_curr_cnt[p];
        d->a7_curr_cnt[p] = 0u;
        for (unsigned i = 0; i < d->a7_prev_cnt[p]; ++i)
            d->a7_prev[p][i].matched = 0u;
        if (qso->my_call[0] && ft8_rt_strcmp(qso->my_call, "N0CALL") != 0) {
            if (qso->dx_call[0] && ft8_rt_strcmp(qso->dx_call, "N0CALL") != 0) {
                if (encode_call_29bits(qso->my_call, qso->dx_call, d->ap_my_bits, d->ap_dx_bits)) {
                    d->has_my_ap = 1u;
                    d->has_dx_ap = 1u;
                }
            }
            if (!d->has_my_ap && encode_call_29bits(qso->my_call, NULL, d->ap_my_bits, NULL))
                d->has_my_ap = 1u;
        }
    }
}

static inline int is_near_qso(const struct ft8_deep *d, float freq_hz)
{
    if (!d->has_my_ap && !d->has_dx_ap)
        return 0;
    if (d->qso_rx_hz && fabsf_fast(freq_hz - (float)d->qso_rx_hz) <= (float)QSO_AP_WIN_HZ)
        return 1;
    if (d->qso_tx_hz && fabsf_fast(freq_hz - (float)d->qso_tx_hz) <= (float)QSO_AP_WIN_HZ)
        return 1;
    return 0;
}

/* ---- channelizer ----------------------------------------------------------- */

void ft8_deep_set_abort_flag(struct ft8_deep *d, const volatile int *abort_flag)
{
    if (d)
        d->abort_flag = abort_flag;
}

void ft8_deep_set_deadline(struct ft8_deep *d, uint32_t deadline_ms, int enable)
{
    if (!d)
        return;
    d->deadline_ms = deadline_ms;
    d->has_deadline = enable ? 1u : 0u;
}

void ft8_deep_prof_begin(struct ft8_deep *d, int enable)
{
    if (!d)
        return;
    d->prof_en = enable ? 1u : 0u;
    ft8_rt_memset(&d->prof, 0, sizeof(d->prof));
}

void ft8_deep_prof_get(const struct ft8_deep *d, struct ft8_deep_prof *out)
{
    if (!out)
        return;
    if (!d) {
        ft8_rt_memset(out, 0, sizeof(*out));
        return;
    }
    *out = d->prof;
}

void ft8_deep_set_cand_limit(struct ft8_deep *d, int max_cands)
{
    if (!d)
        return;
    if (max_cands <= 0 || max_cands > FT8_DEEP_MAX_CANDS)
        d->cand_limit = 0u;
    else
        d->cand_limit = (uint16_t)max_cands;
}

void ft8_deep_invalidate_spec(struct ft8_deep *d)
{
    if (d)
        d->spec_valid = 0u;
}

void ft8_deep_begin(struct ft8_deep *d, const int16_t *pcm, uint32_t length)
{
    uint32_t t0 = prof_now_us(d);
    d->pcm = pcm;
    d->length = length;
    d->spec_valid = 1u;
    uint32_t nb = length > BLK ? (length - BLK + BLK_HOP - 1u) / BLK_HOP + 2u : 1u;
    d->nblocks = nb < MAX_BLOCKS ? nb : MAX_BLOCKS;
    for (uint32_t b = 0; b < d->nblocks; ++b) {
        if (deep_aborted(d)) {
            d->nblocks = b;
            return;
        }
        uint32_t start = b * BLK_HOP;
        fft_real_16k(d, pcm + start, length > start ? length - start : 0u);
        float *zr = d->fft_buf, *zi = d->fft_buf + BLK_CPLX;
        float peak2 = 1.0f;
        for (uint32_t k = SPEC_LO_BIN; k <= SPEC_HI_BIN; ++k) {
            float p2 = zr[k] * zr[k] + zi[k] * zi[k];
            if (p2 > peak2) peak2 = p2;
        }
        float scale = 30000.0f / deep_sqrtf(peak2);
        int16_t *dst = d->spec + (size_t)b * SPEC_BINS * 2u;
        for (uint32_t k = SPEC_LO_BIN; k <= SPEC_HI_BIN; ++k) {
            dst[2u * (k - SPEC_LO_BIN)] = (int16_t)iround(zr[k] * scale);
            dst[2u * (k - SPEC_LO_BIN) + 1u] = (int16_t)iround(zi[k] * scale);
        }
        d->inv_scale[b] = 1.0f / scale;
    }
    if (d->prof_en)
        d->prof.begin_us += prof_now_us(d) - t0;
}

const int16_t *ft8_deep_pcm(struct ft8_deep *d) { return d ? d->pcm : NULL; }
uint32_t ft8_deep_len(struct ft8_deep *d) { return d ? d->length : 0u; }

static void extract_channel(struct ft8_deep *d, float f0)
{
    const int is_ft4 = (d->mode == MODE_FT4);
    const unsigned slice = is_ft4 ? FT4_SLICE : SLICE;
    const unsigned taper_n = is_ft4 ? FT4_TAPER : TAPER;
    const unsigned keep = is_ft4 ? FT4_BLK_KEEP : BLK_KEEP;
    const unsigned valid = is_ft4 ? FT4_BLK_VALID : BLK_VALID;
    const unsigned preroll = is_ft4 ? FT4_CH_PREROLL : CH_PREROLL;
    const float df = (float)FS / (float)BLK;
    int center = iround((f0 + (is_ft4 ? (1.5f * FT4_BAUD) : (3.5f * BAUD))) / df);
    int lo = center - (int)(slice / 2u);
    int cb0 = iround(f0 / df);
    unsigned shift = (unsigned)(lo - cb0) & (slice - 1u);
    /* Zero only uncovered prefix/suffix regions (saves ~20 KiB uncached VRAM writes per cand). */
    ft8_rt_memset(d->channel, 0, (size_t)preroll * 2u * sizeof(float));
    float *re = d->slice_re, *im = d->slice_im;
    uint32_t written_end = preroll;
    for (uint32_t b = 0; b < d->nblocks; ++b) {
        if (preroll + (b + 1u) * valid + keep > CH_CAP)
            break;
        const int16_t *sp = d->spec + (size_t)b * SPEC_BINS * 2u;
        int idx = lo - SPEC_LO_BIN;
        float sc = d->inv_scale[b];
        ft8_rt_memset(re, 0, slice * sizeof(float));
        ft8_rt_memset(im, 0, slice * sizeof(float));
        for (unsigned j = 0; j < slice; ++j) {
            int bin = idx + (int)j;
            if (bin < 0 || bin >= (int)SPEC_BINS)
                continue;
            float taper = 1.0f;
            if (j < taper_n)
                taper = d->taper[is_ft4 ? j : (j << 1)];
            else if (j >= slice - taper_n)
                taper = d->taper[is_ft4 ? (slice - 1u - j) : ((slice - 1u - j) << 1)];
            float st = sc * taper;
            unsigned out = (j + shift) & (slice - 1u);
            re[out] = (float)sp[2u * bin] * st;
            im[out] = (float)sp[2u * bin + 1u] * st;
        }
        fft_cpx(re, im, slice, d->tw_c, d->tw_s, 1);
        /* Remove block-start carrier phase so symbols crossing block joins stay coherent. */
        uint32_t turns = ((uint32_t)cb0 * (b * BLK_HOP)) & (BLK - 1u);
        float pc, ps;
        sincos_precise(-TWO_PI * (float)turns / (float)BLK, &pc, &ps);
        /* Preserve initial [0..keep-1] (0..192 ms) on block 0 instead of zeroing early signal. */
        unsigned k0 = (b == 0u) ? 0u : keep;
        float *dst = d->channel + 2u * (preroll + b * valid + k0);
        for (unsigned k = k0; k < keep + valid; ++k) {
            float r = re[k], q = im[k];
            dst[2u * (k - k0)] = r * pc - q * ps;
            dst[2u * (k - k0) + 1u] = r * ps + q * pc;
        }
        written_end = preroll + (b + 1u) * valid + keep;
    }
    if (written_end < CH_CAP)
        ft8_rt_memset(d->channel + 2u * written_end, 0,
                      (size_t)(CH_CAP - written_end) * 2u * sizeof(float));
}

/* ---- coarse candidates (sync8 for FT8/JS8, sync4 for FT4 + QSO prio) ------- */

static float pwr_lut[256];
static int pwr_ready = 0;

#if FT8_HAS_FT8 || FT8_HAS_JS8
static void wf_row(const uint8_t *wf, int step, float *row)
{
    uint32_t blk = (uint32_t)(step >> 1), sub = (uint32_t)(step & 1u);
    const uint8_t *base = wf + (size_t)(blk * WF_TIME_OSR + sub) * WF_FREQ_OSR * FT8_NUM_BINS;
    for (unsigned i = 0; i < WF_EXTENT; ++i) {
        unsigned b = WF_MIN_BIN + i, k = (b - WF_MIN_F_IDX) / 2u, fsub = (b - WF_MIN_F_IDX) & 1u;
        row[i] = pwr_lut[base[fsub * FT8_NUM_BINS + k]];
    }
}
#endif

#if FT8_HAS_FT4
static void wf_row_ft4(const uint8_t *wf, int step, float *row)
{
    uint32_t blk = (uint32_t)(step >> 1), sub = (uint32_t)(step & 1u);
    const uint8_t *base = wf + (size_t)(blk * WF_TIME_OSR + sub) * WF_FREQ_OSR * FT4_WF_NUM_BINS;
    for (unsigned i = 0; i < FT4_WF_EXTENT; ++i)
        row[i] = pwr_lut[base[(i & 1u) * FT4_WF_NUM_BINS + (i >> 1)]];
}
#endif

static void shell_sort(float *v, unsigned n)
{
    for (unsigned gap = n / 2u; gap; gap >>= 1u)
        for (unsigned i = gap; i < n; ++i) {
            float x = v[i];
            unsigned j = i;
            while (j >= gap && v[j - gap] > x) { v[j] = v[j - gap]; j -= gap; }
            v[j] = x;
        }
}

#if FT8_HAS_FT8 || FT8_HAS_JS8
static inline const uint8_t *active_costas8(const struct ft8_deep *d)
{
#if FT8_HAS_JS8 && FT8_HAS_FT8
    return (d->mode == MODE_JS8) ? js8_costas_pattern : kFT8_Costas_pattern;
#elif FT8_HAS_JS8
    (void)d;
    return js8_costas_pattern;
#else
    (void)d;
    return kFT8_Costas_pattern;
#endif
}
#endif

#if FT8_HAS_FT4
static int ft4_deep_candidates(struct ft8_deep *d, const uint8_t *wf, uint32_t steps, float sync_min,
                               float frequency_hz[FT8_DEEP_MAX_CANDS], float xdt_s[FT8_DEEP_MAX_CANDS],
                               float sync[FT8_DEEP_MAX_CANDS])
{
    if (!wf || steps < 150u)
        return 0;
    int w_max = (int)steps - 1 - 140;
    if (w_max > FT4_WF_LAG_MAX) w_max = FT4_WF_LAG_MAX;
    if (w_max < FT4_WF_LAG_MIN + 2)
        return 0;
    /* Mirror uncached SO-VRAM waterfall linearly into cacheable d->spec before scanning. */
    const size_t spec_cap = (size_t)MAX_BLOCKS * SPEC_BINS * 2u * sizeof(int16_t);
    size_t wf_bytes = (size_t)steps * WF_FREQ_OSR * FT4_WF_NUM_BINS;
    if (!d->spec_valid && d->spec && wf_bytes <= spec_cap) {
        ft8_rt_memcpy(d->spec, wf, wf_bytes);
        wf = (const uint8_t *)d->spec;
    }
    struct deep_cand_scratch *sc = (struct deep_cand_scratch *)d->fft_buf;
    for (unsigned i = 0; i < FT4_WF_FREQS; ++i) {
        sc->near_max[i] = 0.0f;
        sc->full_max[i] = 0.0f;
        sc->near_lag[i] = 0;
        sc->full_lag[i] = 0;
    }
    for (int w0 = FT4_WF_LAG_MIN; w0 <= w_max; ++w0) {
        ft8_rt_memset(sc->acc_e, 0, FT4_WF_FREQS * sizeof(float));
        ft8_rt_memset(sc->acc_t, 0, FT4_WF_FREQS * sizeof(float));
        ft8_rt_memset(sc->acc_e_bc, 0, FT4_WF_FREQS * sizeof(float));
        ft8_rt_memset(sc->acc_t_bc, 0, FT4_WF_FREQS * sizeof(float));
        for (unsigned blk = 0; blk < 4u; ++blk)
            for (unsigned n = 0; n < 4u; ++n) {
                int w = w0 + 2 * (1 + 33 * (int)blk + (int)n);
                if (w < 0 || w >= (int)steps)
                    continue;
                wf_row_ft4(wf, w, sc->row);
                unsigned tone = 2u * kFT4_Costas_pattern[blk][n];
                const float *row = sc->row;
                for (unsigned i = 0; i < FT4_WF_FREQS; ++i) {
                    float te = row[i + tone];
                    float tt = row[i] + row[i + 2] + row[i + 4] + row[i + 6];
                    sc->acc_e[i] += te;
                    sc->acc_t[i] += tt;
                    if (blk >= 1u) {
                        sc->acc_e_bc[i] += te;
                        sc->acc_t_bc[i] += tt;
                    }
                }
            }
        int in_near = (w0 >= FT4_WF_NEAR_LO && w0 <= FT4_WF_NEAR_HI);
        int8_t lag_idx = (int8_t)(w0 - FT4_WF_LAG_MIN);
        for (unsigned i = 0; i < FT4_WF_FREQS; ++i) {
            float s_all = sc->acc_e[i] / fmaxf((sc->acc_t[i] - sc->acc_e[i]) * (1.0f / 3.0f), 1.0e-30f);
            float s_mid = sc->acc_e_bc[i] / fmaxf((sc->acc_t_bc[i] - sc->acc_e_bc[i]) * (1.0f / 3.0f), 1.0e-30f);
            float s = s_all > s_mid ? s_all : s_mid;
            if (in_near && s > sc->near_max[i]) { sc->near_max[i] = s; sc->near_lag[i] = lag_idx; }
            if (s > sc->full_max[i]) { sc->full_max[i] = s; sc->full_lag[i] = lag_idx; }
        }
    }
    ft8_rt_memcpy(sc->sorted, sc->near_max, FT4_WF_FREQS * sizeof(float));
    shell_sort(sc->sorted, FT4_WF_FREQS);
    float base_near = fmaxf(sc->sorted[(FT4_WF_FREQS * 2u) / 5u], 1.0e-30f);
    ft8_rt_memcpy(sc->sorted, sc->full_max, FT4_WF_FREQS * sizeof(float));
    shell_sort(sc->sorted, FT4_WF_FREQS);
    float base_full = fmaxf(sc->sorted[(FT4_WF_FREQS * 2u) / 5u], 1.0e-30f);
    unsigned nc = 0;
    for (unsigned i = 0; i < FT4_WF_FREQS && nc + 1u < EDGE_CAP; ++i) {
        float f = (float)(FT4_WF_MIN_BIN * 2u + i) * (FT4_BAUD * 0.5f);
        if (f < 200.0f || f > 2920.0f)
            continue;
        float sn = sc->near_max[i] / base_near;
        float sf = sc->full_max[i] / base_full;
        uint8_t pr = (uint8_t)is_near_qso(d, f);
        float thr = pr ? (sync_min * 0.85f) : sync_min;
        if (sn >= thr) {
            sc->cands[nc].f = f;
            sc->cands[nc].x = 0.024f * (float)((int)sc->near_lag[i] + FT4_WF_LAG_MIN + 1) - 0.5f;
            sc->cands[nc].s = sn;
            sc->cands[nc].prio = pr;
            ++nc;
        }
        if (sc->full_lag[i] != sc->near_lag[i] && sf >= thr) {
            sc->cands[nc].f = f;
            sc->cands[nc].x = 0.024f * (float)((int)sc->full_lag[i] + FT4_WF_LAG_MIN + 1) - 0.5f;
            sc->cands[nc].s = sf;
            sc->cands[nc].prio = pr;
            ++nc;
        }
    }
    for (unsigned gap = nc / 2u; gap; gap >>= 1u)
        for (unsigned i = gap; i < nc; ++i) {
            struct deep_cand v = sc->cands[i];
            unsigned j = i;
            while (j >= gap &&
                   (sc->cands[j - gap].prio < v.prio ||
                    (sc->cands[j - gap].prio == v.prio && sc->cands[j - gap].s < v.s))) {
                sc->cands[j] = sc->cands[j - gap];
                j -= gap;
            }
            sc->cands[j] = v;
        }
    unsigned cap = (d->cand_limit > 0u && d->cand_limit < FT8_DEEP_MAX_CANDS)
                 ? (unsigned)d->cand_limit : (unsigned)FT8_DEEP_MAX_CANDS;
    const unsigned qso_cap = (d->cand_limit > 0u) ? 4u : cap;
    unsigned kept = 0u, qso_kept = 0u, norm_kept = 0u;
    for (unsigned k = 0; k < nc && kept < FT8_DEEP_MAX_CANDS; ++k) {
        if (sc->cands[k].prio) {
            if (qso_kept >= qso_cap)
                continue;
        } else {
            if (norm_kept >= cap)
                break;
        }
        unsigned key = (unsigned)iround(sc->cands[k].f / FT4_BAUD) * 256u
                     + (unsigned)(iround((sc->cands[k].x + 0.5f) * 20.833333f) + 64);
        int dup = 0;
        for (unsigned j = 0; j < kept && !dup; ++j)
            dup = sc->taken_key[j] == key;
        if (dup)
            continue;
        sc->taken_key[kept] = (uint16_t)key;
        frequency_hz[kept] = sc->cands[k].f;
        xdt_s[kept] = sc->cands[k].x;
        sync[kept] = sc->cands[k].s;
        ++kept;
        if (sc->cands[k].prio)
            qso_kept++;
        else
            norm_kept++;
    }
    return (int)kept;
}
#endif

int ft8_deep_candidates(struct ft8_deep *d, const uint8_t *wf, uint32_t steps, float sync_min,
                        float frequency_hz[FT8_DEEP_MAX_CANDS], float xdt_s[FT8_DEEP_MAX_CANDS],
                        float sync[FT8_DEEP_MAX_CANDS])
{
    uint32_t t0 = prof_now_us(d);
    if (!pwr_ready) {
        float v = 1.0e-12f;
        for (unsigned i = 0; i < 256; ++i) { pwr_lut[i] = v; v *= 1.122018454f; }
        pwr_ready = 1;
    }
#if FT8_HAS_FT4
    if (d->mode == MODE_FT4) {
        int r = ft4_deep_candidates(d, wf, steps, sync_min, frequency_hz, xdt_s, sync);
        if (d->prof_en) d->prof.cands_us += prof_now_us(d) - t0;
        return r;
    }
#endif
#if FT8_HAS_FT8 || FT8_HAS_JS8
    const uint8_t *costas = active_costas8(d);
    if (!wf || steps < 90)
        return 0;
    const int early_ft8 = (d->mode == MODE_FT8 && steps < 165u);
    int w_max = (int)steps - 1 - 72 - 12 + (early_ft8 ? 24 : 0);
    if (w_max > WF_LAG_MAX) w_max = WF_LAG_MAX;
    if (w_max < WF_LAG_MIN + 2)
        return 0;
    /* Mirror uncached SO-VRAM waterfall linearly into cacheable d->spec before scanning. */
    const size_t spec_cap = (size_t)MAX_BLOCKS * SPEC_BINS * 2u * sizeof(int16_t);
    size_t wf_bytes = (size_t)steps * WF_FREQ_OSR * FT8_NUM_BINS;
    if (!d->spec_valid && d->spec && wf_bytes <= spec_cap) {
        ft8_rt_memcpy(d->spec, wf, wf_bytes);
        wf = (const uint8_t *)d->spec;
    }
    struct deep_cand_scratch *sc = (struct deep_cand_scratch *)d->fft_buf;
    for (unsigned i = 0; i < WF_FREQS; ++i) {
        sc->near_max[i] = 0.0f;
        sc->full_max[i] = 0.0f;
        sc->near_lag[i] = 0;
        sc->full_lag[i] = 0;
    }
    for (int w0 = WF_LAG_MIN; w0 <= w_max; ++w0) {
        ft8_rt_memset(sc->acc_e, 0, WF_FREQS * sizeof(float));
        ft8_rt_memset(sc->acc_t, 0, WF_FREQS * sizeof(float));
        ft8_rt_memset(sc->acc_e_bc, 0, WF_FREQS * sizeof(float));
        ft8_rt_memset(sc->acc_t_bc, 0, WF_FREQS * sizeof(float));
        for (unsigned blk = 0; blk < 3; ++blk) {
            int add_bc = early_ft8 ? (blk <= 1u) : (blk >= 1u);
            for (unsigned n = 0; n < 7; ++n) {
                int w = w0 + 2 * (int)n + 72 * (int)blk;
                if (w < 0 || w >= (int)steps)
                    continue;
                wf_row(wf, w, sc->row);
                unsigned tone = 2u * costas[n];
                const float *row = sc->row;
                float *e = sc->acc_e, *t = sc->acc_t;
                if (add_bc) {
                    float *ebc = sc->acc_e_bc, *tbc = sc->acc_t_bc;
                    for (unsigned i = 0; i < WF_FREQS; ++i) {
                        /* WSJT-X sync8.f90:66 sums tones 0..6 (7 tones, 6 non-Costas). */
                        float te = row[i + tone];
                        float tt = row[i] + row[i + 2] + row[i + 4] + row[i + 6] +
                                   row[i + 8] + row[i + 10] + row[i + 12];
                        e[i] += te;
                        t[i] += tt;
                        ebc[i] += te;
                        tbc[i] += tt;
                    }
                } else {
                    for (unsigned i = 0; i < WF_FREQS; ++i) {
                        float te = row[i + tone];
                        float tt = row[i] + row[i + 2] + row[i + 4] + row[i + 6] +
                                   row[i + 8] + row[i + 10] + row[i + 12];
                        e[i] += te;
                        t[i] += tt;
                    }
                }
            }
        }
        int in_near = w0 < WF_LAG_MIN + (int)WF_NEAR_SPAN;
        int8_t lag_idx = (int8_t)(w0 - WF_LAG_MIN);
        for (unsigned i = 0; i < WF_FREQS; ++i) {
            float s_abc = sc->acc_e[i] / fmaxf((sc->acc_t[i] - sc->acc_e[i]) * (1.0f / 6.0f), 1.0e-30f);
            float s_bc = sc->acc_e_bc[i] / fmaxf((sc->acc_t_bc[i] - sc->acc_e_bc[i]) * (1.0f / 6.0f), 1.0e-30f);
            float s = s_abc > s_bc ? s_abc : s_bc;
            if (in_near && s > sc->near_max[i]) { sc->near_max[i] = s; sc->near_lag[i] = lag_idx; }
            if (s > sc->full_max[i]) { sc->full_max[i] = s; sc->full_lag[i] = lag_idx; }
        }
    }
    ft8_rt_memcpy(sc->sorted, sc->near_max, WF_FREQS * sizeof(float));
    shell_sort(sc->sorted, WF_FREQS);
    float base_near = fmaxf(sc->sorted[(WF_FREQS * 2u) / 5u], 1.0e-30f);
    ft8_rt_memcpy(sc->sorted, sc->full_max, WF_FREQS * sizeof(float));
    shell_sort(sc->sorted, WF_FREQS);
    float base_full = fmaxf(sc->sorted[(WF_FREQS * 2u) / 5u], 1.0e-30f);
    unsigned nc = 0;
    for (unsigned i = 0; i < WF_FREQS && nc + 1u < EDGE_CAP; ++i) {
        float f = (float)(WF_MIN_BIN + i) * ((float)FS / (float)FT8_NFFT);
        float sn = sc->near_max[i] / base_near;
        float sf = sc->full_max[i] / base_full;
        uint8_t pr = (uint8_t)is_near_qso(d, f);
        float thr = pr ? (sync_min * 0.85f) : sync_min;
        if (sn >= thr) {
            sc->cands[nc].f = f;
            sc->cands[nc].x = WF_WINDOW_MS * 0.001f * (float)(sc->near_lag[i] + WF_LAG_MIN + 1) - 0.5f;
            sc->cands[nc].s = sn;
            sc->cands[nc].prio = pr;
            ++nc;
        }
        if (sc->full_lag[i] != sc->near_lag[i] && sf >= thr) {
            sc->cands[nc].f = f;
            sc->cands[nc].x = WF_WINDOW_MS * 0.001f * (float)(sc->full_lag[i] + WF_LAG_MIN + 1) - 0.5f;
            sc->cands[nc].s = sf;
            sc->cands[nc].prio = pr;
            ++nc;
        }
    }
    /* Sort: QSO-window candidates first, then strongest sync first. */
    for (unsigned gap = nc / 2u; gap; gap >>= 1u)
        for (unsigned i = gap; i < nc; ++i) {
            struct deep_cand v = sc->cands[i];
            unsigned j = i;
            while (j >= gap &&
                   (sc->cands[j - gap].prio < v.prio ||
                    (sc->cands[j - gap].prio == v.prio && sc->cands[j - gap].s < v.s))) {
                sc->cands[j] = sc->cands[j - gap];
                j -= gap;
            }
            sc->cands[j] = v;
        }
    unsigned cap = (d->cand_limit > 0u && d->cand_limit < FT8_DEEP_MAX_CANDS)
                 ? (unsigned)d->cand_limit : (unsigned)FT8_DEEP_MAX_CANDS;
    const unsigned qso_cap = (d->mode != MODE_JS8 && d->cand_limit > 0u) ? 4u : cap;
    unsigned kept = 0u, qso_kept = 0u, norm_kept = 0u;
    for (unsigned k = 0; k < nc && kept < FT8_DEEP_MAX_CANDS; ++k) {
        if (sc->cands[k].prio) {
            if (qso_kept >= qso_cap)
                continue;
        } else {
            if (norm_kept >= cap)
                break;
        }
        unsigned key = (unsigned)iround(sc->cands[k].f / BAUD) * 128u
                     + (unsigned)(iround((sc->cands[k].x + 0.5f) * 12.5f) + 64);
        int dup = 0;
        for (unsigned j = 0; j < kept && !dup; ++j)
            dup = sc->taken_key[j] == key;
        if (dup)
            continue;
        sc->taken_key[kept] = (uint16_t)key;
        frequency_hz[kept] = sc->cands[k].f;
        xdt_s[kept] = sc->cands[k].x;
        sync[kept] = sc->cands[k].s;
        ++kept;
        if (sc->cands[k].prio)
            ++qso_kept;
        else
            ++norm_kept;
    }
    if (d->prof_en)
        d->prof.cands_us += prof_now_us(d) - t0;
    return (int)kept;
#else
    (void)d; (void)wf; (void)steps; (void)sync_min; (void)frequency_hz; (void)xdt_s; (void)sync;
    return 0;
#endif
}

/* ---- fine sync and NEON demodulation --------------------------------------- */

static void select_refs(struct ft8_deep *d, int jf, float frac_hz)
{
    const int is_ft4 = (d->mode == MODE_FT4);
    const unsigned ntones = is_ft4 ? 4u : 8u;
    const unsigned sps = is_ft4 ? FT4_SPS_CH : SPS;
    const float df_step = is_ft4 ? 1.0f : 0.5f;
    const float baud = is_ft4 ? FT4_BAUD : BAUD;
    const float rate = is_ft4 ? (float)FT4_CH_RATE : (float)CH_RATE;
    d->ref_f_off = df_step * (float)(jf - 5) + frac_hz;
    for (unsigned t = 0; t < ntones; ++t) {
        if (frac_hz == 0.0f) {
            if (is_ft4)
                ft8_rt_memcpy(d->ref_cur[t], d->tone_ref_ft4[t][jf], FT4_SPS_CH * 2u * sizeof(float));
            else
                ft8_rt_memcpy(d->ref_cur[t], d->tone_ref[t][jf], sizeof(d->ref_cur[t]));
            continue;
        }
        float delf = d->ref_f_off;
        for (unsigned n = 0; n < sps; ++n) {
            float c, s;
            sincos_precise(TWO_PI * (baud * (float)t + delf) * (float)n / rate, &c, &s);
            d->ref_cur[t][2u * n] = c;
            d->ref_cur[t][2u * n + 1u] = -s;
        }
    }
}

static inline void dot_cpx(const float *c, const float *r, unsigned sps, float *zr_out, float *zi_out)
{
#if FT8_USE_NEON
    float32x4_t acc_r = vdupq_n_f32(0.0f);
    float32x4_t acc_i = vdupq_n_f32(0.0f);
    for (unsigned n = 0; n < sps; n += 4u) {
        float32x4x2_t cv = vld2q_f32(c + 2u * n);
        float32x4x2_t rv = vld2q_f32(r + 2u * n);
        acc_r = vmlaq_f32(acc_r, cv.val[0], rv.val[0]);
        acc_r = vmlsq_f32(acc_r, cv.val[1], rv.val[1]);
        acc_i = vmlaq_f32(acc_i, cv.val[0], rv.val[1]);
        acc_i = vmlaq_f32(acc_i, cv.val[1], rv.val[0]);
    }
    float32x2_t sr = vadd_f32(vget_low_f32(acc_r), vget_high_f32(acc_r));
    float32x2_t si = vadd_f32(vget_low_f32(acc_i), vget_high_f32(acc_i));
    *zr_out = vget_lane_f32(vpadd_f32(sr, sr), 0);
    *zi_out = vget_lane_f32(vpadd_f32(si, si), 0);
#else
    float zr = 0.0f, zi = 0.0f;
    for (unsigned n = 0; n < sps; ++n) {
        zr += c[2u * n] * r[2u * n] - c[2u * n + 1u] * r[2u * n + 1u];
        zi += c[2u * n] * r[2u * n + 1u] + c[2u * n + 1u] * r[2u * n];
    }
    *zr_out = zr;
    *zi_out = zi;
#endif
}

static float sync_corr(const struct ft8_deep *d, int i0)
{
    float total = 0.0f;
#if FT8_HAS_FT4
    if (d->mode == MODE_FT4) {
        for (unsigned blk = 0; blk < 4u; ++blk)
            for (unsigned i = 0; i < 4u; ++i) {
                int base = i0 + FT4_SPS_CH * (1 + 33 * (int)blk + (int)i);
                if (base < 0 || base + FT4_SPS_CH > (int)CH_CAP)
                    continue;
                float zr, zi;
                dot_cpx(d->channel + 2u * base, d->ref_cur[kFT4_Costas_pattern[blk][i]], FT4_SPS_CH, &zr, &zi);
                total += zr * zr + zi * zi;
            }
        return total;
    }
#endif
#if FT8_HAS_FT8 || FT8_HAS_JS8
    const uint8_t *costas = active_costas8(d);
    for (unsigned blk = 0; blk < 3; ++blk)
        for (unsigned i = 0; i < 7; ++i) {
            int base = i0 + SPS * ((int)i + 36 * (int)blk);
            if (base < 0 || base + SPS > (int)CH_CAP)
                continue;
            float zr, zi;
            dot_cpx(d->channel + 2u * base, d->ref_cur[costas[i]], SPS, &zr, &zi);
            total += zr * zr + zi * zi;
        }
#endif
    return total;
}

static void demod_symbols(struct ft8_deep *d, int i0, int sync_only)
{
    const int is_ft4 = (d->mode == MODE_FT4);
    const unsigned nn = is_ft4 ? FT4_NN : FT8_NN;
    const unsigned ntones = is_ft4 ? 4u : 8u;
    const unsigned sps = is_ft4 ? FT4_SPS_CH : SPS;
    const float rate = is_ft4 ? (float)FT4_CH_RATE : (float)CH_RATE;
    const float k_sym_phase = TWO_PI * d->ref_f_off * ((float)sps / rate);
    for (unsigned k = 0; k < nn; ++k) {
        if (sync_only) {
            if (is_ft4) {
                if (k == 0u || k >= FT4_NN - 1u || ((k - 1u) % 33u) >= 4u)
                    continue;
            } else if (k % FT8_SYNC_OFFSET >= FT8_LENGTH_SYNC) {
                continue;
            }
        }
        int base = i0 + (int)sps * (int)k;
        float *out = is_ft4 ? d->cs4[k] : d->cs[k];
        if (base < 0 || base + (int)sps > (int)CH_CAP) {
            for (unsigned t = 0; t < 2u * ntones; ++t) out[t] = 0.0f;
            continue;
        }
        /* Derotate inter-symbol carrier phase so all symbols stay phase-coherent. */
        float phi = k_sym_phase * (float)k;
        float dc = lut_cos(d, phi);
        float ds = -lut_sin(d, phi);
        const float *c = d->channel + 2u * base;
        for (unsigned tone = 0; tone < ntones; ++tone) {
            float zr, zi;
            dot_cpx(c, d->ref_cur[tone], sps, &zr, &zi);
            out[2u * tone] = zr * dc - zi * ds;
            out[2u * tone + 1u] = zr * ds + zi * dc;
        }
    }
}

static unsigned sync_hits(const struct ft8_deep *d)
{
    unsigned hits = 0;
#if FT8_HAS_FT4
    if (d->mode == MODE_FT4) {
        for (unsigned blk = 0; blk < 4u; ++blk)
            for (unsigned i = 0; i < 4u; ++i) {
                const float *a = d->cs4[1u + 33u * blk + i];
                float best = -1.0f;
                unsigned arg = 0;
                for (unsigned t = 0; t < 4u; ++t) {
                    float p = a[2u * t] * a[2u * t] + a[2u * t + 1u] * a[2u * t + 1u];
                    if (p > best) { best = p; arg = t; }
                }
                hits += (arg == kFT4_Costas_pattern[blk][i]);
            }
        return hits;
    }
#endif
#if FT8_HAS_FT8 || FT8_HAS_JS8
    const uint8_t *costas = active_costas8(d);
    for (unsigned blk = 0; blk < 3; ++blk)
        for (unsigned i = 0; i < 7; ++i) {
            const float *a = d->cs[i + 36u * blk];
            float best = -1.0f;
            unsigned arg = 0;
            for (unsigned t = 0; t < 8; ++t) {
                float p = a[2u * t] * a[2u * t] + a[2u * t + 1u] * a[2u * t + 1u];
                if (p > best) { best = p; arg = t; }
            }
            hits += (arg == costas[i]);
        }
#endif
    return hits;
}

static float costas_phase_df(const struct ft8_deep *d)
{
    float sr = 0.0f, si = 0.0f;
#if FT8_HAS_FT4
    if (d->mode == MODE_FT4) {
        for (unsigned blk = 0; blk < 4u; ++blk)
            for (unsigned i = 0; i < 3u; ++i) {
                unsigned sym = 1u + 33u * blk + i, nxt = sym + 1u;
                unsigned ta = kFT4_Costas_pattern[blk][i], tb = kFT4_Costas_pattern[blk][i + 1u];
                float ar = d->cs4[sym][2u * ta], ai = d->cs4[sym][2u * ta + 1u];
                float br = d->cs4[nxt][2u * tb], bi = d->cs4[nxt][2u * tb + 1u];
                float ma = deep_sqrtf(ar * ar + ai * ai), mb = deep_sqrtf(br * br + bi * bi);
                if (ma <= 0.0f || mb <= 0.0f)
                    continue;
                sr += (br * ar + bi * ai) / (ma * mb);
                si += (bi * ar - br * ai) / (ma * mb);
            }
        return ft8_dsp_fast_atan2f(si, sr) / (TWO_PI * (float)FT4_SPS_CH / (float)FT4_CH_RATE);
    }
#endif
#if FT8_HAS_FT8 || FT8_HAS_JS8
    const uint8_t *costas = active_costas8(d);
    for (unsigned blk = 0; blk < 3; ++blk)
        for (unsigned i = 0; i < 6; ++i) {
            unsigned sym = i + 36u * blk, nxt = sym + 1u;
            unsigned ta = costas[i], tb = costas[i + 1u];
            float ar = d->cs[sym][2u * ta], ai = d->cs[sym][2u * ta + 1u];
            float br = d->cs[nxt][2u * tb], bi = d->cs[nxt][2u * tb + 1u];
            float ma = deep_sqrtf(ar * ar + ai * ai), mb = deep_sqrtf(br * br + bi * bi);
            if (ma <= 0.0f || mb <= 0.0f)
                continue;
            sr += (br * ar + bi * ai) / (ma * mb);
            si += (bi * ar - br * ai) / (ma * mb);
        }
    return ft8_dsp_fast_atan2f(si, sr) / (TWO_PI * (float)SPS / (float)CH_RATE);
#else
    return 0.0f;
#endif
}

static inline float parabolic(float y0, float y1, float y2)
{
    float den = y0 - 2.0f * y1 + y2;
    return den < 0.0f ? 0.5f * (y0 - y2) / den : 0.0f;
}

/* ---- LLR, BP, 64-bit Order-2 Pruned OSD & False-Decode Guards -------------- */

#if FT8_HAS_FT8 || FT8_HAS_JS8
static inline unsigned map_tone8(const struct ft8_deep *d, unsigned v)
{
#if FT8_HAS_JS8 && FT8_HAS_FT8
    return (d->mode == MODE_JS8) ? v : kFT8_Gray_map[v];
#elif FT8_HAS_JS8
    (void)d;
    return v;
#else
    (void)d;
    return kFT8_Gray_map[v];
#endif
}
#endif

static void build_llr(struct ft8_deep *d, float *llr, unsigned nsym)
{
    float *bmet = d->bmet_tmp;
    float *s2 = d->s2_tmp;
    unsigned k = 0;
    float sum = 0.0f, sum2 = 0.0f;
#if FT8_HAS_FT4
    if (d->mode == MODE_FT4) {
        for (unsigned blk = 0; blk < 3u; ++blk) {
            for (unsigned start = 0; start < 29u; start += nsym) {
                unsigned n = (29u - start < nsym) ? (29u - start) : nsym;
                unsigned count = 1u << (2u * n);
                unsigned sym_base = 5u + blk * 33u + start;
                for (unsigned pattern = 0; pattern < count; ++pattern) {
                    float sr = 0.0f, si = 0.0f;
                    for (unsigned j = 0; j < n; ++j) {
                        unsigned value = (pattern >> (2u * (n - 1u - j))) & 3u;
                        const float *c = d->cs4[sym_base + j];
                        unsigned g = 2u * kFT4_Gray_map[value];
                        sr += c[g];
                        si += c[g + 1u];
                    }
                    s2[pattern] = deep_sqrtf(sr * sr + si * si);
                }
                for (unsigned b = 0; b < 2u * n; ++b) {
                    float p1 = 0.0f, p0 = 0.0f;
                    unsigned bit_pos = 2u * n - 1u - b;
                    for (unsigned pattern = 0; pattern < count; ++pattern) {
                        float v = s2[pattern];
                        if ((pattern >> bit_pos) & 1u) { if (v > p1) p1 = v; }
                        else { if (v > p0) p0 = v; }
                    }
                    float diff = p1 - p0;
                    bmet[2u * k + b] = diff;
                    sum += diff;
                    sum2 += diff * diff;
                }
                k += n;
            }
        }
    } else
#endif
    {
#if FT8_HAS_FT8 || FT8_HAS_JS8
        const int is_js8 = (d->mode == MODE_JS8);
        for (unsigned half = 0; half < 2u; ++half) {
            unsigned src_half = is_js8 ? (1u - half) : half;
            for (unsigned start = 0; start < FT8_ND / 2u; start += nsym) {
                unsigned n = FT8_ND / 2u - start < nsym ? FT8_ND / 2u - start : nsym;
                unsigned count = 1u << (3u * n);
                unsigned sym_base = 7u + src_half * 36u + start;
                for (unsigned pattern = 0; pattern < count; ++pattern) {
                    float sr = 0.0f, si = 0.0f;
                    for (unsigned j = 0; j < n; ++j) {
                        unsigned value = (pattern >> (3u * (n - 1u - j))) & 7u;
                        const float *c = d->cs[sym_base + j];
                        unsigned g = 2u * map_tone8(d, value);
                        sr += c[g];
                        si += c[g + 1u];
                    }
                    s2[pattern] = deep_sqrtf(sr * sr + si * si);
                }
                for (unsigned b = 0; b < 3u * n; ++b) {
                    float p1 = 0.0f, p0 = 0.0f;
                    unsigned bit_pos = 3u * n - 1u - b;
                    for (unsigned pattern = 0; pattern < count; ++pattern) {
                        float v = s2[pattern];
                        if ((pattern >> bit_pos) & 1u) { if (v > p1) p1 = v; }
                        else { if (v > p0) p0 = v; }
                    }
                    float diff = p1 - p0;
                    bmet[3u * k + b] = diff;
                    sum += diff;
                    sum2 += diff * diff;
                }
                k += n;
            }
        }
#endif
    }
    float mean = sum / (float)FTX_LDPC_N;
    float var = sum2 / (float)FTX_LDPC_N - mean * mean;
    float gain = var > 1.0e-12f ? 2.83f / deep_sqrtf(var) : 0.0f;
    for (unsigned i = 0; i < FTX_LDPC_N; ++i)
        llr[i] = bmet[i] * gain;
}

static void build_llr_norm(struct ft8_deep *d, float *llr)
{
    float *bmet = d->bmet_tmp;
    unsigned k = 0;
    float sum = 0.0f, sum2 = 0.0f;
#if FT8_HAS_FT4
    if (d->mode == MODE_FT4) {
        for (unsigned blk = 0; blk < 3u; ++blk) {
            for (unsigned j = 0; j < 29u; ++j) {
                const float *c = d->cs4[5u + blk * 33u + j];
                float p1[2] = { 0.0f, 0.0f }, p0[2] = { 0.0f, 0.0f };
                for (unsigned v = 0; v < 4u; ++v) {
                    unsigned g = 2u * kFT4_Gray_map[v];
                    float m = deep_sqrtf(c[g] * c[g] + c[g + 1u] * c[g + 1u]);
                    for (unsigned b = 0; b < 2u; ++b) {
                        if ((v >> (1u - b)) & 1u) { if (m > p1[b]) p1[b] = m; }
                        else { if (m > p0[b]) p0[b] = m; }
                    }
                }
                for (unsigned b = 0; b < 2u; ++b) {
                    float den = fmaxf(p1[b], p0[b]);
                    float v = den > 0.0f ? (p1[b] - p0[b]) / den : 0.0f;
                    bmet[2u * k + b] = v;
                    sum += v;
                    sum2 += v * v;
                }
                ++k;
            }
        }
    } else
#endif
    {
#if FT8_HAS_FT8 || FT8_HAS_JS8
        const int is_js8 = (d->mode == MODE_JS8);
        for (unsigned half = 0; half < 2u; ++half) {
            unsigned src_half = is_js8 ? (1u - half) : half;
            for (unsigned j = 0; j < FT8_ND / 2u; ++j) {
                const float *c = d->cs[7u + src_half * 36u + j];
                float p1[3] = { 0.0f, 0.0f, 0.0f }, p0[3] = { 0.0f, 0.0f, 0.0f };
                for (unsigned v = 0; v < 8u; ++v) {
                    unsigned g = 2u * map_tone8(d, v);
                    float m = deep_sqrtf(c[g] * c[g] + c[g + 1u] * c[g + 1u]);
                    for (unsigned b = 0; b < 3u; ++b) {
                        if ((v >> (2u - b)) & 1u) { if (m > p1[b]) p1[b] = m; }
                        else { if (m > p0[b]) p0[b] = m; }
                    }
                }
                for (unsigned b = 0; b < 3u; ++b) {
                    float den = fmaxf(p1[b], p0[b]);
                    float v = den > 0.0f ? (p1[b] - p0[b]) / den : 0.0f;
                    bmet[3u * k + b] = v;
                    sum += v;
                    sum2 += v * v;
                }
                ++k;
            }
        }
#endif
    }
    float mean = sum / (float)FTX_LDPC_N;
    float var = sum2 / (float)FTX_LDPC_N - mean * mean;
    float gain = var > 1.0e-12f ? 2.83f / deep_sqrtf(var) : 0.0f;
    for (unsigned i = 0; i < FTX_LDPC_N; ++i)
        llr[i] = (bmet[i] - mean) * gain;
}

static unsigned parity_errors(const struct ft8_deep *d, const uint8_t *cw)
{
    unsigned bad = 0;
#if FT8_HAS_JS8
    if (d->ldpc_is_js8) {
        for (unsigned m = 0; m < JS8_LDPC_M; ++m) {
            unsigned x = 0;
            unsigned w = js8_checks[m][0];
            for (unsigned j = 0; j < w; ++j) {
                unsigned raw = js8_checks[m][j + 1u];
                x ^= cw[raw < JS8_LDPC_K ? (raw + JS8_LDPC_K) : (raw - JS8_LDPC_K)];
            }
            bad += x;
        }
        return bad;
    }
#endif
#if FT8_HAS_FTX
    for (unsigned m = 0; m < FTX_LDPC_M; ++m) {
        unsigned x = 0;
        for (unsigned j = 0; j < d->rows[m]; ++j)
            x ^= cw[kFTX_LDPC_Nm[m][j] - 1u];
        bad += x;
    }
#endif
    return bad;
}

static inline float fast_tanh(float x)
{
    if (x < -4.97f) return -1.0f;
    if (x > 4.97f) return 1.0f;
    float x2 = x * x;
    return x * (945.0f + x2 * (105.0f + x2)) / (945.0f + x2 * (420.0f + 15.0f * x2));
}

static inline float fast_atanh(float x)
{
    if (x > 0.999999f) x = 0.999999f;
    if (x < -0.999999f) x = -0.999999f;
    float x2 = x * x;
    return x * (945.0f + x2 * (-735.0f + 64.0f * x2)) / (945.0f + x2 * (-1050.0f + 225.0f * x2));
}

static int belief_propagation(struct ft8_deep *d, const float *llr, const uint8_t *apmask,
                              unsigned max_iters, unsigned *ncheck_out, unsigned *min_ncheck_out)
{
    const unsigned m_cnt = d->ldpc_m;
    const unsigned e_cnt = d->ldpc_edges;
    float *prod = d->prod_tmp;
    float *t = d->t_tmp;
    uint8_t *nz = d->nz_tmp;
    for (unsigned e = 0; e < e_cnt; ++e) d->tov[e] = 0.0f;
    for (unsigned b = 0; b < FTX_LDPC_N; ++b) d->zsum[b] = 0.0f;
    unsigned ncnt = 0, nclast = 0, ncheck = m_cnt, min_nc = m_cnt;
    uint8_t saved_z1 = 0u;
    for (unsigned iter = 0; iter <= max_iters; ++iter) {
        if (deep_aborted(d))
            break;
        for (unsigned b = 0; b < FTX_LDPC_N; ++b) {
            float z;
            if (apmask && apmask[b]) {
                z = llr[b];
            } else {
                const uint16_t *ed = d->bit_edges[b];
                z = llr[b] + d->tov[ed[0]] + d->tov[ed[1]] + d->tov[ed[2]];
            }
            d->zn[b] = z;
            d->zsum[b] += z;
            d->cw[b] = z > 0.0f;
        }
        if (iter >= 1u && iter <= 2u) {
            ft8_rt_memcpy(d->zsave[iter - 1u], d->zsum, sizeof(d->zsum));
            if (iter == 2u)
                saved_z1 = 1u;
        }
        ncheck = parity_errors(d, d->cw);
        if (ncheck < min_nc) min_nc = ncheck;
        if (ncheck == 0u || iter == max_iters)
            break;
        if (iter > 0u) {
            ncnt = ncheck < nclast ? 0u : ncnt + 1u;
            if (ncnt >= 5u && iter >= 10u && ncheck > 15u)
                break;
        }
        nclast = ncheck;
        for (unsigned e = 0; e < e_cnt; ++e)
            t[e] = fast_tanh(-0.5f * (d->zn[d->edge_bit[e]] - d->tov[e]));
        for (unsigned m = 0; m < m_cnt; ++m) { prod[m] = 1.0f; nz[m] = 0u; }
        for (unsigned e = 0; e < e_cnt; ++e) {
            unsigned m = d->edge_check[e];
            if (t[e] == 0.0f) ++nz[m];
            else prod[m] *= t[e];
        }
        for (unsigned e = 0; e < e_cnt; ++e) {
            unsigned m = d->edge_check[e];
            float tmn = nz[m] > 1u ? 0.0f
                      : (nz[m] == 1u ? (t[e] == 0.0f ? prod[m] : 0.0f)
                                     : prod[m] / t[e]);
            d->tov[e] = 2.0f * fast_atanh(-tmn);
        }
    }
    if (!saved_z1)
        ft8_rt_memcpy(d->zsave[1], d->zsum, sizeof(d->zsum));
    *ncheck_out = ncheck;
    if (min_ncheck_out) *min_ncheck_out = min_nc;
    return ncheck == 0u;
}

static inline unsigned word_bit64(const uint64_t *w, unsigned p)
{
    return (unsigned)((w[p >> 6] >> (p & 63u)) & 1ull);
}

static inline void words_xor64(uint64_t *dst, const uint64_t *src)
{
    dst[0] ^= src[0];
    dst[1] ^= src[1];
    dst[2] ^= src[2];
}

static inline float parity_distance64(const uint64_t *e, const float *rel, unsigned k_lo)
{
    float dist = 0.0f;
    /* Parity positions are p = K .. 173 (bits in e[1] bit k_lo..63 and e[2] bit 0..45). */
    uint64_t w1 = e[1] & (~0ull << k_lo);
    while (w1) {
        unsigned bit = (unsigned)__builtin_ctzll(w1);
        dist += rel[64u + bit];
        w1 &= w1 - 1ull;
    }
    uint64_t w2 = e[2] & ((1ull << 46) - 1ull);
    while (w2) {
        unsigned bit = (unsigned)__builtin_ctzll(w2);
        dist += rel[128u + bit];
        w2 &= w2 - 1ull;
    }
    return dist;
}

static inline uint64_t extract_p40(const uint64_t *w, unsigned k_lo)
{
    uint64_t v = w[1] >> k_lo;
    if (k_lo > 24u)
        v |= w[2] << (64u - k_lo);
    return v & ((1ull << OSD_NT) - 1ull);
}

/* Pruned order-2 OSD for LDPC(174,91) and LDPC(174,87)
 * using 3x64-bit packed rows, hardware popcount/ctz, and strict apmask locking. */
static int osd_decode(struct ft8_deep *d, const float *llr, const uint8_t *apmask, int osd_order, uint8_t *cw_out)
{
    const unsigned k_bits = d->ldpc_k;
    const unsigned k_lo = k_bits - 64u;
    uint16_t *order = d->order_tmp;
    for (unsigned i = 0; i < FTX_LDPC_N; ++i) {
        order[i] = (uint16_t)i;
        d->rel[i] = fabsf_fast(llr[i]);
    }
    for (unsigned gap = FTX_LDPC_N / 2u; gap; gap >>= 1u)
        for (unsigned i = gap; i < FTX_LDPC_N; ++i) {
            uint16_t x = order[i];
            unsigned j = i;
            while (j >= gap && d->rel[order[j - gap]] < d->rel[x]) { order[j] = order[j - gap]; j -= gap; }
            order[j] = x;
        }
    for (unsigned p = 0; p < FTX_LDPC_N; ++p) d->cols[p] = order[p];
    for (unsigned r = 0; r < k_bits; ++r) {
        d->g[r][0] = d->g[r][1] = d->g[r][2] = 0ull;
        for (unsigned p = 0; p < FTX_LDPC_N; ++p)
            if (word_bit64(d->gen[r], d->cols[p]))
                d->g[r][p >> 6] |= 1ull << (p & 63u);
    }
    for (unsigned id = 0; id < k_bits; ++id) {
        unsigned icol = id;
        while (icol < FTX_LDPC_N && !word_bit64(d->g[id], icol)) ++icol;
        if (icol >= FTX_LDPC_N)
            return 0;
        if (icol != id) {
            unsigned wa = id >> 6, wb = icol >> 6;
            uint64_t ba = 1ull << (id & 63u), bb = 1ull << (icol & 63u);
            for (unsigned r = 0; r < k_bits; ++r) {
                unsigned xa = (unsigned)((d->g[r][wa] >> (id & 63u)) & 1ull);
                unsigned xb = (unsigned)((d->g[r][wb] >> (icol & 63u)) & 1ull);
                if (xa != xb) {
                    if (wa == wb) d->g[r][wa] ^= ba | bb;
                    else { d->g[r][wa] ^= ba; d->g[r][wb] ^= bb; }
                }
            }
            uint16_t t = d->cols[id];
            d->cols[id] = d->cols[icol];
            d->cols[icol] = t;
        }
        for (unsigned r = 0; r < k_bits; ++r)
            if (r != id && word_bit64(d->g[r], id))
                words_xor64(d->g[r], d->g[id]);
    }
    uint64_t hd[WORDS64] = { 0ull, 0ull, 0ull };
    for (unsigned p = 0; p < FTX_LDPC_N; ++p) {
        unsigned orig = d->cols[p];
        float v = llr[orig];
        d->rel[p] = fabsf_fast(v);
        d->apmask_col[p] = apmask ? apmask[orig] : 0u;
        if (v > 0.0f) hd[p >> 6] |= 1ull << (p & 63u);
    }
    d->c0[0] = d->c0[1] = d->c0[2] = 0ull;
    for (unsigned r = 0; r < k_bits; ++r)
        if (word_bit64(hd, r))
            words_xor64(d->c0, d->g[r]);

    /* Mask covering the first OSD_NT=40 parity positions [K .. K+39]. */
    uint64_t *p40 = d->p40;
    for (unsigned r = 0; r < k_bits; ++r)
        p40[r] = extract_p40(d->g[r], k_lo);

    uint64_t e0[WORDS64] = { d->c0[0] ^ hd[0], d->c0[1] ^ hd[1], d->c0[2] ^ hd[2] };
    float m0 = 0.0f;
    for (unsigned p = 0; p < k_bits; ++p)
        if (word_bit64(e0, p)) m0 += d->rel[p];
    float dmin = m0 + parity_distance64(e0, d->rel, k_lo);
    uint64_t best[WORDS64] = { d->c0[0], d->c0[1], d->c0[2] };

    for (unsigned i1 = k_bits; i1-- > 0u;) {
        if (deep_aborted(d))
            return 0;
        if (d->apmask_col[i1])
            continue;
        float mr1 = d->rel[i1] * (word_bit64(e0, i1) ? -1.0f : 1.0f);
        uint64_t e1_0 = d->c0[0] ^ d->g[i1][0];
        uint64_t e1_1 = d->c0[1] ^ d->g[i1][1];
        uint64_t e1_2 = d->c0[2] ^ d->g[i1][2];
        uint64_t e1d[WORDS64] = { e1_0 ^ hd[0], e1_1 ^ hd[1], e1_2 ^ hd[2] };
        if (m0 + mr1 < dmin) {
            float dd = m0 + mr1 + parity_distance64(e1d, d->rel, k_lo);
            if (dd < dmin) {
                dmin = dd;
                best[0] = e1_0; best[1] = e1_1; best[2] = e1_2;
            }
        }
        if (osd_order < 2)
            continue;
        /* Pruned order-2 double flips: 1 XOR + 1 popcountll. */
        uint64_t e1_p40 = extract_p40(e1d, k_lo);
        float base1 = m0 + mr1;
        for (unsigned i2 = i1; i2-- > 0u;) {
            if ((unsigned)__builtin_popcountll(e1_p40 ^ p40[i2]) + 2u > OSD_NTHETA)
                continue;
            if (d->apmask_col[i2])
                continue;
            float mr2 = d->rel[i2] * (word_bit64(e0, i2) ? -1.0f : 1.0f);
            float base_d = base1 + mr2;
            if (base_d >= dmin)
                continue;
            uint64_t e2d[WORDS64] = { 0ull, e1d[1] ^ d->g[i2][1], e1d[2] ^ d->g[i2][2] };
            float dd = base_d + parity_distance64(e2d, d->rel, k_lo);
            if (dd < dmin) {
                dmin = dd;
                best[0] = e1_0 ^ d->g[i2][0];
                best[1] = e1_1 ^ d->g[i2][1];
                best[2] = e1_2 ^ d->g[i2][2];
            }
        }
    }
    for (unsigned p = 0; p < FTX_LDPC_N; ++p)
        cw_out[d->cols[p]] = (uint8_t)word_bit64(best, p);
    return 1;
}

static int validate_codeword(const struct ft8_deep *d, const uint8_t *cw, const float *llr_raw,
                             const uint8_t *apmask, int from_osd)
{
    (void)d;
#if FT8_HAS_JS8
    if (d->mode == MODE_JS8) {
        uint8_t bytes[11];
        ft8_rt_memset(bytes, 0, sizeof(bytes));
        unsigned ones = 0;
        for (unsigned i = 0; i < JS8_LDPC_K; ++i)
            if (cw[i]) { bytes[i / 8u] |= (uint8_t)(1u << (7u - i % 8u)); ++ones; }
        if (ones == 0u)
            return 0;
        uint16_t extracted = (uint16_t)(((uint16_t)(bytes[9] & 0x1Fu) << 7) | (uint16_t)(bytes[10] >> 1));
        if (extracted != js8_crc12(bytes))
            return 0;
        unsigned nhard = 0u;
        for (unsigned i = 0; i < FTX_LDPC_N; ++i)
            if ((cw[i] ? llr_raw[i] : -llr_raw[i]) < 0.0f)
                ++nhard;
        return nhard <= (from_osd ? JS8_OSD_MAX_HARD : JS8_MAX_HARD_ERRORS);
    }
#else
    (void)from_osd;
#endif

#if FT8_HAS_FTX
    uint8_t a91[FTX_LDPC_K_BYTES];
    ft8_rt_memset(a91, 0, sizeof(a91));
    unsigned ones = 0;
    for (unsigned i = 0; i < FTX_LDPC_K; ++i)
        if (cw[i]) { a91[i / 8u] |= (uint8_t)(1u << (7u - i % 8u)); ++ones; }
    if (ones == 0u)
        return 0;
    uint16_t extracted = ftx_extract_crc(a91);
    a91[9] &= 0xF8u;
    a91[10] = 0u;
    if (extracted != ftx_compute_crc(a91, 82))
        return 0;
#if FT8_HAS_FT4
    if (d->mode == MODE_FT4) {
        for (unsigned i = 0; i < 10u; ++i)
            a91[i] ^= kFT4_XOR_sequence[i];
    }
#endif
    /* WSJT-X ft8b.f90:427-428 valid (i3, n3) message types on unscrambled payload. */
    unsigned n3 = ((unsigned)(a91[8] & 1u) << 2) | (unsigned)(a91[9] >> 6);
    unsigned i3 = (unsigned)((a91[9] >> 3) & 7u);
    if (i3 > 5u || (i3 == 0u && (n3 > 6u || n3 == 2u)))
        return 0;
    unsigned nhard = 0u, nmask = 0u;
    for (unsigned i = 0; i < FTX_LDPC_N; ++i) {
        if (apmask && apmask[i]) {
            ++nmask;
            continue;
        }
        if ((cw[i] ? llr_raw[i] : -llr_raw[i]) < 0.0f)
            ++nhard;
    }
    unsigned limit = (nmask >= 50u) ? 34u : (nmask > 0u ? 35u : MAX_HARD_ERRORS);
    return nhard <= limit;
#else
    (void)apmask;
    return 0;
#endif
}

static int decode_llr(struct ft8_deep *d, const float *llr, const float *llr_raw,
                      const uint8_t *apmask, int allow_slow_osd, uint8_t *cw)
{
    if (deep_aborted(d))
        return 0;
    unsigned ncheck = d->ldpc_m, min_ncheck = d->ldpc_m;
    DEEP_STAT(5);
    DEEP_DBG_RESET();
#ifdef FT8_SIM_TEST
    for (unsigned i = 0; i < FTX_LDPC_N; ++i) d->cw[i] = llr[i] > 0.0f;
    DEEP_DBG_SYND = (int)parity_errors(d, d->cw);
#endif
    unsigned bp_iters = (allow_slow_osd >= 2) ? 24u : 22u;
    uint32_t t_bp = prof_now_us(d);
    if (d->prof_en) d->prof.bp_cnt++;
    int ok = belief_propagation(d, llr, apmask, bp_iters, &ncheck, &min_ncheck) &&
             validate_codeword(d, d->cw, llr_raw, apmask, 0);
    if (d->prof_en) d->prof.bp_us += prof_now_us(d) - t_bp;
#ifdef FT8_SIM_TEST
    DEEP_DBG_NCHECK = (int)ncheck;
#endif
    if (ok) {
        ft8_rt_memcpy(cw, d->cw, FTX_LDPC_N);
        return 1;
    }
    /* Skip hopeless noise peaks while preserving full Order-2 OSD for real weak signals & QSOs.
     * Unified across FT8, FT4, and JS8:
     * allow_slow_osd: 2=QSO/a7 (order-2 up to ncheck<=38), 1=primary pass, 0=BP-only. */
    int osd_order = 0;
    unsigned thr2 = (d->mode == MODE_FT4) ? 30u : 28u;
    unsigned thr1 = (d->mode == MODE_FT8) ? 36u : ((d->mode == MODE_JS8) ? 32u : 34u);
    if (allow_slow_osd >= 2)
        osd_order = (min_ncheck > 38u) ? 0 : 2;
    else if (allow_slow_osd == 1)
        osd_order = (min_ncheck <= thr2) ? 2 : (min_ncheck <= thr1 ? 1 : 0);
    if (deep_aborted(d))
        return 0;
    if (osd_order == 0)
        return 0;
    DEEP_STAT(4);
    uint32_t t_osd = prof_now_us(d);
    if (d->prof_en) d->prof.osd_cnt++;
    int osd_ok = osd_decode(d, d->zsave[1], apmask, osd_order, cw) &&
                 validate_codeword(d, cw, llr_raw, apmask, 1);
    if (d->prof_en) d->prof.osd_us += prof_now_us(d) - t_osd;
    if (osd_ok) {
#ifdef FT8_SIM_TEST
        DEEP_DBG_NCHECK = 101;
#endif
        return 1;
    }
    return 0;
}

/* ---- fine acquisition & decoding ------------------------------------------- */

struct deep_acq {
    float f_actual;
    float delf;
    float frac;
    float df;
    float alt;
    int jf, ibest;
    float t_off;
    unsigned hits;
    uint8_t is_qso;
};

static inline void set_ap_bit(struct ft8_deep *d, unsigned idx, uint8_t bit_val, float apmag)
{
#if FT8_HAS_FT4
    if (d->mode == MODE_FT4)
        bit_val ^= (uint8_t)((kFT4_XOR_sequence[idx >> 3] >> (7u - (idx & 7u))) & 1u);
#endif
    d->apmask[idx] = 1u;
    d->llr_ap[idx] = bit_val ? apmag : -apmag;
}

static int deep_acquire(struct ft8_deep *d, float freq, float xdt_s, struct deep_acq *a)
{
    if (deep_aborted(d))
        return 0;
    const int is_ft4 = (d->mode == MODE_FT4);
    const unsigned ch_rate = is_ft4 ? FT4_CH_RATE : CH_RATE;
    const unsigned preroll = is_ft4 ? FT4_CH_PREROLL : CH_PREROLL;
    const unsigned nn = is_ft4 ? FT4_NN : FT8_NN;
    const unsigned sps = is_ft4 ? FT4_SPS_CH : SPS;
    const float df_step = is_ft4 ? 1.0f : 0.5f;
    const float df_edge = is_ft4 ? 5.0f : 2.5f;
    const float df_clamp = is_ft4 ? 4.0f : 1.5f;
    const unsigned hits_gate_base = is_ft4 ? FT4_HITS_GATE : HITS_GATE;

    ft8_rt_memset(a, 0, sizeof(*a));
    a->is_qso = (d->mode != MODE_JS8) ? (uint8_t)is_near_qso(d, freq) : 0u;
    extract_channel(d, freq);
    if (deep_aborted(d))
        return 0;
    int i0 = iround((xdt_s + 0.5f + (float)preroll / (float)ch_rate) * (float)ch_rate);
    if (i0 < 0) i0 = 0;
    if (i0 > (int)CH_CAP - (int)(nn * sps)) i0 = (int)CH_CAP - (int)(nn * sps);
    select_refs(d, 5, 0.0f);
    int best_t = i0;
    float best_v = -1.0f;
    for (int di = -6; di <= 6; di += 2) {
        float v = sync_corr(d, i0 + di);
        if (v > best_v) { best_v = v; best_t = i0 + di; }
    }
    for (int di = -1; di <= 1; di += 2) {
        float v = sync_corr(d, best_t + di);
        if (v > best_v) { best_v = v; best_t = best_t + di; }
    }
    DEEP_STAT(0);
    float fv[11];
    int jf = 5;
    for (int pass = 0; pass < 2; ++pass) {
        if (deep_aborted(d))
            return 0;
        int kmax = 0;
        for (int j = 0; j < 11; ++j) {
            select_refs(d, j, 0.0f);
            fv[j] = sync_corr(d, best_t);
            if (fv[j] > fv[kmax]) kmax = j;
        }
        jf = kmax;
        if (kmax > 0 && kmax < 10)
            break;
        if (pass == 1)
            break;
        freq += kmax == 0 ? -df_edge : df_edge;
        extract_channel(d, freq);
    }
    const float bin_df = (float)FS / (float)BLK;
    float f_base = (float)iround(freq / bin_df) * bin_df;
    float delf = df_step * (float)(jf - 5);
    float frac = (jf > 0 && jf < 10) ? df_step * parabolic(fv[jf - 1], fv[jf], fv[jf + 1]) : 0.0f;
    select_refs(d, jf, frac);
    float ss[5];
    for (int di = -2; di <= 2; ++di) ss[di + 2] = sync_corr(d, best_t + di);
    int kt = 0;
    for (int j = 1; j < 5; ++j) if (ss[j] > ss[kt]) kt = j;
    int ibest = best_t + kt - 2;
    float t_off = (kt > 0 && kt < 4) ? parabolic(ss[kt - 1], ss[kt], ss[kt + 1]) : 0.0f;

    /* Costas-only demod first: bail out immediately on pure noise.
     * Keep full WSJT-X 7/21 gate for FT8 blind search (6/21 for active QSO with dx_call). */
    unsigned hgate = (a->is_qso && d->has_dx_ap) ? (hits_gate_base - 1u) : hits_gate_base;
    demod_symbols(d, ibest, 1);
    unsigned hits = sync_hits(d), hits_grid = hits;
    if (hits < hgate)
        return 0;

    DEEP_STAT(6);
    demod_symbols(d, ibest, 0);
    float df = costas_phase_df(d);
    if (df > df_clamp) df = df_clamp;
    if (df < -df_clamp) df = -df_clamp;
    float alt = 0.0f;
    if (df > 0.05f || df < -0.05f) {
        select_refs(d, jf, frac + df);
        demod_symbols(d, ibest, 0);
        hits = sync_hits(d);
        if (hits >= hits_grid) {
            alt = -df;
        } else {
            alt = df;
            df = 0.0f;
            hits = hits_grid;
            select_refs(d, jf, frac);
            demod_symbols(d, ibest, 0);
        }
        if (alt < 0.2f && alt > -0.2f) alt = 0.0f;
    }
    a->f_actual = f_base + delf + frac + df;
    a->delf = delf;
    a->frac = frac;
    a->df = df;
    a->alt = alt;
    a->jf = jf;
    a->ibest = ibest;
    a->t_off = t_off;
    a->hits = hits;
    return hits >= hgate;
}

static int run_ap_pass(struct ft8_deep *d, uint8_t ap_type, const float *llr_base,
                       int allow_slow_osd, uint8_t *cw)
{
    if (d->mode == MODE_JS8)
        return 0;
    float apmag = 0.0f;
    for (unsigned i = 0; i < FTX_LDPC_N; ++i) {
        float v = fabsf_fast(llr_base[i]);
        if (v > apmag) apmag = v;
    }
    apmag *= 1.01f;
    ft8_rt_memcpy(d->llr_ap, llr_base, sizeof(d->llr_ap));
    ft8_rt_memset(d->apmask, 0, sizeof(d->apmask));

    if (ap_type == 1u) {
        for (unsigned i = 0; i < 29u; ++i)
            set_ap_bit(d, i, k_ap_cq[i], apmag);
        set_ap_bit(d, 74u, 0u, apmag);
        set_ap_bit(d, 75u, 0u, apmag);
        set_ap_bit(d, 76u, 1u, apmag);
    } else if (ap_type == 2u) {
        if (!d->has_my_ap) return 0;
        for (unsigned i = 0; i < 29u; ++i)
            set_ap_bit(d, i, d->ap_my_bits[i], apmag);
        set_ap_bit(d, 74u, 0u, apmag);
        set_ap_bit(d, 75u, 0u, apmag);
        set_ap_bit(d, 76u, 1u, apmag);
    } else if (ap_type == 3u) {
        if (!d->has_my_ap || !d->has_dx_ap) return 0;
        for (unsigned i = 0; i < 29u; ++i) {
            set_ap_bit(d, i, d->ap_my_bits[i], apmag);
            set_ap_bit(d, 29u + i, d->ap_dx_bits[i], apmag);
        }
        set_ap_bit(d, 74u, 0u, apmag);
        set_ap_bit(d, 75u, 0u, apmag);
        set_ap_bit(d, 76u, 1u, apmag);
    } else if (ap_type >= 4u && ap_type <= 6u) {
        if (!d->has_my_ap || !d->has_dx_ap) return 0;
        const uint8_t *tail = (ap_type == 4u) ? k_ap_rrr : (ap_type == 5u ? k_ap_73 : k_ap_rr73);
        for (unsigned i = 0; i < 29u; ++i) {
            set_ap_bit(d, i, d->ap_my_bits[i], apmag);
            set_ap_bit(d, 29u + i, d->ap_dx_bits[i], apmag);
        }
        for (unsigned i = 0; i < 19u; ++i)
            set_ap_bit(d, 58u + i, tail[i], apmag);
    } else {
        return 0;
    }
    return decode_llr(d, d->llr_ap, llr_base, d->apmask, allow_slow_osd, cw);
}

static int deep_try(struct ft8_deep *d, const struct deep_acq *a, float shift, int dt,
                    int run_ap, int redemod, int retry_only, uint8_t *cw, uint8_t *ap_used)
{
    if (deep_aborted(d))
        return 0;
    if (redemod) {
        select_refs(d, a->jf, a->frac + a->df + shift);
        demod_symbols(d, a->ibest + dt, 0);
    }
    DEEP_STAT(1);
    *ap_used = 0u;
    const int qso_active = (d->mode != MODE_JS8 && a->is_qso && d->has_dx_ap);
    const int pri_mode = qso_active ? 2 : 1;
    /* Keep secondary / coherent passes BP-only on low-hit noise peaks across FT8, FT4, and JS8. */
    const unsigned qso_osd_hits = (d->mode == MODE_FT4) ? 6u : 8u;
    const int sec_mode = (qso_active && a->hits >= qso_osd_hits) ? 1 : 0;
    const unsigned hits_coh = (d->mode == MODE_FT4) ? FT4_HITS_COHERENT : HITS_COHERENT;
    const unsigned hits_ap  = (d->mode == MODE_FT4) ? FT4_HITS_AP : 8u;

    /* Pass 1: a (nsym=1) */
    DEEP_STAT(2);
    build_llr(d, d->llr, 1u);
    if (decode_llr(d, d->llr, d->llr, NULL, pri_mode, cw))
        return 1;

    if (retry_only) {
        if (run_ap && qso_active) {
            if (run_ap_pass(d, 3u, d->llr, 2, cw)) { *ap_used = 3u; return 1; }
            if (run_ap_pass(d, 6u, d->llr, 2, cw)) { *ap_used = 6u; return 1; }
        }
        return 0;
    }

    /* Pass 2: d (per-bit normalized bm/den for fading channels) */
    DEEP_STAT(3);
    build_llr_norm(d, d->llr_ap);
    if (decode_llr(d, d->llr_ap, d->llr_ap, NULL, sec_mode, cw))
        return 1;

    /* Pass 3 & 4: coherent b (nsym=2) and c (nsym=3).
     * Unified fast-deep policy across FT8/FT4/JS8: run 2-sym coherent b (BP-only) for hits>=hits_coh;
     * reserve heavy 3-sym coherent c for active QSO targets. */
    if (a->is_qso || a->hits >= hits_coh) {
        build_llr(d, d->llr_ap, 2u);
        if (decode_llr(d, d->llr_ap, d->llr_ap, NULL, sec_mode, cw))
            return 1;
        if (a->is_qso) {
            build_llr(d, d->llr_ap, 3u);
            if (decode_llr(d, d->llr_ap, d->llr_ap, NULL, sec_mode, cw))
                return 1;
        }
    }

    /* AP passes on llra (FT8 & FT4 only):
     * - Blind CQ ap1 (fast OSD-1/2 on hits>=hits_ap, skipped during active DX QSO)
     * - MyCall ap2
     * - Active QSO ap3 (My+DX), ap6 (RR73), ap5 (73), ap4 (RRR) */
    if (run_ap && d->mode != MODE_JS8) {
        if (!(a->is_qso && d->has_dx_ap) && (a->hits >= hits_ap || a->is_qso)) {
            if (run_ap_pass(d, 1u, d->llr, 1, cw)) { *ap_used = 1u; return 1; }
        }
        if (d->has_my_ap && run_ap_pass(d, 2u, d->llr, pri_mode, cw)) { *ap_used = 2u; return 1; }
        if (a->is_qso && d->has_dx_ap) {
            if (run_ap_pass(d, 3u, d->llr, 2, cw)) { *ap_used = 3u; return 1; }
            if (run_ap_pass(d, 6u, d->llr, 2, cw)) { *ap_used = 6u; return 1; }
            if (run_ap_pass(d, 5u, d->llr, 2, cw)) { *ap_used = 5u; return 1; }
            if (run_ap_pass(d, 4u, d->llr, 2, cw)) { *ap_used = 4u; return 1; }
        }
    }
    return 0;
}

static int finalize_result(const struct ft8_deep *d, const uint8_t *cw, const struct deep_acq *a,
                           float f1, int dt, uint8_t ap_used, struct ft8_deep_result *out)
{
    ft8_rt_memset(out, 0, sizeof(*out));
    float snr = -28.0f;

    if (d->mode == MODE_JS8) {
#if FT8_HAS_JS8
        for (unsigned i = 0; i < JS8_LDPC_K; ++i)
            if (cw[i]) out->js8_bytes[i / 8u] |= (uint8_t)(1u << (7u - i % 8u));
        uint8_t tones[FT8_TX_SYMBOLS];
        js8_encode_frame_bytes(out->js8_bytes, tones);
        float xsig = 0.0f, xnoi = 0.0f;
        for (unsigned i = 0; i < FT8_NN; ++i) {
            unsigned t = tones[i] & 7u;
            unsigned ios = (t + 4u) & 7u;
            const float *s = d->cs[i];
            xsig += s[2u * t] * s[2u * t] + s[2u * t + 1u] * s[2u * t + 1u];
            xnoi += s[2u * ios] * s[2u * ios] + s[2u * ios + 1u] * s[2u * ios + 1u];
        }
        float arg = xsig / fmaxf(xnoi, 1.0e-30f) - 1.0f;
        snr = (arg > 0.1f) ? (10.0f * ft8_dsp_fast_log10f(arg) - 27.0f) : -28.0f;
        if (a->hits <= 10u && snr < -24.0f)
            return 0;
        if (snr < -24.0f) snr = -24.0f;
        if (snr > 40.0f) snr = 40.0f;
        out->message.hash = js8_frame_hash(out->js8_bytes);
        out->start_sample = (int32_t)(((float)(a->ibest + dt + (dt ? 0.0f : a->t_off)) - (float)CH_PREROLL) *
                                       ((float)FS / (float)CH_RATE));
#else
        return 0;
#endif
    } else if (d->mode == MODE_FT4) {
#if FT8_HAS_FT4
        uint8_t a91[FTX_LDPC_K_BYTES];
        ft8_rt_memset(a91, 0, sizeof(a91));
        for (unsigned i = 0; i < FTX_LDPC_K; ++i)
            if (cw[i]) a91[i / 8u] |= (uint8_t)(1u << (7u - i % 8u));
        out->message.hash = ftx_extract_crc(a91);
        for (unsigned i = 0; i < 10u; ++i)
            out->message.payload[i] = a91[i] ^ kFT4_XOR_sequence[i];
        uint8_t tones[FT4_NN];
        ft4_encode(out->message.payload, tones);
        float xsig = 0.0f, xnoi = 0.0f;
        for (unsigned i = 1u; i < FT4_NN - 1u; ++i) {
            unsigned t = tones[i] & 3u;
            unsigned ios = (t + 2u) & 3u;
            const float *s = d->cs4[i];
            xsig += s[2u * t] * s[2u * t] + s[2u * t + 1u] * s[2u * t + 1u];
            xnoi += s[2u * ios] * s[2u * ios] + s[2u * ios + 1u] * s[2u * ios + 1u];
        }
        float arg = xsig / fmaxf(xnoi, 1.0e-30f) - 1.0f;
        snr = (arg > 0.1f) ? (10.0f * ft8_dsp_fast_log10f(arg) - 21.8f) : -25.0f;
        float snr_floor = (ap_used >= 3u) ? -23.0f : -21.0f;
        if (a->hits <= 7u && snr < snr_floor)
            return 0;
        if (snr < -24.0f) snr = -24.0f;
        if (snr > 40.0f) snr = 40.0f;
        out->start_sample = (int32_t)(((float)(a->ibest + dt + (dt ? 0.0f : a->t_off)) - (float)FT4_CH_PREROLL) *
                                       ((float)FS / (float)FT4_CH_RATE));
#else
        return 0;
#endif
    } else {
#if FT8_HAS_FT8
        uint8_t a91[FTX_LDPC_K_BYTES];
        ft8_rt_memset(a91, 0, sizeof(a91));
        for (unsigned i = 0; i < FTX_LDPC_K; ++i)
            if (cw[i]) a91[i / 8u] |= (uint8_t)(1u << (7u - i % 8u));
        uint8_t tones[FT8_TX_SYMBOLS];
        ft8_encode(a91, tones);
        float xsig = 0.0f, xnoi = 0.0f;
        for (unsigned i = 0; i < FT8_NN; ++i) {
            unsigned t = tones[i] & 7u;
            unsigned ios = (t + 4u) % 7u;
            const float *s = d->cs[i];
            xsig += s[2u * t] * s[2u * t] + s[2u * t + 1u] * s[2u * t + 1u];
            xnoi += s[2u * ios] * s[2u * ios] + s[2u * ios + 1u] * s[2u * ios + 1u];
        }
        float arg = xsig / fmaxf(xnoi, 1.0e-30f) - 1.0f;
        snr = (arg > 0.1f) ? (10.0f * ft8_dsp_fast_log10f(arg) - 27.0f) : -28.0f;
        float snr_floor = (ap_used >= 3u) ? -26.0f : -24.0f;
        if (a->hits <= 10u && snr < snr_floor)
            return 0;
        if (snr < -24.0f) snr = -24.0f;
        if (snr > 40.0f) snr = 40.0f;
        ft8_rt_memcpy(out->message.payload, a91, sizeof(out->message.payload));
        out->message.hash = ftx_extract_crc(a91);
        out->start_sample = (int32_t)(((float)(a->ibest + dt + (dt ? 0.0f : a->t_off)) - (float)CH_PREROLL) *
                                       ((float)FS / (float)CH_RATE));
#else
        return 0;
#endif
    }

    out->frequency_hz = f1;
    out->hits = (uint8_t)a->hits;
    out->snr_db = (int8_t)iround(snr);
    out->ap_type = ap_used;
    return 1;
}

int ft8_deep_decode(struct ft8_deep *d, float freq, float xdt_s, struct ft8_deep_result *out)
{
    if (!d || !out || deep_aborted(d))
        return 0;
    struct deep_acq a;
    uint32_t t_acq = prof_now_us(d);
    if (d->prof_en) d->prof.acq_cnt++;
    int acq_ok = deep_acquire(d, freq, xdt_s, &a);
    if (d->prof_en) d->prof.acq_us += prof_now_us(d) - t_acq;
    if (!acq_ok || deep_aborted(d))
        return 0;
    if (d->prof_en) d->prof.gate_cnt++;
    uint8_t cw[FTX_LDPC_N];
    uint8_t ap_used = 0u;
    float f1 = a.f_actual;
    int dt = 0;
    const unsigned hits_ap = (d->mode == MODE_FT4) ? FT4_HITS_AP : 8u;
    const unsigned hits_retry = (d->mode == MODE_FT4) ? FT4_HITS_RETRY : HITS_RETRY;
    /* deep_acquire already demodulated at (frac + df, ibest): skip redundant demod! */
    int want_ap = (d->mode != MODE_JS8) && (a.is_qso || a.hits >= hits_ap);
    if (!deep_try(d, &a, 0.0f, 0, want_ap, 0, 0, cw, &ap_used)) {
        if (d->mode == MODE_JS8) {
            if (a.hits < hits_retry)
                return 0;
        } else {
            const unsigned retry_min = (d->mode == MODE_FT4) ? 5u : 7u;
            if (!a.is_qso || a.hits < retry_min)
                return 0;
        }
        const int lite_retry = 1;
        if (a.alt != 0.0f && deep_try(d, &a, a.alt, 0, a.is_qso, 1, lite_retry, cw, &ap_used))
            f1 += a.alt;
        else if (deep_try(d, &a, 0.0f, 1, a.is_qso, 1, lite_retry, cw, &ap_used))
            dt = 1;
        else if (deep_try(d, &a, 0.0f, -1, a.is_qso, 1, lite_retry, cw, &ap_used))
            dt = -1;
        else
            return 0;
    }
    return finalize_result(d, cw, &a, f1, dt, ap_used, out);
}

/* ---- cross-slot a7 AP memory (previous same-parity slot, 30 s ago) ---------- */

static int a7_is_grid4(const char *s)
{
    return s && ft8_rt_strlen(s) == 4u &&
           s[0] >= 'A' && s[0] <= 'R' &&
           s[1] >= 'A' && s[1] <= 'R' &&
           s[2] >= '0' && s[2] <= '9' &&
           s[3] >= '0' && s[3] <= '9';
}

static int a7_is_std_call(const char *s)
{
    if (!s || !s[0])
        return 0;
    size_t len = ft8_rt_strlen(s);
    if (len < 3u || len > 6u)
        return 0;
    int has_alpha = 0, has_digit = 0;
    for (size_t i = 0u; i < len; ++i) {
        char c = s[i];
        if (c >= 'A' && c <= 'Z') has_alpha = 1;
        else if (c >= '0' && c <= '9') has_digit = 1;
        else return 0;
    }
    return has_alpha && has_digit;
}

void ft8_deep_a7_record(struct ft8_deep *d, uint8_t parity, float freq_hz, int32_t start_sample,
                        const char *decoded_text)
{
    if (!d || !decoded_text || !decoded_text[0])
        return;
    uint8_t p = parity & 1u;
    /* Mark any prev entry within +/-3 Hz as already decoded this slot. */
    for (unsigned i = 0; i < d->a7_prev_cnt[p]; ++i) {
        if (fabsf_fast(d->a7_prev[p][i].freq_hz - freq_hz) <= 3.5f)
            d->a7_prev[p][i].matched = 1u;
    }
    if (d->a7_curr_cnt[p] >= A7_CAP)
        return;
    /* Parse up to 4 whitespace tokens to handle both "CQ CALL GRID" and "CQ MOD CALL GRID". */
    char tok[4][14];
    ft8_rt_memset(tok, 0, sizeof(tok));
    const char *s = decoded_text;
    for (int t = 0; t < 4; ++t) {
        while (*s == ' ') ++s;
        int j = 0;
        while (*s && *s != ' ' && j < 13) tok[t][j++] = *s++;
        tok[t][j] = '\0';
    }
    if (!tok[0][0] || !tok[1][0])
        return;

    const char *c1 = tok[0];
    const char *c2 = tok[1];
    const char *g4 = tok[2];
    if (ft8_rt_strcmp(tok[0], "CQ") == 0) {
        if (tok[3][0]) {
            /* 4-token: CQ <MOD> <CALL> <GRID> */
            c2 = tok[2];
            g4 = tok[3];
        } else if (tok[2][0] && !a7_is_grid4(tok[2]) && !a7_is_std_call(tok[1]) && a7_is_std_call(tok[2])) {
            /* 3-token with modifier: CQ <MOD> <CALL> */
            c2 = tok[2];
            g4 = "";
        }
        if (!a7_is_std_call(c2))
            return;
    } else if (ft8_rt_strcmp(tok[0], "DE") == 0 || ft8_rt_strcmp(tok[0], "QRZ") == 0) {
        /* Skip DE/QRZ from standard i3=1 a7 AP (not standard call1+call2 pair). */
        return;
    } else {
        if (!a7_is_std_call(c1) || !a7_is_std_call(c2))
            return;
    }
    struct a7_entry *e = &d->a7_curr[p][d->a7_curr_cnt[p]++];
    ft8_rt_memset(e, 0, sizeof(*e));
    e->freq_hz = freq_hz;
    e->start_sample = start_sample;
    ft8_rt_strlcpy(e->call1, c1, sizeof(e->call1));
    ft8_rt_strlcpy(e->call2, c2, sizeof(e->call2));
    if (a7_is_grid4(g4))
        ft8_rt_strlcpy(e->grid4, g4, sizeof(e->grid4));
    e->active = 1u;
}

int ft8_deep_a7_count(const struct ft8_deep *d, uint8_t parity)
{
    return d ? (int)d->a7_prev_cnt[parity & 1u] : 0;
}

int ft8_deep_a7_try(struct ft8_deep *d, uint8_t parity, int idx, struct ft8_deep_result *out)
{
    if (!d || !out || d->mode == MODE_JS8 || deep_aborted(d))
        return 0;
    uint8_t p = parity & 1u;
    if (idx < 0 || idx >= (int)d->a7_prev_cnt[p])
        return 0;
    const struct a7_entry *e = &d->a7_prev[p][idx];
    if (!e->active || e->matched)
        return 0;

    float xdt_s = (float)e->start_sample / (float)FS - 0.5f;
    struct deep_acq a;
    if (!deep_acquire(d, e->freq_hz, xdt_s, &a) || deep_aborted(d))
        return 0;
    build_llr(d, d->llr, 1u);

    uint8_t c1_bits[29], c2_bits[29];
    int is_cq = (ft8_rt_strcmp(e->call1, "CQ") == 0);
    int have_bits = is_cq ? encode_call_29bits("K1JT", e->call2, NULL, c2_bits)
                          : encode_call_29bits(e->call1, e->call2, c1_bits, c2_bits);
    if (!have_bits)
        return 0;

    float apmag = 0.0f;
    for (unsigned i = 0; i < FTX_LDPC_N; ++i) {
        float v = fabsf_fast(d->llr[i]);
        if (v > apmag) apmag = v;
    }
    apmag *= 1.01f;
    ft8_rt_memcpy(d->llr_ap, d->llr, sizeof(d->llr_ap));
    ft8_rt_memset(d->apmask, 0, sizeof(d->apmask));
    for (unsigned i = 0; i < 29u; ++i) {
        set_ap_bit(d, i, is_cq ? k_ap_cq[i] : c1_bits[i], apmag);
        set_ap_bit(d, 29u + i, c2_bits[i], apmag);
    }
    set_ap_bit(d, 74u, 0u, apmag);
    set_ap_bit(d, 75u, 0u, apmag);
    set_ap_bit(d, 76u, 1u, apmag);

    uint8_t cw[FTX_LDPC_N];
    if (!decode_llr(d, d->llr_ap, d->llr, d->apmask, 2, cw))
        return 0;
    return finalize_result(d, cw, &a, a.f_actual, 0, 7u, out);
}

/* ---- fast decimated complex-gain waveform subtraction (FT8/FT4/JS8) -------- */

void ft8_deep_subtract(struct ft8_deep *d, int16_t *pcm, uint32_t length, const uint8_t *tones,
                       float f0, float t_start)
{
    if (!d || !pcm || !tones)
        return;
    uint32_t t_sub = prof_now_us(d);
    const int is_ft4 = (d->mode == MODE_FT4);
    const int is_js8 = (d->mode == MODE_JS8);
    const unsigned tx_sps = is_ft4 ? FT4_TX_SPS : TX_SPS;
    const unsigned nsym = is_ft4 ? FT4_NN : FT8_TX_SYMBOLS;
    const unsigned frame = is_ft4 ? FT4_FRAME : FRAME;
    const float baud = is_ft4 ? FT4_BAUD : BAUD;
    const unsigned ntones = is_ft4 ? 4u : 8u;
    const unsigned tmask = ntones - 1u;
    const unsigned edge = is_ft4 ? 128u : 240u;
    const unsigned core = is_ft4 ? 128u : 800u;       /* FT4: 128 = 2*64; FT8/JS8: 800 = 2*400 (NEON x4) */
    const unsigned half_core = core >> 1;
    const unsigned right_off = edge + core;
    const int32_t *pl_inc = is_ft4 ? d->pulse4_l_inc : d->pulse_l_inc;
    const int32_t *pr_inc = is_ft4 ? d->pulse4_r_inc : d->pulse_r_inc;
    const int32_t pl_sum = is_js8 ? 0 : (is_ft4 ? d->pulse4_l_sum : d->pulse_l_sum);
    const int32_t pr_sum = is_js8 ? 0 : (is_ft4 ? d->pulse4_r_sum : d->pulse_r_sum);

    if (length < frame)
        return;

    /* Unified Fast NEON-vectorized per-symbol subtraction for FT8, FT4, and JS8:
     * - Pass 1: O(1) exact integer edge phase + 4-lane NEON rotating phasor over [edge..edge+core).
     * - Pass 2: pure-integer GFSK/FSK edge phase + 4-lane NEON saturating subtract over [edge..edge+core).
     * Cuts Cortex-A9 subtraction from ~35 ms/signal down to ~2-6 ms/signal across all 3 modes. */
    struct fast_sub_scratch *fs = (struct fast_sub_scratch *)d->fft_buf;
    int nstart = iround(t_start * (float)FS);
    const float fscale = 4294967296.0f / (float)FS;
    const float *slut = d->sin_lut;
    const uint32_t smask = d->sin_lut_mask;
    const uint32_t qtr = (smask + 1u) >> 2;

    for (unsigned t = 0u; t < ntones; ++t) {
        float ft = f0 + baud * (float)t;
        float w = TWO_PI * ft / (float)FS;
        fs->tone_inc[t] = (uint32_t)(int32_t)(ft * fscale);
        sincos_precise(w, &fs->tone_fc[t], &fs->tone_fs[t]);
        sincos_precise(4.0f * w, &fs->tone_fc4[t], &fs->tone_fs4[t]);
        for (unsigned k = 0u; k < 4u; ++k)
            sincos_precise((float)k * w, &fs->tone_c0[t][k], &fs->tone_s0[t][k]);
    }

    /* Pass 1: estimate complex gain per symbol over flat core [edge..edge+core) with O(1) edge phase. */
    uint32_t ph = 0u;
    for (unsigned sym = 0u; sym < nsym; ++sym) {
        if ((sym & 15u) == 0u && deep_aborted(d))
            return;
        fs->sym_ph0[sym] = ph;
        unsigned t_cur = tones[sym] & tmask;
        unsigned t_prev = (sym > 0u) ? (tones[sym - 1u] & tmask) : t_cur;
        unsigned t_next = (sym + 1u < nsym) ? (tones[sym + 1u] & tmask) : t_cur;
        uint32_t inc = fs->tone_inc[t_cur];
        int32_t d_prev_s = is_js8 ? 0 : ((int32_t)t_prev - (int32_t)t_cur);
        int32_t d_next_s = is_js8 ? 0 : ((int32_t)t_next - (int32_t)t_cur);
        uint32_t ph_after_l = ph + edge * inc +
            (uint32_t)((int64_t)d_prev_s * (int64_t)pl_sum);
        uint32_t ph_c0 = ph_after_l + inc;
        fs->sym_ph_core[sym] = ph_c0;
        ph = ph_after_l + (core + edge) * inc +
            (uint32_t)((int64_t)d_next_s * (int64_t)pr_sum);

        int base = nstart + (int)(sym * tx_sps);
        int c_start = base + (int)edge;
        int c_end = base + (int)right_off;
        if (c_end <= 0 || c_start >= (int)length) {
            fs->sym_re[sym] = 0.0f;
            fs->sym_im[sym] = 0.0f;
            continue;
        }
        uint32_t idx0 = (ph_c0 >> 22) & smask;
        float co0 = slut[(idx0 + qtr) & smask];
        float si0 = slut[idx0];
        float acc_r = 0.0f, acc_i = 0.0f;
        unsigned valid = 0u;

        if (c_start >= 0 && c_end <= (int)length) {
            const int16_t *p = pcm + c_start;
            valid = core;
#if FT8_USE_NEON
            float32x4_t vc0 = vld1q_f32(fs->tone_c0[t_cur]);
            float32x4_t vs0 = vld1q_f32(fs->tone_s0[t_cur]);
            float32x4_t vco = vsubq_f32(vmulq_n_f32(vc0, co0), vmulq_n_f32(vs0, si0));
            float32x4_t vsi = vaddq_f32(vmulq_n_f32(vc0, si0), vmulq_n_f32(vs0, co0));
            float32x4_t vfc4 = vdupq_n_f32(fs->tone_fc4[t_cur]);
            float32x4_t vfs4 = vdupq_n_f32(fs->tone_fs4[t_cur]);
            float32x4_t var = vdupq_n_f32(0.0f);
            float32x4_t vai = vdupq_n_f32(0.0f);
            for (unsigned r = 0u; r < core; r += 4u) {
                int16x4_t s16 = vld1_s16(p + r);
                float32x4_t xf = vcvtq_f32_s32(vmovl_s16(s16));
                var = vmlaq_f32(var, xf, vco);
                vai = vmlsq_f32(vai, xf, vsi);
                float32x4_t nco = vmlsq_f32(vmulq_f32(vco, vfc4), vsi, vfs4);
                vsi = vmlaq_f32(vmulq_f32(vsi, vfc4), vco, vfs4);
                vco = nco;
            }
            float32x2_t sr = vadd_f32(vget_low_f32(var), vget_high_f32(var));
            float32x2_t si_v = vadd_f32(vget_low_f32(vai), vget_high_f32(vai));
            acc_r = vget_lane_f32(vpadd_f32(sr, sr), 0);
            acc_i = vget_lane_f32(vpadd_f32(si_v, si_v), 0);
#else
            float fc = fs->tone_fc[t_cur], fsn = fs->tone_fs[t_cur];
            float co = co0, si = si0;
            for (unsigned r = 0u; r < core; ++r) {
                float x = (float)p[r];
                acc_r += x * co;
                acc_i -= x * si;
                float nc = co * fc - si * fsn;
                si = si * fc + co * fsn;
                co = nc;
            }
#endif
        } else {
            float fc = fs->tone_fc[t_cur], fsn = fs->tone_fs[t_cur];
            float co = co0, si = si0;
            for (unsigned r = 0u; r < core; ++r) {
                int pos = c_start + (int)r;
                if (pos >= 0 && (uint32_t)pos < length) {
                    float x = (float)pcm[pos];
                    acc_r += x * co;
                    acc_i -= x * si;
                    valid++;
                }
                float nc = co * fc - si * fsn;
                si = si * fc + co * fsn;
                co = nc;
            }
        }
        unsigned min_valid = is_ft4 ? 32u : 64u;
        float norm = (valid > min_valid) ? (2.0f / (float)valid) : 0.0f;
        fs->sym_re[sym] = acc_r * norm;
        fs->sym_im[sym] = acc_i * norm;
    }

    /* Pass 2: linearly interpolated complex gain subtraction (NEON flat core + pure-int edges). */
    const float inv_half = 1.0f / (float)(tx_sps >> 1);
    for (unsigned sym = 0u; sym < nsym; ++sym) {
        if ((sym & 15u) == 0u && deep_aborted(d))
            return;
        int base = nstart + (int)(sym * tx_sps);
        if (base + (int)tx_sps <= 0 || base >= (int)length)
            continue;
        unsigned t_cur = tones[sym] & tmask;
        unsigned t_prev = (sym > 0u) ? (tones[sym - 1u] & tmask) : t_cur;
        unsigned t_next = (sym + 1u < nsym) ? (tones[sym + 1u] & tmask) : t_cur;
        int32_t d_prev = is_js8 ? 0 : ((int32_t)t_prev - (int32_t)t_cur);
        int32_t d_next = is_js8 ? 0 : ((int32_t)t_next - (int32_t)t_cur);
        uint32_t inc = fs->tone_inc[t_cur];
        float gr_l = (sym > 0u) ? 0.5f * (fs->sym_re[sym - 1u] + fs->sym_re[sym]) : fs->sym_re[sym];
        float gi_l = (sym > 0u) ? 0.5f * (fs->sym_im[sym - 1u] + fs->sym_im[sym]) : fs->sym_im[sym];
        float gr_c = fs->sym_re[sym], gi_c = fs->sym_im[sym];
        float gr_r = (sym + 1u < nsym) ? 0.5f * (fs->sym_re[sym] + fs->sym_re[sym + 1u]) : fs->sym_re[sym];
        float gi_r = (sym + 1u < nsym) ? 0.5f * (fs->sym_im[sym] + fs->sym_im[sym + 1u]) : fs->sym_im[sym];
        float dgr1 = (gr_c - gr_l) * inv_half, dgi1 = (gi_c - gi_l) * inv_half;
        float dgr2 = (gr_r - gr_c) * inv_half, dgi2 = (gi_r - gi_c) * inv_half;
        float gr = gr_l, gi = gi_l;

        int interior = (base >= 0 && base + (int)tx_sps <= (int)length);
        ph = fs->sym_ph0[sym];

        /* Left edge [0..edge) */
        if (interior) {
            int16_t *p = pcm + base;
            for (unsigned r = 0u; r < edge; ++r) {
                ph += inc + (uint32_t)(d_prev * pl_inc[r]);
                uint32_t idx = (ph >> 22) & smask;
                float si = slut[idx], co = slut[(idx + qtr) & smask];
                int32_t v = (int32_t)p[r] - (int32_t)(gr * co - gi * si);
                p[r] = (int16_t)(v < -32768 ? -32768 : (v > 32767 ? 32767 : v));
                gr += dgr1;
                gi += dgi1;
            }
        } else {
            for (unsigned r = 0u; r < edge; ++r) {
                ph += inc + (uint32_t)(d_prev * pl_inc[r]);
                int pos = base + (int)r;
                if (pos >= 0 && (uint32_t)pos < length) {
                    uint32_t idx = (ph >> 22) & smask;
                    float si = slut[idx], co = slut[(idx + qtr) & smask];
                    int32_t v = (int32_t)pcm[pos] - (int32_t)(gr * co - gi * si);
                    pcm[pos] = (int16_t)(v < -32768 ? -32768 : (v > 32767 ? 32767 : v));
                }
                gr += dgr1;
                gi += dgi1;
            }
        }

        /* Flat core [edge..edge+core): two half_core-sample halves with linear gain ramp */
        uint32_t ph_c0 = fs->sym_ph_core[sym];
        uint32_t idx0 = (ph_c0 >> 22) & smask;
        float co0 = slut[(idx0 + qtr) & smask], si0 = slut[idx0];
        if (interior) {
            int16_t *p = pcm + base + edge;
#if FT8_USE_NEON
            float32x4_t vc0 = vld1q_f32(fs->tone_c0[t_cur]);
            float32x4_t vs0 = vld1q_f32(fs->tone_s0[t_cur]);
            float32x4_t vco = vsubq_f32(vmulq_n_f32(vc0, co0), vmulq_n_f32(vs0, si0));
            float32x4_t vsi = vaddq_f32(vmulq_n_f32(vc0, si0), vmulq_n_f32(vs0, co0));
            float32x4_t vfc4 = vdupq_n_f32(fs->tone_fc4[t_cur]);
            float32x4_t vfs4 = vdupq_n_f32(fs->tone_fs4[t_cur]);
            float gr_a[4] = { gr, gr + dgr1, gr + 2.0f * dgr1, gr + 3.0f * dgr1 };
            float gi_a[4] = { gi, gi + dgi1, gi + 2.0f * dgi1, gi + 3.0f * dgi1 };
            float32x4_t vgr = vld1q_f32(gr_a);
            float32x4_t vgi = vld1q_f32(gi_a);
            float32x4_t vdgr = vdupq_n_f32(4.0f * dgr1);
            float32x4_t vdgi = vdupq_n_f32(4.0f * dgi1);
            for (unsigned r = 0u; r < half_core; r += 4u) {
                float32x4_t sub = vmlsq_f32(vmulq_f32(vgr, vco), vgi, vsi);
                int16x4_t cur = vld1_s16(p + r);
                vst1_s16(p + r, vqsub_s16(cur, vqmovn_s32(vcvtq_s32_f32(sub))));
                float32x4_t nco = vmlsq_f32(vmulq_f32(vco, vfc4), vsi, vfs4);
                vsi = vmlaq_f32(vmulq_f32(vsi, vfc4), vco, vfs4);
                vco = nco;
                vgr = vaddq_f32(vgr, vdgr);
                vgi = vaddq_f32(vgi, vdgi);
            }
            float gr_b[4] = { gr_c, gr_c + dgr2, gr_c + 2.0f * dgr2, gr_c + 3.0f * dgr2 };
            float gi_b[4] = { gi_c, gi_c + dgi2, gi_c + 2.0f * dgi2, gi_c + 3.0f * dgi2 };
            vgr = vld1q_f32(gr_b);
            vgi = vld1q_f32(gi_b);
            vdgr = vdupq_n_f32(4.0f * dgr2);
            vdgi = vdupq_n_f32(4.0f * dgi2);
            for (unsigned r = half_core; r < core; r += 4u) {
                float32x4_t sub = vmlsq_f32(vmulq_f32(vgr, vco), vgi, vsi);
                int16x4_t cur = vld1_s16(p + r);
                vst1_s16(p + r, vqsub_s16(cur, vqmovn_s32(vcvtq_s32_f32(sub))));
                float32x4_t nco = vmlsq_f32(vmulq_f32(vco, vfc4), vsi, vfs4);
                vsi = vmlaq_f32(vmulq_f32(vsi, vfc4), vco, vfs4);
                vco = nco;
                vgr = vaddq_f32(vgr, vdgr);
                vgi = vaddq_f32(vgi, vdgi);
            }
            gr = gr_c + (float)half_core * dgr2;
            gi = gi_c + (float)half_core * dgi2;
#else
            float fc = fs->tone_fc[t_cur], fsn = fs->tone_fs[t_cur];
            float co = co0, si = si0;
            for (unsigned r = 0u; r < half_core; ++r) {
                int32_t v = (int32_t)p[r] - (int32_t)(gr * co - gi * si);
                p[r] = (int16_t)(v < -32768 ? -32768 : (v > 32767 ? 32767 : v));
                float nc = co * fc - si * fsn;
                si = si * fc + co * fsn;
                co = nc;
                gr += dgr1;
                gi += dgi1;
            }
            gr = gr_c;
            gi = gi_c;
            for (unsigned r = half_core; r < core; ++r) {
                int32_t v = (int32_t)p[r] - (int32_t)(gr * co - gi * si);
                p[r] = (int16_t)(v < -32768 ? -32768 : (v > 32767 ? 32767 : v));
                float nc = co * fc - si * fsn;
                si = si * fc + co * fsn;
                co = nc;
                gr += dgr2;
                gi += dgi2;
            }
#endif
        } else {
            float fc = fs->tone_fc[t_cur], fsn = fs->tone_fs[t_cur];
            float co = co0, si = si0;
            for (unsigned r = 0u; r < half_core; ++r) {
                int pos = base + (int)edge + (int)r;
                if (pos >= 0 && (uint32_t)pos < length) {
                    int32_t v = (int32_t)pcm[pos] - (int32_t)(gr * co - gi * si);
                    pcm[pos] = (int16_t)(v < -32768 ? -32768 : (v > 32767 ? 32767 : v));
                }
                float nc = co * fc - si * fsn;
                si = si * fc + co * fsn;
                co = nc;
                gr += dgr1;
                gi += dgi1;
            }
            gr = gr_c;
            gi = gi_c;
            for (unsigned r = half_core; r < core; ++r) {
                int pos = base + (int)edge + (int)r;
                if (pos >= 0 && (uint32_t)pos < length) {
                    int32_t v = (int32_t)pcm[pos] - (int32_t)(gr * co - gi * si);
                    pcm[pos] = (int16_t)(v < -32768 ? -32768 : (v > 32767 ? 32767 : v));
                }
                float nc = co * fc - si * fsn;
                si = si * fc + co * fsn;
                co = nc;
                gr += dgr2;
                gi += dgi2;
            }
        }

        /* Right edge [right_off..tx_sps) */
        ph = ph_c0 + (core - 1u) * inc;
        if (interior) {
            int16_t *p = pcm + base + right_off;
            for (unsigned r = 0u; r < edge; ++r) {
                ph += inc + (uint32_t)(d_next * pr_inc[r]);
                uint32_t idx = (ph >> 22) & smask;
                float si2 = slut[idx], co2 = slut[(idx + qtr) & smask];
                int32_t v = (int32_t)p[r] - (int32_t)(gr * co2 - gi * si2);
                p[r] = (int16_t)(v < -32768 ? -32768 : (v > 32767 ? 32767 : v));
                gr += dgr2;
                gi += dgi2;
            }
        } else {
            for (unsigned r = 0u; r < edge; ++r) {
                ph += inc + (uint32_t)(d_next * pr_inc[r]);
                int pos = base + (int)right_off + (int)r;
                if (pos >= 0 && (uint32_t)pos < length) {
                    uint32_t idx = (ph >> 22) & smask;
                    float si2 = slut[idx], co2 = slut[(idx + qtr) & smask];
                    int32_t v = (int32_t)pcm[pos] - (int32_t)(gr * co2 - gi * si2);
                    pcm[pos] = (int16_t)(v < -32768 ? -32768 : (v > 32767 ? 32767 : v));
                }
                gr += dgr2;
                gi += dgi2;
            }
        }
    }
    if (d->prof_en)
        d->prof.sub_us += prof_now_us(d) - t_sub;
}

#ifdef FT8_SIM_TEST
int ft8_deep_sim_all_in_fast(const struct ft8_deep *d)
{
    extern int ft8_sim_ptr_in_fast(const void *p);
    return d && ft8_sim_ptr_in_fast(d) &&
           ft8_sim_ptr_in_fast(d->spec) &&
           ft8_sim_ptr_in_fast(d->fft_buf) &&
           ft8_sim_ptr_in_fast(d->channel) &&
           ft8_sim_ptr_in_fast(d->rtw_c) &&
           ft8_sim_ptr_in_fast(d->rtw_s) &&
           ft8_sim_ptr_in_fast(d->tw_c) &&
           ft8_sim_ptr_in_fast(d->tw_s);
}
int ft8_sim_deep_dump_impl(struct ft8_deep *d, float f0, float *dst, int cap)
{
    extract_channel(d, f0);
    int n = CH_CAP < (unsigned)cap ? (int)CH_CAP : cap;
    ft8_rt_memcpy(dst, d->channel, (size_t)n * 2u * sizeof(float));
    return n;
}

void ft8_sim_deep_spec_impl(struct ft8_deep *d, int blk, int first_bin, int count, float *dst)
{
    const int16_t *sp = d->spec + (size_t)blk * SPEC_BINS * 2u;
    float sc = d->inv_scale[blk];
    for (int i = 0; i < count; ++i) {
        int bin = first_bin + i - SPEC_LO_BIN;
        dst[2u * i] = bin >= 0 && bin < (int)SPEC_BINS ? (float)sp[2u * bin] * sc : 0.0f;
        dst[2u * i + 1u] = bin >= 0 && bin < (int)SPEC_BINS ? (float)sp[2u * bin + 1u] * sc : 0.0f;
    }
}

void ft8_sim_deep_fftcheck_impl(struct ft8_deep *d, float *out)
{
    float *zr = d->fft_buf, *zi = d->fft_buf + BLK_CPLX;
    static float r0[BLK_CPLX], r1[BLK_CPLX];
    uint32_t seed = 12345u;
    for (unsigned i = 0; i < BLK_CPLX; ++i) {
        seed = seed * 1664525u + 1013904223u;
        r0[i] = (float)(int32_t)(seed >> 8) / 16777216.0f;
        seed = seed * 1664525u + 1013904223u;
        r1[i] = (float)(int32_t)(seed >> 8) / 16777216.0f;
    }
    for (unsigned i = 0; i < BLK_CPLX; ++i) { zr[i] = r0[i]; zi[i] = r1[i]; }
    fft_cpx(zr, zi, BLK_CPLX, d->tw_c, d->tw_s, 0);
    const unsigned bins[4] = { 0u, 1u, 777u, 4095u };
    for (unsigned q = 0; q < 4u; ++q) {
        unsigned k = bins[q];
        float sr = 0.0f, si = 0.0f;
        for (unsigned i = 0; i < BLK_CPLX; ++i) {
            float c, s;
            sincos_precise(TWO_PI * (float)((k * i) % BLK_CPLX) / (float)BLK_CPLX, &c, &s);
            sr += r0[i] * c + r1[i] * s;
            si += r1[i] * c - r0[i] * s;
        }
        out[2u * q] = deep_sqrtf(zr[k] * zr[k] + zi[k] * zi[k]);
        out[2u * q + 1u] = deep_sqrtf(sr * sr + si * si);
    }
}

int ft8_sim_deep_probe3_impl(struct ft8_deep *d, float f0, float xdt, float base, float step, int n, float *out, int *info)
{
    struct deep_acq a;
    int ok = deep_acquire(d, f0, xdt, &a);
    info[0] = ok;
    info[1] = (int)a.hits;
    info[2] = 0;
    info[3] = a.jf;
    info[4] = iround(a.frac * 1000.0f);
    info[5] = iround(a.df * 1000.0f);
    info[6] = iround(a.alt * 1000.0f);
    info[7] = a.ibest;
    if (!ok)
        return 0;
    for (int k = 0; k < n; ++k) {
        float *o = out + (3 * FTX_LDPC_N + 6) * (size_t)k;
        select_refs(d, a.jf, a.frac + a.df + base + step * (float)k);
        demod_symbols(d, a.ibest, 0);
        for (unsigned nsym = 1; nsym <= 3; ++nsym) {
            build_llr(d, d->llr, nsym);
            ft8_rt_memcpy(o + (nsym - 1u) * FTX_LDPC_N, d->llr, FTX_LDPC_N * sizeof(float));
            for (unsigned i = 0; i < FTX_LDPC_N; ++i) d->cw[i] = d->llr[i] > 0.0f;
            o[3 * FTX_LDPC_N + (nsym - 1u) * 2u] = (float)parity_errors(d, d->cw);
            uint8_t cw[FTX_LDPC_N];
            o[3 * FTX_LDPC_N + (nsym - 1u) * 2u + 1u] = (float)decode_llr(d, d->llr, d->llr, NULL, 1, cw);
        }
    }
    return 1;
}
#endif

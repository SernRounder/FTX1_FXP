#include "ft8_v3_app.h"
#include "ft8_deep.h"
#include "js8_codec.h"
#include <ft8/constants.h>
#include <ft8/decode.h>
#include <ft8/encode.h>
#include <ft8/message.h>

#ifdef FT8_SIM_TEST
#define FT8_TRACE(...) ft8_sim_trace(__VA_ARGS__)
enum { SIM_PHASE_FFT, SIM_PHASE_FIND, SIM_PHASE_QUICK, SIM_PHASE_DEEP, SIM_PHASE_SUB, SIM_PHASE_REFFT, SIM_PHASE_COUNT };
static double g_sim_phase_ms[SIM_PHASE_COUNT];
static double g_sim_job_start, g_sim_first_batch, g_sim_last_total;
static double sim_mark(double *acc, double since)
{
    double now = ft8_sim_wall_ms();
    if (acc)
        *acc += now - since;
    return now;
}
double ft8_sim_phase_ms(int which)
{
    return (which >= 0 && which < SIM_PHASE_COUNT) ? g_sim_phase_ms[which] : 0.0;
}
double ft8_sim_job_ms(int which)
{
    return which == 0 ? g_sim_first_batch : (which == 1 ? g_sim_last_total : 0.0);
}
#else
#define FT8_TRACE(...) ((void)0)
#endif

#define FT8_PI            3.14159265358979f
#define FT8_TWO_PI        6.28318530717959f
#define FT8_HOP_SAMP      (FT8_SYMBOL_SAMPLES / 2u) /* 640 @ 8 kHz (2x time OSR) */
#define FT8_FREQ_OSR      2u
#define FT8_TIME_OSR      2u
#define FT8_FFT_BINS      ((FT8_NFFT / 2u) + 1u)    /* 1281 complex bins */
#define FT8_MIN_F_IDX     (FT8_MIN_BIN * FT8_FREQ_OSR) /* 64 = 200 Hz */
#define FT8_HASH_CAP      64u
#define FT8_GF_HALF       240u                      /* 1.5 symbols * 160 */
#define FT8_SIN_LUT_BITS  10u
#define FT8_SIN_LUT_SIZE  (1u << FT8_SIN_LUT_BITS)
#define FT8_SIN_LUT_MASK  (FT8_SIN_LUT_SIZE - 1u)
#define FT8_SUB_SEG_SYMS  4
#define FT8_DEEP_BUDGET_MS 2100u
#define FT4_DEEP_BUDGET_MS 4500u
#define JS8_DEEP_BUDGET_MS 13500u
#define FT8_DEEP_PASSES    2u
#define FT4_DEEP_PASSES    2u
#define JS8_DEEP_PASSES    3u
#define FT8_DEEP_CANDS_P1  140
#define FT8_DEEP_CANDS_P2  80
#define FT8_EARLY_MIN_SAMP 96000u /* 12.0 s minimum PCM for early FT8 decode */
#define FT8_DEEP_SYNC_MIN  1.3f

enum {
    FT4_SPS = 384,
    FT4_WINDOW = 2 * FT4_SPS,
    FT4_NFFT = 1024,
    FT4_MIN_BIN = 10,
    FT4_NUM_BINS = 135,
    FT4_MAX_BLOCKS = 156,
};

_Static_assert(FT4_MAX_BLOCKS * FT4_NUM_BINS <= FT8_MAX_BLOCKS * FT8_NUM_BINS,
               "FT4 waterfall must fit in the FT8 buffers");
_Static_assert(FT4_NN <= FT8_MAX_TX_SYMBOLS, "FT4 tones must fit in the TX buffer");

struct ft8_hash_slot {
    uint32_t n22;
    char     call[14];
    uint8_t  used;
};

struct ft8_sub_item {
    ftx_message_t msg;
    float         f0_hz;
    int32_t       t0_samp;
};

struct ft8_dsp_ctx {
    const fsx_v3_ctx *k;
    fsx_v3_sem_t      state_sem;
    float    *spec_live;
    uint8_t  *wf_vis;
    uint32_t *wf_vis_head;

    /* RX plane buffers (exclusive to ft8-aud) */
    int16_t  *pcm_ring;
    uint8_t  *wf_mag_rx;
#if FT8_HAS_FT8 || FT8_HAS_JS8
    void     *fft_cfg_rx;
#endif
#if FT8_HAS_FT4
    void     *ft4_fft_cfg_rx;
#endif
    float    *fft_in_rx;
    float    *fft_out_rx;
    uint8_t   row_vis_rx[FT8_WF_VIS_BINS];

    /* Worker plane buffers (exclusive to ft8-dec while worker_busy == 1) */
    int16_t  *pcm_work;
    uint8_t  *wf_mag_work;
#if FT8_HAS_FT8 || FT8_HAS_JS8
    void     *fft_cfg_work;
#endif
#if FT8_HAS_FT4
    void     *ft4_fft_cfg_work;
#endif
    float    *fft_in_work;
    float    *fft_out_work;

    /* Shared read-only tables after init */
#if FT8_HAS_FT8 || FT8_HAS_JS8
    float    *hann_win;
    float     gfsk_pulse[FT8_GF_HALF + 1u];
#endif
#if FT8_HAS_FT4
    float     ft4_hann_win[FT4_NFFT];
    float     ft4_gfsk_pulse[FT8_GF_HALF + 1u];
#endif
    float    *sin_lut;

    /* RX slot state & lockless reset handshake */
    volatile uint32_t pcm_len;
    volatile uint32_t proc_blocks;
    volatile uint32_t rx_reset_req;
    volatile uint32_t rx_reset_ack;
    volatile uint8_t  rx_frozen;
    volatile uint8_t  rx_in_push;
    volatile uint8_t  slot_ready_flag;
    volatile uint32_t local_grid;
    volatile uint8_t  requested_mode;
    volatile uint8_t  rx_mode;

    /* Worker job state */
    uint32_t sealed_len;
    uint32_t work_num_blocks;
    uint32_t snap_blocks;
    uint32_t decode_grid;
    uint32_t deep_budget_ms;
    uint16_t start_elapsed_ms;
    uint8_t  prof_en;
    uint8_t  pending_parity;
    uint8_t  work_mode;
    uint8_t  work_deep;
    volatile uint8_t deep_pass_idx;
    uint32_t job_start_ms;
    uint16_t job_first_ms;
    volatile uint8_t perf_ready;
    struct ft8_perf_stats perf_buf;
    float    wf_noise_p2;
    struct ft8_deep_qso_ctx work_qso;
    struct ft8_deep *deep;
    float    deep_f[FT8_DEEP_MAX_CANDS];
    float    deep_x[FT8_DEEP_MAX_CANDS];
    float    deep_s[FT8_DEEP_MAX_CANDS];
    uint16_t deep_sub_hash[FT8_MAX_RESULTS * 2];
    struct ft8_sub_item sub_q[FT8_MAX_RESULTS];
    ftx_candidate_t     cands[FT8_CANDIDATES];
    uint16_t            seen_hashes[FT8_MAX_RESULTS];

    volatile uint8_t worker_busy;
    uint16_t         published_count;
    uint8_t          results_parity;
    uint8_t          slot_first_ingest;
    uint16_t         result_count;
    uint16_t         ingested_count;
    struct ft8_rx_row results[FT8_MAX_RESULTS];

    struct ft8_hash_slot hash_tab[FT8_HASH_CAP];
    uint8_t              hash_wr;
    ftx_callsign_hash_interface_t hash_if;

    uint8_t  tx_tones[FT8_MAX_TX_SYMBOLS];
    uint8_t  tx_mode;
    uint32_t tx_pos;
    float    tx_freq_hz;
    float    tx_phase;
};

static struct ft8_dsp_ctx *g_hash_ctx = NULL;

#if FT8_HAS_FTX
static float fast_exp_neg(float u)
{
    if (u <= 0.0f) return 1.0f;
    if (u >= 28.0f) return 0.0f;
    float r = 1.0f - u * (1.0f / 256.0f);
    for (int i = 0; i < 8; ++i)
        r *= r;
    return r;
}

static float fast_erff(float x)
{
    float ax = (x < 0.0f) ? -x : x;
    if (ax > 4.2f)
        return (x < 0.0f) ? -1.0f : 1.0f;
    float t = 1.0f / (1.0f + 0.3275911f * ax);
    float y = 1.0f - (((((1.061405429f * t - 1.453152027f) * t + 1.421413741f) * t - 0.284496736f) * t + 0.254829592f) * t)
                     * fast_exp_neg(ax * ax);
    return (x < 0.0f) ? -y : y;
}

static void init_gfsk_pulse(float half_pulse[FT8_GF_HALF + 1u], float bt)
{
    /* WSJT-X Gaussian frequency pulse over [0, 1.5] symbols, mirrored at 1.5:
     * c = pi * sqrt(2 / ln(2)) * bt = 5.33644626 * bt */
    const float c = 5.33644626f * bt;
    for (uint32_t i = 0u; i <= FT8_GF_HALF; ++i) {
        float t = ((float)i / (float)FT8_GF_HALF) * 1.5f;
        half_pulse[i] = 0.5f * (fast_erff(c * (t - 1.0f)) - fast_erff(c * (t - 2.0f)));
    }
    float area = 0.0f;
    for (uint32_t i = 0u; i < FT8_GF_HALF; ++i)
        area += half_pulse[i] + half_pulse[i + 1u];
    float scale = (float)FT8_GF_HALF / (1.5f * area);
    for (uint32_t i = 0u; i <= FT8_GF_HALF; ++i)
        half_pulse[i] *= scale;
}
#endif

#if FT8_HAS_FT8
static inline float gfsk_pulse_sym(const struct ft8_dsp_ctx *d, uint32_t offset_samp)
{
    if (offset_samp >= 3u * FT8_TX_SPS)
        return 0.0f;
    uint32_t mir = (offset_samp <= (3u * FT8_TX_SPS) / 2u)
                 ? offset_samp
                 : (3u * FT8_TX_SPS - offset_samp);
    uint32_t idx = mir >> 3;
    uint32_t frac = mir & 7u;
    if (idx >= FT8_GF_HALF)
        return d->gfsk_pulse[FT8_GF_HALF];
    float a = d->gfsk_pulse[idx];
    float b = d->gfsk_pulse[idx + 1u];
    return a + ((b - a) * (float)frac) * 0.125f;
}
#endif

static bool cb_lookup_hash(ftx_callsign_hash_type_t type, uint32_t hash, char *callsign)
{
    struct ft8_dsp_ctx *d = g_hash_ctx;
    if (!d || !callsign)
        return false;
    uint32_t mask = (type == FTX_CALLSIGN_HASH_22_BITS) ? 0x3FFFFFu :
                    (type == FTX_CALLSIGN_HASH_12_BITS) ? 0xFFFu : 0x3FFu;
    uint32_t shift = (type == FTX_CALLSIGN_HASH_22_BITS) ? 0u :
                     (type == FTX_CALLSIGN_HASH_12_BITS) ? 10u : 12u;
    int locked = 0;
    if (d->state_sem != 0u && d->k->rtos.sem_wait) {
        if (d->k->rtos.sem_wait(d->state_sem, 250u) != FSX_V3_OK)
            return false;
        locked = 1;
    }
    bool found = false;
    for (uint32_t i = 0u; i < FT8_HASH_CAP; ++i) {
        if (!d->hash_tab[i].used)
            continue;
        if (((d->hash_tab[i].n22 >> shift) & mask) == (hash & mask)) {
            ft8_rt_strlcpy(callsign, d->hash_tab[i].call, 12u);
            found = true;
            break;
        }
    }
    if (locked && d->k->rtos.sem_signal)
        (void)d->k->rtos.sem_signal(d->state_sem);
    return found;
}

static void cb_save_hash(const char *callsign, uint32_t n22)
{
    struct ft8_dsp_ctx *d = g_hash_ctx;
    if (!d || !callsign || !callsign[0])
        return;
    int locked = 0;
    if (d->state_sem != 0u && d->k->rtos.sem_wait) {
        if (d->k->rtos.sem_wait(d->state_sem, 250u) != FSX_V3_OK)
            return;
        locked = 1;
    }
    for (uint32_t i = 0u; i < FT8_HASH_CAP; ++i) {
        if (d->hash_tab[i].used && d->hash_tab[i].n22 == n22) {
            ft8_rt_strlcpy(d->hash_tab[i].call, callsign, 14u);
            goto unlock;
        }
    }
    struct ft8_hash_slot *slot = &d->hash_tab[d->hash_wr % FT8_HASH_CAP];
    slot->n22 = n22;
    ft8_rt_strlcpy(slot->call, callsign, 14u);
    slot->used = 1u;
    d->hash_wr++;
unlock:
    if (locked && d->k->rtos.sem_signal)
        (void)d->k->rtos.sem_signal(d->state_sem);
}

#if FT8_HAS_FT8 || FT8_HAS_JS8
static void compute_block_fft_core(struct ft8_dsp_ctx *d, const int16_t *pcm_src, uint32_t block_idx,
                                   void *fft_cfg, float *fft_in, float *fft_out, uint8_t *wf_mag_dst,
                                   int update_vis)
{
    const float inv_scale = 1.0f / (32768.0f * (float)(FT8_NFFT >> 1));

    for (uint32_t t_sub = 0u; t_sub < FT8_TIME_OSR; ++t_sub) {
        uint32_t start = (block_idx * FT8_TIME_OSR + t_sub) * FT8_HOP_SAMP;
        const int16_t *src = pcm_src + start;
        for (uint32_t n = 0u; n < FT8_NFFT; ++n)
            fft_in[n] = (float)src[n] * d->hann_win[n];
        ft8_dsp_fft_r2c_exec(fft_cfg, fft_in, fft_out);

        for (uint32_t f_sub = 0u; f_sub < FT8_FREQ_OSR; ++f_sub) {
            uint8_t *dst = wf_mag_dst +
                (((block_idx * FT8_TIME_OSR + t_sub) * FT8_FREQ_OSR + f_sub) * FT8_NUM_BINS);
            for (uint32_t k = 0u; k < FT8_NUM_BINS; ++k) {
                uint32_t b = FT8_MIN_F_IDX + 2u * k + f_sub;
                float re = fft_out[2u * b + 0u] * inv_scale;
                float im = fft_out[2u * b + 1u] * inv_scale;
                float p2 = re * re + im * im;
                float db = (p2 > 1e-12f) ? (10.0f * ft8_dsp_fast_log10f(p2)) : -120.0f;
                int v = (int)(2.0f * (db + 120.0f) + 0.5f);
                if (v < 0) v = 0;
                if (v > 255) v = 255;
                dst[k] = (uint8_t)v;

                if (update_vis && t_sub == 0u && f_sub == 0u) {
                    float vis_db = db + 110.0f;
                    if (vis_db < 0.0f) vis_db = 0.0f;
                    if (vis_db > 100.0f) vis_db = 100.0f;
                    if (d->spec_live)
                        d->spec_live[k] = d->spec_live[k] * 0.55f + vis_db * 0.45f;
                    if (k < FT8_WF_VIS_BINS) {
                        int pv = (int)(vis_db * 2.55f);
                        if (pv > 255) pv = 255;
                        d->row_vis_rx[k] = (uint8_t)pv;
                    }
                }
            }
        }
        if (update_vis && t_sub == 0u && d->wf_vis && d->wf_vis_head) {
            uint32_t h = __atomic_load_n(d->wf_vis_head, __ATOMIC_RELAXED) % FT8_WF_VIS_ROWS;
            ft8_rt_memcpy(d->wf_vis + h * FT8_WF_VIS_BINS, d->row_vis_rx, FT8_WF_VIS_BINS);
            __atomic_store_n(d->wf_vis_head, (h + 1u) % FT8_WF_VIS_ROWS, __ATOMIC_RELEASE);
        }
    }
}
#endif

#if FT8_HAS_FT4
static void compute_ft4_block(struct ft8_dsp_ctx *d, const int16_t *pcm, uint32_t block, int rx)
{
    void *cfg = rx ? d->ft4_fft_cfg_rx : d->ft4_fft_cfg_work;
    float *in = rx ? d->fft_in_rx : d->fft_in_work;
    float *out = rx ? d->fft_out_rx : d->fft_out_work;
    uint8_t *mag = rx ? d->wf_mag_rx : d->wf_mag_work;
    const float scale = 1.0f / (32768.0f * (FT4_NFFT / 2));
    for (unsigned t = 0; t < FT8_TIME_OSR; ++t) {
        const int16_t *src = pcm + block * FT4_SPS + t * (FT4_SPS / 2);
        /* Interpolate 768 samples to 1024 points so bins are spaced at exactly
           half a tone. The original 96 ms window defines the resolution. */
        for (unsigned n = 0; n < FT4_NFFT; ++n) {
            unsigned pos = n * 3u;
            unsigned i = pos / 4u;
            unsigned next = i + 1u < FT4_WINDOW ? i + 1u : i;
            in[n] = ((float)src[i] + ((float)src[next] - src[i]) * (0.25f * (float)(pos % 4u)))
                  * d->ft4_hann_win[n];
        }
        ft8_dsp_fft_r2c_exec(cfg, in, out);
        for (unsigned f = 0; f < FT8_FREQ_OSR; ++f) {
            uint8_t *row = mag + ((block * FT8_TIME_OSR + t) * FT8_FREQ_OSR + f) * FT4_NUM_BINS;
            for (unsigned k = 0; k < FT4_NUM_BINS; ++k) {
                unsigned b = (FT4_MIN_BIN + k) * FT8_FREQ_OSR + f;
                float re = out[2u * b] * scale, im = out[2u * b + 1u] * scale;
                float p2 = re * re + im * im;
                float db = p2 > 1e-12f ? 10.0f * ft8_dsp_fast_log10f(p2) : -120.0f;
                int v = (int)(2.0f * (db + 120.0f) + 0.5f);
                row[k] = (uint8_t)(v < 0 ? 0 : (v > 255 ? 255 : v));
            }
        }
        if (rx && t == 0 && block % 3u == 0u) {
            const uint8_t *row = mag + block * 4u * FT4_NUM_BINS;
            for (unsigned i = 0; i < FT8_NUM_BINS; ++i) {
                unsigned bin = (200u * 48u + i * 300u + 250u) / 500u;
                unsigned k = bin > 2u * FT4_MIN_BIN ? bin - 2u * FT4_MIN_BIN : 0u;
                if (k >= 2u * FT4_NUM_BINS)
                    k = 2u * FT4_NUM_BINS - 1u;
                float v = 0.5f * row[(k & 1u) * FT4_NUM_BINS + k / 2u] - 10.0f;
                if (v < 0.0f) v = 0.0f;
                if (v > 100.0f) v = 100.0f;
                if (d->spec_live)
                    d->spec_live[i] = d->spec_live[i] * 0.55f + v * 0.45f;
                if (i < FT8_WF_VIS_BINS)
                    d->row_vis_rx[i] = (uint8_t)(v * 2.55f);
            }
            if (d->wf_vis && d->wf_vis_head) {
                uint32_t h = __atomic_load_n(d->wf_vis_head, __ATOMIC_RELAXED) % FT8_WF_VIS_ROWS;
                ft8_rt_memcpy(d->wf_vis + h * FT8_WF_VIS_BINS, d->row_vis_rx, FT8_WF_VIS_BINS);
                __atomic_store_n(d->wf_vis_head, (h + 1u) % FT8_WF_VIS_ROWS, __ATOMIC_RELEASE);
            }
        }
    }
}
#endif

struct ft8_dsp_ctx *ft8_dsp_init(const fsx_v3_ctx *k,
                                 float *spec_live,
                                 uint8_t *wf_vis, uint32_t *wf_vis_head,
                                 fsx_v3_sem_t state_sem)
{
    if (!k)
        return NULL;
    g_hash_ctx = NULL;
#if FT8_HAS_JS8
    js8_dict_cache_reset();
#endif
    struct ft8_dsp_ctx *d = (struct ft8_dsp_ctx *)ft8_mem_alloc_fast(sizeof(*d), 16u);
    if (!d)
        return NULL;
    ft8_rt_memset(d, 0, sizeof(*d));

    d->k = k;
    d->state_sem = state_sem;
    d->spec_live = spec_live;
    d->wf_vis = wf_vis;
    d->wf_vis_head = wf_vis_head;
    d->hash_if.lookup_hash = cb_lookup_hash;
    d->hash_if.save_hash = cb_save_hash;
    d->rx_mode = (uint8_t)FT8_DEFAULT_MODE;
    d->requested_mode = (uint8_t)FT8_DEFAULT_MODE;

#if FT8_HAS_FT8 || FT8_HAS_JS8
    void *fft_buf_rx = NULL;
    void *fft_buf_work = NULL;
#endif
#if FT8_HAS_FT4
    void *ft4_rx = NULL;
    void *ft4_work = NULL;
#endif
    int own_work_fft = 0;

    /* Allocate large VRAM buffers first, hot RX FFT & small tables from fast zero-wait SRAM */
    d->pcm_ring    = (int16_t *)ft8_mem_alloc_bulk(FT8_PCM_CAP * sizeof(int16_t), 16u);
    d->pcm_work    = (int16_t *)ft8_mem_alloc_bulk(FT8_PCM_CAP * sizeof(int16_t), 16u);
    d->wf_mag_rx   = (uint8_t *)ft8_mem_alloc_bulk((size_t)FT8_MAX_BLOCKS * 4u * FT8_NUM_BINS, 16u);
    d->wf_mag_work = (uint8_t *)ft8_mem_alloc_bulk((size_t)FT8_MAX_BLOCKS * 4u * FT8_NUM_BINS, 16u);

    const uint32_t rx_nfft = (FT8_HAS_FT8 || FT8_HAS_JS8) ? FT8_NFFT : FT4_NFFT;
    const uint32_t rx_bins = (rx_nfft >> 1) + 1u;
    d->sin_lut    = (float *)ft8_mem_alloc_fast(FT8_SIN_LUT_SIZE * sizeof(float), 16u);
    d->fft_in_rx  = (float *)ft8_mem_alloc_fast(rx_nfft * sizeof(float), 16u);
    d->fft_out_rx = (float *)ft8_mem_alloc_fast(rx_bins * 2u * sizeof(float), 16u);

    if (!d->sin_lut || !d->pcm_ring || !d->pcm_work || !d->wf_mag_rx || !d->wf_mag_work ||
        !d->fft_in_rx || !d->fft_out_rx)
        goto fail;

    ft8_rt_memset(d->pcm_ring, 0, FT8_PCM_CAP * sizeof(int16_t));
    ft8_rt_memset(d->pcm_work, 0, FT8_PCM_CAP * sizeof(int16_t));
    ft8_rt_memset(d->wf_mag_rx, 0, (size_t)FT8_MAX_BLOCKS * 4u * FT8_NUM_BINS);
    ft8_rt_memset(d->wf_mag_work, 0, (size_t)FT8_MAX_BLOCKS * 4u * FT8_NUM_BINS);

#if FT8_HAS_FT8 || FT8_HAS_JS8
    size_t fft_bytes = 0u;
    ft8_dsp_fft_r2c_init(FT8_NFFT, NULL, &fft_bytes);
    fft_buf_rx   = ft8_mem_alloc_fast(fft_bytes, 16u);
    fft_buf_work = ft8_mem_alloc_fast(fft_bytes, 16u);
    d->hann_win  = (float *)ft8_mem_alloc_fast(FT8_NFFT * sizeof(float), 16u);
    if (!fft_buf_rx || !fft_buf_work || !d->hann_win)
        goto fail;
    d->fft_cfg_rx   = ft8_dsp_fft_r2c_init(FT8_NFFT, fft_buf_rx, &fft_bytes);
    d->fft_cfg_work = ft8_dsp_fft_r2c_init(FT8_NFFT, fft_buf_work, &fft_bytes);
    if (!d->fft_cfg_rx || !d->fft_cfg_work)
        goto fail;
    /* Periodic (DFT-even) Hann window: 2*pi*n / N */
    for (uint32_t n = 0u; n < FT8_NFFT; ++n) {
        float ang = FT8_TWO_PI * (float)n / (float)FT8_NFFT;
        d->hann_win[n] = 0.5f * (1.0f - ft8_dsp_fast_cosf(ang));
    }
#if FT8_HAS_FT8
    init_gfsk_pulse(d->gfsk_pulse, 2.0f);
#endif
#endif

#if FT8_HAS_FT4
    size_t ft4_fft_bytes = 0u;
    ft8_dsp_fft_r2c_init(FT4_NFFT, NULL, &ft4_fft_bytes);
    ft4_rx   = ft8_mem_alloc_fast(ft4_fft_bytes, 16u);
    ft4_work = ft8_mem_alloc_fast(ft4_fft_bytes, 16u);
    if (!ft4_rx || !ft4_work)
        goto fail;
    d->ft4_fft_cfg_rx   = ft8_dsp_fft_r2c_init(FT4_NFFT, ft4_rx, &ft4_fft_bytes);
    d->ft4_fft_cfg_work = ft8_dsp_fft_r2c_init(FT4_NFFT, ft4_work, &ft4_fft_bytes);
    if (!d->ft4_fft_cfg_rx || !d->ft4_fft_cfg_work)
        goto fail;
    for (unsigned n = 0; n < FT4_NFFT; ++n)
        d->ft4_hann_win[n] = 0.5f * (1.0f - ft8_dsp_fast_cosf(FT8_TWO_PI * (float)n / (float)FT4_NFFT));
    init_gfsk_pulse(d->ft4_gfsk_pulse, 1.0f);
#endif

    for (uint32_t i = 0u; i < FT8_SIN_LUT_SIZE; ++i) {
        float ang = FT8_TWO_PI * (float)i / (float)FT8_SIN_LUT_SIZE;
        d->sin_lut[i] = ft8_dsp_fast_sinf(ang);
    }

    d->deep = ft8_deep_create(d->sin_lut, FT8_SIN_LUT_SIZE);
    /* Deep FFT scratch (16384 floats) and work FFT buffers (5122 floats) are strictly
     * sequential on ft8_decode_task; sharing them saves 20 KiB of bulk VRAM. */
    float *deep_scr = ft8_deep_fft_scratch(d->deep);
    if (deep_scr) {
        d->fft_in_work  = deep_scr;
        d->fft_out_work = deep_scr + rx_nfft;
    } else {
        d->fft_in_work  = (float *)ft8_mem_alloc_bulk(rx_nfft * sizeof(float), 16u);
        d->fft_out_work = (float *)ft8_mem_alloc_bulk(rx_bins * 2u * sizeof(float), 16u);
        own_work_fft = 1;
        if (!d->fft_in_work || !d->fft_out_work)
            goto fail;
    }
    g_hash_ctx = d;
    return d;

fail:
    if (own_work_fft) {
        ft8_mem_free(d->fft_out_work);
        ft8_mem_free(d->fft_in_work);
    }
#if FT8_HAS_FT4
    ft8_mem_free(ft4_work);
    ft8_mem_free(ft4_rx);
#endif
#if FT8_HAS_FT8 || FT8_HAS_JS8
    ft8_mem_free(d->hann_win);
    ft8_mem_free(fft_buf_work);
    ft8_mem_free(fft_buf_rx);
#endif
    ft8_mem_free(d->fft_out_rx);
    ft8_mem_free(d->fft_in_rx);
    ft8_mem_free(d->sin_lut);
    ft8_mem_free(d->wf_mag_work);
    ft8_mem_free(d->wf_mag_rx);
    ft8_mem_free(d->pcm_work);
    ft8_mem_free(d->pcm_ring);
    ft8_mem_free(d);
    g_hash_ctx = NULL;
    return NULL;
}

void ft8_dsp_begin_slot(struct ft8_dsp_ctx *d, uint32_t locator, enum ft8_mode mode)
{
    if (!d || (unsigned)mode >= MODE_COUNT) return;
    __atomic_store_n(&d->local_grid, locator, __ATOMIC_RELEASE);
    __atomic_store_n(&d->requested_mode, (uint8_t)mode, __ATOMIC_RELEASE);
    __atomic_store_n(&d->slot_ready_flag, 0u, __ATOMIC_RELEASE);
    __atomic_add_fetch(&d->rx_reset_req, 1u, __ATOMIC_ACQ_REL);
}

size_t ft8_dsp_push_pcm(struct ft8_dsp_ctx *d, const int16_t *pcm, size_t count, int *new_block)
{
    if (new_block) *new_block = 0;
    if (!d || !pcm || !count)
        return 0u;

    __atomic_store_n(&d->rx_in_push, 1u, __ATOMIC_RELEASE);
    size_t take = 0u;

    uint32_t req = __atomic_load_n(&d->rx_reset_req, __ATOMIC_ACQUIRE);
    if (req != d->rx_reset_ack) {
        __atomic_store_n(&d->pcm_len, 0u, __ATOMIC_RELEASE);
        __atomic_store_n(&d->proc_blocks, 0u, __ATOMIC_RELEASE);
        __atomic_store_n(&d->rx_frozen, 0u, __ATOMIC_RELEASE);
        uint8_t rm = __atomic_load_n(&d->requested_mode, __ATOMIC_ACQUIRE);
        if (rm >= MODE_COUNT) rm = (uint8_t)FT8_DEFAULT_MODE;
        __atomic_store_n(&d->rx_mode, rm, __ATOMIC_RELEASE);
        __atomic_store_n(&d->slot_ready_flag, 0u, __ATOMIC_RELEASE);
        __atomic_store_n(&d->rx_reset_ack, req, __ATOMIC_RELEASE);
    }
    if (__atomic_load_n(&d->rx_frozen, __ATOMIC_ACQUIRE))
        goto out;

    uint8_t rmode = __atomic_load_n(&d->rx_mode, __ATOMIC_ACQUIRE);
    if (rmode >= MODE_COUNT)
        goto out;
    uint32_t len = d->pcm_len;
    const struct ft8_mode_spec *mode = &ft8_modes[rmode];
    unsigned cap = (rmode == MODE_FT4) ? mode->period_ms * 8u : FT8_PCM_CAP;
    size_t room = (len < cap) ? (cap - len) : 0u;
    take = (count < room) ? count : room;
    if (take > 0u) {
        ft8_rt_memcpy(d->pcm_ring + len, pcm, take * sizeof(int16_t));
        len += (uint32_t)take;
        __atomic_store_n(&d->pcm_len, len, __ATOMIC_RELEASE);
    }
    uint32_t blk = d->proc_blocks;
    unsigned symbol = mode->symbol_samples;
    unsigned max_blocks = (rmode == MODE_FT4) ? FT4_MAX_BLOCKS : FT8_MAX_BLOCKS;
    while (blk < max_blocks) {
        uint32_t need = blk * symbol + (5u * symbol) / 2u;
        if (len < need)
            break;
        if (rmode == MODE_FT4) {
#if FT8_HAS_FT4
            compute_ft4_block(d, d->pcm_ring, blk, 1);
#endif
        } else {
#if FT8_HAS_FT8 || FT8_HAS_JS8
            compute_block_fft_core(d, d->pcm_ring, blk,
                                   d->fft_cfg_rx, d->fft_in_rx, d->fft_out_rx, d->wf_mag_rx, 1);
#endif
        }
        blk++;
        __atomic_store_n(&d->proc_blocks, blk, __ATOMIC_RELEASE);
        if (new_block) *new_block = 1;
    }
    /* Signal slot ready at capture_ms, but allow FT8 to keep capturing up to 13.6s (positive DT)
     * until prepare_decode freezes the buffer or buffer reaches freeze limit. */
    uint32_t ready_samp = mode->capture_ms * 8u;
    uint32_t freeze_samp = (rmode == MODE_FT8) ? (13600u * 8u) : ready_samp;
    if (freeze_samp > cap) freeze_samp = cap;
    if (len >= ready_samp || blk >= max_blocks)
        __atomic_store_n(&d->slot_ready_flag, 1u, __ATOMIC_RELEASE);
    if (len >= freeze_samp || blk >= max_blocks)
        __atomic_store_n(&d->rx_frozen, 1u, __ATOMIC_RELEASE);

out:
    __atomic_store_n(&d->rx_in_push, 0u, __ATOMIC_RELEASE);
    return take;
}

static uint32_t calc_avail_blocks(uint32_t pcm_len, enum ft8_mode mode)
{
    unsigned symbol = ft8_modes[mode].symbol_samples;
    unsigned first = 5u * symbol / 2u;
    if (pcm_len < first)
        return 0u;
    unsigned max_blocks = mode == MODE_FT4 ? FT4_MAX_BLOCKS : FT8_MAX_BLOCKS;
    uint32_t b = 1u + (pcm_len - first) / symbol;
    return b > max_blocks ? max_blocks : b;
}

static void parse_decoded_fields(const struct ft8_dsp_ctx *d,
                                 const ftx_message_offsets_t *offs, struct ft8_rx_row *row)
{
    char tok[3][14];
    ft8_rt_memset(tok, 0, sizeof(tok));
    for (int i = 0; i < 3; ++i) {
        if (offs->offsets[i] < 0)
            break;
        int start = offs->offsets[i];
        /* Standard ir=1 grid ack is emitted as "R FN20": skip leading "R " so grid parses intact. */
        if (i == 2 && row->text[start] == 'R' && row->text[start + 1] == ' ')
            start += 2;
        int j = 0;
        while (row->text[start + j] && row->text[start + j] != ' ' && j < 13) {
            tok[i][j] = row->text[start + j];
            j++;
        }
        tok[i][j] = '\0';
    }
    row->is_cq = (ft8_rt_strcmp(tok[0], "CQ") == 0) ? 1u : 0u;
    if (offs->types[0] == FTX_FIELD_TOKEN_WITH_ARG && tok[0][0] == 'C' && tok[0][1] == 'Q')
        row->is_cq = 1u;
    row->is_rr_or_73 = (ft8_rt_strcmp(tok[2], "RR") == 0 ||
                        ft8_rt_strcmp(tok[2], "RRR") == 0 ||
                        ft8_rt_strcmp(tok[2], "RR73") == 0 ||
                        ft8_rt_strcmp(tok[2], "73") == 0) ? 1u : 0u;

    const char *rcp = NULL;
    const char *snd = NULL;
    const char *grd = NULL;
    int sender_off = -1;
    if (row->is_cq) {
        if (offs->types[1] == FTX_FIELD_TOKEN && tok[2][0]) {
            snd = tok[2];
            sender_off = offs->offsets[2];
        } else if (tok[1][0]) {
            snd = tok[1];
            sender_off = offs->offsets[1];
        }
        if (offs->types[2] == FTX_FIELD_GRID)
            grd = tok[2];
    } else if (offs->types[0] == FTX_FIELD_TOKEN &&
               (ft8_rt_strcmp(tok[0], "DE") == 0 || ft8_rt_strcmp(tok[0], "QRZ") == 0)) {
        if (tok[1][0]) {
            snd = tok[1];
            sender_off = offs->offsets[1];
        }
        if (offs->types[2] == FTX_FIELD_GRID)
            grd = tok[2];
    } else if (offs->types[0] == FTX_FIELD_CALL) {
        rcp = tok[0];
        if (offs->types[1] == FTX_FIELD_CALL) {
            snd = tok[1];
            sender_off = offs->offsets[1];
        }
        if (offs->types[2] == FTX_FIELD_GRID)
            grd = tok[2];
    }
    if (rcp && offs->offsets[0] >= 0)
        row->recipient = (uint8_t)(offs->offsets[0]);
    if (snd && sender_off >= 0)
        row->sender = (uint8_t)sender_off;
    row->grid[0] = '\0';
    row->distance_km = FT8_DISTANCE_UNKNOWN;
    if (grd && ft8_rt_strcmp(grd, "RR73") != 0) {
        uint32_t rg = ft8_loc_parse(grd);
        if (rg) {
            row->grid[0] = (char)((rg >> 24) & 0xFFu);
            row->grid[1] = (char)((rg >> 16) & 0xFFu);
            row->grid[2] = (char)((rg >> 8)  & 0xFFu);
            row->grid[3] = (char)(rg & 0xFFu);
            row->grid[4] = '\0';
            if (d->decode_grid)
                row->distance_km = ft8_loc_distance_km(d->decode_grid, rg);
        }
    }
}

#if FT8_HAS_FT8
static inline void lut_sincos(const struct ft8_dsp_ctx *d, float phi, float *s_out, float *c_out)
{
    uint32_t idx = (uint32_t)(phi * ((float)FT8_SIN_LUT_SIZE / FT8_TWO_PI) + 0.5f) & FT8_SIN_LUT_MASK;
    *s_out = d->sin_lut[idx];
    *c_out = d->sin_lut[(idx + (FT8_SIN_LUT_SIZE >> 2)) & FT8_SIN_LUT_MASK];
}

static float costas_corr_energy(const struct ft8_dsp_ctx *d, const uint8_t tones[FT8_TX_SYMBOLS],
                                float f0_hz, int32_t t0_samp)
{
    static const uint8_t costas_blk[3] = { 0u, 36u, 72u };
    float total = 0.0f;
    for (int m = 0; m < 3; ++m) {
        for (int k = 0; k < 7; ++k) {
            uint32_t sym = costas_blk[m] + (uint32_t)k;
            int32_t s_start = t0_samp + (int32_t)(sym * FT8_SYMBOL_SAMPLES);
            float f_hz = f0_hz + (float)tones[sym] * 6.25f;
            float w4 = 4.0f * FT8_TWO_PI * f_hz / (float)FT8_SAMPLE_RATE;
            float ci = 0.0f, sq = 0.0f;
            float cw = ft8_dsp_fast_cosf(w4);
            float sw = ft8_dsp_fast_sinf(w4);
            float c = 1.0f, s = 0.0f;
            for (uint32_t n = 0u; n < FT8_SYMBOL_SAMPLES; n += 4u) {
                int32_t idx = s_start + (int32_t)n;
                if (idx >= 0 && (uint32_t)idx < d->sealed_len) {
                    float x = (float)d->pcm_work[idx];
                    ci += x * c;
                    sq += x * s;
                }
                float nc = c * cw - s * sw;
                s = s * cw + c * sw;
                c = nc;
            }
            total += ci * ci + sq * sq;
        }
    }
    return total;
}

static inline float eval_gfsk_freq(const struct ft8_dsp_ctx *d, const uint8_t tones[FT8_TX_SYMBOLS],
                                   float base_f, int sym, uint32_t s)
{
    if (s < 320u) {
        int prev = (sym > 0) ? (sym - 1) : 0;
        float f_inst = base_f + (float)tones[sym] * 6.25f * gfsk_pulse_sym(d, FT8_SYMBOL_SAMPLES + s);
        f_inst += (float)tones[prev] * 6.25f * gfsk_pulse_sym(d, 2u * FT8_SYMBOL_SAMPLES + s);
        return f_inst;
    }
    if (s >= 960u) {
        int next = (sym + 1 < (int)FT8_TX_SYMBOLS) ? (sym + 1) : ((int)FT8_TX_SYMBOLS - 1);
        float f_inst = base_f + (float)tones[sym] * 6.25f * gfsk_pulse_sym(d, FT8_SYMBOL_SAMPLES + s);
        f_inst += (float)tones[next] * 6.25f * gfsk_pulse_sym(d, s);
        return f_inst;
    }
    return base_f + (float)tones[sym] * 6.25f;
}

static void subtract_candidate_from_work(struct ft8_dsp_ctx *d, const ftx_message_t *msg,
                                         float f0_nom, int32_t t0_nom)
{
    uint8_t tones[FT8_TX_SYMBOLS];
    ft8_encode(msg->payload, tones);
    /* Coarse-to-fine local refinement so residual |df| <= 0.25 Hz, |dt| <= 2.5 ms */
    float best_f = f0_nom;
    int32_t best_t = t0_nom;
    float best_e = costas_corr_energy(d, tones, best_f, best_t);

    static const float df_coarse[3] = { -1.5f, 0.0f, 1.5f };
    static const int32_t dt_coarse[3] = { -160, 0, 160 };
    for (int fi = 0; fi < 3; ++fi) {
        for (int ti = 0; ti < 3; ++ti) {
            if (fi == 1 && ti == 1) continue;
            float cf = f0_nom + df_coarse[fi];
            int32_t ct = t0_nom + dt_coarse[ti];
            float e = costas_corr_energy(d, tones, cf, ct);
            if (e > best_e) {
                best_e = e;
                best_f = cf;
                best_t = ct;
            }
        }
    }

    float f_mid = best_f;
    int32_t t_mid = best_t;
    static const float df_fine[3] = { -0.5f, 0.0f, 0.5f };
    static const int32_t dt_fine[3] = { -40, 0, 40 };
    for (int fi = 0; fi < 3; ++fi) {
        for (int ti = 0; ti < 3; ++ti) {
            if (fi == 1 && ti == 1) continue;
            float cf = f_mid + df_fine[fi];
            int32_t ct = t_mid + dt_fine[ti];
            float e = costas_corr_energy(d, tones, cf, ct);
            if (e > best_e) {
                best_e = e;
                best_f = cf;
                best_t = ct;
            }
        }
    }

    /* 4-symbol segmented coherent projection & subtraction (avoids global phase slip) */
    const float phase_per_hz = FT8_TWO_PI / (float)FT8_SAMPLE_RATE;
    float phi = 0.0f;

    for (int seg_start = 0; seg_start < (int)FT8_TX_SYMBOLS; seg_start += FT8_SUB_SEG_SYMS) {
        int seg_end = seg_start + FT8_SUB_SEG_SYMS;
        if (seg_end > (int)FT8_TX_SYMBOLS)
            seg_end = (int)FT8_TX_SYMBOLS;

        float phi_seg = phi;
        float sc = 0.0f, cc = 0.0f, sqq = 0.0f, xc = 0.0f, xs = 0.0f;

        for (int sym = seg_start; sym < seg_end; ++sym) {
            int32_t sym_base = best_t + sym * (int32_t)FT8_SYMBOL_SAMPLES;
            for (uint32_t s = 0u; s < FT8_SYMBOL_SAMPLES; ++s) {
                phi += eval_gfsk_freq(d, tones, best_f, sym, s) * phase_per_hz;
                if (phi >= FT8_TWO_PI) phi -= FT8_TWO_PI;
                int32_t idx = sym_base + (int32_t)s;
                if (idx >= 0 && (uint32_t)idx < d->sealed_len) {
                    float sv, c;
                    lut_sincos(d, phi, &sv, &c);
                    float x = (float)d->pcm_work[idx];
                    xc += x * c;
                    xs += x * sv;
                    cc += c * c;
                    sqq += sv * sv;
                    sc += c * sv;
                }
            }
        }

        float det = cc * sqq - sc * sc;
        if (det <= 1.0f)
            continue;
        float A = (xc * sqq - xs * sc) / det;
        float B = (xs * cc - xc * sc) / det;

        phi = phi_seg;
        for (int sym = seg_start; sym < seg_end; ++sym) {
            int32_t sym_base = best_t + sym * (int32_t)FT8_SYMBOL_SAMPLES;
            for (uint32_t s = 0u; s < FT8_SYMBOL_SAMPLES; ++s) {
                phi += eval_gfsk_freq(d, tones, best_f, sym, s) * phase_per_hz;
                if (phi >= FT8_TWO_PI) phi -= FT8_TWO_PI;
                int32_t idx = sym_base + (int32_t)s;
                if (idx >= 0 && (uint32_t)idx < d->sealed_len) {
                    float sv, c;
                    lut_sincos(d, phi, &sv, &c);
                    float sub = A * c + B * sv;
                    int32_t v = (int32_t)d->pcm_work[idx] - (int32_t)(sub + (sub >= 0.0f ? 0.5f : -0.5f));
                    if (v < -32768) v = -32768;
                    if (v > 32767) v = 32767;
                    d->pcm_work[idx] = (int16_t)v;
                }
            }
        }
    }
}
#endif

static void init_wf_struct(struct ft8_dsp_ctx *d, ftx_waterfall_t *wf)
{
    int ft4 = d->work_mode == MODE_FT4;
    wf->protocol     = ft4 ? FTX_PROTOCOL_FT4 : FTX_PROTOCOL_FT8;
    wf->max_blocks   = ft4 ? FT4_MAX_BLOCKS : FT8_MAX_BLOCKS;
    wf->num_blocks   = (int)d->work_num_blocks;
    wf->num_bins     = ft4 ? FT4_NUM_BINS : FT8_NUM_BINS;
    wf->time_osr     = (int)FT8_TIME_OSR;
    wf->freq_osr     = (int)FT8_FREQ_OSR;
    wf->block_stride = (int)(FT8_TIME_OSR * FT8_FREQ_OSR) * wf->num_bins;
    wf->mag          = d->wf_mag_work;
}

int ft8_dsp_slot_ready(const struct ft8_dsp_ctx *d)
{
    return d && __atomic_load_n(&d->rx_reset_req, __ATOMIC_ACQUIRE) ==
                __atomic_load_n(&d->rx_reset_ack, __ATOMIC_ACQUIRE) &&
                __atomic_load_n(&d->slot_ready_flag, __ATOMIC_ACQUIRE);
}

int ft8_dsp_prepare_decode(struct ft8_dsp_ctx *d, uint8_t parity, uint8_t deep,
                           uint32_t budget_ms, uint16_t start_elapsed_ms,
                           uint8_t prof_enable, const struct ft8_deep_qso_ctx *qso)
{
    if (!d)
        return -1;
    __atomic_store_n(&d->slot_ready_flag, 0u, __ATOMIC_RELEASE);
    if (__atomic_load_n(&d->worker_busy, __ATOMIC_ACQUIRE))
        return -1;

    uint8_t rmode = __atomic_load_n(&d->rx_mode, __ATOMIC_ACQUIRE);
    if (rmode >= MODE_COUNT)
        return -1;
    enum ft8_mode mode = (enum ft8_mode)rmode;
    const struct ft8_mode_spec *spec = &ft8_modes[mode];
    uint32_t snap_len = ft8_dsp_samples(d);
    uint32_t min_len = (mode == MODE_FT8) ? FT8_EARLY_MIN_SAMP
                                          : (unsigned)spec->symbols * spec->symbol_samples;
    if (snap_len < min_len)
        return -1;

    /* Freeze RX ingestion atomically and wait for any in-flight push_pcm to finish before swapping. */
    __atomic_store_n(&d->rx_frozen, 1u, __ATOMIC_RELEASE);
    for (unsigned wait_i = 0u; wait_i < 20u && __atomic_load_n(&d->rx_in_push, __ATOMIC_ACQUIRE); ++wait_i) {
        if (d->k && d->k->time.delay_ticks)
            d->k->time.delay_ticks(1);
    }
    snap_len = ft8_dsp_samples(d);
    if (snap_len < min_len) {
        __atomic_store_n(&d->rx_frozen, 0u, __ATOMIC_RELEASE);
        return -1;
    }
    if (snap_len > FT8_PCM_CAP)
        snap_len = FT8_PCM_CAP;

    uint32_t total_blocks = calc_avail_blocks(snap_len, mode);
    uint32_t snap_blocks = __atomic_load_n(&d->proc_blocks, __ATOMIC_ACQUIRE);
    if (snap_blocks > total_blocks)
        snap_blocks = total_blocks;

    /* Zero-copy ping-pong swap between RX and worker planes (saves 407 KiB VRAM memcpy). */
    int16_t *tmp_pcm = d->pcm_work;
    d->pcm_work = d->pcm_ring;
    d->pcm_ring = tmp_pcm;
    uint8_t *tmp_wf = d->wf_mag_work;
    d->wf_mag_work = d->wf_mag_rx;
    d->wf_mag_rx = tmp_wf;
    __atomic_store_n(&d->pcm_len, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&d->proc_blocks, 0u, __ATOMIC_RELEASE);

    if (mode == MODE_FT8 && snap_len < FT8_PCM_CAP) {
        ft8_rt_memset(d->pcm_work + snap_len, 0, (FT8_PCM_CAP - snap_len) * sizeof(int16_t));
        d->sealed_len = FT8_PCM_CAP;
    } else {
        d->sealed_len = snap_len;
    }

    d->work_mode = (uint8_t)mode;
    d->work_deep = deep && d->deep;
    uint32_t def_b = (mode == MODE_FT4) ? FT4_DEEP_BUDGET_MS :
                     (mode == MODE_JS8) ? JS8_DEEP_BUDGET_MS : FT8_DEEP_BUDGET_MS;
    d->deep_budget_ms = budget_ms ? budget_ms : def_b;
    d->start_elapsed_ms = start_elapsed_ms;
    d->prof_en = prof_enable ? 1u : 0u;
    if (qso)
        d->work_qso = *qso;
    else
        ft8_rt_memset(&d->work_qso, 0, sizeof(d->work_qso));
    if (d->work_deep) {
        ft8_deep_set_mode(d->deep, mode);
        ft8_deep_set_qso(d->deep, mode == MODE_JS8 ? NULL : &d->work_qso);
    }
    d->work_num_blocks = total_blocks;
    d->snap_blocks = snap_blocks;
    d->pending_parity = parity;
    d->results_parity = parity;
    d->decode_grid = __atomic_load_n(&d->local_grid, __ATOMIC_ACQUIRE);
    d->result_count = 0u;
    d->ingested_count = 0u;
    d->slot_first_ingest = 1u;
    __atomic_store_n(&d->perf_ready, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&d->deep_pass_idx, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&d->published_count, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&d->worker_busy, 1u, __ATOMIC_RELEASE);
    return 0;
}

static float g_wf_pwr_lut[256];
static uint8_t g_wf_pwr_ready = 0u;

static void ensure_wf_pwr_lut(void)
{
    if (g_wf_pwr_ready)
        return;
    /* Relative linear power table: 10^(0.05 * (v - 120)), unity at v=120 (-60 dBFS). */
    float v = 1.0e-6f;
    for (unsigned i = 0u; i < 256u; ++i) {
        g_wf_pwr_lut[i] = v;
        v *= 1.122018454f; /* 10^(0.05) = +0.5 dB per LSB */
    }
    g_wf_pwr_ready = 1u;
}

static void compute_wf_noise_floor(struct ft8_dsp_ctx *d)
{
    ensure_wf_pwr_lut();
    d->wf_noise_p2 = 0.0f;
    if (!d->wf_mag_work || !d->fft_in_work || d->work_num_blocks == 0u)
        return;
    unsigned num_bins = (d->work_mode == MODE_FT4) ? FT4_NUM_BINS : FT8_NUM_BINS;
    unsigned nblk = d->work_num_blocks;
    float *avg = d->fft_in_work;
    const float inv_n = 1.0f / (float)nblk;
    for (unsigned k = 0u; k < num_bins; ++k)
        avg[k] = 0.0f;
    for (unsigned b = 0u; b < nblk; ++b) {
        const uint8_t *row = d->wf_mag_work + (size_t)b * 4u * num_bins;
        for (unsigned k = 0u; k < num_bins; ++k)
            avg[k] += g_wf_pwr_lut[row[k]];
    }
    for (unsigned k = 0u; k < num_bins; ++k)
        avg[k] *= inv_n;
    /* Shell sort to obtain 30th-percentile passband noise floor (immune to >60% occupancy). */
    for (unsigned gap = num_bins / 2u; gap; gap >>= 1u) {
        for (unsigned i = gap; i < num_bins; ++i) {
            float x = avg[i];
            unsigned j = i;
            while (j >= gap && avg[j - gap] > x) {
                avg[j] = avg[j - gap];
                j -= gap;
            }
            avg[j] = x;
        }
    }
    d->wf_noise_p2 = avg[(num_bins * 30u) / 100u];
}

static int estimate_wf_snr_db(const struct ft8_dsp_ctx *d, const uint8_t *tones, unsigned num_syms,
                              float f0_hz, int32_t t0_samp, int fallback_snr)
{
    if (!d || !d->wf_mag_work || !tones || !num_syms || d->wf_noise_p2 <= 0.0f)
        return fallback_snr;
    ensure_wf_pwr_lut();
    const int is_ft4 = (d->work_mode == MODE_FT4);
    const unsigned num_bins = is_ft4 ? FT4_NUM_BINS : FT8_NUM_BINS;
    const int first_bin = is_ft4 ? FT4_MIN_BIN : FT8_MIN_BIN;
    const int sps = (int)ft8_modes[d->work_mode].symbol_samples;
    const int half_sps = sps / 2;
    const float half_bin_hz = 0.5f * ((float)FT8_SAMPLE_RATE / (float)sps);

    int f0_idx = (int)(f0_hz / half_bin_hz + 0.5f) - first_bin * 2;
    int q_t = (t0_samp >= 0) ? ((t0_samp + half_sps / 2) / half_sps)
                             : -(((-t0_samp) + half_sps / 2) / half_sps);
    const int max_steps = (int)(d->work_num_blocks * 2u);
    const int max_fi = (int)(num_bins * 2u);

    /* Evaluate both q_t-1 (true start_sample from ft8_deep) and q_t (waterfall step from
     * ft8_lib quick pass) and pick the window alignment centered on the symbol energy. */
    float best_avg = 0.0f;
    unsigned best_used = 0u;
    for (int d_st = -1; d_st <= 0; ++d_st) {
        int st0 = q_t + d_st;
        float p_sum = 0.0f;
        unsigned used = 0u;
        for (unsigned sym = 0u; sym < num_syms; ++sym) {
            int st = st0 + 2 * (int)sym;
            int fi = f0_idx + 2 * (int)(tones[sym] & 7u);
            if (st < 0 || st >= max_steps || fi < 0 || fi >= max_fi)
                continue;
            const uint8_t *row = d->wf_mag_work + ((size_t)st * 2u + (size_t)(fi & 1)) * num_bins;
            p_sum += g_wf_pwr_lut[row[fi >> 1]];
            ++used;
        }
        if (used >= 16u) {
            float avg = p_sum / (float)used;
            if (avg > best_avg) {
                best_avg = avg;
                best_used = used;
            }
        }
    }
    if (best_used < 16u)
        return fallback_snr;

    float ratio = best_avg / d->wf_noise_p2 - 1.0f;
    if (ratio < 0.05f)
        ratio = 0.05f;
    /* Convert centered 2-symbol Hann FFT bin power (ENBW=7.00 Hz for 1-symbol tone in FT8,
     * 23.33 Hz in FT4) + 30th-percentile floor bias to WSJT-X 2500 Hz reference SNR. */
    float bw_off = is_ft4 ? -20.8f : -26.0f;
    float snr_f = 10.0f * ft8_dsp_fast_log10f(ratio) + bw_off;
    int snr = (int)(snr_f >= 0.0f ? (snr_f + 0.5f) : (snr_f - 0.5f));
    if (snr < -24) snr = -24;
    if (snr > 40) snr = 40;
    return snr;
}

static int add_result_decoded(struct ft8_dsp_ctx *d, const char *text,
                              const ftx_message_offsets_t *offs, int is_js8,
                              uint16_t hash, float f0_hz, int32_t t0_samp, int snr_db)
{
    if (!text || !text[0])
        return 0;
    for (uint16_t i = 0; i < d->result_count; ++i)
        if (d->seen_hashes[i] == hash)
            return 0;

    d->seen_hashes[d->result_count] = hash;
    struct ft8_rx_row *row = &d->results[d->result_count++];
    ft8_rt_memset(row, 0, sizeof(*row));
    ft8_rt_strlcpy(row->text, text, sizeof(row->text));
    row->frequency_hz = (uint16_t)(f0_hz + 0.5f);
    if (snr_db < -24) snr_db = -24;
    if (snr_db > 40) snr_db = 40;
    row->snr_db = (int8_t)snr_db;
    int dt_ms = t0_samp / 8 - ft8_modes[d->work_mode].signal_ms;
    row->offset_ms = (int16_t)dt_ms;
    row->dt_ms = (int16_t)dt_ms;
    row->slot_parity = d->pending_parity;
    if (is_js8 || !offs)
        row->distance_km = FT8_DISTANCE_UNKNOWN;
    else
        parse_decoded_fields(d, offs, row);
    return 1;
}

static int add_result(struct ft8_dsp_ctx *d, const ftx_message_t *msg,
                      const uint8_t *js8_payload, uint16_t hash, float f0_hz,
                      int32_t t0_samp, int snr_db)
{
    for (uint16_t i = 0; i < d->result_count; ++i)
        if (d->seen_hashes[i] == hash)
            return 0;

    ftx_message_offsets_t offs;
    char text[FT8_MESSAGE_CHARS] = {0};
    if (js8_payload) {
#if FT8_HAS_JS8
        if (js8_unpack_frame(js8_payload, d->k, text, sizeof(text)) == JS8_UNPACK_FAIL)
            return 0;
#else
        return 0;
#endif
    } else {
#if FT8_HAS_FTX
        if (ftx_message_decode(msg, &d->hash_if, text, &offs) != FTX_MESSAGE_RC_OK || !text[0])
            return 0;
#else
        (void)msg;
        (void)offs;
        return 0;
#endif
    }
    return add_result_decoded(d, text, js8_payload ? NULL : &offs, js8_payload != NULL,
                              hash, f0_hz, t0_samp, snr_db);
}

static uint32_t safe_elapsed_ms(uint32_t now, uint32_t start)
{
    int32_t dt = (int32_t)(now - start);
    return (dt > 0 && dt < 60000) ? (uint32_t)dt : 0u;
}

static uint16_t clamp_u16(uint32_t v)
{
    return (v > 65535u) ? 65535u : (uint16_t)v;
}

static void publish_results(struct ft8_dsp_ctx *d)
{
    if (d->result_count > 0u && d->job_first_ms == 0xFFFFu) {
        uint32_t dt = safe_elapsed_ms(ft8_app_now_ms(), d->job_start_ms);
        d->job_first_ms = (dt > 65534u) ? 65534u : (uint16_t)dt;
    }
#ifdef FT8_SIM_TEST
    if (d->result_count > 0u && g_sim_first_batch < 0.0)
        g_sim_first_batch = ft8_sim_wall_ms() - g_sim_job_start;
#endif
    __atomic_store_n(&d->published_count, d->result_count, __ATOMIC_RELEASE);
}

static int deep_budget_remaining(const struct ft8_dsp_ctx *d, uint32_t deadline,
                                 const volatile int *stop_req)
{
    (void)d;
    return (!stop_req || !__atomic_load_n(stop_req, __ATOMIC_ACQUIRE)) &&
           (int32_t)(deadline - ft8_app_now_ms()) > 0;
}

/* Record one deep-decoded station: verify unpack, optionally subtract from pcm_work, remember for a7,
   and stream immediately to the UI column if not already displayed. Returns 1 if accepted. */
static int accept_deep_result(struct ft8_dsp_ctx *d, const struct ft8_deep_result *decoded,
                              unsigned *total_subs, unsigned *exec_subs, int do_sub)
{
    uint16_t hash = decoded->message.hash;
    for (unsigned j = 0; j < *total_subs; ++j)
        if (d->deep_sub_hash[j] == hash)
            return 0;
    if (*total_subs >= FT8_MAX_RESULTS * 2u)
        return 0;

    /* Only real messages are subtracted: CRC-valid bit patterns that do not unpack are noise. */
    char text[FT8_MESSAGE_CHARS];
    uint8_t tones[FT8_MAX_TX_SYMBOLS];
    unsigned num_syms = ft8_modes[d->work_mode].symbols;
    ftx_message_offsets_t offs;
    const ftx_message_offsets_t *offs_ptr = NULL;
    int is_js8 = 0;
    int allow_sub = do_sub;

    if (d->work_mode == MODE_JS8) {
#if FT8_HAS_JS8
        int urc = js8_unpack_frame(decoded->js8_bytes, d->k, text, sizeof(text));
        if (urc == JS8_UNPACK_FAIL || !text[0])
            return 0;
        /* Never subtract unverified frames whose dictionary page was unavailable. */
        if (urc != JS8_UNPACK_OK)
            allow_sub = 0;
        js8_encode_frame_bytes(decoded->js8_bytes, tones);
        is_js8 = 1;
#else
        return 0;
#endif
    } else {
#if FT8_HAS_FTX
        if (ftx_message_decode(&decoded->message, &d->hash_if, text, &offs) != FTX_MESSAGE_RC_OK || !text[0])
            return 0;
        offs_ptr = &offs;
#if FT8_HAS_FT4
        if (d->work_mode == MODE_FT4)
            ft4_encode(decoded->message.payload, tones);
        else
#endif
#if FT8_HAS_FT8
            ft8_encode(decoded->message.payload, tones);
#else
            return 0;
#endif
#else
        (void)offs;
        return 0;
#endif
    }

    d->deep_sub_hash[(*total_subs)++] = hash;
    int snr_db = estimate_wf_snr_db(d, tones, num_syms, decoded->frequency_hz,
                                    decoded->start_sample, decoded->snr_db);
    int sub_min_snr = (d->work_mode == MODE_FT4) ? -14 : -16;
    if (allow_sub && snr_db >= sub_min_snr) {
        ft8_deep_subtract(d->deep, d->pcm_work, d->sealed_len, tones, decoded->frequency_hz,
                          (float)decoded->start_sample / (float)FT8_SAMPLE_RATE);
        if (exec_subs)
            ++(*exec_subs);
    }
    if (d->work_mode != MODE_JS8)
        ft8_deep_a7_record(d->deep, d->pending_parity, decoded->frequency_hz, decoded->start_sample, text);

    if (d->result_count < FT8_MAX_RESULTS &&
        add_result_decoded(d, text, offs_ptr, is_js8, hash, decoded->frequency_hz,
                           decoded->start_sample, snr_db))
        publish_results(d);
    return 1;
}

/* Deep scan of one pass: channelizer is built ONCE at pass start, then every decoded signal
   is subtracted from pcm_work in place (next pass refreshes the channelizer & waterfall).
   Returns the number of signals subtracted in this pass (or accepted when !do_sub). */
static unsigned deep_scan(struct ft8_dsp_ctx *d, uint32_t deadline, const volatile int *stop_req,
                          unsigned pass_no, unsigned *total_subs, unsigned *exec_subs, int do_sub,
                          uint16_t *out_cands, uint8_t *out_cut)
{
    /* Tuned candidate limits across all three modes (v2.1 FT8-verified fast deep recipe) */
    int lim;
    if (pass_no == 0u)
        lim = FT8_DEEP_CANDS_P1;
    else if (pass_no == 1u)
        lim = FT8_DEEP_CANDS_P2;
    else
        lim = 60;
    ft8_deep_set_cand_limit(d->deep, lim);
    /* Run candidate search BEFORE ft8_deep_begin so ft8_deep_candidates can mirror
     * uncached wf_mag_work into cacheable d->spec before channelizer overwrites it. */
    ft8_deep_invalidate_spec(d->deep);
    int num_cands = ft8_deep_candidates(d->deep, d->wf_mag_work, d->work_num_blocks * FT8_TIME_OSR,
                                        FT8_DEEP_SYNC_MIN, d->deep_f, d->deep_x, d->deep_s);
    if (out_cands)
        *out_cands = (num_cands > 0) ? (uint16_t)num_cands : 0u;
    ft8_deep_begin(d->deep, d->pcm_work, d->sealed_len);
    FT8_TRACE("pass%u deep(m=%u): cands=%d", pass_no, (unsigned)d->work_mode, num_cands);
    unsigned pass_subs = 0u;
    float pass_f[FT8_MAX_RESULTS];
    int32_t pass_t[FT8_MAX_RESULTS];
    unsigned pass_seen = 0u;
    const float dup_df = (d->work_mode == MODE_FT4) ? 11.5f : 3.5f;
    const int32_t dup_dt = (int32_t)ft8_modes[d->work_mode].symbol_samples;
    for (int i = 0; i < num_cands && d->result_count < FT8_MAX_RESULTS; ++i) {
        if (!deep_budget_remaining(d, deadline, stop_req)) {
            if (out_cut && (!stop_req || !__atomic_load_n(stop_req, __ATOMIC_ACQUIRE)))
                *out_cut = 1u;
            break;
        }
        /* ft8-dec runs at lowest priority (P8), so P4 audio and P6 UI preempt automatically.
         * Avoid rtos.yield() (NORTi dly_tsk(1) = 10 ms forced sleep per call). */

        /* Skip sidelobes of a station already decoded & subtracted in this pass. */
        int near_dup = 0;
        int32_t cand_t = (int32_t)((d->deep_x[i] + 0.5f) * (float)FT8_SAMPLE_RATE);
        for (unsigned k = 0; k < pass_seen && !near_dup; ++k) {
            float df = d->deep_f[i] - pass_f[k];
            int32_t dt = cand_t - pass_t[k];
            if (df >= -dup_df && df <= dup_df && dt >= -dup_dt && dt <= dup_dt)
                near_dup = 1;
        }
        if (near_dup)
            continue;

        struct ft8_deep_result decoded;
        if (!ft8_deep_decode(d->deep, d->deep_f[i], d->deep_x[i], &decoded))
            continue;
        FT8_TRACE("deep pass%u cand%d f=%.1f xdt=%+.2f sync=%.2f -> %.1f Hz dt=%d hits=%u snr=%d ap=%u",
                  pass_no, i, d->deep_f[i], d->deep_x[i], d->deep_s[i], decoded.frequency_hz,
                  decoded.start_sample / 8 - ft8_modes[d->work_mode].signal_ms,
                  decoded.hits, decoded.snr_db, decoded.ap_type);

        if (accept_deep_result(d, &decoded, total_subs, exec_subs, do_sub)) {
            if (pass_seen < FT8_MAX_RESULTS) {
                pass_f[pass_seen] = decoded.frequency_hz;
                pass_t[pass_seen] = decoded.start_sample;
                ++pass_seen;
            }
            ++pass_subs;
        }
    }
    return pass_subs;
}

static void run_quick_pass(struct ft8_dsp_ctx *d, const ftx_waterfall_t *wf,
                           const struct ft8_mode_spec *mode, float tone_spacing, int first_bin,
                           int queue_subs, unsigned *sub_count, uint32_t deadline,
                           const volatile int *stop_req, uint8_t *out_cut)
{
    int num_cands = 0;
#if FT8_HAS_JS8
    if (d->work_mode == MODE_JS8)
        num_cands = js8_find_candidates(wf, FT8_CANDIDATES, d->cands);
    else
#endif
#if FT8_HAS_FTX
        num_cands = ftx_find_candidates(wf, FT8_CANDIDATES, d->cands, 10);
#else
        (void)wf;
#endif
    if (num_cands <= 0)
        return;

    for (int ci = 0; ci < num_cands && d->result_count < FT8_MAX_RESULTS; ++ci) {
        if (!deep_budget_remaining(d, deadline, stop_req)) {
            if (out_cut && (!stop_req || !__atomic_load_n(stop_req, __ATOMIC_ACQUIRE)))
                *out_cut = 1u;
            return;
        }

        const ftx_candidate_t *cand = &d->cands[ci];
        float f0_hz = (first_bin + cand->freq_offset + 0.5f * cand->freq_sub) * tone_spacing;
        if (f0_hz < 200.0f || f0_hz > 2950.0f)
            continue;

        ftx_message_t msg;
        ft8_rt_memset(&msg, 0, sizeof(msg));
#if FT8_HAS_JS8
        uint8_t js8_payload[11];
#endif
        const uint8_t *js8 = NULL;
        uint16_t hash = 0u;
        if (d->work_mode == MODE_JS8) {
#if FT8_HAS_JS8
            if (!js8_decode_candidate(wf, cand, js8_payload, &hash))
                continue;
            js8 = js8_payload;
#else
            continue;
#endif
        } else {
#if FT8_HAS_FTX
            ftx_decode_status_t status = {0};
            ftx_message_init(&msg);
            if (!ftx_decode_candidate(wf, cand, 20, &msg, &status))
                continue;
            hash = msg.hash;
#else
            continue;
#endif
        }

        int32_t t0_samp = ((int32_t)cand->time_offset * 2 + cand->time_sub) *
                          (mode->symbol_samples / 2);
        int snr_db = cand->score / 2 - 26;
        uint8_t tones[FT8_MAX_TX_SYMBOLS];
        if (d->work_mode == MODE_JS8) {
#if FT8_HAS_JS8
            js8_encode_frame_bytes(js8_payload, tones);
#endif
        } else {
#if FT8_HAS_FT4
            if (d->work_mode == MODE_FT4)
                ft4_encode(msg.payload, tones);
            else
#endif
#if FT8_HAS_FT8
                ft8_encode(msg.payload, tones);
#else
                (void)0;
#endif
        }
        snr_db = estimate_wf_snr_db(d, tones, mode->symbols, f0_hz, t0_samp, snr_db);
        if (add_result(d, &msg, js8, hash, f0_hz, t0_samp, snr_db)) {
            publish_results(d);
            if (queue_subs && sub_count && *sub_count < FT8_MAX_RESULTS) {
                struct ft8_sub_item *si = &d->sub_q[(*sub_count)++];
                si->msg = msg;
                si->f0_hz = f0_hz;
                si->t0_samp = t0_samp;
            }
        }
    }
}

void ft8_dsp_run_decode(struct ft8_dsp_ctx *d, const volatile int *stop_req)
{
    if (!d)
        return;
    if (d->deep) {
        ft8_deep_set_abort_flag(d->deep, stop_req);
        ft8_deep_prof_begin(d->deep, d->prof_en);
    }

    uint32_t t_job0 = ft8_app_now_ms();
    d->job_start_ms = t_job0;
    d->job_first_ms = 0xFFFFu;
    struct ft8_perf_stats *pf = &d->perf_buf;
    ft8_rt_memset(pf, 0, sizeof(*pf));
    pf->mode = d->work_mode;
    pf->parity = d->pending_parity;
    pf->deep = d->work_deep;
    pf->start_elapsed_ms = d->start_elapsed_ms;
    pf->budget_ms = clamp_u16(d->deep_budget_ms);

#ifdef FT8_SIM_TEST
    for (unsigned i = 0; i < SIM_PHASE_COUNT; ++i)
        g_sim_phase_ms[i] = 0.0;
    g_sim_first_batch = -1.0;
    double mark = ft8_sim_wall_ms();
    g_sim_job_start = mark;
#define SIM_MARK(acc) (mark = sim_mark(acc, mark))
#else
#define SIM_MARK(acc) ((void)0)
#endif

    /* Finish any trailing RX FFT blocks not yet computed */
    for (uint32_t blk = d->snap_blocks; blk < d->work_num_blocks; ++blk) {
        if (stop_req && __atomic_load_n(stop_req, __ATOMIC_ACQUIRE))
            goto done;
        if (d->work_mode == MODE_FT4) {
#if FT8_HAS_FT4
            compute_ft4_block(d, d->pcm_work, blk, 0);
#endif
        } else {
#if FT8_HAS_FT8 || FT8_HAS_JS8
            compute_block_fft_core(d, d->pcm_work, blk,
                                   d->fft_cfg_work, d->fft_in_work, d->fft_out_work, d->wf_mag_work, 0);
#endif
        }
    }
    SIM_MARK(&g_sim_phase_ms[SIM_PHASE_FFT]);

    compute_wf_noise_floor(d);

    ftx_waterfall_t wf;
    init_wf_struct(d, &wf);
    const struct ft8_mode_spec *mode = &ft8_modes[d->work_mode];
    float tone_spacing = (float)FT8_SAMPLE_RATE / mode->symbol_samples;
    int first_bin = d->work_mode == MODE_FT4 ? FT4_MIN_BIN : FT8_MIN_BIN;

    uint32_t def_budget = (d->work_mode == MODE_FT4) ? FT4_DEEP_BUDGET_MS :
                          (d->work_mode == MODE_JS8) ? JS8_DEEP_BUDGET_MS : FT8_DEEP_BUDGET_MS;
    uint32_t budget = d->deep_budget_ms ? d->deep_budget_ms : def_budget;
    uint32_t deadline = t_job0 + budget;

    if (!d->work_deep) {
        /* Quick FT8 (2 passes), FT4, or JS8: stream each decoded station immediately,
         * bounded by the same slot budget deadline as Deep mode. */
        unsigned max_passes = (d->work_mode == MODE_FT8) ? 2u : 1u;
        uint32_t t_q0 = ft8_app_now_ms();
        for (unsigned pass = 0; pass < max_passes; ++pass) {
            if (!deep_budget_remaining(d, deadline, stop_req) ||
                d->result_count >= FT8_MAX_RESULTS) {
                if (!stop_req || !__atomic_load_n(stop_req, __ATOMIC_ACQUIRE))
                    if (d->result_count < FT8_MAX_RESULTS)
                        pf->budget_hit = 1u;
                break;
            }

            unsigned sub_count = 0u;
            int want_sub = (d->work_mode == MODE_FT8 && pass + 1u < max_passes);
            run_quick_pass(d, &wf, mode, tone_spacing, first_bin, want_sub, &sub_count,
                           deadline, stop_req, &pf->budget_hit);
            SIM_MARK(&g_sim_phase_ms[SIM_PHASE_QUICK]);
            FT8_TRACE("pass%u quick: results=%u subs=%u", pass, d->result_count, sub_count);

            if (!want_sub || sub_count == 0u || d->result_count >= FT8_MAX_RESULTS)
                break;

#if FT8_HAS_FT8
            for (unsigned si = 0; si < sub_count; ++si) {
                if (!deep_budget_remaining(d, deadline, stop_req)) {
                    if (!stop_req || !__atomic_load_n(stop_req, __ATOMIC_ACQUIRE))
                        pf->budget_hit = 1u;
                    goto done;
                }
                subtract_candidate_from_work(d, &d->sub_q[si].msg, d->sub_q[si].f0_hz, d->sub_q[si].t0_samp);
            }
#endif
            SIM_MARK(&g_sim_phase_ms[SIM_PHASE_SUB]);

            uint32_t t_rf0 = ft8_app_now_ms();
            for (uint32_t blk = 0; blk < d->work_num_blocks; ++blk) {
                if (!deep_budget_remaining(d, deadline, stop_req)) {
                    if (!stop_req || !__atomic_load_n(stop_req, __ATOMIC_ACQUIRE))
                        pf->budget_hit = 1u;
                    pf->refft_ms = clamp_u16((uint32_t)pf->refft_ms + safe_elapsed_ms(ft8_app_now_ms(), t_rf0));
                    goto done;
                }
#if FT8_HAS_FT8 || FT8_HAS_JS8
                compute_block_fft_core(d, d->pcm_work, blk,
                                       d->fft_cfg_work, d->fft_in_work, d->fft_out_work, d->wf_mag_work, 0);
#endif
            }
            pf->refft_ms = clamp_u16((uint32_t)pf->refft_ms + safe_elapsed_ms(ft8_app_now_ms(), t_rf0));
            SIM_MARK(&g_sim_phase_ms[SIM_PHASE_REFFT]);
        }
        pf->quick_ms = clamp_u16(safe_elapsed_ms(ft8_app_now_ms(), t_q0));
        pf->quick_n = (uint8_t)(d->result_count > 255u ? 255u : d->result_count);
        goto done;
    }

    /* Deep FT8/FT4/JS8 path (v2.1 FT8-verified fast deep recipe unified across all 3 modes):
       1) Skip redundant Pass-0 quick scan so Deep Pass 1 starts immediately, streams strong
          stations early, and performs clean waveform subtraction from the first pass.
       2) Up to 2 passes (FT8/FT4) or 3 passes (JS8) with per-pass channelizer build + NEON
          waveform subtraction + waterfall refresh between passes, bounded by hard slot deadline.
       3) Cross-slot a7 AP pass for FT8/FT4 on stations seen in the prior same-parity slot. */
    ft8_deep_set_deadline(d->deep, deadline, 1);
    unsigned max_deep_passes = (d->work_mode == MODE_JS8) ? JS8_DEEP_PASSES : FT8_DEEP_PASSES;

    unsigned total_subs = 0u;
    unsigned exec_subs = 0u;
    unsigned last_pass_subs = 0u;
    int a7_avail = (d->work_mode != MODE_JS8) ? ft8_deep_a7_count(d->deep, d->pending_parity) : 0;
    for (unsigned pass = 0; pass < max_deep_passes; ++pass) {
        if (!deep_budget_remaining(d, deadline, stop_req) || d->result_count >= FT8_MAX_RESULTS) {
            if (!stop_req || !__atomic_load_n(stop_req, __ATOMIC_ACQUIRE))
                if (d->result_count < FT8_MAX_RESULTS)
                    pf->budget_hit = 1u;
            break;
        }

        __atomic_store_n(&d->deep_pass_idx, (uint8_t)(pass + 1u), __ATOMIC_RELEASE);
        uint16_t before_n = d->result_count;
        uint16_t cands_n = 0u;
        int is_last = (pass + 1u >= max_deep_passes);
        int do_sub = (!is_last || a7_avail > 0);
        uint32_t t0 = ft8_app_now_ms();
        unsigned before_exec = exec_subs;
        last_pass_subs = deep_scan(d, deadline, stop_req, pass, &total_subs, &exec_subs, do_sub, &cands_n, &pf->budget_hit);
        uint32_t dt = safe_elapsed_ms(ft8_app_now_ms(), t0);
        uint16_t added = (uint16_t)(d->result_count - before_n);
        if (pass == 0u) {
            pf->p1_ms = clamp_u16(dt);
            pf->p1_n = (uint8_t)(added > 255u ? 255u : added);
            pf->cands_p1 = cands_n;
        } else {
            pf->p2_ms = clamp_u16((uint32_t)pf->p2_ms + dt);
            pf->p2_n = (uint8_t)(((unsigned)pf->p2_n + added > 255u) ? 255u : ((unsigned)pf->p2_n + added));
            pf->cands_p2 = cands_n;
        }
        SIM_MARK(&g_sim_phase_ms[SIM_PHASE_DEEP]);

        if (exec_subs == before_exec || is_last || d->result_count >= FT8_MAX_RESULTS)
            break;
        if (!deep_budget_remaining(d, deadline, stop_req)) {
            if (!stop_req || !__atomic_load_n(stop_req, __ATOMIC_ACQUIRE))
                pf->budget_hit = 1u;
            break;
        }

        uint32_t t_rf0 = ft8_app_now_ms();
        for (uint32_t blk = 0; blk < d->work_num_blocks; ++blk) {
            if (!deep_budget_remaining(d, deadline, stop_req)) {
                if (!stop_req || !__atomic_load_n(stop_req, __ATOMIC_ACQUIRE))
                    pf->budget_hit = 1u;
                pf->refft_ms = clamp_u16((uint32_t)pf->refft_ms + safe_elapsed_ms(ft8_app_now_ms(), t_rf0));
                goto done;
            }
            if (d->work_mode == MODE_FT4) {
#if FT8_HAS_FT4
                compute_ft4_block(d, d->pcm_work, blk, 0);
#endif
            } else {
#if FT8_HAS_FT8 || FT8_HAS_JS8
                compute_block_fft_core(d, d->pcm_work, blk,
                                       d->fft_cfg_work, d->fft_in_work, d->fft_out_work, d->wf_mag_work, 0);
#endif
            }
        }
        pf->refft_ms = clamp_u16((uint32_t)pf->refft_ms + safe_elapsed_ms(ft8_app_now_ms(), t_rf0));
        SIM_MARK(&g_sim_phase_ms[SIM_PHASE_REFFT]);
    }
    pf->subs_n = (uint8_t)(exec_subs > 255u ? 255u : exec_subs);

    if (d->work_mode != MODE_JS8 && deep_budget_remaining(d, deadline, stop_req) &&
        d->result_count < FT8_MAX_RESULTS) {
        int a7_n = ft8_deep_a7_count(d->deep, d->pending_parity);
        if (a7_n > 0) {
            __atomic_store_n(&d->deep_pass_idx, 4u, __ATOMIC_RELEASE);
            uint32_t t0 = ft8_app_now_ms();
            uint16_t before_n = d->result_count;
            if (last_pass_subs > 0u)
                ft8_deep_begin(d->deep, d->pcm_work, d->sealed_len);
            for (int ai = 0; ai < a7_n && d->result_count < FT8_MAX_RESULTS; ++ai) {
                if (!deep_budget_remaining(d, deadline, stop_req)) {
                    if (!stop_req || !__atomic_load_n(stop_req, __ATOMIC_ACQUIRE))
                        pf->budget_hit = 1u;
                    break;
                }
                struct ft8_deep_result decoded;
                if (ft8_deep_a7_try(d->deep, d->pending_parity, ai, &decoded)) {
                    FT8_TRACE("deep a7[%d] -> %.1f Hz dt=%d hits=%u snr=%d", ai, decoded.frequency_hz,
                              decoded.start_sample / 8 - ft8_modes[d->work_mode].signal_ms,
                              decoded.hits, decoded.snr_db);
                    accept_deep_result(d, &decoded, &total_subs, &exec_subs, 0);
                }
            }
            pf->a7_ms = clamp_u16(safe_elapsed_ms(ft8_app_now_ms(), t0));
            uint16_t added = (uint16_t)(d->result_count - before_n);
            pf->a7_n = (uint8_t)(added > 255u ? 255u : added);
            SIM_MARK(&g_sim_phase_ms[SIM_PHASE_DEEP]);
        }
    }

done:
    if (d->deep)
        ft8_deep_set_deadline(d->deep, 0u, 0);
    {
        uint32_t tot_ms = safe_elapsed_ms(ft8_app_now_ms(), t_job0);
        pf->total_ms = clamp_u16(tot_ms);
        pf->first_ms = (d->job_first_ms == 0xFFFFu) ? pf->total_ms : d->job_first_ms;
        pf->end_elapsed_ms = clamp_u16((uint32_t)pf->start_elapsed_ms + tot_ms);
        pf->total_n = (uint8_t)(d->result_count > 255u ? 255u : d->result_count);
        if (d->deep && d->work_deep && d->prof_en) {
            struct ft8_deep_prof dp;
            ft8_deep_prof_get(d->deep, &dp);
            pf->begin_ms = clamp_u16((dp.begin_us + 500u) / 1000u);
            pf->cands_ms = clamp_u16((dp.cands_us + 500u) / 1000u);
            pf->acq_ms   = clamp_u16((dp.acq_us   + 500u) / 1000u);
            pf->bp_ms    = clamp_u16((dp.bp_us    + 500u) / 1000u);
            pf->osd_ms   = clamp_u16((dp.osd_us   + 500u) / 1000u);
            pf->sub_ms   = clamp_u16((dp.sub_us   + 500u) / 1000u);
            pf->acq_cnt  = clamp_u16(dp.acq_cnt);
            pf->gate_cnt = clamp_u16(dp.gate_cnt);
            pf->bp_cnt   = clamp_u16(dp.bp_cnt);
            pf->osd_cnt  = clamp_u16(dp.osd_cnt);
        }
        if (d->prof_en)
            __atomic_store_n(&d->perf_ready, 1u, __ATOMIC_RELEASE);
    }
#ifdef FT8_SIM_TEST
    g_sim_last_total = ft8_sim_wall_ms() - g_sim_job_start;
    if (g_sim_first_batch < 0.0)
        g_sim_first_batch = g_sim_last_total;
#endif
    __atomic_store_n(&d->deep_pass_idx, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&d->worker_busy, 0u, __ATOMIC_RELEASE);
}

int ft8_dsp_take_perf(struct ft8_dsp_ctx *d, struct ft8_perf_stats *out)
{
    if (!d || !out)
        return 0;
    if (!__atomic_exchange_n(&d->perf_ready, 0u, __ATOMIC_ACQ_REL))
        return 0;
    *out = d->perf_buf;
    return 1;
}

int ft8_dsp_worker_busy(const struct ft8_dsp_ctx *d)
{
    return d ? (int)__atomic_load_n(&d->worker_busy, __ATOMIC_ACQUIRE) : 0;
}

uint8_t ft8_dsp_deep_pass(const struct ft8_dsp_ctx *d)
{
    return d ? __atomic_load_n(&d->deep_pass_idx, __ATOMIC_ACQUIRE) : 0u;
}

#ifdef FT8_SIM_TEST
int ft8_dsp_sim_deep_in_fast(const struct ft8_dsp_ctx *d)
{
    extern int ft8_sim_ptr_in_fast(const void *p);
    extern int ft8_deep_sim_all_in_fast(const struct ft8_deep *deep);
    return (d && d->deep && ft8_sim_ptr_in_fast(d) && ft8_sim_ptr_in_fast(d->deep) &&
            ft8_deep_sim_all_in_fast(d->deep)) ? 1 : 0;
}
void ft8_dsp_sim_set_worker_busy(struct ft8_dsp_ctx *d, int busy)
{
    if (d)
        __atomic_store_n(&d->worker_busy, busy ? 1u : 0u, __ATOMIC_RELEASE);
}
void ft8_dsp_restore_pcm(struct ft8_dsp_ctx *d, const int16_t *src, int n)
{
    uint32_t count = d->sealed_len < (uint32_t)n ? d->sealed_len : (uint32_t)n;
    FT8_TRACE("restore: sealed_len=%u pcm_len=%u busy=%d n=%d count=%u work=%p deep_pcm=%p deep_len=%u",
              d->sealed_len, d->pcm_len, ft8_dsp_worker_busy(d), n, count, (void *)d->pcm_work,
              ft8_deep_pcm(d->deep), ft8_deep_len(d->deep));
    if (d->pcm_work && src)
        ft8_rt_memcpy(d->pcm_work, src, count * sizeof(int16_t));
}
#endif

#ifdef FT8_SIM_TEST
int ft8_dsp_deep_probe3(struct ft8_dsp_ctx *d, float f0, float xdt, float base, float step, int n, float *out, int *info)
{
    extern int ft8_sim_deep_probe3_impl(struct ft8_deep *, float, float, float, float, int, float *, int *);
    ft8_deep_begin(d->deep, d->pcm_work, d->sealed_len);
    return ft8_sim_deep_probe3_impl(d->deep, f0, xdt, base, step, n, out, info);
}
void ft8_dsp_deep_stats(struct ft8_dsp_ctx *d, int *out)
{
    extern void ft8_sim_deep_stat_impl(int *);
    (void)d;
    ft8_sim_deep_stat_impl(out);
}
void ft8_dsp_deep_fftcheck(struct ft8_dsp_ctx *d, float *out)
{
    extern void ft8_sim_deep_fftcheck_impl(struct ft8_deep *, float *);
    ft8_sim_deep_fftcheck_impl(d->deep, out);
}
void ft8_dsp_deep_spec(struct ft8_dsp_ctx *d, int blk, int first_bin, int count, float *dst)
{
    extern void ft8_sim_deep_spec_impl(struct ft8_deep *, int, int, int, float *);
    ft8_deep_begin(d->deep, d->pcm_work, d->sealed_len);
    ft8_sim_deep_spec_impl(d->deep, blk, first_bin, count, dst);
}
int ft8_dsp_deep_dump(struct ft8_dsp_ctx *d, float f0, float *dst, int cap)
{
    extern int ft8_sim_deep_dump_impl(struct ft8_deep *, float, float *, int);
    ft8_deep_begin(d->deep, d->pcm_work, d->sealed_len);
    return ft8_sim_deep_dump_impl(d->deep, f0, dst, cap);
}
#endif

int ft8_dsp_deep_available(const struct ft8_dsp_ctx *d)
{
    return d && d->deep;
}

void ft8_dsp_clear_results(struct ft8_dsp_ctx *d)
{
    __atomic_store_n(&d->published_count, 0u, __ATOMIC_RELEASE);
}

size_t ft8_dsp_take_decoded(struct ft8_dsp_ctx *d, struct ft8_rx_row *out, size_t cap,
                            uint8_t *out_parity, int *out_is_first_batch)
{
    if (!d)
        return 0u;
    uint16_t published = __atomic_load_n(&d->published_count, __ATOMIC_ACQUIRE);
    if (published <= d->ingested_count)
        return 0u;
    size_t avail = (size_t)(published - d->ingested_count);
    size_t n = (avail < cap) ? avail : cap;
    if (out && n > 0u)
        ft8_rt_memcpy(out, d->results + d->ingested_count, n * sizeof(struct ft8_rx_row));
    if (out_parity)
        *out_parity = d->results_parity;
    if (out_is_first_batch)
        *out_is_first_batch = (int)d->slot_first_ingest;
    if (n > 0u)
        d->slot_first_ingest = 0u;
    d->ingested_count = (uint16_t)(d->ingested_count + n);
    return n;
}

unsigned ft8_dsp_samples(const struct ft8_dsp_ctx *d)
{
    if (!d) return 0u;
    if (__atomic_load_n(&d->rx_reset_req, __ATOMIC_ACQUIRE) !=
        __atomic_load_n(&d->rx_reset_ack, __ATOMIC_ACQUIRE))
        return 0u;
    return (unsigned)__atomic_load_n(&d->pcm_len, __ATOMIC_ACQUIRE);
}

int ft8_dsp_tx_encode(enum ft8_mode mode, const char *text, int free_text, uint8_t *tones)
{
#if FT8_HAS_FTX
    ftx_message_t msg;
    ftx_message_init(&msg);
    if (!text || !text[0] || !tones || mode == MODE_JS8)
        return -1;
    ftx_message_rc_t rc = free_text ? ftx_message_encode_free(&msg, text)
                                    : ftx_message_encode(&msg, g_hash_ctx ? &g_hash_ctx->hash_if : NULL, text);
    if (rc != FTX_MESSAGE_RC_OK)
        return -1;
#if FT8_HAS_FT4
    if (mode == MODE_FT4)
        ft4_encode(msg.payload, tones);
    else
#endif
#if FT8_HAS_FT8
        ft8_encode(msg.payload, tones);
#else
        return -1;
#endif
    return 0;
#else
    (void)mode; (void)text; (void)free_text; (void)tones;
    return -1;
#endif
}

int ft8_dsp_tx_start(struct ft8_dsp_ctx *d, enum ft8_mode mode, const uint8_t *tones, unsigned freq_hz)
{
    if (!d || !tones || (unsigned)mode >= MODE_COUNT)
        return -1;
    ft8_rt_memcpy(d->tx_tones, tones, ft8_modes[mode].symbols);
    d->tx_mode = (uint8_t)mode;
    d->tx_pos = 0u;
    d->tx_freq_hz = (float)freq_hz;
    d->tx_phase = 0.0f;
    return 0;
}

size_t ft8_dsp_tx_next(struct ft8_dsp_ctx *d, int16_t *pcm, size_t cap)
{
    if (!d || !pcm || !cap || (unsigned)d->tx_mode >= MODE_COUNT)
        return 0u;
    const struct ft8_mode_spec *mode = &ft8_modes[d->tx_mode];
    unsigned sps = mode->symbol_samples;
    unsigned samples = sps * mode->symbols;
    if (d->tx_pos >= samples)
        return 0u;
    size_t rem = samples - d->tx_pos;
    size_t n = (cap < rem) ? cap : rem;
    const float k_phase = FT8_TWO_PI / (float)FT8_SAMPLE_RATE;

    for (size_t i = 0u; i < n; ++i) {
        uint32_t pos = d->tx_pos++;
        int sym = (int)(pos / sps);
        uint32_t s = pos % sps;
        float f_inst = d->tx_freq_hz;
        if (d->tx_mode == MODE_JS8) {
            f_inst += (float)d->tx_tones[sym] * 6.25f;
        }
#if FT8_HAS_FTX
        else {
            for (int k = -1; k <= 1; ++k) {
                int j = sym + k;
                if (j < 0) j = 0;
                else if (j >= (int)mode->symbols) j = (int)mode->symbols - 1;
                uint32_t off = (uint32_t)((1 - k) * (int)sps + (int)s);
                if (d->tx_mode == MODE_FT4) {
#if FT8_HAS_FT4
                    uint32_t mirrored = off <= FT4_SPS * 3u / 2u ? off : 3u * FT4_SPS - off;
                    /* FT4 pulse table has the same phase resolution in symbols as FT8. */
                    uint32_t idx = mirrored * 5u / 12u;
                    uint32_t frac = mirrored * 5u % 12u;
                    float pulse = d->ft4_gfsk_pulse[idx];
                    if (idx < FT8_GF_HALF)
                        pulse += (d->ft4_gfsk_pulse[idx + 1u] - pulse) * ((float)frac / 12.0f);
                    f_inst += (float)d->tx_tones[j] * ((float)FT8_SAMPLE_RATE / FT4_SPS) * pulse;
#endif
                } else {
#if FT8_HAS_FT8
                    f_inst += (float)d->tx_tones[j] * 6.25f * gfsk_pulse_sym(d, off);
#endif
                }
            }
        }
#else
        (void)s;
#endif
        d->tx_phase += f_inst * k_phase;
        if (d->tx_phase > FT8_TWO_PI)
            d->tx_phase -= FT8_TWO_PI;
        float env = 1.0f;
        if (d->tx_mode == MODE_FT4) {
            if (pos < sps)
                env = 0.5f * (1.0f - ft8_dsp_fast_cosf(FT8_PI * pos / sps));
            else if (pos >= samples - sps)
                env = 0.5f * (1.0f - ft8_dsp_fast_cosf(FT8_PI * (samples - 1u - pos) / sps));
        } else {
            if (pos < 80u) env = (float)pos / 80.0f;
            else if (pos + 80u > samples) env = (float)(samples - pos) / 80.0f;
        }
        int32_t v = (int32_t)(24000.0f * env * ft8_dsp_fast_sinf(d->tx_phase));
        pcm[i] = (int16_t)v;
    }
    return n;
}

int ft8_dsp_tx_done(const struct ft8_dsp_ctx *d)
{
    if (!d || (unsigned)d->tx_mode >= MODE_COUNT)
        return 1;
    return d->tx_pos >= (unsigned)ft8_modes[d->tx_mode].symbol_samples * ft8_modes[d->tx_mode].symbols;
}

/* ---- Compact Maidenhead Locator Geometry ---- */

uint32_t ft8_loc_parse(const char *text)
{
    if (!text) return 0u;
    char c[4];
    for (int i = 0; i < 4; ++i) {
        if (!text[i]) return 0u;
        char ch = text[i];
        if (ch >= 'a' && ch <= 'z') ch = (char)(ch - ('a' - 'A'));
        c[i] = ch;
    }
    if (c[0] < 'A' || c[0] > 'R' || c[1] < 'A' || c[1] > 'R' ||
        c[2] < '0' || c[2] > '9' || c[3] < '0' || c[3] > '9')
        return 0u;
    return ((uint32_t)(uint8_t)c[0] << 24) | ((uint32_t)(uint8_t)c[1] << 16) |
           ((uint32_t)(uint8_t)c[2] << 8)  | (uint32_t)(uint8_t)c[3];
}

uint32_t ft8_loc_from_coords(int32_t lat_e6, int32_t lon_e6)
{
    int32_t lon = lon_e6 + 180000000;
    int32_t lat = lat_e6 + 90000000;
    if (lon < 0) lon = 0;
    if (lat < 0) lat = 0;
    uint32_t f_lon = (uint32_t)lon / 20000000u;
    uint32_t f_lat = (uint32_t)lat / 10000000u;
    if (f_lon > 17u) f_lon = 17u;
    if (f_lat > 17u) f_lat = 17u;
    uint32_t s_lon = ((uint32_t)lon % 20000000u) / 2000000u;
    uint32_t s_lat = ((uint32_t)lat % 10000000u) / 1000000u;
    return (('A' + f_lon) << 24) | (('A' + f_lat) << 16) | (('0' + s_lon) << 8) | ('0' + s_lat);
}

void ft8_loc_format(uint32_t grid, char out[7])
{
    if (!out) return;
    if (!grid) { out[0] = '\0'; return; }
    out[0] = (char)((grid >> 24) & 0xFFu);
    out[1] = (char)((grid >> 16) & 0xFFu);
    out[2] = (char)((grid >> 8)  & 0xFFu);
    out[3] = (char)(grid & 0xFFu);
    out[4] = '\0';
}

uint16_t ft8_loc_distance_km(uint32_t g1, uint32_t g2)
{
    if (!g1 || !g2) return FT8_DISTANCE_UNKNOWN;
    if (g1 == g2) return 0u;
    const float deg2rad = FT8_PI / 180.0f;
    float lon1 = -180.0f + (float)(((g1 >> 24) & 0xFFu) - 'A') * 20.0f + (float)(((g1 >> 8) & 0xFFu) - '0') * 2.0f + 1.0f;
    float lat1 = -90.0f  + (float)(((g1 >> 16) & 0xFFu) - 'A') * 10.0f + (float)((g1 & 0xFFu) - '0') + 0.5f;
    float lon2 = -180.0f + (float)(((g2 >> 24) & 0xFFu) - 'A') * 20.0f + (float)(((g2 >> 8) & 0xFFu) - '0') * 2.0f + 1.0f;
    float lat2 = -90.0f  + (float)(((g2 >> 16) & 0xFFu) - 'A') * 10.0f + (float)((g2 & 0xFFu) - '0') + 0.5f;
    float dlat = (lat2 - lat1) * deg2rad * 0.5f;
    float dlon = (lon2 - lon1) * deg2rad * 0.5f;
    float sdlat = ft8_dsp_fast_sinf(dlat);
    float sdlon = ft8_dsp_fast_sinf(dlon);
    float a = sdlat * sdlat + ft8_dsp_fast_cosf(lat1 * deg2rad) * ft8_dsp_fast_cosf(lat2 * deg2rad) * sdlon * sdlon;
    if (a < 0.0f) a = 0.0f;
    if (a > 1.0f) a = 1.0f;
    float sqa = ft8_dsp_sqrtf(a);
    float sqb = ft8_dsp_sqrtf(1.0f - a);
    float c = 2.0f * ft8_dsp_fast_atan2f(sqa, sqb);
    return (uint16_t)(6371.0f * c + 0.5f);
}


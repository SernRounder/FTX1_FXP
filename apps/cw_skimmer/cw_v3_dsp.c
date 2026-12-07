#include "cw_v3_dsp.h"

#ifdef __ARM_NEON
#include <arm_neon.h>
#endif

#define CW_DSP_PI      3.14159265358979323846f
#define CW_DSP_TWO_PI  6.28318530717958647692f
#define CW_DSP_HALF_PI 1.57079632679489661923f

static float dsp_fabsf(float x)
{
    union { float f; uint32_t u; } v = { x };
    v.u &= 0x7FFFFFFFu;
    return v.f;
}

/* Minimax/Cody-Waite range-reduced sinf (~2e-7 accuracy, zero libm deps) */
float cw_dsp_fast_sinf(float x)
{
    const float inv_2pi = 0.15915494309189535f;
    float k = x * inv_2pi;
    int ki = (int)(k >= 0.0f ? (k + 0.5f) : (k - 0.5f));
    x -= (float)ki * CW_DSP_TWO_PI;

    int sign = 1;
    if (x > CW_DSP_HALF_PI) {
        x = CW_DSP_PI - x;
    } else if (x < -CW_DSP_HALF_PI) {
        x = -CW_DSP_PI - x;
    }
    if (x < 0.0f) {
        x = -x;
        sign = -1;
    }
    float x2 = x * x;
    float s = x * (1.0f + x2 * (-0.166666567f +
              x2 * (0.0083330255f +
              x2 * (-0.000198074187f + x2 * 2.60190304e-6f))));
    return sign < 0 ? -s : s;
}

float cw_dsp_fast_cosf(float x)
{
    return cw_dsp_fast_sinf(x + CW_DSP_HALF_PI);
}

/* IEEE-754 mantissa log2 approximation * log10(2), < 1e-4 relative accuracy */
float cw_dsp_fast_log10f(float x)
{
    if (x <= 1e-30f)
        return -30.0f;
    union { float f; uint32_t u; } v = { x };
    int e = (int)((v.u >> 23) & 0xFFu) - 127;
    v.u = (v.u & 0x007FFFFFu) | 0x3F800000u;
    float m = v.f; /* in [1, 2) */
    float f = (m - 1.0f) / (m + 1.0f);
    float f2 = f * f;
    float lnm = 2.0f * f * (1.0f + f2 * (0.33333333f + f2 * (0.20000000f + f2 * 0.14285714f)));
    const float inv_ln10 = 0.4342944819f;
    const float log10_2 = 0.3010299957f;
    return lnm * inv_ln10 + (float)e * log10_2;
}

float cw_dsp_fast_atan2f(float y, float x)
{
    float ax = dsp_fabsf(x);
    float ay = dsp_fabsf(y);
    if (ax == 0.0f && ay == 0.0f)
        return 0.0f;
    float a = (ax > ay) ? (ay / ax) : (ax / ay);
    float a2 = a * a;
    float r = a * (0.9998660f + a2 * (-0.3302995f +
              a2 * (0.1801410f + a2 * (-0.0851330f + a2 * 0.0208351f))));
    if (ay > ax)
        r = CW_DSP_HALF_PI - r;
    if (x < 0.0f)
        r = CW_DSP_PI - r;
    if (y < 0.0f)
        r = -r;
    return r;
}

/* ---- Real-to-Complex FFT (supports N = 256, 512, 1024, 2048, 2560, 4096, 5120) ---- */
struct cw_fft_r2c_cfg {
    uint32_t  nfft;
    uint32_t  m_len;       /* N / 2 */
    uint32_t  q_len;       /* power-of-2 core length */
    uint32_t  is_rad5;     /* 1 when N = 2560 or 5120 */
    float    *m_twiddle;   /* m_len * 2 floats */
    float    *r2c_twiddle; /* (m_len/2) * 2 floats */
    float    *scratch;     /* m_len * 2 floats */
    uint16_t *bitrev;      /* q_len uint16_t indices */
};

static int dsp_supported_nfft(uint32_t nfft, uint32_t *out_q, uint32_t *out_rad5)
{
    switch (nfft) {
    case 256u:  *out_q = 128u;  *out_rad5 = 0u; return 1;
    case 512u:  *out_q = 256u;  *out_rad5 = 0u; return 1;
    case 1024u: *out_q = 512u;  *out_rad5 = 0u; return 1;
    case 2048u: *out_q = 1024u; *out_rad5 = 0u; return 1;
    case 2560u: *out_q = 256u;  *out_rad5 = 1u; return 1;
    case 4096u: *out_q = 2048u; *out_rad5 = 0u; return 1;
    case 5120u: *out_q = 512u;  *out_rad5 = 1u; return 1;
    default:    return 0;
    }
}

void *cw_dsp_fft_r2c_init(uint32_t nfft, void *work_buf, size_t *io_bytes)
{
    uint32_t q_len = 0u, is_rad5 = 0u;
    if (!dsp_supported_nfft(nfft, &q_len, &is_rad5)) {
        if (io_bytes) *io_bytes = 0u;
        return NULL;
    }
    uint32_t m_len = nfft >> 1;
    size_t hdr_sz = (sizeof(struct cw_fft_r2c_cfg) + 15u) & ~(size_t)15u;
    size_t tw_m_sz = (size_t)m_len * 2u * sizeof(float);
    size_t tw_r_sz = (size_t)(m_len >> 1) * 2u * sizeof(float);
    size_t scr_sz  = (size_t)m_len * 2u * sizeof(float);
    size_t br_sz   = (size_t)q_len * sizeof(uint16_t);
    size_t need = hdr_sz + tw_m_sz + tw_r_sz + scr_sz + br_sz;
    need = (need + 15u) & ~(size_t)15u;

    if (io_bytes && !work_buf) {
        *io_bytes = need;
        return NULL;
    }
    if (!work_buf || (io_bytes && *io_bytes < need))
        return NULL;

    uint8_t *p = (uint8_t *)work_buf;
    struct cw_fft_r2c_cfg *cfg = (struct cw_fft_r2c_cfg *)p;
    p += hdr_sz;
    cfg->nfft = nfft;
    cfg->m_len = m_len;
    cfg->q_len = q_len;
    cfg->is_rad5 = is_rad5;
    cfg->m_twiddle = (float *)p;
    p += tw_m_sz;
    cfg->r2c_twiddle = (float *)p;
    p += tw_r_sz;
    cfg->scratch = (float *)p;
    p += scr_sz;
    cfg->bitrev = (uint16_t *)p;

    for (uint32_t k = 0u; k < m_len; ++k) {
        float ang = CW_DSP_TWO_PI * (float)k / (float)m_len;
        cfg->m_twiddle[2u * k + 0u] = cw_dsp_fast_cosf(ang);
        cfg->m_twiddle[2u * k + 1u] = -cw_dsp_fast_sinf(ang);
    }
    for (uint32_t k = 0u; k < (m_len >> 1); ++k) {
        float ang = CW_DSP_TWO_PI * (float)(k + 1u) / (float)nfft;
        cfg->r2c_twiddle[2u * k + 0u] = cw_dsp_fast_cosf(ang);
        cfg->r2c_twiddle[2u * k + 1u] = -cw_dsp_fast_sinf(ang);
    }

    uint32_t bits = 0u;
    for (uint32_t tmp = q_len; tmp > 1u; tmp >>= 1)
        ++bits;
    for (uint32_t i = 0u; i < q_len; ++i) {
        uint32_t x = i, r = 0u;
        for (uint32_t b = 0u; b < bits; ++b) {
            r = (r << 1) | (x & 1u);
            x >>= 1;
        }
        cfg->bitrev[i] = (uint16_t)r;
    }

    if (io_bytes)
        *io_bytes = need;
    return cfg;
}

static void fft_po2_cpx(float *buf, uint32_t q_len, const float *m_twiddle, uint32_t tw_stride)
{
    for (uint32_t half = 1u; half < q_len; half <<= 1) {
        uint32_t step = half << 1;
        uint32_t tw_step = (q_len / step) * tw_stride;
        for (uint32_t base = 0u; base < q_len; base += step) {
            uint32_t tw_idx = 0u;
            for (uint32_t k = 0u; k < half; ++k) {
                float wr = m_twiddle[2u * tw_idx + 0u];
                float wi = m_twiddle[2u * tw_idx + 1u];
                uint32_t i0 = base + k;
                uint32_t i1 = i0 + half;
                float ur = buf[2u * i0 + 0u];
                float ui = buf[2u * i0 + 1u];
                float vr = buf[2u * i1 + 0u];
                float vi = buf[2u * i1 + 1u];
                float tr = vr * wr - vi * wi;
                float ti = vr * wi + vi * wr;
                buf[2u * i0 + 0u] = ur + tr;
                buf[2u * i0 + 1u] = ui + ti;
                buf[2u * i1 + 0u] = ur - tr;
                buf[2u * i1 + 1u] = ui - ti;
                tw_idx += tw_step;
            }
        }
    }
}

void cw_dsp_fft_r2c_exec(void *cfg_ptr, const float *in_real, float *out_cpx)
{
    struct cw_fft_r2c_cfg *cfg = (struct cw_fft_r2c_cfg *)cfg_ptr;
    if (!cfg || !in_real || !out_cpx)
        return;

    const uint32_t m = cfg->m_len;
    const uint32_t q = cfg->q_len;
    float *buf = cfg->scratch;

    if (!cfg->is_rad5) {
        for (uint32_t i = 0u; i < q; ++i) {
            uint32_t src_k = cfg->bitrev[i];
            buf[2u * i + 0u] = in_real[2u * src_k + 0u];
            buf[2u * i + 1u] = in_real[2u * src_k + 1u];
        }
        fft_po2_cpx(buf, q, cfg->m_twiddle, 1u);
    } else {
        for (uint32_t r = 0u; r < 5u; ++r) {
            float *sub = buf + (size_t)r * q * 2u;
            for (uint32_t i = 0u; i < q; ++i) {
                uint32_t src_k = 5u * (uint32_t)cfg->bitrev[i] + r;
                sub[2u * i + 0u] = in_real[2u * src_k + 0u];
                sub[2u * i + 1u] = in_real[2u * src_k + 1u];
            }
            fft_po2_cpx(sub, q, cfg->m_twiddle, 5u);
        }

        const float c1 =  0.30901699437f;
        const float s1 = -0.95105651630f;
        const float c2 = -0.80901699437f;
        const float s2 = -0.58778525229f;
        const float *tw = cfg->m_twiddle;

        for (uint32_t k = 0u; k < q; ++k) {
            float xr[5], xi[5];
            xr[0] = buf[2u * (0u * q + k) + 0u];
            xi[0] = buf[2u * (0u * q + k) + 1u];
            for (uint32_t r = 1u; r < 5u; ++r) {
                uint32_t tidx = (r * k) % m;
                float wr = tw[2u * tidx + 0u];
                float wi = tw[2u * tidx + 1u];
                float vr = buf[2u * (r * q + k) + 0u];
                float vi = buf[2u * (r * q + k) + 1u];
                xr[r] = vr * wr - vi * wi;
                xi[r] = vr * wi + vi * wr;
            }
            float t1r = xr[1] + xr[4], t1i = xi[1] + xi[4];
            float t2r = xr[2] + xr[3], t2i = xi[2] + xi[3];
            float d1r = xr[1] - xr[4], d1i = xi[1] - xi[4];
            float d2r = xr[2] - xr[3], d2i = xi[2] - xi[3];

            buf[2u * (0u * q + k) + 0u] = xr[0] + t1r + t2r;
            buf[2u * (0u * q + k) + 1u] = xi[0] + t1i + t2i;

            float b1r = xr[0] + c1 * t1r + c2 * t2r;
            float b1i = xi[0] + c1 * t1i + c2 * t2i;
            float b2r = xr[0] + c2 * t1r + c1 * t2r;
            float b2i = xi[0] + c2 * t1i + c1 * t2i;

            float m1r = -(s1 * d1i + s2 * d2i);
            float m1i =   s1 * d1r + s2 * d2r;
            float m2r = -(s2 * d1i - s1 * d2i);
            float m2i =   s2 * d1r - s1 * d2r;

            buf[2u * (1u * q + k) + 0u] = b1r + m1r;
            buf[2u * (1u * q + k) + 1u] = b1i + m1i;
            buf[2u * (4u * q + k) + 0u] = b1r - m1r;
            buf[2u * (4u * q + k) + 1u] = b1i - m1i;
            buf[2u * (2u * q + k) + 0u] = b2r + m2r;
            buf[2u * (2u * q + k) + 1u] = b2i + m2i;
            buf[2u * (3u * q + k) + 0u] = b2r - m2r;
            buf[2u * (3u * q + k) + 1u] = b2i - m2i;
        }
    }

    float z0r = buf[0];
    float z0i = buf[1];
    out_cpx[0] = z0r + z0i;
    out_cpx[1] = 0.0f;
    out_cpx[2u * m + 0u] = z0r - z0i;
    out_cpx[2u * m + 1u] = 0.0f;

    uint32_t half_m = m >> 1;
    const float *rtw = cfg->r2c_twiddle;
    for (uint32_t k = 1u; k < half_m; ++k) {
        uint32_t mk = m - k;
        float ar = buf[2u * k + 0u];
        float ai = buf[2u * k + 1u];
        float br = buf[2u * mk + 0u];
        float bi = buf[2u * mk + 1u];

        float fe_r = 0.5f * (ar + br);
        float fe_i = 0.5f * (ai - bi);
        float fo_r = 0.5f * (ai + bi);
        float fo_i = 0.5f * (br - ar);

        float wr = rtw[2u * (k - 1u) + 0u];
        float wi = rtw[2u * (k - 1u) + 1u];
        float tr = fo_r * wr - fo_i * wi;
        float ti = fo_r * wi + fo_i * wr;

        out_cpx[2u * k + 0u] = fe_r + tr;
        out_cpx[2u * k + 1u] = fe_i + ti;
        out_cpx[2u * mk + 0u] = fe_r - tr;
        out_cpx[2u * mk + 1u] = -(fe_i - ti);
    }
    if (half_m > 0u) {
        out_cpx[2u * half_m + 0u] = buf[2u * half_m + 0u];
        out_cpx[2u * half_m + 1u] = -buf[2u * half_m + 1u];
    }
}

void cw_dsp_vec_mul_f32(float *dst, const float *a, const float *b, size_t n)
{
    if (!dst || !a || !b)
        return;
    size_t i = 0u;
#ifdef __ARM_NEON
    for (; i + 4u <= n; i += 4u) {
        float32x4_t va = vld1q_f32(a + i);
        float32x4_t vb = vld1q_f32(b + i);
        vst1q_f32(dst + i, vmulq_f32(va, vb));
    }
#endif
    for (; i < n; ++i)
        dst[i] = a[i] * b[i];
}

void cw_dsp_fir_f32(const float *x, const float *taps, float *y, uint32_t n_samp, uint32_t n_taps)
{
    if (!x || !taps || !y || n_taps == 0u)
        return;
    for (uint32_t n = 0u; n < n_samp; ++n) {
        const float *xp = x + n;
        uint32_t k = 0u;
        float sum = 0.0f;
#ifdef __ARM_NEON
        float32x4_t acc = vdupq_n_f32(0.0f);
        for (; k + 4u <= n_taps; k += 4u) {
            float32x4_t vx = vld1q_f32(xp + k);
            float32x4_t vt = vld1q_f32(taps + k);
            acc = vmlaq_f32(acc, vx, vt);
        }
        float tmp[4];
        vst1q_f32(tmp, acc);
        sum = tmp[0] + tmp[1] + tmp[2] + tmp[3];
#endif
        for (; k < n_taps; ++k)
            sum += xp[k] * taps[k];
        y[n] = sum;
    }
}

void cw_dsp_biquad_f32(const float *x, float *y, size_t n, const float coef[5], float state[2])
{
    if (!x || !y || !coef || !state)
        return;
    const float b0 = coef[0], b1 = coef[1], b2 = coef[2], a1 = coef[3], a2 = coef[4];
    float s1 = state[0], s2 = state[1];
    for (size_t i = 0u; i < n; ++i) {
        float xi = x[i];
        float yi = b0 * xi + s1;
        s1 = b1 * xi - a1 * yi + s2;
        s2 = b2 * xi - a2 * yi;
        y[i] = yi;
    }
    state[0] = s1;
    state[1] = s2;
}

void cw_dsp_nco_mix_f32(float *phase_io, float dphi, const float *in,
                        float *out_i, float *out_q, size_t n)
{
    if (!phase_io || !in || !out_i || !out_q)
        return;
    float ph = *phase_io;
    float c = cw_dsp_fast_cosf(ph);
    float s = cw_dsp_fast_sinf(ph);
    float dc = cw_dsp_fast_cosf(dphi);
    float ds = cw_dsp_fast_sinf(dphi);
    for (size_t i = 0u; i < n; ++i) {
        float v = in[i];
        out_i[i] = v * c;
        out_q[i] = -v * s;
        float nc = c * dc - s * ds;
        float ns = s * dc + c * ds;
        c = nc;
        s = ns;
        if ((i & 63u) == 63u) {
            float m2 = c * c + s * s;
            if (m2 > 0.0f) {
                float inv = 0.5f * (3.0f - m2);
                c *= inv;
                s *= inv;
            }
        }
    }
    ph += dphi * (float)n;
    if (!(ph >= -1.0e7f && ph <= 1.0e7f)) {
        ph = 0.0f;
    } else {
        int turns = (int)(ph * (1.0f / CW_DSP_TWO_PI));
        ph -= (float)turns * CW_DSP_TWO_PI;
        if (ph >= CW_DSP_TWO_PI) ph -= CW_DSP_TWO_PI;
        else if (ph < 0.0f) ph += CW_DSP_TWO_PI;
    }
    *phase_io = ph;
}

void cw_dsp_atan2_vec_f32(const float *q, const float *i, float *angle_out, uint32_t n)
{
    if (!q || !i || !angle_out)
        return;
    for (uint32_t k = 0u; k < n; ++k)
        angle_out[k] = cw_dsp_fast_atan2f(q[k], i[k]);
}

void cw_dsp_goertzel_bank_f32(const float *in, size_t n, const float *coeffs,
                              float *pwr_out, size_t n_ch)
{
    if (!in || !coeffs || !pwr_out || n_ch == 0u)
        return;
    size_t c = 0u;
#ifdef __ARM_NEON
    for (; c + 4u <= n_ch; c += 4u) {
        float32x4_t vc = vld1q_f32(coeffs + c);
        float32x4_t s1 = vdupq_n_f32(0.0f);
        float32x4_t s2 = vdupq_n_f32(0.0f);
        for (size_t i = 0u; i < n; ++i) {
            float32x4_t vx = vdupq_n_f32(in[i]);
            float32x4_t s0 = vsubq_f32(vmlaq_f32(vx, vc, s1), s2);
            s2 = s1;
            s1 = s0;
        }
        float32x4_t p = vmlsq_f32(vmlaq_f32(vmulq_f32(s1, s1), s2, s2), vmulq_f32(vc, s1), s2);
        vst1q_f32(pwr_out + c, p);
    }
#endif
    for (; c < n_ch; ++c) {
        float coef = coeffs[c];
        float s1 = 0.0f, s2 = 0.0f;
        for (size_t i = 0u; i < n; ++i) {
            float s0 = in[i] + coef * s1 - s2;
            s2 = s1;
            s1 = s0;
        }
        pwr_out[c] = s1 * s1 + s2 * s2 - coef * s1 * s2;
    }
}

void cw_dsp_cpx_mag2_db_u8(const float *cpx, uint8_t *out, size_t bins, float scale, float bias)
{
    if (!cpx || !out)
        return;
    for (size_t i = 0u; i < bins; ++i) {
        float re = cpx[2u * i + 0u];
        float im = cpx[2u * i + 1u];
        float m2 = re * re + im * im + 1e-12f;
        float v = 10.0f * cw_dsp_fast_log10f(m2) * scale + bias;
        if (v < 0.0f) v = 0.0f;
        if (v > 255.0f) v = 255.0f;
        out[i] = (uint8_t)v;
    }
}

void cw_dsp_pwr_log10_u8(const float *pwr, uint8_t *out, size_t bins,
                         float floor_log10, float inv_span)
{
    if (!pwr || !out || bins == 0u)
        return;
    size_t i = 0u;
#ifdef __ARM_NEON
    const float32x4_t vmin_p   = vdupq_n_f32(1e-9f);
    const uint32x4_t  vmask_m  = vdupq_n_u32(0x007FFFFFu);
    const uint32x4_t  vexp_one = vdupq_n_u32(0x3F800000u);
    const int32x4_t   vexp_127 = vdupq_n_s32(127);
    const float32x4_t vone     = vdupq_n_f32(1.0f);
    const float32x4_t vtwo     = vdupq_n_f32(2.0f);
    const float32x4_t vc3      = vdupq_n_f32(0.33333333f);
    const float32x4_t vc5      = vdupq_n_f32(0.20000000f);
    const float32x4_t vc7      = vdupq_n_f32(0.14285714f);
    const float32x4_t vinvln10 = vdupq_n_f32(0.4342944819f);
    const float32x4_t vlog10_2 = vdupq_n_f32(0.3010299957f);
    const float32x4_t vfl      = vdupq_n_f32(floor_log10);
    const float32x4_t vscale   = vdupq_n_f32(inv_span * 255.0f);
    const float32x4_t vzero    = vdupq_n_f32(0.0f);
    const float32x4_t v255     = vdupq_n_f32(255.0f);

    for (; i + 4u <= bins; i += 4u) {
        float32x4_t vx = vmaxq_f32(vld1q_f32(pwr + i), vmin_p);
        uint32x4_t vu = vreinterpretq_u32_f32(vx);
        int32x4_t ve = vsubq_s32(vreinterpretq_s32_u32(vshrq_n_u32(vu, 23)), vexp_127);
        float32x4_t vm = vreinterpretq_f32_u32(vorrq_u32(vandq_u32(vu, vmask_m), vexp_one));
        float32x4_t num = vsubq_f32(vm, vone);
        float32x4_t den = vaddq_f32(vm, vone);
        float32x4_t rcp = vrecpeq_f32(den);
        rcp = vmulq_f32(rcp, vsubq_f32(vtwo, vmulq_f32(den, rcp)));
        rcp = vmulq_f32(rcp, vsubq_f32(vtwo, vmulq_f32(den, rcp)));
        float32x4_t vf = vmulq_f32(num, rcp);
        float32x4_t vf2 = vmulq_f32(vf, vf);
        float32x4_t poly = vmlaq_f32(vc5, vf2, vc7);
        poly = vmlaq_f32(vc3, vf2, poly);
        poly = vmlaq_f32(vone, vf2, poly);
        float32x4_t lnm = vmulq_f32(vmulq_f32(vtwo, vf), poly);
        float32x4_t log10v = vmlaq_f32(vmulq_f32(lnm, vinvln10), vcvtq_f32_s32(ve), vlog10_2);
        float32x4_t mag = vmulq_f32(vsubq_f32(log10v, vfl), vscale);
        mag = vminq_f32(vmaxq_f32(mag, vzero), v255);
        uint32x4_t u32 = vcvtq_u32_f32(mag);
        uint32_t tmp[4];
        vst1q_u32(tmp, u32);
        out[i + 0u] = (uint8_t)tmp[0];
        out[i + 1u] = (uint8_t)tmp[1];
        out[i + 2u] = (uint8_t)tmp[2];
        out[i + 3u] = (uint8_t)tmp[3];
    }
#endif
    for (; i < bins; ++i) {
        float x = pwr[i] > 1e-9f ? pwr[i] : 1e-9f;
        float mag = (cw_dsp_fast_log10f(x) - floor_log10) * inv_span;
        int m8 = (mag <= 0.0f) ? 0 : (mag >= 1.0f ? 255 : (int)(mag * 255.0f));
        out[i] = (uint8_t)m8;
    }
}

void cw_dsp_lut_blit_i8_to_565(const uint8_t *src_i8, uint16_t *dst_565,
                               const uint16_t lut256[256], size_t sw, size_t dw)
{
    if (!src_i8 || !dst_565 || !lut256 || sw == 0u || dw == 0u)
        return;
    if (sw == dw) {
        for (size_t x = 0u; x < dw; ++x)
            dst_565[x] = lut256[src_i8[x]];
        return;
    }
    const uint32_t step = (uint32_t)(((uint64_t)sw << 16) / (uint64_t)dw);
    uint32_t pos = 0u;
    for (size_t x = 0u; x < dw; ++x) {
        dst_565[x] = lut256[src_i8[pos >> 16]];
        pos += step;
    }
}

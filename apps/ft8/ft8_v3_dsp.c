#include "ft8_v3_dsp.h"

#define FT8_DSP_PI      3.14159265358979323846f
#define FT8_DSP_TWO_PI  6.28318530717958647692f
#define FT8_DSP_HALF_PI 1.57079632679489661923f

float ft8_dsp_fabsf(float x)
{
    union { float f; uint32_t u; } v = { x };
    v.u &= 0x7FFFFFFFu;
    return v.f;
}

float ft8_dsp_sqrtf(float x)
{
    if (!(x > 0.0f))
        return 0.0f;
#if defined(__ARM_FP)
    float out;
    __asm__("vsqrt.f32 %0, %1" : "=t"(out) : "t"(x));
    return out;
#else
    union { float f; uint32_t u; } v = { x };
    if ((v.u & 0x7F800000u) == 0x7F800000u)
        return x; /* +Inf */
    float scale = 1.0f;
    if (x < 1.17549435e-38f) {
        x *= 16777216.0f; /* 2^24 */
        scale = 0.000244140625f; /* 2^-12 */
        v.f = x;
    }
    v.u = (v.u >> 1) + 0x1FC00000u;
    float y = v.f;
    for (int i = 0; i < 4; ++i)
        y = 0.5f * (y + x / y);
    return y * scale;
#endif
}

float ft8_dsp_floorf(float x)
{
    if (!(x >= -2147483520.0f && x <= 2147483520.0f))
        return x;
    int32_t i = (int32_t)x;
    float f = (float)i;
    return (x < f) ? (f - 1.0f) : f;
}

float ft8_dsp_ceilf(float x)
{
    if (!(x >= -2147483520.0f && x <= 2147483520.0f))
        return x;
    int32_t i = (int32_t)x;
    float f = (float)i;
    return (x > f) ? (f + 1.0f) : f;
}

float ft8_dsp_roundf(float x)
{
    return (x >= 0.0f) ? ft8_dsp_floorf(x + 0.5f) : ft8_dsp_ceilf(x - 0.5f);
}

/* Minimax / 3-part Cody-Waite range-reduced sinf (~2e-7 accuracy, zero libm deps) */
float ft8_dsp_fast_sinf(float x)
{
    if (!(x >= -1.0e7f && x <= 1.0e7f))
        return 0.0f;
    const float inv_2pi = 0.15915494309189535f;
    const float two_pi_1 = 6.28125f;               /* exact 8-bit mantissa */
    const float two_pi_2 = 1.9352436065673828e-3f; /* exact 12-bit mantissa */
    const float two_pi_3 = 6.35730190941e-8f;      /* tail */
    float k = x * inv_2pi;
    int32_t ki = (int32_t)(k >= 0.0f ? (k + 0.5f) : (k - 0.5f));
    float kf = (float)ki;
    x = ((x - kf * two_pi_1) - kf * two_pi_2) - kf * two_pi_3;

    int sign = 1;
    if (x > FT8_DSP_HALF_PI) {
        x = FT8_DSP_PI - x;
    } else if (x < -FT8_DSP_HALF_PI) {
        x = -FT8_DSP_PI - x;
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

float ft8_dsp_fast_cosf(float x)
{
    return ft8_dsp_fast_sinf(x + FT8_DSP_HALF_PI);
}

/* IEEE-754 mantissa log2 approximation * log10(2), < 1e-4 relative accuracy */
float ft8_dsp_fast_log10f(float x)
{
    if (x <= 1e-30f)
        return -30.0f;
    union { float f; uint32_t u; } v = { x };
    int e = (int)((v.u >> 23) & 0xFFu) - 127;
    v.u = (v.u & 0x007FFFFFu) | 0x3F800000u;
    float m = v.f;
    float f = (m - 1.0f) / (m + 1.0f);
    float f2 = f * f;
    float lnm = 2.0f * f * (1.0f + f2 * (0.33333333f + f2 * (0.20000000f + f2 * 0.14285714f)));
    const float inv_ln10 = 0.4342944819f;
    const float log10_2 = 0.3010299957f;
    return lnm * inv_ln10 + (float)e * log10_2;
}

float ft8_dsp_fast_atan2f(float y, float x)
{
    float ax = ft8_dsp_fabsf(x);
    float ay = ft8_dsp_fabsf(y);
    if (ax == 0.0f && ay == 0.0f)
        return 0.0f;
    float a = (ax > ay) ? (ay / ax) : (ax / ay);
    float a2 = a * a;
    float r = a * (0.9998660f + a2 * (-0.3302995f +
              a2 * (0.1801410f + a2 * (-0.0851330f + a2 * 0.0208351f))));
    if (ay > ax)
        r = FT8_DSP_HALF_PI - r;
    if (x < 0.0f)
        r = FT8_DSP_PI - r;
    if (y < 0.0f)
        r = -r;
    return r;
}

/* ---- Real-to-Complex FFT (supports N = 256, 512, 1024, 2048, 2560, 4096, 5120) ---- */
struct ft8_fft_r2c_cfg {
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

void *ft8_dsp_fft_r2c_init(uint32_t nfft, void *work_buf, size_t *io_bytes)
{
    uint32_t q_len = 0u, is_rad5 = 0u;
    if (!dsp_supported_nfft(nfft, &q_len, &is_rad5)) {
        if (io_bytes) *io_bytes = 0u;
        return NULL;
    }
    uint32_t m_len = nfft >> 1;
    size_t hdr_sz = (sizeof(struct ft8_fft_r2c_cfg) + 15u) & ~(size_t)15u;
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
    struct ft8_fft_r2c_cfg *cfg = (struct ft8_fft_r2c_cfg *)p;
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
        float ang = FT8_DSP_TWO_PI * (float)k / (float)m_len;
        cfg->m_twiddle[2u * k + 0u] = ft8_dsp_fast_cosf(ang);
        cfg->m_twiddle[2u * k + 1u] = -ft8_dsp_fast_sinf(ang);
    }
    for (uint32_t k = 0u; k < (m_len >> 1); ++k) {
        float ang = FT8_DSP_TWO_PI * (float)(k + 1u) / (float)nfft;
        cfg->r2c_twiddle[2u * k + 0u] = ft8_dsp_fast_cosf(ang);
        cfg->r2c_twiddle[2u * k + 1u] = -ft8_dsp_fast_sinf(ang);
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

void ft8_dsp_fft_r2c_exec(void *cfg_ptr, const float *in_real, float *out_cpx)
{
    struct ft8_fft_r2c_cfg *cfg = (struct ft8_fft_r2c_cfg *)cfg_ptr;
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

void ft8_dsp_lut_blit_i8_to_565(const uint8_t *src_i8, uint16_t *dst_565,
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

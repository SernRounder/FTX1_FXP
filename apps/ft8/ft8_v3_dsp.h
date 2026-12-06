#ifndef FSX_FT8_V3_DSP_H
#define FSX_FT8_V3_DSP_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Self-contained DSP primitives for FSX V3.0.1 (k->dsp is reserved v0). */

void *ft8_dsp_fft_r2c_init(uint32_t nfft, void *work_buf, size_t *io_bytes);
void  ft8_dsp_fft_r2c_exec(void *cfg, const float *in_real, float *out_cpx);

void  ft8_dsp_lut_blit_i8_to_565(const uint8_t *src_i8, uint16_t *dst_565,
                                 const uint16_t lut256[256], size_t sw, size_t dw);

float ft8_dsp_fast_sinf(float x);
float ft8_dsp_fast_cosf(float x);
float ft8_dsp_fast_log10f(float x);
float ft8_dsp_fast_atan2f(float y, float x);
float ft8_dsp_fabsf(float x);
float ft8_dsp_sqrtf(float x);
float ft8_dsp_floorf(float x);
float ft8_dsp_ceilf(float x);
float ft8_dsp_roundf(float x);

#ifdef __cplusplus
}
#endif

#endif /* FSX_FT8_V3_DSP_H */

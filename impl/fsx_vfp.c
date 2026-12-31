#include <stdint.h>
#include "fsx_vfp.h"
#include "fsx_api.h"

#define DISPLAY_W 800
#define DISPLAY_H 480
#define PI_F      3.14159265f
#define TWO_PI_F  6.28318530f

/* 4x4 Bayer ordered dithering matrix (values 0..15 / 16) to eliminate RGB565 gradient banding */
static const uint8_t bayer4[16] = {
     0u,  8u,  2u, 10u,
    12u,  4u, 14u,  6u,
     3u, 11u,  1u,  9u,
    15u,  7u, 13u,  5u,
};

static inline uint16_t safe_565(uint16_t c)
{
    return (c == 0u) ? 0x0841u : c;
}

static inline uint16_t blend_565(uint16_t dst, uint16_t src, uint8_t a)
{
    if (a == 0u)
        return dst;
    if (a == 255u)
        return safe_565(src);
    uint32_t inv = 255u - (uint32_t)a;
    uint32_t dr = (dst >> 11) & 0x1Fu;
    uint32_t dg = (dst >> 5) & 0x3Fu;
    uint32_t db = dst & 0x1Fu;
    uint32_t sr = (src >> 11) & 0x1Fu;
    uint32_t sg = (src >> 5) & 0x3Fu;
    uint32_t sb = src & 0x1Fu;

    uint32_t rr = (dr * inv + sr * (uint32_t)a + 128u) * 257u >> 16;
    uint32_t rg = (dg * inv + sg * (uint32_t)a + 128u) * 257u >> 16;
    uint32_t rb = (db * inv + sb * (uint32_t)a + 128u) * 257u >> 16;
    return safe_565((uint16_t)((rr << 11) | (rg << 5) | rb));
}

static inline float hw_sqrtf(float x)
{
    float r;
    if (x <= 0.0f)
        return 0.0f;
    __asm__("vsqrt.f32 %0, %1" : "=t"(r) : "t"(x));
    return r;
}

static float vfp_sinf(float x)
{
    while (x > PI_F) x -= TWO_PI_F;
    while (x < -PI_F) x += TWO_PI_F;
    float x2 = x * x;
    return x * (1.0f - x2 * (0.16666667f - x2 * (0.00833333f - x2 * 0.00019841f)));
}

static float vfp_cosf(float x)
{
    return vfp_sinf(x + 1.57079633f);
}

static float vfp_ease_cubic(float t)
{
    if (t <= 0.0f) return 0.0f;
    if (t >= 1.0f) return 1.0f;
    if (t < 0.5f) return 4.0f * t * t * t;
    float u = -2.0f * t + 2.0f;
    return 1.0f - (u * u * u) * 0.5f;
}

/* Bayer 4x4 ordered-dithered vertical gradient (zero RGB565 banding, never writes 0x0000) */
static void vfp_fill_grad_v_at(uint32_t fb, uint32_t x, uint32_t y,
                               uint32_t w, uint32_t h, uint32_t gradient_y,
                               uint32_t gradient_h, uint16_t top_c, uint16_t bot_c)
{
    if (fb == 0u || x >= (uint32_t)DISPLAY_W || y >= (uint32_t)DISPLAY_H ||
        w == 0u || h == 0u || gradient_h == 0u)
        return;
    if (w > (uint32_t)DISPLAY_W - x) w = (uint32_t)DISPLAY_W - x;
    if (h > (uint32_t)DISPLAY_H - y) h = (uint32_t)DISPLAY_H - y;

    float r0 = (float)((top_c >> 11) & 0x1Fu);
    float g0 = (float)((top_c >> 5) & 0x3Fu);
    float b0 = (float)(top_c & 0x1Fu);
    float dr = (float)((bot_c >> 11) & 0x1Fu) - r0;
    float dg = (float)((bot_c >> 5) & 0x3Fu) - g0;
    float db = (float)(bot_c & 0x1Fu) - b0;
    float inv_h = (gradient_h > 1u) ? (1.0f / (float)(gradient_h - 1u)) : 0.0f;

    uint16_t *base = (uint16_t *)(uintptr_t)fb;
    for (uint32_t row = 0u; row < h; ++row) {
        float t = (float)(gradient_y + row) * inv_h;
        float rf = r0 + dr * t;
        float gf = g0 + dg * t;
        float bf = b0 + db * t;
        int32_t r_base = (int32_t)rf;
        int32_t g_base = (int32_t)gf;
        int32_t b_base = (int32_t)bf;
        uint32_t r_frac = (uint32_t)((rf - (float)r_base) * 16.0f);
        uint32_t g_frac = (uint32_t)((gf - (float)g_base) * 16.0f);
        uint32_t b_frac = (uint32_t)((bf - (float)b_base) * 16.0f);

        const uint8_t *brow = &bayer4[((y + row) & 3u) * 4u];
        uint16_t pat[4];
        for (uint32_t k = 0u; k < 4u; ++k) {
            uint32_t th = brow[k];
            uint32_t rr = (uint32_t)r_base + ((r_frac > th) ? 1u : 0u);
            uint32_t rg = (uint32_t)g_base + ((g_frac > th) ? 1u : 0u);
            uint32_t rb = (uint32_t)b_base + ((b_frac > th) ? 1u : 0u);
            if (rr > 31u) rr = 31u;
            if (rg > 63u) rg = 63u;
            if (rb > 31u) rb = 31u;
            pat[k] = safe_565((uint16_t)((rr << 11) | (rg << 5) | rb));
        }

        uint16_t *dst = base + (y + row) * (uint32_t)DISPLAY_W + x;
        uint32_t c0 = x & 3u;
        for (uint32_t i = 0u; i < w; ++i)
            dst[i] = pat[(c0 + i) & 3u];
    }
}

void vfp_fill_grad_v(uint32_t fb, uint32_t x, uint32_t y, uint32_t w, uint32_t h,
                     uint16_t top_c, uint16_t bot_c)
{
    if (y >= (uint32_t)DISPLAY_H)
        return;
    if (h > (uint32_t)DISPLAY_H - y)
        h = (uint32_t)DISPLAY_H - y;
    vfp_fill_grad_v_at(fb, x, y, w, h, 0u, h, top_c, bot_c);
}

void vfp_fill_grad_v_slice(uint32_t fb, uint32_t x, uint32_t y,
                           uint32_t w, uint32_t h, uint16_t top_c,
                           uint16_t bot_c, uint32_t gradient_h)
{
    vfp_fill_grad_v_at(fb, x, y, w, h, y, gradient_h, top_c, bot_c);
}

static void blend_span(uint16_t *fb, int32_t x0, int32_t x1, int32_t py,
                       uint16_t color, uint8_t alpha)
{
    if (py < 0 || py >= DISPLAY_H) return;
    if (x0 < 0) x0 = 0;
    if (x1 > DISPLAY_W) x1 = DISPLAY_W;
    if (x0 >= x1) return;
    uint16_t *row = fb + py * DISPLAY_W;
    if (alpha == 255u) {
        uint16_t c = safe_565(color);
        for (int32_t px = x0; px < x1; ++px)
            row[px] = c;
    } else {
        for (int32_t px = x0; px < x1; ++px)
            row[px] = blend_565(row[px], color, alpha);
    }
}

void vfp_fill_rrect_aa(uint32_t fb, int32_t x, int32_t y, int32_t w, int32_t h,
                       int32_t r, uint16_t color, uint8_t alpha)
{
    if (fb == 0u || w <= 0 || h <= 0 || alpha == 0u) return;
    if (r < 0) r = 0;
    if (r * 2 > w) r = w / 2;
    if (r * 2 > h) r = h / 2;

    uint16_t *p = (uint16_t *)(uintptr_t)fb;
    if (r <= 1) {
        for (int32_t row = y; row < y + h; ++row)
            blend_span(p, x, x + w, row, color, alpha);
        return;
    }

    for (int32_t row = y + r; row < y + h - r; ++row)
        blend_span(p, x, x + w, row, color, alpha);
    for (int32_t row = y; row < y + r; ++row)
        blend_span(p, x + r, x + w - r, row, color, alpha);
    for (int32_t row = y + h - r; row < y + h; ++row)
        blend_span(p, x + r, x + w - r, row, color, alpha);

    float rf = (float)r - 0.5f;
    for (int32_t dy = 0; dy < r; ++dy) {
        float fy = (float)(r - 1 - dy) + 0.5f;
        float fy2 = fy * fy;
        int32_t py_top = y + dy;
        int32_t py_bot = y + h - 1 - dy;
        for (int32_t dx = 0; dx < r; ++dx) {
            float fx = (float)(r - 1 - dx) + 0.5f;
            float dist = hw_sqrtf(fx * fx + fy2);
            float cov = rf + 0.65f - dist;
            if (cov <= 0.0f) continue;
            if (cov > 1.0f) cov = 1.0f;
            uint8_t a = (uint8_t)((float)alpha * cov + 0.5f);
            if (a == 0u) continue;

            int32_t px_l = x + dx;
            int32_t px_r = x + w - 1 - dx;
            if (py_top >= 0 && py_top < DISPLAY_H) {
                if (px_l >= 0 && px_l < DISPLAY_W)
                    p[py_top * DISPLAY_W + px_l] = blend_565(p[py_top * DISPLAY_W + px_l], color, a);
                if (px_r >= 0 && px_r < DISPLAY_W)
                    p[py_top * DISPLAY_W + px_r] = blend_565(p[py_top * DISPLAY_W + px_r], color, a);
            }
            if (py_bot >= 0 && py_bot < DISPLAY_H) {
                if (px_l >= 0 && px_l < DISPLAY_W)
                    p[py_bot * DISPLAY_W + px_l] = blend_565(p[py_bot * DISPLAY_W + px_l], color, a);
                if (px_r >= 0 && px_r < DISPLAY_W)
                    p[py_bot * DISPLAY_W + px_r] = blend_565(p[py_bot * DISPLAY_W + px_r], color, a);
            }
        }
    }
}

/* iOS frosted glass rounded panel: fast in-place separable box blur + translucent tint + top specular rim */
void vfp_frosted_rrect(uint32_t fb, int32_t x, int32_t y, int32_t w, int32_t h,
                       int32_t r, uint16_t tint, uint8_t alpha)
{
    if (fb == 0u || w <= 4 || h <= 4) return;
    int32_t x0 = (x < 2) ? 2 : x;
    int32_t y0 = (y < 2) ? 2 : y;
    int32_t x1 = (x + w > DISPLAY_W - 2) ? (DISPLAY_W - 2) : (x + w);
    int32_t y1 = (y + h > DISPLAY_H - 2) ? (DISPLAY_H - 2) : (y + h);
    uint16_t *p = (uint16_t *)(uintptr_t)fb;

    /* Fast horizontal 3-tap blur inside interior box (safe on cacheable B0 offscreen FB) */
    for (int32_t py = y0 + 2; py < y1 - 2; ++py) {
        uint16_t *row = p + py * DISPLAY_W;
        for (int32_t px = x0 + 2; px < x1 - 2; ++px) {
            uint16_t c0 = row[px - 2], c1 = row[px], c2 = row[px + 2];
            uint32_t rr = (((c0 >> 11) & 0x1Fu) + ((c1 >> 11) & 0x1Fu) * 2u + ((c2 >> 11) & 0x1Fu)) >> 2;
            uint32_t rg = (((c0 >> 5) & 0x3Fu) + ((c1 >> 5) & 0x3Fu) * 2u + ((c2 >> 5) & 0x3Fu)) >> 2;
            uint32_t rb = ((c0 & 0x1Fu) + (c1 & 0x1Fu) * 2u + (c2 & 0x1Fu)) >> 2;
            row[px] = safe_565((uint16_t)((rr << 11) | (rg << 5) | rb));
        }
    }

    /* Translucent glass fill */
    vfp_fill_rrect_aa(fb, x, y, w, h, r, tint, alpha);

    /* Subtle iOS 1px top specular highlight along straight top edge */
    if (y >= 0 && y < DISPLAY_H && w > r * 2) {
        blend_span(p, x + r, x + w - r, y, 0xFFFFu, 52u);
    }
    if (y + h - 1 >= 0 && y + h - 1 < DISPLAY_H && w > r * 2) {
        blend_span(p, x + r, x + w - r, y + h - 1, 0x0841u, 70u);
    }
}

void vfp_fill_circle_aa(uint32_t fb, int32_t cx_q8, int32_t cy_q8, int32_t r_q8,
                        uint16_t color, uint8_t alpha)
{
    if (fb == 0u || r_q8 <= 0 || alpha == 0u) return;
    float cx = (float)cx_q8 * (1.0f / 256.0f);
    float cy = (float)cy_q8 * (1.0f / 256.0f);
    float r = (float)r_q8 * (1.0f / 256.0f);

    int32_t x0 = (int32_t)(cx - r - 1.5f);
    int32_t x1 = (int32_t)(cx + r + 2.5f);
    int32_t y0 = (int32_t)(cy - r - 1.5f);
    int32_t y1 = (int32_t)(cy + r + 2.5f);
    if (x0 < 0) x0 = 0;
    if (y0 < 0) y0 = 0;
    if (x1 > DISPLAY_W) x1 = DISPLAY_W;
    if (y1 > DISPLAY_H) y1 = DISPLAY_H;

    uint16_t *p = (uint16_t *)(uintptr_t)fb;
    float r_outer = r + 0.65f;
    float r_outer2 = r_outer * r_outer;

    for (int32_t py = y0; py < y1; ++py) {
        float dy = ((float)py + 0.5f) - cy;
        float dy2 = dy * dy;
        uint16_t *row = p + py * DISPLAY_W;
        for (int32_t px = x0; px < x1; ++px) {
            float dx = ((float)px + 0.5f) - cx;
            float d2 = dx * dx + dy2;
            if (d2 >= r_outer2) continue;
            float dist = hw_sqrtf(d2);
            float cov = (r_outer - dist) * (1.0f / 1.30f);
            if (cov <= 0.0f) continue;
            if (cov > 1.0f) cov = 1.0f;
            uint8_t a = (cov >= 1.0f) ? alpha : (uint8_t)((float)alpha * cov + 0.5f);
            if (a != 0u)
                row[px] = blend_565(row[px], color, a);
        }
    }
}

#define ICON_FAST_MAX 128u

/* Same superellipse edge as the general path, evaluated for a left-half column. */
static uint32_t icon_corner_q8(uint32_t lx, float step, float ny4)
{
    float nx = 1.0f - ((float)lx + 0.5f) * step;
    float nx2 = nx * nx;
    float cov = (1.08f - (nx2 * nx2 + ny4)) * 5.0f;
    if (cov <= 0.0f) return 0u;
    if (cov >= 1.0f) return 256u;
    return (uint32_t)(cov * 256.0f);
}

/* Source index and 5-bit weight of the next sample for each output pixel. */
static void icon_axis(uint8_t *index, uint8_t *weight, uint32_t size)
{
    const uint32_t den = 2u * size;
    int32_t at = (int32_t)FXA_ICON_W - (int32_t)size;
    uint32_t pos = 0u;
    for (uint32_t i = 0u; i < size; ++i, at += (int32_t)(2u * FXA_ICON_W)) {
        while (at >= (int32_t)den) {
            at -= (int32_t)den;
            ++pos;
        }
        index[i] = (uint8_t)pos;
        weight[i] = (at <= 0 || pos + 1u >= FXA_ICON_W) ? 0u : (uint8_t)((uint32_t)at * 32u / den);
    }
}

static inline uint32_t lerp_wide(uint32_t a, uint32_t b, uint32_t w)
{
    return ((a * (32u - w) + b * w + 0x02008010u) >> 5) & 0x07E0F81Fu;
}

/* Square bilinear icon in fixed point; only edge pixels evaluate the corner curve. */
static void icon_blit_fast(uint32_t fb, int32_t dst_x, int32_t dst_y, uint32_t size,
                           const uint16_t *rgb, const uint8_t *a8, uint32_t round_corners)
{
    uint8_t index[ICON_FAST_MAX], weight[ICON_FAST_MAX];
    uint32_t row_rgb[FXA_ICON_W + 1u];
    uint16_t row_a[FXA_ICON_W + 1u];
    const float step = 2.0f / (float)size;
    icon_axis(index, weight, size);
    for (uint32_t ly = 0u; ly < size; ++ly) {
        const uint32_t y0 = index[ly], wy = weight[ly];
        const uint32_t y1 = (y0 + 1u < FXA_ICON_H) ? y0 + 1u : y0;
        const uint16_t *c0 = rgb + y0 * FXA_ICON_W, *c1 = rgb + y1 * FXA_ICON_W;
        const uint8_t *a0 = a8 + y0 * FXA_ICON_W, *a1 = a8 + y1 * FXA_ICON_W;
        for (uint32_t i = 0u; i < FXA_ICON_W; ++i) {
            uint32_t top = (c0[i] | ((uint32_t)c0[i] << 16)) & 0x07E0F81Fu;
            uint32_t bottom = (c1[i] | ((uint32_t)c1[i] << 16)) & 0x07E0F81Fu;
            row_rgb[i] = lerp_wide(top, bottom, wy);
            row_a[i] = (uint16_t)(a0[i] * (32u - wy) + a1[i] * wy);
        }
        row_rgb[FXA_ICON_W] = row_rgb[FXA_ICON_W - 1u];
        row_a[FXA_ICON_W] = row_a[FXA_ICON_W - 1u];
        uint16_t *dst = (uint16_t *)(uintptr_t)fb + (dst_y + (int32_t)ly) * DISPLAY_W + dst_x;
        float ny = ((float)ly + 0.5f) * step - 1.0f;
        float ny2 = ny * ny, ny4 = ny2 * ny2;
        uint32_t first = 0u, solid = 0u;
        if (round_corners != 0u) {
            while (first < size / 2u && icon_corner_q8(first, step, ny4) == 0u) ++first;
            solid = first;
            while (solid < size / 2u && icon_corner_q8(solid, step, ny4) < 256u) ++solid;
        }
        for (uint32_t lx = first; lx < size - first; ++lx) {
            const uint32_t x0 = index[lx], wx = weight[lx];
            uint32_t a = (row_a[x0] * (32u - wx) + row_a[x0 + 1u] * wx + 512u) >> 10;
            uint32_t mirrored = (lx < size / 2u) ? lx : size - 1u - lx;
            if (mirrored < solid)
                a = (a * icon_corner_q8(mirrored, step, ny4)) >> 8;
            if (a == 0u) continue;
            uint32_t wide = lerp_wide(row_rgb[x0], row_rgb[x0 + 1u], wx);
            uint16_t color = safe_565((uint16_t)(wide | (wide >> 16)));
            dst[lx] = (a >= 255u) ? color : blend_565(dst[lx], color, (uint8_t)a);
        }
    }
}

/* iOS squircle (superellipse n=4) bilinear-scaled icon blit with press brightness dimming */
void vfp_blit_icon_scaled(uint32_t fb, int32_t dst_x, int32_t dst_y,
                          int32_t dst_w, int32_t dst_h,
                          const uint16_t *src_rgb565, const uint8_t *src_a8,
                          uint8_t global_alpha, int32_t corner_r, uint16_t brightness_q8)
{
    if (fb == 0u || dst_w <= 0 || dst_h <= 0 || global_alpha == 0u || !src_rgb565 || !src_a8)
        return;

    if (dst_w == dst_h && dst_w <= (int32_t)ICON_FAST_MAX && global_alpha == 255u &&
        brightness_q8 == 256u && dst_x >= 0 && dst_y >= 0 &&
        dst_x + dst_w <= DISPLAY_W && dst_y + dst_h <= DISPLAY_H) {
        icon_blit_fast(fb, dst_x, dst_y, (uint32_t)dst_w, src_rgb565, src_a8, corner_r > 1 ? 1u : 0u);
        return;
    }

    int32_t x0 = (dst_x < 0) ? 0 : dst_x;
    int32_t y0 = (dst_y < 0) ? 0 : dst_y;
    int32_t x1 = (dst_x + dst_w > DISPLAY_W) ? DISPLAY_W : (dst_x + dst_w);
    int32_t y1 = (dst_y + dst_h > DISPLAY_H) ? DISPLAY_H : (dst_y + dst_h);
    if (x0 >= x1 || y0 >= y1) return;

    uint16_t *p = (uint16_t *)(uintptr_t)fb;
    float sx_step = (float)FXA_ICON_W / (float)dst_w;
    float sy_step = (float)FXA_ICON_H / (float)dst_h;
    float half_w = (float)dst_w * 0.5f;
    float half_h = (float)dst_h * 0.5f;
    float inv_hw = 1.0f / half_w;
    float inv_hh = 1.0f / half_h;
    float bright = (float)brightness_q8 * (1.0f / 256.0f);
    float ga_f = (float)global_alpha * (1.0f / 255.0f);

    for (int32_t py = y0; py < y1; ++py) {
        int32_t ly = py - dst_y;
        float ny = ((float)ly + 0.5f - half_h) * inv_hh;
        if (ny < 0.0f) ny = -ny;
        float ny2 = ny * ny;
        float ny4 = ny2 * ny2;

        float sy_f = ((float)ly + 0.5f) * sy_step - 0.5f;
        if (sy_f < 0.0f) sy_f = 0.0f;
        if (sy_f > (float)(FXA_ICON_H - 1u)) sy_f = (float)(FXA_ICON_H - 1u);
        int32_t iy = (int32_t)sy_f;
        int32_t iy1 = (iy + 1 < (int32_t)FXA_ICON_H) ? (iy + 1) : iy;
        float wy = sy_f - (float)iy;
        float iwy = 1.0f - wy;

        uint16_t *dst_row = p + py * DISPLAY_W;
        for (int32_t px = x0; px < x1; ++px) {
            int32_t lx = px - dst_x;
            float corner_cov = 1.0f;
            if (corner_r > 1) {
                float nx = ((float)lx + 0.5f - half_w) * inv_hw;
                if (nx < 0.0f) nx = -nx;
                float nx2 = nx * nx;
                float s4 = nx2 * nx2 + ny4;
                /* Smooth AA superellipse edge around s4 == 1.0 */
                if (s4 > 1.08f) continue;
                if (s4 > 0.88f) {
                    corner_cov = (1.08f - s4) * 5.0f;
                    if (corner_cov > 1.0f) corner_cov = 1.0f;
                }
            }

            float sx_f = ((float)lx + 0.5f) * sx_step - 0.5f;
            if (sx_f < 0.0f) sx_f = 0.0f;
            if (sx_f > (float)(FXA_ICON_W - 1u)) sx_f = (float)(FXA_ICON_W - 1u);
            int32_t ix = (int32_t)sx_f;
            int32_t ix1 = (ix + 1 < (int32_t)FXA_ICON_W) ? (ix + 1) : ix;
            float wx = sx_f - (float)ix;
            float iwx = 1.0f - wx;

            uint32_t i00 = (uint32_t)iy * FXA_ICON_W + (uint32_t)ix;
            uint32_t i10 = (uint32_t)iy * FXA_ICON_W + (uint32_t)ix1;
            uint32_t i01 = (uint32_t)iy1 * FXA_ICON_W + (uint32_t)ix;
            uint32_t i11 = (uint32_t)iy1 * FXA_ICON_W + (uint32_t)ix1;

            float w00 = iwx * iwy, w10 = wx * iwy, w01 = iwx * wy, w11 = wx * wy;
            float a_f = (float)src_a8[i00] * w00 + (float)src_a8[i10] * w10 +
                        (float)src_a8[i01] * w01 + (float)src_a8[i11] * w11;
            uint8_t eff_a = (uint8_t)(a_f * ga_f * corner_cov + 0.5f);
            if (eff_a == 0u) continue;

            uint16_t c00 = src_rgb565[i00], c10 = src_rgb565[i10];
            uint16_t c01 = src_rgb565[i01], c11 = src_rgb565[i11];
            float rf = ((float)((c00 >> 11) & 0x1Fu) * w00 + (float)((c10 >> 11) & 0x1Fu) * w10 +
                        (float)((c01 >> 11) & 0x1Fu) * w01 + (float)((c11 >> 11) & 0x1Fu) * w11) * bright;
            float gf = ((float)((c00 >> 5) & 0x3Fu) * w00 + (float)((c10 >> 5) & 0x3Fu) * w10 +
                        (float)((c01 >> 5) & 0x3Fu) * w01 + (float)((c11 >> 5) & 0x3Fu) * w11) * bright;
            float bf = ((float)(c00 & 0x1Fu) * w00 + (float)(c10 & 0x1Fu) * w10 +
                        (float)(c01 & 0x1Fu) * w01 + (float)(c11 & 0x1Fu) * w11) * bright;

            uint32_t rr = (uint32_t)(rf + 0.5f);
            uint32_t rg = (uint32_t)(gf + 0.5f);
            uint32_t rb = (uint32_t)(bf + 0.5f);
            if (rr > 31u) rr = 31u;
            if (rg > 63u) rg = 63u;
            if (rb > 31u) rb = 31u;
            dst_row[px] = blend_565(dst_row[px], safe_565((uint16_t)((rr << 11) | (rg << 5) | rb)), eff_a);
        }
    }
}

void vfp_spring_step(int32_t *pos_q8, int32_t *vel_q8, int32_t target_q8,
                     int32_t stiffness_q8, int32_t damping_q8)
{
    float p = (float)(*pos_q8) * (1.0f / 256.0f);
    float v = (float)(*vel_q8) * (1.0f / 256.0f);
    float tgt = (float)target_q8 * (1.0f / 256.0f);
    float k = (float)stiffness_q8 * (1.0f / 256.0f);
    float d = (float)damping_q8 * (1.0f / 256.0f);

    float force = (tgt - p) * k;
    v = (v + force) * d;
    p = p + v;

    *pos_q8 = (int32_t)(p * 256.0f);
    *vel_q8 = (int32_t)(v * 256.0f);
}

void vfp_ease_in_out_q16(uint32_t step, uint32_t total, uint32_t *out_q16)
{
    if (total == 0u || step >= total) {
        *out_q16 = 65536u;
        return;
    }
    float e = vfp_ease_cubic((float)step / (float)total);
    int32_t val = (int32_t)(e * 65536.0f + 0.5f);
    if (val < 0) val = 0;
    if (val > 65536) val = 65536;
    *out_q16 = (uint32_t)val;
}

void vfp_splash_dot_pos(uint32_t dot_idx, uint32_t num_dots,
                        uint32_t frame, uint32_t total_frames,
                        int32_t cx, int32_t cy, int32_t radius,
                        int32_t *out_x_q8, int32_t *out_y_q8, uint8_t *out_alpha)
{
    if (total_frames == 0u) total_frames = 1u;
    float base_t = (float)frame / (float)total_frames;
    float t = base_t * 2.2f - (float)dot_idx * 0.085f;
    while (t < 0.0f) t += 1.0f;
    while (t >= 1.0f) t -= 1.0f;

    float eased = vfp_ease_cubic(t);
    float angle = 1.57079633f + eased * TWO_PI_F;
    float x = (float)cx + (float)radius * vfp_cosf(angle);
    float y = (float)cy + (float)radius * vfp_sinf(angle);

    *out_x_q8 = (int32_t)(x * 256.0f);
    *out_y_q8 = (int32_t)(y * 256.0f);

    float fade = 1.0f;
    if (frame < 4u)
        fade = (float)(frame + 1u) / 5.0f;
    else if (frame + 5u > total_frames)
        fade = (float)(total_frames - frame) / 5.0f;
    if (fade < 0.15f) fade = 0.15f;
    float trail = 1.0f - (float)dot_idx / (float)(num_dots + 2u) * 0.45f;
    int32_t a = (int32_t)(255.0f * fade * trail + 0.5f);
    if (a < 24) a = 24;
    if (a > 255) a = 255;
    *out_alpha = (uint8_t)a;
}

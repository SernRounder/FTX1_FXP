#include <stdint.h>
#include "fsx_api.h"

#define W 800
#define H 480
#define PI_F     3.14159265f
#define TWO_PI_F 6.28318530f

static float a_sinf(float x)
{
    while (x > PI_F) x -= TWO_PI_F;
    while (x < -PI_F) x += TWO_PI_F;
    float x2 = x * x;
    return x * (1.0f - x2 * (0.16666667f - x2 * (0.00833333f - x2 * 0.00019841f)));
}

static float a_cosf(float x)
{
    return a_sinf(x + 1.57079633f);
}

/* Distinct alternative iOS-styled splash: warm obsidian/amber radar sweep + frosted card */
__attribute__((noinline))
static void render_alt_vfp(const fsx_api_t *api, uint32_t fb, uint32_t frame, uint32_t total)
{
    api->fill_grad_v(fb, 0u, 0u, W, H, 0x1862u, 0x0821u);

    const char *title = "FTX-1 OS";
    int32_t tw = (int32_t)api->measure_text_aa(title, FXF_SIZE_MEDIUM);
    api->draw_text_aa(fb, (W - tw) / 2, 26, title, 0xFFE0u, FXF_SIZE_MEDIUM);

    /* Radar rings inside frosted circular feel */
    api->fill_circle_aa(fb, 400 * 256, 175 * 256, 86 * 256, 0x4163u, 115u);
    api->fill_circle_aa(fb, 400 * 256, 175 * 256, 78 * 256, 0x1061u, 255u);
    api->fill_circle_aa(fb, 400 * 256, 175 * 256, 52 * 256, 0x3942u, 130u);
    api->fill_circle_aa(fb, 400 * 256, 175 * 256, 48 * 256, 0x1061u, 255u);

    float base_ang = (float)frame * 0.24f;
    for (uint32_t s = 0u; s < 6u; ++s) {
        float ang = base_ang - (float)s * 0.14f;
        uint8_t a = (uint8_t)(240u - s * 34u);
        for (uint32_t r = 18u; r <= 72u; r += 18u) {
            float rx = 400.0f + (float)r * a_cosf(ang);
            float ry = 175.0f + (float)r * a_sinf(ang);
            api->fill_circle_aa(fb, (int32_t)(rx * 256.0f), (int32_t)(ry * 256.0f),
                                4 * 256, 0xFD40u, a);
        }
    }
    api->fill_circle_aa(fb, 400 * 256, 175 * 256, 7 * 256, 0xFFE0u, 255u);

    /* Spectrum bars inside frosted pill */
    api->frosted_rrect(fb, 218, 280, 364, 66, 16, 0x28E2u, 120u);
    for (uint32_t i = 0u; i < 16u; ++i) {
        float v = 0.5f + 0.5f * a_sinf((float)frame * 0.35f + (float)i * 0.45f);
        uint32_t bh = 10u + (uint32_t)(v * 38.0f);
        uint32_t bx = 240u + i * 20u;
        api->fill_rrect_aa(fb, (int32_t)bx, (int32_t)(334u - bh), 12, (int32_t)bh, 4, 0xFD20u, 235u);
    }

    const char *sub = "替代动画演示 (SPLASH-ALT)";
    const char *hint = "轻触跳过 | 可替换 SD 启动动画";
    int32_t sw = (int32_t)api->measure_text_aa(sub, FXF_SIZE_MEDIUM);
    int32_t hw = (int32_t)api->measure_text_aa(hint, FXF_SIZE_SMALL);
    api->draw_text_aa(fb, (W - sw) / 2, 356, sub, 0xFD40u, FXF_SIZE_MEDIUM);

    api->fill_rrect_aa(fb, 200, 396, 400, 14, 7, 0x2945u, 255u);
    uint32_t pw = (uint32_t)(((float)(frame + 1u) / (float)total) * 392.0f);
    if (pw < 14u) pw = 14u;
    api->fill_rrect_aa(fb, 204, 399, (int32_t)pw, 8, 4, 0xFFE0u, 255u);

    api->draw_text_aa(fb, (W - hw) / 2, 440, hint, 0xC618u, FXF_SIZE_SMALL);
}

static void render_alt_int(const fsx_api_t *api, uint32_t fb, uint32_t frame)
{
    api->fill_rect(fb, 0u, 0u, W, H, 0x1041u);
    api->draw_text_aa(fb, 340, 140, "FTX-1 OS", 0xFFE0u, FXF_SIZE_MEDIUM);
    api->fill_rect(fb, 200u, 396u, 400u, 14u, 0x2945u);
    api->fill_rect(fb, 204u, 399u, (frame + 1u) * 10u, 8u, 0xFFE0u);
    api->draw_text_aa(fb, 290, 440, "轻触跳过 | 可替换 SD 启动动画", 0xC618u, FXF_SIZE_SMALL);
}

__attribute__((section(".text.fxa_entry"), used))
void fxa_entry(const fsx_api_t *api)
{
    int32_t tx = 0, ty = 0;
    uint32_t off_fb;
    const uint32_t total_frames = 36u;

    if (!api || api->api_version < 3u)
        return;

    off_fb = api->get_offscreen_fb();
    for (uint32_t f = 0u; f < total_frames; ++f) {
        uint32_t back = api->get_back_fb();
        uint32_t draw_fb = (off_fb != 0u) ? off_fb : back;

        if (api->vfp_enabled != 0u)
            render_alt_vfp(api, draw_fb, f, total_frames);
        else
            render_alt_int(api, draw_fb, f);

        if (off_fb != 0u)
            api->blit_rect(back, (const uint16_t *)(uintptr_t)off_fb, 0u, 0u, W, H, W);

        api->flip();

        if (f >= 6u && api->poll_touch(&tx, &ty) != 0u)
            return;
        api->delay_ticks(4);
    }
}

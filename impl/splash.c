#include <stdint.h>
#include "fsx_api.h"

#define W 800
#define H 480
#define PI_F     3.14159265f
#define TWO_PI_F 6.28318530f

static float s_sinf(float x)
{
    while (x > PI_F) x -= TWO_PI_F;
    while (x < -PI_F) x += TWO_PI_F;
    float x2 = x * x;
    return x * (1.0f - x2 * (0.16666667f - x2 * (0.00833333f - x2 * 0.00019841f)));
}

static float s_cosf(float x)
{
    return s_sinf(x + 1.57079633f);
}

static float ease_io(float t)
{
    if (t <= 0.0f) return 0.0f;
    if (t >= 1.0f) return 1.0f;
    if (t < 0.5f) return 4.0f * t * t * t;
    float u = -2.0f * t + 2.0f;
    return 1.0f - (u * u * u) * 0.5f;
}

/* iOS-styled FTX-1 original emblem + Win11-style chasing variable-speed dot ring */
__attribute__((noinline))
static void render_splash_frame_vfp(const fsx_api_t *api, uint32_t fb, uint32_t frame, uint32_t total)
{
    /* Dithered midnight-indigo gradient (zero RGB565 banding) */
    api->fill_grad_v(fb, 0u, 0u, W, H, 0x0843u, 0x10E7u);

    /* Ambient cyan glow behind frosted glass emblem */
    api->fill_circle_aa(fb, 400 * 256, 168 * 256, 94 * 256, 0x0398u, 48u);
    api->fill_circle_aa(fb, 400 * 256, 168 * 256, 68 * 256, 0x051Du, 64u);

    /* iOS frosted glass squircle emblem card */
    api->frosted_rrect(fb, 342, 110, 116, 116, 28, 0x218Bu, 165u);
    api->fill_rrect_aa(fb, 350, 118, 100, 100, 22, 0x08C5u, 220u);

    /* Original pulsing radio wave core (no third-party logos) */
    float pulse = 0.5f + 0.5f * s_sinf((float)frame * 0.28f);
    uint8_t core_a = (uint8_t)(195.0f + 60.0f * pulse);
    api->fill_circle_aa(fb, 400 * 256, 168 * 256, (int32_t)((30.0f + 2.5f * pulse) * 256.0f), 0x055Au, 65u);
    api->fill_circle_aa(fb, 400 * 256, 168 * 256, 20 * 256, 0x06BFu, 105u);
    api->fill_circle_aa(fb, 400 * 256, 168 * 256, 8 * 256, 0x07FFu, core_a);

    api->fill_circle_aa(fb, 370 * 256, 168 * 256, 4 * 256, 0x7FFFu, 220u);
    api->fill_circle_aa(fb, 430 * 256, 168 * 256, 4 * 256, 0x7FFFu, 220u);
    api->fill_circle_aa(fb, 400 * 256, 138 * 256, 4 * 256, 0x7FFFu, 220u);
    api->fill_circle_aa(fb, 400 * 256, 198 * 256, 4 * 256, 0x7FFFu, 220u);

    /* Smooth antialiased title & subtitle (centered via measure_text_aa) */
    const char *title = "FTX-1";
    const char *sub = "APP PLATFORM";
    int32_t tw = (int32_t)api->measure_text_aa(title, FXF_SIZE_LARGE);
    int32_t sw = (int32_t)api->measure_text_aa(sub, FXF_SIZE_MEDIUM);
    api->draw_text_aa(fb, (W - tw) / 2, 240, title, 0xFFFFu, FXF_SIZE_LARGE);
    api->draw_text_aa(fb, (W - sw) / 2, 294, sub, 0x7FFFu, FXF_SIZE_MEDIUM);

    /* Win11-style chasing variable-speed AA dot ring */
    const uint32_t num_dots = 5u;
    const float cx = 400.0f, cy = 372.0f, rad = 22.0f;
    float base_t = (float)frame / (float)total;

    for (uint32_t d = 0u; d < num_dots; ++d) {
        float t = base_t * 2.1f - (float)d * 0.085f;
        while (t < 0.0f) t += 1.0f;
        while (t >= 1.0f) t -= 1.0f;
        float e = ease_io(t);
        float ang = 1.57079633f + e * TWO_PI_F;
        float dx = cx + rad * s_cosf(ang);
        float dy = cy + rad * s_sinf(ang);
        uint8_t alpha = (uint8_t)(250.0f * (1.0f - (float)d * 0.12f));
        float dr = 4.6f - (float)d * 0.35f;
        api->fill_circle_aa(fb, (int32_t)(dx * 256.0f), (int32_t)(dy * 256.0f),
                            (int32_t)(dr * 256.0f), 0xFFFFu, alpha);
    }

}

static void render_splash_frame_int(const fsx_api_t *api, uint32_t fb, uint32_t frame)
{
    api->fill_rect(fb, 0u, 0u, W, H, 0x0843u);
    api->fill_rrect_aa(fb, 342, 110, 116, 116, 24, 0x18E7u, 255u);
    api->draw_text_aa(fb, 340, 240, "FTX-1", 0xFFFFu, FXF_SIZE_LARGE);
    api->draw_text_aa(fb, 336, 294, "APP PLATFORM", 0x7FFFu, FXF_SIZE_MEDIUM);
    for (uint32_t d = 0u; d < 5u; ++d) {
        uint32_t x = 356u + ((frame * 6u + d * 18u) % 88u);
        api->fill_rect(fb, x, 370u, 8u, 8u, 0xFFFFu);
    }
}

__attribute__((section(".text.fxa_entry"), used))
void fxa_entry(const fsx_api_t *api)
{
    uint32_t off_fb;
    const uint32_t total_frames = 36u;

    if (!api || api->api_version < 3u)
        return;

    off_fb = api->get_offscreen_fb();
    for (uint32_t f = 0u; f < total_frames; ++f) {
        uint32_t back = api->get_back_fb();
        uint32_t draw_fb = (off_fb != 0u) ? off_fb : back;

        if (api->vfp_enabled != 0u)
            render_splash_frame_vfp(api, draw_fb, f, total_frames);
        else
            render_splash_frame_int(api, draw_fb, f);

        if (off_fb != 0u)
            api->blit_rect(back, (const uint16_t *)(uintptr_t)off_fb, 0u, 0u, W, H, W);

        api->flip();

        api->delay_ticks(4);
    }
}

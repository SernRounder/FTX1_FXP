#include <stdint.h>
#include "fsx_api.h"

#define W 800
#define H 480
#define PI_F     3.14159265f
#define TWO_PI_F 6.28318530f

#define SH_TEXT_UI 3u /* shell size: 14 px font at 2x, see fsx_shell_abi.h */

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

static void render_exit_frame_vfp(const fsx_api_t *api, uint32_t fb, uint32_t frame, uint32_t total)
{
    float p = (float)frame / (float)(total > 1u ? total - 1u : 1u);
    float e = ease_io(p);
    float fade = 1.0f - e * 0.65f;

    api->fill_grad_v(fb, 0u, 0u, W, H, 0x0843u, 0x10C6u);

    /* Contracting ambient teal halo & frosted squircle */
    int32_t halo_r = (int32_t)((92.0f - 46.0f * e) * 256.0f);
    int32_t box_sz = (int32_t)(116.0f - 42.0f * e);
    int32_t box_xy_x = (W - box_sz) / 2;
    int32_t box_xy_y = 168 - box_sz / 2;
    int32_t rad = (int32_t)(28.0f - 10.0f * e);

    api->fill_circle_aa(fb, 400 * 256, 168 * 256, halo_r, 0x04E9u, (uint8_t)(72.0f * fade));
    api->frosted_rrect(fb, box_xy_x, box_xy_y, box_sz, box_sz, rad, 0x1948u, (uint8_t)(180.0f * fade));
    api->fill_rrect_aa(fb, box_xy_x + 8, box_xy_y + 8, box_sz - 16, box_sz - 16,
                       rad > 6 ? rad - 6 : 4, 0x08C5u, (uint8_t)(220.0f * fade));
    api->fill_circle_aa(fb, 400 * 256, 168 * 256, (int32_t)((18.0f - 10.0f * e) * 256.0f),
                        0x07E0u, (uint8_t)(230.0f * fade));

    const char *title = "返回电台";
    const char *sub = "RESTORING RADIO STATE";
    int32_t tw = (int32_t)api->measure_text_aa(title, SH_TEXT_UI);
    int32_t sw = (int32_t)api->measure_text_aa(sub, SH_TEXT_UI);
    api->draw_text_aa(fb, (W - tw) / 2, 236, title, 0xFFFFu, SH_TEXT_UI);
    api->draw_text_aa(fb, (W - sw) / 2, 276, sub, 0x07FFu, SH_TEXT_UI);

    /* Reverse-chasing AA dot ring */
    const uint32_t num_dots = 5u;
    const float cx = 400.0f, cy = 356.0f, r_ring = 20.0f;
    for (uint32_t d = 0u; d < num_dots; ++d) {
        float t = p * 2.0f - (float)d * 0.085f;
        while (t < 0.0f) t += 1.0f;
        while (t >= 1.0f) t -= 1.0f;
        float ang = 1.57079633f - ease_io(t) * TWO_PI_F;
        float dx = cx + r_ring * s_cosf(ang);
        float dy = cy + r_ring * s_sinf(ang);
        uint8_t a = (uint8_t)(245.0f * (1.0f - (float)d * 0.13f));
        float dr = 4.4f - (float)d * 0.35f;
        api->fill_circle_aa(fb, (int32_t)(dx * 256.0f), (int32_t)(dy * 256.0f),
                            (int32_t)(dr * 256.0f), 0x7FFFu, a);
    }

}

static void render_exit_frame_int(const fsx_api_t *api, uint32_t fb, uint32_t frame)
{
    api->fill_rect(fb, 0u, 0u, W, H, 0x0843u);
    api->fill_rrect_aa(fb, 344, 114, 112, 112, 22, 0x1948u, 255u);
    api->draw_text_aa(fb, 344, 236, "返回电台", 0xFFFFu, SH_TEXT_UI);
    api->draw_text_aa(fb, 226, 276, "RESTORING RADIO STATE", 0x07FFu, SH_TEXT_UI);
    for (uint32_t d = 0u; d < 5u; ++d) {
        uint32_t x = 440u - ((frame * 6u + d * 18u) % 88u);
        api->fill_rect(fb, x, 354u, 8u, 8u, 0x7FFFu);
    }
}

__attribute__((section(".text.fxa_entry"), used))
void fxa_entry(const fsx_api_t *api)
{
    uint32_t off_fb;
    const uint32_t total_frames = 20u;

    if (!api || api->api_version < 3u)
        return;

    off_fb = api->get_offscreen_fb();
    for (uint32_t f = 0u; f < total_frames; ++f) {
        uint32_t back = api->get_back_fb();
        uint32_t draw_fb = (off_fb != 0u) ? off_fb : back;

        if (api->vfp_enabled != 0u)
            render_exit_frame_vfp(api, draw_fb, f, total_frames);
        else
            render_exit_frame_int(api, draw_fb, f);

        if (off_fb != 0u)
            api->blit_rect(back, (const uint16_t *)(uintptr_t)off_fb, 0u, 0u, W, H, W);

        api->flip();

        api->delay_ticks(3);
    }
}

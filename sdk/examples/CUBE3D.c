#include <stdint.h>

#include "fsx_v3_api.h"

#define WHITE 0xFFFFu
#define CYAN  0x07FFu
#define BG    0x0821u

static const int16_t sin_q6[16] = {
    0, 25, 46, 59, 64, 59, 46, 25, 0, -25, -46, -59, -64, -59, -46, -25
};

static void line(const fsx_v3_ctx *ctx, uint32_t fb,
                 int32_t x0, int32_t y0, int32_t x1, int32_t y1,
                 uint16_t color)
{
    const int32_t dx = x1 >= x0 ? x1 - x0 : x0 - x1;
    const int32_t sx = x0 < x1 ? 1 : -1;
    const int32_t dy = y1 >= y0 ? y0 - y1 : y1 - y0;
    const int32_t sy = y0 < y1 ? 1 : -1;
    int32_t err = dx + dy;
    for (;;) {
        ctx->gfx.fill_rect(fb, (uint32_t)x0, (uint32_t)y0, 2u, 2u, color);
        if (x0 == x1 && y0 == y1)
            break;
        const int32_t e2 = err * 2;
        if (e2 >= dy) { err += dy; x0 += sx; }
        if (e2 <= dx) { err += dx; y0 += sy; }
    }
}

int app_main(const fsx_v3_ctx *ctx)
{
    if (ctx == 0 || ctx->abi_version != FSX_V3_ABI_VERSION ||
        ctx->struct_size < sizeof(fsx_v3_ctx) || ctx->gfx.canvas_acquire == 0 ||
        ctx->gfx.fill_rect == 0 || ctx->gfx.draw_text_aa == 0 || ctx->gfx.present == 0)
        return FSX_V3_E_INVALID;
    const uint32_t fb = (uint32_t)(uintptr_t)ctx->gfx.canvas_acquire();
    if (fb == 0u)
        return FSX_V3_E_UNSUPPORTED;

    static const int8_t vertex[8][3] = {
        {-1,-1,-1}, {1,-1,-1}, {1,1,-1}, {-1,1,-1},
        {-1,-1,1}, {1,-1,1}, {1,1,1}, {-1,1,1}
    };
    static const uint8_t edge[12][2] = {
        {0,1},{1,2},{2,3},{3,0},{4,5},{5,6},{6,7},{7,4},
        {0,4},{1,5},{2,6},{3,7}
    };
    const uint32_t lang = ctx->sys.lang();
    const char *title = lang == FSX_V3_LANG_ZH ? "CUBE3D 立方体" : "CUBE3D wireframe";
    const char *back = lang == FSX_V3_LANG_ZH ? "返回" : "Back";
    uint32_t phase = 0u;
    while (ctx->sys.exit_requested() == 0u) {
        int32_t px[8], py[8];
        const int32_t s = sin_q6[phase & 15u];
        const int32_t c = sin_q6[(phase + 4u) & 15u];
        ctx->gfx.fill_rect(fb, 0u, 0u, FSX_V3_SCREEN_W, FSX_V3_SCREEN_H, BG);
        ctx->gfx.fill_rect(fb, 0u, 0u, FSX_V3_SCREEN_W, 56u, 0x18E3u);
        ctx->gfx.draw_text_aa(fb, 32, 24, title, CYAN, 1u);
        ctx->gfx.fill_rect(fb, 690u, 6u, 100u, 44u, 0x39E7u);
        ctx->gfx.draw_text_aa(fb, 716, 22, back, WHITE, 0u);
        for (uint32_t i = 0u; i < 8u; ++i) {
            const int32_t x = vertex[i][0] * 62;
            const int32_t y = vertex[i][1] * 62;
            const int32_t z = vertex[i][2] * 62;
            const int32_t xr = (x * c - y * s) >> 6;
            const int32_t yr = (x * s + y * c) >> 6;
            const int32_t zr = (z * c - xr * s) >> 6;
            px[i] = 400 + xr * 2;
            py[i] = 244 + yr * 2 + zr;
        }
        for (uint32_t i = 0u; i < 12u; ++i)
            line(ctx, fb, px[edge[i][0]], py[edge[i][0]],
                 px[edge[i][1]], py[edge[i][1]], WHITE);
        (void)ctx->gfx.present(0u, FSX_V3_SCREEN_H);
        int32_t touch_x = 0, touch_y = 0;
        if (ctx->input.poll_touch != 0 &&
            ctx->input.poll_touch(&touch_x, &touch_y) != 0u &&
            touch_x >= 680 && touch_y < 64)
            break;
        if (ctx->input.back_pending != 0 && ctx->input.back_pending() != 0u)
            break;
        ctx->time.delay_ticks(1);
        ++phase;
    }
    return FSX_V3_OK;
}

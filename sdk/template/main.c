#include <stdint.h>

#include "fsx_v3_api.h"

int app_main(const fsx_v3_ctx *ctx)
{
    if (ctx == 0 || ctx->abi_version != FSX_V3_ABI_VERSION ||
        ctx->struct_size < sizeof(fsx_v3_ctx) ||
        ctx->gfx.canvas_acquire == 0 || ctx->gfx.fill_rect == 0 ||
        ctx->gfx.draw_text_aa == 0 || ctx->gfx.present == 0)
        return FSX_V3_E_INVALID;

    const uint32_t fb = (uint32_t)(uintptr_t)ctx->gfx.canvas_acquire();
    if (fb == 0u)
        return FSX_V3_E_UNSUPPORTED;

    const uint32_t lang = ctx->sys.lang();
    const char *title = lang == FSX_V3_LANG_ZH ? "我的 v3 应用" : "My v3 app";
    const char *hint = lang == FSX_V3_LANG_ZH ? "按 BACK 返回" : "Press BACK to return";
    uint32_t done = 0u;
    while (done == 0u) {
        ctx->gfx.fill_rect(fb, 0u, 0u, FSX_V3_SCREEN_W, FSX_V3_SCREEN_H, 0x0841u);
        ctx->gfx.draw_text_aa(fb, 64, 72, title, 0x07FFu, 2u);
        ctx->gfx.draw_text_aa(fb, 64, 388, hint, 0xFFFFu, 1u);
        (void)ctx->gfx.present(0u, FSX_V3_SCREEN_H);
        done = ctx->sys.exit_requested();
        if (done == 0u)
            ctx->time.delay_ticks(2);
    }
    return FSX_V3_OK;
}

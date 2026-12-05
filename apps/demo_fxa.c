#include <stdint.h>
#include "fsx_api.h"
#include "fxa_render.h"

#define FXA_LANGUAGE_BITMAP FSX_LANG_BITMAP_BOTH
#define FXA_NAME_ZH "双语示例"
#define FXA_NAME_EN "Bilingual Demo"

enum { TXT_TITLE, TXT_BODY, TXT_BACK, TXT_APP_NAME, TXT_COUNT };
static const char *const strings_zh[TXT_COUNT] = {
    "双语插件示例", "此示例在缓存画布绘制并 blit 到 GR2。", "返回", "双语示例"
};
static const char *const strings_en[TXT_COUNT] = {
    "Bilingual plugin demo", "This sample draws in cacheable memory and blits to GR2.", "Back", "Bilingual Demo"
};

static const char *ui_text(uint32_t lang, uint32_t id)
{
    return lang == FSX_LANG_ZH ? strings_zh[id] : strings_en[id];
}

static uint32_t find_framebuffer(const fsx_api_t *api)
{
    return fxa_get_display_fb(api);
}

__attribute__((section(".text.fxa_entry"), used))
void fxa_entry(const fsx_api_t *api)
{
    uint32_t lang, fb;
    int32_t was_down = 0;
    if (api == 0 || api->api_version < 6u || api->lang == 0 ||
        api->mem_regions == 0 || api->poll_touch == 0 || api->delay_ticks == 0)
        return;

    lang = api->lang();
    if (lang != FSX_LANG_ZH && lang != FSX_LANG_EN)
        lang = FSX_LANG_EN;
    uint32_t display_fb = find_framebuffer(api);
    fb = fxa_get_render_fb_static(api);
    if (display_fb == 0u || fb == 0u)
        return;

    api->fill_rect(fb, 0u, 0u, 800u, 480u, 0x0000u);
    api->draw_text_aa(fb, 72, 96, ui_text(lang, TXT_TITLE), 0xFFFFu, FXF_SIZE_LARGE);
    api->draw_text_aa(fb, 72, 160, ui_text(lang, TXT_BODY), 0x9CF3u, FXF_SIZE_MEDIUM);
    api->fill_rrect_aa(fb, 336, 344, 128, 80, 14, 0x04B6u, 255u);
    api->draw_text_aa(fb, 370, 374, ui_text(lang, TXT_BACK), 0xFFFFu, FXF_SIZE_MEDIUM);
    fxa_present(api, display_fb, fb);

    for (;;) {
        int32_t x = 0, y = 0;
        int32_t down = api->poll_touch(&x, &y) != 0u;
        if (down != 0 && was_down == 0 && x >= 336 && x < 464 && y >= 344 && y < 424)
            return;
        was_down = down;
        if (api->back_pending != 0 && api->back_pending() != 0u)
            return;
        api->delay_ticks(1);
    }
}

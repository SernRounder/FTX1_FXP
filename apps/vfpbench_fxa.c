#include <stdint.h>
#include "fsx_api.h"
#include "fxa_render.h"

#define FXA_LANGUAGE_BITMAP FSX_LANG_BITMAP_BOTH
#define FXA_NAME_ZH "VFP 性能基准"
#define FXA_NAME_EN "VFPBENCH"

enum {
    TXT_TITLE, TXT_BACK, TXT_EXIT, TXT_VFP, TXT_ON, TXT_OFF, TXT_OFFSCREEN,
    TXT_B0, TXT_DIRECT, TXT_MATH_BENCH, TXT_TICKS, TXT_RENDER_COPY,
    TXT_DIRECT_CLEAR, TXT_FRAME_TIME, TXT_PEAK, TXT_FPS_FRAME, TXT_VFP_DISABLED,
    TXT_HINT, TXT_APP_NAME, TXT_COUNT
};
static const char *const strings_zh[TXT_COUNT] = {
    "VFP 性能与单层 GR2 渲染基准", "返回", "退出（重启）", "VFP=", "开启", "关闭",
    "显示缓冲=", "单层 GR2", "GR2 直接绘制", " | 4K 次 vsqrt+mul=", " 次",
    "渲染耗时=", " 次 | GR2 清屏=", "帧耗时=", "（峰值 ", " FPS）| 帧=",
    "VFP 未开启，跳过浮点弹球", "点击返回回到桌面 | PMCCNTR 实测", "VFP 性能基准"
};
static const char *const strings_en[TXT_COUNT] = {
    "VFP and single-layer GR2 benchmark", "Back", "Exit (reboot)", "VFP=", "ON ", "OFF ",
    "Framebuffer=", "Single-layer GR2", "Direct GR2", " | 4K sqrt+mul=", " ticks",
    "Render time=", " ticks | GR2 clear=", "Frame time=", " (peak ", " FPS) | frame=",
    "VFP is disabled; skipping floating-point balls", "Tap Back to return | PMCCNTR measured", "VFPBENCH"
};
static uint32_t ui_language = FSX_LANG_EN;
#define UI_TEXT(id) (ui_language == FSX_LANG_ZH ? strings_zh[(id)] : strings_en[(id)])

#define W 800
#define H 480
#define NUM_BALLS 6u

typedef struct {
    float x, y, vx, vy, r;
    uint16_t color;
} vfp_ball_t;

static uint32_t u32_div(uint32_t num, uint32_t den)
{
    uint32_t q = 0u, bit = 1u;
    if (den == 0u) return 0u;
    while ((den << 1) > den && (den << 1) <= num) {
        den <<= 1;
        bit <<= 1;
    }
    while (bit != 0u) {
        if (num >= den) {
            num -= den;
            q |= bit;
        }
        den >>= 1;
        bit >>= 1;
    }
    return q;
}

static void append_ch(char *buf, uint32_t *n, char c)
{
    if (*n < 94u) buf[(*n)++] = c;
    buf[*n] = '\0';
}

static void append_str(char *buf, uint32_t *n, const char *s)
{
    while (*s != '\0') append_ch(buf, n, *s++);
}

static void append_u32(char *buf, uint32_t *n, uint32_t v)
{
    char d[10];
    uint32_t k = 0u;
    do {
        uint32_t q = u32_div(v, 10u);
        d[k++] = (char)('0' + (v - q * 10u));
        v = q;
    } while (v != 0u && k < 10u);
    while (k != 0u) append_ch(buf, n, d[--k]);
}

static inline float hw_sqrtf(float x)
{
    float r;
    __asm__("vsqrt.f32 %0, %1" : "=t"(r) : "t"(x));
    return r;
}

__attribute__((noinline))
static uint32_t run_vfp_math_bench(const fsx_api_t *api)
{
    uint32_t t0 = api->pmccntr_read();
    volatile float acc = 1.0f;
    float x = 1.25f;
    for (uint32_t i = 0u; i < 4000u; ++i) {
        x = hw_sqrtf(x * 1.0003f + 0.25f);
        acc += x * 0.5f;
    }
    (void)acc;
    return api->pmccntr_read() - t0;
}

__attribute__((noinline))
static void init_balls(vfp_ball_t *b)
{
    static const uint16_t cols[NUM_BALLS] = {0x07FFu, 0x07E0u, 0xFFE0u, 0xFC00u, 0xF81Fu, 0x5FFFu};
    for (uint32_t i = 0u; i < NUM_BALLS; ++i) {
        b[i].x = 80.0f + (float)i * 110.0f;
        b[i].y = 260.0f + (float)(i % 3u) * 42.0f;
        b[i].vx = (i & 1u) ? -5.5f - (float)i * 0.6f : 6.0f + (float)i * 0.5f;
        b[i].vy = (i & 2u) ? -4.2f : 4.8f;
        b[i].r = 16.0f + (float)(i % 3u) * 5.0f;
        b[i].color = cols[i];
    }
}

__attribute__((noinline))
static void step_and_draw_balls(const fsx_api_t *api, uint32_t fb, vfp_ball_t *b)
{
    for (uint32_t i = 0u; i < NUM_BALLS; ++i) {
        b[i].x += b[i].vx;
        b[i].y += b[i].vy;
        if (b[i].x - b[i].r < 28.0f)  { b[i].x = 28.0f + b[i].r;  b[i].vx = -b[i].vx; }
        if (b[i].x + b[i].r > 772.0f) { b[i].x = 772.0f - b[i].r; b[i].vx = -b[i].vx; }
        if (b[i].y - b[i].r < 214.0f) { b[i].y = 214.0f + b[i].r; b[i].vy = -b[i].vy; }
        if (b[i].y + b[i].r > 432.0f) { b[i].y = 432.0f - b[i].r; b[i].vy = -b[i].vy; }

        /* Glowing halo + crisp ball + top-left specular dot */
        api->fill_circle_aa(fb, (int32_t)(b[i].x * 256.0f), (int32_t)(b[i].y * 256.0f),
                            (int32_t)((b[i].r + 4.0f) * 256.0f), b[i].color, 60u);
        api->fill_circle_aa(fb, (int32_t)(b[i].x * 256.0f), (int32_t)(b[i].y * 256.0f),
                            (int32_t)(b[i].r * 256.0f), b[i].color, 235u);
        api->fill_circle_aa(fb, (int32_t)((b[i].x - b[i].r * 0.3f) * 256.0f),
                            (int32_t)((b[i].y - b[i].r * 0.3f) * 256.0f),
                            (int32_t)((b[i].r * 0.25f) * 256.0f), 0xFFFFu, 160u);
    }
}

__attribute__((section(".text.fxa_entry"), used))
void fxa_entry(const fsx_api_t *api)
{
    char line[96];
    uint32_t off_fb;
    uint32_t math_ticks = 0u;
    uint32_t offscreen_ticks = 0u;
    uint32_t direct_ticks = 0u;
    uint32_t last_frame_ticks = 0u;
    vfp_ball_t *balls;

    if (!api || api->api_version < 6u || api->lang == 0)
        return;
    ui_language = api->lang();
    if (ui_language != FSX_LANG_ZH && ui_language != FSX_LANG_EN)
        ui_language = FSX_LANG_EN;

    off_fb = fxa_get_render_fb_dynamic(api);
    if (off_fb == 0u) {
        uint32_t display_fb = fxa_get_display_fb(api);
        if (display_fb != 0u) {
            api->fill_grad_v(display_fb, 0u, 0u, W, H, 0x0843u, 0x10A5u);
            api->draw_text_aa(display_fb, 180, 220, "No cacheable render buffer", 0xF800u, FXF_SIZE_MEDIUM);
            api->flip();
        }
        return;
    }
    balls = (vfp_ball_t *)api->pool_alloc(NUM_BALLS * sizeof(vfp_ball_t), 16u);
    if (api->vfp_enabled != 0u) {
        math_ticks = run_vfp_math_bench(api);
        if (balls != 0)
            init_balls(balls);
    }

    {
        uint32_t first_fb = off_fb;
        if (first_fb == 0u)
            return;
        uint32_t t0 = api->pmccntr_read();
        api->fill_rect(first_fb, 0u, 0u, W, H, 0x0843u);
        direct_ticks = api->pmccntr_read() - t0;
        fxa_present(api, fxa_get_display_fb(api), first_fb);
    }

    for (uint32_t frame = 0u;; ++frame) {
        if (api->back_pending != 0 && api->back_pending() != 0u) return;
        int32_t tx = 0, ty = 0;
        uint16_t key = 0u;
        uint32_t back = fxa_get_display_fb(api);
        if (back == 0u) return;
        uint32_t fb = off_fb;
        uint32_t t_start = api->pmccntr_read();
        uint32_t n;

        api->fill_grad_v(fb, 0u, 0u, W, H, 0x0843u, 0x10E7u);

        /* iOS frosted header */
        api->frosted_rrect(fb, 12, 8, 776, 42, 14, 0x218Au, 150u);
        api->draw_text_aa(fb, 26, 18, UI_TEXT(TXT_TITLE), 0x7FFFu, FXF_SIZE_MEDIUM);
        api->fill_rrect_aa(fb, 524, 13, 104, 32, 10, 0x066Cu, 240u);
        api->draw_text_aa(fb, 558, 19, UI_TEXT(TXT_BACK), 0xFFFFu, FXF_SIZE_MEDIUM);
        api->fill_rrect_aa(fb, 638, 13, 138, 32, 10, 0xE224u, 240u);
        api->draw_text_aa(fb, 666, 19, UI_TEXT(TXT_EXIT), 0xFFFFu, FXF_SIZE_MEDIUM);

        /* Frosted benchmark telemetry card */
        api->frosted_rrect(fb, 16, 60, 768, 132, 18, 0x1947u, 155u);

        n = 0u; line[0] = '\0';
        append_str(line, &n, UI_TEXT(TXT_VFP));
        append_str(line, &n, api->vfp_enabled ? UI_TEXT(TXT_ON) : UI_TEXT(TXT_OFF));
        append_str(line, &n, UI_TEXT(TXT_OFFSCREEN));
        append_str(line, &n, (off_fb != 0u) ? UI_TEXT(TXT_B0) : UI_TEXT(TXT_DIRECT));
        append_str(line, &n, UI_TEXT(TXT_MATH_BENCH));
        append_u32(line, &n, math_ticks);
        append_str(line, &n, UI_TEXT(TXT_TICKS));
        api->draw_text_aa(fb, 30, 76, line, 0xFFFFu, FXF_SIZE_SMALL);

        n = 0u; line[0] = '\0';
        append_str(line, &n, UI_TEXT(TXT_RENDER_COPY));
        append_u32(line, &n, offscreen_ticks);
        append_str(line, &n, UI_TEXT(TXT_DIRECT_CLEAR));
        append_u32(line, &n, direct_ticks);
        append_str(line, &n, UI_TEXT(TXT_TICKS));
        api->draw_text_aa(fb, 30, 110, line, 0xFFE0u, FXF_SIZE_SMALL);

        n = 0u; line[0] = '\0';
        uint32_t us = u32_div(last_frame_ticks * 1000u, 5879u);
        uint32_t fps = (last_frame_ticks > 0u) ? u32_div(5879110u, last_frame_ticks) : 0u;
        append_str(line, &n, UI_TEXT(TXT_FRAME_TIME));
        append_u32(line, &n, us);
        append_str(line, &n, UI_TEXT(TXT_PEAK));
        append_u32(line, &n, fps);
        append_str(line, &n, UI_TEXT(TXT_FPS_FRAME));
        append_u32(line, &n, frame);
        api->draw_text_aa(fb, 30, 144, line, 0x07E0u, FXF_SIZE_SMALL);

        /* Frosted arena card */
        api->frosted_rrect(fb, 16, 202, 768, 240, 18, 0x10C5u, 140u);
        if (api->vfp_enabled != 0u && balls != 0) {
            step_and_draw_balls(api, fb, balls);
        } else {
            api->draw_text_aa(fb, 30, 300, UI_TEXT(TXT_VFP_DISABLED), 0xFC00u, FXF_SIZE_MEDIUM);
        }

        api->draw_text_aa(fb, 24, 452, UI_TEXT(TXT_HINT), 0x9CF3u, FXF_SIZE_SMALL);

        offscreen_ticks = api->pmccntr_read() - t_start;
        last_frame_ticks = offscreen_ticks;

        fxa_present(api, back, off_fb);

        if (api->poll_touch(&tx, &ty) != 0u) {
            if (ty >= 0 && ty < 52 && tx >= 520 && tx < 632)
                return;
            if (ty >= 0 && ty < 52 && tx >= 634 && tx < 796)
                api->exit_reboot();
        }
        (void)api->poll_keys(&key);
        api->delay_ticks(3);
    }
}

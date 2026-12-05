#include <stdint.h>
#include "fsx_api.h"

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

    if (!api || api->api_version < 3u)
        return;

    off_fb = api->get_offscreen_fb();
    balls = (vfp_ball_t *)api->pool_alloc(NUM_BALLS * sizeof(vfp_ball_t), 16u);
    if (api->vfp_enabled != 0u) {
        math_ticks = run_vfp_math_bench(api);
        if (balls != 0)
            init_balls(balls);
    }

    {
        uint32_t t0 = api->pmccntr_read();
        api->fill_rect(api->get_back_fb(), 0u, 0u, W, H, 0x0843u);
        direct_ticks = api->pmccntr_read() - t0;
    }

    for (uint32_t frame = 0u;; ++frame) {
        int32_t tx = 0, ty = 0;
        uint16_t key = 0u;
        uint32_t back = api->get_back_fb();
        uint32_t fb = (off_fb != 0u) ? off_fb : back;
        uint32_t t_start = api->pmccntr_read();
        uint32_t n;

        api->fill_grad_v(fb, 0u, 0u, W, H, 0x0843u, 0x10E7u);

        /* iOS frosted header */
        api->frosted_rrect(fb, 12, 8, 776, 42, 14, 0x218Au, 150u);
        api->draw_text_aa(fb, 26, 18, "VFP 性能测试与离屏渲染基准", 0x7FFFu, FXF_SIZE_MEDIUM);
        api->fill_rrect_aa(fb, 524, 13, 104, 32, 10, 0x066Cu, 240u);
        api->draw_text_aa(fb, 558, 19, "返回", 0xFFFFu, FXF_SIZE_MEDIUM);
        api->fill_rrect_aa(fb, 638, 13, 138, 32, 10, 0xE224u, 240u);
        api->draw_text_aa(fb, 666, 19, "退出(重启)", 0xFFFFu, FXF_SIZE_MEDIUM);

        /* Frosted benchmark telemetry card */
        api->frosted_rrect(fb, 16, 60, 768, 132, 18, 0x1947u, 155u);

        n = 0u; line[0] = '\0';
        append_str(line, &n, "VFP=");
        append_str(line, &n, api->vfp_enabled ? "ON " : "OFF ");
        append_str(line, &n, "| 离屏缓冲=");
        append_str(line, &n, (off_fb != 0u) ? "B0(可缓存750K)" : "直写");
        append_str(line, &n, " | 4K次vsqrt+mul=");
        append_u32(line, &n, math_ticks);
        append_str(line, &n, " ticks");
        api->draw_text_aa(fb, 30, 76, line, 0xFFFFu, FXF_SIZE_SMALL);

        n = 0u; line[0] = '\0';
        append_str(line, &n, "离屏渲染+拷贝=");
        append_u32(line, &n, offscreen_ticks);
        append_str(line, &n, " ticks | 直写GR1清屏=");
        append_u32(line, &n, direct_ticks);
        append_str(line, &n, " ticks");
        api->draw_text_aa(fb, 30, 110, line, 0xFFE0u, FXF_SIZE_SMALL);

        n = 0u; line[0] = '\0';
        uint32_t us = u32_div(last_frame_ticks * 1000u, 5879u);
        uint32_t fps = (last_frame_ticks > 0u) ? u32_div(5879110u, last_frame_ticks) : 0u;
        append_str(line, &n, "帧渲染耗时=");
        append_u32(line, &n, us);
        append_str(line, &n, " us (峰值 ");
        append_u32(line, &n, fps);
        append_str(line, &n, " FPS) | 帧=");
        append_u32(line, &n, frame);
        api->draw_text_aa(fb, 30, 144, line, 0x07E0u, FXF_SIZE_SMALL);

        /* Frosted arena card */
        api->frosted_rrect(fb, 16, 202, 768, 240, 18, 0x10C5u, 140u);
        if (api->vfp_enabled != 0u && balls != 0) {
            step_and_draw_balls(api, fb, balls);
        } else {
            api->draw_text_aa(fb, 30, 300, "VFP 未开启，跳过浮点弹球", 0xFC00u, FXF_SIZE_MEDIUM);
        }

        api->draw_text_aa(fb, 24, 452, "点击 [返回] 回到桌面 | 实测 PMCCNTR (6.125MHz)", 0x9CF3u, FXF_SIZE_SMALL);

        if (off_fb != 0u)
            api->blit_rect(back, (const uint16_t *)(uintptr_t)off_fb, 0u, 0u, W, H, W);

        offscreen_ticks = api->pmccntr_read() - t_start;
        last_frame_ticks = offscreen_ticks;

        api->flip();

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

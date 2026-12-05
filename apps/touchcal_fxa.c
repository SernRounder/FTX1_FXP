#include <stdint.h>
#include "fsx_api.h"
#include "fxa_render.h"

#define FXA_LANGUAGE_BITMAP FSX_LANG_BITMAP_BOTH
#define FXA_NAME_ZH "触摸校准"
#define FXA_NAME_EN "Touch Calibration"
#define W 800u
#define H 480u
#define POINT_COUNT 5u

#define COLOR_WHITE 0xFFFFu
#define COLOR_CYAN  0x7FFFu
#define COLOR_YELLOW 0xFFE0u
#define COLOR_GREEN 0x07E0u
#define COLOR_RED 0xF945u
#define COLOR_MUTED 0xCE79u

enum {
    TXT_TITLE, TXT_PAGE_INFO, TXT_PAGE_TEST, TXT_RUN_TEST, TXT_RESET, TXT_BACK,
    TXT_RAW, TXT_CAL, TXT_EVENT, TXT_RAW_HELP, TXT_POINT_TITLE, TXT_OFFSET,
    TXT_RMS, TXT_PASS, TXT_FAIL, TXT_TAP_TARGET, TXT_COUNT
};
static const char *const strings_zh[TXT_COUNT] = {
    "触摸校准", "触摸信息", "5 点测试", "5 点触控精度", "重置", "返回",
    "原始", "校准", "事件", "PRE 为未校准触摸事件坐标。", "目标点 ", "偏移",
    "RMS=", "通过", "超差", "依次点击 5 个十字靶点"
};
static const char *const strings_en[TXT_COUNT] = {
    "Touch Calibration", "Touch status", "5-point test", "5-point touch accuracy", "Reset", "Back",
    "Raw", "Cal", "Event", "PRE shows pre-calibration touch-event coordinates.", "Target ", "Offset",
    "RMS=", "PASS", "FAIL", "Tap each of the 5 crosshairs"
};

static void append_char(char *out, uint32_t *n, uint32_t cap, char value)
{
    if (*n + 1u < cap)
        out[(*n)++] = value;
    out[*n] = '\0';
}

static void append_text(char *out, uint32_t *n, uint32_t cap, const char *text)
{
    while (*text != '\0')
        append_char(out, n, cap, *text++);
}

static uint32_t u32_div(uint32_t num, uint32_t den)
{
    uint32_t quotient = 0u, bit = 1u;
    if (den == 0u) return 0u;
    while ((den << 1) > den && (den << 1) <= num) {
        den <<= 1;
        bit <<= 1;
    }
    while (bit != 0u) {
        if (num >= den) {
            num -= den;
            quotient |= bit;
        }
        den >>= 1;
        bit >>= 1;
    }
    return quotient;
}

static void append_u32(char *out, uint32_t *n, uint32_t cap, uint32_t value)
{
    char digits[10];
    uint32_t count = 0u;
    do {
        uint32_t q = u32_div(value, 10u);
        digits[count++] = (char)('0' + value - q * 10u);
        value = q;
    } while (value != 0u && count < sizeof(digits));
    while (count != 0u)
        append_char(out, n, cap, digits[--count]);
}

static void append_i32(char *out, uint32_t *n, uint32_t cap, int32_t value)
{
    if (value < 0) {
        append_char(out, n, cap, '-');
        append_u32(out, n, cap, (uint32_t)(-value));
    } else {
        append_char(out, n, cap, '+');
        append_u32(out, n, cap, (uint32_t)value);
    }
}

static uint32_t isqrt_u32(uint32_t value)
{
    uint32_t result = 0u;
    uint32_t bit = 1u << 30;
    while (bit > value)
        bit >>= 2;
    while (bit != 0u) {
        if (value >= result + bit) {
            value -= result + bit;
            result = (result >> 1) + bit;
        } else {
            result >>= 1;
        }
        bit >>= 2;
    }
    return result;
}

static void draw_button(const fsx_api_t *api, uint32_t fb, int32_t x, int32_t y,
                        int32_t w, int32_t h, uint16_t color, const char *text)
{
    api->fill_rrect_aa(fb, x, y, w, h, 10, color, 255u);
    uint32_t tw = api->measure_text_aa(text, FXF_SIZE_SMALL);
    int32_t tx = x + (w - (int32_t)tw) / 2;
    int32_t ty = y + (h - 14) / 2;
    api->draw_text_aa(fb, tx, ty, text, COLOR_WHITE, FXF_SIZE_SMALL);
}

static void draw_crosshair(const fsx_api_t *api, uint32_t fb, int32_t x, int32_t y,
                           uint16_t color, int32_t arm)
{
    int32_t x0 = (x > arm) ? x - arm : 0;
    int32_t y0 = (y > arm) ? y - arm : 0;
    int32_t x1 = (x + arm + 1 < (int32_t)W) ? x + arm + 1 : (int32_t)W;
    int32_t y1 = (y + arm + 1 < (int32_t)H) ? y + arm + 1 : (int32_t)H;
    if (y >= 0 && y < (int32_t)H && x1 > x0)
        api->fill_rect(fb, (uint32_t)x0, (uint32_t)y, (uint32_t)(x1 - x0), 2u, color);
    if (x >= 0 && x < (int32_t)W && y1 > y0)
        api->fill_rect(fb, (uint32_t)x, (uint32_t)y0, 2u, (uint32_t)(y1 - y0), color);
}

__attribute__((noinline)) static void draw_frame(const fsx_api_t *api, uint32_t fb, uint32_t language, uint32_t page,
                       uint32_t current, const uint8_t done[POINT_COUNT],
                       const int16_t err_x[POINT_COUNT], const int16_t err_y[POINT_COUNT],
                       int32_t cal_x, int32_t cal_y, int32_t raw_x, int32_t raw_y,
                       uint32_t event)
{
    static const int16_t target_x[POINT_COUNT] = {20, 780, 20, 780, 399};
    static const int16_t target_y[POINT_COUNT] = {460, 460, 20, 20, 239};
    const char *const *strings = (language == FSX_LANG_ZH) ? strings_zh : strings_en;
    char line[112];
    uint32_t n;

    api->fill_grad_v(fb, 0u, 0u, W, H, 0x0843u, 0x0885u);
    api->frosted_rrect(fb, 12, 6, 776, 58, 14, 0x218Au, 175u);
    if (page == 0u)
        api->draw_text_aa(fb, 24, 16, strings[TXT_TITLE], COLOR_CYAN, FXF_SIZE_MEDIUM);

    if (page == 0u) {
        draw_button(api, fb, 526, 4, 120, 64, 0x066Cu, strings[TXT_RUN_TEST]);
        draw_button(api, fb, 660, 4, 118, 64, 0xE224u, strings[TXT_BACK]);
        api->frosted_rrect(fb, 28, 88, 744, 184, 16, 0x1927u, 180u);
        n = 0u; line[0] = '\0';
        append_text(line, &n, sizeof(line), strings[TXT_CAL]);
        append_text(line, &n, sizeof(line), "=(");
        append_i32(line, &n, sizeof(line), cal_x);
        append_char(line, &n, sizeof(line), ',');
        append_i32(line, &n, sizeof(line), cal_y);
        append_text(line, &n, sizeof(line), ")");
        api->draw_text_aa(fb, 54, 116, line, COLOR_WHITE, FXF_SIZE_MEDIUM);

        n = 0u; line[0] = '\0';
        append_text(line, &n, sizeof(line), strings[TXT_RAW]);
        append_text(line, &n, sizeof(line), " PRE=(");
        append_i32(line, &n, sizeof(line), raw_x);
        append_char(line, &n, sizeof(line), ',');
        append_i32(line, &n, sizeof(line), raw_y);
        append_text(line, &n, sizeof(line), ")  ");
        append_text(line, &n, sizeof(line), strings[TXT_EVENT]);
        append_u32(line, &n, sizeof(line), event);
        api->draw_text_aa(fb, 54, 160, line, COLOR_YELLOW, FXF_SIZE_SMALL);
        api->draw_text_aa(fb, 54, 206, strings[TXT_RAW_HELP], COLOR_MUTED, FXF_SIZE_SMALL);
    } else {
        draw_button(api, fb, 214, 4, 120, 64, 0x066Cu, strings[TXT_PAGE_INFO]);
        draw_button(api, fb, 342, 4, 100, 64, 0x055Au, strings[TXT_RESET]);
        draw_button(api, fb, 450, 4, 118, 64, 0xE224u, strings[TXT_BACK]);

        for (uint32_t i = 0u; i < POINT_COUNT; ++i) {
            uint16_t color = COLOR_MUTED;
            if (done[i] != 0u) {
                int32_t ex = err_x[i], ey = err_y[i];
                if (ex < 0) ex = -ex;
                if (ey < 0) ey = -ey;
                color = (ex <= 6 && ey <= 6) ? COLOR_GREEN : COLOR_RED;
            } else if (i == current) {
                color = COLOR_YELLOW;
            }
            api->fill_circle_aa(fb, (int32_t)target_x[i] * 256, (int32_t)target_y[i] * 256,
                                12 * 256, color, 140u);
            draw_crosshair(api, fb, target_x[i], target_y[i], color, 16);
        }

        api->frosted_rrect(fb, 132, 76, 536, 136, 16, 0x1927u, 190u);
        n = 0u; line[0] = '\0';
        append_text(line, &n, sizeof(line), strings[TXT_POINT_TITLE]);
        append_u32(line, &n, sizeof(line), current + 1u);
        api->draw_text_aa(fb, 156, 84, line, COLOR_CYAN, FXF_SIZE_MEDIUM);
        for (uint32_t i = 0u; i < POINT_COUNT; ++i) {
            n = 0u; line[0] = '\0';
            append_char(line, &n, sizeof(line), 'P');
            append_u32(line, &n, sizeof(line), i + 1u);
            append_char(line, &n, sizeof(line), '(');
            append_i32(line, &n, sizeof(line), target_x[i]);
            append_char(line, &n, sizeof(line), ',');
            append_i32(line, &n, sizeof(line), target_y[i]);
            append_text(line, &n, sizeof(line), "): ");
            if (done[i] != 0u) {
                append_text(line, &n, sizeof(line), strings[TXT_OFFSET]);
                append_text(line, &n, sizeof(line), " dx=");
                append_i32(line, &n, sizeof(line), err_x[i]);
                append_text(line, &n, sizeof(line), " dy=");
                append_i32(line, &n, sizeof(line), err_y[i]);
            } else {
                append_text(line, &n, sizeof(line), "--");
            }
            int32_t x = (i < 3u) ? 148 : 410;
            int32_t y = (i < 3u) ? (116 + (int32_t)i * 24) : (116 + (int32_t)(i - 3u) * 24);
            api->draw_text_aa(fb, x, y, line, done[i] ? COLOR_WHITE : COLOR_MUTED, FXF_SIZE_SMALL);
        }

        uint32_t sum_sq = 0u, count = 0u, all_ok = 1u;
        for (uint32_t i = 0u; i < POINT_COUNT; ++i) {
            if (done[i] == 0u) continue;
            int32_t ex = err_x[i], ey = err_y[i];
            sum_sq += (uint32_t)(ex * ex + ey * ey);
            ++count;
            if (ex < -6 || ex > 6 || ey < -6 || ey > 6) all_ok = 0u;
        }
        n = 0u; line[0] = '\0';
        append_text(line, &n, sizeof(line), strings[TXT_RMS]);
        if (count != 0u) {
            uint32_t rms_x10 = isqrt_u32(u32_div(sum_sq * 100u, count));
            append_u32(line, &n, sizeof(line), rms_x10 / 10u);
            append_char(line, &n, sizeof(line), '.');
            append_u32(line, &n, sizeof(line), rms_x10 % 10u);
            append_text(line, &n, sizeof(line), " px | ");
            append_text(line, &n, sizeof(line), (all_ok && rms_x10 <= 60u) ? strings[TXT_PASS] : strings[TXT_FAIL]);
        } else {
            append_text(line, &n, sizeof(line), strings[TXT_TAP_TARGET]);
        }
        api->draw_text_aa(fb, 156, 190, line, (count != 0u && all_ok) ? COLOR_GREEN : COLOR_YELLOW,
                          FXF_SIZE_SMALL);

        n = 0u; line[0] = '\0';
        append_text(line, &n, sizeof(line), strings[TXT_RAW]);
        append_text(line, &n, sizeof(line), " PRE=(");
        append_i32(line, &n, sizeof(line), raw_x);
        append_char(line, &n, sizeof(line), ',');
        append_i32(line, &n, sizeof(line), raw_y);
        append_text(line, &n, sizeof(line), ") CAL=(");
        append_i32(line, &n, sizeof(line), cal_x);
        append_char(line, &n, sizeof(line), ',');
        append_i32(line, &n, sizeof(line), cal_y);
        append_char(line, &n, sizeof(line), ')');
        api->draw_text_aa(fb, 156, 282, line, COLOR_WHITE, FXF_SIZE_SMALL);
    }
}

__attribute__((section(".text.fxa_entry"), used))
void fxa_entry(const fsx_api_t *api)
{
    static const int16_t target_x[POINT_COUNT] = {20, 780, 20, 780, 399};
    static const int16_t target_y[POINT_COUNT] = {460, 460, 20, 20, 239};
    int16_t err_x[POINT_COUNT] = {0, 0, 0, 0, 0};
    int16_t err_y[POINT_COUNT] = {0, 0, 0, 0, 0};
    uint8_t done[POINT_COUNT] = {0u, 0u, 0u, 0u, 0u};
    uint32_t language, page = 0u, current = 0u;
    uint32_t last_render_stamp = 0xFFFFFFFFu;
    int32_t previous_down = 0;
    if (api == 0 || api->api_version < 6u || api->lang == 0 ||
        api->mem_regions == 0 || api->get_touch_diag == 0 ||
        api->poll_touch == 0 || api->delay_ticks == 0)
        return;
    language = api->lang();
    if (language != FSX_LANG_ZH && language != FSX_LANG_EN)
        language = FSX_LANG_EN;
    uint32_t render_fb = fxa_get_render_fb_static(api);
    if (render_fb == 0u) return;

    for (;;) {
        uint32_t fb = fxa_get_display_fb(api);
        int32_t x = 0, y = 0, cal_x = 0, cal_y = 0, raw_x = 0, raw_y = 0;
        uint32_t raw_event = 0u;
        int32_t down = api->poll_touch(&x, &y) != 0u;
        uint32_t active = api->get_touch_diag(&cal_x, &cal_y, &raw_x, &raw_y, &raw_event);
        if (fb == 0u)
            return;

        if (down != 0 && previous_down == 0) {
            if (y >= 4 && y < 68) {
                if (page == 0u) {
                    if (x >= 526 && x < 646) page = 1u;
                    else if (x >= 660 && x < 778) return;
                } else {
                    if (x >= 214 && x < 334) page = 0u;
                    else if (x >= 342 && x < 442) {
                        for (uint32_t i = 0u; i < POINT_COUNT; ++i) done[i] = 0u;
                        current = 0u;
                    } else if (x >= 450 && x < 568) return;
                }
            } else if (page == 1u) {
                err_x[current] = (int16_t)(x - target_x[current]);
                err_y[current] = (int16_t)(y - target_y[current]);
                done[current] = 1u;
                current = (current + 1u) % POINT_COUNT;
            }
        }
        previous_down = down;
        uint32_t render_stamp = page * 0x9E3779B9u + current * 0x85EBCA6Bu + active;
        render_stamp ^= (uint32_t)cal_x * 3u ^ (uint32_t)cal_y * 5u;
        render_stamp ^= (uint32_t)raw_x * 7u ^ (uint32_t)raw_y * 11u ^ raw_event * 13u;
        for (uint32_t i = 0u; i < POINT_COUNT; ++i) {
            render_stamp = (render_stamp ^ (uint16_t)err_x[i]) * 16777619u;
            render_stamp = (render_stamp ^ (uint16_t)err_y[i]) * 16777619u;
            render_stamp = (render_stamp ^ done[i]) * 16777619u;
        }
        if (render_stamp != last_render_stamp) {
            render_fb = fxa_get_render_fb_static(api);
            if (render_fb == 0u) return;
            draw_frame(api, render_fb, language, page, current, done, err_x, err_y,
                       cal_x, cal_y, raw_x, raw_y, raw_event);
            fxa_present(api, fb, render_fb);
            last_render_stamp = render_stamp;
        }
        if (api->back_pending != 0 && api->back_pending() != 0u)
            return;
        (void)active;
        api->delay_ticks(2);
    }
}

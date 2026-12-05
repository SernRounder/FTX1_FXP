#include <stdint.h>
#include "fsx_api.h"
#include "fxa_render.h"

#define FXA_LANGUAGE_BITMAP FSX_LANG_BITMAP_BOTH
#define FXA_NAME_ZH "频率仪表"
#define FXA_NAME_EN "FREQHUD"

enum {
    TXT_MODE_LSB, TXT_MODE_USB, TXT_MODE_CW_L, TXT_MODE_CW_U, TXT_MODE_AM,
    TXT_MODE_AM_N, TXT_MODE_FM, TXT_MODE_FM_N, TXT_MODE_DATA_L, TXT_MODE_DATA_U,
    TXT_MODE_DATA_FM, TXT_MODE_D_FM_N, TXT_MODE_RTTY_L, TXT_MODE_RTTY_U,
    TXT_MODE_PSK, TXT_MODE_DN, TXT_MODE_VW, TXT_MODE_DW, TXT_MODE_UNKNOWN,
    TXT_TITLE, TXT_BACK, TXT_EXIT, TXT_MAIN_VFO, TXT_TX, TXT_RX, TXT_MHZ,
    TXT_SUB, TXT_SIGNAL, TXT_HINT, TXT_APP_NAME, TXT_COUNT
};

static const char *const strings_zh[TXT_COUNT] = {
    "LSB", "USB", "CW-L", "CW-U", "AM", "AM-N", "FM", "FM-N",
    "DATA-L", "DATA-U", "DATA-FM", "D-FM-N", "RTTY-L", "RTTY-U", "PSK",
    "DN", "VW", "DW", "未知",
    "大字频率与模拟 S 表", "返回", "退出（重启）", "主 VFO", "发射", "接收",
    "MHz", "副段：", "信号强度 S 表（0..180）", "点击返回回到桌面 | 数据来自实时状态帧缓存", "频率仪表"
};
static const char *const strings_en[TXT_COUNT] = {
    "LSB", "USB", "CW-L", "CW-U", "AM", "AM-N", "FM", "FM-N",
    "DATA-L", "DATA-U", "DATA-FM", "D-FM-N", "RTTY-L", "RTTY-U", "PSK",
    "DN", "VW", "DW", "Unknown",
    "Frequency and analog S-meter", "Back", "Exit (reboot)", "MAIN VFO", "TX", "RX",
    "MHz", "SUB:", "Signal strength S-meter (0..180)", "Tap Back to return | Data from live status frames", "FREQHUD"
};
static uint32_t ui_language = FSX_LANG_EN;
#define UI_TEXT(id) (ui_language == FSX_LANG_ZH ? strings_zh[(id)] : strings_en[(id)])

#define W 800
#define H 480

static uint32_t radio_state_equal(const fsx_radio_state_t *a, const fsx_radio_state_t *b)
{
    const uint8_t *pa = (const uint8_t *)a;
    const uint8_t *pb = (const uint8_t *)b;
    for (uint32_t i = 0u; i < (uint32_t)sizeof(*a); ++i)
        if (pa[i] != pb[i]) return 0u;
    return 1u;
}

#define PI_F     3.14159265f
#define TWO_PI_F 6.28318530f

static const char *mode_name(uint8_t m)
{
    switch (m) {
    case 0x00u: return UI_TEXT(TXT_MODE_LSB);
    case 0x01u: return UI_TEXT(TXT_MODE_USB);
    case 0x02u: return UI_TEXT(TXT_MODE_CW_L);
    case 0x03u: return UI_TEXT(TXT_MODE_CW_U);
    case 0x04u: return UI_TEXT(TXT_MODE_AM);
    case 0x05u: return UI_TEXT(TXT_MODE_AM_N);
    case 0x06u: return UI_TEXT(TXT_MODE_FM);
    case 0x07u: return UI_TEXT(TXT_MODE_FM_N);
    case 0x08u: return UI_TEXT(TXT_MODE_DATA_L);
    case 0x09u: return UI_TEXT(TXT_MODE_DATA_U);
    case 0x0Au: return UI_TEXT(TXT_MODE_DATA_FM);
    case 0x0Bu: return UI_TEXT(TXT_MODE_D_FM_N);
    case 0x0Cu: return UI_TEXT(TXT_MODE_RTTY_L);
    case 0x0Du: return UI_TEXT(TXT_MODE_RTTY_U);
    case 0x0Eu: return UI_TEXT(TXT_MODE_PSK);
    case 0x11u: return UI_TEXT(TXT_MODE_DN);
    case 0x12u: return UI_TEXT(TXT_MODE_VW);
    case 0x13u: return UI_TEXT(TXT_MODE_DW);
    default:    return UI_TEXT(TXT_MODE_UNKNOWN);
    }
}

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

static void fmt_freq_dotted(char *out, uint32_t hz)
{
    static const uint32_t p10[8] = {10000000u, 1000000u, 100000u, 10000u, 1000u, 100u, 10u, 1u};
    uint32_t n = 0u;
    uint32_t mhz = u32_div(hz, 1000000u);
    if (mhz >= 100u) {
        uint32_t h = u32_div(mhz, 100u);
        out[n++] = (char)('0' + h);
        mhz -= h * 100u;
    }
    if (mhz >= 10u || n > 0u) {
        uint32_t t = u32_div(mhz, 10u);
        out[n++] = (char)('0' + t);
        mhz -= t * 10u;
    }
    out[n++] = (char)('0' + mhz);
    out[n++] = '.';
    uint32_t rem = hz - u32_div(hz, 1000000u) * 1000000u;
    for (uint32_t i = 2u; i < 8u; ++i) {
        uint32_t d = 0u;
        while (rem >= p10[i]) {
            rem -= p10[i];
            ++d;
        }
        if (i == 5u) out[n++] = '.';
        out[n++] = (char)('0' + d);
    }
    out[n] = '\0';
}

static void fmt_u32(char *out, uint32_t v)
{
    char d[10];
    uint32_t n = 0u, k = 0u;
    do {
        uint32_t q = u32_div(v, 10u);
        d[n++] = (char)('0' + (v - q * 10u));
        v = q;
    } while (v != 0u && n < 10u);
    while (n != 0u) out[k++] = d[--n];
    out[k] = '\0';
}

static float f_sin(float x)
{
    while (x > PI_F) x -= TWO_PI_F;
    while (x < -PI_F) x += TWO_PI_F;
    float x2 = x * x;
    return x * (1.0f - x2 * (0.16666667f - x2 * (0.00833333f - x2 * 0.00019841f)));
}

static float f_cos(float x)
{
    return f_sin(x + 1.57079633f);
}

__attribute__((noinline))
static void draw_smeter_vfp(const fsx_api_t *api, uint32_t fb, float s_norm, uint8_t s_cal)
{
    const float cx = 400.0f, cy = 415.0f, rad = 148.0f;
    const float a0 = -2.65f, a1 = -0.49f;

    for (uint32_t i = 0u; i <= 18u; ++i) {
        float t = (float)i / 18.0f;
        float ang = a0 + (a1 - a0) * t;
        float tx = cx + rad * f_cos(ang);
        float ty = cy + rad * f_sin(ang);
        uint16_t col = (i >= 12u) ? 0xF945u : ((i >= 8u) ? 0xFFE0u : 0x07E0u);
        float r = (i % 3u == 0u) ? 5.5f : 3.2f;
        api->fill_circle_aa(fb, (int32_t)(tx * 256.0f), (int32_t)(ty * 256.0f),
                            (int32_t)(r * 256.0f), col, 240u);
    }

    float n_ang = a0 + (a1 - a0) * s_norm;
    for (uint32_t r = 16u; r <= 134u; r += 6u) {
        float nx = cx + (float)r * f_cos(n_ang);
        float ny = cy + (float)r * f_sin(n_ang);
        api->fill_circle_aa(fb, (int32_t)(nx * 256.0f), (int32_t)(ny * 256.0f),
                            3 * 256, 0xFD20u, 255u);
    }
    api->fill_circle_aa(fb, (int32_t)(cx * 256.0f), (int32_t)(cy * 256.0f), 11 * 256, 0xFFFFu, 255u);
    api->fill_circle_aa(fb, (int32_t)(cx * 256.0f), (int32_t)(cy * 256.0f), 6 * 256, 0xFD20u, 255u);

    /* Unobstructed pill badge in top-right of S-meter card */
    char sbuf[16];
    sbuf[0] = 'S'; sbuf[1] = '=';
    fmt_u32(sbuf + 2, s_cal);
    api->fill_rrect_aa(fb, 660, 228, 104, 30, 10, 0x1947u, 230u);
    int32_t sw = (int32_t)api->measure_text_aa(sbuf, FXF_SIZE_MEDIUM);
    api->draw_text_aa(fb, 660 + (104 - sw) / 2, 232, sbuf, 0xFFFFu, FXF_SIZE_MEDIUM);
}

__attribute__((noinline))
static void update_and_draw_smeter_vfp(const fsx_api_t *api, uint32_t fb,
                                       uint32_t *needle_q16, uint8_t target_cal)
{
    float cur = (float)(*needle_q16) * (1.0f / 65536.0f);
    float tgt = (float)target_cal * (1.0f / 180.0f);
    if (tgt < 0.0f) tgt = 0.0f;
    if (tgt > 1.0f) tgt = 1.0f;
    cur = cur + (tgt - cur) * 0.28f;
    *needle_q16 = (uint32_t)(cur * 65536.0f);
    draw_smeter_vfp(api, fb, cur, target_cal);
}

__attribute__((section(".text.fxa_entry"), used))
void fxa_entry(const fsx_api_t *api)
{
    fsx_radio_state_t rs;
    char fbuf[24];
    uint32_t off_fb;
    uint32_t needle_q16 = 0u;
    fsx_radio_state_t previous_rs;
    uint32_t have_previous_rs = 0u;

    if (!api || api->api_version < 6u || api->lang == 0)
        return;
    ui_language = api->lang();
    if (ui_language != FSX_LANG_ZH && ui_language != FSX_LANG_EN)
        ui_language = FSX_LANG_EN;

    off_fb = fxa_get_render_fb_static(api);
    if (off_fb == 0u) return;

    for (;;) {
        if (api->back_pending != 0 && api->back_pending() != 0u) return;
        int32_t tx = 0, ty = 0;
        uint16_t key = 0u;
        uint32_t back = fxa_get_display_fb(api);
        if (back == 0u) return;

        (void)api->get_radio_state(&rs);

        uint32_t target_q16 = ((uint32_t)rs.main_s_cal > 180u ? 180u : (uint32_t)rs.main_s_cal) * 65536u / 180u;
        uint32_t needle_delta = (needle_q16 > target_q16) ? needle_q16 - target_q16 : target_q16 - needle_q16;
        uint32_t changed = (have_previous_rs == 0u || !radio_state_equal(&rs, &previous_rs) ||
                            (api->vfp_enabled != 0u && needle_delta > 64u));
        if (changed == 0u) {
            if (api->poll_touch(&tx, &ty) != 0u) {
                if (ty >= 0 && ty < 52 && tx >= 520 && tx < 632) return;
                if (ty >= 0 && ty < 52 && tx >= 634 && tx < 796) api->exit_reboot();
            }
            (void)api->poll_keys(&key);
            api->delay_ticks(4);
            continue;
        }
        uint32_t fb = fxa_get_render_fb_static(api);
        if (fb == 0u) return;
        previous_rs = rs;
        have_previous_rs = 1u;

        api->fill_grad_v(fb, 0u, 0u, W, H, 0x0843u, 0x10E7u);

        /* iOS frosted top navigation bar */
        api->frosted_rrect(fb, 12, 8, 776, 42, 14, 0x218Au, 150u);
        api->draw_text_aa(fb, 26, 18, UI_TEXT(TXT_TITLE), 0x7FFFu, FXF_SIZE_MEDIUM);
        api->fill_rrect_aa(fb, 524, 13, 104, 32, 10, 0x066Cu, 240u);
        api->draw_text_aa(fb, 558, 19, UI_TEXT(TXT_BACK), 0xFFFFu, FXF_SIZE_MEDIUM);
        api->fill_rrect_aa(fb, 638, 13, 138, 32, 10, 0xE224u, 240u);
        api->draw_text_aa(fb, 666, 19, UI_TEXT(TXT_EXIT), 0xFFFFu, FXF_SIZE_MEDIUM);

        /* Frosted frequency card */
        api->frosted_rrect(fb, 16, 60, 768, 148, 18, 0x1947u, 155u);
        api->draw_text_aa(fb, 34, 74, UI_TEXT(TXT_MAIN_VFO), 0x7FFFu, FXF_SIZE_SMALL);
        api->fill_rrect_aa(fb, 124, 70, 86, 24, 8, 0x03D6u, 240u);
        api->draw_text_aa(fb, 138, 73, mode_name(rs.main_mode), 0xFFFFu, FXF_SIZE_SMALL);
        api->fill_rrect_aa(fb, 220, 70, 52, 24, 8, rs.tx_active ? 0xE184u : 0x0546u, 240u);
        api->draw_text_aa(fb, 234, 73, rs.tx_active ? UI_TEXT(TXT_TX) : UI_TEXT(TXT_RX), 0xFFFFu, FXF_SIZE_SMALL);

        fmt_freq_dotted(fbuf, rs.main_freq_hz);
        api->draw_text_aa(fb, 34, 106, fbuf, 0xFFFFu, FXF_SIZE_LARGE);
        int32_t fw = (int32_t)api->measure_text_aa(fbuf, FXF_SIZE_LARGE);
        api->draw_text_aa(fb, 46 + fw, 128, UI_TEXT(TXT_MHZ), 0x9CF3u, FXF_SIZE_MEDIUM);

        fmt_freq_dotted(fbuf, rs.sub_freq_hz);
        api->draw_text_aa(fb, 34, 174, UI_TEXT(TXT_SUB), 0xFFE0u, FXF_SIZE_MEDIUM);
        api->draw_text_aa(fb, 84, 174, fbuf, 0xFFE0u, FXF_SIZE_MEDIUM);
        api->draw_text_aa(fb, 210, 174, mode_name(rs.sub_mode), 0x7FFFu, FXF_SIZE_MEDIUM);

        /* Frosted S-meter card */
        api->frosted_rrect(fb, 16, 218, 768, 224, 18, 0x1906u, 150u);
        api->draw_text_aa(fb, 34, 232, UI_TEXT(TXT_SIGNAL), 0x9CF3u, FXF_SIZE_SMALL);

        if (api->vfp_enabled != 0u) {
            update_and_draw_smeter_vfp(api, fb, &needle_q16, rs.main_s_cal);
        } else {
            uint32_t bw = (uint32_t)rs.main_s_cal * 3u;
            api->fill_rect(fb, 120u, 320u, 540u, 24u, 0x2104u);
            api->fill_rect(fb, 120u, 320u, bw, 24u, 0x07E0u);
        }

        api->draw_text_aa(fb, 24, 452, UI_TEXT(TXT_HINT), 0x9CF3u, FXF_SIZE_SMALL);

        fxa_present(api, back, fb);

        if (api->poll_touch(&tx, &ty) != 0u) {
            if (ty >= 0 && ty < 52 && tx >= 520 && tx < 632)
                return;
            if (ty >= 0 && ty < 52 && tx >= 634 && tx < 796)
                api->exit_reboot();
        }
        (void)api->poll_keys(&key);
        api->delay_ticks(4);
    }
}

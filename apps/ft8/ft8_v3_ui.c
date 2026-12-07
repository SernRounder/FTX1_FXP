#include "ft8_v3_app.h"
#include "ft8_v3_strings.h"

/* ============================================================================
 * FSX V3.0.1 Visual Design System Palette (Zero 0x0000 chroma-key safe)
 * ============================================================================ */

#define COL_SAFE_BLACK   0x0841u /* Never write 0x0000 (VDC50 chroma-key safe) */
#define COL_BG_TOP       0x0843u /* Signature V3 midnight navy top */
#define COL_BG_BOT       0x10E7u /* Signature V3 deep ocean bottom */

#define COL_TOPBAR_RX    0x218Au /* Frosted topbar tint (RX) */
#define COL_TOPBAR_TX    0x5084u /* Frosted topbar tint (TX alert) */
#define COL_DOCK_TINT    0x1927u /* Frosted bottom dock tint */
#define COL_MODAL_TINT   0x1948u /* Frosted modal card tint */

#define COL_CARD_BG      0x10C5u /* Sleek dark glass card */
#define COL_CARD_IDLE    0x0884u /* Recessed idle card */
#define COL_CARD_ALT     0x1927u /* Raised button / subcard */
#define COL_CARD_SEL     0x218Bu /* Selected row / pill */
#define COL_CARD_HOT     0x1246u /* Emerald-tinted hot new grid row */
#define COL_CARD_HOT_SEL 0x1B08u /* Selected hot new grid row */
#define COL_WELL_BG      0x0863u /* Recessed dark text/meter well */

#define COL_BORDER       0x320Bu /* Subtle 1px slate hairline */
#define COL_BORDER_HI    0x4B0Fu /* Highlighted glass edge */

#define COL_WHITE        0xFFFFu /* Primary ice-white text */
#define COL_TEXT_SUB     0xCE7Fu /* Soft ice-blue secondary text */
#define COL_MUTED        0x9CF3u /* Muted slate text */

#define COL_CYAN         0x7FFFu /* FSX V3 signature electric cyan */
#define COL_CYAN_DEEP    0x055Au /* Teal accent border */
#define COL_CYAN_DARK    0x0A89u /* Deep teal pill fill */
#define COL_TEAL_BTN     0x066Cu /* V3 primary action teal */

#define COL_GREEN        0x2F4Eu /* Luminous emerald RX / CQ / OK */
#define COL_GREEN_DARK   0x0AE6u /* Dark emerald pill fill */

#define COL_AMBER        0xFE20u /* Luminous amber warning / focus */
#define COL_AMBER_DARK   0x6241u /* Warm dark amber pill fill */
#define COL_FOCUS        0xFFE0u /* High-contrast focus ring yellow */
#define COL_HOT_TEXT     0xFFFCu /* Warm cream for hot new-grid text */

#define COL_RED          0xF945u /* Coral-red TX / MY / danger */
#define COL_RED_BTN      0xD164u /* Vibrant coral-red CTA */
#define COL_RED_DARK     0x5084u /* Dark crimson tint */

static const char *const RADIO_MODE_NAMES[12] = {
    "LSB", "USB", "CW-L", "CW-U", "AM", "AM-N",
    "FM", "FM-N", "DATA-L", "DATA-U", "C4FM", "D-FM"
};

/* ============================================================================
 * Screen & Zone Geometry (800 x 480, aligned with CW.ftx1app V3.0.1)
 * ============================================================================ */

enum {
    SCREEN_W        = 800,
    SCREEN_H        = 480,

    /* TopBar (y=0..43) */
    TOPBAR_H        = 44,
    TOP_CARD_X      = 6,
    TOP_CARD_Y      = 4,
    TOP_CARD_W      = 788,
    TOP_CARD_H      = 36,

    /* Bottom SoftBar Dock (y=432..479) */
    SOFTBAR_Y       = 432,
    DOCK_X          = 6,
    DOCK_Y          = 434,
    DOCK_W          = 788,
    DOCK_H          = 42,
    DOCK_BTN_X0     = 12,
    DOCK_BTN_W      = 124,
    DOCK_BTN_STEP   = 130,
    DOCK_BTN_Y      = 438,
    DOCK_BTN_H      = 34,

    /* Operate Page Zone A (y=46..151, h=106) */
    OP_ZA_X         = 6,
    OP_ZA_Y         = 46,
    OP_ZA_W         = 788,
    OP_ZA_H         = 106,
    OP_LEFT_W       = 74,
    OP_PLOT_X       = 82,
    OP_PLOT_W       = 708, /* <= FT8_WF_W (720) so fits in S->blit_buf */
    OP_SPEC_Y       = 49,
    OP_SPEC_H       = 34,
    OP_WF_Y         = 84,
    OP_WF_H         = 65,

    /* Operate Page Zone B Banner (y=154..175) */
    OP_ZB_Y         = 154,
    OP_ZB_H         = 22,

    /* Operate Page Zone C Decodes (y=178..372, h=194) */
    OP_ZC_Y         = 178,
    OP_ZC_H         = 194,

    /* Operate Page Bottom Strip (y=376..428, h=52) */
    OP_BOT_Y        = 376,
    OP_BOT_H        = 52,

    /* Radio & Clock popups (matching CW V3.0.1) */
    POP_R_X         = 76,
    POP_R_Y         = 64,
    POP_R_W         = 648,
    POP_R_H         = 344,
    POP_RADIO_ITEMS = 14,

    POP_C_X         = 110,
    POP_C_Y         = 92,
    POP_C_W         = 580,
    POP_C_H         = 288,
    POP_CLOCK_ITEMS = 3,

    /* Soft keyboard modal (y=98..424) */
    KB_X            = 38,
    KB_Y            = 98,
    KB_W            = 724,
    KB_H            = 324,
};

/* ============================================================================
 * Basic Helpers & Safe Drawing Primitives (Never Dereference fb!)
 * ============================================================================ */

static int in_rect(int x, int y, int rx, int ry, int rw, int rh)
{
    return x >= rx && x < rx + rw && y >= ry && y < ry + rh;
}

static inline uint16_t safe565(uint16_t c)
{
    return (c == 0u) ? COL_SAFE_BLACK : c;
}

static inline uint16_t blend565(uint16_t dst, uint16_t src, uint8_t alpha)
{
    if (alpha == 0u) return dst;
    if (alpha == 255u) return safe565(src);
    uint32_t inv = 255u - (uint32_t)alpha;
    uint32_t rr = ((((dst >> 11) & 0x1Fu) * inv + ((src >> 11) & 0x1Fu) * (uint32_t)alpha + 128u) * 257u) >> 16;
    uint32_t rg = ((((dst >> 5) & 0x3Fu) * inv + ((src >> 5) & 0x3Fu) * (uint32_t)alpha + 128u) * 257u) >> 16;
    uint32_t rb = (((dst & 0x1Fu) * inv + (src & 0x1Fu) * (uint32_t)alpha + 128u) * 257u) >> 16;
    return safe565((uint16_t)((rr << 11) | (rg << 5) | rb));
}

static const char *T(uint32_t id)
{
    return ft8_str(S ? S->lang : FSX_V3_LANG_EN, id);
}

static int deep_toggle_ready(void)
{
    if (!S || !S->dsp || !ft8_dsp_deep_available(S->dsp))
        return 0;
#ifdef FT8_SIM_TEST
    return 1;
#else
    return (S->dec_task != 0u) ? 1 : 0;
#endif
}

enum { FT8_MW_CACHE_SZ = 64u };
struct ft8_mw_entry {
    const fsx_v3_ctx *ctx;
    uint32_t          lang;
    uint32_t          size_id;
    uint16_t          width;
    uint8_t           valid;
    char              text[44];
};
static struct ft8_mw_entry s_mw_cache[FT8_MW_CACHE_SZ];

static uint32_t measure_aa(const char *txt, uint32_t size_id)
{
    if (!K || !txt || !txt[0])
        return 0u;
    size_t len = ft8_rt_strlen(txt);
    if (len < sizeof(s_mw_cache[0].text)) {
        uint32_t h = 2166136261u ^ (size_id * 16777619u);
        for (size_t i = 0u; i < len; ++i)
            h = (h ^ (uint8_t)txt[i]) * 16777619u;
        struct ft8_mw_entry *e = &s_mw_cache[h & (FT8_MW_CACHE_SZ - 1u)];
        uint32_t cur_lang = S ? S->lang : 0u;
        if (e->valid && e->ctx == K && e->lang == cur_lang && e->size_id == size_id &&
            ft8_rt_strcmp(e->text, txt) == 0)
            return (uint32_t)e->width;
        uint32_t w = K->gfx.measure_text_aa
                   ? K->gfx.measure_text_aa(txt, size_id)
                   : (uint32_t)len * (size_id == FT8_FONT_LARGE ? 24u : (size_id == FT8_FONT_MEDIUM ? 10u : 8u));
        e->ctx = K;
        e->lang = cur_lang;
        e->size_id = size_id;
        e->width = (w > 65535u) ? 65535u : (uint16_t)w;
        ft8_rt_memcpy(e->text, txt, len + 1u);
        e->valid = 1u;
        return w;
    }
    if (K->gfx.measure_text_aa)
        return K->gfx.measure_text_aa(txt, size_id);
    return (uint32_t)len * (size_id == FT8_FONT_LARGE ? 24u : (size_id == FT8_FONT_MEDIUM ? 10u : 8u));
}

/* Visually centered y coordinate based on measured FONT.FXF glyph ink bounds */
static int text_center_y(int y, int h, uint32_t size_id)
{
    int adj = (size_id == FT8_FONT_MEDIUM) ? 26 : 23;
    return y + (h - adj) / 2;
}

static int draw_text_clipped_w(uint32_t fb, int x, int y, int max_w,
                               const char *txt, uint16_t color, uint32_t size_id)
{
    if (!K || !K->gfx.draw_text_aa || !txt || !txt[0] || max_w <= 4)
        return 0;
    uint32_t full_w = measure_aa(txt, size_id);
    if ((int)full_w <= max_w) {
        K->gfx.draw_text_aa(fb, x, y, txt, safe565(color), size_id);
        return (int)full_w;
    }
    char buf[96];
    size_t out_n = 0u;
    int cur_w = 0;
    const uint8_t *p = (const uint8_t *)txt;
    while (*p != 0u && out_n + 4u < sizeof(buf)) {
        size_t clen = 1u;
        if ((*p & 0xE0u) == 0xC0u) clen = 2u;
        else if ((*p & 0xF0u) == 0xE0u) clen = 3u;
        else if ((*p & 0xF8u) == 0xF0u) clen = 4u;
        char ch_tmp[5];
        size_t k;
        for (k = 0u; k < clen && p[k] != 0u; ++k)
            ch_tmp[k] = (char)p[k];
        ch_tmp[k] = '\0';
        int cw = (int)measure_aa(ch_tmp, size_id);
        if (cur_w + cw > max_w)
            break;
        for (size_t j = 0u; j < k; ++j)
            buf[out_n++] = ch_tmp[j];
        cur_w += cw;
        p += k;
    }
    buf[out_n] = '\0';
    if (out_n > 0u)
        K->gfx.draw_text_aa(fb, x, y, buf, safe565(color), size_id);
    return cur_w;
}

static void draw_text_clipped(uint32_t fb, int x, int y, int max_w,
                              const char *txt, uint16_t color, uint32_t size_id)
{
    (void)draw_text_clipped_w(fb, x, y, max_w, txt, color, size_id);
}

static void draw_centered_text(uint32_t fb, int x, int y, int w, int h,
                               const char *txt, uint16_t color, uint32_t size_id)
{
    if (!K || !K->gfx.draw_text_aa || !txt || !txt[0] || w <= 2)
        return;
    uint32_t sz = size_id;
    uint32_t tw = measure_aa(txt, sz);
    if (sz == FT8_FONT_MEDIUM && (int)tw > w - 6) {
        sz = FT8_FONT_SMALL;
        tw = measure_aa(txt, sz);
    }
    int ty = text_center_y(y, h, sz);
    if ((int)tw <= w - 2) {
        int tx = x + (w - (int)tw) / 2;
        K->gfx.draw_text_aa(fb, tx, ty, txt, safe565(color), sz);
    } else {
        draw_text_clipped(fb, x + 2, ty, w - 4, txt, color, sz);
    }
}

static void draw_hairline_box(uint32_t fb, int x, int y, int w, int h, int r, uint16_t color)
{
    if (!K || !K->gfx.fill_rect || w <= 2 || h <= 2)
        return;
    uint16_t col = safe565(color);
    int inset = (r > 2) ? (r / 2) : 0;
    if (inset * 2 >= w) inset = 0;
    if (inset * 2 >= h) inset = 0;
    K->gfx.fill_rect(fb, (uint32_t)(x + inset), (uint32_t)y,
                     (uint32_t)(w - inset * 2), 1u, col);
    K->gfx.fill_rect(fb, (uint32_t)(x + inset), (uint32_t)(y + h - 1),
                     (uint32_t)(w - inset * 2), 1u, col);
    K->gfx.fill_rect(fb, (uint32_t)x, (uint32_t)(y + inset),
                     1u, (uint32_t)(h - inset * 2), col);
    K->gfx.fill_rect(fb, (uint32_t)(x + w - 1), (uint32_t)(y + inset),
                     1u, (uint32_t)(h - inset * 2), col);
}

static void draw_focus_outline(uint32_t fb, int x, int y, int w, int h, int r)
{
    draw_hairline_box(fb, x, y, w, h, r, COL_FOCUS);
    if (w > 4 && h > 4)
        draw_hairline_box(fb, x + 1, y + 1, w - 2, h - 2, r > 1 ? r - 1 : 0, COL_AMBER);
}

static void draw_glass_card(uint32_t fb, int x, int y, int w, int h, int r,
                            uint16_t fill, uint8_t alpha, uint16_t border, int focused)
{
    if (!K)
        return;
    uint16_t col = safe565(fill);
    uint8_t use_a = (alpha >= 200u) ? 255u : alpha;
    if (K->gfx.fill_rrect_aa && r > 0)
        K->gfx.fill_rrect_aa(fb, x, y, w, h, r, col, use_a);
    else if (K->gfx.fill_rect)
        K->gfx.fill_rect(fb, (uint32_t)x, (uint32_t)y, (uint32_t)w, (uint32_t)h, col);
    if (focused)
        draw_focus_outline(fb, x, y, w, h, r);
    else if (border != 0u)
        draw_hairline_box(fb, x, y, w, h, r, border);
}

static void draw_pill_btn(uint32_t fb, int x, int y, int w, int h, int r,
                          const char *lbl, uint16_t bg, uint8_t alpha,
                          uint16_t fg, uint16_t border, uint32_t size_id, int focused)
{
    draw_glass_card(fb, x, y, w, h, r, bg, alpha, border, focused);
    draw_centered_text(fb, x + 2, y, w - 4, h, lbl, fg, size_id);
}

static void draw_left_btn(uint32_t fb, int x, int y, int w, int h, int r,
                          const char *lbl, uint16_t bg, uint16_t fg, uint16_t border, int active)
{
    draw_glass_card(fb, x, y, w, h, r, bg, 245u, active ? COL_CYAN : border, 0);
    draw_text_clipped(fb, x + 10, text_center_y(y, h, FT8_FONT_SMALL), w - 20, lbl, fg, FT8_FONT_SMALL);
}

static void draw_stepper(uint32_t fb, int x, int y, int w, int h,
                         const char *label, const char *val_str)
{
    draw_glass_card(fb, x, y, w, h, 8, COL_CARD_IDLE, 248u, COL_BORDER, 0);
    draw_text_clipped(fb, x + 10, y + 1, w - 20, label, COL_MUTED, FT8_FONT_SMALL);
    int by = y + 22;
    int bh = h - 26;
    if (bh < 22) bh = 22;
    int bw = (w < 220) ? 54 : 68;
    draw_pill_btn(fb, x + 6, by, bw, bh, 6, "-", COL_CARD_ALT, 245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_MEDIUM, 0);
    draw_centered_text(fb, x + bw + 8, by, w - (bw + 8) * 2, bh, val_str, COL_FOCUS, FT8_FONT_SMALL);
    draw_pill_btn(fb, x + w - bw - 6, by, bw, bh, 6, "+", COL_CARD_ALT, 245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_MEDIUM, 0);
}

static void draw_scrollbar(uint32_t fb, int x, int y, int h,
                           int total, int vis_rows, int scroll, int active)
{
    if (!K || !K->gfx.fill_rect || total <= vis_rows || h <= 4)
        return;
    K->gfx.fill_rect(fb, (uint32_t)x, (uint32_t)y, 3u, (uint32_t)h, COL_CARD_IDLE);
    int thumb_h = (h * vis_rows) / total;
    if (thumb_h < 16) thumb_h = 16;
    if (thumb_h > h) thumb_h = h;
    int max_sc = total - vis_rows;
    if (scroll < 0) scroll = 0;
    if (scroll > max_sc) scroll = max_sc;
    int thumb_y = y + ((h - thumb_h) * scroll) / max_sc;
    K->gfx.fill_rect(fb, (uint32_t)x, (uint32_t)thumb_y, 3u, (uint32_t)thumb_h,
                     active ? COL_AMBER : COL_BORDER_HI);
}

static void fmt_freq_mhz(uint64_t hz, char *out, size_t cap)
{
    uint32_t mhz = (uint32_t)(hz / 1000000ull);
    uint32_t khz = (uint32_t)((hz / 1000ull) % 1000ull);
    uint32_t rem = (uint32_t)(hz % 1000ull);
    ft8_rt_snprintf(out, cap, "%u.%03u.%03u", (unsigned)mhz, (unsigned)khz, (unsigned)rem);
}

static char *fmt_u32_pad(char *p, uint32_t v, int width)
{
    char tmp[12];
    int n = 0;
    do {
        tmp[n++] = (char)('0' + (v % 10u));
        v /= 10u;
    } while (v && n < 12);
    while (n < width) tmp[n++] = '0';
    while (n > 0) *p++ = tmp[--n];
    *p = '\0';
    return p;
}

static char *fmt_i32_pad(char *p, int32_t v, int plus_sign)
{
    if (v < 0) {
        *p++ = '-';
        v = -v;
    } else if (plus_sign) {
        *p++ = '+';
    }
    return fmt_u32_pad(p, (uint32_t)v, 2);
}

static const char *slot_label(unsigned parity)
{
    if (S && S->mode == MODE_FT4)
        return parity ? "B" : "A";
    return parity ? "15/45" : "00/30";
}

/* ============================================================================
 * Waterfall V3 Thermal Color Palette LUT (non-zero safe RGB565)
 * ============================================================================ */

void ft8_ui_init_lut(uint16_t lut[256])
{
    if (!lut)
        return;
    static const uint8_t stops[6][4] = {
        {0,   8,   12,  26},
        {48,  12,  36,  92},
        {108, 0,   140, 192},
        {164, 36,  232, 160},
        {216, 255, 204, 40},
        {255, 255, 252, 244}
    };
    for (int i = 0; i < 256; ++i) {
        int p = 0;
        while (p < 4 && i > stops[p + 1][0])
            ++p;
        int dv = stops[p + 1][0] - stops[p][0];
        int w  = i - stops[p][0];
        uint32_t r = (uint32_t)(stops[p][1] + ((stops[p + 1][1] - stops[p][1]) * w) / dv);
        uint32_t g = (uint32_t)(stops[p][2] + ((stops[p + 1][2] - stops[p][2]) * w) / dv);
        uint32_t b = (uint32_t)(stops[p][3] + ((stops[p + 1][3] - stops[p][3]) * w) / dv);
        lut[i] = safe565(FT8_RGB565(r, g, b));
    }
}

/* ============================================================================
 * Focus Tables (Preserving 100% of v2.1 SUB_DIAL Navigation Order)
 * ============================================================================ */

struct ft8_focus_item {
    int16_t x, y, w, h;
    int8_t  sb_slot; /* >= 0 for SoftBar dock slot, -1 for page control */
};

static const struct ft8_focus_item FOC_OP[] = {
    { 442, OP_BOT_Y, 114, OP_BOT_H, -1 }, /* SLOT */
    { 562, OP_BOT_Y, 114, OP_BOT_H, -1 }, /* TX HOLD / LOCK */
    { 682, OP_BOT_Y, 112, OP_BOT_H, -1 }, /* SORT */
    {   0,   0,   0,  0,  0 },            /* SoftBar BACK */
    {   0,   0,   0,  0,  1 },            /* SoftBar TX NEXT */
    {   0,   0,   0,  0,  2 },            /* SoftBar TX MSG */
    {   0,   0,   0,  0,  3 },            /* SoftBar LOG */
    {   0,   0,   0,  0,  4 },            /* SoftBar SETTING */
    {   0,   0,   0,  0,  5 },            /* SoftBar HALT TX */
};

static const struct ft8_focus_item FOC_TX_STD[] = {
    {  20,  78, 436, 34, -1 }, /* Tx1 */
    {  20, 116, 436, 34, -1 }, /* Tx2 */
    {  20, 154, 436, 34, -1 }, /* Tx3 */
    {  20, 192, 436, 34, -1 }, /* Tx4 */
    {  20, 230, 436, 34, -1 }, /* Tx5 */
    {  20, 268, 436, 34, -1 }, /* Tx6 */
    {  20, 306, 436, 34, -1 }, /* FREE */
    {  26, 376,  68, 38, -1 }, /* TX FREQ - */
    { 382, 376,  68, 38, -1 }, /* TX FREQ + */
    { 484,  78, 296, 42, -1 }, /* AUTO QSO */
    { 484, 128, 296, 42, -1 }, /* FULL AUTO */
    {   0,   0,   0,  0,  0 },
    {   0,   0,   0,  0,  1 },
    {   0,   0,   0,  0,  2 },
    {   0,   0,   0,  0,  3 },
    {   0,   0,   0,  0,  4 },
    {   0,   0,   0,  0,  5 },
};

static const struct ft8_focus_item FOC_TX_JS8[] = {
    {  20,  78, 436, 52, -1 }, /* JS8 TEXT */
    {  26, 376,  68, 38, -1 }, /* TX FREQ - */
    { 382, 376,  68, 38, -1 }, /* TX FREQ + */
    {   0,   0,   0,  0,  0 },
    {   0,   0,   0,  0,  1 },
    {   0,   0,   0,  0,  4 },
    {   0,   0,   0,  0,  5 },
};

static const struct ft8_focus_item FOC_LOG[] = {
    { 692,  52,  88, 24, -1 }, /* Band filter pill */
    {  20, 386, 150, 34, -1 }, /* < PREV */
    { 182, 386, 200, 34, -1 }, /* QSO DETAIL */
    { 394, 386, 224, 34, -1 }, /* SET DX */
    { 630, 386, 150, 34, -1 }, /* NEXT > */
    {   0,   0,   0,  0,  0 },
    {   0,   0,   0,  0,  1 },
    {   0,   0,   0,  0,  2 },
    {   0,   0,   0,  0,  3 },
    {   0,   0,   0,  0,  4 },
    {   0,   0,   0,  0,  5 },
};

static const struct ft8_focus_item FOC_SET[] = {
    {  20,  76, 178, 44, -1 }, /* MY CALL */
    { 208,  76, 178, 44, -1 }, /* MY GRID */
    {  26, 148,  54, 28, -1 }, /* RETRIES - */
    { 138, 148,  54, 28, -1 }, /* RETRIES + */
    { 214, 148,  54, 28, -1 }, /* CQ ROUNDS - */
    { 326, 148,  54, 28, -1 }, /* CQ ROUNDS + */
    {  20, 188, 178, 40, -1 }, /* ONLY NEW CALL/GRID */
    { 208, 188, 178, 40, -1 }, /* CHASE RR73 */
    {  20, 234, 178, 40, -1 }, /* AUTO CQ */
    { 208, 234, 178, 40, -1 }, /* END RR73/RRR */
    {  20, 282, 366, 42, -1 }, /* ROW TAP */
    {  20, 330, 366, 42, -1 }, /* VIEW */
    { 414, 140, 178, 42, -1 }, /* APPLY AVG DT */
    { 602, 140, 178, 42, -1 }, /* AUTO ALIGN 30s */
    { 420, 214,  68, 30, -1 }, /* FINE OFFSET - */
    { 706, 214,  68, 30, -1 }, /* FINE OFFSET + */
    { 420, 280,  68, 30, -1 }, /* UTC TZ - */
    { 706, 280,  68, 30, -1 }, /* UTC TZ + */
    { 414, 328, 366, 42, -1 }, /* RESET OFFSET */
    { 414, 378, 178, 40, -1 }, /* DEEP ON/OFF (idx 19) */
    { 602, 378, 178, 40, -1 }, /* PERF LOG ON/OFF (idx 20) */
    {   0,   0,   0,  0,  0 },
    {   0,   0,   0,  0,  1 },
    {   0,   0,   0,  0,  2 },
    {   0,   0,   0,  0,  3 },
    {   0,   0,   0,  0,  4 },
    {   0,   0,   0,  0,  5 },
};

static const struct ft8_focus_item FOC_LOG_DET[4] = {
    {  86, 344, 138, 40, -1 }, /* < PREV */
    { 236, 344, 138, 40, -1 }, /* NEXT > */
    { 386, 344, 156, 40, -1 }, /* SET DX */
    { 554, 344, 160, 40, -1 }, /* CLOSE */
};

static const struct ft8_focus_item *ui_page_focus_table(int *out_count)
{
    if (S->cur_page == PAGE_OPERATE) {
        *out_count = (int)(sizeof(FOC_OP) / sizeof(FOC_OP[0]));
        return FOC_OP;
    }
    if (S->cur_page == PAGE_TX) {
        if (S->mode == MODE_JS8) {
            *out_count = (int)(sizeof(FOC_TX_JS8) / sizeof(FOC_TX_JS8[0]));
            return FOC_TX_JS8;
        }
        *out_count = (int)(sizeof(FOC_TX_STD) / sizeof(FOC_TX_STD[0]));
        return FOC_TX_STD;
    }
    if (S->cur_page == PAGE_LOG) {
        *out_count = (int)(sizeof(FOC_LOG) / sizeof(FOC_LOG[0]));
        return FOC_LOG;
    }
    *out_count = (int)(sizeof(FOC_SET) / sizeof(FOC_SET[0]));
    return FOC_SET;
}

static int ui_focus_item_enabled(int idx)
{
    if (S->cur_page == PAGE_SETTING && idx == 19)
        return deep_toggle_ready();
    return 1;
}

static int ui_modal_active(void)
{
    return (S->popup_id != FT8_POPUP_NONE ||
            S->kb_target != KB_NONE ||
            S->band_popup_open ||
            S->log_detail_open ||
            S->js8_detail[0]);
}

void ft8_ui_reset_focus(void)
{
    if (!S)
        return;
    if (S->cur_page == PAGE_OPERATE)
        S->ui_focus = 4u; /* SoftBar TX NEXT */
    else if (S->cur_page == PAGE_LOG)
        S->ui_focus = 2u; /* QSO DETAIL */
    else
        S->ui_focus = 0u;
    S->log_detail_focus = 3u;
}

/* ============================================================================
 * TopBar (Frosted Glass V3.0.1 Header)
 * ============================================================================ */

static void draw_topbar(uint32_t fb, const fsx_v3_radio_state_ex_t *rs)
{
    const int radio_tx = (rs->is_tx != 0u);
    const int app_tx   = (S->tx_phase == FT8_TX_SENDING || S->tx_phase == FT8_TX_DRAINING);
    const int is_tx    = (radio_tx || app_tx);
    const int tx_armed = (S->tx_phase == FT8_TX_ARMED && !is_tx);

    draw_glass_card(fb, TOP_CARD_X, TOP_CARD_Y, TOP_CARD_W, TOP_CARD_H, 11,
                    is_tx ? COL_TOPBAR_TX : COL_TOPBAR_RX, 255u, COL_BORDER_HI, 0);
    if (is_tx)
        K->gfx.fill_rect(fb, 18u, 38u, 764u, 2u, COL_RED);

    /* 1. RX / ARM / TX status pill (x=12..62) */
    const char *pill_txt = is_tx ? T(FT8_STR_TX) : (tx_armed ? T(FT8_STR_ARM) : T(FT8_STR_RX));
    uint16_t pill_bg = is_tx ? COL_RED_BTN : (tx_armed ? COL_AMBER : COL_GREEN_DARK);
    uint16_t pill_fg = tx_armed ? COL_SAFE_BLACK : COL_WHITE;
    uint16_t pill_bd = is_tx ? COL_RED : (tx_armed ? COL_AMBER : COL_GREEN);
    draw_pill_btn(fb, 12, 8, 50, 28, 8, pill_txt, pill_bg, 245u, pill_fg, pill_bd, FT8_FONT_SMALL, 0);

    /* 2. Active VFO Frequency (x=68..202) -> Tap opens Radio Quick Control */
    uint64_t active_hz = ft8_radio_active_hz(rs);
    uint64_t disp_hz = (radio_tx && rs->split_enabled && rs->tx_vfo_hz)
                     ? rs->tx_vfo_hz
                     : active_hz;
    char fbuf[20];
    fmt_freq_mhz(disp_hz, fbuf, sizeof(fbuf));
    int has_tag = (rs->split_enabled || S->tx_split_active || rs->active_vfo) ? 1 : 0;
    draw_text_clipped(fb, 68, text_center_y(4, 36, FT8_FONT_MEDIUM),
                      has_tag ? 106 : 132, fbuf, COL_WHITE, FT8_FONT_MEDIUM);
    if (has_tag) {
        int is_sp = (rs->split_enabled || S->tx_split_active);
        draw_pill_btn(fb, 178, 12, 20, 20, 5, is_sp ? "S" : "B",
                      is_sp ? COL_AMBER : COL_CARD_ALT, 245u,
                      is_sp ? COL_SAFE_BLACK : COL_CYAN,
                      is_sp ? COL_AMBER : COL_CYAN_DEEP, FT8_FONT_SMALL, 0);
    }

    /* 3. Smart Telemetry Well (x=204..400) -> Tap opens Radio Quick Control */
    if (rs->tx_inhibited && (is_tx || tx_armed)) {
        draw_pill_btn(fb, 204, 8, 196, 28, 8, T(FT8_STR_TX_INHIBITED),
                      COL_RED_BTN, 248u, COL_WHITE, COL_WHITE, FT8_FONT_SMALL, 0);
    } else if (is_tx) {
        char swr_lbl[16];
        uint16_t swr_fg = COL_MUTED;
        uint16_t swr_bd = COL_BORDER;
        if (rs->swr_x100 >= 999u) {
            ft8_rt_strlcpy(swr_lbl, "SWR >9.9", sizeof(swr_lbl));
            swr_fg = COL_RED; swr_bd = COL_RED;
        } else if (rs->swr_x100 >= 100u) {
            ft8_rt_snprintf(swr_lbl, sizeof(swr_lbl), "SWR %u.%02u",
                            (unsigned)(rs->swr_x100 / 100u), (unsigned)(rs->swr_x100 % 100u));
            if (rs->swr_x100 >= 250u)      { swr_fg = COL_RED;   swr_bd = COL_RED; }
            else if (rs->swr_x100 >= 180u) { swr_fg = COL_AMBER; swr_bd = COL_AMBER; }
            else                           { swr_fg = COL_GREEN; swr_bd = COL_GREEN; }
        } else {
            ft8_rt_strlcpy(swr_lbl, "SWR --", sizeof(swr_lbl));
        }
        draw_pill_btn(fb, 204, 8, 96, 28, 7, swr_lbl, COL_WELL_BG, 240u, swr_fg, swr_bd, FT8_FONT_SMALL, 0);

        char pwr_lbl[16];
        unsigned dw = rs->tx_power_deciwatts;
        if (dw == 0u) ft8_rt_strlcpy(pwr_lbl, "PWR --", sizeof(pwr_lbl));
        else if (dw % 10u != 0u) ft8_rt_snprintf(pwr_lbl, sizeof(pwr_lbl), "%u.%uW", dw / 10u, dw % 10u);
        else ft8_rt_snprintf(pwr_lbl, sizeof(pwr_lbl), "%uW", dw / 10u);

        draw_glass_card(fb, 304, 8, 96, 28, 7, COL_WELL_BG, 240u, COL_BORDER, 0);
        draw_centered_text(fb, 306, 7, 92, 20, pwr_lbl, dw ? COL_AMBER : COL_MUTED, FT8_FONT_SMALL);
        K->gfx.fill_rect(fb, 312u, 30u, 80u, 4u, COL_CARD_ALT);
        if (rs->po_meter_valid && rs->po_meter_raw) {
            uint32_t bw = ((uint32_t)rs->po_meter_raw * 80u + 127u) / 255u;
            if (bw > 80u) bw = 80u;
            if (bw > 0u) K->gfx.fill_rect(fb, 312u, 30u, bw, 4u, COL_AMBER);
        }
    } else {
        draw_glass_card(fb, 204, 7, 196, 30, 8, COL_WELL_BG, 225u, COL_BORDER, 0);
        const char *mname = (rs->mode < 12u) ? RADIO_MODE_NAMES[rs->mode] : "DATA-U";
        uint16_t bw = rs->filter_hz ? rs->filter_hz : 3000u;
        char info[32];
        if (bw >= 1000u)
            ft8_rt_snprintf(info, sizeof(info), "%s %u.%uk", mname,
                            (unsigned)(bw / 1000u), (unsigned)((bw % 1000u) / 100u));
        else
            ft8_rt_snprintf(info, sizeof(info), "%s %uHz", mname, (unsigned)bw);
        draw_text_clipped(fb, 211, 6, 182, info, COL_TEXT_SUB, FT8_FONT_SMALL);

        K->gfx.fill_rect(fb, 211u, 30u, 182u, 4u, COL_CARD_ALT);
        uint32_t sbw = ((uint32_t)rs->s_meter_raw * 182u) / 255u;
        if (sbw > 182u) sbw = 182u;
        if (sbw > 0u) {
            uint32_t g_w = sbw < 112u ? sbw : 112u;
            K->gfx.fill_rect(fb, 211u, 30u, g_w, 4u, COL_GREEN);
            if (sbw > 112u) {
                uint32_t a_w = (sbw < 154u ? sbw : 154u) - 112u;
                K->gfx.fill_rect(fb, 323u, 30u, a_w, 4u, COL_AMBER);
            }
            if (sbw > 154u)
                K->gfx.fill_rect(fb, 365u, 30u, sbw - 154u, 4u, COL_RED);
        }
    }

    /* 4. Mode + Band Quick Pill (x=406..544) -> Tap opens Quick Band Popup */
    char band_s[16], mb_lbl[28];
    ft8_app_band_label(active_hz, band_s, sizeof(band_s));
    ft8_rt_snprintf(mb_lbl, sizeof(mb_lbl), "%s · %s", ft8_modes[S->mode].name, band_s);
    draw_pill_btn(fb, 406, 8, 138, 28, 8, mb_lbl,
                  COL_CYAN_DARK, 242u, COL_CYAN, COL_CYAN_DEEP, FT8_FONT_SMALL, 0);

    /* 5. Operating Status Badge (x=550..672) */
    char tx_buf[20];
    const char *b_txt = (S->mode == MODE_JS8) ? T(FT8_STR_NORMAL) : T(FT8_STR_RX);
    uint16_t b_bg = COL_CYAN_DARK;
    uint16_t b_fg = COL_CYAN;
    uint16_t b_bd = COL_CYAN_DEEP;
    uint16_t dot_c = COL_GREEN;

    if (S->align_state == ALIGN_WAIT) {
        b_txt = T(FT8_STR_ALIGN);
        b_bg = COL_AMBER_DARK; b_fg = COL_AMBER; b_bd = COL_AMBER; dot_c = COL_AMBER;
    } else if (is_tx) {
        ft8_rt_snprintf(tx_buf, sizeof(tx_buf), "TX %u", (unsigned)ft8_app_tx_offset_hz());
        b_txt = tx_buf;
        b_bg = COL_RED_BTN; b_fg = COL_WHITE; b_bd = COL_RED; dot_c = COL_WHITE;
    } else if (S->tx_phase == FT8_TX_ARMED) {
        b_txt = S->full_enabled ? (S->auto_state == AUTO_CQ ? T(FT8_STR_AUTO_CQ) : T(FT8_STR_AUTO_ARM))
                                : T(FT8_STR_ARM);
        b_bg = COL_AMBER; b_fg = COL_SAFE_BLACK; b_bd = COL_AMBER; dot_c = COL_SAFE_BLACK;
    } else {
        uint8_t dp = ft8_dsp_deep_pass(S->dsp);
        if (dp != 0u) {
            static const char *const deep_lbl3[5] = { "RX", "DEEP 1/3", "DEEP 2/3", "DEEP 3/3", "DEEP A7" };
            static const char *const deep_lbl2[5] = { "RX", "DEEP 1/2", "DEEP 2/2", "DEEP 2/2", "DEEP A7" };
            const char *const *lbl = (S->mode == MODE_JS8) ? deep_lbl3 : deep_lbl2;
            b_txt = lbl[dp <= 4u ? dp : 1u];
            b_bg = COL_AMBER_DARK; b_fg = COL_FOCUS; b_bd = COL_AMBER; dot_c = COL_AMBER;
        } else if (S->full_enabled) {
            b_txt = T(FT8_STR_FULL_AUTO);
            b_bg = COL_GREEN_DARK; b_fg = COL_GREEN; b_bd = COL_GREEN; dot_c = COL_GREEN;
        } else if (!S->has_audio_tx && !S->has_radio_ctrl) {
            b_txt = T(FT8_STR_RX_ONLY);
            b_bg = COL_CARD_ALT; b_fg = COL_AMBER; b_bd = COL_AMBER_DARK; dot_c = COL_AMBER;
        } else if (S->deep_decode && !ft8_dsp_deep_available(S->dsp)) {
            b_txt = T(FT8_STR_NO_DEEP);
            b_bg = COL_RED_DARK; b_fg = COL_RED; b_bd = COL_RED; dot_c = COL_RED;
        } else if (S->deep_decode) {
            b_txt = T(FT8_STR_RX_DEEP);
            b_bg = COL_CYAN_DARK; b_fg = COL_CYAN; b_bd = COL_CYAN_DEEP; dot_c = COL_CYAN;
        }
    }
    draw_glass_card(fb, 550, 8, 122, 28, 8, b_bg, 245u, b_bd, 0);
    if (K->gfx.fill_circle_aa)
        K->gfx.fill_circle_aa(fb, 562 * 256, 22 * 256, 4 * 256, dot_c, 240u);
    draw_centered_text(fb, 570, 8, 98, 28, b_txt, b_fg, FT8_FONT_SMALL);

    /* 6. UTC Clock Pill (x=678..788) -> Tap opens UTC Clock & Sync Popup */
    struct ft8_datetime udt;
    ft8_app_get_utc_adjusted(&udt, 0);
    char clk[16];
    if (S->has_utc || udt.year > 1970u)
        ft8_rt_snprintf(clk, sizeof(clk), "%02u:%02u:%02uZ",
                        (unsigned)udt.hour, (unsigned)udt.min, (unsigned)udt.sec);
    else
        ft8_rt_strlcpy(clk, "--:--:--Z", sizeof(clk));
    int low_v = (rs->vdd_deci_volts > 0u && rs->vdd_deci_volts < 105u);
    draw_pill_btn(fb, 678, 8, 110, 28, 8, clk, COL_WELL_BG, 230u,
                  low_v ? COL_AMBER : COL_WHITE, low_v ? COL_AMBER : COL_BORDER, FT8_FONT_SMALL, 0);
}

/* ============================================================================
 * Bottom SoftBar Dock (6 V3 Glass Pill Buttons, Identical Slot Semantics)
 * ============================================================================ */

static void draw_softbar(uint32_t fb)
{
    draw_glass_card(fb, DOCK_X, DOCK_Y, DOCK_W, DOCK_H, 11, COL_DOCK_TINT, 255u, COL_BORDER_HI, 0);

    int focus_slot = -1;
    if (!ui_modal_active()) {
        int n = 0;
        const struct ft8_focus_item *tbl = ui_page_focus_table(&n);
        if ((int)S->ui_focus < n && tbl[S->ui_focus].sb_slot >= 0)
            focus_slot = tbl[S->ui_focus].sb_slot;
    }

    char align_lbl[20];
    if (S->align_state == ALIGN_WAIT) {
        int32_t rem = (S->align_last_rem_s >= 0) ? S->align_last_rem_s : (int32_t)(FT8_ALIGN_TIMEOUT_MS / 1000u);
        ft8_rt_snprintf(align_lbl, sizeof(align_lbl), "%s %ds", T(FT8_STR_ALIGN), (int)rem);
    } else {
        ft8_rt_strlcpy(align_lbl, T(FT8_STR_SK_AUTO_ALIGN), sizeof(align_lbl));
    }

    const char *labels[6] = { T(FT8_STR_SK_BACK), "", "", "", "", T(FT8_STR_SK_HALT_TX) };
    uint16_t bgs[6] = { COL_CARD_ALT, COL_CARD_ALT, COL_CARD_ALT, COL_CARD_ALT, COL_CARD_ALT, COL_RED_DARK };
    uint16_t fgs[6] = { COL_WHITE, COL_WHITE, COL_WHITE, COL_WHITE, COL_WHITE, COL_WHITE };
    uint16_t bds[6] = { COL_BORDER_HI, COL_BORDER_HI, COL_BORDER_HI, COL_BORDER_HI, COL_BORDER_HI, COL_RED };

    int tx_busy = (S->tx_phase != FT8_TX_IDLE || S->full_enabled || S->auto_state != AUTO_OFF);
    if (tx_busy) {
        bgs[5] = COL_RED_BTN;
        bds[5] = COL_WHITE;
    }

    if (S->cur_page == PAGE_OPERATE) {
        labels[1] = T(FT8_STR_SK_TX_NEXT);
        bgs[1]    = tx_busy ? COL_TEAL_BTN : COL_CYAN_DARK;
        fgs[1]    = tx_busy ? COL_WHITE : COL_CYAN;
        bds[1]    = tx_busy ? COL_CYAN : COL_CYAN_DEEP;
        labels[2] = T(FT8_STR_SK_TX_MSG);
        labels[3] = T(FT8_STR_SK_LOG);
        labels[4] = T(FT8_STR_SK_SETTING);
    } else if (S->cur_page == PAGE_TX) {
        labels[1] = T(FT8_STR_SK_TX_NEXT);
        bgs[1]    = tx_busy ? COL_TEAL_BTN : COL_CYAN_DARK;
        fgs[1]    = tx_busy ? COL_WHITE : COL_CYAN;
        bds[1]    = tx_busy ? COL_CYAN : COL_CYAN_DEEP;
        if (S->mode != MODE_JS8) {
            labels[2] = T(FT8_STR_SK_CALL_CQ);
            bgs[2]    = COL_GREEN_DARK;
            fgs[2]    = COL_GREEN;
            bds[2]    = COL_GREEN;
            labels[3] = T(FT8_STR_SK_EDIT_DX);
        }
        labels[4] = (S->mode == MODE_JS8) ? T(FT8_STR_SK_EDIT_TEXT) : T(FT8_STR_SK_EDIT_FREE);
    } else if (S->cur_page == PAGE_LOG) {
        labels[1] = T(FT8_STR_SK_BAND_FLT);
        if (S->log_band_filter) {
            bgs[1] = COL_TEAL_BTN; bds[1] = COL_CYAN;
        }
        labels[2] = T(FT8_STR_SK_QSO_DETAIL);
        labels[3] = T(FT8_STR_SK_RELOAD_LOG);
        labels[4] = T(FT8_STR_SK_SET_DX);
        bgs[4]    = COL_GREEN_DARK;
        fgs[4]    = COL_GREEN;
        bds[4]    = COL_GREEN;
    } else {
        labels[1] = T(FT8_STR_SK_SYNC_DT);
        bgs[1]    = COL_CYAN_DARK;
        fgs[1]    = COL_CYAN;
        bds[1]    = COL_CYAN_DEEP;
        labels[2] = align_lbl;
        bgs[2]    = (S->align_state == ALIGN_WAIT) ? COL_AMBER : COL_AMBER_DARK;
        fgs[2]    = (S->align_state == ALIGN_WAIT) ? COL_SAFE_BLACK : COL_AMBER;
        bds[2]    = COL_AMBER;
        labels[3] = T(FT8_STR_SK_RESET_DEF);
        bgs[3]    = COL_RED_DARK;
        fgs[3]    = COL_RED;
        bds[3]    = COL_RED;
        labels[4] = T(FT8_STR_SK_SAVE_CFG);
        bgs[4]    = COL_GREEN_DARK;
        fgs[4]    = COL_GREEN;
        bds[4]    = COL_GREEN;
    }

    int modal = ui_modal_active();
    for (int i = 0; i < 6; ++i) {
        int bx = DOCK_BTN_X0 + i * DOCK_BTN_STEP;
        int foc = (focus_slot == i);
        if (!labels[i][0]) {
            draw_glass_card(fb, bx, DOCK_BTN_Y, DOCK_BTN_W, DOCK_BTN_H, 9, COL_CARD_IDLE, 240u, COL_BORDER, foc);
        } else if (modal && i >= 1 && i <= 4) {
            draw_pill_btn(fb, bx, DOCK_BTN_Y, DOCK_BTN_W, DOCK_BTN_H, 9,
                          labels[i], COL_CARD_IDLE, 210u, COL_MUTED, COL_BORDER, FT8_FONT_SMALL, 0);
        } else {
            draw_pill_btn(fb, bx, DOCK_BTN_Y, DOCK_BTN_W, DOCK_BTN_H, 9,
                          labels[i], bgs[i], 245u, fgs[i], bds[i], FT8_FONT_SMALL, foc);
        }
    }
}

/* ============================================================================
 * Operate Page: Strip-Blitted Spectrum & Waterfall + Decoded Message Rows
 * ============================================================================ */

static uint16_t row_fg_color(const struct ft8_rx_row *r)
{
    if (r->has_my) return COL_RED;
    if (r->worked) return COL_MUTED;
    if (r->is_new_grid_hot) return COL_HOT_TEXT;
    if (r->is_cq) return COL_GREEN;
    return COL_WHITE;
}

static void draw_decode_row(uint32_t fb, int x, int y, int w, int h,
                            const struct ft8_rx_row *r, int selected)
{
    if (r->is_sep) {
        draw_glass_card(fb, x, y, w, h - 1, 4, COL_CARD_IDLE, 250u, COL_BORDER, 0);
        int mid_y = y + (h - 1) / 2;
        int txt_w = (int)measure_aa(r->text, FT8_FONT_SMALL) + 14;
        int gap_l = x + (w - txt_w) / 2;
        int gap_r = gap_l + txt_w;
        if (gap_l > x + 10)
            K->gfx.fill_rect(fb, (uint32_t)(x + 8), (uint32_t)mid_y, (uint32_t)(gap_l - x - 10), 1u, COL_BORDER_HI);
        if (gap_r + 10 < x + w)
            K->gfx.fill_rect(fb, (uint32_t)(gap_r + 2), (uint32_t)mid_y, (uint32_t)(x + w - 10 - gap_r), 1u, COL_BORDER_HI);
        draw_centered_text(fb, x + 4, y, w - 8, h - 1, r->text, COL_AMBER, FT8_FONT_SMALL);
        return;
    }

    int hot = (r->is_new_grid_hot && !r->worked) ? 1 : 0;
    uint16_t bg = selected ? (hot ? COL_CARD_HOT_SEL : COL_CARD_SEL)
                           : (hot ? COL_CARD_HOT : COL_CARD_BG);
    K->gfx.fill_rect(fb, (uint32_t)x, (uint32_t)y, (uint32_t)w, (uint32_t)(h - 1), bg);

    if (selected) {
        draw_hairline_box(fb, x, y, w, h - 1, 0, COL_FOCUS);
        K->gfx.fill_rect(fb, (uint32_t)x, (uint32_t)y, 3u, (uint32_t)(h - 1), COL_FOCUS);
    } else if (r->has_my) {
        K->gfx.fill_rect(fb, (uint32_t)x, (uint32_t)(y + 2), 3u, (uint32_t)(h - 5), COL_RED);
    } else if (hot) {
        K->gfx.fill_rect(fb, (uint32_t)x, (uint32_t)(y + 1), 4u, (uint32_t)(h - 3), COL_FOCUS);
    } else if (r->is_cq) {
        K->gfx.fill_rect(fb, (uint32_t)x, (uint32_t)(y + 2), 3u, (uint32_t)(h - 5),
                         r->worked ? COL_MUTED : COL_GREEN);
    }

    char meta[20];
    meta[0] = '\0';
    if (r->cc[0] && r->distance_km != FT8_DISTANCE_UNKNOWN)
        ft8_rt_snprintf(meta, sizeof(meta), "%s %ukm", r->cc, (unsigned)r->distance_km);
    else if (r->cc[0])
        ft8_rt_strlcpy(meta, r->cc, sizeof(meta));
    else if (r->distance_km != FT8_DISTANCE_UNKNOWN)
        ft8_rt_snprintf(meta, sizeof(meta), "%ukm", (unsigned)r->distance_km);

    int meta_w = meta[0] ? (int)measure_aa(meta, FT8_FONT_SMALL) : 0;
    int text_w = w - 12 - (meta_w > 0 ? meta_w + 8 : 0);
    if (text_w < 60) text_w = 60;

    char line[FT8_MESSAGE_CHARS + 8];
    char *p = line;
    p = fmt_i32_pad(p, r->snr_db, 1);
    *p++ = ' ';
    size_t rem = sizeof(line) - (size_t)(p - line);
    ft8_rt_strlcpy(p, r->text, rem);

    int ty = text_center_y(y, h - 1, FT8_FONT_SMALL);
    int drawn_w = draw_text_clipped_w(fb, x + 7, ty, text_w, line, row_fg_color(r), FT8_FONT_SMALL);

    if (meta_w > 0 && x + w - 5 - meta_w > x + 7) {
        uint16_t mcol = r->worked ? COL_MUTED : (hot ? COL_FOCUS : COL_CYAN);
        draw_text_clipped(fb, x + w - 5 - meta_w, ty, meta_w + 2, meta, mcol, FT8_FONT_SMALL);
    }

    if (r->worked && drawn_w > 0) {
        int mid_y = y + (h - 1) / 2;
        int end_x = x + 7 + drawn_w;
        if (end_x > x + 7 + text_w)
            end_x = x + 7 + text_w;
        if (end_x > x + 7)
            K->gfx.fill_rect(fb, (uint32_t)(x + 7), (uint32_t)mid_y, (uint32_t)(end_x - (x + 7)), 1u, COL_MUTED);
    }
}

static void draw_spectrum_and_waterfall(uint32_t fb, unsigned tx_hz)
{
    int rx_col = (int)(((int32_t)S->rx_offset_hz - 200) * OP_PLOT_W / 2800);
    int tx_col = (int)(((int32_t)tx_hz - 200) * OP_PLOT_W / 2800);
    if (rx_col < 0) rx_col = 0;
    if (rx_col >= OP_PLOT_W) rx_col = OP_PLOT_W - 1;
    if (tx_col < 0) tx_col = 0;
    if (tx_col >= OP_PLOT_W) tx_col = OP_PLOT_W - 1;

    /* 1. Horizontal Live Spectrum via cacheable strip buffer (zero VRAM reads) */
    if (S->blit_buf && K->gfx.blit_rect) {
        static int16_t s_y_curve[OP_PLOT_W];
        for (int col = 0; col < OP_PLOT_W; ++col) {
            int b = (col * (FT8_NUM_BINS - 1)) / (OP_PLOT_W - 1);
            float v = S->spec_live[b];
            if (!(v >= 0.0f && v <= 100.0f)) v = 0.0f;
            int py = (OP_SPEC_H - 2) - (int)(v * (float)(OP_SPEC_H - 4) * 0.01f);
            if (py < 1) py = 1;
            if (py >= OP_SPEC_H - 1) py = OP_SPEC_H - 1;
            s_y_curve[col] = (int16_t)py;
        }
        const uint16_t fill_col = safe565(FT8_RGB565(16, 76, 114));
        const uint16_t grid_col = safe565(FT8_RGB565(24, 40, 62));
        for (int r0 = 0; r0 < OP_SPEC_H; r0 += (int)FT8_BLIT_STRIP_H) {
            int sh = OP_SPEC_H - r0;
            if (sh > (int)FT8_BLIT_STRIP_H) sh = (int)FT8_BLIT_STRIP_H;
            for (int dr = 0; dr < sh; ++dr) {
                int row = r0 + dr;
                uint16_t *dst_row = S->blit_buf + (size_t)dr * (size_t)OP_PLOT_W;
                for (int col = 0; col < OP_PLOT_W; ++col) {
                    int yc = (int)s_y_curve[col];
                    int yp = (col > 0) ? (int)s_y_curve[col - 1] : yc;
                    int y_lo = (yc < yp) ? yc : yp;
                    int y_hi = (yc > yp) ? yc : yp;
                    uint16_t px = (row == OP_SPEC_H / 2) ? grid_col : COL_WELL_BG;
                    if (row > yc)
                        px = fill_col;
                    if (row >= y_lo && row <= y_hi)
                        px = COL_CYAN;
                    dst_row[col] = px;
                }
                dst_row[rx_col] = blend565(dst_row[rx_col], COL_FOCUS, 220u);
                dst_row[tx_col] = blend565(dst_row[tx_col], COL_RED, 235u);
            }
            K->gfx.blit_rect(fb, S->blit_buf, (uint32_t)OP_PLOT_X, (uint32_t)(OP_SPEC_Y + r0),
                             (uint32_t)OP_PLOT_W, (uint32_t)sh, (uint32_t)OP_PLOT_W);
        }
    } else {
        K->gfx.fill_rect(fb, (uint32_t)OP_PLOT_X, (uint32_t)OP_SPEC_Y,
                         (uint32_t)OP_PLOT_W, (uint32_t)OP_SPEC_H, COL_WELL_BG);
    }

    /* 2. Horizontal Waterfall via strip-blitted cacheable S->blit_buf */
    if (S->wf_vis && S->blit_buf && K->gfx.blit_rect) {
        uint32_t head = __atomic_load_n(&S->wf_vis_head, __ATOMIC_ACQUIRE) % FT8_WF_VIS_ROWS;
        for (int r0 = 0; r0 < OP_WF_H; r0 += (int)FT8_BLIT_STRIP_H) {
            int sh = OP_WF_H - r0;
            if (sh > (int)FT8_BLIT_STRIP_H) sh = (int)FT8_BLIT_STRIP_H;
            for (int dr = 0; dr < sh; ++dr) {
                int r = r0 + dr;
                uint32_t ring_idx = (head + FT8_WF_VIS_ROWS - 1u - (uint32_t)r) % FT8_WF_VIS_ROWS;
                const uint8_t *src_row = S->wf_vis + ring_idx * FT8_WF_VIS_BINS;
                uint16_t *dst_row = S->blit_buf + (size_t)dr * (size_t)OP_PLOT_W;
                ft8_dsp_lut_blit_i8_to_565(src_row, dst_row, S->wf_lut, FT8_WF_VIS_BINS, (uint32_t)OP_PLOT_W);
                dst_row[rx_col] = blend565(dst_row[rx_col], COL_FOCUS, 220u);
                dst_row[tx_col] = blend565(dst_row[tx_col], COL_RED, 235u);
            }
            K->gfx.blit_rect(fb, S->blit_buf, (uint32_t)OP_PLOT_X, (uint32_t)(OP_WF_Y + r0),
                             (uint32_t)OP_PLOT_W, (uint32_t)sh, (uint32_t)OP_PLOT_W);
        }
    } else {
        K->gfx.fill_rect(fb, (uint32_t)OP_PLOT_X, (uint32_t)OP_WF_Y,
                         (uint32_t)OP_PLOT_W, (uint32_t)OP_WF_H, COL_WELL_BG);
    }

    /* Subtle divider between spectrum and waterfall + crisp outer frame */
    K->gfx.fill_rect(fb, (uint32_t)OP_PLOT_X, (uint32_t)(OP_WF_Y - 1), (uint32_t)OP_PLOT_W, 1u, COL_BORDER);
    draw_hairline_box(fb, OP_PLOT_X, OP_SPEC_Y, OP_PLOT_W, OP_SPEC_H + 1 + OP_WF_H, 0, COL_BORDER);
}

static void draw_page_operate(uint32_t fb, const struct ft8_datetime *dt)
{
    unsigned tx_hz = ft8_app_tx_offset_hz();

    /* Zone A: Glass Card holding Left Slot Telemetry + Right Spectrum/Waterfall */
    draw_glass_card(fb, OP_ZA_X, OP_ZA_Y, OP_ZA_W, OP_ZA_H, 10, COL_CARD_BG, 255u, COL_BORDER_HI, 0);

    char tbuf[12];
    char *tp = fmt_u32_pad(tbuf, dt->hour, 2);
    *tp++ = ':';
    fmt_u32_pad(tp, dt->min, 2);
    draw_centered_text(fb, OP_ZA_X + 2, OP_ZA_Y + 4, OP_LEFT_W - 2, 20, tbuf, COL_FOCUS, FT8_FONT_SMALL);
    draw_centered_text(fb, OP_ZA_X + 2, OP_ZA_Y + 25, OP_LEFT_W - 2, 20, slot_label(S->slot_parity), COL_WHITE, FT8_FONT_SMALL);

    int bar_max = OP_LEFT_W - 12;
    int pbar = (int)((uint32_t)S->slot_elapsed_ms * (uint32_t)bar_max / ft8_modes[S->mode].period_ms);
    if (pbar < 0) pbar = 0;
    if (pbar > bar_max) pbar = bar_max;
    K->gfx.fill_rect(fb, (uint32_t)(OP_ZA_X + 6), (uint32_t)(OP_ZA_Y + 49), (uint32_t)bar_max, 6u, COL_WELL_BG);
    if (pbar > 0)
        K->gfx.fill_rect(fb, (uint32_t)(OP_ZA_X + 6), (uint32_t)(OP_ZA_Y + 49), (uint32_t)pbar, 6u,
                         (S->tx_phase == FT8_TX_SENDING) ? COL_RED : COL_CYAN);

    char fbuf[10];
    fmt_u32_pad(fbuf, tx_hz, 1);
    draw_centered_text(fb, OP_ZA_X + 2, OP_ZA_Y + 60, OP_LEFT_W - 2, 20, "TX", COL_RED, FT8_FONT_SMALL);
    draw_centered_text(fb, OP_ZA_X + 2, OP_ZA_Y + 80, OP_LEFT_W - 2, 20, fbuf, COL_RED, FT8_FONT_SMALL);

    draw_spectrum_and_waterfall(fb, tx_hz);

    /* Zone B: SPLIT / WIDE Banner Pill */
    draw_glass_card(fb, 6, OP_ZB_Y, 788, OP_ZB_H, 6, COL_CARD_ALT, 250u, COL_BORDER, 0);
    char bnr[96];
    if (S->cfg.view_mode == 0u) {
        ft8_rt_snprintf(bnr, sizeof(bnr), "%s  |  %s%s:%u%s   %s%s:%u%s   %s%s",
                        T(FT8_STR_VIEW_SPLIT),
                        S->focus_col == 0u ? "[" : "", slot_label(0), (unsigned)S->slot_last_count[0],
                        S->focus_col == 0u ? "]" : "",
                        S->focus_col == 1u ? "[" : "", slot_label(1), (unsigned)S->slot_last_count[1],
                        S->focus_col == 1u ? "]" : "",
                        S->dx_call[0] ? "DX: " : "", S->dx_call[0] ? S->dx_call : "");
    } else {
        ft8_rt_snprintf(bnr, sizeof(bnr), "%s  |  %s:%u   %s:%u   %s%s",
                        T(FT8_STR_VIEW_WIDE),
                        slot_label(0), (unsigned)S->slot_last_count[0],
                        slot_label(1), (unsigned)S->slot_last_count[1],
                        S->dx_call[0] ? "DX: " : "", S->dx_call[0] ? S->dx_call : "");
    }
    draw_text_clipped(fb, 14, text_center_y(OP_ZB_Y, OP_ZB_H, FT8_FONT_SMALL), 772, bnr, COL_FOCUS, FT8_FONT_SMALL);

    /* Zone C: Decoded Message Panels */
    if (S->cfg.view_mode == 0u) {
        int col_w = 391;
        int row_h = OP_ZC_H / FT8_SPLIT_ROWS; /* 32 px */
        for (int col = 0; col < 2; ++col) {
            int bx = (col == 0) ? 6 : 403;
            int active_col = ((int)S->focus_col == col);
            draw_glass_card(fb, bx, OP_ZC_Y, col_w, OP_ZC_H, 8, COL_CARD_IDLE, 255u,
                            active_col ? COL_CYAN_DEEP : COL_BORDER, 0);
            if (active_col)
                K->gfx.fill_rect(fb, (uint32_t)(bx + 6), (uint32_t)OP_ZC_Y, (uint32_t)(col_w - 12), 2u, COL_AMBER);
            int total = (int)S->slot_total[col];
            int start = (int)S->slot_scroll[col];
            if (start < 0) start = 0;
            if (total == 0) {
                draw_centered_text(fb, bx + 8, OP_ZC_Y + 70, col_w - 16, 26,
                                   T(FT8_STR_WAIT_DECODE), COL_MUTED, FT8_FONT_SMALL);
                continue;
            }
            int rw = (total > FT8_SPLIT_ROWS) ? (col_w - 8) : (col_w - 4);
            for (int i = 0; i < FT8_SPLIT_ROWS; ++i) {
                int idx = start + i;
                if (idx >= total) break;
                draw_decode_row(fb, bx + 2, OP_ZC_Y + 2 + i * row_h, rw, row_h,
                                &S->slot_rows[col][idx], (S->focus_row == (col * FT8_MAX_RESULTS + idx)));
            }
            draw_scrollbar(fb, bx + col_w - 5, OP_ZC_Y + 3,
                           FT8_SPLIT_ROWS * row_h - 4, total, FT8_SPLIT_ROWS, start, active_col);
        }
    } else {
        int row_h = OP_ZC_H / FT8_WIDE_ROWS; /* 24 px */
        draw_glass_card(fb, 6, OP_ZC_Y, 788, OP_ZC_H, 8, COL_CARD_IDLE, 255u, COL_BORDER_HI, 0);
        int total = (int)S->wide_count;
        int start = (int)S->wide_scroll;
        if (start < 0) start = 0;
        if (total == 0) {
            draw_centered_text(fb, 16, OP_ZC_Y + 76, 768, 26,
                               T(FT8_STR_WAIT_DECODE), COL_MUTED, FT8_FONT_SMALL);
        } else {
            int rw = (total > FT8_WIDE_ROWS) ? 776 : 782;
            for (int i = 0; i < FT8_WIDE_ROWS; ++i) {
                int idx = start + i;
                if (idx >= total) break;
                draw_decode_row(fb, 9, OP_ZC_Y + 2 + i * row_h, rw, row_h,
                                &S->wide_rows[idx], (S->focus_row == idx));
            }
            draw_scrollbar(fb, 788, OP_ZC_Y + 3,
                           FT8_WIDE_ROWS * row_h - 4, total, FT8_WIDE_ROWS, start, 1);
        }
    }

    /* Bottom Status Card + 3 Quick Action Pills (y=376..428) */
    draw_glass_card(fb, 6, OP_BOT_Y, 430, OP_BOT_H, 9,
                    S->full_enabled ? COL_GREEN_DARK : COL_CARD_BG, 255u,
                    S->full_enabled ? COL_GREEN : COL_BORDER_HI, 0);
    char l1[72], l2[72];
    const char *st_pfx = (S->tx_phase == FT8_TX_SENDING) ? "TX: "
                       : (S->tx_phase == FT8_TX_ARMED ? "ARM: " : (S->full_enabled ? "AUTO: " : "RX: "));
    ft8_rt_snprintf(l1, sizeof(l1), "%s%s", st_pfx, S->tx_text[0] ? S->tx_text : S->cfg.my_call);
    if (S->full_enabled) {
        ft8_rt_snprintf(l2, sizeof(l2), "DX:%s  Q:%u  D:%u  |  TX:%uHz",
                        S->dx_call[0] ? S->dx_call : "---",
                        (unsigned)S->full_count, (unsigned)S->full_done, tx_hz);
    } else {
        ft8_rt_snprintf(l2, sizeof(l2), "DX:%s  |  RX:%u  TX:%uHz",
                        S->dx_call[0] ? S->dx_call : "---",
                        (unsigned)S->rx_offset_hz, tx_hz);
    }
    draw_text_clipped(fb, 14, OP_BOT_Y + 4, 414, l1, COL_FOCUS, FT8_FONT_SMALL);
    draw_text_clipped(fb, 14, OP_BOT_Y + 27, 414, l2, COL_TEXT_SUB, FT8_FONT_SMALL);

    draw_pill_btn(fb, 442, OP_BOT_Y, 114, OP_BOT_H, 9, slot_label(S->cfg.tx_slot),
                  COL_CYAN_DARK, 248u, COL_CYAN, COL_CYAN_DEEP, FT8_FONT_MEDIUM, 0);
    draw_pill_btn(fb, 562, OP_BOT_Y, 114, OP_BOT_H, 9,
                  S->cfg.tx_hold ? T(FT8_STR_TX_LOCK) : T(FT8_STR_TX_HOLD),
                  S->cfg.tx_hold ? COL_AMBER_DARK : COL_CARD_ALT, 248u,
                  S->cfg.tx_hold ? COL_FOCUS : COL_WHITE,
                  S->cfg.tx_hold ? COL_AMBER : COL_BORDER_HI, FT8_FONT_SMALL, 0);
    const char *sort_lbl = (S->cfg.sort_mode == FT8_SORT_DB) ? T(FT8_STR_SORT_DB)
                         : (S->cfg.sort_mode == FT8_SORT_KM ? T(FT8_STR_SORT_KM) : T(FT8_STR_SORT_RARE));
    draw_pill_btn(fb, 682, OP_BOT_Y, 112, OP_BOT_H, 9, sort_lbl,
                  COL_CARD_ALT, 248u, COL_TEXT_SUB, COL_BORDER_HI, FT8_FONT_SMALL, 0);
}

/* ============================================================================
 * TX Page (TX Messages + Auto QSO / Full Auto Queue)
 * ============================================================================ */

static void draw_page_tx(uint32_t fb, const fsx_v3_radio_state_ex_t *rs)
{
    draw_glass_card(fb, 10, 46, 456, 382, 10, COL_CARD_BG, 255u, COL_BORDER_HI, 0);
    draw_text_clipped(fb, 22, 51, 430, T(FT8_STR_TX_MSGS_HDR), COL_CYAN, FT8_FONT_SMALL);

    if (S->mode == MODE_JS8) {
        draw_left_btn(fb, 20, 78, 436, 52, 8,
                      S->js8_text[0] ? S->js8_text : T(FT8_STR_JS8_ENTER_TEXT),
                      COL_WELL_BG, S->js8_text[0] ? COL_FOCUS : COL_MUTED, COL_CYAN_DEEP, 0);
        char hz_buf[20];
        ft8_rt_snprintf(hz_buf, sizeof(hz_buf), "%u Hz", (unsigned)S->cfg.tx_offset_hz);
        draw_stepper(fb, 20, 354, 436, 64, T(FT8_STR_TX_AUDIO_FREQ), hz_buf);
        return;
    }

    for (unsigned i = 0u; i < FT8_TX_MESSAGES; ++i) {
        char msg[FT8_MESSAGE_CHARS], row[64];
        ft8_app_build_std_msg(i, msg, sizeof(msg));
        if (i == FT8_TX_FREE)      ft8_rt_snprintf(row, sizeof(row), "FREE: %s", msg);
        else if (i == FT8_TX_CQ)   ft8_rt_snprintf(row, sizeof(row), "Tx6 : %s", msg);
        else                       ft8_rt_snprintf(row, sizeof(row), "Tx%u : %s", i + 1u, msg);
        int ry = 78 + (int)i * 38;
        int sel = (S->tx_selection == i);
        draw_left_btn(fb, 20, ry, 436, 34, 7, row,
                      sel ? COL_CARD_SEL : COL_CARD_ALT,
                      sel ? COL_FOCUS : COL_WHITE,
                      sel ? COL_CYAN : COL_BORDER, sel);
    }

    char hz_buf[20];
    ft8_rt_snprintf(hz_buf, sizeof(hz_buf), "%u Hz", (unsigned)S->cfg.tx_offset_hz);
    draw_stepper(fb, 20, 354, 436, 64, T(FT8_STR_TX_AUDIO_FREQ), hz_buf);

    /* Right Card: Auto QSO & Full Auto */
    draw_glass_card(fb, 474, 46, 316, 382, 10, COL_CARD_BG, 255u, COL_BORDER_HI, 0);
    draw_text_clipped(fb, 486, 51, 292, T(FT8_STR_AUTO_HDR), COL_CYAN, FT8_FONT_SMALL);

    draw_pill_btn(fb, 484, 78, 296, 42, 8,
                  S->cfg.auto_qso ? T(FT8_STR_AUTO_QSO_ON) : T(FT8_STR_AUTO_QSO_OFF),
                  S->cfg.auto_qso ? COL_GREEN_DARK : COL_CARD_ALT, 248u,
                  S->cfg.auto_qso ? COL_GREEN : COL_WHITE,
                  S->cfg.auto_qso ? COL_GREEN : COL_BORDER_HI, FT8_FONT_SMALL, 0);

    draw_pill_btn(fb, 484, 128, 296, 42, 8,
                  S->full_enabled ? T(FT8_STR_STOP_FULL_AUTO) : T(FT8_STR_START_FULL_AUTO),
                  S->full_enabled ? COL_RED_BTN : COL_AMBER, 248u,
                  S->full_enabled ? COL_WHITE : COL_SAFE_BLACK,
                  S->full_enabled ? COL_RED : COL_FOCUS, FT8_FONT_SMALL, 0);

    char m1[16], m2[16], m3[16];
    ft8_rt_snprintf(m1, sizeof(m1), "QSO:%u", (unsigned)S->full_done);
    if (!S->cfg.full_auto_cq) ft8_rt_strlcpy(m2, "CQ:OFF", sizeof(m2));
    else if (S->cfg.cq_rounds <= 0) ft8_rt_strlcpy(m2, "CQ:INF", sizeof(m2));
    else ft8_rt_snprintf(m2, sizeof(m2), "CQ:%d", (int)S->cfg.cq_rounds);
    ft8_rt_snprintf(m3, sizeof(m3), "%u.%uW", (unsigned)(rs->tx_power_deciwatts / 10u),
                    (unsigned)(rs->tx_power_deciwatts % 10u));

    draw_pill_btn(fb, 484, 178, 94, 48, 8, m1, COL_WELL_BG, 245u, COL_GREEN, COL_BORDER, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, 584, 178, 96, 48, 8, m2, COL_WELL_BG, 245u, COL_FOCUS, COL_BORDER, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, 686, 178, 94, 48, 8, m3, COL_WELL_BG, 245u, COL_CYAN,  COL_BORDER, FT8_FONT_SMALL, 0);

    /* Candidate Queue Well */
    draw_glass_card(fb, 484, 234, 296, 184, 8, COL_WELL_BG, 250u, COL_BORDER, 0);
    char qhdr[40];
    ft8_rt_snprintf(qhdr, sizeof(qhdr), "%s (%u) · %s",
                    T(FT8_STR_QUEUE_HDR), (unsigned)S->full_count,
                    S->cfg.full_target_mode ? T(FT8_STR_TARGET_GRID) : T(FT8_STR_TARGET_CALL));
    draw_text_clipped(fb, 494, 240, 276, qhdr, COL_MUTED, FT8_FONT_SMALL);
    for (int i = 0; i < (int)S->full_count && i < 5; ++i) {
        const struct ft8_full_peer *p = &S->full_queue[i];
        const char *tag = p->calling_me ? "ME" : (p->is_rr73 ? "RR" : "CQ");
        char qline[40];
        ft8_rt_snprintf(qline, sizeof(qline), "%s %s %s %+d",
                        p->call, p->grid[0] ? p->grid : "----", tag, (int)p->db);
        uint16_t col = p->calling_me ? COL_RED : (p->is_new_grid ? COL_GREEN : COL_WHITE);
        draw_text_clipped(fb, 494, 268 + i * 28, 276, qline, col, FT8_FONT_SMALL);
    }
}

/* ============================================================================
 * ADIF Logbook Page + QSO Detail Modal
 * ============================================================================ */

static void log_set_selected_as_dx(void)
{
    unsigned fcount = ft8_log_filtered_count(S->log_band_filter);
    if (fcount == 0u || S->log_sel < 0 || (unsigned)S->log_sel >= fcount) {
        ft8_app_toast_str(FT8_STR_TOAST_NO_LOG_SEL, 1000u);
        return;
    }
    const struct ft8_log_entry *q = ft8_log_filtered_get(S->log_band_filter, (unsigned)S->log_sel);
    if (q && q->call[0]) {
        ft8_rt_strlcpy(S->dx_call, q->call, sizeof(S->dx_call));
        ft8_rt_strlcpy(S->dx_grid, q->grid, sizeof(S->dx_grid));
        ft8_app_toast_str(FT8_STR_TOAST_DX_FROM_LOG, 1100u);
    }
    S->log_detail_open = 0u;
    S->ui_dirty = 1u;
}

static void draw_page_log(uint32_t fb)
{
    draw_glass_card(fb, 10, 46, 780, 382, 10, COL_CARD_BG, 255u, COL_BORDER_HI, 0);
    draw_text_clipped(fb, 22, 52, 220, T(FT8_STR_LOG_HDR), COL_CYAN, FT8_FONT_SMALL);

    unsigned fcount = ft8_log_filtered_count(S->log_band_filter);
    if (fcount > 0u) {
        if (S->log_sel < 0) S->log_sel = 0;
        if (S->log_sel >= (int)fcount) S->log_sel = (int16_t)(fcount - 1u);
        int max_sc = ((int)fcount > FT8_LOG_VIS_ROWS) ? ((int)fcount - FT8_LOG_VIS_ROWS) : 0;
        if (S->log_scroll < 0) S->log_scroll = 0;
        if (S->log_scroll > max_sc) S->log_scroll = (int16_t)max_sc;
    } else {
        S->log_sel = 0;
        S->log_scroll = 0;
    }

    char lstat[64];
    if (fcount > 0u) {
        ft8_rt_snprintf(lstat, sizeof(lstat), "%u QSOs | %u GRIDS  (%u/%u)",
                        (unsigned)S->total_logged, (unsigned)S->worked_grid_count,
                        (unsigned)S->log_sel + 1u, fcount);
    } else {
        ft8_rt_snprintf(lstat, sizeof(lstat), "%u QSOs | %u GRIDS",
                        (unsigned)S->total_logged, (unsigned)S->worked_grid_count);
    }
    draw_text_clipped(fb, 250, 52, 430, lstat, COL_AMBER, FT8_FONT_SMALL);

    draw_pill_btn(fb, 692, 52, 88, 24, 6, ft8_log_band_name(S->log_band_filter),
                  S->log_band_filter ? COL_TEAL_BTN : COL_CARD_ALT, 248u,
                  S->log_band_filter ? COL_WHITE : COL_FOCUS,
                  S->log_band_filter ? COL_CYAN : COL_BORDER_HI, FT8_FONT_SMALL, 0);

    /* Column-aligned ADIF headers for proportional AA fonts */
    draw_text_clipped(fb, 28,  78, 108, "DATE / UTC", COL_MUTED, FT8_FONT_SMALL);
    draw_text_clipped(fb, 144, 78, 114, "CALL",       COL_MUTED, FT8_FONT_SMALL);
    draw_text_clipped(fb, 264, 78,  58, "GRID",       COL_MUTED, FT8_FONT_SMALL);
    draw_text_clipped(fb, 328, 78,  36, "CC",         COL_MUTED, FT8_FONT_SMALL);
    draw_text_clipped(fb, 372, 78,  60, "BAND",       COL_MUTED, FT8_FONT_SMALL);
    draw_text_clipped(fb, 438, 78,  56, "MODE",       COL_MUTED, FT8_FONT_SMALL);
    draw_text_clipped(fb, 502, 78, 112, "RST S / R",  COL_MUTED, FT8_FONT_SMALL);
    draw_text_clipped(fb, 636, 78, 120, "DIST",       COL_MUTED, FT8_FONT_SMALL);

    int rw = (fcount > FT8_LOG_VIS_ROWS) ? 748 : 760;
    if (fcount == 0u) {
        draw_centered_text(fb, 24, 210, 752, 32, T(FT8_STR_LOG_EMPTY), COL_MUTED, FT8_FONT_SMALL);
    }
    for (int i = 0; i < FT8_LOG_VIS_ROWS; ++i) {
        unsigned idx = (unsigned)(S->log_scroll + i);
        if (idx >= fcount) break;
        const struct ft8_log_entry *q = ft8_log_filtered_get(S->log_band_filter, idx);
        if (!q) break;
        int ry = 100 + i * 31;
        int sel = ((int)idx == (int)S->log_sel);
        draw_glass_card(fb, 20, ry, rw, 29, 5,
                        sel ? COL_CARD_SEL : COL_CARD_IDLE, 250u,
                        sel ? COL_FOCUS : COL_BORDER, 0);

        char dt_s[14];
        if (ft8_rt_strlen(q->date) >= 8u && ft8_rt_strlen(q->time) >= 4u) {
            dt_s[0] = q->date[4]; dt_s[1] = q->date[5]; dt_s[2] = '-';
            dt_s[3] = q->date[6]; dt_s[4] = q->date[7]; dt_s[5] = ' ';
            dt_s[6] = q->time[0]; dt_s[7] = q->time[1]; dt_s[8] = ':';
            dt_s[9] = q->time[2]; dt_s[10] = q->time[3]; dt_s[11] = '\0';
        } else {
            ft8_rt_strlcpy(dt_s, "--/-- --:--", sizeof(dt_s));
        }
        char km_s[12], rst_s[20];
        if (q->km != FT8_DISTANCE_UNKNOWN)
            ft8_rt_snprintf(km_s, sizeof(km_s), "%u km", (unsigned)q->km);
        else
            ft8_rt_strlcpy(km_s, "--", sizeof(km_s));
        ft8_rt_snprintf(rst_s, sizeof(rst_s), "%s / %s",
                        q->rst_s[0] ? q->rst_s : "--", q->rst_r[0] ? q->rst_r : "--");
        int ty = text_center_y(ry, 29, FT8_FONT_SMALL);
        uint16_t fg = sel ? COL_FOCUS : COL_WHITE;
        draw_text_clipped(fb, 28,  ty, 110, dt_s, sel ? COL_FOCUS : COL_TEXT_SUB, FT8_FONT_SMALL);
        draw_text_clipped(fb, 144, ty, 114, q->call, fg, FT8_FONT_SMALL);
        draw_text_clipped(fb, 264, ty,  58, q->grid[0] ? q->grid : "----", sel ? COL_FOCUS : COL_GREEN, FT8_FONT_SMALL);
        draw_text_clipped(fb, 328, ty,  36, q->cc[0] ? q->cc : "--", sel ? COL_FOCUS : COL_CYAN, FT8_FONT_SMALL);
        draw_text_clipped(fb, 372, ty,  60, ft8_log_band_name(q->band_id), fg, FT8_FONT_SMALL);
        draw_text_clipped(fb, 438, ty,  56, q->mode[0] ? q->mode : ft8_modes[S->mode].name, fg, FT8_FONT_SMALL);
        draw_text_clipped(fb, 502, ty, 124, rst_s, fg, FT8_FONT_SMALL);
        draw_text_clipped(fb, 636, ty, 124, km_s, sel ? COL_FOCUS : COL_CYAN, FT8_FONT_SMALL);
    }
    draw_scrollbar(fb, 774, 101, FT8_LOG_VIS_ROWS * 31 - 4, (int)fcount,
                   FT8_LOG_VIS_ROWS, (int)S->log_scroll, 1);

    draw_pill_btn(fb, 20,  386, 150, 34, 8, T(FT8_STR_LOG_PREV), COL_CARD_ALT, 245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, 182, 386, 200, 34, 8, T(FT8_STR_LOG_DETAIL),
                  fcount ? COL_TEAL_BTN : COL_CARD_IDLE, 245u,
                  fcount ? COL_WHITE : COL_MUTED, fcount ? COL_CYAN : COL_BORDER, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, 394, 386, 224, 34, 8, T(FT8_STR_LOG_SET_DX),
                  fcount ? COL_GREEN_DARK : COL_CARD_IDLE, 245u,
                  fcount ? COL_GREEN : COL_MUTED, fcount ? COL_GREEN : COL_BORDER, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, 630, 386, 150, 34, 8, T(FT8_STR_LOG_NEXT), COL_CARD_ALT, 245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, 0);
}

/* ============================================================================
 * Settings Page (Station & Automation + Clock Sync & Deep Decoder)
 * ============================================================================ */

static void draw_page_setting(uint32_t fb)
{
    /* Left Card: Station & Automation */
    draw_glass_card(fb, 10, 46, 386, 382, 10, COL_CARD_BG, 255u, COL_BORDER_HI, 0);
    draw_text_clipped(fb, 22, 51, 362, T(FT8_STR_SET_STATION_HDR), COL_CYAN, FT8_FONT_SMALL);

    char b1[28], b2[28], b3[16], b4[16];
    ft8_rt_snprintf(b1, sizeof(b1), "%s %s", T(FT8_STR_SET_CALL_PFX), S->cfg.my_call);
    ft8_rt_snprintf(b2, sizeof(b2), "%s %s", T(FT8_STR_SET_GRID_PFX), S->cfg.my_grid);
    draw_pill_btn(fb, 20,  76, 178, 44, 8, b1, COL_CARD_ALT, 248u, COL_FOCUS, COL_CYAN_DEEP, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, 208, 76, 178, 44, 8, b2, COL_CARD_ALT, 248u, COL_FOCUS, COL_CYAN_DEEP, FT8_FONT_SMALL, 0);

    ft8_rt_snprintf(b3, sizeof(b3), "%u", (unsigned)S->cfg.retries);
    if (S->cfg.cq_rounds <= 0) ft8_rt_strlcpy(b4, "INF", sizeof(b4));
    else ft8_rt_snprintf(b4, sizeof(b4), "%d", (int)S->cfg.cq_rounds);
    draw_stepper(fb, 20,  126, 178, 54, T(FT8_STR_SET_QSO_RETRIES), b3);
    draw_stepper(fb, 208, 126, 178, 54, T(FT8_STR_SET_CQ_ROUNDS),   b4);

    draw_pill_btn(fb, 20, 188, 178, 40, 8,
                  S->cfg.full_target_mode ? T(FT8_STR_SET_NEW_GRID) : T(FT8_STR_SET_NEW_CALL),
                  S->cfg.full_target_mode ? COL_GREEN_DARK : COL_CYAN_DARK, 248u,
                  S->cfg.full_target_mode ? COL_GREEN : COL_CYAN,
                  S->cfg.full_target_mode ? COL_GREEN : COL_CYAN_DEEP, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, 208, 188, 178, 40, 8,
                  S->cfg.full_chase_rr73 ? T(FT8_STR_SET_CHASE_ON) : T(FT8_STR_SET_CHASE_OFF),
                  S->cfg.full_chase_rr73 ? COL_GREEN_DARK : COL_CARD_ALT, 248u,
                  S->cfg.full_chase_rr73 ? COL_GREEN : COL_WHITE,
                  S->cfg.full_chase_rr73 ? COL_GREEN : COL_BORDER, FT8_FONT_SMALL, 0);

    draw_pill_btn(fb, 20, 234, 178, 40, 8,
                  S->cfg.full_auto_cq ? T(FT8_STR_SET_AUTO_CQ_ON) : T(FT8_STR_SET_AUTO_CQ_OFF),
                  S->cfg.full_auto_cq ? COL_GREEN_DARK : COL_CARD_ALT, 248u,
                  S->cfg.full_auto_cq ? COL_GREEN : COL_WHITE,
                  S->cfg.full_auto_cq ? COL_GREEN : COL_BORDER, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, 208, 234, 178, 40, 8,
                  S->cfg.end_with_rr73 ? T(FT8_STR_SET_END_RR73) : T(FT8_STR_SET_END_RRR),
                  S->cfg.end_with_rr73 ? COL_GREEN_DARK : COL_CARD_ALT, 248u,
                  S->cfg.end_with_rr73 ? COL_GREEN : COL_WHITE,
                  S->cfg.end_with_rr73 ? COL_GREEN : COL_BORDER, FT8_FONT_SMALL, 0);

    draw_pill_btn(fb, 20, 282, 366, 42, 8,
                  S->cfg.tap_mode == 0u ? T(FT8_STR_SET_TAP_AUTO) : T(FT8_STR_SET_TAP_SEL),
                  COL_CARD_ALT, 248u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, 20, 330, 366, 42, 8,
                  S->cfg.view_mode == 0u ? T(FT8_STR_SET_VIEW_SPLIT) : T(FT8_STR_SET_VIEW_WIDE),
                  COL_CARD_ALT, 248u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, 0);
    draw_centered_text(fb, 16, 382, 374, 34, T(FT8_STR_SET_FOOTER_HINT), COL_MUTED, FT8_FONT_SMALL);

    /* Right Card: Clock Sync & Deep Decoder */
    draw_glass_card(fb, 404, 46, 386, 382, 10, COL_CARD_BG, 255u, COL_BORDER_HI, 0);
    draw_text_clipped(fb, 416, 51, 362, T(FT8_STR_SET_CLOCK_HDR), COL_CYAN, FT8_FONT_SMALL);

    char offb[24], dtb[24];
    if (S->align_state == ALIGN_WAIT) {
        int32_t rem = (S->align_last_rem_s >= 0) ? S->align_last_rem_s : (int32_t)(FT8_ALIGN_TIMEOUT_MS / 1000u);
        ft8_rt_snprintf(offb, sizeof(offb), "%s %ds", T(FT8_STR_ALIGN), (int)rem);
    } else {
        ft8_rt_snprintf(offb, sizeof(offb), "OFF: %d ms", (int)S->cfg.time_offset_ms);
    }
    ft8_rt_snprintf(dtb, sizeof(dtb), "DT: %d ms", S->has_avg_dt ? (int)S->avg_dt_ms : 0);

    draw_pill_btn(fb, 414, 76, 178, 54, 8, offb, COL_WELL_BG, 248u, COL_FOCUS, COL_BORDER, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, 602, 76, 178, 54, 8, dtb,  COL_WELL_BG, 248u, COL_CYAN,  COL_BORDER, FT8_FONT_SMALL, 0);

    draw_pill_btn(fb, 414, 140, 178, 42, 8, T(FT8_STR_SET_APPLY_DT),
                  COL_TEAL_BTN, 248u, COL_WHITE, COL_CYAN, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, 602, 140, 178, 42, 8,
                  (S->align_state == ALIGN_WAIT) ? offb : T(FT8_STR_SET_ALIGN_30S),
                  COL_AMBER, 248u, COL_SAFE_BLACK, COL_FOCUS, FT8_FONT_SMALL, 0);

    char fstr[20], tzstr[20];
    ft8_rt_snprintf(fstr, sizeof(fstr), "%d ms", (int)S->cfg.time_offset_ms);
    ft8_rt_snprintf(tzstr, sizeof(tzstr), "%+d min", (int)S->cfg.utc_tz_min);
    draw_stepper(fb, 414, 192, 366, 56, T(FT8_STR_SET_FINE_OFF), fstr);
    draw_stepper(fb, 414, 258, 366, 56, T(FT8_STR_SET_UTC_TZ),   tzstr);

    draw_pill_btn(fb, 414, 328, 366, 42, 8, T(FT8_STR_SET_RESET_OFF),
                  COL_CARD_ALT, 248u, COL_TEXT_SUB, COL_BORDER_HI, FT8_FONT_SMALL, 0);

    if (deep_toggle_ready()) {
        draw_pill_btn(fb, 414, 378, 178, 40, 8,
                      S->deep_decode ? T(FT8_STR_SET_DEEP_ON) : T(FT8_STR_SET_DEEP_OFF),
                      S->deep_decode ? COL_TEAL_BTN : COL_CARD_ALT, 248u,
                      S->deep_decode ? COL_WHITE : COL_TEXT_SUB,
                      S->deep_decode ? COL_CYAN : COL_BORDER, FT8_FONT_SMALL, 0);
    } else {
        draw_pill_btn(fb, 414, 378, 178, 40, 8, T(FT8_STR_SET_DEEP_NORAM),
                      COL_RED_DARK, 248u, COL_RED, COL_RED, FT8_FONT_SMALL, 0);
    }

    draw_pill_btn(fb, 602, 378, 178, 40, 8,
                  S->cfg.perf_log ? T(FT8_STR_SET_PERF_ON) : T(FT8_STR_SET_PERF_OFF),
                  S->cfg.perf_log ? COL_GREEN_DARK : COL_CARD_ALT, 248u,
                  S->cfg.perf_log ? COL_GREEN : COL_TEXT_SUB,
                  S->cfg.perf_log ? COL_GREEN : COL_BORDER, FT8_FONT_SMALL, 0);
}

/* ============================================================================
 * Modals: Band Popup, QSO Detail, Soft Keyboard, JS8 Detail, Radio, Clock
 * ============================================================================ */

static void draw_modal_backdrop(uint32_t fb)
{
    K->gfx.fill_rect(fb, 0u, (uint32_t)TOPBAR_H, (uint32_t)SCREEN_W,
                     (uint32_t)(SOFTBAR_Y - TOPBAR_H), COL_BG_TOP);
}

static void draw_band_popup(uint32_t fb, const fsx_v3_radio_state_ex_t *rs)
{
    draw_modal_backdrop(fb);
    draw_glass_card(fb, 76, 52, 648, 368, 14, COL_MODAL_TINT, 255u, COL_CYAN, 0);

    char hdr[48];
    ft8_rt_snprintf(hdr, sizeof(hdr), "%s %s", ft8_modes[S->mode].name, T(FT8_STR_BAND_TITLE_SFX));
    draw_text_clipped(fb, 96, 62, 260, hdr, COL_CYAN, FT8_FONT_MEDIUM);
    draw_text_clipped(fb, 366, 65, 340, T(FT8_STR_BAND_HINT), COL_MUTED, FT8_FONT_SMALL);

    uint64_t active_hz = ft8_radio_active_hz(rs);
    for (unsigned i = 0u; i < 10u; ++i) {
        uint64_t bhz = 0ull;
        const char *blbl = "";
        ft8_app_get_band_def(i, &bhz, &blbl);
        if (!bhz) continue;
        int col = (int)(i & 1u);
        int row = (int)(i >> 1);
        int bx = 96 + col * 310;
        int by = 96 + row * 52;
        int cur = (active_hz >= bhz - 5000ull && active_hz <= bhz + 5000ull);
        draw_pill_btn(fb, bx, by, 298, 44, 8, blbl,
                      cur ? COL_TEAL_BTN : COL_CARD_ALT, 248u,
                      COL_WHITE, cur ? COL_CYAN : COL_BORDER_HI, FT8_FONT_SMALL,
                      S->band_popup_sel == (uint8_t)i);
    }

    draw_pill_btn(fb, 96,  364, 298, 42, 9, T(FT8_STR_BAND_SET_DATAU),
                  COL_CYAN_DARK, 248u, COL_FOCUS, COL_CYAN_DEEP, FT8_FONT_SMALL,
                  S->band_popup_sel == 10u);
    draw_pill_btn(fb, 406, 364, 298, 42, 9, T(FT8_STR_LOG_CLOSE),
                  COL_CARD_ALT, 248u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL,
                  S->band_popup_sel == 11u);
}

static void handle_band_popup_touch(int x, int y)
{
    if (!in_rect(x, y, 76, 52, 648, 368)) {
        ft8_app_band_popup_activate(11u);
        return;
    }
    for (unsigned i = 0u; i < 10u; ++i) {
        uint64_t bhz = 0ull;
        const char *blbl = "";
        ft8_app_get_band_def(i, &bhz, &blbl);
        if (!bhz) continue;
        int bx = 96 + (int)(i & 1u) * 310;
        int by = 96 + (int)(i >> 1) * 52;
        if (in_rect(x, y, bx, by, 298, 44)) {
            S->band_popup_sel = (uint8_t)i;
            ft8_app_band_popup_activate(i);
            return;
        }
    }
    if (in_rect(x, y, 96, 364, 298, 42)) {
        S->band_popup_sel = 10u;
        ft8_app_band_popup_activate(10u);
    } else if (in_rect(x, y, 406, 364, 298, 42)) {
        S->band_popup_sel = 11u;
        ft8_app_band_popup_activate(11u);
    }
}

static void draw_log_detail(uint32_t fb)
{
    unsigned fcount = ft8_log_filtered_count(S->log_band_filter);
    if (fcount == 0u) {
        S->log_detail_open = 0u;
        return;
    }
    if (S->log_sel < 0) S->log_sel = 0;
    if (S->log_sel >= (int)fcount) S->log_sel = (int16_t)(fcount - 1u);
    const struct ft8_log_entry *q = ft8_log_filtered_get(S->log_band_filter, (unsigned)S->log_sel);
    if (!q) {
        S->log_detail_open = 0u;
        return;
    }

    draw_modal_backdrop(fb);
    draw_glass_card(fb, 70, 72, 660, 328, 14, COL_MODAL_TINT, 255u, COL_CYAN, 0);

    char hdr[64];
    ft8_rt_snprintf(hdr, sizeof(hdr), "%s  (#%u / %u)  [%s]",
                    T(FT8_STR_LOG_DETAIL), (unsigned)S->log_sel + 1u, fcount,
                    ft8_log_band_name(S->log_band_filter));
    draw_text_clipped(fb, 88, 82, 624, hdr, COL_CYAN, FT8_FONT_SMALL);

    char title[64];
    ft8_rt_snprintf(title, sizeof(title), "%s (%s)  |  %s  %s",
                    q->call, q->cc[0] ? q->cc : "--",
                    q->mode[0] ? q->mode : ft8_modes[S->mode].name, ft8_log_band_name(q->band_id));
    draw_glass_card(fb, 86, 112, 628, 44, 8, COL_WELL_BG, 248u, COL_BORDER_HI, 0);
    draw_text_clipped(fb, 98, text_center_y(112, 44, FT8_FONT_MEDIUM), 604, title, COL_FOCUS, FT8_FONT_MEDIUM);

    char l1[64], l2[64], l3[64], l4[64];
    if (ft8_rt_strlen(q->date) >= 8u && ft8_rt_strlen(q->time) >= 6u) {
        ft8_rt_snprintf(l1, sizeof(l1), "%s : %c%c%c%c-%c%c-%c%c  %c%c:%c%c:%c%cZ",
                        T(FT8_STR_LOG_UTC_TIME),
                        q->date[0], q->date[1], q->date[2], q->date[3],
                        q->date[4], q->date[5], q->date[6], q->date[7],
                        q->time[0], q->time[1], q->time[2], q->time[3], q->time[4], q->time[5]);
    } else {
        ft8_rt_snprintf(l1, sizeof(l1), "%s : --", T(FT8_STR_LOG_UTC_TIME));
    }
    char fstr[20];
    fmt_freq_mhz(q->freq_hz, fstr, sizeof(fstr));
    ft8_rt_snprintf(l2, sizeof(l2), "%s : %s MHz", T(FT8_STR_LOG_FREQ), fstr);

    if (q->grid[0] && q->km != FT8_DISTANCE_UNKNOWN)
        ft8_rt_snprintf(l3, sizeof(l3), "%s : %s  (%u km)", T(FT8_STR_LOG_GRID_KM), q->grid, (unsigned)q->km);
    else if (q->grid[0])
        ft8_rt_snprintf(l3, sizeof(l3), "%s : %s", T(FT8_STR_LOG_GRID_KM), q->grid);
    else
        ft8_rt_snprintf(l3, sizeof(l3), "%s : ----", T(FT8_STR_LOG_GRID_KM));

    ft8_rt_snprintf(l4, sizeof(l4), "%s : %s  /  %s",
                    T(FT8_STR_LOG_RST_SR), q->rst_s[0] ? q->rst_s : "--", q->rst_r[0] ? q->rst_r : "--");

    draw_text_clipped(fb, 96, 170, 608, l1, COL_WHITE, FT8_FONT_SMALL);
    draw_text_clipped(fb, 96, 206, 608, l2, COL_WHITE, FT8_FONT_SMALL);
    draw_text_clipped(fb, 96, 242, 608, l3, COL_GREEN, FT8_FONT_SMALL);
    draw_text_clipped(fb, 96, 278, 608, l4, COL_TEXT_SUB, FT8_FONT_SMALL);

    draw_pill_btn(fb, 86,  344, 138, 40, 8, T(FT8_STR_LOG_PREV), COL_CARD_ALT,   245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, S->log_detail_focus == 0u);
    draw_pill_btn(fb, 236, 344, 138, 40, 8, T(FT8_STR_LOG_NEXT), COL_CARD_ALT,   245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, S->log_detail_focus == 1u);
    draw_pill_btn(fb, 386, 344, 156, 40, 8, T(FT8_STR_LOG_SET_DX), COL_GREEN_DARK, 245u, COL_GREEN, COL_GREEN,   FT8_FONT_SMALL, S->log_detail_focus == 2u);
    draw_pill_btn(fb, 554, 344, 160, 40, 8, T(FT8_STR_LOG_CLOSE), COL_CARD_ALT,  245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, S->log_detail_focus == 3u);
}

static const char *const KB_ROWS[4] = {
    "1234567890",
    "QWERTYUIOP",
    "ASDFGHJKL/",
    "ZXCVBNM -+"
};

static const char *const KB_ROWS_SYM[4] = {
    "1234567890",
    "@?!.,:;\"+-",
    "ASDFGHJKL/",
    "ZXCVBNM -+"
};

static void draw_keyboard_modal(uint32_t fb)
{
    draw_modal_backdrop(fb);
    draw_glass_card(fb, KB_X, KB_Y, KB_W, KB_H, 14, COL_MODAL_TINT, 255u, COL_CYAN, 0);

    draw_text_clipped(fb, KB_X + 18, KB_Y + 10, 480, S->kb_title, COL_CYAN, FT8_FONT_MEDIUM);
    draw_pill_btn(fb, KB_X + KB_W - 150, KB_Y + 10, 64, 22, 6,
                  S->kb_shift ? "ABC" : "@?!",
                  S->kb_shift ? COL_TEAL_BTN : COL_CARD_ALT, 245u,
                  COL_WHITE, S->kb_shift ? COL_CYAN : COL_BORDER_HI, FT8_FONT_SMALL, 0);
    size_t len = ft8_rt_strlen(S->kb_buf);
    char cnt_lbl[16];
    ft8_rt_snprintf(cnt_lbl, sizeof(cnt_lbl), "%u/%u", (unsigned)len, (unsigned)S->kb_max_len);
    draw_pill_btn(fb, KB_X + KB_W - 78, KB_Y + 10, 60, 22, 6, cnt_lbl,
                  COL_WELL_BG, 240u, len >= S->kb_max_len ? COL_AMBER : COL_TEXT_SUB,
                  COL_BORDER, FT8_FONT_SMALL, 0);

    draw_glass_card(fb, KB_X + 16, KB_Y + 38, KB_W - 32, 38, 8, COL_WELL_BG, 248u, COL_BORDER_HI, 0);
    char disp[JS8_TEXT_CHARS + 2];
    ft8_rt_snprintf(disp, sizeof(disp), "%s_", S->kb_buf);
    draw_text_clipped(fb, KB_X + 26, text_center_y(KB_Y + 38, 38, FT8_FONT_MEDIUM),
                      KB_W - 52, disp, COL_FOCUS, FT8_FONT_MEDIUM);

    const char *const *rows = S->kb_shift ? KB_ROWS_SYM : KB_ROWS;
    for (int r = 0; r < 4; ++r) {
        int ky = KB_Y + 86 + r * 44;
        for (int c = 0; c < 10; ++c) {
            char ch_s[2] = { rows[r][c], '\0' };
            int kx = KB_X + 16 + c * 70;
            draw_pill_btn(fb, kx, ky, 64, 38, 7, ch_s,
                          COL_CARD_ALT, 245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_MEDIUM, 0);
        }
    }

    int ay = KB_Y + 268;
    draw_pill_btn(fb, KB_X + 16,  ay, 132, 40, 8, T(FT8_STR_KB_SPACE),  COL_CARD_ALT,   245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, KB_X + 156, ay, 132, 40, 8, T(FT8_STR_KB_BKSP),   COL_CARD_ALT,   245u, COL_AMBER, COL_AMBER_DARK, FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, KB_X + 296, ay, 132, 40, 8, T(FT8_STR_KB_CLEAR),  COL_CARD_ALT,   245u, COL_RED,   COL_RED_DARK,  FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, KB_X + 436, ay, 132, 40, 8, T(FT8_STR_KB_CANCEL), COL_RED_BTN,    245u, COL_WHITE, COL_RED,       FT8_FONT_SMALL, 0);
    draw_pill_btn(fb, KB_X + 576, ay, 132, 40, 8, T(FT8_STR_KB_OK),     COL_GREEN_DARK, 248u, COL_WHITE, COL_GREEN,     FT8_FONT_SMALL, 0);
}

void ft8_ui_open_kb(uint8_t target, const char *title, const char *init_text, uint8_t max_len)
{
    if (!S)
        return;
    S->popup_id = FT8_POPUP_NONE;
    S->band_popup_open = 0u;
    S->log_detail_open = 0u;
    S->kb_target = target;
    S->kb_shift = 0u;
    S->kb_max_len = (max_len >= sizeof(S->kb_buf)) ? (uint8_t)(sizeof(S->kb_buf) - 1u) : max_len;
    ft8_rt_strlcpy(S->kb_title, title ? title : "INPUT", sizeof(S->kb_title));
    ft8_rt_strlcpy(S->kb_buf, init_text ? init_text : "", sizeof(S->kb_buf));
    S->ui_dirty = 1u;
}

static void kb_trim_spaces(char *dst, const char *src, size_t cap)
{
    if (!dst || !cap)
        return;
    if (!src) {
        dst[0] = '\0';
        return;
    }
    while (*src == ' ')
        ++src;
    size_t len = ft8_rt_strlen(src);
    while (len > 0u && src[len - 1u] == ' ')
        --len;
    if (len >= cap)
        len = cap - 1u;
    if (len > 0u)
        ft8_rt_memcpy(dst, src, len);
    dst[len] = '\0';
}

static void kb_commit(void)
{
    char trimmed[JS8_TEXT_CHARS];
    kb_trim_spaces(trimmed, S->kb_buf, sizeof(trimmed));
    if (S->kb_target == KB_MY_CALL) {
        ft8_rt_strlcpy(S->cfg.my_call, trimmed, sizeof(S->cfg.my_call));
        ft8_app_save_cfg(0);
        ft8_app_refresh_row_flags();
    } else if (S->kb_target == KB_MY_GRID) {
        ft8_rt_strlcpy(S->cfg.my_grid, trimmed, sizeof(S->cfg.my_grid));
        ft8_app_save_cfg(0);
        ft8_app_refresh_row_flags();
    } else if (S->kb_target == KB_DX_CALL) {
        if (ft8_rt_strcmp(S->dx_call, trimmed) != 0)
            S->dx_grid[0] = '\0';
        ft8_rt_strlcpy(S->dx_call, trimmed, sizeof(S->dx_call));
        if (S->dx_call[0] && !S->dx_grid[0]) {
            char cached[5];
            if (ft8_call_grid_lookup(S->dx_call, cached))
                ft8_rt_strlcpy(S->dx_grid, cached, sizeof(S->dx_grid));
        }
    } else if (S->kb_target == KB_FREE_TEXT) {
        if (S->mode == MODE_JS8)
            ft8_rt_strlcpy(S->js8_text, S->kb_buf, sizeof(S->js8_text));
        else {
            ft8_rt_strlcpy(S->cfg.free_text, trimmed, sizeof(S->cfg.free_text));
            ft8_app_save_cfg(0);
        }
    }
    S->kb_target = KB_NONE;
    S->kb_shift = 0u;
    S->ui_dirty = 1u;
}

static void handle_kb_touch(int x, int y)
{
    /* Do not discard text on accidental taps outside the keyboard modal; use CANCEL or BACK. */
    if (!in_rect(x, y, KB_X, KB_Y, KB_W, KB_H))
        return;
    if (in_rect(x, y, KB_X + KB_W - 154, KB_Y + 6, 72, 30)) {
        S->kb_shift ^= 1u;
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
        return;
    }
    const char *const *rows = S->kb_shift ? KB_ROWS_SYM : KB_ROWS;
    for (int r = 0; r < 4; ++r) {
        int ky = KB_Y + 86 + r * 44;
        for (int c = 0; c < 10; ++c) {
            int kx = KB_X + 16 + c * 70;
            if (in_rect(x, y, kx, ky, 64, 38)) {
                size_t l = ft8_rt_strlen(S->kb_buf);
                if (l < S->kb_max_len) {
                    S->kb_buf[l] = rows[r][c];
                    S->kb_buf[l + 1u] = '\0';
                    ft8_app_beep(FSX_V3_BEEP_CLICK);
                } else {
                    ft8_app_beep(FSX_V3_BEEP_ERROR);
                }
                S->ui_dirty = 1u;
                return;
            }
        }
    }
    int ay = KB_Y + 268;
    if (in_rect(x, y, KB_X + 16, ay, 132, 40)) {
        size_t l = ft8_rt_strlen(S->kb_buf);
        if (l < S->kb_max_len) { S->kb_buf[l] = ' '; S->kb_buf[l + 1u] = '\0'; }
        ft8_app_beep(FSX_V3_BEEP_CLICK);
    } else if (in_rect(x, y, KB_X + 156, ay, 132, 40)) {
        size_t l = ft8_rt_strlen(S->kb_buf);
        if (l > 0u) S->kb_buf[l - 1u] = '\0';
        ft8_app_beep(FSX_V3_BEEP_CLICK);
    } else if (in_rect(x, y, KB_X + 296, ay, 132, 40)) {
        S->kb_buf[0] = '\0';
        ft8_app_beep(FSX_V3_BEEP_CLICK);
    } else if (in_rect(x, y, KB_X + 436, ay, 132, 40)) {
        S->kb_target = KB_NONE;
        S->kb_shift = 0u;
        ft8_app_beep(FSX_V3_BEEP_CLICK);
    } else if (in_rect(x, y, KB_X + 576, ay, 132, 40)) {
        kb_commit();
        ft8_app_beep(FSX_V3_BEEP_CONFIRM);
    }
    S->ui_dirty = 1u;
}

static void draw_js8_detail(uint32_t fb)
{
    draw_modal_backdrop(fb);
    draw_glass_card(fb, 44, 134, 712, 184, 14, COL_MODAL_TINT, 255u, COL_CYAN, 0);
    const char *text = S->js8_detail;
    for (int y = 152; *text && y < 252; y += 32) {
        char line[44];
        ft8_rt_strlcpy(line, text, sizeof(line));
        draw_text_clipped(fb, 62, y, 676, line, COL_WHITE, FT8_FONT_MEDIUM);
        text += ft8_rt_strlen(line);
    }
    draw_pill_btn(fb, 598, 264, 140, 38, 8, T(FT8_STR_LOG_CLOSE),
                  COL_CARD_ALT, 248u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, 0);
}

/* TopBar Radio Quick Control Modal (FT8_POPUP_RADIO) */
static const uint8_t POP_MODES[6] = {
    FSX_V3_MODE_DATA_U, FSX_V3_MODE_DATA_L, FSX_V3_MODE_USB,
    FSX_V3_MODE_LSB, FSX_V3_MODE_CW_U, FSX_V3_MODE_CW_L
};
static const char *const POP_MODE_LBL[6] = {
    "DATA-U", "DATA-L", "USB", "LSB", "CW-U", "CW-L"
};
static const uint16_t POP_BW_HZ[5] = { 500u, 1800u, 2400u, 3000u, 4000u };
static const char *const POP_BW_LBL[5] = { "500Hz", "1.8k", "2.4k", "3.0k", "4.0k" };

static void draw_radio_popup(uint32_t fb, const fsx_v3_radio_state_ex_t *rs)
{
    draw_modal_backdrop(fb);
    draw_glass_card(fb, POP_R_X, POP_R_Y, POP_R_W, POP_R_H, 14, COL_MODAL_TINT, 255u, COL_CYAN, 0);

    draw_text_clipped(fb, POP_R_X + 20, POP_R_Y + 12, POP_R_W - 40,
                      T(FT8_STR_POP_RADIO_TITLE), COL_CYAN, FT8_FONT_MEDIUM);

    draw_text_clipped(fb, POP_R_X + 20, POP_R_Y + 42, 240, T(FT8_STR_POP_MODE), COL_MUTED, FT8_FONT_SMALL);
    for (int i = 0; i < 6; ++i) {
        int cur = (rs->mode == POP_MODES[i]);
        draw_pill_btn(fb, POP_R_X + 20 + i * 102, POP_R_Y + 64, 96, 42, 8, POP_MODE_LBL[i],
                      cur ? COL_TEAL_BTN : COL_CARD_ALT, 245u,
                      COL_WHITE, cur ? COL_CYAN : COL_BORDER_HI, FT8_FONT_SMALL,
                      S->popup_focus == (uint8_t)i);
    }

    draw_text_clipped(fb, POP_R_X + 20, POP_R_Y + 116, 240, T(FT8_STR_POP_TX_POWER), COL_MUTED, FT8_FONT_SMALL);
    draw_pill_btn(fb, POP_R_X + 20, POP_R_Y + 138, 126, 42, 8, T(FT8_STR_POP_PWR_DEC),
                  COL_CARD_ALT, 245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, S->popup_focus == 6u);

    char pbuf[24];
    if (rs->tx_power_deciwatts) {
        unsigned dw = rs->tx_power_deciwatts;
        if (dw % 10u != 0u)
            ft8_rt_snprintf(pbuf, sizeof(pbuf), "%u.%uW%s", dw / 10u, dw % 10u, rs->spa_present ? " (SPA)" : "");
        else
            ft8_rt_snprintf(pbuf, sizeof(pbuf), "%uW%s", dw / 10u, rs->spa_present ? " (SPA)" : "");
    } else {
        ft8_rt_strlcpy(pbuf, "-- W", sizeof(pbuf));
    }
    draw_glass_card(fb, POP_R_X + 156, POP_R_Y + 138, 336, 42, 8, COL_WELL_BG, 245u, COL_BORDER_HI, 0);
    draw_centered_text(fb, POP_R_X + 160, POP_R_Y + 138, 328, 42, pbuf, COL_AMBER, FT8_FONT_MEDIUM);

    draw_pill_btn(fb, POP_R_X + 502, POP_R_Y + 138, 126, 42, 8, T(FT8_STR_POP_PWR_INC),
                  COL_CARD_ALT, 245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, S->popup_focus == 7u);

    draw_text_clipped(fb, POP_R_X + 20, POP_R_Y + 190, 260, T(FT8_STR_POP_IF_WIDTH), COL_MUTED, FT8_FONT_SMALL);
    uint16_t cur_bw = rs->filter_hz;
    for (int i = 0; i < 5; ++i) {
        int cur = (cur_bw + 100u >= POP_BW_HZ[i] && cur_bw <= POP_BW_HZ[i] + 100u);
        draw_pill_btn(fb, POP_R_X + 20 + i * 123, POP_R_Y + 214, 116, 40, 8, POP_BW_LBL[i],
                      cur ? COL_GREEN_DARK : COL_CARD_ALT, 245u,
                      cur ? COL_WHITE : COL_TEXT_SUB, cur ? COL_GREEN : COL_BORDER_HI,
                      FT8_FONT_SMALL, S->popup_focus == (uint8_t)(8 + i));
    }

    draw_pill_btn(fb, POP_R_X + 234, POP_R_Y + 286, 180, 40, 9, T(FT8_STR_LOG_CLOSE),
                  COL_CARD_ALT, 245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, S->popup_focus == 13u);
}

static void popup_activate_radio(uint8_t idx)
{
    int tx_active = (__atomic_load_n(&S->tx_phase, __ATOMIC_ACQUIRE) != FT8_TX_IDLE || S->radio.is_tx != 0u);
    if (idx < 6u) {
        if (tx_active) {
            ft8_app_toast_str(FT8_STR_TOAST_HALT_FOR_BAND, 1200u);
            ft8_app_beep(FSX_V3_BEEP_ERROR);
            S->ui_dirty = 1u;
            return;
        }
        uint8_t vfo = ft8_radio_active_vfo(&S->radio);
        if (ft8_app_radio_set_mode(vfo, POP_MODES[idx]) != 0)
            ft8_app_toast_str(FT8_STR_TOAST_NO_LINK, 1100u);
    } else if (idx == 6u || idx == 7u) {
        int curw = (int)((S->radio.tx_power_deciwatts + 5u) / 10u);
        if (curw <= 0) curw = 5;
        int step = (S->radio.spa_present && (idx == 7u ? (curw >= 10) : (curw > 10))) ? 5 : 1;
        int nw = curw + (idx == 7u ? step : -step);
        int maxw = S->radio.spa_present ? 100 : 10;
        if (nw < 1) nw = 1;
        if (nw > maxw) nw = maxw;
        if (ft8_app_radio_set_tx_power_dw((uint16_t)(nw * 10)) != 0)
            ft8_app_toast_str(FT8_STR_TOAST_NO_LINK, 1100u);
    } else if (idx >= 8u && idx < 13u) {
        if (tx_active) {
            ft8_app_toast_str(FT8_STR_TOAST_HALT_FOR_BAND, 1200u);
            ft8_app_beep(FSX_V3_BEEP_ERROR);
            S->ui_dirty = 1u;
            return;
        }
        if (ft8_app_radio_set_filter(POP_BW_HZ[idx - 8u]) != 0)
            ft8_app_toast_str(FT8_STR_TOAST_NO_LINK, 1100u);
    } else {
        S->popup_id = FT8_POPUP_NONE;
    }
    ft8_app_beep(FSX_V3_BEEP_CLICK);
    S->ui_dirty = 1u;
}

static void handle_radio_popup_touch(int x, int y)
{
    if (!in_rect(x, y, POP_R_X, POP_R_Y, POP_R_W, POP_R_H)) {
        S->popup_id = FT8_POPUP_NONE;
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
        return;
    }
    for (int i = 0; i < 6; ++i) {
        if (in_rect(x, y, POP_R_X + 20 + i * 102, POP_R_Y + 64, 96, 42)) {
            S->popup_focus = (uint8_t)i;
            popup_activate_radio((uint8_t)i);
            return;
        }
    }
    if (in_rect(x, y, POP_R_X + 20, POP_R_Y + 138, 126, 42)) {
        S->popup_focus = 6u; popup_activate_radio(6u); return;
    }
    if (in_rect(x, y, POP_R_X + 502, POP_R_Y + 138, 126, 42)) {
        S->popup_focus = 7u; popup_activate_radio(7u); return;
    }
    for (int i = 0; i < 5; ++i) {
        if (in_rect(x, y, POP_R_X + 20 + i * 123, POP_R_Y + 214, 116, 40)) {
            S->popup_focus = (uint8_t)(8 + i);
            popup_activate_radio((uint8_t)(8 + i));
            return;
        }
    }
    if (in_rect(x, y, POP_R_X + 234, POP_R_Y + 286, 180, 40)) {
        S->popup_focus = 13u; popup_activate_radio(13u);
    }
}

/* TopBar UTC Clock & Sync Modal (FT8_POPUP_CLOCK) */
static void draw_clock_popup(uint32_t fb)
{
    draw_modal_backdrop(fb);
    draw_glass_card(fb, POP_C_X, POP_C_Y, POP_C_W, POP_C_H, 14, COL_MODAL_TINT, 255u, COL_CYAN, 0);

    draw_text_clipped(fb, POP_C_X + 22, POP_C_Y + 14, POP_C_W - 44,
                      T(FT8_STR_POP_CLOCK_TITLE), COL_CYAN, FT8_FONT_MEDIUM);

    struct ft8_datetime udt;
    ft8_app_get_utc_adjusted(&udt, 0);
    fsx_v3_time_sync_t ts;
    ft8_rt_memset(&ts, 0, sizeof(ts));
    (void)ft8_app_get_utc_sync(&ts);
    const char *src_lbl = (ts.source == 1u) ? T(FT8_STR_CLK_SRC_GPS)
                        : (ts.source == 2u ? T(FT8_STR_CLK_SRC_SYNC) : T(FT8_STR_CLK_SRC_RTC));

    char tline[64];
    ft8_rt_snprintf(tline, sizeof(tline), "%02u:%02u:%02u Z   [%s: %s]",
                    (unsigned)udt.hour, (unsigned)udt.min, (unsigned)udt.sec,
                    T(FT8_STR_CLK_SOURCE_LBL), src_lbl);

    draw_glass_card(fb, POP_C_X + 22, POP_C_Y + 52, POP_C_W - 44, 56, 10, COL_WELL_BG, 248u, COL_BORDER_HI, 0);
    draw_centered_text(fb, POP_C_X + 26, POP_C_Y + 52, POP_C_W - 52, 56, tline, COL_AMBER, FT8_FONT_MEDIUM);

    draw_text_clipped(fb, POP_C_X + 22, POP_C_Y + 124, 380, T(FT8_STR_POP_FINE_SYNC), COL_MUTED, FT8_FONT_SMALL);
    draw_pill_btn(fb, POP_C_X + 22,  POP_C_Y + 150, 258, 44, 9, "-100 ms",
                  COL_CARD_ALT, 245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_MEDIUM, S->popup_focus == 0u);
    draw_pill_btn(fb, POP_C_X + 300, POP_C_Y + 150, 258, 44, 9, "+100 ms",
                  COL_CARD_ALT, 245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_MEDIUM, S->popup_focus == 1u);

    draw_pill_btn(fb, POP_C_X + 200, POP_C_Y + 224, 180, 42, 9, T(FT8_STR_LOG_CLOSE),
                  COL_CARD_ALT, 245u, COL_WHITE, COL_BORDER_HI, FT8_FONT_SMALL, S->popup_focus == 2u);
}

static void popup_activate_clock(uint8_t idx)
{
    if (idx == 0u)      { ft8_app_adjust_utc_ms(-100); ft8_app_save_cfg(0); }
    else if (idx == 1u) { ft8_app_adjust_utc_ms(100);  ft8_app_save_cfg(0); }
    else                S->popup_id = FT8_POPUP_NONE;
    ft8_app_beep(FSX_V3_BEEP_CLICK);
    S->ui_dirty = 1u;
}

static void handle_clock_popup_touch(int x, int y)
{
    if (!in_rect(x, y, POP_C_X, POP_C_Y, POP_C_W, POP_C_H)) {
        S->popup_id = FT8_POPUP_NONE;
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
        return;
    }
    if (in_rect(x, y, POP_C_X + 22, POP_C_Y + 150, 258, 44)) {
        S->popup_focus = 0u; popup_activate_clock(0u);
    } else if (in_rect(x, y, POP_C_X + 300, POP_C_Y + 150, 258, 44)) {
        S->popup_focus = 1u; popup_activate_clock(1u);
    } else if (in_rect(x, y, POP_C_X + 200, POP_C_Y + 224, 180, 42)) {
        S->popup_focus = 2u; popup_activate_clock(2u);
    }
}

/* ============================================================================
 * Floating V3 Glass Toast
 * ============================================================================ */

static void draw_toast(uint32_t fb)
{
    if (!S || !S->toast_msg[0])
        return;
    uint32_t now = ft8_app_now_ms();
    if ((int32_t)(S->toast_until_ms - now) <= 0) {
        S->toast_msg[0] = '\0';
        return;
    }
    uint32_t tw = measure_aa(S->toast_msg, FT8_FONT_SMALL);
    int pw = (int)tw + 44;
    if (pw < 200) pw = 200;
    if (pw > 560) pw = 560;
    int px = (SCREEN_W - pw) / 2;
    int py = 384;
    int ph = 36;
    draw_glass_card(fb, px, py, pw, ph, 12, COL_TOPBAR_RX, 255u, COL_AMBER, 0);
    draw_centered_text(fb, px + 8, py, pw - 16, ph, S->toast_msg, COL_FOCUS, FT8_FONT_SMALL);
}

/* ============================================================================
 * Full Frame Renderer
 * ============================================================================ */

void ft8_ui_draw_frame(struct ft8_app *app, uint32_t fb)
{
    if (!app || !app->k || fb == 0u)
        return;

    const fsx_v3_radio_state_ex_t *rs = &app->radio;
    struct ft8_datetime dt;
    ft8_app_get_utc_adjusted(&dt, (int)app->cfg.utc_tz_min);

    /* 1. TopBar backdrop + TopBar */
    app->k->gfx.fill_rect(fb, 0u, 0u, SCREEN_W, TOPBAR_H, COL_BG_TOP);
    draw_topbar(fb, rs);

    /* 2. Body or active modal */
    if (app->popup_id == FT8_POPUP_RADIO) {
        draw_radio_popup(fb, rs);
    } else if (app->popup_id == FT8_POPUP_CLOCK) {
        draw_clock_popup(fb);
    } else if (app->kb_target != KB_NONE) {
        draw_keyboard_modal(fb);
    } else if (app->band_popup_open) {
        draw_band_popup(fb, rs);
    } else if (app->log_detail_open) {
        draw_log_detail(fb);
    } else if (app->js8_detail[0]) {
        draw_js8_detail(fb);
    } else {
        /* Signature V3 two-tone midnight backdrop */
        app->k->gfx.fill_rect(fb, 0u, TOPBAR_H, SCREEN_W, 196u, COL_BG_TOP);
        app->k->gfx.fill_rect(fb, 0u, TOPBAR_H + 196u, SCREEN_W,
                              SOFTBAR_Y - TOPBAR_H - 196u, COL_BG_BOT);

        if (app->cur_page == PAGE_OPERATE)
            draw_page_operate(fb, &dt);
        else if (app->cur_page == PAGE_TX)
            draw_page_tx(fb, rs);
        else if (app->cur_page == PAGE_LOG)
            draw_page_log(fb);
        else
            draw_page_setting(fb);

        /* Encoder focus ring for non-SoftBar page controls */
        int n = 0;
        const struct ft8_focus_item *tbl = ui_page_focus_table(&n);
        if ((int)app->ui_focus < n && tbl[app->ui_focus].sb_slot < 0 &&
            ui_focus_item_enabled((int)app->ui_focus)) {
            const struct ft8_focus_item *it = &tbl[app->ui_focus];
            draw_focus_outline(fb, it->x, it->y, it->w, it->h, 8);
        }
    }

    /* 3. Bottom SoftBar Dock (always rendered so HALT TX stays accessible) */
    app->k->gfx.fill_rect(fb, 0u, SOFTBAR_Y, SCREEN_W, SCREEN_H - SOFTBAR_Y, COL_BG_BOT);
    draw_softbar(fb);

    /* 4. Floating Toast Notification */
    draw_toast(fb);
}

/* ============================================================================
 * Back, Encoder Navigation & Touch Input Routing
 * ============================================================================ */

int ft8_ui_handle_back(void)
{
    if (!S)
        return 0;
    if (S->popup_id != FT8_POPUP_NONE) {
        S->popup_id = FT8_POPUP_NONE;
        S->ui_dirty = 1u;
        return 1;
    }
    if (S->band_popup_open) {
        S->band_popup_open = 0u;
        S->ui_dirty = 1u;
        return 1;
    }
    if (S->js8_detail[0]) {
        S->js8_detail[0] = '\0';
        S->ui_dirty = 1u;
        return 1;
    }
    if (S->log_detail_open) {
        S->log_detail_open = 0u;
        S->ui_dirty = 1u;
        return 1;
    }
    if (S->kb_target != KB_NONE) {
        S->kb_target = KB_NONE;
        S->ui_dirty = 1u;
        return 1;
    }
    return 0;
}

static void handle_softbar_touch(int slot)
{
    ft8_app_beep(FSX_V3_BEEP_CLICK);
    if (slot == 0) {
        if (ft8_ui_handle_back())
            return;
        if (S->cur_page != PAGE_OPERATE) {
            S->cur_page = PAGE_OPERATE;
            ft8_ui_reset_focus();
        } else if (S->tx_phase != FT8_TX_IDLE) {
            ft8_app_halt_tx();
        } else {
            S->running = 0u;
        }
    } else if (slot == 5) {
        ft8_app_halt_tx();
    } else if (ui_modal_active()) {
        return;
    } else if (S->cur_page == PAGE_OPERATE) {
        if (slot == 1)      ft8_app_arm_tx(S->tx_selection);
        else if (slot == 2) { S->cur_page = PAGE_TX;      ft8_ui_reset_focus(); }
        else if (slot == 3) { S->cur_page = PAGE_LOG;     ft8_ui_reset_focus(); }
        else if (slot == 4) { S->cur_page = PAGE_SETTING; ft8_ui_reset_focus(); }
    } else if (S->cur_page == PAGE_TX) {
        if (slot == 1)      ft8_app_arm_tx(S->tx_selection);
        else if (slot == 2 && S->mode != MODE_JS8) ft8_app_arm_tx(FT8_TX_CQ);
        else if (slot == 3 && S->mode != MODE_JS8) ft8_ui_open_kb(KB_DX_CALL, T(FT8_STR_KB_DX_CALL), S->dx_call, 12u);
        else if (slot == 4) {
            if (S->mode == MODE_JS8)
                ft8_ui_open_kb(KB_FREE_TEXT, T(FT8_STR_KB_JS8_TEXT), S->js8_text, JS8_TEXT_CHARS - 1u);
            else
                ft8_ui_open_kb(KB_FREE_TEXT, T(FT8_STR_KB_FREE_TEXT), S->cfg.free_text, 13u);
        }
    } else if (S->cur_page == PAGE_LOG) {
        if (slot == 1)      ft8_log_cycle_band_filter();
        else if (slot == 2) {
            if (ft8_log_filtered_count(S->log_band_filter) > 0u) {
                S->log_detail_open = 1u;
                S->log_detail_focus = 3u;
            }
        } else if (slot == 3) {
            ft8_log_refresh_recent();
            ft8_app_refresh_row_flags();
            ft8_app_toast_str(FT8_STR_TOAST_LOG_RELOADED, 1000u);
        } else if (slot == 4) {
            log_set_selected_as_dx();
        }
    } else if (S->cur_page == PAGE_SETTING) {
        if (slot == 1)      ft8_app_apply_avg_dt();
        else if (slot == 2) ft8_app_align_toggle();
        else if (slot == 3) ft8_app_reset_defaults();
        else if (slot == 4) ft8_app_save_cfg(1);
    }
    S->ui_dirty = 1u;
}

void ft8_ui_nav_step(int delta)
{
    if (!K || !S || delta == 0)
        return;
    int dir = (delta > 0) ? 1 : -1;
    int steps = (delta > 0) ? delta : -delta;

    if (S->popup_id == FT8_POPUP_RADIO) {
        int cur = (int)S->popup_focus;
        cur = (cur + dir * (steps % POP_RADIO_ITEMS) + POP_RADIO_ITEMS) % POP_RADIO_ITEMS;
        S->popup_focus = (uint8_t)cur;
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
        return;
    }
    if (S->popup_id == FT8_POPUP_CLOCK) {
        int cur = (int)S->popup_focus;
        cur = (cur + dir * (steps % POP_CLOCK_ITEMS) + POP_CLOCK_ITEMS) % POP_CLOCK_ITEMS;
        S->popup_focus = (uint8_t)cur;
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
        return;
    }
    if (S->log_detail_open) {
        int cur = (int)S->log_detail_focus;
        cur = (cur + dir * (steps % 4) + 4) % 4;
        S->log_detail_focus = (uint8_t)cur;
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
        return;
    }

    int n = 0;
    (void)ui_page_focus_table(&n);
    if (n <= 0)
        return;
    if (steps > n) steps = n;
    int cur = (int)S->ui_focus;
    if (cur < 0 || cur >= n) cur = 0;
    for (int s = 0; s < steps; ++s) {
        for (int tries = 0; tries < n; ++tries) {
            cur = (cur + dir + n) % n;
            if (ui_focus_item_enabled(cur))
                break;
        }
    }
    S->ui_focus = (uint8_t)cur;
    ft8_app_beep(FSX_V3_BEEP_CLICK);
    S->ui_dirty = 1u;
}

void ft8_ui_nav_confirm(void)
{
    if (!K || !S)
        return;
    if (S->popup_id == FT8_POPUP_RADIO) {
        popup_activate_radio(S->popup_focus);
        return;
    }
    if (S->popup_id == FT8_POPUP_CLOCK) {
        popup_activate_clock(S->popup_focus);
        return;
    }
    if (S->log_detail_open) {
        if (S->log_detail_focus < 4u) {
            const struct ft8_focus_item *it = &FOC_LOG_DET[S->log_detail_focus];
            ft8_ui_handle_touch(FT8_TOUCH_TAP, it->x + it->w / 2, it->y + it->h / 2);
        }
        return;
    }
    int n = 0;
    const struct ft8_focus_item *tbl = ui_page_focus_table(&n);
    if ((int)S->ui_focus >= n || !ui_focus_item_enabled((int)S->ui_focus))
        return;
    const struct ft8_focus_item *it = &tbl[S->ui_focus];
    if (it->sb_slot >= 0) {
        handle_softbar_touch((int)it->sb_slot);
    } else {
        ft8_ui_handle_touch(FT8_TOUCH_TAP, it->x + it->w / 2, it->y + it->h / 2);
    }
}

static void apply_waterfall_tune(int x)
{
    int hz = 200 + ((x - OP_PLOT_X) * 2800) / OP_PLOT_W;
    if (hz < FT8_TX_MIN_HZ) hz = FT8_TX_MIN_HZ;
    if (hz > 3000) hz = 3000;
    S->rx_offset_hz = (uint16_t)hz;
    if (!S->cfg.tx_hold) {
        int tx_hz = (hz > FT8_TX_MAX_HZ) ? FT8_TX_MAX_HZ : hz;
        S->cfg.tx_offset_hz = (uint16_t)tx_hz;
    }
    S->ui_dirty = 1u;
}

static void handle_operate_touch(int x, int y)
{
    if (in_rect(x, y, OP_PLOT_X, OP_ZA_Y, OP_PLOT_W, OP_ZA_H)) {
        apply_waterfall_tune(x);
        return;
    }
    if (y >= OP_ZB_Y && y < OP_ZB_Y + OP_ZB_H) {
        ft8_app_toggle_view_mode();
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        return;
    }
    if (y >= OP_ZC_Y && y < OP_ZC_Y + OP_ZC_H) {
        if (S->cfg.view_mode == 0u) {
            int col = (x >= 400) ? 1 : 0;
            if (S->focus_col != (uint8_t)col)
                S->focus_row = -1;
            S->focus_col = (uint8_t)col;
            int row_h = OP_ZC_H / FT8_SPLIT_ROWS;
            int r = (y - OP_ZC_Y - 2) / row_h;
            int start = (int)S->slot_scroll[col];
            if (start < 0) start = 0;
            int idx = start + r;
            if (r >= 0 && r < FT8_SPLIT_ROWS && idx >= 0 && idx < (int)S->slot_total[col]) {
                if (!S->slot_rows[col][idx].is_sep) {
                    S->focus_row = (int16_t)(col * FT8_MAX_RESULTS + idx);
                    ft8_app_on_row_select(&S->slot_rows[col][idx], S->cfg.tap_mode == 0u);
                }
            }
            S->ui_dirty = 1u;
        } else {
            int row_h = OP_ZC_H / FT8_WIDE_ROWS;
            int r = (y - OP_ZC_Y - 2) / row_h;
            int start = (int)S->wide_scroll;
            if (start < 0) start = 0;
            int idx = start + r;
            if (r >= 0 && r < FT8_WIDE_ROWS && idx >= 0 && idx < (int)S->wide_count) {
                if (!S->wide_rows[idx].is_sep) {
                    S->focus_row = (int16_t)idx;
                    ft8_app_on_row_select(&S->wide_rows[idx], S->cfg.tap_mode == 0u);
                    S->ui_dirty = 1u;
                }
            }
        }
        return;
    }
    if (y >= OP_BOT_Y && y < OP_BOT_Y + OP_BOT_H) {
        if (in_rect(x, y, 442, OP_BOT_Y, 114, OP_BOT_H)) {
            ft8_app_toggle_tx_slot();
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 562, OP_BOT_Y, 114, OP_BOT_H)) {
            S->cfg.tx_hold ^= 1u;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
            S->ui_dirty = 1u;
        } else if (in_rect(x, y, 682, OP_BOT_Y, 112, OP_BOT_H)) {
            S->cfg.sort_mode = (uint8_t)((S->cfg.sort_mode + 1u) % 3u);
            ft8_app_full_rebuild_queue();
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
            S->ui_dirty = 1u;
        }
    }
}

static int hit_softbar_slot(int x, int y)
{
    if (y < SOFTBAR_Y || y >= SCREEN_H)
        return -1;
    for (int i = 0; i < 6; ++i) {
        int bx = DOCK_BTN_X0 + i * DOCK_BTN_STEP;
        if (x >= bx - 3 && x < bx + DOCK_BTN_W + 3)
            return i;
    }
    return -1;
}

static int s_drag_last_y = 0;

static void handle_touch_drag(int x, int y)
{
    if (ui_modal_active())
        return;
    if (S->cur_page == PAGE_OPERATE) {
        if (in_rect(S->touch_start_x, S->touch_start_y, OP_PLOT_X, OP_ZA_Y, OP_PLOT_W, OP_ZA_H)) {
            apply_waterfall_tune(x);
            return;
        }
        if (S->touch_start_y >= OP_ZC_Y && S->touch_start_y < OP_ZC_Y + OP_ZC_H) {
            int dy = y - s_drag_last_y;
            int step_px = (S->cfg.view_mode == 0u) ? (OP_ZC_H / FT8_SPLIT_ROWS) : (OP_ZC_H / FT8_WIDE_ROWS);
            if (step_px < 16) step_px = 16;
            if (dy >= step_px || dy <= -step_px) {
                int delta = -(dy / step_px);
                s_drag_last_y += (dy / step_px) * step_px;
                if (S->cfg.view_mode == 0u) {
                    int col = (S->touch_start_x >= 400) ? 1 : 0;
                    int max_sc = ((int)S->slot_total[col] > FT8_SPLIT_ROWS) ? ((int)S->slot_total[col] - FT8_SPLIT_ROWS) : 0;
                    int sc = (int)S->slot_scroll[col] + delta;
                    if (sc < 0) sc = 0;
                    if (sc > max_sc) sc = max_sc;
                    S->slot_scroll[col] = (int16_t)sc;
                    S->slot_follow[col] = (sc >= max_sc) ? 1u : 0u;
                } else {
                    int max_sc = ((int)S->wide_count > FT8_WIDE_ROWS) ? ((int)S->wide_count - FT8_WIDE_ROWS) : 0;
                    int sc = (int)S->wide_scroll + delta;
                    if (sc < 0) sc = 0;
                    if (sc > max_sc) sc = max_sc;
                    S->wide_scroll = (int16_t)sc;
                    S->wide_follow = (sc >= max_sc) ? 1u : 0u;
                }
                S->ui_dirty = 1u;
            }
        }
    } else if (S->cur_page == PAGE_LOG) {
        if (S->touch_start_y >= 100 && S->touch_start_y < 379) {
            int dy = y - s_drag_last_y;
            if (dy >= 28 || dy <= -28) {
                int delta = -(dy / 28);
                s_drag_last_y += (dy / 28) * 28;
                ft8_log_scroll_sel(delta);
            }
        }
    }
}

void ft8_ui_handle_touch(uint8_t act, int x, int y)
{
    if (!K || !S)
        return;
    if (act == FT8_TOUCH_DOWN) {
        s_drag_last_y = y;
        return;
    }
    if (act == FT8_TOUCH_MOVE) {
        handle_touch_drag(x, y);
        return;
    }
    if (act != FT8_TOUCH_TAP)
        return;

    /* Emergency HALT TX in bottom-right dock always takes precedence during TX or active Auto/Full Auto */
    if ((S->tx_phase != FT8_TX_IDLE || S->full_enabled || S->auto_state != AUTO_OFF) &&
        hit_softbar_slot(x, y) == 5) {
        handle_softbar_touch(5);
        return;
    }

    /* Dispatch Bottom SoftBar Dock BEFORE modal outside-dismiss so BACK (slot 0) and HALT TX (slot 5)
     * work during modals and accidental SoftBar taps (slots 1..4) never discard keyboard input. */
    if (y >= SOFTBAR_Y) {
        int slot = hit_softbar_slot(x, y);
        if (slot >= 0)
            handle_softbar_touch(slot);
        return;
    }

    /* Active modals */
    if (S->popup_id == FT8_POPUP_RADIO) {
        handle_radio_popup_touch(x, y);
        return;
    }
    if (S->popup_id == FT8_POPUP_CLOCK) {
        handle_clock_popup_touch(x, y);
        return;
    }
    if (S->kb_target != KB_NONE) {
        handle_kb_touch(x, y);
        return;
    }
    if (S->band_popup_open) {
        handle_band_popup_touch(x, y);
        return;
    }
    if (S->log_detail_open) {
        if (in_rect(x, y, 86, 344, 138, 40)) {
            ft8_log_scroll_sel(-1);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 236, 344, 138, 40)) {
            ft8_log_scroll_sel(1);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 386, 344, 156, 40)) {
            log_set_selected_as_dx();
            ft8_app_beep(FSX_V3_BEEP_CONFIRM);
        } else if (in_rect(x, y, 554, 344, 160, 40) || !in_rect(x, y, 70, 72, 660, 328)) {
            S->log_detail_open = 0u;
            ft8_app_beep(FSX_V3_BEEP_CLICK);
            S->ui_dirty = 1u;
        }
        return;
    }
    if (S->js8_detail[0]) {
        S->js8_detail[0] = '\0';
        ft8_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
        return;
    }

    /* TopBar touch targets */
    if (y < TOPBAR_H) {
        if (x >= 68 && x < 402) {
            S->popup_id = FT8_POPUP_RADIO;
            S->popup_focus = 0u;
            ft8_app_beep(FSX_V3_BEEP_CLICK);
            S->ui_dirty = 1u;
        } else if (x >= 404 && x < 546) {
            ft8_app_band_popup_open_toggle();
        } else if (x >= 676 && x < 794) {
            S->popup_id = FT8_POPUP_CLOCK;
            S->popup_focus = 0u;
            ft8_app_beep(FSX_V3_BEEP_CLICK);
            S->ui_dirty = 1u;
        }
        return;
    }

    /* Page bodies */
    if (S->cur_page == PAGE_OPERATE) {
        handle_operate_touch(x, y);
    } else if (S->cur_page == PAGE_TX) {
        if (S->mode == MODE_JS8 && in_rect(x, y, 20, 78, 436, 52)) {
            ft8_ui_open_kb(KB_FREE_TEXT, T(FT8_STR_KB_JS8_TEXT), S->js8_text, JS8_TEXT_CHARS - 1u);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
            return;
        }
        for (unsigned i = 0u; S->mode != MODE_JS8 && i < FT8_TX_MESSAGES; ++i) {
            if (in_rect(x, y, 20, 78 + (int)i * 38, 436, 34)) {
                ft8_app_arm_tx(i);
                ft8_app_beep(FSX_V3_BEEP_CLICK);
                return;
            }
        }
        if (in_rect(x, y, 26, 376, 68, 38)) {
            int hz = (int)S->cfg.tx_offset_hz - 50;
            if (hz < FT8_TX_MIN_HZ) hz = FT8_TX_MIN_HZ;
            S->cfg.tx_offset_hz = (uint16_t)hz;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
            S->ui_dirty = 1u;
        } else if (in_rect(x, y, 382, 376, 68, 38)) {
            int hz = (int)S->cfg.tx_offset_hz + 50;
            if (hz > FT8_TX_MAX_HZ) hz = FT8_TX_MAX_HZ;
            S->cfg.tx_offset_hz = (uint16_t)hz;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
            S->ui_dirty = 1u;
        } else if (S->mode != MODE_JS8 && in_rect(x, y, 484, 78, 296, 42)) {
            S->cfg.auto_qso ^= 1u;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
            S->ui_dirty = 1u;
        } else if (S->mode != MODE_JS8 && in_rect(x, y, 484, 128, 296, 42)) {
            ft8_app_toggle_full_auto();
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        }
    } else if (S->cur_page == PAGE_LOG) {
        if (in_rect(x, y, 692, 52, 88, 24)) {
            ft8_log_cycle_band_filter();
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 20, 386, 150, 34)) {
            ft8_log_scroll_sel(-5);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 182, 386, 200, 34)) {
            if (ft8_log_filtered_count(S->log_band_filter) > 0u) {
                S->log_detail_open = 1u;
                S->log_detail_focus = 3u;
                S->ui_dirty = 1u;
            }
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 394, 386, 224, 34)) {
            log_set_selected_as_dx();
            ft8_app_beep(FSX_V3_BEEP_CONFIRM);
        } else if (in_rect(x, y, 630, 386, 150, 34)) {
            ft8_log_scroll_sel(5);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (x >= 20 && x < 774 && y >= 100 && y < 379) {
            int row = (y - 100) / 31;
            unsigned fcount = ft8_log_filtered_count(S->log_band_filter);
            int idx = (int)S->log_scroll + row;
            if (row >= 0 && row < FT8_LOG_VIS_ROWS && idx >= 0 && (unsigned)idx < fcount) {
                S->log_sel = (int16_t)idx;
                S->log_detail_open = 1u;
                S->log_detail_focus = 3u;
                ft8_app_beep(FSX_V3_BEEP_CLICK);
                S->ui_dirty = 1u;
            }
        }
    } else if (S->cur_page == PAGE_SETTING) {
        if (in_rect(x, y, 20, 76, 178, 44)) {
            ft8_ui_open_kb(KB_MY_CALL, T(FT8_STR_KB_MY_CALL), S->cfg.my_call, 12u);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 208, 76, 178, 44)) {
            ft8_ui_open_kb(KB_MY_GRID, T(FT8_STR_KB_MY_GRID), S->cfg.my_grid, 6u);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 26, 148, 54, 28)) {
            if (S->cfg.retries > 1u) S->cfg.retries--;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 138, 148, 54, 28)) {
            if (S->cfg.retries < 20u) S->cfg.retries++;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 214, 148, 54, 28)) {
            if (S->cfg.cq_rounds > 0) S->cfg.cq_rounds--;
            S->full_cq_left = S->cfg.cq_rounds;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 326, 148, 54, 28)) {
            if (S->cfg.cq_rounds < 20) S->cfg.cq_rounds++;
            S->full_cq_left = S->cfg.cq_rounds;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 20, 188, 178, 40)) {
            S->cfg.full_target_mode ^= 1u;
            ft8_app_full_rebuild_queue();
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 208, 188, 178, 40)) {
            S->cfg.full_chase_rr73 ^= 1u;
            ft8_app_full_rebuild_queue();
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 20, 234, 178, 40)) {
            S->cfg.full_auto_cq ^= 1u;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 208, 234, 178, 40)) {
            S->cfg.end_with_rr73 ^= 1u;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 20, 282, 366, 42)) {
            S->cfg.tap_mode ^= 1u;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 20, 330, 366, 42)) {
            ft8_app_toggle_view_mode();
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 414, 140, 178, 42)) {
            ft8_app_apply_avg_dt();
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 602, 140, 178, 42)) {
            ft8_app_align_toggle();
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 420, 214, 68, 30)) {
            ft8_app_apply_offset_delta((int32_t)S->cfg.time_offset_ms - 100);
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 706, 214, 68, 30)) {
            ft8_app_apply_offset_delta((int32_t)S->cfg.time_offset_ms + 100);
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (in_rect(x, y, 420, 280, 68, 30)) {
            int tz = (int)S->cfg.utc_tz_min - 30;
            if (tz < -720) tz = -720;
            S->cfg.utc_tz_min = (int16_t)tz;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 706, 280, 68, 30)) {
            int tz = (int)S->cfg.utc_tz_min + 30;
            if (tz > 840) tz = 840;
            S->cfg.utc_tz_min = (int16_t)tz;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 414, 328, 366, 42)) {
            ft8_app_reset_offset();
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK);
        } else if (deep_toggle_ready() && in_rect(x, y, 414, 378, 178, 40)) {
            S->deep_decode ^= 1u;
            S->cfg.deep_decode = S->deep_decode;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        } else if (in_rect(x, y, 602, 378, 178, 40)) {
            S->cfg.perf_log ^= 1u;
            ft8_app_save_cfg(0);
            ft8_app_beep(FSX_V3_BEEP_CLICK); S->ui_dirty = 1u;
        }
    }
}

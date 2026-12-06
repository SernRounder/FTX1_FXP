#include "cw_v3_app.h"
#include "cw_v3_strings.h"

/* ============================================================================
 * FSX V3.0.1 Visual Design System Palette (non-zero safe RGB565 colors)
 * ============================================================================ */

#define COL_SAFE_BLACK   0x0841u /* Never write 0x0000 (VDC50 chroma-key safe) */
#define COL_BG_TOP       0x0843u /* Signature V3 midnight navy top */
#define COL_BG_BOT       0x10E7u /* Signature V3 deep ocean bottom */

#define COL_TOPBAR_RX    0x218Au /* Frosted topbar tint (RX) */
#define COL_TOPBAR_TX    0x5084u /* Frosted topbar tint (TX alert) */
#define COL_DOCK_TINT    0x1927u /* Frosted bottom dock tint */
#define COL_MODAL_TINT   0x1948u /* Frosted modal card tint */

#define COL_CARD_BG      0x10C5u /* Sleek dark glass card */
#define COL_CARD_IDLE    0x0884u /* Recessed idle card (#081021) */
#define COL_CARD_ALT     0x1927u /* Raised button / subcard */
#define COL_CARD_SEL     0x218Bu /* Selected channel card */
#define COL_CARD_TX      0x40A5u /* Active TX composer card */
#define COL_WELL_BG      0x0863u /* Recessed dark text/meter well */

#define COL_BORDER       0x320Bu /* Subtle 1px slate hairline */
#define COL_BORDER_HI    0x4B0Fu /* Highlighted glass edge */
#define COL_SPECULAR     0x7BFFu /* Subtle top glass sheen */

#define COL_WHITE        0xFFFFu /* Primary ice-white text */
#define COL_TEXT_SUB     0xCE7Fu /* Soft ice-blue history text */
#define COL_MUTED        0x9CF3u /* Secondary muted slate */

#define COL_CYAN         0x7FFFu /* FSX V3 signature electric cyan */
#define COL_CYAN_DEEP    0x055Au /* Teal active button fill */
#define COL_CYAN_DARK    0x0A89u /* Deep teal pill fill */
#define COL_TEAL_BTN     0x066Cu /* V3 primary action teal */

#define COL_GREEN        0x2F4Eu /* Luminous emerald RX/locked */
#define COL_GREEN_DARK   0x0AE6u /* Dark emerald pill fill */

#define COL_AMBER        0xFE20u /* Luminous CW gold / focus / warn */
#define COL_AMBER_DARK   0x6241u /* Warm dark amber pill fill */
#define COL_FOCUS        0xFFE0u /* High-contrast focus ring yellow */

#define COL_RED          0xF945u /* Coral-red TX / danger */
#define COL_RED_BTN      0xD164u /* Vibrant coral-red CTA */
#define COL_RED_DARK     0x5084u /* Dark crimson tint */

static const uint16_t SLOT_COLORS[CW_MAX_SLOTS] = {
    CW_RGB565(255, 196, 48),  /* CH1: Warm Amber Gold */
    CW_RGB565(64, 224, 255),  /* CH2: Electric Cyan */
    CW_RGB565(72, 236, 144),  /* CH3: Emerald Mint */
    CW_RGB565(232, 132, 255), /* CH4: Lavender Rose */
};

static const char *const RADIO_MODE_NAMES[12] = {
    "LSB", "USB", "CW-L", "CW-U", "AM", "AM-N",
    "FM", "FM-N", "DATA-L", "DATA-U", "C4FM", "D-FM"
};

/* ============================================================================
 * Screen Geometry Constants (800 x 480)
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
    SOFTBAR_H       = 48,
    DOCK_X          = 6,
    DOCK_Y          = 434,
    DOCK_W          = 788,
    DOCK_H          = 42,
    DOCK_BTN_X0     = 12,
    DOCK_BTN_W      = 124,
    DOCK_BTN_STEP   = 130,
    DOCK_BTN_Y      = 438,
    DOCK_BTN_H      = 34,

    /* Main Body (y=46..428) */
    BODY_Y          = 46,
    BODY_H          = 382,

    /* Left Waterfall Card (x=6..326, w=320) */
    LEFT_X          = 6,
    LEFT_W          = 320,
    LEFT_HDR_Y      = 50,
    LEFT_HDR_H      = 24,
    PLOT_Y          = 78,
    PLOT_H          = 346, /* y=78..423 */
    PLOT_BOT        = PLOT_Y + PLOT_H - 1,

    /* DUAL view horizontal layout inside x=10..322 (w=312) */
    DUAL_RF_AXIS_X  = 10,
    DUAL_RF_AXIS_W  = 38,
    DUAL_RF_WF_X    = 48,
    DUAL_RF_WF_W    = 102,
    DUAL_RF_SPEC_X  = 151,
    DUAL_RF_SPEC_W  = 24,
    DUAL_SEP_X      = 176,
    DUAL_SEP_W      = 2,
    DUAL_AF_WF_X    = 179,
    DUAL_AF_WF_W    = 88,
    DUAL_AF_SPEC_X  = 268,
    DUAL_AF_SPEC_W  = 24,
    DUAL_AF_GUT_X   = 293,
    DUAL_AF_GUT_W   = 29,

    /* Full-width RF view horizontal layout inside x=10..322 */
    RF_AXIS_X       = 10,
    RF_AXIS_W       = 44,
    RF_WF_X         = 54,
    RF_WF_W         = 196,
    RF_SPEC_X       = 251,
    RF_SPEC_W       = 48,
    RF_RAIL_X       = 300,
    RF_RAIL_W       = 22,

    /* AF-only fallback horizontal layout inside x=10..322 */
    AF_AXIS_X       = 10,
    AF_AXIS_W       = 36,
    AF_WF_X         = 46,
    AF_WF_W         = 198,
    AF_SPEC_X       = 245,
    AF_SPEC_W       = 44,
    AF_GUT_X        = 290,
    AF_GUT_W        = 32,

    /* Right Panel: 4 Decoder Cards + TX Card (x=332..794, w=462) */
    RIGHT_X         = 332,
    RIGHT_W         = 462,
    CARD_X          = 332,
    CARD_W          = 462,
    CARD_Y0         = 46,
    CARD_H          = 72,
    CARD_STEP       = 75,

    TX_CARD_Y       = 348,
    TX_CARD_H       = 80,
    TX_BOX_X        = 338,
    TX_BOX_Y        = 383,
    TX_BOX_W        = 450,
    TX_BOX_H        = 39,

    /* Keyboard modal */
    KB_X            = 22,
    KB_Y            = 58,
    KB_W            = 756,
    KB_H            = 374,
    KB_TOTAL_KEYS   = 53,
    KB_VISIBLE_COLS = 40,

    /* Radio & Clock popups */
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

    /* Settings modal */
    SET_X           = 68,
    SET_Y           = 46,
    SET_W           = 664,
    SET_H           = 386,
};

/* Precomputed AF bin interpolation tables for PLOT_H rows */
static uint8_t g_af_bin_lo[PLOT_H];
static uint8_t g_af_bin_hi[PLOT_H];
static uint8_t g_af_bin_fr_q8[PLOT_H];

/* Drag-tuning throttle state */
static int      g_drag_last_y  = -1;
static uint32_t g_drag_last_ms = 0u;
static uint8_t  g_drag_active  = 0u;

/* Per-frame lock-free UI snapshot of decoder slots (keeps FONT.FXF & draw_text_aa outside state_sem) */
static struct cw_ui_slot g_snap_slots[CW_MAX_SLOTS];
static uint8_t           g_snap_glow[CW_MAX_SLOTS];
static uint8_t           g_snap_snr[CW_MAX_SLOTS];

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
    if (alpha == 0u)
        return dst;
    if (alpha == 255u)
        return safe565(src);
    uint32_t inv = 255u - (uint32_t)alpha;
    uint32_t rr = ((((dst >> 11) & 0x1Fu) * inv + ((src >> 11) & 0x1Fu) * (uint32_t)alpha + 128u) * 257u) >> 16;
    uint32_t rg = ((((dst >> 5) & 0x3Fu) * inv + ((src >> 5) & 0x3Fu) * (uint32_t)alpha + 128u) * 257u) >> 16;
    uint32_t rb = (((dst & 0x1Fu) * inv + (src & 0x1Fu) * (uint32_t)alpha + 128u) * 257u) >> 16;
    return safe565((uint16_t)((rr << 11) | (rg << 5) | rb));
}

static const char *T(uint32_t id)
{
    return cw_str(S ? S->lang : FSX_V3_LANG_EN, id);
}

static const char *gain_label(uint8_t mode)
{
    switch (mode & 3u) {
    case 1u:  return "+6dB";
    case 2u:  return "+12dB";
    case 3u:  return "-6dB";
    default:  return T(CW_STR_GAIN_AUTO);
    }
}

static int hz_to_y_range(int hz, int lo_hz, int hi_hz, int y_top, int h)
{
    if (hz < lo_hz) hz = lo_hz;
    if (hz > hi_hz) hz = hi_hz;
    int span = hi_hz - lo_hz;
    if (span <= 0) span = 1;
    return y_top + (h - 1) - ((hz - lo_hz) * (h - 1)) / span;
}

static uint32_t measure_aa(const char *txt, uint32_t size_id)
{
    if (!K || !txt || !txt[0])
        return 0u;
    if (K->gfx.measure_text_aa)
        return K->gfx.measure_text_aa(txt, size_id);
    return (uint32_t)cw_strlen(txt) * (size_id == CW_FONT_MEDIUM ? 10u : 8u);
}

/* Visually centered y coordinate based on measured FONT.FXF glyph ink bounds:
 * size 0 (14px): ink y=[5..18], visual mid = y + 11.5 -> ty = y + (h - 23) / 2
 * size 1 (18px): ink y=[6..20], visual mid = y + 13.0 -> ty = y + (h - 26) / 2 */
static int text_center_y(int y, int h, uint32_t size_id)
{
    int adj = (size_id == CW_FONT_MEDIUM) ? 26 : 23;
    return y + (h - adj) / 2;
}

/* Conservative upper-bound width estimate to skip redundant FONT.FXF measure_text_aa calls. */
static int text_upper_bound_px(const char *txt, uint32_t size_id)
{
    int ascii_w = (size_id == CW_FONT_MEDIUM) ? 12 : 9;
    int wide_w  = (size_id == CW_FONT_MEDIUM) ? 20 : 16;
    int est = 0;
    const uint8_t *p = (const uint8_t *)txt;
    while (*p != 0u) {
        if (*p < 0x80u) {
            est += ascii_w;
            ++p;
        } else {
            est += wide_w;
            if ((*p & 0xE0u) == 0xC0u) p += (p[1] ? 2 : 1);
            else if ((*p & 0xF0u) == 0xE0u) p += ((p[1] && p[2]) ? 3 : 1);
            else if ((*p & 0xF8u) == 0xF0u) p += ((p[1] && p[2] && p[3]) ? 4 : 1);
            else ++p;
        }
    }
    return est;
}

/* Draw UTF-8 text clipped cleanly to max_w pixels (never overflows card bounds). */
static void draw_text_clipped(uint32_t fb, int x, int y, int max_w,
                              const char *txt, uint16_t color, uint32_t size_id)
{
    if (!K || !K->gfx.draw_text_aa || !txt || !txt[0] || max_w <= 4)
        return;
    if (text_upper_bound_px(txt, size_id) <= max_w) {
        K->gfx.draw_text_aa(fb, x, y, txt, color, size_id);
        return;
    }
    uint32_t full_w = measure_aa(txt, size_id);
    if ((int)full_w <= max_w) {
        K->gfx.draw_text_aa(fb, x, y, txt, color, size_id);
        return;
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
        K->gfx.draw_text_aa(fb, x, y, buf, color, size_id);
}

/* Draw ASCII tail-aligned text (keeps newest decoded/typed characters visible). */
static void draw_ascii_tail(uint32_t fb, int x, int y, int max_w,
                            const char *txt, uint16_t color, uint32_t size_id)
{
    if (!K || !K->gfx.draw_text_aa || !txt || !txt[0] || max_w <= 4)
        return;
    size_t len = cw_strlen(txt);
    int char_w = (size_id == CW_FONT_MEDIUM) ? 12 : 9;
    const char *p = txt;
    if ((int)len * char_w > max_w) {
        size_t keep = (size_t)(max_w / (char_w > 2 ? char_w - 2 : 1)) + 4u;
        if (len > keep)
            p = txt + (len - keep);
        while (*p != '\0' && (int)measure_aa(p, size_id) > max_w)
            ++p;
    }
    if (*p != '\0')
        K->gfx.draw_text_aa(fb, x, y, p, color, size_id);
}

/* Centered label with automatic size fallback (MEDIUM -> SMALL) if too wide. */
static void draw_centered_text(uint32_t fb, int x, int y, int w, int h,
                               const char *txt, uint16_t color, uint32_t size_id)
{
    if (!K || !K->gfx.draw_text_aa || !txt || !txt[0] || w <= 2)
        return;
    uint32_t sz = size_id;
    uint32_t tw = measure_aa(txt, sz);
    if (sz == CW_FONT_MEDIUM && (int)tw > w - 6) {
        sz = CW_FONT_SMALL;
        tw = measure_aa(txt, sz);
    }
    int ty = text_center_y(y, h, sz);
    if ((int)tw <= w - 2) {
        int tx = x + (w - (int)tw) / 2;
        K->gfx.draw_text_aa(fb, tx, ty, txt, color, sz);
    } else {
        draw_text_clipped(fb, x + 2, ty, w - 4, txt, color, sz);
    }
}

/* Draw a subtle 1px hairline border around a rounded rectangle. */
static void draw_hairline_box(uint32_t fb, int x, int y, int w, int h, int r, uint16_t color)
{
    if (!K || !K->gfx.fill_rect || w <= 2 || h <= 2)
        return;
    int inset = (r > 2) ? (r / 2) : 0;
    if (inset * 2 >= w) inset = 0;
    if (inset * 2 >= h) inset = 0;
    K->gfx.fill_rect(fb, (uint32_t)(x + inset), (uint32_t)y,
                     (uint32_t)(w - inset * 2), 1u, color);
    K->gfx.fill_rect(fb, (uint32_t)(x + inset), (uint32_t)(y + h - 1),
                     (uint32_t)(w - inset * 2), 1u, color);
    K->gfx.fill_rect(fb, (uint32_t)x, (uint32_t)(y + inset),
                     1u, (uint32_t)(h - inset * 2), color);
    K->gfx.fill_rect(fb, (uint32_t)(x + w - 1), (uint32_t)(y + inset),
                     1u, (uint32_t)(h - inset * 2), color);
}

/* Draw crisp 2px amber-gold encoder focus indicator. */
static void draw_focus_outline(uint32_t fb, int x, int y, int w, int h, int r)
{
    draw_hairline_box(fb, x, y, w, h, r, COL_FOCUS);
    if (w > 4 && h > 4)
        draw_hairline_box(fb, x + 1, y + 1, w - 2, h - 2, r > 1 ? r - 1 : 0, COL_AMBER);
}

/* Sleek V3 glass card with zero-VRAM-read opaque AA fill + 1px hairline border + optional focus ring.
 * Drawing directly into uncached FB0/FB3 with alpha < 255 triggers ~15-30 cycle uncached VRAM reads
 * per pixel; promoting cards/buttons (alpha >= 200) to opaque 255 keeps AA rounded corners crisp
 * while eliminating ~400k uncached VRAM reads per frame. */
static void draw_glass_card(uint32_t fb, int x, int y, int w, int h, int r,
                            uint16_t fill, uint8_t alpha, uint16_t border, int focused)
{
    if (!K)
        return;
    uint8_t use_a = (alpha >= 200u) ? 255u : alpha;
    if (K->gfx.fill_rrect_aa && r > 0)
        K->gfx.fill_rrect_aa(fb, x, y, w, h, r, fill, use_a);
    else if (K->gfx.fill_rect)
        K->gfx.fill_rect(fb, (uint32_t)x, (uint32_t)y, (uint32_t)w, (uint32_t)h, fill);
    if (focused)
        draw_focus_outline(fb, x, y, w, h, r);
    else if (border != 0u)
        draw_hairline_box(fb, x, y, w, h, r, border);
}

/* Sleek V3 pill button with AA fill, subtle hairline border, and centered text. */
static void draw_pill_btn(uint32_t fb, int x, int y, int w, int h, int r,
                          const char *lbl, uint16_t bg, uint8_t alpha,
                          uint16_t fg, uint16_t border, uint32_t size_id, int focused)
{
    draw_glass_card(fb, x, y, w, h, r, bg, alpha, border, focused);
    draw_centered_text(fb, x + 2, y, w - 4, h, lbl, fg, size_id);
}

/* ============================================================================
 * Initialization (Waterfall Palette LUT + AF Row-to-Bin Tables)
 * ============================================================================ */

void cw_ui_init_tables(struct cw_app *app)
{
    if (!app)
        return;
    /* Deep navy -> electric cyan -> emerald -> gold -> white V3 thermal LUT */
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
        app->wf_lut[i] = safe565(CW_RGB565(r, g, b));
    }

    for (int row = 0; row < PLOT_H; ++row) {
        uint32_t q8 = ((uint32_t)(PLOT_H - 1 - row) * (CW_WF_BINS - 1u) * 256u) / (uint32_t)(PLOT_H - 1);
        uint32_t b0 = q8 >> 8;
        g_af_bin_lo[row]    = (uint8_t)(b0 >= CW_WF_BINS - 1u ? CW_WF_BINS - 1u : b0);
        g_af_bin_hi[row]    = (uint8_t)(b0 >= CW_WF_BINS - 1u ? CW_WF_BINS - 1u : b0 + 1u);
        g_af_bin_fr_q8[row] = (uint8_t)(b0 >= CW_WF_BINS - 1u ? 0u : (q8 & 0xFFu));
    }
}

/* ============================================================================
 * Bilingual Toast Formatting
 * ============================================================================ */

void cw_ui_format_toast(uint8_t toast_id, uint32_t arg, char *out, size_t cap)
{
    if (!out || cap == 0u)
        return;
    out[0] = '\0';
    switch (toast_id) {
    case CW_TOAST_AF_ONLY:
        cw_strlcpy(out, T(CW_STR_TOAST_AF_ONLY), cap);
        break;
    case CW_TOAST_VIEW_DUAL:
        cw_strlcpy(out, T(CW_STR_TOAST_VIEW_DUAL), cap);
        break;
    case CW_TOAST_VIEW_RF:
        cw_strlcpy(out, T(CW_STR_TOAST_VIEW_RF), cap);
        break;
    case CW_TOAST_RF_SPAN:
        cw_snprintf(out, cap, "%s%sHz", T(CW_STR_TOAST_RF_SPAN_PFX),
                    cw_app_rf_span_label((uint8_t)arg));
        break;
    case CW_TOAST_SNAP_ON:
        cw_strlcpy(out, T(CW_STR_TOAST_SNAP_ON), cap);
        break;
    case CW_TOAST_SNAP_OFF:
        cw_strlcpy(out, T(CW_STR_TOAST_SNAP_OFF), cap);
        break;
    case CW_TOAST_FILTER_HZ:
        cw_snprintf(out, cap, "%s%u Hz", T(CW_STR_TOAST_FILTER_PFX), (unsigned)arg);
        break;
    case CW_TOAST_APF_ON:
        cw_strlcpy(out, T(CW_STR_TOAST_APF_ON), cap);
        break;
    case CW_TOAST_APF_OFF:
        cw_strlcpy(out, T(CW_STR_TOAST_APF_OFF), cap);
        break;
    case CW_TOAST_QSY_HZ: {
        uint32_t mhz  = arg / 100000u;
        uint32_t khz  = (arg / 100u) % 1000u;
        uint32_t hz10 = arg % 100u;
        cw_snprintf(out, cap, "%s%u.%03u.%02u", T(CW_STR_TOAST_QSY_PFX),
                    (unsigned)mhz, (unsigned)khz, (unsigned)hz10);
        break;
    }
    case CW_TOAST_NO_CH:
        cw_strlcpy(out, T(CW_STR_TOAST_NO_CH), cap);
        break;
    case CW_TOAST_NO_LINK:
        cw_strlcpy(out, T(CW_STR_TOAST_NO_LINK), cap);
        break;
    case CW_TOAST_ENTER_MSG:
        cw_strlcpy(out, T(CW_STR_TOAST_ENTER_MSG), cap);
        break;
    case CW_TOAST_TX_INHIBITED:
        cw_strlcpy(out, T(CW_STR_TX_INHIBITED), cap);
        break;
    case CW_TOAST_CW_BUSY:
        cw_strlcpy(out, T(CW_STR_TOAST_CW_BUSY), cap);
        break;
    case CW_TOAST_HW_CW_TX:
        cw_strlcpy(out, T(CW_STR_TOAST_HW_CW_TX), cap);
        break;
    case CW_TOAST_TX_UNAVAIL:
        cw_strlcpy(out, T(CW_STR_TOAST_TX_UNAVAIL), cap);
        break;
    case CW_TOAST_TX_DENIED:
        cw_strlcpy(out, T(CW_STR_TOAST_TX_DENIED), cap);
        break;
    case CW_TOAST_AUDIO_CW_TX:
        cw_strlcpy(out, T(CW_STR_TOAST_AF_CW_TX), cap);
        break;
    case CW_TOAST_TX_ABORTED:
        cw_strlcpy(out, T(CW_STR_TOAST_TX_ABORTED), cap);
        break;
    case CW_TOAST_TX_DONE:
        cw_strlcpy(out, T(CW_STR_TOAST_TX_DONE), cap);
        break;
    case CW_TOAST_TX_FAULT_SWR:
        cw_strlcpy(out, T(CW_STR_TOAST_TX_FAULT_SWR), cap);
        break;
    case CW_TOAST_TX_FAULT:
        cw_strlcpy(out, T(CW_STR_TOAST_TX_FAULT), cap);
        break;
    case CW_TOAST_TX_TIMEOUT:
        cw_strlcpy(out, T(CW_STR_TOAST_TX_TIMEOUT), cap);
        break;
    case CW_TOAST_SD_ERR:
        cw_strlcpy(out, T(CW_STR_TOAST_SD_ERR), cap);
        break;
    case CW_TOAST_SAVED_LOG:
        cw_strlcpy(out, T(CW_STR_TOAST_SAVED_LOG), cap);
        break;
    case CW_TOAST_NO_TEXT:
        cw_strlcpy(out, T(CW_STR_TOAST_NO_TEXT), cap);
        break;
    case CW_TOAST_SCREENSHOT_OK:
        cw_strlcpy(out, T(CW_STR_TOAST_SCREENSHOT_OK), cap);
        break;
    case CW_TOAST_SCREENSHOT_ERR:
        cw_strlcpy(out, T(CW_STR_TOAST_SCREENSHOT_ERR), cap);
        break;
    case CW_TOAST_ZB_NO_SIG:
        cw_strlcpy(out, T(CW_STR_TOAST_ZB_NO_SIG), cap);
        break;
    default:
        break;
    }
}

/* ============================================================================
 * Focus Visibility Helpers
 * ============================================================================ */

static int focus_is_visible(uint8_t id, int is_tx)
{
    if (id >= CW_FOC_COUNT)
        return 0;
    if (is_tx)
        return id >= CW_FOC_SK_BACK && id <= CW_FOC_SK_SAVE;
    if (S && !S->has_scope &&
        (id == CW_FOC_VIEW || id == CW_FOC_SPAN || id == CW_FOC_SNAP))
        return 0;
    return 1;
}

static void ensure_valid_focus(int is_tx)
{
    if (!S)
        return;
    if (focus_is_visible(S->focus_id, is_tx))
        return;
    for (uint8_t i = 0u; i < (uint8_t)CW_FOC_COUNT; ++i) {
        uint8_t cand = (uint8_t)((S->focus_id + i) % (uint8_t)CW_FOC_COUNT);
        if (focus_is_visible(cand, is_tx)) {
            S->focus_id = cand;
            return;
        }
    }
    S->focus_id = CW_FOC_SK_SEND;
}

static int any_modal_open(void)
{
    return S && (S->kb_open || S->popup_id != CW_POPUP_NONE);
}

/* ============================================================================
 * TopBar (Frosted Glass V3.0.1 Header)
 * ============================================================================ */

static void fmt_freq_mhz(uint64_t hz, char *out, size_t cap)
{
    uint32_t mhz = (uint32_t)(hz / 1000000ull);
    uint32_t khz = (uint32_t)((hz / 1000ull) % 1000ull);
    uint32_t rem = (uint32_t)(hz % 1000ull);
    cw_snprintf(out, cap, "%u.%03u.%03u", (unsigned)mhz, (unsigned)khz, (unsigned)rem);
}

static void draw_topbar(uint32_t fb, const fsx_v3_radio_state_ex_t *rs,
                        uint8_t tx_st, uint8_t hold)
{
    const int radio_tx = (rs->is_tx != 0u);
    const int is_tx    = (radio_tx || tx_st != CW_TX_IDLE);
    const int tx_armed = (tx_st != CW_TX_IDLE && !radio_tx);

    /* Signature V3 dark-glass top strip (opaque AA fill + top specular rim; avoids slow uncached blur) */
    draw_glass_card(fb, TOP_CARD_X, TOP_CARD_Y, TOP_CARD_W, TOP_CARD_H, 11,
                    radio_tx ? COL_TOPBAR_TX : COL_TOPBAR_RX, 255u, COL_BORDER_HI, 0);
    if (radio_tx)
        K->gfx.fill_rect(fb, 18u, 38u, 764u, 2u, COL_RED);

    /* 1. RX / ARM / TX status pill (x=12..62) */
    const char *pill_txt = radio_tx ? T(CW_STR_TX) : (tx_armed ? T(CW_STR_ARM) : T(CW_STR_RX));
    uint16_t pill_bg = radio_tx ? COL_RED_BTN : (tx_armed ? COL_AMBER : COL_GREEN_DARK);
    uint16_t pill_fg = tx_armed ? COL_SAFE_BLACK : COL_WHITE;
    uint16_t pill_bd = radio_tx ? COL_RED : (tx_armed ? COL_AMBER : COL_GREEN);
    draw_pill_btn(fb, 12, 8, 50, 28, 8, pill_txt, pill_bg, 242u, pill_fg, pill_bd, CW_FONT_SMALL, 0);

    /* 2. Active VFO Frequency (x=68..200) */
    uint64_t disp_hz = (radio_tx && rs->split_enabled && rs->tx_vfo_hz)
                     ? rs->tx_vfo_hz
                     : (rs->active_vfo ? rs->vfo_b_hz : rs->vfo_a_hz);
    char fbuf[20];
    fmt_freq_mhz(disp_hz, fbuf, sizeof(fbuf));
    int has_tag = (rs->split_enabled || rs->active_vfo) ? 1 : 0;
    draw_text_clipped(fb, 68, text_center_y(4, 36, CW_FONT_MEDIUM),
                      has_tag ? 104 : 130, fbuf, COL_WHITE, CW_FONT_MEDIUM);
    if (has_tag) {
        const char *tag = rs->split_enabled ? "S" : "B";
        draw_pill_btn(fb, 176, 12, 20, 20, 5, tag,
                      rs->split_enabled ? COL_AMBER : COL_CARD_ALT, 240u,
                      rs->split_enabled ? COL_SAFE_BLACK : COL_CYAN,
                      rs->split_enabled ? COL_AMBER : COL_CYAN_DEEP, CW_FONT_SMALL, 0);
    }

    /* 3. Smart Telemetry Zone (x=206..400): TX Inhibited / TX SWR+PO / RX Mode+BW+S-meter */
    if (rs->tx_inhibited && is_tx) {
        draw_pill_btn(fb, 206, 8, 194, 28, 8, T(CW_STR_TX_INHIBITED),
                      COL_RED_BTN, 245u, COL_WHITE, COL_WHITE, CW_FONT_SMALL, 0);
    } else if (radio_tx) {
        /* SWR pill (x=206..300) */
        char swr_lbl[16];
        uint16_t swr_fg = COL_MUTED;
        uint16_t swr_bd = COL_BORDER;
        if (rs->swr_x100 >= 999u) {
            cw_strlcpy(swr_lbl, "SWR >9.9", sizeof(swr_lbl));
            swr_fg = COL_RED;
            swr_bd = COL_RED;
        } else if (rs->swr_x100 >= 100u) {
            cw_snprintf(swr_lbl, sizeof(swr_lbl), "SWR %u.%02u",
                        (unsigned)(rs->swr_x100 / 100u), (unsigned)(rs->swr_x100 % 100u));
            if (rs->swr_x100 >= 250u)      { swr_fg = COL_RED;   swr_bd = COL_RED; }
            else if (rs->swr_x100 >= 180u) { swr_fg = COL_AMBER; swr_bd = COL_AMBER; }
            else                           { swr_fg = COL_GREEN; swr_bd = COL_GREEN; }
        } else {
            cw_strlcpy(swr_lbl, "SWR --", sizeof(swr_lbl));
        }
        draw_pill_btn(fb, 206, 8, 94, 28, 7, swr_lbl, COL_WELL_BG, 235u, swr_fg, swr_bd, CW_FONT_SMALL, 0);

        /* Power + live PO bar (x=304..400) */
        char pwr_lbl[16];
        unsigned dw = rs->tx_power_deciwatts;
        if (dw == 0u) {
            cw_strlcpy(pwr_lbl, "PWR --", sizeof(pwr_lbl));
        } else if (dw % 10u != 0u) {
            cw_snprintf(pwr_lbl, sizeof(pwr_lbl), "%u.%uW", dw / 10u, dw % 10u);
        } else {
            cw_snprintf(pwr_lbl, sizeof(pwr_lbl), "%uW", dw / 10u);
        }
        draw_glass_card(fb, 304, 8, 96, 28, 7, COL_WELL_BG, 235u, COL_BORDER, 0);
        draw_centered_text(fb, 306, 7, 92, 20, pwr_lbl, dw ? COL_AMBER : COL_MUTED, CW_FONT_SMALL);
        K->gfx.fill_rect(fb, 312u, 30u, 80u, 4u, COL_CARD_ALT);
        if (rs->po_meter_valid && rs->po_meter_raw) {
            uint32_t bw = ((uint32_t)rs->po_meter_raw * 80u + 127u) / 255u;
            if (bw > 80u) bw = 80u;
            if (bw > 0u)
                K->gfx.fill_rect(fb, 312u, 30u, bw, 4u, COL_AMBER);
        }
    } else {
        /* RX Mode + Pitch/BW + live S-meter bar */
        draw_glass_card(fb, 206, 7, 194, 30, 8, COL_WELL_BG, 215u, COL_BORDER, 0);
        const char *mname = (rs->mode < 12u) ? RADIO_MODE_NAMES[rs->mode] : "CW-U";
        uint16_t pitch = rs->cw_pitch_hz ? rs->cw_pitch_hz : (S->last_pitch_hz ? S->last_pitch_hz : 700u);
        uint16_t bw    = S->filter_hz ? S->filter_hz : (rs->filter_hz ? rs->filter_hz : 500u);
        char info[32];
        if (rs->mode == FSX_V3_MODE_CW_L || rs->mode == FSX_V3_MODE_CW_U) {
            if (S->apf_on)
                cw_snprintf(info, sizeof(info), "%s %uHz APF", mname, (unsigned)pitch);
            else
                cw_snprintf(info, sizeof(info), "%s %uHz/%u", mname, (unsigned)pitch, (unsigned)bw);
        } else if (bw >= 1000u) {
            cw_snprintf(info, sizeof(info), "%s %u.%uk", mname, (unsigned)(bw / 1000u), (unsigned)((bw % 1000u) / 100u));
        } else {
            cw_snprintf(info, sizeof(info), "%s %uHz", mname, (unsigned)bw);
        }
        draw_text_clipped(fb, 213, 6, 180, info, COL_TEXT_SUB, CW_FONT_SMALL);

        /* Compact live S-meter bar (x=213..393, y=30, h=4) */
        K->gfx.fill_rect(fb, 213u, 30u, 180u, 4u, COL_CARD_ALT);
        uint32_t sraw = rs->s_meter_raw;
        uint32_t sbw = (sraw * 180u) / 255u;
        if (sbw > 180u) sbw = 180u;
        if (sbw > 0u) {
            uint32_t g_w = sbw < 110u ? sbw : 110u;
            K->gfx.fill_rect(fb, 213u, 30u, g_w, 4u, COL_GREEN);
            if (sbw > 110u) {
                uint32_t a_w = (sbw < 152u ? sbw : 152u) - 110u;
                K->gfx.fill_rect(fb, 323u, 30u, a_w, 4u, COL_AMBER);
            }
            if (sbw > 152u) {
                K->gfx.fill_rect(fb, 365u, 30u, sbw - 152u, 4u, COL_RED);
            }
        }
    }

    /* 4. App Title (x=406..498) + Settings Trigger Pill (x=502..548) */
    draw_centered_text(fb, 406, 4, 92, 36, T(CW_STR_APP_TITLE), COL_CYAN, CW_FONT_SMALL);
    int f_set = (!any_modal_open() && S->focus_id == CW_FOC_SETTINGS);
    draw_pill_btn(fb, 502, 8, 46, 28, 8, T(CW_STR_SETTINGS_BTN),
                  COL_CARD_ALT, 235u, COL_CYAN, COL_CYAN_DEEP, CW_FONT_SMALL, f_set);

    /* 5. CW Operating State Badge (x=554..672) */
    const char *b_txt = T(CW_STR_BADGE_CW_RX);
    uint16_t b_bg = COL_CYAN_DARK;
    uint16_t b_fg = COL_CYAN;
    uint16_t b_bd = COL_CYAN_DEEP;
    uint16_t dot_c = COL_GREEN;
    if (tx_armed) {
        b_txt = T(CW_STR_BADGE_CW_SEND);
        b_bg = COL_AMBER; b_fg = COL_SAFE_BLACK; b_bd = COL_AMBER; dot_c = COL_SAFE_BLACK;
    } else if (tx_st == CW_TX_HW_CW) {
        b_txt = T(CW_STR_BADGE_HW_CW_TX);
        b_bg = COL_RED_BTN; b_fg = COL_WHITE; b_bd = COL_RED; dot_c = COL_WHITE;
    } else if (tx_st == CW_TX_STREAM || tx_st == CW_TX_DRAINING) {
        b_txt = T(CW_STR_BADGE_AF_CW_TX);
        b_bg = COL_RED_BTN; b_fg = COL_WHITE; b_bd = COL_RED; dot_c = COL_WHITE;
    } else if (radio_tx) {
        b_txt = T(CW_STR_BADGE_RADIO_TX);
        b_bg = COL_RED_BTN; b_fg = COL_WHITE; b_bd = COL_RED; dot_c = COL_WHITE;
    } else if (hold) {
        b_txt = T(CW_STR_BADGE_HOLD);
        b_bg = COL_AMBER; b_fg = COL_SAFE_BLACK; b_bd = COL_AMBER; dot_c = COL_SAFE_BLACK;
    } else if (!S->has_radio_ctrl && !S->has_hw_cw && !S->has_audio_tx) {
        b_txt = T(CW_STR_RX_ONLY);
        b_bg = COL_CARD_ALT; b_fg = COL_AMBER; b_bd = COL_AMBER_DARK; dot_c = COL_AMBER;
    }
    draw_glass_card(fb, 554, 8, 118, 28, 8, b_bg, 240u, b_bd, 0);
    if (K->gfx.fill_circle_aa)
        K->gfx.fill_circle_aa(fb, 566 * 256, 22 * 256, 4 * 256, dot_c, 240u);
    draw_centered_text(fb, 574, 8, 94, 28, b_txt, b_fg, CW_FONT_SMALL);

    /* 6. UTC Clock Pill (x=678..788) */
    uint8_t hh = 0u, mm = 0u, ss = 0u;
    int has_utc = cw_app_get_utc_hms(&hh, &mm, &ss);
    char clk[16];
    if (has_utc)
        cw_snprintf(clk, sizeof(clk), "%02u:%02u:%02uZ", (unsigned)hh, (unsigned)mm, (unsigned)ss);
    else
        cw_strlcpy(clk, "--:--:--Z", sizeof(clk));
    int low_v = (rs->vdd_deci_volts > 0u && rs->vdd_deci_volts < 105u);
    draw_pill_btn(fb, 678, 8, 110, 28, 8, clk, COL_WELL_BG, 220u,
                  low_v ? COL_AMBER : COL_WHITE, low_v ? COL_AMBER : COL_BORDER, CW_FONT_SMALL, 0);
}

/* ============================================================================
 * Left Waterfall Header Strip
 * ============================================================================ */

static void draw_waterfall_header(uint32_t fb)
{
    int f_gain = (!any_modal_open() && S->focus_id == CW_FOC_GAIN);
    uint8_t af_px = __atomic_load_n(&S->af_smooth_px, __ATOMIC_RELAXED);

    if (!S->has_scope) {
        draw_text_clipped(fb, 12, text_center_y(LEFT_HDR_Y, LEFT_HDR_H, CW_FONT_SMALL),
                          80, T(CW_STR_CW_FFT), COL_CYAN, CW_FONT_SMALL);
        /* Wide AF level meter */
        draw_glass_card(fb, 96, LEFT_HDR_Y + 5, 164, 14, 4, COL_WELL_BG, 240u, COL_BORDER, 0);
        int bar_px = ((int)af_px * 158) / 160;
        if (bar_px > 158) bar_px = 158;
        if (bar_px > 0)
            K->gfx.fill_rect(fb, 99u, (uint32_t)(LEFT_HDR_Y + 8), (uint32_t)bar_px, 8u,
                             bar_px < 106 ? COL_GREEN : COL_AMBER);
        int pk_px = ((int)S->af_peak_px * 158) / 160;
        if (pk_px > 158) pk_px = 158;
        if (pk_px >= 2)
            K->gfx.fill_rect(fb, (uint32_t)(98 + pk_px), (uint32_t)(LEFT_HDR_Y + 7), 2u, 10u, COL_WHITE);
        draw_pill_btn(fb, 266, LEFT_HDR_Y, 56, LEFT_HDR_H, 6,
                      gain_label(S->gain_mode), COL_CARD_ALT, 235u, COL_CYAN, COL_CYAN_DEEP,
                      CW_FONT_SMALL, f_gain);
        return;
    }

    int f_view = (!any_modal_open() && S->focus_id == CW_FOC_VIEW);
    int f_span = (!any_modal_open() && S->focus_id == CW_FOC_SPAN);
    int f_snap = (!any_modal_open() && S->focus_id == CW_FOC_SNAP);

    const char *view_lbl = (S->view_mode == CW_VIEW_RF) ? T(CW_STR_VIEW_RF) : T(CW_STR_VIEW_DUAL);
    draw_pill_btn(fb, 10, LEFT_HDR_Y, 48, LEFT_HDR_H, 6, view_lbl,
                  COL_CYAN_DARK, 240u, COL_AMBER, COL_AMBER, CW_FONT_SMALL, f_view);
    draw_pill_btn(fb, 62, LEFT_HDR_Y, 50, LEFT_HDR_H, 6, cw_app_rf_span_label(S->rf_span_idx),
                  COL_CARD_ALT, 240u, COL_CYAN, COL_CYAN_DEEP, CW_FONT_SMALL, f_span);
    draw_pill_btn(fb, 116, LEFT_HDR_Y, 48, LEFT_HDR_H, 6, T(CW_STR_SNAP),
                  S->rf_snap ? COL_GREEN_DARK : COL_CARD_ALT, 240u,
                  S->rf_snap ? COL_GREEN : COL_MUTED,
                  S->rf_snap ? COL_GREEN : COL_BORDER, CW_FONT_SMALL, f_snap);

    /* Compact AF Level Meter (x=168..262) */
    draw_glass_card(fb, 168, LEFT_HDR_Y + 5, 94, 14, 4, COL_WELL_BG, 240u, COL_BORDER, 0);
    int bar_px = ((int)af_px * 88) / 160;
    if (bar_px > 88) bar_px = 88;
    if (bar_px > 0)
        K->gfx.fill_rect(fb, 171u, (uint32_t)(LEFT_HDR_Y + 8), (uint32_t)bar_px, 8u,
                         bar_px < 58 ? COL_GREEN : COL_AMBER);
    int pk_px = ((int)S->af_peak_px * 88) / 160;
    if (pk_px > 88) pk_px = 88;
    if (pk_px >= 2)
        K->gfx.fill_rect(fb, (uint32_t)(170 + pk_px), (uint32_t)(LEFT_HDR_Y + 7), 2u, 10u, COL_WHITE);

    draw_pill_btn(fb, 266, LEFT_HDR_Y, 56, LEFT_HDR_H, 6,
                  gain_label(S->gain_mode), COL_CARD_ALT, 235u, COL_CYAN, COL_CYAN_DEEP,
                  CW_FONT_SMALL, f_gain);
}

/* ============================================================================
 * Strip-Blitted RF Waterfall & Spectrum (Cacheable S->blit_buf -> blit_rect)
 * ============================================================================ */

static void fmt_rf_tick(int32_t delta_hz, char *out, size_t cap)
{
    if (delta_hz == 0) {
        cw_strlcpy(out, "0", cap);
        return;
    }
    char sign = delta_hz > 0 ? '+' : '-';
    int32_t a = delta_hz > 0 ? delta_hz : -delta_hz;
    if (a >= 10000 || a % 1000 == 0)
        cw_snprintf(out, cap, "%c%dk", sign, (int)(a / 1000));
    else
        cw_snprintf(out, cap, "%c%d.%d", sign, (int)(a / 1000), (int)((a % 1000) / 100));
}

static void draw_rf_pane_locked(uint32_t fb, const fsx_v3_radio_state_ex_t *rs,
                                int axis_x, int axis_w, int wf_x, int wf_w,
                                int spec_x, int spec_w, int rail_x, int rail_w)
{
    const uint32_t span_hz = cw_app_rf_span_hz(S->rf_span_idx);
    const uint64_t vfo = rs->active_vfo ? rs->vfo_b_hz : rs->vfo_a_hz;
    const int compact = (axis_w < 42);
    const int mid_row = PLOT_H / 2;

    /* 1. RF Frequency Axis */
    K->gfx.fill_rect(fb, (uint32_t)axis_x, (uint32_t)PLOT_Y, (uint32_t)axis_w, (uint32_t)PLOT_H, COL_WELL_BG);
    for (int i = 0; i < 5; ++i) {
        int row = (i * (PLOT_H - 1)) / 4;
        int ty = PLOT_Y + row;
        K->gfx.fill_rect(fb, (uint32_t)(axis_x + axis_w - 4), (uint32_t)ty, 4u, 1u,
                         i == 2 ? COL_AMBER : COL_MUTED);
        char lbl[12];
        if (i == 2 && !compact) {
            uint32_t khz = (uint32_t)((vfo / 1000ull) % 1000ull);
            cw_snprintf(lbl, sizeof(lbl), ".%03u", (unsigned)khz);
        } else {
            int32_t df = ((2 - i) * (int32_t)span_hz) / 4;
            fmt_rf_tick(df, lbl, sizeof(lbl));
        }
        int ly = ty - 11;
        if (ly < PLOT_Y - 2) ly = PLOT_Y - 2;
        if (ly > PLOT_BOT - 18) ly = PLOT_BOT - 18;
        draw_text_clipped(fb, axis_x + 2, ly, axis_w - 6, lbl,
                          i == 2 ? COL_AMBER : COL_MUTED, CW_FONT_SMALL);
    }

    /* Filter passband overlay bounds on RF waterfall */
    int pb_lo_r = -1, pb_hi_r = -1;
    uint16_t bw = S->filter_hz ? S->filter_hz : 500u;
    if (span_hz <= 50000u) {
        int bw_px = (int)(((uint32_t)bw * (uint32_t)PLOT_H) / span_hz);
        if (bw_px < 3) bw_px = 3;
        if (bw_px > PLOT_H) bw_px = PLOT_H;
        pb_lo_r = mid_row - bw_px / 2;
        if (rs->mode == FSX_V3_MODE_USB || rs->mode == FSX_V3_MODE_DATA_U)
            pb_lo_r = mid_row - bw_px;
        else if (rs->mode == FSX_V3_MODE_LSB || rs->mode == FSX_V3_MODE_DATA_L)
            pb_lo_r = mid_row;
        if (pb_lo_r < 0) pb_lo_r = 0;
        pb_hi_r = pb_lo_r + bw_px - 1;
        if (pb_hi_r >= PLOT_H) pb_hi_r = PLOT_H - 1;
    }

    /* 2. Vertical RF Waterfall via cacheable strip buffer (short state_sem hold, zero font I/O) */
    if (S->blit_buf && S->rf_wf_ring && K->gfx.blit_rect && wf_w > 0 && wf_w <= (int)CW_BLIT_STRIP_W) {
        int lk = cw_app_lock();
        int col_start = (int)((S->rf_wf_head + (uint32_t)(CW_RF_WF_MAX_W - wf_w)) % CW_RF_WF_MAX_W);
        for (int r0 = 0; r0 < PLOT_H; r0 += (int)CW_BLIT_STRIP_H) {
            int sh = PLOT_H - r0;
            if (sh > (int)CW_BLIT_STRIP_H) sh = (int)CW_BLIT_STRIP_H;
            for (int dr = 0; dr < sh; ++dr) {
                int row = r0 + dr;
                int rf_r = (row * ((int)CW_RF_WF_H - 1)) / (PLOT_H - 1);
                int in_pb = (pb_lo_r >= 0 && row >= pb_lo_r && row <= pb_hi_r);
                int is_mid = (row == mid_row);
                uint16_t *dst_row = S->blit_buf + (size_t)dr * (size_t)wf_w;
                for (int col = 0; col < wf_w; ++col) {
                    int rcol = (col_start + col) % (int)CW_RF_WF_MAX_W;
                    uint8_t v = S->rf_wf_ring[(size_t)rcol * CW_RF_WF_H + (size_t)rf_r];
                    uint16_t px = S->wf_lut[v];
                    if (is_mid)
                        px = blend565(px, COL_AMBER, 210u);
                    else if (in_pb)
                        px = blend565(px, COL_CYAN, 52u);
                    dst_row[col] = px;
                }
            }
            K->gfx.blit_rect(fb, S->blit_buf, (uint32_t)wf_x, (uint32_t)(PLOT_Y + r0),
                             (uint32_t)wf_w, (uint32_t)sh, (uint32_t)wf_w);
        }
        cw_app_unlock(lk);
    } else {
        K->gfx.fill_rect(fb, (uint32_t)wf_x, (uint32_t)PLOT_Y, (uint32_t)wf_w, (uint32_t)PLOT_H, COL_WELL_BG);
    }
    draw_hairline_box(fb, wf_x, PLOT_Y, wf_w, PLOT_H, 0, COL_BORDER);

    /* 3. Live Vertical RF Spectrum via cacheable strip buffer */
    if (S->blit_buf && K->gfx.blit_rect && spec_w > 0 && spec_w <= (int)CW_BLIT_STRIP_W) {
        int lk = cw_app_lock();
        int max_bar = spec_w - 3;
        if (max_bar < 4) max_bar = 4;
        int prev_bar = 0;
        const uint16_t fill_col = CW_RGB565(16, 76, 112);
        for (int r0 = 0; r0 < PLOT_H; r0 += (int)CW_BLIT_STRIP_H) {
            int sh = PLOT_H - r0;
            if (sh > (int)CW_BLIT_STRIP_H) sh = (int)CW_BLIT_STRIP_H;
            for (int dr = 0; dr < sh; ++dr) {
                int row = r0 + dr;
                int rf_r = (row * ((int)CW_RF_WF_H - 1)) / (PLOT_H - 1);
                int bar = ((int)S->rf_spec_live[rf_r] * max_bar) / 255;
                if (row == 0) prev_bar = bar;
                int lo_edge = (bar < prev_bar) ? bar : prev_bar;
                int hi_edge = (bar > prev_bar) ? bar : prev_bar;
                uint16_t *dst_row = S->blit_buf + (size_t)dr * (size_t)spec_w;
                for (int col = 0; col < spec_w; ++col) {
                    uint16_t px = COL_WELL_BG;
                    if (col >= 1 && col <= bar)
                        px = fill_col;
                    if (col >= lo_edge + 1 && col <= hi_edge + 1 && col < spec_w - 1)
                        px = COL_CYAN;
                    if (row == mid_row)
                        px = blend565(px, COL_AMBER, 195u);
                    dst_row[col] = px;
                }
                prev_bar = bar;
            }
            K->gfx.blit_rect(fb, S->blit_buf, (uint32_t)spec_x, (uint32_t)(PLOT_Y + r0),
                             (uint32_t)spec_w, (uint32_t)sh, (uint32_t)spec_w);
        }
        cw_app_unlock(lk);
    } else {
        K->gfx.fill_rect(fb, (uint32_t)spec_x, (uint32_t)PLOT_Y, (uint32_t)spec_w, (uint32_t)PLOT_H, COL_WELL_BG);
    }
    draw_hairline_box(fb, spec_x, PLOT_Y, spec_w, PLOT_H, 0, COL_BORDER);

    /* 4. Optional CH Marker Rail (full-width RF view, lock-free snapshot) */
    if (rail_w > 0) {
        K->gfx.fill_rect(fb, (uint32_t)rail_x, (uint32_t)PLOT_Y, (uint32_t)rail_w, (uint32_t)PLOT_H, COL_CARD_IDLE);
        int pitch = S->last_pitch_hz ? (int)S->last_pitch_hz : 700;
        int lower = (rs->mode == FSX_V3_MODE_LSB || rs->mode == FSX_V3_MODE_CW_L || rs->mode == FSX_V3_MODE_DATA_L);
        int is_cw = (rs->mode == FSX_V3_MODE_CW_L || rs->mode == FSX_V3_MODE_CW_U);
        for (int i = 0; i < (int)CW_MAX_SLOTS; ++i) {
            const struct cw_ui_slot *sl = &g_snap_slots[i];
            if (!sl->active || !sl->hz)
                continue;
            int32_t df;
            if (is_cw) {
                int32_t d = (int32_t)sl->hz - pitch;
                df = lower ? -d : d;
            } else {
                df = lower ? -(int32_t)sl->hz : (int32_t)sl->hz;
            }
            if (df < -(int32_t)(span_hz / 2u) || df > (int32_t)(span_hz / 2u))
                continue;
            int row = (PLOT_H - 1) / 2 - (int)(((int64_t)df * (PLOT_H - 1)) / (int64_t)span_hz);
            if (row < 0) row = 0;
            if (row >= PLOT_H) row = PLOT_H - 1;
            int my = PLOT_Y + row - 8;
            if (my < PLOT_Y + 1) my = PLOT_Y + 1;
            if (my > PLOT_BOT - 16) my = PLOT_BOT - 16;
            int is_sel = ((uint8_t)i == S->selected_slot);
            char num[2] = { (char)('1' + i), '\0' };
            draw_pill_btn(fb, rail_x + 1, my, rail_w - 2, 16, 4, num,
                          is_sel ? SLOT_COLORS[i] : COL_CARD_ALT, 245u,
                          is_sel ? COL_SAFE_BLACK : SLOT_COLORS[i], SLOT_COLORS[i],
                          CW_FONT_SMALL, 0);
        }
    }
}

/* ============================================================================
 * Strip-Blitted AF Waterfall, Spectrum & Slot Marker Gutter
 * ============================================================================ */

static void draw_af_pane_locked(uint32_t fb,
                                int axis_x, int axis_w, int wf_x, int wf_w,
                                int spec_x, int spec_w, int gut_x, int gut_w)
{
    const int pitch = S->last_pitch_hz ? (int)S->last_pitch_hz : 700;
    const uint16_t bw = S->filter_hz ? S->filter_hz : 500u;

    /* 1. Optional AF Frequency Axis (AF-only mode) */
    if (axis_w > 0) {
        K->gfx.fill_rect(fb, (uint32_t)axis_x, (uint32_t)PLOT_Y, (uint32_t)axis_w, (uint32_t)PLOT_H, COL_WELL_BG);
        static const char *const tlbl[4] = { "0", "1k", "2k", "3k" };
        for (int i = 0; i < 4; ++i) {
            int ty = hz_to_y_range(i * 1000, 0, 3000, PLOT_Y, PLOT_H);
            K->gfx.fill_rect(fb, (uint32_t)(axis_x + axis_w - 4), (uint32_t)ty, 4u, 1u, COL_MUTED);
            int ly = ty - 11;
            if (ly < PLOT_Y - 2) ly = PLOT_Y - 2;
            if (ly > PLOT_BOT - 18) ly = PLOT_BOT - 18;
            draw_text_clipped(fb, axis_x + 2, ly, axis_w - 6, tlbl[i], COL_MUTED, CW_FONT_SMALL);
        }
    }

    /* Compute passband, pitch, selected slot, and TX tone rows */
    int pb_hi_row = hz_to_y_range(pitch + (int)(bw / 2u), 0, 3000, 0, PLOT_H);
    int pb_lo_row = hz_to_y_range(pitch - (int)(bw / 2u), 0, 3000, 0, PLOT_H);
    int pitch_row = (pitch >= 200 && pitch <= 3000) ? hz_to_y_range(pitch, 0, 3000, 0, PLOT_H) : -1;
    int sel_row   = g_snap_slots[S->selected_slot].active
                  ? hz_to_y_range((int)g_snap_slots[S->selected_slot].hz, 0, 3000, 0, PLOT_H) : -1;
    int tx_row    = hz_to_y_range((int)cw_app_current_tx_hz(), 0, 3000, 0, PLOT_H);
    uint16_t sel_col = SLOT_COLORS[S->selected_slot % CW_MAX_SLOTS];

    /* 2. AF Waterfall blit via cacheable strip buffer (short state_sem hold, zero font I/O) */
    if (S->blit_buf && S->wf_ring && K->gfx.blit_rect && wf_w > 0 && wf_w <= (int)CW_BLIT_STRIP_W) {
        int lk = cw_app_lock();
        int col_start = (int)((S->wf_head + (uint32_t)(CW_AF_WF_MAX_W - wf_w)) % CW_AF_WF_MAX_W);
        for (int r0 = 0; r0 < PLOT_H; r0 += (int)CW_BLIT_STRIP_H) {
            int sh = PLOT_H - r0;
            if (sh > (int)CW_BLIT_STRIP_H) sh = (int)CW_BLIT_STRIP_H;
            for (int dr = 0; dr < sh; ++dr) {
                int row = r0 + dr;
                unsigned b0  = g_af_bin_lo[row];
                unsigned b1  = g_af_bin_hi[row];
                unsigned fr  = g_af_bin_fr_q8[row];
                unsigned inv = 256u - fr;
                int in_pb    = (row >= pb_hi_row && row <= pb_lo_row);
                int in_pitch = (pitch_row >= 0 && row >= pitch_row - 1 && row <= pitch_row + 1);
                int is_sel   = (row == sel_row);
                int is_txr   = (row == tx_row);
                uint16_t *dst_row = S->blit_buf + (size_t)dr * (size_t)wf_w;
                for (int col = 0; col < wf_w; ++col) {
                    const uint8_t *rcol = S->wf_ring +
                        (size_t)((col_start + col) % (int)CW_AF_WF_MAX_W) * CW_WF_BINS;
                    unsigned v = ((unsigned)rcol[b0] * inv + (unsigned)rcol[b1] * fr + 128u) >> 8;
                    uint16_t px = S->wf_lut[v > 255u ? 255u : v];
                    if (in_pb)    px = blend565(px, COL_CYAN, 28u);
                    if (in_pitch) px = blend565(px, COL_CYAN, 88u);
                    if (is_sel)   px = blend565(px, sel_col, 220u);
                    if (is_txr)   px = blend565(px, COL_RED, 220u);
                    dst_row[col] = px;
                }
            }
            K->gfx.blit_rect(fb, S->blit_buf, (uint32_t)wf_x, (uint32_t)(PLOT_Y + r0),
                             (uint32_t)wf_w, (uint32_t)sh, (uint32_t)wf_w);
        }
        cw_app_unlock(lk);
    } else {
        K->gfx.fill_rect(fb, (uint32_t)wf_x, (uint32_t)PLOT_Y, (uint32_t)wf_w, (uint32_t)PLOT_H, COL_WELL_BG);
    }

    /* Compact AF labels inside left edge in DUAL view (lock-free) */
    if (axis_w == 0) {
        static const char *const clbl[3] = { "1k", "2k", "3k" };
        for (int i = 1; i <= 3; ++i) {
            int ty = hz_to_y_range(i * 1000, 0, 3000, PLOT_Y, PLOT_H);
            K->gfx.fill_rect(fb, (uint32_t)wf_x, (uint32_t)ty, 4u, 1u, COL_MUTED);
            int ly = ty - 11;
            if (ly < PLOT_Y) ly = PLOT_Y;
            if (ly > PLOT_BOT - 18) ly = PLOT_BOT - 18;
            draw_text_clipped(fb, wf_x + 4, ly, 24, clbl[i - 1], COL_TEXT_SUB, CW_FONT_SMALL);
        }
    }
    draw_hairline_box(fb, wf_x, PLOT_Y, wf_w, PLOT_H, 0, COL_BORDER);

    /* 3. Live AF Spectrum via cacheable strip buffer */
    if (S->blit_buf && K->gfx.blit_rect && spec_w > 0 && spec_w <= (int)CW_BLIT_STRIP_W) {
        int lk = cw_app_lock();
        int max_bar = spec_w - 3;
        if (max_bar < 4) max_bar = 4;
        int prev_bar = 0;
        const uint16_t fill_col = CW_RGB565(16, 76, 112);
        for (int r0 = 0; r0 < PLOT_H; r0 += (int)CW_BLIT_STRIP_H) {
            int sh = PLOT_H - r0;
            if (sh > (int)CW_BLIT_STRIP_H) sh = (int)CW_BLIT_STRIP_H;
            for (int dr = 0; dr < sh; ++dr) {
                int row = r0 + dr;
                int bar = ((int)S->spec_live[g_af_bin_lo[row]] * max_bar) / 255;
                if (row == 0) prev_bar = bar;
                int lo_edge = (bar < prev_bar) ? bar : prev_bar;
                int hi_edge = (bar > prev_bar) ? bar : prev_bar;
                int is_txr  = (row == tx_row);
                uint16_t *dst_row = S->blit_buf + (size_t)dr * (size_t)spec_w;
                for (int col = 0; col < spec_w; ++col) {
                    uint16_t px = COL_WELL_BG;
                    if (col >= 1 && col <= bar)
                        px = fill_col;
                    if (col >= lo_edge + 1 && col <= hi_edge + 1 && col < spec_w - 1)
                        px = COL_CYAN;
                    if (is_txr)
                        px = blend565(px, COL_RED, 210u);
                    dst_row[col] = px;
                }
                prev_bar = bar;
            }
            K->gfx.blit_rect(fb, S->blit_buf, (uint32_t)spec_x, (uint32_t)(PLOT_Y + r0),
                             (uint32_t)spec_w, (uint32_t)sh, (uint32_t)spec_w);
        }
        cw_app_unlock(lk);
    } else {
        K->gfx.fill_rect(fb, (uint32_t)spec_x, (uint32_t)PLOT_Y, (uint32_t)spec_w, (uint32_t)PLOT_H, COL_WELL_BG);
    }
    draw_hairline_box(fb, spec_x, PLOT_Y, spec_w, PLOT_H, 0, COL_BORDER);

    /* 4. AF Channel Marker Gutter (lock-free snapshot) */
    K->gfx.fill_rect(fb, (uint32_t)gut_x, (uint32_t)PLOT_Y, (uint32_t)gut_w, (uint32_t)PLOT_H, COL_CARD_IDLE);
    int badge_w = gut_w >= 30 ? 22 : (gut_w - 6);
    int badge_x = gut_x + gut_w - badge_w - 1;
    for (int i = 0; i < (int)CW_MAX_SLOTS; ++i) {
        const struct cw_ui_slot *sl = &g_snap_slots[i];
        if (!sl->active)
            continue;
        int sy = hz_to_y_range((int)sl->hz, 0, 3000, PLOT_Y, PLOT_H);
        int my = sy - 8;
        if (my < PLOT_Y + 1) my = PLOT_Y + 1;
        if (my > PLOT_BOT - 16) my = PLOT_BOT - 16;
        int is_sel = ((uint8_t)i == S->selected_slot);
        /* Crisp pointer connector from spectrum edge to badge */
        if (badge_x > gut_x)
            K->gfx.fill_rect(fb, (uint32_t)gut_x, (uint32_t)sy, (uint32_t)(badge_x - gut_x), 2u, SLOT_COLORS[i]);
        char num[2] = { (char)('1' + i), '\0' };
        draw_pill_btn(fb, badge_x, my, badge_w, 16, 4, num,
                      is_sel ? SLOT_COLORS[i] : COL_CARD_ALT, 245u,
                      is_sel ? COL_SAFE_BLACK : SLOT_COLORS[i], SLOT_COLORS[i],
                      CW_FONT_SMALL, 0);
    }
}

/* ============================================================================
 * Right Panel: 4 Decoder Channel Cards + TX Composer Card
 * ============================================================================ */

static void draw_channel_cards_locked(uint32_t fb)
{
    int any = 0;
    for (int i = 0; i < (int)CW_MAX_SLOTS; ++i) {
        if (g_snap_slots[i].active) {
            any = 1;
            break;
        }
    }

    if (!any && (S->focus_id < CW_FOC_CH1 || S->focus_id > CW_FOC_CH4)) {
        /* Sleek V3 glass onboarding card when waiting for CW signals */
        draw_glass_card(fb, CARD_X, CARD_Y0, CARD_W, 297, 12, COL_CARD_BG, 232u, COL_CYAN_DEEP, 0);
        K->gfx.fill_rect(fb, (uint32_t)(CARD_X + 18), (uint32_t)(CARD_Y0 + 14), 4u, 26u, COL_CYAN);
        draw_text_clipped(fb, CARD_X + 30, CARD_Y0 + 15, CARD_W - 110,
                          T(CW_STR_WELCOME_TITLE), COL_AMBER, CW_FONT_MEDIUM);

        /* Subtle Morse motif "-.-." top-right of welcome card */
        K->gfx.fill_rrect_aa(fb, CARD_X + CARD_W - 86, CARD_Y0 + 22, 18, 6, 3, COL_AMBER, 220u);
        K->gfx.fill_circle_aa(fb, (CARD_X + CARD_W - 60) * 256, (CARD_Y0 + 25) * 256, 3 * 256, COL_CYAN, 220u);
        K->gfx.fill_rrect_aa(fb, CARD_X + CARD_W - 50, CARD_Y0 + 22, 18, 6, 3, COL_AMBER, 220u);
        K->gfx.fill_circle_aa(fb, (CARD_X + CARD_W - 24) * 256, (CARD_Y0 + 25) * 256, 3 * 256, COL_GREEN, 220u);

        K->gfx.fill_rect(fb, (uint32_t)(CARD_X + 18), (uint32_t)(CARD_Y0 + 50),
                         (uint32_t)(CARD_W - 36), 1u, COL_BORDER);

        draw_text_clipped(fb, CARD_X + 24, CARD_Y0 + 68,  CARD_W - 44, T(CW_STR_WELCOME_L1), COL_WHITE, CW_FONT_SMALL);
        draw_text_clipped(fb, CARD_X + 24, CARD_Y0 + 102, CARD_W - 44, T(CW_STR_WELCOME_L2), COL_CYAN,  CW_FONT_SMALL);
        draw_text_clipped(fb, CARD_X + 24, CARD_Y0 + 136, CARD_W - 44, T(CW_STR_WELCOME_L3), COL_TEXT_SUB, CW_FONT_SMALL);
        draw_text_clipped(fb, CARD_X + 24, CARD_Y0 + 170, CARD_W - 44, T(CW_STR_WELCOME_L4), COL_MUTED, CW_FONT_SMALL);

        /* Compact 4-channel idle status dots strip at bottom of welcome card */
        for (int i = 0; i < (int)CW_MAX_SLOTS; ++i) {
            int px = CARD_X + 24 + i * 108;
            char ch_lbl[12];
            cw_snprintf(ch_lbl, sizeof(ch_lbl), "CH%d %s", i + 1, T(CW_STR_CH_IDLE));
            draw_glass_card(fb, px, CARD_Y0 + 246, 98, 28, 7, COL_WELL_BG, 220u, COL_BORDER, 0);
            if (K->gfx.fill_circle_aa)
                K->gfx.fill_circle_aa(fb, (px + 11) * 256, (CARD_Y0 + 260) * 256, 3 * 256, SLOT_COLORS[i], 130u);
            draw_text_clipped(fb, px + 20, text_center_y(CARD_Y0 + 246, 28, CW_FONT_SMALL),
                              74, ch_lbl, COL_MUTED, CW_FONT_SMALL);
        }
        return;
    }

    for (int i = 0; i < (int)CW_MAX_SLOTS; ++i) {
        const struct cw_ui_slot *sl = &g_snap_slots[i];
        int cy = CARD_Y0 + i * CARD_STEP;
        int is_sel = ((uint8_t)i == S->selected_slot);
        int is_foc = (!any_modal_open() && S->focus_id == (uint8_t)(CW_FOC_CH1 + i));
        uint16_t accent = SLOT_COLORS[i];

        if (!sl->active) {
            draw_glass_card(fb, CARD_X, cy, CARD_W, CARD_H, 10, COL_CARD_IDLE, 215u,
                            is_sel ? accent : COL_BORDER, is_foc);
            char pfx[6];
            cw_snprintf(pfx, sizeof(pfx), "CH%d", i + 1);
            draw_pill_btn(fb, CARD_X + 14, cy + 25, 42, 22, 6, pfx,
                          COL_WELL_BG, 220u, is_sel ? accent : COL_MUTED,
                          is_sel ? accent : COL_BORDER, CW_FONT_SMALL, 0);
            draw_text_clipped(fb, CARD_X + 66, text_center_y(cy, CARD_H, CW_FONT_SMALL),
                              180, T(CW_STR_CH_IDLE), is_foc ? COL_FOCUS : COL_MUTED, CW_FONT_SMALL);
            continue;
        }

        draw_glass_card(fb, CARD_X, cy, CARD_W, CARD_H, 10,
                        is_sel ? COL_CARD_SEL : COL_CARD_BG, 238u,
                        is_sel ? accent : COL_BORDER_HI, is_foc);

        /* Left colored accent bar */
        K->gfx.fill_rrect_aa(fb, CARD_X + 4, cy + 8, 4, CARD_H - 16, 2, accent, 255u);

        /* Live keying AA indicator LED */
        uint8_t glow = sl->live_key ? 255u : (g_snap_glow[i] > 55u ? g_snap_glow[i] : 55u);
        if (K->gfx.fill_circle_aa) {
            if (sl->live_key)
                K->gfx.fill_circle_aa(fb, (CARD_X + 20) * 256, (cy + 14) * 256, 6 * 256, accent, 90u);
            K->gfx.fill_circle_aa(fb, (CARD_X + 20) * 256, (cy + 14) * 256, 4 * 256, accent, glow);
        }

        /* CH badge + Hz / WPM readout */
        char pfx[6];
        cw_snprintf(pfx, sizeof(pfx), "CH%d", i + 1);
        draw_pill_btn(fb, CARD_X + 30, cy + 5, 38, 18, 5, pfx,
                      is_sel ? accent : COL_WELL_BG, 240u,
                      is_sel ? COL_SAFE_BLACK : accent, accent, CW_FONT_SMALL, 0);

        char hdr[32];
        cw_snprintf(hdr, sizeof(hdr), "%u Hz  %u WPM", (unsigned)sl->hz, (unsigned)sl->wpm);
        draw_text_clipped(fb, CARD_X + 76, cy + 3, 210, hdr,
                          is_sel ? COL_AMBER : COL_WHITE, CW_FONT_SMALL);

        /* Timestamp (if RTC available) */
        if (sl->has_rtc) {
            char tstr[10];
            cw_snprintf(tstr, sizeof(tstr), "%02u:%02u", (unsigned)sl->rtc_h, (unsigned)sl->rtc_m);
            draw_text_clipped(fb, CARD_X + CARD_W - 122, cy + 3, 48, tstr, COL_MUTED, CW_FONT_SMALL);
        }

        /* Sleek rounded SNR bar (right-aligned) */
        int snr_x = CARD_X + CARD_W - 68;
        K->gfx.fill_rrect_aa(fb, snr_x, cy + 10, 58, 7, 3, COL_WELL_BG, 240u);
        int snr_w = ((int)g_snap_snr[i] * 56) / 54;
        if (snr_w > 56) snr_w = 56;
        if (snr_w > 2)
            K->gfx.fill_rrect_aa(fb, snr_x + 1, cy + 11, snr_w, 5, 2, accent, 240u);

        /* Line 1: Decoded history / scrolling marquee */
        unsigned hlen = sl->split_pos;
        unsigned st = sl->scroll_off;
        if (st + CW_HIST_COLS > hlen)
            st = (hlen > CW_HIST_COLS) ? (hlen - CW_HIST_COLS) : 0u;
        unsigned n1 = hlen - st;
        if (n1 > CW_HIST_COLS) n1 = CW_HIST_COLS;
        if (n1 > 0u) {
            char l1[CW_HIST_COLS + 1];
            cw_memcpy(l1, sl->text + st, n1);
            l1[n1] = '\0';
            draw_text_clipped(fb, CARD_X + 16, cy + 24, CARD_W - 28, l1, COL_TEXT_SUB, CW_FONT_SMALL);
        }

        /* Line 2: Live incoming CW stream */
        K->gfx.draw_text_aa(fb, CARD_X + 16, cy + 43, ">",
                            sl->live_key ? COL_GREEN : accent, CW_FONT_MEDIUM);
        unsigned n2 = (sl->text_len > sl->split_pos) ? (unsigned)(sl->text_len - sl->split_pos) : 0u;
        if (n2 > CW_LIVE_COLS) n2 = CW_LIVE_COLS;
        if (n2 > 0u) {
            char l2[CW_LIVE_COLS + 1];
            cw_memcpy(l2, sl->text + sl->split_pos, n2);
            l2[n2] = '\0';
            draw_ascii_tail(fb, CARD_X + 32, cy + 43, CARD_W - 44, l2, COL_WHITE, CW_FONT_MEDIUM);
        }
    }
}

static void draw_tx_card(uint32_t fb, uint8_t tx_st)
{
    int is_tx = (tx_st != CW_TX_IDLE);
    draw_glass_card(fb, CARD_X, TX_CARD_Y, CARD_W, TX_CARD_H, 10,
                    is_tx ? COL_CARD_TX : COL_CARD_BG, 238u,
                    is_tx ? COL_RED : COL_BORDER_HI, 0);

    /* TX label badge */
    draw_pill_btn(fb, 338, TX_CARD_Y + 5, 40, 24, 6,
                  is_tx ? T(CW_STR_TX_BANG) : T(CW_STR_TX),
                  is_tx ? COL_RED_BTN : COL_RED_DARK, 240u,
                  is_tx ? COL_WHITE : COL_RED, COL_RED, CW_FONT_SMALL, 0);

    char wl[16], hl[24];
    cw_snprintf(wl, sizeof(wl), "%uWPM", (unsigned)cw_app_current_tx_wpm());
    if (S->cfg.tx_follow_ch)
        cw_snprintf(hl, sizeof(hl), "%uHz %s", (unsigned)cw_app_current_tx_hz(), T(CW_STR_FOLLOW));
    else
        cw_snprintf(hl, sizeof(hl), "%uHz", (unsigned)cw_app_current_tx_hz());

    int f_wpm  = (!any_modal_open() && S->focus_id == CW_FOC_TX_WPM);
    int f_tone = (!any_modal_open() && S->focus_id == CW_FOC_TX_TONE);
    int f_box  = (!any_modal_open() && S->focus_id == CW_FOC_TX_BOX);

    draw_pill_btn(fb, 382, TX_CARD_Y + 4, 66, 26, 7, wl,
                  COL_CARD_ALT, 240u, COL_CYAN, COL_CYAN_DEEP, CW_FONT_SMALL, f_wpm);
    uint16_t tone_fg = S->cfg.tx_follow_ch ? COL_AMBER : COL_GREEN;
    draw_pill_btn(fb, 452, TX_CARD_Y + 4, 102, 26, 7, hl,
                  COL_CARD_ALT, 240u, tone_fg, tone_fg, CW_FONT_SMALL, f_tone);

    static const struct { int16_t x, w; const char *lbl; } MP[3] = {
        {560, 72, "CQ"}, {636, 72, "599"}, {712, 74, "73"}
    };
    for (int i = 0; i < 3; ++i) {
        int fm = (!any_modal_open() && S->focus_id == (uint8_t)(CW_FOC_TX_CQ + i));
        draw_pill_btn(fb, MP[i].x, TX_CARD_Y + 4, MP[i].w, 26, 7, MP[i].lbl,
                      COL_CARD_ALT, 240u, COL_WHITE, COL_BORDER_HI, CW_FONT_SMALL, fm);
    }

    /* Recessed TX input / progress well */
    draw_glass_card(fb, TX_BOX_X, TX_BOX_Y, TX_BOX_W, TX_BOX_H, 8,
                    COL_WELL_BG, 245u, is_tx ? COL_RED : COL_BORDER, f_box);

    if (!is_tx) {
        size_t len = cw_strlen(S->cfg.tx_text);
        if (len == 0u) {
            draw_text_clipped(fb, TX_BOX_X + 12, text_center_y(TX_BOX_Y, TX_BOX_H, CW_FONT_SMALL),
                              TX_BOX_W - 24, T(CW_STR_TAP_TO_ENTER), COL_MUTED, CW_FONT_SMALL);
        } else {
            draw_ascii_tail(fb, TX_BOX_X + 12, text_center_y(TX_BOX_Y, TX_BOX_H, CW_FONT_MEDIUM),
                            TX_BOX_W - 24, S->cfg.tx_text, COL_WHITE, CW_FONT_MEDIUM);
        }
    } else {
        uint8_t cidx = S->tx_char_idx;
        const char *start = S->tx_send_buf + (cidx > 16u ? cidx - 10u : 0u);
        draw_text_clipped(fb, TX_BOX_X + 12, TX_BOX_Y + 4, TX_BOX_W - 24,
                          start, COL_AMBER, CW_FONT_MEDIUM);
        uint32_t d16 = (S->tx_done_samples > S->tx_total_samples ? S->tx_total_samples : S->tx_done_samples) >> 4;
        uint32_t t16 = (S->tx_total_samples >> 4) | 1u;
        int fw = (int)((d16 * (uint32_t)(TX_BOX_W - 16)) / t16);
        if (fw > TX_BOX_W - 16) fw = TX_BOX_W - 16;
        K->gfx.fill_rrect_aa(fb, TX_BOX_X + 8, TX_BOX_Y + TX_BOX_H - 7, TX_BOX_W - 16, 4, 2, COL_CARD_ALT, 240u);
        if (fw > 2)
            K->gfx.fill_rrect_aa(fb, TX_BOX_X + 8, TX_BOX_Y + TX_BOX_H - 7, fw, 4, 2, COL_RED, 255u);
    }
}

/* ============================================================================
 * Bottom SoftBar Dock (6 Finger-Friendly V3 Glass Buttons)
 * ============================================================================ */

static void draw_softbar(uint32_t fb, uint8_t tx_st, uint8_t hold)
{
    draw_glass_card(fb, DOCK_X, DOCK_Y, DOCK_W, DOCK_H, 12, COL_DOCK_TINT, 255u, COL_BORDER_HI, 0);

    int is_tx = (tx_st != CW_TX_IDLE);
    int has_sel = g_snap_slots[S->selected_slot].active ? 1 : 0;

    const char *labels[6] = {
        T(CW_STR_SK_BACK),
        T(CW_STR_SK_QSY),
        hold ? T(CW_STR_SK_RESUME) : T(CW_STR_SK_HOLD),
        T(CW_STR_SK_CLEAR),
        is_tx ? T(CW_STR_SK_STOP_TX) : T(CW_STR_SK_SEND),
        T(CW_STR_SK_SAVE)
    };
    uint16_t bgs[6] = {
        COL_CARD_ALT,
        has_sel ? COL_CYAN_DARK : COL_CARD_ALT,
        hold ? COL_AMBER : COL_CARD_ALT,
        COL_CARD_ALT,
        is_tx ? COL_RED_BTN : COL_TEAL_BTN,
        COL_CARD_ALT
    };
    uint16_t fgs[6] = {
        COL_WHITE,
        has_sel ? COL_CYAN : COL_TEXT_SUB,
        hold ? COL_SAFE_BLACK : COL_WHITE,
        COL_WHITE,
        COL_WHITE,
        COL_WHITE
    };
    uint16_t bds[6] = {
        COL_BORDER_HI,
        has_sel ? COL_CYAN_DEEP : COL_BORDER_HI,
        hold ? COL_AMBER : COL_BORDER_HI,
        COL_BORDER_HI,
        is_tx ? COL_RED : COL_CYAN,
        COL_BORDER_HI
    };

    for (int i = 0; i < 6; ++i) {
        int bx = DOCK_BTN_X0 + i * DOCK_BTN_STEP;
        int foc = (!any_modal_open() && S->focus_id == (uint8_t)(CW_FOC_SK_BACK + i));
        draw_pill_btn(fb, bx, DOCK_BTN_Y, DOCK_BTN_W, DOCK_BTN_H, 9,
                      labels[i], bgs[i], 242u, fgs[i], bds[i], CW_FONT_MEDIUM, foc);
    }
}

/* ============================================================================
 * Soft Keyboard Modal (Touch + SUB/AUX Encoder + Bilingual)
 * ============================================================================ */

static const char *const KB_ROWS[4] = {
    "1234567890",
    "QWERTYUIOP",
    "ASDFGHJKL/",
    "ZXCVBNM?.,"
};
static const char *const KB_MACROS[7] = { "CQ", "DE", "599", "TU", "BK", "AR", "73" };

static void draw_modal_backdrop(uint32_t fb)
{
    K->gfx.fill_rect(fb, 0u, (uint32_t)TOPBAR_H, (uint32_t)SCREEN_W,
                     (uint32_t)(SCREEN_H - TOPBAR_H), COL_BG_TOP);
}

static void draw_keyboard_modal(uint32_t fb)
{
    draw_modal_backdrop(fb);
    draw_glass_card(fb, KB_X, KB_Y, KB_W, KB_H, 14, COL_MODAL_TINT, 255u, COL_CYAN, 0);

    /* Title + live character counter */
    draw_text_clipped(fb, KB_X + 18, KB_Y + 10, 560, T(CW_STR_KB_TITLE), COL_CYAN, CW_FONT_MEDIUM);
    size_t len = cw_strlen(S->kb_buf);
    char cnt_lbl[16];
    cw_snprintf(cnt_lbl, sizeof(cnt_lbl), "%u/%u", (unsigned)len, (unsigned)CW_TX_MAX_CHARS);
    draw_pill_btn(fb, KB_X + KB_W - 76, KB_Y + 9, 58, 22, 6, cnt_lbl,
                  COL_WELL_BG, 235u, len >= CW_TX_MAX_CHARS ? COL_AMBER : COL_TEXT_SUB,
                  COL_BORDER, CW_FONT_SMALL, 0);

    /* Recessed input well */
    draw_glass_card(fb, KB_X + 16, KB_Y + 38, KB_W - 32, 38, 8, COL_WELL_BG, 248u, COL_BORDER_HI, 0);
    const char *tail = S->kb_buf + (len > KB_VISIBLE_COLS ? len - KB_VISIBLE_COLS : 0u);
    char disp[KB_VISIBLE_COLS + 3];
    cw_snprintf(disp, sizeof(disp), "%s_", tail);
    draw_ascii_tail(fb, KB_X + 26, text_center_y(KB_Y + 38, 38, CW_FONT_MEDIUM),
                    KB_W - 52, disp, COL_AMBER, CW_FONT_MEDIUM);

    /* 4 x 10 character grid */
    for (int r = 0; r < 4; ++r) {
        int ky = KB_Y + 84 + r * 43;
        for (int c = 0; c < 10; ++c) {
            int idx = r * 10 + c;
            char ch_s[2] = { KB_ROWS[r][c], '\0' };
            int kx = KB_X + 16 + c * 73;
            draw_pill_btn(fb, kx, ky, 67, 37, 7, ch_s,
                          COL_CARD_ALT, 242u, COL_WHITE, COL_BORDER_HI, CW_FONT_MEDIUM,
                          S->kb_focus_idx == (uint8_t)idx);
        }
    }

    /* 7 CW macro tokens */
    int my = KB_Y + 260;
    for (int i = 0; i < 7; ++i) {
        int mx = KB_X + 16 + i * 104;
        draw_pill_btn(fb, mx, my, 98, 36, 8, KB_MACROS[i],
                      COL_CYAN_DARK, 242u, COL_CYAN, COL_CYAN_DEEP, CW_FONT_SMALL,
                      S->kb_focus_idx == (uint8_t)(40 + i));
    }

    /* 6 Action buttons */
    int ay = KB_Y + 306;
    draw_pill_btn(fb, KB_X + 16,  ay, 114, 42, 9, T(CW_STR_KB_SPACE),  COL_CARD_ALT,   242u, COL_WHITE, COL_BORDER_HI, CW_FONT_MEDIUM, S->kb_focus_idx == 47u);
    draw_pill_btn(fb, KB_X + 138, ay, 114, 42, 9, T(CW_STR_KB_BKSP),   COL_CARD_ALT,   242u, COL_AMBER, COL_AMBER_DARK, CW_FONT_MEDIUM, S->kb_focus_idx == 48u);
    draw_pill_btn(fb, KB_X + 260, ay, 114, 42, 9, T(CW_STR_KB_CLEAR),  COL_CARD_ALT,   242u, COL_RED,   COL_RED_DARK,  CW_FONT_MEDIUM, S->kb_focus_idx == 49u);
    draw_pill_btn(fb, KB_X + 382, ay, 114, 42, 9, T(CW_STR_KB_CANCEL), COL_RED_BTN,    242u, COL_WHITE, COL_RED,       CW_FONT_MEDIUM, S->kb_focus_idx == 50u);
    draw_pill_btn(fb, KB_X + 504, ay, 114, 42, 9, T(CW_STR_KB_OK),     COL_GREEN_DARK, 245u, COL_WHITE, COL_GREEN,     CW_FONT_MEDIUM, S->kb_focus_idx == 51u);
    draw_pill_btn(fb, KB_X + 626, ay, 114, 42, 9, T(CW_STR_KB_SEND),   COL_TEAL_BTN,   245u, COL_WHITE, COL_CYAN,      CW_FONT_MEDIUM, S->kb_focus_idx == 52u);
}

/* ============================================================================
 * Radio Quick Control Modal (CW_POPUP_RADIO)
 * ============================================================================ */

static const uint8_t POP_MODES[6] = {
    FSX_V3_MODE_CW_U, FSX_V3_MODE_CW_L, FSX_V3_MODE_USB,
    FSX_V3_MODE_LSB, FSX_V3_MODE_DATA_U, FSX_V3_MODE_DATA_L
};
static const char *const POP_MODE_LBL[6] = {
    "CW-U", "CW-L", "USB", "LSB", "DATA-U", "DATA-L"
};
static const uint16_t POP_BW_HZ[5] = { 300u, 500u, 1800u, 2400u, 3000u };
static const char *const POP_BW_LBL[5] = { "300Hz", "500Hz", "1.8k", "2.4k", "3.0k" };

static void draw_radio_popup(uint32_t fb, const fsx_v3_radio_state_ex_t *rs)
{
    draw_modal_backdrop(fb);
    draw_glass_card(fb, POP_R_X, POP_R_Y, POP_R_W, POP_R_H, 14, COL_MODAL_TINT, 255u, COL_CYAN, 0);

    draw_text_clipped(fb, POP_R_X + 20, POP_R_Y + 12, POP_R_W - 40,
                      T(CW_STR_POP_RADIO_TITLE), COL_CYAN, CW_FONT_MEDIUM);

    /* Mode row */
    draw_text_clipped(fb, POP_R_X + 20, POP_R_Y + 42, 240, T(CW_STR_POP_MODE), COL_MUTED, CW_FONT_SMALL);
    for (int i = 0; i < 6; ++i) {
        int cur = (rs->mode == POP_MODES[i]);
        draw_pill_btn(fb, POP_R_X + 20 + i * 102, POP_R_Y + 64, 96, 42, 8, POP_MODE_LBL[i],
                      cur ? COL_TEAL_BTN : COL_CARD_ALT, 242u,
                      COL_WHITE, cur ? COL_CYAN : COL_BORDER_HI, CW_FONT_SMALL,
                      S->popup_focus == (uint8_t)i);
    }

    /* TX Power row */
    draw_text_clipped(fb, POP_R_X + 20, POP_R_Y + 116, 240, T(CW_STR_POP_TX_POWER), COL_MUTED, CW_FONT_SMALL);
    draw_pill_btn(fb, POP_R_X + 20, POP_R_Y + 138, 126, 42, 8, T(CW_STR_POP_PWR_DEC),
                  COL_CARD_ALT, 242u, COL_WHITE, COL_BORDER_HI, CW_FONT_MEDIUM, S->popup_focus == 6u);

    char pbuf[24];
    if (rs->tx_power_deciwatts) {
        unsigned dw = rs->tx_power_deciwatts;
        if (dw % 10u != 0u)
            cw_snprintf(pbuf, sizeof(pbuf), "%u.%uW%s", dw / 10u, dw % 10u, rs->spa_present ? " (SPA)" : "");
        else
            cw_snprintf(pbuf, sizeof(pbuf), "%uW%s", dw / 10u, rs->spa_present ? " (SPA)" : "");
    } else {
        cw_strlcpy(pbuf, "-- W", sizeof(pbuf));
    }
    draw_glass_card(fb, POP_R_X + 156, POP_R_Y + 138, 336, 42, 8, COL_WELL_BG, 242u, COL_BORDER_HI, 0);
    draw_centered_text(fb, POP_R_X + 160, POP_R_Y + 138, 328, 42, pbuf, COL_AMBER, CW_FONT_MEDIUM);

    draw_pill_btn(fb, POP_R_X + 502, POP_R_Y + 138, 126, 42, 8, T(CW_STR_POP_PWR_INC),
                  COL_CARD_ALT, 242u, COL_WHITE, COL_BORDER_HI, CW_FONT_MEDIUM, S->popup_focus == 7u);

    /* IF Filter Width row */
    draw_text_clipped(fb, POP_R_X + 20, POP_R_Y + 190, 260, T(CW_STR_POP_IF_WIDTH), COL_MUTED, CW_FONT_SMALL);
    uint16_t cur_bw = S->filter_hz ? S->filter_hz : rs->filter_hz;
    for (int i = 0; i < 5; ++i) {
        int cur = (cur_bw + 100u >= POP_BW_HZ[i] && cur_bw <= POP_BW_HZ[i] + 100u);
        draw_pill_btn(fb, POP_R_X + 20 + i * 123, POP_R_Y + 214, 116, 40, 8, POP_BW_LBL[i],
                      cur ? COL_GREEN_DARK : COL_CARD_ALT, 242u,
                      cur ? COL_WHITE : COL_TEXT_SUB, cur ? COL_GREEN : COL_BORDER_HI,
                      CW_FONT_SMALL, S->popup_focus == (uint8_t)(8 + i));
    }

    /* Close button */
    draw_pill_btn(fb, POP_R_X + 234, POP_R_Y + 286, 180, 40, 9, T(CW_STR_POP_CLOSE),
                  COL_CARD_ALT, 242u, COL_WHITE, COL_BORDER_HI, CW_FONT_MEDIUM, S->popup_focus == 13u);
}

/* ============================================================================
 * UTC Clock & Sync Modal (CW_POPUP_CLOCK)
 * ============================================================================ */

static void draw_clock_popup(uint32_t fb)
{
    draw_modal_backdrop(fb);
    draw_glass_card(fb, POP_C_X, POP_C_Y, POP_C_W, POP_C_H, 14, COL_MODAL_TINT, 255u, COL_CYAN, 0);

    draw_text_clipped(fb, POP_C_X + 22, POP_C_Y + 14, POP_C_W - 44,
                      T(CW_STR_POP_CLOCK_TITLE), COL_CYAN, CW_FONT_MEDIUM);

    uint8_t hh = 0u, mm = 0u, ss = 0u;
    int has_utc = cw_app_get_utc_hms(&hh, &mm, &ss);
    fsx_v3_time_sync_t ts;
    cw_memset(&ts, 0, sizeof(ts));
    if (K->utc.get_utc_sync)
        (void)K->utc.get_utc_sync(&ts);
    const char *src_lbl = (ts.source == 1u) ? T(CW_STR_CLK_SRC_GPS)
                        : (ts.source == 2u ? T(CW_STR_CLK_SRC_SYNC) : T(CW_STR_CLK_SRC_RTC));

    char tline[48];
    if (has_utc)
        cw_snprintf(tline, sizeof(tline), "%02u:%02u:%02u Z   [%s: %s]",
                    (unsigned)hh, (unsigned)mm, (unsigned)ss, T(CW_STR_CLK_SOURCE_LBL), src_lbl);
    else
        cw_snprintf(tline, sizeof(tline), "--:--:-- Z   [%s: %s]",
                    T(CW_STR_CLK_SOURCE_LBL), src_lbl);

    draw_glass_card(fb, POP_C_X + 22, POP_C_Y + 52, POP_C_W - 44, 56, 10, COL_WELL_BG, 245u, COL_BORDER_HI, 0);
    draw_centered_text(fb, POP_C_X + 26, POP_C_Y + 52, POP_C_W - 52, 56, tline, COL_AMBER, CW_FONT_MEDIUM);

    draw_text_clipped(fb, POP_C_X + 22, POP_C_Y + 124, 380, T(CW_STR_POP_FINE_SYNC), COL_MUTED, CW_FONT_SMALL);
    draw_pill_btn(fb, POP_C_X + 22,  POP_C_Y + 150, 258, 44, 9, "-100 ms",
                  COL_CARD_ALT, 242u, COL_WHITE, COL_BORDER_HI, CW_FONT_MEDIUM, S->popup_focus == 0u);
    draw_pill_btn(fb, POP_C_X + 300, POP_C_Y + 150, 258, 44, 9, "+100 ms",
                  COL_CARD_ALT, 242u, COL_WHITE, COL_BORDER_HI, CW_FONT_MEDIUM, S->popup_focus == 1u);

    draw_pill_btn(fb, POP_C_X + 200, POP_C_Y + 224, 180, 42, 9, T(CW_STR_POP_CLOSE),
                  COL_CARD_ALT, 242u, COL_WHITE, COL_BORDER_HI, CW_FONT_MEDIUM, S->popup_focus == 2u);
}

/* ============================================================================
 * CW Skimmer Settings Modal (CW_POPUP_SETTINGS, 10 Items in 2x5 Grid + Close)
 * ============================================================================ */

static void format_settings_item(uint8_t idx, const char **out_label,
                                 char *val_buf, size_t val_cap,
                                 uint16_t *out_val_col)
{
    *out_val_col = COL_CYAN;
    val_buf[0] = '\0';
    switch (idx) {
    case CW_SET_VIEW:
        *out_label = T(CW_STR_SET_VIEW);
        cw_strlcpy(val_buf, S->has_scope
                   ? (S->view_mode == CW_VIEW_RF ? T(CW_STR_VIEW_RF) : T(CW_STR_VIEW_DUAL))
                   : T(CW_STR_CW_FFT), val_cap);
        *out_val_col = S->has_scope ? COL_AMBER : COL_MUTED;
        break;
    case CW_SET_SPAN:
        *out_label = T(CW_STR_SET_SPAN);
        cw_snprintf(val_buf, val_cap, "%sHz", cw_app_rf_span_label(S->rf_span_idx));
        *out_val_col = S->has_scope ? COL_CYAN : COL_MUTED;
        break;
    case CW_SET_SNAP:
        *out_label = T(CW_STR_SET_SNAP);
        cw_strlcpy(val_buf, S->rf_snap ? T(CW_STR_ON) : T(CW_STR_OFF), val_cap);
        *out_val_col = S->rf_snap ? COL_GREEN : COL_MUTED;
        break;
    case CW_SET_GAIN:
        *out_label = T(CW_STR_SET_GAIN);
        cw_strlcpy(val_buf, gain_label(S->gain_mode), val_cap);
        *out_val_col = COL_CYAN;
        break;
    case CW_SET_FILTER:
        *out_label = T(CW_STR_SET_FILTER);
        cw_snprintf(val_buf, val_cap, "%u Hz", (unsigned)(S->filter_hz ? S->filter_hz : 500u));
        *out_val_col = COL_GREEN;
        break;
    case CW_SET_APF:
        *out_label = T(CW_STR_SET_APF);
        cw_strlcpy(val_buf, S->apf_on ? T(CW_STR_ON) : T(CW_STR_OFF), val_cap);
        *out_val_col = S->apf_on ? COL_GREEN : COL_MUTED;
        break;
    case CW_SET_TX_WPM:
        *out_label = T(CW_STR_SET_TX_WPM);
        cw_snprintf(val_buf, val_cap, "%u WPM", (unsigned)cw_app_current_tx_wpm());
        *out_val_col = COL_AMBER;
        break;
    case CW_SET_TX_FOLLOW:
        *out_label = T(CW_STR_SET_TX_FOLLOW);
        cw_strlcpy(val_buf, S->cfg.tx_follow_ch ? T(CW_STR_FOLLOW) : T(CW_STR_FIXED), val_cap);
        *out_val_col = S->cfg.tx_follow_ch ? COL_AMBER : COL_GREEN;
        break;
    case CW_SET_TX_TONE:
        *out_label = T(CW_STR_SET_TX_TONE);
        cw_snprintf(val_buf, val_cap, "%u Hz", (unsigned)cw_app_current_tx_hz());
        *out_val_col = S->cfg.tx_follow_ch ? COL_MUTED : COL_GREEN;
        break;
    case CW_SET_SCREENSHOT:
        *out_label = T(CW_STR_SET_SCREENSHOT);
        cw_strlcpy(val_buf, T(CW_STR_SET_SCREENSHOT_ACT), val_cap);
        *out_val_col = COL_CYAN;
        break;
    default:
        *out_label = T(CW_STR_POP_CLOSE);
        break;
    }
}

static void draw_settings_modal(uint32_t fb)
{
    draw_modal_backdrop(fb);
    draw_glass_card(fb, SET_X, SET_Y, SET_W, SET_H, 14, COL_MODAL_TINT, 255u, COL_CYAN, 0);

    draw_text_clipped(fb, SET_X + 20, SET_Y + 11, 420, T(CW_STR_SET_TITLE), COL_CYAN, CW_FONT_MEDIUM);
    draw_text_clipped(fb, SET_X + 350, SET_Y + 14, 294, T(CW_STR_SET_HINT), COL_MUTED, CW_FONT_SMALL);

    for (int i = 0; i < 10; ++i) {
        int col = i & 1;
        int row = i >> 1;
        int ix = SET_X + 18 + col * 320;
        int iy = SET_Y + 46 + row * 56;
        int iw = 308;
        int ih = 48;
        int foc = (S->settings_focus_idx == (uint8_t)i);

        const char *lbl = "";
        char val[24];
        uint16_t vcol = COL_CYAN;
        format_settings_item((uint8_t)i, &lbl, val, sizeof(val), &vcol);

        draw_glass_card(fb, ix, iy, iw, ih, 9, COL_CARD_BG, 240u, COL_BORDER_HI, foc);
        draw_text_clipped(fb, ix + 12, text_center_y(iy, ih, CW_FONT_SMALL), 178, lbl, COL_WHITE, CW_FONT_SMALL);
        draw_pill_btn(fb, ix + 196, iy + 9, 102, 30, 7, val,
                      COL_WELL_BG, 240u, vcol, vcol == COL_MUTED ? COL_BORDER : vcol,
                      CW_FONT_SMALL, 0);
    }

    draw_pill_btn(fb, SET_X + 232, SET_Y + 334, 200, 38, 9, T(CW_STR_POP_CLOSE),
                  COL_CARD_ALT, 242u, COL_WHITE, COL_BORDER_HI, CW_FONT_MEDIUM,
                  S->settings_focus_idx == (uint8_t)CW_SET_CLOSE);
}

/* ============================================================================
 * Floating V3 Glass Toast
 * ============================================================================ */

static void draw_toast(uint32_t fb)
{
    if (!S || !S->toast_msg[0])
        return;
    uint32_t now = cw_app_now_ms();
    if ((int32_t)(S->toast_until_ms - now) <= 0) {
        S->toast_msg[0] = '\0';
        return;
    }
    uint32_t tw = measure_aa(S->toast_msg, CW_FONT_SMALL);
    int pw = (int)tw + 44;
    if (pw < 200) pw = 200;
    if (pw > 560) pw = 560;
    int px = (SCREEN_W - pw) / 2;
    int py = 384;
    int ph = 36;
    draw_glass_card(fb, px, py, pw, ph, 12, COL_TOPBAR_RX, 255u, COL_AMBER, 0);
    draw_centered_text(fb, px + 8, py, pw - 16, ph, S->toast_msg, COL_FOCUS, CW_FONT_SMALL);
}

/* ============================================================================
 * Modal Management & BACK Handling
 * ============================================================================ */

void cw_ui_open_kb(void)
{
    if (!S)
        return;
    S->popup_id = CW_POPUP_NONE;
    S->settings_open = 0u;
    cw_strlcpy(S->kb_buf, S->cfg.tx_text, sizeof(S->kb_buf));
    S->kb_open = 1u;
    S->kb_focus_idx = 51u; /* OK */
    S->ui_dirty = 1u;
}

void cw_ui_open_settings(void)
{
    if (!S)
        return;
    S->kb_open = 0u;
    S->popup_id = CW_POPUP_SETTINGS;
    S->settings_open = 1u;
    S->settings_focus_idx = CW_SET_VIEW;
    S->popup_focus = CW_SET_VIEW;
    S->ui_dirty = 1u;
}

void cw_ui_close_modals(void)
{
    if (!S)
        return;
    S->kb_open = 0u;
    S->popup_id = CW_POPUP_NONE;
    S->settings_open = 0u;
    S->ui_dirty = 1u;
}

int cw_ui_handle_back(void)
{
    if (!S)
        return 0;
    if (S->kb_open || S->popup_id != CW_POPUP_NONE) {
        cw_ui_close_modals();
        cw_app_beep(FSX_V3_BEEP_CLICK);
        return 1;
    }
    return 0;
}

/* ============================================================================
 * Soft Keyboard Actions
 * ============================================================================ */

static void kb_append_char(char c)
{
    size_t l = cw_strlen(S->kb_buf);
    if (l < CW_TX_MAX_CHARS) {
        S->kb_buf[l] = c;
        S->kb_buf[l + 1u] = '\0';
        cw_app_beep(FSX_V3_BEEP_CLICK);
    } else {
        cw_app_beep(FSX_V3_BEEP_ERROR);
    }
}

static void kb_append_token(const char *tok)
{
    char tmp[CW_TX_MAX_CHARS + 1];
    if (S->kb_buf[0])
        cw_snprintf(tmp, sizeof(tmp), "%s %s", S->kb_buf, tok);
    else
        cw_strlcpy(tmp, tok, sizeof(tmp));
    cw_sanitize_text(S->kb_buf, tmp, sizeof(S->kb_buf));
    cw_app_beep(FSX_V3_BEEP_CLICK);
}

static void kb_commit(int send_now)
{
    cw_sanitize_text(S->cfg.tx_text, S->kb_buf, sizeof(S->cfg.tx_text));
    S->kb_open = 0u;
    S->ui_dirty = 1u;
    cw_app_beep(FSX_V3_BEEP_CONFIRM);
    if (send_now)
        cw_app_handle_send();
}

static void kb_activate_idx(uint8_t idx)
{
    if (idx < 40u) {
        kb_append_char(KB_ROWS[idx / 10u][idx % 10u]);
    } else if (idx < 47u) {
        kb_append_token(KB_MACROS[idx - 40u]);
    } else if (idx == 47u) {
        kb_append_char(' ');
    } else if (idx == 48u) {
        size_t l = cw_strlen(S->kb_buf);
        if (l > 0u) S->kb_buf[l - 1u] = '\0';
        cw_app_beep(FSX_V3_BEEP_CLICK);
    } else if (idx == 49u) {
        S->kb_buf[0] = '\0';
        cw_app_beep(FSX_V3_BEEP_CLICK);
    } else if (idx == 50u) {
        S->kb_open = 0u;
        cw_app_beep(FSX_V3_BEEP_CLICK);
    } else if (idx == 51u) {
        kb_commit(0);
    } else if (idx == 52u) {
        kb_commit(1);
    }
    S->ui_dirty = 1u;
}

static void handle_kb_touch(int x, int y)
{
    if (!in_rect(x, y, KB_X, KB_Y, KB_W, KB_H)) {
        S->kb_open = 0u;
        cw_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
        return;
    }
    for (int r = 0; r < 4; ++r) {
        int ky = KB_Y + 84 + r * 43;
        for (int c = 0; c < 10; ++c) {
            int kx = KB_X + 16 + c * 73;
            if (in_rect(x, y, kx, ky, 67, 37)) {
                S->kb_focus_idx = (uint8_t)(r * 10 + c);
                kb_activate_idx(S->kb_focus_idx);
                return;
            }
        }
    }
    int my = KB_Y + 260;
    for (int i = 0; i < 7; ++i) {
        int mx = KB_X + 16 + i * 104;
        if (in_rect(x, y, mx, my, 98, 36)) {
            S->kb_focus_idx = (uint8_t)(40 + i);
            kb_activate_idx(S->kb_focus_idx);
            return;
        }
    }
    int ay = KB_Y + 306;
    for (int i = 0; i < 6; ++i) {
        int ax = KB_X + 16 + i * 122;
        if (in_rect(x, y, ax, ay, 114, 42)) {
            S->kb_focus_idx = (uint8_t)(47 + i);
            kb_activate_idx(S->kb_focus_idx);
            return;
        }
    }
}

/* ============================================================================
 * Settings, Radio & Clock Modal Actions
 * ============================================================================ */

static void settings_adjust(uint8_t idx, int delta)
{
    int dir = (delta >= 0) ? 1 : -1;
    switch (idx) {
    case CW_SET_VIEW:
        cw_app_cycle_view_mode();
        break;
    case CW_SET_SPAN:
        cw_app_step_rf_span(dir);
        break;
    case CW_SET_SNAP:
        cw_app_toggle_rf_snap();
        break;
    case CW_SET_GAIN:
        cw_app_step_gain_mode(dir);
        break;
    case CW_SET_FILTER:
        cw_app_step_filter_bw(dir);
        break;
    case CW_SET_APF:
        cw_app_toggle_apf();
        break;
    case CW_SET_TX_WPM:
        cw_app_step_tx_wpm(dir);
        break;
    case CW_SET_TX_FOLLOW:
        cw_app_toggle_tx_follow();
        break;
    case CW_SET_TX_TONE:
        cw_app_step_tx_tone(dir * 50);
        break;
    case CW_SET_SCREENSHOT:
        cw_ui_close_modals();
        cw_app_request_screenshot();
        return;
    case CW_SET_CLOSE:
        cw_ui_close_modals();
        break;
    default:
        break;
    }
    cw_app_beep(FSX_V3_BEEP_CLICK);
    S->ui_dirty = 1u;
}

static void handle_settings_touch(int x, int y)
{
    if (!in_rect(x, y, SET_X, SET_Y, SET_W, SET_H)) {
        cw_ui_close_modals();
        cw_app_beep(FSX_V3_BEEP_CLICK);
        return;
    }
    for (int i = 0; i < 10; ++i) {
        int col = i & 1;
        int row = i >> 1;
        int ix = SET_X + 18 + col * 320;
        int iy = SET_Y + 46 + row * 56;
        if (in_rect(x, y, ix, iy, 308, 48)) {
            S->settings_focus_idx = (uint8_t)i;
            S->popup_focus = (uint8_t)i;
            int dir = (x < ix + 247 && (i == CW_SET_FILTER || i == CW_SET_TX_TONE)) ? -1 : 1;
            settings_adjust((uint8_t)i, dir);
            return;
        }
    }
    if (in_rect(x, y, SET_X + 232, SET_Y + 334, 200, 38)) {
        S->settings_focus_idx = CW_SET_CLOSE;
        cw_ui_close_modals();
        cw_app_beep(FSX_V3_BEEP_CLICK);
    }
}

static void popup_activate_radio(uint8_t idx)
{
    if (idx < 6u) {
        cw_app_set_radio_mode(POP_MODES[idx]);
    } else if (idx == 6u || idx == 7u) {
        int curw = (int)((S->radio.tx_power_deciwatts + 5u) / 10u);
        int step = (S->radio.spa_present && curw >= 10) ? 5 : 1;
        cw_app_step_tx_power(idx == 7u ? step : -step);
    } else if (idx >= 8u && idx < 13u) {
        if (K && K->radio.set_filter_hz) {
            if (K->radio.set_filter_hz(POP_BW_HZ[idx - 8u]) == FSX_V3_OK) {
                S->filter_hz = POP_BW_HZ[idx - 8u];
                cw_app_toast_id(CW_TOAST_FILTER_HZ, S->filter_hz, 1000u);
            } else {
                cw_app_toast_id(CW_TOAST_NO_LINK, 0u, 1100u);
            }
        }
    } else {
        cw_ui_close_modals();
    }
    cw_app_beep(FSX_V3_BEEP_CLICK);
    S->ui_dirty = 1u;
}

static void handle_radio_popup_touch(int x, int y)
{
    if (!in_rect(x, y, POP_R_X, POP_R_Y, POP_R_W, POP_R_H)) {
        cw_ui_close_modals();
        cw_app_beep(FSX_V3_BEEP_CLICK);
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
        S->popup_focus = 6u;
        popup_activate_radio(6u);
        return;
    }
    if (in_rect(x, y, POP_R_X + 502, POP_R_Y + 138, 126, 42)) {
        S->popup_focus = 7u;
        popup_activate_radio(7u);
        return;
    }
    for (int i = 0; i < 5; ++i) {
        if (in_rect(x, y, POP_R_X + 20 + i * 123, POP_R_Y + 214, 116, 40)) {
            S->popup_focus = (uint8_t)(8 + i);
            popup_activate_radio((uint8_t)(8 + i));
            return;
        }
    }
    if (in_rect(x, y, POP_R_X + 234, POP_R_Y + 286, 180, 40)) {
        S->popup_focus = 13u;
        popup_activate_radio(13u);
    }
}

static void popup_activate_clock(uint8_t idx)
{
    if (idx == 0u)      cw_app_adjust_utc_ms(-100);
    else if (idx == 1u) cw_app_adjust_utc_ms(100);
    else                cw_ui_close_modals();
    cw_app_beep(FSX_V3_BEEP_CLICK);
    S->ui_dirty = 1u;
}

static void handle_clock_popup_touch(int x, int y)
{
    if (!in_rect(x, y, POP_C_X, POP_C_Y, POP_C_W, POP_C_H)) {
        cw_ui_close_modals();
        cw_app_beep(FSX_V3_BEEP_CLICK);
        return;
    }
    if (in_rect(x, y, POP_C_X + 22, POP_C_Y + 150, 258, 44)) {
        S->popup_focus = 0u;
        popup_activate_clock(0u);
    } else if (in_rect(x, y, POP_C_X + 300, POP_C_Y + 150, 258, 44)) {
        S->popup_focus = 1u;
        popup_activate_clock(1u);
    } else if (in_rect(x, y, POP_C_X + 200, POP_C_Y + 224, 180, 42)) {
        S->popup_focus = 2u;
        popup_activate_clock(2u);
    }
}

/* ============================================================================
 * Main Screen Control Activation (Touch + SUB Dial Click)
 * ============================================================================ */

static void activate_focus_id(uint8_t id)
{
    if (!K || !S)
        return;
    int is_tx = (S->radio.is_tx || __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE);

    switch (id) {
    case CW_FOC_VIEW:
        if (!is_tx && S->has_scope) {
            cw_app_beep(FSX_V3_BEEP_CLICK);
            cw_app_cycle_view_mode();
        }
        break;
    case CW_FOC_SPAN:
        if (!is_tx && S->has_scope) {
            cw_app_beep(FSX_V3_BEEP_CLICK);
            cw_app_set_rf_span_idx((uint8_t)((S->rf_span_idx + 1u) % CW_RF_SPAN_COUNT), 1);
        }
        break;
    case CW_FOC_SNAP:
        if (!is_tx && S->has_scope) {
            cw_app_beep(FSX_V3_BEEP_CLICK);
            cw_app_toggle_rf_snap();
        }
        break;
    case CW_FOC_GAIN:
        if (!is_tx) {
            cw_app_step_gain_mode(1);
            cw_app_beep(FSX_V3_BEEP_CLICK);
        }
        break;
    case CW_FOC_SETTINGS:
        if (!is_tx) {
            cw_app_beep(FSX_V3_BEEP_CLICK);
            cw_ui_open_settings();
        }
        break;
    case CW_FOC_CH1:
    case CW_FOC_CH2:
    case CW_FOC_CH3:
    case CW_FOC_CH4:
        S->selected_slot = (uint8_t)(id - CW_FOC_CH1);
        cw_app_beep(FSX_V3_BEEP_CLICK);
        S->ui_dirty = 1u;
        break;
    case CW_FOC_TX_WPM:
        if (is_tx) { cw_app_beep(FSX_V3_BEEP_ERROR); break; }
        cw_app_step_tx_wpm(1);
        cw_app_beep(FSX_V3_BEEP_CLICK);
        break;
    case CW_FOC_TX_TONE:
        if (is_tx) { cw_app_beep(FSX_V3_BEEP_ERROR); break; }
        cw_app_toggle_tx_follow();
        cw_app_beep(FSX_V3_BEEP_CLICK);
        break;
    case CW_FOC_TX_CQ:
        if (is_tx) { cw_app_beep(FSX_V3_BEEP_ERROR); break; }
        cw_app_beep(FSX_V3_BEEP_CLICK);
        cw_app_set_macro_cq();
        break;
    case CW_FOC_TX_599:
        if (is_tx) { cw_app_beep(FSX_V3_BEEP_ERROR); break; }
        cw_app_beep(FSX_V3_BEEP_CLICK);
        cw_sanitize_text(S->cfg.tx_text, "UR 599 599 BK", sizeof(S->cfg.tx_text));
        S->ui_dirty = 1u;
        break;
    case CW_FOC_TX_73:
        if (is_tx) { cw_app_beep(FSX_V3_BEEP_ERROR); break; }
        cw_app_beep(FSX_V3_BEEP_CLICK);
        cw_sanitize_text(S->cfg.tx_text, "TNX 73 TU", sizeof(S->cfg.tx_text));
        S->ui_dirty = 1u;
        break;
    case CW_FOC_TX_BOX:
        if (is_tx) { cw_app_beep(FSX_V3_BEEP_ERROR); break; }
        cw_app_beep(FSX_V3_BEEP_CLICK);
        cw_ui_open_kb();
        break;
    case CW_FOC_SK_BACK:
        cw_app_beep(FSX_V3_BEEP_CLICK);
        if (__atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE)
            cw_app_abort_tx(1);
        else
            cw_app_request_exit();
        S->ui_dirty = 1u;
        break;
    case CW_FOC_SK_QSY:
        cw_app_beep(FSX_V3_BEEP_CLICK);
        cw_app_handle_qsy();
        S->ui_dirty = 1u;
        break;
    case CW_FOC_SK_HOLD:
        cw_app_beep(FSX_V3_BEEP_CLICK);
        cw_app_handle_hold();
        S->ui_dirty = 1u;
        break;
    case CW_FOC_SK_CLEAR:
        cw_app_beep(FSX_V3_BEEP_CLICK);
        cw_app_handle_clear();
        S->ui_dirty = 1u;
        break;
    case CW_FOC_SK_SEND:
        cw_app_beep(FSX_V3_BEEP_CLICK);
        cw_app_handle_send();
        S->ui_dirty = 1u;
        break;
    case CW_FOC_SK_SAVE:
        cw_app_beep(FSX_V3_BEEP_CLICK);
        cw_app_handle_save_txt();
        S->ui_dirty = 1u;
        break;
    default:
        break;
    }
}

/* ============================================================================
 * Dual-Axis Encoder Navigation (SUB DIAL = Focus, SUB DSP = AUX Edit)
 * ============================================================================ */

void cw_ui_focus_step(int delta)
{
    if (!K || !S || !delta)
        return;
    int step = delta > 0 ? 1 : -1;

    if (S->kb_open) {
        int nxt = ((int)S->kb_focus_idx + step) % KB_TOTAL_KEYS;
        if (nxt < 0) nxt += KB_TOTAL_KEYS;
        S->kb_focus_idx = (uint8_t)nxt;
        S->ui_dirty = 1u;
        return;
    }
    if (S->popup_id == CW_POPUP_SETTINGS) {
        int nxt = ((int)S->settings_focus_idx + step) % (int)CW_SET_COUNT;
        if (nxt < 0) nxt += (int)CW_SET_COUNT;
        S->settings_focus_idx = (uint8_t)nxt;
        S->popup_focus = S->settings_focus_idx;
        S->ui_dirty = 1u;
        return;
    }
    if (S->popup_id == CW_POPUP_RADIO || S->popup_id == CW_POPUP_CLOCK) {
        int count = (S->popup_id == CW_POPUP_RADIO) ? POP_RADIO_ITEMS : POP_CLOCK_ITEMS;
        int nxt = ((int)S->popup_focus + step) % count;
        if (nxt < 0) nxt += count;
        S->popup_focus = (uint8_t)nxt;
        S->ui_dirty = 1u;
        return;
    }

    int is_tx = (S->radio.is_tx || __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE);
    int cur = (int)S->focus_id;
    for (int tries = 0; tries < (int)CW_FOC_COUNT; ++tries) {
        cur = (cur + step) % (int)CW_FOC_COUNT;
        if (cur < 0) cur += (int)CW_FOC_COUNT;
        if (focus_is_visible((uint8_t)cur, is_tx)) {
            S->focus_id = (uint8_t)cur;
            S->ui_dirty = 1u;
            return;
        }
    }
}

void cw_ui_focus_activate(void)
{
    if (!K || !S)
        return;
    if (S->kb_open) {
        kb_activate_idx(S->kb_focus_idx);
        return;
    }
    if (S->popup_id == CW_POPUP_SETTINGS) {
        settings_adjust(S->settings_focus_idx, 1);
        return;
    }
    if (S->popup_id == CW_POPUP_RADIO) {
        popup_activate_radio(S->popup_focus);
        return;
    }
    if (S->popup_id == CW_POPUP_CLOCK) {
        popup_activate_clock(S->popup_focus);
        return;
    }
    int is_tx = (S->radio.is_tx || __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE);
    ensure_valid_focus(is_tx);
    activate_focus_id(S->focus_id);
}

void cw_ui_aux_step(int delta)
{
    if (!K || !S || !delta)
        return;
    int dir = delta > 0 ? 1 : -1;

    if (S->kb_open) {
        int nxt = ((int)S->kb_focus_idx + dir * 10) % KB_TOTAL_KEYS;
        if (nxt < 0) nxt += KB_TOTAL_KEYS;
        S->kb_focus_idx = (uint8_t)nxt;
        S->ui_dirty = 1u;
        return;
    }
    if (S->popup_id == CW_POPUP_SETTINGS) {
        settings_adjust(S->settings_focus_idx, dir);
        return;
    }
    if (S->popup_id == CW_POPUP_RADIO || S->popup_id == CW_POPUP_CLOCK) {
        cw_ui_focus_step(dir);
        return;
    }

    int is_tx = (S->radio.is_tx || __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE);
    if (is_tx)
        return;

    if (S->has_scope) {
        int nxt = (int)S->rf_span_idx + dir;
        if (nxt < 0) nxt = 0;
        if (nxt >= (int)CW_RF_SPAN_COUNT) nxt = (int)CW_RF_SPAN_COUNT - 1;
        if ((uint8_t)nxt != S->rf_span_idx) {
            cw_app_beep(FSX_V3_BEEP_CLICK);
            cw_app_set_rf_span_idx((uint8_t)nxt, 1);
        }
    } else {
        cw_app_step_tx_wpm(dir);
        cw_app_beep(FSX_V3_BEEP_CLICK);
    }
}

void cw_ui_aux_click(void)
{
    if (!K || !S)
        return;
    if (S->kb_open) {
        kb_activate_idx(S->kb_focus_idx);
        return;
    }
    if (S->popup_id != CW_POPUP_NONE) {
        cw_ui_focus_activate();
        return;
    }
    cw_app_beep(FSX_V3_BEEP_CLICK);
    if (S->slots[S->selected_slot].active)
        cw_app_handle_qsy();
    else if (S->has_scope)
        cw_app_cycle_view_mode();
    S->ui_dirty = 1u;
}

/* ============================================================================
 * Touch Dispatcher (Tap + Smooth Waterfall Drag Tuning)
 * ============================================================================ */

static void handle_af_tap_hz(int tap_hz, int do_beep)
{
    if (tap_hz < 50) tap_hz = 50;
    if (tap_hz > 2980) tap_hz = 2980;
    int best = -1, bd = 90;
    int lk = cw_app_lock();
    for (int i = 0; i < (int)CW_MAX_SLOTS; ++i) {
        if (!S->slots[i].active)
            continue;
        int d = (int)S->slots[i].hz - tap_hz;
        if (d < 0) d = -d;
        if (d < bd) {
            bd = d;
            best = i;
        }
    }
    cw_app_unlock(lk);

    if (best >= 0) {
        S->selected_slot = (uint8_t)best;
    } else {
        cw_app_request_preferred_hz((uint16_t)tap_hz);
        if (__atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) == CW_TX_IDLE &&
            tap_hz >= 300 && tap_hz <= 2700)
            S->cfg.tx_tone_hz = (uint16_t)tap_hz;
    }
    if (do_beep)
        cw_app_beep(FSX_V3_BEEP_CLICK);
    S->ui_dirty = 1u;
}

static void handle_waterfall_touch_at(int x, int y, int is_drag)
{
    int row = y - PLOT_Y;
    if (row < 0) row = 0;
    if (row >= PLOT_H) row = PLOT_H - 1;

    if (!S->has_scope) {
        int tap_hz = ((PLOT_H - 1 - row) * 3000) / (PLOT_H - 1);
        handle_af_tap_hz(tap_hz, !is_drag);
        return;
    }
    if (S->view_mode == CW_VIEW_RF) {
        if (!is_drag) cw_app_beep(FSX_V3_BEEP_CLICK);
        cw_app_rf_qsy_at_row(row, PLOT_H);
        S->ui_dirty = 1u;
        return;
    }
    /* DUAL view: left half = RF QSY, right half = AF slot/tone select */
    if (x < DUAL_SEP_X) {
        if (!is_drag) cw_app_beep(FSX_V3_BEEP_CLICK);
        cw_app_rf_qsy_at_row(row, PLOT_H);
        S->ui_dirty = 1u;
    } else if (x >= DUAL_AF_WF_X) {
        int tap_hz = ((PLOT_H - 1 - row) * 3000) / (PLOT_H - 1);
        handle_af_tap_hz(tap_hz, !is_drag);
    }
}

void cw_ui_handle_touch(uint8_t act, int x, int y)
{
    if (!K || !S)
        return;

    /* Waterfall smooth drag tuning when no modal is open */
    if (act == CW_TOUCH_DOWN) {
        g_drag_active = (!any_modal_open() && in_rect(x, y, LEFT_X, PLOT_Y, LEFT_W, PLOT_H)) ? 1u : 0u;
        g_drag_last_y = y;
        g_drag_last_ms = cw_app_now_ms();
        return;
    }
    if (act == CW_TOUCH_MOVE) {
        if (g_drag_active && !any_modal_open() && in_rect(x, y, LEFT_X, PLOT_Y, LEFT_W, PLOT_H)) {
            int dy = y - g_drag_last_y;
            if (dy < 0) dy = -dy;
            uint32_t now = cw_app_now_ms();
            if (dy >= 10 && (uint32_t)(now - g_drag_last_ms) >= 140u) {
                g_drag_last_y = y;
                g_drag_last_ms = now;
                handle_waterfall_touch_at(x, y, 1);
            }
        }
        return;
    }
    if (act == CW_TOUCH_UP) {
        g_drag_active = 0u;
        return;
    }
    if (act != CW_TOUCH_TAP)
        return;

    g_drag_active = 0u;

    /* Modal hit routing first */
    if (S->kb_open) {
        handle_kb_touch(x, y);
        return;
    }
    if (S->popup_id == CW_POPUP_SETTINGS) {
        handle_settings_touch(x, y);
        return;
    }
    if (S->popup_id == CW_POPUP_RADIO) {
        handle_radio_popup_touch(x, y);
        return;
    }
    if (S->popup_id == CW_POPUP_CLOCK) {
        handle_clock_popup_touch(x, y);
        return;
    }

    /* 1. TopBar touch targets (y=0..43) */
    if (y < TOPBAR_H) {
        int is_tx = (S->radio.is_tx || __atomic_load_n(&S->tx_state, __ATOMIC_ACQUIRE) != CW_TX_IDLE);
        if (x >= 676) {
            S->popup_id = CW_POPUP_CLOCK;
            S->popup_focus = 2u;
            cw_app_beep(FSX_V3_BEEP_CLICK);
            S->ui_dirty = 1u;
        } else if (x >= 404 && x < 552) {
            if (!is_tx) {
                S->focus_id = CW_FOC_SETTINGS;
                cw_app_beep(FSX_V3_BEEP_CLICK);
                cw_ui_open_settings();
            }
        } else if (x >= 64 && x < 404) {
            if (!is_tx) {
                S->popup_id = CW_POPUP_RADIO;
                S->popup_focus = 13u;
                cw_app_beep(FSX_V3_BEEP_CLICK);
                S->ui_dirty = 1u;
            }
        }
        return;
    }

    /* 2. Bottom SoftBar Dock (y=432..479, 6 equal zones) */
    if (y >= SOFTBAR_Y) {
        int slot = (x - DOCK_X) / (DOCK_W / 6);
        if (slot < 0) slot = 0;
        if (slot > 5) slot = 5;
        uint8_t fid = (uint8_t)(CW_FOC_SK_BACK + slot);
        S->focus_id = fid;
        activate_focus_id(fid);
        return;
    }

    /* 3. Left Waterfall Header Controls (y=46..77) */
    if (x < LEFT_X + LEFT_W && y >= BODY_Y && y < PLOT_Y) {
        if (S->has_scope && x < 60) {
            S->focus_id = CW_FOC_VIEW;
            activate_focus_id(CW_FOC_VIEW);
        } else if (S->has_scope && x < 114) {
            S->focus_id = CW_FOC_SPAN;
            activate_focus_id(CW_FOC_SPAN);
        } else if (S->has_scope && x < 166) {
            S->focus_id = CW_FOC_SNAP;
            activate_focus_id(CW_FOC_SNAP);
        } else if (x >= 262) {
            S->focus_id = CW_FOC_GAIN;
            activate_focus_id(CW_FOC_GAIN);
        }
        return;
    }

    /* 4. Left Waterfall Plot Area (y=78..423) */
    if (x < LEFT_X + LEFT_W && y >= PLOT_Y && y <= PLOT_BOT) {
        handle_waterfall_touch_at(x, y, 0);
        return;
    }

    /* 5. Right Panel: Bottom TX Card (y=348..428) */
    if (x >= RIGHT_X && y >= TX_CARD_Y) {
        if (y < TX_BOX_Y) {
            uint8_t fid;
            if (x < 450)      fid = CW_FOC_TX_WPM;
            else if (x < 557) fid = CW_FOC_TX_TONE;
            else if (x < 634) fid = CW_FOC_TX_CQ;
            else if (x < 710) fid = CW_FOC_TX_599;
            else              fid = CW_FOC_TX_73;
            S->focus_id = fid;
            activate_focus_id(fid);
        } else {
            S->focus_id = CW_FOC_TX_BOX;
            activate_focus_id(CW_FOC_TX_BOX);
        }
        return;
    }

    /* 6. Right Panel: 4 Decoder Channel Cards (y=46..345) */
    if (x >= RIGHT_X && y >= CARD_Y0 && y < TX_CARD_Y) {
        int sl = (y - CARD_Y0) / CARD_STEP;
        if (sl >= 0 && sl < (int)CW_MAX_SLOTS) {
            uint8_t fid = (uint8_t)(CW_FOC_CH1 + sl);
            S->focus_id = fid;
            activate_focus_id(fid);
        }
    }
}

/* ============================================================================
 * Full Frame Renderer (Called by cw_v3_core.c)
 * ============================================================================ */

void cw_ui_draw_frame(struct cw_app *app, uint32_t fb)
{
    if (!app || !app->k || fb == 0u)
        return;

    const fsx_v3_radio_state_ex_t *rs = &app->radio;
    uint8_t tx_st = __atomic_load_n(&app->tx_state, __ATOMIC_ACQUIRE);
    uint8_t hold  = __atomic_load_n(&app->hold, __ATOMIC_ACQUIRE);
    ensure_valid_focus(rs->is_tx || tx_st != CW_TX_IDLE);

    /* 1. Fast Midnight Backdrop (zero per-pixel float math on uncached VRAM) */
    app->k->gfx.fill_rect(fb, 0u, 0u, SCREEN_W, TOPBAR_H, COL_BG_TOP);

    /* 2. TopBar */
    draw_topbar(fb, rs, tx_st, hold);

    /* Fast path when a full-body modal overlay is open: skip hidden waterfall & cards behind it */
    if (app->kb_open) {
        draw_keyboard_modal(fb);
        draw_toast(fb);
        return;
    }
    if (app->popup_id == CW_POPUP_SETTINGS) {
        draw_settings_modal(fb);
        draw_toast(fb);
        return;
    }
    if (app->popup_id == CW_POPUP_RADIO) {
        draw_radio_popup(fb, rs);
        draw_toast(fb);
        return;
    }
    if (app->popup_id == CW_POPUP_CLOCK) {
        draw_clock_popup(fb);
        draw_toast(fb);
        return;
    }

    app->k->gfx.fill_rect(fb, 0u, TOPBAR_H, SCREEN_W, 200u, COL_BG_TOP);
    app->k->gfx.fill_rect(fb, 0u, TOPBAR_H + 200u, SCREEN_W, SCREEN_H - TOPBAR_H - 200u, COL_BG_BOT);

    /* 3. Left Waterfall Glass Card + Controls + Strip-Blitted RF/AF Plots */
    draw_glass_card(fb, LEFT_X, BODY_Y, LEFT_W, BODY_H, 10, COL_CARD_BG, 255u, COL_BORDER_HI, 0);
    draw_waterfall_header(fb);

    /* Snapshot decoder slots under a brief state_sem hold so FONT.FXF/draw_text_aa never contend with cw-dec */
    {
        int lk = cw_app_lock();
        cw_memcpy(g_snap_slots, app->slots, sizeof(g_snap_slots));
        cw_memcpy(g_snap_glow, app->key_glow, sizeof(g_snap_glow));
        cw_memcpy(g_snap_snr, app->snr_px, sizeof(g_snap_snr));
        cw_app_unlock(lk);
    }

    if (!app->has_scope) {
        draw_af_pane_locked(fb, AF_AXIS_X, AF_AXIS_W, AF_WF_X, AF_WF_W,
                            AF_SPEC_X, AF_SPEC_W, AF_GUT_X, AF_GUT_W);
    } else if (app->view_mode == CW_VIEW_DUAL) {
        draw_rf_pane_locked(fb, rs,
                            DUAL_RF_AXIS_X, DUAL_RF_AXIS_W,
                            DUAL_RF_WF_X, DUAL_RF_WF_W,
                            DUAL_RF_SPEC_X, DUAL_RF_SPEC_W, 0, 0);
        app->k->gfx.fill_rect(fb, (uint32_t)DUAL_SEP_X, (uint32_t)PLOT_Y,
                              (uint32_t)DUAL_SEP_W, (uint32_t)PLOT_H, COL_BORDER_HI);
        draw_af_pane_locked(fb, 0, 0,
                            DUAL_AF_WF_X, DUAL_AF_WF_W,
                            DUAL_AF_SPEC_X, DUAL_AF_SPEC_W,
                            DUAL_AF_GUT_X, DUAL_AF_GUT_W);
    } else {
        draw_rf_pane_locked(fb, rs,
                            RF_AXIS_X, RF_AXIS_W,
                            RF_WF_X, RF_WF_W,
                            RF_SPEC_X, RF_SPEC_W,
                            RF_RAIL_X, RF_RAIL_W);
    }

    /* 4. Right Panel: 4 Decoder Channel Cards (100% lock-free) */
    draw_channel_cards_locked(fb);

    /* 5. Bottom-Right TX Composer Card */
    draw_tx_card(fb, tx_st);

    /* 6. Bottom SoftBar Dock */
    draw_softbar(fb, tx_st, hold);

    /* 7. Floating Toast Notification */
    draw_toast(fb);
}

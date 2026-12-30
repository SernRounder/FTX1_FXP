#include <stdint.h>

#include "fsx_shell_abi.h"
#include "fsx_v3_module.h"
#include "fsx_strings.h"
#include "fsx_vfp.h"
#include "font_data.h"
#include "about_data.h"
#include "fsu_host.h"
#include "fsu_service_core.h"

#ifndef FSX_BUILD_DATE
#define FSX_BUILD_DATE "v3"
#endif

#define CALL(type, address) ((type)(uintptr_t)(address))
#define ICON_PREFETCH_CHUNK_BYTES 512u
#define ICON_BACKGROUND_CHUNK_BYTES 1024u
#define ICON_SECONDARY_WARMUP_FRAMES 0u
#define ICON_BACKGROUND_DELAY_LOOPS 1u
#define ICON_BACKGROUND_DIRECT_DELAY_LOOPS 8u
#define ICON_INDEX_INVALID 0xFFFFFFFFu
#define ICON_PREFETCH_FULL_REDRAW 0xFFFFFFFFu
#define ICON_SLOT_DIRTY_TOP_PAD 8u
#define ICON_SLOT_DIRTY_HEIGHT 82u
#define DESKTOP_TOP_STRIP_HEIGHT 78u
#define KEY_SUB_DIAL 0x0320u
#define ICON_SECONDARY_CACHE_ADDR FB1_ADDR
#define ICON_SECONDARY_ICON_BYTES 12288u
#define ICON_SECONDARY_CACHE_BYTES (MAX_PLUGINS * ICON_SECONDARY_ICON_BYTES)
typedef char secondary_icon_cache_fits_fb1[
    (ICON_SECONDARY_CACHE_BYTES <= FB_BYTES) ? 1 : -1];

typedef struct {
    char     filename[64];
    char     display_name[32];
    uint32_t code_size;
    uint32_t bss_size;
    uint32_t icon_size;
    uint32_t icon_offset;
    uint32_t language_bitmap;
    uint32_t selected_lang;
    uint16_t version;
    uint16_t flags;
    uint8_t  has_icon;
    uint8_t  valid;
    uint8_t  lang_fallback;
    uint8_t  pad;
} plugin_entry_t;
typedef char plugin_entry_size_must_be_128[(sizeof(plugin_entry_t) == 128u) ? 1 : -1];

typedef struct {
    void *fp;
    uint32_t app_index;
    uint32_t cache_slot;
    uint32_t secondary_target;
    uint32_t secondary_copy;
    uint32_t data_offset;
    uint32_t crc_state;
    uint32_t expected_crc;
} icon_prefetch_t;

__attribute__((used)) plugin_entry_t plugins[MAX_PLUGINS];
static uint32_t icon_cache_owner[ICON_CACHE_SLOTS];
static uint8_t icon_secondary_valid[MAX_PLUGINS];
static icon_prefetch_t icon_prefetch;
static uint32_t icon_prefetch_chunk_limit = ICON_PREFETCH_CHUNK_BYTES;
static uint32_t icon_background_delay;
static volatile uint32_t icon_secondary_warmup;
static uint32_t icon_prefetch_sync_mode;
static uint32_t icon_prefetch_background_mode;
static uint32_t icon_prefetch_io_this_step;
static uint32_t g_selected_idx = ICON_INDEX_INVALID;
static uint8_t  g_sub_dial_held;
static uint32_t g_last_beep_ticks;
static uint32_t g_last_bridge_status_sig = 0xFFFFFFFFu;
static const fsx_shell_host_t *g_shost = 0;
static void icon_prefetch_cancel(void);
static void launcher_sync_selection(uint32_t keep_page);
static void sh_draw_text_aa(uint32_t fb, int32_t x, int32_t y,
                            const char *utf8, uint16_t color, uint32_t size_id);

static const char app_dir_path[] = "I:\\FTX-1\\APP";
static const char app_dir_prefix[] = "I:\\FTX-1\\APP\\";
static const char cap_root_dir[] = "I:\\FTX-1";
static const char cap_dir_path[] = "I:\\FTX-1\\Capture";
static const char cap_dir_prefix[] = "I:\\FTX-1\\Capture\\";
static const char cap_cfg_path[] = "I:\\FTX-1\\APP\\UI\\CAPTURE.CFG";
static const char about_build_id_path[] = "I:\\FTX-1\\APP\\UI\\BUILD.ID";
static const char fopen_rb[] = "rb";
static const char fopen_wb[] = "wb";

static uint32_t sh_u32_div(uint32_t num, uint32_t den)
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

static void sh_copy_bytes(uint8_t *dst, const volatile uint8_t *src, uint32_t n)
{
    for (uint32_t i = 0u; i < n; ++i)
        dst[i] = src[i];
}

static void sh_copy_cstr(volatile char *dst, const char *src, uint32_t max_len)
{
    uint32_t i = 0u;
    while (i + 1u < max_len && src[i] != '\0') {
        dst[i] = src[i];
        ++i;
    }
    dst[i] = '\0';
}

static uint32_t sh_bytes_equal4(const char a[4], const char b[4])
{
    return (uint8_t)a[0] == (uint8_t)b[0] && (uint8_t)a[1] == (uint8_t)b[1] &&
           (uint8_t)a[2] == (uint8_t)b[2] && (uint8_t)a[3] == (uint8_t)b[3];
}

static char sh_ascii_tolower(char c)
{
    return (c >= 'A' && c <= 'Z') ? (char)(c + ('a' - 'A')) : c;
}

__attribute__((noinline, used))
int32_t sh_fname_cmp(const char *a, const char *b)
{
    const char *pa = a;
    const char *pb = b;
    while (*pa != '\0' && *pb != '\0') {
        char la = sh_ascii_tolower(*pa);
        char lb = sh_ascii_tolower(*pb);
        if (la != lb)
            return ((uint8_t)la < (uint8_t)lb) ? -1 : 1;
        ++pa;
        ++pb;
    }
    if (*pa != *pb)
        return (*pa == '\0') ? -1 : 1;
    /* Tie-break deterministically on exact ASCII case. */
    while (*a != '\0' && *b != '\0') {
        if (*a != *b)
            return ((uint8_t)*a < (uint8_t)*b) ? -1 : 1;
        ++a;
        ++b;
    }
    return 0;
}

static const char *ui_text(fsx_ui_id_t id)
{
    uint32_t lang = (g_shost && g_shost->fsx->font_atlas_ok != 0u)
                        ? *g_shost->lang_platform : FSX_LANG_EN;
    return fsx_ui_string(lang, id);
}

static inline uint16_t safe_color(uint16_t c)
{
    if (g_shost && *g_shost->single_layer != 0u)
        return c;
    return (c == 0u) ? 0x0841u : c;
}

static void append_char(char *line, uint32_t *length, char value)
{
    if (*length < 108u)
        line[(*length)++] = value;
    line[*length] = '\0';
}

static void append_text(char *line, uint32_t *length, const char *text)
{
    while (*text != '\0')
        append_char(line, length, *text++);
}

static void append_dec(char *line, uint32_t *length, uint32_t value)
{
    char digits[10];
    uint32_t count = 0u;
    do {
        uint32_t q = sh_u32_div(value, 10u);
        digits[count++] = (char)('0' + (value - q * 10u));
        value = q;
    } while (value != 0u && count < sizeof(digits));
    while (count != 0u)
        append_char(line, length, digits[--count]);
}

static void set_status(const char *msg)
{
    if (g_shost)
        sh_copy_cstr((char *)g_shost->fsx->status_msg, msg, sizeof(g_shost->fsx->status_msg));
}

enum {
    BRIDGE_UI_CLOSED = 0u,
    BRIDGE_UI_READY = 1u,
    BRIDGE_UI_BUSY = 2u,
    BRIDGE_UI_ERROR = 0x100u,
};

static uint32_t bridge_ui_status(void)
{
    const fsx_tx_host_ops_t *tops = g_shost ? g_shost->tx_ops : 0;
    if (!tops || !tops->bridge_active_ptr)
        return BRIDGE_UI_CLOSED;
    const uint8_t state = __atomic_load_n(tops->bridge_active_ptr, __ATOMIC_ACQUIRE);
    const uint32_t ram = (state >> 1) & 7u;
    const uint32_t error = (state & FSX_BRIDGE_ERROR_MASK) >> FSX_BRIDGE_ERROR_SHIFT;
    if (ram == FSX_TX_BRIDGE_RAM_FAIL || ram == FSX_TX_BRIDGE_RAM_CORRUPT)
        return BRIDGE_UI_ERROR | FSX_BRIDGE_ERR_RAM_CORRUPT;
    if (error == FSU_BUSY)
        return BRIDGE_UI_BUSY;
    if (error != 0u)
        return BRIDGE_UI_ERROR | error;
    if ((state & 1u) == 0u)
        return BRIDGE_UI_CLOSED;
    if (ram == FSX_TX_BRIDGE_RAM_RUNNING || fsu_host_bridge_busy() != 0u ||
        (g_shost->v3_app_active && *g_shost->v3_app_active != 0u) ||
        (g_shost->anim_io_mode && *g_shost->anim_io_mode != 0u) ||
        g_shost->fsx->swap_busy != 0u || g_shost->fsx->in_anim != 0u ||
        g_shost->fsx->in_plugin != 0u)
        return BRIDGE_UI_BUSY;
    if (tops->bridge_arena) {
        const fsx_bridge_arena_t *br = tops->bridge_arena;
        if (__atomic_load_n(&br->rx_rd, __ATOMIC_RELAXED) !=
                __atomic_load_n(&br->rx_wr, __ATOMIC_ACQUIRE) ||
            __atomic_load_n(&br->tx_rd, __ATOMIC_RELAXED) !=
                __atomic_load_n(&br->tx_wr, __ATOMIC_ACQUIRE))
            return BRIDGE_UI_BUSY;
    }
    return BRIDGE_UI_READY;
}

static int sync_main_ram_status(void)
{
    if (!g_shost || !g_shost->tx_ops || !g_shost->tx_ops->bridge_active_ptr)
        return 0;
    int changed = 0;
    fsx_ui_id_t id;
    uint32_t have_ram_message = 1u;
    switch ((*g_shost->tx_ops->bridge_active_ptr >> 1) & 7u) {
    case FSX_TX_BRIDGE_RAM_RUNNING: id = FSX_UI_RAM_PRECHECK_RUNNING; break;
    case FSX_TX_BRIDGE_RAM_PASS: id = FSX_UI_RAM_PRECHECK_PASS; break;
    case FSX_TX_BRIDGE_RAM_FAIL: id = FSX_UI_RAM_PRECHECK_FAIL; break;
    case FSX_TX_BRIDGE_RAM_CORRUPT: id = FSX_UI_BRIDGE_RAM_CORRUPT; break;
    default: have_ram_message = 0u; id = FSX_UI_ERR_UNKNOWN; break;
    }
    if (have_ram_message != 0u) {
        const char *msg = ui_text(id);
        const volatile char *old = g_shost->fsx->status_msg;
        uint32_t i = 0u;
        while (i + 1u < sizeof(g_shost->fsx->status_msg) && msg[i] != '\0' && old[i] == msg[i])
            ++i;
        if (msg[i] != '\0' || old[i] != '\0') {
            set_status(msg);
            changed = 1;
        }
    }
    const uint32_t bridge_status = bridge_ui_status();
    if (bridge_status != g_last_bridge_status_sig) {
        g_last_bridge_status_sig = bridge_status;
        changed = 1;
    }
    return changed;
}

static void render_bridge_status(uint32_t target)
{
    char *line = (char *)g_shost->fsx->line;
    uint32_t n = 0u;
    uint32_t status = bridge_ui_status();
    uint16_t color = COLOR_CYAN;
    line[0] = '\0';
    append_text(line, &n, ui_text(FSX_UI_USB_CHANNEL));
    append_text(line, &n, ": ");
    if (status == BRIDGE_UI_CLOSED) {
        append_text(line, &n, ui_text(FSX_UI_BRIDGE_CLOSED));
        color = COLOR_MUTED;
    } else if (status == BRIDGE_UI_READY) {
        append_text(line, &n, ui_text(FSX_UI_BRIDGE_READY));
        color = COLOR_CYAN;
    } else if (status == BRIDGE_UI_BUSY) {
        append_text(line, &n, ui_text(FSX_UI_BRIDGE_BUSY));
        color = COLOR_YELLOW;
    } else {
        append_text(line, &n, ui_text(FSX_UI_BRIDGE_ERROR_CODE));
        append_dec(line, &n, status & 0xFFu);
        color = COLOR_ORANGE;
    }
    sh_draw_text_aa(target, 96, 30, line, color, FXF_SIZE_SMALL);
    g_last_bridge_status_sig = status;
}

static uint16_t blend_565_int(uint16_t dst, uint16_t src, uint8_t a)
{
    if (a == 0u) return dst;
    if (a == 255u) return safe_color(src);
    uint32_t inv = 255u - (uint32_t)a;
    uint32_t rr = (((dst >> 11) & 0x1Fu) * inv + ((src >> 11) & 0x1Fu) * (uint32_t)a + 128u) * 257u >> 16;
    uint32_t rg = (((dst >> 5) & 0x3Fu) * inv + ((src >> 5) & 0x3Fu) * (uint32_t)a + 128u) * 257u >> 16;
    uint32_t rb = ((dst & 0x1Fu) * inv + (src & 0x1Fu) * (uint32_t)a + 128u) * 257u >> 16;
    return safe_color((uint16_t)((rr << 11) | (rg << 5) | rb));
}

static void sh_fill_grad_v(uint32_t fb, uint32_t x, uint32_t y,
                           uint32_t w, uint32_t h, uint16_t top_c, uint16_t bot_c)
{
    if (g_shost && g_shost->fsx->vfp_enabled != 0u) {
        vfp_fill_grad_v(fb, x, y, w, h, top_c, bot_c);
        return;
    }
    if (x >= DISPLAY_W || y >= DISPLAY_H || w == 0u || h == 0u)
        return;
    if (w > DISPLAY_W - x) w = DISPLAY_W - x;
    if (h > DISPLAY_H - y) h = DISPLAY_H - y;
    uint32_t r0 = (top_c >> 11) & 0x1Fu, g0 = (top_c >> 5) & 0x3Fu, b0 = top_c & 0x1Fu;
    uint32_t r1 = (bot_c >> 11) & 0x1Fu, g1 = (bot_c >> 5) & 0x3Fu, b1 = bot_c & 0x1Fu;
    uint32_t den = (h > 1u) ? (h - 1u) : 1u;
    for (uint32_t row = 0u; row < h; ++row) {
        uint32_t rr = sh_u32_div(r0 * (den - row) + r1 * row, den);
        uint32_t rg = sh_u32_div(g0 * (den - row) + g1 * row, den);
        uint32_t rb = sh_u32_div(b0 * (den - row) + b1 * row, den);
        uint16_t col = safe_color((uint16_t)((rr << 11) | (rg << 5) | rb));
        g_shost->fill_rect(fb, x, y + row, w, 1u, col);
    }
}

static void sh_fill_rrect_aa(uint32_t fb, int32_t x, int32_t y,
                             int32_t w, int32_t h, int32_t r,
                             uint16_t color, uint8_t alpha)
{
    if (g_shost && g_shost->fsx->vfp_enabled != 0u) {
        vfp_fill_rrect_aa(fb, x, y, w, h, r, color, alpha);
        return;
    }
    if (w <= 0 || h <= 0 || alpha == 0u)
        return;
    int32_t x0 = (x < 0) ? 0 : x;
    int32_t y0 = (y < 0) ? 0 : y;
    int32_t x1 = (x + w > (int32_t)DISPLAY_W) ? (int32_t)DISPLAY_W : (x + w);
    int32_t y1 = (y + h > (int32_t)DISPLAY_H) ? (int32_t)DISPLAY_H : (y + h);
    if (x0 >= x1 || y0 >= y1)
        return;
    uint16_t *p = (uint16_t *)(uintptr_t)fb;
    for (int32_t py = y0; py < y1; ++py) {
        for (int32_t px = x0; px < x1; ++px)
            p[py * (int32_t)DISPLAY_W + px] = blend_565_int(p[py * (int32_t)DISPLAY_W + px], color, alpha);
    }
}

static void sh_fill_circle_aa(uint32_t fb, int32_t cx_q8, int32_t cy_q8,
                              int32_t r_q8, uint16_t color, uint8_t alpha)
{
    if (g_shost && g_shost->fsx->vfp_enabled != 0u) {
        vfp_fill_circle_aa(fb, cx_q8, cy_q8, r_q8, color, alpha);
        return;
    }
    int32_t cx = cx_q8 >> 8;
    int32_t cy = cy_q8 >> 8;
    int32_t r = r_q8 >> 8;
    if (r <= 0 || alpha == 0u)
        return;
    int32_t r2 = r * r;
    uint16_t *p = (uint16_t *)(uintptr_t)fb;
    for (int32_t dy = -r; dy <= r; ++dy) {
        int32_t py = cy + dy;
        if (py < 0 || py >= (int32_t)DISPLAY_H)
            continue;
        for (int32_t dx = -r; dx <= r; ++dx) {
            int32_t px = cx + dx;
            if (px < 0 || px >= (int32_t)DISPLAY_W)
                continue;
            if (dx * dx + dy * dy <= r2)
                p[py * (int32_t)DISPLAY_W + px] = blend_565_int(p[py * (int32_t)DISPLAY_W + px], color, alpha);
        }
    }
}

static void sh_frosted_rrect(uint32_t fb, int32_t x, int32_t y,
                             int32_t w, int32_t h, int32_t r,
                             uint16_t tint, uint8_t alpha)
{
    if (g_shost && g_shost->fsx->vfp_enabled != 0u) {
        vfp_frosted_rrect(fb, x, y, w, h, r, tint, alpha);
        return;
    }
    sh_fill_rrect_aa(fb, x, y, w, h, r, tint, alpha);
}

static void blit_icon_scaled_safe(uint32_t fb, int32_t dx, int32_t dy,
                                  int32_t dw, int32_t dh,
                                  const uint16_t *rgb, const uint8_t *a8,
                                  uint8_t global_alpha, int32_t corner_r,
                                  uint16_t brightness_q8)
{
    if (g_shost && g_shost->fsx->vfp_enabled != 0u) {
        vfp_blit_icon_scaled(fb, dx, dy, dw, dh, rgb, a8, global_alpha, corner_r, brightness_q8);
        return;
    }
    if (dw <= 0 || dh <= 0 || global_alpha == 0u)
        return;
    uint16_t *p = (uint16_t *)(uintptr_t)fb;
    for (int32_t ly = 0; ly < dh; ++ly) {
        int32_t py = dy + ly;
        if (py < 0 || py >= (int32_t)DISPLAY_H)
            continue;
        uint32_t sy = sh_u32_div((uint32_t)ly * FXA_ICON_H, (uint32_t)dh);
        if (sy >= FXA_ICON_H) sy = FXA_ICON_H - 1u;
        for (int32_t lx = 0; lx < dw; ++lx) {
            int32_t px = dx + lx;
            if (px < 0 || px >= (int32_t)DISPLAY_W)
                continue;
            uint32_t sx = sh_u32_div((uint32_t)lx * FXA_ICON_W, (uint32_t)dw);
            if (sx >= FXA_ICON_W) sx = FXA_ICON_W - 1u;
            uint32_t idx = sy * FXA_ICON_W + sx;
            uint8_t a = (uint8_t)(((uint32_t)a8[idx] * (uint32_t)global_alpha) / 255u);
            if (a != 0u)
                p[py * (int32_t)DISPLAY_W + px] = blend_565_int(p[py * (int32_t)DISPLAY_W + px], rgb[idx], a);
        }
    }
}

static uint32_t ascii_index(uint8_t ch)
{
    if (ch >= 0x20u && ch <= 0x7Eu)
        return (uint32_t)(ch - 0x20u);
    return 0u;
}

__attribute__((used))
__attribute__((noinline, used))
void draw_ascii_scale(uint32_t frame, int32_t x, int32_t y,
                      uint8_t ch, uint16_t color, uint32_t scale)
{
    const uint8_t *glyph = &ascii_glyphs[ascii_index(ch) * 16u];
    uint16_t c = safe_color(color);
    if (scale == 1u) {
        volatile uint16_t *fb = (volatile uint16_t *)(uintptr_t)frame;
        for (uint32_t row = 0u; row < 16u; ++row) {
            int32_t py = y + (int32_t)row;
            if (py < 0 || py >= (int32_t)DISPLAY_H)
                continue;
            uint8_t bits = glyph[row];
            for (uint32_t col = 0u; col < 8u; ++col) {
                if ((bits & (0x80u >> col)) != 0u) {
                    int32_t px = x + (int32_t)col;
                    if (px >= 0 && px < (int32_t)DISPLAY_W)
                        fb[(uint32_t)py * DISPLAY_W + (uint32_t)px] = c;
                }
            }
        }
        return;
    }
    for (uint32_t row = 0u; row < 16u; ++row) {
        uint8_t bits = glyph[row];
        for (uint32_t col = 0u; col < 8u; ++col) {
            if ((bits & (0x80u >> col)) != 0u) {
                int32_t px = x + (int32_t)(col * scale);
                int32_t py = y + (int32_t)(row * scale);
                if (px + (int32_t)scale > 0 && px < (int32_t)DISPLAY_W &&
                    py + (int32_t)scale > 0 && py < (int32_t)DISPLAY_H) {
                    uint32_t ux = (px < 0) ? 0u : (uint32_t)px;
                    uint32_t uy = (py < 0) ? 0u : (uint32_t)py;
                    g_shost->fill_rect(frame, ux, uy, scale, scale, c);
                }
            }
        }
    }
}

static void draw_han_cp_scale(uint32_t frame, int32_t x, int32_t y,
                              uint32_t cp, uint16_t color, uint32_t scale)
{
    static const char hex[] = "0123456789ABCDEF";
    uint32_t digits = (cp > 0xFFFFu) ? 6u : 4u;
    uint32_t w, h;
    uint16_t c = safe_color(color);
    if (scale == 0u) scale = 1u;
    w = (digits * 8u + 4u) * scale;
    h = 18u * scale;
    int32_t right = x + (int32_t)w - 1;
    int32_t bottom = y + (int32_t)h - 1;
    int32_t left_clip = x < 0 ? 0 : x;
    int32_t top_clip = y < 0 ? 0 : y;
    int32_t right_clip = right >= (int32_t)DISPLAY_W ? (int32_t)DISPLAY_W - 1 : right;
    int32_t bottom_clip = bottom >= (int32_t)DISPLAY_H ? (int32_t)DISPLAY_H - 1 : bottom;
    if (left_clip <= right_clip && top_clip <= bottom_clip) {
        g_shost->fill_rect(frame, (uint32_t)left_clip, (uint32_t)top_clip,
                           (uint32_t)(right_clip - left_clip + 1), 1u, c);
        g_shost->fill_rect(frame, (uint32_t)left_clip, (uint32_t)bottom_clip,
                           (uint32_t)(right_clip - left_clip + 1), 1u, c);
        g_shost->fill_rect(frame, (uint32_t)left_clip, (uint32_t)top_clip,
                           1u, (uint32_t)(bottom_clip - top_clip + 1), c);
        g_shost->fill_rect(frame, (uint32_t)right_clip, (uint32_t)top_clip,
                           1u, (uint32_t)(bottom_clip - top_clip + 1), c);
    }
    for (uint32_t i = 0u; i < digits; ++i) {
        uint32_t shift = (digits - i - 1u) * 4u;
        draw_ascii_scale(frame, x + (int32_t)((2u + i * 8u) * scale),
                         y + (int32_t)scale, (uint8_t)hex[(cp >> shift) & 0x0Fu], c, scale);
    }
}

static uint32_t decode_utf8_cp(const uint8_t **cursor)
{
    const uint8_t *p = *cursor;
    uint32_t cp, lead = p[0];
    if (lead < 0x80u) { *cursor = p + 1u; return lead; }
    if (lead >= 0xC2u && lead < 0xE0u && (p[1] & 0xC0u) == 0x80u) {
        *cursor = p + 2u;
        return ((lead & 0x1Fu) << 6) | (p[1] & 0x3Fu);
    }
    if (lead >= 0xE0u && lead < 0xF0u && (p[1] & 0xC0u) == 0x80u &&
        (p[2] & 0xC0u) == 0x80u) {
        cp = ((lead & 0x0Fu) << 12) | ((uint32_t)(p[1] & 0x3Fu) << 6) | (p[2] & 0x3Fu);
        if (cp >= 0x800u && !(cp >= 0xD800u && cp <= 0xDFFFu)) {
            *cursor = p + 3u;
            return cp;
        }
    }
    if (lead >= 0xF0u && lead <= 0xF4u && (p[1] & 0xC0u) == 0x80u &&
        (p[2] & 0xC0u) == 0x80u && (p[3] & 0xC0u) == 0x80u) {
        cp = ((lead & 0x07u) << 18) | ((uint32_t)(p[1] & 0x3Fu) << 12) |
             ((uint32_t)(p[2] & 0x3Fu) << 6) | (p[3] & 0x3Fu);
        *cursor = p + 4u;
        return cp;
    }
    *cursor = p + 1u;
    return 0xFFFDu;
}

static void sh_draw_utf8_scale(uint32_t frame, int32_t x, int32_t y,
                               const char *text, uint16_t color, uint32_t scale)
{
    const uint8_t *p = (const uint8_t *)text;
    if (!text) return;
    if (scale == 0u) scale = 1u;
    if (scale > 4u) scale = 4u;
    fsx_v3_font_service_t *fs = g_shost ? *g_shost->font_service_ptr : 0;
    if (fs && fs->draw_text) {
        fs->draw_text(frame, x, y, text, color, FXF_SIZE_SMALL, scale);
        return;
    }
    while (*p != 0u && x < (int32_t)DISPLAY_W) {
        uint32_t cp = decode_utf8_cp(&p);
        if (cp < 0x80u) {
            draw_ascii_scale(frame, x, y, (uint8_t)cp, color, scale);
            x += (int32_t)(8u * scale);
        } else {
            draw_han_cp_scale(frame, x, y, cp, color, scale);
            x += (int32_t)(((cp > 0xFFFFu ? 52u : 36u) * scale));
        }
    }
}

static void sh_draw_utf8(uint32_t frame, uint32_t x, uint32_t y,
                         const char *text, uint16_t color)
{
    sh_draw_utf8_scale(frame, (int32_t)x, (int32_t)y, text, color, 1u);
}

static uint32_t sh_measure_text_aa(const char *utf8, uint32_t size_id)
{
    if (!utf8) return 0u;
    fsx_v3_font_service_t *fs = g_shost ? *g_shost->font_service_ptr : 0;
    if (fs && fs->measure_text)
        return size_id == FXF_SIZE_LARGE
            ? fs->measure_text(utf8, FXF_SIZE_SMALL, 3u)
            : fs->measure_text(utf8, size_id, 1u);
    uint32_t scale = (size_id == FXF_SIZE_LARGE) ? 3u : 1u;
    uint32_t width = 0u;
    const uint8_t *p = (const uint8_t *)utf8;
    while (*p != 0u) {
        if (*p < 0x80u) {
            width += 8u * scale;
            ++p;
        } else {
            width += (((*p & 0xF8u) == 0xF0u) ? 52u : 36u) * scale;
            ++p;
            while ((*p & 0xC0u) == 0x80u) ++p;
        }
    }
    return width;
}

static void sh_draw_text_aa(uint32_t fb, int32_t x, int32_t y,
                            const char *utf8, uint16_t color, uint32_t size_id)
{
    if (!utf8) return;
    fsx_v3_font_service_t *fs = g_shost ? *g_shost->font_service_ptr : 0;
    if (fs && fs->draw_text) {
        fs->draw_text(fb, x, y, utf8, color,
                      (size_id == FXF_SIZE_LARGE) ? FXF_SIZE_SMALL : size_id,
                      (size_id == FXF_SIZE_LARGE) ? 3u : 1u);
        return;
    }
    sh_draw_utf8_scale(fb, x, y, utf8, color,
                       (size_id == FXF_SIZE_LARGE) ? 3u : 1u);
}

static void draw_text_aa_ellipsis(uint32_t fb, int32_t cx, int32_t y,
                                  int32_t max_w, const char *utf8,
                                  uint16_t color, uint32_t size_id)
{
    uint32_t full_w = sh_measure_text_aa(utf8, size_id);
    if ((int32_t)full_w <= max_w) {
        sh_draw_text_aa(fb, cx - (int32_t)(full_w / 2u), y, utf8, color, size_id);
        return;
    }
    char buf[40];
    uint32_t ell_w = sh_measure_text_aa("…", size_id);
    uint32_t limit = (max_w > (int32_t)ell_w) ? (uint32_t)(max_w - (int32_t)ell_w) : 0u;
    uint32_t cur_w = 0u, out_n = 0u;
    const uint8_t *p = (const uint8_t *)utf8;
    while (*p != 0u) {
        const uint8_t *prev = p;
        uint32_t cp = decode_utf8_cp(&p);
        uint32_t step_len = (uint32_t)(p - prev);
        if (step_len == 0u || step_len > 4u || out_n + step_len + 4u > sizeof(buf))
            break;
        char tmp[5];
        for (uint32_t k = 0u; k < step_len; ++k) tmp[k] = (char)prev[k];
        tmp[step_len] = '\0';
        uint32_t cw = sh_measure_text_aa(tmp, size_id);
        if (cur_w + cw > limit) break;
        for (uint32_t k = 0u; k < step_len; ++k) buf[out_n++] = tmp[k];
        cur_w += cw;
        (void)cp;
    }
    buf[out_n++] = (char)0xE2;
    buf[out_n++] = (char)0x80;
    buf[out_n++] = (char)0xA6;
    buf[out_n] = '\0';
    uint32_t w = sh_measure_text_aa(buf, size_id);
    sh_draw_text_aa(fb, cx - (int32_t)(w / 2u), y, buf, color, size_id);
}

static void draw_pill_btn(uint32_t fb, int32_t x, int32_t y,
                          int32_t w, int32_t h, uint16_t bg,
                          const char *label)
{
    sh_fill_rrect_aa(fb, x, y, w, h, 10, bg, 240u);
    uint32_t tw = sh_measure_text_aa(label, FXF_SIZE_SMALL);
    sh_draw_text_aa(fb, x + (w - (int32_t)tw) / 2, y + 6, label, COLOR_WHITE, FXF_SIZE_SMALL);
}

static uint32_t icon_cache_slot_for(uint32_t idx)
{
    return idx % ICON_CACHE_SLOTS;
}

static uint32_t icon_cache_primary_ready(uint32_t idx)
{
    uint32_t slot = icon_cache_slot_for(idx);
    return icon_cache_owner[slot] == idx &&
           !(icon_prefetch.app_index == idx && icon_prefetch.secondary_target == 0u);
}

/* GR0/GR1 stay active until the first committed GR2 frame. */
static uint32_t icon_secondary_area_is_desktop(void)
{
    return g_shost != 0 && g_shost->single_layer != 0 &&
           g_shost->anim_io_mode != 0 &&
           *g_shost->single_layer != 0u && *g_shost->anim_io_mode == 0u &&
           g_shost->fsx->swap_ready != 0u && g_shost->fsx->in_plugin == 0u &&
           g_shost->fsx->desktop_visible != 0u;
}

static uint32_t icon_secondary_ready(uint32_t idx)
{
    return idx < MAX_PLUGINS && icon_secondary_area_is_desktop() &&
           icon_secondary_valid[idx] != 0u;
}

static uint32_t icon_cache_is_ready(uint32_t idx)
{
    return icon_cache_primary_ready(idx) || icon_secondary_ready(idx);
}

static uint16_t *icon_rgb_ptr(uint32_t slot)
{
    return (uint16_t *)(uintptr_t)(ICON_RGB_CACHE_ADDR + slot * (FXA_ICON_PIXELS * 2u));
}

static uint8_t *icon_a8_ptr(uint32_t slot)
{
    return (uint8_t *)(uintptr_t)(ICON_A8_CACHE_ADDR + slot * FXA_ICON_PIXELS);
}

static uint8_t *icon_secondary_ptr(uint32_t idx)
{
    return (uint8_t *)(uintptr_t)(ICON_SECONDARY_CACHE_ADDR + idx * ICON_SECONDARY_ICON_BYTES);
}

static uint16_t *icon_rgb_for(uint32_t idx)
{
    if (icon_cache_primary_ready(idx))
        return icon_rgb_ptr(icon_cache_slot_for(idx));
    return (uint16_t *)(uintptr_t)icon_secondary_ptr(idx);
}

static uint8_t *icon_a8_for(uint32_t idx)
{
    if (icon_cache_primary_ready(idx))
        return icon_a8_ptr(icon_cache_slot_for(idx));
    return icon_secondary_ptr(idx) + FXA_ICON_PIXELS * 2u;
}

__attribute__((noinline, used))
uint32_t icon_secondary_invalidate(void)
{
    for (uint32_t i = 0u; i < MAX_PLUGINS; ++i)
        icon_secondary_valid[i] = 0u;
    icon_background_delay = 0u;
    icon_secondary_warmup = 0u;
    return 1u;
}

static void icon_secondary_copy_from_primary(uint32_t idx)
{
    if (!icon_secondary_area_is_desktop())
        return;
    uint32_t slot = icon_cache_slot_for(idx);
    uint8_t *dst = icon_secondary_ptr(idx);
    sh_copy_bytes(dst, (const volatile uint8_t *)icon_rgb_ptr(slot), FXA_ICON_PIXELS * 2u);
    sh_copy_bytes(dst + FXA_ICON_PIXELS * 2u,
                  (const volatile uint8_t *)icon_a8_ptr(slot), FXA_ICON_PIXELS);
    icon_secondary_valid[idx] = 1u;
}

static void icon_primary_copy_from_secondary(uint32_t idx)
{
    uint32_t slot = icon_cache_slot_for(idx);
    const uint8_t *src = icon_secondary_ptr(idx);
    uint32_t old_owner = icon_cache_owner[slot];
    if (old_owner != ICON_INDEX_INVALID && old_owner != idx &&
        icon_cache_primary_ready(old_owner) && g_shost->cached_icon_count &&
        *g_shost->cached_icon_count != 0u)
        --*g_shost->cached_icon_count;
    sh_copy_bytes((uint8_t *)icon_rgb_ptr(slot), (const volatile uint8_t *)src,
                  FXA_ICON_PIXELS * 2u);
    sh_copy_bytes((uint8_t *)icon_a8_ptr(slot),
                  (const volatile uint8_t *)(src + FXA_ICON_PIXELS * 2u), FXA_ICON_PIXELS);
    icon_cache_owner[slot] = idx;
    if (g_shost->cached_icon_count)
        ++*g_shost->cached_icon_count;
}

static void set_reject_reason_ex(const char *fname, const char *reason, uint32_t write_log)
{
    char buf[96];
    uint32_t pfx_len = 0u;
    const char *p = ui_text(FSX_UI_REJECT_PREFIX);
    while (*p != '\0' && pfx_len < 58u) buf[pfx_len++] = *p++;
    uint32_t n = pfx_len;
    for (uint32_t i = 0u; fname && fname[i] != '\0' && n < pfx_len + 22u; ++i)
        buf[n++] = fname[i];
    buf[n++] = ':';
    buf[n++] = ' ';
    uint32_t cut = n;
    uint32_t trunc = 0u;
    if (reason) {
        for (uint32_t i = 0u; reason[i] != '\0' && n < sizeof(buf) - 2u; ++i) {
            buf[n++] = reason[i];
            if (n <= 62u)
                cut = n;
            else
                trunc = 1u;
        }
    }
    if (trunc != 0u || n > 62u) {
        while (cut > 0u && ((uint8_t)buf[cut - 1u] & 0xC0u) == 0x80u)
            --cut;
        if (cut > 0u && ((uint8_t)buf[cut - 1u] & 0x80u) != 0u)
            --cut;
    }
    char saved = buf[cut];
    buf[cut] = '\0';
    sh_copy_cstr((char *)g_shost->fsx->reject_msg, buf, sizeof(g_shost->fsx->reject_msg));
    ++g_shost->fsx->rejected_count;
    if (write_log != 0u && g_shost->fsx->in_plugin == 0u && g_shost->fsx->in_anim == 0u &&
        *g_shost->anim_io_mode == 0u && g_shost->sd_is_mounted()) {
        buf[cut] = saved;
        buf[n] = '\0';
        g_shost->append_fsx_log("WARN", "E_APP_HDR", "SHELL", fname ? fname : "-", buf + pfx_len);
    }
}

#define set_reject_reason(fname, reason) set_reject_reason_ex((fname), (reason), 0u)

static uint32_t has_fxa_ext(const char *name)
{
    uint32_t len = 0u;
    while (len < 256u && name[len] != '\0')
        ++len;
    if (len == 256u)
        return 0u;
    if (len >= 4u && name[len - 4u] == '.' &&
        (name[len - 3u] == 'F' || name[len - 3u] == 'f') &&
        (name[len - 2u] == 'X' || name[len - 2u] == 'x') &&
        (name[len - 1u] == 'A' || name[len - 1u] == 'a'))
        return 1u;
    static const char suffix[] = ".ftx1app";
    if (len < sizeof(suffix) - 1u)
        return 0u;
    uint32_t start = len - (uint32_t)(sizeof(suffix) - 1u);
    for (uint32_t i = 0u; i < sizeof(suffix) - 1u; ++i) {
        char c = sh_ascii_tolower(name[start + i]);
        if (c != suffix[i])
            return 0u;
    }
    return 1u;
}

static uint32_t copy_filename(char *dst, const char *src, uint32_t capacity)
{
    uint32_t i = 0u;
    while (i + 1u < capacity && src[i] != '\0') {
        dst[i] = src[i];
        ++i;
    }
    if (src[i] != '\0')
        return 0u;
    dst[i] = '\0';
    return 1u;
}

static void build_fxa_path(char *out, const char *filename)
{
    uint32_t n = 0u;
    const char *p = app_dir_prefix;
    while (*p != '\0' && n < 60u)
        out[n++] = *p++;
    while (*filename != '\0' && n < 92u)
        out[n++] = *filename++;
    out[n] = '\0';
}

static uint32_t sh_file_size_and_rewind(void *fp, uint32_t *size_out)
{
    if (!fp || !size_out || CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, 2) != 0)
        return 0u;
    int32_t size = CALL(int32_t (*)(void *), FAT_FTELL)(fp);
    if (size < 0 || CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, 0) != 0)
        return 0u;
    *size_out = (uint32_t)size;
    return 1u;
}

static uint32_t sh_text_valid(const char *text, uint32_t capacity)
{
    if (!text || capacity == 0u || text[0] == '\0')
        return 0u;
    for (uint32_t i = 1u; i < capacity; ++i) {
        if (text[i] == '\0')
            return 1u;
    }
    return 0u;
}

static uint32_t validate_v3_app_header(const fsx_v3_app_header_t *h,
                                       uint32_t actual_file_size,
                                       const char **reason_out)
{
    if (!h || !reason_out) return 0u;
    *reason_out = "v3 app header";
    if (h->magic[0] != 'F' || h->magic[1] != 'X' ||
        h->magic[2] != 'V' || h->magic[3] != '3' ||
        h->format_version != FSX_V3_APP_FORMAT ||
        h->header_size != FSX_V3_APP_HEADER_BYTES ||
        h->abi_version != FSX_V3_ABI_VERSION)
        return 0u;
    {
        fsx_v3_app_header_t check;
        sh_copy_bytes((uint8_t *)&check, (const volatile uint8_t *)h, sizeof(check));
        uint32_t header_crc = check.header_crc32;
        check.header_crc32 = 0u;
        if (g_shost->crc32_ieee((const uint8_t *)&check, sizeof(check)) != header_crc) {
            *reason_out = "v3 header CRC";
            return 0u;
        }
    }
    if ((h->flags & ~FSX_V3_APP_FLAGS_SUPPORTED) != 0u ||
        (h->flags & FSX_V3_APP_FLAG_FIXED_LOAD) == 0u ||
        h->load_addr != FSX_V3_APP_LOAD_ADDR ||
        h->min_platform_version > FSX_V3_PLATFORM_VERSION ||
        (h->required_capabilities & ~((uint64_t)FSX_V3_CAPS_SUPPORTED)) != 0u) {
        *reason_out = "v3 flags/caps";
        return 0u;
    }
    *reason_out = "v3 image size";
    if (h->file_size != actual_file_size || h->file_size < FSX_V3_APP_HEADER_BYTES ||
        h->code_size == 0u || h->code_size > FSX_V3_APP_MAX_BYTES ||
        h->bss_size > FSX_V3_APP_MAX_BYTES - h->code_size ||
        h->entry_offset >= h->code_size || h->code_offset < FSX_V3_APP_HEADER_BYTES ||
        h->code_offset > h->file_size || h->code_size > h->file_size - h->code_offset ||
        h->language_bitmap != FSX_V3_LANG_BOTH ||
        !sh_text_valid(h->name_zh, sizeof(h->name_zh)) ||
        !sh_text_valid(h->name_en, sizeof(h->name_en)) ||
        !sh_text_valid(h->summary_zh, sizeof(h->summary_zh)) ||
        !sh_text_valid(h->summary_en, sizeof(h->summary_en)) ||
        h->font_flags != 0u)
        return 0u;
    for (uint32_t i = 0u; i < sizeof(h->reserved); ++i) {
        if (h->reserved[i] != 0u)
            return 0u;
    }
    if (h->icon_size == 0u) {
        if (h->icon_offset != 0u)
            return 0u;
    } else if (h->icon_size != 12304u || h->icon_offset < FSX_V3_APP_HEADER_BYTES ||
               h->icon_offset > h->file_size || h->icon_size > h->file_size - h->icon_offset ||
               (h->icon_offset < h->code_offset + h->code_size &&
                h->code_offset < h->icon_offset + h->icon_size)) {
        *reason_out = "v3 icon range";
        return 0u;
    }
    if (h->font_size == 0u) {
        if (h->font_offset != 0u || h->font_crc32 != 0u)
            return 0u;
    } else if (h->font_offset < FSX_V3_APP_HEADER_BYTES ||
               h->font_offset > h->file_size || h->font_size > h->file_size - h->font_offset ||
               h->font_size > FSX_FONT_SUPPLEMENT_MAX_BYTES ||
               (h->font_offset < h->code_offset + h->code_size &&
                h->code_offset < h->font_offset + h->font_size) ||
               (h->icon_size != 0u && h->font_offset < h->icon_offset + h->icon_size &&
                h->icon_offset < h->font_offset + h->font_size)) {
        *reason_out = "v3 font range";
        return 0u;
    }
    return 1u;
}

static uint32_t read_v3_app_header(void *fp, fsx_v3_app_header_t *header,
                                   const char **reason_out)
{
    uint32_t file_size = 0u;
    if (!sh_file_size_and_rewind(fp, &file_size) ||
        CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
            header, 1u, sizeof(*header), fp) != sizeof(*header)) {
        *reason_out = "short v3 header";
        return 0u;
    }
    return validate_v3_app_header(header, file_size, reason_out);
}

static uint32_t choose_v3_language(const fsx_v3_app_header_t *header,
                                   char display_name[32], uint32_t *selected)
{
    if (!header || !display_name || !selected)
        return 0u;
    *selected = (*g_shost->lang_platform == FSX_LANG_ZH) ? FSX_LANG_ZH : FSX_LANG_EN;
    const char *name = (*selected == FSX_LANG_ZH) ? header->name_zh : header->name_en;
    sh_copy_cstr(display_name, name, 32u);
    return 1u;
}

static uint32_t scan_v3_plugin_metadata(const fsx_v3_app_header_t *header,
                                        uint32_t file_size, const char *filename,
                                        plugin_entry_t *entry)
{
    const char *reason = "v3 app header";
    char display_name[32];
    uint32_t selected_lang = FSX_LANG_EN;
    if (!entry || !header ||
        !validate_v3_app_header(header, file_size, &reason)) {
        set_reject_reason(filename, reason);
        return 0u;
    }
    choose_v3_language(header, display_name, &selected_lang);
    for (uint32_t i = 0u; i < sizeof(*entry); ++i)
        ((uint8_t *)entry)[i] = 0u;
    sh_copy_cstr(entry->filename, filename, sizeof(entry->filename));
    sh_copy_cstr(entry->display_name, display_name, sizeof(entry->display_name));
    entry->code_size = header->code_size;
    entry->bss_size = header->bss_size;
    entry->icon_size = header->icon_size;
    entry->icon_offset = header->icon_offset;
    entry->language_bitmap = header->language_bitmap;
    entry->selected_lang = selected_lang;
    entry->version = FSX_V3_ABI_VERSION;
    entry->flags = (uint16_t)header->flags;
    entry->has_icon = (uint8_t)(header->icon_size != 0u);
    entry->valid = 1u;
    return 1u;
}

static void insert_sorted_plugin(const plugin_entry_t *entry, uint32_t *count,
                                uint32_t *overflow)
{
    uint32_t n = *count;
    uint32_t pos = 0u;
    while (pos < n) {
        if (sh_fname_cmp(entry->filename, plugins[pos].filename) < 0)
            break;
        ++pos;
    }
    if (n < MAX_PLUGINS) {
        for (uint32_t j = n; j > pos; --j)
            sh_copy_bytes((uint8_t *)&plugins[j],
                          (const volatile uint8_t *)&plugins[j - 1u], sizeof(plugin_entry_t));
        sh_copy_bytes((uint8_t *)&plugins[pos],
                      (const volatile uint8_t *)entry, sizeof(plugin_entry_t));
        *count = n + 1u;
    } else {
        ++*overflow;
        if (pos < MAX_PLUGINS) {
            for (uint32_t j = MAX_PLUGINS - 1u; j > pos; --j)
                sh_copy_bytes((uint8_t *)&plugins[j],
                              (const volatile uint8_t *)&plugins[j - 1u], sizeof(plugin_entry_t));
            sh_copy_bytes((uint8_t *)&plugins[pos],
                          (const volatile uint8_t *)entry, sizeof(plugin_entry_t));
        }
    }
}

__attribute__((noinline, used))
void scan_sd_plugins(void)
{
    void *dir;
    void *ent;
    uint32_t count = 0u;
    uint32_t ignored = 0u;

    icon_prefetch_cancel();
    (void)icon_secondary_invalidate();
    for (uint32_t i = 0u; i < ICON_CACHE_SLOTS; ++i) {
        icon_cache_owner[i] = ICON_INDEX_INVALID;
    }
    g_shost->fsx->plugin_count = 0u;
    g_shost->fsx->rejected_count = 0u;
    g_shost->fsx->reject_msg[0] = '\0';
    if (g_shost->cached_icon_count)
        *g_shost->cached_icon_count = 0u;
    for (uint32_t i = 0u; i < MAX_PLUGINS; ++i) {
        plugins[i].valid = 0u;
        plugins[i].has_icon = 0u;
    }
    g_shost->fsx->sd_mounted = g_shost->sd_is_mounted();
    if (!g_shost->fsx->sd_mounted) {
        g_shost->fsx->sd_status_code = 1u;
        g_shost->fsx->num_pages = 1u;
        g_shost->fsx->cur_page = 0u;
        g_selected_idx = ICON_INDEX_INVALID;
        set_status(ui_text(FSX_UI_ERR_SD_UNMOUNTED));
        return;
    }

    dir = CALL(void *(*)(const char *), FAT_OPENDIR)(app_dir_path);
    if (!dir) {
        g_shost->fsx->sd_status_code = 2u;
        g_shost->fsx->num_pages = 1u;
        g_shost->fsx->cur_page = 0u;
        g_selected_idx = ICON_INDEX_INVALID;
        set_status(ui_text(FSX_UI_SD_BUSY));
        return;
    }

    for (;;) {
        ent = CALL(void *(*)(void *), FAT_READDIR)(dir);
        if (!ent)
            break;
        uint32_t raw_ptr = *(const uint32_t *)ent;
        if (raw_ptr != 0u) {
            uint8_t attr = *(const uint8_t *)(uintptr_t)(raw_ptr + 0x0Bu);
            if ((attr & 0x18u) != 0u)
                continue;
        }
        const char *fname = (const char *)((const uint8_t *)ent + 0x0Au);
        if (!has_fxa_ext(fname))
            continue;
        char filename[64];
        if (copy_filename(filename, fname, sizeof(filename)) == 0u) {
            set_reject_reason(fname, ui_text(FSX_UI_FILENAME_TOO_LONG));
            continue;
        }
        char full_path[96];
        build_fxa_path(full_path, filename);
        void *fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(full_path, fopen_rb);
        if (!fp)
            continue;

        fsx_v3_app_header_t header;
        uint32_t header_got = CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
            &header, 1u, sizeof(header), fp);
        if (header_got < 4u) {
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            set_reject_reason(filename, ui_text(FSX_UI_FILE_HEADER_SHORT));
            continue;
        }
        if (sh_bytes_equal4(header.magic, "FXV3")) {
            plugin_entry_t candidate;
            uint32_t file_size = 0u;
            uint32_t accepted = 0u;
            uint32_t file_size_ready = 0u;
            if (header_got == sizeof(header)) {
                if (CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, 2) == 0) {
                    int32_t measured = CALL(int32_t (*)(void *), FAT_FTELL)(fp);
                    if (measured >= 0) {
                        file_size_ready = 1u;
                        file_size = (uint32_t)measured;
                        accepted = scan_v3_plugin_metadata(&header, file_size, filename, &candidate);
                    }
                }
            }
            if (header_got == sizeof(header) && file_size_ready == 0u)
                set_reject_reason(filename, "FXV3 file size");
            if (accepted == 0u && header_got != sizeof(header))
                set_reject_reason(filename, ui_text(FSX_UI_FILE_HEADER_SHORT));
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            if (accepted != 0u)
                insert_sorted_plugin(&candidate, &count, &ignored);
            continue;
        }
        if (sh_bytes_equal4(header.magic, "FXP2")) {
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            set_reject_reason(filename, ui_text(FSX_UI_V2_UNSUPPORTED));
            continue;
        }
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        if (sh_bytes_equal4(header.magic, "FXA1"))
            set_reject_reason(filename, ui_text(FSX_UI_V1_UNSUPPORTED));
        else
            set_reject_reason(filename, ui_text(FSX_UI_ERR_MAGIC));
    }
    (void)CALL(int32_t (*)(void *), FAT_CLOSEDIR)(dir);

    g_shost->fsx->plugin_count = count;
    g_shost->fsx->num_pages = (count <= FIRST_PAGE_APPS) ? 1u :
                    1u + ((count - FIRST_PAGE_APPS + ICONS_PER_PAGE - 1u) / ICONS_PER_PAGE);
    if (g_shost->fsx->cur_page >= g_shost->fsx->num_pages)
        g_shost->fsx->cur_page = g_shost->fsx->num_pages - 1u;
    launcher_sync_selection(0u);

    if (ignored > 0u) {
        char status[48];
        uint32_t sn = 0u;
        status[0] = '\0';
        append_text(status, &sn, ui_text(FSX_UI_IGNORED_PREFIX));
        append_dec(status, &sn, ignored);
        append_text(status, &sn, ui_text((ignored == 1u) ? FSX_UI_IGNORED_APP_SUFFIX
                                                         : FSX_UI_IGNORED_APPS_SUFFIX));
        g_shost->fsx->sd_status_code = 0u;
        set_status(status);
        char detail[48];
        uint32_t dn = 0u;
        detail[0] = '\0';
        append_text(detail, &dn, "ignored=");
        append_dec(detail, &dn, ignored);
        append_text(detail, &dn, " max=40");
        g_shost->append_fsx_log("WARN", "E_APP_LIMIT", "SHELL", app_dir_path, detail);
    } else if (count == 0u) {
        g_shost->fsx->sd_status_code = 3u;
        set_status(ui_text(FSX_UI_NO_APPS));
    } else {
        g_shost->fsx->sd_status_code = 0u;
        set_status(ui_text(FSX_UI_SD_READY));
    }
}

static int32_t page_app_index(uint32_t page, uint32_t slot)
{
    if (page == 0u && slot == 0u)
        return -2;
    uint32_t idx = (page == 0u) ? slot - 1u :
                   FIRST_PAGE_APPS + (page - 1u) * ICONS_PER_PAGE + slot;
    return (idx < g_shost->fsx->plugin_count) ? (int32_t)idx : -1;
}

static uint32_t page_for_app_index(uint32_t idx)
{
    if (idx < FIRST_PAGE_APPS)
        return 0u;
    return 1u + sh_u32_div(idx - FIRST_PAGE_APPS, ICONS_PER_PAGE);
}

static uint32_t first_app_index_on_page(uint32_t page)
{
    if (page == 0u)
        return 0u;
    return FIRST_PAGE_APPS + (page - 1u) * ICONS_PER_PAGE;
}

static uint32_t icon_prefetch_page_for_order(uint32_t order)
{
    uint32_t page_count = g_shost->fsx->num_pages ? g_shost->fsx->num_pages : 1u;
    uint32_t current = g_shost->fsx->cur_page;
    uint32_t next = current + 1u;
    uint32_t previous = (current != 0u) ? current - 1u : ICON_INDEX_INVALID;

    if (next < page_count) {
        if (order == 0u)
            return next;
        --order;
    }
    if (previous != ICON_INDEX_INVALID) {
        if (order == 0u)
            return previous;
        --order;
    }
    for (uint32_t page = 0u; page < page_count; ++page) {
        if (page == current || page == next || page == previous)
            continue;
        if (order == 0u)
            return page;
        --order;
    }
    return current;
}

static void launcher_sync_selection(uint32_t keep_page)
{
    uint32_t count = g_shost->fsx->plugin_count;
    if (count == 0u) {
        g_selected_idx = ICON_INDEX_INVALID;
        return;
    }
    if (g_selected_idx == ICON_INDEX_INVALID)
        g_selected_idx = first_app_index_on_page(g_shost->fsx->cur_page);
    if (g_selected_idx >= count)
        g_selected_idx = count - 1u;
    if (keep_page != 0u) {
        if (page_for_app_index(g_selected_idx) != g_shost->fsx->cur_page) {
            uint32_t first = first_app_index_on_page(g_shost->fsx->cur_page);
            g_selected_idx = (first < count) ? first : (count - 1u);
        }
    } else {
        uint32_t page = page_for_app_index(g_selected_idx);
        uint32_t num_pages = g_shost->fsx->num_pages ? g_shost->fsx->num_pages : 1u;
        if (page >= num_pages)
            page = num_pages - 1u;
        g_shost->fsx->cur_page = page;
    }
}

static void launcher_beep(uint32_t type, uint32_t force)
{
    if (!g_shost || !g_shost->tx_ops || !g_shost->tx_ops->beep_send)
        return;
    if (g_shost->tx_ops->struct_size <
        offsetof(fsx_tx_host_ops_t, beep_send) + sizeof(g_shost->tx_ops->beep_send))
        return;
    uint32_t now_ticks = g_shost->fsx->uptime_ticks;
    if (force == 0u && (uint32_t)(now_ticks - g_last_beep_ticks) < 6u)
        return;
    g_last_beep_ticks = now_ticks;
    (void)g_shost->tx_ops->beep_send(type);
}

static void launcher_enter_desktop_input(void)
{
    (void)g_shost->poll_encoder(FSX_ENC_SUB_DIAL);
    (void)g_shost->poll_encoder(FSX_ENC_FUNC);
    if (g_shost->legacy_api && g_shost->legacy_api->pop_key_event) {
        uint16_t kcode = 0u;
        uint8_t ksub = 0u;
        while (g_shost->legacy_api->pop_key_event(&kcode, &ksub) != 0u) {
        }
    }
    g_sub_dial_held = 0u;
}

static uint32_t app_is_on_current_page(uint32_t idx)
{
    for (uint32_t slot = 0u; slot < DESKTOP_SLOTS; ++slot)
        if (page_app_index(g_shost->fsx->cur_page, slot) == (int32_t)idx)
            return 1u;
    return 0u;
}

static uint32_t icon_page_has_pending(void)
{
    for (uint32_t slot = 0u; slot < DESKTOP_SLOTS; ++slot) {
        int32_t item = page_app_index(g_shost->fsx->cur_page, slot);
        if (item >= 0 && plugins[item].valid != 0u && plugins[item].has_icon != 0u &&
            icon_cache_is_ready((uint32_t)item) == 0u)
            return 1u;
    }
    return 0u;
}

static uint32_t icon_prefetch_step(void);

static void preload_current_page_icons_sync(void)
{
    if (!g_shost || !g_shost->sd_is_mounted || g_shost->sd_is_mounted() == 0u)
        return;
    uint32_t max_steps = DESKTOP_SLOTS * 4u + 4u;
    icon_prefetch_chunk_limit = FXA_ICON_PIXELS * 2u;
    icon_prefetch_sync_mode = 1u;
    while (icon_page_has_pending() != 0u && max_steps-- > 0u)
        (void)icon_prefetch_step();
    icon_prefetch_sync_mode = 0u;
    icon_prefetch_chunk_limit = ICON_PREFETCH_CHUNK_BYTES;
}

static void desktop_recover_resources(void)
{
    if (!g_shost || !g_shost->sd_is_mounted || g_shost->sd_is_mounted() == 0u)
        return;
    fsx_v3_font_service_t *fs = *g_shost->font_service_ptr;
    uint32_t font_ok = 0u;
    if (fs && fs->struct_size >= sizeof(*fs) && fs->recover_system)
        font_ok = fs->recover_system();
    if (font_ok == 0u ||
        (*g_shost->lang_platform == FSX_LANG_ZH && g_shost->fsx->font_atlas_ok == 0u)) {
        g_shost->load_sd_font_atlas();
    }
    preload_current_page_icons_sync();
}

static int32_t shell_set_desktop_idle(uint32_t idle, uint32_t wait_until_sent)
{
    const fsx_tx_host_ops_t *ops = g_shost ? g_shost->tx_ops : NULL;
    if (!ops || ops->struct_size < offsetof(fsx_tx_host_ops_t, desktop_idle_set) +
                                      sizeof(ops->desktop_idle_set) ||
        !ops->desktop_idle_set)
        return 0;
    return ops->desktop_idle_set(idle, wait_until_sent);
}

static void finish_plugin_exit_prepare(void)
{
    fsx_v3_font_service_t *fs = *g_shost->font_service_ptr;
    if (fs && fs->unmount_supplement)
        fs->unmount_supplement();
    /* Ensure FONT.FXF is never left in plugin_fds and closed without zeroing g_font.system.file. */
    if (fs && fs->struct_size >= offsetof(fsx_v3_font_service_t, suspend_file) + sizeof(fs->suspend_file) &&
        fs->suspend_file)
        (void)fs->suspend_file();

    *g_shost->v3_app_active = 0u;
    *g_shost->v3_canvas_acquired = 0u;
    *g_shost->lang_plugin = *g_shost->lang_platform;
    (void)shell_set_desktop_idle(1u, 0u);
}

static void finish_plugin_exit_recover(void)
{
    *g_shost->enc_claim_mask = 0u;
    *g_shost->key_ring_head = 0u;
    *g_shost->key_ring_tail = 0u;
    for (uint32_t i = 0u; i < 5u; ++i)
        g_shost->enc_accum[i] = 0;
    *g_shost->back_pressed = 0u;
    *g_shost->back_pending = 0u;
    *g_shost->back_grace_ticks = 0u;
    if (g_shost->struct_size >= offsetof(fsx_shell_host_t, key_passthrough_mask) + sizeof(g_shost->key_passthrough_mask)) {
        if (g_shost->back_mode)
            *g_shost->back_mode = 0u;
        if (g_shost->key_passthrough_mask)
            *g_shost->key_passthrough_mask = 0u;
    }
    *g_shost->capture_pending = 0u;
    *g_shost->capture_deferred_shown = 0u;
    *g_shost->capture_toast_ticks = 0u;
    *g_shost->capture_toast_saved = 0u;
    *g_shost->capture_toast_fb = 0u;
    (void)icon_secondary_invalidate();
    g_shost->fsx->active_plugin_footprint = 0u;
    g_shost->fsx->in_plugin = 0u;
    g_shost->fsx->in_anim = 0u;
    g_shost->fsx->touch_down = 0u;
    g_shost->fsx->pressed_slot = -1;
    g_shost->fsx->down_slot = -1;
    g_shost->fsx->down_btn = 0u;
    g_shost->fsx->launch_idx = 0u;
    if (g_shost->active_app_filename)
        g_shost->active_app_filename[0] = '\0';
    g_shost->pool_reset();
    desktop_recover_resources();
}

static void icon_prefetch_clear(void)
{
    icon_prefetch.fp = 0;
    icon_prefetch.app_index = ICON_INDEX_INVALID;
    icon_prefetch.cache_slot = ICON_INDEX_INVALID;
    icon_prefetch.secondary_target = 0u;
    icon_prefetch.secondary_copy = 0u;
    icon_prefetch.data_offset = 0u;
    icon_prefetch.crc_state = 0u;
    icon_prefetch.expected_crc = 0u;
}

static void icon_prefetch_cancel(void)
{
    if (icon_prefetch.fp)
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(icon_prefetch.fp);
    if (icon_prefetch.app_index != ICON_INDEX_INVALID &&
        icon_prefetch.secondary_target == 0u &&
        icon_prefetch.cache_slot < ICON_CACHE_SLOTS &&
        icon_cache_owner[icon_prefetch.cache_slot] == icon_prefetch.app_index) {
        icon_cache_owner[icon_prefetch.cache_slot] = ICON_INDEX_INVALID;
    }
    icon_prefetch_clear();
}

static uint32_t icon_prefetch_fail(const char *reason)
{
    uint32_t idx = icon_prefetch.app_index;
    uint32_t slot = icon_prefetch.cache_slot;
    uint32_t secondary_target = icon_prefetch.secondary_target;
    if (icon_prefetch.fp)
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(icon_prefetch.fp);
    if (secondary_target == 0u && slot < ICON_CACHE_SLOTS && icon_cache_owner[slot] == idx) {
        icon_cache_owner[slot] = ICON_INDEX_INVALID;
    }
    if (idx < g_shost->fsx->plugin_count) {
        plugins[idx].has_icon = 0u;
        set_reject_reason(plugins[idx].filename, reason);
    }
    icon_prefetch_clear();
    return (secondary_target == 0u && idx < g_shost->fsx->plugin_count) ? idx + 1u : 0u;
}

static uint32_t icon_prefetch_begin(uint32_t idx, uint32_t secondary_target)
{
    char full_path[96];
    fxa_icon_header_t icon_header;
    build_fxa_path(full_path, plugins[idx].filename);
    void *fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(full_path, fopen_rb);
    if (!fp) {
        plugins[idx].has_icon = 0u;
        set_reject_reason(plugins[idx].filename, "v3 icon open");
        return (secondary_target == 0u) ? idx + 1u : 0u;
    }
    icon_prefetch_io_this_step = 1u;
    if (plugins[idx].icon_size == 0u ||
        CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp,
            (int32_t)plugins[idx].icon_offset, 0) != 0 ||
        CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
            &icon_header, 1u, sizeof(icon_header), fp) != sizeof(icon_header) ||
        icon_header.magic != FXA_ICON_MAGIC_U32 || icon_header.width != FXA_ICON_W ||
        icon_header.height != FXA_ICON_H || icon_header.format != FXA_ICON_FMT_RGB565_A8) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        plugins[idx].has_icon = 0u;
        set_reject_reason(plugins[idx].filename, "v3 icon CRC/header");
        return (secondary_target == 0u) ? idx + 1u : 0u;
    }

    uint32_t cache_slot = ICON_INDEX_INVALID;
    if (secondary_target == 0u) {
        cache_slot = icon_cache_slot_for(idx);
        uint32_t old_owner = icon_cache_owner[cache_slot];
        if (old_owner != ICON_INDEX_INVALID && old_owner != idx &&
            icon_cache_primary_ready(old_owner) && g_shost->cached_icon_count &&
            *g_shost->cached_icon_count != 0u)
            --*g_shost->cached_icon_count;
        icon_cache_owner[cache_slot] = idx;
    }
    icon_prefetch.fp = fp;
    icon_prefetch.app_index = idx;
    icon_prefetch.cache_slot = cache_slot;
    icon_prefetch.secondary_target = secondary_target;
    icon_prefetch.secondary_copy = (secondary_target != 0u ||
                                    icon_secondary_area_is_desktop()) ? 1u : 0u;
    icon_prefetch.data_offset = 0u;
    icon_prefetch.crc_state = 0xFFFFFFFFu;
    icon_prefetch.expected_crc = icon_header.icon_crc32;
    return 0u;
}

/* Read one bounded image block per idle loop; page turns fill their visible page synchronously. */
__attribute__((noinline, used))
uint32_t icon_prefetch_step(void)
{
    icon_prefetch_io_this_step = 0u;
    if (!g_shost->sd_is_mounted()) {
        if (icon_prefetch.fp)
            icon_prefetch_cancel();
        return 0u;
    }
    if (icon_prefetch.fp) {
        uint32_t visible = app_is_on_current_page(icon_prefetch.app_index);
        if ((icon_prefetch.secondary_target == 0u && !visible) ||
            (icon_prefetch.secondary_target != 0u &&
             !icon_secondary_area_is_desktop()))
            icon_prefetch_cancel();
    }
    if (!icon_prefetch.fp) {
        for (uint32_t slot = 0u; slot < DESKTOP_SLOTS; ++slot) {
            int32_t item = page_app_index(g_shost->fsx->cur_page, slot);
            if (item < 0 || plugins[item].valid == 0u || plugins[item].has_icon == 0u)
                continue;
            uint32_t idx = (uint32_t)item;
            if (icon_cache_primary_ready(idx))
                continue;
            if (icon_secondary_ready(idx)) {
                icon_primary_copy_from_secondary(idx);
                /* Secondary pixels were already drawn on the page; this copy is invisible. */
                return 0u;
            }
            return icon_prefetch_begin(idx, 0u);
        }
        if (icon_secondary_warmup != 0u) {
            --icon_secondary_warmup;
            return 0u;
        }
        if (!icon_secondary_area_is_desktop())
            return 0u;
        uint32_t delay_limit = (icon_prefetch_background_mode != 0u) ?
                               ICON_BACKGROUND_DELAY_LOOPS : ICON_BACKGROUND_DIRECT_DELAY_LOOPS;
        if (++icon_background_delay < delay_limit)
            return 0u;
        icon_background_delay = 0u;
        uint32_t page_count = g_shost->fsx->num_pages ? g_shost->fsx->num_pages : 1u;
        for (uint32_t order = 0u; order < page_count; ++order) {
            uint32_t page = icon_prefetch_page_for_order(order);
            for (uint32_t slot = 0u; slot < DESKTOP_SLOTS; ++slot) {
                int32_t item = page_app_index(page, slot);
                if (item < 0 || plugins[item].valid == 0u || plugins[item].has_icon == 0u)
                    continue;
                uint32_t idx = (uint32_t)item;
                if (icon_secondary_ready(idx))
                    continue;
                if (icon_cache_primary_ready(idx)) {
                    icon_secondary_copy_from_primary(idx);
                    return 0u;
                }
                return icon_prefetch_begin(idx, 1u);
            }
        }
        return 0u;
    }

    uint32_t remain = FXA_ICON_DATA_BYTES - icon_prefetch.data_offset;
    uint32_t chunk_limit = icon_prefetch_chunk_limit;
    if (icon_prefetch_sync_mode == 0u && icon_prefetch_background_mode != 0u &&
        icon_prefetch.secondary_target != 0u)
        chunk_limit = ICON_BACKGROUND_CHUNK_BYTES;
    uint32_t chunk = (remain > chunk_limit) ? chunk_limit : remain;
    uint8_t *dst;
    if (icon_prefetch.secondary_target != 0u) {
        dst = icon_secondary_ptr(icon_prefetch.app_index) + icon_prefetch.data_offset;
    } else if (icon_prefetch.data_offset < FXA_ICON_PIXELS * 2u) {
        dst = (uint8_t *)icon_rgb_ptr(icon_prefetch.cache_slot) + icon_prefetch.data_offset;
    } else {
        dst = icon_a8_ptr(icon_prefetch.cache_slot) +
              (icon_prefetch.data_offset - FXA_ICON_PIXELS * 2u);
    }
    icon_prefetch_io_this_step = 1u;
    uint32_t got = CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
        dst, 1u, chunk, icon_prefetch.fp);
    if (got != chunk)
        return icon_prefetch_fail("v3 icon short read");
    icon_prefetch.crc_state = g_shost->crc32_update(icon_prefetch.crc_state, dst, chunk);
    if (icon_prefetch.secondary_target == 0u && icon_prefetch.secondary_copy != 0u)
        sh_copy_bytes(icon_secondary_ptr(icon_prefetch.app_index) + icon_prefetch.data_offset,
                      (const volatile uint8_t *)dst, chunk);
    icon_prefetch.data_offset += chunk;
    if (icon_prefetch.data_offset == FXA_ICON_DATA_BYTES) {
        uint32_t redraw_index = (icon_prefetch.secondary_target == 0u) ?
                                icon_prefetch.app_index + 1u : 0u;
        if (~icon_prefetch.crc_state != icon_prefetch.expected_crc)
            return icon_prefetch_fail("v3 icon CRC/header");
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(icon_prefetch.fp);
        if (icon_prefetch.secondary_copy != 0u)
            icon_secondary_valid[icon_prefetch.app_index] = 1u;
        if (icon_prefetch.secondary_target == 0u && g_shost->cached_icon_count)
            ++*g_shost->cached_icon_count;
        icon_prefetch_clear();
        return redraw_index;
    }
    return 0u;
}

__attribute__((noinline, used))
static void render_launcher(uint32_t target);
static void icon_rect_for(uint32_t idx, int32_t *ox, int32_t *oy);
__attribute__((noinline, used))
void draw_about_screen(uint32_t page);

static void draw_default_icon(uint32_t fb, int32_t x, int32_t y, int32_t sz,
                              uint32_t seed, uint8_t alpha)
{
    uint16_t bg = ((seed & 1u) == 0u) ? 0x1A6Bu : 0x1B09u;
    uint16_t acc = ((seed & 1u) == 0u) ? COLOR_CYAN : COLOR_GREEN;
    int32_t rad = sz / 4;
    if (rad < 4) rad = 4;
    sh_fill_rrect_aa(fb, x, y, sz, sz, rad, bg, alpha);
    sh_fill_circle_aa(fb, (x + sz / 2) * 256, (y + sz / 2) * 256,
                      (sz * 3 / 10) * 256, acc, (uint8_t)((uint32_t)alpha * 2u / 3u));
    sh_fill_circle_aa(fb, (x + sz / 2) * 256, (y + sz / 2) * 256,
                      (sz / 7) * 256, COLOR_WHITE, alpha);
}

static uint16_t desktop_background_color_at(uint32_t row)
{
    const uint16_t top = 0x0843u;
    const uint16_t bottom = 0x10E7u;
    const uint32_t den = DISPLAY_H - 1u;
    if (row >= DISPLAY_H)
        row = DISPLAY_H - 1u;
    uint32_t r0 = (top >> 11) & 0x1Fu, g0 = (top >> 5) & 0x3Fu, b0 = top & 0x1Fu;
    uint32_t r1 = (bottom >> 11) & 0x1Fu, g1 = (bottom >> 5) & 0x3Fu, b1 = bottom & 0x1Fu;
    uint32_t r = sh_u32_div(r0 * (den - row) + r1 * row, den);
    uint32_t g = sh_u32_div(g0 * (den - row) + g1 * row, den);
    uint32_t b = sh_u32_div(b0 * (den - row) + b1 * row, den);
    return (uint16_t)((r << 11) | (g << 5) | b);
}

__attribute__((noinline, used))
void draw_icon_placeholder(uint32_t fb, int32_t x, int32_t y, int32_t sz)
{
    uint32_t row = (y + sz / 2 < 0) ? 0u : (uint32_t)(y + sz / 2);
    sh_fill_rrect_aa(fb, x, y, sz, sz, sz / 4,
                     desktop_background_color_at(row), 255u);
}

__attribute__((noinline, used))
void animate_launch_zoom(uint32_t idx, uint32_t reverse)
{
    int32_t ix = 0, iy = 0;
    const uint32_t steps = 7u;
    icon_rect_for(idx, &ix, &iy);

    fsu_host_poll(0u, 0u);
    g_shost->fsx->in_anim = 1u;
    for (uint32_t s = 0u; s <= steps; ++s) {
        uint32_t q16 = 0u;
        if (g_shost->fsx->vfp_enabled != 0u) {
            vfp_ease_in_out_q16(s, steps, &q16);
        } else {
            q16 = (s * 65536u) / steps;
        }
        if (reverse != 0u)
            q16 = 65536u - q16;

        int32_t rx = ix + ((0 - ix) * (int32_t)q16) / 65536;
        int32_t ry = iy + ((0 - iy) * (int32_t)q16) / 65536;
        int32_t rw = 64 + ((800 - 64) * (int32_t)q16) / 65536;
        int32_t rh = 64 + ((480 - 64) * (int32_t)q16) / 65536;
        int32_t rr = 16 - (16 * (int32_t)q16) / 65536;
        uint8_t icon_a = (uint8_t)(255u - (q16 * 160u) / 65536u);

        uint32_t fb = OFFSCREEN_B0_ADDR;
        render_launcher(fb);
        sh_fill_rrect_aa(fb, rx, ry, rw, rh, rr, COLOR_CARD, 240u);
        int32_t isz = 64 + (64 * (int32_t)q16) / 65536;
        int32_t icx = rx + (rw - isz) / 2;
        int32_t icy = ry + (rh - isz) / 2;
        if (plugins[idx].has_icon != 0u && icon_cache_is_ready(idx)) {
            blit_icon_scaled_safe(fb, icx, icy, isz, isz,
                                  icon_rgb_for(idx), icon_a8_for(idx),
                                  icon_a, 14, 256u);
        } else {
            draw_default_icon(fb, icx, icy, isz, idx, icon_a);
        }
        g_shost->present_buffer_ex(OFFSCREEN_B0_ADDR, 0u, DISPLAY_H, 0u);
        g_shost->delay_ticks(1);
    }
    g_shost->fsx->in_anim = 0u;
}

static void record_launch_failure(uint32_t idx, const char *status_msg, const char *detail)
{
    g_shost->fsx->sd_status_code = 4u;
    set_status(status_msg);
    set_reject_reason_ex(plugins[idx].filename, detail, 1u);
}

static void launch_v3_plugin_with_anim(uint32_t idx, void *fp)
{
    static const char s_rt_mod_zh[] = "运行时模块错误";
    static const char s_rtos_zh[] = "RTOS 资源不足";
    static const char s_full_zh[] = "任务槽已满";
    static const char s_mem_zh[] = "内存不足";
    static const char s_fail_zh[] = "启动失败";
    fsx_v3_app_header_t header;
    fsx_v3_host_t host;
    const char *reason = "v3 app header";
    char display_name[32];
    uint32_t selected_lang = FSX_LANG_EN;
    int32_t app_rc;
    uint8_t desktop_idle_sync_failed = 0u;
    fsx_v3_font_service_t *fs = *g_shost->font_service_ptr;
    uint32_t zh = (g_shost->fsx->font_atlas_ok != 0u &&
                   *g_shost->lang_platform == FSX_LANG_ZH) ? 1u : 0u;
    if (!read_v3_app_header(fp, &header, &reason) ||
        !choose_v3_language(&header, display_name, &selected_lang) ||
        selected_lang != plugins[idx].selected_lang ||
        header.language_bitmap != plugins[idx].language_bitmap) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        record_launch_failure(idx, ui_text(FSX_UI_FXA_HEADER), reason);
        return;
    }
    if (*g_shost->module_loaded == 0u) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        const char *en = "Runtime module err";
        record_launch_failure(idx, zh ? s_rt_mod_zh : en, en);
        return;
    }

    animate_launch_zoom(idx, 0u);
    if (CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(
            fp, (int32_t)header.code_offset, 0) != 0 ||
        CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
            (void *)(uintptr_t)FSX_V3_APP_LOAD_ADDR, 1u, header.code_size, fp) != header.code_size) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        animate_launch_zoom(idx, 1u);
        record_launch_failure(idx, ui_text(FSX_UI_READ_INCOMPLETE), "v3 read short");
        return;
    }
    if (g_shost->crc32_ieee((const uint8_t *)(uintptr_t)FSX_V3_APP_LOAD_ADDR, header.code_size) !=
        header.payload_crc32) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        animate_launch_zoom(idx, 1u);
        record_launch_failure(idx, ui_text(FSX_UI_CRC_FAILED), "v3 CRC mismatch");
        return;
    }
    if (header.bss_size != 0u) {
        volatile uint8_t *bss = (volatile uint8_t *)(uintptr_t)(FSX_V3_APP_LOAD_ADDR + header.code_size);
        for (uint32_t i = 0u; i < header.bss_size; ++i)
            bss[i] = 0u;
    }
    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(
        (void *)(uintptr_t)FSX_V3_APP_LOAD_ADDR, header.code_size + header.bss_size);
    CALL(void (*)(uint32_t, uint32_t), CACHE_INV_ICACHE)(0u, 0u);
    __asm__ volatile("dsb sy\n\tisb" ::: "memory");

    (void)icon_secondary_invalidate();
    g_shost->pool_reset();
    if (header.font_size != 0u) {
        uint32_t font_ok = (header.font_size <= FSX_FONT_SUPPLEMENT_MAX_BYTES &&
                            fs && fs->mount_supplement &&
                            fs->mount_supplement(
                                fp, header.font_offset, header.font_size,
                                header.font_crc32) != 0u) ? 1u : 0u;
        if (font_ok == 0u) {
            uint32_t too_big = (header.font_size > FSX_FONT_SUPPLEMENT_MAX_BYTES) ? 1u : 0u;
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            animate_launch_zoom(idx, 1u);
            record_launch_failure(idx,
                                  ui_text(too_big ? FSX_UI_SUPPLEMENT_FONT_LIMIT
                                                  : FSX_UI_SUPPLEMENT_FONT_ERR),
                                  too_big ? "font >12K" : "font err");
            return;
        }
    }
    (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    fp = 0;

    g_shost->fsx->active_plugin_footprint = header.code_size + header.bss_size;
    g_shost->fsx->last_launch_idx = idx;
    if (g_shost->active_app_filename)
        sh_copy_cstr(g_shost->active_app_filename, plugins[idx].filename, 64u);
    fsu_host_poll(0u, 0u);
    g_shost->fsx->in_plugin = 1u;
    *g_shost->enc_claim_mask = 0u;
    *g_shost->back_pressed = 0u;
    *g_shost->back_pending = 0u;
    *g_shost->back_grace_ticks = 0u;
    if (g_shost->struct_size >= offsetof(fsx_shell_host_t, key_passthrough_mask) + sizeof(g_shost->key_passthrough_mask)) {
        if (g_shost->back_mode)
            *g_shost->back_mode = 0u;
        if (g_shost->key_passthrough_mask)
            *g_shost->key_passthrough_mask = 0u;
    }
    *g_shost->key_ring_head = 0u;
    *g_shost->key_ring_tail = 0u;
    *g_shost->lang_plugin = selected_lang;
    *g_shost->v3_canvas_acquired = 0u;
    *g_shost->v3_app_active = 1u;
    for (uint32_t i = 0u; i < sizeof(host); ++i)
        ((uint8_t *)&host)[i] = 0u;
    host.struct_size = sizeof(host);
    host.abi_version = FSX_V3_ABI_VERSION;
    host.capabilities_low = FSX_V3_CAPS_SUPPORTED;
    host.capabilities_high = 0u;
    host.selected_language = selected_lang;
    host.app_footprint = header.code_size + header.bss_size;
    host.legacy = g_shost->legacy_api;
    host.app_header = &header;
    host.kernel_task_ids = g_shost->kernel_task_ids;
    host.present_canvas = g_shost->v3_present_canvas;
    host.screenshot_request = g_shost->v3_screenshot_request;
    host.app_file = 0;
    host.kernel_sem_id = g_shost->kernel_sem_id;
    host.log_event = g_shost->append_fsx_log;
    host.tx_ops = g_shost->tx_ops;
    if (g_shost->struct_size >= offsetof(fsx_shell_host_t, sd_ftell) + sizeof(g_shost->sd_ftell)) {
        host.kernel_flg_ids = g_shost->kernel_flg_ids;
        host.kernel_sem_ids = g_shost->kernel_sem_ids;
        host.vfp_state = g_shost->vfp_state;
        host.set_back_mode = g_shost->set_back_mode;
        host.set_key_passthrough = g_shost->set_key_passthrough;
        host.sd_mkdir = g_shost->sd_mkdir;
        host.sd_remove = g_shost->sd_remove;
        host.sd_rename = g_shost->sd_rename;
        host.sd_ftell = g_shost->sd_ftell;
    }
    if (g_shost->struct_size >= offsetof(fsx_shell_host_t, get_radio_live_valid) +
                                    sizeof(g_shost->get_radio_live_valid)) {
        host.get_radio_update_ms = g_shost->get_radio_update_ms;
        host.get_radio_live_valid = g_shost->get_radio_live_valid;
    }
    if (g_shost->struct_size >= offsetof(fsx_shell_host_t, sd_rmdir) + sizeof(g_shost->sd_rmdir))
        host.sd_rmdir = g_shost->sd_rmdir;
    if (g_shost->struct_size >= offsetof(fsx_shell_host_t, heartbeat_tick) + sizeof(g_shost->heartbeat_tick))
        host.heartbeat_tick = g_shost->heartbeat_tick;
    if (g_shost->struct_size >= offsetof(fsx_shell_host_t, sd_move) + sizeof(g_shost->sd_move))
        host.sd_move = g_shost->sd_move;
    uint32_t app_entry_addr = FSX_V3_APP_LOAD_ADDR + header.entry_offset;
    if ((header.flags & FSX_V3_APP_FLAG_THUMB_ENTRY) != 0u)
        app_entry_addr |= 1u;
    if (shell_set_desktop_idle(0u, 1u) != 0) {
        app_rc = fsx_v3_module_entry(
            &host, app_entry_addr,
            (uint32_t)header.required_capabilities,
            (uint32_t)(header.required_capabilities >> 32), selected_lang);
    } else {
        desktop_idle_sync_failed = 1u;
        app_rc = -1;
    }
    finish_plugin_exit_prepare();
    if (g_shost->close_all_plugin_fds() == 0u)
        g_shost->render_exit_and_shutdown();
    g_shost->audiocap_disarm();
    if (g_shost->tx_ops && g_shost->tx_ops->force_stop_all)
        g_shost->tx_ops->force_stop_all();
    finish_plugin_exit_recover();
    animate_launch_zoom(idx, 1u);
    if (desktop_idle_sync_failed) {
        record_launch_failure(idx, zh ? s_fail_zh : "Launch failed", "MAIN link busy before app start");
    } else if (app_rc < 0) {
        const char *st_zh = s_fail_zh;
        const char *en = "Launch failed";
        if (app_rc == FSX_V3_E_UNSUPPORTED) {
            st_zh = s_rtos_zh;
            en = "RTOS unavailable";
        } else if (app_rc == FSX_V3_E_FULL) {
            st_zh = s_full_zh;
            en = "Task slots full";
        } else if (app_rc == FSX_V3_E_INVALID) {
            st_zh = s_rt_mod_zh;
            en = "Runtime module err";
        } else if (app_rc == FSX_V3_E_BUSY || app_rc == FSX_V3_E_RANGE) {
            st_zh = s_mem_zh;
            en = "Out of memory";
        }
        record_launch_failure(idx, zh ? st_zh : en, en);
    } else {
        set_status(ui_text(FSX_UI_PLUGIN_RETURNED));
    }
}

__attribute__((used))
__attribute__((noinline, used))
void launch_plugin_with_anim(uint32_t idx)
{
    char full_path[96];
    char magic[4];
    void *fp;
    uint32_t got;
    if (idx >= g_shost->fsx->plugin_count || !plugins[idx].valid) return;
    build_fxa_path(full_path, plugins[idx].filename);
    fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(full_path, fopen_rb);
    if (!fp) { g_shost->fsx->sd_status_code = 2u; set_status(ui_text(FSX_UI_SD_BUSY)); return; }
    got = CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(magic, 1u, 4u, fp);
    (void)CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, 0);
    if (got == 4u && sh_bytes_equal4(magic, "FXV3")) {
        launch_v3_plugin_with_anim(idx, fp);
        return;
    }
    (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    const char *status_msg;
    const char *detail;
    if (got == 4u && sh_bytes_equal4(magic, "FXA1")) {
        status_msg = ui_text(FSX_UI_V1_UNSUPPORTED);
        detail = status_msg;
    } else if (got == 4u && sh_bytes_equal4(magic, "FXP2")) {
        status_msg = ui_text(FSX_UI_V2_UNSUPPORTED);
        detail = status_msg;
    } else {
        status_msg = ui_text(FSX_UI_FXA_HEADER);
        detail = ui_text(FSX_UI_ERR_MAGIC);
    }
    record_launch_failure(idx, status_msg, detail);
}

static const char *mode_label(uint8_t m)
{
    switch (m) {
    case 0x00u: return "LSB";
    case 0x01u: return "USB";
    case 0x02u: return "CW-L";
    case 0x03u: return "CW-U";
    case 0x04u: return "AM";
    case 0x05u: return "AM-N";
    case 0x06u: return "FM";
    case 0x07u: return "FM-N";
    case 0x08u: return "DATA-L";
    case 0x09u: return "DATA-U";
    case 0x0Au: return "DATA-FM";
    case 0x0Bu: return "D-FM-N";
    case 0x0Cu: return "RTTY-L";
    case 0x0Du: return "RTTY-U";
    case 0x0Eu: return "PSK";
    case 0x11u: return "DN";
    case 0x12u: return "VW";
    case 0x13u: return "DW";
    default:    return "UNK";
    }
}

static void append_freq(char *line, uint32_t *n, uint32_t hz)
{
    static const uint32_t pow10[6] = {100000u, 10000u, 1000u, 100u, 10u, 1u};
    uint32_t mhz = sh_u32_div(hz, 1000000u);
    uint32_t rem = hz - mhz * 1000000u;
    append_dec(line, n, mhz);
    append_char(line, n, '.');
    for (uint32_t i = 0u; i < 6u; ++i) {
        uint32_t d = 0u;
        while (rem >= pow10[i]) {
            rem -= pow10[i];
            ++d;
        }
        append_char(line, n, (char)('0' + d));
    }
}

static uint32_t radio_state_sig(void)
{
    fsx_radio_state_t rs;
    (void)g_shost->get_radio_state(&rs);
    return rs.main_freq_hz ^ (rs.sub_freq_hz << 1) ^
           ((uint32_t)rs.main_mode << 16) ^ ((uint32_t)rs.main_s_cal << 24) ^
           (rs.tx_active << 31);
}

static void icon_rect_for_slot(uint32_t slot, int32_t *ox, int32_t *oy)
{
    uint32_t col = slot % DESKTOP_COLS;
    uint32_t row = slot / DESKTOP_COLS;
    *ox = 48 + (int32_t)col * 160;
    *oy = 106 + (int32_t)row * 176;
}

static void icon_rect_for(uint32_t idx, int32_t *ox, int32_t *oy)
{
    uint32_t slot = (idx < FIRST_PAGE_APPS) ? idx + 1u : (idx - FIRST_PAGE_APPS) % ICONS_PER_PAGE;
    icon_rect_for_slot(slot, ox, oy);
}

__attribute__((used))
__attribute__((noinline, used))
int32_t launcher_slot_item(uint32_t page, uint32_t slot)
{
    if (page == 0u && slot == 0u)
        return -2;
    uint32_t idx = (page == 0u) ? slot - 1u : FIRST_PAGE_APPS + (page - 1u) * ICONS_PER_PAGE + slot;
    return (idx < g_shost->fsx->plugin_count) ? (int32_t)idx : -1;
}

static void fill_desktop_bg_rect(uint32_t fb, int32_t x, int32_t y, int32_t w, int32_t h)
{
    if (w <= 0 || h <= 0)
        return;
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > (int32_t)DISPLAY_W) w = (int32_t)DISPLAY_W - x;
    if (y + h > (int32_t)DISPLAY_H) h = (int32_t)DISPLAY_H - y;
    if (w <= 0 || h <= 0)
        return;
    if (g_shost->fsx->vfp_enabled != 0u) {
        vfp_fill_grad_v_slice(fb, (uint32_t)x, (uint32_t)y, (uint32_t)w, (uint32_t)h,
                              0x0843u, 0x10E7u, DISPLAY_H);
        return;
    }
    for (int32_t row = 0; row < h; ++row)
        g_shost->fill_rect(fb, (uint32_t)x, (uint32_t)(y + row), (uint32_t)w, 1u,
                           desktop_background_color_at((uint32_t)(y + row)));
}

static void render_launcher_app_icon(uint32_t target, uint32_t slot, uint32_t idx)
{
    int32_t ix = 0, iy = 0;
    icon_rect_for_slot(slot, &ix, &iy);
    int32_t is_pressed = (g_shost->fsx->pressed_slot == (int32_t)slot) ? 1 : 0;
    int32_t is_selected = (g_shost->fsx->plugin_count > 0u && g_selected_idx == idx) ? 1 : 0;
    int32_t sz = is_selected ? (is_pressed ? 48 : 52) : (is_pressed ? 56 : 64);
    int32_t dx = ix + (64 - sz) / 2;
    int32_t dy = iy + (64 - sz) / 2;
    uint16_t bright = is_pressed ? 210u : 256u;

    if (is_selected != 0) {
        uint16_t ring_col = is_pressed ? COLOR_WHITE : COLOR_CYAN;
        sh_fill_rrect_aa(target, ix, iy, 64, 64, 18, ring_col, 255u);
    } else {
        sh_fill_rrect_aa(target, dx + 2, dy + 6, sz, sz, 18, 0x0841u, 95u);
    }
    if (plugins[idx].has_icon != 0u) {
        if (icon_cache_is_ready(idx)) {
            blit_icon_scaled_safe(target, dx, dy, sz, sz,
                                  icon_rgb_for(idx), icon_a8_for(idx), 255u, 16, bright);
        } else {
            draw_icon_placeholder(target, dx, dy, sz);
        }
    } else {
        draw_default_icon(target, dx, dy, sz, idx, is_pressed ? 215u : 255u);
    }
}

__attribute__((used))
__attribute__((noinline, used))
int32_t hit_test_grid(int32_t tx, int32_t ty)
{
    if (tx < 0 || tx >= (int32_t)DISPLAY_W || ty < 88 || ty >= 440)
        return -1;
    uint32_t col = (uint32_t)tx / (DISPLAY_W / DESKTOP_COLS);
    uint32_t row = (uint32_t)(ty - 88) / 176u;
    if (col >= DESKTOP_COLS || row >= DESKTOP_ROWS)
        return -1;
    uint32_t slot = row * DESKTOP_COLS + col;
    return (launcher_slot_item(g_shost->fsx->cur_page, slot) >= 0 ||
            (g_shost->fsx->cur_page == 0u && slot == 0u)) ? (int32_t)slot : -1;
}

static void render_top_strip(uint32_t target)
{
    char *line = (char *)g_shost->fsx->line;
    fsx_radio_state_t rs;
    uint32_t n;

    (void)g_shost->get_radio_state(&rs);

    sh_frosted_rrect(target, 12, 6, 776, 38, 14, 0x218Au, 155u);
    sh_draw_text_aa(target, 24, 15, "FTX-1", COLOR_CYAN, FXF_SIZE_MEDIUM);

    n = 0u; line[0] = '\0';
    if (g_shost->fsx->swap_ready != 0u) {
        append_text(line, &n, (const char *)g_shost->fsx->status_msg);
        append_text(line, &n, " | SPL:");
        if (g_shost->fsx->splash_result == 0u) append_text(line, &n, ui_text(FSX_UI_SD_SHORT));
        else append_text(line, &n, ui_text(FSX_UI_BUILTIN_SHORT));
        append_text(line, &n, " | ");
        append_dec(line, &n, g_shost->pool_avail() / 1024u);
        append_text(line, &n, ui_text(FSX_UI_POOL_K));
        sh_draw_text_aa(target, 96, 17, line, COLOR_WHITE, FXF_SIZE_SMALL);

        draw_pill_btn(target, 424, 10, 104, 30, 0x04E9u, ui_text(FSX_UI_RETURN_RADIO));
    } else {
        append_text(line, &n, (const char *)g_shost->fsx->status_msg);
        append_text(line, &n, " | SPL:");
        if (g_shost->fsx->splash_result == 0u) append_text(line, &n, ui_text(FSX_UI_SD_SHORT));
        else append_text(line, &n, ui_text(FSX_UI_BUILTIN_SHORT));
        append_text(line, &n, " | VFP:");
        append_text(line, &n, g_shost->fsx->vfp_enabled ? ui_text(FSX_UI_ON) : ui_text(FSX_UI_OFF));
        append_text(line, &n, " | ");
        append_dec(line, &n, g_shost->pool_avail() / 1024u);
        append_text(line, &n, "K | ");
        append_dec(line, &n, g_shost->fsx->last_fps);
        append_text(line, &n, ui_text(FSX_UI_FPS));
        sh_draw_text_aa(target, 96, 17, line, COLOR_WHITE, FXF_SIZE_SMALL);
    }

    render_bridge_status(target);
    draw_pill_btn(target, 536, 10, 86, 30, 0x066Cu, ui_text(FSX_UI_REFRESH));
    draw_pill_btn(target, 632, 10, 146, 30, 0xE224u, ui_text(FSX_UI_EXIT_REBOOT));

    if (g_shost->fsx->num_pages > 1u) {
        n = 0u; line[0] = '\0';
        append_dec(line, &n, g_shost->fsx->cur_page + 1u);
        append_char(line, &n, '/');
        append_dec(line, &n, g_shost->fsx->num_pages);
        sh_draw_text_aa(target, 382, 17, line, COLOR_CYAN, FXF_SIZE_SMALL);
    }

    sh_frosted_rrect(target, 12, 50, 776, 28, 11, 0x1927u, 145u);
    if (g_shost->fsx->reject_msg[0] != '\0') {
        sh_draw_text_aa(target, 24, 56, (const char *)g_shost->fsx->reject_msg, COLOR_ORANGE, FXF_SIZE_SMALL);
    } else {
        n = 0u; line[0] = '\0';
        append_text(line, &n, ui_text(FSX_UI_MAIN));
        append_freq(line, &n, rs.main_freq_hz);
        append_text(line, &n, " ");
        append_text(line, &n, mode_label(rs.main_mode));
        append_text(line, &n, ui_text(FSX_UI_S_METER));
        append_dec(line, &n, rs.main_s_cal);
        append_text(line, &n, "  |  SUB ");
        append_freq(line, &n, rs.sub_freq_hz);
        append_text(line, &n, " ");
        append_text(line, &n, mode_label(rs.sub_mode));
        append_text(line, &n, rs.tx_active ? ui_text(FSX_UI_TX) : ui_text(FSX_UI_RX));
        sh_draw_text_aa(target, 24, 56, line, COLOR_YELLOW, FXF_SIZE_SMALL);
    }
}

__attribute__((noinline, used))
static void render_launcher(uint32_t target)
{
    char *line = (char *)g_shost->fsx->line;
    uint32_t n;
    fsx_v3_font_service_t *fs = *g_shost->font_service_ptr;

    if (*g_shost->launcher_font_prepared == 0u && fs && fs->prewarm_text) {
        for (uint32_t slot = 0u; slot < DESKTOP_SLOTS; ++slot) {
            int32_t item = page_app_index(g_shost->fsx->cur_page, slot);
            if (item >= 0 && plugins[item].valid != 0u)
                (void)fs->prewarm_text(plugins[item].display_name, FXF_SIZE_SMALL);
        }
        draw_about_screen(UINT32_MAX);
        *g_shost->launcher_font_prepared = 1u;
    }

    sh_fill_grad_v(target, 0u, 0u, DISPLAY_W, DISPLAY_H, 0x0843u, 0x10E7u);
    render_top_strip(target);

    for (uint32_t slot = 0u; slot < DESKTOP_SLOTS; ++slot) {
        int32_t item = launcher_slot_item(g_shost->fsx->cur_page, slot);
        if (item == -1)
            continue;
        int32_t ix = 0, iy = 0;
        icon_rect_for_slot(slot, &ix, &iy);
        uint32_t is_about = item == -2;
        uint32_t idx = (item >= 0) ? (uint32_t)item : 0u;
        int32_t is_pressed = (g_shost->fsx->pressed_slot == (int32_t)slot) ? 1 : 0;
        int32_t sz = is_pressed ? 56 : 64;
        int32_t dx = is_pressed ? ix + 4 : ix;
        int32_t dy = is_pressed ? iy + 4 : iy;

        if (is_about != 0u) {
            sh_fill_rrect_aa(target, dx + 2, dy + 6, sz, sz, 18, 0x0841u, 95u);
            draw_default_icon(target, dx, dy, sz, 0xA80u, is_pressed ? 215u : 255u);
            sh_draw_text_aa(target, dx + 23, dy + 6, "i", COLOR_WHITE, FXF_SIZE_LARGE);
            draw_text_aa_ellipsis(target, ix + 32, iy + 76, 132,
                                  ui_text(FSX_UI_ABOUT_LABEL),
                                  is_pressed ? COLOR_CYAN : COLOR_WHITE, FXF_SIZE_SMALL);
        } else {
            int32_t is_selected = (g_shost->fsx->plugin_count > 0u && g_selected_idx == idx) ? 1 : 0;
            render_launcher_app_icon(target, slot, idx);
            draw_text_aa_ellipsis(target, ix + 32, iy + 76, 132,
                                  plugins[idx].display_name,
                                  (is_pressed || is_selected) ? COLOR_CYAN : COLOR_WHITE, FXF_SIZE_SMALL);
            if (is_selected != 0)
                sh_fill_rrect_aa(target, ix + 16, iy + 96, 32, 3, 1,
                                 is_pressed ? COLOR_WHITE : COLOR_CYAN, 255u);
        }
    }

    uint32_t pages = g_shost->fsx->num_pages ? g_shost->fsx->num_pages : 1u;
    n = 0u; line[0] = '\0';
    append_text(line, &n, pages > 1u ? ui_text(FSX_UI_PAGE_MULTI_HELP) : ui_text(FSX_UI_PAGE_SINGLE_HELP));
    append_text(line, &n, g_shost->fsx->font_atlas_ok ? ui_text(FSX_UI_FONT_AA) : ui_text(FSX_UI_FONT_BUILTIN));
    append_text(line, &n, " | ");
    append_text(line, &n, ui_text(FSX_UI_STACK));
    append_text(line, &n, g_shost->fsx->stack_ok ? ui_text(FSX_UI_STACK_OK) : ui_text(FSX_UI_STACK_OVERFLOW));
    sh_draw_text_aa(target, 104, 452, line, COLOR_MUTED, FXF_SIZE_SMALL);
}

static void render_and_present_launcher(uint32_t top_only)
{
    uint32_t t0 = g_shost->pmccntr_read();
    uint32_t fb = OFFSCREEN_B0_ADDR;

    if (top_only != 0u) {
        fill_desktop_bg_rect(fb, 0, 0, (int32_t)DISPLAY_W, (int32_t)DESKTOP_TOP_STRIP_HEIGHT);
        render_top_strip(fb);
        g_shost->present_buffer_ex(OFFSCREEN_B0_ADDR, 0u, DESKTOP_TOP_STRIP_HEIGHT, 1u);
    } else {
        render_launcher(fb);
        g_shost->present_buffer_ex(OFFSCREEN_B0_ADDR, 0u, DISPLAY_H, 1u);
        /* Start using FB1 only after the first desktop frame has been presented. */
        if (g_shost->fsx->desktop_visible == 0u)
            icon_secondary_warmup = ICON_SECONDARY_WARMUP_FRAMES;
        g_shost->fsx->desktop_visible = 1u;
    }

    uint32_t dt = g_shost->pmccntr_read() - t0;
    if (dt > 0u) {
        g_shost->fsx->last_render_ticks = dt;
        g_shost->fsx->last_render_us = sh_u32_div(dt * 1000u, 5879u);
        g_shost->fsx->last_fps = sh_u32_div(PMCCNTR_HZ, dt);
    }
}

static void render_and_present_launcher_icon(uint32_t idx)
{
    uint32_t t0 = g_shost->pmccntr_read();
    for (uint32_t slot = 0u; slot < DESKTOP_SLOTS; ++slot) {
        if (launcher_slot_item(g_shost->fsx->cur_page, slot) != (int32_t)idx)
            continue;
        int32_t ix = 0, iy = 0;
        icon_rect_for_slot(slot, &ix, &iy);
        fill_desktop_bg_rect(OFFSCREEN_B0_ADDR, ix - ICON_SLOT_DIRTY_TOP_PAD,
                             iy - ICON_SLOT_DIRTY_TOP_PAD, 80, ICON_SLOT_DIRTY_HEIGHT);
        render_launcher_app_icon(OFFSCREEN_B0_ADDR, slot, idx);
        g_shost->present_buffer_ex(OFFSCREEN_B0_ADDR,
                                   (uint32_t)(iy - ICON_SLOT_DIRTY_TOP_PAD),
                                   ICON_SLOT_DIRTY_HEIGHT, 1u);
        uint32_t dt = g_shost->pmccntr_read() - t0;
        if (dt > 0u) {
            g_shost->fsx->last_render_ticks = dt;
            g_shost->fsx->last_render_us = sh_u32_div(dt * 1000u, 5879u);
            g_shost->fsx->last_fps = sh_u32_div(PMCCNTR_HZ, dt);
        }
        return;
    }
}

static uint32_t about_language_index(void)
{
    return (g_shost->fsx->font_atlas_ok != 0u && *g_shost->lang_platform == FSX_LANG_ZH)
               ? FSX_ABOUT_LANG_ZH : FSX_ABOUT_LANG_EN;
}

static uint32_t about_page_from_touch_swipe(uint32_t page, int32_t start_y, int32_t end_y)
{
    if (start_y - end_y >= 48 && page + 1u < FSX_ABOUT_PAGE_COUNT)
        return page + 1u;
    if (end_y - start_y >= 48 && page != 0u)
        return page - 1u;
    return page;
}

static void draw_about_line(uint32_t fb, const char *text, uint32_t *y, uint16_t color)
{
    char row[192];
    uint32_t n = 0u;
    const uint8_t *p = (const uint8_t *)text;
    while (*p != 0u && *p != '\n') {
        uint32_t bytes = (*p < 0x80u) ? 1u : ((*p & 0xE0u) == 0xC0u) ? 2u :
                         ((*p & 0xF0u) == 0xE0u) ? 3u : ((*p & 0xF8u) == 0xF0u) ? 4u : 1u;
        uint32_t avail = 1u;
        while (avail < bytes && p[avail] != 0u && p[avail] != '\n')
            ++avail;
        bytes = avail;
        if (n + bytes >= sizeof(row)) {
            if (n != 0u) {
                row[n] = '\0';
                sh_draw_text_aa(fb, 36, (int32_t)*y, row, color, FXF_SIZE_SMALL);
                *y += 21u;
                n = 0u;
            }
            if (bytes >= sizeof(row))
                bytes = 1u;
        }
        for (uint32_t i = 0u; i < bytes; ++i)
            row[n + i] = (char)p[i];
        row[n + bytes] = '\0';
        if (n != 0u && sh_measure_text_aa(row, FXF_SIZE_SMALL) > 728u) {
            row[n] = '\0';
            sh_draw_text_aa(fb, 36, (int32_t)*y, row, color, FXF_SIZE_SMALL);
            *y += 21u;
            n = 0u;
        }
        for (uint32_t i = 0u; i < bytes; ++i)
            row[n++] = (char)p[i];
        row[n] = '\0';
        p += bytes;
    }
    if (n != 0u) {
        sh_draw_text_aa(fb, 36, (int32_t)*y, row, color, FXF_SIZE_SMALL);
        *y += 21u;
    }
}

__attribute__((noinline, used))
void draw_about_screen(uint32_t page)
{
    uint32_t fb = OFFSCREEN_B0_ADDR;
    uint32_t prewarm_only = (page == UINT32_MAX);
    uint32_t lang = about_language_index();
    uint32_t y = 88u;
    char text[1536];
    fsx_v3_font_service_t *fs = *g_shost->font_service_ptr;
    if (prewarm_only != 0u)
        page = 0u;
    fsx_about_blob_t blob = fsx_about_pages[lang][page];
    uint32_t text_size = fsx_about_decode(&blob, text, sizeof(text));
    if (text_size != 0u && fs && fs->prewarm_text)
        (void)fs->prewarm_text(text, FXF_SIZE_SMALL);
    sh_fill_grad_v(fb, 0u, 0u, DISPLAY_W, DISPLAY_H, 0x0843u, 0x10E7u);
    sh_frosted_rrect(fb, 12, 6, 776, 38, 14, 0x218Au, 155u);
    sh_draw_text_aa(fb, 24, 15, "FSX v3", COLOR_CYAN, FXF_SIZE_MEDIUM);
    char page_id[12];
    uint32_t pi = 0u;
    append_dec(page_id, &pi, page + 1u);
    append_char(page_id, &pi, '/');
    append_dec(page_id, &pi, FSX_ABOUT_PAGE_COUNT);
    sh_draw_text_aa(fb, 736, 16, page_id, COLOR_WHITE, FXF_SIZE_SMALL);

    if (text_size == 0u) {
        sh_draw_text_aa(fb, 36, 96, ui_text(FSX_UI_ERR_UNKNOWN), COLOR_RED, FXF_SIZE_MEDIUM);
    } else {
        uint32_t line_no = 0u;
        const char *p = text;
        while (*p != '\0' && y < 398u) {
            char line[192];
            uint32_t n = 0u;
            while (p[n] != '\0' && p[n] != '\n' && n + 1u < sizeof(line))
                ++n;
            for (uint32_t i = 0u; i < n; ++i)
                line[i] = p[i];
            line[n] = '\0';
            if (page == 0u && line_no > 0u) {
                uint32_t used = n;
                if (line_no == 1u) {
                    append_char(line, &used, ' ');
                    append_text(line, &used, "FSX v3.1.9");
                } else if (line_no == 2u) {
                    append_char(line, &used, ' ');
                    append_text(line, &used, FSX_BUILD_DATE);
                } else if (line_no == 3u) {
                    append_char(line, &used, ' ');
                    for (uint32_t i = 0u; i < 8u && g_shost->fsx->about_sfl_hash[i] != '\0'; ++i)
                        append_char(line, &used, g_shost->fsx->about_sfl_hash[i]);
                } else if (line_no == 4u) {
                    append_char(line, &used, ' ');
                    append_text(line, &used, lang == FSX_ABOUT_LANG_ZH ? "简体中文" : "English");
                }
            }
            draw_about_line(fb, line, &y, (line_no == 0u) ? COLOR_CYAN : COLOR_WHITE);
            ++line_no;
            p += n;
            if (*p == '\n') ++p;
        }
    }

    sh_draw_text_aa(fb, 36, 424,
                    lang == FSX_ABOUT_LANG_ZH ? "按 BACK 返回" : "Press BACK to return",
                    COLOR_CYAN, FXF_SIZE_SMALL);
    if (prewarm_only != 0u)
        return;
    g_shost->present_buffer_ex(OFFSCREEN_B0_ADDR, 0u, DISPLAY_H, 1u);
}

static void load_about_sfl_hash(void)
{
    sh_copy_cstr(g_shost->fsx->about_sfl_hash, ui_text(FSX_UI_ABOUT_HASH_UNAVAILABLE),
                 sizeof(g_shost->fsx->about_sfl_hash));
    if (!g_shost->sd_is_mounted())
        return;
    void *fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(about_build_id_path, fopen_rb);
    if (!fp)
        return;
    char hash[65];
    uint32_t got = CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
        hash, 1u, 64u, fp);
    (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    if (got != 64u)
        return;
    hash[64] = '\0';
    for (uint32_t i = 0u; i < 64u; ++i) {
        char c = hash[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')))
            return;
    }
    sh_copy_cstr(g_shost->fsx->about_sfl_hash, hash, sizeof(g_shost->fsx->about_sfl_hash));
}

static void run_about_application(void)
{
    uint32_t page = 0u;
    load_about_sfl_hash();
    int32_t touch_start_y = 0, touch_last_y = 0;
    uint32_t touch_active = 0u;
    *g_shost->back_pending = 0u;
    launcher_enter_desktop_input();
    draw_about_screen(page);
    for (;;) {
        if (*g_shost->back_pending != 0u) {
            *g_shost->back_pending = 0u;
            return;
        }
        if (g_shost->legacy_api && g_shost->legacy_api->pop_key_event) {
            uint16_t kcode = 0u;
            uint8_t ksub = 0u;
            while (g_shost->legacy_api->pop_key_event(&kcode, &ksub) != 0u) {
                if (kcode == KEY_SUB_DIAL && ksub == FSX_KEY_PRESS)
                    return;
            }
        }
        int32_t delta = g_shost->poll_encoder(FSX_ENC_FUNC) +
                        g_shost->poll_encoder(FSX_ENC_SUB_DIAL);
        if (delta != 0) {
            int32_t next = (int32_t)page + delta;
            if (next < 0) next = 0;
            if (next >= (int32_t)FSX_ABOUT_PAGE_COUNT) next = (int32_t)FSX_ABOUT_PAGE_COUNT - 1;
            if ((uint32_t)next != page) {
                page = (uint32_t)next;
                draw_about_screen(page);
            }
        }
        int32_t x = 0, y = 0;
        uint32_t raw = g_shost->poll_touch_raw(&x, &y);
        if (raw == 2u || raw == 4u) {
            touch_start_y = y;
            touch_last_y = y;
            touch_active = 1u;
        } else if (raw == 3u && touch_active != 0u) {
            touch_last_y = y;
        } else if ((raw == 5u || raw == 6u || raw == 1u) && touch_active != 0u) {
            int32_t release_y = (raw == 5u || raw == 1u) ? touch_last_y : y;
            uint32_t next = about_page_from_touch_swipe(page, touch_start_y, release_y);
            if (next != page) {
                page = next;
                draw_about_screen(page);
            }
            touch_active = 0u;
        }
        g_shost->delay_ticks(1);
    }
}

__attribute__((used))
__attribute__((noinline, used))
uint32_t launcher_hit_btn(int32_t x, int32_t y)
{
    if (g_shost->fsx->swap_ready != 0u && y >= 0 && y < 48 && x >= 420 && x < 530)
        return 3u;
    if (y >= 0 && y < 48 && x >= 530 && x < 626)
        return 1u;
    if (y >= 0 && y < 48 && x >= 628 && x < 800)
        return 2u;
    return 0u;
}

static void start_launcher_press(int32_t tx, int32_t ty)
{
    g_shost->fsx->touch_down = 1u;
    g_shost->fsx->last_x = tx;
    g_shost->fsx->last_y = ty;
    g_shost->fsx->down_btn = launcher_hit_btn(tx, ty);
    g_shost->fsx->down_slot = (g_shost->fsx->down_btn == 0u) ? hit_test_grid(tx, ty) : -1;
    g_shost->fsx->pressed_slot = g_shost->fsx->down_slot;
}

static void finish_launcher_release(int32_t rx, int32_t ry)
{
    uint32_t rel_btn = launcher_hit_btn(rx, ry);

    g_shost->fsx->touch_down = 0u;
    if (g_shost->fsx->down_btn != 0u && rel_btn == g_shost->fsx->down_btn) {
        if (g_shost->fsx->down_btn == 1u) {
            g_shost->fsx->rescan_requested = 1u;
        } else if (g_shost->fsx->down_btn == 2u) {
            fsu_host_shutdown();
            g_shost->fsx->exit_requested = 1u;
        } else if (g_shost->fsx->down_btn == 3u) {
            fsu_host_shutdown();
            g_shost->fsx->return_radio_requested = 1u;
        }
    } else if (g_shost->fsx->down_btn == 0u && g_shost->fsx->down_slot >= 0 &&
               hit_test_grid(rx, ry) == g_shost->fsx->down_slot) {
        int32_t item = launcher_slot_item(g_shost->fsx->cur_page, (uint32_t)g_shost->fsx->down_slot);
        if (item == -2) {
            g_shost->fsx->launch_idx = FSX_LAUNCH_ABOUT;
        } else if (item >= 0) {
            g_selected_idx = (uint32_t)item;
            g_shost->fsx->launch_idx = (uint32_t)item + 1u;
        }
    }
    g_shost->fsx->pressed_slot = -1;
    g_shost->fsx->down_slot = -1;
    g_shost->fsx->down_btn = 0u;
}

static uint32_t handle_launcher_touch(uint32_t *input_seen)
{
    int32_t tx = 0, ty = 0;
    uint32_t was_down = g_shost->fsx->touch_down;
    uint32_t raw = g_shost->poll_touch_raw(&tx, &ty);
    uint32_t redraw = 0u;
    if (input_seen)
        *input_seen = (raw != 0u || was_down != 0u) ? 1u : 0u;

    if (raw == 2u || raw == 4u) {
        int32_t prev_p = g_shost->fsx->pressed_slot;
        start_launcher_press(tx, ty);
        if (g_shost->fsx->pressed_slot >= 0 || prev_p >= 0)
            redraw = 1u;
    } else if (raw == 3u) {
        if (g_shost->fsx->touch_down == 0u) {
            int32_t prev_p = g_shost->fsx->pressed_slot;
            start_launcher_press(tx, ty);
            if (g_shost->fsx->pressed_slot >= 0 || prev_p >= 0)
                redraw = 1u;
        } else {
            g_shost->fsx->last_x = tx;
            g_shost->fsx->last_y = ty;
        }
    } else if (raw == 5u) {
        if (g_shost->fsx->touch_down != 0u)
            finish_launcher_release(g_shost->fsx->last_x, g_shost->fsx->last_y);
        start_launcher_press(tx, ty);
        finish_launcher_release(tx, ty);
        redraw = 1u;
    } else if (raw == 6u) {
        if (g_shost->fsx->touch_down != 0u) {
            finish_launcher_release(tx, ty);
            redraw = 1u;
        }
    } else if (g_shost->fsx->touch_down != 0u) {
        finish_launcher_release(g_shost->fsx->last_x, g_shost->fsx->last_y);
        redraw = 1u;
    }
    return redraw;
}

static inline void put_le16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)(v >> 8);
}

static inline void put_le32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

static uint32_t resolve_capture_gr1(void)
{
    if (*g_shost->fallback_active != 0u)
        return FB1_ADDR;
    uint32_t a = *(const volatile uint32_t *)(uintptr_t)GR1_SHADOW_PTR;
    if (a == FB1_ADDR || a == FB4_ADDR)
        return a;
    if ((*(const volatile uint32_t *)(uintptr_t)GR1_FLM_RD & 1u) != 0u) {
        a = *(const volatile uint32_t *)(uintptr_t)GR1_FLM2;
        if (a == FB1_ADDR || a == FB4_ADDR)
            return a;
    }
    return g_shost->fsx->gr1_front;
}

static uint32_t resolve_capture_gr2(void)
{
    uint32_t a = *(const volatile uint32_t *)(uintptr_t)GR2_SHADOW_PTR;
    if (a == FB0_ADDR || a == FB3_ADDR)
        return a;
    if ((*(const volatile uint32_t *)(uintptr_t)GR2_FLM_RD & 1u) != 0u) {
        a = *(const volatile uint32_t *)(uintptr_t)GR2_FLM2;
        if (a == FB0_ADDR || a == FB3_ADDR)
            return a;
    }
    return g_shost->fsx->gr2_frame;
}

static void clear_capture_toast(void)
{
    if (*g_shost->capture_toast_saved != 0u) {
        if (g_shost->fsx->flip_count == *g_shost->capture_toast_flip) {
            g_shost->blit_rect(*g_shost->capture_toast_fb,
                               (const uint16_t *)(uintptr_t)CAPTURE_TOAST_SAVE_ADDR,
                               CAPTURE_TOAST_X, CAPTURE_TOAST_Y,
                               CAPTURE_TOAST_W, CAPTURE_TOAST_H, CAPTURE_TOAST_W);
        }
        *g_shost->capture_toast_saved = 0u;
        *g_shost->capture_toast_fb = 0u;
    }
}

static void show_capture_toast(const char *msg, uint16_t bg)
{
    if (*g_shost->capture_toast_saved != 0u)
        clear_capture_toast();
    uint32_t dst = g_shost->fsx->gr2_frame;
    volatile const uint16_t *src = (volatile const uint16_t *)(uintptr_t)dst;
    volatile uint16_t *save = (volatile uint16_t *)(uintptr_t)CAPTURE_TOAST_SAVE_ADDR;
    for (uint32_t y = 0u; y < CAPTURE_TOAST_H; ++y) {
        uint32_t src_row = (CAPTURE_TOAST_Y + y) * DISPLAY_W + CAPTURE_TOAST_X;
        uint32_t save_row = y * CAPTURE_TOAST_W;
        for (uint32_t x = 0u; x < CAPTURE_TOAST_W; ++x)
            save[save_row + x] = src[src_row + x];
    }
    *g_shost->capture_toast_fb = dst;
    *g_shost->capture_toast_flip = g_shost->fsx->flip_count;
    *g_shost->capture_toast_saved = 1u;
    draw_pill_btn(dst, (int32_t)CAPTURE_TOAST_X + 20, (int32_t)CAPTURE_TOAST_Y + 2,
                  (int32_t)CAPTURE_TOAST_W - 40, (int32_t)CAPTURE_TOAST_H - 4, bg, msg);
    *g_shost->capture_toast_ticks = 100u;
}

static uint32_t parse_capture_num(const char *fname)
{
    if (!fname)
        return 0u;
    uint32_t len = 0u;
    while (len < 13u && fname[len] != '\0')
        ++len;
    if (len != 12u)
        return 0u;
    char c0 = fname[0], c1 = fname[1], c2 = fname[2];
    if ((c0 != 'F' && c0 != 'f') || (c1 != 'S' && c1 != 's') || (c2 != 'X' && c2 != 'x'))
        return 0u;
    uint32_t num = 0u;
    for (uint32_t i = 3u; i < 8u; ++i) {
        char ch = fname[i];
        if (ch < '0' || ch > '9')
            return 0u;
        num = num * 10u + (uint32_t)(ch - '0');
    }
    if (fname[8] != '.' || fname[12] != '\0')
        return 0u;
    char e0 = fname[9], e1 = fname[10], e2 = fname[11];
    uint32_t is_bmp = ((e0 == 'B' || e0 == 'b') && (e1 == 'M' || e1 == 'm') && (e2 == 'P' || e2 == 'p'));
    uint32_t is_png = ((e0 == 'P' || e0 == 'p') && (e1 == 'N' || e1 == 'n') && (e2 == 'G' || e2 == 'g'));
    return (is_bmp || is_png) ? num : 0u;
}

static uint32_t ensure_capture_dir(void)
{
    void *dp = CALL(void *(*)(const char *), FAT_OPENDIR)(cap_dir_path);
    if (dp) {
        (void)CALL(int32_t (*)(void *), FAT_CLOSEDIR)(dp);
        return 1u;
    }
    void *rp = CALL(void *(*)(const char *), FAT_OPENDIR)(cap_root_dir);
    if (rp) {
        (void)CALL(int32_t (*)(void *), FAT_CLOSEDIR)(rp);
    } else if (!g_shost || !g_shost->sd_mkdir || g_shost->sd_mkdir(cap_root_dir) != 0) {
        return 0u;
    }
    return (g_shost->sd_mkdir(cap_dir_path) == 0) ? 1u : 0u;
}

static void composite_row_rgb888(
    const volatile uint16_t *gr0, const volatile uint16_t *gr1, const volatile uint16_t *gr2,
    uint32_t y, uint32_t x_start, uint32_t pixel_count,
    uint8_t *out, uint32_t bgr_order)
{
    uint32_t base = y * DISPLAY_W;
    uint32_t single = *g_shost->single_layer;
    for (uint32_t x = 0u; x < pixel_count; ++x) {
        uint32_t idx = base + x_start + x;
        uint16_t px;
        if (single != 0u) {
            px = gr2[idx];
        } else {
            px = gr0[idx];
            if (gr1 && gr1[idx] != 0u)
                px = gr1[idx];
            if (gr2 && gr2[idx] != 0u)
                px = gr2[idx];
        }
        uint8_t r5 = (uint8_t)((px >> 11) & 0x1Fu);
        uint8_t g6 = (uint8_t)((px >> 5) & 0x3Fu);
        uint8_t b5 = (uint8_t)(px & 0x1Fu);
        uint8_t r8 = (uint8_t)((r5 << 3) | (r5 >> 2));
        uint8_t g8 = (uint8_t)((g6 << 2) | (g6 >> 4));
        uint8_t b8 = (uint8_t)((b5 << 3) | (b5 >> 2));
        if (bgr_order != 0u) {
            out[x * 3u + 0u] = b8;
            out[x * 3u + 1u] = g8;
            out[x * 3u + 2u] = r8;
        } else {
            out[x * 3u + 0u] = r8;
            out[x * 3u + 1u] = g8;
            out[x * 3u + 2u] = b8;
        }
    }
}

static uint32_t write_bmp_capture(
    void *fp, const volatile uint16_t *gr0, const volatile uint16_t *gr1, const volatile uint16_t *gr2)
{
    uint8_t hdr[54];
    for (uint32_t i = 0u; i < 54u; ++i)
        hdr[i] = 0u;
    hdr[0] = 'B';
    hdr[1] = 'M';
    put_le32(hdr + 2, 54u + DISPLAY_W * DISPLAY_H * 3u);
    put_le32(hdr + 10, 54u);
    put_le32(hdr + 14, 40u);
    put_le32(hdr + 18, DISPLAY_W);
    put_le32(hdr + 22, DISPLAY_H);
    put_le16(hdr + 26, 1u);
    put_le16(hdr + 28, 24u);
    put_le32(hdr + 34, DISPLAY_W * DISPLAY_H * 3u);
    if (CALL(uint32_t (*)(const void *, uint32_t, uint32_t, void *), FAT_FWRITE)(
            hdr, 1u, 54u, fp) != 54u)
        return 0u;
    uint8_t row_chunk[800];
    const uint32_t chunk_pixels = (uint32_t)sizeof(row_chunk) / 3u;
    for (int32_t y = (int32_t)DISPLAY_H - 1; y >= 0; --y) {
        for (uint32_t x = 0u; x < DISPLAY_W; x += chunk_pixels) {
            uint32_t pixels = DISPLAY_W - x;
            if (pixels > chunk_pixels)
                pixels = chunk_pixels;
            uint32_t bytes = pixels * 3u;
            composite_row_rgb888(gr0, gr1, gr2, (uint32_t)y, x, pixels, row_chunk, 1u);
            if (CALL(uint32_t (*)(const void *, uint32_t, uint32_t, void *), FAT_FWRITE)(
                    row_chunk, 1u, bytes, fp) != bytes)
                return 0u;
        }
    }
    return 1u;
}

__attribute__((used))
__attribute__((noinline, used))
void handle_pending_capture(void)
{
    if (*g_shost->capture_pending == 0u)
        return;
    if (g_shost->has_active_write_fd() != 0u) {
        if (*g_shost->capture_deferred_shown == 0u) {
            *g_shost->capture_deferred_shown = 1u;
            show_capture_toast(ui_text(FSX_UI_CAPTURE_RECORDING), COLOR_ORANGE);
        }
        return;
    }
    *g_shost->capture_pending = 0u;
    *g_shost->capture_deferred_shown = 0u;
    if (!g_shost->sd_is_mounted()) {
        show_capture_toast(ui_text(FSX_UI_CAPTURE_SD_MISSING), COLOR_RED);
        return;
    }
    if (fsx_v3_font_lock() != 0)
        return;
    /* Suspend FONT.FXF so BMP capture can open a FAT FD even when an app holds 1 file. */
    if (fsx_v3_font_file_is_open_locked() != 0u)
        (void)fsx_v3_font_suspend_file_locked();

    const char *toast_msg = 0;
    uint16_t toast_bg = COLOR_RED;
    char toast_ok[32];

    if (ensure_capture_dir() == 0u) {
        toast_msg = ui_text(FSX_UI_CAPTURE_DIRECTORY);
        goto done_unlock;
    }

    {
        void *cfp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(cap_cfg_path, fopen_rb);
        if (cfp) {
            char cfg[16];
            uint32_t cg = CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
                cfg, 1u, sizeof(cfg) - 1u, cfp);
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(cfp);
            if (cg >= 3u && (cfg[0] == 'P' || cfg[0] == 'p') &&
                (cfg[1] == 'N' || cfg[1] == 'n') && (cfg[2] == 'G' || cfg[2] == 'g')) {
                g_shost->append_fsx_log("INFO", "I_PNG_CFG", "CAP", "CAPTURE.CFG",
                                        "CAPTURE.CFG PNG option ignored; BMP capture only");
            }
        }
    }

    if (*g_shost->capture_next_id == 0u) {
        void *dp = CALL(void *(*)(const char *), FAT_OPENDIR)(cap_dir_path);
        if (!dp) {
            toast_msg = ui_text(FSX_UI_CAPTURE_SCAN);
            goto done_unlock;
        }
        uint32_t max_id = 0u;
        for (;;) {
            void *ent = CALL(void *(*)(void *), FAT_READDIR)(dp);
            if (!ent)
                break;
            uint32_t raw_ptr = *(const uint32_t *)ent;
            if (raw_ptr != 0u) {
                uint8_t attr = *(const uint8_t *)(uintptr_t)(raw_ptr + 0x0Bu);
                if ((attr & 0x18u) != 0u)
                    continue;
            }
            const char *fn = (const char *)((const uint8_t *)ent + 0x0Au);
            uint32_t n = parse_capture_num(fn);
            if (n > max_id)
                max_id = n;
        }
        (void)CALL(int32_t (*)(void *), FAT_CLOSEDIR)(dp);
        *g_shost->capture_next_id = max_id + 1u;
    }
    if (*g_shost->capture_next_id > 99999u) {
        toast_msg = ui_text(FSX_UI_CAPTURE_FULL);
        goto done_unlock;
    }

    /* Restore any active toast overlay before reading the framebuffer so consecutive
     * screenshots never bake the previous capture toast into the new BMP. */
    if (*g_shost->capture_toast_saved != 0u) {
        clear_capture_toast();
        *g_shost->capture_toast_ticks = 0u;
    }

    const volatile uint16_t *gr0 = (const volatile uint16_t *)(uintptr_t)FB2_ADDR;
    const volatile uint16_t *gr1 = (const volatile uint16_t *)(uintptr_t)resolve_capture_gr1();
    const volatile uint16_t *gr2 = (const volatile uint16_t *)(uintptr_t)resolve_capture_gr2();

    uint32_t id = *g_shost->capture_next_id;
    char fname[16];
    fname[0] = 'F'; fname[1] = 'S'; fname[2] = 'X';
    uint32_t tmp = id;
    for (int32_t d = 7; d >= 3; --d) {
        uint32_t q = sh_u32_div(tmp, 10u);
        fname[d] = (char)('0' + (tmp - q * 10u));
        tmp = q;
    }
    fname[8] = '.';
    fname[9]  = 'B';
    fname[10] = 'M';
    fname[11] = 'P';
    fname[12] = '\0';

    char full_path[48];
    uint32_t p = 0u;
    for (uint32_t i = 0u; cap_dir_prefix[i] != '\0' && p + 1u < sizeof(full_path); ++i)
        full_path[p++] = cap_dir_prefix[i];
    for (uint32_t i = 0u; fname[i] != '\0' && p + 1u < sizeof(full_path); ++i)
        full_path[p++] = fname[i];
    full_path[p] = '\0';

    void *fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(full_path, fopen_wb);
    if (!fp) {
        toast_msg = ui_text(FSX_UI_CAPTURE_OPEN);
        goto done_unlock;
    }
    uint32_t ok = write_bmp_capture(fp, gr0, gr1, gr2);
    int32_t crc_close = CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    if (ok == 0u || crc_close != 0) {
        toast_msg = ui_text(FSX_UI_CAPTURE_WRITE);
        goto done_unlock;
    }

    *g_shost->capture_next_id = id + 1u;
    ++g_shost->fsx->capture_count;
    {
        uint32_t tn = 0u;
        const char *pfx = ui_text(FSX_UI_CAPTURED_PREFIX);
        for (uint32_t i = 0u; pfx[i] != '\0' && tn + 9u < sizeof(toast_ok); ++i)
            toast_ok[tn++] = pfx[i];
        for (uint32_t i = 0u; i < 8u && tn + 1u < sizeof(toast_ok); ++i)
            toast_ok[tn++] = fname[i];
        toast_ok[tn] = '\0';
        toast_msg = toast_ok;
        toast_bg = 0x04E9u;
    }

done_unlock:
    fsx_v3_font_unlock();
    if (toast_msg)
        show_capture_toast(toast_msg, toast_bg);
}

static void fsx_desktop_loop(void) __attribute__((noreturn));
static void fsx_desktop_loop(void)
{
    launcher_sync_selection(0u);
    launcher_enter_desktop_input();
    g_shost->fsx->last_radio_sig = radio_state_sig();
    g_shost->fsx->last_powon_sig =
        ((uint32_t)(*(const volatile uint8_t *)(uintptr_t)POWON_STATE) << 16) ^ *g_shost->pwr_events;
    /* Keep first-page icons synchronous before the first desktop frame. */
    icon_prefetch_chunk_limit = FXA_ICON_PIXELS * 2u;
    while (icon_page_has_pending() != 0u)
        (void)icon_prefetch_step();
    icon_prefetch_chunk_limit = ICON_PREFETCH_CHUNK_BYTES;
    render_and_present_launcher(0u);

    for (;;) {
        uint32_t now = g_shost->pmccntr_read();
        uint32_t delta = now - g_shost->fsx->cycle_last;
        uint32_t redraw = 0u;
        uint32_t input_seen = 0u;
        uint32_t page_changed = 0u;

        g_shost->fsx->cycle_last = now;
        g_shost->fsx->cycle_accum += delta;
        while (g_shost->fsx->cycle_accum >= PMCCNTR_HZ) {
            g_shost->fsx->cycle_accum -= PMCCNTR_HZ;
            ++g_shost->fsx->seconds;
        }
        ++g_shost->fsx->loops;

        uint16_t key_dummy = 0u;
        if (g_shost->poll_keys(&key_dummy) != 0u)
            input_seen = 1u;

        int32_t sub_delta = g_shost->poll_encoder(FSX_ENC_SUB_DIAL);
        if (sub_delta != 0)
            input_seen = 1u;
        uint32_t pcount = g_shost->fsx->plugin_count;
        if (sub_delta != 0 && pcount > 0u) {
            uint32_t prev_idx = (g_selected_idx < pcount) ? g_selected_idx : 0u;
            uint32_t prev_page = g_shost->fsx->cur_page;
            uint32_t mag = (sub_delta < 0) ? (uint32_t)(0u - (uint32_t)sub_delta) : (uint32_t)sub_delta;
            uint32_t q = sh_u32_div(mag, pcount);
            uint32_t rem = mag - q * pcount;
            uint32_t next_idx;
            if (sub_delta < 0) {
                next_idx = (prev_idx >= rem) ? (prev_idx - rem) : (prev_idx + pcount - rem);
            } else {
                uint32_t sum = prev_idx + rem;
                next_idx = (sum >= pcount) ? (sum - pcount) : sum;
            }
            uint32_t next_page = page_for_app_index(next_idx);
            if (next_idx != g_selected_idx || next_page != prev_page) {
                g_selected_idx = next_idx;
                g_shost->fsx->cur_page = next_page;
                if (next_page != prev_page)
                    page_changed = 1u;
                launcher_beep(FSX_V3_BEEP_CLICK, 0u);
                redraw = 1u;
            }
        }

        int32_t page_delta = g_shost->poll_encoder(FSX_ENC_FUNC);
        if (page_delta != 0)
            input_seen = 1u;
        if (page_delta != 0 && g_shost->fsx->num_pages > 1u) {
            int32_t next_page = (int32_t)g_shost->fsx->cur_page + page_delta;
            if (next_page < 0)
                next_page = 0;
            if ((uint32_t)next_page >= g_shost->fsx->num_pages)
                next_page = (int32_t)g_shost->fsx->num_pages - 1;
            if ((uint32_t)next_page != g_shost->fsx->cur_page) {
                g_shost->fsx->cur_page = (uint32_t)next_page;
                page_changed = 1u;
                launcher_sync_selection(1u);
                redraw = 1u;
            }
        }

        if (g_shost->legacy_api && g_shost->legacy_api->pop_key_event) {
            uint16_t kcode = 0u;
            uint8_t ksub = 0u;
            while (g_shost->legacy_api->pop_key_event(&kcode, &ksub) != 0u) {
                input_seen = 1u;
                if (kcode == KEY_SUB_DIAL) {
                    if (ksub == FSX_KEY_PRESS && g_sub_dial_held == 0u) {
                        g_sub_dial_held = 1u;
                        if (g_shost->fsx->launch_idx == 0u &&
                            g_selected_idx < g_shost->fsx->plugin_count &&
                            plugins[g_selected_idx].valid != 0u) {
                            launcher_beep(FSX_V3_BEEP_CONFIRM, 1u);
                            g_shost->fsx->launch_idx = g_selected_idx + 1u;
                        }
                    } else if (ksub == FSX_KEY_RELEASE) {
                        g_sub_dial_held = 0u;
                    }
                }
            }
        }

        uint32_t touch_input = 0u;
        if (handle_launcher_touch(&touch_input) != 0u)
            redraw = 1u;
        if (touch_input != 0u)
            input_seen = 1u;

        if (*g_shost->back_pending != 0u) {
            input_seen = 1u;
            *g_shost->back_pending = 0u;
            if (g_shost->fsx->swap_ready != 0u) {
                fsu_host_shutdown();
                g_shost->fsx->return_radio_requested = 1u;
            } else {
                set_status(ui_text(FSX_UI_NO_SWAP));
                redraw = 1u;
            }
        }

        if (g_shost->fsx->return_radio_requested != 0u) {
            g_shost->fsx->return_radio_requested = 0u;
            if (g_shost->fsx->swap_ready != 0u) {
                *g_shost->enc_claim_mask = 0u;
                icon_prefetch_cancel();
                g_shost->swap_restore_and_return_to_root(0u);
            }
        }

        if (g_shost->fsx->exit_requested != 0u) {
            *g_shost->enc_claim_mask = 0u;
            icon_prefetch_cancel();
            g_shost->render_exit_and_shutdown();
        }

        if (g_shost->fsx->rescan_requested != 0u) {
            g_shost->fsx->rescan_requested = 0u;
            icon_prefetch_cancel();
            g_shost->load_sd_font_atlas();
            scan_sd_plugins();
            redraw = 1u;
        }

        if (g_shost->fsx->launch_idx != 0u) {
            uint32_t launch = g_shost->fsx->launch_idx;
            g_shost->fsx->launch_idx = 0u;
            icon_prefetch_cancel();
            if (launch == FSX_LAUNCH_ABOUT) {
                run_about_application();
            } else {
                fsu_host_shutdown();
                *g_shost->enc_claim_mask = 0u;
                launch_plugin_with_anim(launch - 1u);
            }
            g_shost->fsx->gr1_synced = 0u;
            g_shost->drain_initial_touch();
            launcher_enter_desktop_input();
            redraw = 1u;
        }

        if (page_changed != 0u) {
            if (icon_prefetch.fp && !app_is_on_current_page(icon_prefetch.app_index))
                icon_prefetch_cancel();
            preload_current_page_icons_sync();
            redraw = 1u;
        }

        uint32_t background_idle = input_seen == 0u && g_shost->fsx->touch_down == 0u &&
                                  g_shost->fsx->in_anim == 0u &&
                                  g_shost->fsx->swap_busy == 0u &&
                                  g_shost->fsx->in_plugin == 0u &&
                                  *g_shost->anim_io_mode == 0u;
        uint32_t icon_update = 0u;
        if (background_idle != 0u) {
            icon_prefetch_background_mode = 1u;
            icon_update = icon_prefetch_step();
            icon_prefetch_background_mode = 0u;
        } else {
            icon_prefetch_cancel();
        }
        uint32_t icon_ready_idx = ICON_INDEX_INVALID;
        if (icon_update == ICON_PREFETCH_FULL_REDRAW) {
            redraw = 1u;
        } else if (icon_update != 0u) {
            icon_ready_idx = icon_update - 1u;
        }

        uint32_t host_idle = background_idle != 0u && icon_prefetch_io_this_step == 0u;
        fsu_host_poll(0u, host_idle);

        if (sync_main_ram_status() != 0)
            redraw = 1u;
        if (redraw) {
            (void)g_shost->check_canary();
            g_shost->fsx->last_radio_sig = radio_state_sig();
            render_and_present_launcher(0u);
            g_shost->fsx->draw_cycle = now;
            g_shost->delay_ticks(TICK_DELAY);
        } else if (icon_ready_idx != ICON_INDEX_INVALID) {
            (void)g_shost->check_canary();
            g_shost->fsx->last_radio_sig = radio_state_sig();
            render_and_present_launcher_icon(icon_ready_idx);
            g_shost->fsx->draw_cycle = now;
            g_shost->delay_ticks(TICK_DELAY);
        } else {
            uint32_t prev_ok = g_shost->fsx->stack_ok;
            uint32_t cur_ok = g_shost->check_canary();
            uint32_t rsig = radio_state_sig();
            uint32_t psig = ((uint32_t)(*(const volatile uint8_t *)(uintptr_t)POWON_STATE) << 16) ^
                            *g_shost->pwr_events;
            if (psig != g_shost->fsx->last_powon_sig) {
                g_shost->fsx->last_powon_sig = psig;
                g_shost->fsx->last_radio_sig = rsig;
                render_and_present_launcher(0u);
                g_shost->fsx->draw_cycle = now;
            } else if (rsig != g_shost->fsx->last_radio_sig || cur_ok != prev_ok) {
                g_shost->fsx->last_radio_sig = rsig;
                render_and_present_launcher(1u);
                g_shost->fsx->draw_cycle = now;
            }
            g_shost->delay_ticks(icon_prefetch_io_this_step != 0u ? TICK_DELAY :
                                 fsu_host_transfer_active() != 0u ? 1 : 2);
        }
    }
}

static void fsx_shell_desktop_main(void) __attribute__((noreturn));
static void fsx_shell_desktop_main(void)
{
    scan_sd_plugins();
    fsx_desktop_loop();
}

static void desktop_reenter_on_b1_stack(void *unused) __attribute__((noreturn));
static void desktop_reenter_on_b1_stack(void *unused)
{
    (void)unused;
    finish_plugin_exit_prepare();
    g_shost->init_stack_canary();
    (void)g_shost->close_all_plugin_fds();
    g_shost->audiocap_disarm();
    if (g_shost->tx_ops && g_shost->tx_ops->force_stop_all)
        g_shost->tx_ops->force_stop_all();
    finish_plugin_exit_recover();
    g_shost->fsx->gr1_synced = 0u;
    if (g_shost->fsx->last_launch_idx < g_shost->fsx->plugin_count) {
        g_selected_idx = g_shost->fsx->last_launch_idx;
        launcher_sync_selection(0u);
        animate_launch_zoom(g_shost->fsx->last_launch_idx, 1u);
    }
    set_status(ui_text(FSX_UI_PLUGIN_RETURNED));
    g_shost->drain_initial_touch();
    fsx_desktop_loop();
}

static fsx_shell_service_t g_shell_service = {
    .struct_size = sizeof(fsx_shell_service_t),
    .desktop_main = fsx_shell_desktop_main,
    .desktop_reenter = desktop_reenter_on_b1_stack,
    .handle_pending_capture = handle_pending_capture,
    .clear_capture_toast = clear_capture_toast,
    .draw_ascii_scale = draw_ascii_scale,
    .fill_grad_v = sh_fill_grad_v,
    .fill_rrect_aa = sh_fill_rrect_aa,
    .fill_circle_aa = sh_fill_circle_aa,
    .draw_utf8_scale = sh_draw_utf8_scale,
    .frosted_rrect = sh_frosted_rrect,
    .draw_utf8 = sh_draw_utf8,
    .draw_text_aa = sh_draw_text_aa,
    .measure_text_aa = sh_measure_text_aa,
    .cancel_io = icon_prefetch_cancel,
};

static void fsu_on_app_list_changed_cb(void)
{
    if (g_shost && g_shost->fsx)
        g_shost->fsx->rescan_requested = 1u;
}

__attribute__((section(".text.shell_service_get")))
fsx_shell_service_t *fsx_v3_get_shell_service(const fsx_shell_host_t *host)
{
    if (!host || host->struct_size < sizeof(fsx_shell_host_t))
        return 0;
    g_shost = host;
    fsu_host_hooks_t fsu_hooks = {
        .shost = host,
        .cancel_icon_prefetch = icon_prefetch_cancel,
        .on_app_list_changed = fsu_on_app_list_changed_cb,
    };
    fsu_host_init(&fsu_hooks);
    return &g_shell_service;
}

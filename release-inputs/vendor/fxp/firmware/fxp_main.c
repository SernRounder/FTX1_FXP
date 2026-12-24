/* RX651 MAIN V01-13 FSX V3.0.1 Platform Adapter
 * - TX/CW-only PA safety fuse (lease, heartbeat, auto unkey)
 * - Unified ASCII CAT RPC gateway (FXP_OP_CAT_REQ = 0x0C, DISPLAY -> stock CAT
 *   dispatcher -> DISPLAY 0x43 response) with zero USB / RS-232 CAT leakage
 * - Full backward compatibility with legacy FSX V3.0.0 opcodes (0x03, 0x0B, 0x10..0x15) */
#include "fxp_link.h"

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

#define B8(address)  (*(volatile u8 *)(address))
#define B16(address) (*(volatile u16 *)(address))
#define B32(address) (*(volatile u32 *)(address))

enum {
    FXP_TICKS_PER_MS      = 10u,
    FXP_MAX_TICKS         = 13500u * FXP_TICKS_PER_MS,
    FXP_KEY_WAIT_TICKS    = 280u * FXP_TICKS_PER_MS,
    FXP_HB_TIMEOUT_TICKS        = 1500u * FXP_TICKS_PER_MS,
    FXP_BRIDGE_HB_TIMEOUT_TICKS = 4000u * FXP_TICKS_PER_MS,
    FXP_AUDIO_MODES_MASK        = 0x0FF3u,
    TX_CONTROL            = 0x801324u,
    TX_FREQUENCY          = 4u,
    VOICE_PTT             = 0x8013c5u - TX_CONTROL,
    VOICE_BASE            = 0x21b20u,
    PCM_SLOT              = 0u,
    VOICE_ACTIVE          = 0x21d3du - VOICE_BASE,
    PCM_PLAY              = 0x21d82u - VOICE_BASE,
    SWR_SCAN_OPEN         = 0x84c6u,

    /* Stock CAT engine (MAIN V01-13) */
    CAT_TOKEN_TBL         = 0xFFE80288u, /* 105 x 2-byte uppercase command tokens */
    CAT_TOKEN_COUNT       = 105u,
    CAT_RESP_BUF          = 0x00014730u, /* ASCII reply buffer (also used for "?;") */
    CAT_RESP_LEN          = 0x0003D268u, /* u16 reply length */
    CAT_ERR_FLAG          = 0x00014B44u, /* nonzero => command rejected */
    CAT_SRC_PORT          = 0x00800ED8u, /* reply port: 0 = internal (no CAT port) */
    DISP_TX_BUSY          = 0x0003C8EFu, /* stock DISPLAY-link transmitter busy */
    DISP_TX_BUF           = 0x0001B15Fu, /* stock MAIN->DISPLAY frame buffer */
    DISP_TX_LEN           = 0x0003DF2Eu, /* stock MAIN->DISPLAY frame length */
    HRI_USB_TX_BUSY       = 0x00031E9Fu, /* stock HRI USB IN busy flag */
};

/* Layout note: offsets 0..15 are consumed by fxp_main_hooks.S (RX hook, UI state).
 * Do not reorder the leading fields. */
struct fxp_main_session {
    volatile u32 ticks;
    u32 started, frequency;
    u8 phase, link, mode, ui_state;
    u32 max_ticks;
    u32 last_hb_ticks;
    u32 saved_freq_a;
    u8 saved_mode_a;
    u8 hb_seen;
    u8 split_dirty;
    u8 cw_active;
    u8 cat_req_len;
    u8 cat_req_seq;
    u8 cat_resp_pending;
    u8 cat_resp_err;
    u8 cat_resp_seq;
    u8 cat_resp_len;
    u8 cat_resp_off;
    u8 cw_len;
    u8 cat_hdr[8];
    char cat_req[FXP_CAT_MAX_REQ + 1u]; /* +48 .. +103 */
    char cat_resp[FXP_CAT_MAX_RESP];    /* +104 .. +163 */
    u8 cw_hdr[8];                       /* +164 .. +171 */
    char cw_buf[52];                    /* +172 .. +223 ("KM1" + 46 chars + ";\0") */
};
enum { FXP_PHASE_IDLE = 0, FXP_PHASE_ACTIVE = 1, FXP_PHASE_STOPPING = 2 };
_Static_assert(__builtin_offsetof(struct fxp_main_session, phase) == 12, "RX hook offset");
_Static_assert(__builtin_offsetof(struct fxp_main_session, ui_state) == 15, "UI state offset");
_Static_assert(sizeof(struct fxp_main_session) == 224, "MAIN startup zero range");
_Static_assert(__builtin_offsetof(struct fxp_main_session, cat_req) ==
               __builtin_offsetof(struct fxp_main_session, cat_hdr) + 8u, "CAT frame layout");
_Static_assert(__builtin_offsetof(struct fxp_main_session, cw_buf) ==
               __builtin_offsetof(struct fxp_main_session, cw_hdr) + 8u, "CW frame layout");
static struct fxp_main_session *const tx = (void *)0x3f870u;

/* W21 bridge state uses the statically cleaner expansion-RAM tail. The full
 * 4 KiB candidate still requires the dedicated on-device precheck before release. */
enum {
    FXP_BRIDGE_RAM_START = 0x85f000u,
    FXP_BRIDGE_GUARD_BYTES = 16u,
    FXP_BRIDGE_STATE_ADDR = 0x85f010u,
    FXP_BRIDGE_STATE_END = 0x85f464u,
    FXP_BRIDGE_RAM_END = 0x860000u,
    FXP_BRIDGE_GUARD_INIT = 0xa5u,
    FXP_BRIDGE_GUARD_FAULT = 0xdeu,
};
struct fxp_bridge_rx_slot {
    u8 e9[FXP_BRIDGE_LINK_BYTES];
};
struct fxp_bridge_tx_slot {
    u16 hri_len;
    u8  hri[FXP_BRIDGE_RAW_MAX + 10u]; /* 9B HRI envelope + 266B payload + 1B pad = 276B */
};
struct fxp_bridge_state {
    u32 last_hb_ticks;
    u8  gate;
    u8  credit;
    u8  rx_wr;
    u8  rx_rd;
    u8  tx_wr;
    u8  tx_rd;
    u8  tx_inflight;
    u8  pad;
    struct fxp_bridge_rx_slot rx_slots[2];
    struct fxp_bridge_tx_slot tx_slots[2];
};
_Static_assert(sizeof(struct fxp_bridge_state) == 0x454u,
               "MAIN bridge state layout must remain 0x454 bytes");
_Static_assert(FXP_BRIDGE_STATE_ADDR + sizeof(struct fxp_bridge_state) == FXP_BRIDGE_STATE_END,
               "MAIN bridge state must end at the trailing canary");
_Static_assert(FXP_BRIDGE_RAM_START + FXP_BRIDGE_GUARD_BYTES == FXP_BRIDGE_STATE_ADDR,
               "MAIN bridge leading canary layout");
_Static_assert(FXP_BRIDGE_STATE_END + FXP_BRIDGE_GUARD_BYTES == 0x85f474u,
               "MAIN bridge trailing canary layout");
enum {
    FXP_BRIDGE_GATE_OFFSET = __builtin_offsetof(struct fxp_bridge_state, gate),
    FXP_BRIDGE_GATE_ADDR = FXP_BRIDGE_STATE_ADDR + FXP_BRIDGE_GATE_OFFSET,
};
_Static_assert(FXP_BRIDGE_GATE_OFFSET == 4u, "MAIN bridge gate offset changed");
_Static_assert(FXP_BRIDGE_GATE_ADDR == 0x85f014u, "MAIN bridge gate address changed");
__attribute__((used, section(".c2_rodata")))
const u32 fxp_bridge_gate_addr = (u32)FXP_BRIDGE_GATE_ADDR;
static struct fxp_bridge_state *const br = (void *)FXP_BRIDGE_STATE_ADDR;
enum {
    FXP_DESKTOP_IDLE_ADDR = 0x85f480u,
    FXP_STATUS_20_LAST_TICKS_ADDR = 0x85f484u,
    FXP_STATUS_20_INTERVAL_TICKS = 2500u,
};
_Static_assert(FXP_BRIDGE_STATE_END + FXP_BRIDGE_GUARD_BYTES <= FXP_DESKTOP_IDLE_ADDR,
               "desktop-idle state must follow the existing bridge guard");
_Static_assert(FXP_STATUS_20_LAST_TICKS_ADDR + sizeof(u32) <= FXP_BRIDGE_RAM_END,
               "status-rate state must remain inside the prechecked RAM range");

extern void stock_disp_send(u16 len); /* 0xFFEE44E8 */
extern u8   stock_hri_usb_send(const u8 *buf, u16 len); /* 0xFFF3DA45 */
extern u8   stock_e9_checksum(u8 *frame, u16 len); /* 0xFFEE4544 */

extern void stock_timer_tick(void);
extern void stock_beep(u32);
extern void stock_playback_jobs(void);
extern void stock_playback_other_jobs(void);
extern void stock_e8(const u8 *);
extern void stock_swr_prepare(void);
extern u8 stock_tx_allowed(u32);
extern u8 stock_select_vfo(unsigned);
extern u8 stock_vfo_mode(unsigned);
extern u8 sq9pd_swr_can_open(void);
extern void sq9pd_swr_open_tail(void);
extern void sq9pd_swr_start(void);
extern void sq9pd_swr_stop(void);
extern void sq9pd_swr_exit(void);
extern unsigned fxp_main_rf_state(void);
/* Stock CAT core: frame[0..1] = length, frame[8..] = ASCII command.
 * Replies land in CAT_RESP_BUF / CAT_RESP_LEN; rejections raise CAT_ERR_FLAG. */
extern void stock_cat_dispatch(const u8 *frame, u8 token_idx, u16 cmd_len);
/* Stock MAIN->DISPLAY single-slot frame enqueue; returns 0 when busy (retry later). */
extern u8 stock_disp_enqueue(const u8 *buf, u16 len);
static void set_ui_mode(u8 mode);
static void tx_hb_fuse(void);
static void cat_pump_resp(void);
void fxp_bridge_service(void);
static void fxp_bridge_ctl(u8 action, u8 value);
#ifdef FXP_RAM_PRECHECK
void fxp_main_ram_precheck_service(void);
#endif

__attribute__((noinline)) unsigned fxp_main_tx_mode(void)
{
    const unsigned mode = stock_vfo_mode(stock_select_vfo(2u));
    if ((tx->ui_state & FXP_LINK_MODE_MASK) != FXP_LINK_MODE_FXP)
        return 0u;
    return (mode < 12u && ((FXP_AUDIO_MODES_MASK >> mode) & 1u)) ? mode + 1u : 0u;
}

static __attribute__((noinline)) volatile u8 *voice_state(void)
{
    return (volatile u8 *)(B32(0x83b2c8u) + VOICE_BASE);
}

static inline volatile u8 *tx_control(void)
{
    volatile u8 *base = (void *)TX_CONTROL;
    __asm__("" : "+r"(base));
    return base;
}

static __attribute__((noinline)) void set_voice(volatile u8 *voice, u8 value)
{
    voice[PCM_SLOT] = value;
    voice[PCM_PLAY] = value;
    voice[VOICE_ACTIVE] = value;
}

static __attribute__((noinline)) void unkey(void)
{
    tx->phase = FXP_PHASE_STOPPING;
    B8(TX_CONTROL + VOICE_PTT) = 0;
    set_voice(voice_state(), 0);
}

void fxp_main_timer(void)
{
    stock_timer_tick();
    ++tx->ticks;
}

/* Lives in .payload (574 B budget): keep it a thin dispatcher into .c2_text / .c4_text. */
void fxp_main_service(void)
{
#ifdef FXP_RAM_PRECHECK
    tx->ui_state = (u8)(FXP_LINK_MODE_TAG | FXP_LINK_MODE_PRECHECK |
                        (tx->ui_state & FXP_LINK_BRIDGE_RAM_FAULT));
    fxp_main_ram_precheck_service();
#else
    if (tx->hb_seen && (tx->ticks - tx->last_hb_ticks) >= FXP_HB_TIMEOUT_TICKS)
        tx_hb_fuse();
    if (tx->cat_resp_pending)
        cat_pump_resp();
    fxp_bridge_service();
#endif
    const unsigned phase = tx->phase;
    if (phase != FXP_PHASE_ACTIVE) {
        stock_playback_jobs();
        if (phase == FXP_PHASE_STOPPING && fxp_main_rf_state() == FXP_LINK_IDLE)
            tx->phase = FXP_PHASE_IDLE;
        return;
    }
    stock_playback_other_jobs();
    const u32 elapsed = tx->ticks - tx->started;
    const unsigned state = fxp_main_rf_state();
    volatile u8 *const control = tx_control();
    if (B8(SWR_SCAN_OPEN) || state == FXP_LINK_BUSY ||
        elapsed >= (state == FXP_LINK_KEYED ? tx->max_ticks : FXP_KEY_WAIT_TICKS) ||
        !control[VOICE_PTT] || !voice_state()[PCM_PLAY] ||
        B32(control + TX_FREQUENCY) != tx->frequency || fxp_main_tx_mode() != tx->mode)
        unkey();
}

#define C2FN __attribute__((section(".c2_text"), noinline))
#define C2TAIL __attribute__((section(".c2_tail"), noinline, used))
#define C4FN __attribute__((section(".c4_text"), noinline))
#define C4TAIL __attribute__((section(".c4_append"), noinline))

C2FN __attribute__((used))
void fxp_custom_plugins_click(unsigned arg)
{
    if (arg != 0u)
        return;
    if (B8(SWR_SCAN_OPEN) != 0) {
        stock_beep(3u);
        return;
    }
    set_ui_mode((tx->ui_state & FXP_LINK_MODE_MASK) == FXP_LINK_MODE_FXP
                ? FXP_LINK_MODE_NONE : FXP_LINK_MODE_FXP);
    stock_beep(1u);
}

C4FN static u8 cat_find_token(u8 c0, u8 c1)
{
    const u8 *tbl = (const u8 *)CAT_TOKEN_TBL;
    for (u8 i = 0u; i < CAT_TOKEN_COUNT; ++i) {
        if (tbl[2u * i] == c0 && tbl[2u * i + 1u] == c1)
            return i;
    }
    return 0xFFu;
}

/* Execute one complete ASCII CAT command through the stock dispatcher.
 * Returns 0 on success, 1 when the radio rejected it. The command is
 * normalized in place (uppercase token + NUL terminator). */
C4FN static u8 cat_exec_frame(u8 *frame, u8 len)
{
    u8 *cmd = frame + 8u;
    if (len < 3u || len > FXP_CAT_MAX_REQ || cmd[len - 1u] != ';')
        return 1u;
    for (u8 i = 0u; i < (u8)(len - 1u); ++i) {
        if (cmd[i] < 0x20u || cmd[i] >= 0x7Fu || cmd[i] == ';')
            return 1u;
    }
    u8 c0 = cmd[0];
    u8 c1 = cmd[1];
    if (c0 >= 'a' && c0 <= 'z')
        c0 = (u8)(c0 - 0x20u);
    if (c1 >= 'a' && c1 <= 'z')
        c1 = (u8)(c1 - 0x20u);
    const u8 idx = cat_find_token(c0, c1);
    if (idx == 0xFFu)
        return 1u;
    cmd[0] = c0;
    cmd[1] = c1;
    cmd[len] = '\0';

    /* Stock CAT frame layout: [0..1] = length, [2..7] = 0, [8..] = ASCII. */
    frame[0] = len;
    frame[1] = 0u;
    for (u8 i = 2u; i < 8u; ++i)
        frame[i] = 0u;

    B8(CAT_ERR_FLAG) = 0u;
    B16(CAT_RESP_LEN) = 0u;
    B32(CAT_SRC_PORT) = 0u; /* keep replies internal: no USB / RS-232 leakage */
    stock_cat_dispatch(frame, idx, (u16)len);
    const u8 err = B8(CAT_ERR_FLAG) ? 1u : 0u;
    if (!err) {
        if (c0 == 'F' && c1 == 'T' && len == 4u)
            tx->split_dirty = (cmd[2] == '1') ? 1u : 0u;
        else if ((c0 == 'K' && c1 == 'Y' && len >= 5u) ||
                 (c0 == 'T' && c1 == 'X' && len == 4u)) {
            tx->cw_active = (c0 == 'K')
                ? !(len == 5u && cmd[2] == '0' && cmd[3] == '0')
                : (cmd[2] != '0');
            if (tx->cw_active) {
                tx->last_hb_ticks = tx->ticks;
                tx->hb_seen = 1u;
            }
        }
    }
    return err;
}

/* Cleanup must not mutate ROM or an unrelated partially assembled request. */
C4FN static u8 cat_exec_lit(const char *cmd, u8 len)
{
    u8 frame[16];
    if (len > 7u)
        return 1u;
    for (u8 i = 0; i < len; ++i)
        frame[8u + i] = (u8)cmd[i];
    return cat_exec_frame(frame, len);
}

/* Flush one 0x43 response chunk towards DISPLAY as soon as the link is idle. */
C4FN static void cat_pump_resp(void)
{
    if (!tx->cat_resp_pending || B8(DISP_TX_BUSY) != 0u)
        return;
    const u8 rem = (u8)(tx->cat_resp_len - tx->cat_resp_off);
    const u8 n = (rem > FXP_CAT_RESP_CHUNK_MAX) ? FXP_CAT_RESP_CHUNK_MAX : rem;
    const u8 more = (rem > FXP_CAT_RESP_CHUNK_MAX) ? 1u : 0u;
    u8 pkt[FXP_CAT_RESP_BYTES];
    pkt[0] = FXP_CAT_RESP_CMD;
    pkt[1] = FXP_CAT_RESP_MAGIC0;
    pkt[2] = FXP_CAT_RESP_MAGIC1;
    pkt[3] = tx->cat_resp_seq;
    pkt[4] = (u8)((tx->cat_resp_err ? FXP_CAT_RFLAG_ERR : 0u) |
                  (more ? FXP_CAT_RFLAG_MORE : 0u) | (n & FXP_CAT_RLEN_MASK));
    for (u8 i = 0u; i < FXP_CAT_RESP_CHUNK_MAX; ++i)
        pkt[5u + i] = (i < n) ? (u8)tx->cat_resp[tx->cat_resp_off + i] : 0u;
    u8 sum = 0u;
    for (u8 i = 0u; i < FXP_CAT_RESP_BYTES - 1u; ++i)
        sum = (u8)(sum + pkt[i]);
    pkt[FXP_CAT_RESP_BYTES - 1u] = sum;
    if (stock_disp_enqueue(pkt, FXP_CAT_RESP_BYTES)) {
        tx->cat_resp_off = (u8)(tx->cat_resp_off + n);
        if (!more)
            tx->cat_resp_pending = 0u;
    }
}

/* Accept a DISPLAY chunk (<= 5 ASCII bytes). flags = pkt[3]. */
C4FN static void cat_req(const u8 *packet, u8 flags)
{
    const u8 seq = (u8)(flags & FXP_CAT_SEQ_MASK);
    u8 err = 1u;
    const u8 is_abort_hdr = (u8)((flags & ~FXP_CAT_FLAG_WANT_RESP) ==
                                 (FXP_CAT_FLAG_FIRST | FXP_CAT_FLAG_EXEC | FXP_CAT_SEQ_ABORT));
    const u8 is_ky00 = (u8)(is_abort_hdr && packet[4] == 'K' && packet[5] == 'Y' &&
                            packet[6] == '0' && packet[7] == '0' && packet[8] == ';');
    const u8 is_tx0 = (u8)(is_abort_hdr && packet[4] == 'T' && packet[5] == 'X' &&
                           packet[6] == '0' && packet[7] == ';' && packet[8] == 0u);
    /* P0 CW abort bypasses SWR mutex and uses stack frame so in-progress queries stay intact. */
    if (is_ky00 || is_tx0) {
        err = cat_exec_lit(is_ky00 ? "KY00;" : "TX0;", is_ky00 ? 5u : 4u);
        goto respond;
    }
    if (B8(SWR_SCAN_OPEN) || seq == FXP_CAT_SEQ_ABORT) {
        if (B8(SWR_SCAN_OPEN)) {
            tx->cat_req_len = 0u;
            tx->cat_req_seq = 0xFFu;
        }
        if (!(flags & FXP_CAT_FLAG_EXEC))
            return;
        goto respond;
    }
    if (flags & FXP_CAT_FLAG_FIRST) {
        tx->cat_req_len = 0u;
        tx->cat_req_seq = seq;
    } else if (seq != tx->cat_req_seq) {
        return;
    }
    for (u8 i = 0u; i < FXP_CAT_CHUNK_BYTES && packet[4u + i] && tx->cat_req_len < FXP_CAT_MAX_REQ; ++i)
        tx->cat_req[tx->cat_req_len++] = (char)packet[4u + i];
    if (!(flags & FXP_CAT_FLAG_EXEC))
        return;

    err = cat_exec_frame((u8 *)tx + __builtin_offsetof(struct fxp_main_session, cat_hdr), tx->cat_req_len);
    tx->cat_req_len = 0u;
respond:
    if (!(flags & FXP_CAT_FLAG_WANT_RESP))
        return;

    u16 raw_len = err ? 0u : B16(CAT_RESP_LEN);
    if (raw_len > FXP_CAT_MAX_RESP)
        raw_len = FXP_CAT_MAX_RESP;
    const volatile u8 *src = (const volatile u8 *)CAT_RESP_BUF;
    for (u16 i = 0u; i < raw_len; ++i)
        tx->cat_resp[i] = (char)src[i];
    tx->cat_resp_seq = seq;
    tx->cat_resp_err = err;
    tx->cat_resp_len = (u8)raw_len;
    tx->cat_resp_off = 0u;
    tx->cat_resp_pending = 1u;
    cat_pump_resp();
}

/* Legacy V3.0.0 compatibility wrappers in C4, routed through cat_exec_frame(). */
C4FN static void legacy_set_freq(u8 vfo, u32 freq_hz)
{
    u8 frame[24];
    frame[8] = 'F';
    frame[9] = vfo ? 'B' : 'A';
    u32 val = freq_hz;
    for (int i = 18; i >= 10; --i) {
        frame[i] = (u8)('0' + (val % 10u));
        val /= 10u;
    }
    frame[19] = ';';
    cat_exec_frame(frame, 12u);
}

C4FN static void legacy_cat6(const u8 *packet)
{
    u8 frame[16];
    u8 len = 0u;
    while (len < 6u) {
        const u8 ch = packet[3u + len];
        if (!ch || ch == ';')
            break;
        frame[8u + len++] = ch;
    }
    frame[8u + len++] = ';';
    cat_exec_frame(frame, len);
}

C4FN static void legacy_cw_ctrl(const u8 *packet, u8 arg3)
{
    if (arg3 == FXP_CW_SUB_ABORT) {
        cat_exec_lit("KY00;", 5u);
        cat_exec_lit("TX0;", 4u);
        tx->cw_active = 0u;
        tx->cw_len = 0u;
        return;
    }
    if (B8(SWR_SCAN_OPEN))
        return;
    if (arg3 == FXP_CW_SUB_TEXT_CHUNK) {
        for (u8 i = 0u; i < 4u && packet[4u + i] && tx->cw_len < 46u; ++i)
            tx->cw_buf[3u + tx->cw_len++] = (char)packet[4u + i];
    } else if (arg3 == FXP_CW_SUB_TEXT_FLUSH && tx->cw_len > 0u) {
        tx->cw_buf[0] = 'K';
        tx->cw_buf[1] = 'M';
        tx->cw_buf[2] = '1';
        u8 tot = (u8)(3u + tx->cw_len);
        tx->cw_buf[tot++] = ';';
        tx->cw_len = 0u;
        if (!cat_exec_frame((u8 *)tx + __builtin_offsetof(struct fxp_main_session, cw_hdr), tot))
            cat_exec_lit("KY01;", 5u);
    }
}

C2FN static void cw_stop(void)
{
    cat_exec_lit("KY00;", 5u);
    cat_exec_lit("TX0;", 4u);
    tx->cw_active = 0u;
    tx->cw_len = 0u;
}

C2FN static __attribute__((used)) void tx_hb_fuse(void)
{
    if (tx->phase == FXP_PHASE_ACTIVE)
        unkey();
    if (tx->cw_active)
        cw_stop();
}

C2FN static void key(u8 token, u8 lease_sec)
{
    tx->link = (u8)(token << 2);
    volatile u8 *const control = tx_control();
    const u32 frequency = B32(control + TX_FREQUENCY);
    volatile u8 *const voice = voice_state();
    if (fxp_main_rf_state() != FXP_LINK_IDLE)
        return;
    const unsigned mode = fxp_main_tx_mode();
    tx->mode = (u8)mode;
    if (!mode ||
        control[VOICE_PTT] || B16(voice + PCM_PLAY) || voice[VOICE_ACTIVE] || voice[PCM_SLOT] ||
        !stock_tx_allowed(frequency))
        return;
    tx->started = tx->ticks;
    tx->max_ticks = lease_sec ? (u32)lease_sec * (1000u * FXP_TICKS_PER_MS) : FXP_MAX_TICKS;
    tx->frequency = frequency;
    tx->phase = FXP_PHASE_ACTIVE;
    set_voice(voice, 1u);
    control[VOICE_PTT] = 1u;
}

C2FN static void set_ui_mode(u8 mode)
{
#ifdef FXP_RAM_PRECHECK
    (void)mode;
    tx->ui_state = (u8)(FXP_LINK_MODE_TAG | FXP_LINK_MODE_PRECHECK |
                        (tx->ui_state & FXP_LINK_BRIDGE_RAM_FAULT));
#else
    const unsigned previous = tx->ui_state;
    if (mode != (previous & FXP_LINK_MODE_MASK)) {
        if (mode == FXP_LINK_MODE_FXP) {
            tx->saved_freq_a = B32(TX_CONTROL + TX_FREQUENCY);
            tx->saved_mode_a = stock_vfo_mode(0u);
            tx->last_hb_ticks = tx->ticks;
        } else {
            if (tx->phase == FXP_PHASE_ACTIVE)
                unkey();
            if (tx->cw_active)
                cw_stop();
            if (tx->split_dirty) {
                cat_exec_lit("FT0;", 4u);
                tx->split_dirty = 0u;
            }
            if (B8(SWR_SCAN_OPEN))
                sq9pd_swr_exit();
        }
        tx->cat_req_len = 0u;
        tx->cat_resp_pending = 0u;
        tx->cw_len = 0u;
        tx->hb_seen = 0u;
    }
    const u8 revision = (u8)((previous + FXP_LINK_MODE_STEP) & FXP_LINK_MODE_REVISION);
    tx->ui_state = (u8)(FXP_LINK_MODE_TAG | revision | mode |
                        (previous & FXP_LINK_BRIDGE_RAM_FAULT));
#endif
}

__attribute__((section(".c2_text"))) void fxp_main_swr_open_hook(void)
{
    stock_swr_prepare();
    set_ui_mode(FXP_LINK_MODE_NONE);
}

__attribute__((section(".c2_text"))) void fxp_main_command(const u8 *packet)
{
    if (packet[0] != FXP_LINK_COMMAND || packet[2] != FXP_LINK_MAGIC_B2) {
        stock_e8(packet);
        return;
    }
    const u8 op = packet[1];
    const u8 arg3 = packet[3];
    const u8 token = packet[4] & FXP_LINK_TOKEN_MASK;
    const u8 lease_sec = packet[FXP_LINK_LEASE_OFFSET];
    const unsigned phase = tx->phase;

    if (op == FXP_OP_MODE_CTRL) {
        if (arg3 < 2u)
            set_ui_mode(arg3 ? FXP_LINK_MODE_FXP : FXP_LINK_MODE_NONE);
        else {
            tx->last_hb_ticks = tx->ticks;
            tx->hb_seen = 1u;
        }
        return;
    }
    if (op == FXP_OP_BRIDGE_CTL) {
        fxp_bridge_ctl(arg3, packet[4]);
        return;
    }
    if (op == FXP_OP_BEEP) {
        stock_beep((arg3 >= 1u && arg3 <= 3u) ? (u32)arg3 : 1u);
        return;
    }
    if (op == FXP_OP_TX_STOP) {
        if (phase == FXP_PHASE_ACTIVE && tx->link == (u8)(token << 2))
            unkey();
        return;
    }
    if ((tx->ui_state & FXP_LINK_MODE_MASK) != FXP_LINK_MODE_FXP)
        return;

    volatile u8 *const swr_flag = (volatile u8 *)SWR_SCAN_OPEN;
    const u8 swr_open = swr_flag[0];
    if (op == FXP_OP_CAT_REQ) {
        cat_req(packet, arg3);
        return;
    }
    if (op == FXP_OP_TX_RENEW || op == FXP_OP_TX_START) {
        if (swr_open || lease_sec > FXP_LINK_MAX_LEASE_S)
            return;
        if (lease_sec && phase == FXP_PHASE_ACTIVE && tx->link == (u8)(token << 2)) {
            tx->started = tx->ticks;
            tx->max_ticks = (u32)lease_sec * (1000u * FXP_TICKS_PER_MS);
        } else if (op == FXP_OP_TX_START && phase == FXP_PHASE_IDLE &&
                   (arg3 & ~FXP_LINK_SPA) == tx->ui_state) {
            key(token, lease_sec);
        }
        return;
    }
    if (op == FXP_OP_CW_CTRL) {
        legacy_cw_ctrl(packet, arg3);
        return;
    }
    if (op == FXP_OP_SWR_CTRL) {
        if (phase != FXP_PHASE_IDLE)
            return;
        if (swr_open && arg3 == 3u) {
            sq9pd_swr_stop();
        } else if (swr_open && arg3 == 0u) {
            sq9pd_swr_exit();
        } else if (arg3 == 1u || arg3 == 2u) {
            if (!swr_open) {
                if (sq9pd_swr_can_open() != 1u) { stock_beep(3u); return; }
                stock_swr_prepare();
                swr_flag[0] = 1u;
                swr_flag[1] = packet[4] & 3u;
                sq9pd_swr_open_tail();
            }
            if (arg3 == 2u && B8(0x84dcu) == 0u) {
                swr_flag[1] = packet[4] & 3u;
                sq9pd_swr_start();
            }
        }
        return;
    }
    if (swr_open)
        return;

    if (op == FXP_OP_SET_FREQ) {
        const u32 w4_7 = (u32)packet[4] | ((u32)packet[5] << 8) |
                         ((u32)packet[6] << 16) | ((u32)packet[7] << 24);
        legacy_set_freq(arg3 & 1u, w4_7);
    } else if (op >= FXP_OP_SET_MODE && op <= FXP_OP_CW_KEY) {
        legacy_cat6(packet);
    }
}

__attribute__((section(".c2_rodata"), used))
const u8 fxp_custom_btn_table[] = {
    0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x48, 0x42, 0x45, 0x36, 0x44, 0x08,
    0x09, 0x82, 0x2b, 0x49, 0x4a, 0x41, 0x2d, 0x0e, 0x07, 0x0a, 0x47, 0x0b,
    0x0c, 0x0f, 0x10, 0x11, 0x12, 0x13, 0x14, 0x4b, 0x4c, 0x16, 0x18, 0x17,
    0x7f, 0x6c, 0x62, 0x63, 0x6d, 0x6e, 0x5e, 0x65, 0x66, 0x83, 0x84, 0x80,
    0x68, 0x67, 0x69, 0x6a, 0x88, 0x81, 0x55, 0x5d, 0x59, 0x5a, 0x53, 0xe0,
    0xe1, 0xe2, 0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0x64, 0xe9, 0xee,
};

struct custom_key_entry {
    unsigned short code;
    u8 flag;
    u8 page;
    u32 id;
    void (*fn)(unsigned);
};
_Static_assert(sizeof(struct custom_key_entry) == 12, "MAIN key_table_entry size");

__attribute__((section(".c2_rodata"), aligned(4), used))
const struct custom_key_entry fxp_custom_key_plugins = {
    0x0596, 0, 0, FXP_CUSTOM_KEY_ID, fxp_custom_plugins_click,
};

C4FN static u8 br_hex_digit(u8 nib)
{
    nib &= 0x0Fu;
    return (u8)(nib + (nib < 10u ? 0x30u : 0x37u));
}

C4FN static void br_put_hex(u8 *dst, u16 val, u8 digits)
{
    while (digits--) {
        dst[digits] = br_hex_digit((u8)val);
        val >>= 4;
    }
}

C4FN static void br_reset_queues(void)
{
    br->rx_wr = 0u;
    br->rx_rd = 0u;
    br->tx_wr = 0u;
    br->tx_rd = 0u;
    br->tx_inflight = 0u;
}

C4FN static u8 br_guard_byte(u8 tail, u8 index)
{
    return (u8)((tail ? 0x5Au : 0xA5u) ^ (u8)(index * (tail ? 17u : 13u)));
}

C4FN static void br_initialize(void)
{
    volatile u8 *state = (volatile u8 *)br;
    volatile u8 *lead = (volatile u8 *)FXP_BRIDGE_RAM_START;
    volatile u8 *trail = (volatile u8 *)FXP_BRIDGE_STATE_END;
    for (u32 i = 0u; i < sizeof(*br); ++i)
        state[i] = 0u;
    for (u8 i = 0u; i < FXP_BRIDGE_GUARD_BYTES; ++i) {
        lead[i] = br_guard_byte(0u, i);
        trail[i] = br_guard_byte(1u, i);
    }
    br->pad = FXP_BRIDGE_GUARD_INIT;
}

C4FN static void br_send_ram_fault(void)
{
    u8 frame[10];
    frame[0] = 0x01u;
    frame[1] = 0x5Au;
    br_put_hex(frame + 2u, 1u, 4u);
    frame[6] = FXP_BRIDGE_ERR_RAM_CORRUPT;
    frame[7] = 0x04u;
    u8 sum = 0u;
    for (u8 i = 0u; i < 8u; ++i)
        sum = (u8)(sum + frame[i]);
    br_put_hex(frame + 8u, sum, 2u);
    (void)stock_hri_usb_send(frame, sizeof(frame));
}

C4FN static void br_latch_ram_fault(void)
{
    if (tx->ui_state & FXP_LINK_BRIDGE_RAM_FAULT)
        return;
    br->gate = 0u;
    br->credit = 0u;
    br_reset_queues();
    br->pad = FXP_BRIDGE_GUARD_FAULT;
    tx->ui_state |= FXP_LINK_BRIDGE_RAM_FAULT;
    br_send_ram_fault();
}

C4FN static u8 br_check_integrity(void)
{
    volatile u8 *lead = (volatile u8 *)FXP_BRIDGE_RAM_START;
    volatile u8 *trail = (volatile u8 *)FXP_BRIDGE_STATE_END;
    if ((tx->ui_state & FXP_LINK_BRIDGE_RAM_FAULT) || br->pad == FXP_BRIDGE_GUARD_FAULT) {
        br->gate = 0u;
        br->credit = 0u;
        br->pad = FXP_BRIDGE_GUARD_FAULT;
        tx->ui_state |= FXP_LINK_BRIDGE_RAM_FAULT;
        return 0u;
    }
    if (br->pad != FXP_BRIDGE_GUARD_INIT) {
        br_initialize();
        return 1u;
    }
    for (u8 i = 0u; i < FXP_BRIDGE_GUARD_BYTES; ++i) {
        if (lead[i] != br_guard_byte(0u, i) || trail[i] != br_guard_byte(1u, i)) {
            br_latch_ram_fault();
            return 0u;
        }
    }
    return 1u;
}

C4FN static __attribute__((used)) void br_check_timeout(void)
{
    if (!br_check_integrity())
        return;
    if (br->gate && (tx->ticks - br->last_hb_ticks) >= FXP_BRIDGE_HB_TIMEOUT_TICKS) {
        br->gate = 0u;
        br->credit = 0u;
        br_reset_queues();
    }
}

C4FN static void br_enqueue_hri(const u8 *opaque, u16 len)
{
    if (len > FXP_BRIDGE_RAW_MAX || (u8)(br->tx_wr - br->tx_rd) >= 2u)
        return;
    struct fxp_bridge_tx_slot *slot = &br->tx_slots[br->tx_wr & 1u];
    u8 *dst = slot->hri;
    dst[0] = 0x01u;
    dst[1] = 0x5Au; /* 'Z' */
    br_put_hex(dst + 2u, len, 4u);
    for (u16 i = 0u; i < len; ++i)
        dst[6u + i] = opaque[i];
    dst[6u + len] = 0x04u;
    u8 sum = 0u;
    for (u16 i = 0u; i < (u16)(7u + len); ++i)
        sum = (u8)(sum + dst[i]);
    br_put_hex(dst + 7u + len, sum, 2u);
    slot->hri_len = (u16)(9u + len);
    br->tx_wr++;
}

C4FN static __attribute__((used)) void br_enqueue_err(u8 code)
{
    br_enqueue_hri(&code, 1u);
}

#ifdef FXP_RAM_PRECHECK
C4FN static u8 br_precheck_pattern(u32 offset, u8 inverse)
{
    u8 value = (u8)((offset * 29u) ^ (offset >> 3) ^ 0xA5u);
    return inverse ? (u8)~value : value;
}

C4FN void fxp_main_ram_precheck_service(void)
{
    volatile u8 *ram = (volatile u8 *)FXP_BRIDGE_RAM_START;
    const u8 state = tx->saved_mode_a;
    if (state == 0u) {
        for (u32 i = 0u; i < FXP_BRIDGE_RAM_END - FXP_BRIDGE_RAM_START; ++i)
            ram[i] = br_precheck_pattern(i, 0u);
        tx->saved_freq_a = 0u;
        tx->saved_mode_a = 1u;
        tx->max_ticks = tx->ticks + 10000u;
        return;
    }
    if (state == 3u)
        return;
    if ((int)(tx->ticks - tx->max_ticks) < 0)
        return;
    const u8 inverse = (u8)(tx->saved_freq_a & 1u);
    if (state == 1u || state == 2u) {
        for (u32 i = 0u; i < FXP_BRIDGE_RAM_END - FXP_BRIDGE_RAM_START; ++i) {
            if (ram[i] != br_precheck_pattern(i, inverse)) {
                tx->saved_mode_a = 3u;
                tx->ui_state |= FXP_LINK_BRIDGE_RAM_FAULT;
                return;
            }
        }
        tx->saved_freq_a |= 2u;
        tx->saved_freq_a ^= 1u;
        for (u32 i = 0u; i < FXP_BRIDGE_RAM_END - FXP_BRIDGE_RAM_START; ++i)
            ram[i] = br_precheck_pattern(i, (u8)(tx->saved_freq_a & 1u));
        tx->saved_mode_a = (u8)((tx->saved_freq_a & 1u) ? 2u : 1u);
        tx->max_ticks = tx->ticks + 10000u;
    }
}
#endif

C4FN u8 fxp_main_ram_telem_byte(u8 value)
{
#ifdef FXP_RAM_PRECHECK
    (void)value;
    if (tx->saved_mode_a == 3u)
        return 127u;
    return (tx->saved_freq_a & 2u) ? 126u : 125u;
#else
    return (tx->ui_state & FXP_LINK_BRIDGE_RAM_FAULT) ? 127u : value;
#endif
}

C4FN void fxp_bridge_service(void)
{
#ifdef FXP_RAM_PRECHECK
    return;
#else
    if (!br_check_integrity())
        return;
    br_check_timeout();
    if (br->tx_inflight && B8(HRI_USB_TX_BUSY) == 0u) {
        br->tx_inflight = 0u;
        br->tx_rd++;
    }
    if (!br->tx_inflight && br->tx_wr != br->tx_rd && B8(HRI_USB_TX_BUSY) == 0u) {
        struct fxp_bridge_tx_slot *slot = &br->tx_slots[br->tx_rd & 1u];
        if (stock_hri_usb_send(slot->hri, slot->hri_len))
            br->tx_inflight = 1u;
    }
    if (br->gate && br->rx_wr != br->rx_rd && br->credit > 0u && B8(DISP_TX_BUSY) == 0u) {
        const u8 *src = br->rx_slots[br->rx_rd & 1u].e9;
        volatile u8 *dst = (volatile u8 *)DISP_TX_BUF;
        for (u16 i = 0u; i < FXP_BRIDGE_LINK_BYTES; ++i)
            dst[i] = src[i];
        B16(DISP_TX_LEN) = FXP_BRIDGE_LINK_BYTES;
        stock_disp_send(FXP_BRIDGE_LINK_BYTES);
        br->rx_rd++;
        br->credit--;
    }
#endif
}

C4FN static void fxp_bridge_ctl(u8 action, u8 value)
{
#ifdef FXP_RAM_PRECHECK
    (void)action;
    (void)value;
#else
    if (!br_check_integrity())
        return;
    if (action == FXP_BRIDGE_CTL_ON) {
        br_reset_queues();
        br->gate = 1u;
        br->credit = (value >= 1u && value <= 2u) ? value : 2u;
        br->last_hb_ticks = tx->ticks;
    } else if (action == FXP_BRIDGE_CTL_OFF) {
        br->gate = 0u;
        br->credit = 0u;
        br_reset_queues();
    } else if (action == FXP_BRIDGE_CTL_HEARTBEAT) {
        if (br->gate)
            br->last_hb_ticks = tx->ticks;
    } else if (action == FXP_BRIDGE_CTL_CREDIT) {
        if (br->gate) {
            if (value == 0u)
                br->credit = 0u;
            else {
                u8 c = (u8)(br->credit + value);
                br->credit = (c > 2u) ? 2u : c;
            }
        }
    }
#endif
}

C4FN __attribute__((used))
void fxp_bridge_hri_z(const u8 *opaque, u16 len)
{
#ifdef FXP_RAM_PRECHECK
    (void)opaque;
    (void)len;
#else
    br_check_timeout();
    if (!br_check_integrity()) {
        br_send_ram_fault();
        return;
    }
    if (!br->gate) {
        br_enqueue_err(FXP_BRIDGE_ERR_CLOSED);
        return;
    }
    if (len > FXP_BRIDGE_RAW_MAX) {
        br_enqueue_err(FXP_BRIDGE_ERR_TOO_LARGE);
        return;
    }
    const u8 qcnt = (u8)(br->rx_wr - br->rx_rd);
    if (qcnt >= 2u || br->credit <= qcnt) {
        br_enqueue_err(FXP_BRIDGE_ERR_BUSY);
        return;
    }
    u8 *e9 = br->rx_slots[br->rx_wr & 1u].e9;
    e9[0] = FXP_BRIDGE_E9_CMD;
    e9[1] = (u8)len;
    e9[2] = (u8)(len >> 8);
    for (u16 i = 0u; i < FXP_BRIDGE_RAW_MAX; ++i)
        e9[3u + i] = (i < len) ? opaque[i] : 0u;
    e9[FXP_BRIDGE_LINK_BYTES - 1u] = 0u;
    br->rx_wr++;
#endif
}

C4FN __attribute__((used))
void fxp_bridge_disp_e9(const u8 *frame)
{
#ifdef FXP_RAM_PRECHECK
    (void)frame;
#else
    br_check_timeout();
    if (!br_check_integrity() || !br->gate || frame[0] != FXP_BRIDGE_E9_CMD)
        return;
    const u16 len = (u16)frame[1] | ((u16)frame[2] << 8);
    if (len > FXP_BRIDGE_RAW_MAX)
        return;
    br_enqueue_hri(frame + 3u, len);
#endif
}

C4FN __attribute__((used))
u8 fxp_d2m_e9_special_try(const u8 *frame, u16 len)
{
#ifdef FXP_RAM_PRECHECK
    (void)frame;
    (void)len;
    return 0u;
#else
    if (len != FXP_BRIDGE_LINK_BYTES || frame[0] != FXP_BRIDGE_E9_CMD)
        return 0u;
    const u16 blen = (u16)frame[1] | ((u16)frame[2] << 8);
    if (blen > FXP_BRIDGE_RAW_MAX ||
        stock_e9_checksum((u8 *)frame, FXP_BRIDGE_LINK_BYTES) != 1u)
        return 0u;
    fxp_bridge_disp_e9(frame);
    return 1u;
#endif
}

C2TAIL void fxp_main_desktop_idle_dispatch(const u8 *packet)
{
    if (packet[0] != FXP_LINK_COMMAND || packet[2] != FXP_LINK_MAGIC_B2)
        return;
    const u8 op = packet[1];
    const u8 action = packet[3];
    if (op == FXP_OP_MODE_CTRL && action == 3u) {
        const u8 idle = (u8)(packet[4] != 0u && B8(FXP_BRIDGE_STATE_ADDR + 4u) != 0u);
        if (idle && B8(FXP_DESKTOP_IDLE_ADDR) == 0u)
            B32(FXP_STATUS_20_LAST_TICKS_ADDR) = tx->ticks;
        B8(FXP_DESKTOP_IDLE_ADDR) = idle;
    } else if ((op == FXP_OP_MODE_CTRL && action < 2u) ||
               (op == FXP_OP_BRIDGE_CTL && action < 2u)) {
        B8(FXP_DESKTOP_IDLE_ADDR) = 0u;
    }
}

C2TAIL u8 fxp_main_20_periodic_should_send(void)
{
    const u32 now = tx->ticks;
    if (B8(FXP_BRIDGE_STATE_ADDR + 4u) == 0u) {
        B8(FXP_DESKTOP_IDLE_ADDR) = 0u;
        return 1u;
    }
    if (B8(FXP_DESKTOP_IDLE_ADDR) == 0u || fxp_main_rf_state() != FXP_LINK_IDLE)
        return 1u;
    if ((u32)(now - B32(FXP_STATUS_20_LAST_TICKS_ADDR)) < FXP_STATUS_20_INTERVAL_TICKS)
        return 0u;
    B32(FXP_STATUS_20_LAST_TICKS_ADDR) = now;
    return 1u;
}

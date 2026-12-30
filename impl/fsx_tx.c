/* Resident DISPLAY V3-1 Controlled TX Core, E8/F8 UART Link, RX/TX Ring & UTC Anchor.
 * Compiled STRICTLY with -mthumb -mfloat-abi=soft -Oz (ZERO VFP/NEON insns). */

#include <stddef.h>
#include <stdint.h>

#include "fsx_tx.h"
#include "fsu_service_core.h"

#define FSX_DATA   __attribute__((used, section(".stub_data_ext")))
#define FSX_RODATA __attribute__((used))
#define FSX_NOINL  __attribute__((noinline))
#define FSX_COLD      __attribute__((noinline, section(".second_code")))
#define FSX_STUB_TAIL __attribute__((noinline, section(".stub_payload_tail")))
#define CALL(type, addr) ((type)(uintptr_t)(addr))

#define REG8(addr)  (*(volatile uint8_t *)(uintptr_t)(addr))
#define REG16(addr) (*(volatile uint16_t *)(uintptr_t)(addr))
#define REG32(addr) (*(volatile uint32_t *)(uintptr_t)(addr))

#define LOAD(p)     __atomic_load_n((p), __ATOMIC_ACQUIRE)
#define STORE(p, v) __atomic_store_n((p), (v), __ATOMIC_RELEASE)

static int32_t tx_e9_send_raw(const uint8_t *pkt269);
static void tx_bridge_set_error(uint8_t code);
static void tx_bridge_diag_flush_internal(uint32_t force);
static void tx_bridge_diag_path_flush_internal(void);

/* Verified RZ/A1H DISPLAY V01-10 stock addresses (ZH & EN parity checked). */
#define STOCK_PROTO_SEND        0x60414A1Cu
#define STOCK_UART_TX_RESET     0x60415470u
#define STOCK_TIME_US           0x6041669Cu
#define STOCK_RTC_GET           0x604135D4u
#define STOCK_TZ_INDEX          0x607C01C4u
#define STOCK_SNAPSHOT_ADDR     0x608AE9E0u
#define STOCK_RADIO_INIT_BUF    0x60935BB4u
#define STOCK_DLY_TSK           0x604797C8u
#define STOCK_NORTI_CURR_TID    0x608BFE10u
#define CACHE_CLEAN_DCACHE      0x60402FA8u
#define STOCK_SILENCE_ADDR      0x6095C500u
#define STOCK_DMA3_STATUS       0xE82000E4u
#define STOCK_DMA3_BUSY         (1u << 2)
#define STOCK_DMA3_ERROR        (1u << 4)
#define STOCK_CALL_OFFSET       0x13Eu
#define STOCK_CALL_LEN          10u
#define STOCK_STATUS_LEDS       0x1Fu
#define STOCK_TX_LED_A          0x02u
#define STOCK_TX_LED_B          0x20u
#define STOCK_STATUS_METER_PAGE 3u
#define STOCK_STATUS_PO         0x9Cu
#define STOCK_VFO_MODE          0xA3u
#define STOCK_VFO_FOCUS         0xA4u
#define STOCK_VFO_METER         0xCEu
#define STOCK_VFO_METER_LEVEL   0xCFu
#define STOCK_VFO_STRIDE        0x4Cu
#define STOCK_METER_PO          0u
#define TX_METER_HOLD_MS        1100u
#define RTC_SYNC_PERIOD_MS      1000u
#define FSX_TX_MAGIC            0x31545846u /* "FXT1" */

typedef struct { uint32_t lo; uint32_t hi; } fsx_u64_w_t;

/* Kept strictly 4-byte aligned so .stub_payload stays anchored at 0x606C2FBC. */
typedef struct {
    fsx_tx_shared_t s;
    volatile uint32_t telemetry_valid_mask;
    uint32_t magic;
    uint8_t  link_active_mode;
    uint8_t  mode_report;
    uint8_t  rf_status;
    uint8_t  tx_status_token;
    uint8_t  tx_started_by_us;
    uint8_t  link_pumping;
    uint8_t  utc_anchored;
    uint8_t  utc_source;
    uint8_t  utc_locked;
    uint8_t  last_tz_idx;
    uint8_t  po_meter_native;

    uint16_t tx_hang_ms;
    uint16_t tx_swr_limit;
    uint16_t tx_ptt_lead_ms;
    uint8_t  ui_tid;
    uint8_t  uart_busy_tracking;
    volatile uint8_t dimmer_wake_needed;
    volatile uint8_t bridge_active;
    volatile uint8_t desktop_idle;
    uint8_t  hb_phase;

    uint32_t uart_busy_since_ms;
    uint32_t last_dimmer_wake_ms;

    uint32_t ms_now;

    uint32_t tx_lease_ms;
    uint32_t prev_us;
    uint32_t us_rem;
    uint32_t tx_lease_until_ms;
    uint32_t tx_key_req_ms;
    uint32_t tx_stop_start_ms;
    uint32_t tx_stop_retry_ms;
    uint32_t tx_hang_until_ms;
    uint32_t tx_cooldown_until_ms;
    uint32_t tx_high_swr_ms;
    uint32_t tx_status_ms;
    uint32_t last_hb_ms;
    uint32_t last_rtc_ms;
    uint32_t po_meter_ms;
    fsx_u64_w_t tx_target_utc_w;

    volatile uint32_t utc_seq;
    fsx_u64_w_t utc_base_w;
    uint32_t utc_anchor_mono_us;
    fsx_u64_w_t utc_offset_w;

    uint32_t tx_dma_state;
    const fsx_tx_frame_t *tx_borrowed;

    /* V3.0.1 CAT RPC state */
    uint32_t cat_cw_seq_mask;
    volatile uint8_t cat_busy;
    uint8_t  cat_next_seq;
    volatile uint8_t cat_wait_active;
    uint8_t  cat_wait_seq;
    volatile uint8_t cat_resp_done;
    uint8_t  cat_resp_err;
    uint8_t  cat_resp_len;
    uint8_t  cat_pad;
    char     cat_resp_buf[FSX_CAT_MAX_RESP + 4u];

    uint32_t link_p0_wr, link_p0_rd;
    uint32_t link_p1_wr, link_p1_rd;
    uint32_t link_p2_wr, link_p2_rd;
    uint8_t  link_p0[FSX_LINK_P0_CAP][FSX_LINK_BYTES];
    uint8_t  link_p1[FSX_LINK_P1_CAP][FSX_LINK_BYTES];
    uint8_t  link_p2[FSX_LINK_P2_CAP][FSX_LINK_BYTES];
} fsx_tx_rt_t;

typedef char fsx_tx_rt_align_must_be_4[(_Alignof(fsx_tx_rt_t) == 4u) ? 1 : -1];
typedef char fsx_tx_lease_offset_must_be_172[
    (__builtin_offsetof(fsx_tx_rt_t, tx_lease_ms) == 172u) ? 1 : -1];

typedef struct {
    volatile uint32_t first_e9;
    volatile uint32_t first_e9_seen;
    volatile uint32_t credit_returns;
    volatile uint32_t drop_unsafe;
    volatile uint32_t drop_inactive;
    volatile uint32_t drop_short;
    volatile uint32_t drop_long;
    volatile uint32_t drop_blen;
    volatile uint32_t drop_checksum;
    volatile uint32_t drop_queue_full;
    volatile uint32_t first_drop_state;
    uint32_t first_drop_length;
    uint8_t first_drop_head[8];
    uint32_t last_log_ms;
    volatile uint32_t rx_valid;
    volatile uint32_t e9_tx_attempt;
    volatile uint32_t e9_tx_ok;
    volatile uint32_t e9_tx_fail;
    volatile uint32_t e9_tx_busy;
    volatile uint32_t main_hb_rx;
    volatile uint32_t main_f8_rx;
    volatile uint32_t bridge_hb_attempt;
    volatile uint32_t bridge_hb_ok;
    volatile uint32_t bridge_hb_busy;
    volatile uint32_t bridge_hb_last_ok_ms;
    volatile uint32_t bridge_hb_ok_seen;
    volatile uint32_t bridge_hb_max_gap_ms;
    volatile uint32_t bridge_hb_busy_607c02bd;
    volatile uint32_t bridge_hb_busy_608ae2a1;
    volatile uint32_t bridge_hb_busy_607c02be;
    volatile uint32_t bridge_hb_busy_607c02d4;
} fsx_bridge_diag_t;

volatile uint32_t fsx_rx_ring_enabled FSX_DATA = 0u;
volatile uint32_t fsx_scope_enabled FSX_DATA = 0u;
static fsx_tx_rt_t g_tx_rt FSX_DATA = { .magic = 0u };
static fsx_bridge_diag_t g_bridge_diag FSX_DATA;
static fsx_audio_dma_arena_t *const AD = (fsx_audio_dma_arena_t *)(uintptr_t)FSX_AD_BASE;

static uint64_t u64_unpack(fsx_u64_w_t w)
{
    return (uint64_t)w.lo | ((uint64_t)w.hi << 32);
}

static fsx_u64_w_t u64_pack(uint64_t v)
{
    fsx_u64_w_t w = { (uint32_t)v, (uint32_t)(v >> 32) };
    return w;
}

static uint32_t irq_save(void)
{
    uint32_t cpsr;
    __asm__ volatile("mrs %0, cpsr\n\tcpsid i" : "=r"(cpsr) :: "memory");
    return cpsr;
}

static void irq_restore(uint32_t cpsr)
{
    __asm__ volatile("msr cpsr_c, %0" :: "r"(cpsr) : "memory");
}

static void mem_zero_b(void *dst, uint32_t n)
{
    uint8_t *p = (uint8_t *)dst;
    for (uint32_t i = 0u; i < n; ++i)
        p[i] = 0u;
}

static void mem_copy_b(void *dst, const void *src, uint32_t n)
{
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    for (uint32_t i = 0u; i < n; ++i)
        d[i] = s[i];
}

static uint32_t bswap32_u(uint32_t v)
{
    return ((v & 0x000000FFu) << 24) | ((v & 0x0000FF00u) << 8) |
           ((v & 0x00FF0000u) >> 8)  | ((v & 0xFF000000u) >> 24);
}

static void tx_init_once(void)
{
    if (g_tx_rt.magic == FSX_TX_MAGIC)
        return;
    mem_zero_b(&g_tx_rt, (uint32_t)sizeof(g_tx_rt));
    g_tx_rt.s.sample_rate_hz = 16000u;
    g_tx_rt.tx_swr_limit = 300u;
    g_tx_rt.prev_us = CALL(uint32_t (*)(void), STOCK_TIME_US)();
    STORE(&g_tx_rt.magic, FSX_TX_MAGIC);
}

/* ---- Timing & Seqlock UTC Anchor -------------------------------------- */

static uint32_t tx_time_now_us(void)
{
    return CALL(uint32_t (*)(void), STOCK_TIME_US)();
}

static uint32_t tx_time_now_ms(void)
{
    tx_init_once();
    uint32_t cpsr = irq_save();
    const uint32_t cur = tx_time_now_us();
    const uint32_t delta = cur - g_tx_rt.prev_us;
    const uint32_t tot = g_tx_rt.us_rem + delta;
    g_tx_rt.prev_us = cur;
    g_tx_rt.ms_now += tot / 1000u;
    g_tx_rt.us_rem = tot % 1000u;
    const uint32_t now = g_tx_rt.ms_now;
    irq_restore(cpsr);
    return now;
}

static FSX_COLD int bcd2bin(uint8_t v)
{
    return (int)(((v >> 4) & 0x0Fu) * 10u + (v & 0x0Fu));
}

static FSX_COLD uint64_t ymd_hms_to_unix_s(int32_t y, int32_t m, int32_t d,
                                  int32_t hh, int32_t mm, int32_t ss)
{
    static const uint16_t days_before_month[12] =
        { 0u, 31u, 59u, 90u, 120u, 151u, 181u, 212u, 243u, 273u, 304u, 334u };
    const uint32_t year = (uint32_t)(y - 2000);
    uint32_t days = 10957u + year * 365u + (year + 3u) / 4u - (year > 100u);
    days += days_before_month[(uint32_t)m - 1u] + (uint32_t)d - 1u;
    if (m > 2 && (year & 3u) == 0u && year != 100u)
        ++days;
    return (uint64_t)days * 86400ull +
           (uint64_t)(uint32_t)hh * 3600ull +
           (uint64_t)(uint32_t)mm * 60ull +
           (uint64_t)(uint32_t)ss;
}

static FSX_COLD void utc_anchor_reset(uint64_t base_us, uint32_t mono_us,
                                     uint8_t tz_idx)
{
    uint32_t s = g_tx_rt.utc_seq + 1u;
    STORE(&g_tx_rt.utc_seq, s);
    g_tx_rt.utc_base_w = u64_pack(base_us);
    g_tx_rt.utc_anchor_mono_us = mono_us;
    g_tx_rt.last_tz_idx = tz_idx;
    STORE(&g_tx_rt.utc_anchored, 1u);
    STORE(&g_tx_rt.utc_seq, s + 1u);
}

static FSX_COLD void sync_rtc_anchor(int force)
{
    const uint32_t now_ms = tx_time_now_ms();
    if (!force && LOAD(&g_tx_rt.utc_anchored) &&
        (uint32_t)(now_ms - g_tx_rt.last_rtc_ms) < RTC_SYNC_PERIOD_MS)
        return;
    g_tx_rt.last_rtc_ms = now_ms;

    uint8_t bcd[7] = { 0u };
    CALL(uint32_t (*)(uint8_t *), STOCK_RTC_GET)(bcd);
    uint32_t now_u = tx_time_now_us();
    uint8_t tz_idx = REG8(STOCK_TZ_INDEX);
    int32_t yr = 2000 + bcd2bin(bcd[0]);
    int32_t mo = bcd2bin(bcd[1]);
    int32_t dy = bcd2bin(bcd[2]);
    const int valid_bcd = (mo >= 1 && mo <= 12 && dy >= 1 && dy <= 31 &&
                           bcd[4] <= 0x23u && bcd[5] <= 0x59u && bcd[6] <= 0x59u);
    uint64_t rtc_us = 0ull;
    if (valid_bcd) {
        int64_t unix_s = (int64_t)ymd_hms_to_unix_s(
            yr, mo, dy, bcd2bin(bcd[4]), bcd2bin(bcd[5]), bcd2bin(bcd[6]));
        if (tz_idx <= 52u)
            unix_s -= (int64_t)(((int32_t)tz_idx - 24) * 1800);
        if (unix_s < 0)
            unix_s = 0;
        rtc_us = (uint64_t)unix_s * 1000000ull;
    }

    uint32_t cpsr = irq_save();
    if (valid_bcd) {
        uint32_t reset = !g_tx_rt.utc_anchored || tz_idx != g_tx_rt.last_tz_idx;
        if (!reset) {
            const uint32_t elapsed_u = now_u - g_tx_rt.utc_anchor_mono_us;
            const uint64_t mono_us = u64_unpack(g_tx_rt.utc_base_w) + (uint64_t)elapsed_u;
            const int64_t drift = (int64_t)rtc_us - (int64_t)mono_us;
            reset = (drift > 2000000ll || drift < -2000000ll);
            if (!reset && elapsed_u >= 1000000000u) {
                uint32_t s = g_tx_rt.utc_seq + 1u;
                STORE(&g_tx_rt.utc_seq, s);
                g_tx_rt.utc_base_w = u64_pack(mono_us);
                g_tx_rt.utc_anchor_mono_us = now_u;
                STORE(&g_tx_rt.utc_seq, s + 1u);
            }
        }
        if (reset)
            utc_anchor_reset(rtc_us, now_u, tz_idx);
    } else if (!g_tx_rt.utc_anchored) {
        utc_anchor_reset(ymd_hms_to_unix_s(2026, 12, 4, 12, 0, 0) * 1000000ull,
                         now_u, tz_idx);
    }
    irq_restore(cpsr);
}

static FSX_COLD int32_t utc_get_sync(fsx_v3_time_sync_t *out)
{
    if (!out)
        return FSX_V3_E_INVALID;
    tx_init_once();
    if (!LOAD(&g_tx_rt.utc_anchored))
        sync_rtc_anchor(1);
    uint64_t base_us = 0u;
    uint32_t anchor_u = 0u;
    uint32_t now_u = 0u;
    int64_t off_us = 0;
    uint8_t src = 0u, lck = 0u;
    for (uint32_t tries = 0u; tries < 8u; ++tries) {
        uint32_t s0 = LOAD(&g_tx_rt.utc_seq);
        if (s0 & 1u)
            continue;
        base_us  = u64_unpack(g_tx_rt.utc_base_w);
        anchor_u = g_tx_rt.utc_anchor_mono_us;
        off_us   = (int64_t)u64_unpack(g_tx_rt.utc_offset_w);
        src      = g_tx_rt.utc_source;
        lck      = g_tx_rt.utc_locked;
        now_u    = tx_time_now_us();
        uint32_t s1 = LOAD(&g_tx_rt.utc_seq);
        if (s0 == s1)
            break;
    }
    uint32_t elapsed_us = now_u - anchor_u;
    int64_t u = (int64_t)base_us + (int64_t)elapsed_us + off_us;
    if (u < 0)
        u = 0;
    out->utc_us = (uint64_t)u;
    out->mono_us = now_u;
    out->drift_ppb = 0;
    out->source = src;
    out->locked = lck;
    out->reserved[0] = 0u;
    out->reserved[1] = 0u;
    return FSX_V3_OK;
}

static FSX_COLD int32_t utc_adjust_ms(int32_t delta_ms)
{
    tx_init_once();
    uint32_t cpsr = irq_save();
    uint32_t s = g_tx_rt.utc_seq + 1u;
    STORE(&g_tx_rt.utc_seq, s);
    int64_t off_us = (int64_t)u64_unpack(g_tx_rt.utc_offset_w) + (int64_t)delta_ms * 1000ll;
    g_tx_rt.utc_offset_w = u64_pack((uint64_t)off_us);
    g_tx_rt.utc_source = 2u; /* FT8_SYNC */
    g_tx_rt.utc_locked = 1u;
    STORE(&g_tx_rt.utc_seq, s + 1u);
    irq_restore(cpsr);
    return FSX_V3_OK;
}

/* ---- 3-Priority E8/F8 UART Link Queue --------------------------------- */

static int fxp_status_frame(uint8_t type, uint32_t length)
{
    return (type == 0x20u && length == 0x13Cu) ||
           (type == 0x60u && length == 0x14Du) ||
           (type == 0x62u && length == 0x23Bu);
}

static void fxp_link_restore_status(uint8_t *packet, uint32_t length)
{
    packet[length - 1u] = (uint8_t)(packet[length - 1u] - (
        packet[FSX_LINK_STATUS_OFFSET] +
        packet[FSX_LINK_POWER_OFFSET] +
        packet[FSX_LINK_MODE_FLAGS_OFFSET]));
    packet[FSX_LINK_STATUS_OFFSET] = 0u;
    packet[FSX_LINK_POWER_OFFSET] = 0u;
    packet[FSX_LINK_MODE_FLAGS_OFFSET] = 0u;
}

static int tx_link_packet_allowed(const uint8_t pkt[FSX_LINK_BYTES])
{
    if (pkt[1] != FSX_OP_TX_START && pkt[1] != FSX_OP_TX_RENEW)
        return 1;
    const uint8_t lease = LOAD(&g_tx_rt.s.tx_lease_state);
    return pkt[4] == g_tx_rt.s.link_token && !LOAD(&g_tx_rt.s.tx_fault) &&
           lease >= FSX_V3_TX_REQUESTING && lease <= FSX_V3_TX_HANG;
}

static uint8_t ascii_upper(uint8_t c)
{
    return (c >= 'a' && c <= 'z') ? (uint8_t)(c - 0x20u) : c;
}

static int cat_is_cw_tx_cmd(uint8_t c0, uint8_t c1, uint8_t c2, uint8_t c3)
{
    c0 = ascii_upper(c0);
    c1 = ascii_upper(c1);
    if (c0 == 'K' && c1 == 'M')
        return 1;
    if (c0 == 'K' && c1 == 'Y')
        return !(c2 == '0' && c3 == '0');
    if (c0 == 'T' && c1 == 'X')
        return c2 != '0';
    return 0;
}

static __attribute__((noinline)) int uart_tx_busy(void)
{
    return REG8(0x607C02BDu) != 0u || REG8(0x608AE2A1u) != 0u ||
           REG8(0x607C02BEu) != 0u || REG32(0x607C02D4u) != 0u;
}

/* Stock sets [0x607C02D4] = 3 after every enqueue and a priority 3 task counts it down once per
 * ~1 ms fast-timer wake: a ~3 ms minimum gap between frames, not a pending transaction. */
enum {
    TX_GAP_WAIT_US = 5000u,
    TX_GAP_MAX_SPINS = 60000u,
    TX_REPLY_MAX_PUMPS = 4u,
    TX_HB_SLOTS = 4u,
    TX_HB_SLOT_MS = FSX_HB_PERIOD_MS / TX_HB_SLOTS,
    TX_HB_FIRST = 0xFFu,
};

static int uart_tx_gap_only(void)
{
    return REG32(0x607C02D4u) != 0u && REG8(0x607C02BDu) == 0u &&
           REG8(0x608AE2A1u) == 0u && REG8(0x607C02BEu) == 0u;
}

/* Bounded wait for the inter-frame gap. The caller runs below priority 3, so the stock countdown
 * task preempts this loop; any other busy source returns at once. */
static void uart_tx_wait_gap(void)
{
    const uint32_t start_us = tx_time_now_us();
    for (uint32_t spin = 0u; spin < TX_GAP_MAX_SPINS && uart_tx_gap_only(); ++spin) {
        if ((uint32_t)(tx_time_now_us() - start_us) >= TX_GAP_WAIT_US)
            break;
    }
}

static void tx_bridge_hb_note_attempt(void)
{
    const uint8_t busy_607c02bd = (uint8_t)(REG8(0x607C02BDu) != 0u);
    const uint8_t busy_608ae2a1 = (uint8_t)(REG8(0x608AE2A1u) != 0u);
    const uint8_t busy_607c02be = (uint8_t)(REG8(0x607C02BEu) != 0u);
    const uint8_t busy_607c02d4 = (uint8_t)(REG32(0x607C02D4u) != 0u);
    (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_attempt, 1u, __ATOMIC_RELAXED);
    if (busy_607c02bd)
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02bd, 1u, __ATOMIC_RELAXED);
    if (busy_608ae2a1)
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_608ae2a1, 1u, __ATOMIC_RELAXED);
    if (busy_607c02be)
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02be, 1u, __ATOMIC_RELAXED);
    if (busy_607c02d4)
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02d4, 1u, __ATOMIC_RELAXED);
    if (busy_607c02bd || busy_608ae2a1 || busy_607c02be || busy_607c02d4 ||
        __atomic_load_n(&g_tx_rt.link_pumping, __ATOMIC_ACQUIRE) != 0u)
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy, 1u, __ATOMIC_RELAXED);
}

static void tx_bridge_hb_note_success(uint32_t now_ms)
{
    if (__atomic_exchange_n(&g_bridge_diag.bridge_hb_ok_seen, 1u, __ATOMIC_ACQ_REL) != 0u) {
        const uint32_t last = __atomic_load_n(&g_bridge_diag.bridge_hb_last_ok_ms, __ATOMIC_ACQUIRE);
        const uint32_t gap = now_ms - last;
        uint32_t max_gap = __atomic_load_n(&g_bridge_diag.bridge_hb_max_gap_ms, __ATOMIC_RELAXED);
        while (gap > max_gap &&
               !__atomic_compare_exchange_n(&g_bridge_diag.bridge_hb_max_gap_ms, &max_gap, gap, 0,
                                            __ATOMIC_RELAXED, __ATOMIC_RELAXED)) {}
    }
    __atomic_store_n(&g_bridge_diag.bridge_hb_last_ok_ms, now_ms, __ATOMIC_RELEASE);
    (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_ok, 1u, __ATOMIC_RELAXED);
}

static void fsx_link_pump(void)
{
    /* Guard stock proto_send with an atomic mutex so UI and worker tasks never
     * race stock UART TX state, while allowing worker-thread CAT RPC to pump
     * when the UI task is blocked. */
    if (__atomic_exchange_n(&g_tx_rt.link_pumping, 1u, __ATOMIC_ACQUIRE))
        return;
    for (;;) {
        if (uart_tx_busy())
            break;
        uint8_t pkt[FSX_LINK_BYTES];
        int found = 0;
        uint32_t cpsr = irq_save();
        if (g_tx_rt.link_p0_rd != g_tx_rt.link_p0_wr) {
            mem_copy_b(pkt, g_tx_rt.link_p0[g_tx_rt.link_p0_rd % FSX_LINK_P0_CAP], FSX_LINK_BYTES);
            g_tx_rt.link_p0_rd++;
            found = 1;
        } else if (g_tx_rt.link_p1_rd != g_tx_rt.link_p1_wr) {
            mem_copy_b(pkt, g_tx_rt.link_p1[g_tx_rt.link_p1_rd % FSX_LINK_P1_CAP], FSX_LINK_BYTES);
            g_tx_rt.link_p1_rd++;
            found = 1;
        } else if (g_tx_rt.link_p2_rd != g_tx_rt.link_p2_wr) {
            mem_copy_b(pkt, g_tx_rt.link_p2[g_tx_rt.link_p2_rd % FSX_LINK_P2_CAP], FSX_LINK_BYTES);
            g_tx_rt.link_p2_rd++;
            found = 1;
        }
        const int send = found && tx_link_packet_allowed(pkt);
        irq_restore(cpsr);
        if (!found)
            break;
        if (send) {
            CALL(void (*)(const uint8_t *, uint32_t), STOCK_PROTO_SEND)(pkt, FSX_LINK_BYTES);
            if (pkt[0] == FSX_LINK_COMMAND && pkt[1] == FSX_OP_BRIDGE_CTL &&
                pkt[2] == FSX_LINK_MAGIC_B2 && pkt[3] == FSX_BRIDGE_CTL_HEARTBEAT)
                tx_bridge_hb_note_success(tx_time_now_ms());
        }
    }
    STORE(&g_tx_rt.link_pumping, 0u);
}

/* Called with interrupts disabled. Retain FIFO order of unrelated commands. */
static void drop_cancelled_link_packets(int cw_abort, const uint8_t pkt[FSX_LINK_BYTES])
{
    uint32_t drop_mask = cw_abort ? g_tx_rt.cat_cw_seq_mask : 0u;
    uint32_t wr = g_tx_rt.link_p1_rd;
    for (uint32_t rd = wr; rd != g_tx_rt.link_p1_wr; ++rd) {
        const uint8_t *queued = g_tx_rt.link_p1[rd % FSX_LINK_P1_CAP];
        const uint8_t op = queued[1];
        int drop = 0;
        if (cw_abort) {
            if ((op == FSX_OP_CW_CTRL &&
                 (queued[3] == FSX_CW_SUB_TEXT_CHUNK || queued[3] == FSX_CW_SUB_TEXT_FLUSH)) ||
                (op == FSX_OP_CW_KEY && queued[5] == '1')) {
                drop = 1;
            } else if (op == FSX_OP_CAT_REQ) {
                const uint8_t fl = queued[3];
                const uint8_t seq = (uint8_t)(fl & FSX_CAT_SEQ_MASK);
                if (fl & FSX_CAT_FLAG_FIRST) {
                    if (cat_is_cw_tx_cmd(queued[4], queued[5], queued[6], queued[7]))
                        drop_mask |= (1u << seq);
                    else
                        drop_mask &= ~(1u << seq);
                }
                if ((drop_mask & (1u << seq)) != 0u)
                    drop = 1;
            }
        } else if ((op == FSX_OP_TX_START || op == FSX_OP_TX_RENEW) && queued[4] == pkt[4]) {
            drop = 1;
        }
        if (drop)
            continue;
        if (rd != wr)
            mem_copy_b(g_tx_rt.link_p1[wr % FSX_LINK_P1_CAP], queued, FSX_LINK_BYTES);
        ++wr;
    }
    g_tx_rt.link_p1_wr = wr;
    if (cw_abort)
        g_tx_rt.cat_cw_seq_mask = 0u;
}

static void send_link_pkt_raw(const uint8_t pkt[FSX_LINK_BYTES])
{
    tx_init_once();
    const uint8_t op = pkt[1];
    const uint8_t arg3 = pkt[3];
    const int cw_abort = (op == FSX_OP_CW_CTRL && arg3 == FSX_CW_SUB_ABORT) ||
                         (op == FSX_OP_CAT_REQ && (arg3 & FSX_CAT_SEQ_MASK) == FSX_CAT_SEQ_ABORT);
    const int tx_stop = (op == FSX_OP_TX_STOP);
    const int is_p0 = cw_abort || tx_stop || (op == FSX_OP_MODE_CTRL && arg3 == 0u) ||
                      (op == FSX_OP_BRIDGE_CTL && arg3 == FSX_BRIDGE_CTL_OFF);
    const int is_p2 = (op == FSX_OP_BEEP) || (op == FSX_OP_MODE_CTRL && arg3 == 2u) ||
                      (op == FSX_OP_BRIDGE_CTL && arg3 == FSX_BRIDGE_CTL_HEARTBEAT);

    if (!is_p0)
        fsx_link_pump();
    uint32_t cpsr = irq_save();
    if (cw_abort || tx_stop)
        drop_cancelled_link_packets(cw_abort, pkt);
    if (is_p0) {
        if (g_tx_rt.link_p0_wr - g_tx_rt.link_p0_rd >= FSX_LINK_P0_CAP)
            g_tx_rt.link_p0_rd++;
        mem_copy_b(g_tx_rt.link_p0[g_tx_rt.link_p0_wr % FSX_LINK_P0_CAP], pkt, FSX_LINK_BYTES);
        g_tx_rt.link_p0_wr++;
    } else if (is_p2) {
        int updated = 0;
        for (uint32_t idx = g_tx_rt.link_p2_rd; idx != g_tx_rt.link_p2_wr; ++idx) {
            uint8_t *q = g_tx_rt.link_p2[idx % FSX_LINK_P2_CAP];
            if (q[1] == op) {
                if (op == FSX_OP_BEEP && arg3 == 3u)
                    q[3] = 3u;
                updated = 1;
                break;
            }
        }
        if (!updated) {
            if (g_tx_rt.link_p2_wr - g_tx_rt.link_p2_rd >= FSX_LINK_P2_CAP)
                g_tx_rt.link_p2_rd++;
            mem_copy_b(g_tx_rt.link_p2[g_tx_rt.link_p2_wr % FSX_LINK_P2_CAP], pkt, FSX_LINK_BYTES);
            g_tx_rt.link_p2_wr++;
        }
    } else if (tx_link_packet_allowed(pkt)) {
        if (g_tx_rt.link_p1_wr - g_tx_rt.link_p1_rd >= FSX_LINK_P1_CAP)
            g_tx_rt.link_p1_rd++;
        mem_copy_b(g_tx_rt.link_p1[g_tx_rt.link_p1_wr % FSX_LINK_P1_CAP], pkt, FSX_LINK_BYTES);
        g_tx_rt.link_p1_wr++;
    }
    irq_restore(cpsr);
    fsx_link_pump();
}

static void send_link_pkt(uint8_t op, uint8_t b3, uint32_t w4_7, uint8_t b8)
{
    uint8_t pkt[FSX_LINK_BYTES];
    pkt[0] = FSX_LINK_COMMAND;
    pkt[1] = op;
    pkt[2] = FSX_LINK_MAGIC_B2;
    pkt[3] = b3;
    pkt[4] = (uint8_t)(w4_7 & 0xFFu);
    pkt[5] = (uint8_t)((w4_7 >> 8) & 0xFFu);
    pkt[6] = (uint8_t)((w4_7 >> 16) & 0xFFu);
    pkt[7] = (uint8_t)((w4_7 >> 24) & 0xFFu);
    pkt[8] = b8;
    send_link_pkt_raw(pkt);
}

static __attribute__((noinline)) void send_link_cat6(uint8_t op, const char *p6)
{
    uint8_t pkt[FSX_LINK_BYTES];
    pkt[0] = FSX_LINK_COMMAND;
    pkt[1] = op;
    pkt[2] = FSX_LINK_MAGIC_B2;
    for (int i = 0; i < 6; ++i)
        pkt[3 + i] = p6[i] ? (uint8_t)p6[i] : 0u;
    send_link_pkt_raw(pkt);
}

/* ---- Direct Audio DMA Ring & TX Lease PA Fuse -------------------------- */

static const uint8_t uart_tx_reset_sig[12] FSX_RODATA = {0x70u,0x40u,0x2Du,0xE9u,0x00u,0x10u,0xA0u,0xE3u,0xBCu,0x47u,0x1Fu,0xE5u};
static const uint8_t scope_cb_sig[12]      FSX_RODATA = {0x00u,0x10u,0xA0u,0xE1u,0xC0u,0x01u,0x9Fu,0xE5u,0xE2u,0x7Du,0x01u,0xEAu};
static const uint8_t uart_tx_commit_sig[12]FSX_RODATA = {0x70u,0x40u,0x2Du,0xE9u,0x00u,0x50u,0xA0u,0xE1u,0x54u,0x40u,0x9Fu,0xE5u};
static const uint8_t sta_alm_sig[12]       FSX_RODATA = {0x70u,0x40u,0x2Du,0xE9u,0x00u,0x50u,0xB0u,0xE1u,0x03u,0x00u,0x00u,0x0Au};

static int uart_tx_reset_if_valid(void)
    __attribute__((naked));
static int uart_tx_reset_if_valid(void)
{
    /* Keep the signature result in r0 on mismatch; the leaf reset call is
       deliberately followed by an explicit success value for the caller. */
    __asm__ volatile(
        "push {r4, lr}\n"
        "ldr r4, =0x60415470\n"
        "ldr r1, =uart_tx_reset_sig\n"
        "mov r0, r4\n"
        "bl fsx_rom_sig_equal\n"
        "cbz r0, 1f\n"
        "blx r4\n"
        "movs r0, #1\n"
        "1: pop {r4, pc}\n"
    );
}

uint32_t fsx_tx_link_ready(void)
{
    if (!fsx_rom_sig_equal(0x604C1A1Cu, uart_tx_commit_sig) ||
        !fsx_rom_sig_equal(0x6047A748u, sta_alm_sig))
        return 0u;
    return (g_tx_rt.magic == FSX_TX_MAGIC &&
            g_tx_rt.link_active_mode != 0u &&
            (LOAD(&g_tx_rt.mode_report) & FSX_LINK_MODE_MASK) == FSX_LINK_MODE_FXP) ? 1u : 0u;
}

static int stock_audio_busy(void)
{
    return REG8(0x607C0091u) || REG8(0x607C0092u) ||
           REG8(0x607C07C2u) || REG8(0x607C07C3u) || REG8(0x607C07C4u);
}

static void tx_dma_reset(void)
{
    STORE(&g_tx_rt.tx_dma_state, 0u);
    STORE(&g_tx_rt.s.tx_rd, 0u);
    STORE(&g_tx_rt.s.tx_wr, 0u);
    STORE(&g_tx_rt.tx_borrowed, NULL);
    g_tx_rt.s.tx_accum_cnt = 0u;
    STORE(&g_tx_rt.s.tx_closing, 0u);
    g_tx_rt.s.resamp_phase_fp = 0u;
    g_tx_rt.s.tx_prev_samp = 0;
}

static FSX_COLD int32_t audio_rx_ring_enable(uint32_t enabled)
{
    tx_init_once();
    if (enabled != 0u) {
        if (!fsx_is_ad_safe())
            return FSX_V3_E_BUSY;
        uint32_t cpsr = irq_save();
        STORE(&g_tx_rt.s.rx_rd, LOAD(&g_tx_rt.s.rx_wr));
        g_tx_rt.s.rx_slot_off = 0u;
        g_tx_rt.s.rx_resamp_fp = 0u;
        STORE(&fsx_rx_ring_enabled, 1u);
        irq_restore(cpsr);
    } else {
        uint32_t cpsr = irq_save();
        STORE(&fsx_rx_ring_enabled, 0u);
        STORE(&g_tx_rt.s.rx_rd, LOAD(&g_tx_rt.s.rx_wr));
        g_tx_rt.s.rx_slot_off = 0u;
        g_tx_rt.s.rx_resamp_fp = 0u;
        irq_restore(cpsr);
    }
    return FSX_V3_OK;
}

static FSX_COLD int32_t audio_tx_available(void)
{
    tx_init_once();
    if (!fsx_is_ad_safe() || !fsx_host_sd_is_mounted() ||
        g_tx_rt.s.swr_open || g_tx_rt.s.swr_owned || stock_audio_busy())
        return 0;
    if (!fsx_tx_link_ready())
        return 0;
    uint8_t st = LOAD(&g_tx_rt.s.tx_lease_state);
    if (st != FSX_V3_TX_IDLE || LOAD(&g_tx_rt.tx_borrowed) != NULL)
        return 0;
    return (g_tx_rt.rf_status == 0u || LOAD(&g_tx_rt.s.tx_phase) == FSX_LINK_IDLE) ? 1 : 0;
}

static FSX_COLD void send_tx_start_pkt(void)
{
    uint32_t sec = (g_tx_rt.tx_lease_ms + 999u) / 1000u;
    if (sec == 0u) sec = 15u;
    if (sec > FSX_LINK_MAX_LEASE_S) sec = FSX_LINK_MAX_LEASE_S;
    const uint32_t now = tx_time_now_ms();
    g_tx_rt.tx_key_req_ms = now;
    g_tx_rt.tx_lease_until_ms = now + sec * 1000u;
    g_tx_rt.tx_high_swr_ms = 0u;
    uint8_t expected = FSX_V3_TX_ARMED;
    if (!__atomic_compare_exchange_n(&g_tx_rt.s.tx_lease_state, &expected, FSX_V3_TX_REQUESTING,
                                     0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE))
        return;
    const uint8_t rev_mode = (uint8_t)(LOAD(&g_tx_rt.mode_report) & ~FSX_LINK_SPA);
    send_link_pkt(FSX_OP_TX_START, rev_mode, g_tx_rt.s.link_token, (uint8_t)sec);
}

static FSX_COLD int32_t audio_tx_start(const fsx_v3_tx_params_t *params, uint32_t *out_token)
{
    if (!audio_tx_available())
        return FSX_V3_E_BUSY;
    tx_dma_reset();
    g_tx_rt.s.swr_x100 = 100u;
    STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_NONE);
    STORE(&g_tx_rt.tx_dma_state, 1u);
    g_tx_rt.s.link_token = (uint8_t)(((g_tx_rt.rf_status ? g_tx_rt.tx_status_token : g_tx_rt.s.link_token) + 1u)
                                     & FSX_LINK_TOKEN_MASK);
    g_tx_rt.tx_started_by_us = 1u;
    STORE(&g_tx_rt.s.tx_closing, 0u);
    g_tx_rt.tx_hang_ms = params ? params->hang_ms : 0u;
    uint32_t lease_ms = (params && params->max_lease_ms) ? params->max_lease_ms : 30000u;
    if (lease_ms > 30000u)
        lease_ms = 30000u;
    g_tx_rt.tx_lease_ms = lease_ms;
    g_tx_rt.tx_swr_limit = (params && params->max_swr_x100) ? params->max_swr_x100 : 300u;
    g_tx_rt.tx_ptt_lead_ms = (params && params->ptt_lead_ms) ? params->ptt_lead_ms : 40u;
    uint64_t target_utc = params ? params->target_utc_us : 0ull;
    g_tx_rt.tx_target_utc_w = u64_pack(target_utc);
    STORE(&g_tx_rt.s.tx_lease_state, FSX_V3_TX_ARMED);
    if (out_token)
        *out_token = g_tx_rt.s.link_token;

    if (target_utc > 0ull) {
        fsx_v3_time_sync_t ts;
        utc_get_sync(&ts);
        uint64_t lead_us = (uint64_t)g_tx_rt.tx_ptt_lead_ms * 1000ull;
        if (target_utc > ts.utc_us + lead_us)
            return FSX_V3_OK;
    }
    send_tx_start_pkt();
    return FSX_V3_OK;
}

static FSX_COLD int submit_tx_frame(const int16_t *pcm, uint32_t samples)
{
    if (!fsx_is_ad_safe())
        return 0;
    const uint32_t wr = LOAD(&g_tx_rt.s.tx_wr);
    if (!(LOAD(&g_tx_rt.tx_dma_state) & 1u) || wr - LOAD(&g_tx_rt.s.tx_rd) >= FSX_TX_RING_SLOTS)
        return 0;
    fsx_tx_frame_t *f = &AD->tx_frames[wr % FSX_TX_RING_SLOTS];
    f->words[0] = (uint16_t)samples;
    f->words[1] = 0x1234u;
    for (uint32_t i = 0u; i < samples; ++i)
        f->words[2u + i] = (uint16_t)pcm[i];
    for (uint32_t i = 2u + samples; i < FSX_TX_FRAME_BYTES / sizeof(uint16_t); ++i)
        f->words[i] = 0u;
    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(f, (uint32_t)sizeof(*f));
    STORE(&g_tx_rt.s.tx_wr, wr + 1u);
    return 1;
}

static FSX_COLD uint32_t push_tx_pcm_16k(const int16_t *pcm_16k, uint32_t samples)
{
    if (!fsx_is_ad_safe())
        return 0u;
    uint32_t consumed = 0u;
    while (consumed < samples) {
        const uint32_t space = FSX_TX_SAMPLES - g_tx_rt.s.tx_accum_cnt;
        const uint32_t take = (samples - consumed) < space ? (samples - consumed) : space;
        for (uint32_t i = 0u; i < take; ++i)
            AD->tx_accum[g_tx_rt.s.tx_accum_cnt++] = pcm_16k[consumed + i];
        consumed += take;
        if (g_tx_rt.s.tx_accum_cnt == FSX_TX_SAMPLES) {
            if (!submit_tx_frame(AD->tx_accum, FSX_TX_SAMPLES))
                break;
            g_tx_rt.s.tx_accum_cnt = 0u;
        }
    }
    return consumed;
}

static void begin_tx_stop_drain(void)
{
    const uint32_t now = tx_time_now_ms();
    uint32_t cpsr = irq_save();
    const uint8_t lease = LOAD(&g_tx_rt.s.tx_lease_state);
    const int stopping = (lease >= FSX_V3_TX_ARMED && lease <= FSX_V3_TX_HANG);
    if (stopping) {
        __atomic_fetch_and(&g_tx_rt.tx_dma_state, ~1u, __ATOMIC_ACQ_REL);
        g_tx_rt.tx_stop_start_ms = now;
        g_tx_rt.tx_stop_retry_ms = now;
        STORE(&g_tx_rt.s.tx_lease_state, FSX_V3_TX_DRAINING);
    }
    irq_restore(cpsr);
    if (stopping)
        send_link_pkt(FSX_OP_TX_STOP, 0u, g_tx_rt.s.link_token, 0u);
}

static FSX_COLD int32_t audio_tx_end(void)
{
    const uint8_t st = LOAD(&g_tx_rt.s.tx_lease_state);
    if (st == FSX_V3_TX_ARMED || st == FSX_V3_TX_REQUESTING || LOAD(&g_tx_rt.s.tx_fault))
        begin_tx_stop_drain();
    else if (st == FSX_V3_TX_KEYED)
        STORE(&g_tx_rt.s.tx_closing, 1u);
    return FSX_V3_OK;
}

static __attribute__((noinline)) void audio_tx_abort(void)
{
    begin_tx_stop_drain();
}

static FSX_COLD int32_t audio_tx_state(void)
{
    return LOAD(&g_tx_rt.s.tx_fault) ? FSX_V3_TX_FAULT : (int32_t)LOAD(&g_tx_rt.s.tx_lease_state);
}

static FSX_COLD int32_t audio_tx_fault_reason(void)
{
    return (int32_t)LOAD(&g_tx_rt.s.tx_fault);
}

static FSX_COLD int32_t audio_tx_clear_fault(void)
{
    if (LOAD(&g_tx_rt.s.tx_lease_state) != FSX_V3_TX_IDLE)
        return FSX_V3_E_BUSY;
    STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_NONE);
    return FSX_V3_OK;
}

static FSX_NOINL void fsx_tx_service(void)
{
    const uint8_t lease = LOAD(&g_tx_rt.s.tx_lease_state);
    if (lease == FSX_V3_TX_IDLE)
        return;

    const uint32_t now = tx_time_now_ms();
    if (lease <= FSX_V3_TX_HANG && LOAD(&g_tx_rt.s.tx_fault)) {
        begin_tx_stop_drain();
        return;
    }
    if (lease == FSX_V3_TX_ARMED) {
        fsx_v3_time_sync_t ts;
        utc_get_sync(&ts);
        uint64_t lead_us = (uint64_t)g_tx_rt.tx_ptt_lead_ms * 1000ull;
        if (ts.utc_us + lead_us >= u64_unpack(g_tx_rt.tx_target_utc_w))
            send_tx_start_pkt();
        return;
    }

    if (lease == FSX_V3_TX_REQUESTING) {
        if (g_tx_rt.rf_status != 0u && (int32_t)(now - g_tx_rt.tx_status_ms) >= (int32_t)FSX_HB_LOSS_MS) {
            STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_HEARTBEAT_TIMEOUT);
            begin_tx_stop_drain();
        } else if ((g_tx_rt.rf_status != 0u && g_tx_rt.s.tx_phase == FSX_LINK_KEYED &&
                    g_tx_rt.tx_status_token == g_tx_rt.s.link_token) ||
                   (g_tx_rt.rf_status == 0u && (int32_t)(now - g_tx_rt.tx_key_req_ms) >= 120)) {
            uint8_t expected = FSX_V3_TX_REQUESTING;
            (void)__atomic_compare_exchange_n(&g_tx_rt.s.tx_lease_state, &expected, FSX_V3_TX_KEYED,
                                              0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
        } else if ((int32_t)(now - g_tx_rt.tx_key_req_ms) >= 600) {
            STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_DMA_OR_KEY_TMOUT);
            begin_tx_stop_drain();
        }
        return;
    }

    if (lease == FSX_V3_TX_KEYED || lease == FSX_V3_TX_HANG) {
        if (g_tx_rt.rf_status != 0u && (int32_t)(now - g_tx_rt.tx_status_ms) >= (int32_t)FSX_HB_LOSS_MS) {
            STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_HEARTBEAT_TIMEOUT);
            begin_tx_stop_drain();
            return;
        }
        if (g_tx_rt.rf_status != 0u &&
            (g_tx_rt.s.tx_phase != FSX_LINK_KEYED || g_tx_rt.tx_status_token != g_tx_rt.s.link_token)) {
            STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_MAIN_LOST_LOCK);
            begin_tx_stop_drain();
            return;
        }
        if (g_tx_rt.s.swr_x100 > g_tx_rt.tx_swr_limit) {
            if (!g_tx_rt.tx_high_swr_ms)
                g_tx_rt.tx_high_swr_ms = now ? now : 1u;
            else if ((int32_t)(now - g_tx_rt.tx_high_swr_ms) >= 300) {
                STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_HIGH_SWR);
                begin_tx_stop_drain();
                return;
            }
        } else {
            g_tx_rt.tx_high_swr_ms = 0u;
        }

        if (lease == FSX_V3_TX_HANG && (int32_t)(now - g_tx_rt.tx_hang_until_ms) >= 0) {
            begin_tx_stop_drain();
            return;
        }

        if (lease == FSX_V3_TX_KEYED && LOAD(&g_tx_rt.s.tx_closing)) {
            if (LOAD(&g_tx_rt.tx_borrowed) != NULL && !(REG32(STOCK_DMA3_STATUS) & STOCK_DMA3_BUSY))
                fsx_radio_dma_done();
            if (g_tx_rt.s.tx_accum_cnt > 0u && fsx_is_ad_safe()) {
                while (g_tx_rt.s.tx_accum_cnt < FSX_TX_SAMPLES)
                    AD->tx_accum[g_tx_rt.s.tx_accum_cnt++] = 0;
                if (submit_tx_frame(AD->tx_accum, FSX_TX_SAMPLES))
                    g_tx_rt.s.tx_accum_cnt = 0u;
            }
            if (g_tx_rt.s.tx_accum_cnt == 0u &&
                !(LOAD(&g_tx_rt.tx_dma_state) & 2u) &&
                LOAD(&g_tx_rt.s.tx_rd) == LOAD(&g_tx_rt.s.tx_wr)) {
                if (!g_tx_rt.tx_hang_ms) {
                    begin_tx_stop_drain();
                    return;
                }
                g_tx_rt.tx_hang_until_ms = now + g_tx_rt.tx_hang_ms;
                uint8_t expected = FSX_V3_TX_KEYED;
                (void)__atomic_compare_exchange_n(&g_tx_rt.s.tx_lease_state, &expected, FSX_V3_TX_HANG,
                                                  0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
            }
        }

        uint32_t sec = (g_tx_rt.tx_lease_ms + 999u) / 1000u;
        if (sec == 0u) sec = 15u;
        if (sec > FSX_LINK_MAX_LEASE_S) sec = FSX_LINK_MAX_LEASE_S;
        int32_t rem = (int32_t)(g_tx_rt.tx_lease_until_ms - now);
        int32_t thresh = (int32_t)((sec * 1000u) / 2u);
        if (rem <= thresh) {
            g_tx_rt.tx_lease_until_ms = now + sec * 1000u;
            send_link_pkt(FSX_OP_TX_RENEW, 0u, g_tx_rt.s.link_token, (uint8_t)sec);
        }
        return;
    }

    if (lease == FSX_V3_TX_DRAINING) {
        if (LOAD(&g_tx_rt.tx_borrowed) != NULL && !(REG32(STOCK_DMA3_STATUS) & STOCK_DMA3_BUSY))
            fsx_radio_dma_done();
        if (LOAD(&g_tx_rt.tx_borrowed) == NULL &&
            (g_tx_rt.rf_status == 0u || g_tx_rt.s.tx_phase == FSX_LINK_IDLE ||
             (int32_t)(now - g_tx_rt.tx_stop_start_ms) >= 1000)) {
            tx_dma_reset();
            g_tx_rt.tx_started_by_us = 0u;
            STORE(&g_tx_rt.s.tx_closing, 0u);
            g_tx_rt.tx_cooldown_until_ms = now + FSX_TX_COOLDOWN_MS;
            STORE(&g_tx_rt.s.tx_lease_state, FSX_V3_TX_COOLDOWN);
        } else if ((int32_t)(now - g_tx_rt.tx_stop_retry_ms) >= 200) {
            g_tx_rt.tx_stop_retry_ms = now;
            send_link_pkt(FSX_OP_TX_STOP, 0u, g_tx_rt.s.link_token, 0u);
        }
        return;
    }

    if (lease == FSX_V3_TX_COOLDOWN && (int32_t)(now - g_tx_rt.tx_cooldown_until_ms) >= 0) {
        /* Preserve s.tx_fault across IDLE transition until clear_fault()/start(). */
        STORE(&g_tx_rt.s.tx_lease_state, FSX_V3_TX_IDLE);
    }
}

/* ---- V3.0.1 Scope Control, Beep & Unified ASCII CAT RPC --------------- */

static FSX_COLD int32_t scope_rx_enable(uint32_t enabled)
{
    tx_init_once();
    if (enabled != 0u) {
        if (!fsx_rom_sig_equal(0x60461394u, scope_cb_sig)) {
            STORE(&fsx_scope_enabled, 0u);
            STORE(&g_tx_rt.s.scope_enabled, 0u);
            return FSX_V3_E_UNSUPPORTED;
        }
        if (!fsx_is_ad_safe())
            return FSX_V3_E_BUSY;
        uint32_t cpsr = irq_save();
        STORE(&g_tx_rt.s.scope_rd, LOAD(&g_tx_rt.s.scope_wr));
        STORE(&g_tx_rt.s.scope_enabled, 1u);
        STORE(&fsx_scope_enabled, 1u);
        irq_restore(cpsr);
    } else {
        uint32_t cpsr = irq_save();
        STORE(&fsx_scope_enabled, 0u);
        STORE(&g_tx_rt.s.scope_enabled, 0u);
        STORE(&g_tx_rt.s.scope_rd, LOAD(&g_tx_rt.s.scope_wr));
        irq_restore(cpsr);
    }
    return FSX_V3_OK;
}

static __attribute__((noinline)) int32_t beep_send(uint32_t type)
{
    tx_init_once();
    if (!fsx_tx_link_ready())
        return FSX_V3_E_UNSUPPORTED;
    if (type == 0u)
        type = FSX_V3_BEEP_CLICK;
    if (type > FSX_V3_BEEP_ERROR)
        return FSX_V3_E_INVALID;
    send_link_pkt(FSX_OP_BEEP, (uint8_t)type, 0u, 0u);
    return FSX_V3_OK;
}

static FSX_COLD int32_t cat_rpc(const char *cmd, char *resp, uint32_t resp_cap, uint32_t timeout_ms)
{
    tx_init_once();
    if (!fsx_tx_link_ready())
        return FSX_V3_E_UNSUPPORTED;

    uint32_t len = 0u;
    while (len <= FSX_CAT_MAX_REQ && cmd[len] != '\0')
        ++len;

    const int want_resp = (resp != NULL);
    const uint32_t wait_ms = timeout_ms ? timeout_ms : 250u;
    const uint32_t lock_deadline = tx_time_now_ms() + (want_resp ? wait_ms : 50u);
    while (__atomic_exchange_n(&g_tx_rt.cat_busy, 1u, __ATOMIC_ACQUIRE) != 0u) {
        if (g_tx_rt.ui_tid == 0u || REG8(STOCK_NORTI_CURR_TID) == g_tx_rt.ui_tid)
            fsx_tx_poll();
        else
            fsx_link_pump();
        if ((int32_t)(tx_time_now_ms() - lock_deadline) >= 0)
            return FSX_V3_E_BUSY;
        CALL(int32_t (*)(int32_t), STOCK_DLY_TSK)(1);
    }

    const uint8_t u0 = ascii_upper((uint8_t)cmd[0]);
    const uint8_t u1 = ascii_upper((uint8_t)cmd[1]);
    const int is_abort_cmd =
        (len == 5u && u0 == 'K' && u1 == 'Y' && cmd[2] == '0' && cmd[3] == '0' && cmd[4] == ';') ||
        (len == 4u && u0 == 'T' && u1 == 'X' && cmd[2] == '0' && cmd[3] == ';');

    uint8_t seq;
    if (is_abort_cmd) {
        seq = FSX_CAT_SEQ_ABORT;
    } else {
        seq = (uint8_t)((g_tx_rt.cat_next_seq % 30u) + 1u);
        g_tx_rt.cat_next_seq = seq;
    }

    const int is_cw = cat_is_cw_tx_cmd((uint8_t)cmd[0], (uint8_t)cmd[1],
                                       (uint8_t)cmd[2], (len > 3u) ? (uint8_t)cmd[3] : 0u);
    uint32_t cpsr = irq_save();
    if (is_cw)
        g_tx_rt.cat_cw_seq_mask |= (1u << seq);
    else
        g_tx_rt.cat_cw_seq_mask &= ~(1u << seq);
    if (want_resp) {
        g_tx_rt.cat_wait_seq = seq;
        g_tx_rt.cat_resp_len = 0u;
        g_tx_rt.cat_resp_err = 0u;
        STORE(&g_tx_rt.cat_resp_done, 0u);
        STORE(&g_tx_rt.cat_wait_active, 1u);
    }
    irq_restore(cpsr);

    for (uint32_t off = 0u; off < len; off += FSX_CAT_CHUNK_BYTES) {
        uint8_t pkt[FSX_LINK_BYTES];
        uint8_t flags = seq;
        if (off == 0u)
            flags |= FSX_CAT_FLAG_FIRST;
        if (off + FSX_CAT_CHUNK_BYTES >= len) {
            flags |= FSX_CAT_FLAG_EXEC;
            if (want_resp)
                flags |= FSX_CAT_FLAG_WANT_RESP;
        }
        pkt[0] = FSX_LINK_COMMAND;
        pkt[1] = FSX_OP_CAT_REQ;
        pkt[2] = FSX_LINK_MAGIC_B2;
        pkt[3] = flags;
        for (uint32_t i = 0u; i < FSX_CAT_CHUNK_BYTES; ++i)
            pkt[4u + i] = (off + i < len) ? (uint8_t)cmd[off + i] : 0u;
        if (is_abort_cmd && off == 0u) {
            pkt[4] = u0;
            pkt[5] = u1;
        }
        send_link_pkt_raw(pkt);
    }

    if (!want_resp) {
        STORE(&g_tx_rt.cat_busy, 0u);
        return FSX_V3_OK;
    }

    const uint32_t deadline = tx_time_now_ms() + wait_ms;
    while (!LOAD(&g_tx_rt.cat_resp_done)) {
        if (g_tx_rt.ui_tid == 0u || REG8(STOCK_NORTI_CURR_TID) == g_tx_rt.ui_tid)
            fsx_tx_poll();
        else
            fsx_link_pump();
        if (LOAD(&g_tx_rt.cat_resp_done))
            break;
        if ((int32_t)(tx_time_now_ms() - deadline) >= 0)
            break;
        CALL(int32_t (*)(int32_t), STOCK_DLY_TSK)(1);
    }

    char local_resp[FSX_CAT_MAX_RESP + 1u];
    cpsr = irq_save();
    const uint8_t done = g_tx_rt.cat_resp_done;
    const uint8_t err = g_tx_rt.cat_resp_err;
    uint8_t rlen = g_tx_rt.cat_resp_len;
    if (rlen > FSX_CAT_MAX_RESP)
        rlen = FSX_CAT_MAX_RESP;
    if (done && !err && rlen > 0u)
        mem_copy_b(local_resp, g_tx_rt.cat_resp_buf, rlen);
    STORE(&g_tx_rt.cat_wait_active, 0u);
    irq_restore(cpsr);
    STORE(&g_tx_rt.cat_busy, 0u);

    if (!done) {
        resp[0] = '\0';
        return FSX_V3_E_TIMEOUT;
    }
    if (err) {
        resp[0] = '\0';
        return FSX_V3_E_IO;
    }
    const uint32_t copy_n = (rlen < resp_cap - 1u) ? (uint32_t)rlen : (resp_cap - 1u);
    if (copy_n > 0u)
        mem_copy_b(resp, local_resp, copy_n);
    resp[copy_n] = '\0';
    return (int32_t)copy_n;
}

/* ---- Resident Lifecycle, Poll & Hook Handlers ------------------------- */

void fsx_tx_force_stop_all(void)
{
    if (g_tx_rt.magic != FSX_TX_MAGIC)
        return;
    STORE(&fsx_rx_ring_enabled, 0u);
    STORE(&fsx_scope_enabled, 0u);
    STORE(&g_tx_rt.s.scope_enabled, 0u);
    STORE(&g_tx_rt.cat_wait_active, 0u);
    STORE(&g_tx_rt.cat_resp_done, 0u);
    g_tx_rt.cat_cw_seq_mask = 0u;
    begin_tx_stop_drain();
    if (g_tx_rt.s.cw_tx_queued != 0u) {
        g_tx_rt.s.cw_tx_queued = 0u;
        send_link_pkt(FSX_OP_CW_CTRL, FSX_CW_SUB_ABORT, 0u, 0u);
    }
    if (g_tx_rt.s.swr_owned != 0u) {
        g_tx_rt.s.swr_owned = 0u;
        g_tx_rt.s.swr_closing = 1u;
        g_tx_rt.s.swr_closing_until_ms = tx_time_now_ms() + 1000u;
        send_link_pkt(FSX_OP_SWR_CTRL, 3u, 0u, 0u);
        send_link_pkt(FSX_OP_SWR_CTRL, 0u, 0u, 0u);
    }
    fsx_link_pump();
}

/* BACK may close an app dialog while receiving; stop only TX/CW/SWR and preserve RX ring. */
void fsx_tx_stop_for_back(void)
{
    if (g_tx_rt.magic != FSX_TX_MAGIC)
        return;
    const uint8_t lease = LOAD(&g_tx_rt.s.tx_lease_state);
    if (lease == FSX_V3_TX_REQUESTING || lease == FSX_V3_TX_KEYED ||
        lease == FSX_V3_TX_HANG)
        begin_tx_stop_drain();
    if (g_tx_rt.s.cw_tx_queued != 0u) {
        g_tx_rt.s.cw_tx_queued = 0u;
        send_link_pkt(FSX_OP_CW_CTRL, FSX_CW_SUB_ABORT, 0u, 0u);
    }
    if (g_tx_rt.s.swr_open != 0u || g_tx_rt.s.swr_owned != 0u) {
        g_tx_rt.s.swr_open = 0u;
        g_tx_rt.s.swr_owned = 0u;
        g_tx_rt.s.swr_closing = 1u;
        g_tx_rt.s.swr_closing_until_ms = tx_time_now_ms() + 1000u;
        send_link_pkt(FSX_OP_SWR_CTRL, 3u, 0u, 0u);
        send_link_pkt(FSX_OP_SWR_CTRL, 0u, 0u, 0u);
    }
    fsx_link_pump();
}

void FSX_COLD fsx_tx_enter_mode(void)
{
    tx_init_once();
    tx_dma_reset();
    uint32_t cpsr = irq_save();
    g_tx_rt.link_p0_wr = 0u;
    g_tx_rt.link_p0_rd = 0u;
    g_tx_rt.link_p1_wr = 0u;
    g_tx_rt.link_p1_rd = 0u;
    g_tx_rt.link_p2_wr = 0u;
    g_tx_rt.link_p2_rd = 0u;
    g_tx_rt.s.rx_slot_off = 0u;
    g_tx_rt.s.rx_resamp_fp = 0u;
    STORE(&g_tx_rt.rf_status, 0u);
    g_tx_rt.tx_status_ms = 0u;
    irq_restore(cpsr);
    STORE(&fsx_rx_ring_enabled, 0u);
    STORE(&fsx_scope_enabled, 0u);
    STORE(&g_tx_rt.s.scope_enabled, 0u);
    STORE(&g_tx_rt.s.po_meter_valid, 0u);
    STORE(&g_tx_rt.s.po_meter_raw, 0u);
    STORE(&g_tx_rt.s.cat_rpc_ready, 0u);
    STORE(&g_tx_rt.cat_wait_active, 0u);
    STORE(&g_tx_rt.cat_resp_done, 0u);
    STORE(&g_tx_rt.cat_busy, 0u);
    g_tx_rt.cat_cw_seq_mask = 0u;
    g_tx_rt.po_meter_native = 0u;
    STORE(&g_tx_rt.s.tx_lease_state, FSX_V3_TX_IDLE);
    STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_NONE);
    g_tx_rt.tx_started_by_us = 0u;
    g_tx_rt.s.cw_tx_queued = 0u;
    g_tx_rt.s.swr_owned = 0u;
    g_tx_rt.s.my_call[0] = '\0';
    g_tx_rt.telemetry_valid_mask = 0u;
    g_tx_rt.ui_tid = REG8(STOCK_NORTI_CURR_TID);
    g_tx_rt.uart_busy_tracking = 0u;
    STORE(&g_tx_rt.dimmer_wake_needed, 0u);
    g_tx_rt.last_dimmer_wake_ms = 0u;
    g_tx_rt.link_active_mode = 1u;
    /* The first set goes out together one full period after entry; later ones are spread. */
    const uint32_t enter_ms = tx_time_now_ms();
    g_tx_rt.last_hb_ms = enter_ms + FSX_HB_PERIOD_MS - TX_HB_SLOT_MS;
    g_tx_rt.hb_phase = TX_HB_FIRST;
    mem_zero_b(&g_bridge_diag, (uint32_t)sizeof(g_bridge_diag));
    g_bridge_diag.last_log_ms = enter_ms;
    g_tx_rt.bridge_active = (uint8_t)((g_tx_rt.bridge_active & 0x0Eu) | 1u);
    tx_bridge_set_error(0u);
    if (fsx_is_ad_safe()) {
        volatile uint32_t *bw = &AD->bridge.rx_wr;
        for (uint32_t i = 0u; i < 4u; ++i)
            STORE(&bw[i], 0u);
    }
    sync_rtc_anchor(1);
    send_link_pkt(FSX_OP_MODE_CTRL, 1u, 0u, 0u);
    send_link_pkt(FSX_OP_BRIDGE_CTL, FSX_BRIDGE_CTL_ON, 2u, 0u);
    (void)fsx_tx_set_desktop_idle(1u, 0u);
    fsx_bridge_log_event("INFO", "I_BRIDGE_ON", "v=3110 credit=2");
}

void fsx_tx_leave_mode(void)
{
    if (g_tx_rt.magic != FSX_TX_MAGIC || !g_tx_rt.link_active_mode)
        return;
    /* Never leave a permanently wedged stock UART TX state behind when returning to stock UI. */
    if (REG8(0x607C02BDu) != 0u && REG8(0x607C02BFu) >= 3u && REG8(0x607C02C4u) == 0u)
        (void)uart_tx_reset_if_valid();
    fsx_tx_force_stop_all();
    tx_bridge_diag_flush_internal(1u);
    (void)fsx_tx_set_desktop_idle(0u, 0u);
    g_tx_rt.link_active_mode = 0u;
    g_tx_rt.bridge_active &= 0x0Eu;
    STORE(&g_tx_rt.mode_report, 0u);
    STORE(&g_tx_rt.s.cat_rpc_ready, 0u);
    send_link_pkt(FSX_OP_BRIDGE_CTL, FSX_BRIDGE_CTL_OFF, 0u, 0u);
    send_link_pkt(FSX_OP_MODE_CTRL, 0u, 0u, 0u);
    fsx_bridge_log_event("INFO", "I_BRIDGE_OFF", "desktop exit");
    /* Bounded drain of all pending P0/P1 cleanup frames (TX_STOP, CW_ABORT, SWR, MODE_CTRL(0)). */
    const uint32_t deadline = tx_time_now_ms() + 500u;
    for (;;) {
        if (REG8(0x607C02BDu) != 0u && REG8(0x607C02BFu) >= 3u && REG8(0x607C02C4u) == 0u) {
            if (uart_tx_reset_if_valid() == 0)
                break;
        }
        fsx_link_pump();
        uint32_t cpsr = irq_save();
        const int drained = (g_tx_rt.link_p0_rd == g_tx_rt.link_p0_wr &&
                             g_tx_rt.link_p1_rd == g_tx_rt.link_p1_wr);
        irq_restore(cpsr);
        if (drained)
            break;
        if ((int32_t)(tx_time_now_ms() - deadline) >= 0) {
            if (REG8(0x607C02BDu) != 0u && REG8(0x607C02C4u) == 0u) {
                if (uart_tx_reset_if_valid() != 0) {
                    fsx_link_pump();
                }
            }
            break;
        }
        CALL(int32_t (*)(int32_t), STOCK_DLY_TSK)(1);
    }
    uint32_t cpsr = irq_save();
    g_tx_rt.link_p0_rd = g_tx_rt.link_p0_wr;
    g_tx_rt.link_p1_rd = g_tx_rt.link_p1_wr;
    g_tx_rt.link_p2_rd = g_tx_rt.link_p2_wr;
    irq_restore(cpsr);
}

void fsx_tx_emergency_shutdown(void)
{
    fsx_tx_leave_mode();
}

/* Self-healing watchdog for stock DISPLAY UART TX state (0x607C02BD):
 * Stock retry task 0x604154CC stops retrying after 3 ACK timeouts (600 ms) without
 * clearing [0x607C02BD], which permanently blocks all E1 encoders (MAIN dial + AF VOL)
 * and E8 commands even after exiting to stock UI. If [0x607C02BD] stays stuck >= 1500 ms
 * while MAIN is still actively streaming status frames (< 1000 ms old) and not powering off,
 * invoke stock's own uart_tx_state_reset (0x60415470) to recover cleanly. */
static void fsx_uart_tx_health_check(uint32_t now)
{
    if (REG8(0x607C02BDu) == 0u || REG8(0x607C02BFu) < 3u) {
        g_tx_rt.uart_busy_tracking = 0u;
        return;
    }
    if (!g_tx_rt.uart_busy_tracking) {
        g_tx_rt.uart_busy_tracking = 1u;
        g_tx_rt.uart_busy_since_ms = now;
        return;
    }
    const uint32_t stuck_ms = now - g_tx_rt.uart_busy_since_ms;
    const uint32_t main_age_ms = (g_tx_rt.tx_status_ms != 0u) ? (now - g_tx_rt.tx_status_ms) : 99999u;
    if (stuck_ms >= 1500u && main_age_ms < 1000u && REG8(0x607C02C4u) == 0u) {
        uart_tx_reset_if_valid();
        g_tx_rt.uart_busy_tracking = 0u;
    }
}

void fsx_tx_poll(void)
{
    if (g_tx_rt.magic != FSX_TX_MAGIC || !g_tx_rt.link_active_mode)
        return;
    if (g_tx_rt.ui_tid != 0u && REG8(STOCK_NORTI_CURR_TID) != g_tx_rt.ui_tid)
        return;
    if (!fsx_host_sd_is_mounted()) {
        const uint8_t lease = LOAD(&g_tx_rt.s.tx_lease_state);
        if (lease != FSX_V3_TX_IDLE && lease <= FSX_V3_TX_HANG && !LOAD(&g_tx_rt.s.tx_fault))
            STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_DMA_OR_KEY_TMOUT);
        if (lease != FSX_V3_TX_IDLE || g_tx_rt.s.cw_tx_queued ||
            g_tx_rt.s.swr_owned || LOAD(&fsx_rx_ring_enabled) || LOAD(&fsx_scope_enabled))
            fsx_tx_force_stop_all();
    }
    sync_rtc_anchor(0);
    fsx_tx_service();
    const uint32_t now = tx_time_now_ms();
    fsx_uart_tx_health_check(now);
    /* Wake MAIN CPU immediately if its 10-minute Screen Saver / Dimmer (0x7B) triggers
     * while FSX is active, so MAIN never sleeps or ignores E1 encoder frames. */
    if ((LOAD(&g_tx_rt.dimmer_wake_needed) != 0u ||
         (REG8(STOCK_SNAPSHOT_ADDR) == 0x7Bu && REG8(STOCK_SNAPSHOT_ADDR + 1u) != 0u)) &&
        (uint32_t)(now - g_tx_rt.last_dimmer_wake_ms) >= 500u &&
        !uart_tx_busy() &&
        REG8(0x607C07CBu) == 0u && REG8(0x607C07C9u) == 0u &&
        REG8(0x607C07D1u) == 0u) {
        if (!__atomic_exchange_n(&g_tx_rt.link_pumping, 1u, __ATOMIC_ACQUIRE)) {
            uint8_t wake[4] = { 0xE4u, 0u, 0u, 0u };
            CALL(void (*)(const uint8_t *, uint32_t), STOCK_PROTO_SEND)(wake, 4u);
            STORE(&g_tx_rt.link_pumping, 0u);
            if (REG8(0x607C07CBu) == 0u && REG8(0x607C07C9u) == 0u &&
                REG8(0x607C07D1u) == 0u) {
                STORE(&g_tx_rt.dimmer_wake_needed, 0u);
                g_tx_rt.last_dimmer_wake_ms = now;
                if (REG8(STOCK_SNAPSHOT_ADDR) == 0x7Bu)
                    REG8(STOCK_SNAPSHOT_ADDR + 1u) = 0u;
                if (REG8(STOCK_RADIO_INIT_BUF) == 0x7Bu)
                    REG8(STOCK_RADIO_INIT_BUF + 1u) = 0u;
                REG8(0x607C07BBu) = 0u;
                REG8(0x607C01DBu) = 0u;
                REG8(0x607C07BCu) = 1u;
            }
        }
    }
    if (g_tx_rt.s.swr_closing && (int32_t)(now - g_tx_rt.s.swr_closing_until_ms) >= 0)
        g_tx_rt.s.swr_closing = 0u;
    /* MAIN's command ring holds two frames and silently drops the rest, so the three periodic
     * packets go out in separate 100 ms slots, each still once per FSX_HB_PERIOD_MS. A caller that
     * polls too rarely for that sends all of them at once, as before. */
    const uint32_t hb_elapsed = now - g_tx_rt.last_hb_ms;
    if ((int32_t)hb_elapsed >= (int32_t)TX_HB_SLOT_MS) {
        const uint32_t all = (g_tx_rt.hb_phase == TX_HB_FIRST ||
                              hb_elapsed >= 2u * TX_HB_SLOT_MS) ? 1u : 0u;
        const uint32_t phase = all ? 0u : g_tx_rt.hb_phase;
        g_tx_rt.last_hb_ms = now;
        g_tx_rt.hb_phase = (uint8_t)((phase + 1u) % TX_HB_SLOTS);
        if (all || phase == 0u)
            send_link_pkt(FSX_OP_MODE_CTRL, 2u, 0u, 0u);
        if (all || phase == 1u)
            send_link_pkt(FSX_OP_MODE_CTRL, 3u, g_tx_rt.desktop_idle, 0u);
        if ((all || phase == 2u) && (g_tx_rt.bridge_active & 1u) != 0u) {
            tx_bridge_hb_note_attempt();
            send_link_pkt(FSX_OP_BRIDGE_CTL, FSX_BRIDGE_CTL_HEARTBEAT, 0u, 0u);
        }
    }
    fsx_link_pump();
}

void fsx_rx_ring_tap(const volatile uint16_t *frame)
{
    if (!frame || !LOAD(&fsx_rx_ring_enabled) || !fsx_is_ad_safe())
        return;
    tx_init_once();
    uint32_t count = frame[0];
    if (!count || count > FSX_RX_MAX_SAMPLES)
        return;
    const uint32_t first_sample = g_tx_rt.s.rx_total_samples;
    STORE(&g_tx_rt.s.rx_total_samples, first_sample + count);

    const uint32_t wr = LOAD(&g_tx_rt.s.rx_wr);
    if (wr - LOAD(&g_tx_rt.s.rx_rd) < FSX_RX_RING_SLOTS) {
        fsx_rx_slot_t *s = &AD->rx_slots[wr % FSX_RX_RING_SLOTS];
        s->count = count;
        s->first_sample = first_sample;
        s->capture_us = tx_time_now_us();
        for (uint32_t i = 0u; i < count; ++i)
            s->pcm[i] = (int16_t)frame[2u + i];
        STORE(&g_tx_rt.s.rx_wr, wr + 1u);
    } else {
        g_tx_rt.s.rx_dropped_samples += count;
    }
}

/* Plane 0 RSPI2 RF Scope Capture ISR (hooked @ 0x6044500C): strictly soft-float */
void fsx_scope_capture(const volatile uint8_t *frame)
{
    if (!frame || !LOAD(&fsx_scope_enabled) || !fsx_is_ad_safe())
        return;
    tx_init_once();

    const uint32_t seq = g_tx_rt.s.scope_total_frames + 1u;
    STORE(&g_tx_rt.s.scope_total_frames, seq);

    const uint32_t wr = LOAD(&g_tx_rt.s.scope_wr);
    if (wr - LOAD(&g_tx_rt.s.scope_rd) < FSX_SCOPE_SLOTS) {
        fsx_scope_slot_t *s = &AD->scope_slots[wr % FSX_SCOPE_SLOTS];
        s->seq = seq;
        s->capture_us = tx_time_now_us();
        for (uint32_t i = 0u; i < FSX_V3_SCOPE_HDR_BYTES; ++i)
            s->hdr[i] = frame[i];
        for (uint32_t i = 0u; i < FSX_V3_SCOPE_BINS; ++i)
            s->bins[i] = (uint8_t)(255u - frame[FSX_SCOPE_RAW_HDR_BYTES + i]);
        s->reserved[0] = 0u;
        s->reserved[1] = 0u;
        s->reserved[2] = 0u;
        s->reserved[3] = 0u;
        STORE(&g_tx_rt.s.scope_wr, wr + 1u);
    } else {
        g_tx_rt.s.scope_dropped_frames++;
    }
}

uint32_t fsx_radio_dma_source(uintptr_t stock)
{
    if (g_tx_rt.magic != FSX_TX_MAGIC || !g_tx_rt.link_active_mode ||
        !g_tx_rt.tx_started_by_us || LOAD(&g_tx_rt.s.tx_fault) || !fsx_is_ad_safe())
        return (uint32_t)stock;
    uint8_t lst = LOAD(&g_tx_rt.s.tx_lease_state);
    if (lst != FSX_V3_TX_KEYED && lst != FSX_V3_TX_HANG)
        return (uint32_t)stock;
    if (stock != STOCK_SILENCE_ADDR || stock_audio_busy())
        return (uint32_t)stock;
    const uint32_t dma_stat = REG32(STOCK_DMA3_STATUS);
    if (dma_stat & STOCK_DMA3_ERROR) {
        STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_DMA_OR_KEY_TMOUT);
        return (uint32_t)stock;
    }
    if ((dma_stat & STOCK_DMA3_BUSY) || LOAD(&g_tx_rt.tx_borrowed) != NULL ||
        REG16(0x607C4012u) <= 0xFFu)
        return (uint32_t)stock;

    const uint32_t rd = LOAD(&g_tx_rt.s.tx_rd);
    uint32_t expected = 1u;
    if (rd == LOAD(&g_tx_rt.s.tx_wr)) {
        g_tx_rt.s.tx_underruns++;
        return (uint32_t)stock;
    }
    if (!__atomic_compare_exchange_n(&g_tx_rt.tx_dma_state, &expected, 3u, 0,
                                     __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE))
        return (uint32_t)stock;

    const fsx_tx_frame_t *f = &AD->tx_frames[rd % FSX_TX_RING_SLOTS];
    STORE(&g_tx_rt.tx_borrowed, f);
    return (uint32_t)(uintptr_t)f;
}

void fsx_radio_dma_done(void)
{
    if (g_tx_rt.magic != FSX_TX_MAGIC)
        return;
    uint32_t cpsr = irq_save();
    const fsx_tx_frame_t *borrowed = LOAD(&g_tx_rt.tx_borrowed);
    if (!borrowed) {
        irq_restore(cpsr);
        return;
    }
    const uint32_t dma_stat = REG32(STOCK_DMA3_STATUS);
    if (dma_stat & STOCK_DMA3_ERROR)
        STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_DMA_OR_KEY_TMOUT);
    if (dma_stat & STOCK_DMA3_BUSY) {
        irq_restore(cpsr);
        return;
    }
    const uint32_t rd = LOAD(&g_tx_rt.s.tx_rd);
    if ((LOAD(&g_tx_rt.tx_dma_state) & 2u) && borrowed == &AD->tx_frames[rd % FSX_TX_RING_SLOTS]) {
        STORE(&g_tx_rt.s.tx_rd, rd + 1u);
        __atomic_fetch_and(&g_tx_rt.tx_dma_state, ~2u, __ATOMIC_ACQ_REL);
        STORE(&g_tx_rt.tx_borrowed, NULL);
    }
    irq_restore(cpsr);
}

static __attribute__((noinline)) uint8_t tx_bridge_ram_status_from_frame(uint8_t flags, uint8_t pwr_or_telem)
{
    if ((flags & FSX_LINK_MODE_TAG) != 0u &&
        (flags & FSX_LINK_MODE_MASK) == FSX_LINK_MODE_PRECHECK) {
        if (pwr_or_telem == 125u)
            return FSX_TX_BRIDGE_RAM_RUNNING;
        if (pwr_or_telem == 126u)
            return FSX_TX_BRIDGE_RAM_PASS;
        return FSX_TX_BRIDGE_RAM_FAIL;
    }
    /* Flags bit 0 reports SPA presence; RAM corruption uses the 127 telemetry sentinel. */
    if (pwr_or_telem == 127u)
        return FSX_TX_BRIDGE_RAM_CORRUPT;
    return FSX_TX_BRIDGE_RAM_NONE;
}

static FSX_COLD uint32_t tx_update_status_telemetry(uint8_t pwr_or_telem,
                                                     uint8_t flags,
                                                     uint8_t tx_leds,
                                                     uint32_t now)
{
    const uint8_t ram_status = tx_bridge_ram_status_from_frame(flags, pwr_or_telem);
    uint32_t valid = 0u;

    if (g_tx_rt.bridge_active & 1u)
        g_tx_rt.bridge_active = (uint8_t)((g_tx_rt.bridge_active & 0xF1u) |
                                          ((ram_status & 7u) << 1));

    if (ram_status == FSX_TX_BRIDGE_RAM_NONE) {
        if ((pwr_or_telem & FSX_TELEM_EXT_BIT) == 0u) {
            if (pwr_or_telem <= 100u) {
                g_tx_rt.s.tx_power_tenths = (uint16_t)(g_tx_rt.s.spa_present
                                                       ? (pwr_or_telem * 10u) : pwr_or_telem);
                valid |= FSX_TX_VALID_POWER;
            } else if (pwr_or_telem >= FSX_TELEM_PO_BASE && pwr_or_telem <= FSX_TELEM_PO_MAX) {
                if (tx_leds != 0u && (!g_tx_rt.po_meter_native ||
                                      (uint32_t)(now - g_tx_rt.po_meter_ms) > TX_METER_HOLD_MS)) {
                    const uint8_t lv = (uint8_t)(((uint32_t)(pwr_or_telem - FSX_TELEM_PO_BASE) * 255u + 12u) / 25u);
                    if (lv != 0u || !LOAD(&g_tx_rt.s.po_meter_valid) || g_tx_rt.s.po_meter_raw == 0u ||
                        (uint32_t)(now - g_tx_rt.po_meter_ms) > 250u) {
                        g_tx_rt.po_meter_ms = now;
                        g_tx_rt.po_meter_native = 0u;
                        STORE(&g_tx_rt.s.po_meter_raw, lv);
                        STORE(&g_tx_rt.s.po_meter_valid, 1u);
                    }
                }
            }
        } else {
            const uint8_t ch = (pwr_or_telem >> FSX_TELEM_CH_SHIFT) & FSX_TELEM_CH_MASK;
            const uint8_t v5 = pwr_or_telem & FSX_TELEM_VAL_MASK;
            if (ch == FSX_TELEM_CH_ALC) {
                g_tx_rt.s.alc_percent = (uint8_t)((v5 * 100u) / 31u);
                valid |= FSX_TX_VALID_ALC;
            } else if (ch == FSX_TELEM_CH_SWR) {
                /* Calibrated FTX-1 SWR curve (matches stock meter & FXP v2.2 swr_level_to_x100). */
                static const uint16_t swr_x100_by_v5[32] = {
                    100u, 105u, 113u, 119u, 127u, 135u, 144u, 153u,
                    164u, 178u, 192u, 209u, 230u, 248u, 270u, 291u,
                    336u, 373u, 418u, 464u, 510u, 560u, 600u, 650u,
                    700u, 750u, 799u, 839u, 889u, 939u, 999u, 999u
                };
                g_tx_rt.s.swr_x100 = swr_x100_by_v5[v5];
                valid |= FSX_TX_VALID_SWR;
            } else if (ch == FSX_TELEM_CH_CW_WPM) {
                g_tx_rt.s.cw_wpm = (uint8_t)(v5 * 2u);
                valid |= FSX_TX_VALID_CW_WPM;
            } else {
                g_tx_rt.s.vdd_deci_volts = (uint8_t)(70u + v5 * 3u);
                valid |= FSX_TX_VALID_VDD;
            }
        }
    }
    return valid;
}

enum {
    TX_BRIDGE_DROP_UNSAFE = 0u,
    TX_BRIDGE_DROP_INACTIVE = 1u,
    TX_BRIDGE_DROP_SHORT = 2u,
    TX_BRIDGE_DROP_LONG = 3u,
    TX_BRIDGE_DROP_BLEN = 4u,
    TX_BRIDGE_DROP_CHECKSUM = 5u,
    TX_BRIDGE_DROP_QUEUE_FULL = 6u,
    TX_BRIDGE_DIAG_INTERVAL_MS = 60000u,
};

static void tx_bridge_set_error(uint8_t code)
{
    uint32_t cpsr = irq_save();
    g_tx_rt.bridge_active = (uint8_t)((g_tx_rt.bridge_active & 0x0Fu) | ((code & 0x0Fu) << 4));
    irq_restore(cpsr);
}

static void tx_bridge_note_drop(uint32_t reason)
{
    volatile uint32_t *counter = 0;
    switch (reason) {
    case TX_BRIDGE_DROP_UNSAFE: counter = &g_bridge_diag.drop_unsafe; break;
    case TX_BRIDGE_DROP_INACTIVE: counter = &g_bridge_diag.drop_inactive; break;
    case TX_BRIDGE_DROP_SHORT: counter = &g_bridge_diag.drop_short; break;
    case TX_BRIDGE_DROP_LONG: counter = &g_bridge_diag.drop_long; break;
    case TX_BRIDGE_DROP_BLEN: counter = &g_bridge_diag.drop_blen; break;
    case TX_BRIDGE_DROP_CHECKSUM: counter = &g_bridge_diag.drop_checksum; break;
    case TX_BRIDGE_DROP_QUEUE_FULL: counter = &g_bridge_diag.drop_queue_full; break;
    default: return;
    }
    (void)__atomic_fetch_add(counter, 1u, __ATOMIC_RELAXED);
}

static void tx_bridge_note_drop_frame(uint32_t reason, const uint8_t *packet, uint32_t length)
{
    tx_bridge_note_drop(reason);
    if (packet == 0)
        return;

    uint32_t expected = 0u;
    if (__atomic_compare_exchange_n(&g_bridge_diag.first_drop_state, &expected, 1u, 0,
                                   __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) {
        g_bridge_diag.first_drop_length = length;
        for (uint32_t i = 0u; i < sizeof(g_bridge_diag.first_drop_head); ++i)
            g_bridge_diag.first_drop_head[i] = (i < length) ? packet[i] : 0u;
        __atomic_store_n(&g_bridge_diag.first_drop_state, 2u, __ATOMIC_RELEASE);
    }
}

static void tx_bridge_log_text(char *buf, uint32_t cap, uint32_t *length, const char *text)
{
    while (*text != '\0' && *length + 1u < cap)
        buf[(*length)++] = *text++;
}

static void tx_bridge_log_num(char *buf, uint32_t cap, uint32_t *length, uint32_t value)
{
    char digits[10];
    uint32_t count = 0u;
    do {
        const uint32_t q = value / 10u;
        digits[count++] = (char)('0' + value - q * 10u);
        value = q;
    } while (value != 0u && count < sizeof(digits));
    while (count != 0u && *length + 1u < cap)
        buf[(*length)++] = digits[--count];
}

static void tx_bridge_log_hex(char *buf, uint32_t cap, uint32_t *length,
                              uint32_t value, uint32_t digits)
{
    for (uint32_t i = 0u; i < digits && *length + 1u < cap; ++i) {
        const uint32_t shift = (digits - 1u - i) * 4u;
        const uint32_t nibble = (value >> shift) & 0x0Fu;
        buf[(*length)++] = (char)(nibble < 10u ? '0' + nibble : 'A' + nibble - 10u);
    }
}

static void tx_bridge_diag_flush_internal(uint32_t force)
{
    const uint32_t now = tx_time_now_ms();
    if (!force && (uint32_t)(now - g_bridge_diag.last_log_ms) < TX_BRIDGE_DIAG_INTERVAL_MS)
        return;
    g_bridge_diag.last_log_ms = now;
    const uint32_t first = __atomic_exchange_n(&g_bridge_diag.first_e9, 0u, __ATOMIC_ACQ_REL);
    const uint32_t credit = __atomic_exchange_n(&g_bridge_diag.credit_returns, 0u, __ATOMIC_ACQ_REL);
    const uint32_t unsafe = __atomic_exchange_n(&g_bridge_diag.drop_unsafe, 0u, __ATOMIC_ACQ_REL);
    const uint32_t inactive = __atomic_exchange_n(&g_bridge_diag.drop_inactive, 0u, __ATOMIC_ACQ_REL);
    const uint32_t short_drop = __atomic_exchange_n(&g_bridge_diag.drop_short, 0u, __ATOMIC_ACQ_REL);
    const uint32_t long_drop = __atomic_exchange_n(&g_bridge_diag.drop_long, 0u, __ATOMIC_ACQ_REL);
    const uint32_t blen_drop = __atomic_exchange_n(&g_bridge_diag.drop_blen, 0u, __ATOMIC_ACQ_REL);
    const uint32_t checksum = __atomic_exchange_n(&g_bridge_diag.drop_checksum, 0u, __ATOMIC_ACQ_REL);
    const uint32_t full = __atomic_exchange_n(&g_bridge_diag.drop_queue_full, 0u, __ATOMIC_ACQ_REL);
    if (first == 0u && credit == 0u && unsafe == 0u && inactive == 0u &&
        short_drop == 0u && long_drop == 0u && blen_drop == 0u && checksum == 0u && full == 0u) {
        tx_bridge_diag_path_flush_internal();
        return;
    }

    const int has_drop = unsafe || inactive || short_drop || long_drop || blen_drop || checksum || full;
    char detail[160];
    uint32_t n = 0u;
    tx_bridge_log_text(detail, sizeof(detail), &n, "first_e9=");
    tx_bridge_log_num(detail, sizeof(detail), &n, first);
    if (has_drop &&
        __atomic_load_n(&g_bridge_diag.first_drop_state, __ATOMIC_ACQUIRE) == 2u) {
        tx_bridge_log_text(detail, sizeof(detail), &n, " len=0x");
        tx_bridge_log_hex(detail, sizeof(detail), &n, g_bridge_diag.first_drop_length, 8u);
        tx_bridge_log_text(detail, sizeof(detail), &n, " head=");
        for (uint32_t i = 0u; i < sizeof(g_bridge_diag.first_drop_head); ++i)
            tx_bridge_log_hex(detail, sizeof(detail), &n, g_bridge_diag.first_drop_head[i], 2u);
    }
    tx_bridge_log_text(detail, sizeof(detail), &n, " credit=");
    tx_bridge_log_num(detail, sizeof(detail), &n, credit);
    tx_bridge_log_text(detail, sizeof(detail), &n, " drop_unsafe=");
    tx_bridge_log_num(detail, sizeof(detail), &n, unsafe);
    tx_bridge_log_text(detail, sizeof(detail), &n, " drop_inactive=");
    tx_bridge_log_num(detail, sizeof(detail), &n, inactive);
    tx_bridge_log_text(detail, sizeof(detail), &n, " drop_short=");
    tx_bridge_log_num(detail, sizeof(detail), &n, short_drop);
    tx_bridge_log_text(detail, sizeof(detail), &n, " drop_long=");
    tx_bridge_log_num(detail, sizeof(detail), &n, long_drop);
    tx_bridge_log_text(detail, sizeof(detail), &n, " drop_blen=");
    tx_bridge_log_num(detail, sizeof(detail), &n, blen_drop);
    tx_bridge_log_text(detail, sizeof(detail), &n, " drop_checksum=");
    tx_bridge_log_num(detail, sizeof(detail), &n, checksum);
    tx_bridge_log_text(detail, sizeof(detail), &n, " drop_queue=");
    tx_bridge_log_num(detail, sizeof(detail), &n, full);
    detail[n] = '\0';
    if (fsx_bridge_log_event(has_drop ? "WARN" : "INFO",
                             has_drop ? "W_BRIDGE_DROP" : "I_BRIDGE_ACTIVITY", detail) == 0u) {
        (void)__atomic_fetch_add(&g_bridge_diag.first_e9, first, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.credit_returns, credit, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.drop_unsafe, unsafe, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.drop_inactive, inactive, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.drop_short, short_drop, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.drop_long, long_drop, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.drop_blen, blen_drop, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.drop_checksum, checksum, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.drop_queue_full, full, __ATOMIC_RELAXED);
    }
    tx_bridge_diag_path_flush_internal();
}

static void tx_bridge_diag_path_flush_internal(void)
{
    const uint32_t rx_valid = __atomic_exchange_n(&g_bridge_diag.rx_valid, 0u, __ATOMIC_ACQ_REL);
    const uint32_t tx_attempt = __atomic_exchange_n(&g_bridge_diag.e9_tx_attempt, 0u, __ATOMIC_ACQ_REL);
    const uint32_t tx_ok = __atomic_exchange_n(&g_bridge_diag.e9_tx_ok, 0u, __ATOMIC_ACQ_REL);
    const uint32_t tx_fail = __atomic_exchange_n(&g_bridge_diag.e9_tx_fail, 0u, __ATOMIC_ACQ_REL);
    const uint32_t tx_busy = __atomic_exchange_n(&g_bridge_diag.e9_tx_busy, 0u, __ATOMIC_ACQ_REL);
    const uint32_t main_hb = __atomic_exchange_n(&g_bridge_diag.main_hb_rx, 0u, __ATOMIC_ACQ_REL);
    const uint32_t main_f8 = __atomic_exchange_n(&g_bridge_diag.main_f8_rx, 0u, __ATOMIC_ACQ_REL);
    const uint32_t hb_attempt = __atomic_exchange_n(&g_bridge_diag.bridge_hb_attempt, 0u, __ATOMIC_ACQ_REL);
    const uint32_t hb_ok = __atomic_exchange_n(&g_bridge_diag.bridge_hb_ok, 0u, __ATOMIC_ACQ_REL);
    const uint32_t hb_busy = __atomic_exchange_n(&g_bridge_diag.bridge_hb_busy, 0u, __ATOMIC_ACQ_REL);
    const uint32_t hb_busy_607c02bd =
        __atomic_exchange_n(&g_bridge_diag.bridge_hb_busy_607c02bd, 0u, __ATOMIC_ACQ_REL);
    const uint32_t hb_busy_608ae2a1 =
        __atomic_exchange_n(&g_bridge_diag.bridge_hb_busy_608ae2a1, 0u, __ATOMIC_ACQ_REL);
    const uint32_t hb_busy_607c02be =
        __atomic_exchange_n(&g_bridge_diag.bridge_hb_busy_607c02be, 0u, __ATOMIC_ACQ_REL);
    const uint32_t hb_busy_607c02d4 =
        __atomic_exchange_n(&g_bridge_diag.bridge_hb_busy_607c02d4, 0u, __ATOMIC_ACQ_REL);
    const uint32_t hb_busy_mask = (hb_busy_607c02bd ? 1u : 0u) |
                                  (hb_busy_608ae2a1 ? 2u : 0u) |
                                  (hb_busy_607c02be ? 4u : 0u) |
                                  (hb_busy_607c02d4 ? 8u : 0u);
    const uint32_t hb_max_gap = __atomic_load_n(&g_bridge_diag.bridge_hb_max_gap_ms, __ATOMIC_ACQUIRE);
    if (rx_valid == 0u && tx_attempt == 0u && tx_ok == 0u && tx_fail == 0u &&
        tx_busy == 0u && main_hb == 0u && main_f8 == 0u) {
        /* HB statistics alone never open a log window: carry them to the next
         * window that has bridge traffic so the FSX.LOG write cadence is unchanged. */
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_attempt, hb_attempt, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_ok, hb_ok, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy, hb_busy, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02bd,
                                 hb_busy_607c02bd, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_608ae2a1,
                                 hb_busy_608ae2a1, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02be,
                                 hb_busy_607c02be, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02d4,
                                 hb_busy_607c02d4, __ATOMIC_RELAXED);
        return;
    }

    const uint32_t fsu_rx_handled = fsx_is_ad_safe() ? LOAD(&AD->bridge.rx_rd) : 0u;
    char detail[160];
    uint32_t n = 0u;
    tx_bridge_log_text(detail, sizeof(detail), &n, "rx=");
    tx_bridge_log_num(detail, sizeof(detail), &n, rx_valid);
    tx_bridge_log_text(detail, sizeof(detail), &n, " fsu=");
    tx_bridge_log_num(detail, sizeof(detail), &n, fsu_rx_handled);
    tx_bridge_log_text(detail, sizeof(detail), &n, " tx_try=");
    tx_bridge_log_num(detail, sizeof(detail), &n, tx_attempt);
    tx_bridge_log_text(detail, sizeof(detail), &n, " tx_ok=");
    tx_bridge_log_num(detail, sizeof(detail), &n, tx_ok);
    tx_bridge_log_text(detail, sizeof(detail), &n, " tx_fail=");
    tx_bridge_log_num(detail, sizeof(detail), &n, tx_fail);
    tx_bridge_log_text(detail, sizeof(detail), &n, " tx_busy=");
    tx_bridge_log_num(detail, sizeof(detail), &n, tx_busy);
    tx_bridge_log_text(detail, sizeof(detail), &n, " main_hb=");
    tx_bridge_log_num(detail, sizeof(detail), &n, main_hb);
    tx_bridge_log_text(detail, sizeof(detail), &n, " main_f8=");
    tx_bridge_log_num(detail, sizeof(detail), &n, main_f8);
    tx_bridge_log_text(detail, sizeof(detail), &n, " hb_try=");
    tx_bridge_log_num(detail, sizeof(detail), &n, hb_attempt);
    tx_bridge_log_text(detail, sizeof(detail), &n, " hb_ok=");
    tx_bridge_log_num(detail, sizeof(detail), &n, hb_ok);
    tx_bridge_log_text(detail, sizeof(detail), &n, " hb_busy=");
    tx_bridge_log_num(detail, sizeof(detail), &n, hb_busy);
    tx_bridge_log_text(detail, sizeof(detail), &n, " hb_gap_max_ms=");
    tx_bridge_log_num(detail, sizeof(detail), &n, hb_max_gap);
    detail[n] = '\0';
    if (fsx_bridge_log_event("INFO", "I_BRIDGE_PATH", detail) == 0u) {
        (void)__atomic_fetch_add(&g_bridge_diag.rx_valid, rx_valid, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.e9_tx_attempt, tx_attempt, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.e9_tx_ok, tx_ok, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.e9_tx_fail, tx_fail, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.e9_tx_busy, tx_busy, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.main_hb_rx, main_hb, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.main_f8_rx, main_f8, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_attempt, hb_attempt, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_ok, hb_ok, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy, hb_busy, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02bd,
                                 hb_busy_607c02bd, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_608ae2a1,
                                 hb_busy_608ae2a1, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02be,
                                 hb_busy_607c02be, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02d4,
                                 hb_busy_607c02d4, __ATOMIC_RELAXED);
        return;
    }
    /* Busy-source counters go in their own event (same flush window) so that the
     * I_BRIDGE_PATH line never exceeds the 160-byte FSX.LOG detail cap. */
    if (hb_busy_mask == 0u)
        return;
    char busy[96];
    uint32_t m = 0u;
    tx_bridge_log_text(busy, sizeof(busy), &m, "src=bd:");
    tx_bridge_log_num(busy, sizeof(busy), &m, hb_busy_607c02bd);
    tx_bridge_log_text(busy, sizeof(busy), &m, ",a1:");
    tx_bridge_log_num(busy, sizeof(busy), &m, hb_busy_608ae2a1);
    tx_bridge_log_text(busy, sizeof(busy), &m, ",be:");
    tx_bridge_log_num(busy, sizeof(busy), &m, hb_busy_607c02be);
    tx_bridge_log_text(busy, sizeof(busy), &m, ",d4:");
    tx_bridge_log_num(busy, sizeof(busy), &m, hb_busy_607c02d4);
    tx_bridge_log_text(busy, sizeof(busy), &m, " mask=0x");
    tx_bridge_log_hex(busy, sizeof(busy), &m, hb_busy_mask, 1u);
    busy[m] = '\0';
    if (fsx_bridge_log_event("INFO", "I_BRIDGE_BUSY", busy) == 0u) {
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02bd,
                                 hb_busy_607c02bd, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_608ae2a1,
                                 hb_busy_608ae2a1, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02be,
                                 hb_busy_607c02be, __ATOMIC_RELAXED);
        (void)__atomic_fetch_add(&g_bridge_diag.bridge_hb_busy_607c02d4,
                                 hb_busy_607c02d4, __ATOMIC_RELAXED);
    }
}

static void tx_bridge_diag_flush(uint32_t idle_safe)
{
    if (idle_safe != 0u)
        tx_bridge_diag_flush_internal(0u);
    fsx_bridge_log_flush_one(tx_time_now_ms(), idle_safe);
}

static uint16_t tx_bridge_get_le16(const uint8_t *p)
{
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static uint32_t tx_bridge_get_le32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void tx_bridge_put_le16(uint8_t *p, uint16_t value)
{
    p[0] = (uint8_t)value;
    p[1] = (uint8_t)(value >> 8);
}

static void tx_bridge_put_le32(uint8_t *p, uint32_t value)
{
    p[0] = (uint8_t)value;
    p[1] = (uint8_t)(value >> 8);
    p[2] = (uint8_t)(value >> 16);
    p[3] = (uint8_t)(value >> 24);
}

static uint32_t tx_bridge_fsu_crc32(const uint8_t *data, uint32_t length)
{
    uint32_t crc = 0xFFFFFFFFu;
    for (uint32_t i = 0u; i < length; ++i) {
        crc ^= data[i];
        for (uint32_t bit = 0u; bit < 8u; ++bit) {
            const uint32_t mask = 0u - (crc & 1u);
            crc = (crc >> 1) ^ (0xEDB88320u & mask);
        }
    }
    return crc ^ 0xFFFFFFFFu;
}

static void tx_bridge_busy_reply(const uint8_t *request, uint16_t request_len)
{
    uint8_t response[FSU_HEADER_BYTES + 4u];
    uint8_t e9[FSX_BRIDGE_LINK_BYTES - 1u];
    if (!request || request_len < FSU_HEADER_BYTES + 4u ||
        request[0] != 'F' || request[1] != 'S' || request[2] != 'U' || request[3] != '1' ||
        request[4] != 1u || (tx_bridge_get_le16(request + 6u) & (uint16_t)~1u) != 0u)
        return;
    const uint16_t payload_len = tx_bridge_get_le16(request + 20u);
    if (payload_len > FSU_MAX_DATA || request_len != FSU_HEADER_BYTES + payload_len + 4u ||
        tx_bridge_fsu_crc32(request, FSU_HEADER_BYTES + payload_len) !=
            tx_bridge_get_le32(request + FSU_HEADER_BYTES + payload_len))
        return;

    response[0] = 'F'; response[1] = 'S'; response[2] = 'U'; response[3] = '1';
    response[4] = 1u;
    response[5] = FSU_NAK;
    response[6] = 0u; response[7] = 0u;
    tx_bridge_put_le32(response + 8u, tx_bridge_get_le32(request + 8u));
    tx_bridge_put_le32(response + 12u, tx_bridge_get_le32(request + 12u));
    tx_bridge_put_le32(response + 16u, 0u);
    tx_bridge_put_le16(response + 20u, 0u);
    tx_bridge_put_le16(response + 22u, FSU_BUSY);
    tx_bridge_put_le32(response + FSU_HEADER_BYTES,
                       tx_bridge_fsu_crc32(response, FSU_HEADER_BYTES));
    volatile uint8_t *clear = e9;
    for (uint32_t i = 0u; i < sizeof(e9); ++i)
        clear[i] = 0u;
    e9[0] = FSX_BRIDGE_E9_CMD;
    tx_bridge_put_le16(e9 + 1u, (uint16_t)sizeof(response));
    for (uint16_t i = 0u; i < (uint16_t)sizeof(response); ++i)
        e9[3u + i] = response[i];
    (void)tx_e9_send_raw(e9);
}

static void tx_bridge_return_credit(void)
{
    tx_init_once();
    if (g_tx_rt.link_active_mode != 0u || (g_tx_rt.bridge_active & 1u) != 0u) {
        send_link_pkt(FSX_OP_BRIDGE_CTL, FSX_BRIDGE_CTL_CREDIT, 1u, 0u);
        (void)__atomic_fetch_add(&g_bridge_diag.credit_returns, 1u, __ATOMIC_RELAXED);
    }
}

uint32_t fsx_uart_rx_e9_dispatch(uint8_t *packet, uint32_t length)
{
    if (!packet || !length || packet[0] != FSX_BRIDGE_E9_CMD)
        return length;
    if (__atomic_exchange_n(&g_bridge_diag.first_e9_seen, 1u, __ATOMIC_ACQ_REL) == 0u)
        (void)__atomic_fetch_add(&g_bridge_diag.first_e9, 1u, __ATOMIC_RELAXED);
    if (length < FSX_BRIDGE_LINK_BYTES) {
        tx_bridge_set_error(FSU_BAD_FRAME);
        tx_bridge_note_drop_frame(TX_BRIDGE_DROP_SHORT, packet, length);
        tx_bridge_return_credit();
        return 0u;
    }
    if (length != FSX_BRIDGE_LINK_BYTES) {
        tx_bridge_set_error(FSU_BAD_FRAME);
        tx_bridge_note_drop_frame(TX_BRIDGE_DROP_LONG, packet, length);
        tx_bridge_return_credit();
        return length;
    }

    const uint16_t blen = (uint16_t)packet[1] | ((uint16_t)packet[2] << 8);
    uint8_t checksum = 0u;
    for (uint32_t i = 0u; i < FSX_BRIDGE_LINK_BYTES - 1u; ++i)
        checksum = (uint8_t)(checksum + packet[i]);
    if (blen > FSX_BRIDGE_RAW_MAX) {
        tx_bridge_set_error(FSU_BAD_FRAME);
        tx_bridge_note_drop_frame(TX_BRIDGE_DROP_BLEN, packet, length);
        tx_bridge_return_credit();
        return length;
    }
    if (checksum != packet[FSX_BRIDGE_LINK_BYTES - 1u]) {
        tx_bridge_set_error(FSU_BAD_CRC);
        tx_bridge_note_drop_frame(TX_BRIDGE_DROP_CHECKSUM, packet, length);
        tx_bridge_return_credit();
        return length;
    }

    (void)__atomic_fetch_add(&g_bridge_diag.rx_valid, 1u, __ATOMIC_RELAXED);
    (void)fsx_on_uart_packet(packet, length);
    return length;
}

int fsx_on_uart_packet(uint8_t *packet, uint32_t length)
{
    if (!packet || !length)
        return 0;
    tx_init_once();
    if (packet[0] == FSX_LINK_COMMAND && length == FSX_LINK_BYTES &&
        packet[2] == FSX_LINK_MAGIC_B2)
        (void)__atomic_fetch_add(&g_bridge_diag.main_f8_rx, 1u, __ATOMIC_RELAXED);

    /* Consume 0xE9 bridge data frames before stock dispatch. */
    if (packet[0] == FSX_BRIDGE_E9_CMD && length == FSX_BRIDGE_LINK_BYTES) {
        const uint16_t blen = (uint16_t)packet[1] | ((uint16_t)packet[2] << 8);
        const uint32_t safe = fsx_is_ad_safe();
        const uint32_t active = g_tx_rt.bridge_active & 1u;
        uint32_t queued = 0u;
        uint32_t queue_full = 0u;
        if (safe && active && blen <= FSX_BRIDGE_RAW_MAX) {
            const uint32_t wr = LOAD(&AD->bridge.rx_wr);
            if ((uint32_t)(wr - LOAD(&AD->bridge.rx_rd)) < 2u) {
                fsx_bridge_slot_t *slot = &AD->bridge.rx_slots[wr & 1u];
                slot->len = blen;
                mem_copy_b(slot->data, packet + 3u, blen);
                STORE(&AD->bridge.rx_wr, wr + 1u);
                queued = 1u;
            } else {
                queue_full = 1u;
            }
        }
        if (queued) {
            tx_bridge_set_error(0u);
        } else {
            if (!safe) {
                tx_bridge_set_error(FSX_BRIDGE_ERR_RAM_CORRUPT);
                tx_bridge_note_drop_frame(TX_BRIDGE_DROP_UNSAFE, packet, length);
            } else if (!active) {
                tx_bridge_set_error(FSX_BRIDGE_ERR_CLOSED);
                tx_bridge_note_drop_frame(TX_BRIDGE_DROP_INACTIVE, packet, length);
            } else if (blen > FSX_BRIDGE_RAW_MAX) {
                tx_bridge_set_error(FSX_BRIDGE_ERR_TOO_LARGE);
                tx_bridge_note_drop_frame(TX_BRIDGE_DROP_BLEN, packet, length);
            } else if (queue_full) {
                tx_bridge_set_error(FSU_BUSY);
                tx_bridge_note_drop_frame(TX_BRIDGE_DROP_QUEUE_FULL, packet, length);
            }
            tx_bridge_return_credit();
            if (queue_full)
                tx_bridge_busy_reply(packet + 3u, blen);
        }
        return 1;
    }

    /* Consume magic-tagged 0x43 CAT RPC response frames before stock dispatch. */
    if (packet[0] == FSX_CAT_RESP_CMD && length == FSX_CAT_RESP_BYTES &&
        packet[1] == FSX_CAT_RESP_MAGIC0 && packet[2] == FSX_CAT_RESP_MAGIC1) {
        (void)__atomic_fetch_add(&g_bridge_diag.main_f8_rx, 1u, __ATOMIC_RELAXED);
        const uint8_t seq = (uint8_t)(packet[3] & FSX_CAT_SEQ_MASK);
        const uint8_t rflags = packet[4];
        const uint8_t n = (uint8_t)(rflags & FSX_CAT_RLEN_MASK);
        const uint8_t more = (rflags & FSX_CAT_RFLAG_MORE) ? 1u : 0u;
        const uint8_t err = (rflags & FSX_CAT_RFLAG_ERR) ? 1u : 0u;
        if (LOAD(&g_tx_rt.cat_wait_active) && seq == g_tx_rt.cat_wait_seq &&
            !LOAD(&g_tx_rt.cat_resp_done)) {
            if (err) {
                g_tx_rt.cat_resp_err = 1u;
                g_tx_rt.cat_resp_len = 0u;
                STORE(&g_tx_rt.cat_resp_done, 1u);
            } else {
                const uint8_t cnt = (n > FSX_CAT_RESP_CHUNK_MAX) ? FSX_CAT_RESP_CHUNK_MAX : n;
                for (uint8_t i = 0u; i < cnt && g_tx_rt.cat_resp_len < FSX_CAT_MAX_RESP; ++i)
                    g_tx_rt.cat_resp_buf[g_tx_rt.cat_resp_len++] = (char)packet[5u + i];
                if (!more) {
                    g_tx_rt.cat_resp_err = 0u;
                    STORE(&g_tx_rt.cat_resp_done, 1u);
                }
            }
        }
        return 1;
    }

    /* Detect MAIN 10-minute Screen Saver / Dimmer entry (0x7B, substate != 0) so UI task wakes it. */
    if (packet[0] == 0x7Bu && length >= 2u && packet[1] != 0u) {
        STORE(&g_tx_rt.dimmer_wake_needed, 1u);
        return 0;
    }

    if (!fxp_status_frame(packet[0], length))
        return 0;
    if (packet[0] == 0x20u && length == 0x13Cu)
        (void)__atomic_fetch_add(&g_bridge_diag.main_hb_rx, 1u, __ATOMIC_RELAXED);

    /* Publish all telemetry validity bits together after the status packet is
     * decoded. This keeps the shared mask atomic while avoiding one exclusive
     * load/store loop for every field in a single packet. */
    uint32_t telemetry_valid_add = 0u;

    if (packet[0] == 0x60u && length > STOCK_CALL_OFFSET + STOCK_CALL_LEN) {
        uint32_t len = STOCK_CALL_LEN;
        while (len && (packet[STOCK_CALL_OFFSET + len - 1u] == ' ' ||
                       packet[STOCK_CALL_OFFSET + len - 1u] == '\0'))
            --len;
        if (len >= sizeof(g_tx_rt.s.my_call))
            len = (uint32_t)sizeof(g_tx_rt.s.my_call) - 1u;
        mem_copy_b(g_tx_rt.s.my_call, packet + STOCK_CALL_OFFSET, len);
        g_tx_rt.s.my_call[len] = '\0';
        if (len != 0u)
            telemetry_valid_add |= FSX_TX_VALID_CALL;
    }

    uint32_t frx = 0u, ftx = 0u, fa = 0u, fb = 0u;
    mem_copy_b(&frx, packet + 10u, 4u);
    mem_copy_b(&ftx, packet + 14u, 4u);
    mem_copy_b(&fa, packet + 18u, 4u);
    mem_copy_b(&fb, packet + 22u, 4u);
    g_tx_rt.s.vfo_a_hz = fa ? bswap32_u(fa) : bswap32_u(frx);
    g_tx_rt.s.tx_freq_hz = bswap32_u(ftx);
    g_tx_rt.s.vfo_b_hz = bswap32_u(fb);
    telemetry_valid_add |= FSX_TX_VALID_TX_FREQ;
    g_tx_rt.s.s_meter_raw = packet[30];
    if (length > STOCK_VFO_FOCUS) {
        g_tx_rt.s.mode_a_raw = packet[STOCK_VFO_MODE] & 0x1Fu;
        g_tx_rt.s.active_vfo = (uint8_t)((packet[STOCK_VFO_FOCUS] >> 7) & 1u);
    }
    if (length > STOCK_VFO_MODE + STOCK_VFO_STRIDE)
        g_tx_rt.s.mode_b_raw = packet[STOCK_VFO_MODE + STOCK_VFO_STRIDE] & 0x1Fu;

    const uint8_t tx_leds = (uint8_t)(packet[STOCK_STATUS_LEDS] & (STOCK_TX_LED_A | STOCK_TX_LED_B));
    const uint32_t now = tx_time_now_ms();
    g_tx_rt.s.tx_active_uart = (tx_leds != 0u || (length > 0x7Bu && (packet[0x7Bu] & 4u) != 0u)) ? 1u : 0u;
    if (tx_leds != 0u) {
        const uint32_t pane = (tx_leds & STOCK_TX_LED_A) ? 0u : STOCK_VFO_STRIDE;
        const uint32_t meter_page = ((packet[1] & 7u) == STOCK_STATUS_METER_PAGE) ? 1u : 0u;
        const uint32_t meter = packet[STOCK_VFO_METER + pane] & 7u;
        if (meter_page || meter == STOCK_METER_PO) {
            const uint8_t lv = meter_page ? packet[STOCK_STATUS_PO] : packet[STOCK_VFO_METER_LEVEL + pane];
            if (lv != 0u || !LOAD(&g_tx_rt.s.po_meter_valid) || g_tx_rt.s.po_meter_raw == 0u ||
                (uint32_t)(now - g_tx_rt.po_meter_ms) > 250u) {
                g_tx_rt.po_meter_ms = now;
                g_tx_rt.po_meter_native = 1u;
                STORE(&g_tx_rt.s.po_meter_raw, lv);
                STORE(&g_tx_rt.s.po_meter_valid, 1u);
            }
        }
    } else if (LOAD(&g_tx_rt.s.po_meter_valid) &&
               (uint32_t)(now - g_tx_rt.po_meter_ms) > TX_METER_HOLD_MS) {
        g_tx_rt.po_meter_native = 0u;
        STORE(&g_tx_rt.s.po_meter_valid, 0u);
        STORE(&g_tx_rt.s.po_meter_raw, 0u);
    }

    const uint8_t status = packet[FSX_LINK_STATUS_OFFSET];
    if (!(status & FSX_LINK_STATUS_MASK)) {
        __atomic_fetch_or(&g_tx_rt.telemetry_valid_mask, telemetry_valid_add, __ATOMIC_RELEASE);
        return 0;
    }
    const uint8_t pwr_or_telem = packet[FSX_LINK_POWER_OFFSET];
    const uint8_t flags = packet[FSX_LINK_MODE_FLAGS_OFFSET];
    g_tx_rt.s.spa_present = (flags & FSX_LINK_SPA) ? 1u : 0u;
    telemetry_valid_add |= FSX_TX_VALID_SPA;
    if (g_tx_rt.link_active_mode != 0u)
        telemetry_valid_add |= tx_update_status_telemetry(pwr_or_telem, flags, tx_leds, now);

    if (flags & FSX_LINK_MODE_TAG) {
        /* Record MAIN mode echo only; never trigger FSX enter/exit from status flags. */
        const uint8_t clean_flags = (uint8_t)(flags & ~FSX_LINK_SPA);
        if (clean_flags != LOAD(&g_tx_rt.mode_report))
            STORE(&g_tx_rt.mode_report, clean_flags);
        STORE(&g_tx_rt.s.cat_rpc_ready,
              (g_tx_rt.link_active_mode != 0u &&
               (clean_flags & FSX_LINK_MODE_MASK) == FSX_LINK_MODE_FXP) ? 1u : 0u);
    }
    STORE(&g_tx_rt.rf_status, status);
    STORE(&g_tx_rt.s.tx_phase, status & FSX_LINK_RF_STATE_MASK);
    g_tx_rt.tx_status_token = (status >> FSX_LINK_TOKEN_SHIFT) & FSX_LINK_TOKEN_MASK;
    g_tx_rt.tx_status_ms = now;

    if ((status & FSX_LINK_STATUS_TAG) && (packet[29] & 0x80u)) {
        packet[length - 1u] = (uint8_t)(packet[length - 1u] - packet[29]);
        packet[29] = 0u;
    }
    fxp_link_restore_status(packet, length);
    __atomic_fetch_or(&g_tx_rt.telemetry_valid_mask, telemetry_valid_add, __ATOMIC_RELEASE);
    return 0;
}

static uint32_t tx_telemetry_valid_mask(void)
{
    tx_init_once();
    return __atomic_load_n(&g_tx_rt.telemetry_valid_mask, __ATOMIC_ACQUIRE);
}

static int32_t tx_e9_send_raw(const uint8_t *pkt269)
{
    (void)__atomic_fetch_add(&g_bridge_diag.e9_tx_attempt, 1u, __ATOMIC_RELAXED);
    if ((g_tx_rt.bridge_active & 1u) == 0u) {
        (void)__atomic_fetch_add(&g_bridge_diag.e9_tx_fail, 1u, __ATOMIC_RELAXED);
        return -1;
    }
    /* Control frames queued earlier (including this request's credit) keep their place ahead of the
     * reply. Periodic P2 heartbeats yield to it and go out from the next fsx_tx_poll. */
    for (uint32_t pumps = 0u; pumps < TX_REPLY_MAX_PUMPS; ++pumps) {
        uart_tx_wait_gap();
        const uint32_t cpsr = irq_save();
        const int queued = g_tx_rt.link_p0_rd != g_tx_rt.link_p0_wr ||
                           g_tx_rt.link_p1_rd != g_tx_rt.link_p1_wr;
        irq_restore(cpsr);
        if (!queued || uart_tx_busy())
            break;
        fsx_link_pump();
    }
    uart_tx_wait_gap();
    if (uart_tx_busy()) {
        (void)__atomic_fetch_add(&g_bridge_diag.e9_tx_busy, 1u, __ATOMIC_RELAXED);
        return -1;
    }
    if (__atomic_exchange_n(&g_tx_rt.link_pumping, 1u, __ATOMIC_ACQUIRE)) {
        (void)__atomic_fetch_add(&g_bridge_diag.e9_tx_busy, 1u, __ATOMIC_RELAXED);
        return -1;
    }
    CALL(void (*)(const uint8_t *, uint32_t), STOCK_PROTO_SEND)(pkt269, FSX_BRIDGE_LINK_BYTES - 1u);
    STORE(&g_tx_rt.link_pumping, 0u);
    (void)__atomic_fetch_add(&g_bridge_diag.e9_tx_ok, 1u, __ATOMIC_RELAXED);
    return 0;
}

const fsx_tx_host_ops_t g_fsx_tx_host_ops FSX_RODATA = {
    .struct_size          = (uint32_t)sizeof(fsx_tx_host_ops_t),
    .version              = FSX_V3_TX_API_VERSION,
    .shared               = &g_tx_rt.s,
    .link_ready           = fsx_tx_link_ready,
    .ad_safe              = fsx_is_ad_safe,
    .sd_mounted           = fsx_host_sd_is_mounted,
    .send_link_pkt        = send_link_pkt,
    .send_link_cat6       = send_link_cat6,
    .audio_rx_ring_enable = audio_rx_ring_enable,
    .push_tx_pcm_16k      = push_tx_pcm_16k,
    .tx_available         = audio_tx_available,
    .tx_start             = audio_tx_start,
    .tx_end               = audio_tx_end,
    .tx_abort             = audio_tx_abort,
    .tx_state             = audio_tx_state,
    .tx_fault_reason      = audio_tx_fault_reason,
    .tx_clear_fault       = audio_tx_clear_fault,
    .utc_now_ms           = tx_time_now_ms,
    .utc_now_us           = tx_time_now_us,
    .utc_get_sync         = utc_get_sync,
    .utc_adjust_ms        = utc_adjust_ms,
    .force_stop_all       = fsx_tx_force_stop_all,
    .scope_rx_enable      = scope_rx_enable,
    .cat_rpc              = cat_rpc,
    .beep_send            = beep_send,
    .telemetry_valid_mask = tx_telemetry_valid_mask,
    .bridge_arena         = &AD->bridge,
    .bridge_active_ptr    = &g_tx_rt.bridge_active,
    .e9_send_raw          = tx_e9_send_raw,
    .bridge_diag_flush    = tx_bridge_diag_flush,
    .bridge_log_event     = fsx_bridge_log_event,
    .desktop_idle_set     = fsx_tx_set_desktop_idle,
};

int32_t FSX_STUB_TAIL fsx_tx_set_desktop_idle(uint32_t idle, uint32_t wait_until_sent)
{
    const uint8_t desired = idle != 0u ? 1u : 0u;
    g_tx_rt.desktop_idle = desired;
    send_link_pkt(FSX_OP_MODE_CTRL, 3u, desired, 0u);
    if (wait_until_sent == 0u)
        return 1;

    const uint32_t deadline = tx_time_now_ms() + 500u;
    for (;;) {
        fsx_link_pump();
        uint32_t cpsr = irq_save();
        const int drained = (g_tx_rt.link_p0_rd == g_tx_rt.link_p0_wr &&
                             g_tx_rt.link_p1_rd == g_tx_rt.link_p1_wr &&
                             g_tx_rt.link_p2_rd == g_tx_rt.link_p2_wr);
        irq_restore(cpsr);
        if (drained && !uart_tx_busy())
            return 1;
        if ((int32_t)(tx_time_now_ms() - deadline) >= 0)
            return 0;
        CALL(int32_t (*)(int32_t), STOCK_DLY_TSK)(1);
    }
}

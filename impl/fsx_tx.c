/* Resident DISPLAY V3-1 Controlled TX Core, E8/F8 UART Link, RX/TX Ring & UTC Anchor.
 * Compiled STRICTLY with -mthumb -mfloat-abi=soft -Oz (ZERO VFP/NEON insns). */

#include <stddef.h>
#include <stdint.h>

#include "fsx_tx.h"

#define FSX_DATA   __attribute__((used, section(".stub_data_ext")))
#define FSX_RODATA __attribute__((used))
#define FSX_NOINL  __attribute__((noinline))
#define CALL(type, addr) ((type)(uintptr_t)(addr))

#define REG8(addr)  (*(volatile uint8_t *)(uintptr_t)(addr))
#define REG16(addr) (*(volatile uint16_t *)(uintptr_t)(addr))
#define REG32(addr) (*(volatile uint32_t *)(uintptr_t)(addr))

#define LOAD(p)     __atomic_load_n((p), __ATOMIC_ACQUIRE)
#define STORE(p, v) __atomic_store_n((p), (v), __ATOMIC_RELEASE)

/* Verified RZ/A1H DISPLAY V01-10 stock addresses (ZH & EN parity checked). */
#define STOCK_PROTO_SEND     0x60414A1Cu
#define STOCK_TIME_US        0x6041669Cu
#define STOCK_RTC_GET        0x604135D4u
#define CACHE_CLEAN_DCACHE   0x60402FA8u
#define STOCK_SILENCE_ADDR   0x6095C500u
#define STOCK_DMA3_STATUS    0xE82000E4u
#define STOCK_DMA3_BUSY      (1u << 2)
#define STOCK_DMA3_ERROR     (1u << 4)
#define STOCK_CALL_OFFSET    0x13Eu
#define STOCK_CALL_LEN       10u
#define FSX_TX_MAGIC         0x31545846u /* "FXT1" */

typedef struct { uint32_t lo; uint32_t hi; } fsx_u64_w_t;

/* Kept strictly 4-byte aligned so .stub_payload stays anchored at 0x606C2FBC. */
typedef struct {
    fsx_tx_shared_t s;
    uint32_t magic;
    uint8_t  link_active_mode;
    uint8_t  mode_report;
    uint8_t  rf_status;
    uint8_t  tx_status_token;
    uint8_t  tx_started_by_us;
    uint8_t  link_pumping;
    uint8_t  utc_anchored;
    uint8_t  utc_last_bcd_sec;
    uint8_t  utc_source;
    uint8_t  utc_locked;
    uint16_t pad0;

    uint16_t tx_hang_ms;
    uint16_t tx_swr_limit;
    uint16_t tx_ptt_lead_ms;
    uint16_t pad1;

    uint32_t prev_us;
    uint32_t us_rem;
    uint32_t ms_now;

    uint32_t tx_lease_ms;
    uint32_t tx_lease_until_ms;
    uint32_t tx_key_req_ms;
    uint32_t tx_stop_start_ms;
    uint32_t tx_stop_retry_ms;
    uint32_t tx_hang_until_ms;
    uint32_t tx_cooldown_until_ms;
    uint32_t tx_high_swr_ms;
    uint32_t tx_status_ms;
    uint32_t last_hb_ms;
    fsx_u64_w_t tx_target_utc_w;

    volatile uint32_t utc_seq;
    fsx_u64_w_t utc_base_w;
    uint32_t utc_anchor_mono_us;
    fsx_u64_w_t utc_offset_w;

    uint32_t tx_dma_state;
    const fsx_tx_frame_t *tx_borrowed;

    uint32_t link_p0_wr, link_p0_rd;
    uint32_t link_p1_wr, link_p1_rd;
    uint32_t link_p2_wr, link_p2_rd;
    uint8_t  link_p0[FSX_LINK_P0_CAP][FSX_LINK_BYTES];
    uint8_t  link_p1[FSX_LINK_P1_CAP][FSX_LINK_BYTES];
    uint8_t  link_p2[FSX_LINK_P2_CAP][FSX_LINK_BYTES];
} fsx_tx_rt_t;

typedef char fsx_tx_rt_align_must_be_4[(_Alignof(fsx_tx_rt_t) == 4u) ? 1 : -1];

volatile uint32_t fsx_rx_ring_enabled FSX_DATA = 0u;
static fsx_tx_rt_t g_tx_rt FSX_DATA = { .magic = 0u };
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
    g_tx_rt.s.tx_power_tenths = 100u;
    g_tx_rt.s.cw_wpm = 20u;
    g_tx_rt.s.vdd_deci_volts = 120u;
    g_tx_rt.s.swr_x100 = 100u;
    g_tx_rt.s.filter_hz = 2400u;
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

static int bcd2bin(uint8_t v)
{
    return (int)(((v >> 4) & 0x0Fu) * 10u + (v & 0x0Fu));
}

static uint64_t ymd_hms_to_unix_s(int32_t y, int32_t m, int32_t d,
                                  int32_t hh, int32_t mm, int32_t ss)
{
    int32_t yr = y - (m <= 2);
    int32_t era = (yr >= 0 ? yr : yr - 399) / 400;
    uint32_t yoe = (uint32_t)(yr - era * 400);
    uint32_t doy = (153u * (uint32_t)(m + (m > 2 ? -3 : 9)) + 2u) / 5u + (uint32_t)d - 1u;
    uint32_t doe = yoe * 365u + yoe / 4u - yoe / 100u + doy;
    int32_t days = era * 146097 + (int32_t)doe - 719468;
    if (days < 0)
        days = 0;
    return (uint64_t)(uint32_t)days * 86400ull +
           (uint64_t)(uint32_t)hh * 3600ull +
           (uint64_t)(uint32_t)mm * 60ull +
           (uint64_t)(uint32_t)ss;
}

static void sync_rtc_anchor(void)
{
    uint8_t bcd[7] = { 0u };
    CALL(uint32_t (*)(uint8_t *), STOCK_RTC_GET)(bcd);
    uint32_t now_u = tx_time_now_us();
    int32_t yr = 2000 + bcd2bin(bcd[0]);
    int32_t mo = bcd2bin(bcd[1]);
    int32_t dy = bcd2bin(bcd[2]);
    if (mo >= 1 && mo <= 12 && dy >= 1 && dy <= 31 &&
        bcd[4] <= 0x23u && bcd[5] <= 0x59u && bcd[6] <= 0x59u) {
        if (!g_tx_rt.utc_anchored || bcd[6] != g_tx_rt.utc_last_bcd_sec) {
            uint64_t unix_s = ymd_hms_to_unix_s(yr, mo, dy,
                                                bcd2bin(bcd[4]), bcd2bin(bcd[5]), bcd2bin(bcd[6]));
            uint32_t s = g_tx_rt.utc_seq + 1u;
            STORE(&g_tx_rt.utc_seq, s);
            g_tx_rt.utc_base_w = u64_pack(unix_s * 1000000ull);
            g_tx_rt.utc_anchor_mono_us = now_u;
            g_tx_rt.utc_last_bcd_sec = bcd[6];
            g_tx_rt.utc_anchored = 1u;
            STORE(&g_tx_rt.utc_seq, s + 1u);
        }
    } else if (!g_tx_rt.utc_anchored) {
        uint32_t s = g_tx_rt.utc_seq + 1u;
        STORE(&g_tx_rt.utc_seq, s);
        g_tx_rt.utc_base_w = u64_pack(ymd_hms_to_unix_s(2026, 12, 4, 12, 0, 0) * 1000000ull);
        g_tx_rt.utc_anchor_mono_us = now_u;
        g_tx_rt.utc_anchored = 1u;
        STORE(&g_tx_rt.utc_seq, s + 1u);
    }
}

static int32_t utc_get_sync(fsx_v3_time_sync_t *out)
{
    if (!out)
        return FSX_V3_E_INVALID;
    tx_init_once();
    sync_rtc_anchor();
    uint64_t base_us = 0u;
    uint32_t anchor_u = 0u;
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
        uint32_t s1 = LOAD(&g_tx_rt.utc_seq);
        if (s0 == s1)
            break;
    }
    uint32_t now_u = tx_time_now_us();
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

static int32_t utc_adjust_ms(int32_t delta_ms)
{
    tx_init_once();
    uint32_t s = g_tx_rt.utc_seq + 1u;
    STORE(&g_tx_rt.utc_seq, s);
    int64_t off_us = (int64_t)u64_unpack(g_tx_rt.utc_offset_w) + (int64_t)delta_ms * 1000ll;
    g_tx_rt.utc_offset_w = u64_pack((uint64_t)off_us);
    g_tx_rt.utc_source = 2u; /* FT8_SYNC */
    g_tx_rt.utc_locked = 1u;
    STORE(&g_tx_rt.utc_seq, s + 1u);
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

static void fsx_link_pump(void)
{
    if (__atomic_exchange_n(&g_tx_rt.link_pumping, 1u, __ATOMIC_ACQUIRE))
        return;
    for (;;) {
        if (REG8(0x607C02BDu) != 0u || REG8(0x608AE2A1u) != 0u)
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
        if (send)
            CALL(void (*)(const uint8_t *, uint32_t), STOCK_PROTO_SEND)(pkt, FSX_LINK_BYTES);
    }
    STORE(&g_tx_rt.link_pumping, 0u);
}

/* Called with interrupts disabled. Retain FIFO order of unrelated commands. */
static void drop_cancelled_link_packets(int cw_abort, const uint8_t pkt[FSX_LINK_BYTES])
{
    uint32_t wr = g_tx_rt.link_p1_rd;
    for (uint32_t rd = wr; rd != g_tx_rt.link_p1_wr; ++rd) {
        const uint8_t *queued = g_tx_rt.link_p1[rd % FSX_LINK_P1_CAP];
        const uint8_t op = queued[1];
        if (cw_abort ? ((op == FSX_OP_CW_CTRL &&
                        (queued[3] == FSX_CW_SUB_TEXT_CHUNK || queued[3] == FSX_CW_SUB_TEXT_FLUSH)) ||
                       (op == FSX_OP_CW_KEY && queued[5] == '1'))
                     : ((op == FSX_OP_TX_START || op == FSX_OP_TX_RENEW) && queued[4] == pkt[4]))
            continue;
        if (rd != wr)
            mem_copy_b(g_tx_rt.link_p1[wr % FSX_LINK_P1_CAP], queued, FSX_LINK_BYTES);
        ++wr;
    }
    g_tx_rt.link_p1_wr = wr;
}

static void send_link_pkt_raw(const uint8_t pkt[FSX_LINK_BYTES])
{
    tx_init_once();
    const uint8_t op = pkt[1];
    const uint8_t arg3 = pkt[3];
    const int cw_abort = (op == FSX_OP_CW_CTRL && arg3 == FSX_CW_SUB_ABORT);
    const int tx_stop = (op == FSX_OP_TX_STOP);
    const int is_p0 = cw_abort || tx_stop || (op == FSX_OP_MODE_CTRL && arg3 == 0u);
    const int is_p2 = (op == FSX_OP_BEEP) || (op == FSX_OP_MODE_CTRL && arg3 == 2u);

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

static void send_link_cat6(uint8_t op, const char *p6)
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

uint32_t fsx_tx_link_ready(void)
{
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

static int32_t audio_rx_ring_enable(uint32_t enabled)
{
    tx_init_once();
    if (enabled != 0u) {
        if (!fsx_is_ad_safe())
            return FSX_V3_E_BUSY;
        STORE(&g_tx_rt.s.rx_rd, 0u);
        STORE(&g_tx_rt.s.rx_wr, 0u);
        STORE(&fsx_rx_ring_enabled, 1u);
    } else {
        STORE(&fsx_rx_ring_enabled, 0u);
    }
    return FSX_V3_OK;
}

static int32_t audio_tx_available(void)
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

static void send_tx_start_pkt(void)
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

static int32_t audio_tx_start(const fsx_v3_tx_params_t *params, uint32_t *out_token)
{
    if (!audio_tx_available())
        return FSX_V3_E_BUSY;
    tx_dma_reset();
    STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_NONE);
    STORE(&g_tx_rt.tx_dma_state, 1u);
    g_tx_rt.s.link_token = (uint8_t)(((g_tx_rt.rf_status ? g_tx_rt.tx_status_token : g_tx_rt.s.link_token) + 1u)
                                     & FSX_LINK_TOKEN_MASK);
    g_tx_rt.tx_started_by_us = 1u;
    STORE(&g_tx_rt.s.tx_closing, 0u);
    g_tx_rt.tx_hang_ms = params ? params->hang_ms : 0u;
    g_tx_rt.tx_lease_ms = (params && params->max_lease_ms) ? params->max_lease_ms : 30000u;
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

static int submit_tx_frame(const int16_t *pcm, uint32_t samples)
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

static uint32_t push_tx_pcm_16k(const int16_t *pcm_16k, uint32_t samples)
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

static int32_t audio_tx_end(void)
{
    const uint8_t st = LOAD(&g_tx_rt.s.tx_lease_state);
    if (st == FSX_V3_TX_ARMED || st == FSX_V3_TX_REQUESTING || LOAD(&g_tx_rt.s.tx_fault))
        begin_tx_stop_drain();
    else if (st == FSX_V3_TX_KEYED)
        STORE(&g_tx_rt.s.tx_closing, 1u);
    return FSX_V3_OK;
}

static void audio_tx_abort(void)
{
    begin_tx_stop_drain();
}

static int32_t audio_tx_state(void)
{
    return LOAD(&g_tx_rt.s.tx_fault) ? FSX_V3_TX_FAULT : (int32_t)LOAD(&g_tx_rt.s.tx_lease_state);
}

static int32_t audio_tx_fault_reason(void)
{
    return (int32_t)LOAD(&g_tx_rt.s.tx_fault);
}

static int32_t audio_tx_clear_fault(void)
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

        int32_t rem = (int32_t)(g_tx_rt.tx_lease_until_ms - now);
        int32_t thresh = (int32_t)(g_tx_rt.tx_lease_ms / 2u);
        if (thresh < 5000) thresh = 5000;
        if (rem <= thresh) {
            uint32_t sec = (g_tx_rt.tx_lease_ms + 999u) / 1000u;
            if (sec == 0u) sec = 15u;
            if (sec > FSX_LINK_MAX_LEASE_S) sec = FSX_LINK_MAX_LEASE_S;
            g_tx_rt.tx_lease_until_ms = now + sec * 1000u;
            send_link_pkt(FSX_OP_TX_RENEW, 0u, g_tx_rt.s.link_token, (uint8_t)sec);
        }
        return;
    }

    if (lease == FSX_V3_TX_DRAINING) {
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

/* ---- Resident Lifecycle, Poll & Hook Handlers ------------------------- */

void fsx_tx_force_stop_all(void)
{
    if (g_tx_rt.magic != FSX_TX_MAGIC)
        return;
    STORE(&fsx_rx_ring_enabled, 0u);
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

void fsx_tx_enter_mode(void)
{
    tx_init_once();
    tx_dma_reset();
    STORE(&fsx_rx_ring_enabled, 0u);
    STORE(&g_tx_rt.s.tx_lease_state, FSX_V3_TX_IDLE);
    STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_NONE);
    g_tx_rt.tx_started_by_us = 0u;
    g_tx_rt.s.cw_tx_queued = 0u;
    g_tx_rt.s.swr_owned = 0u;
    g_tx_rt.link_active_mode = 1u;
    g_tx_rt.last_hb_ms = tx_time_now_ms();
    send_link_pkt(FSX_OP_MODE_CTRL, 1u, 0u, 0u);
}

void fsx_tx_leave_mode(void)
{
    if (g_tx_rt.magic != FSX_TX_MAGIC || !g_tx_rt.link_active_mode)
        return;
    fsx_tx_force_stop_all();
    g_tx_rt.link_active_mode = 0u;
    STORE(&g_tx_rt.mode_report, 0u);
    send_link_pkt(FSX_OP_MODE_CTRL, 0u, 0u, 0u);
    fsx_link_pump();
}

void fsx_tx_emergency_shutdown(void)
{
    fsx_tx_leave_mode();
}

void fsx_tx_poll(void)
{
    if (g_tx_rt.magic != FSX_TX_MAGIC || !g_tx_rt.link_active_mode)
        return;
    if (!fsx_host_sd_is_mounted()) {
        const uint8_t lease = LOAD(&g_tx_rt.s.tx_lease_state);
        if (lease != FSX_V3_TX_IDLE && lease <= FSX_V3_TX_HANG && !LOAD(&g_tx_rt.s.tx_fault))
            STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_DMA_OR_KEY_TMOUT);
        if (lease != FSX_V3_TX_IDLE || g_tx_rt.s.cw_tx_queued ||
            g_tx_rt.s.swr_owned || LOAD(&fsx_rx_ring_enabled))
            fsx_tx_force_stop_all();
    }
    fsx_tx_service();
    const uint32_t now = tx_time_now_ms();
    if (g_tx_rt.s.swr_closing && (int32_t)(now - g_tx_rt.s.swr_closing_until_ms) >= 0)
        g_tx_rt.s.swr_closing = 0u;
    if ((int32_t)(now - g_tx_rt.last_hb_ms) >= (int32_t)FSX_HB_PERIOD_MS) {
        g_tx_rt.last_hb_ms = now;
        send_link_pkt(FSX_OP_MODE_CTRL, 2u, 0u, 0u);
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
    const fsx_tx_frame_t *borrowed = LOAD(&g_tx_rt.tx_borrowed);
    if (!borrowed)
        return;
    const uint32_t dma_stat = REG32(STOCK_DMA3_STATUS);
    if (dma_stat & STOCK_DMA3_ERROR)
        STORE(&g_tx_rt.s.tx_fault, FSX_V3_TX_FAULT_DMA_OR_KEY_TMOUT);
    if (dma_stat & STOCK_DMA3_BUSY)
        return;
    const uint32_t rd = LOAD(&g_tx_rt.s.tx_rd);
    if ((LOAD(&g_tx_rt.tx_dma_state) & 2u) && borrowed == &AD->tx_frames[rd % FSX_TX_RING_SLOTS]) {
        STORE(&g_tx_rt.s.tx_rd, rd + 1u);
        __atomic_fetch_and(&g_tx_rt.tx_dma_state, ~2u, __ATOMIC_ACQ_REL);
        STORE(&g_tx_rt.tx_borrowed, NULL);
    }
}

void fsx_on_uart_packet(uint8_t *packet, uint32_t length)
{
    if (!packet || !length)
        return;
    tx_init_once();
    if (!fxp_status_frame(packet[0], length))
        return;

    if (packet[0] == 0x60u && length > STOCK_CALL_OFFSET + STOCK_CALL_LEN) {
        uint32_t len = STOCK_CALL_LEN;
        while (len && (packet[STOCK_CALL_OFFSET + len - 1u] == ' ' ||
                       packet[STOCK_CALL_OFFSET + len - 1u] == '\0'))
            --len;
        if (len >= sizeof(g_tx_rt.s.my_call))
            len = (uint32_t)sizeof(g_tx_rt.s.my_call) - 1u;
        mem_copy_b(g_tx_rt.s.my_call, packet + STOCK_CALL_OFFSET, len);
        g_tx_rt.s.my_call[len] = '\0';
    }

    uint32_t frx = 0u, ftx = 0u, fa = 0u, fb = 0u;
    mem_copy_b(&frx, packet + 10u, 4u);
    mem_copy_b(&ftx, packet + 14u, 4u);
    mem_copy_b(&fa, packet + 18u, 4u);
    mem_copy_b(&fb, packet + 22u, 4u);
    g_tx_rt.s.vfo_a_hz = fa ? bswap32_u(fa) : bswap32_u(frx);
    g_tx_rt.s.tx_freq_hz = bswap32_u(ftx);
    g_tx_rt.s.vfo_b_hz = bswap32_u(fb);
    g_tx_rt.s.mode_a_raw = packet[7] & 0x0Fu;
    g_tx_rt.s.s_meter_raw = packet[30];
    if (length > 0x7Bu)
        g_tx_rt.s.tx_active_uart = (packet[0x7Bu] & 4u) ? 1u : 0u;
    if (length > 0xEFu)
        g_tx_rt.s.mode_b_raw = packet[0xEFu] & 0x0Fu;

    const uint8_t status = packet[FSX_LINK_STATUS_OFFSET];
    if (!(status & FSX_LINK_STATUS_MASK))
        return;
    const uint8_t pwr_or_telem = packet[FSX_LINK_POWER_OFFSET];
    const uint8_t flags = packet[FSX_LINK_MODE_FLAGS_OFFSET];

    g_tx_rt.s.spa_present = (flags & FSX_LINK_SPA) ? 1u : 0u;
    if ((pwr_or_telem & FSX_TELEM_EXT_BIT) == 0u) {
        g_tx_rt.s.tx_power_tenths = (uint16_t)(g_tx_rt.s.spa_present
                                               ? (pwr_or_telem * 10u) : pwr_or_telem);
    } else {
        uint8_t ch = (pwr_or_telem >> FSX_TELEM_CH_SHIFT) & FSX_TELEM_CH_MASK;
        uint8_t v5 = pwr_or_telem & FSX_TELEM_VAL_MASK;
        if (ch == FSX_TELEM_CH_ALC)
            g_tx_rt.s.alc_percent = (uint8_t)((v5 * 100u) / 31u);
        else if (ch == FSX_TELEM_CH_SWR)
            g_tx_rt.s.swr_x100 = (uint16_t)(100u + v5 * 15u);
        else if (ch == FSX_TELEM_CH_CW_WPM)
            g_tx_rt.s.cw_wpm = (uint8_t)(v5 * 2u);
        else
            g_tx_rt.s.vdd_deci_volts = (uint8_t)(70u + v5 * 3u);
    }

    if (flags & FSX_LINK_MODE_TAG) {
        /* Record MAIN mode echo only; never trigger FSX enter/exit from status flags. */
        const uint8_t clean_flags = (uint8_t)(flags & ~FSX_LINK_SPA);
        if (clean_flags != LOAD(&g_tx_rt.mode_report))
            STORE(&g_tx_rt.mode_report, clean_flags);
    }
    STORE(&g_tx_rt.rf_status, status);
    STORE(&g_tx_rt.s.tx_phase, status & FSX_LINK_RF_STATE_MASK);
    g_tx_rt.tx_status_token = (status >> FSX_LINK_TOKEN_SHIFT) & FSX_LINK_TOKEN_MASK;
    g_tx_rt.tx_status_ms = tx_time_now_ms();

    fxp_link_restore_status(packet, length);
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
};

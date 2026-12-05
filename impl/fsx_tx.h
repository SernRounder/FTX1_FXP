#ifndef FSX_TX_H
#define FSX_TX_H

#include <stddef.h>
#include <stdint.h>

#include "fsx_v3_format.h"
#include "../apps/fsx_v3_api.h"

/* Shared MAIN (RX651) <-> DISPLAY (RZ/A1H) E8/F8 link protocol constants
 * matching BD8DIN FXP V1.1 / fxp_link.h byte-for-byte. */
enum fsx_tx_link_proto {
    FSX_LINK_COMMAND           = 0xE8u,
    FSX_LINK_MAGIC_B2          = 0xF8u,
    FSX_LINK_BYTES             = 9u,

    FSX_OP_TX_STOP             = 0x00u,
    FSX_OP_TX_START            = 0x01u,
    FSX_OP_MODE_CTRL           = 0x02u, /* arg3: 0=exit, 1=enter, 2=heartbeat */
    FSX_OP_SET_FREQ            = 0x03u,
    FSX_OP_SWR_CTRL            = 0x05u,
    FSX_OP_BEEP                = 0x06u,
    FSX_OP_TX_RENEW            = 0x07u,
    FSX_OP_CW_CTRL             = 0x0Bu,

    FSX_OP_SET_MODE            = 0x10u,
    FSX_OP_SET_FILTER          = 0x11u,
    FSX_OP_SET_TX_POWER        = 0x12u,
    FSX_OP_SET_SPLIT           = 0x13u,
    FSX_OP_CW_WPM              = 0x14u,
    FSX_OP_CW_KEY              = 0x15u,

    FSX_CW_SUB_TEXT_CHUNK      = 2u,
    FSX_CW_SUB_TEXT_FLUSH      = 3u,
    FSX_CW_SUB_ABORT           = 4u,

    FSX_LINK_LEASE_OFFSET      = 8u,
    FSX_LINK_MAX_LEASE_S       = 180u,

    FSX_LINK_STATUS_OFFSET     = 9u,
    FSX_LINK_POWER_OFFSET      = 32u,
    FSX_LINK_MODE_FLAGS_OFFSET = 33u,

    FSX_TELEM_EXT_BIT          = 0x80u,
    FSX_TELEM_CH_SHIFT         = 5u,
    FSX_TELEM_CH_MASK          = 0x03u,
    FSX_TELEM_VAL_MASK         = 0x1Fu,
    FSX_TELEM_CH_ALC           = 0u,
    FSX_TELEM_CH_SWR           = 1u,
    FSX_TELEM_CH_CW_WPM        = 2u,
    FSX_TELEM_CH_VDD           = 3u,

    FSX_LINK_SPA               = 1u,
    FSX_LINK_MODE_TAG          = 0x80u,
    FSX_LINK_MODE_REVISION     = 0x78u,
    FSX_LINK_MODE_STEP         = 8u,
    FSX_LINK_MODE_SHIFT        = 1u,
    FSX_LINK_MODE_MASK         = (3u << FSX_LINK_MODE_SHIFT),
    FSX_LINK_MODE_NONE         = 0u,
    FSX_LINK_MODE_FXP          = (1u << FSX_LINK_MODE_SHIFT),

    FSX_LINK_STATUS_MASK       = 0xC0u,
    FSX_LINK_STATUS_TAG        = 0x80u,
    FSX_LINK_HEARTBEAT         = 0x20u,
    FSX_LINK_TOKEN_SHIFT       = 2u,
    FSX_LINK_TOKEN_MASK        = 0x07u,
    FSX_LINK_RF_STATE_MASK     = 0x03u,
    FSX_LINK_STATE_SHIFT       = 4u,
    FSX_LINK_STATE_MASK        = 0x01u,

    FSX_LINK_IDLE              = 0u,
    FSX_LINK_KEYED             = 1u,
    FSX_LINK_PENDING           = 2u,
    FSX_LINK_BUSY              = 3u,
};

/* AD (Audio DMA Ring Arena) sits in FB2 reserve [0x60217000, 0x60232700), 112,384 B. */
enum fsx_tx_arena_dims {
    FSX_AD_BASE           = 0x60217000u,
    FSX_AD_END            = 0x60232700u,
    FSX_AD_BYTES          = FSX_AD_END - FSX_AD_BASE,
    FSX_RX_RING_SLOTS     = 8u,
    FSX_RX_MAX_SAMPLES    = 2000u,
    FSX_TX_RING_SLOTS     = 8u,
    FSX_TX_FRAME_BYTES    = 0x2260u,
    FSX_TX_SAMPLES        = 800u,
    FSX_LINK_P0_CAP       = 8u,
    FSX_LINK_P1_CAP       = 16u,
    FSX_LINK_P2_CAP       = 8u,
    FSX_TX_COOLDOWN_MS    = 160u,
    FSX_HB_PERIOD_MS      = 400u,
    FSX_HB_LOSS_MS        = 1500u,
};

typedef struct {
    uint32_t count;
    uint32_t first_sample;
    uint32_t capture_us;
    int16_t  pcm[FSX_RX_MAX_SAMPLES];
} fsx_rx_slot_t;

typedef struct {
    _Alignas(32) uint16_t words[FSX_TX_FRAME_BYTES / sizeof(uint16_t)];
} fsx_tx_frame_t;

typedef struct {
    fsx_rx_slot_t  rx_slots[FSX_RX_RING_SLOTS];
    fsx_tx_frame_t tx_frames[FSX_TX_RING_SLOTS];
    int16_t        tx_accum[FSX_TX_SAMPLES * 2u];
} fsx_audio_dma_arena_t;

typedef char fsx_ad_size_must_fit_reserve[
    (sizeof(fsx_audio_dma_arena_t) <= FSX_AD_BYTES) ? 1 : -1];

/* 4-byte-aligned shared state mirror inside resident .stub_data_ext,
 * accessed by FSX.ftx1sys wrappers so formatters/resamplers stay out of .stub_payload. */
typedef struct {
    uint32_t vfo_a_hz;
    uint32_t vfo_b_hz;
    uint32_t tx_freq_hz;
    uint32_t sample_rate_hz;
    uint32_t rx_total_samples;
    uint32_t rx_dropped_samples;
    uint32_t tx_underruns;
    uint32_t resamp_phase_fp;
    uint32_t swr_closing_until_ms;

    uint32_t rx_wr, rx_rd;
    uint32_t tx_wr, tx_rd;

    uint16_t tx_power_tenths;
    uint16_t filter_hz;
    uint16_t swr_x100;
    uint16_t tx_accum_cnt;
    int16_t  tx_prev_samp;

    uint8_t  link_token;
    uint8_t  tx_phase;
    uint8_t  tx_lease_state;
    uint8_t  tx_fault;
    uint8_t  tx_closing;
    uint8_t  tx_active_uart;
    uint8_t  mode_a_raw;
    uint8_t  mode_b_raw;
    uint8_t  active_vfo;
    uint8_t  s_meter_raw;
    uint8_t  sql_level;
    uint8_t  af_vol;
    uint8_t  alc_percent;
    uint8_t  vdd_deci_volts;
    uint8_t  cw_wpm;
    uint8_t  cw_tx_queued;
    uint8_t  split_enabled;
    uint8_t  spa_present;
    uint8_t  swr_open;
    uint8_t  swr_owned;
    uint8_t  swr_closing;
    uint8_t  swr_span;
    char     my_call[16];
} fsx_tx_shared_t;

/* Compact ops table exported by resident DISPLAY core to FSX.ftx1sys. */
typedef struct {
    uint32_t struct_size;
    uint32_t version;
    fsx_tx_shared_t *shared;
    uint32_t (*link_ready)(void);
    uint32_t (*ad_safe)(void);
    uint32_t (*sd_mounted)(void);
    void     (*send_link_pkt)(uint8_t op, uint8_t b3, uint32_t w4_7, uint8_t b8);
    void     (*send_link_cat6)(uint8_t op, const char *p6);
    int32_t  (*audio_rx_ring_enable)(uint32_t enabled);
    uint32_t (*push_tx_pcm_16k)(const int16_t *pcm_16k, uint32_t samples);
    int32_t  (*tx_available)(void);
    int32_t  (*tx_start)(const fsx_v3_tx_params_t *params, uint32_t *out_token);
    int32_t  (*tx_end)(void);
    void     (*tx_abort)(void);
    int32_t  (*tx_state)(void);
    int32_t  (*tx_fault_reason)(void);
    int32_t  (*tx_clear_fault)(void);
    uint32_t (*utc_now_ms)(void);
    uint32_t (*utc_now_us)(void);
    int32_t  (*utc_get_sync)(fsx_v3_time_sync_t *out);
    int32_t  (*utc_adjust_ms)(int32_t delta_ms);
    void     (*force_stop_all)(void);
} fsx_tx_host_ops_t;

extern const fsx_tx_host_ops_t g_fsx_tx_host_ops;

/* Resident hooks & lifecycle calls (resident in .stub_payload). */
uint32_t fsx_radio_dma_source(uintptr_t stock);
void     fsx_radio_dma_done(void);
void     fsx_on_uart_packet(uint8_t *packet, uint32_t length);
void     fsx_rx_ring_tap(const volatile uint16_t *frame);

void     fsx_tx_enter_mode(void);
void     fsx_tx_leave_mode(void);
void     fsx_tx_force_stop_all(void);
void     fsx_tx_emergency_shutdown(void);
void     fsx_tx_poll(void);
uint32_t fsx_tx_link_ready(void);

/* Provided by fsx.c */
uint32_t fsx_is_ad_safe(void);
uint32_t fsx_host_sd_is_mounted(void);

/* Shared in-RAM ring enable flag read by hooks.S A32 audio tap. */
extern volatile uint32_t fsx_rx_ring_enabled;

#endif

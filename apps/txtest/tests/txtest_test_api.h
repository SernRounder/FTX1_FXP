#ifndef TXTEST_TEST_API_H
#define TXTEST_TEST_API_H

#include <stdint.h>

#define FSX_V3_ABI_VERSION 0x0300u
#define FSX_V3_TX_API_VERSION 4u
#define FSX_V3_SCREEN_W 800u
#define FSX_V3_SCREEN_H 480u
#define FSX_V3_LANG_ZH 1u
#define FSX_V3_LANG_EN 2u
#define FSX_V3_OK 0
#define FSX_V3_E_UNSUPPORTED (-2)
#define FSX_V3_E_TIMEOUT (-6)
#define FSX_V3_CAP_RADIO_CONTROL (1ull << 12)
#define FSX_V3_CAP_TX (1ull << 13)
#define FSX_V3_CAP_AUDIO_RING (1ull << 16)

enum {
    FSX_V3_MODE_LSB = 0, FSX_V3_MODE_USB = 1, FSX_V3_MODE_CW_L = 2,
    FSX_V3_MODE_CW_U = 3, FSX_V3_MODE_AM = 4, FSX_V3_MODE_AM_N = 5,
    FSX_V3_MODE_FM = 6, FSX_V3_MODE_FM_N = 7, FSX_V3_MODE_DATA_L = 8,
    FSX_V3_MODE_DATA_U = 9, FSX_V3_MODE_C4FM = 10, FSX_V3_MODE_D_FM_N = 11,
};
enum {
    FSX_V3_TX_IDLE = 0, FSX_V3_TX_ARMED = 1, FSX_V3_TX_REQUESTING = 2,
    FSX_V3_TX_KEYED = 3, FSX_V3_TX_HANG = 4, FSX_V3_TX_DRAINING = 5,
    FSX_V3_TX_COOLDOWN = 6, FSX_V3_TX_FAULT = 7,
};
enum {
    FSX_V3_TX_FAULT_NONE = 0, FSX_V3_TX_FAULT_DMA_OR_KEY_TMOUT = 1,
    FSX_V3_TX_FAULT_MAIN_LOST_LOCK = 2, FSX_V3_TX_FAULT_HIGH_SWR = 3,
    FSX_V3_TX_FAULT_HEARTBEAT_TIMEOUT = 4,
};

typedef struct {
    uint64_t target_utc_us;
    uint16_t ptt_lead_ms;
    uint16_t hang_ms;
    uint32_t max_lease_ms;
    uint16_t max_swr_x100;
    uint16_t reserved;
} fsx_v3_tx_params_t;

typedef struct {
    uint64_t vfo_a_hz, vfo_b_hz, tx_vfo_hz;
    int32_t gps_lat_e6, gps_lon_e6;
    uint16_t filter_hz, cw_pitch_hz, tx_power_deciwatts, swr_x100;
    int16_t s_dbm;
    uint8_t active_vfo, mode, s_meter_raw, af_vol, sql_level, is_tx;
    uint8_t alc_percent, vdd_deci_volts, gps_valid, tx_inhibited, cw_wpm;
    uint8_t cw_tx_queued, split_enabled, spa_present;
    char my_call[16], my_grid[8];
} fsx_v3_radio_state_ex_t;

typedef struct {
    uint32_t sample_rate_hz, rx_total_samples, rx_dropped_samples, tx_underruns;
    uint16_t rx_ring_avail_slots, tx_ring_free_samples;
} fsx_v3_audio_info_t;

typedef struct {
    uint32_t struct_size, version;
    void *(*canvas_acquire)(void);
    int32_t (*present)(uint32_t, uint32_t);
    void (*fill_rect)(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint16_t);
    void (*draw_utf8)(uint32_t, uint32_t, uint32_t, const char *, uint16_t);
} fsx_v3_gfx_api_t;
typedef struct {
    uint32_t struct_size, version;
    uint32_t (*poll_touch)(int32_t *, int32_t *);
    uint32_t (*back_pending)(void);
} fsx_v3_input_api_t;
typedef struct { uint32_t struct_size, version; void (*delay_ticks)(int32_t); } fsx_v3_time_api_t;
typedef struct { uint32_t struct_size, version; int32_t (*set_sample_rate)(uint32_t); void (*stream_info)(fsx_v3_audio_info_t *); } fsx_v3_audio_api_t;
typedef struct {
    uint32_t struct_size, version;
    int32_t (*get_state_ex)(fsx_v3_radio_state_ex_t *);
    int32_t (*set_tx_power_dw)(uint16_t);
} fsx_v3_radio_api_t;
typedef struct {
    uint32_t struct_size, version;
    uint32_t (*lang)(void);
    uint32_t (*exit_requested)(void);
} fsx_v3_sys_api_t;
typedef struct {
    uint32_t struct_size, version;
    int32_t (*available)(void);
    int32_t (*start)(const fsx_v3_tx_params_t *, uint32_t *);
    uint32_t (*space)(void);
    uint32_t (*write)(const int16_t *, uint32_t);
    int32_t (*end)(void);
    void (*abort)(void);
    int32_t (*state)(void);
    int32_t (*fault_reason)(void);
    int32_t (*clear_fault)(void);
} fsx_v3_tx_api_t;
typedef struct { uint32_t (*now_ms)(void); } fsx_v3_utc_api_t;
typedef struct fsx_v3_ctx {
    uint32_t abi_version, struct_size;
    uint64_t capabilities;
    fsx_v3_gfx_api_t gfx;
    fsx_v3_input_api_t input;
    fsx_v3_time_api_t time;
    fsx_v3_audio_api_t audio;
    fsx_v3_radio_api_t radio;
    fsx_v3_sys_api_t sys;
    fsx_v3_tx_api_t tx;
    fsx_v3_utc_api_t utc;
} fsx_v3_ctx;

#endif

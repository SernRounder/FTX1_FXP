#ifndef FSX_V3_API_H
#define FSX_V3_API_H

#include <stddef.h>
#include <stdint.h>

#define FSX_V3_ABI_VERSION       0x0301u
#define FSX_V3_API_VERSION       3u
#define FSX_V3_TX_API_VERSION    4u
#define FSX_V3_PLATFORM_VERSION  0x00030106u
#define FSX_V3_SCREEN_W          800u
#define FSX_V3_SCREEN_H          480u
#define FSX_V3_WAIT_FOREVER      0xFFFFFFFFu
#define FSX_V3_SCOPE_HDR_BYTES   16u
#define FSX_V3_SCOPE_BINS        800u

#include "../impl/fsx_v3_format.h"

enum fsx_v3_mem_flags {
    FSX_V3_MEM_READ        = 1u << 0,
    FSX_V3_MEM_WRITE       = 1u << 1,
    FSX_V3_MEM_EXEC        = 1u << 2,
    FSX_V3_MEM_CACHEABLE   = 1u << 3,
    FSX_V3_MEM_FRAMEBUFFER = 1u << 4,
    FSX_V3_MEM_CODE        = 1u << 5,
};

enum fsx_v3_cache_attribute {
    FSX_V3_CACHE_UNKNOWN = 0,
    FSX_V3_CACHE_WRITEBACK = 1,
    FSX_V3_CACHE_DEVICE = 2,
};

enum fsx_v3_input_event {
    FSX_V3_KEY_RELEASE = 0,
    FSX_V3_KEY_PRESS = 1,
    FSX_V3_KEY_LONG_PRESS = 2,
};

enum fsx_v3_back_mode {
    FSX_V3_BACK_MODE_EXIT = 0u, /* Short-press BACK requests platform exit (default). */
    FSX_V3_BACK_MODE_KEY  = 1u, /* Deliver short-press KEY_BACK to key ring; long-press stays force-exit. */
};

enum fsx_v3_beep_type {
    FSX_V3_BEEP_CLICK   = 1u,
    FSX_V3_BEEP_CONFIRM = 2u,
    FSX_V3_BEEP_ERROR   = 3u,
};

enum fsx_v3_flg_wait_mode {
    FSX_V3_TWF_ANDW = 0u,
    FSX_V3_TWF_ORW  = 2u,
    FSX_V3_TWF_CLR  = 4u,
};

typedef struct {
    uint32_t base;
    uint32_t size;
    uint32_t flags;
    uint32_t cache_attribute;
} fsx_v3_mem_region_t;

typedef struct {
    uint32_t token;
    void *base;
    uint32_t size;
    uint32_t flags;
    uint32_t cache_attribute;
} fsx_v3_mem_lease_t;

typedef struct {
    uint32_t size;
    uint8_t  is_dir;
    uint8_t  attr;
    uint8_t  reserved[2];
} fsx_v3_file_stat_t;

typedef void (*fsx_v3_task_fn)(void *arg);
typedef uint32_t fsx_v3_file_t;
typedef uint32_t fsx_v3_dir_t;
typedef uint32_t fsx_v3_task_t;
typedef uint32_t fsx_v3_sem_t;
typedef uint32_t fsx_v3_flg_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    void *(*canvas_acquire)(void);
    int32_t (*present)(uint32_t y, uint32_t height);
    uint32_t (*backbuffer)(void);
    void (*fill_rect)(uint32_t fb, uint32_t x, uint32_t y,
                      uint32_t w, uint32_t h, uint16_t color);
    void (*blit_rect)(uint32_t dst_fb, const uint16_t *src,
                      uint32_t dst_x, uint32_t dst_y,
                      uint32_t w, uint32_t h, uint32_t src_stride_px);
    void (*fill_grad_v)(uint32_t fb, uint32_t x, uint32_t y,
                        uint32_t w, uint32_t h, uint16_t top, uint16_t bottom);
    void (*fill_rrect_aa)(uint32_t fb, int32_t x, int32_t y, int32_t w, int32_t h,
                          int32_t radius, uint16_t color, uint8_t alpha);
    void (*fill_circle_aa)(uint32_t fb, int32_t cx_q8, int32_t cy_q8,
                           int32_t radius_q8, uint16_t color, uint8_t alpha);
    void (*draw_utf8_scale)(uint32_t fb, int32_t x, int32_t y,
                            const char *text, uint16_t color, uint32_t scale);
    void (*frosted_rrect)(uint32_t fb, int32_t x, int32_t y, int32_t w, int32_t h,
                          int32_t radius, uint16_t tint, uint8_t alpha);
    void (*draw_utf8)(uint32_t fb, uint32_t x, uint32_t y,
                      const char *text, uint16_t color);
    void (*draw_text_aa)(uint32_t fb, int32_t x, int32_t y,
                         const char *text, uint16_t color, uint32_t size_id);
    uint32_t (*measure_text_aa)(const char *text, uint32_t size_id);
    int32_t (*screenshot_request)(void);
    void *reserved[4];
} fsx_v3_gfx_api_t;

#define FSX_V3_FS_EXT_VERSION    1u
#define FSX_V3_TRANSPORT_MAX     266u

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    int32_t (*transport_claim)(void);
    int32_t (*transport_read)(void *out, uint32_t cap, uint32_t *out_len);
    int32_t (*transport_write)(const void *data, uint32_t len);
    int32_t (*transport_release)(void);
} fsx_v3_fs_ext_v1_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    fsx_v3_file_t (*open)(const char *path, const char *mode);
    int32_t (*read)(fsx_v3_file_t file, void *buffer, uint32_t bytes, uint32_t *read_bytes);
    int32_t (*write)(fsx_v3_file_t file, const void *buffer, uint32_t bytes, uint32_t *written_bytes);
    int32_t (*seek)(fsx_v3_file_t file, int32_t offset, int32_t origin);
    int32_t (*close)(fsx_v3_file_t file);
    uint32_t (*mounted)(void);
    fsx_v3_dir_t (*opendir)(const char *path);
    int32_t (*readdir)(fsx_v3_dir_t dir, char *out_name, uint32_t capacity, uint8_t *out_attr);
    int32_t (*closedir)(fsx_v3_dir_t dir);
    int32_t (*mkdir)(const char *path);
    int32_t (*remove)(const char *path);
    int32_t (*rename)(const char *old_path, const char *new_path);
    int32_t (*stat)(const char *path, fsx_v3_file_stat_t *out);
    int32_t (*tell)(fsx_v3_file_t file);
    void *reserved[4]; /* reserved[0]: const fsx_v3_fs_ext_v1_t * with USB transport capability */
} fsx_v3_fs_api_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    uint32_t (*poll_touch)(int32_t *x, int32_t *y);
    uint32_t (*poll_keys)(uint16_t *last_key);
    uint32_t (*pop_key_event)(uint16_t *code, uint8_t *subtype);
    int32_t (*poll_encoder)(uint32_t id);
    uint32_t (*encoder_claim)(uint32_t mask);
    uint32_t (*back_pending)(void);
    uint32_t (*get_touch_diag)(int32_t *cal_x, int32_t *cal_y,
                               int32_t *pre_x, int32_t *pre_y, uint32_t *raw_event);
    uint32_t (*set_back_mode)(uint32_t mode);
    uint32_t (*set_key_passthrough)(uint32_t mask);
    int32_t (*beep)(uint32_t type);
    void *reserved[4];
} fsx_v3_input_api_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    uint32_t (*pmccntr_read)(void);
    uint32_t (*uptime_ticks)(void);
    void (*delay_ticks)(int32_t ticks);
    uint32_t (*rtc_bcd)(uint8_t out_bcd[7]);
    uint32_t (*timezone_index)(void);
    void *reserved[4];
} fsx_v3_time_api_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    uint32_t (*regions)(fsx_v3_mem_region_t *out, uint32_t max_regions);
    int32_t (*lease)(uint32_t region_index, uint32_t bytes, uint32_t alignment,
                     fsx_v3_mem_lease_t *out);
    int32_t (*release)(uint32_t token);
    void *(*pool_alloc)(uint32_t bytes, uint32_t alignment);
    uint32_t (*pool_avail)(void);
    void *reserved[4];
} fsx_v3_mem_api_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    int32_t (*task_create)(fsx_v3_task_fn entry, void *arg, void *stack,
                           uint32_t stack_bytes, uint32_t priority,
                           const char *name, fsx_v3_task_t *out_task);
    int32_t (*task_wait)(fsx_v3_task_t task, uint32_t timeout_ms);
    int32_t (*task_request_stop)(fsx_v3_task_t task);
    uint32_t (*task_should_stop)(fsx_v3_task_t task);
    int32_t (*sem_create)(int32_t init_count, int32_t max_count, fsx_v3_sem_t *out_sem);
    int32_t (*sem_delete)(fsx_v3_sem_t sem);
    int32_t (*sem_wait)(fsx_v3_sem_t sem, uint32_t timeout_ms);
    int32_t (*sem_signal)(fsx_v3_sem_t sem);
    int32_t (*flg_create)(uint32_t init_ptn, fsx_v3_flg_t *out_flg);
    int32_t (*flg_delete)(fsx_v3_flg_t flg);
    int32_t (*flg_set)(fsx_v3_flg_t flg, uint32_t ptn);
    int32_t (*flg_clear)(fsx_v3_flg_t flg, uint32_t mask);
    int32_t (*flg_wait)(fsx_v3_flg_t flg, uint32_t waiptn, uint32_t wfmode,
                        uint32_t *out_ptn, uint32_t timeout_ms);
    void *reserved[4];
} fsx_v3_rtos_api_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version; /* 0: reserved; DSP operation table is not implemented in stage 1. */
    void *reserved[8];
} fsx_v3_dsp_api_t;

typedef struct {
    uint32_t sample_rate_hz;
    uint32_t rx_total_samples;
    uint32_t rx_dropped_samples;
    uint32_t tx_underruns;
    uint16_t rx_ring_avail_slots;
    uint16_t tx_ring_free_samples;
} fsx_v3_audio_info_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    uint32_t (*arm_rx)(int16_t *dst, uint32_t max_samples);
    void (*disarm_rx)(void);
    void (*rx_status)(uint32_t *samples, uint32_t *frames, uint32_t *overflows,
                      uint32_t *armed, uint32_t *first_header, uint32_t *last_header);
    int32_t (*set_sample_rate)(uint32_t hz);
    int32_t (*rx_ring_enable)(uint32_t enabled);
    uint32_t (*rx_read)(int16_t *pcm_out, uint32_t max_samples,
                        uint32_t *out_first_sample, uint32_t *out_irq_us);
    void (*stream_info)(fsx_v3_audio_info_t *out);
    void *reserved[4];
} fsx_v3_audio_api_t;

enum fsx_v3_radio_mode {
    FSX_V3_MODE_LSB    = 0,
    FSX_V3_MODE_USB    = 1,
    FSX_V3_MODE_CW_L   = 2,
    FSX_V3_MODE_CW_U   = 3,
    FSX_V3_MODE_AM     = 4,
    FSX_V3_MODE_AM_N   = 5,
    FSX_V3_MODE_FM     = 6,
    FSX_V3_MODE_FM_N   = 7,
    FSX_V3_MODE_DATA_L = 8,
    FSX_V3_MODE_DATA_U = 9,
    FSX_V3_MODE_C4FM   = 10,
    FSX_V3_MODE_D_FM_N = 11,
};

typedef struct {
    uint64_t vfo_a_hz;
    uint64_t vfo_b_hz;
    uint64_t tx_vfo_hz;
    int32_t  gps_lat_e6;
    int32_t  gps_lon_e6;
    uint16_t filter_hz;
    uint16_t cw_pitch_hz;
    uint16_t tx_power_deciwatts;
    uint16_t swr_x100;
    int16_t  s_dbm;
    uint8_t  active_vfo; /* 0=VFO-A, 1=VFO-B */
    uint8_t  mode;       /* enum fsx_v3_radio_mode */
    uint8_t  s_meter_raw;
    uint8_t  af_vol;     /* 0..100 */
    uint8_t  sql_level;  /* 0..100 */
    uint8_t  is_tx;      /* 0=RX, 1=TX */
    uint8_t  alc_percent;
    uint8_t  vdd_deci_volts;
    uint8_t  gps_valid;
    uint8_t  tx_inhibited;
    uint8_t  cw_wpm;
    uint8_t  cw_tx_queued;
    uint8_t  split_enabled;
    uint8_t  spa_present;
    char     my_call[16];
    char     my_grid[8];
    uint8_t  po_meter_raw;
    uint8_t  po_meter_valid;
    uint8_t  reserved_ex[2];
} fsx_v3_radio_state_ex_t;

typedef struct {
    uint32_t valid;
    uint32_t active_vfo;
    uint32_t tx_active;
    uint32_t main_freq_hz;
    uint32_t sub_freq_hz;
    uint8_t main_mode, sub_mode, main_s_raw, main_s_cal;
    uint8_t sub_s_raw, sub_s_cal, sub_meter_raw, last_opcode;
} fsx_v3_radio_state_t;

enum fsx_v31_radio_valid {
    FSX_V31_RADIO_VALID_CACHE       = 1u << 0,
    FSX_V31_RADIO_VALID_ACTIVE_VFO  = 1u << 1,
    FSX_V31_RADIO_VALID_FREQUENCIES = 1u << 2,
    FSX_V31_RADIO_VALID_MODES       = 1u << 3,
    FSX_V31_RADIO_VALID_S_METERS    = 1u << 4,
    FSX_V31_RADIO_VALID_TX_STATE    = 1u << 5,
    FSX_V31_RADIO_VALID_TX_POWER    = 1u << 6,
    FSX_V31_RADIO_VALID_ALC         = 1u << 7,
    FSX_V31_RADIO_VALID_SWR         = 1u << 8,
    FSX_V31_RADIO_VALID_CW_WPM      = 1u << 9,
    FSX_V31_RADIO_VALID_VDD         = 1u << 10,
    FSX_V31_RADIO_VALID_MY_CALL     = 1u << 11,
    FSX_V31_RADIO_VALID_TX_FREQ     = 1u << 12,
    FSX_V31_RADIO_VALID_SPA         = 1u << 13,
};

typedef struct {
    uint32_t valid_mask;
    uint32_t last_update_ms;
    fsx_v3_radio_state_t state;
    fsx_v3_radio_state_ex_t extended;
} fsx_v31_radio_state_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    uint32_t (*snapshot)(fsx_v3_radio_state_t *out);
    int32_t (*get_state_ex)(fsx_v3_radio_state_ex_t *out);
    int32_t (*set_freq_hz)(uint8_t vfo, uint64_t hz);
    int32_t (*set_mode)(uint8_t vfo, uint8_t mode);
    int32_t (*set_filter_hz)(uint16_t hz);
    int32_t (*set_tx_power_dw)(uint16_t deciwatts);
    int32_t (*set_split_hz)(int32_t enabled, uint64_t tx_vfo_hz);
    int32_t (*cat_rpc)(const char *cmd, char *resp, uint32_t resp_cap, uint32_t timeout_ms);
    int32_t (*get_live_state)(fsx_v31_radio_state_t *out);
    void *reserved[2];
} fsx_v3_radio_api_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    uint32_t (*lang)(void);
    uint32_t (*platform_version)(void);
    uint32_t (*exit_requested)(void);
    void (*request_exit)(void);
    uint32_t (*vfp_enabled)(void);
    uint32_t (*vfp_fpsid)(void);
    uint32_t (*main_msg_count)(void);
    uint32_t (*check_canary)(void);
    void (*exit_reboot)(void);
    uint32_t (*memory_info)(uint32_t *stack_base, uint32_t *stack_size,
                            uint32_t *stack_hw, uint32_t *icon_count,
                            uint32_t *pool_used, uint32_t *pool_total);
    uint32_t trusted_diagnostic;
    uint32_t capabilities;
    const char *name_zh;
    const char *name_en;
    const char *summary_zh;
    const char *summary_en;
    int32_t (*fs_last_error)(void);
    const char *(*fs_error_string)(int32_t err);
    void *reserved[4];
} fsx_v3_sys_api_t;

enum fsx_v3_tx_state {
    FSX_V3_TX_IDLE       = 0,
    FSX_V3_TX_ARMED      = 1,
    FSX_V3_TX_REQUESTING = 2,
    FSX_V3_TX_KEYED      = 3,
    FSX_V3_TX_HANG       = 4,
    FSX_V3_TX_DRAINING   = 5,
    FSX_V3_TX_COOLDOWN   = 6,
    FSX_V3_TX_FAULT      = 7,
};

enum fsx_v3_tx_fault_reason {
    FSX_V3_TX_FAULT_NONE              = 0,
    FSX_V3_TX_FAULT_DMA_OR_KEY_TMOUT  = 1,
    FSX_V3_TX_FAULT_MAIN_LOST_LOCK    = 2,
    FSX_V3_TX_FAULT_HIGH_SWR          = 3,
    FSX_V3_TX_FAULT_HEARTBEAT_TIMEOUT = 4,
};

typedef struct {
    uint64_t target_utc_us;  /* 0=immediate; >0=scheduled UTC boundary */
    uint16_t ptt_lead_ms;    /* lead time before boundary (e.g. 20..50 ms) */
    uint16_t hang_ms;        /* PA hang time after buffer empties (ms) */
    uint32_t max_lease_ms;   /* maximum single TX lease duration (ms) */
    uint16_t max_swr_x100;   /* SWR auto-protect threshold (0=default 300 => 3.00) */
    uint16_t reserved;
} fsx_v3_tx_params_t;

enum fsx_v3_swr_span {
    FSX_V3_SWR_SPAN_50K  = 0, /* 50 kHz  (500 Hz/step, 101 pts) */
    FSX_V3_SWR_SPAN_100K = 1, /* 100 kHz (1 kHz/step, 101 pts) */
    FSX_V3_SWR_SPAN_500K = 2, /* 500 kHz (5 kHz/step, 101 pts) */
    FSX_V3_SWR_SPAN_1M   = 3, /* 1 MHz   (10 kHz/step, 101 pts) */
};

typedef struct {
    uint8_t  hw_open;
    uint8_t  state;          /* 0=IDLE, 1=RUNNING, 2=DONE/STOPPING */
    uint8_t  point;          /* 0..100 */
    uint8_t  span_idx;       /* 0..3 */
    uint8_t  error_code;
    uint8_t  reserved[3];
    uint64_t center_hz;
    uint16_t vswr_x100[101];
} fsx_v3_swr_status_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;        /* 4u when MAIN FXP link active, 0u otherwise */
    /* 1. Audio TX ring stream */
    int32_t  (*available)(void);
    int32_t  (*start)(const fsx_v3_tx_params_t *params, uint32_t *out_token);
    uint32_t (*space)(void);
    uint32_t (*write)(const int16_t *pcm, uint32_t samples);
    int32_t  (*end)(void);
    void     (*abort)(void);
    int32_t  (*state)(void);
    int32_t  (*fault_reason)(void);
    /* 2. Hardware CW keying */
    int32_t  (*cw_key)(int32_t down, uint8_t wpm);
    int32_t  (*cw_send_text)(const char *ascii, uint8_t wpm);
    void     (*cw_abort)(void);
    /* 3. SWR sweep */
    int32_t  (*swr_open)(uint8_t span_idx);
    int32_t  (*swr_start)(uint8_t span_idx);
    int32_t  (*swr_stop)(void);
    int32_t  (*swr_close)(void);
    int32_t  (*swr_poll)(fsx_v3_swr_status_t *out);
    /* 4. Explicit fault reset (valid only after DRAINING/COOLDOWN returns to IDLE) */
    int32_t  (*clear_fault)(void);
    void    *reserved[4];
} fsx_v3_tx_api_t;

typedef struct {
    uint64_t utc_us;
    uint32_t mono_us;
    int32_t  drift_ppb;
    uint8_t  source;   /* 0=RTC, 1=GPS, 2=FT8_SYNC */
    uint8_t  locked;
    uint8_t  reserved[2];
} fsx_v3_time_sync_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    uint32_t (*now_ms)(void);
    uint32_t (*now_us)(void);
    int32_t  (*get_utc_sync)(fsx_v3_time_sync_t *out);
    int32_t  (*adjust_utc_ms)(int32_t delta_ms);
    void    *reserved[4];
} fsx_v3_utc_api_t;

typedef struct {
    uint32_t seq;                         /* Monotonic RSPI2 capture sequence */
    uint32_t capture_us;                  /* Monotonic microsecond timestamp */
    uint8_t  hdr[FSX_V3_SCOPE_HDR_BYTES]; /* Raw RSPI2 frame header bytes +0x00..+0x0F */
    uint8_t  bins[FSX_V3_SCOPE_BINS];     /* 0..255 inverted RF amplitude, center ~399/400 */
    uint8_t  reserved[4];
} fsx_v3_scope_frame_t;

typedef struct {
    uint32_t enabled;
    uint32_t total_frames;
    uint32_t dropped_frames;
    uint32_t avail_slots;
} fsx_v3_scope_info_t;

typedef struct {
    uint32_t struct_size;
    uint32_t version;
    int32_t (*rx_enable)(uint32_t enabled);
    int32_t (*rx_read)(fsx_v3_scope_frame_t *out); /* 1=frame copied, 0=empty, <0=error */
    void    (*stream_info)(fsx_v3_scope_info_t *out);
    void    *reserved[4];
} fsx_v3_scope_api_t;

typedef struct fsx_v3_ctx {
    uint32_t abi_version;
    uint32_t struct_size;
    uint64_t capabilities;
    uint32_t language;
    uint32_t platform_version;
    fsx_v3_gfx_api_t gfx;
    fsx_v3_fs_api_t fs;
    fsx_v3_input_api_t input;
    fsx_v3_time_api_t time;
    fsx_v3_mem_api_t mem;
    fsx_v3_rtos_api_t rtos;
    fsx_v3_dsp_api_t dsp;
    fsx_v3_audio_api_t audio;
    fsx_v3_radio_api_t radio;
    fsx_v3_sys_api_t sys;
    fsx_v3_tx_api_t tx;
    fsx_v3_utc_api_t utc;
    fsx_v3_scope_api_t scope;
} fsx_v3_ctx;

typedef char fsx_v3_file_stat_size_check[(sizeof(fsx_v3_file_stat_t) == 8u) ? 1 : -1];
typedef char fsx_v3_scope_frame_size_check[(sizeof(fsx_v3_scope_frame_t) == 828u) ? 1 : -1];
typedef char fsx_v3_scope_info_size_check[(sizeof(fsx_v3_scope_info_t) == 16u) ? 1 : -1];
typedef char fsx_v3_radio_state_ex_size_check[(sizeof(fsx_v3_radio_state_ex_t) == 88u) ? 1 : -1];
typedef char fsx_v3_audio_api_size_check[(sizeof(fsx_v3_audio_api_t) == 52u) ? 1 : -1];
typedef char fsx_v3_radio_api_size_check[(sizeof(fsx_v3_radio_api_t) == 52u) ? 1 : -1];
typedef char fsx_v3_scope_api_size_check[(sizeof(fsx_v3_scope_api_t) == 36u) ? 1 : -1];
typedef char fsx_v3_sys_offset_v0301[(offsetof(fsx_v3_ctx, sys) == 556u) ? 1 : -1];
typedef char fsx_v3_scope_offset_v0301[(offsetof(fsx_v3_ctx, scope) == 784u) ? 1 : -1];

static inline const fsx_v3_fs_ext_v1_t *fsx_v3_get_fs_ext(const fsx_v3_ctx *k)
{
    if (!k || !(k->capabilities & FSX_V3_CAP_USB_TRANSPORT))
        return NULL;
    if (k->fs.struct_size < sizeof(fsx_v3_fs_api_t))
        return NULL;
    const fsx_v3_fs_ext_v1_t *ext = (const fsx_v3_fs_ext_v1_t *)k->fs.reserved[0];
    if (!ext || ext->struct_size < sizeof(fsx_v3_fs_ext_v1_t) ||
        ext->version < FSX_V3_FS_EXT_VERSION)
        return NULL;
    return ext;
}

typedef int (*fsx_v3_app_main_fn)(const fsx_v3_ctx *k);

#endif

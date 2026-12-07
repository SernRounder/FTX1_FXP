#ifndef FSX_CW_V3_APP_H
#define FSX_CW_V3_APP_H

#include <stddef.h>
#include <stdint.h>

#ifndef CW_SKIMMER_HOST
#define CW_SKIMMER_HOST 1
#endif

#ifdef CW_SIM_HOST_API_H
#include CW_SIM_HOST_API_H
#else
#include "../fsx_v3_api.h"
#endif
#include "cw_skimmer.h"
#include "cw_v3_dsp.h"

#ifdef __cplusplus
extern "C" {
#endif

#define CW_APP_MAGIC       0x43573331u /* "CW31" */
#define CW_CFG_SCHEMA_VER  3u

#define CW_DATA_ROOT_APP   "I:\\FTX-1\\APP"
#define CW_DATA_ROOT_DATA  "I:\\FTX-1\\APP\\DATA"
#define CW_DATA_DIR        "I:\\FTX-1\\APP\\DATA\\cwskim"
#define CW_CFG_PATH        "I:\\FTX-1\\APP\\DATA\\cwskim\\config.bin"
#define CW_CFG_TMP_PATH    "I:\\FTX-1\\APP\\DATA\\cwskim\\config.tmp"
#define CW_LOG_PATH        "I:\\FTX-1\\APP\\DATA\\cwskim\\cw_log.txt"

/* RGB565 color packing macro */
#define CW_RGB565(r, g, b) \
    ((uint16_t)((((uint32_t)(r) & 0xF8u) << 8) | \
                (((uint32_t)(g) & 0xFCu) << 3) | \
                (((uint32_t)(b) & 0xF8u) >> 3)))

/* FTX-1 physical key codes delivered by k->input.pop_key_event */
enum cw_key_code {
    CW_KEY_GM        = 0x0300u,
    CW_KEY_SDX       = 0x0301u,
    CW_KEY_PMG       = 0x0302u,
    CW_KEY_BAND      = 0x0303u,
    CW_KEY_MODE      = 0x0304u,
    CW_KEY_SPLIT     = 0x0305u,
    CW_KEY_VM        = 0x0306u,
    CW_KEY_M2V       = 0x0307u,
    CW_KEY_QMB       = 0x0308u,
    CW_KEY_CLAR      = 0x0309u,
    CW_KEY_BACK      = 0x030Au,
    CW_KEY_FAST      = 0x030Bu,
    CW_KEY_DISP      = 0x030Cu,
    CW_KEY_PWR_LOCK  = 0x031Fu,
    CW_KEY_SUB_DIAL  = 0x0320u,
    CW_KEY_SUB_DSP   = 0x0321u,
    CW_KEY_FUNC      = 0x0322u,
    CW_KEY_MAIN_DSP  = 0x0323u,
};

/* V3.0.1 encoder IDs for k->input.poll_encoder / encoder_claim */
enum cw_encoder_id {
    CW_ENC_MAIN_DIAL = 0u, /* Main VFO-A (unclaimed -> stock radio tunes) */
    CW_ENC_SUB_DIAL  = 1u, /* Left SUB DIAL (claimed -> UI focus / nav) */
    CW_ENC_SUB_DSP   = 2u, /* Left SUB DSP (claimed -> AUX span / edit) */
    CW_ENC_FUNC      = 3u, /* Right FUNC (unclaimed -> stock) */
    CW_ENC_MAIN_DSP  = 4u, /* Right MAIN DSP / AF VOL (unclaimed -> stock) */
};

/* Synthesized touch actions passed to cw_ui_handle_touch */
enum cw_touch_action {
    CW_TOUCH_UP   = 0u,
    CW_TOUCH_DOWN = 1u,
    CW_TOUCH_MOVE = 2u,
    CW_TOUCH_TAP  = 3u,
};

/* FSX V3.0.1 AA font sizes for k->gfx.draw_text_aa / measure_text_aa */
enum cw_font_size_id {
    CW_FONT_SMALL  = 0u, /* 14 px */
    CW_FONT_MEDIUM = 1u, /* 18 px */
    CW_FONT_LARGE  = 2u, /* 42 px */
};

/* RTOS & buffer sizing */
enum {
    CW_AUD_STACK_BYTES = 8u * 1024u,
    CW_DEC_STACK_BYTES = 24u * 1024u,
    CW_RX_RING_CAP     = 8192u, /* 512 ms @ 16 kHz (bounds worst-case audio backlog) */
    CW_RX_RING_MASK    = CW_RX_RING_CAP - 1u,

    CW_AUD_FLG_TX      = 1u << 0,
    CW_AUD_FLG_STOP    = 1u << 1,

    CW_DEC_FLG_DATA    = 1u << 0,
    CW_DEC_FLG_RESET   = 1u << 1,
    CW_DEC_FLG_STOP    = 1u << 2,

    CW_WF_BINS         = 256u, /* AF FFT bins 0..255 (~0..3000 Hz) */
    CW_AF_WF_MAX_W     = 224u, /* Max AF waterfall columns stored in ring */
    CW_RF_WF_MAX_W     = 224u, /* Max RF waterfall columns stored in ring */
    CW_RF_WF_H         = 346u, /* RF waterfall vertical resolution (1:1 with PLOT_H, row 0 = +span/2) */
    CW_BLIT_STRIP_W    = 256u, /* Cacheable RGB565 blit scratch width */
    CW_BLIT_STRIP_H    = 32u,  /* Cacheable RGB565 blit scratch rows */

    CW_TX_MAX_CHARS    = 44u,
    CW_TX_VISIBLE_COLS = 26u,
    CW_MAX_SLOTS       = 4u,
    CW_TEXT_CAP        = 160u,
    CW_HIST_COLS       = 25u,
    CW_LIVE_COLS       = 27u,

    CW_PAUSE_ON_OVERFLOW_MS = 2500u,
    CW_MARQUEE_STEP_MS      = 220u,
    CW_SLOT_STALE_MS        = 45000u,
    CW_SLOT_MIN_DWELL_MS    = 4000u,
    CW_RF_SPAN_COUNT        = 5u, /* 5k, 10k, 20k, 50k, 100k */
    CW_WPM_PRESET_COUNT     = 6u, /* 12, 15, 18, 20, 24, 28 */
};

enum cw_view_mode {
    CW_VIEW_DUAL  = 0, /* Dual vertical RF waterfall + compact 3k AF waterfall */
    CW_VIEW_RF    = 1, /* Full-width vertical RF waterfall + RF spectrum + CH rail */
    CW_VIEW_COUNT = 2,
};

enum cw_focus_id {
    CW_FOC_VIEW = 0,
    CW_FOC_SPAN,
    CW_FOC_SNAP,
    CW_FOC_GAIN,
    CW_FOC_SETTINGS,
    CW_FOC_CH1,
    CW_FOC_CH2,
    CW_FOC_CH3,
    CW_FOC_CH4,
    CW_FOC_TX_WPM,
    CW_FOC_TX_TONE,
    CW_FOC_TX_CQ,
    CW_FOC_TX_599,
    CW_FOC_TX_73,
    CW_FOC_TX_BOX,
    CW_FOC_SK_BACK,
    CW_FOC_SK_QSY,
    CW_FOC_SK_HOLD,
    CW_FOC_SK_CLEAR,
    CW_FOC_SK_SEND,
    CW_FOC_SK_SAVE,
    CW_FOC_COUNT
};

enum cw_settings_item {
    CW_SET_VIEW = 0,
    CW_SET_SPAN,
    CW_SET_SNAP,
    CW_SET_GAIN,
    CW_SET_FILTER,
    CW_SET_APF,
    CW_SET_TX_WPM,
    CW_SET_TX_FOLLOW,
    CW_SET_TX_TONE,
    CW_SET_SCREENSHOT,
    CW_SET_CLOSE,
    CW_SET_COUNT
};

enum cw_popup_id {
    CW_POPUP_NONE     = 0,
    CW_POPUP_RADIO    = 1,
    CW_POPUP_CLOCK    = 2,
    CW_POPUP_SETTINGS = 3,
};

enum cw_tx_state {
    CW_TX_IDLE     = 0,
    CW_TX_HW_CW    = 1,
    CW_TX_STREAM   = 2,
    CW_TX_DRAINING = 3,
};

enum cw_tx_seg {
    CW_TX_SEG_LEAD  = 0,
    CW_TX_SEG_MARK  = 1,
    CW_TX_SEG_INTRA = 2,
    CW_TX_SEG_CHAR  = 3,
    CW_TX_SEG_WORD  = 4,
    CW_TX_SEG_TAIL  = 5,
};

/* Localized toast message IDs formatted by cw_ui_format_toast() */
enum cw_toast_id {
    CW_TOAST_NONE = 0,
    CW_TOAST_AF_ONLY,
    CW_TOAST_VIEW_DUAL,
    CW_TOAST_VIEW_RF,
    CW_TOAST_RF_SPAN,       /* arg = span_idx */
    CW_TOAST_SNAP_ON,
    CW_TOAST_SNAP_OFF,
    CW_TOAST_FILTER_HZ,     /* arg = filter_hz */
    CW_TOAST_APF_ON,
    CW_TOAST_APF_OFF,
    CW_TOAST_QSY_HZ,        /* arg = freq_hz / 10 (10 Hz units) */
    CW_TOAST_NO_CH,
    CW_TOAST_NO_LINK,
    CW_TOAST_ENTER_MSG,
    CW_TOAST_TX_INHIBITED,
    CW_TOAST_CW_BUSY,
    CW_TOAST_HW_CW_TX,
    CW_TOAST_TX_UNAVAIL,
    CW_TOAST_TX_DENIED,
    CW_TOAST_AUDIO_CW_TX,
    CW_TOAST_TX_ABORTED,
    CW_TOAST_TX_DONE,
    CW_TOAST_TX_FAULT_SWR,
    CW_TOAST_TX_FAULT,
    CW_TOAST_TX_TIMEOUT,
    CW_TOAST_SD_ERR,
    CW_TOAST_SAVED_LOG,
    CW_TOAST_NO_TEXT,
    CW_TOAST_SCREENSHOT_OK,
    CW_TOAST_SCREENSHOT_ERR,
    CW_TOAST_ZB_NO_SIG,
    CW_TOAST_COUNT
};

struct cw_config {
    uint32_t magic;
    uint16_t tx_tone_hz;
    uint8_t  tx_wpm_idx;
    uint8_t  tx_follow_ch;
    uint8_t  gain_mode;
    uint8_t  view_mode;      /* enum cw_view_mode (default CW_VIEW_DUAL) */
    uint8_t  rf_span_idx;    /* 0..4 => 5k, 10k, 20k, 50k, 100k */
    uint8_t  rf_snap;        /* 0/1 peak snap on RF touch */
    char     tx_text[CW_TX_MAX_CHARS + 1];
};

struct cw_ui_slot {
    uint64_t vfo_hz;
    uint32_t ch_id;
    uint32_t last_drop_cols;
    uint32_t last_update_ms;
    uint32_t assigned_ms;
    uint32_t pause_until_ms;
    uint32_t last_scroll_ms;
    uint16_t hz;
    uint8_t  wpm;
    uint8_t  active;
    uint8_t  live_key;
    uint8_t  rtc_h;
    uint8_t  rtc_m;
    uint8_t  rtc_s;
    uint8_t  has_rtc;
    uint8_t  text_len;
    uint8_t  split_pos;
    uint8_t  scroll_off;
    char     text[CW_TEXT_CAP];
};

struct cw_app {
    const fsx_v3_ctx        *k;
    uint32_t                 lang;           /* FSX_V3_LANG_ZH or FSX_V3_LANG_EN */
    uint32_t                 fb_addr;        /* Current frame's backbuffer handle */

    /* Runtime capability & platform flags */
    uint8_t                  is_zh;          /* 1 = ZH, 0 = EN */
    uint8_t                  has_scope;      /* k->scope available */
    uint8_t                  has_audio_ring; /* k->audio.rx_ring_enable/rx_read available */
    uint8_t                  has_radio_ctrl; /* FSX_V3_CAP_RADIO_CONTROL */
    uint8_t                  has_cat_rpc;    /* FSX_V3_CAP_CAT_RPC */
    uint8_t                  has_hw_cw;      /* FSX_V3_CAP_CW */
    uint8_t                  has_audio_tx;   /* FSX_V3_CAP_TX */
    uint8_t                  has_rtos_tasks; /* FSX_V3_CAP_RTOS_TASKS */
    uint8_t                  has_rtos_sync;  /* FSX_V3_CAP_RTOS_SYNC */

    /* Active display & radio filter settings */
    volatile uint8_t         view_mode;      /* enum cw_view_mode (atomic for cw-dec) */
    uint8_t                  rf_span_idx;
    uint8_t                  rf_snap;
    uint8_t                  apf_on;
    uint8_t                  apf_vfo;
    uint8_t                  cfg_dirty;
    uint16_t                 filter_hz;

    /* CAT init/restore tracking */
    uint8_t                  cat_init_done;
    uint8_t                  cat_init_retries;
    uint8_t                  orig_scope_valid;
    uint8_t                  orig_scope_got_span;
    uint8_t                  orig_scope_got_mode;
    uint8_t                  orig_scope_span;
    uint8_t                  orig_scope_mode;
    uint32_t                 cat_init_next_ms;

    /* Cached radio telemetry snapshot (updated every frame) */
    fsx_v3_radio_state_ex_t  radio;
    uint8_t                  radio_valid;
    volatile uint8_t         radio_is_tx;

    /* RTOS handles & stack leases */
    fsx_v3_flg_t             aud_flg;
    fsx_v3_flg_t             dec_flg;
    fsx_v3_sem_t             state_sem;
    fsx_v3_task_t            aud_task;
    fsx_v3_task_t            dec_task;
    uint32_t                 aud_stack_lease;
    uint32_t                 dec_stack_lease;

    volatile int             stop_req;
    uint8_t                  running;
    volatile uint8_t         ui_dirty;

    struct cw_config         cfg;
    struct cw_skimmer       *sk;
    struct cw_ui_slot        slots[CW_MAX_SLOTS];

    /* Audio ring between audio task and decode task */
    int16_t                 *rx_ring;
    volatile uint32_t        rx_wr;
    volatile uint32_t        rx_rd;
    int16_t                  aud_rx_tmp[1024];
    int16_t                  dec_rx_tmp[512];
    int16_t                  tx_pcm_tmp[512];

    /* Audio FFT waterfall (column-major: CW_AF_WF_MAX_W x CW_WF_BINS) */
    uint8_t                 *wf_ring;
    uint16_t                 wf_lut[256];
    uint8_t                  spec_live[CW_WF_BINS];
    uint32_t                 wf_head;
    volatile uint32_t        af_wf_gen;
    volatile uint32_t        rx_frames;

    /* Vertical RF waterfall (UI-thread owned, column-major: CW_RF_WF_MAX_W x CW_RF_WF_H) */
    uint8_t                 *rf_wf_ring;
    uint64_t                 rf_col_vfo[CW_RF_WF_MAX_W];
    uint8_t                  rf_spec_live[CW_RF_WF_H];
    uint8_t                  rf_raw_bins[FSX_V3_SCOPE_BINS];
    uint64_t                 rf_raw_vfo_hz;
    uint64_t                 rf_spec_vfo_hz;
    uint8_t                  rf_raw_valid;
    uint32_t                 rf_wf_head;
    uint32_t                 rf_wf_gen;
    volatile uint32_t        rf_frames;
    uint64_t                 rf_last_vfo_hz;
    fsx_v3_scope_frame_t     scope_tmp; /* off-stack scratch (828 B) */

    /* Per-channel real character timestamp & VFO tracking (for stable slot scoring) */
    uint32_t                 ch_last_id[CW_SKIMMER_MAX_CH];
    int32_t                  ch_last_char_frame[CW_SKIMMER_MAX_CH];
    uint32_t                 ch_last_update_ms[CW_SKIMMER_MAX_CH];
    uint64_t                 ch_vfo_hz[CW_SKIMMER_MAX_CH];
    uint8_t                  ch_rtc_h[CW_SKIMMER_MAX_CH];
    uint8_t                  ch_rtc_m[CW_SKIMMER_MAX_CH];
    uint8_t                  ch_rtc_s[CW_SKIMMER_MAX_CH];
    uint8_t                  ch_has_rtc[CW_SKIMMER_MAX_CH];

    /* Cacheable RGB565 strip scratch buffer for fast blit_rect */
    uint16_t                *blit_buf; /* CW_BLIT_STRIP_W * CW_BLIT_STRIP_H */

    /* Runtime flags & meters */
    volatile uint8_t         hold;
    volatile uint8_t         gain_mode;
    volatile uint8_t         reset_req;
    volatile uint16_t        pref_hz_req;
    volatile uint8_t         pref_hz_dirty;

    uint16_t                 rx_peak;
    volatile uint8_t         af_smooth_px;
    volatile uint8_t         af_peak_px;
    uint8_t                  key_glow[CW_MAX_SLOTS];
    uint8_t                  snr_px[CW_MAX_SLOTS];

    /* TX generator state */
    float                    tx_phase_rad;
    uint32_t                 tx_start_ms;
    uint32_t                 tx_wait_until_ms;
    uint32_t                 tx_el_pos;
    uint32_t                 tx_el_len;
    volatile uint32_t        tx_done_samples;
    volatile uint32_t        tx_written_samples;
    uint32_t                 tx_total_samples;
    uint16_t                 tx_active_hz;
    uint16_t                 tx_pcm_off;
    uint16_t                 tx_pcm_rem;
    volatile uint8_t         tx_state;
    uint8_t                  tx_seg;
    volatile uint8_t         tx_char_idx;
    uint8_t                  tx_pat_idx;
    uint8_t                  tx_total_chars;
    volatile uint8_t         tx_stream_done;
    uint8_t                  hw_cw_ever_used;
    char                     tx_send_buf[CW_TX_MAX_CHARS + 1];

    uint64_t                 last_vfo_hz;      /* Owned exclusively by cw-dec after init */
    volatile uint16_t        last_pitch_hz;
    uint16_t                 last_eff_pref_hz; /* Owned exclusively by cw-dec after init */
    uint8_t                  last_mode;        /* Owned exclusively by cw-dec after init */
    uint8_t                  selected_slot;

    /* Touch debouncing state */
    uint8_t                  touch_down;
    int32_t                  touch_start_x;
    int32_t                  touch_start_y;
    int32_t                  touch_last_x;
    int32_t                  touch_last_y;

    /* Dual-axis encoder focus & modal state */
    uint8_t                  focus_id;           /* enum cw_focus_id */
    uint8_t                  kb_focus_idx;       /* 0..52 inside keyboard modal */
    uint8_t                  popup_id;           /* enum cw_popup_id (0=NONE, 1=RADIO, 2=CLOCK, 3=SETTINGS) */
    uint8_t                  popup_focus;        /* focused row/item inside active popup */
    uint8_t                  settings_open;      /* mirror: 1 when popup_id == CW_POPUP_SETTINGS */
    uint8_t                  settings_focus_idx; /* enum cw_settings_item */

    uint32_t                 last_draw_ms;
    uint32_t                 last_anim_ms;
    uint32_t                 last_tx_draw_ms;

    uint8_t                  kb_open;
    char                     kb_buf[CW_TX_MAX_CHARS + 1];

    char                     toast_msg[64];
    uint32_t                 toast_until_ms;
};

extern const fsx_v3_ctx *K;
extern struct cw_app *S;

/* ---- Freestanding libc-free utility helpers (cw_v3_core.c) ---- */
void   cw_memset(void *dst, int val, size_t n);
void   cw_memcpy(void *dst, const void *src, size_t n);
size_t cw_strlen(const char *s);
int    cw_strcmp(const char *a, const char *b);
size_t cw_strlcpy(char *dst, const char *src, size_t cap);
int    cw_snprintf(char *dst, size_t cap, const char *fmt, ...);

/* ---- Core state locking & time helpers (cw_v3_core.c) ---- */
int      cw_app_lock(void);
void     cw_app_unlock(int locked);
uint32_t cw_app_now_ms(void);
void     cw_app_beep(uint32_t beep_type);
void     cw_app_refresh_radio(void);

/* ---- Core business logic API (cw_v3_core.c) ---- */
uint16_t    cw_morse_code_of(char c);
void        cw_sanitize_text(char *dst, const char *src, size_t cap);
uint16_t    cw_app_current_tx_hz(void);
uint32_t    cw_app_current_tx_wpm(void);
uint32_t    cw_app_rf_span_hz(uint8_t span_idx);
const char *cw_app_rf_span_label(uint8_t span_idx);
void        cw_app_set_view_mode(uint8_t mode);
void        cw_app_cycle_view_mode(void);
void        cw_app_set_rf_span_idx(uint8_t idx, int show_toast);
void        cw_app_step_rf_span(int delta);
void        cw_app_toggle_rf_snap(void);
void        cw_app_step_gain_mode(int delta);
void        cw_app_step_tx_wpm(int delta);
void        cw_app_step_tx_tone(int delta_hz);
void        cw_app_toggle_tx_follow(void);
int         cw_app_set_filter_bw_hz(uint16_t target_hz, int show_toast);
void        cw_app_step_filter_bw(int delta);
void        cw_app_toggle_apf(void);
void        cw_app_save_cfg(void);
int         cw_app_rf_row_offset(uint64_t cur_vfo_hz, uint64_t col_vfo_hz, uint32_t span_hz);
void        cw_app_set_radio_mode(uint8_t mode);
void        cw_app_step_tx_power(int delta_watts);
void        cw_app_adjust_utc_ms(int32_t delta_ms);
int         cw_app_get_utc_hms(uint8_t *h, uint8_t *m, uint8_t *s);
void        cw_app_rf_qsy_at_row(int row, int total_rows);
void        cw_app_zerobeat_qsy(void);
int         cw_app_zerobeat_delta_hz(int *out_has_sig);
void        cw_app_set_macro_cq(void);
void        cw_app_toast(const char *msg, uint32_t duration_ms);
void        cw_app_toast_id(uint8_t toast_id, uint32_t arg, uint32_t duration_ms);
void        cw_app_request_discontinuity(void);
void        cw_app_request_preferred_hz(uint16_t hz);
void        cw_app_handle_qsy(void);
void        cw_app_handle_hold(void);
void        cw_app_handle_clear(void);
void        cw_app_handle_send(void);
void        cw_app_abort_tx(int show_toast);
void        cw_app_handle_save_txt(void);
void        cw_app_request_screenshot(void);
void        cw_app_request_exit(void);

/* ---- UI contract implemented by cw_v3_ui.c (@cw-ui) ---- */
void cw_ui_init_tables(struct cw_app *app);
void cw_ui_invalidate_all(void);
void cw_ui_invalidate_topbar(void);
void cw_ui_draw_frame(struct cw_app *app, uint32_t fb);
void cw_ui_draw_frame_full(struct cw_app *app, uint32_t fb);
void cw_ui_open_kb(void);
void cw_ui_open_settings(void);
void cw_ui_close_modals(void);
int  cw_ui_handle_back(void); /* Returns 1 if a modal/KB was closed, 0 for core to abort TX / exit */
int  cw_ui_handle_touch(uint8_t act, int x, int y);
void cw_ui_focus_step(int delta);
void cw_ui_focus_activate(void);
void cw_ui_aux_step(int delta);
void cw_ui_aux_click(void);
void cw_ui_format_toast(uint8_t toast_id, uint32_t arg, char *out, size_t cap);

#ifdef __cplusplus
}
#endif

#endif /* FSX_CW_V3_APP_H */

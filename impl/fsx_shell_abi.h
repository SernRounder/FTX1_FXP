#ifndef FSX_SHELL_ABI_H
#define FSX_SHELL_ABI_H

#include <stddef.h>
#include <stdint.h>

#include "fsx_api.h"
#include "fsx_v3_font.h"
#include "fsx_v3_format.h"
#include "fsx_tx.h"

#define DISPLAY_W 800u
#define DISPLAY_H 480u
#define FB_BYTES  0xBB800u

/* Non-zero near-black palette to avoid VDC50 GR1/GR2 chroma-key 0x0000 */
#define COLOR_TRANSPARENT 0x0000u
#define COLOR_BG_TOP      0x0842u
#define COLOR_BG_BOT      0x10A4u
#define COLOR_BAR         0x18E4u
#define COLOR_CARD        0x1948u
#define COLOR_CARD_HI     0x2988u
#define COLOR_WHITE       0xFFFFu
#define COLOR_MUTED       0x9CF3u
#define COLOR_GREEN       0x07E0u
#define COLOR_RED         0xF800u
#define COLOR_ORANGE      0xFC00u
#define COLOR_YELLOW      0xFFE0u
#define COLOR_CYAN        0x07FFu
#define COLOR_TEAL        0x055Au
/* Dark button fills: white labels stay readable on the radio panel. */
#define COLOR_ACCENT      0x4D1Fu /* selection, active page dot */
#define COLOR_SURFACE     0x21ABu /* selected card, page panels */
#define COLOR_SOFT_TEXT   0xC67Bu
#define COLOR_BTN_GREEN   0x0200u
#define COLOR_BTN_PRIMARY 0x1A77u
#define COLOR_BTN_NEUTRAL 0x320Bu
#define COLOR_BTN_RED     0x78E5u
/* Shell text size: the 14 px font drawn at twice its size (28 px). */
#define SH_TEXT_UI        3u

#define TICK_DELAY 1
#define PMCCNTR_HZ 5879110u
#define PMCCNTR_TICK_HZ 100u
#define PMCCNTR_TICK_CYCLES (PMCCNTR_HZ / PMCCNTR_TICK_HZ)

/* Stock DISPLAY addresses */
#define FAT_MOUNT_FLAGS     0x607C0078u
#define POWON_STATE         0x608A9348u
#define GR1_SHADOW_PTR      0x60939E80u
#define GR2_SHADOW_PTR      0x60939E90u
#define GR1_FLM_RD          0xFCFF7D04u
#define GR1_FLM2            0xFCFF7D0Cu
#define GR2_FLM_RD          0xFCFF7704u
#define GR2_FLM2            0xFCFF770Cu

/* Stock MiSPO NORTi FAT APIs (all ARM A32, drive 'I') */
#define FAT_FOPEN           0x6046995Cu
#define FAT_FREAD           0x6046A8F8u
#define FAT_FWRITE          0x6046B51Cu
#define FAT_FSEEK           0x6046B5F0u
#define FAT_FTELL           0x6046B660u
#define FAT_FFLUSH          0x6046CC1Cu
#define FAT_FCLOSE          0x60469E90u
#define FAT_OPENDIR         0x60475148u
#define FAT_READDIR         0x60475784u
#define FAT_CLOSEDIR        0x604751F0u
#define FAT_MKDIR           0x60474C24u
#define FAT_REMOVE          0x6046C080u
#define FAT_RENAME          0x6046BCB8u
#define FAT_MOVE            0x60473914u

/* Stock ARMv7-A cache maintenance helpers (A32) */
#define CACHE_CLEAN_DCACHE  0x60402FA8u
#define CACHE_INV_DCACHE    0x60403000u
#define CACHE_INV_ICACHE    0x60402EFCu

/* Framebuffers */
#define FB0_ADDR 0x60000000u
#define FB1_ADDR 0x600BB800u
#define FB2_ADDR 0x60177000u
#define FB3_ADDR 0x60232800u
#define FB4_ADDR 0x602EE000u

/* B1 layout */
#define OFFSCREEN_B0_ADDR   FXA_LOAD_ADDR
#define B1_START            0x608C478Cu
#define MAX_PLUGINS         40u
#define ICON_CACHE_SLOTS    10u
#define ICONS_PER_PAGE      10u
#define DESKTOP_COLS        5u
#define DESKTOP_ROWS        2u
#define DESKTOP_SLOTS       (DESKTOP_COLS * DESKTOP_ROWS)
#define FIRST_PAGE_APPS     (DESKTOP_SLOTS - 1u)
#define FSX_LAUNCH_ABOUT    0xFFFFFFFFu
#define ICON_RGB_CACHE_ADDR B1_START
#define ICON_A8_CACHE_ADDR  (B1_START + ICON_CACHE_SLOTS * 8192u)
#define FONT_ATLAS_ADDR     (B1_START + ICON_CACHE_SLOTS * 12288u)
#define FONT_ATLAS_MAX      FSX_FONT_WORKSPACE_BYTES
#define B1_POOL_START       (FONT_ATLAS_ADDR + FONT_ATLAS_MAX)
#define FSX_STACK_BOTTOM    0x6091C780u
#define FSX_STACK_TOP       0x60924780u
#define B1_POOL_SIZE        (FSX_STACK_BOTTOM - B1_POOL_START)
#define B1_PLUGIN_STAGING_START B1_POOL_START
#define B1_PLUGIN_STAGING_SIZE  (FSX_V3_MODULE_LOAD_ADDR - B1_POOL_START)

#define CAPTURE_TOAST_X     200u
#define CAPTURE_TOAST_Y     4u
#define CAPTURE_TOAST_W     400u
#define CAPTURE_TOAST_H     36u
#define CAPTURE_TOAST_SAVE_ADDR FB2_ADDR
#define CAPTURE_TOAST_SAVE_BYTES (CAPTURE_TOAST_W * CAPTURE_TOAST_H * 2u)

#define FB_SRC_NONE     0u
#define FB_SRC_SHADOW   1u
#define FB_SRC_FLM2     2u
#define FB_SRC_FALLBACK 3u

typedef struct {
    uint32_t magic;
    uint32_t gr1_front;
    uint32_t gr1_back;
    uint32_t gr1_src;
    uint32_t gr2_frame;
    uint32_t gr2_src;
    uint32_t entry_cpsr;
    uint32_t seconds;
    uint32_t loops;
    uint32_t flip_count;
    uint32_t flip_last_rc;
    uint32_t cycle_last;
    uint32_t cycle_accum;
    uint32_t draw_cycle;
    uint32_t last_render_ticks;
    uint32_t last_render_us;
    uint32_t last_fps;
    uint32_t vfp_enabled;
    uint32_t vfp_fpsid;
    uint32_t stack_ok;
    uint32_t exit_requested;
    uint32_t rescan_requested;
    uint32_t launch_idx;
    uint32_t plugin_count;
    uint32_t rejected_count;
    uint32_t num_pages;
    uint32_t cur_page;
    int32_t  pressed_slot;
    int32_t  down_slot;
    uint32_t down_btn;
    uint32_t touch_down;
    int32_t  last_x;
    int32_t  last_y;
    uint32_t sd_mounted;
    uint32_t sd_status_code; /* 0=OK, 1=unmounted, 2=busy/retry, 3=empty, 4=load err */
    uint32_t splash_fallback;
    uint32_t splash_result;     /* 0=SD ok, 1=builtin fallback */
    uint32_t font_atlas_ok;
    uint32_t last_radio_sig;
    uint32_t last_powon_sig;
    uint32_t gr1_synced;
    uint32_t pwr_armed;
    uint32_t pwr_last_sig;
    uint32_t pwr_silent_ticks;
    uint32_t pwr_arm_ticks;
    uint32_t in_poweroff;
    uint32_t active_plugin_footprint;
    uint32_t radio_cache_valid;
    uint32_t last_radio_opcode;
    uint32_t wait_result;
    uint32_t touch_count;
    uint32_t touch_x;
    uint32_t touch_y;
    int32_t  touch_cal_x;
    int32_t  touch_cal_y;
    int32_t  touch_pre_x;
    int32_t  touch_pre_y;
    uint32_t touch_raw_ev;
    uint32_t uptime_ticks;
    uint32_t main_msg_count;
    uint32_t last_main_sig;
    uint32_t pool_ok;
    uint32_t pwr_release_wait_ticks;
    uint32_t pwr_release_timeout;
    uint32_t pwr_release_last_level;
    uint32_t key_mask;
    uint32_t last_key;
    uint32_t swap_ready;
    uint32_t swap_busy;
    uint32_t return_radio_requested;
    uint32_t swap_save_ms;
    uint32_t swap_restore_ms;
    uint32_t in_anim;
    uint32_t in_plugin;
    uint32_t last_launch_idx;
    uint32_t capture_count;
    char     status_msg[48];
    char     reject_msg[64];
    char     splash_msg[48];
    char     about_sfl_hash[65];
    char     line[112];
    uint32_t desktop_visible;
} fsx_state_t;

typedef char fsx_state_plugin_count_off[(offsetof(fsx_state_t, plugin_count) == 0x5Cu) ? 1 : -1];
typedef char fsx_state_rejected_count_off[(offsetof(fsx_state_t, rejected_count) == 0x60u) ? 1 : -1];
typedef char fsx_state_cur_page_off[(offsetof(fsx_state_t, cur_page) == 0x68u) ? 1 : -1];
typedef char fsx_state_sd_status_off[(offsetof(fsx_state_t, sd_status_code) == 0x88u) ? 1 : -1];
typedef char fsx_state_footprint_off[(offsetof(fsx_state_t, active_plugin_footprint) == 0xB8u) ? 1 : -1];
typedef char fsx_state_swap_busy_off[(offsetof(fsx_state_t, swap_busy) == 0x110u) ? 1 : -1];
typedef char fsx_state_in_anim_off[(offsetof(fsx_state_t, in_anim) == 0x120u) ? 1 : -1];
typedef char fsx_state_in_plugin_off[(offsetof(fsx_state_t, in_plugin) == 0x124u) ? 1 : -1];
typedef char fsx_state_status_msg_off[(offsetof(fsx_state_t, status_msg) == 0x130u) ? 1 : -1];
typedef char fsx_state_reject_msg_off[(offsetof(fsx_state_t, reject_msg) == 0x160u) ? 1 : -1];

typedef struct {
    uint32_t struct_size;
    volatile fsx_state_t *fsx;
    volatile uint32_t *anim_io_mode;
    volatile uint32_t *lang_platform;
    volatile uint32_t *lang_plugin;
    volatile uint32_t *lang_mismatch;
    volatile uint32_t *lang_marker_valid;
    volatile uint32_t *single_layer;
    volatile uint32_t *fallback_active;
    volatile uint32_t *enc_claim_mask;
    volatile int32_t *enc_accum;
    volatile uint32_t *back_pressed;
    volatile uint32_t *back_pending;
    volatile uint32_t *back_grace_ticks;
    volatile uint32_t *key_ring_head;
    volatile uint32_t *key_ring_tail;
    volatile uint32_t *pwr_events;
    volatile uint32_t *capture_pending;
    volatile uint32_t *capture_deferred_shown;
    volatile uint32_t *capture_toast_ticks;
    volatile uint32_t *capture_toast_saved;
    volatile uint32_t *capture_toast_fb;
    volatile uint32_t *capture_toast_flip;
    volatile uint32_t *capture_next_id;
    volatile uint32_t *v3_app_active;
    volatile uint32_t *v3_canvas_acquired;
    volatile uint32_t *launcher_font_prepared;
    int32_t *kernel_task_ids;
    int32_t *kernel_sem_id;
    fsx_v3_font_service_t **font_service_ptr;
    const fsx_v3_module_header_t *module_header;
    volatile uint32_t *module_loaded;
    fsx_api_t *legacy_api;
    char *active_app_filename;
    uint32_t *cached_icon_count;

    void (*delay_ticks)(int32_t ticks);
    void (*pool_reset)(void);
    uint32_t (*pool_avail)(void);
    uint32_t (*check_canary)(void);
    uint32_t (*get_radio_state)(fsx_radio_state_t *out);
    uint32_t (*poll_touch_raw)(int32_t *x, int32_t *y);
    void (*drain_initial_touch)(void);
    uint32_t (*poll_keys)(uint16_t *last_key);
    int32_t (*poll_encoder)(uint32_t id);
    uint32_t (*pmccntr_read)(void);
    uint32_t (*sd_is_mounted)(void);
    uint32_t (*has_active_write_fd)(void);
    uint32_t (*close_all_plugin_fds)(void);
    void (*audiocap_disarm)(void);
    void (*init_stack_canary)(void);
    void (*present_buffer_ex)(uint32_t src_addr, uint32_t y, uint32_t height, uint32_t sync_gr1);
    uint32_t (*get_back_fb)(void);
    void (*fill_rect)(uint32_t frame, uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint16_t color);
    void (*blit_rect)(uint32_t dst_fb, const uint16_t *src, uint32_t dst_x, uint32_t dst_y,
                      uint32_t w, uint32_t h, uint32_t src_stride_px);
    int32_t (*v3_present_canvas)(uint32_t y, uint32_t height);
    int32_t (*v3_screenshot_request)(void);
    void (*load_sd_font_atlas)(void);
    void (*append_fsx_log)(const char *level, const char *code, const char *subsys,
                           const char *target, const char *detail);
    void (*swap_restore_and_return_to_root)(uint32_t from_poweroff);
    void (*render_exit_and_shutdown)(void);
    uint32_t (*crc32_ieee)(const uint8_t *data, uint32_t size);
    uint32_t (*crc32_update)(uint32_t crc, const uint8_t *data, uint32_t size);
    const fsx_tx_host_ops_t *tx_ops;
    /* V3.0.1 host bridge extensions */
    int32_t *kernel_flg_ids;
    int32_t *kernel_sem_ids;
    void    *vfp_state;
    volatile uint32_t *back_mode;
    volatile uint32_t *key_passthrough_mask;
    uint32_t (*set_back_mode)(uint32_t mode);
    uint32_t (*set_key_passthrough)(uint32_t mask);
    int32_t  (*sd_mkdir)(const char *path);
    int32_t  (*sd_remove)(const char *path);
    int32_t  (*sd_rename)(const char *old_path, const char *new_path);
    int32_t  (*sd_ftell)(void *fp);
    uint32_t (*get_radio_update_ms)(void);
    uint32_t (*get_radio_live_valid)(void);
    int32_t  (*sd_rmdir)(const char *path);
    void     (*heartbeat_tick)(void);
    int32_t  (*sd_move)(const char *old_path, const char *new_path);
} fsx_shell_host_t;

typedef struct {
    uint32_t struct_size;
    void (*desktop_main)(void);
    void (*desktop_reenter)(void *unused);
    void (*handle_pending_capture)(void);
    void (*clear_capture_toast)(void);
    void (*draw_ascii_scale)(uint32_t fb, int32_t x, int32_t y,
                             uint8_t ch, uint16_t color, uint32_t scale);
    void (*fill_grad_v)(uint32_t fb, uint32_t x, uint32_t y,
                        uint32_t w, uint32_t h, uint16_t top_c, uint16_t bot_c);
    void (*fill_rrect_aa)(uint32_t fb, int32_t x, int32_t y,
                          int32_t w, int32_t h, int32_t r,
                          uint16_t color, uint8_t alpha);
    void (*fill_circle_aa)(uint32_t fb, int32_t cx_q8, int32_t cy_q8,
                           int32_t r_q8, uint16_t color, uint8_t alpha);
    void (*draw_utf8_scale)(uint32_t fb, int32_t x, int32_t y,
                            const char *utf8, uint16_t color, uint32_t scale);
    void (*frosted_rrect)(uint32_t fb, int32_t x, int32_t y,
                          int32_t w, int32_t h, int32_t r,
                          uint16_t tint, uint8_t alpha);
    void (*draw_utf8)(uint32_t fb, uint32_t x, uint32_t y,
                      const char *utf8, uint16_t color);
    void (*draw_text_aa)(uint32_t fb, int32_t x, int32_t y,
                         const char *utf8, uint16_t color, uint32_t size_id);
    uint32_t (*measure_text_aa)(const char *utf8, uint32_t size_id);
    void (*cancel_io)(void);
} fsx_shell_service_t;

fsx_shell_service_t *fsx_v3_get_shell_service(const fsx_shell_host_t *host);

#endif

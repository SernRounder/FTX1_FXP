#include <stdint.h>
#include "fsx_api.h"
#include "fsx_v3_font.h"
#include "fsx_v3_format.h"
#include "fsx_v3_module.h"
#include "fsx_shell_abi.h"
#include "fsx_tx.h"

#ifndef FSX_DLY_TSK
#define FSX_DLY_TSK 0x604797C8u
#endif

#define FSX_AUX    __attribute__((noinline))
#define FSX_EXT    __attribute__((noinline))
#define FSX_COLD   __attribute__((noinline, section(".second_code")))
#define FSX_COLD_EXT __attribute__((noinline, section(".second_code_ext")))
#define FSX_COLD_RODATA __attribute__((section(".second_rodata")))
#define FSX_COLD_EXT_RODATA __attribute__((section(".second_rodata_ext")))
#define FSX_DATA   __attribute__((used, section(".stub_data_ext")))
#define FSX_RODATA
#define CALL(type, address) ((type)(uintptr_t)(address))

#ifndef FSX_V3_MODULE_FILE_CRC
#define FSX_V3_MODULE_FILE_CRC 0u
#endif
#ifndef FSX_V3_FONT_SERVICE_OFFSET
#define FSX_V3_FONT_SERVICE_OFFSET 0u
#endif
#ifndef FSX_V3_SHELL_SERVICE_OFFSET
#define FSX_V3_SHELL_SERVICE_OFFSET 0u
#endif
#ifndef FSX_BUILD_DATE
#define FSX_BUILD_DATE "v3"
#endif
#ifndef FSX_SWAP_LEAN
#define FSX_SWAP_LEAN 1
#endif
#if FSX_SWAP_LEAN != 0 && FSX_SWAP_LEAN != 1
#error "FSX_SWAP_LEAN must be 0 or 1"
#endif

uint32_t fsx_v3_expected_module_crc FSX_DATA = FSX_V3_MODULE_FILE_CRC;
int32_t fsx_v3_kernel_task_ids[4] FSX_DATA = {0, 0, 0, 0};
int32_t fsx_v3_kernel_sem_id FSX_DATA = 0;
int32_t fsx_v3_kernel_flg_ids[4] FSX_DATA = {0, 0, 0, 0};
int32_t fsx_v3_kernel_sem_ids[4] FSX_DATA = {0, 0, 0, 0};
fsx_vfp_state_t fsx_vfp_state FSX_DATA = { .magic = 0u };
uint32_t fsx_v3_app_active FSX_DATA = 0u;
static uint32_t fsx_v3_canvas_acquired FSX_DATA = 0u;

#ifndef FSX_LANG
#define FSX_LANG FSX_LANG_ZH
#endif
#if FSX_LANG != FSX_LANG_ZH && FSX_LANG != FSX_LANG_EN
#error "FSX_LANG must be FSX_LANG_ZH or FSX_LANG_EN"
#endif
volatile uint32_t fsx_lang_platform FSX_DATA = FSX_LANG;
volatile uint32_t fsx_lang_plugin FSX_DATA = FSX_LANG;
volatile uint32_t fsx_lang_mismatch FSX_DATA = 0u;
volatile uint32_t fsx_lang_marker_valid FSX_DATA = 0u;
volatile uint32_t fsx_single_layer FSX_DATA = 0u;
volatile uint32_t cold_expected_size FSX_DATA = 0u;
volatile uint32_t cold_expected_crc FSX_DATA = 0u;
volatile uint32_t cold_expected_ext_size FSX_DATA = 0u;
volatile uint32_t cold_expected_ext_crc FSX_DATA = 0u;

/* Stock DISPLAY addresses */
#define TOUCH_GET           0x604040E0u
#define TOUCH_CAL           0x60404C60u
#define TOUCH_ADC_X_ADDR    0x607C005Eu
#define TOUCH_ADC_Y_ADDR    0x607C0060u
#define TOUCH_RTOUCH_ADDR   0x607C0064u
#define KEY_SLOTS           0x607C01DEu
#define RETRY_ACTIVE_ADDR   0x607C02BDu
#define RETRY_COUNT_ADDR    0x607C02BFu
#define POWER_STATE_ADDR    0x607C02C4u
#define SNAPSHOT            0x608AE9E0u
#define SNAPSHOT_SIZE       0x313u
#define RADIO_INIT_BUF      0x60935BB4u
#define RADIO_PAGE_SIZE     0x13Au
#define SCOPE_MODE_OFFSET   0x22u
#define SCOPE_MODE_MASK     0xC0u
#define PANEL_BAND_Y0       146u /* ATT/IPO/DNF/AGC and filter-panel rows */
#define PANEL_BAND_OFFSET   (PANEL_BAND_Y0 * DISPLAY_W * sizeof(uint16_t))
#define SCOPE_BAND_Y0       215u
#define SCOPE_BAND_Y1       421u /* exclusive; keep the stock refresh margin */
#define SCOPE_BAND_ROW_BYTES (DISPLAY_W * sizeof(uint16_t))
#define SCOPE_BAND_OFFSET   (SCOPE_BAND_Y0 * SCOPE_BAND_ROW_BYTES)
#define SCOPE_BAND_BYTES    ((SCOPE_BAND_Y1 - SCOPE_BAND_Y0) * SCOPE_BAND_ROW_BYTES)
#define SCOPE_BAND_EXT_BYTES ((SCOPE_BAND_Y1 - PANEL_BAND_Y0) * SCOPE_BAND_ROW_BYTES)
#define UI_SCREEN_GUARD     0x60939942u
#define STOCK_GPIO_READ     0x604008ECu
#define STOCK_RTC_GET       0x604135D4u
#define STOCK_TZ_INDEX      0x607C01C4u

/* VDC50 shadow pointers, FLM registers & ChangeReadProcess */
#define VDC5_CHANGE_READ    0x60416C98u
#define VDC5_LAYER_ENABLE   0x60416CF8u
#define VDC5_LAYER_DISABLE  0x60416D3Cu
#define VDC5_COLOR_KEY      0x60417050u
#define STOCK_UI_DISPATCH   0x60441FF8u
#define STOCK_REDRAW_ENTRY  0x6044374Cu
#define STOCK_PAGE_REFRESH  0x604410D0u
#define STOCK_SCALE_REFRESH 0x60424914u

/* Stock reboot executor (0x6041445C) & stock DISPLAY power-off executor (0x60414468, called by 0x60415430) */
#define STOCK_SHUTDOWN_EXEC 0x6041445Cu
#define STOCK_POWEROFF_EXEC 0x60414468u

/* Cacheable Write-Back Memory Map (0x604-0x609) */
typedef char fsx_v3_module_after_staging[
    (FSX_V3_MODULE_LOAD_ADDR > B1_POOL_START) ? 1 : -1];
typedef char fsx_v3_module_ends_at_stack_bottom[
    (FSX_V3_MODULE_LOAD_ADDR + FSX_V3_MODULE_SLOT_BYTES == FSX_STACK_BOTTOM) ? 1 : -1];
typedef char fsx_v3_module_8b_aligned[
    ((FSX_V3_MODULE_LOAD_ADDR & 7u) == 0u) ? 1 : -1];
#define POOL_CANARY_WORDS   4u
#define A_TAIL_START        0x609EBE30u
#define A_TAIL_CANARY_ADDR  (0x60A00000u - POOL_CANARY_WORDS * 4u)  /* 0x609FFFF0 */
#define A_TAIL_POOL_ALIGN   64u /* Keep the staged cold extension cache-line aligned and read-only. */
#define POOL_GUARD_MAGIC    0x504F4F4Cu                             /* "POOL" */

#define B0_START            FXA_LOAD_ADDR
#define B0_SIZE             FXA_MAX_SIZE                            /* 786,432 B (768 KiB) */
#define B1_SIZE             0x00060000u                             /* 393,216 B (384 KiB) */
#define B1_ASYNC_BYTES      0x00057000u                             /* 356,352 B untouched until post-splash */
#define B1_STACK_SAVE_BYTES (B1_SIZE - B1_ASYNC_BYTES)              /* 36,864 B covering FSX stack + guard */
typedef char fsx_b1_async_before_stack[
    (B1_START + B1_ASYNC_BYTES <= FSX_STACK_BOTTOM) ? 1 : -1];
#define A_TAIL_SWAP_SIZE    (0x60A00000u - A_TAIL_START)            /* 82,384 B (80.45 KiB) */
#define SWAP_MAGIC_U32      0x50575346u                             /* "FSWP" */
#define SWAP_VERSION        2u
#define SWAP_MAX_REGIONS    8u
#define SWAP_REGION_ALL_MASK 0xFFu
#define SWAP_REGION_LEAN_MASK 0x03u /* B1 + B0 */
#define SWAP_HEADER_FLAGS_VALID 0x80000000u
#define SWAP_HEADER_MODE_LEAN   0x40000000u
#define SWAP_HEADER_MASK_SHIFT  16u
#define SWAP_HEADER_MASK_BITS   0x03FF0000u
#define SWAP_REGION_SCOPE_BAND  0x00000100u
#define SWAP_REGION_FB2_GRID_BAND 0x00000200u
#define SWAP_REGION_MASK_VALID  0x000003FFu
#define SWAP_ENTRY_ID_BITS      0x000000FFu
#define SWAP_DATA_OFFSET    16384u
#define SWAP_CHUNK_BYTES    32768u
#define SWAP_TOTAL_DATA     (B1_SIZE + B0_SIZE + FB_BYTES * 5u + A_TAIL_SWAP_SIZE)
#define SWAP_CHUNK_COUNT(size) (((size) + SWAP_CHUNK_BYTES - 1u) / SWAP_CHUNK_BYTES)
#define SWAP_TOTAL_CHUNKS   (SWAP_CHUNK_COUNT(B1_SIZE) + SWAP_CHUNK_COUNT(B0_SIZE) + \
                             SWAP_CHUNK_COUNT(FB_BYTES) * 5u + \
                             SWAP_CHUNK_COUNT(A_TAIL_SWAP_SIZE))
#define SWAP_MIN_FILE_BYTES (SWAP_DATA_OFFSET + SWAP_TOTAL_DATA)
#define ANIM_MAGIC          "FTX1ANIM"
#define ANIM_VERSION        1u
#define ANIM_HEADER_SIZE    64u
#define ANIM_FRAME_HDR_SIZE 12u
#define ANIM_MAX_FILE_BYTES FXA_MAX_SIZE
#define ANIM_MAX_FRAMES     512u
#define ANIM_MAX_PIXELS     (DISPLAY_W * DISPLAY_H)
#define ANIM_COMP_RLE565    1u
#define ANIM_COMP_LZ4       2u
#define ANIM_FRAME_KEY      0u
#define ANIM_FRAME_XOR      1u
#define ANIM_READ_BUFFER    512u
#define ANIM_MAX_DELAY_MS  60000u
#define COLD_REGION_START   0x6052C66Au
#define COLD_REGION_END     0x6052F14Au
#define COLD_CODE_ADDR      0x6052C670u
#define COLD_META_OFFSET    256u
#define COLD_PAYLOAD_OFFSET 2048u
#define COLD_PAYLOAD_LIMIT  (SWAP_DATA_OFFSET - COLD_PAYLOAD_OFFSET)
#define COLD_META_MAGIC     0x31444346u /* "FCD1" */
#define COLD_META_VERSION   2u
#define SWAP_A_TAIL_FILE_OFFSET (SWAP_DATA_OFFSET + B1_SIZE + B0_SIZE + FB_BYTES * 3u)
#define A_TAIL_RUNTIME_END  0x609FFFF0u

#define KEY_SDX             0x0301u
#define KEY_BACK            0x030Au
#define KEY_POWER           0x031Fu /* Physical POWER button (0x607C0248[0], Port 2 Pin 0) */
#define KEY_FUNC            0x0322u
#define PLUGIN_FD_MAX       8u
#define BACK_GRACE_TICKS    200u
#define FB2_POOL_ADDR (FB2_ADDR + CAPTURE_TOAST_SAVE_BYTES)
#define FB2_DMA_GUARD_END   0x60217000u
#define FB2_POOL_BYTES      (FB2_DMA_GUARD_END - FB2_POOL_ADDR) /* 626,560 B: exclude FXP/audio DMA */
typedef char fsx_fb2_pool_size_must_be_626560[
    (FB2_POOL_BYTES == 626560u && FB2_POOL_ADDR + FB2_POOL_BYTES == 0x60217000u) ? 1 : -1];
#define ROOT_TASK_ID        64u
#define RADIO_INIT_READY_ADDR 0x607C07B4u
#define REDRAW_TIMEOUT_CYCLES 5879110u /* 1 s at the existing 5.879 MHz PMCCNTR scale */
#define CURRENT_TASK_ID     0x608BFE10u
#define WUP_TSK             0x6047C288u
#define KEY_EVENT_CAPACITY  16u

#define KEY_IDLE      0u
#define KEY_PENDING   1u
#define KEY_BYPASS    2u
#define KEY_REQUESTED 3u
#define KEY_ACTIVE    4u

#define STACK_CANARY_WORDS 16u

/* Preserved R4/R5 hook state symbols */
volatile uint32_t fsx_active FSX_DATA = 0u;
volatile uint32_t fsx_ui_tid FSX_DATA = 0u;
volatile uint32_t fsx_key_state FSX_DATA = KEY_IDLE;
volatile uint32_t fsx_event_count FSX_DATA = 0u;
volatile uint32_t fsx_framebuffer_failures FSX_DATA = 0u;
volatile uint32_t fsx_fallback_active FSX_DATA = 0u;
volatile uint32_t fsx_gr1_src FSX_DATA = FB_SRC_NONE;
volatile uint32_t fsx_root_wake_calls FSX_DATA = 0u;
volatile uint32_t fsx_root_wake_result FSX_DATA = 0u;
volatile uint32_t fsx_root_observed_id FSX_DATA = 0u;
volatile uint32_t fsx_root_id_mismatches FSX_DATA = 0u;
volatile uint32_t fsx_app_touch_triggers FSX_DATA = 0u;
volatile uint32_t fsx_pwr_events FSX_DATA = 0u;
volatile uint32_t fsx_pwr_long_pending FSX_DATA = 0u;

/* R9 encoder, key ring, audiocap, power-release & pool canary globals */
volatile int32_t  fsx_enc_accum[5] FSX_DATA = {0, 0, 0, 0, 0};
volatile uint32_t fsx_enc_claim_mask FSX_DATA = 0u;
volatile uint32_t fsx_back_mode FSX_DATA = 0u;
volatile uint32_t fsx_key_passthrough_mask FSX_DATA = 0u;
volatile uint32_t fsx_back_pressed FSX_DATA = 0u;
volatile uint32_t fsx_back_pending FSX_DATA = 0u;
volatile uint32_t fsx_back_grace_ticks FSX_DATA = 0u;
volatile uint32_t fsx_back_press_heartbeat FSX_DATA = 0u;
volatile uint32_t fsx_platform_heartbeat FSX_DATA = 0u;
volatile uint32_t fsx_last_heartbeat_cycles FSX_DATA = 0u;
volatile uint32_t fsx_radio_update_ms FSX_DATA = 0u;
volatile uint32_t fsx_radio_live_valid FSX_DATA = 0u;
volatile uint32_t fsx_capture_pending FSX_DATA = 0u;
volatile uint32_t fsx_capture_deferred_shown FSX_DATA = 0u;
volatile uint32_t fsx_capture_toast_ticks FSX_DATA = 0u;
volatile uint32_t fsx_capture_toast_saved FSX_DATA = 0u;
volatile uint32_t fsx_capture_toast_fb FSX_DATA = 0u;
volatile uint32_t fsx_capture_toast_flip FSX_DATA = 0u;
volatile uint32_t fsx_capture_next_id FSX_DATA = 0u;
volatile uint32_t fsx_audiocap_armed FSX_DATA = 0u;
volatile uint32_t fsx_audiocap_samples FSX_DATA = 0u;
volatile uint32_t fsx_audiocap_frames FSX_DATA = 0u;
volatile uint32_t fsx_audiocap_overflows FSX_DATA = 0u;
volatile uint32_t fsx_audiocap_first_header FSX_DATA = 0u;
volatile uint32_t fsx_audiocap_last_header FSX_DATA = 0u;
static int16_t * volatile fsx_audiocap_dst FSX_DATA = 0;
static volatile uint32_t fsx_audiocap_max FSX_DATA = 0u;
volatile uint32_t fsx_pwr_wait_ticks FSX_DATA = 0u;
volatile uint32_t fsx_pwr_timeout FSX_DATA = 0u;
volatile uint32_t fsx_pwr_last_level FSX_DATA = 0u;
volatile uint32_t fsx_pool_guard FSX_DATA = POOL_GUARD_MAGIC;

typedef struct {
    uint32_t code;
    uint32_t subtype;
} fsx_queued_event;

typedef struct {
    uint16_t code;
    uint8_t  subtype;
    uint8_t  pad;
} fsx_key_ring_entry_t;

static volatile fsx_queued_event fsx_event_queue[KEY_EVENT_CAPACITY] FSX_DATA = {{0u, 0u}};
typedef struct {
    void   *fp;
    uint8_t is_write;
    uint8_t is_dir;
    uint8_t close_failed;
    uint8_t pad;
} plugin_fd_slot_t;

static plugin_fd_slot_t plugin_fds[PLUGIN_FD_MAX] FSX_DATA = { { 0, 0u, 0u, 0u, 0u } };
static volatile fsx_key_ring_entry_t fsx_key_ring[KEY_EVENT_CAPACITY] FSX_DATA = {{0u, 0u, 0u}};
static volatile uint32_t fsx_key_ring_head FSX_DATA = 0u;
static volatile uint32_t fsx_key_ring_tail FSX_DATA = 0u;

typedef struct {
    uint32_t base;
    uint32_t size;
    uint32_t used;
    uint32_t active;
} pool_seg_t;

typedef struct {
    uint32_t entry_id;
    uint32_t r[13];
    uint32_t sp;
    uint32_t lr;
    uint32_t cpsr;
} fsx_root_ctx_t;

typedef struct {
    uint32_t ram_addr;
    uint32_t size;
    uint32_t file_offset;
    uint32_t crc32;
} swap_region_t;

typedef struct __attribute__((packed)) {
    char magic[8];
    uint16_t version;
    uint16_t header_size;
    uint16_t canvas_w;
    uint16_t canvas_h;
    int16_t display_x;
    int16_t display_y;
    uint16_t frame_count;
    uint16_t default_delay_ms;
    uint16_t background_rgb565;
    uint8_t compression;
    uint8_t flags;
    uint16_t frame_header_size;
    uint16_t reserved0;
    uint32_t payload_size;
    uint32_t payload_crc32;
    uint32_t header_crc32;
    uint8_t reserved1[20];
} anim_header_t;

typedef struct __attribute__((packed)) {
    uint32_t data_size;
    uint16_t delay_ms;
    uint8_t kind;
    uint8_t flags;
    uint32_t reserved;
} anim_frame_header_t;

typedef struct {
    void *fp;
    uint8_t data[ANIM_READ_BUFFER];
    uint32_t len;
    uint32_t pos;
    uint32_t fetched;
    uint32_t consumed;
    uint32_t payload_size;
    uint32_t crc;
    uint32_t crc_enabled;
} anim_reader_t;

typedef struct {
    anim_reader_t reader;
    uint8_t work[ANIM_READ_BUFFER];
    uint8_t history[4096];
} anim_scratch_t;

typedef char anim_scratch_fits_font_workspace[
    (sizeof(anim_scratch_t) <= FONT_ATLAS_MAX) ? 1 : -1];

typedef char anim_header_size_must_be_64[(sizeof(anim_header_t) == ANIM_HEADER_SIZE) ? 1 : -1];
typedef char anim_frame_header_size_must_be_12[(sizeof(anim_frame_header_t) == ANIM_FRAME_HDR_SIZE) ? 1 : -1];

typedef struct {
    uint32_t magic;
    uint32_t version;
    uint32_t size;
    uint32_t crc32;
    uint32_t ext_size;
    uint32_t ext_crc32;
} cold_blob_header_t;

typedef struct {
    uint32_t magic;
    uint32_t version;
    uint32_t region_count;
    uint32_t total_data_bytes;
    uint32_t gr1_shadow;
    uint32_t gr2_shadow;
    uint32_t gr1_flm_rd;
    uint32_t gr1_flm2;
    uint32_t gr2_flm_rd;
    uint32_t gr2_flm2;
    uint32_t gr1_src;
    uint32_t gr2_src;
    uint32_t entry_id;
    uint32_t root_sp;
    swap_region_t regions[SWAP_MAX_REGIONS];
    uint32_t data_crc32;
    uint32_t header_crc32;
} swap_header_t;

typedef struct {
    swap_header_t hdr;
    void    *fp;
    uint32_t orig_file_size;
    uint32_t saved_gr1_front;
    uint32_t saved_gr1_back;
    uint32_t saved_gr2_front;
    uint32_t saved_gr2_back;
    uint32_t saved_gr2_src;
    uint32_t swap_sd_read_cycles;
    uint32_t start_cycles;
    uint32_t swap_sd_write_cycles;
    uint32_t swap_crc_cycles;
    uint32_t save_open;
    uint32_t swap_seek_count;
    uint32_t gr2_clear_done;
    uint32_t anim_io_mode;
    uint32_t anim_io_error;
    uint32_t async_region;
    uint32_t async_offset;
    uint32_t async_region_crc;
    uint32_t io_chunk_cycles;
    uint32_t io_chunk_count;
    uint32_t b1_async_off;
    uint32_t b1_async_crc;
    uint32_t b1_stack_crc;
    uint8_t  b0_saved;
    uint8_t  b1_saved;
    uint8_t  gr2_front_saved;
    uint8_t  pad_async;
    uint32_t swap_read_bytes;
    uint32_t swap_write_bytes;
    uint32_t anim_validate_cycles;
    uint32_t anim_play_cycles;
    uint32_t module_load_cycles;
    uint32_t cold_load_cycles;
    uint32_t restore_start_cycles;
    uint32_t redraw_start_cycles;
    uint32_t redraw_stage;
    uint32_t redraw_pending;
    uint32_t redraw_timeout;
    uint32_t swap_fallback;
    uint32_t cold_a_tail_saved;
    uint32_t cold_a_tail_crc;
    uint32_t cold_a_tail_backup_cycles;
} fsx_swap_ctx_t;

volatile fsx_root_ctx_t fsx_root_ctx FSX_DATA = { .entry_id = 0u };
static fsx_swap_ctx_t swap_ctx FSX_DATA = { .orig_file_size = 0u };
static volatile fsx_state_t fsx FSX_DATA = { .magic = 0u };
static volatile uint32_t fsx_splash_first_pending FSX_DATA = 0u;
static volatile uint32_t fsx_exit_first_pending FSX_DATA = 0u;
volatile uint32_t fsx_anim_io_chunks_last_delay FSX_DATA = 0u;
volatile uint32_t fsx_anim_io_stop_reason FSX_DATA = 0u;
volatile uint32_t fsx_anim_io_budget_cycles FSX_DATA = 0u;
volatile uint32_t fsx_anim_io_elapsed_cycles FSX_DATA = 0u;

static const uint8_t fat_mkdir_sig[12]  FSX_RODATA = {0x70u,0x40u,0x2Du,0xE9u,0x00u,0x50u,0xA0u,0xE1u,0x87u,0x08u,0x00u,0xEBu};
static const uint8_t fat_remove_sig[12] FSX_RODATA = {0x70u,0x40u,0x2Du,0xE9u,0x00u,0x50u,0xA0u,0xE1u,0x70u,0x2Bu,0x00u,0xEBu};
static const uint8_t fat_rename_sig[12] FSX_RODATA = {0x70u,0x40u,0x2Du,0xE9u,0x01u,0x50u,0xA0u,0xE1u,0x00u,0x60u,0xA0u,0xE1u};
static const uint8_t fat_move_sig[12]   FSX_RODATA = {0x70u,0x40u,0x2Du,0xE9u,0x01u,0x50u,0xA0u,0xE1u,0x00u,0x60u,0xA0u,0xE1u};
static const uint8_t fat_ftell_sig[12]  FSX_RODATA = {0x10u,0x40u,0x2Du,0xE9u,0x00u,0x40u,0xA0u,0xE1u,0xE5u,0x1Cu,0x00u,0xEBu};
static const uint8_t stock_ui_dispatch_sig[12] FSX_RODATA = {
    0xF0u,0x4Fu,0x2Du,0xE9u,0x00u,0x00u,0xA0u,0xE3u,0xCBu,0xDFu,0x4Du,0xE2u
};
static const uint8_t stock_redraw_entry_sig[12] FSX_RODATA = {
    0xC4u,0x0Du,0x1Fu,0xE5u,0x13u,0x13u,0x00u,0xE3u,0x81u,0xE9u,0x01u,0xFAu
};
/* The W5 baseline routes the final stock redraw call through its approved root hook. */
static const uint8_t stock_redraw_entry_v2_hook_sig[12] FSX_RODATA = {
    0xC4u,0x0Du,0x1Fu,0xE5u,0x13u,0x13u,0x00u,0xE3u,0xEEu,0x2Du,0x02u,0xFAu
};
static const uint8_t stock_page_refresh_sig[12] FSX_RODATA = {
    0xFFu,0x4Fu,0x2Du,0xE9u,0x00u,0x40u,0xA0u,0xE1u,0x0Cu,0xD0u,0x4Du,0xE2u
};
static const uint8_t stock_scale_refresh_sig[12] FSX_RODATA = {
    0x38u,0x40u,0x2Du,0xE9u,0x00u,0x40u,0xA0u,0xE1u,0x00u,0x00u,0xA0u,0xE3u
};
static const uint8_t vdc_layer_enable_sig[12] FSX_RODATA = {
    0xF0u,0x41u,0x2Du,0xE9u,0x01u,0x00u,0x71u,0xE3u,0x02u,0x60u,0xA0u,0xE1u
};
static const uint8_t vdc_layer_disable_sig[12] FSX_RODATA = {
    0x70u,0x40u,0x2Du,0xE9u,0x01u,0x00u,0x71u,0xE3u,0x01u,0x50u,0xA0u,0xE1u
};
static const uint8_t vdc_change_read_sig[12] FSX_RODATA = {
    0xF0u,0x41u,0x2Du,0xE9u,0x00u,0x60u,0xA0u,0xE1u,0x02u,0x50u,0xA0u,0xE1u
};
volatile uint32_t fsx_allow_rmdir FSX_DATA = 0u;

uint32_t FSX_AUX fsx_rom_sig_equal(uintptr_t addr, const uint8_t sig[12])
{
    const volatile uint8_t *p = (const volatile uint8_t *)addr;
    for (uint32_t i = 0u; i < 12u; ++i) {
        if (p[i] != sig[i])
            return 0u;
    }
    return 1u;
}

static int32_t FSX_AUX verified_fat_ftell(void *fp)
{
    if (!fsx_rom_sig_equal(FAT_FTELL, fat_ftell_sig))
        return -1;
    return CALL(int32_t (*)(void *), FAT_FTELL)(fp);
}

static void FSX_COLD detect_platform_language(void)
{
    static const uint8_t zh_sig[8] = {0x80u, 0xA1u, 0x80u, 0x7Cu, 0x9Fu, 0x46u, 0x9Fu, 0x35u};
    static const uint8_t en_sig[8] = {'E', 'X', 'T', 'E', 'N', 'S', 'I', 'O'};
    const volatile uint8_t *p = (const volatile uint8_t *)(uintptr_t)0x606BF60Eu;
    uint32_t zh_match = 1u, en_match = 1u;
    for (uint32_t i = 0u; i < 8u; ++i) {
        if (p[i] != zh_sig[i]) zh_match = 0u;
        if (p[i] != en_sig[i]) en_match = 0u;
    }
    uint32_t detected = (zh_match != 0u) ? FSX_LANG_ZH : FSX_LANG_EN;
    fsx_lang_platform = detected;
    fsx_lang_plugin = detected;
    fsx_lang_mismatch = (detected != FSX_LANG) ? 1u : 0u;
    fsx_lang_marker_valid = (zh_match | en_match);
}
static pool_seg_t pool_segs[5] FSX_DATA = { [0] = { .active = 0u } };
static uint8_t radio_cache[RADIO_PAGE_SIZE] FSX_DATA = { 0u };
static fsx_api_t g_fsx_api_v2 FSX_DATA = { .api_version = 0u };
static fsx_v3_font_service_t *fsx_font_service FSX_DATA = 0;
static fsx_shell_service_t *fsx_shell_service FSX_DATA = 0;
static uint32_t launcher_font_prepared FSX_DATA = 0u;
static fsx_v3_module_header_t fsx_v3_module_header FSX_DATA = { 0 };
static uint32_t fsx_v3_module_loaded FSX_DATA = 0u;
static char fsx_active_plugin_name[64] FSX_DATA = { 0 };
static uint32_t fsx_cached_icon_count FSX_DATA = 0u;
#define FSX_RESTORE_STACK_SIZE 4096u
uint8_t fsx_restore_stack[FSX_RESTORE_STACK_SIZE] __attribute__((used, section(".stub_restore_stack"))) = {0};

extern void fsx_sender_original(uint32_t code, uint32_t subtype);
extern uint32_t fsx_vfp_enable_asm(uint32_t *fpsid_out);
extern void fsx_fast_copy32(void *dst, const void *src, uint32_t words);
extern int32_t fsx_enc_exchange_zero(volatile int32_t *ptr);
extern uint32_t fsx_call_on_stack(uint32_t (*fn)(void *), void *arg, uint32_t new_sp);
extern void fsx_enter_on_stack_noreturn(void (*fn)(void *), void *arg, uint32_t new_sp)
    __attribute__((noreturn));
extern void fsx_return_to_root(uint32_t gr1_back, uint32_t gr1_front, uint32_t copy_words) __attribute__((noreturn));
extern uint8_t __fsx_second_start[];
extern uint8_t __fsx_second_ext_start[];
extern uint8_t __fsx_second_ext_end[];
extern uint8_t __fsx_second_end[];

static void FSX_COLD_EXT swap_anim_io_step(void);
static void FSX_COLD swap_save_finalize_on_b1(void);
static uint32_t FSX_COLD_EXT swap_restore_scope_band_after_frame(void);
static void FSX_COLD swap_restore_reboot_fallback(void) __attribute__((noreturn));
static void FSX_AUX clear_cold_code(void);
static uint32_t FSX_AUX load_cold_code(void);
void fsx_root_redraw_progress(void);
static uint32_t FSX_AUX swap_screen_opcode_is_supported(uint8_t opcode);
static uint32_t FSX_AUX swap_lean_runtime_ok(void);
static void FSX_AUX check_back_force_reenter(void);
static uint32_t FSX_COLD api_get_back_fb(void);

static const char hex_digits[] FSX_RODATA = "0123456789ABCDEF";
static const char v3_module_path[] FSX_RODATA = "I:\\FTX-1\\APP\\UI\\FSX.ftx1sys";
static const char enter_anim_file_path[] FSX_RODATA = "I:\\FTX-1\\APP\\UI\\ENTER.ftx1on";
static const char exit_anim_file_path[] FSX_RODATA = "I:\\FTX-1\\APP\\UI\\EXIT.ftx1off";
static const char swap_file_path[] FSX_RODATA = "I:\\FTX-1\\APP\\SWAP.BIN";
static const char fsx_log_path[] FSX_RODATA = "I:\\FTX-1\\APP\\FSX.LOG";
static const char fopen_rb[] FSX_RODATA = "rb";
static const char fopen_wb[] FSX_RODATA = "wb";
static const char fopen_rpb[] FSX_RODATA = "r+b";
static const char fopen_ab[] FSX_RODATA = "ab";

static inline uint16_t safe_color(uint16_t c)
{
    if (fsx_single_layer != 0u)
        return c;
    return (c == 0u) ? 0x0841u : c;
}

/* --- Hook entry helpers (unchanged from R5) --- */
static void FSX_AUX key_state_store(uint32_t value)
{
    __asm__ volatile("dmb ish" ::: "memory");
    fsx_key_state = value;
    __asm__ volatile("dmb ish" ::: "memory");
}

void FSX_EXT fsx_root_wake_request(void)
{
    if (fsx_active != 0u)
        return;
    ++fsx_root_wake_calls;
    fsx_root_wake_result = (uint32_t)CALL(int32_t (*)(int32_t), WUP_TSK)(
        (int32_t)ROOT_TASK_ID);
}

void FSX_EXT fsx_observe_root_task(void)
{
    uint32_t current = *(const volatile uint8_t *)(uintptr_t)CURRENT_TASK_ID;
    fsx_root_observed_id = current;
    if (current != 0u && current != ROOT_TASK_ID)
        ++fsx_root_id_mismatches;
}

void FSX_EXT fsx_framebuffer_failed(void)
{
    ++fsx_framebuffer_failures;
    fsx_fallback_active = 1u;
    fsx_gr1_src = FB_SRC_FALLBACK;
}

uint32_t FSX_EXT fsx_check_app_softkey(uint32_t press, uint32_t slot_k)
{
    const volatile uint8_t *guard = (const volatile uint8_t *)(uintptr_t)UI_SCREEN_GUARD;
    uint8_t slot_id;

    if (fsx_active != 0u)
        return 1u;
    if (slot_k < 1u || slot_k > 5u)
        return 0u;
    if (guard[2] != 0u || guard[8] != 0u || guard[0x0Fu] != 0u || guard[0x0Bu] > 0x1Fu)
        return 0u;
    slot_id = *(const volatile uint8_t *)(uintptr_t)(RADIO_INIT_BUF + 0x26u + slot_k * 14u);
    if (slot_id != 0xEEu)
        return 0u;
    if (press == 1u && fsx_key_state != KEY_REQUESTED && fsx_key_state != KEY_ACTIVE) {
        ++fsx_app_touch_triggers;
        key_state_store(KEY_REQUESTED);
        fsx_root_wake_request();
    }
    return 1u;
}

static void FSX_AUX replay_queued_events(void)
{
    uint32_t count = fsx_event_count;
    fsx_event_count = 0u;
    for (uint32_t i = 0u; i < count; ++i)
        fsx_sender_original(fsx_event_queue[i].code, fsx_event_queue[i].subtype);
}

static uint32_t FSX_AUX queue_event(uint32_t code, uint32_t subtype)
{
    uint32_t count = fsx_event_count;
    if (count >= KEY_EVENT_CAPACITY)
        return 0u;
    fsx_event_queue[count].code = code;
    fsx_event_queue[count].subtype = subtype;
    fsx_event_count = count + 1u;
    return 1u;
}

static void FSX_AUX flush_func_as_short(uint32_t code, uint32_t subtype)
{
    key_state_store(KEY_BYPASS);
    replay_queued_events();
    fsx_sender_original(code, subtype);
    key_state_store(KEY_IDLE);
}

static void FSX_AUX push_key_ring(uint32_t code, uint32_t subtype)
{
    uint32_t head = fsx_key_ring_head;
    uint32_t tail = fsx_key_ring_tail;
    if ((uint32_t)(head - tail) < KEY_EVENT_CAPACITY) {
        uint32_t idx = head & (KEY_EVENT_CAPACITY - 1u);
        fsx_key_ring[idx].code = (uint16_t)code;
        fsx_key_ring[idx].subtype = (uint8_t)subtype;
        __asm__ volatile("dmb ish" ::: "memory");
        fsx_key_ring_head = head + 1u;
    }
}

static uint32_t FSX_AUX pmccntr_read(void);
static uint32_t FSX_AUX u32_div(uint32_t num, uint32_t den);

static void FSX_AUX log_put_c(char *buf, uint32_t *len, uint32_t cap, char c)
{
    if (*len + 1u < cap)
        buf[(*len)++] = c;
}

static void FSX_AUX log_put_s(char *buf, uint32_t *len, uint32_t cap, const char *s)
{
    if (!s)
        s = "-";
    while (*s != '\0')
        log_put_c(buf, len, cap, *s++);
}

static void FSX_AUX log_put_u32(char *buf, uint32_t *len, uint32_t cap, uint32_t val, uint32_t min_w)
{
    char d[10];
    uint32_t n = 0u;
    do {
        uint32_t q = u32_div(val, 10u);
        d[n++] = (char)('0' + (val - q * 10u));
        val = q;
    } while (val != 0u && n < sizeof(d));
    while (n < min_w && n < sizeof(d))
        d[n++] = '0';
    while (n != 0u)
        log_put_c(buf, len, cap, d[--n]);
}

static void FSX_AUX log_put_hex32(char *buf, uint32_t *len, uint32_t cap, uint32_t val)
{
    log_put_s(buf, len, cap, "0x");
    for (int32_t shift = 28; shift >= 0; shift -= 4)
        log_put_c(buf, len, cap, hex_digits[(val >> (uint32_t)shift) & 0xFu]);
}

static uint32_t FSX_AUX format_fsx_log_line(char *buf, uint32_t cap,
                                            const char *level, const char *code,
                                            const char *subsys, const char *target,
                                            const char *detail)
{
    uint32_t n = 0u;
    log_put_c(buf, &n, cap, '[');
    log_put_u32(buf, &n, cap, fsx.uptime_ticks * 10u, 8u);
    log_put_s(buf, &n, cap, "ms|NO-RTC][");
    log_put_s(buf, &n, cap, level);
    log_put_s(buf, &n, cap, "][");
    log_put_s(buf, &n, cap, code);
    log_put_s(buf, &n, cap, "][");
    log_put_s(buf, &n, cap, subsys);
    log_put_s(buf, &n, cap, "] ");
    log_put_s(buf, &n, cap, target);
    log_put_s(buf, &n, cap, " | ");
    log_put_s(buf, &n, cap, detail);
    log_put_c(buf, &n, cap, '\r');
    log_put_c(buf, &n, cap, '\n');
    buf[n] = '\0';
    return n;
}

static void FSX_AUX append_fsx_log(const char *level, const char *code,
                                   const char *subsys, const char *target,
                                   const char *detail)
{
    char line[384];
    uint32_t len;
    void *fp;
    if ((*(const volatile uint32_t *)(uintptr_t)FAT_MOUNT_FLAGS & 0xC0u) != 0xC0u)
        return;
    fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(fsx_log_path, fopen_ab);
    if (!fp)
        return;
    (void)CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, FSX_SEEK_END);
    int32_t cur_sz = verified_fat_ftell(fp);
    if (cur_sz >= 65536) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(fsx_log_path, fopen_wb);
        if (!fp)
            return;
        char rot_detail[24];
        uint32_t rn = 0u;
        log_put_s(rot_detail, &rn, sizeof(rot_detail), "prev_size=");
        log_put_u32(rot_detail, &rn, sizeof(rot_detail), (uint32_t)cur_sz, 1u);
        rot_detail[rn] = '\0';
        len = format_fsx_log_line(line, sizeof(line), "INFO", "I_LOG_ROTATE", "CORE", "-", rot_detail);
        (void)CALL(uint32_t (*)(const void *, uint32_t, uint32_t, void *), FAT_FWRITE)(
            line, 1u, len, fp);
    }
    len = format_fsx_log_line(line, sizeof(line), level, code, subsys, target, detail);
    (void)CALL(uint32_t (*)(const void *, uint32_t, uint32_t, void *), FAT_FWRITE)(
        line, 1u, len, fp);
    void *vol = ((uintptr_t)fp >= 0x60000000u) ? *(void * const *)fp : fp;
    (void)CALL(int32_t (*)(void *), FAT_FFLUSH)(vol);
    (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
}

/* Keep bridge diagnostics in resident RAM until an idle host poll can write safely. */
enum {
    FSX_BRIDGE_LOG_QUEUE_CAP = 8u,
    FSX_BRIDGE_LOG_LEVEL_CAP = 8u,
    FSX_BRIDGE_LOG_CODE_CAP = 32u,
    FSX_BRIDGE_LOG_DETAIL_CAP = 160u,
    FSX_BRIDGE_LOG_INTERVAL_MS = 10000u,
    /* Require 2 s of uninterrupted safe desktop idle before bridge log writes. */
    FSX_BRIDGE_LOG_STABLE_IDLE_MS = 2000u,
    /* A missed idle poll longer than this restarts the continuous-idle window. */
    FSX_BRIDGE_LOG_STABLE_POLL_GAP_MS = 250u,
};

typedef struct {
    char level[FSX_BRIDGE_LOG_LEVEL_CAP];
    char code[FSX_BRIDGE_LOG_CODE_CAP];
    char detail[FSX_BRIDGE_LOG_DETAIL_CAP];
} fsx_bridge_log_entry_t;

static fsx_bridge_log_entry_t g_bridge_log_queue[FSX_BRIDGE_LOG_QUEUE_CAP] FSX_DATA;
static volatile uint32_t g_bridge_log_wr FSX_DATA;
static volatile uint32_t g_bridge_log_rd FSX_DATA;
static volatile uint32_t g_bridge_log_dropped FSX_DATA;
static uint32_t g_bridge_log_last_ms FSX_DATA;
static uint32_t g_bridge_log_clock_ready FSX_DATA;
static uint32_t g_bridge_log_idle_since_ms FSX_DATA;
static uint32_t g_bridge_log_idle_last_poll_ms FSX_DATA;
static uint32_t g_bridge_log_idle_started FSX_DATA;
static volatile uint32_t g_bridge_log_activity_seen FSX_DATA;

static void FSX_AUX copy_bridge_log_field(char *dst, uint32_t cap, const char *src)
{
    uint32_t i = 0u;
    if (src == 0)
        src = "-";
    while (i + 1u < cap && src[i] != '\0') {
        dst[i] = src[i];
        ++i;
    }
    dst[i] = '\0';
}

static uint32_t FSX_AUX bridge_log_text_equal(const char *left, const char *right)
{
    if (left == 0 || right == 0)
        return 0u;
    while (*left != '\0' && *right != '\0') {
        if (*left != *right)
            return 0u;
        ++left;
        ++right;
    }
    return *left == *right;
}

static uint32_t FSX_AUX bridge_log_is_session_marker(const char *code)
{
    return bridge_log_text_equal(code, "I_BRIDGE_ON") ||
           bridge_log_text_equal(code, "I_BRIDGE_OFF");
}

uint32_t FSX_AUX fsx_bridge_log_event(const char *level, const char *code, const char *detail)
{
    const uint32_t wr = __atomic_load_n(&g_bridge_log_wr, __ATOMIC_RELAXED);
    const uint32_t rd = __atomic_load_n(&g_bridge_log_rd, __ATOMIC_ACQUIRE);
    if ((uint32_t)(wr - rd) >= FSX_BRIDGE_LOG_QUEUE_CAP) {
        (void)__atomic_fetch_add(&g_bridge_log_dropped, 1u, __ATOMIC_RELAXED);
        __atomic_store_n(&g_bridge_log_activity_seen, 1u, __ATOMIC_RELEASE);
        return 0u;
    }
    fsx_bridge_log_entry_t *entry = &g_bridge_log_queue[wr & (FSX_BRIDGE_LOG_QUEUE_CAP - 1u)];
    copy_bridge_log_field(entry->level, sizeof(entry->level), level);
    copy_bridge_log_field(entry->code, sizeof(entry->code), code);
    copy_bridge_log_field(entry->detail, sizeof(entry->detail), detail);
    __atomic_store_n(&g_bridge_log_wr, wr + 1u, __ATOMIC_RELEASE);
    if (bridge_log_is_session_marker(code) == 0u)
        __atomic_store_n(&g_bridge_log_activity_seen, 1u, __ATOMIC_RELEASE);
    return 1u;
}

void FSX_AUX fsx_bridge_log_flush_one(uint32_t now_ms, uint32_t idle_safe)
{
    if (idle_safe == 0u || fsx.exit_requested != 0u ||
        fsx.return_radio_requested != 0u ||
        fsx.in_poweroff != 0u || fsx.swap_busy != 0u || fsx.in_anim != 0u ||
        fsx.in_plugin != 0u || swap_ctx.anim_io_mode != 0u ||
        swap_ctx.redraw_pending != 0u) {
        g_bridge_log_idle_started = 0u;
        return;
    }

    if (g_bridge_log_clock_ready == 0u) {
        g_bridge_log_last_ms = now_ms;
        g_bridge_log_clock_ready = 1u;
    }
    if (g_bridge_log_idle_started == 0u ||
        (uint32_t)(now_ms - g_bridge_log_idle_last_poll_ms) > FSX_BRIDGE_LOG_STABLE_POLL_GAP_MS) {
        g_bridge_log_idle_since_ms = now_ms;
        g_bridge_log_idle_started = 1u;
    }
    g_bridge_log_idle_last_poll_ms = now_ms;
    if ((uint32_t)(now_ms - g_bridge_log_idle_since_ms) < FSX_BRIDGE_LOG_STABLE_IDLE_MS ||
        (uint32_t)(now_ms - g_bridge_log_last_ms) < FSX_BRIDGE_LOG_INTERVAL_MS ||
        (*(const volatile uint32_t *)(uintptr_t)FAT_MOUNT_FLAGS & 0xC0u) != 0xC0u ||
        __atomic_load_n(&g_bridge_log_activity_seen, __ATOMIC_ACQUIRE) == 0u)
        return;

    const uint32_t rd = __atomic_load_n(&g_bridge_log_rd, __ATOMIC_RELAXED);
    const uint32_t wr = __atomic_load_n(&g_bridge_log_wr, __ATOMIC_ACQUIRE);
    if (rd != wr) {
        const fsx_bridge_log_entry_t *entry =
            &g_bridge_log_queue[rd & (FSX_BRIDGE_LOG_QUEUE_CAP - 1u)];
        append_fsx_log(entry->level, entry->code, "BRIDGE", "USB", entry->detail);
        __atomic_store_n(&g_bridge_log_rd, rd + 1u, __ATOMIC_RELEASE);
        g_bridge_log_last_ms = now_ms;
        return;
    }

    const uint32_t dropped = __atomic_exchange_n(&g_bridge_log_dropped, 0u, __ATOMIC_ACQ_REL);
    if (dropped != 0u) {
        char detail[32];
        uint32_t n = 0u;
        log_put_s(detail, &n, sizeof(detail), "events_dropped=");
        log_put_u32(detail, &n, sizeof(detail), dropped, 1u);
        detail[n] = '\0';
        append_fsx_log("WARN", "W_BRIDGE_LOG_OVERFLOW", "BRIDGE", "USB", detail);
        g_bridge_log_last_ms = now_ms;
    }
}

static void FSX_COLD append_swap_timing(const char *phase)
{
    static const char *const k_names[13] = {
        "swap_save_ms=", "swap_restore_ms=", "sd_read_ms=", "sd_write_ms=",
        "crc_ms=", "seek_count=", "read_bytes=", "write_bytes=",
        "anim_validate_ms=", "anim_play_ms=", "module_load_ms=",
        "cold_load_ms=", "exit_redraw_ms="
    };
    const uint32_t raw[13] = {
        fsx.swap_save_ms, fsx.swap_restore_ms,
        swap_ctx.swap_sd_read_cycles, swap_ctx.swap_sd_write_cycles,
        swap_ctx.swap_crc_cycles, swap_ctx.swap_seek_count,
        swap_ctx.swap_read_bytes, swap_ctx.swap_write_bytes,
        swap_ctx.anim_validate_cycles, swap_ctx.anim_play_cycles,
        swap_ctx.module_load_cycles, swap_ctx.cold_load_cycles,
        swap_ctx.redraw_start_cycles
    };
    const uint16_t div_mask = 0x1F1Cu; /* bits 2,3,4,8,9,10,11,12 convert cycles->ms */
    char detail[288];
    uint32_t n = 0u;
    uint32_t i;
    for (i = 0u; i < 13u; i++) {
        uint32_t v = raw[i];
        if ((div_mask & (1u << i)) != 0u) v = u32_div(v, 5879u);
        if (n != 0u) log_put_c(detail, &n, sizeof(detail), ' ');
        log_put_s(detail, &n, sizeof(detail), k_names[i]);
        log_put_u32(detail, &n, sizeof(detail), v, 1u);
    }
    if (n != 0u) log_put_c(detail, &n, sizeof(detail), ' ');
    log_put_s(detail, &n, sizeof(detail), "swap_mode=");
    if ((swap_ctx.hdr.entry_id & SWAP_HEADER_MODE_LEAN) == 0u)
        log_put_s(detail, &n, sizeof(detail), "full");
    else if ((((swap_ctx.hdr.entry_id & SWAP_HEADER_MASK_BITS) >>
                SWAP_HEADER_MASK_SHIFT) & SWAP_REGION_SCOPE_BAND) != 0u)
        log_put_s(detail, &n, sizeof(detail), "lean+scope-band");
    else
        log_put_s(detail, &n, sizeof(detail), "lean");
    if (swap_ctx.swap_fallback == 1u)
        log_put_s(detail, &n, sizeof(detail), " fallback=compile");
    else if (swap_ctx.swap_fallback == 2u)
        log_put_s(detail, &n, sizeof(detail), " fallback=compat");
    if (swap_ctx.redraw_timeout != 0u) {
        log_put_s(detail, &n, sizeof(detail), " redraw=timeout");
    }
    detail[n] = '\0';
    append_fsx_log("INFO", "I_SWAP_TIMING", "SWAP", phase, detail);
}

static void FSX_EXT reboot_after_plugin_hang(void) __attribute__((noreturn));
static void FSX_EXT reboot_after_plugin_hang(void)
{
    uint32_t caller_pc = (uint32_t)(uintptr_t)__builtin_return_address(0);
    char detail[48];
    uint32_t dn = 0u;
    const char *target = (fsx.in_plugin != 0u && fsx_active_plugin_name[0] != '\0')
                             ? fsx_active_plugin_name : "-";
    log_put_s(detail, &dn, sizeof(detail), "hb=");
    log_put_u32(detail, &dn, sizeof(detail), fsx_platform_heartbeat, 1u);
    log_put_s(detail, &dn, sizeof(detail), " lr=");
    log_put_hex32(detail, &dn, sizeof(detail), caller_pc);
    detail[dn] = '\0';
    append_fsx_log("FATAL", "E_HANG_BACK", "CORE", target, detail);
    fsx_tx_emergency_shutdown();
    CALL(void (*)(void), STOCK_SHUTDOWN_EXEC)();
    for (;;)
        __asm__ volatile("wfi");
}

uint32_t FSX_EXT fsx_key_event(uint32_t code, uint32_t subtype)
{
    uint32_t state = fsx_key_state;
    /* P0-3 fix: NEVER swallow physical POWER key (0x031F, Port 2 Pin 0 / 0x607C0248[0]).
     * Always pass 0x031F straight through to stock sender 0x604128B4 so MAIN receives
     * soft power-off cleanly even while FSX is active. */
    if (code == KEY_POWER) {
        ++fsx_pwr_events;
        if (subtype == 2u)
            fsx_pwr_long_pending = 1u;
        if (fsx_active != 0u)
            push_key_ring(code, subtype);
        return 0u;
    }
    if (fsx_active != 0u || state == KEY_ACTIVE) {
        if (fsx_active != 0u) {
            uint32_t anim_busy = (fsx.in_anim != 0u || fsx.swap_busy != 0u ||
                                  swap_ctx.anim_io_mode != 0u || fsx.in_poweroff != 0u) ? 1u : 0u;
            if (code == KEY_BACK) {
                fsx_tx_stop_for_back();
                if (anim_busy != 0u) {
                    fsx_back_pressed = 0u;
                } else if (subtype == FSX_KEY_PRESS) {
                    fsx_back_pressed = 1u;
                    fsx_back_press_heartbeat = fsx_platform_heartbeat;
                    if (fsx.in_plugin != 0u && fsx_back_mode == 1u)
                        push_key_ring(code, subtype);
                } else if (subtype == FSX_KEY_LONG_PRESS) {
                    if (fsx.in_plugin != 0u && fsx_back_pressed != 0u) {
                        if (fsx_platform_heartbeat == fsx_back_press_heartbeat)
                            reboot_after_plugin_hang();
                        /* Heartbeat advanced: not a hard hang; force exit grace path. */
                        fsx_back_pending = 1u;
                        fsx_back_grace_ticks = 0u;
                    }
                    fsx_back_pressed = 0u;
                } else if (subtype == FSX_KEY_RELEASE) {
                    if (fsx_back_pressed != 0u) {
                        fsx_back_pressed = 0u;
                        if (fsx.in_plugin != 0u && fsx_back_mode == 1u) {
                            push_key_ring(code, subtype);
                        } else {
                            fsx_back_pending = 1u;
                            fsx_back_grace_ticks = 0u;
                        }
                    }
                }
                return 1u;
            }
            if (code == KEY_SDX && subtype == FSX_KEY_LONG_PRESS) {
                if (anim_busy == 0u)
                    fsx_capture_pending = 1u;
                return 1u;
            }
            if (fsx.in_plugin != 0u && fsx_key_passthrough_mask != 0u &&
                code >= 0x0300u && code <= 0x031Fu) {
                if ((fsx_key_passthrough_mask >> (code - 0x0300u)) & 1u)
                    return 0u;
            }
            push_key_ring(code, subtype);
        }
        return 1u;
    }
    if (state == KEY_BYPASS)
        return 0u;
    if (state == KEY_REQUESTED)
        return 1u;
    if (state == KEY_IDLE) {
        if (code == KEY_FUNC && subtype == 1u) {
            fsx_event_count = 0u;
            if (!queue_event(code, subtype))
                return 0u;
            key_state_store(KEY_PENDING);
            return 1u;
        }
        return 0u;
    }
    if (code == KEY_FUNC) {
        if (subtype == 2u) {
            fsx_event_count = 0u;
            key_state_store(KEY_REQUESTED);
            fsx_root_wake_request();
            return 1u;
        }
        if (subtype == 0u) {
            flush_func_as_short(code, subtype);
            return 1u;
        }
    }
    if (!queue_event(code, subtype)) {
        flush_func_as_short(code, subtype);
        return 1u;
    }
    return 1u;
}

static uint32_t FSX_AUX pmccntr_read(void)
{
    uint32_t value;
    __asm__ volatile("mrc p15, 0, %0, c9, c13, 0" : "=r"(value));
    return value;
}

static uint32_t FSX_AUX u32_div(uint32_t num, uint32_t den)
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

/* --- Drawing primitives (with integer fallbacks when VFP is unavailable) --- */
static void FSX_AUX fill_rect(uint32_t frame, uint32_t x, uint32_t y,
                              uint32_t width, uint32_t height, uint16_t color)
{
    volatile uint16_t *fb = (volatile uint16_t *)(uintptr_t)frame;
    if (x >= DISPLAY_W || y >= DISPLAY_H)
        return;
    if (width > DISPLAY_W - x)
        width = DISPLAY_W - x;
    if (height > DISPLAY_H - y)
        height = DISPLAY_H - y;
    for (uint32_t row = 0u; row < height; ++row) {
        volatile uint16_t *dst = fb + (y + row) * DISPLAY_W + x;
        for (uint32_t col = 0u; col < width; ++col)
            dst[col] = color;
    }
}

static void FSX_AUX api_blit_rect(uint32_t dst_fb, const uint16_t *src,
                                  uint32_t dst_x, uint32_t dst_y,
                                  uint32_t w, uint32_t h, uint32_t src_stride_px)
{
    if (!src || dst_x >= DISPLAY_W || dst_y >= DISPLAY_H || w == 0u || h == 0u)
        return;
    if (w > DISPLAY_W - dst_x)
        w = DISPLAY_W - dst_x;
    if (h > DISPLAY_H - dst_y)
        h = DISPLAY_H - dst_y;


    uint16_t *dst_base = (uint16_t *)(uintptr_t)dst_fb;
    if (dst_x == 0u && w == DISPLAY_W && src_stride_px == DISPLAY_W) {
        fsx_fast_copy32(dst_base + dst_y * DISPLAY_W,
                        src,
                        (h * DISPLAY_W) >> 1);
        return;
    }
    for (uint32_t r = 0u; r < h; ++r) {
        uint16_t *d = dst_base + (dst_y + r) * DISPLAY_W + dst_x;
        const uint16_t *s = src + r * src_stride_px;
        if ((((uintptr_t)d | (uintptr_t)s) & 3u) == 0u && (w & 1u) == 0u) {
            fsx_fast_copy32(d, s, w >> 1);
        } else {
            for (uint32_t c = 0u; c < w; ++c)
                d[c] = s[c];
        }
    }
}

/* Minimal resident 5x7 ASCII font (0x20..0x7E) for pre-module / shutdown notices. */
static const uint8_t emergency_font_5x7[95][5] FSX_RODATA = {
    {0x00,0x00,0x00,0x00,0x00}, {0x00,0x00,0x5F,0x00,0x00}, {0x00,0x07,0x00,0x07,0x00},
    {0x14,0x7F,0x14,0x7F,0x14}, {0x24,0x2A,0x7F,0x2A,0x12}, {0x23,0x13,0x08,0x64,0x62},
    {0x36,0x49,0x55,0x22,0x50}, {0x00,0x05,0x03,0x00,0x00}, {0x00,0x1C,0x22,0x41,0x00},
    {0x00,0x41,0x22,0x1C,0x00}, {0x14,0x08,0x3E,0x08,0x14}, {0x08,0x08,0x3E,0x08,0x08},
    {0x00,0x50,0x30,0x00,0x00}, {0x08,0x08,0x08,0x08,0x08}, {0x00,0x60,0x60,0x00,0x00},
    {0x20,0x10,0x08,0x04,0x02}, {0x3E,0x51,0x49,0x45,0x3E}, {0x00,0x42,0x7F,0x40,0x00},
    {0x42,0x61,0x51,0x49,0x46}, {0x21,0x41,0x45,0x4B,0x31}, {0x18,0x14,0x12,0x7F,0x10},
    {0x27,0x45,0x45,0x45,0x39}, {0x3C,0x4A,0x49,0x49,0x30}, {0x01,0x71,0x09,0x05,0x03},
    {0x36,0x49,0x49,0x49,0x36}, {0x06,0x49,0x49,0x29,0x1E}, {0x00,0x36,0x36,0x00,0x00},
    {0x00,0x56,0x36,0x00,0x00}, {0x08,0x14,0x22,0x41,0x00}, {0x14,0x14,0x14,0x14,0x14},
    {0x00,0x41,0x22,0x14,0x08}, {0x02,0x01,0x51,0x09,0x06}, {0x32,0x49,0x79,0x41,0x3E},
    {0x7E,0x11,0x11,0x11,0x7E}, {0x7F,0x49,0x49,0x49,0x36}, {0x3E,0x41,0x41,0x41,0x22},
    {0x7F,0x41,0x41,0x22,0x1C}, {0x7F,0x49,0x49,0x49,0x41}, {0x7F,0x09,0x09,0x09,0x01},
    {0x3E,0x41,0x49,0x49,0x7A}, {0x7F,0x08,0x08,0x08,0x7F}, {0x00,0x41,0x7F,0x41,0x00},
    {0x20,0x40,0x41,0x3F,0x01}, {0x7F,0x08,0x14,0x22,0x41}, {0x7F,0x40,0x40,0x40,0x40},
    {0x7F,0x02,0x0C,0x02,0x7F}, {0x7F,0x04,0x08,0x10,0x7F}, {0x3E,0x41,0x41,0x41,0x3E},
    {0x7F,0x09,0x09,0x09,0x06}, {0x3E,0x41,0x51,0x21,0x5E}, {0x7F,0x09,0x19,0x29,0x46},
    {0x46,0x49,0x49,0x49,0x31}, {0x01,0x01,0x7F,0x01,0x01}, {0x3F,0x40,0x40,0x40,0x3F},
    {0x1F,0x20,0x40,0x20,0x1F}, {0x3F,0x40,0x38,0x40,0x3F}, {0x63,0x14,0x08,0x14,0x63},
    {0x07,0x08,0x70,0x08,0x07}, {0x61,0x51,0x49,0x45,0x43}, {0x00,0x7F,0x41,0x41,0x00},
    {0x02,0x04,0x08,0x10,0x20}, {0x00,0x41,0x41,0x7F,0x00}, {0x04,0x02,0x01,0x02,0x04},
    {0x40,0x40,0x40,0x40,0x40}, {0x00,0x01,0x02,0x04,0x00}, {0x20,0x54,0x54,0x54,0x78},
    {0x7F,0x48,0x44,0x44,0x38}, {0x38,0x44,0x44,0x44,0x20}, {0x38,0x44,0x44,0x48,0x7F},
    {0x38,0x54,0x54,0x54,0x18}, {0x08,0x7E,0x09,0x01,0x02}, {0x0C,0x52,0x52,0x52,0x3E},
    {0x7F,0x08,0x04,0x04,0x78}, {0x00,0x44,0x7D,0x40,0x00}, {0x20,0x40,0x44,0x3D,0x00},
    {0x7F,0x10,0x28,0x44,0x00}, {0x00,0x41,0x7F,0x40,0x00}, {0x7C,0x04,0x18,0x04,0x78},
    {0x7C,0x08,0x04,0x04,0x78}, {0x38,0x44,0x44,0x44,0x38}, {0x7C,0x14,0x14,0x14,0x08},
    {0x08,0x14,0x14,0x18,0x7C}, {0x7C,0x08,0x04,0x04,0x08}, {0x48,0x54,0x54,0x54,0x20},
    {0x04,0x3F,0x44,0x40,0x20}, {0x3C,0x40,0x40,0x20,0x7C}, {0x1C,0x20,0x40,0x20,0x1C},
    {0x3C,0x40,0x30,0x40,0x3C}, {0x44,0x28,0x10,0x28,0x44}, {0x0C,0x50,0x50,0x50,0x3C},
    {0x44,0x64,0x54,0x4C,0x44}, {0x00,0x08,0x36,0x41,0x00}, {0x00,0x00,0x7F,0x00,0x00},
    {0x00,0x41,0x36,0x08,0x00}, {0x10,0x08,0x08,0x10,0x08}
};

static void FSX_EXT draw_emergency_text(uint32_t frame, uint32_t x, uint32_t y,
                                        const char *text, uint16_t color, uint32_t scale)
{
    uint16_t c = safe_color(color);
    if (!text) return;
    if (scale == 0u) scale = 1u;
    for (const uint8_t *p = (const uint8_t *)text; *p != 0u && x < DISPLAY_W; ++p) {
        uint32_t idx = (*p >= 0x20u && *p <= 0x7Eu) ? (uint32_t)(*p - 0x20u) : 0u;
        const uint8_t *cols = emergency_font_5x7[idx];
        for (uint32_t col = 0u; col < 5u; ++col) {
            uint8_t bits = cols[col];
            for (uint32_t row = 0u; row < 7u; ++row) {
                if ((bits & (1u << row)) != 0u)
                    fill_rect(frame, x + col * scale, y + row * scale, scale, scale, c);
            }
        }
        x += 6u * scale;
    }
}

static uint32_t FSX_AUX crc32_ieee(const uint8_t *data, uint32_t size);
static void FSX_AUX copy_bytes(uint8_t *dst, const volatile uint8_t *src, uint32_t n);
static void FSX_AUX delay_ticks(int32_t ticks);
static void FSX_COLD load_sd_font_atlas(void);

/* IEEE 802.3 CRC-32 (4-bit nibble table: 64 B rodata, ~4x faster SWAP CRC) */
static uint32_t FSX_AUX crc32_update(uint32_t crc, const uint8_t *data, uint32_t size)
{
    static const uint32_t tbl[16] = {
        0x00000000u, 0x1DB71064u, 0x3B6E20C8u, 0x26D930ACu,
        0x76DC4190u, 0x6B6B51F4u, 0x4DB26158u, 0x5005713Cu,
        0xEDB88320u, 0xF00F9344u, 0xD6D6A3E8u, 0xCB61B38Cu,
        0x9B64C2B0u, 0x86D3D2D4u, 0xA00AE278u, 0xBDBDF21Cu,
    };
    for (uint32_t i = 0u; i < size; ++i) {
        crc ^= data[i];
        crc = (crc >> 4) ^ tbl[crc & 0x0Fu];
        crc = (crc >> 4) ^ tbl[crc & 0x0Fu];
    }
    return crc;
}

static uint32_t FSX_COLD crc32_update_byte_table(uint32_t crc, const uint8_t *data,
                                                   uint32_t size, const uint32_t *table)
{
    for (uint32_t i = 0u; i < size; ++i)
        crc = (crc >> 8) ^ table[(crc ^ data[i]) & 0xFFu];
    return crc;
}

static void FSX_COLD crc32_init_byte_table(uint32_t *table)
{
    for (uint32_t i = 0u; i < 256u; ++i) {
        uint32_t value = i;
        for (uint32_t bit = 0u; bit < 8u; ++bit) {
            const uint32_t mask = 0u - (value & 1u);
            value = (value >> 1) ^ (0xEDB88320u & mask);
        }
        table[i] = value;
    }
}

static uint32_t FSX_AUX crc32_ieee(const uint8_t *data, uint32_t size)
{
    return ~crc32_update(0xFFFFFFFFu, data, size);
}

static uint32_t FSX_AUX gf2_matrix_times(const uint32_t *mat, uint32_t vec)
{
    uint32_t sum = 0u;
    while (vec != 0u) {
        if ((vec & 1u) != 0u)
            sum ^= *mat;
        vec >>= 1;
        ++mat;
    }
    return sum;
}

static void FSX_AUX gf2_matrix_square(uint32_t *square, const uint32_t *mat)
{
    for (uint32_t n = 0u; n < 32u; ++n)
        square[n] = gf2_matrix_times(mat, mat[n]);
}

static uint32_t FSX_COLD crc32_combine(uint32_t crc1, uint32_t crc2, uint32_t len2)
{
    uint32_t even[32];
    uint32_t odd[32];
    if (len2 == 0u)
        return crc1;
    odd[0] = 0xEDB88320u;
    uint32_t row = 1u;
    for (uint32_t n = 1u; n < 32u; ++n) {
        odd[n] = row;
        row <<= 1;
    }
    gf2_matrix_square(even, odd);
    gf2_matrix_square(odd, even);
    do {
        gf2_matrix_square(even, odd);
        if ((len2 & 1u) != 0u)
            crc1 = gf2_matrix_times(even, crc1);
        len2 >>= 1;
        if (len2 == 0u)
            break;
        gf2_matrix_square(odd, even);
        if ((len2 & 1u) != 0u)
            crc1 = gf2_matrix_times(odd, crc1);
        len2 >>= 1;
    } while (len2 != 0u);
    return crc1 ^ crc2;
}

static void FSX_AUX clear_cold_code(void)
{
    volatile uint8_t *dst = (volatile uint8_t *)(uintptr_t)COLD_REGION_START;
    for (uint32_t i = 0u; i < COLD_REGION_END - COLD_REGION_START; ++i)
        dst[i] = 0xFFu;
    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(
        (void *)(uintptr_t)COLD_REGION_START, COLD_REGION_END - COLD_REGION_START);
    CALL(void (*)(void *, uint32_t), CACHE_INV_DCACHE)(
        (void *)(uintptr_t)COLD_REGION_START, COLD_REGION_END - COLD_REGION_START);
    CALL(void (*)(uint32_t, uint32_t), CACHE_INV_ICACHE)(0u, 0u);
    __asm__ volatile("dsb sy\nisb sy" ::: "memory");
}

/* Preserve the unused A-tail before staging animation code there in full mode. */
static uint32_t FSX_COLD swap_presave_a_tail(void)
{
    uint32_t zero = 0u;
    uint32_t rem = A_TAIL_SWAP_SIZE;
    uint32_t off = SWAP_A_TAIL_FILE_OFFSET;
    const uint8_t *src = (const uint8_t *)(uintptr_t)A_TAIL_START;
    uint32_t crc = 0xFFFFFFFFu;
    uint32_t total_t0 = pmccntr_read();
    void *fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(swap_file_path, fopen_rpb);
    if (!fp)
        return 0u;
    if (CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, FSX_SEEK_END) != 0) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        return 0u;
    }
    ++swap_ctx.swap_seek_count;
    int32_t fsz = verified_fat_ftell(fp);
    if (fsz < (int32_t)SWAP_MIN_FILE_BYTES ||
        CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, FSX_SEEK_SET) != 0) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        return 0u;
    }
    ++swap_ctx.swap_seek_count;
    if (CALL(uint32_t (*)(const void *, uint32_t, uint32_t, void *), FAT_FWRITE)(
            &zero, 1u, sizeof(zero), fp) != sizeof(zero)) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        return 0u;
    }
    swap_ctx.swap_write_bytes += sizeof(zero);
    if (CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(
            fp, (int32_t)off, FSX_SEEK_SET) != 0) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        return 0u;
    }
    ++swap_ctx.swap_seek_count;
    while (rem > 0u) {
        uint32_t chunk = (rem > SWAP_CHUNK_BYTES) ? SWAP_CHUNK_BYTES : rem;
        uint32_t t0 = pmccntr_read();
        crc = crc32_update(crc, src, chunk);
        swap_ctx.swap_crc_cycles += pmccntr_read() - t0;
        t0 = pmccntr_read();
        if (CALL(uint32_t (*)(const void *, uint32_t, uint32_t, void *), FAT_FWRITE)(
                src, 1u, chunk, fp) != chunk) {
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            return 0u;
        }
        swap_ctx.swap_sd_write_cycles += pmccntr_read() - t0;
        swap_ctx.swap_write_bytes += chunk;
        src += chunk;
        rem -= chunk;
    }
    void *vol = ((uintptr_t)fp >= 0x60000000u) ? *(void * const *)fp : fp;
    int32_t rc_flush = CALL(int32_t (*)(void *), FAT_FFLUSH)(vol);
    int32_t rc_close = CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    if (rc_flush != 0 || rc_close != 0)
        return 0u;
    swap_ctx.cold_a_tail_crc = ~crc;
    swap_ctx.cold_a_tail_saved = 1u;
    swap_ctx.cold_a_tail_backup_cycles += pmccntr_read() - total_t0;
    return 1u;
}

static uint32_t FSX_AUX load_cold_code(void)
{
    uint32_t linked_size = (uint32_t)((uintptr_t)__fsx_second_end -
                                      (uintptr_t)__fsx_second_start);
    uint32_t linked_ext_size = (uint32_t)((uintptr_t)__fsx_second_ext_end -
                                          (uintptr_t)__fsx_second_ext_start);
    cold_blob_header_t meta;
    if (linked_size == 0u || linked_size > COLD_PAYLOAD_LIMIT ||
        linked_ext_size == 0u || linked_size + linked_ext_size > COLD_PAYLOAD_LIMIT ||
        linked_size > COLD_REGION_END - COLD_CODE_ADDR ||
        linked_ext_size > A_TAIL_RUNTIME_END - A_TAIL_START ||
        ((*(const volatile uint32_t *)(uintptr_t)FAT_MOUNT_FLAGS & 0xC0u) != 0xC0u)) {
        clear_cold_code();
        return 0u;
    }

    void *fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(swap_file_path, fopen_rb);
    if (!fp) {
        clear_cold_code();
        return 0u;
    }

    uint32_t size_ok = CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, FSX_SEEK_END) == 0;
    int32_t file_size = size_ok ? verified_fat_ftell(fp) : -1;
    size_ok = file_size >= 0 && (uint32_t)file_size >= SWAP_MIN_FILE_BYTES;
    uint32_t ok = size_ok &&
        CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, (int32_t)COLD_META_OFFSET, FSX_SEEK_SET) == 0 &&
        CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
            &meta, 1u, sizeof(meta), fp) == sizeof(meta) &&
        meta.magic == COLD_META_MAGIC && meta.version == COLD_META_VERSION &&
        meta.size == cold_expected_size && meta.crc32 == cold_expected_crc &&
        meta.ext_size == cold_expected_ext_size && meta.ext_crc32 == cold_expected_ext_crc &&
        meta.size == linked_size && meta.size <= COLD_PAYLOAD_LIMIT &&
        meta.ext_size == linked_ext_size &&
        COLD_PAYLOAD_OFFSET + meta.size + meta.ext_size <= SWAP_DATA_OFFSET;
    if (ok != 0u) {
        ok = CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(
                 fp, (int32_t)COLD_PAYLOAD_OFFSET, FSX_SEEK_SET) == 0 &&
             CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
                 (void *)(uintptr_t)COLD_CODE_ADDR, 1u, meta.size, fp) == meta.size &&
             crc32_ieee((const uint8_t *)(uintptr_t)COLD_CODE_ADDR, meta.size) == meta.crc32;
    }
    (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    if (ok == 0u) {
        clear_cold_code();
        return 0u;
    }

    /* The compatibility probe is cold code. Publish the verified bytes and
       invalidate I-cache/branch prediction before the first cold instruction. */
    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(
        (void *)(uintptr_t)COLD_CODE_ADDR, meta.size);
    CALL(void (*)(uint32_t, uint32_t), CACHE_INV_ICACHE)(0u, 0u);
    __asm__ volatile("dsb sy\n\tisb sy" ::: "memory");

#if FSX_SWAP_LEAN
    {
        uint32_t swap_mode = swap_lean_runtime_ok();
        swap_ctx.swap_fallback = (swap_mode == 0u) ? 2u :
                                 (swap_mode == 2u) ? 3u : 0u;
    }
#else
    swap_ctx.swap_fallback = 1u;
#endif
    if ((swap_ctx.swap_fallback == 1u || swap_ctx.swap_fallback == 2u) &&
        swap_presave_a_tail() == 0u) {
        clear_cold_code();
        return 0u;
    }
    fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(swap_file_path, fopen_rb);
    if (!fp ||
        CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(
            fp, (int32_t)(COLD_PAYLOAD_OFFSET + meta.size), FSX_SEEK_SET) != 0 ||
        CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
            (void *)(uintptr_t)A_TAIL_START, 1u, meta.ext_size, fp) != meta.ext_size ||
        crc32_ieee((const uint8_t *)(uintptr_t)A_TAIL_START, meta.ext_size) != meta.ext_crc32) {
        if (fp)
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        clear_cold_code();
        return 0u;
    }
    (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);

    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(
        (void *)(uintptr_t)COLD_CODE_ADDR, meta.size);
    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(
        (void *)(uintptr_t)A_TAIL_START, meta.ext_size);
    CALL(void (*)(uint32_t, uint32_t), CACHE_INV_ICACHE)(0u, 0u);
    __asm__ volatile("dsb sy\nisb sy" ::: "memory");
    return 1u;
}

/* --- GR1/GR2 double-buffer management --- */
uint32_t FSX_EXT fsx_current_framebuffer(void)
{
    uint32_t addr = *(const volatile uint32_t *)(uintptr_t)GR1_SHADOW_PTR;
    if (addr == FB1_ADDR || addr == FB4_ADDR) {
        fsx_gr1_src = FB_SRC_SHADOW;
        return addr;
    }
    if ((*(const volatile uint32_t *)(uintptr_t)GR1_FLM_RD & 1u) != 0u) {
        addr = *(const volatile uint32_t *)(uintptr_t)GR1_FLM2;
        if (addr == FB1_ADDR || addr == FB4_ADDR) {
            fsx_gr1_src = FB_SRC_FLM2;
            return addr;
        }
    }
    fsx_gr1_src = FB_SRC_NONE;
    return 0u;
}

static uint32_t FSX_COLD select_gr2_framebuffer(uint32_t *src_out)
{
    uint32_t addr = *(const volatile uint32_t *)(uintptr_t)GR2_SHADOW_PTR;
    if (addr == FB0_ADDR || addr == FB3_ADDR) {
        *src_out = FB_SRC_SHADOW;
        return addr;
    }
    if ((*(const volatile uint32_t *)(uintptr_t)GR2_FLM_RD & 1u) != 0u) {
        addr = *(const volatile uint32_t *)(uintptr_t)GR2_FLM2;
        if (addr == FB0_ADDR || addr == FB3_ADDR) {
            *src_out = FB_SRC_FLM2;
            return addr;
        }
    }
    *src_out = FB_SRC_FALLBACK;
    return FB0_ADDR;
}

static void clear_gr2_overlay(void);

static void FSX_AUX vdc_layer_disable(uint32_t layer)
{
    (void)CALL(int32_t (*)(uint32_t, uint32_t), VDC5_LAYER_DISABLE)(0u, layer);
}

static void FSX_AUX vdc_layer_enable(uint32_t layer, uint8_t mode)
{
    uint8_t *mode_ptr = &mode;
    uint8_t **mode_ref = &mode_ptr;
    (void)CALL(int32_t (*)(uint32_t, uint32_t, void *), VDC5_LAYER_ENABLE)(0u, layer, mode_ref);
}

/* Stock GR0/GR1 stay visible until the first FSX frame is on GR2, so the
   radio screen never goes black while SWAP is saved in the background. */
static uint32_t fsx_layers_committed FSX_DATA = 1u;

static void FSX_AUX vdc_commit_single_layer(void)
{
    if (fsx_layers_committed != 0u)
        return;
    vdc_layer_disable(3u); /* GR0 */
    vdc_layer_disable(4u); /* GR1 */
    (void)CALL(int32_t (*)(uint32_t, uint32_t, uint32_t, const void *), VDC5_COLOR_KEY)(0u, 5u, 0u, 0);
    fsx_layers_committed = 1u;
}

static void FSX_COLD vdc_enter_plugin_mode(void)
{
    fsx.gr1_front = swap_ctx.saved_gr1_front;
    fsx.gr1_back = swap_ctx.saved_gr1_back;
    fsx_layers_committed = 0u;
    fsx_single_layer = 1u;
    uint32_t gr2_src = FB_SRC_NONE;
    fsx.gr2_frame = select_gr2_framebuffer(&gr2_src);
    fsx.gr2_src = gr2_src;
    *(volatile uint32_t *)(uintptr_t)GR2_SHADOW_PTR = fsx.gr2_frame;
    __asm__ volatile("dsb sy" ::: "memory");
    (void)CALL(int32_t (*)(uint32_t, uint32_t, void *), VDC5_CHANGE_READ)(
        0u, 5u, (void *)(uintptr_t)GR2_SHADOW_PTR);
    /* Keep the saved GR2 front visible until the first full SPLASH frame
       has been copied into the inactive, synchronously saved back buffer. */
    fsx_splash_first_pending = 1u;
}

static void FSX_COLD vdc_begin_return_animation(void)
{
    fsx.desktop_visible = 0u;
    fsx.gr1_front = swap_ctx.saved_gr1_front;
    fsx.gr1_back = swap_ctx.saved_gr1_back;
    *(volatile uint32_t *)(uintptr_t)GR1_SHADOW_PTR = fsx.gr1_front;
    __asm__ volatile("dsb sy" ::: "memory");
    (void)CALL(int32_t (*)(uint32_t, uint32_t, void *), VDC5_CHANGE_READ)(
        0u, 4u, (void *)(uintptr_t)GR1_SHADOW_PTR);
    vdc_layer_enable(4u, 3u);
    vdc_layer_disable(5u);
    fsx_single_layer = 0u;
    fsx.gr1_synced = 0u;
}

static void FSX_AUX vdc_restore_radio_layers(void)
{
    fsx.desktop_visible = 0u;
    vdc_layer_enable(3u, 2u);
    vdc_layer_enable(4u, 3u);
    vdc_layer_enable(5u, 3u);
    (void)CALL(int32_t (*)(uint32_t, uint32_t, uint32_t, const void *), VDC5_COLOR_KEY)(0u, 3u, 1u, 0);
    (void)CALL(int32_t (*)(uint32_t, uint32_t, uint32_t, const void *), VDC5_COLOR_KEY)(0u, 4u, 1u, 0);
    (void)CALL(int32_t (*)(uint32_t, uint32_t, uint32_t, const void *), VDC5_COLOR_KEY)(0u, 5u, 1u, 0);
    fsx_single_layer = 0u;
}

/* Called from the stock TID 64 sleep-return hook after one complete root frame. */
void FSX_AUX fsx_root_redraw_progress(void)
{
    if (swap_ctx.redraw_pending == 0u)
        return;

    uint32_t elapsed = pmccntr_read() - swap_ctx.redraw_start_cycles;
    if ((swap_ctx.hdr.entry_id & SWAP_HEADER_MODE_LEAN) == 0u) {
        if (elapsed >= REDRAW_TIMEOUT_CYCLES)
            swap_ctx.redraw_timeout = 1u;
        swap_ctx.redraw_start_cycles = elapsed;
        swap_ctx.redraw_pending = 0u;
        append_swap_timing("exit");
        clear_cold_code();
        return;
    }
    uint8_t opcode = *(const volatile uint8_t *)(uintptr_t)SNAPSHOT;
    uint32_t page_ready = swap_screen_opcode_is_supported(opcode);
    if (page_ready == 0u || swap_ctx.redraw_stage != 0u ||
        elapsed >= REDRAW_TIMEOUT_CYCLES) {
        if (swap_ctx.redraw_stage == 0u) {
            if (elapsed >= REDRAW_TIMEOUT_CYCLES)
                swap_ctx.redraw_timeout = 1u;
            *(volatile uint8_t *)(uintptr_t)(0x607C07B4u + 5u) = 1u;
            (void)CALL(void (*)(const void *, void *, uint32_t, uint32_t),
                       STOCK_PAGE_REFRESH)(
                (const void *)(uintptr_t)SNAPSHOT,
                (void *)(uintptr_t)RADIO_INIT_BUF, 1u,
                *(const volatile uint8_t *)(uintptr_t)(UI_SCREEN_GUARD + 5u));
            __asm__ volatile("dsb sy" ::: "memory");
            swap_ctx.redraw_stage = 1u;
            return;
        }

        (void)swap_restore_scope_band_after_frame();
        vdc_restore_radio_layers();
        __asm__ volatile("dsb sy" ::: "memory");
        swap_ctx.redraw_start_cycles = pmccntr_read() - swap_ctx.redraw_start_cycles;
        swap_ctx.redraw_pending = 0u;
        append_swap_timing("exit");
        clear_cold_code();
    } else {
        /* The just-finished stock frame redrew the supported radio page. */
        (void)swap_restore_scope_band_after_frame();
        vdc_restore_radio_layers();
        __asm__ volatile("dsb sy" ::: "memory");
        swap_ctx.redraw_start_cycles = pmccntr_read() - swap_ctx.redraw_start_cycles;
        swap_ctx.redraw_pending = 0u;
        append_swap_timing("exit");
        clear_cold_code();
    }
}

static void clear_gr2_overlay(void)
{
    uint16_t clear = (fsx_single_layer != 0u) ? 0x0000u : COLOR_TRANSPARENT;
    uint32_t back = (fsx.gr2_frame == FB0_ADDR) ? FB3_ADDR : FB0_ADDR;
    /* GR2 is the only visible layer in plugin mode. Keep its current front
       intact; the next present writes the complete animation frame to back
       before flip_gr1_to_back makes that buffer visible. */
    if (fsx.in_plugin == 0u)
        fill_rect(fsx.gr2_frame, 0u, 0u, DISPLAY_W, DISPLAY_H, clear);
    fill_rect(back, 0u, 0u, DISPLAY_W, DISPLAY_H, clear);
}

static void FSX_AUX flip_gr1_to_back(void)
{
    ++fsx_platform_heartbeat;
    if (fsx_exit_first_pending != 0u && swap_ctx.anim_io_mode == 2u) {
        vdc_begin_return_animation();
        fsx_exit_first_pending = 0u;
        return;
    }
    if (fsx_single_layer != 0u) {
        if (fsx_splash_first_pending != 0u ||
            (swap_ctx.anim_io_mode == 1u && swap_ctx.gr2_front_saved == 0u))
            return;
        uint32_t next_front = (fsx.gr2_frame == FB0_ADDR) ? FB3_ADDR : FB0_ADDR;
        *(volatile uint32_t *)(uintptr_t)GR2_SHADOW_PTR = next_front;
        __asm__ volatile("dsb sy" ::: "memory");
        fsx.flip_last_rc = (uint32_t)CALL(int32_t (*)(uint32_t, uint32_t, void *),
                                          VDC5_CHANGE_READ)(0u, 5u, (void *)(uintptr_t)GR2_SHADOW_PTR);
        vdc_commit_single_layer();
        fsx.gr2_frame = next_front;
        ++fsx.flip_count;
        return;
    }
    if (fsx_fallback_active != 0u)
        return;
    /* EXIT runs on one saved GR1 buffer while the other is restored async. */
    if (swap_ctx.anim_io_mode == 2u)
        return;
    uint32_t next_front = fsx.gr1_back;
    uint32_t prev_front = fsx.gr1_front;
    *(volatile uint32_t *)(uintptr_t)GR1_SHADOW_PTR = next_front;
    __asm__ volatile("dsb sy" ::: "memory");
    fsx.flip_last_rc = (uint32_t)CALL(int32_t (*)(uint32_t, uint32_t, void *),
                                      VDC5_CHANGE_READ)(0u, 4u, (void *)(uintptr_t)GR1_SHADOW_PTR);
    fsx.gr1_front = next_front;
    fsx.gr1_back = prev_front;
    ++fsx.flip_count;
}

static void FSX_COLD present_splash_first_frame_if_ready(void)
{
    /* saved GR2 back was saved synchronously; switching the display to it does
       not touch the still-saving GR2 front, so present it as soon as frame 0 is ready. */
    if (fsx_splash_first_pending == 0u || swap_ctx.anim_io_error != 0u ||
        (swap_ctx.anim_io_mode != 0u && swap_ctx.save_open == 0u))
        return;
    uint32_t first_frame = swap_ctx.saved_gr2_back;
    *(volatile uint32_t *)(uintptr_t)GR2_SHADOW_PTR = first_frame;
    __asm__ volatile("dsb sy" ::: "memory");
    fsx.flip_last_rc = (uint32_t)CALL(int32_t (*)(uint32_t, uint32_t, void *),
                                      VDC5_CHANGE_READ)(0u, 5u, (void *)(uintptr_t)GR2_SHADOW_PTR);
    vdc_commit_single_layer();
    fsx.gr2_frame = first_frame;
    ++fsx.flip_count;
    fsx_splash_first_pending = 0u;
}

/* Present a cacheable offscreen buffer through the active single-layer or stock GR1 path. */
static void FSX_AUX present_buffer_ex(uint32_t src_addr, uint32_t dirty_y, uint32_t dirty_h, uint32_t sync_both)
{
    const uint16_t *src = (const uint16_t *)(uintptr_t)src_addr;
    if (fsx_single_layer != 0u) {
        if (dirty_h < DISPLAY_H && fsx.gr1_synced == 0u) {
            dirty_y = 0u;
            dirty_h = DISPLAY_H;
            sync_both = 1u;
        }
        const uint16_t *row_src = src + dirty_y * DISPLAY_W;
        uint32_t back = (fsx.gr2_frame == FB0_ADDR) ? FB3_ADDR : FB0_ADDR;
        api_blit_rect(back, row_src, 0u, dirty_y, DISPLAY_W, dirty_h, DISPLAY_W);
        flip_gr1_to_back();
        if (sync_both != 0u || dirty_h < DISPLAY_H) {
            back = (fsx.gr2_frame == FB0_ADDR) ? FB3_ADDR : FB0_ADDR;
            api_blit_rect(back, row_src, 0u, dirty_y, DISPLAY_W, dirty_h, DISPLAY_W);
            if (dirty_y == 0u && dirty_h >= DISPLAY_H)
                fsx.gr1_synced = 1u;
        } else {
            fsx.gr1_synced = 0u;
        }
    } else if (fsx_fallback_active == 0u) {
        if (dirty_h < DISPLAY_H && fsx.gr1_synced == 0u) {
            dirty_y = 0u;
            dirty_h = DISPLAY_H;
            sync_both = 1u;
        }
        const uint16_t *row_src = src + dirty_y * DISPLAY_W;
        api_blit_rect(fsx.gr1_back, row_src, 0u, dirty_y, DISPLAY_W, dirty_h, DISPLAY_W);
        flip_gr1_to_back();
        if (sync_both != 0u || dirty_h < DISPLAY_H) {
            api_blit_rect(fsx.gr1_back, row_src, 0u, dirty_y, DISPLAY_W, dirty_h, DISPLAY_W);
            if (dirty_y == 0u && dirty_h >= DISPLAY_H)
                fsx.gr1_synced = 1u;
        } else {
            fsx.gr1_synced = 0u;
        }
    } else {
        const uint16_t *row_src = src + dirty_y * DISPLAY_W;
        ++fsx_platform_heartbeat;
        api_blit_rect(FB1_ADDR, row_src, 0u, dirty_y, DISPLAY_W, dirty_h, DISPLAY_W);
        api_blit_rect(FB4_ADDR, row_src, 0u, dirty_y, DISPLAY_W, dirty_h, DISPLAY_W);
        if (dirty_y == 0u && dirty_h >= DISPLAY_H)
            fsx.gr1_synced = 1u;
    }
}

/* --- 32 KiB stack-bottom canary, pool canary & cacheable-first dynamic pool --- */
static void FSX_AUX init_stack_canary(void)
{
    volatile uint32_t *p = (volatile uint32_t *)(uintptr_t)FSX_STACK_BOTTOM;
    for (uint32_t i = 0u; i < STACK_CANARY_WORDS; ++i)
        p[i] = 0xA55A5AA5u ^ (i * 0x01010101u);
    uint32_t cur_sp = 0u;
    __asm__ volatile("mov %0, sp" : "=r"(cur_sp));
    uint32_t paint_start = FSX_STACK_BOTTOM + STACK_CANARY_WORDS * 4u;
    uint32_t paint_end = (cur_sp > paint_start + 128u && cur_sp <= FSX_STACK_TOP)
                             ? (cur_sp - 128u) : paint_start;
    for (uint32_t a = paint_start; a < paint_end; ++a)
        *(volatile uint8_t *)(uintptr_t)a = 0xCCu;
    fsx.stack_ok = 1u;
}

static uint32_t FSX_AUX check_stack_canary(void)
{
    const volatile uint32_t *p = (const volatile uint32_t *)(uintptr_t)FSX_STACK_BOTTOM;
    for (uint32_t i = 0u; i < STACK_CANARY_WORDS; ++i) {
        if (p[i] != (0xA55A5AA5u ^ (i * 0x01010101u))) {
            fsx.stack_ok = 0u;
            return 0u;
        }
    }
    fsx.stack_ok = 1u;
    return 1u;
}

static void FSX_AUX init_pool_canary(void)
{
    if (swap_ctx.anim_io_mode != 0u) {
        fsx_pool_guard = POOL_GUARD_MAGIC;
        fsx.pool_ok = 1u;
        return;
    }
    volatile uint32_t *p = (volatile uint32_t *)(uintptr_t)A_TAIL_CANARY_ADDR;
    for (uint32_t i = 0u; i < POOL_CANARY_WORDS; ++i)
        p[i] = 0x5AA5A55Au ^ (i * 0x01010101u);
    fsx_pool_guard = POOL_GUARD_MAGIC;
    fsx.pool_ok = 1u;
}

static uint32_t FSX_AUX check_pool_canary(void)
{
    const volatile uint32_t *p = (const volatile uint32_t *)(uintptr_t)A_TAIL_CANARY_ADDR;
    if (fsx_pool_guard != POOL_GUARD_MAGIC) {
        fsx.pool_ok = 0u;
        return 0u;
    }
    for (uint32_t i = 0u; i < POOL_CANARY_WORDS; ++i) {
        if (p[i] != (0x5AA5A55Au ^ (i * 0x01010101u))) {
            fsx.pool_ok = 0u;
            return 0u;
        }
    }
    fsx.pool_ok = 1u;
    return 1u;
}

static uint32_t FSX_AUX api_check_canary(void)
{
    uint32_t sok = check_stack_canary();
    uint32_t pok = check_pool_canary();
    return (sok != 0u && pok != 0u) ? 1u : 0u;
}

static void FSX_AUX pool_reset(void)
{
    uint32_t swap_idle = (swap_ctx.anim_io_mode == 0u) ? 1u : 0u;
    uint32_t framebuffer_pool = (fsx_single_layer != 0u && fsx.swap_ready != 0u && swap_idle != 0u) ? 1u : 0u;
    uint32_t ext_end = (uint32_t)(uintptr_t)__fsx_second_ext_end;
    uint32_t tail_pool_start = (ext_end + (A_TAIL_POOL_ALIGN - 1u)) & ~(A_TAIL_POOL_ALIGN - 1u);
    static const uint32_t fb_addrs[3] = { FB1_ADDR, FB4_ADDR, FB2_POOL_ADDR };
    static const uint32_t fb_sizes[3] = { FB_BYTES, FB_BYTES, FB2_POOL_BYTES };

    if (tail_pool_start < A_TAIL_START || tail_pool_start > A_TAIL_CANARY_ADDR)
        tail_pool_start = A_TAIL_CANARY_ADDR;

    pool_segs[0].base = B1_PLUGIN_STAGING_START;
    pool_segs[0].size = B1_PLUGIN_STAGING_SIZE;
    pool_segs[0].used = 0u;
    pool_segs[0].active = swap_idle;
    pool_segs[1].base = tail_pool_start;
    pool_segs[1].size = swap_idle ? (A_TAIL_CANARY_ADDR - tail_pool_start) : 0u;
    pool_segs[1].used = 0u;
    pool_segs[1].active = swap_idle;
    for (uint32_t i = 0u; i < 3u; ++i) {
        pool_segs[i + 2u].base = fb_addrs[i];
        pool_segs[i + 2u].size = framebuffer_pool ? fb_sizes[i] : 0u;
        pool_segs[i + 2u].used = 0u;
        pool_segs[i + 2u].active = framebuffer_pool;
    }
    init_pool_canary();
}

static void *FSX_AUX api_pool_alloc(uint32_t bytes, uint32_t align)
{
    if (bytes == 0u)
        return 0;
    if (align < 4u)
        align = 4u;
    if ((align & (align - 1u)) != 0u)
        align = 16u;
    for (uint32_t i = 0u; i < 5u; ++i) {
        if (!pool_segs[i].active)
            continue;
        uint32_t cur = pool_segs[i].base + pool_segs[i].used;
        uint32_t aligned = (cur + (align - 1u)) & ~(align - 1u);
        uint32_t end = pool_segs[i].base + pool_segs[i].size;
        if (aligned <= end && bytes <= (end - aligned)) {
            pool_segs[i].used = (aligned - pool_segs[i].base) + bytes;
            return (void *)(uintptr_t)aligned;
        }
    }
    return 0;
}

static uint32_t FSX_AUX api_pool_avail(void)
{
    uint32_t total = 0u;
    for (uint32_t i = 0u; i < 5u; ++i) {
        if (pool_segs[i].active && pool_segs[i].size > pool_segs[i].used)
            total += (pool_segs[i].size - pool_segs[i].used);
    }
    return total;
}

/* --- Read-only radio state (15-opcode gated) --- */
static uint32_t FSX_AUX is_status_opcode(uint8_t op)
{
    switch (op) {
    case 0x20u: case 0x24u: case 0x2Au: case 0x2Bu:
    case 0x30u: case 0x31u: case 0x33u: case 0x37u:
    case 0x39u: case 0x3Au: case 0x40u: case 0x41u:
    case 0x50u: case 0x62u: case 0x70u:
        return 1u;
    default:
        return 0u;
    }
}

static uint8_t FSX_AUX calibrate_s_meter(uint8_t raw)
{
    if (raw <= 4u) return 0u;
    if (raw >= 240u) return 180u;
    return (uint8_t)(1u + u32_div((uint32_t)(raw - 4u) * 179u, 236u));
}

static uint32_t FSX_AUX decode_bcd5(const uint8_t *p)
{
    uint32_t val = 0u;
    for (uint32_t i = 0u; i < 5u; ++i) {
        uint32_t hi = (p[i] >> 4) & 0xFu;
        uint32_t lo = p[i] & 0xFu;
        if (hi > 9u) hi = 0u;
        if (lo > 9u) lo = 0u;
        val = val * 100u + hi * 10u + lo;
    }
    return val;
}

static void FSX_AUX copy_bytes(uint8_t *dst, const volatile uint8_t *src, uint32_t n)
{
    for (uint32_t i = 0u; i < n; ++i)
        dst[i] = src[i];
}

static uint32_t FSX_AUX api_get_radio_state(fsx_radio_state_t *out)
{
    const volatile uint8_t *live = (const volatile uint8_t *)(uintptr_t)SNAPSHOT;
    uint8_t op;

    if (!fsx.radio_cache_valid) {
        copy_bytes(radio_cache, (const volatile uint8_t *)(uintptr_t)RADIO_INIT_BUF, RADIO_PAGE_SIZE);
        fsx.radio_cache_valid = 1u;
        fsx.last_radio_opcode = radio_cache[0];
    }
    op = live[0];
    if (is_status_opcode(op)) {
        copy_bytes(radio_cache, live, RADIO_PAGE_SIZE);
        fsx.last_radio_opcode = op;
        fsx_radio_update_ms = fsx.uptime_ticks * 10u;
        fsx_radio_live_valid = 1u;
    }
    if (!out)
        return fsx.radio_cache_valid;

    out->valid = fsx.radio_cache_valid;
    out->active_vfo = ((radio_cache[0x01u] & 7u) != 0u) ? 1u : 0u;
    out->tx_active = ((radio_cache[0x7Bu] & 4u) != 0u) ? 1u : 0u;
    out->main_freq_hz = ((uint32_t)radio_cache[0x0Au] << 24) |
                        ((uint32_t)radio_cache[0x0Bu] << 16) |
                        ((uint32_t)radio_cache[0x0Cu] << 8)  |
                        ((uint32_t)radio_cache[0x0Du]);
    out->sub_freq_hz = decode_bcd5(&radio_cache[0xF4u]);
    out->main_mode = radio_cache[0xA3u];
    out->sub_mode = radio_cache[0xEFu];
    out->main_s_raw = radio_cache[0xCFu];
    out->main_s_cal = calibrate_s_meter(out->main_s_raw);
    out->sub_s_raw = radio_cache[0x11Bu];
    out->sub_s_cal = calibrate_s_meter(out->sub_s_raw);
    out->sub_meter_raw = radio_cache[0xD0u];
    out->last_opcode = (uint8_t)fsx.last_radio_opcode;
    return out->valid;
}

static uint32_t FSX_AUX api_get_radio_update_ms(void)
{
    return fsx_radio_update_ms;
}

static uint32_t FSX_AUX api_get_radio_live_valid(void)
{
    return fsx_radio_live_valid;
}

/* --- Input & timing --- */
typedef struct {
    uint32_t type;
    int32_t x;
    int32_t y;
} fsx_touch_event;

/*
 * P0-1/P0-4 root-cause fix: Stock TOUCH_GET (0x604040E0) returns exact enum:
 *   0 = IDLE (x=0, y=0)
 *   2 = PRESS/DOWN (x, y)
 *   3 = HOLD (x, y)
 *   4 = MOVE/RE-PRESS (x, y)
 *   1 = RELEASE/UP (x=0, y=0!)  <-- R6 mistakenly treated ev==1 as drag to x=0!
 *   5, 6 = SHORT RELEASE/UP
 */
static uint32_t FSX_AUX poll_touch_raw(int32_t *x, int32_t *y)
{
    fsx_touch_event ev = {0u, 0, 0};
    (void)CALL(int32_t (*)(fsx_touch_event *), TOUCH_GET)(&ev);
    uint32_t t = ev.type & 0xFFu;
    int32_t cx = 0, cy = 0;

    fsx.touch_raw_ev = t;
    if (t >= 2u && t <= 6u) {
        int16_t cx16 = 0, cy16 = 0;
        fsx.touch_pre_x = ev.x;
        fsx.touch_pre_y = ev.y;
        CALL(void (*)(int32_t, int32_t, int16_t *, int16_t *), TOUCH_CAL)(
            (int32_t)(int16_t)ev.x, (int32_t)(int16_t)ev.y, &cx16, &cy16);
        cx = (int32_t)cx16;
        cy = (int32_t)cy16;
        fsx.touch_cal_x = cx;
        fsx.touch_cal_y = cy;
        if (t <= 5u) {
            ++fsx.touch_count;
            fsx.touch_x = (uint32_t)cx;
            fsx.touch_y = (uint32_t)cy;
        }
    }
    if (x) *x = cx;
    if (y) *y = cy;
    return t;
}

/* Plugin-facing poll_touch: returns 1 on active press/hold/atomic-tap (2/3/4/5), 0 on idle/release (0/1/6). */
static uint32_t FSX_AUX api_poll_touch(int32_t *x, int32_t *y)
{
    ++fsx_platform_heartbeat;
    check_back_force_reenter();
    int32_t tx = 0, ty = 0;
    uint32_t raw = poll_touch_raw(&tx, &ty);
    if (raw == 2u || raw == 3u || raw == 4u || raw == 5u) {
        if (x) *x = tx;
        if (y) *y = ty;
        return 1u;
    }
    if (x) *x = 0;
    if (y) *y = 0;
    return 0u;
}

static void FSX_AUX drain_initial_touch(void)
{
    int32_t tx = 0, ty = 0;
    for (uint32_t i = 0u; i < 30u; ++i) {
        uint32_t raw = poll_touch_raw(&tx, &ty);
        if (raw == 0u)
            break;
        delay_ticks(1);
    }
}

static uint32_t FSX_AUX api_poll_keys(uint16_t *last_key)
{
    ++fsx_platform_heartbeat;
    check_back_force_reenter();
    const volatile uint16_t *keys = (const volatile uint16_t *)(uintptr_t)KEY_SLOTS;
    uint32_t mask = 0u;
    uint16_t key = 0u;
    for (uint32_t i = 0u; i < 4u; ++i) {
        uint16_t v = keys[i];
        if (v != 0u) {
            mask |= 1u << i;
            key = v;
        }
    }
    fsx.key_mask = mask;
    fsx.last_key = key;
    if (last_key) *last_key = key;
    return mask;
}

static int32_t FSX_AUX api_poll_encoder(uint32_t id)
{
    if (id >= 5u)
        return 0;
    return fsx_enc_exchange_zero(&fsx_enc_accum[id]);
}

static uint32_t FSX_AUX api_enc_claim(uint32_t mask)
{
    uint32_t prev = fsx_enc_claim_mask;
    fsx_enc_claim_mask = mask & 0x1Fu;
    return prev;
}

static uint32_t FSX_AUX api_set_back_mode(uint32_t mode)
{
    uint32_t prev = fsx_back_mode;
    fsx_back_mode = (mode != 0u) ? 1u : 0u;
    return prev;
}

static uint32_t FSX_AUX api_set_key_passthrough(uint32_t mask)
{
    uint32_t prev = fsx_key_passthrough_mask;
    fsx_key_passthrough_mask = mask;
    return prev;
}

static uint32_t FSX_AUX api_back_pending(void)
{
    ++fsx_platform_heartbeat;
    return (fsx_back_pending != 0u) ? 1u : 0u;
}

static uint32_t FSX_AUX api_lang(void)
{
    return (fsx_lang_plugin == FSX_LANG_ZH && fsx.font_atlas_ok != 0u)
               ? FSX_LANG_ZH : FSX_LANG_EN;
}

static uint32_t FSX_AUX api_pop_key_event(uint16_t *code, uint8_t *subtype)
{
    uint32_t tail = fsx_key_ring_tail;
    uint32_t head = fsx_key_ring_head;
    if (tail == head)
        return 0u;
    __asm__ volatile("dmb ish" ::: "memory");
    uint32_t idx = tail & (KEY_EVENT_CAPACITY - 1u);
    if (code) *code = fsx_key_ring[idx].code;
    if (subtype) *subtype = fsx_key_ring[idx].subtype;
    __asm__ volatile("dmb ish" ::: "memory");
    fsx_key_ring_tail = tail + 1u;
    return 1u;
}

static uint32_t FSX_AUX api_get_touch_diag(int32_t *cal_x, int32_t *cal_y,
                                           int32_t *pre_x, int32_t *pre_y, uint32_t *raw_ev)
{
    if (cal_x) *cal_x = fsx.touch_cal_x;
    if (cal_y) *cal_y = fsx.touch_cal_y;
    if (pre_x) *pre_x = fsx.touch_pre_x;
    if (pre_y) *pre_y = fsx.touch_pre_y;
    if (raw_ev) *raw_ev = fsx.touch_raw_ev;
    return (fsx.touch_raw_ev >= 2u && fsx.touch_raw_ev <= 6u) ? 1u : 0u;
}

static uint32_t FSX_AUX main_frame_sig(void)
{
    uint32_t c1 = crc32_ieee((const uint8_t *)(uintptr_t)SNAPSHOT, SNAPSHOT_SIZE);
    uint32_t c2 = crc32_ieee((const uint8_t *)(uintptr_t)RADIO_INIT_BUF, RADIO_PAGE_SIZE);
    return c1 ^ (c2 * 0x9E3779B1u);
}

static void FSX_AUX update_main_msg_count(void)
{
    uint32_t sig = main_frame_sig();
    if (sig != fsx.last_main_sig) {
        fsx.last_main_sig = sig;
        ++fsx.main_msg_count;
    }
}

static void FSX_AUX check_poweroff_pending(uint32_t dt_ticks);

static void FSX_AUX delay_ticks(int32_t ticks)
{
    uint32_t dt = (uint32_t)(ticks > 0 ? ticks : 1);
    /* Plugin worker tasks calling K->time.delay_ticks() must only sleep via NORTi
     * dly_tsk and NEVER run root UI-only polling (fsx_tx_poll, swap I/O, back/power). */
    if (fsx_ui_tid != 0u &&
        (uint32_t)(*(const volatile uint8_t *)(uintptr_t)0x608BFE10u) != fsx_ui_tid) {
        (void)CALL(int32_t (*)(int32_t), FSX_DLY_TSK)((int32_t)dt);
        return;
    }
    uint32_t t0 = pmccntr_read();
    uint32_t budget = (dt > UINT32_MAX / PMCCNTR_TICK_CYCLES)
        ? UINT32_MAX : dt * PMCCNTR_TICK_CYCLES;
    uint32_t used_io_budget = 0u;
    uint32_t steps_this_delay = 0u;
    uint32_t chunks_before = swap_ctx.io_chunk_count;
    fsx_anim_io_stop_reason = 0u;
    fsx_anim_io_budget_cycles = 0u;
    fsx_anim_io_elapsed_cycles = 0u;
    fsx_anim_io_chunks_last_delay = 0u;
    if (swap_ctx.anim_io_mode != 0u && swap_ctx.anim_io_error == 0u &&
        !(swap_ctx.anim_io_mode == 2u && swap_ctx.async_region >= 7u)) {
        fsx_anim_io_budget_cycles = budget;
        while (swap_ctx.anim_io_mode != 0u && swap_ctx.anim_io_error == 0u &&
               !(swap_ctx.anim_io_mode == 2u && swap_ctx.async_region >= 7u)) {
            uint32_t before = pmccntr_read();
            uint32_t elapsed = before - t0;
            uint32_t remaining = (elapsed < budget) ? budget - elapsed : 0u;
            /* Always perform at least one block per delay so SWAP I/O makes
               forward progress even when one SD block costs more than the whole
               delay budget (slow SD cards can exceed a frame's time budget). */
            if (steps_this_delay != 0u && remaining == 0u) {
                fsx_anim_io_stop_reason = 1u; /* PMCCNTR budget exhausted. */
                used_io_budget = 1u;
                break;
            }
            if (steps_this_delay != 0u && swap_ctx.io_chunk_cycles != 0u &&
                remaining < swap_ctx.io_chunk_cycles) {
                fsx_anim_io_stop_reason = 2u; /* Remaining time cannot fit one measured block. */
                used_io_budget = 1u;
                break;
            }
            swap_anim_io_step();
            ++steps_this_delay;
            uint32_t after = pmccntr_read();
            uint32_t cost = after - before;
            ++swap_ctx.io_chunk_count;
            if (cost != 0u) {
                uint32_t prior = swap_ctx.io_chunk_cycles;
                swap_ctx.io_chunk_cycles = (prior == 0u)
                    ? cost : (prior - prior / 4u) + cost / 4u;
            }
        }
        present_splash_first_frame_if_ready();
        used_io_budget = 1u;
        if (fsx_anim_io_stop_reason == 0u)
            fsx_anim_io_stop_reason = 3u; /* I/O completed or failed before budget expiry. */
        fsx_anim_io_chunks_last_delay = swap_ctx.io_chunk_count - chunks_before;
        fsx_anim_io_elapsed_cycles = pmccntr_read() - t0;
    }

    uint32_t sleep_ticks = dt;
    if (used_io_budget != 0u) {
        uint32_t elapsed = pmccntr_read() - t0;
        if (elapsed >= budget) {
            sleep_ticks = 0u;
        } else {
            uint32_t remaining = budget - elapsed;
            sleep_ticks = remaining / PMCCNTR_TICK_CYCLES +
                ((remaining % PMCCNTR_TICK_CYCLES) != 0u);
            if (sleep_ticks > dt)
                sleep_ticks = dt;
        }
    }
    /* Always yield at least one tick: when an SD block overruns the whole
       budget, the platform must still let other NORTi tasks run. */
    if (sleep_ticks == 0u)
        sleep_ticks = 1u;
    fsx.wait_result = (uint32_t)CALL(int32_t (*)(int32_t), FSX_DLY_TSK)((int32_t)sleep_ticks);
    fsx.uptime_ticks += dt;
    fsx_platform_heartbeat += dt;
    fsx_last_heartbeat_cycles = pmccntr_read();
    update_main_msg_count();
    fsx_tx_poll();
    if (fsx_pwr_long_pending != 0u && fsx.in_poweroff == 0u)
        check_poweroff_pending(dt);
    if (fsx_capture_toast_ticks > 0u) {
        if (fsx_capture_toast_ticks <= dt) {
            fsx_capture_toast_ticks = 0u;
            if (fsx_shell_service && fsx_shell_service->clear_capture_toast)
                fsx_shell_service->clear_capture_toast();
        } else {
            fsx_capture_toast_ticks -= dt;
        }
    }
    if (fsx_capture_pending != 0u && fsx.in_anim == 0u && fsx.swap_busy == 0u &&
        swap_ctx.anim_io_mode == 0u && fsx.in_poweroff == 0u) {
        if (fsx_shell_service && fsx_shell_service->handle_pending_capture)
            fsx_shell_service->handle_pending_capture();
    }
    if (fsx.in_plugin != 0u && fsx_back_pending != 0u &&
        fsx.in_anim == 0u && fsx.swap_busy == 0u && fsx.in_poweroff == 0u) {
        fsx_back_grace_ticks += dt;
        check_back_force_reenter();
    }
}

static uint32_t FSX_AUX api_get_uptime_ticks(void)
{
    return fsx.uptime_ticks;
}

static uint32_t FSX_AUX api_get_main_msg_count(void)
{
    update_main_msg_count();
    return fsx.main_msg_count;
}

static uint32_t FSX_AUX api_get_rtc_bcd(uint8_t out_bcd[7])
{
    (void)out_bcd;
    return 0u;
}

static uint32_t FSX_AUX api_get_tz_index(void)
{
    return (uint32_t)(*(const volatile uint8_t *)(uintptr_t)STOCK_TZ_INDEX);
}

/* MiSPO FAT ABI v4 wrappers */
static uint32_t FSX_AUX api_sd_is_mounted(void)
{
    return ((*(const volatile uint32_t *)(uintptr_t)FAT_MOUNT_FLAGS & 0xC0u) == 0xC0u) ? 1u : 0u;
}

uint32_t FSX_AUX fsx_host_sd_is_mounted(void)
{
    return api_sd_is_mounted();
}

uint32_t FSX_AUX fsx_is_ad_safe(void)
{
    return (fsx_active != 0u && swap_ctx.anim_io_mode == 0u &&
            fsx.in_poweroff == 0u && fsx.swap_busy == 0u) ? 1u : 0u;
}

static int32_t FSX_COLD plugin_handle_find(void *handle)
{
    for (uint32_t i = 0u; i < PLUGIN_FD_MAX; ++i) {
        if (plugin_fds[i].fp == handle)
            return (int32_t)i;
    }
    return -1;
}

static uint32_t FSX_COLD plugin_handle_close_failed(void *handle)
{
    int32_t slot = plugin_handle_find(handle);
    return (slot >= 0 && plugin_fds[(uint32_t)slot].close_failed != 0u) ? 1u : 0u;
}

static int32_t FSX_COLD plugin_handle_free_slot(void)
{
    for (uint32_t i = 0u; i < PLUGIN_FD_MAX; ++i) {
        if (plugin_fds[i].fp == 0)
            return (int32_t)i;
    }
    return -1;
}

static void FSX_COLD plugin_handle_clear(uint32_t i)
{
    plugin_fds[i].fp = 0;
    plugin_fds[i].is_write = 0u;
    plugin_fds[i].is_dir = 0u;
    plugin_fds[i].close_failed = 0u;
}

static void *FSX_COLD api_sd_fopen(const char *path, const char *mode)
{
    if (!path || !mode || !api_sd_is_mounted())
        return 0;
    int32_t slot = (fsx.in_plugin != 0u) ? plugin_handle_free_slot() : -1;
    if (fsx.in_plugin != 0u && slot < 0)
        return 0;
    void *fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(path, mode);
    if (fp && slot >= 0) {
        uint8_t is_w = 0u;
        for (const char *p = mode; *p != '\0'; ++p) {
            if (*p == 'w' || *p == 'a' || *p == '+') {
                is_w = 1u;
                break;
            }
        }
        plugin_fds[(uint32_t)slot].fp = fp;
        plugin_fds[(uint32_t)slot].is_write = is_w;
        plugin_fds[(uint32_t)slot].is_dir = 0u;
        plugin_fds[(uint32_t)slot].close_failed = 0u;
    }
    return fp;
}

static uint32_t FSX_AUX api_sd_fread(void *ptr, uint32_t size, uint32_t nmemb, void *fp)
{
    if (fp && plugin_handle_close_failed(fp))
        return (uint32_t)-1;
    if (!ptr || !fp || size == 0u || nmemb == 0u || !api_sd_is_mounted())
        return 0u;
    ++fsx_platform_heartbeat;
    return CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(ptr, size, nmemb, fp);
}

static uint32_t FSX_AUX api_sd_fwrite(const void *ptr, uint32_t size, uint32_t nmemb, void *fp)
{
    if (fp && plugin_handle_close_failed((void *)fp))
        return (uint32_t)-1;
    if (!ptr || !fp || size == 0u || nmemb == 0u || !api_sd_is_mounted())
        return 0u;
    ++fsx_platform_heartbeat;
    return CALL(uint32_t (*)(const void *, uint32_t, uint32_t, void *), FAT_FWRITE)(ptr, size, nmemb, fp);
}

static int32_t FSX_COLD api_sd_fseek(void *fp, int32_t offset, int32_t whence)
{
    if (fp && plugin_handle_close_failed(fp))
        return -1;
    if (!fp || !api_sd_is_mounted())
        return -1;
    return CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, offset, whence);
}

static int32_t FSX_COLD api_sd_fclose(void *fp)
{
    if (!fp)
        return -1;
    if (plugin_handle_close_failed(fp))
        return -1;
    int32_t rc = CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    int32_t slot = plugin_handle_find(fp);
    if (slot >= 0) {
        if (rc == 0)
            plugin_handle_clear((uint32_t)slot);
        else
            plugin_fds[(uint32_t)slot].close_failed = 1u;
    }
    return rc;
}

static uint32_t FSX_COLD has_active_write_fd(void)
{
    for (uint32_t i = 0u; i < PLUGIN_FD_MAX; ++i) {
        if (plugin_fds[i].fp != 0 && plugin_fds[i].is_dir == 0u && plugin_fds[i].is_write != 0u)
            return 1u;
    }
    return 0u;
}

static uint32_t FSX_COLD close_all_plugin_fds(void)
{
    uint32_t all_ok = 1u;
    for (uint32_t i = 0u; i < PLUGIN_FD_MAX; ++i) {
        void *fp = plugin_fds[i].fp;
        if (fp != 0) {
            /* A failed close may already have consumed the stock FAT handle.
             * Retain it during plugin execution, but never pass it to FAT twice. */
            if (plugin_fds[i].close_failed != 0u) {
                plugin_handle_clear(i);
                all_ok = 0u;
                continue;
            }
            int32_t flush_rc = 0;
            int32_t close_rc;
            if (plugin_fds[i].is_dir != 0u) {
                close_rc = CALL(int32_t (*)(void *), FAT_CLOSEDIR)(fp);
            } else {
                if (plugin_fds[i].is_write != 0u) {
                    if (api_sd_is_mounted()) {
                        void *vol = ((uintptr_t)fp >= 0x60000000u) ? *(void * const *)fp : fp;
                        flush_rc = CALL(int32_t (*)(void *), FAT_FFLUSH)(vol);
                    } else {
                        flush_rc = -1;
                    }
                }
                close_rc = CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            }
            if (close_rc == 0)
                plugin_handle_clear(i);
            else
                all_ok = 0u;
            if (flush_rc != 0)
                all_ok = 0u;
        }
    }
    return all_ok;
}

static void *FSX_COLD api_sd_opendir(const char *path)
{
    if (!path || !api_sd_is_mounted())
        return 0;
    int32_t slot = (fsx.in_plugin != 0u) ? plugin_handle_free_slot() : -1;
    if (fsx.in_plugin != 0u && slot < 0)
        return 0;
    void *dp = CALL(void *(*)(const char *), FAT_OPENDIR)(path);
    if (dp && slot >= 0) {
        plugin_fds[(uint32_t)slot].fp = dp;
        plugin_fds[(uint32_t)slot].is_write = 0u;
        plugin_fds[(uint32_t)slot].is_dir = 1u;
        plugin_fds[(uint32_t)slot].close_failed = 0u;
    }
    return dp;
}

static void *FSX_COLD api_sd_readdir(void *dp)
{
    if (dp && plugin_handle_close_failed(dp))
        return (void *)(uintptr_t)-1;
    if (!dp || !api_sd_is_mounted())
        return 0;
    return CALL(void *(*)(void *), FAT_READDIR)(dp);
}

static int32_t FSX_COLD api_sd_closedir(void *dp)
{
    if (!dp)
        return -1;
    if (plugin_handle_close_failed(dp))
        return -1;
    int32_t rc = CALL(int32_t (*)(void *), FAT_CLOSEDIR)(dp);
    int32_t slot = plugin_handle_find(dp);
    if (slot >= 0) {
        if (rc == 0)
            plugin_handle_clear((uint32_t)slot);
        else
            plugin_fds[(uint32_t)slot].close_failed = 1u;
    }
    return rc;
}

static int32_t FSX_AUX api_sd_mkdir(const char *path)
{
    if (!path || !api_sd_is_mounted() || !fsx_rom_sig_equal(FAT_MKDIR, fat_mkdir_sig))
        return -1;
    ++fsx_platform_heartbeat;
    return CALL(int32_t (*)(const char *), FAT_MKDIR)(path);
}

static int32_t FSX_COLD api_sd_remove(const char *path)
{
    if (!path || !api_sd_is_mounted() || !fsx_rom_sig_equal(FAT_REMOVE, fat_remove_sig))
        return -1;
    ++fsx_platform_heartbeat;
    return CALL(int32_t (*)(const char *), FAT_REMOVE)(path);
}

static int32_t FSX_COLD api_sd_rmdir(const char *path)
{
    if (!path || !api_sd_is_mounted() || !fsx_rom_sig_equal(FAT_REMOVE, fat_remove_sig))
        return -1;
    ++fsx_platform_heartbeat;
    fsx_allow_rmdir = 1u;
    int32_t rc = CALL(int32_t (*)(const char *), FAT_REMOVE)(path);
    fsx_allow_rmdir = 0u;
    return rc;
}

static int32_t FSX_COLD api_sd_rename(const char *old_path, const char *new_leaf)
{
    if (!old_path || !new_leaf || new_leaf[0] == '\0' || !api_sd_is_mounted())
        return -1;
    for (const char *p = new_leaf; *p != '\0'; ++p) {
        if (*p == '\\' || *p == '/' || *p == ':')
            return -1;
    }
    ++fsx_platform_heartbeat;
    if (!fsx_rom_sig_equal(FAT_RENAME, fat_rename_sig))
        return -1;
    return CALL(int32_t (*)(const char *, const char *), FAT_RENAME)(old_path, new_leaf);
}

static int32_t FSX_COLD api_sd_move(const char *old_path, const char *new_path)
{
    if (!old_path || !new_path || !api_sd_is_mounted() ||
        !fsx_rom_sig_equal(FAT_MOVE, fat_move_sig))
        return -1;
    ++fsx_platform_heartbeat;
    return CALL(int32_t (*)(const char *, const char *), FAT_MOVE)(old_path, new_path);
}

static int32_t FSX_COLD api_sd_ftell(void *fp)
{
    if (fp && plugin_handle_close_failed(fp))
        return -1;
    if (!fp || !api_sd_is_mounted())
        return -1;
    return verified_fat_ftell(fp);
}

/* Read-only audio capture tap (IRQ4 @ 0x60445170) */
static uint32_t FSX_COLD api_get_gr2_back_fb(void)
{
    if (fsx_single_layer != 0u || fsx.gr2_src != FB_SRC_FALLBACK)
        return (fsx.gr2_frame == FB0_ADDR) ? FB3_ADDR : FB0_ADDR;
    return 0u;
}static void FSX_AUX api_audiocap_disarm(void)
{
    fsx_audiocap_armed = 0u;
    __asm__ volatile("dmb ish" ::: "memory");
}

static uint32_t FSX_COLD api_audiocap_arm(int16_t *dst_buf, uint32_t max_samples)
{
    api_audiocap_disarm();
    if (!dst_buf || max_samples == 0u || max_samples > 0x7FFFFFFFu ||
        (uintptr_t)dst_buf > (0xFFFFFFFFu - max_samples * 2u))
        return 0u;
    fsx_audiocap_dst = dst_buf;
    fsx_audiocap_max = max_samples;
    fsx_audiocap_samples = 0u;
    fsx_audiocap_frames = 0u;
    fsx_audiocap_overflows = 0u;
    fsx_audiocap_first_header = 0u;
    fsx_audiocap_last_header = 0u;
    __asm__ volatile("dmb ish" ::: "memory");
    fsx_audiocap_armed = 1u;
    __asm__ volatile("dmb ish" ::: "memory");
    return 1u;
}

static void FSX_COLD api_audiocap_status(uint32_t *samples_captured, uint32_t *frames_seen,
                                        uint32_t *overflows, uint32_t *armed,
                                        uint32_t *first_frame_header, uint32_t *last_frame_header)
{
    if (samples_captured) *samples_captured = fsx_audiocap_samples;
    if (frames_seen) *frames_seen = fsx_audiocap_frames;
    if (overflows) *overflows = fsx_audiocap_overflows;
    if (armed) *armed = fsx_audiocap_armed;
    if (first_frame_header) *first_frame_header = fsx_audiocap_first_header;
    if (last_frame_header) *last_frame_header = fsx_audiocap_last_header;
}

void FSX_EXT fsx_audiocap_tap(const volatile uint16_t *frame)
{
    if (!frame || (fsx_audiocap_armed == 0u && fsx_rx_ring_enabled == 0u))
        return;
    CALL(void (*)(const volatile void *, uint32_t), CACHE_INV_DCACHE)(frame, 4000u);
    if (fsx_rx_ring_enabled != 0u)
        fsx_rx_ring_tap(frame);
    if (fsx_audiocap_armed == 0u)
        return;
    uint32_t raw_header = (uint32_t)frame[0] | ((uint32_t)frame[1] << 16);
    if (fsx_audiocap_frames == 0u)
        fsx_audiocap_first_header = raw_header;
    fsx_audiocap_last_header = raw_header;
    ++fsx_audiocap_frames;
    uint32_t count = frame[0];
    if (count == 0u)
        return;
    if (count > 1998u) {
        ++fsx_audiocap_overflows;
        return;
    }
    int16_t *dst = fsx_audiocap_dst;
    uint32_t cap = fsx_audiocap_max;
    uint32_t pos = fsx_audiocap_samples;
    if (!dst || pos >= cap) {
        ++fsx_audiocap_overflows;
        return;
    }
    uint32_t avail = cap - pos;
    uint32_t take = (count > avail) ? avail : count;
    if (count > avail)
        ++fsx_audiocap_overflows;
    const volatile int16_t *src = (const volatile int16_t *)(frame + 2);
    int16_t *out = dst + pos;
    for (uint32_t i = 0u; i < take; ++i)
        out[i] = src[i];
    fsx_audiocap_samples = pos + take;
}

static uint32_t FSX_AUX api_get_fsx_mem_info(uint32_t *stack_base, uint32_t *stack_size,
                                             uint32_t *stack_hw, uint32_t *icon_count,
                                             uint32_t *pool_used, uint32_t *pool_total)
{
    if (stack_base) *stack_base = FSX_STACK_BOTTOM;
    if (stack_size) *stack_size = FSX_STACK_TOP - FSX_STACK_BOTTOM;
    if (stack_hw) {
        const volatile uint8_t *s = (const volatile uint8_t *)(uintptr_t)(FSX_STACK_BOTTOM + STACK_CANARY_WORDS * 4u);
        uint32_t span = FSX_STACK_TOP - (FSX_STACK_BOTTOM + STACK_CANARY_WORDS * 4u);
        uint32_t hw = 0u;
        for (uint32_t i = 0u; i < span; ++i) {
            if (s[i] != 0xCCu) {
                hw = span - i;
                break;
            }
        }
        *stack_hw = hw;
    }
    if (icon_count)
        *icon_count = fsx_cached_icon_count;
    if (pool_used || pool_total) {
        uint32_t u = 0u, tot = 0u;
        for (uint32_t i = 0u; i < 5u; ++i) {
            if (pool_segs[i].active) {
                u += pool_segs[i].used;
                tot += pool_segs[i].size;
            }
        }
        if (pool_used) *pool_used = u;
        if (pool_total) *pool_total = tot;
    }
    return 1u;
}

static uint32_t FSX_AUX api_mem_regions(fsx_mem_region_t *out, uint32_t max)
{
    if (!out || max == 0u)
        return 0u;
    uint32_t count = 0u;
    /* Cacheable work areas come first; framebuffers are uncached blit targets. */
    if (fsx.in_plugin != 0u && fsx.active_plugin_footprint < B0_SIZE && count < max) {
        uint32_t used = (fsx.active_plugin_footprint + 3u) & ~3u;
        if (used < B0_SIZE) {
            uint32_t base = B0_START + used;
            uint32_t end = B0_START + B0_SIZE;
            uint32_t canvas_begin = FXA_OFFSCREEN_B0_ADDR;
            uint32_t canvas_end = FXA_OFFSCREEN_B0_ADDR + FB_BYTES;
            uint32_t flags = FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_EXEC |
                             FSX_MEM_CACHEABLE | FSX_MEM_CODE;
            /* When offscreen rendering is available, never advertise its pixels
               as a second independently allocatable B0 region. */
            if (base < canvas_end && end > canvas_begin) {
                if (base < canvas_begin && count < max) {
                    out[count].base = base;
                    out[count].size = canvas_begin - base;
                    out[count].flags = flags;
                    ++count;
                }
                if (end > canvas_end && count < max) {
                    out[count].base = canvas_end;
                    out[count].size = end - canvas_end;
                    out[count].flags = flags;
                    ++count;
                }
            } else {
                out[count].base = base;
                out[count].size = end - base;
                out[count].flags = flags;
                ++count;
            }
        }
    }
    for (uint32_t i = 0u; i < (uint32_t)(sizeof(pool_segs) / sizeof(pool_segs[0])); ++i) {
        if (count >= max)
            break;
        if (pool_segs[i].active == 0u || pool_segs[i].size <= pool_segs[i].used)
            continue;
        uint32_t origin = pool_segs[i].base;
        uint32_t base = origin + pool_segs[i].used;
        uint32_t size = pool_segs[i].size - pool_segs[i].used;
        if (origin == FB0_ADDR || origin == FB3_ADDR)
            continue;
        uint32_t flags = FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_CACHEABLE;
        if (origin == FB1_ADDR || origin == FB4_ADDR || origin == FB2_POOL_ADDR)
            flags = FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_FRAMEBUFFER;
        out[count].base = base;
        out[count].size = size;
        out[count].flags = flags;
        ++count;
    }
    if (fsx.in_plugin != 0u && fsx_single_layer != 0u && count < max) {
        out[count].base = (fsx.gr2_frame == FB0_ADDR) ? FB3_ADDR : FB0_ADDR;
        out[count].size = FB_BYTES;
        out[count].flags = FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_FRAMEBUFFER;
        ++count;
    }
    return count;
}

static void FSX_AUX draw_poweroff_box(const char *msg)
{
    /* Keep platform notices off B0: large plugins may occupy the whole region. */
    uint32_t fb = api_get_back_fb();
    fill_rect(fb, 180u, 190u, 440u, 100u, 0x218Au);
    draw_emergency_text(fb, 244u, 232u, msg, COLOR_WHITE, 2u);
    if (fsx_fallback_active != 0u) {
        fill_rect(FB4_ADDR, 180u, 190u, 440u, 100u, 0x218Au);
        draw_emergency_text(FB4_ADDR, 244u, 232u, msg, COLOR_WHITE, 2u);
    } else {
        flip_gr1_to_back();
    }
}

static void FSX_AUX render_poweroff_and_shutdown(void)
{
    fsx.in_poweroff = 1u;
    api_audiocap_disarm();
    fsx_tx_leave_mode();
    draw_poweroff_box("Release POWER key");

    uint32_t consec = 0u;
    uint32_t waited_ticks = 0u;
    uint32_t last_lvl = 0u;
    uint32_t timed_out = 1u;
    for (uint32_t iter = 0u; iter < 80u; ++iter) {
        last_lvl = CALL(uint32_t (*)(uint32_t, uint32_t), STOCK_GPIO_READ)(2u, 0u);
        if (last_lvl != 0u) {
            ++consec;
            if (consec >= 3u) {
                timed_out = 0u;
                break;
            }
        } else {
            consec = 0u;
        }
        delay_ticks(10);
        waited_ticks += 10u;
    }
    fsx_pwr_wait_ticks = waited_ticks;
    fsx_pwr_timeout = timed_out;
    fsx_pwr_last_level = last_lvl;
    fsx.pwr_release_wait_ticks = waited_ticks;
    fsx.pwr_release_timeout = timed_out;
    fsx.pwr_release_last_level = last_lvl;

    draw_poweroff_box("Powering off...");
    CALL(void (*)(void), STOCK_POWEROFF_EXEC)();
    for (;;)
        __asm__ volatile("wfi");
}

static void FSX_AUX swap_restore_and_return_to_root(uint32_t from_poweroff) __attribute__((noreturn));

static void FSX_AUX check_poweroff_pending(uint32_t dt_ticks)
{
    if (fsx_pwr_long_pending == 0u || fsx.in_poweroff != 0u || fsx.swap_busy != 0u) {
        fsx.pwr_armed = 0u;
        return;
    }
    /* Never jump noreturn into swap_restore while a V3 app or plugin is active:
     * background V3 tasks, VFP slots, and FAT FDs must unwind cleanly first. */
    if (fsx_v3_app_active != 0u || fsx.in_plugin != 0u) {
        fsx_tx_force_stop_all();
        fsx_back_pending = 1u;
    } else if (fsx.swap_ready != 0u) {
        /* T7-2 root fix: restore stock RAM & return to root so stock DISPLAY
         * finishes its normal shutdown handshake with MAIN! */
        fsx_pwr_long_pending = 0u;
        fsx.pwr_armed = 0u;
        swap_restore_and_return_to_root(1u);
        return;
    }
    uint32_t sig = main_frame_sig();
    if (fsx.pwr_armed == 0u) {
        fsx.pwr_armed = 1u;
        fsx.pwr_last_sig = sig;
        fsx.pwr_silent_ticks = 0u;
        fsx.pwr_arm_ticks = 0u;
        return;
    }
    fsx.pwr_arm_ticks += dt_ticks;
    if ((fsx_v3_app_active != 0u || fsx.in_plugin != 0u) && fsx.pwr_arm_ticks >= 250u) {
        /* Fail-closed if an active app does not unwind within 2.5s of long-press POWER. */
        render_poweroff_and_shutdown();
    }
    if (sig != fsx.pwr_last_sig) {
        fsx.pwr_last_sig = sig;
        fsx.pwr_silent_ticks = 0u;
        /* If MAIN is still actively sending frames for 6s after sub=2, disarm */
        if (fsx.pwr_arm_ticks >= 600u) {
            fsx_pwr_long_pending = 0u;
            fsx.pwr_armed = 0u;
        }
        return;
    }
    fsx.pwr_silent_ticks += dt_ticks;
    uint32_t retry_dead =
        (*(const volatile uint8_t *)(uintptr_t)RETRY_ACTIVE_ADDR != 0u &&
         *(const volatile uint8_t *)(uintptr_t)RETRY_COUNT_ADDR >= 3u &&
         *(const volatile uint8_t *)(uintptr_t)POWER_STATE_ADDR == 0u);
    if (fsx.pwr_silent_ticks >= 150u || retry_dead)
        render_poweroff_and_shutdown();
}

static uint32_t FSX_COLD api_get_back_fb(void)
{
    if (swap_ctx.anim_io_mode == 2u)
        return swap_ctx.saved_gr1_front;
    if (fsx_single_layer != 0u) {
        if (swap_ctx.anim_io_mode == 1u && swap_ctx.gr2_front_saved == 0u)
            return swap_ctx.saved_gr2_back;
        return (fsx.gr2_frame == FB0_ADDR) ? FB3_ADDR : FB0_ADDR;
    }
    return (fsx_fallback_active == 0u) ? fsx.gr1_back : FB1_ADDR;
}

static uint32_t FSX_COLD api_get_offscreen_fb(void)
{
    if (fsx.active_plugin_footprint <= FXA_OFFSCREEN_B0_MAX) {
        if (fsx_v3_app_active != 0u)
            fsx_v3_canvas_acquired = 1u;
        return FXA_OFFSCREEN_B0_ADDR;
    }
    return 0u;
}

static void FSX_AUX render_exit_and_shutdown(void) __attribute__((noreturn));
static void FSX_AUX render_exit_and_shutdown(void)
{
    api_audiocap_disarm();
    fsx_tx_leave_mode();
    uint32_t target = api_get_back_fb();
    fill_rect(target, 200u, 200u, 400u, 64u, COLOR_RED);
    draw_emergency_text(target, 322u, 224u, "Restarting...", COLOR_WHITE, 2u);
    if (fsx_fallback_active == 0u) {
        flip_gr1_to_back();
    } else {
        fill_rect(FB4_ADDR, 200u, 200u, 400u, 64u, COLOR_RED);
        draw_emergency_text(FB4_ADDR, 322u, 224u, "Restarting...", COLOR_WHITE, 2u);
    }
    if (fsx_font_service && fsx_font_service->shutdown)
        fsx_font_service->shutdown();
    CALL(void (*)(void), STOCK_SHUTDOWN_EXEC)();
    for (;;)
        __asm__ volatile("wfi");
}

static void FSX_AUX copy_cstr(volatile char *dst, const char *src, uint32_t max_len)
{
    uint32_t i = 0u;
    while (i + 1u < max_len && src[i] != '\0') {
        dst[i] = src[i];
        ++i;
    }
    dst[i] = '\0';
}

static uint32_t FSX_AUX bytes_equal4(const char a[4], const char b[4])
{
    return (uint8_t)a[0] == (uint8_t)b[0] && (uint8_t)a[1] == (uint8_t)b[1] &&
           (uint8_t)a[2] == (uint8_t)b[2] && (uint8_t)a[3] == (uint8_t)b[3];
}

static uint32_t FSX_COLD file_size_and_rewind(void *fp, uint32_t *size_out)
{
    if (!fp || !size_out || CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, 2) != 0)
        return 0u;
    int32_t size = verified_fat_ftell(fp);
    if (size < 0 || CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, 0) != 0)
        return 0u;
    *size_out = (uint32_t)size;
    return 1u;
}

static uint32_t FSX_AUX skip_file_bytes(void *fp, uint32_t nbytes)
{
    uint8_t scratch[128];
    uint32_t rem = nbytes;
    while (rem > 0u) {
        uint32_t chunk = (rem > sizeof(scratch)) ? (uint32_t)sizeof(scratch) : rem;
        uint32_t got = CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
            scratch, 1u, chunk, fp);
        if (got != chunk)
            return 0u;
        rem -= chunk;
    }
    return 1u;
}

/* --- Data-only RGB565 animation player --- */
static uint32_t FSX_COLD_EXT anim_file_read(void *fp, void *dst, uint32_t size)
{
    if (size == 0u)
        return 1u;
    return CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
        dst, 1u, size, fp) == size;
}

static uint32_t FSX_COLD_EXT anim_reader_fill(anim_reader_t *r)
{
    uint32_t remaining;
    uint32_t want;
    uint32_t got;
    uint32_t crc_t0;
    if (r->fetched >= r->payload_size)
        return 0u;
    remaining = r->payload_size - r->fetched;
    want = (remaining > sizeof(r->data)) ? (uint32_t)sizeof(r->data) : remaining;
    got = CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
        r->data, 1u, want, r->fp);
    if (got != want)
        return 0u;
    if (r->crc_enabled != 0u) {
        crc_t0 = pmccntr_read();
        r->crc = crc32_update(r->crc, r->data, got);
        swap_ctx.swap_crc_cycles += pmccntr_read() - crc_t0;
    }
    r->fetched += got;
    r->pos = 0u;
    r->len = got;
    return 1u;
}

static uint32_t FSX_COLD_EXT anim_reader_take(anim_reader_t *r, void *dst, uint32_t size)
{
    uint8_t *out = (uint8_t *)dst;
    if (size > r->payload_size - r->consumed)
        return 0u;
    while (size > 0u) {
        uint32_t available;
        uint32_t take;
        if (r->pos == r->len && anim_reader_fill(r) == 0u)
            return 0u;
        available = r->len - r->pos;
        take = (size < available) ? size : available;
        if (out) {
            for (uint32_t i = 0u; i < take; ++i)
                out[i] = r->data[r->pos + i];
            out += take;
        }
        r->pos += take;
        r->consumed += take;
        size -= take;
    }
    return 1u;
}

static uint32_t FSX_COLD_EXT anim_reader_frame_take(anim_reader_t *r, uint32_t *frame_left,
                                                 void *dst, uint32_t size)
{
    if (size > *frame_left || anim_reader_take(r, dst, size) == 0u)
        return 0u;
    *frame_left -= size;
    return 1u;
}

static uint32_t FSX_COLD_EXT anim_reader_u16(anim_reader_t *r, uint32_t *frame_left,
                                         uint16_t *value)
{
    uint8_t b[2];
    if (anim_reader_frame_take(r, frame_left, b, 2u) == 0u)
        return 0u;
    *value = (uint16_t)((uint16_t)b[0] | ((uint16_t)b[1] << 8));
    return 1u;
}

static uint32_t FSX_COLD_EXT anim_reader_u8(anim_reader_t *r, uint32_t *frame_left,
                                         uint8_t *value)
{
    return anim_reader_frame_take(r, frame_left, value, 1u);
}

static uint32_t FSX_COLD_EXT anim_lz4_length(anim_reader_t *r, uint32_t *frame_left,
                                          uint32_t base, uint32_t *length)
{
    uint8_t more;
    uint32_t value = base;
    if (base == 15u) {
        do {
            if (anim_reader_u8(r, frame_left, &more) == 0u || value > UINT32_MAX - more)
                return 0u;
            value += more;
        } while (more == 255u);
    }
    *length = value;
    return 1u;
}

static uint32_t FSX_COLD_EXT anim_validate_file(void *fp, anim_header_t *hdr, anim_scratch_t *sc)
{
    int32_t file_size;
    uint32_t pixels;
    if (CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, FSX_SEEK_END) != 0)
        return 0u;
    file_size = verified_fat_ftell(fp);
    if (file_size < (int32_t)ANIM_HEADER_SIZE ||
        (uint32_t)file_size > ANIM_MAX_FILE_BYTES ||
        CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, 0, FSX_SEEK_SET) != 0 ||
        anim_file_read(fp, hdr, sizeof(*hdr)) == 0u)
        return 0u;
    for (uint32_t i = 0u; i < sizeof(hdr->magic); ++i) {
        if (hdr->magic[i] != ANIM_MAGIC[i])
            return 0u;
    }
    if (hdr->version != ANIM_VERSION || hdr->header_size != ANIM_HEADER_SIZE ||
        hdr->canvas_w == 0u || hdr->canvas_w > DISPLAY_W ||
        hdr->canvas_h == 0u || hdr->canvas_h > DISPLAY_H ||
        hdr->frame_count == 0u || hdr->frame_count > ANIM_MAX_FRAMES ||
        hdr->default_delay_ms == 0u || hdr->default_delay_ms > ANIM_MAX_DELAY_MS ||
        (hdr->compression != ANIM_COMP_RLE565 && hdr->compression != ANIM_COMP_LZ4) || hdr->flags != 0u ||
        hdr->frame_header_size != ANIM_FRAME_HDR_SIZE || hdr->reserved0 != 0u ||
        hdr->payload_size != (uint32_t)file_size - ANIM_HEADER_SIZE ||
        hdr->payload_size > ANIM_MAX_FILE_BYTES - ANIM_HEADER_SIZE)
        return 0u;
    {
        uint32_t t0 = pmccntr_read();
        uint32_t crc = crc32_ieee((const uint8_t *)hdr, 40u);
        swap_ctx.swap_crc_cycles += pmccntr_read() - t0;
        if (crc != hdr->header_crc32)
            return 0u;
    }
    for (uint32_t i = 0u; i < sizeof(hdr->reserved1); ++i) {
        if (hdr->reserved1[i] != 0u)
            return 0u;
    }
    pixels = (uint32_t)hdr->canvas_w * (uint32_t)hdr->canvas_h;
    if (pixels == 0u || pixels > ANIM_MAX_PIXELS ||
        CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(
            fp, (int32_t)ANIM_HEADER_SIZE, FSX_SEEK_SET) != 0)
        return 0u;

    anim_reader_t *reader = &sc->reader;
    reader->fp = fp;
    reader->len = 0u;
    reader->pos = 0u;
    reader->fetched = 0u;
    reader->consumed = 0u;
    reader->payload_size = hdr->payload_size;
    reader->crc = 0xFFFFFFFFu;
    reader->crc_enabled = 1u;
    for (uint32_t frame = 0u; frame < hdr->frame_count; ++frame) {
        anim_frame_header_t fh;
        if (anim_reader_take(reader, &fh, sizeof(fh)) == 0u)
            return 0u;
        if (fh.data_size == 0u || fh.data_size > hdr->payload_size ||
            fh.kind > ANIM_FRAME_XOR || fh.flags != 0u || fh.reserved != 0u ||
            (frame == 0u && fh.kind != ANIM_FRAME_KEY) ||
            (fh.delay_ms > ANIM_MAX_DELAY_MS))
            return 0u;
        if (fh.data_size > hdr->payload_size - reader->consumed ||
            anim_reader_take(reader, 0, fh.data_size) == 0u)
            return 0u;
    }
    return (reader->consumed == hdr->payload_size && reader->fetched == hdr->payload_size &&
            reader->pos == reader->len && ~reader->crc == hdr->payload_crc32) ? 1u : 0u;
}

static uint32_t FSX_COLD_EXT anim_decode_frame(void *fp, const anim_header_t *hdr,
                                           const anim_frame_header_t *fh,
                                           uint16_t *canvas, anim_scratch_t *sc)
{
    uint8_t *work = sc->work;
    uint8_t *history = sc->history;
    anim_reader_t *reader = &sc->reader;
    uint32_t frame_left = fh->data_size;
    uint32_t pixel_count = (uint32_t)hdr->canvas_w * (uint32_t)hdr->canvas_h;
    uint32_t pixel = 0u;
    reader->fp = fp;
    reader->len = 0u;
    reader->pos = 0u;
    reader->fetched = 0u;
    reader->consumed = 0u;
    reader->payload_size = fh->data_size;
    reader->crc = 0xFFFFFFFFu;
    reader->crc_enabled = 0u;

    if (hdr->compression == ANIM_COMP_LZ4) {
        uint8_t *dst = (uint8_t *)canvas;
        uint32_t output = 0u;
        uint32_t expected = pixel_count * 2u;
        while (frame_left > 0u) {
            uint8_t token;
            uint32_t literals;
            if (anim_reader_u8(reader, &frame_left, &token) == 0u ||
                anim_lz4_length(reader, &frame_left, (uint32_t)(token >> 4), &literals) == 0u ||
                literals > expected - output || literals > frame_left)
                return 0u;
            uint32_t remain = literals;
            while (remain > 0u) {
                uint32_t chunk = (remain > sizeof(sc->work)) ? (uint32_t)sizeof(sc->work) : remain;
                if (anim_reader_frame_take(reader, &frame_left, work, chunk) == 0u)
                    return 0u;
                for (uint32_t i = 0u; i < chunk; ++i) {
                    uint8_t value = work[i];
                    history[output & 4095u] = value;
                    if (fh->kind == ANIM_FRAME_XOR)
                        dst[output] ^= value;
                    else
                        dst[output] = value;
                    ++output;
                }
                remain -= chunk;
            }
            if (frame_left == 0u)
                break;

            uint8_t offset_b[2];
            uint32_t match;
            uint16_t offset;
            if (anim_reader_frame_take(reader, &frame_left, offset_b, 2u) == 0u)
                return 0u;
            offset = (uint16_t)((uint16_t)offset_b[0] | ((uint16_t)offset_b[1] << 8));
            if (offset == 0u || offset > output || offset > sizeof(sc->history) ||
                anim_lz4_length(reader, &frame_left, (uint32_t)(token & 0x0Fu), &match) == 0u ||
                match > UINT32_MAX - 4u)
                return 0u;
            match += 4u;
            if (match > expected - output)
                return 0u;
            while (match-- > 0u) {
                uint8_t value = history[(output - offset) & 4095u];
                history[output & 4095u] = value;
                if (fh->kind == ANIM_FRAME_XOR)
                    dst[output] ^= value;
                else
                    dst[output] = value;
                ++output;
            }
        }
        return (output == expected && frame_left == 0u &&
                reader->consumed == fh->data_size && reader->fetched == fh->data_size &&
                reader->pos == reader->len) ? 1u : 0u;
    }

    while (frame_left > 0u) {
        uint16_t control;
        uint32_t count;
        if (anim_reader_u16(reader, &frame_left, &control) == 0u)
            return 0u;
        if (control < 0x8000u) {
            count = (uint32_t)(control & 0x7FFFu) + 1u;
            if (count > pixel_count - pixel || count > frame_left / 2u)
                return 0u;
            uint32_t remaining = count;
            while (remaining > 0u) {
                uint32_t chunk_pixels = (uint32_t)sizeof(sc->work) / 2u;
                if (chunk_pixels > remaining)
                    chunk_pixels = remaining;
                uint32_t bytes = chunk_pixels * 2u;
                if (anim_reader_frame_take(reader, &frame_left, work, bytes) == 0u)
                    return 0u;
                for (uint32_t i = 0u; i < chunk_pixels; ++i) {
                    uint16_t value = (uint16_t)((uint16_t)work[i * 2u] |
                                                ((uint16_t)work[i * 2u + 1u] << 8));
                    if (fh->kind == ANIM_FRAME_XOR)
                        canvas[pixel + i] ^= value;
                    else
                        canvas[pixel + i] = value;
                }
                pixel += chunk_pixels;
                remaining -= chunk_pixels;
            }
        } else if (control < 0xC000u) {
            uint8_t sample[2];
            uint16_t value;
            count = (uint32_t)(control & 0x3FFFu) + 1u;
            if (count > pixel_count - pixel ||
                anim_reader_frame_take(reader, &frame_left, sample, 2u) == 0u)
                return 0u;
            value = (uint16_t)((uint16_t)sample[0] | ((uint16_t)sample[1] << 8));
            for (uint32_t i = 0u; i < count; ++i) {
                if (fh->kind == ANIM_FRAME_XOR)
                    canvas[pixel + i] ^= value;
                else
                    canvas[pixel + i] = value;
            }
            pixel += count;
        } else {
            count = (uint32_t)(control & 0x3FFFu) + 1u;
            if (fh->kind != ANIM_FRAME_XOR || count > pixel_count - pixel)
                return 0u;
            pixel += count;
        }
    }
    return (pixel == pixel_count && reader->consumed == fh->data_size &&
            reader->fetched == fh->data_size && reader->pos == reader->len) ? 1u : 0u;
}

static void FSX_COLD_EXT anim_present_frame(const anim_header_t *hdr, const uint16_t *canvas)
{
    int32_t dx = hdr->display_x;
    int32_t dy = hdr->display_y;
    int32_t sx = 0;
    int32_t sy = 0;
    int32_t w = hdr->canvas_w;
    int32_t h = hdr->canvas_h;
    if (dx < 0) { sx = -dx; dx = 0; }
    if (dy < 0) { sy = -dy; dy = 0; }
    if (dx + w > (int32_t)DISPLAY_W) w = (int32_t)DISPLAY_W - dx;
    if (dy + h > (int32_t)DISPLAY_H) h = (int32_t)DISPLAY_H - dy;
    if (sx >= (int32_t)hdr->canvas_w || sy >= (int32_t)hdr->canvas_h || w <= 0 || h <= 0)
        return;
    if (sx + w > (int32_t)hdr->canvas_w) w = (int32_t)hdr->canvas_w - sx;
    if (sy + h > (int32_t)hdr->canvas_h) h = (int32_t)hdr->canvas_h - sy;
    if (w <= 0 || h <= 0)
        return;
    uint32_t target = api_get_back_fb();
    const uint16_t *src = canvas + (uint32_t)sy * hdr->canvas_w + (uint32_t)sx;
    api_blit_rect(target, src, (uint32_t)dx, (uint32_t)dy,
                  (uint32_t)w, (uint32_t)h, hdr->canvas_w);
    flip_gr1_to_back();
}

static uint32_t FSX_COLD_EXT run_animation_file(const char *path, uint32_t entry_animation,
                                             anim_scratch_t *sc)
{
    void *fp;
    anim_header_t hdr;
    uint32_t played = 0u;
    uint32_t b0_synced;
    uint32_t direct_first;
    uint32_t validate_t0;
    uint32_t play_t0 = 0u;
    uint32_t play_started = 0u;
    if (!api_sd_is_mounted() || !sc)
        return 0u;
    fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(path, fopen_rb);
    if (!fp)
        return 0u;
    validate_t0 = pmccntr_read();
    if (anim_validate_file(fp, &hdr, sc) == 0u) {
        swap_ctx.anim_validate_cycles += pmccntr_read() - validate_t0;
        goto done;
    }
    swap_ctx.anim_validate_cycles += pmccntr_read() - validate_t0;
    play_t0 = pmccntr_read();
    play_started = 1u;

    b0_synced = (entry_animation == 0u || swap_ctx.b0_saved != 0u || swap_ctx.anim_io_mode == 0u) ? 1u : 0u;
    direct_first = (b0_synced == 0u && hdr.canvas_w == DISPLAY_W && hdr.canvas_h == DISPLAY_H &&
                    hdr.display_x == 0 && hdr.display_y == 0) ? 1u : 0u;
    if (b0_synced == 0u && direct_first == 0u) {
        while (swap_ctx.anim_io_mode == 1u && swap_ctx.anim_io_error == 0u && swap_ctx.b0_saved == 0u)
            swap_anim_io_step();
        if (swap_ctx.b0_saved != 0u || swap_ctx.anim_io_mode == 0u)
            b0_synced = 1u;
    }

    do {
        uint16_t *canvas = (uint16_t *)(uintptr_t)FXA_OFFSCREEN_B0_ADDR;
        if (CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(
                fp, (int32_t)ANIM_HEADER_SIZE, FSX_SEEK_SET) != 0)
            break;
        for (uint32_t frame = 0u; frame < hdr.frame_count; ++frame) {
            anim_frame_header_t fh;
            if (b0_synced == 0u && (swap_ctx.b0_saved != 0u || swap_ctx.anim_io_mode == 0u)) {
                if (frame > 0u) {
                    if (CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(
                            fp, (int32_t)ANIM_HEADER_SIZE, FSX_SEEK_SET) != 0)
                        goto done;
                    for (uint32_t f = 0u; f < frame; ++f) {
                        anim_frame_header_t cfh;
                        if (anim_file_read(fp, &cfh, sizeof(cfh)) == 0u ||
                            cfh.data_size == 0u ||
                            anim_decode_frame(fp, &hdr, &cfh, canvas, sc) == 0u)
                            goto done;
                    }
                }
                b0_synced = 1u;
            }
            if (anim_file_read(fp, &fh, sizeof(fh)) == 0u || fh.data_size == 0u)
                goto done;
            uint32_t delay_ms = (fh.delay_ms != 0u) ? fh.delay_ms : hdr.default_delay_ms;
            int32_t ticks = (int32_t)((delay_ms + 9u) / 10u);
            if (direct_first != 0u && frame == 0u) {
                uint16_t *fb0 = (uint16_t *)(uintptr_t)swap_ctx.saved_gr2_back;
                if (anim_decode_frame(fp, &hdr, &fh, fb0, sc) == 0u)
                    goto done;
                present_splash_first_frame_if_ready();
                direct_first = 0u;
            } else if (b0_synced == 0u) {
                if (CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(
                        fp, (int32_t)fh.data_size, FSX_SEEK_CUR) != 0)
                    goto done;
            } else {
                if (anim_decode_frame(fp, &hdr, &fh, canvas, sc) == 0u)
                    goto done;
                anim_present_frame(&hdr, canvas);
            }
            delay_ticks((ticks > 0) ? ticks : 1);
        }
        played = 1u;
    } while ((entry_animation != 0u && swap_ctx.anim_io_mode == 1u && swap_ctx.anim_io_error == 0u) ||
             (entry_animation == 0u && swap_ctx.anim_io_mode == 2u &&
              swap_ctx.anim_io_error == 0u && swap_ctx.async_region < 7u));

done:
    if (play_started != 0u)
        swap_ctx.anim_play_cycles += pmccntr_read() - play_t0;
    (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    return played;
}

static void FSX_COLD_EXT run_boot_splash(void)
{
    /* Entry runs on the 32 KiB B1 stack (B1 lower regions are not yet saved). */
    anim_scratch_t scratch;
    fsx.in_anim = 1u;
    (void)run_animation_file(enter_anim_file_path, 1u, &scratch);
    while (swap_ctx.anim_io_mode == 1u && swap_ctx.anim_io_error == 0u)
        swap_anim_io_step();
    /* With no usable file, leave the saved radio frame visible until the
       launcher has a complete frame. This avoids a blank/full-screen flash. */
    fsx_splash_first_pending = 0u;
    drain_initial_touch();
    fsx.in_anim = 0u;
}

static void FSX_COLD_EXT run_exit_anim(void)
{
    /* Exit runs on the 4 KiB fsx_restore_stack; font service is already shut down
       and B1 region 0 is restored only after run_exit_anim returns. */
    anim_scratch_t *scratch = (anim_scratch_t *)(uintptr_t)FONT_ATLAS_ADDR;
    fsx.in_anim = 1u;
    (void)run_animation_file(exit_anim_file_path, 0u, scratch);
    /* Missing or invalid data only skips animation; SWAP restore still runs. */
    while (swap_ctx.anim_io_mode == 2u && swap_ctx.anim_io_error == 0u &&
           swap_ctx.async_region < 7u)
        swap_anim_io_step();
    if (swap_ctx.anim_io_error == 0u && swap_ctx.async_region >= 7u)
        swap_ctx.anim_io_mode = 0u;
    fsx_exit_first_pending = 0u;
    drain_initial_touch();
    fsx.in_anim = 0u;
}

/* --- Resident runtime & shell module loader (FSX.ftx1sys) --- */

static uint32_t FSX_COLD v3_module_open_and_check_header(void **out_fp,
                                                         fsx_v3_module_header_t *header)
{
    fsx_v3_module_header_t check;
    uint32_t file_size = 0u;
    uint32_t header_crc;
    void *fp;
    if (!out_fp || !header || fsx_v3_expected_module_crc == 0u)
        return 0u;
    fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(v3_module_path, fopen_rb);
    if (!fp)
        return 0u;
    if (!file_size_and_rewind(fp, &file_size) || file_size < sizeof(*header) ||
        CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
            header, 1u, sizeof(*header), fp) != sizeof(*header)) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        return 0u;
    }
    copy_bytes((uint8_t *)&check, (const volatile uint8_t *)header, sizeof(check));
    header_crc = check.header_crc32;
    check.header_crc32 = 0u;
    if (!bytes_equal4(header->magic, "F3SY") ||
        header->format_version != FSX_V3_MODULE_FORMAT ||
        header->header_size != FSX_V3_MODULE_HEADER_BYTES ||
        header->abi_version != FSX_V3_MODULE_ABI_VERSION ||
        header->load_addr != FSX_V3_MODULE_LOAD_ADDR || header->flags != 0u ||
        header->image_size == 0u ||
        header->image_size > FSX_V3_MODULE_SLOT_BYTES ||
        header->bss_size > FSX_V3_MODULE_SLOT_BYTES - header->image_size ||
        (header->entry_offset & ~1u) >= header->image_size ||
        file_size != FSX_V3_MODULE_HEADER_BYTES + header->image_size ||
        crc32_ieee((const uint8_t *)&check, sizeof(check)) != header_crc) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        return 0u;
    }
    *out_fp = fp;
    return 1u;
}

__attribute__((used))
uint32_t FSX_AUX verify_v3_module_file(fsx_v3_module_header_t *out_header)
{
    fsx_v3_module_header_t header;
    uint8_t buffer[256];
    uint32_t crc_table[256];
    uint32_t remain;
    uint32_t crc;
    void *fp = 0;
    if (!out_header || v3_module_open_and_check_header(&fp, &header) == 0u)
        return 0u;
    crc32_init_byte_table(crc_table);
    crc = crc32_update_byte_table(0xFFFFFFFFu, (const uint8_t *)&header,
                                  sizeof(header), crc_table);
    remain = header.image_size;
    while (remain != 0u) {
        uint32_t chunk = (remain > sizeof(buffer)) ? (uint32_t)sizeof(buffer) : remain;
        if (CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
                buffer, 1u, chunk, fp) != chunk) {
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            return 0u;
        }
        crc = crc32_update_byte_table(crc, buffer, chunk, crc_table);
        remain -= chunk;
    }
    (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    if (~crc != fsx_v3_expected_module_crc)
        return 0u;
    copy_bytes((uint8_t *)out_header, (const volatile uint8_t *)&header, sizeof(header));
    return 1u;
}

static uint32_t FSX_COLD load_v3_module_once(fsx_v3_module_header_t *out_header)
{
    fsx_v3_module_header_t header;
    uint32_t image_crc;
    uint32_t file_crc;
    void *fp = 0;
    if (!out_header || v3_module_open_and_check_header(&fp, &header) == 0u)
        return 0u;
    if (CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
            (void *)(uintptr_t)FSX_V3_MODULE_LOAD_ADDR, 1u, header.image_size, fp) != header.image_size) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        return 0u;
    }
    (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    image_crc = crc32_ieee((const uint8_t *)(uintptr_t)FSX_V3_MODULE_LOAD_ADDR,
                           header.image_size);
    if (image_crc != header.image_crc32)
        return 0u;
    file_crc = crc32_combine(crc32_ieee((const uint8_t *)&header, sizeof(header)),
                             image_crc, header.image_size);
    if (file_crc != fsx_v3_expected_module_crc)
        return 0u;
    if (header.bss_size != 0u) {
        volatile uint8_t *bss = (volatile uint8_t *)(uintptr_t)(FSX_V3_MODULE_LOAD_ADDR + header.image_size);
        for (uint32_t i = 0u; i < header.bss_size; ++i)
            bss[i] = 0u;
    }
    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(
        (void *)(uintptr_t)FSX_V3_MODULE_LOAD_ADDR, header.image_size + header.bss_size);
    CALL(void (*)(uint32_t, uint32_t), CACHE_INV_ICACHE)(0u, 0u);
    __asm__ volatile("dsb sy\n\tisb" ::: "memory");
    copy_bytes((uint8_t *)out_header, (const volatile uint8_t *)&header, sizeof(header));
    return 1u;
}

static int32_t FSX_COLD v3_present_canvas(uint32_t y, uint32_t height)
{
    if (height == 0u || y >= DISPLAY_H || height > DISPLAY_H - y)
        return -1;
    /* Large v3 apps lease an inactive framebuffer and blit their render
       target there before present; apps that never acquired the B0 canvas
       draw directly into the backbuffer. Never overwrite the backbuffer from
       B0 unless the current v3 app actually acquired the B0 canvas. */
    if (fsx.active_plugin_footprint > FXA_OFFSCREEN_B0_MAX ||
        fsx_v3_canvas_acquired == 0u) {
        flip_gr1_to_back();
        fsx.gr1_synced = 0u;
        return 0;
    }
    present_buffer_ex(FXA_OFFSCREEN_B0_ADDR, y, height, 0u);
    return 0;
}

static int32_t FSX_COLD v3_screenshot_request(void)
{
    if (fsx.in_plugin == 0u || fsx.in_anim != 0u || fsx.swap_busy != 0u ||
        fsx.in_poweroff != 0u || !fsx_shell_service ||
        !fsx_shell_service->handle_pending_capture)
        return -1;
    /* Defer actual BMP capture to the foreground UI task under g_resource_sem so
     * worker tasks never overflow a 2 KiB stack or race non-reentrant FAT I/O. */
    fsx_capture_pending = 1u;
    return 0;
}

static void FSX_AUX v3_heartbeat_tick(void)
{
    if (fsx_ui_tid != 0u &&
        (uint32_t)(*(const volatile uint8_t *)(uintptr_t)0x608BFE10u) != fsx_ui_tid)
        return;
    fsx.uptime_ticks += 1u;
    fsx_platform_heartbeat += 1u;
    fsx_last_heartbeat_cycles = pmccntr_read();
    fsx_tx_poll();
}

static const fsx_api_t g_fsx_api_template FSX_RODATA = {
    .api_version        = FSX_API_VERSION,
    .vfp_enabled        = 0u,
    .vfp_fpsid          = 0u,
    .get_back_fb        = api_get_back_fb,
    .flip               = flip_gr1_to_back,
    .fill_rect          = fill_rect,
    .draw_utf8          = 0,
    .poll_touch         = api_poll_touch,
    .poll_keys          = api_poll_keys,
    .pmccntr_read       = pmccntr_read,
    .delay_ticks        = delay_ticks,
    .pool_alloc         = api_pool_alloc,
    .pool_avail         = api_pool_avail,
    .get_radio_state    = api_get_radio_state,
    .exit_reboot        = render_exit_and_shutdown,
    .get_offscreen_fb   = api_get_offscreen_fb,
    .blit_rect          = api_blit_rect,
    .fill_grad_v        = 0,
    .fill_rrect_aa      = 0,
    .fill_circle_aa     = 0,
    .draw_utf8_scale    = 0,
    .frosted_rrect      = 0,
    .draw_text_aa       = 0,
    .measure_text_aa    = 0,
    .poll_encoder       = api_poll_encoder,
    .pop_key_event      = api_pop_key_event,
    .get_touch_diag     = api_get_touch_diag,
    .get_uptime_ticks   = api_get_uptime_ticks,
    .get_main_msg_count = api_get_main_msg_count,
    .check_canary       = api_check_canary,
    .get_rtc_bcd        = api_get_rtc_bcd,
    .get_tz_index       = api_get_tz_index,
    .sd_is_mounted      = api_sd_is_mounted,
    .sd_fopen           = api_sd_fopen,
    .sd_fread           = api_sd_fread,
    .sd_fwrite          = api_sd_fwrite,
    .sd_fseek           = api_sd_fseek,
    .sd_fclose          = api_sd_fclose,
    .sd_opendir         = api_sd_opendir,
    .sd_readdir         = api_sd_readdir,
    .sd_closedir        = api_sd_closedir,
    .get_gr2_back_fb    = api_get_gr2_back_fb,
    .audiocap_arm       = api_audiocap_arm,
    .audiocap_disarm    = api_audiocap_disarm,
    .audiocap_status    = api_audiocap_status,
    .get_fsx_mem_info   = api_get_fsx_mem_info,
    .enc_claim          = api_enc_claim,
    .back_pending       = api_back_pending,
    .lang               = api_lang,
    .mem_regions        = api_mem_regions,
};

static void FSX_COLD init_api_tables(void)
{
    copy_bytes((uint8_t *)&g_fsx_api_v2, (const volatile uint8_t *)&g_fsx_api_template, sizeof(fsx_api_t));
    g_fsx_api_v2.vfp_enabled = fsx.vfp_enabled;
    g_fsx_api_v2.vfp_fpsid = fsx.vfp_fpsid;
}

static uint32_t FSX_COLD font_sd_io_allowed(void)
{
    return (swap_ctx.anim_io_mode == 0u &&
            (*(const volatile uint32_t *)(uintptr_t)FAT_MOUNT_FLAGS & 0xC0u) == 0xC0u) ? 1u : 0u;
}

static void FSX_COLD load_sd_font_atlas(void)
{
    fsx.font_atlas_ok = 0u;
    launcher_font_prepared = 0u;
    if (!fsx_font_service || !fsx_font_service->initialize || !font_sd_io_allowed())
        return;
    fsx.font_atlas_ok = fsx_font_service->initialize(
        &g_fsx_api_v2, (void *)(uintptr_t)FONT_ATLAS_ADDR, FONT_ATLAS_MAX,
        font_sd_io_allowed,
        fsx_shell_service ? fsx_shell_service->draw_ascii_scale : 0);
}

static const fsx_shell_host_t g_shell_host FSX_RODATA = {
    .struct_size = sizeof(fsx_shell_host_t),
    .fsx = &fsx,
    .anim_io_mode = &swap_ctx.anim_io_mode,
    .lang_platform = &fsx_lang_platform,
    .lang_plugin = &fsx_lang_plugin,
    .lang_mismatch = &fsx_lang_mismatch,
    .lang_marker_valid = &fsx_lang_marker_valid,
    .single_layer = &fsx_single_layer,
    .fallback_active = &fsx_fallback_active,
    .enc_claim_mask = &fsx_enc_claim_mask,
    .enc_accum = fsx_enc_accum,
    .back_pressed = &fsx_back_pressed,
    .back_pending = &fsx_back_pending,
    .back_grace_ticks = &fsx_back_grace_ticks,
    .key_ring_head = &fsx_key_ring_head,
    .key_ring_tail = &fsx_key_ring_tail,
    .pwr_events = &fsx_pwr_events,
    .capture_pending = &fsx_capture_pending,
    .capture_deferred_shown = &fsx_capture_deferred_shown,
    .capture_toast_ticks = &fsx_capture_toast_ticks,
    .capture_toast_saved = &fsx_capture_toast_saved,
    .capture_toast_fb = &fsx_capture_toast_fb,
    .capture_toast_flip = &fsx_capture_toast_flip,
    .capture_next_id = &fsx_capture_next_id,
    .v3_app_active = &fsx_v3_app_active,
    .v3_canvas_acquired = &fsx_v3_canvas_acquired,
    .launcher_font_prepared = &launcher_font_prepared,
    .kernel_task_ids = fsx_v3_kernel_task_ids,
    .kernel_sem_id = &fsx_v3_kernel_sem_id,
    .font_service_ptr = &fsx_font_service,
    .module_header = &fsx_v3_module_header,
    .module_loaded = &fsx_v3_module_loaded,
    .legacy_api = &g_fsx_api_v2,
    .active_app_filename = fsx_active_plugin_name,
    .cached_icon_count = &fsx_cached_icon_count,
    .delay_ticks = delay_ticks,
    .pool_reset = pool_reset,
    .pool_avail = api_pool_avail,
    .check_canary = api_check_canary,
    .get_radio_state = api_get_radio_state,
    .poll_touch_raw = poll_touch_raw,
    .drain_initial_touch = drain_initial_touch,
    .poll_keys = api_poll_keys,
    .poll_encoder = api_poll_encoder,
    .pmccntr_read = pmccntr_read,
    .sd_is_mounted = api_sd_is_mounted,
    .has_active_write_fd = has_active_write_fd,
    .close_all_plugin_fds = close_all_plugin_fds,
    .audiocap_disarm = api_audiocap_disarm,
    .init_stack_canary = init_stack_canary,
    .present_buffer_ex = present_buffer_ex,
    .get_back_fb = api_get_back_fb,
    .fill_rect = fill_rect,
    .blit_rect = api_blit_rect,
    .v3_present_canvas = v3_present_canvas,
    .v3_screenshot_request = v3_screenshot_request,
    .load_sd_font_atlas = load_sd_font_atlas,
    .append_fsx_log = append_fsx_log,
    .swap_restore_and_return_to_root = swap_restore_and_return_to_root,
    .render_exit_and_shutdown = render_exit_and_shutdown,
    .crc32_ieee = crc32_ieee,
    .crc32_update = crc32_update,
    .tx_ops = &g_fsx_tx_host_ops,
    .kernel_flg_ids = fsx_v3_kernel_flg_ids,
    .kernel_sem_ids = fsx_v3_kernel_sem_ids,
    .vfp_state = &fsx_vfp_state,
    .back_mode = &fsx_back_mode,
    .key_passthrough_mask = &fsx_key_passthrough_mask,
    .set_back_mode = api_set_back_mode,
    .set_key_passthrough = api_set_key_passthrough,
    .sd_mkdir = api_sd_mkdir,
    .sd_remove = api_sd_remove,
    .sd_rename = api_sd_rename,
    .sd_ftell = api_sd_ftell,
    .get_radio_update_ms = api_get_radio_update_ms,
    .get_radio_live_valid = api_get_radio_live_valid,
    .sd_rmdir = api_sd_rmdir,
    .heartbeat_tick = v3_heartbeat_tick,
    .sd_move = api_sd_move,
};

static uint32_t FSX_COLD load_v3_font_module(void)
{
    fsx_v3_module_header_t header;
    fsx_v3_font_service_t *(*get_service)(void);
    fsx_shell_service_t *(*get_shell)(const fsx_shell_host_t *);
    fsx_font_service = 0;
    fsx_shell_service = 0;
    fsx_v3_module_loaded = 0u;
    if (FSX_V3_FONT_SERVICE_OFFSET == 0u ||
        FSX_V3_SHELL_SERVICE_OFFSET == 0u ||
        !load_v3_module_once(&header))
        return 0u;
    copy_bytes((uint8_t *)&fsx_v3_module_header,
               (const volatile uint8_t *)&header, sizeof(header));
    get_service = CALL(fsx_v3_font_service_t *(*)(void),
                       FSX_V3_MODULE_LOAD_ADDR + FSX_V3_FONT_SERVICE_OFFSET);
    fsx_font_service = get_service();
    if (!fsx_font_service || fsx_font_service->struct_size < sizeof(*fsx_font_service)) {
        fsx_font_service = 0;
        return 0u;
    }
    get_shell = CALL(fsx_shell_service_t *(*)(const fsx_shell_host_t *),
                     FSX_V3_MODULE_LOAD_ADDR + FSX_V3_SHELL_SERVICE_OFFSET);
    fsx_shell_service = get_shell(&g_shell_host);
    if (!fsx_shell_service || fsx_shell_service->struct_size < sizeof(*fsx_shell_service)) {
        fsx_font_service = 0;
        fsx_shell_service = 0;
        return 0u;
    }
    g_fsx_api_v2.draw_utf8 = fsx_shell_service->draw_utf8;
    g_fsx_api_v2.fill_grad_v = fsx_shell_service->fill_grad_v;
    g_fsx_api_v2.fill_rrect_aa = fsx_shell_service->fill_rrect_aa;
    g_fsx_api_v2.fill_circle_aa = fsx_shell_service->fill_circle_aa;
    g_fsx_api_v2.draw_utf8_scale = fsx_shell_service->draw_utf8_scale;
    g_fsx_api_v2.frosted_rrect = fsx_shell_service->frosted_rrect;
    g_fsx_api_v2.draw_text_aa = fsx_shell_service->draw_text_aa;
    g_fsx_api_v2.measure_text_aa = fsx_shell_service->measure_text_aa;
    fsx_v3_module_loaded = 1u;
    return 1u;
}

/* SWAP I/O helpers keep timing accounting out of the read/write loops. */
static uint32_t FSX_COLD swap_region_mask(void)
{
    if ((swap_ctx.hdr.entry_id & SWAP_HEADER_FLAGS_VALID) == 0u)
        return SWAP_REGION_ALL_MASK; /* v3.1.2 files have no lean flag and are fully saved. */
    return (swap_ctx.hdr.entry_id & SWAP_HEADER_MASK_BITS) >> SWAP_HEADER_MASK_SHIFT;
}

static uint32_t FSX_COLD_EXT swap_scope_band_saved(void)
{
    return (swap_region_mask() & SWAP_REGION_SCOPE_BAND) != 0u;
}

static uint32_t FSX_COLD_EXT swap_fb2_grid_band_saved(void)
{
    return (swap_region_mask() & SWAP_REGION_FB2_GRID_BAND) != 0u;
}

static uint32_t FSX_COLD swap_region_is_saved(uint32_t idx)
{
    uint32_t mask = swap_region_mask();
    if (idx == 2u && (mask & SWAP_REGION_SCOPE_BAND) != 0u)
        return 1u;
    if (idx == 3u && (mask & SWAP_REGION_FB2_GRID_BAND) != 0u)
        return 1u;
    return idx < SWAP_MAX_REGIONS && (mask & (1u << idx)) != 0u;
}

static uint32_t FSX_COLD swap_is_lean(void)
{
    return (swap_ctx.hdr.entry_id & SWAP_HEADER_MODE_LEAN) != 0u;
}

static int32_t FSX_COLD swap_fseek_whence(void *fp, int32_t off, int32_t whence)
{
    ++swap_ctx.swap_seek_count;
    return CALL(int32_t (*)(void *, int32_t, int32_t), FAT_FSEEK)(fp, off, whence);
}

static int32_t FSX_COLD swap_fseek(void *fp, uint32_t off)
{
    return swap_fseek_whence(fp, (int32_t)off, FSX_SEEK_SET);
}

static uint32_t FSX_COLD swap_fread(void *dst, uint32_t bytes, void *fp)
{
    uint32_t t0 = pmccntr_read();
    uint32_t got = CALL(uint32_t (*)(void *, uint32_t, uint32_t, void *), FAT_FREAD)(
        dst, 1u, bytes, fp);
    swap_ctx.swap_sd_read_cycles += pmccntr_read() - t0;
    swap_ctx.swap_read_bytes += got;
    return got;
}

static uint32_t FSX_COLD swap_fwrite(const void *src, uint32_t bytes, void *fp)
{
    uint32_t t0 = pmccntr_read();
    uint32_t wrote = CALL(uint32_t (*)(const void *, uint32_t, uint32_t, void *), FAT_FWRITE)(
        src, 1u, bytes, fp);
    swap_ctx.swap_sd_write_cycles += pmccntr_read() - t0;
    swap_ctx.swap_write_bytes += wrote;
    return wrote;
}

static uint32_t FSX_COLD swap_crc_update(uint32_t crc, const uint8_t *data, uint32_t bytes)
{
    uint32_t t0 = pmccntr_read();
    crc = crc32_update(crc, data, bytes);
    swap_ctx.swap_crc_cycles += pmccntr_read() - t0;
    return crc;
}

static uint32_t FSX_COLD swap_crc_ieee(const uint8_t *data, uint32_t bytes)
{
    uint32_t t0 = pmccntr_read();
    uint32_t crc = crc32_ieee(data, bytes);
    swap_ctx.swap_crc_cycles += pmccntr_read() - t0;
    return crc;
}

static uint32_t FSX_COLD swap_crc_combine(uint32_t crc1, uint32_t crc2, uint32_t bytes)
{
    uint32_t t0 = pmccntr_read();
    uint32_t crc = crc32_combine(crc1, crc2, bytes);
    swap_ctx.swap_crc_cycles += pmccntr_read() - t0;
    return crc;
}

/* --- T7-1 SWAP: pre-allocated fixed-size I:\FTX-1\APP\SWAP.BIN ("r+b") --- */
static uint32_t FSX_COLD_EXT swap_write_region(void *fp, uint32_t idx, uint32_t show_ui)
{
    (void)show_ui;
    swap_region_t *r = &swap_ctx.hdr.regions[idx];
    uint32_t off = r->file_offset;
    uint32_t rem = r->size;
    const uint8_t *src = (const uint8_t *)(uintptr_t)r->ram_addr;
    uint32_t reg_crc = 0xFFFFFFFFu;
    if (idx == 5u && swap_ctx.cold_a_tail_saved != 0u)
        return 1u;
    if (!swap_region_is_saved(idx)) {
        r->crc32 = 0u;
        return 1u;
    }
    if (idx == 2u && swap_scope_band_saved() != 0u)
        src = (const uint8_t *)(uintptr_t)(swap_ctx.saved_gr1_front +
              r->ram_addr - swap_ctx.saved_gr1_back);
    if (off > swap_ctx.orig_file_size || rem > swap_ctx.orig_file_size - off ||
        swap_fseek(fp, off) != 0)
        return 0u;
    while (rem > 0u) {
        uint32_t chunk = (rem > SWAP_CHUNK_BYTES) ? SWAP_CHUNK_BYTES : rem;
        if (off + chunk > swap_ctx.orig_file_size)
            return 0u;
        reg_crc = swap_crc_update(reg_crc, src, chunk);
        if (swap_fwrite(src, chunk, fp) != chunk)
            return 0u;
        src += chunk;
        off += chunk;
        rem -= chunk;
    }
    r->crc32 = ~reg_crc;
    return 1u;
}

static uint32_t FSX_COLD_EXT swap_write_b1_async_chunk_on_temp(void *arg)
{
    void *fp = arg;
    swap_region_t *r = &swap_ctx.hdr.regions[0];
    if (swap_ctx.b1_async_off == 0u) {
        swap_ctx.b1_async_crc = 0xFFFFFFFFu;
        if (swap_fseek(fp, r->file_offset) != 0)
            return 0u;
    }
    uint32_t rem = B1_ASYNC_BYTES - swap_ctx.b1_async_off;
    uint32_t chunk = (rem > SWAP_CHUNK_BYTES) ? SWAP_CHUNK_BYTES : rem;
    const uint8_t *src = (const uint8_t *)(uintptr_t)r->ram_addr + swap_ctx.b1_async_off;
    swap_ctx.b1_async_crc = swap_crc_update(swap_ctx.b1_async_crc, src, chunk);
    if (swap_fwrite(src, chunk, fp) != chunk)
        return 0u;
    swap_ctx.b1_async_off += chunk;
    if (swap_ctx.b1_async_off == B1_ASYNC_BYTES) {
        r->crc32 = swap_crc_combine(~swap_ctx.b1_async_crc, swap_ctx.b1_stack_crc,
                                    B1_STACK_SAVE_BYTES);
        swap_ctx.b1_saved = 1u;
        swap_ctx.async_region = (swap_region_mask() == SWAP_REGION_ALL_MASK)
            ? 3u : SWAP_MAX_REGIONS;
        swap_ctx.async_offset = 0u;
        return 1u;
    }
    return 2u;
}

static uint32_t FSX_COLD_EXT swap_write_async_chunk(void *fp)
{
    uint32_t idx;
    if (swap_ctx.b0_saved == 0u) {
        idx = 1u;
    } else if (swap_ctx.b1_saved == 0u) {
        uint32_t temp_sp = (uint32_t)(uintptr_t)(fsx_restore_stack + sizeof(fsx_restore_stack)) & ~7u;
        return fsx_call_on_stack(swap_write_b1_async_chunk_on_temp, fp, temp_sp);
    } else {
        idx = swap_ctx.async_region;
        while (idx < SWAP_MAX_REGIONS && !swap_region_is_saved(idx))
            ++idx;
        if (idx >= SWAP_MAX_REGIONS)
            return 0u;
        if (idx == 5u && swap_ctx.cold_a_tail_saved != 0u) {
            swap_ctx.async_region = 6u;
            swap_ctx.async_offset = 0u;
            return 1u;
        }
        swap_ctx.async_region = idx;
    }
    swap_region_t *r = &swap_ctx.hdr.regions[idx];
    if (swap_ctx.async_offset == 0u) {
        swap_ctx.async_region_crc = 0xFFFFFFFFu;
        if (swap_fseek(fp, r->file_offset) != 0)
            return 0u;
    }
    uint32_t rem = r->size - swap_ctx.async_offset;
    uint32_t chunk = (rem > SWAP_CHUNK_BYTES) ? SWAP_CHUNK_BYTES : rem;
    const uint8_t *src = (const uint8_t *)(uintptr_t)r->ram_addr + swap_ctx.async_offset;
    swap_ctx.async_region_crc = swap_crc_update(swap_ctx.async_region_crc, src, chunk);
    if (swap_fwrite(src, chunk, fp) != chunk)
        return 0u;
    swap_ctx.async_offset += chunk;
    if (swap_ctx.async_offset == r->size) {
        r->crc32 = ~swap_ctx.async_region_crc;
        if (idx == 1u)
            swap_ctx.b0_saved = 1u;
        else if (idx == 3u)
            swap_ctx.gr2_front_saved = 1u;
        ++swap_ctx.async_region;
        swap_ctx.async_offset = 0u;
        return 1u;
    }
    return 2u;
}

static uint32_t FSX_COLD swap_read_region_range(void *fp, uint32_t idx, uint32_t show_ui, uint32_t t0)
{
    (void)show_ui;
    (void)t0;
    const swap_region_t *r = &swap_ctx.hdr.regions[idx];
    uint32_t rem = r->size;
    uint8_t *dst = (uint8_t *)(uintptr_t)r->ram_addr;
    uint32_t crc = 0xFFFFFFFFu;
    if (!swap_region_is_saved(idx))
        return 1u;
    if (swap_fseek(fp, r->file_offset) != 0)
        return 0u;
    while (rem > 0u) {
        uint32_t chunk = (rem > SWAP_CHUNK_BYTES) ? SWAP_CHUNK_BYTES : rem;
        if (swap_fread(dst, chunk, fp) != chunk)
            return 0u;
        crc = swap_crc_update(crc, dst, chunk);
        dst += chunk;
        rem -= chunk;
    }
    return (~crc == r->crc32) ? 1u : 0u;
}

/* Read the preserved rows only after one stock frame has completed, while VDC layers are hidden. */
static const char swap_band_log_level[] FSX_COLD_EXT_RODATA = "WARN";
static const char swap_band_log_code[] FSX_COLD_EXT_RODATA = "W_SWAP_BAND";
static const char swap_band_log_subsystem[] FSX_COLD_EXT_RODATA = "SWAP";
static const char swap_band_log_target[] FSX_COLD_EXT_RODATA = "-";
static const char swap_band_log_detail[] FSX_COLD_EXT_RODATA =
    "GR1 front/read/CRC fail";

static uint32_t FSX_COLD_EXT swap_restore_scope_band_after_frame(void)
{
    void *fp = swap_ctx.fp;
    uint32_t restore_fb2 = swap_fb2_grid_band_saved();
    if (swap_scope_band_saved() == 0u)
        return 1u;
    if (!fp)
        goto fail;

    uint32_t front = *(const volatile uint32_t *)(uintptr_t)GR1_SHADOW_PTR;
    if (front != FB1_ADDR && front != FB4_ADDR)
        goto fail;
    uint32_t back = front ^ (FB1_ADDR ^ FB4_ADDR);
    swap_region_t *r = &swap_ctx.hdr.regions[2];
    uint32_t row_offset;
    if (r->size == SCOPE_BAND_EXT_BYTES)
        row_offset = PANEL_BAND_OFFSET;
    else if (r->size == SCOPE_BAND_BYTES)
        row_offset = SCOPE_BAND_OFFSET;
    else
        goto fail;
    r->ram_addr = front + row_offset;
    if (swap_read_region_range(fp, 2u, 0u, 0u) == 0u)
        goto fail;
    if (restore_fb2 != 0u) {
        swap_ctx.hdr.regions[3].ram_addr = FB2_ADDR + SCOPE_BAND_OFFSET;
        swap_ctx.hdr.regions[3].size = SCOPE_BAND_BYTES;
        if (swap_read_region_range(fp, 3u, 0u, 0u) == 0u)
            goto fail;
        CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(
            (void *)(uintptr_t)swap_ctx.hdr.regions[3].ram_addr, SCOPE_BAND_BYTES);
    }
    copy_bytes((uint8_t *)(uintptr_t)(back + row_offset),
               (const volatile uint8_t *)(uintptr_t)(front + row_offset), r->size);
    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(
        (void *)(uintptr_t)(front + row_offset), r->size);
    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(
        (void *)(uintptr_t)(back + row_offset), r->size);
    __asm__ volatile("dsb sy" ::: "memory");

    swap_ctx.fp = 0;
    if (CALL(int32_t (*)(void *), FAT_FCLOSE)(fp) != 0) {
        fp = 0;
        goto fail;
    }
    return 1u;

fail:
    swap_ctx.fp = 0;
    if (fp)
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    append_fsx_log(swap_band_log_level, swap_band_log_code,
                   swap_band_log_subsystem, swap_band_log_target,
                   swap_band_log_detail);
    return 0u;
}

static uint32_t FSX_COLD_EXT swap_read_async_chunk(void *fp)
{
    uint32_t idx = swap_ctx.async_region;
    if (idx < 2u || idx > 6u)
        return 0u;
    while (idx <= 6u && !swap_region_is_saved(idx)) {
        ++idx;
        swap_ctx.async_region = idx;
        swap_ctx.async_offset = 0u;
    }
    if (idx == 5u) {
        swap_ctx.async_region = 6u;
        swap_ctx.async_offset = 0u;
        return 1u;
    }
    if (idx > 6u)
        return 1u;
    const swap_region_t *r = &swap_ctx.hdr.regions[idx];
    if (swap_ctx.async_offset == 0u) {
        swap_ctx.async_region_crc = 0xFFFFFFFFu;
        if (swap_fseek(fp, r->file_offset) != 0)
            return 0u;
    }
    uint32_t rem = r->size - swap_ctx.async_offset;
    uint32_t chunk = (rem > SWAP_CHUNK_BYTES) ? SWAP_CHUNK_BYTES : rem;
    uint8_t *dst = (uint8_t *)(uintptr_t)r->ram_addr + swap_ctx.async_offset;
    if (swap_fread(dst, chunk, fp) != chunk)
        return 0u;
    swap_ctx.async_region_crc = swap_crc_update(swap_ctx.async_region_crc, dst, chunk);
    swap_ctx.async_offset += chunk;
    if (swap_ctx.async_offset == r->size) {
        if (~swap_ctx.async_region_crc != r->crc32)
            return 0u;
        ++swap_ctx.async_region;
        swap_ctx.async_offset = 0u;
        return 1u;
    }
    return 2u;
}

static void FSX_COLD_EXT swap_anim_io_step(void)
{
    if (swap_ctx.anim_io_mode == 1u) {
        void *fp = swap_ctx.fp;
        if (!fp || swap_ctx.save_open == 0u || swap_write_async_chunk(fp) == 0u) {
            if (fp) {
                void *vol = ((uintptr_t)fp >= 0x60000000u) ? *(void * const *)fp : fp;
                (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
                (void)CALL(int32_t (*)(void *), FAT_FFLUSH)(vol);
            }
            swap_ctx.fp = 0;
            swap_ctx.save_open = 0u;
            swap_ctx.anim_io_error = 1u;
            swap_ctx.anim_io_mode = 0u;
            if (fsx.in_anim == 0u || fsx_layers_committed == 0u)
                clear_gr2_overlay();
            init_pool_canary();
            fsx.swap_ready = 0u;
            fsx.swap_busy = 0u;
            return;
        }
        if (swap_ctx.gr2_front_saved != 0u && swap_ctx.gr2_clear_done == 0u &&
            fsx_splash_first_pending == 0u &&
            (fsx.in_anim == 0u || fsx_layers_committed == 0u)) {
            clear_gr2_overlay();
            swap_ctx.gr2_clear_done = 1u;
        }
        if (swap_ctx.b0_saved != 0u && swap_ctx.b1_saved != 0u &&
            swap_ctx.async_region >= SWAP_MAX_REGIONS)
            swap_save_finalize_on_b1();
    } else if (swap_ctx.anim_io_mode == 2u) {
        if (swap_ctx.async_region >= 7u)
            return;
        if (!swap_ctx.fp || swap_read_async_chunk(swap_ctx.fp) == 0u) {
            swap_ctx.anim_io_error = 1u;
            swap_ctx.anim_io_mode = 0u;
            return;
        }
    }
}

static uint32_t FSX_COLD swap_screen_opcode_is_overlay(uint8_t opcode)
{
    return (opcode == 0x21u || opcode == 0x43u || opcode == 0x64u ||
            opcode == 0x7Au || opcode == 0x7Bu || opcode == 0x7Cu) ? 1u : 0u;
}

static uint32_t FSX_AUX swap_screen_opcode_is_supported(uint8_t opcode)
{
    return (opcode == 0x20u || (opcode >= 0x22u && opcode <= 0x41u) ||
            opcode == 0x4Au || opcode == 0x33u || opcode == 0x50u ||
            opcode == 0x62u || opcode == 0x70u) ? 1u : 0u;
}

static uint32_t FSX_AUX swap_lean_runtime_ok(void)
{
    uint8_t opcode = *(const volatile uint8_t *)(uintptr_t)SNAPSHOT;
    uint8_t live_scope_mode =
        *(const volatile uint8_t *)(uintptr_t)(SNAPSHOT + SCOPE_MODE_OFFSET);
    uint8_t cached_scope_mode =
        *(const volatile uint8_t *)(uintptr_t)(RADIO_INIT_BUF + SCOPE_MODE_OFFSET);
    if (*(const volatile uint8_t *)(uintptr_t)(RADIO_INIT_READY_ADDR + 0x18u) == 0u ||
        swap_screen_opcode_is_overlay(opcode) != 0u ||
        swap_screen_opcode_is_supported(opcode) == 0u)
        return 0u;
    /* Stock waterfall/3DSS drawing advances GR1 incrementally; preserve its
       audited row band whenever either live or cached scope mode is active. */
    uint32_t scope_active =
        (((live_scope_mode | cached_scope_mode) & SCOPE_MODE_MASK) != 0u);
    uint32_t stock_ok =
        (fsx_rom_sig_equal(STOCK_REDRAW_ENTRY, stock_redraw_entry_sig) ||
         fsx_rom_sig_equal(STOCK_REDRAW_ENTRY, stock_redraw_entry_v2_hook_sig)) &&
        fsx_rom_sig_equal(STOCK_UI_DISPATCH, stock_ui_dispatch_sig) &&
        fsx_rom_sig_equal(STOCK_PAGE_REFRESH, stock_page_refresh_sig) &&
        fsx_rom_sig_equal(STOCK_SCALE_REFRESH, stock_scale_refresh_sig) &&
        fsx_rom_sig_equal(VDC5_LAYER_ENABLE, vdc_layer_enable_sig) &&
        fsx_rom_sig_equal(VDC5_LAYER_DISABLE, vdc_layer_disable_sig) &&
        fsx_rom_sig_equal(VDC5_CHANGE_READ, vdc_change_read_sig);
    if (stock_ok == 0u)
        return 0u;
    /* Lean pages preserve the GR1 band; active scope also preserves the FB2 grid. */
    return scope_active != 0u ? 2u : 1u;
}

static void FSX_COLD_EXT swap_setup_region_layout(swap_header_t *h)
{
    static const uint32_t sizes[SWAP_MAX_REGIONS] = {
        B1_SIZE, B0_SIZE, FB_BYTES, FB_BYTES, FB_BYTES, A_TAIL_SWAP_SIZE, FB_BYTES, FB_BYTES
    };
    uint32_t addrs[SWAP_MAX_REGIONS] = {
        B1_START, B0_START, swap_ctx.saved_gr2_back, swap_ctx.saved_gr2_front,
        FB2_ADDR, A_TAIL_START, swap_ctx.saved_gr1_back, swap_ctx.saved_gr1_front
    };
    uint32_t foff = SWAP_DATA_OFFSET;
    uint32_t use_scope_band = (swap_ctx.swap_fallback == 3u);
    uint32_t use_lean = (swap_ctx.swap_fallback == 0u) | use_scope_band;
    uint32_t mask = use_scope_band != 0u ?
                    (SWAP_REGION_LEAN_MASK | SWAP_REGION_SCOPE_BAND |
                     SWAP_REGION_FB2_GRID_BAND) :
                    (use_lean != 0u ?
                     (SWAP_REGION_LEAN_MASK | SWAP_REGION_SCOPE_BAND) : SWAP_REGION_ALL_MASK);
    uint32_t entry_id = fsx_root_ctx.entry_id & SWAP_ENTRY_ID_BITS;
    h->entry_id = entry_id | SWAP_HEADER_FLAGS_VALID |
                  (use_lean != 0u ? SWAP_HEADER_MODE_LEAN : 0u) |
                  (mask << SWAP_HEADER_MASK_SHIFT);
    for (uint32_t i = 0u; i < SWAP_MAX_REGIONS; ++i) {
        h->regions[i].ram_addr = addrs[i];
        h->regions[i].size = sizes[i];
        h->regions[i].file_offset = foff;
        h->regions[i].crc32 = 0u;
        foff += sizes[i];
    }
    if (use_lean != 0u) {
        h->regions[2].ram_addr = swap_ctx.saved_gr1_back + PANEL_BAND_OFFSET;
        h->regions[2].size = SCOPE_BAND_EXT_BYTES;
    }
    if (use_scope_band != 0u) {
        h->regions[3].ram_addr = FB2_ADDR + SCOPE_BAND_OFFSET;
        h->regions[3].size = SCOPE_BAND_BYTES;
    }
    if (use_lean == 0u && swap_ctx.cold_a_tail_saved != 0u)
        h->regions[5].crc32 = swap_ctx.cold_a_tail_crc;
}

static uint32_t FSX_COLD_EXT swap_header_regions_crc(const swap_header_t *h, uint32_t *out_crc)
{
    uint32_t mask;
    uint32_t saved;
    uint32_t crc;
    if (!h || !out_crc)
        return 0u;
    if ((h->entry_id & SWAP_HEADER_FLAGS_VALID) == 0u) {
        mask = SWAP_REGION_ALL_MASK;
    } else {
        mask = (h->entry_id & SWAP_HEADER_MASK_BITS) >> SWAP_HEADER_MASK_SHIFT;
        if ((mask != SWAP_REGION_ALL_MASK && mask != SWAP_REGION_LEAN_MASK &&
             mask != (SWAP_REGION_LEAN_MASK | SWAP_REGION_SCOPE_BAND) &&
             mask != (SWAP_REGION_LEAN_MASK | SWAP_REGION_SCOPE_BAND |
                      SWAP_REGION_FB2_GRID_BAND)) ||
            ((mask & SWAP_REGION_SCOPE_BAND) != 0u &&
             (h->entry_id & SWAP_HEADER_MODE_LEAN) == 0u) ||
            (h->entry_id & ~(SWAP_HEADER_FLAGS_VALID | SWAP_HEADER_MODE_LEAN |
                             SWAP_HEADER_MASK_BITS | SWAP_ENTRY_ID_BITS)) != 0u)
            return 0u;
    }
    saved = mask == SWAP_REGION_ALL_MASK ? SWAP_REGION_ALL_MASK : SWAP_REGION_LEAN_MASK;
    if (mask & SWAP_REGION_SCOPE_BAND)
        saved |= 1u << 2;
    if (mask & SWAP_REGION_FB2_GRID_BAND)
        saved |= 1u << 3;
    crc = h->regions[0].crc32;
    for (uint32_t i = 1u; i < SWAP_MAX_REGIONS; ++i) {
        if ((saved & (1u << i)) == 0u)
            continue;
        crc = swap_crc_combine(crc, h->regions[i].crc32, h->regions[i].size);
    }
    *out_crc = crc;
    return 1u;
}

/* Phase 1 save on GR1_BACK temp stack: open SWAP.BIN ("r+b"), verify size, save B1 before touching B1! */
static void FSX_COLD swap_save_begin_on_temp(void)
{
    fsx.swap_ready = 0u;
    fsx.swap_busy = 1u;
    swap_ctx.save_open = 0u;
    swap_ctx.fp = 0;
    swap_ctx.anim_io_mode = 0u;
    swap_ctx.anim_io_error = 0u;
    swap_ctx.async_region = 0u;
    swap_ctx.async_offset = 0u;
    swap_ctx.gr2_clear_done = 0u;
    swap_ctx.io_chunk_cycles = 0u;
    swap_ctx.io_chunk_count = 0u;
    swap_ctx.redraw_start_cycles = 0u;
    swap_ctx.redraw_stage = 0u;
    swap_ctx.redraw_pending = 0u;
    swap_ctx.redraw_timeout = 0u;

    swap_ctx.hdr.magic = 0u;
    swap_ctx.hdr.version = SWAP_VERSION;
    swap_ctx.hdr.region_count = SWAP_MAX_REGIONS;
    swap_ctx.hdr.total_data_bytes = SWAP_TOTAL_DATA;
    swap_ctx.hdr.root_sp = fsx_root_ctx.sp;
    swap_setup_region_layout(&swap_ctx.hdr);
    swap_ctx.start_cycles = pmccntr_read();

    if (!api_sd_is_mounted())
        return;
    void *fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(swap_file_path, fopen_rpb);
    if (!fp)
        return;

    if (swap_fseek_whence(fp, 0, FSX_SEEK_END) != 0) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        return;
    }
    int32_t fsz_s = verified_fat_ftell(fp);
    if (fsz_s < (int32_t)SWAP_MIN_FILE_BYTES || swap_fseek(fp, 0u) != 0) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        return;
    }
    swap_ctx.orig_file_size = (uint32_t)fsz_s;

    /* Invalidate header on disk first so an interrupted save can never look valid */
    if (swap_fwrite(&swap_ctx.hdr, sizeof(swap_header_t), fp) != sizeof(swap_header_t)) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        return;
    }

    swap_ctx.start_cycles = pmccntr_read();
    swap_ctx.b1_async_off = 0u;
    swap_ctx.b1_async_crc = 0xFFFFFFFFu;
    swap_ctx.b1_stack_crc = 0u;
    swap_ctx.b0_saved = 0u;
    swap_ctx.b1_saved = 0u;
    swap_ctx.gr2_front_saved = 0u;

    /* Save only the B1 FSX stack + guard slice before switching SP to B1;
       the remaining bottom 356,352 B of B1 are untouched until post-splash. */
    {
        const swap_region_t *r0 = &swap_ctx.hdr.regions[0];
        uint32_t off = r0->file_offset + B1_ASYNC_BYTES;
        uint32_t rem = B1_STACK_SAVE_BYTES;
        const uint8_t *src = (const uint8_t *)(uintptr_t)(r0->ram_addr + B1_ASYNC_BYTES);
        uint32_t stack_crc = 0xFFFFFFFFu;
        if (swap_fseek(fp, off) != 0) {
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            return;
        }
        while (rem > 0u) {
            uint32_t chunk = (rem > SWAP_CHUNK_BYTES) ? SWAP_CHUNK_BYTES : rem;
            stack_crc = swap_crc_update(stack_crc, src, chunk);
            if (swap_fwrite(src, chunk, fp) != chunk) {
                (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
                return;
            }
            src += chunk;
            rem -= chunk;
        }
        swap_ctx.b1_stack_crc = ~stack_crc;
    }
    swap_ctx.fp = fp;
    swap_ctx.save_open = 1u;
}

/* Save the synchronous framebuffer band(s) before SPLASH reuses their slots. */
static void FSX_COLD swap_save_finish_on_b1(void)
{
    if (swap_ctx.save_open == 0u || !swap_ctx.fp) {
        swap_ctx.anim_io_mode = 0u;
        fsx.swap_busy = 0u;
        return;
    }
    void *fp = swap_ctx.fp;
    uint32_t ok = swap_write_region(fp, 2u /* GR2 back */, 0u);
    if (ok != 0u && swap_fb2_grid_band_saved() != 0u)
        ok = swap_write_region(fp, 3u, 0u);
    if (ok == 0u) {
        void *vol = ((uintptr_t)fp >= 0x60000000u) ? *(void * const *)fp : fp;
        (void)CALL(int32_t (*)(void *), FAT_FFLUSH)(vol);
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        swap_ctx.fp = 0;
        swap_ctx.save_open = 0u;
        swap_ctx.anim_io_mode = 0u;
        fsx.swap_ready = 0u;
        fsx.swap_busy = 0u;
        return;
    }
    swap_ctx.async_region = 1u;
    swap_ctx.async_offset = 0u;
    swap_ctx.anim_io_mode = 1u;
}

static void FSX_COLD swap_save_finalize_on_b1(void)
{
    void *fp = swap_ctx.fp;
    if (swap_ctx.save_open == 0u || !fp) {
        swap_ctx.anim_io_mode = 0u;
        fsx.swap_busy = 0u;
        return;
    }
    swap_ctx.hdr.magic = SWAP_MAGIC_U32;
    {
        uint32_t dcrc;
        if (swap_header_regions_crc(&swap_ctx.hdr, &dcrc) == 0u) {
            swap_ctx.anim_io_error = 1u;
            swap_ctx.anim_io_mode = 0u;
            swap_ctx.save_open = 0u;
            swap_ctx.fp = 0;
            fsx.swap_ready = 0u;
            fsx.swap_busy = 0u;
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            return;
        }
        swap_ctx.hdr.data_crc32 = dcrc;
    }
    swap_ctx.hdr.header_crc32 = swap_crc_ieee((const uint8_t *)&swap_ctx.hdr,
                                              (uint32_t)sizeof(swap_header_t) - 4u);
    uint32_t ok = swap_fseek(fp, 0u) == 0 &&
                  swap_fwrite(&swap_ctx.hdr, sizeof(swap_header_t), fp) == sizeof(swap_header_t);
    void *vol = ((uintptr_t)fp >= 0x60000000u) ? *(void * const *)fp : fp;
    int32_t rc_close = CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
    int32_t rc_flush = ok ? CALL(int32_t (*)(void *), FAT_FFLUSH)(vol) : -1;
    swap_ctx.fp = 0;
    swap_ctx.save_open = 0u;
    swap_ctx.anim_io_mode = 0u;
    init_pool_canary();
    fsx.swap_busy = 0u;
    if (ok != 0u && rc_close == 0 && rc_flush == 0) {
        fsx.swap_ready = 1u;
        fsx.swap_save_ms = u32_div(pmccntr_read() - swap_ctx.start_cycles +
                                   swap_ctx.cold_a_tail_backup_cycles, 5879u);
    } else {
        fsx.swap_ready = 0u;
    }
}

/* Final restore step running on the independent temporary stack. */
static void FSX_COLD swap_restore_reboot_fallback(void) __attribute__((noreturn));
static void FSX_COLD swap_restore_reboot_fallback(void)
{
    /* RAM may be only partly restored. Do not draw or return through FSX. */
    CALL(void (*)(void), STOCK_SHUTDOWN_EXEC)();
    for (;;)
        __asm__ volatile("wfi");
}

static void FSX_AUX swap_zero_framebuffer(uint32_t addr)
{
    volatile uint32_t *dst = (volatile uint32_t *)(uintptr_t)addr;
    for (uint32_t i = 0u; i < FB_BYTES / sizeof(uint32_t); ++i)
        dst[i] = 0u;
}

static void FSX_COLD swap_finish_restore_on_temp(void *fp, uint32_t keep_scope_fp_open)
    __attribute__((noreturn));
static void FSX_COLD swap_finish_restore_on_temp(void *fp, uint32_t keep_scope_fp_open)
{
    if (swap_read_region_range(fp, 0u /* B1 */, 0u, swap_ctx.start_cycles) == 0u) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        swap_restore_reboot_fallback();
    }
    if (keep_scope_fp_open != 0u) {
        /* Keep the validated file open until the first root frame has drawn. */
        swap_ctx.fp = fp;
    } else {
        if (CALL(int32_t (*)(void *), FAT_FCLOSE)(fp) != 0)
            swap_restore_reboot_fallback();
        swap_ctx.fp = 0;
    }
    /* B0 and B1 are stock-owned RAM; verify both again before returning them. */
    if (swap_crc_ieee((const uint8_t *)(uintptr_t)B1_START, B1_SIZE) !=
            swap_ctx.hdr.regions[0].crc32 ||
        swap_crc_ieee((const uint8_t *)(uintptr_t)B0_START, B0_SIZE) !=
            swap_ctx.hdr.regions[1].crc32) {
        swap_restore_reboot_fallback();
    }
    fsx.swap_restore_ms = u32_div(pmccntr_read() - swap_ctx.restore_start_cycles, 5879u);

    /* Restore GR1/GR2 shadow pointers & VDC50 FLM2 */
    *(volatile uint32_t *)(uintptr_t)GR1_SHADOW_PTR = swap_ctx.hdr.gr1_shadow;
    *(volatile uint32_t *)(uintptr_t)GR2_SHADOW_PTR = swap_ctx.hdr.gr2_shadow;
    if (swap_ctx.hdr.gr1_shadow == FB1_ADDR || swap_ctx.hdr.gr1_shadow == FB4_ADDR) {
        (void)CALL(int32_t (*)(uint32_t, uint32_t, void *), VDC5_CHANGE_READ)(
            0u, 4u, (void *)(uintptr_t)GR1_SHADOW_PTR);
    } else if ((swap_ctx.hdr.gr1_flm_rd & 1u) != 0u &&
               (swap_ctx.hdr.gr1_flm2 == FB1_ADDR || swap_ctx.hdr.gr1_flm2 == FB4_ADDR)) {
        uint32_t t1 = swap_ctx.hdr.gr1_flm2;
        (void)CALL(int32_t (*)(uint32_t, uint32_t, void *), VDC5_CHANGE_READ)(0u, 4u, &t1);
    }
    if ((swap_ctx.hdr.gr1_flm_rd & 1u) != 0u)
        *(volatile uint32_t *)(uintptr_t)GR1_FLM2 = swap_ctx.hdr.gr1_flm2;

    if (swap_ctx.hdr.gr2_shadow == FB0_ADDR || swap_ctx.hdr.gr2_shadow == FB3_ADDR) {
        (void)CALL(int32_t (*)(uint32_t, uint32_t, void *), VDC5_CHANGE_READ)(
            0u, 5u, (void *)(uintptr_t)GR2_SHADOW_PTR);
    } else if ((swap_ctx.hdr.gr2_flm_rd & 1u) != 0u &&
               (swap_ctx.hdr.gr2_flm2 == FB0_ADDR || swap_ctx.hdr.gr2_flm2 == FB3_ADDR)) {
        uint32_t t2 = swap_ctx.hdr.gr2_flm2;
        (void)CALL(int32_t (*)(uint32_t, uint32_t, void *), VDC5_CHANGE_READ)(0u, 5u, &t2);
    }
    if ((swap_ctx.hdr.gr2_flm_rd & 1u) != 0u)
        *(volatile uint32_t *)(uintptr_t)GR2_FLM2 = swap_ctx.hdr.gr2_flm2;

    fsx.gr1_front = (swap_ctx.hdr.gr1_shadow == FB4_ADDR) ? FB4_ADDR : FB1_ADDR;
    fsx.gr1_back = (fsx.gr1_front == FB1_ADDR) ? FB4_ADDR : FB1_ADDR;
    fsx.gr2_frame = (swap_ctx.hdr.gr2_shadow == FB3_ADDR) ? FB3_ADDR : FB0_ADDR;
    fsx.gr1_src = swap_ctx.hdr.gr1_src;
    fsx.gr2_src = swap_ctx.hdr.gr2_src;
    if (swap_is_lean() != 0u) {
        swap_ctx.redraw_start_cycles = pmccntr_read();
        vdc_layer_disable(3u);
        vdc_layer_disable(4u);
        vdc_layer_disable(5u);
        __asm__ volatile("dsb sy" ::: "memory");
        /* The stock redraw owns every pixel in these buffers; B2 stays untouched. */
        swap_zero_framebuffer(FB0_ADDR);
        swap_zero_framebuffer(FB1_ADDR);
        swap_zero_framebuffer(FB2_ADDR);
        swap_zero_framebuffer(FB3_ADDR);
        swap_zero_framebuffer(FB4_ADDR);
        volatile uint8_t *radio_page = (volatile uint8_t *)(uintptr_t)RADIO_INIT_BUF;
        for (uint32_t i = 0u; i < SNAPSHOT_SIZE; ++i)
            radio_page[i] = 0u;
        *(volatile uint8_t *)(uintptr_t)(RADIO_INIT_READY_ADDR + 5u) = 1u;
        __asm__ volatile("dsb sy" ::: "memory");
        swap_ctx.redraw_stage = 0u;
        swap_ctx.redraw_timeout = 0u;
        swap_ctx.redraw_pending = 1u;
    } else {
        vdc_restore_radio_layers();
        swap_ctx.redraw_start_cycles = pmccntr_read();
        swap_ctx.redraw_stage = 2u;
        swap_ctx.redraw_timeout = 0u;
        swap_ctx.redraw_pending = 1u;
    }

    fsx_fallback_active = 0u;
    fsx_gr1_src = swap_ctx.hdr.gr1_src;
    fsx_event_count = 0u;
    fsx_key_ring_head = 0u;
    fsx_key_ring_tail = 0u;
    for (uint32_t i = 0u; i < 5u; ++i)
        fsx_enc_accum[i] = 0;
    fsx_enc_claim_mask = 0u;
    fsx_back_mode = 0u;
    fsx_key_passthrough_mask = 0u;
    fsx_back_pressed = 0u;
    fsx_back_pending = 0u;
    fsx_back_grace_ticks = 0u;
    fsx_capture_pending = 0u;
    fsx_capture_deferred_shown = 0u;
    fsx_capture_toast_ticks = 0u;
    fsx_capture_toast_saved = 0u;
    fsx_capture_toast_fb = 0u;
    fsx_v3_app_active = 0u;
    fsx_v3_canvas_acquired = 0u;
    fsx_pwr_long_pending = 0u;
    fsx.in_anim = 0u;
    fsx.in_plugin = 0u;
    fsx.swap_ready = 0u;
    fsx.swap_busy = 0u;
    fsx.in_poweroff = 0u;
    fsx.return_radio_requested = 0u;
    fsx.radio_cache_valid = 0u;
    fsx_radio_live_valid = 0u;
    fsx_radio_update_ms = 0u;
    fsx.font_atlas_ok = 0u;
    fsx_splash_first_pending = 0u;
    fsx_exit_first_pending = 0u;
    __asm__ volatile("dsb sy" ::: "memory");
    fsx_ui_tid = 0u;
    fsx_active = 0u;
    key_state_store(KEY_IDLE);

    fsx_return_to_root(0u, 0u, 0u);
}

static void FSX_EXT swap_restore_on_temp(void *arg) __attribute__((noreturn));
static void FSX_EXT swap_restore_on_temp(void *arg)
{
    (void)arg;
    if (fsx_shell_service &&
        fsx_shell_service->struct_size >= offsetof(fsx_shell_service_t, cancel_io) + sizeof(fsx_shell_service->cancel_io) &&
        fsx_shell_service->cancel_io)
        fsx_shell_service->cancel_io();
    if (fsx_font_service && fsx_font_service->shutdown)
        fsx_font_service->shutdown();
    (void)close_all_plugin_fds();
    fsx.font_atlas_ok = 0u;
    fsx_font_service = 0;
    fsx_shell_service = 0;
    fsx_v3_module_loaded = 0u;
    fsx_v3_app_active = 0u;
    fsx_v3_canvas_acquired = 0u;
    {
        uint32_t cpsr;
        __asm__ volatile("mrs %0, cpsr\n\tcpsid i" : "=r"(cpsr) :: "memory");
        fsx_vfp_state.active_cnt = 0u;
        fsx_vfp_state.owner_tid = 0u;
        for (uint32_t i = 0u; i < FSX_VFP_MAX_SLOTS; ++i)
            fsx_vfp_state.slot_used[i] = 0u;
        for (uint32_t i = 0u; i < 256u; ++i)
            fsx_vfp_state.tid_to_slot[i] = 0xFFu;
        __asm__ volatile("dmb ish\n\tmsr cpsr_c, %0" :: "r"(cpsr) : "memory");
    }
    if (fsx.swap_ready == 0u) {
        swap_restore_reboot_fallback();
    }
    fsx.swap_busy = 1u;
    fsx.in_poweroff = 1u;
    fsx_pwr_long_pending = 0u;
    swap_ctx.restore_start_cycles = pmccntr_read();
    swap_ctx.redraw_start_cycles = 0u;
    swap_ctx.redraw_pending = 0u;
    swap_ctx.redraw_timeout = 0u;
    api_audiocap_disarm();
    fsx_tx_leave_mode();

    if (!api_sd_is_mounted()) {
        swap_restore_reboot_fallback();
    }
    void *fp = CALL(void *(*)(const char *, const char *), FAT_FOPEN)(swap_file_path, fopen_rb);
    if (!fp) {
        swap_restore_reboot_fallback();
    }

    swap_header_t rhdr;
    uint32_t got = swap_fread(&rhdr, sizeof(rhdr), fp);
    if (got != sizeof(rhdr) || rhdr.magic != SWAP_MAGIC_U32 || rhdr.version != SWAP_VERSION ||
        rhdr.region_count != SWAP_MAX_REGIONS || rhdr.total_data_bytes != SWAP_TOTAL_DATA ||
        swap_crc_ieee((const uint8_t *)&rhdr, (uint32_t)sizeof(rhdr) - 4u) != rhdr.header_crc32) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        swap_restore_reboot_fallback();
    }
    {
        uint32_t combined_crc;
        if (swap_header_regions_crc(&rhdr, &combined_crc) == 0u || combined_crc != rhdr.data_crc32) {
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            swap_restore_reboot_fallback();
        }
    }
    for (uint32_t i = 0u; i < SWAP_MAX_REGIONS; ++i) {
        uint32_t skip_layout = (i == 2u || i == 3u) &&
            (rhdr.entry_id & SWAP_HEADER_MODE_LEAN) != 0u;
        if (rhdr.regions[i].file_offset != swap_ctx.hdr.regions[i].file_offset ||
            (skip_layout == 0u &&
             (rhdr.regions[i].ram_addr != swap_ctx.hdr.regions[i].ram_addr ||
              rhdr.regions[i].size != swap_ctx.hdr.regions[i].size))) {
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            swap_restore_reboot_fallback();
        }
    }
    copy_bytes((uint8_t *)&swap_ctx.hdr, (const volatile uint8_t *)&rhdr, sizeof(rhdr));
    /* Cache this while the extension is still loaded at A-tail. Full-mode
       restore replaces A-tail and B1 before swap_finish_restore_on_temp runs. */
    uint32_t keep_scope_fp_open = swap_scope_band_saved();

    swap_ctx.fp = fp;
    swap_ctx.anim_io_error = 0u;
    swap_ctx.async_region = swap_is_lean() ? 7u : 2u;
    swap_ctx.async_offset = 0u;
    swap_ctx.io_chunk_cycles = 0u;
    swap_ctx.io_chunk_count = 0u;
    swap_ctx.anim_io_mode = 2u;
    fsx_exit_first_pending = 1u;
    run_exit_anim();
    if (swap_ctx.anim_io_error != 0u || swap_ctx.anim_io_mode != 0u ||
        swap_ctx.async_region <= 6u) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        swap_restore_reboot_fallback();
    }

    /* Full-mode A-tail staging is no longer executing after EXIT returns. */
    if (swap_is_lean() == 0u && swap_region_is_saved(5u) != 0u &&
        swap_read_region_range(fp, 5u, 0u, swap_ctx.start_cycles) == 0u) {
        (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
        swap_restore_reboot_fallback();
    }

    /* GR2, FB2 (GR0) and saved GR1 back are already restored.
       Put the display on that complete radio image before synchronously
       restoring B0 and saved GR1 front; otherwise every enabled layer is off. */
    if (swap_is_lean() == 0u) {
        fsx.gr1_front = swap_ctx.saved_gr1_back;
        fsx.gr1_back = swap_ctx.saved_gr1_front;
        *(volatile uint32_t *)(uintptr_t)GR1_SHADOW_PTR = fsx.gr1_front;
        __asm__ volatile("dsb sy" ::: "memory");
        (void)CALL(int32_t (*)(uint32_t, uint32_t, void *), VDC5_CHANGE_READ)(
            0u, 4u, (void *)(uintptr_t)GR1_SHADOW_PTR);
        vdc_restore_radio_layers();
    }

    swap_ctx.start_cycles = swap_ctx.restore_start_cycles;

    /* EXIT uses saved_gr1_front only; the other buffer was restored async. */
    static const uint8_t order[2] = { 1u, 7u };
    for (uint32_t k = 0u; k < 2u; ++k) {
        uint32_t idx = order[k];
        if (!swap_region_is_saved(idx))
            continue;
        if (swap_read_region_range(fp, idx, 0u, swap_ctx.start_cycles) == 0u) {
            (void)CALL(int32_t (*)(void *), FAT_FCLOSE)(fp);
            swap_restore_reboot_fallback();
        }
    }

    swap_finish_restore_on_temp(fp, keep_scope_fp_open);
}

static void FSX_AUX swap_restore_and_return_to_root(uint32_t from_poweroff)
{
    uint32_t temp_sp = (uint32_t)(uintptr_t)(fsx_restore_stack + sizeof(fsx_restore_stack)) & ~7u;
    fsx_enter_on_stack_noreturn(swap_restore_on_temp,
                                (void *)(uintptr_t)from_poweroff, temp_sp);
}

static void FSX_AUX check_back_force_reenter(void)
{
    if (fsx.in_plugin != 0u && fsx.in_anim == 0u && fsx.in_poweroff == 0u && fsx.swap_busy == 0u &&
        fsx_back_pending != 0u && fsx_back_grace_ticks >= BACK_GRACE_TICKS) {
        if (fsx_pwr_long_pending != 0u)
            render_poweroff_and_shutdown();
        if (fsx_v3_app_active != 0u || !fsx_shell_service || !fsx_shell_service->desktop_reenter)
            render_exit_and_shutdown();
        fsx_enter_on_stack_noreturn(fsx_shell_service->desktop_reenter, 0, FSX_STACK_TOP);
    }
}

static void FSX_AUX show_module_mismatch_and_return(void) __attribute__((noreturn));
static void FSX_AUX show_module_mismatch_and_return(void)
{
    fsx_tx_leave_mode();
    uint32_t fb = api_get_back_fb();
    fill_rect(fb, 128u, 205u, 544u, 70u, COLOR_BG_TOP);
    draw_emergency_text(fb, 220u, 232u, "FSX.ftx1sys missing or invalid", COLOR_WHITE, 2u);
    if (fsx_fallback_active != 0u) {
        fill_rect(FB4_ADDR, 128u, 205u, 544u, 70u, COLOR_BG_TOP);
        draw_emergency_text(FB4_ADDR, 220u, 232u, "FSX.ftx1sys missing or invalid", COLOR_WHITE, 2u);
    } else {
        flip_gr1_to_back();
    }
    __asm__ volatile("dsb sy" ::: "memory");
    (void)CALL(int32_t (*)(int32_t), FSX_DLY_TSK)(100);
    if (fsx.swap_ready != 0u)
        swap_restore_and_return_to_root(0u);
    vdc_restore_radio_layers();
    clear_gr2_overlay();
    *(volatile uint32_t *)(uintptr_t)GR1_SHADOW_PTR = swap_ctx.hdr.gr1_shadow;
    *(volatile uint32_t *)(uintptr_t)GR2_SHADOW_PTR = swap_ctx.hdr.gr2_shadow;
    if (swap_ctx.hdr.gr1_shadow == FB1_ADDR || swap_ctx.hdr.gr1_shadow == FB4_ADDR)
        (void)CALL(int32_t (*)(uint32_t, uint32_t, void *), VDC5_CHANGE_READ)(
            0u, 4u, (void *)(uintptr_t)GR1_SHADOW_PTR);
    if (swap_ctx.hdr.gr2_shadow == FB0_ADDR || swap_ctx.hdr.gr2_shadow == FB3_ADDR)
        (void)CALL(int32_t (*)(uint32_t, uint32_t, void *), VDC5_CHANGE_READ)(
            0u, 5u, (void *)(uintptr_t)GR2_SHADOW_PTR);
    clear_cold_code();
    fsx_ui_tid = 0u;
    fsx_active = 0u;
    key_state_store(KEY_IDLE);
    fsx_return_to_root(0u, 0u, 0u);
}

static uint32_t FSX_COLD fsx_main_on_b1_stack(void *unused)
{
    (void)unused;
    init_stack_canary();
    swap_save_finish_on_b1();
    if (swap_ctx.save_open != 0u && swap_ctx.anim_io_mode == 1u) {
        vdc_enter_plugin_mode();
    } else {
        vdc_layer_disable(3u);
        vdc_layer_disable(4u);
        (void)CALL(int32_t (*)(uint32_t, uint32_t, uint32_t, const void *), VDC5_COLOR_KEY)(0u, 5u, 0u, 0);
        fsx_single_layer = 1u;
        uint32_t gr2_src = FB_SRC_NONE;
        fsx.gr2_frame = select_gr2_framebuffer(&gr2_src);
        fsx.gr2_src = gr2_src;
        *(volatile uint32_t *)(uintptr_t)GR2_SHADOW_PTR = fsx.gr2_frame;
        __asm__ volatile("dsb sy" ::: "memory");
        (void)CALL(int32_t (*)(uint32_t, uint32_t, void *), VDC5_CHANGE_READ)(
            0u, 5u, (void *)(uintptr_t)GR2_SHADOW_PTR);
        clear_gr2_overlay();
    }
    pool_reset();

    /* Play the optional data-only ENTER.ftx1on animation before touching B1. */
    run_boot_splash();
    fsx.gr1_synced = 0u;

    /* The first pool reset happens while SWAP is still being saved. Refresh
       the pool map now that the splash has drained the asynchronous I/O. */
    if (swap_ctx.anim_io_mode == 0u)
        pool_reset();

    /* Load the shared runtime + shell module before entering desktop. */
    uint32_t module_t0 = pmccntr_read();
    uint32_t module_ok = load_v3_font_module();
    swap_ctx.module_load_cycles += pmccntr_read() - module_t0;
    if (module_ok == 0u || !fsx_shell_service || !fsx_shell_service->desktop_main)
        show_module_mismatch_and_return();

    load_sd_font_atlas();
    fsx_tx_enter_mode();
    append_swap_timing("enter");
    fsx_shell_service->desktop_main();
    for (;;)
        __asm__ volatile("wfi");
}

static void FSX_AUX show_cold_code_mismatch(uint32_t frame)
{
    /* The fail-closed path runs before the optional CJK atlas or cold segment is loaded. */
    fill_rect(frame, 128u, 205u, 544u, 70u, COLOR_BG_TOP);
    draw_emergency_text(frame, 220u, 232u, "SD files do not match firmware", COLOR_WHITE, 2u);
    __asm__ volatile("dsb sy" ::: "memory");
    (void)CALL(int32_t (*)(int32_t), FSX_DLY_TSK)(100);
}

static void FSX_COLD init_vfp_state_once(void)
{
    if (fsx_vfp_state.magic == FSX_VFP_MAGIC)
        return;
    uint8_t *p = (uint8_t *)&fsx_vfp_state;
    for (uint32_t i = 0u; i < (uint32_t)sizeof(fsx_vfp_state); ++i)
        p[i] = 0u;
    for (uint32_t i = 0u; i < 256u; ++i)
        fsx_vfp_state.tid_to_slot[i] = 0xFFu;
    __asm__ volatile("dmb ish" ::: "memory");
    fsx_vfp_state.magic = FSX_VFP_MAGIC;
    __asm__ volatile("dmb ish" ::: "memory");
}

void FSX_EXT fsx_main(uint32_t frame, uint32_t entry_cpsr)
{
    uint32_t gr2_src = FB_SRC_NONE;
    uint32_t fpsid = 0u;
    uint32_t cold_t0 = pmccntr_read();
    swap_ctx.cold_load_cycles = 0u;
    swap_ctx.module_load_cycles = 0u;
    swap_ctx.anim_validate_cycles = 0u;
    swap_ctx.anim_play_cycles = 0u;
    swap_ctx.swap_sd_read_cycles = 0u;
    swap_ctx.swap_sd_write_cycles = 0u;
    swap_ctx.swap_crc_cycles = 0u;
    swap_ctx.swap_seek_count = 0u;
    swap_ctx.swap_read_bytes = 0u;
    swap_ctx.swap_write_bytes = 0u;
    swap_ctx.swap_fallback = 0u;
    swap_ctx.cold_a_tail_saved = 0u;
    swap_ctx.cold_a_tail_crc = 0u;
    swap_ctx.cold_a_tail_backup_cycles = 0u;

    if (load_cold_code() == 0u) {
        fsx_active = 0u;
        key_state_store(KEY_IDLE);
        show_cold_code_mismatch(frame);
        fsx_return_to_root(0u, 0u, 0u);
    }
    swap_ctx.cold_load_cycles = pmccntr_read() - cold_t0;

    detect_platform_language();
    fsx_single_layer = 0u;
    fsx.desktop_visible = 0u;
    fsx_lang_plugin = fsx_lang_platform;
    fsx_platform_heartbeat = 0u;
    fsx_last_heartbeat_cycles = pmccntr_read();
    fsx_back_press_heartbeat = 0u;
    fsx_radio_live_valid = 0u;
    fsx_radio_update_ms = 0u;
    api_audiocap_disarm();
    fsx_key_ring_head = 0u;
    fsx_key_ring_tail = 0u;
    for (uint32_t i = 0u; i < 5u; ++i)
        fsx_enc_accum[i] = 0;
    fsx_enc_claim_mask = 0u;
    fsx_back_mode = 0u;
    fsx_key_passthrough_mask = 0u;
    fsx_back_pressed = 0u;
    fsx_back_pending = 0u;
    fsx_back_grace_ticks = 0u;
    fsx_capture_pending = 0u;
    fsx_capture_deferred_shown = 0u;
    fsx_capture_toast_ticks = 0u;
    fsx_capture_next_id = 0u;
    for (uint32_t i = 0u; i < PLUGIN_FD_MAX; ++i)
        plugin_handle_clear(i);

    fsx_ui_tid = (uint32_t)(*(const volatile uint8_t *)(uintptr_t)0x608BFE10u);
    fsx_active = 1u;
    fsx.magic = 0x39585346u; /* 'FSX9' */
    fsx.gr1_front = (frame == FB4_ADDR) ? FB4_ADDR : FB1_ADDR;
    fsx.gr1_back = (fsx.gr1_front == FB1_ADDR) ? FB4_ADDR : FB1_ADDR;
    fsx.gr1_src = fsx_gr1_src;
    fsx.gr2_frame = select_gr2_framebuffer(&gr2_src);
    fsx.gr2_src = gr2_src;
    fsx.entry_cpsr = entry_cpsr;
    fsx.cycle_last = pmccntr_read();
    fsx.draw_cycle = fsx.cycle_last;
    fsx.uptime_ticks = 0u;
    fsx.main_msg_count = 0u;
    fsx.last_main_sig = main_frame_sig();
    fsx.exit_requested = 0u;
    fsx.return_radio_requested = 0u;
    fsx.rescan_requested = 0u;
    fsx.launch_idx = 0u;
    fsx.num_pages = 1u;
    fsx.cur_page = 0u;
    fsx.pressed_slot = -1;
    fsx.down_slot = -1;
    fsx.down_btn = 0u;
    fsx.touch_down = 0u;
    fsx.active_plugin_footprint = 0u;
    fsx.gr1_synced = 0u;
    fsx.font_atlas_ok = 0u;
    fsx.swap_ready = 0u;
    fsx.swap_busy = 0u;
    fsx.swap_save_ms = 0u;
    fsx.swap_restore_ms = 0u;
    fsx.in_anim = 0u;
    fsx.in_plugin = 0u;
    fsx_splash_first_pending = 0u;
    fsx_exit_first_pending = 0u;
    fsx.last_launch_idx = 0u;
    fsx.capture_count = 0u;
    fsx_cached_icon_count = 0u;
    fsx_active_plugin_name[0] = '\0';

    /* Snapshot stock VDC50 pointers & FLM2 BEFORE any FSX draw or flip */
    swap_ctx.saved_gr1_front = fsx.gr1_front;
    swap_ctx.saved_gr1_back = fsx.gr1_back;
    swap_ctx.saved_gr2_front = fsx.gr2_frame;
    swap_ctx.saved_gr2_back = (fsx.gr2_frame == FB0_ADDR) ? FB3_ADDR : FB0_ADDR;
    swap_ctx.saved_gr2_src = gr2_src;
    swap_ctx.hdr.gr1_shadow = *(const volatile uint32_t *)(uintptr_t)GR1_SHADOW_PTR;
    swap_ctx.hdr.gr2_shadow = *(const volatile uint32_t *)(uintptr_t)GR2_SHADOW_PTR;
    swap_ctx.hdr.gr1_flm_rd = *(const volatile uint32_t *)(uintptr_t)GR1_FLM_RD;
    swap_ctx.hdr.gr1_flm2 = *(const volatile uint32_t *)(uintptr_t)GR1_FLM2;
    swap_ctx.hdr.gr2_flm_rd = *(const volatile uint32_t *)(uintptr_t)GR2_FLM_RD;
    swap_ctx.hdr.gr2_flm2 = *(const volatile uint32_t *)(uintptr_t)GR2_FLM2;
    swap_ctx.hdr.gr1_src = fsx_gr1_src;
    swap_ctx.hdr.gr2_src = gr2_src;

    init_vfp_state_once();
    fsx.vfp_enabled = fsx_vfp_enable_asm(&fpsid);
    fsx.vfp_fpsid = fpsid;
    init_api_tables();

    /* The entry hook already put SP on the private stack outside every SWAP region. */
    swap_save_begin_on_temp();

    /* Switch permanently to B1 32 KiB private stack for remaining SWAP, FAT, UI & plugins */
    (void)fsx_call_on_stack(fsx_main_on_b1_stack, 0, FSX_STACK_TOP);
    for (;;)
        __asm__ volatile("wfi");
}

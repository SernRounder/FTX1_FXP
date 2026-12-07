#ifndef FSX_V3_MODULE_H
#define FSX_V3_MODULE_H

#include <stdint.h>

#include "fsx_api.h"
#include "fsx_v3_format.h"
#include "fsx_tx.h"

#define FSX_VFP_MAGIC      0x56465032u /* "VFP2" */
#define FSX_VFP_MAX_SLOTS  6u
#define FSX_VFP_STATE_SIZE 0x00000800u /* 2 KiB resident VFPv3-D32/NEON state budget */

typedef struct {
    uint32_t fpscr;
    uint32_t pad;
    uint32_t d[64];        /* 32 x 64-bit VFPv3-D32/NEON registers (d0..d31) */
    uint32_t align_pad[2]; /* Total 272 B = 0x110 for asm shift-add */
} fsx_vfp_slot_t;

typedef struct {
    uint32_t magic;                          /* +0x000: FSX_VFP_MAGIC ("VFP2") */
    uint32_t active_cnt;                     /* +0x004 */
    uint32_t owner_tid;                      /* +0x008 */
    uint32_t saved_cpacr;                    /* +0x00C */
    uint32_t saved_fpexc;                    /* +0x010 */
    uint8_t  slot_used[FSX_VFP_MAX_SLOTS];   /* +0x014 */
    uint8_t  pad[6];                         /* +0x01A */
    uint8_t  tid_to_slot[256];               /* +0x020: 0xFF = non-VFP */
    fsx_vfp_slot_t slots[FSX_VFP_MAX_SLOTS]; /* +0x120 */
} fsx_vfp_state_t;

typedef char fsx_vfp_slot_size_must_be_0x110[(sizeof(fsx_vfp_slot_t) == 0x110u) ? 1 : -1];
typedef char fsx_vfp_state_size_must_fit_2k[(sizeof(fsx_vfp_state_t) <= FSX_VFP_STATE_SIZE) ? 1 : -1];
typedef char fsx_vfp_state_align_must_be_4[(_Alignof(fsx_vfp_state_t) == 4u) ? 1 : -1];
typedef char fsx_vfp_off_active[(offsetof(fsx_vfp_state_t, active_cnt) == 0x004u) ? 1 : -1];
typedef char fsx_vfp_off_owner[(offsetof(fsx_vfp_state_t, owner_tid) == 0x008u) ? 1 : -1];
typedef char fsx_vfp_off_cpacr[(offsetof(fsx_vfp_state_t, saved_cpacr) == 0x00Cu) ? 1 : -1];
typedef char fsx_vfp_off_fpexc[(offsetof(fsx_vfp_state_t, saved_fpexc) == 0x010u) ? 1 : -1];
typedef char fsx_vfp_off_used[(offsetof(fsx_vfp_state_t, slot_used) == 0x014u) ? 1 : -1];
typedef char fsx_vfp_off_tid[(offsetof(fsx_vfp_state_t, tid_to_slot) == 0x020u) ? 1 : -1];
typedef char fsx_vfp_off_slots[(offsetof(fsx_vfp_state_t, slots) == 0x120u) ? 1 : -1];

typedef struct {
    uint32_t struct_size;
    uint32_t abi_version;
    uint32_t capabilities_low;
    uint32_t capabilities_high;
    uint32_t selected_language;
    uint32_t app_footprint;
    const fsx_api_t *legacy;
    const fsx_v3_app_header_t *app_header;
    int32_t *kernel_task_ids; /* FSX-owned dormant TCBs reused across module reloads. */
    int32_t (*present_canvas)(uint32_t y, uint32_t height);
    int32_t (*screenshot_request)(void);
    void *app_file; /* Reserved (0); FXV3 container is closed before app entry. */
    int32_t *kernel_sem_id; /* FSX-owned resource lock semaphore reused across module reloads. */
    void (*log_event)(const char *level, const char *code, const char *subsys,
                      const char *target, const char *detail);
    const fsx_tx_host_ops_t *tx_ops;
    /* V3.0.1 host extensions */
    int32_t *kernel_flg_ids;  /* FSX-owned 4-slot NORTi event-flag ID pool reused across reloads. */
    int32_t *kernel_sem_ids;  /* FSX-owned 4-slot NORTi semaphore ID pool reused across reloads. */
    void    *vfp_state;       /* Pointer to resident 2 KiB fsx_vfp_state_t (VFPv3-D32/NEON). */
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
} fsx_v3_host_t;

typedef int32_t (*fsx_v3_module_entry_fn)(const fsx_v3_host_t *host,
                                          uint32_t app_entry,
                                          uint32_t required_caps_low,
                                          uint32_t required_caps_high,
                                          uint32_t selected_language);

int32_t fsx_v3_module_entry(const fsx_v3_host_t *host, uint32_t app_entry,
                            uint32_t required_caps_low,
                            uint32_t required_caps_high,
                            uint32_t selected_language);

void fsx_v3_task_entry(uint32_t slot);
void fsx_v3_vfp_call(void (*fn)(void *), void *arg);
uint32_t fsx_v3_task_prepare(uint32_t slot, uint32_t *out_stack_top);
void fsx_v3_task_run(uint32_t slot);
void fsx_v3_task_finish(uint32_t slot);

#endif

#ifndef FSX_V3_MODULE_H
#define FSX_V3_MODULE_H

#include <stdint.h>

#include "fsx_api.h"
#include "fsx_v3_format.h"
#include "fsx_tx.h"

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

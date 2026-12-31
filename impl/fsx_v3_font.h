#ifndef FSX_V3_FONT_H
#define FSX_V3_FONT_H

#include <stdint.h>
#include "fsx_api.h"

/* Text scale: 1..8, or this value for 5/3 (the 14 px font drawn at about 23 px). */
#define FSX_FONT_SCALE_5_3 0x53u
#define FSX_FONT_WORKSPACE_BYTES 0x00010000u
#define FSX_FONT_INDEX_BYTES     0x0000A000u
#define FSX_FONT_GLYPH_CACHE_ENTRIES 160u
#define FSX_FONT_PAGE_RAW_BYTES  0x00001800u
#define FSX_FONT_SUPPLEMENT_MAX_BYTES 12288u
#define FSX_FONT_SIZE_SMALL      0u
#define FSX_FONT_SIZE_MEDIUM     1u

typedef struct {
    uint32_t struct_size;
    uint32_t (*initialize)(const fsx_api_t *legacy, void *workspace,
                           uint32_t workspace_bytes, uint32_t (*io_allowed)(void),
                           void (*draw_ascii)(uint32_t fb, int32_t x, int32_t y,
                                              uint8_t ch, uint16_t color, uint32_t scale));
    uint32_t (*mount_supplement)(void *app_file, uint32_t offset,
                                 uint32_t size, uint32_t crc32);
    void (*unmount_supplement)(void);
    void (*shutdown)(void);
    void (*draw_text)(uint32_t fb, int32_t x, int32_t y, const char *text,
                      uint16_t color, uint32_t size_id, uint32_t scale);
    uint32_t (*measure_text)(const char *text, uint32_t size_id, uint32_t scale);
    uint32_t (*glyph)(uint32_t fb, int32_t x, int32_t y, uint32_t cp,
                      uint16_t color, uint32_t size_id, uint32_t scale,
                      uint32_t *advance);
    uint32_t (*stats)(uint32_t *hits, uint32_t *misses, uint32_t *evictions,
                      uint32_t *system_index_bytes, uint32_t *supplement_index_bytes);
    uint32_t (*register_renderer)(uint32_t renderer_id, const void *ops);
    uint32_t (*prewarm_text)(const char *text, uint32_t size_id);
    uint32_t (*cache_info)(uint32_t *resident_glyphs, uint32_t *bytes_used,
                           uint32_t *bytes_capacity);
    uint32_t (*suspend_file)(void);
    uint32_t (*recover_system)(void);
} fsx_v3_font_service_t;

int32_t fsx_v3_font_lock(void);
void fsx_v3_font_unlock(void);
uint32_t fsx_v3_font_can_reopen_locked(void);
uint32_t fsx_v3_font_file_is_open_locked(void);
uint32_t fsx_v3_font_suspend_file_locked(void);
fsx_v3_font_service_t *fsx_v3_get_font_service(void);

#endif

#ifndef FSX_V3_FORMAT_H
#define FSX_V3_FORMAT_H

#include <stddef.h>
#include <stdint.h>

#define FSX_V3_APP_MAGIC_U32       0x33565846u /* "FXV3" */
#define FSX_V3_APP_FORMAT          2u
#define FSX_V3_ABI_VERSION         0x0301u
#define FSX_V3_APP_HEADER_BYTES    272u
#define FSX_V3_APP_LOAD_ADDR       0x607E8B40u
#define FSX_V3_APP_MAX_BYTES       0x000C0000u /* Full 768 KiB B0 application span */
#define FSX_V3_MODULE_MAGIC_U32    0x59533346u /* "F3SY" */
#define FSX_V3_MODULE_FORMAT       1u
#define FSX_V3_MODULE_ABI_VERSION  0x0301u
#define FSX_V3_MODULE_HEADER_BYTES 40u
#define FSX_V3_MODULE_SLOT_BYTES   0x00018000u /* 96 KiB resident runtime & shell module */
#define FSX_V3_MODULE_LOAD_ADDR    0x60904780u /* B1 top module slot below 32 KiB FSX stack */
#define FSX_V3_PLATFORM_VERSION    0x00030106u

#define FSX_V3_APP_FLAG_THUMB_ENTRY (1u << 0)
#define FSX_V3_APP_FLAG_FIXED_LOAD  (1u << 1)
#define FSX_V3_APP_FLAG_TRUSTED_DIAGNOSTIC (1u << 2)
#define FSX_V3_APP_FLAGS_SUPPORTED (FSX_V3_APP_FLAG_THUMB_ENTRY | FSX_V3_APP_FLAG_FIXED_LOAD | \
                                    FSX_V3_APP_FLAG_TRUSTED_DIAGNOSTIC)

#define FSX_V3_LANG_ZH      1u
#define FSX_V3_LANG_EN      2u
#define FSX_V3_LANG_BIT_ZH  (1u << 0)
#define FSX_V3_LANG_BIT_EN  (1u << 1)
#define FSX_V3_LANG_BOTH    (FSX_V3_LANG_BIT_ZH | FSX_V3_LANG_BIT_EN)

enum fsx_v3_status {
    FSX_V3_OK             = 0,
    FSX_V3_E_INVALID      = -1,
    FSX_V3_E_UNSUPPORTED  = -2,
    FSX_V3_E_FULL         = -3,
    FSX_V3_E_STALE        = -4,
    FSX_V3_E_RANGE        = -5,
    FSX_V3_E_TIMEOUT      = -6,
    FSX_V3_E_IO           = -7,
    FSX_V3_E_BUSY         = -8,
    FSX_V3_E_TOO_MANY_OPEN= -9,
};

enum fsx_v3_capability {
    FSX_V3_CAP_GFX              = 1u << 0,
    FSX_V3_CAP_FS               = 1u << 1,
    FSX_V3_CAP_INPUT            = 1u << 2,
    FSX_V3_CAP_TIME             = 1u << 3,
    FSX_V3_CAP_MEM              = 1u << 4,
    FSX_V3_CAP_RTOS_TASKS       = 1u << 5,
    FSX_V3_CAP_SYS              = 1u << 6,
    FSX_V3_CAP_SCREENSHOT       = 1u << 7,
    FSX_V3_CAP_ENCODER_EXCLUSIVE= 1u << 8,
    FSX_V3_CAP_DSP              = 1u << 9,
    FSX_V3_CAP_AUDIO            = 1u << 10,
    FSX_V3_CAP_RADIO_READ       = 1u << 11,
    FSX_V3_CAP_RADIO_CONTROL    = 1u << 12,
    FSX_V3_CAP_TX               = 1u << 13,
    FSX_V3_CAP_CW               = 1u << 14,
    FSX_V3_CAP_SWR_SCAN         = 1u << 15,
    FSX_V3_CAP_AUDIO_RING       = 1u << 16,
    FSX_V3_CAP_SCOPE            = 1u << 17,
    FSX_V3_CAP_CAT_RPC          = 1u << 18,
    FSX_V3_CAP_RTOS_SYNC        = 1u << 19,
    FSX_V3_CAP_USB_TRANSPORT    = 1u << 20,
};

#define FSX_V3_CAPS_STAGE1 (FSX_V3_CAP_GFX | FSX_V3_CAP_FS | FSX_V3_CAP_INPUT | \
                            FSX_V3_CAP_TIME | FSX_V3_CAP_MEM | FSX_V3_CAP_RTOS_TASKS | \
                            FSX_V3_CAP_SYS | FSX_V3_CAP_SCREENSHOT | \
                            FSX_V3_CAP_ENCODER_EXCLUSIVE | FSX_V3_CAP_AUDIO | \
                            FSX_V3_CAP_RADIO_READ)

#define FSX_V3_CAPS_TX_GROUP (FSX_V3_CAP_RADIO_CONTROL | FSX_V3_CAP_TX | \
                              FSX_V3_CAP_CW | FSX_V3_CAP_SWR_SCAN | \
                              FSX_V3_CAP_CAT_RPC)

#define FSX_V3_CAPS_SUPPORTED (FSX_V3_CAPS_STAGE1 | FSX_V3_CAPS_TX_GROUP | \
                               FSX_V3_CAP_AUDIO_RING | FSX_V3_CAP_SCOPE | \
                               FSX_V3_CAP_RTOS_SYNC | FSX_V3_CAP_USB_TRANSPORT)

typedef struct {
    char magic[4];
    uint16_t format_version;
    uint16_t header_size;
    uint32_t abi_version;
    uint32_t flags;
    uint64_t required_capabilities;
    uint32_t min_platform_version;
    uint32_t load_addr;
    uint32_t entry_offset;
    uint32_t code_offset;
    uint32_t code_size;
    uint32_t bss_size;
    uint32_t icon_offset;
    uint32_t icon_size;
    uint32_t file_size;
    uint32_t payload_crc32;
    uint32_t header_crc32;
    uint32_t language_bitmap;
    char name_zh[32];
    char name_en[32];
    char summary_zh[48];
    char summary_en[48];
    uint32_t font_offset;
    uint32_t font_size;
    uint32_t font_crc32;
    uint32_t font_flags;
    uint8_t reserved[24];
} fsx_v3_app_header_t;

typedef struct {
    char magic[4];
    uint16_t format_version;
    uint16_t header_size;
    uint32_t abi_version;
    uint32_t load_addr;
    uint32_t entry_offset;
    uint32_t image_size;
    uint32_t bss_size;
    uint32_t flags;
    uint32_t image_crc32;
    uint32_t header_crc32;
} fsx_v3_module_header_t;

typedef char fsx_v3_app_header_size_must_be_272[
    (sizeof(fsx_v3_app_header_t) == FSX_V3_APP_HEADER_BYTES) ? 1 : -1];
typedef char fsx_v3_module_header_size_must_be_40[
    (sizeof(fsx_v3_module_header_t) == FSX_V3_MODULE_HEADER_BYTES) ? 1 : -1];

#endif

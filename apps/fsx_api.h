#ifndef FSX_API_H
#define FSX_API_H

#include <stddef.h>
#include <stdint.h>

#define FXA_MAGIC_U32          0x31415846u /* "FXA1" little-endian */
#define FXA_VERSION_V1         1u
#define FXA_VERSION_V2         2u
#define FXA_VERSION_V3         3u
#define FXA_VERSION            FXA_VERSION_V3

#define FXA_LOAD_ADDR          0x607E8B40u /* B0 start */
#define FXA_MAX_SIZE           0x000C0000u /* B0 768 KiB */
#define FXA_OFFSCREEN_B0_ADDR  0x607ED340u /* B0 + 18 KiB (750 KiB free to B0 end) */
#define FXA_OFFSCREEN_B0_MAX   0x00004800u /* Max plugin code+bss to allow full B0 offscreen */

#define FXA_FLAG_NEEDS_VFP     (1u << 0)
#define FXA_FLAG_THUMB_ENTRY   (1u << 1)
#define FXA_FLAG_HAS_ICON      (1u << 2)
#define FXA_FLAG_ROLE_SPLASH   (1u << 3)

#define FXA_ICON_MAGIC_U32     0x314F4349u /* "ICO1" little-endian */
#define FXA_ICON_W             64u
#define FXA_ICON_H             64u
#define FXA_ICON_FMT_RGB565_A8 1u
#define FXA_ICON_PIXELS        (FXA_ICON_W * FXA_ICON_H)
#define FXA_ICON_DATA_BYTES    (FXA_ICON_PIXELS * 3u) /* RGB565 (2B) + A8 (1B) */
#define FXA_ICON_TOTAL_BYTES   (16u + FXA_ICON_DATA_BYTES) /* 12304 B */
#define FXA_MAX_ICON_SIZE      16384u

/* FTX1 paged 4-bit AA font loaded from I:\FTX-1\APP\UI\FONT.FXF */
#define FXF_MAGIC_U32          0x31585446u /* "FTX1" */
#define FXF_VERSION            1u
#define FXF_SIZE_SMALL         0u /* 14 px */
#define FXF_SIZE_MEDIUM        1u /* 18 px */
#define FXF_SIZE_LARGE         2u /* 42 px */

#define FSX_API_VERSION        6u

#define FSX_LANG_ZH            1u
#define FSX_LANG_EN            2u
#define FSX_LANG_BIT_ZH        (1u << 0)
#define FSX_LANG_BIT_EN        (1u << 1)
#define FSX_LANG_BITMAP_BOTH   (FSX_LANG_BIT_ZH | FSX_LANG_BIT_EN)

#define FSX_MEM_READ           (1u << 0)
#define FSX_MEM_WRITE          (1u << 1)
#define FSX_MEM_EXEC           (1u << 2)
#define FSX_MEM_CACHEABLE      (1u << 3)
#define FSX_MEM_FRAMEBUFFER    (1u << 4)
#define FSX_MEM_CODE           (1u << 5)
#define FSX_MEM_REGION_MAX     8u

/* Encoder IDs for poll_encoder(id) */
#define FSX_ENC_MAIN_DIAL      0u
#define FSX_ENC_SUB_DIAL       1u
#define FSX_ENC_SUB_DSP        2u
#define FSX_ENC_FUNC           3u
#define FSX_ENC_MAIN_DSP       4u

/* Key event subtypes for pop_key_event(code, subtype) */
#define FSX_KEY_RELEASE        0u
#define FSX_KEY_PRESS          1u
#define FSX_KEY_LONG_PRESS     2u

/* Seek origins for sd_fseek(fp, offset, whence) */
#define FSX_SEEK_SET           0
#define FSX_SEEK_CUR           1
#define FSX_SEEK_END           2

typedef struct {
    char     magic[4];      /* "FXA1" */
    uint16_t version;       /* 1 (legacy), 2 (icon / role flags), or 3 (bilingual app) */
    uint16_t flags;         /* bit0: needs_vfp, bit1: thumb_entry, bit2: has_icon, bit3: role_splash */
    uint32_t load_addr;     /* must == 0x607E8B40 */
    uint32_t entry_offset;  /* relative to load_addr (< code_size) */
    uint32_t code_size;     /* code+rodata+data payload bytes */
    uint32_t bss_size;      /* zeroed after load_addr + code_size */
    uint32_t payload_crc32; /* IEEE CRC32 of code payload bytes */
    uint32_t icon_size;     /* v1: reserved (0); v2/v3: 0 or FXA_ICON_TOTAL_BYTES (12304) */
    char     name[32];      /* NUL-terminated UTF-8; English name for v3 compatibility */
} fxa_header_t;             /* legacy prefix, always 64 B */

typedef struct {
    uint32_t language_bitmap; /* bit0: zh, bit1: en */
    char     name_zh[32];     /* NUL-terminated UTF-8 */
    char     name_en[32];     /* NUL-terminated UTF-8 */
} fxa_header_v3_extension_t; /* 68 B; follows the legacy prefix */

#define FXA_HEADER_BASE_SIZE 64u
#define FXA_HEADER_V3_SIZE   132u

typedef char fxa_header_base_size_must_be_64[(sizeof(fxa_header_t) == 64u) ? 1 : -1];
typedef char fxa_header_v3_extension_size_must_be_68[(sizeof(fxa_header_v3_extension_t) == 68u) ? 1 : -1];

typedef struct {
    uint32_t magic;         /* "ICO1" (0x314F4349) */
    uint16_t width;         /* 64 */
    uint16_t height;        /* 64 */
    uint16_t format;        /* 1 = RGB565 (W*H*2 B) followed by A8 (W*H B) */
    uint16_t reserved;      /* 0 */
    uint32_t icon_crc32;    /* IEEE CRC32 of icon pixel+alpha bytes */
} fxa_icon_header_t;        /* 16 B */

typedef struct {
    uint32_t valid;         /* 1 if initialized from valid status snapshot */
    uint32_t active_vfo;    /* 0 = MAIN, 1 = SUB */
    uint32_t tx_active;     /* 0 = RX, 1 = TX */
    uint32_t main_freq_hz;  /* Main RX frequency in Hz */
    uint32_t sub_freq_hz;   /* Sub VFO frequency in Hz */
    uint8_t  main_mode;     /* 0x00..0x13 */
    uint8_t  sub_mode;      /* 0x00..0x13 */
    uint8_t  main_s_raw;    /* 0..255 */
    uint8_t  main_s_cal;    /* 0..180 calibrated */
    uint8_t  sub_s_raw;     /* 0..255 */
    uint8_t  sub_s_cal;     /* 0..180 calibrated */
    uint8_t  sub_meter_raw; /* +0x0D0 PO/ALC/SWR */
    uint8_t  last_opcode;   /* last accepted status opcode */
} fsx_radio_state_t;

typedef struct {
    uint32_t base;
    uint32_t size;
    uint32_t flags;
} fsx_mem_region_t;

typedef struct {
    /* --- v1 ABI (15 words = 60 bytes, exact layout preserved for legacy DEMO.FXA) --- */
    uint32_t api_version;   /* 1 for v1 FXA, 3 for v2/v3 FXA/FXS */
    uint32_t vfp_enabled;   /* 1 if VFPv3-D16 verified & enabled, else 0 */
    uint32_t vfp_fpsid;     /* FPSID register value (0 if VFP disabled) */
    uint32_t (*get_back_fb)(void);
    void     (*flip)(void);
    void     (*fill_rect)(uint32_t fb, uint32_t x, uint32_t y,
                          uint32_t w, uint32_t h, uint16_t color);
    void     (*draw_utf8)(uint32_t fb, uint32_t x, uint32_t y,
                          const char *utf8, uint16_t color);
    uint32_t (*poll_touch)(int32_t *x, int32_t *y); /* returns 1 only on active press/hold, 0 on idle/release */
    uint32_t (*poll_keys)(uint16_t *last_key);
    uint32_t (*pmccntr_read)(void);
    void     (*delay_ticks)(int32_t ticks);
    void    *(*pool_alloc)(uint32_t bytes, uint32_t align);
    uint32_t (*pool_avail)(void);
    uint32_t (*get_radio_state)(fsx_radio_state_t *out);
    void     (*exit_reboot)(void);

    /* --- v2 ABI extensions (cacheable offscreen + VFP AA primitives) --- */
    uint32_t (*get_offscreen_fb)(void);
    void     (*blit_rect)(uint32_t dst_fb, const uint16_t *src,
                          uint32_t dst_x, uint32_t dst_y,
                          uint32_t w, uint32_t h, uint32_t src_stride_px);
    void     (*fill_grad_v)(uint32_t fb, uint32_t x, uint32_t y,
                            uint32_t w, uint32_t h, uint16_t top_c, uint16_t bot_c);
    void     (*fill_rrect_aa)(uint32_t fb, int32_t x, int32_t y,
                              int32_t w, int32_t h, int32_t r,
                              uint16_t color, uint8_t alpha);
    void     (*fill_circle_aa)(uint32_t fb, int32_t cx_q8, int32_t cy_q8,
                               int32_t r_q8, uint16_t color, uint8_t alpha);
    void     (*draw_utf8_scale)(uint32_t fb, int32_t x, int32_t y,
                                const char *utf8, uint16_t color, uint32_t scale);

    /* --- v3 ABI extensions (iOS frosted glass + smooth 4-bit AA font atlas) --- */
    void     (*frosted_rrect)(uint32_t fb, int32_t x, int32_t y,
                              int32_t w, int32_t h, int32_t r,
                              uint16_t tint, uint8_t alpha);
    void     (*draw_text_aa)(uint32_t fb, int32_t x, int32_t y,
                             const char *utf8, uint16_t color, uint32_t size_id);
    uint32_t (*measure_text_aa)(const char *utf8, uint32_t size_id);

    /* --- v4 ABI extensions (R9 encoders, key ring, touch diag, RTC/TZ, FAT, audiocap, sysinfo) --- */
    int32_t  (*poll_encoder)(uint32_t id);          /* atomically read & zero delta for id 0..4 */
    uint32_t (*pop_key_event)(uint16_t *code, uint8_t *subtype); /* 1=popped, 0=empty */
    uint32_t (*get_touch_diag)(int32_t *cal_x, int32_t *cal_y,
                               int32_t *pre_x, int32_t *pre_y, uint32_t *raw_ev);
    uint32_t (*get_uptime_ticks)(void);             /* elapsed 10ms ticks since FSX entry */
    uint32_t (*get_main_msg_count)(void);           /* observed MAIN frame changes during FSX */
    uint32_t (*check_canary)(void);                 /* 1=stack & pool canaries intact, 0=corrupt */
    uint32_t (*get_rtc_bcd)(uint8_t out_bcd[7]);    /* wraps 0x604135D4: yr,mon,day,wday,hr,min,sec BCD */
    uint32_t (*get_tz_index)(void);                 /* *(uint8_t*)0x607C01C4 (0..52, 24=UTC+0, 30m step) */

    /* MiSPO NORTi FAT wrappers (drive 'I', e.g. "I:\\FTX-1\\...") */
    uint32_t (*sd_is_mounted)(void);
    void    *(*sd_fopen)(const char *path, const char *mode);
    uint32_t (*sd_fread)(void *ptr, uint32_t size, uint32_t nmemb, void *fp);
    uint32_t (*sd_fwrite)(const void *ptr, uint32_t size, uint32_t nmemb, void *fp);
    int32_t  (*sd_fseek)(void *fp, int32_t offset, int32_t whence);
    int32_t  (*sd_fclose)(void *fp);
    void    *(*sd_opendir)(const char *path);
    void    *(*sd_readdir)(void *dp);
    int32_t  (*sd_closedir)(void *dp);

    /* Read-only 16 kHz mono AF audio capture tap (IRQ4 @ 0x60445170, only copies when armed) */
    uint32_t (*get_gr2_back_fb)(void);
    uint32_t (*audiocap_arm)(int16_t *dst_buf, uint32_t max_samples);
    void     (*audiocap_disarm)(void);
    void     (*audiocap_status)(uint32_t *samples_captured, uint32_t *frames_seen,
                                uint32_t *overflows, uint32_t *armed,
                                uint32_t *first_frame_header, uint32_t *last_frame_header);

    /* Read-only FSX memory metadata for SYSINFO */
    uint32_t (*get_fsx_mem_info)(uint32_t *stack_base, uint32_t *stack_size,
                                 uint32_t *stack_hw, uint32_t *icon_count,
                                 uint32_t *pool_used, uint32_t *pool_total);

    /* --- v5 ABI extensions (R12 encoder claim & global BACK notification) --- */
    uint32_t (*enc_claim)(uint32_t mask); /* bit i=1 claims encoder i (suppresses stock E1) */
    uint32_t (*back_pending)(void);       /* 1 when platform global BACK short-press is pending */

    /* --- v6 ABI extensions --- */
    uint32_t (*lang)(void); /* effective language selected for this plugin */
    uint32_t (*mem_regions)(fsx_mem_region_t *out, uint32_t max);
} fsx_api_t;

typedef char fsx_mem_region_size_must_be_12[(sizeof(fsx_mem_region_t) == 12u) ? 1 : -1];
typedef char fsx_api_v1_prefix_must_be_60[(offsetof(fsx_api_t, get_offscreen_fb) == 60u) ? 1 : -1];
typedef char fsx_api_v6_lang_offset_must_be_192[(offsetof(fsx_api_t, lang) == 192u) ? 1 : -1];
typedef char fsx_api_v6_mem_regions_offset_must_be_196[(offsetof(fsx_api_t, mem_regions) == 196u) ? 1 : -1];
typedef char fsx_api_v6_size_must_be_200[(sizeof(fsx_api_t) == 200u) ? 1 : -1];

typedef void (*fxa_entry_fn)(const fsx_api_t *api);

#endif /* FSX_API_H */

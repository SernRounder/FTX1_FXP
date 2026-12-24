#include <stdint.h>

#include "fsx_v3_api.h"
#include "fsx_v3_font.h"
#include "fsx_v3_module.h"
#include "fsu_host.h"

typedef char fsx_v3_radio_snapshot_size_must_match_legacy[
    (sizeof(fsx_v3_radio_state_t) == sizeof(fsx_radio_state_t)) ? 1 : -1];

#define V3_MAX_FILES       8u
#define V3_MAX_DIRS        4u
#define V3_MAX_LEASES      16u
#define V3_MAX_TASKS       4u
#define V3_MAX_SEMS        4u
#define V3_MAX_FLGS        4u
#define V3_TASK_BOOT_STACK 512u
#define V3_TASK_STACK_MIN  2048u
#define V3_TASK_JOIN_MS    5000u
#define V3_NORTI_BASE      0x60400000u
#define V3_ROM_CREATE      0x00078FB0u
#define V3_ROM_START       0x0007A830u
#define V3_ROM_DELAY       0x000797C8u
#define V3_ROM_CHG_PRI     0x00077740u
#define V3_ROM_EXIT        0x00079894u
#define V3_ROM_CRE_SEM     0x00078DE8u
#define V3_ROM_DEL_SEM     0x00079558u
#define V3_ROM_WAIT_SEM    0x0007BE8Cu
#define V3_ROM_SIG_SEM     0x0007A4C8u
#define V3_ROM_CRE_FLG     0x00077EB8u
#define V3_ROM_CLR_FLG     0x00077A50u
#define V3_ROM_SET_FLG     0x0007A1E0u
#define V3_ROM_TWAI_FLG    0x0007BC64u

typedef struct {
    uint32_t attr;
    uint32_t exinf;
    void (*entry)(uint32_t);
    uint32_t priority;
    uint32_t stack_bytes;
    void *stack;
    const char *name;
} v3_task_params_t;

typedef struct {
    uint32_t attr;
    int32_t initial_count;
    int32_t max_count;
    const char *name;
} v3_sem_params_t;

typedef struct {
    uint32_t attr;
    uint32_t initial_ptn;
    const char *name;
} v3_flg_params_t;

typedef struct {
    int32_t semid;
    uint32_t generation;
    uint32_t active;
    volatile uint32_t waiters;
} v3_sem_slot_t;

typedef struct {
    int32_t flgid;
    uint32_t generation;
    uint32_t active;
    volatile uint32_t waiters;
} v3_flg_slot_t;

typedef struct {
    uint32_t fp;
    uint32_t generation;
} v3_file_slot_t;

typedef struct {
    uint8_t is_write;
    char norm_path[256];
} v3_file_meta_t;

typedef struct {
    uint32_t dp;
    uint32_t generation;
} v3_dir_slot_t;

typedef struct {
    uint32_t base;
    uint32_t size;
    uint32_t flags;
    uint32_t cache_attribute;
    uint32_t generation;
    uint32_t active;
} v3_lease_slot_t;

typedef struct {
    int32_t tid;
    volatile uint32_t active;
    volatile uint32_t running;
    volatile uint32_t stop_requested;
    uint32_t generation;
    uint32_t priority;
    uint32_t stack_base;
    uint32_t stack_size;
    void (*fn)(void *);
    void *arg;
    char name[16];
    uint8_t boot_stack[V3_TASK_BOOT_STACK] __attribute__((aligned(8)));
} v3_task_slot_t;

static const fsx_v3_host_t *g_host;
static const fsx_api_t *g_legacy;
static const fsx_v3_app_header_t *g_app_header;
static fsx_v3_ctx g_ctx;
static v3_file_slot_t g_files[V3_MAX_FILES];
static v3_file_meta_t g_file_meta[V3_MAX_FILES];
static v3_dir_slot_t g_dirs[V3_MAX_DIRS];
static v3_lease_slot_t g_leases[V3_MAX_LEASES];
static v3_task_slot_t g_tasks[V3_MAX_TASKS];
static v3_sem_slot_t g_sems[V3_MAX_SEMS];
static v3_flg_slot_t g_flgs[V3_MAX_FLGS];
static uint32_t g_selected_language;
static uint32_t g_app_footprint;
static uint32_t g_app_entry;
static uint32_t g_exit_requested;
static int32_t g_resource_sem;
static uint32_t g_rom_tasks_ok;
static uint32_t g_rom_sync_ok;
static int32_t g_app_result;
static int32_t g_fs_last_error;
static uint32_t g_transport_claimed;
static uint16_t g_swr_latched[101];
void *fsx_v3_vfp_state_ptr;

static uint32_t v3_ptr_valid(const void *ptr, uint32_t bytes);
static uint32_t v3_cstr_valid_nonempty(const char *s, uint32_t cap);
static void v3_mem_zero(void *dst, uint32_t n);
static const fsx_tx_host_ops_t *v3_tx_ops(void);

static int32_t (*const rom_cre_sem)(uint32_t, const v3_sem_params_t *) =
    (int32_t (*)(uint32_t, const v3_sem_params_t *))(uintptr_t)(V3_NORTI_BASE + V3_ROM_CRE_SEM);
static int32_t (*const rom_del_sem)(uint32_t) =
    (int32_t (*)(uint32_t))(uintptr_t)(V3_NORTI_BASE + V3_ROM_DEL_SEM);
static int32_t (*const rom_wait_sem)(uint32_t, int32_t) =
    (int32_t (*)(uint32_t, int32_t))(uintptr_t)(V3_NORTI_BASE + V3_ROM_WAIT_SEM);
static int32_t (*const rom_sig_sem)(uint32_t) =
    (int32_t (*)(uint32_t))(uintptr_t)(V3_NORTI_BASE + V3_ROM_SIG_SEM);
static int32_t (*const rom_cre_flg)(uint32_t, const v3_flg_params_t *) =
    (int32_t (*)(uint32_t, const v3_flg_params_t *))(uintptr_t)(V3_NORTI_BASE + V3_ROM_CRE_FLG);
static int32_t (*const rom_clr_flg)(uint32_t, uint32_t) =
    (int32_t (*)(uint32_t, uint32_t))(uintptr_t)(V3_NORTI_BASE + V3_ROM_CLR_FLG);
static int32_t (*const rom_set_flg)(uint32_t, uint32_t) =
    (int32_t (*)(uint32_t, uint32_t))(uintptr_t)(V3_NORTI_BASE + V3_ROM_SET_FLG);
static int32_t (*const rom_twai_flg)(uint32_t, uint32_t, uint32_t, uint32_t *, int32_t) =
    (int32_t (*)(uint32_t, uint32_t, uint32_t, uint32_t *, int32_t))(uintptr_t)(V3_NORTI_BASE + V3_ROM_TWAI_FLG);
static int32_t (*const rom_create_task)(uint32_t, const v3_task_params_t *) =
    (int32_t (*)(uint32_t, const v3_task_params_t *))(uintptr_t)(V3_NORTI_BASE + V3_ROM_CREATE);
static int32_t (*const rom_start_task)(int32_t, uint32_t) =
    (int32_t (*)(int32_t, uint32_t))(uintptr_t)(V3_NORTI_BASE + V3_ROM_START);
static int32_t (*const rom_delay)(int32_t) =
    (int32_t (*)(int32_t))(uintptr_t)(V3_NORTI_BASE + V3_ROM_DELAY);
static int32_t (*const rom_change_priority)(uint32_t, int32_t) =
    (int32_t (*)(uint32_t, int32_t))(uintptr_t)(V3_NORTI_BASE + V3_ROM_CHG_PRI);

static uint32_t v3_equal(const volatile uint8_t *actual, const uint8_t expected[12])
{
    for (uint32_t i = 0u; i < 12u; ++i) {
        if (actual[i] != expected[i])
            return 0u;
    }
    return 1u;
}

static uint32_t v3_crc32(const uint8_t *data, uint32_t size)
{
    uint32_t crc = 0xFFFFFFFFu;
    for (uint32_t i = 0u; i < size; ++i) {
        crc ^= data[i];
        for (uint32_t bit = 0u; bit < 8u; ++bit)
            crc = (crc >> 1) ^ ((crc & 1u) ? 0xEDB88320u : 0u);
    }
    return ~crc;
}

static uint32_t v3_text_valid(const char *text, uint32_t capacity)
{
    if (!text || capacity == 0u || text[0] == '\0')
        return 0u;
    for (uint32_t i = 1u; i < capacity; ++i) {
        if (text[i] == '\0')
            return 1u;
    }
    return 0u;
}

static uint32_t v3_app_header_valid(const fsx_v3_host_t *host, uint32_t app_entry,
                                   uint32_t required_caps_low,
                                   uint32_t required_caps_high,
                                   uint32_t selected_language)
{
    const fsx_v3_app_header_t *h = host->app_header;
    fsx_v3_app_header_t check;
    uint32_t header_crc;
    uint32_t expected_entry;
    if (!h || h->magic[0] != 'F' || h->magic[1] != 'X' ||
        h->magic[2] != 'V' || h->magic[3] != '3' ||
        h->format_version != FSX_V3_APP_FORMAT ||
        h->header_size != FSX_V3_APP_HEADER_BYTES || h->abi_version != FSX_V3_ABI_VERSION)
        return 0u;
    const volatile uint32_t *source_words = (const volatile uint32_t *)(const void *)h;
    volatile uint32_t *check_words = (volatile uint32_t *)(void *)&check;
    for (uint32_t i = 0u; i < sizeof(check) / sizeof(uint32_t); ++i)
        check_words[i] = source_words[i];
    header_crc = check.header_crc32;
    check.header_crc32 = 0u;
    if (v3_crc32((const uint8_t *)&check, sizeof(check)) != header_crc ||
        (h->flags & ~FSX_V3_APP_FLAGS_SUPPORTED) != 0u ||
        (h->flags & FSX_V3_APP_FLAG_FIXED_LOAD) == 0u ||
        h->load_addr != FSX_V3_APP_LOAD_ADDR ||
        h->min_platform_version > FSX_V3_PLATFORM_VERSION ||
        (h->required_capabilities & ~((uint64_t)FSX_V3_CAPS_SUPPORTED)) != 0u ||
        (uint32_t)h->required_capabilities != required_caps_low ||
        (uint32_t)(h->required_capabilities >> 32) != required_caps_high ||
        h->file_size < FSX_V3_APP_HEADER_BYTES || h->code_size == 0u ||
        h->code_size > FSX_V3_APP_MAX_BYTES ||
        h->bss_size > FSX_V3_APP_MAX_BYTES - h->code_size ||
        h->entry_offset >= h->code_size || h->code_offset < FSX_V3_APP_HEADER_BYTES ||
        h->code_offset > h->file_size || h->code_size > h->file_size - h->code_offset ||
        host->app_footprint != h->code_size + h->bss_size ||
        h->language_bitmap != FSX_V3_LANG_BOTH ||
        (selected_language != FSX_V3_LANG_ZH && selected_language != FSX_V3_LANG_EN) ||
        !v3_text_valid(h->name_zh, sizeof(h->name_zh)) ||
        !v3_text_valid(h->name_en, sizeof(h->name_en)) ||
        !v3_text_valid(h->summary_zh, sizeof(h->summary_zh)) ||
        !v3_text_valid(h->summary_en, sizeof(h->summary_en)) ||
        h->font_flags != 0u)
        return 0u;
    for (uint32_t i = 0u; i < sizeof(h->reserved); ++i) {
        if (h->reserved[i] != 0u)
            return 0u;
    }
    if (h->icon_size == 0u) {
        if (h->icon_offset != 0u)
            return 0u;
    } else if (h->icon_size != 12304u || h->icon_offset < FSX_V3_APP_HEADER_BYTES ||
               h->icon_offset > h->file_size || h->icon_size > h->file_size - h->icon_offset ||
               (h->icon_offset < h->code_offset + h->code_size &&
                h->code_offset < h->icon_offset + h->icon_size)) {
        return 0u;
    }
    if (h->font_size == 0u) {
        if (h->font_offset != 0u || h->font_crc32 != 0u)
            return 0u;
    } else if (h->font_offset < FSX_V3_APP_HEADER_BYTES ||
               h->font_offset > h->file_size || h->font_size > h->file_size - h->font_offset ||
               h->font_size > FSX_FONT_SUPPLEMENT_MAX_BYTES ||
               (h->font_offset < h->code_offset + h->code_size &&
                h->code_offset < h->font_offset + h->font_size) ||
               (h->icon_size != 0u && h->font_offset < h->icon_offset + h->icon_size &&
                h->icon_offset < h->font_offset + h->font_size)) {
        return 0u;
    }
    expected_entry = h->load_addr + h->entry_offset;
    if ((h->flags & FSX_V3_APP_FLAG_THUMB_ENTRY) != 0u)
        expected_entry |= 1u;
    return (app_entry == expected_entry) ? 1u : 0u;
}

static uint32_t v3_rom_tasks_compatible(void)
{
    static const uint8_t create_sig[12] = {0xF0u,0x5Fu,0x2Du,0xE9u,0x00u,0x40u,0xB0u,0xE1u,0xD8u,0x01u,0x9Fu,0xE5u};
    static const uint8_t start_sig[12]  = {0xF0u,0x41u,0x2Du,0xE9u,0x00u,0x60u,0xB0u,0xE1u,0x01u,0x80u,0xA0u,0xE1u};
    static const uint8_t delay_sig[12]  = {0x70u,0x40u,0x2Du,0xE9u,0x00u,0x60u,0xA0u,0xE1u,0x9Cu,0x00u,0x9Fu,0xE5u};
    static const uint8_t pri_sig[12]    = {0xF0u,0x47u,0x2Du,0xE9u,0x00u,0x60u,0xB0u,0xE1u,0xD4u,0x92u,0x9Fu,0xE5u};
    static const uint8_t exit_sig[12]   = {0xB0u,0x00u,0x9Fu,0xE5u,0x10u,0x40u,0x2Du,0xE9u,0x00u,0x00u,0x00u,0xEFu};
    static const uint8_t cre_sem_sig[12]= {0xF0u,0x5Fu,0x2Du,0xE9u,0x00u,0x40u,0xB0u,0xE1u,0xA0u,0x01u,0x9Fu,0xE5u};
    static const uint8_t del_sem_sig[12]= {0xF0u,0x5Fu,0x2Du,0xE9u,0x00u,0x40u,0xA0u,0xE1u,0x70u,0x01u,0x9Fu,0xE5u};
    static const uint8_t wait_sem_sig[12]={0xF0u,0x47u,0x2Du,0xE9u,0x00u,0x50u,0xB0u,0xE1u,0x38u,0x61u,0x9Fu,0xE5u};
    static const uint8_t sig_sem_sig[12] = {0x70u,0x40u,0x2Du,0xE9u,0x00u,0x40u,0xB0u,0xE1u,0x03u,0x00u,0x00u,0x0Au};
    return v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_CREATE), create_sig) &&
           v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_START), start_sig) &&
           v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_DELAY), delay_sig) &&
           v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_CHG_PRI), pri_sig) &&
           v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_EXIT), exit_sig) &&
           v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_CRE_SEM), cre_sem_sig) &&
           v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_DEL_SEM), del_sem_sig) &&
           v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_WAIT_SEM), wait_sem_sig) &&
           v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_SIG_SEM), sig_sem_sig);
}

static uint32_t v3_rom_flg_compatible(void)
{
    static const uint8_t cre_flg_sig[12]  = {0xF0u,0x5Fu,0x2Du,0xE9u,0x00u,0x40u,0xB0u,0xE1u,0x84u,0x01u,0x9Fu,0xE5u};
    static const uint8_t clr_flg_sig[12]  = {0x70u,0x40u,0x2Du,0xE9u,0x01u,0x00u,0x71u,0xE3u,0x01u,0x50u,0xA0u,0xE1u};
    static const uint8_t set_flg_sig[12]  = {0xF8u,0x4Fu,0x2Du,0xE9u,0x01u,0x70u,0xB0u,0xE1u,0x00u,0x40u,0xA0u,0xE1u};
    static const uint8_t twai_flg_sig[12] = {0xF0u,0x5Fu,0x2Du,0xE9u,0x00u,0x70u,0xB0u,0xE1u,0xE0u,0xB1u,0x9Fu,0xE5u};
    return v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_CRE_FLG), cre_flg_sig) &&
           v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_CLR_FLG), clr_flg_sig) &&
           v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_SET_FLG), set_flg_sig) &&
           v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_TWAI_FLG), twai_flg_sig);
}

__attribute__((noinline))
static int32_t resource_lock(void)
{
    int32_t sem = g_resource_sem;
    if (sem <= 0)
        return FSX_V3_OK;
    /* Keep the Thumb->ARM rom_wait_sem BLX out of conditional IT blocks (QEMU/Unicorn safety). */
    __asm__ volatile("" : "+r"(sem));
    return rom_wait_sem((uint32_t)sem, -1);
}

__attribute__((noinline))
static void resource_unlock(void)
{
    int32_t sem = g_resource_sem;
    if (sem <= 0)
        return;
    /* Keep the Thumb->ARM rom_sig_sem BLX out of conditional IT blocks (QEMU/Unicorn safety). */
    __asm__ volatile("" : "+r"(sem));
    (void)rom_sig_sem((uint32_t)sem);
}

int32_t fsx_v3_font_lock(void)
{
    return resource_lock();
}

void fsx_v3_font_unlock(void)
{
    resource_unlock();
}

uint32_t fsx_v3_font_can_reopen_locked(void)
{
    uint32_t open_files = 0u;
    for (uint32_t i = 0u; i < V3_MAX_FILES; ++i) {
        if (g_files[i].fp != 0u)
            ++open_files;
    }
    return (open_files < 2u) ? 1u : 0u;
}

static uint32_t next_generation(uint32_t generation)
{
    generation = (generation + 1u) & 0x00FFFFFFu;
    return (generation == 0u) ? 1u : generation;
}

static int32_t file_find(fsx_v3_file_t handle)
{
    uint32_t index = (handle & 0xFFu);
    uint32_t generation = handle >> 8;
    if (index == 0u || index > V3_MAX_FILES || generation == 0u)
        return -1;
    --index;
    if (g_files[index].fp == 0u || g_files[index].generation != generation)
        return -1;
    return (int32_t)index;
}

static char v3_ascii_tolower(char c)
{
    return (c >= 'A' && c <= 'Z') ? (char)(c + ('a' - 'A')) : c;
}

static uint32_t v3_cstr_eq_ci(const char *a, const char *b)
{
    if (!a || !b)
        return 0u;
    while (*a != '\0' && *b != '\0') {
        if (v3_ascii_tolower(*a++) != v3_ascii_tolower(*b++))
            return 0u;
    }
    return (*a == '\0' && *b == '\0') ? 1u : 0u;
}

static uint32_t v3_is_write_mode(const char *mode)
{
    for (const char *p = mode; *p != '\0'; ++p) {
        if (*p == 'w' || *p == 'W' || *p == 'a' || *p == 'A' || *p == '+')
            return 1u;
    }
    return 0u;
}

static uint32_t v3_normalize_path_pair(const char *path, char norm_out[256], char win_out[256])
{
    uint16_t starts[32];
    uint8_t lengths[32];
    uint32_t depth = 0u;
    uint32_t absolute = 0u;
    const char *p = path;
    char segments[256];
    char win_segments[256];
    uint32_t used = 0u;
    if (!path || (!norm_out && !win_out) || path[0] == '\0')
        return 0u;
    if ((((p[0] >= 'A' && p[0] <= 'Z') || (p[0] >= 'a' && p[0] <= 'z')) && p[1] == ':')) {
        if (v3_ascii_tolower(p[0]) != 'i' || (p[2] != '/' && p[2] != '\\'))
            return 0u;
        p += 2;
    }
    if (*p == '/' || *p == '\\') {
        absolute = 1u;
        while (*p == '/' || *p == '\\')
            ++p;
    } else {
        static const char base0[] = "ftx-1";
        static const char base0_win[] = "FTX-1";
        static const char base1[] = "app";
        static const char base1_win[] = "APP";
        starts[depth] = (uint16_t)used; lengths[depth++] = 5u;
        for (uint32_t i = 0u; i < 5u; ++i) {
            segments[used] = base0[i];
            win_segments[used++] = base0_win[i];
        }
        starts[depth] = (uint16_t)used; lengths[depth++] = 3u;
        for (uint32_t i = 0u; i < 3u; ++i) {
            segments[used] = base1[i];
            win_segments[used++] = base1_win[i];
        }
    }
    while (*p != '\0') {
        const char *begin;
        uint32_t n;
        while (*p == '/' || *p == '\\')
            ++p;
        if (*p == '\0')
            break;
        begin = p;
        while (*p != '\0' && *p != '/' && *p != '\\') {
            if ((uint8_t)*p < 0x20u || *p == ':')
                return 0u;
            ++p;
        }
        n = (uint32_t)(p - begin);
        if (n == 0u)
            continue;
        if (n == 1u && begin[0] == '.')
            continue;
        if (n == 2u && begin[0] == '.' && begin[1] == '.') {
            if (depth <= 2u)
                return 0u;
            used = starts[--depth];
            continue;
        }
        if (n > 63u || depth >= 32u || used + n > sizeof(segments))
            return 0u;
        starts[depth] = (uint16_t)used;
        lengths[depth] = (uint8_t)n;
        ++depth;
        for (uint32_t i = 0u; i < n; ++i) {
            segments[used] = v3_ascii_tolower(begin[i]);
            win_segments[used] = begin[i];
            ++used;
        }
    }
    if (absolute && (depth < 1u || lengths[0] != 5u))
        return 0u;
    if (absolute && !(segments[starts[0]] == 'f' && segments[starts[0] + 1u] == 't' &&
                      segments[starts[0] + 2u] == 'x' && segments[starts[0] + 3u] == '-' &&
                      segments[starts[0] + 4u] == '1'))
        return 0u;
    uint32_t o = 0u;
    uint32_t wo = 0u;
    if (win_out) {
        win_out[wo++] = 'I';
        win_out[wo++] = ':';
        win_out[wo++] = '\\';
    }
    for (uint32_t seg = 0u; seg < depth; ++seg) {
        if (seg != 0u) {
            if (norm_out) {
                if (o + 1u >= 256u)
                    return 0u;
                norm_out[o++] = '/';
            }
            if (win_out) {
                if (wo + 1u >= 256u)
                    return 0u;
                win_out[wo++] = '\\';
            }
        }
        if (norm_out) {
            if (o + lengths[seg] >= 256u)
                return 0u;
            for (uint32_t i = 0u; i < lengths[seg]; ++i)
                norm_out[o++] = segments[starts[seg] + i];
        }
        if (win_out) {
            if (wo + lengths[seg] >= 256u)
                return 0u;
            for (uint32_t i = 0u; i < lengths[seg]; ++i)
                win_out[wo++] = win_segments[starts[seg] + i];
        }
    }
    if (norm_out)
        norm_out[o] = '\0';
    if (win_out)
        win_out[wo] = '\0';
    return 1u;
}

static uint32_t v3_is_open_file_locked(const char *norm)
{
    for (uint32_t i = 0u; i < V3_MAX_FILES; ++i) {
        if (g_files[i].fp != 0u && v3_cstr_eq_ci(g_file_meta[i].norm_path, norm))
            return 1u;
    }
    return 0u;
}

static fsx_v3_file_t api_fs_open(const char *path, const char *mode)
{
    if (!path || !mode || !g_legacy || !g_legacy->sd_fopen) {
        g_fs_last_error = FSX_V3_E_INVALID;
        return 0u;
    }
    if (resource_lock() != 0) {
        g_fs_last_error = FSX_V3_E_BUSY;
        return 0u;
    }
    char norm_path[256];
    char win_path[256];
    if (!v3_normalize_path_pair(path, norm_path, win_path)) {
        g_fs_last_error = FSX_V3_E_INVALID;
        resource_unlock();
        return 0u;
    }
    if (g_legacy->sd_is_mounted && g_legacy->sd_is_mounted() == 0u) {
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return 0u;
    }
    uint32_t open_files = 0u;
    uint32_t index = V3_MAX_FILES;
    for (uint32_t i = 0u; i < V3_MAX_FILES; ++i) {
        if (g_files[i].fp == 0u) {
            if (index == V3_MAX_FILES)
                index = i;
        } else {
            ++open_files;
        }
    }
    /* Stock MiSPO NORTi FAT allows at most 2 concurrent open files.
       When an app requests a 2nd concurrent file while FONT.FXF is open,
       temporarily yield FONT.FXF (keeping its RAM index & LRU glyph cache intact). */
    if (index >= V3_MAX_FILES || open_files >= 2u) {
        g_fs_last_error = FSX_V3_E_TOO_MANY_OPEN;
        resource_unlock();
        return 0u;
    }
    if (open_files == 1u && fsx_v3_font_file_is_open_locked() != 0u) {
        if (fsx_v3_font_suspend_file_locked() == 0u) {
            g_fs_last_error = FSX_V3_E_TOO_MANY_OPEN;
            resource_unlock();
            return 0u;
        }
    }
    void *fp = g_legacy->sd_fopen(win_path, mode);
    fsx_v3_file_t handle = 0u;
    if (fp) {
        g_files[index].generation = next_generation(g_files[index].generation);
        g_files[index].fp = (uint32_t)(uintptr_t)fp;
        g_file_meta[index].is_write = (uint8_t)v3_is_write_mode(mode);
        for (uint32_t i = 0u; i < sizeof(g_file_meta[index].norm_path); ++i) {
            g_file_meta[index].norm_path[i] = norm_path[i];
            if (norm_path[i] == '\0')
                break;
        }
        handle = (g_files[index].generation << 8) | (index + 1u);
        g_fs_last_error = FSX_V3_OK;
    } else {
        g_fs_last_error = FSX_V3_E_IO;
    }
    resource_unlock();
    return handle;
}

static int32_t api_fs_read(fsx_v3_file_t handle, void *buffer, uint32_t bytes, uint32_t *read_bytes)
{
    if (!buffer || !read_bytes || bytes == 0u || !g_legacy || !g_legacy->sd_fread || resource_lock() != 0)
        return FSX_V3_E_INVALID;
    int32_t slot = file_find(handle);
    if (slot < 0) {
        resource_unlock();
        return FSX_V3_E_STALE;
    }
    if (g_legacy->sd_is_mounted && g_legacy->sd_is_mounted() == 0u) {
        *read_bytes = 0u;
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    uint32_t got = g_legacy->sd_fread(buffer, 1u, bytes, (void *)(uintptr_t)g_files[(uint32_t)slot].fp);
    if (got == (uint32_t)-1 || (g_legacy->sd_is_mounted && g_legacy->sd_is_mounted() == 0u)) {
        *read_bytes = 0u;
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    *read_bytes = got;
    g_fs_last_error = FSX_V3_OK;
    resource_unlock();
    return FSX_V3_OK;
}

static int32_t api_fs_write(fsx_v3_file_t handle, const void *buffer, uint32_t bytes, uint32_t *written_bytes)
{
    if (!buffer || !written_bytes || bytes == 0u || !g_legacy || !g_legacy->sd_fwrite || resource_lock() != 0)
        return FSX_V3_E_INVALID;
    int32_t slot = file_find(handle);
    if (slot < 0) {
        resource_unlock();
        return FSX_V3_E_STALE;
    }
    if (g_legacy->sd_is_mounted && g_legacy->sd_is_mounted() == 0u) {
        *written_bytes = 0u;
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    uint32_t wrote = g_legacy->sd_fwrite(buffer, 1u, bytes,
                                         (void *)(uintptr_t)g_files[(uint32_t)slot].fp);
    if (wrote == (uint32_t)-1 || (g_legacy->sd_is_mounted && g_legacy->sd_is_mounted() == 0u)) {
        *written_bytes = 0u;
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    *written_bytes = wrote;
    g_fs_last_error = FSX_V3_OK;
    resource_unlock();
    return FSX_V3_OK;
}

static int32_t api_fs_seek(fsx_v3_file_t handle, int32_t offset, int32_t origin)
{
    if (!g_legacy || !g_legacy->sd_fseek || resource_lock() != 0)
        return FSX_V3_E_INVALID;
    int32_t slot = file_find(handle);
    if (slot < 0) {
        resource_unlock();
        return FSX_V3_E_STALE;
    }
    int32_t rc = g_legacy->sd_fseek((void *)(uintptr_t)g_files[(uint32_t)slot].fp, offset, origin);
    resource_unlock();
    return (rc == 0) ? FSX_V3_OK : FSX_V3_E_IO;
}

static int32_t api_fs_close(fsx_v3_file_t handle)
{
    if (!g_legacy || !g_legacy->sd_fclose || resource_lock() != 0)
        return FSX_V3_E_INVALID;
    int32_t slot = file_find(handle);
    if (slot < 0) {
        resource_unlock();
        return FSX_V3_E_STALE;
    }
    int32_t rc = g_legacy->sd_fclose((void *)(uintptr_t)g_files[(uint32_t)slot].fp);
    if (rc == 0) {
        g_files[(uint32_t)slot].fp = 0u;
        g_file_meta[(uint32_t)slot].is_write = 0u;
        g_file_meta[(uint32_t)slot].norm_path[0] = '\0';
    }
    resource_unlock();
    return (rc == 0) ? FSX_V3_OK : FSX_V3_E_IO;
}

static int32_t dir_find(fsx_v3_dir_t handle)
{
    uint32_t index = (handle & 0xFFu);
    uint32_t generation = handle >> 8;
    if (index == 0u || index > V3_MAX_DIRS || generation == 0u)
        return -1;
    --index;
    if (g_dirs[index].dp == 0u || g_dirs[index].generation != generation)
        return -1;
    return (int32_t)index;
}

static fsx_v3_dir_t api_fs_opendir(const char *path)
{
    char win_path[256];
    if (!path || !g_legacy || !g_legacy->sd_opendir || resource_lock() != 0)
        return 0u;
    if (!v3_normalize_path_pair(path, 0, win_path)) {
        g_fs_last_error = FSX_V3_E_INVALID;
        resource_unlock();
        return 0u;
    }
    uint32_t index = V3_MAX_DIRS;
    for (uint32_t i = 0u; i < V3_MAX_DIRS; ++i) {
        if (g_dirs[i].dp == 0u) {
            index = i;
            break;
        }
    }
    void *dp = (index < V3_MAX_DIRS) ? g_legacy->sd_opendir(win_path) : 0;
    fsx_v3_dir_t handle = 0u;
    if (dp) {
        g_dirs[index].generation = next_generation(g_dirs[index].generation);
        g_dirs[index].dp = (uint32_t)(uintptr_t)dp;
        handle = (g_dirs[index].generation << 8) | (index + 1u);
    }
    resource_unlock();
    return handle;
}

static int32_t api_fs_readdir(fsx_v3_dir_t dir, char *out_name,
                              uint32_t capacity, uint8_t *out_attr)
{
    if (!out_name || capacity == 0u || !g_legacy || !g_legacy->sd_readdir || resource_lock() != 0)
        return FSX_V3_E_INVALID;
    int32_t slot = dir_find(dir);
    if (slot < 0) {
        resource_unlock();
        return FSX_V3_E_STALE;
    }
    void *ent = g_legacy->sd_readdir((void *)(uintptr_t)g_dirs[(uint32_t)slot].dp);
    if (ent == (void *)(uintptr_t)-1) {
        resource_unlock();
        return FSX_V3_E_IO;
    }
    if (!ent) {
        resource_unlock();
        return 0;
    }
    uint32_t raw_ptr = *(const uint32_t *)ent;
    uint8_t attr = (raw_ptr != 0u) ? *(const uint8_t *)(uintptr_t)(raw_ptr + 0x0Bu) : 0u;
    if (out_attr)
        *out_attr = attr;
    const char *fname = (const char *)((const uint8_t *)ent + 0x0Au);
    uint32_t i = 0u;
    while (i + 1u < capacity && fname[i] != '\0') {
        out_name[i] = fname[i];
        ++i;
    }
    out_name[i] = '\0';
    int32_t rc = (fname[i] == '\0') ? 1 : FSX_V3_E_RANGE;
    resource_unlock();
    return rc;
}

static int32_t api_fs_closedir(fsx_v3_dir_t dir)
{
    if (!g_legacy || !g_legacy->sd_closedir || resource_lock() != 0)
        return FSX_V3_E_INVALID;
    int32_t slot = dir_find(dir);
    if (slot < 0) {
        resource_unlock();
        return FSX_V3_E_STALE;
    }
    int32_t rc = g_legacy->sd_closedir((void *)(uintptr_t)g_dirs[(uint32_t)slot].dp);
    if (rc == 0)
        g_dirs[(uint32_t)slot].dp = 0u;
    resource_unlock();
    return (rc == 0) ? FSX_V3_OK : FSX_V3_E_IO;
}

static int32_t api_fs_mkdir(const char *path)
{
    if (!v3_cstr_valid_nonempty(path, 256u)) {
        g_fs_last_error = FSX_V3_E_INVALID;
        return FSX_V3_E_INVALID;
    }
    if (!g_host ||
        g_host->struct_size < offsetof(fsx_v3_host_t, sd_mkdir) + sizeof(g_host->sd_mkdir) ||
        !g_host->sd_mkdir) {
        g_fs_last_error = FSX_V3_E_UNSUPPORTED;
        return FSX_V3_E_UNSUPPORTED;
    }
    if (resource_lock() != 0) {
        g_fs_last_error = FSX_V3_E_BUSY;
        return FSX_V3_E_BUSY;
    }
    char win_path[256];
    if (!v3_normalize_path_pair(path, 0, win_path)) {
        g_fs_last_error = FSX_V3_E_INVALID;
        resource_unlock();
        return FSX_V3_E_INVALID;
    }
    if (g_legacy && g_legacy->sd_is_mounted && g_legacy->sd_is_mounted() == 0u) {
                g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    if (g_legacy && g_legacy->sd_opendir && g_legacy->sd_closedir) {
        void *dp = g_legacy->sd_opendir(win_path);
        if (dp) {
            (void)g_legacy->sd_closedir(dp);
            g_fs_last_error = FSX_V3_OK;
            resource_unlock();
            return FSX_V3_OK;
        }
    }
        int32_t rc = g_host->sd_mkdir(win_path);
    g_fs_last_error = (rc == 0) ? FSX_V3_OK : FSX_V3_E_IO;
    resource_unlock();
    return g_fs_last_error;
}

static int32_t api_fs_remove(const char *path)
{
    if (!v3_cstr_valid_nonempty(path, 256u)) {
        g_fs_last_error = FSX_V3_E_INVALID;
        return FSX_V3_E_INVALID;
    }
    if (!g_host ||
        g_host->struct_size < offsetof(fsx_v3_host_t, sd_remove) + sizeof(g_host->sd_remove) ||
        !g_host->sd_remove) {
        g_fs_last_error = FSX_V3_E_UNSUPPORTED;
        return FSX_V3_E_UNSUPPORTED;
    }
    if (resource_lock() != 0) {
        g_fs_last_error = FSX_V3_E_BUSY;
        return FSX_V3_E_BUSY;
    }
    char norm_path[256];
    char win_path[256];
    if (!v3_normalize_path_pair(path, norm_path, win_path)) {
        g_fs_last_error = FSX_V3_E_INVALID;
        resource_unlock();
        return FSX_V3_E_INVALID;
    }
    if (g_legacy && g_legacy->sd_is_mounted && g_legacy->sd_is_mounted() == 0u) {
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    if (v3_is_open_file_locked(norm_path)) {
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    void *dp = (g_legacy && g_legacy->sd_opendir) ? g_legacy->sd_opendir(win_path) : 0;
    if (dp) {
        uint32_t has_child = 0u;
        if (!g_legacy->sd_readdir || !g_legacy->sd_closedir) {
            if (g_legacy->sd_closedir)
                (void)g_legacy->sd_closedir(dp);
            g_fs_last_error = FSX_V3_E_UNSUPPORTED;
            resource_unlock();
            return FSX_V3_E_UNSUPPORTED;
        }
        for (;;) {
            void *ent = g_legacy->sd_readdir(dp);
            if (ent == (void *)(uintptr_t)-1) {
                has_child = 1u;
                break;
            }
            if (!ent)
                break;
            const char *fname = (const char *)((const uint8_t *)ent + 0x0Au);
            if ((fname[0] == '.' && fname[1] == '\0') ||
                (fname[0] == '.' && fname[1] == '.' && fname[2] == '\0'))
                continue;
            has_child = 1u;
            break;
        }
        int32_t close_rc = g_legacy->sd_closedir(dp);
        if (close_rc != 0 || has_child != 0u) {
            g_fs_last_error = FSX_V3_E_IO;
            resource_unlock();
            return FSX_V3_E_IO;
        }
        if (g_host->struct_size < offsetof(fsx_v3_host_t, sd_rmdir) + sizeof(g_host->sd_rmdir) ||
            !g_host->sd_rmdir) {
            g_fs_last_error = FSX_V3_E_UNSUPPORTED;
            resource_unlock();
            return FSX_V3_E_UNSUPPORTED;
        }
        int32_t rmdir_rc = g_host->sd_rmdir(win_path);
        g_fs_last_error = (rmdir_rc == 0) ? FSX_V3_OK : FSX_V3_E_IO;
        resource_unlock();
        return g_fs_last_error;
    }
    int32_t rc = g_host->sd_remove(win_path);
    g_fs_last_error = (rc == 0) ? FSX_V3_OK : FSX_V3_E_IO;
    resource_unlock();
    return g_fs_last_error;
}

static int32_t api_fs_rename(const char *old_path, const char *new_path)
{
    if (!v3_cstr_valid_nonempty(old_path, 256u) || !v3_cstr_valid_nonempty(new_path, 256u)) {
        g_fs_last_error = FSX_V3_E_INVALID;
        return FSX_V3_E_INVALID;
    }
    if (!g_host ||
        g_host->struct_size < offsetof(fsx_v3_host_t, sd_rename) + sizeof(g_host->sd_rename) ||
        !g_host->sd_rename) {
        g_fs_last_error = FSX_V3_E_UNSUPPORTED;
        return FSX_V3_E_UNSUPPORTED;
    }
    if (resource_lock() != 0) {
        g_fs_last_error = FSX_V3_E_BUSY;
        return FSX_V3_E_BUSY;
    }
    char old_norm[256];
    char old_win[256];
    char new_norm[256];
    char new_win[256];
    if (!v3_normalize_path_pair(old_path, old_norm, old_win) ||
        !v3_normalize_path_pair(new_path, new_norm, new_win)) {
        g_fs_last_error = FSX_V3_E_INVALID;
        resource_unlock();
        return FSX_V3_E_INVALID;
    }
    if (g_legacy && g_legacy->sd_is_mounted && g_legacy->sd_is_mounted() == 0u) {
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    if (v3_is_open_file_locked(old_norm) || v3_is_open_file_locked(new_norm)) {
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    const char *old_sep = 0;
    const char *new_sep = 0;
    for (const char *p = old_norm; *p != '\0'; ++p)
        if (*p == '/') old_sep = p;
    for (const char *p = new_norm; *p != '\0'; ++p)
        if (*p == '/') new_sep = p;
    const char *old_win_sep = 0;
    const char *new_win_sep = 0;
    for (const char *p = old_win; *p != '\0'; ++p)
        if (*p == '\\') old_win_sep = p;
    for (const char *p = new_win; *p != '\0'; ++p)
        if (*p == '\\') new_win_sep = p;
    uint32_t same_parent = (old_sep && new_sep && old_win_sep && new_win_sep &&
                            (old_sep - old_norm) == (new_sep - new_norm)) ? 1u : 0u;
    if (same_parent != 0u) {
        for (uint32_t i = 0u; i < (uint32_t)(old_sep - old_norm); ++i) {
            if (old_norm[i] != new_norm[i]) {
                same_parent = 0u;
                break;
            }
        }
    }
    int32_t rc;
    if (same_parent != 0u) {
        rc = g_host->sd_rename(old_win, new_win_sep + 1);
    } else if (g_host->struct_size >= offsetof(fsx_v3_host_t, sd_move) + sizeof(g_host->sd_move) &&
               g_host->sd_move) {
        rc = g_host->sd_move(old_win, new_win);
    } else {
        g_fs_last_error = FSX_V3_E_UNSUPPORTED;
        resource_unlock();
        return FSX_V3_E_UNSUPPORTED;
    }
    g_fs_last_error = (rc == 0) ? FSX_V3_OK : FSX_V3_E_IO;
    resource_unlock();
    return g_fs_last_error;
}

static int32_t api_fs_stat(const char *path, fsx_v3_file_stat_t *out)
{
    char norm_path[256];
    char win_path[256];
    if (!v3_cstr_valid_nonempty(path, 256u) ||
        !v3_normalize_path_pair(path, norm_path, win_path) ||
        !v3_ptr_valid(out, (uint32_t)sizeof(*out)) ||
        !g_legacy || !g_legacy->sd_opendir || !g_legacy->sd_readdir || !g_legacy->sd_closedir) {
        g_fs_last_error = FSX_V3_E_INVALID;
        return FSX_V3_E_INVALID;
    }
    if (resource_lock() != 0) {
        g_fs_last_error = FSX_V3_E_BUSY;
        return FSX_V3_E_BUSY;
    }
    if (g_legacy->sd_is_mounted && g_legacy->sd_is_mounted() == 0u) {
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    v3_mem_zero(out, (uint32_t)sizeof(*out));

    uint32_t len = 0u;
    while (win_path[len] != '\0')
        ++len;

    int32_t last_sep = -1;
    for (uint32_t i = 0u; i < len; ++i) {
        if (win_path[i] == '\\')
            last_sep = (int32_t)i;
    }
    if (last_sep < 2) {
        g_fs_last_error = FSX_V3_E_INVALID;
        resource_unlock();
        return FSX_V3_E_INVALID;
    }
    char dir_buf[256];
    const char *leaf = win_path + (uint32_t)last_sep + 1u;
    uint32_t dir_len = (uint32_t)last_sep;
    if (dir_len == 2u && win_path[1] == ':') {
        dir_buf[0] = win_path[0];
        dir_buf[1] = ':';
        dir_buf[2] = '\\';
        dir_buf[3] = '\0';
    } else {
        for (uint32_t i = 0u; i < dir_len; ++i)
            dir_buf[i] = win_path[i];
        dir_buf[dir_len] = '\0';
    }

    uint32_t found = 0u;
    void *dp = g_legacy->sd_opendir(dir_buf);
    if (dp) {
        for (;;) {
            void *ent = g_legacy->sd_readdir(dp);
            if (!ent || ent == (void *)(uintptr_t)-1)
                break;
            uint32_t raw_ptr = *(const uint32_t *)ent;
            if (raw_ptr == 0u)
                continue;
            const uint8_t *raw = (const uint8_t *)(uintptr_t)raw_ptr;
            uint8_t attr = raw[0x0Bu];
            if ((attr & 0x08u) != 0u)
                continue;
            const char *ename = (const char *)((const uint8_t *)ent + 0x0Au);
            if (v3_cstr_eq_ci(ename, leaf)) {
                out->size = (uint32_t)raw[0x1Cu] |
                            ((uint32_t)raw[0x1Du] << 8) |
                            ((uint32_t)raw[0x1Eu] << 16) |
                            ((uint32_t)raw[0x1Fu] << 24);
                out->is_dir = (attr & 0x10u) ? 1u : 0u;
                out->attr = attr;
                found = 1u;
                break;
            }
        }
        (void)g_legacy->sd_closedir(dp);
    }
    if (found == 0u && v3_cstr_eq_ci(norm_path, "ftx-1")) {
        void *root_dp = g_legacy->sd_opendir(win_path);
        if (root_dp) {
            (void)g_legacy->sd_closedir(root_dp);
            out->is_dir = 1u;
            out->attr = 0x10u;
            found = 1u;
        }
    }
    if (found != 0u && out->is_dir == 0u) {
        for (uint32_t i = 0u; i < V3_MAX_FILES; ++i) {
            if (g_files[i].fp != 0u && v3_cstr_eq_ci(g_file_meta[i].norm_path, norm_path)) {
                /* Stock FAT_FWRITE updates fp+0x2C in RAM without flushing DIR_FileSize until fclose. */
                out->size = *(const volatile uint32_t *)((const uint8_t *)(uintptr_t)g_files[i].fp + 0x2Cu);
                break;
            }
        }
    }
    g_fs_last_error = found ? FSX_V3_OK : FSX_V3_E_IO;
    resource_unlock();
    return g_fs_last_error;
}

static int32_t api_fs_tell(fsx_v3_file_t handle)
{
    if (!g_host ||
        g_host->struct_size < offsetof(fsx_v3_host_t, sd_ftell) + sizeof(g_host->sd_ftell) ||
        !g_host->sd_ftell) {
        g_fs_last_error = FSX_V3_E_UNSUPPORTED;
        return FSX_V3_E_UNSUPPORTED;
    }
    if (resource_lock() != 0) {
        g_fs_last_error = FSX_V3_E_BUSY;
        return FSX_V3_E_BUSY;
    }
    int32_t slot = file_find(handle);
    if (slot < 0) {
        resource_unlock();
        return FSX_V3_E_STALE;
    }
    if (g_legacy && g_legacy->sd_is_mounted && g_legacy->sd_is_mounted() == 0u) {
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    int32_t pos = g_host->sd_ftell((void *)(uintptr_t)g_files[(uint32_t)slot].fp);
    if (pos < 0) {
        g_fs_last_error = FSX_V3_E_IO;
        resource_unlock();
        return FSX_V3_E_IO;
    }
    g_fs_last_error = FSX_V3_OK;
    resource_unlock();
    return pos;
}

static uint32_t append_region(fsx_v3_mem_region_t *out, uint32_t max_regions,
                              uint32_t count, uint32_t base, uint32_t size,
                              uint32_t flags, uint32_t cache_attribute)
{
    if (size == 0u || count >= max_regions)
        return count;
    out[count].base = base;
    out[count].size = size;
    out[count].flags = flags;
    out[count].cache_attribute = cache_attribute;
    return count + 1u;
}

static uint32_t list_regions_unlocked(fsx_v3_mem_region_t *out, uint32_t max_regions)
{
    if (!out || max_regions == 0u || !g_legacy || !g_legacy->mem_regions)
        return 0u;
    fsx_mem_region_t legacy_regions[FSX_MEM_REGION_MAX];
    uint32_t count = g_legacy->mem_regions(legacy_regions, FSX_MEM_REGION_MAX);
    if (count > FSX_MEM_REGION_MAX)
        count = FSX_MEM_REGION_MAX;
    uint32_t result = 0u;
    const uint32_t module_start = FSX_V3_MODULE_LOAD_ADDR;
    const uint32_t module_end = module_start + FSX_V3_MODULE_SLOT_BYTES;
    for (uint32_t i = 0u; i < count && result < max_regions; ++i) {
        uint32_t base = legacy_regions[i].base;
        uint32_t size = legacy_regions[i].size;
        uint32_t end = base + size;
        if (size == 0u || end < base)
            continue;
        uint32_t flags = legacy_regions[i].flags;
        uint32_t cache = (flags & FSX_V3_MEM_CACHEABLE) ? FSX_V3_CACHE_WRITEBACK :
                         ((flags & FSX_V3_MEM_FRAMEBUFFER) ? FSX_V3_CACHE_DEVICE :
                          FSX_V3_CACHE_UNKNOWN);
        if (base < module_end && end > module_start) {
            if (base < module_start)
                result = append_region(out, max_regions, result, base, module_start - base,
                                       flags, cache);
            if (end > module_end)
                result = append_region(out, max_regions, result, module_end, end - module_end,
                                       flags, cache);
        } else {
            result = append_region(out, max_regions, result, base, size, flags, cache);
        }
    }
    return result;
}

static uint32_t api_mem_regions(fsx_v3_mem_region_t *out, uint32_t max_regions)
{
    if (!out || max_regions == 0u || resource_lock() != 0)
        return 0u;
    uint32_t result = list_regions_unlocked(out, max_regions);
    resource_unlock();
    return result;
}

static uint32_t lease_handle(uint32_t generation, uint32_t index)
{
    return (generation << 8) | (index + 1u);
}

static int32_t lease_find(uint32_t token)
{
    uint32_t index = token & 0xFFu;
    uint32_t generation = token >> 8;
    if (index == 0u || index > V3_MAX_LEASES || generation == 0u)
        return -1;
    --index;
    if (g_leases[index].active == 0u || g_leases[index].generation != generation)
        return -1;
    return (int32_t)index;
}

static int32_t api_mem_lease(uint32_t region_index, uint32_t bytes, uint32_t alignment,
                             fsx_v3_mem_lease_t *out)
{
    if (!out || bytes == 0u || !g_legacy || resource_lock() != 0)
        return FSX_V3_E_INVALID;
    if (alignment < 4u)
        alignment = 4u;
    if ((alignment & (alignment - 1u)) != 0u || alignment > 4096u) {
        resource_unlock();
        return FSX_V3_E_INVALID;
    }
    fsx_v3_mem_region_t regions[FSX_MEM_REGION_MAX];
    uint32_t count = list_regions_unlocked(regions, FSX_MEM_REGION_MAX);
    if (region_index >= count) {
        resource_unlock();
        return FSX_V3_E_RANGE;
    }
    const fsx_v3_mem_region_t *r = &regions[region_index];
    if ((r->flags & (FSX_V3_MEM_READ | FSX_V3_MEM_WRITE)) !=
            (FSX_V3_MEM_READ | FSX_V3_MEM_WRITE) ||
        (r->flags & FSX_V3_MEM_CODE) != 0u ||
        ((r->flags & FSX_V3_MEM_FRAMEBUFFER) != 0u &&
         (!g_legacy->get_back_fb || r->base == g_legacy->get_back_fb()))) {
        resource_unlock();
        return FSX_V3_E_UNSUPPORTED;
    }
    uint32_t base = (r->base + alignment - 1u) & ~(alignment - 1u);
    uint32_t end = r->base + r->size;
    if (end < r->base || base > end || bytes > end - base) {
        resource_unlock();
        return FSX_V3_E_RANGE;
    }
    for (uint32_t pass = 0u; pass < V3_MAX_LEASES + 1u; ++pass) {
        uint32_t overlap = 0u;
        for (uint32_t i = 0u; i < V3_MAX_LEASES; ++i) {
            if (g_leases[i].active == 0u)
                continue;
            uint32_t lo = g_leases[i].base;
            uint32_t hi = lo + g_leases[i].size;
            if (base < hi && (base + bytes) > lo) {
                overlap = hi;
                break;
            }
        }
        if (overlap == 0u)
            break;
        base = (overlap + alignment - 1u) & ~(alignment - 1u);
    }
    if (base > end || bytes > end - base) {
        resource_unlock();
        return FSX_V3_E_FULL;
    }
    uint32_t slot = V3_MAX_LEASES;
    for (uint32_t i = 0u; i < V3_MAX_LEASES; ++i) {
        if (g_leases[i].active == 0u) {
            slot = i;
            break;
        }
    }
    if (slot >= V3_MAX_LEASES) {
        resource_unlock();
        return FSX_V3_E_FULL;
    }
    g_leases[slot].generation = next_generation(g_leases[slot].generation);
    g_leases[slot].base = base;
    g_leases[slot].size = bytes;
    g_leases[slot].flags = r->flags;
    g_leases[slot].cache_attribute = r->cache_attribute;
    g_leases[slot].active = 1u;
    out->token = lease_handle(g_leases[slot].generation, slot);
    out->base = (void *)(uintptr_t)base;
    out->size = bytes;
    out->flags = r->flags;
    out->cache_attribute = r->cache_attribute;
    resource_unlock();
    return FSX_V3_OK;
}

static int32_t api_mem_release(uint32_t token)
{
    if (resource_lock() != 0)
        return FSX_V3_E_UNSUPPORTED;
    int32_t slot = lease_find(token);
    if (slot < 0) {
        resource_unlock();
        return FSX_V3_E_STALE;
    }
    uint32_t lease_lo = g_leases[(uint32_t)slot].base;
    uint32_t lease_hi = lease_lo + g_leases[(uint32_t)slot].size;
    for (uint32_t i = 0u; i < V3_MAX_TASKS; ++i) {
        if (g_tasks[i].active == 0u)
            continue;
        uint32_t stack_lo = g_tasks[i].stack_base;
        uint32_t stack_hi = stack_lo + g_tasks[i].stack_size;
        if (stack_lo < lease_hi && lease_lo < stack_hi) {
            resource_unlock();
            return FSX_V3_E_BUSY;
        }
    }
    g_leases[(uint32_t)slot].active = 0u;
    resource_unlock();
    return FSX_V3_OK;
}

static int32_t task_find(fsx_v3_task_t handle)
{
    uint32_t index = handle & 0xFFu;
    uint32_t generation = handle >> 8;
    if (index == 0u || index > V3_MAX_TASKS || generation == 0u)
        return -1;
    --index;
    if (g_tasks[index].active == 0u || g_tasks[index].generation != generation)
        return -1;
    return (int32_t)index;
}

static int32_t api_task_create(fsx_v3_task_fn entry, void *arg, void *stack,
                               uint32_t stack_bytes, uint32_t priority,
                               const char *name, fsx_v3_task_t *out_task)
{
    if (!entry || !stack || !out_task || !g_rom_tasks_ok)
        return FSX_V3_E_UNSUPPORTED;
    uint32_t stack_base = (uint32_t)(uintptr_t)stack;
    uint32_t stack_end = stack_base + stack_bytes;
    if (resource_lock() != 0)
        return FSX_V3_E_UNSUPPORTED;
    if (stack_bytes < V3_TASK_STACK_MIN || (stack_bytes & 7u) != 0u ||
        stack_end < stack_base || priority < 4u || priority > 8u) {
        resource_unlock();
        return FSX_V3_E_RANGE;
    }
    for (uint32_t i = 0u; i < V3_MAX_TASKS; ++i) {
        if (g_tasks[i].active != 0u) {
            uint32_t other_lo = g_tasks[i].stack_base;
            uint32_t other_hi = other_lo + g_tasks[i].stack_size;
            if (stack_base < other_hi && other_lo < stack_end) {
                resource_unlock();
                return FSX_V3_E_BUSY;
            }
        }
    }
    uint32_t index = V3_MAX_TASKS;
    for (uint32_t i = 0u; i < V3_MAX_TASKS; ++i) {
        if (g_tasks[i].active == 0u && g_tasks[i].running == 0u) {
            index = i;
            break;
        }
    }
    if (index >= V3_MAX_TASKS) {
        resource_unlock();
        return FSX_V3_E_FULL;
    }
    v3_task_slot_t *slot = &g_tasks[index];
    if (slot->tid <= 0) {
        v3_task_params_t params;
        params.attr = 0u;
        params.exinf = 0u;
        params.entry = fsx_v3_task_entry;
        params.priority = 8u;
        params.stack_bytes = V3_TASK_BOOT_STACK;
        params.stack = slot->boot_stack;
        params.name = "fsx-v3";
        slot->tid = rom_create_task(0u, &params);
        if (slot->tid <= 0) {
            resource_unlock();
            return FSX_V3_E_UNSUPPORTED;
        }
        if (g_host->kernel_task_ids)
            g_host->kernel_task_ids[index] = slot->tid;
    }
    slot->generation = next_generation(slot->generation);
    slot->priority = priority;
    slot->stack_base = stack_base;
    slot->stack_size = stack_bytes;
    slot->fn = entry;
    slot->arg = arg;
    slot->stop_requested = 0u;
    for (uint32_t i = 0u; i + 1u < sizeof(slot->name); ++i) {
        char ch = (name && name[i]) ? name[i] : '\0';
        slot->name[i] = ch;
        if (ch == '\0')
            break;
    }
    slot->name[sizeof(slot->name) - 1u] = '\0';
    slot->active = 1u;
    slot->running = 1u;
    *out_task = (slot->generation << 8) | (index + 1u);
    if (rom_start_task(slot->tid, index) != 0) {
        slot->running = 0u;
        slot->active = 0u;
        resource_unlock();
        return FSX_V3_E_UNSUPPORTED;
    }
    resource_unlock();
    return FSX_V3_OK;
}

static uint32_t v3_mono_ms(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (tops && tops->utc_now_ms)
        return tops->utc_now_ms();
    if (g_legacy && g_legacy->get_uptime_ticks)
        return g_legacy->get_uptime_ticks() * 10u;
    return 0u;
}

static uint8_t g_fsu_host_poll_divider;

static void poll_fsu_host_throttled(void)
{
    if (g_transport_claimed != 0u) {
        g_fsu_host_poll_divider = 0u;
        return;
    }
    if (++g_fsu_host_poll_divider >= 8u) {
        g_fsu_host_poll_divider = 0u;
        fsu_host_poll(0u, 1u);
    }
}

static void v3_wait_heartbeat(void)
{
    if (g_host &&
        g_host->struct_size >= offsetof(fsx_v3_host_t, heartbeat_tick) + sizeof(g_host->heartbeat_tick) &&
        g_host->heartbeat_tick)
        g_host->heartbeat_tick();
    poll_fsu_host_throttled();
}

static void api_time_delay_ticks(int32_t ticks)
{
    if (g_legacy && g_legacy->delay_ticks)
        g_legacy->delay_ticks(ticks);
    poll_fsu_host_throttled();
}

static int32_t api_fs_transport_claim(void)
{
    if (!(g_ctx.capabilities & FSX_V3_CAP_USB_TRANSPORT))
        return FSX_V3_E_UNSUPPORTED;
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!fsu_bridge_ready(tops))
        return FSX_V3_E_UNSUPPORTED;
    if (resource_lock() != 0)
        return FSX_V3_E_BUSY;
    if (g_transport_claimed != 0u) {
        resource_unlock();
        return FSX_V3_E_BUSY;
    }
    g_transport_claimed = 1u;
    uint8_t drain[FSX_BRIDGE_RAW_MAX];
    uint16_t dlen = 0u;
    int32_t drain_rc;
    while ((drain_rc = fsu_bridge_recv(tops, drain, &dlen)) == 1)
        (void)fsu_bridge_credit_return(tops);
    resource_unlock();
    return FSX_V3_OK;
}

static int32_t api_fs_transport_read(void *out, uint32_t cap, uint32_t *out_len)
{
    if (out_len)
        *out_len = 0u;
    if (!(g_ctx.capabilities & FSX_V3_CAP_USB_TRANSPORT))
        return FSX_V3_E_UNSUPPORTED;
    if (g_transport_claimed == 0u)
        return FSX_V3_E_INVALID;
    if (!out || !out_len || cap < FSX_BRIDGE_RAW_MAX || !v3_ptr_valid(out, cap) ||
        !v3_ptr_valid(out_len, (uint32_t)sizeof(*out_len)))
        return FSX_V3_E_INVALID;
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!fsu_bridge_ready(tops))
        return FSX_V3_E_UNSUPPORTED;
    uint16_t len = 0u;
    int32_t rc = fsu_bridge_recv(tops, (uint8_t *)out, &len);
    if (rc < 0)
        return FSX_V3_E_IO;
    if (rc == 0)
        return 0;
    if (len == 0u) {
        (void)fsu_bridge_credit_return(tops);
        return FSX_V3_E_IO;
    }
    *out_len = (uint32_t)len;
    return 1;
}

static int32_t api_fs_transport_write(const void *data, uint32_t len)
{
    if (!(g_ctx.capabilities & FSX_V3_CAP_USB_TRANSPORT))
        return FSX_V3_E_UNSUPPORTED;
    if (g_transport_claimed == 0u)
        return FSX_V3_E_INVALID;
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!data || len == 0u || len > FSX_BRIDGE_RAW_MAX || !v3_ptr_valid(data, len)) {
        (void)fsu_bridge_credit_return(tops);
        return FSX_V3_E_INVALID;
    }
    if (!fsu_bridge_ready(tops)) {
        (void)fsu_bridge_credit_return(tops);
        return FSX_V3_E_UNSUPPORTED;
    }
    if (fsu_bridge_send(tops, (const uint8_t *)data, (uint16_t)len) != 0) {
        (void)fsu_bridge_credit_return(tops);
        return FSX_V3_E_BUSY;
    }
    return FSX_V3_OK;
}

static int32_t api_fs_transport_release(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (fsu_bridge_ready(tops)) {
        fsu_bridge_flush(tops);
        fsx_bridge_arena_t *br = tops->bridge_arena;
        if (__atomic_load_n(&br->tx_rd, __ATOMIC_RELAXED) !=
            __atomic_load_n(&br->tx_wr, __ATOMIC_ACQUIRE))
            (void)fsu_bridge_drop_pending(tops);
        if (__atomic_load_n(&br->tx_rd, __ATOMIC_RELAXED) ==
            __atomic_load_n(&br->tx_wr, __ATOMIC_ACQUIRE)) {
            while (fsu_bridge_credit_return(tops) != 0u) { }
        }
    }
    g_transport_claimed = 0u;
    g_fsu_host_poll_divider = 0u;
    return FSX_V3_OK;
}

static const fsx_v3_fs_ext_v1_t g_fs_ext_v1 = {
    .struct_size = (uint32_t)sizeof(fsx_v3_fs_ext_v1_t),
    .version = FSX_V3_FS_EXT_VERSION,
    .transport_claim = api_fs_transport_claim,
    .transport_read = api_fs_transport_read,
    .transport_write = api_fs_transport_write,
    .transport_release = api_fs_transport_release,
};

static int32_t api_task_wait(fsx_v3_task_t handle, uint32_t timeout_ms)
{
    if (resource_lock() != 0)
        return FSX_V3_E_BUSY;
    int32_t index = task_find(handle);
    resource_unlock();
    if (index < 0)
        return FSX_V3_E_STALE;
    uint32_t start_ms = v3_mono_ms();
    while (g_tasks[(uint32_t)index].running != 0u) {
        if (timeout_ms != FSX_V3_WAIT_FOREVER &&
            (uint32_t)(v3_mono_ms() - start_ms) >= timeout_ms)
            return FSX_V3_E_TIMEOUT;
        (void)rom_delay(1);
        v3_wait_heartbeat();
    }
    /* Let the wrapper reach NORTi's non-returning ext_tsk before reclaiming its stack. */
    (void)rom_delay(1);
    v3_wait_heartbeat();
    if (resource_lock() == 0) {
        if (task_find(handle) == index)
            g_tasks[(uint32_t)index].active = 0u;
        resource_unlock();
    } else {
        g_tasks[(uint32_t)index].active = 0u;
    }
    return FSX_V3_OK;
}

static int32_t api_task_request_stop(fsx_v3_task_t handle)
{
    int32_t index = task_find(handle);
    if (index < 0)
        return FSX_V3_E_STALE;
    g_tasks[(uint32_t)index].stop_requested = 1u;
    return FSX_V3_OK;
}

static uint32_t api_task_should_stop(fsx_v3_task_t handle)
{
    int32_t index = task_find(handle);
    return (index >= 0) ? g_tasks[(uint32_t)index].stop_requested : 1u;
}

static int32_t ms_to_norti_ticks(uint32_t ms)
{
    if (ms == FSX_V3_WAIT_FOREVER)
        return -1;
    if (ms == 0u)
        return 0;
    uint32_t ticks = (ms > 0xFFFFFFF6u) ? 0x19999999u : ((ms + 9u) / 10u);
    if (ticks == 0u)
        ticks = 1u;
    if (ticks > 0x7FFFFFFFu)
        ticks = 0x7FFFFFFFu;
    return (int32_t)ticks;
}

static int32_t sem_find(fsx_v3_sem_t handle)
{
    uint32_t index = handle & 0xFFu;
    uint32_t generation = handle >> 8;
    if (index == 0u || index > V3_MAX_SEMS || generation == 0u)
        return -1;
    --index;
    if (g_sems[index].active == 0u || g_sems[index].semid <= 0 ||
        g_sems[index].generation != generation)
        return -1;
    return (int32_t)index;
}

static int32_t flg_find(fsx_v3_flg_t handle)
{
    uint32_t index = handle & 0xFFu;
    uint32_t generation = handle >> 8;
    if (index == 0u || index > V3_MAX_FLGS || generation == 0u)
        return -1;
    --index;
    if (g_flgs[index].active == 0u || g_flgs[index].flgid <= 0 ||
        g_flgs[index].generation != generation)
        return -1;
    return (int32_t)index;
}

static int32_t *v3_host_sem_ids(void)
{
    if (!g_host ||
        g_host->struct_size < offsetof(fsx_v3_host_t, kernel_sem_ids) + sizeof(g_host->kernel_sem_ids))
        return 0;
    return g_host->kernel_sem_ids;
}

static int32_t *v3_host_flg_ids(void)
{
    if (!g_host ||
        g_host->struct_size < offsetof(fsx_v3_host_t, kernel_flg_ids) + sizeof(g_host->kernel_flg_ids))
        return 0;
    return g_host->kernel_flg_ids;
}

static uint32_t v3_irq_save(void)
{
    uint32_t cpsr;
    __asm__ volatile("mrs %0, cpsr\n\tcpsid i" : "=r"(cpsr) :: "memory");
    return cpsr;
}

static void v3_irq_restore(uint32_t cpsr)
{
    __asm__ volatile("msr cpsr_c, %0" :: "r"(cpsr) : "memory");
}

static int32_t api_rtos_sem_create(int32_t init_count, int32_t max_count, fsx_v3_sem_t *out_sem)
{
    if (!(g_ctx.capabilities & FSX_V3_CAP_RTOS_SYNC) || !g_rom_sync_ok)
        return FSX_V3_E_UNSUPPORTED;
    if (!v3_ptr_valid(out_sem, (uint32_t)sizeof(*out_sem)) ||
        max_count <= 0 || init_count < 0 || init_count > max_count)
        return FSX_V3_E_INVALID;
    if (resource_lock() != 0)
        return FSX_V3_E_BUSY;
    uint32_t index = V3_MAX_SEMS;
    int32_t stale_semid = 0;
    uint32_t cpsr = v3_irq_save();
    for (uint32_t i = 0u; i < V3_MAX_SEMS; ++i) {
        if (g_sems[i].active == 0u && g_sems[i].waiters == 0u) {
            index = i;
            stale_semid = g_sems[i].semid;
            g_sems[i].semid = 0;
            break;
        }
    }
    v3_irq_restore(cpsr);
    if (index >= V3_MAX_SEMS) {
        resource_unlock();
        return FSX_V3_E_FULL;
    }
    int32_t *host_sems = v3_host_sem_ids();
    if (stale_semid > 0) {
        (void)rom_del_sem((uint32_t)stale_semid);
        if (host_sems)
            host_sems[index] = 0;
    }
    v3_sem_params_t params;
    params.attr = 0u;
    params.initial_count = init_count;
    params.max_count = max_count;
    params.name = "fsx-v3-sem";
    int32_t semid = rom_cre_sem(0u, &params);
    if (semid <= 0) {
        resource_unlock();
        return FSX_V3_E_UNSUPPORTED;
    }
    cpsr = v3_irq_save();
    g_sems[index].semid = semid;
    g_sems[index].generation = next_generation(g_sems[index].generation);
    g_sems[index].waiters = 0u;
    g_sems[index].active = 1u;
    uint32_t gen = g_sems[index].generation;
    v3_irq_restore(cpsr);
    if (host_sems)
        host_sems[index] = semid;
    *out_sem = (gen << 8) | (index + 1u);
    resource_unlock();
    return FSX_V3_OK;
}

static int32_t api_rtos_sem_delete(fsx_v3_sem_t handle)
{
    if (!(g_ctx.capabilities & FSX_V3_CAP_RTOS_SYNC) || !g_rom_sync_ok)
        return FSX_V3_E_UNSUPPORTED;
    if (resource_lock() != 0)
        return FSX_V3_E_BUSY;
    uint32_t cpsr = v3_irq_save();
    int32_t slot = sem_find(handle);
    int32_t semid = 0;
    if (slot >= 0) {
        semid = g_sems[(uint32_t)slot].semid;
        g_sems[(uint32_t)slot].active = 0u;
        g_sems[(uint32_t)slot].semid = 0;
        g_sems[(uint32_t)slot].generation = next_generation(g_sems[(uint32_t)slot].generation);
    }
    v3_irq_restore(cpsr);
    if (slot < 0) {
        resource_unlock();
        return FSX_V3_E_STALE;
    }
    int32_t *host_sems = v3_host_sem_ids();
    if (host_sems)
        host_sems[(uint32_t)slot] = 0;
    if (semid > 0)
        (void)rom_del_sem((uint32_t)semid);
    resource_unlock();
    return FSX_V3_OK;
}

static int32_t api_rtos_sem_wait(fsx_v3_sem_t handle, uint32_t timeout_ms)
{
    if (!(g_ctx.capabilities & FSX_V3_CAP_RTOS_SYNC) || !g_rom_sync_ok)
        return FSX_V3_E_UNSUPPORTED;
    /* Lock-free handle lookup (never contend with g_resource_sem / FONT.FXF SD I/O). */
    uint32_t cpsr = v3_irq_save();
    int32_t slot = sem_find(handle);
    int32_t semid = 0;
    uint32_t gen = 0u;
    if (slot >= 0) {
        semid = g_sems[(uint32_t)slot].semid;
        gen = g_sems[(uint32_t)slot].generation;
        if (semid > 0)
            g_sems[(uint32_t)slot].waiters++;
    }
    v3_irq_restore(cpsr);
    if (slot < 0 || semid <= 0)
        return FSX_V3_E_STALE;
    int32_t rc = rom_wait_sem((uint32_t)semid, ms_to_norti_ticks(timeout_ms));
    cpsr = v3_irq_save();
    if (g_sems[(uint32_t)slot].waiters > 0u)
        g_sems[(uint32_t)slot].waiters--;
    uint32_t stale = (g_sems[(uint32_t)slot].active == 0u ||
                      g_sems[(uint32_t)slot].generation != gen) ? 1u : 0u;
    v3_irq_restore(cpsr);
    if (stale != 0u)
        return FSX_V3_E_STALE;
    if (rc == 0)
        return FSX_V3_OK;
    if (rc == -50)
        return FSX_V3_E_TIMEOUT;
    return FSX_V3_E_STALE;
}

static int32_t api_rtos_sem_signal(fsx_v3_sem_t handle)
{
    if (!(g_ctx.capabilities & FSX_V3_CAP_RTOS_SYNC) || !g_rom_sync_ok)
        return FSX_V3_E_UNSUPPORTED;
    uint32_t cpsr = v3_irq_save();
    int32_t slot = sem_find(handle);
    int32_t semid = (slot >= 0) ? g_sems[(uint32_t)slot].semid : 0;
    v3_irq_restore(cpsr);
    if (slot < 0 || semid <= 0)
        return FSX_V3_E_STALE;
    int32_t rc = rom_sig_sem((uint32_t)semid);
    return (rc == 0) ? FSX_V3_OK : FSX_V3_E_FULL;
}

static int32_t api_rtos_flg_create(uint32_t init_ptn, fsx_v3_flg_t *out_flg)
{
    if (!(g_ctx.capabilities & FSX_V3_CAP_RTOS_SYNC) || !g_rom_sync_ok)
        return FSX_V3_E_UNSUPPORTED;
    if (!v3_ptr_valid(out_flg, (uint32_t)sizeof(*out_flg)))
        return FSX_V3_E_INVALID;
    if (resource_lock() != 0)
        return FSX_V3_E_BUSY;
    uint32_t index = V3_MAX_FLGS;
    int32_t flgid = 0;
    uint32_t cpsr = v3_irq_save();
    for (uint32_t i = 0u; i < V3_MAX_FLGS; ++i) {
        if (g_flgs[i].active == 0u && g_flgs[i].waiters == 0u) {
            index = i;
            flgid = g_flgs[i].flgid;
            break;
        }
    }
    v3_irq_restore(cpsr);
    if (index >= V3_MAX_FLGS) {
        resource_unlock();
        return FSX_V3_E_FULL;
    }
    /* Stock DISPLAY ROM has no del_flg: lazily cre_flg once and reuse via host->kernel_flg_ids[4].
     * Set TA_WMUL (0x02) so multiple tasks may concurrently wait on the same event flag. */
    int32_t *host_flgs = v3_host_flg_ids();
    if (flgid <= 0) {
        v3_flg_params_t params;
        params.attr = 2u; /* TA_WMUL */
        params.initial_ptn = 0u;
        params.name = "fsx-v3-flg";
        flgid = rom_cre_flg(0u, &params);
        if (flgid <= 0) {
            resource_unlock();
            return FSX_V3_E_UNSUPPORTED;
        }
        if (host_flgs)
            host_flgs[index] = flgid;
    }
    (void)rom_clr_flg((uint32_t)flgid, 0u);
    if (init_ptn != 0u)
        (void)rom_set_flg((uint32_t)flgid, init_ptn);
    cpsr = v3_irq_save();
    g_flgs[index].flgid = flgid;
    g_flgs[index].generation = next_generation(g_flgs[index].generation);
    g_flgs[index].waiters = 0u;
    g_flgs[index].active = 1u;
    uint32_t gen = g_flgs[index].generation;
    v3_irq_restore(cpsr);
    *out_flg = (gen << 8) | (index + 1u);
    resource_unlock();
    return FSX_V3_OK;
}

static int32_t api_rtos_flg_delete(fsx_v3_flg_t handle)
{
    if (!(g_ctx.capabilities & FSX_V3_CAP_RTOS_SYNC) || !g_rom_sync_ok)
        return FSX_V3_E_UNSUPPORTED;
    if (resource_lock() != 0)
        return FSX_V3_E_BUSY;
    uint32_t cpsr = v3_irq_save();
    int32_t slot = flg_find(handle);
    int32_t flgid = 0;
    uint32_t had_waiters = 0u;
    if (slot >= 0) {
        flgid = g_flgs[(uint32_t)slot].flgid;
        had_waiters = g_flgs[(uint32_t)slot].waiters;
        g_flgs[(uint32_t)slot].active = 0u;
        g_flgs[(uint32_t)slot].generation = next_generation(g_flgs[(uint32_t)slot].generation);
    }
    v3_irq_restore(cpsr);
    if (slot < 0) {
        resource_unlock();
        return FSX_V3_E_STALE;
    }
    /* Wake all blocked waiters (ANDW/ORW/TWF_CLR) so they observe generation mismatch
     * and return FSX_V3_E_STALE instead of deadlocking or stealing a reused handle. */
    if (flgid > 0) {
        if (had_waiters != 0u) {
            for (uint32_t tries = 0u; tries < 20u; ++tries) {
                (void)rom_set_flg((uint32_t)flgid, 0xFFFFFFFFu);
                if (g_flgs[(uint32_t)slot].waiters == 0u)
                    break;
                (void)rom_delay(1);
            }
        }
        if (g_flgs[(uint32_t)slot].waiters == 0u)
            (void)rom_clr_flg((uint32_t)flgid, 0u);
    }
    resource_unlock();
    return FSX_V3_OK;
}

static int32_t api_rtos_flg_set(fsx_v3_flg_t handle, uint32_t ptn)
{
    if (!(g_ctx.capabilities & FSX_V3_CAP_RTOS_SYNC) || !g_rom_sync_ok)
        return FSX_V3_E_UNSUPPORTED;
    uint32_t cpsr = v3_irq_save();
    int32_t slot = flg_find(handle);
    int32_t flgid = (slot >= 0) ? g_flgs[(uint32_t)slot].flgid : 0;
    v3_irq_restore(cpsr);
    if (slot < 0 || flgid <= 0)
        return FSX_V3_E_STALE;
    int32_t rc = rom_set_flg((uint32_t)flgid, ptn);
    return (rc == 0) ? FSX_V3_OK : FSX_V3_E_INVALID;
}

static int32_t api_rtos_flg_clear(fsx_v3_flg_t handle, uint32_t mask)
{
    if (!(g_ctx.capabilities & FSX_V3_CAP_RTOS_SYNC) || !g_rom_sync_ok)
        return FSX_V3_E_UNSUPPORTED;
    uint32_t cpsr = v3_irq_save();
    int32_t slot = flg_find(handle);
    int32_t flgid = (slot >= 0) ? g_flgs[(uint32_t)slot].flgid : 0;
    v3_irq_restore(cpsr);
    if (slot < 0 || flgid <= 0)
        return FSX_V3_E_STALE;
    int32_t rc = rom_clr_flg((uint32_t)flgid, mask);
    return (rc == 0) ? FSX_V3_OK : FSX_V3_E_INVALID;
}

static int32_t api_rtos_flg_wait(fsx_v3_flg_t handle, uint32_t waiptn, uint32_t wfmode,
                                 uint32_t *out_ptn, uint32_t timeout_ms)
{
    if (!(g_ctx.capabilities & FSX_V3_CAP_RTOS_SYNC) || !g_rom_sync_ok)
        return FSX_V3_E_UNSUPPORTED;
    if (waiptn == 0u || (wfmode & ~(FSX_V3_TWF_ORW | FSX_V3_TWF_CLR)) != 0u)
        return FSX_V3_E_INVALID;
    if (out_ptn && !v3_ptr_valid(out_ptn, (uint32_t)sizeof(*out_ptn)))
        return FSX_V3_E_INVALID;
    uint32_t cpsr = v3_irq_save();
    int32_t slot = flg_find(handle);
    int32_t flgid = 0;
    uint32_t gen = 0u;
    if (slot >= 0) {
        flgid = g_flgs[(uint32_t)slot].flgid;
        gen = g_flgs[(uint32_t)slot].generation;
        if (flgid > 0)
            g_flgs[(uint32_t)slot].waiters++;
    }
    v3_irq_restore(cpsr);
    if (slot < 0 || flgid <= 0)
        return FSX_V3_E_STALE;
    /* Stock NORTi twai_flg uses bit 0 = TWF_ORW (0x01) and bit 2 = TWF_CLR (0x04). */
    uint32_t norti_mode = ((wfmode & FSX_V3_TWF_ORW) ? 1u : 0u) | (wfmode & FSX_V3_TWF_CLR);
    uint32_t ptn = 0u;
    int32_t rc = rom_twai_flg((uint32_t)flgid, waiptn, norti_mode, &ptn,
                              ms_to_norti_ticks(timeout_ms));
    cpsr = v3_irq_save();
    if (g_flgs[(uint32_t)slot].waiters > 0u)
        g_flgs[(uint32_t)slot].waiters--;
    uint32_t stale = (g_flgs[(uint32_t)slot].active == 0u ||
                      g_flgs[(uint32_t)slot].generation != gen) ? 1u : 0u;
    v3_irq_restore(cpsr);
    if (stale != 0u)
        return FSX_V3_E_STALE;
    if (rc == 0) {
        if (out_ptn)
            *out_ptn = ptn;
        return FSX_V3_OK;
    }
    if (rc == -50)
        return FSX_V3_E_TIMEOUT;
    return FSX_V3_E_INVALID;
}

static void release_all_sync_waiters(void)
{
    if (!g_rom_sync_ok)
        return;
    for (uint32_t i = 0u; i < V3_MAX_SEMS; ++i) {
        if (g_sems[i].active != 0u && g_sems[i].semid > 0) {
            uint32_t cpsr = v3_irq_save();
            g_sems[i].active = 0u;
            g_sems[i].generation = next_generation(g_sems[i].generation);
            uint32_t wake = __atomic_load_n(&g_sems[i].waiters, __ATOMIC_ACQUIRE);
            int32_t semid = g_sems[i].semid;
            v3_irq_restore(cpsr);
            if (wake == 0u)
                wake = 1u;
            for (uint32_t n = 0u; n < wake; ++n)
                (void)rom_sig_sem((uint32_t)semid);
        }
    }
    for (uint32_t i = 0u; i < V3_MAX_FLGS; ++i) {
        if (g_flgs[i].active != 0u && g_flgs[i].flgid > 0) {
            uint32_t cpsr = v3_irq_save();
            g_flgs[i].active = 0u;
            g_flgs[i].generation = next_generation(g_flgs[i].generation);
            uint32_t wake = __atomic_load_n(&g_flgs[i].waiters, __ATOMIC_ACQUIRE);
            int32_t flgid = g_flgs[i].flgid;
            v3_irq_restore(cpsr);
            if (wake == 0u)
                wake = 1u;
            for (uint32_t n = 0u; n < wake; ++n)
                (void)rom_set_flg((uint32_t)flgid, 0xFFFFFFFFu);
        }
    }
}

static void cleanup_all_sync_objects(void)
{
    if (!g_rom_sync_ok)
        return;
    int32_t *host_sems = v3_host_sem_ids();
    for (uint32_t i = 0u; i < V3_MAX_SEMS; ++i) {
        uint32_t cpsr = v3_irq_save();
        int32_t semid = g_sems[i].semid;
        g_sems[i].semid = 0;
        g_sems[i].active = 0u;
        g_sems[i].waiters = 0u;
        v3_irq_restore(cpsr);
        if (semid > 0) {
            (void)rom_del_sem((uint32_t)semid);
            if (host_sems)
                host_sems[i] = 0;
        }
    }
    for (uint32_t i = 0u; i < V3_MAX_FLGS; ++i) {
        uint32_t cpsr = v3_irq_save();
        int32_t flgid = g_flgs[i].flgid;
        g_flgs[i].active = 0u;
        g_flgs[i].waiters = 0u;
        v3_irq_restore(cpsr);
        if (flgid > 0)
            (void)rom_clr_flg((uint32_t)flgid, 0u);
    }
}

static void call_app_main(void *arg)
{
    fsx_v3_app_main_fn app_main = (fsx_v3_app_main_fn)(uintptr_t)g_app_entry;
    g_app_result = app_main((const fsx_v3_ctx *)arg);
}

uint32_t fsx_v3_task_prepare(uint32_t slot_index, uint32_t *out_stack_top)
{
    if (slot_index >= V3_MAX_TASKS || !out_stack_top)
        return 0u;
    v3_task_slot_t *slot = &g_tasks[slot_index];
    if (slot->active == 0u || slot->running == 0u || slot->fn == 0)
        return 0u;
    if (rom_change_priority(0u, (int32_t)slot->priority) != 0)
        return 0u;
    *out_stack_top = (slot->stack_base + slot->stack_size) & ~7u;
    return 1u;
}

void fsx_v3_task_run(uint32_t slot_index)
{
    if (slot_index < V3_MAX_TASKS) {
        v3_task_slot_t *slot = &g_tasks[slot_index];
        if (slot->fn)
            slot->fn(slot->arg);
    }
}

void fsx_v3_task_finish(uint32_t slot_index)
{
    if (slot_index < V3_MAX_TASKS)
        g_tasks[slot_index].running = 0u;
}

static void *api_gfx_canvas(void)
{
    if (!g_legacy || !g_legacy->get_offscreen_fb ||
        g_app_footprint > FXA_OFFSCREEN_B0_ADDR - FSX_V3_APP_LOAD_ADDR)
        return 0;
    return (void *)(uintptr_t)g_legacy->get_offscreen_fb();
}

static int32_t api_gfx_present(uint32_t y, uint32_t height)
{
    if (!g_host || !g_host->present_canvas || height == 0u ||
        y >= FSX_V3_SCREEN_H || height > FSX_V3_SCREEN_H - y)
        return FSX_V3_E_INVALID;
    return g_host->present_canvas(y, height);
}

static uint32_t api_gfx_backbuffer(void)
{
    return (g_legacy && g_legacy->get_back_fb) ? g_legacy->get_back_fb() : 0u;
}

static int32_t api_gfx_screenshot(void)
{
    if (!g_host || !g_host->screenshot_request)
        return FSX_V3_E_UNSUPPORTED;
    return g_host->screenshot_request();
}

static uint32_t api_sys_lang(void)
{
    return g_selected_language;
}

static uint32_t api_sys_platform_version(void)
{
    return FSX_V3_PLATFORM_VERSION;
}

static uint32_t api_sys_exit_requested(void)
{
    return (g_exit_requested != 0u ||
            (g_legacy && g_legacy->back_pending && g_legacy->back_pending() != 0u)) ? 1u : 0u;
}

static uint32_t api_sys_vfp_enabled(void)
{
    return (g_legacy && g_legacy->vfp_enabled) ? g_legacy->vfp_enabled : 0u;
}

static uint32_t api_sys_vfp_fpsid(void)
{
    return (g_legacy && g_legacy->vfp_fpsid) ? g_legacy->vfp_fpsid : 0u;
}

static uint32_t api_sys_main_msg_count(void)
{
    return (g_legacy && g_legacy->get_main_msg_count) ? g_legacy->get_main_msg_count() : 0u;
}

static uint32_t api_sys_check_canary(void)
{
    return (g_legacy && g_legacy->check_canary) ? g_legacy->check_canary() : 0u;
}

static void api_sys_exit_reboot(void)
{
    if (g_host &&
        g_host->struct_size >= offsetof(fsx_v3_host_t, tx_ops) + sizeof(g_host->tx_ops) &&
        g_host->tx_ops && g_host->tx_ops->force_stop_all)
        g_host->tx_ops->force_stop_all();
    if (g_legacy && g_legacy->exit_reboot)
        g_legacy->exit_reboot();
}

static uint32_t api_sys_memory_info(uint32_t *stack_base, uint32_t *stack_size,
                                    uint32_t *stack_hw, uint32_t *icon_count,
                                    uint32_t *pool_used, uint32_t *pool_total)
{
    if (!g_legacy || !g_legacy->get_fsx_mem_info)
        return 0u;
    return g_legacy->get_fsx_mem_info(stack_base, stack_size, stack_hw,
                                      icon_count, pool_used, pool_total);
}

static const fsx_tx_host_ops_t *v3_tx_ops(void)
{
    if (!g_host ||
        g_host->struct_size < offsetof(fsx_v3_host_t, tx_ops) + sizeof(g_host->tx_ops))
        return 0;
    return g_host->tx_ops;
}

static __attribute__((noinline)) void v3_force_stop_all(void)
{
    const fsx_v3_host_t *host = g_host;
    if (host && host->struct_size >= offsetof(fsx_v3_host_t, tx_ops) + sizeof(host->tx_ops) &&
        host->tx_ops && host->tx_ops->force_stop_all)
        host->tx_ops->force_stop_all();
}

static uint32_t api_input_set_back_mode(uint32_t mode)
{
    if (!g_host ||
        g_host->struct_size < offsetof(fsx_v3_host_t, set_back_mode) + sizeof(g_host->set_back_mode) ||
        !g_host->set_back_mode)
        return 0u;
    return g_host->set_back_mode(mode);
}

static uint32_t api_input_set_key_passthrough(uint32_t mask)
{
    if (!g_host ||
        g_host->struct_size < offsetof(fsx_v3_host_t, set_key_passthrough) + sizeof(g_host->set_key_passthrough) ||
        !g_host->set_key_passthrough)
        return 0u;
    return g_host->set_key_passthrough(mask);
}

static int32_t api_input_beep(uint32_t type)
{
    if (type < FSX_V3_BEEP_CLICK || type > FSX_V3_BEEP_ERROR)
        return FSX_V3_E_INVALID;
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!tops || !tops->link_ready || !tops->link_ready())
        return FSX_V3_E_UNSUPPORTED;
    if (tops->struct_size >= offsetof(fsx_tx_host_ops_t, beep_send) + sizeof(tops->beep_send) &&
        tops->beep_send)
        return tops->beep_send(type);
    if (tops->send_link_pkt) {
        tops->send_link_pkt(FSX_OP_BEEP, (uint8_t)type, 0u, 0u);
        return FSX_V3_OK;
    }
    return FSX_V3_E_UNSUPPORTED;
}

static uint32_t v3_ptr_valid(const void *ptr, uint32_t bytes)
{
    return (ptr != 0 && bytes != 0u) ? 1u : 0u;
}

static uint32_t v3_cstr_valid_nonempty(const char *s, uint32_t cap)
{
    if (!s || cap == 0u || s[0] == '\0')
        return 0u;
    for (uint32_t i = 1u; i < cap; ++i) {
        if (s[i] == '\0')
            return 1u;
    }
    return 0u;
}

#define V3_LOAD(p)      __atomic_load_n((p), __ATOMIC_ACQUIRE)
#define V3_STORE(p, v)  __atomic_store_n((p), (v), __ATOMIC_RELEASE)
#define V3_STOCK_UI_ADDR      0x60935BB4u
#define V3_STOCK_TX_FLAG_ADDR 0x60936522u

static void v3_mem_zero(void *dst, uint32_t n)
{
    uint8_t *p = (uint8_t *)dst;
    for (uint32_t i = 0u; i < n; ++i)
        p[i] = 0u;
}

static void v3_mem_copy(void *dst, const void *src, uint32_t n)
{
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    for (uint32_t i = 0u; i < n; ++i)
        d[i] = s[i];
}

static void v3_cstr_copy(char *dst, const char *src, uint32_t cap)
{
    if (!cap)
        return;
    uint32_t i = 0u;
    while (i + 1u < cap && src[i] != '\0') {
        dst[i] = src[i];
        ++i;
    }
    dst[i] = '\0';
}

static uint32_t v3_clamp_freq_9d(uint64_t hz)
{
    return (hz >= 1000000000ull) ? 999999999u : (uint32_t)hz;
}

static uint8_t v3_stock_mode_to_fxp(uint8_t raw)
{
    static const uint8_t tbl[12] = {
        FSX_V3_MODE_LSB, FSX_V3_MODE_USB, FSX_V3_MODE_CW_L, FSX_V3_MODE_CW_U,
        FSX_V3_MODE_AM, FSX_V3_MODE_AM_N, FSX_V3_MODE_FM, FSX_V3_MODE_FM_N,
        FSX_V3_MODE_DATA_L, FSX_V3_MODE_DATA_U, FSX_V3_MODE_C4FM, FSX_V3_MODE_D_FM_N
    };
    return ((raw & 0x0Fu) < 12u) ? tbl[raw & 0x0Fu] : FSX_V3_MODE_USB;
}

static uint8_t v3_fxp_mode_to_cat_char(uint8_t m)
{
    static const uint8_t tbl[12] = { '1','2','7','3','5','D','4','B','8','C','H','F' };
    return (m < 12u) ? tbl[m] : '2';
}

static uint32_t v3_calibrate_s_meter(uint8_t raw)
{
    if (raw <= 4u)
        return 0u;
    if (raw >= 240u)
        return 180u;
    return 1u + (((uint32_t)(raw - 4u) * 179u) / 236u);
}

static uint16_t v3_raw_swr_to_x100(uint8_t raw_swr)
{
    const uint32_t s = v3_calibrate_s_meter(raw_swr);
    const uint32_t y = (s * 0xCCCDu) >> 16;
    static const uint16_t ticks_y[6]    = { 0u,  31u,  49u,  72u,  94u, 144u };
    static const uint16_t ticks_x100[6] = { 100u, 150u, 200u, 300u, 500u, 999u };
    if (y >= 144u)
        return 999u;
    for (uint32_t i = 0u; i < 5u; ++i) {
        if (y <= ticks_y[i + 1u]) {
            const uint32_t dy = y - ticks_y[i];
            const uint32_t span_y = ticks_y[i + 1u] - ticks_y[i];
            const uint32_t span_v = ticks_x100[i + 1u] - ticks_x100[i];
            return (uint16_t)(ticks_x100[i] + (dy * span_v + (span_y / 2u)) / span_y);
        }
    }
    return 999u;
}

static uint64_t v3_decode_swr_bcd_hz(const volatile uint8_t *bcd5)
{
    uint64_t hz = 0u;
    for (uint32_t i = 0u; i < 5u; ++i) {
        const uint8_t b = bcd5[i];
        const uint32_t hi = (b >> 4) & 0x0Fu;
        const uint32_t lo = b & 0x0Fu;
        if (hi > 9u || lo > 9u)
            return 0u;
        hz = hz * 100u + hi * 10u + lo;
    }
    return hz;
}

static int32_t api_audio_set_sample_rate(uint32_t hz)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_AUDIO_RING) || !tops || !tops->shared)
        return FSX_V3_E_UNSUPPORTED;
    if (hz != 8000u && hz != 12000u && hz != 16000u)
        return FSX_V3_E_INVALID;
    tops->shared->sample_rate_hz = hz;
    tops->shared->resamp_phase_fp = 0u;
    tops->shared->rx_slot_off = 0u;
    tops->shared->rx_resamp_fp = 0u;
    tops->shared->tx_prev_samp = 0;
    return FSX_V3_OK;
}

static int32_t api_audio_rx_ring_enable(uint32_t enabled)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_AUDIO_RING) || !tops || !tops->audio_rx_ring_enable)
        return FSX_V3_E_UNSUPPORTED;
    return tops->audio_rx_ring_enable(enabled);
}

static uint32_t api_audio_rx_read(int16_t *pcm_out, uint32_t max_samples,
                                  uint32_t *out_first_sample, uint32_t *out_irq_us)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_AUDIO_RING) || !tops || !tops->shared ||
        !tops->ad_safe || !tops->ad_safe() ||
        max_samples == 0u || max_samples > 0x08000000u ||
        !v3_ptr_valid(pcm_out, max_samples * (uint32_t)sizeof(int16_t)))
        return 0u;
    if (out_first_sample && !v3_ptr_valid(out_first_sample, (uint32_t)sizeof(uint32_t)))
        return 0u;
    if (out_irq_us && !v3_ptr_valid(out_irq_us, (uint32_t)sizeof(uint32_t)))
        return 0u;

    fsx_tx_shared_t *sh = tops->shared;
    const fsx_audio_dma_arena_t *ad = (const fsx_audio_dma_arena_t *)(uintptr_t)FSX_AD_BASE;
    const uint32_t rate = sh->sample_rate_hz ? sh->sample_rate_hz : 16000u;

    for (;;) {
        const uint32_t rd = V3_LOAD(&sh->rx_rd);
        if (rd == V3_LOAD(&sh->rx_wr))
            return 0u;
        const fsx_rx_slot_t *s = &ad->rx_slots[rd % FSX_RX_RING_SLOTS];
        uint32_t s_count = s->count;
        if (s_count > FSX_RX_MAX_SAMPLES)
            s_count = FSX_RX_MAX_SAMPLES;
        if (s_count == 0u) {
            sh->rx_slot_off = 0u;
            V3_STORE(&sh->rx_rd, rd + 1u);
            continue;
        }

        uint32_t out_n = 0u;
        uint32_t fs_out = s->first_sample;
        if (rate == 16000u) {
            uint32_t off = sh->rx_slot_off;
            if (off >= s_count) {
                sh->rx_slot_off = 0u;
                V3_STORE(&sh->rx_rd, rd + 1u);
                continue;
            }
            uint32_t avail = s_count - off;
            out_n = (avail > max_samples) ? max_samples : avail;
            v3_mem_copy(pcm_out, &s->pcm[off], out_n * (uint32_t)sizeof(int16_t));
            fs_out = s->first_sample + off;
            off += out_n;
            if (off >= s_count) {
                sh->rx_slot_off = 0u;
                V3_STORE(&sh->rx_rd, rd + 1u);
            } else {
                sh->rx_slot_off = off;
            }
        } else if (rate == 8000u) {
            uint32_t off = sh->rx_slot_off;
            if (off + 1u >= s_count) {
                sh->rx_slot_off = 0u;
                V3_STORE(&sh->rx_rd, rd + 1u);
                continue;
            }
            uint32_t avail = (s_count - off) >> 1;
            out_n = (avail > max_samples) ? max_samples : avail;
            for (uint32_t i = 0u; i < out_n; ++i) {
                uint32_t idx = off + 2u * i;
                int32_t a = s->pcm[idx];
                int32_t b = s->pcm[idx + 1u];
                int32_t c = (idx + 2u < s_count) ? s->pcm[idx + 2u] : b;
                pcm_out[i] = (int16_t)((a + 2 * b + c) >> 2);
            }
            fs_out = (s->first_sample + off) >> 1;
            off += out_n * 2u;
            if (off + 1u >= s_count) {
                sh->rx_slot_off = 0u;
                V3_STORE(&sh->rx_rd, rd + 1u);
            } else {
                sh->rx_slot_off = off;
            }
        } else {
            /* Exact rational 16 kHz -> 12 kHz (step = 4/3 input samples per output sample).
             * sh->rx_resamp_fp tracks position in 1/3-sample units across partial reads and slots. */
            const uint32_t limit_fp = s_count * 3u;
            uint32_t fp = sh->rx_resamp_fp;
            if (fp >= limit_fp) {
                sh->rx_resamp_fp = fp - limit_fp;
                V3_STORE(&sh->rx_rd, rd + 1u);
                continue;
            }
            const uint32_t fp_start = fp;
            uint32_t k = 0u;
            while (k < max_samples && fp < limit_fp) {
                uint32_t idx = fp / 3u;
                uint32_t rem = fp % 3u;
                int32_t a = s->pcm[idx];
                int32_t b = (idx + 1u < s_count) ? s->pcm[idx + 1u] : a;
                if (rem == 0u)
                    pcm_out[k] = (int16_t)a;
                else if (rem == 1u)
                    pcm_out[k] = (int16_t)((2 * a + b) / 3);
                else
                    pcm_out[k] = (int16_t)((a + 2 * b) / 3);
                fp += 4u;
                ++k;
            }
            out_n = k;
            fs_out = (s->first_sample * 3u + fp_start) / 4u;
            if (fp >= limit_fp) {
                sh->rx_resamp_fp = fp - limit_fp;
                V3_STORE(&sh->rx_rd, rd + 1u);
            } else {
                sh->rx_resamp_fp = fp;
            }
        }
        if (out_first_sample) *out_first_sample = fs_out;
        if (out_irq_us)       *out_irq_us = s->capture_us;
        return out_n;
    }
}

static void api_audio_stream_info(fsx_v3_audio_info_t *out)
{
    if (!v3_ptr_valid(out, (uint32_t)sizeof(*out)))
        return;
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!tops || !tops->shared) {
        v3_mem_zero(out, (uint32_t)sizeof(*out));
        return;
    }
    fsx_tx_shared_t *sh = tops->shared;
    out->sample_rate_hz = sh->sample_rate_hz ? sh->sample_rate_hz : 16000u;
    out->rx_total_samples = V3_LOAD(&sh->rx_total_samples);
    out->rx_dropped_samples = V3_LOAD(&sh->rx_dropped_samples);
    out->tx_underruns = V3_LOAD(&sh->tx_underruns);
    uint32_t rx_q = V3_LOAD(&sh->rx_wr) - V3_LOAD(&sh->rx_rd);
    uint32_t tx_used = V3_LOAD(&sh->tx_wr) - V3_LOAD(&sh->tx_rd);
    out->rx_ring_avail_slots = (uint16_t)rx_q;
    out->tx_ring_free_samples = (uint16_t)(tx_used < FSX_TX_RING_SLOTS ?
                                (FSX_TX_RING_SLOTS - tx_used) * FSX_TX_SAMPLES : 0u);
}

static uint32_t api_radio_snapshot(fsx_v3_radio_state_t *out)
{
    if (!v3_ptr_valid(out, (uint32_t)sizeof(*out)) || !g_legacy || !g_legacy->get_radio_state)
        return 0u;
    return g_legacy->get_radio_state((fsx_radio_state_t *)(void *)out);
}

static uint32_t api_tx_telemetry_valid_mask(const fsx_tx_host_ops_t *tops)
{
    if (!tops || tops->struct_size < offsetof(fsx_tx_host_ops_t, telemetry_valid_mask) +
                                   sizeof(tops->telemetry_valid_mask) ||
        !tops->telemetry_valid_mask)
        return 0u;
    return tops->telemetry_valid_mask();
}

static int32_t api_radio_get_state_ex(fsx_v3_radio_state_ex_t *out)
{
    if (!v3_ptr_valid(out, (uint32_t)sizeof(*out)))
        return FSX_V3_E_INVALID;
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!tops || !tops->shared)
        return FSX_V3_E_UNSUPPORTED;
    fsx_tx_shared_t *sh = tops->shared;
    const uint32_t telemetry_valid = api_tx_telemetry_valid_mask(tops);
    fsx_radio_state_t live;
    uint32_t cache_valid = (g_legacy && g_legacy->get_radio_state)
                               ? g_legacy->get_radio_state(&live) : 0u;
    uint32_t live_valid = (cache_valid != 0u && g_host &&
                           g_host->struct_size >= offsetof(fsx_v3_host_t, get_radio_live_valid) +
                                                      sizeof(g_host->get_radio_live_valid) &&
                           g_host->get_radio_live_valid &&
                           g_host->get_radio_live_valid() != 0u) ? 1u : 0u;
    v3_mem_zero(out, (uint32_t)sizeof(*out));
    if (!live_valid)
        return FSX_V3_OK;
    out->vfo_a_hz = live.main_freq_hz;
    out->vfo_b_hz = live.sub_freq_hz;
    out->active_vfo = (uint8_t)(live.active_vfo & 1u);
    if (telemetry_valid & FSX_TX_VALID_TX_FREQ)
        out->tx_vfo_hz = sh->tx_freq_hz;
    uint8_t active_s = out->active_vfo ? live.sub_s_raw : live.main_s_raw;
    uint8_t active_mode = out->active_vfo ? live.sub_mode : live.main_mode;
    out->s_dbm = (int16_t)(-127 + (int)(active_s / 2u));
    out->mode = v3_stock_mode_to_fxp(active_mode);
    out->s_meter_raw = active_s;
    out->is_tx = (live.tx_active != 0u ||
                  V3_LOAD(&sh->tx_phase) == FSX_LINK_KEYED ||
                  sh->tx_active_uart != 0u) ? 1u : 0u;
    if (telemetry_valid & FSX_TX_VALID_POWER)
        out->tx_power_deciwatts = sh->tx_power_tenths;
    if (telemetry_valid & FSX_TX_VALID_ALC)
        out->alc_percent = sh->alc_percent;
    if (telemetry_valid & FSX_TX_VALID_SWR)
        out->swr_x100 = sh->swr_x100;
    if (telemetry_valid & FSX_TX_VALID_CW_WPM)
        out->cw_wpm = sh->cw_wpm;
    if (telemetry_valid & FSX_TX_VALID_VDD)
        out->vdd_deci_volts = sh->vdd_deci_volts;
    out->tx_inhibited = (sh->swr_open != 0u || sh->swr_owned != 0u) ? 1u : 0u;
    out->cw_tx_queued = sh->cw_tx_queued;
    if (telemetry_valid & FSX_TX_VALID_SPA)
        out->spa_present = sh->spa_present;
    if (telemetry_valid & FSX_TX_VALID_CALL)
        v3_cstr_copy(out->my_call, sh->my_call, (uint32_t)sizeof(out->my_call));
    out->my_grid[0] = '\0';
    out->po_meter_raw = sh->po_meter_raw;
    out->po_meter_valid = sh->po_meter_valid;
    return FSX_V3_OK;
}

static int32_t api_radio_get_live_state(fsx_v31_radio_state_t *out)
{
    if (!v3_ptr_valid(out, (uint32_t)sizeof(*out)) || !g_legacy || !g_legacy->get_radio_state)
        return FSX_V3_E_INVALID;
    v3_mem_zero(out, (uint32_t)sizeof(*out));
    if (!g_legacy->get_radio_state((fsx_radio_state_t *)(void *)&out->state))
        return FSX_V3_E_IO;
    uint32_t live_ok = (out->state.valid != 0u && g_host &&
                        g_host->struct_size >= offsetof(fsx_v3_host_t, get_radio_live_valid) +
                                                   sizeof(g_host->get_radio_live_valid) &&
                        g_host->get_radio_live_valid &&
                        g_host->get_radio_live_valid() != 0u) ? 1u : 0u;
    if (!live_ok) {
        v3_mem_zero(&out->state, (uint32_t)sizeof(out->state));
        return FSX_V3_OK;
    }
    out->valid_mask = FSX_V31_RADIO_VALID_CACHE | FSX_V31_RADIO_VALID_ACTIVE_VFO |
                      FSX_V31_RADIO_VALID_FREQUENCIES | FSX_V31_RADIO_VALID_MODES |
                      FSX_V31_RADIO_VALID_S_METERS | FSX_V31_RADIO_VALID_TX_STATE;
    (void)api_radio_get_state_ex(&out->extended);
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (tops && tops->shared) {
        const uint32_t valid = api_tx_telemetry_valid_mask(tops);
        if (valid & FSX_TX_VALID_POWER)   out->valid_mask |= FSX_V31_RADIO_VALID_TX_POWER;
        if (valid & FSX_TX_VALID_ALC)     out->valid_mask |= FSX_V31_RADIO_VALID_ALC;
        if (valid & FSX_TX_VALID_SWR)     out->valid_mask |= FSX_V31_RADIO_VALID_SWR;
        if (valid & FSX_TX_VALID_CW_WPM)  out->valid_mask |= FSX_V31_RADIO_VALID_CW_WPM;
        if (valid & FSX_TX_VALID_VDD)     out->valid_mask |= FSX_V31_RADIO_VALID_VDD;
        if (valid & FSX_TX_VALID_CALL)    out->valid_mask |= FSX_V31_RADIO_VALID_MY_CALL;
        if (valid & FSX_TX_VALID_TX_FREQ) out->valid_mask |= FSX_V31_RADIO_VALID_TX_FREQ;
        if (valid & FSX_TX_VALID_SPA)     out->valid_mask |= FSX_V31_RADIO_VALID_SPA;
    }
    out->last_update_ms = (g_host->struct_size >= offsetof(fsx_v3_host_t, get_radio_update_ms) +
                                                      sizeof(g_host->get_radio_update_ms) &&
                           g_host->get_radio_update_ms)
                              ? g_host->get_radio_update_ms() : 0u;
    return FSX_V3_OK;
}

static uint8_t v3_cat_upper(uint8_t c)
{
    return (c >= 'a' && c <= 'z') ? (uint8_t)(c - 0x20u) : c;
}

static uint32_t v3_cat_validate_command(const char *cmd, uint32_t *len_out)
{
    if (!cmd || !len_out)
        return 0u;
    for (uint32_t i = 0u; i <= FSX_CAT_MAX_REQ; ++i) {
        const uint8_t ch = (uint8_t)cmd[i];
        if (ch == '\0') {
            if (i < 3u || cmd[i - 1u] != ';')
                return 0u;
            *len_out = i;
            return 1u;
        }
        if (i == FSX_CAT_MAX_REQ || ch < 0x20u || ch >= 0x7Fu ||
            (ch == ';' && cmd[i + 1u] != '\0'))
            return 0u;
    }
    return 0u;
}

static uint32_t v3_cat_parse_dec(const char *s, uint32_t n, uint32_t *out)
{
    uint32_t v = 0u;
    for (uint32_t i = 0u; i < n; ++i) {
        if (s[i] < '0' || s[i] > '9')
            return 0u;
        v = v * 10u + (uint32_t)(s[i] - '0');
    }
    *out = v;
    return 1u;
}

static void api_radio_cat_cache_update(fsx_tx_shared_t *sh, const char *cmd,
                                      uint32_t len)
{
    if (!sh || len < 2u)
        return;
    const uint8_t c0 = v3_cat_upper((uint8_t)cmd[0]);
    const uint8_t c1 = v3_cat_upper((uint8_t)cmd[1]);
    uint32_t val = 0u;
    if (c0 == 'F' && (c1 == 'A' || c1 == 'B') && len == 12u &&
        v3_cat_parse_dec(cmd + 2, 9u, &val)) {
        if (c1 == 'A') {
            sh->vfo_a_hz = val;
            if (!sh->split_enabled)
                sh->tx_freq_hz = val;
        } else {
            sh->vfo_b_hz = val;
            if (sh->split_enabled)
                sh->tx_freq_hz = val;
        }
    } else if (c0 == 'F' && c1 == 'T' && len == 4u &&
               (cmd[2] == '0' || cmd[2] == '1')) {
        sh->split_enabled = (cmd[2] == '1') ? 1u : 0u;
        sh->tx_freq_hz = sh->split_enabled ? sh->vfo_b_hz : sh->vfo_a_hz;
    } else if (c0 == 'K' && c1 == 'S' && len == 6u &&
               v3_cat_parse_dec(cmd + 2, 3u, &val)) {
        if (val >= 4u && val <= 60u)
            sh->cw_wpm = (uint8_t)val;
    } else if (c0 == 'K' && c1 == 'Y' && len >= 5u) {
        if (len == 5u && cmd[2] == '0' && cmd[3] == '0') {
            sh->cw_tx_queued = 0u;
        } else {
            V3_STORE(&sh->po_meter_valid, 0u);
            V3_STORE(&sh->po_meter_raw, 0u);
            sh->cw_tx_queued = 1u;
        }
    } else if (c0 == 'T' && c1 == 'X' && len == 4u) {
        sh->cw_tx_queued = (cmd[2] != '0') ? 1u : 0u;
    }
}

static int32_t api_radio_cat_rpc(const char *cmd, char *resp, uint32_t resp_cap, uint32_t timeout_ms)
{
    uint32_t len = 0u;
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_CAT_RPC) || !tops ||
        !tops->link_ready || !tops->link_ready() ||
        tops->struct_size < offsetof(fsx_tx_host_ops_t, cat_rpc) + sizeof(tops->cat_rpc) ||
        !tops->cat_rpc)
        return FSX_V3_E_UNSUPPORTED;
    if (!v3_cat_validate_command(cmd, &len))
        return FSX_V3_E_INVALID;
    if (resp != 0) {
        if (resp_cap == 0u || !v3_ptr_valid(resp, resp_cap))
            return FSX_V3_E_INVALID;
    }
    int32_t rc = tops->cat_rpc(cmd, resp, resp_cap, timeout_ms);
    if (rc >= 0 && tops->shared)
        api_radio_cat_cache_update(tops->shared, cmd, len);
    return rc;
}

static int32_t api_scope_rx_enable(uint32_t enabled)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_SCOPE) || !tops ||
        tops->struct_size < offsetof(fsx_tx_host_ops_t, scope_rx_enable) + sizeof(tops->scope_rx_enable) ||
        !tops->scope_rx_enable)
        return FSX_V3_E_UNSUPPORTED;
    return tops->scope_rx_enable(enabled);
}

static int32_t api_scope_rx_read(fsx_v3_scope_frame_t *out)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_SCOPE) || !tops || !tops->shared ||
        !tops->ad_safe || !tops->ad_safe())
        return FSX_V3_E_UNSUPPORTED;
    if (!v3_ptr_valid(out, (uint32_t)sizeof(*out)))
        return FSX_V3_E_INVALID;
    fsx_tx_shared_t *sh = tops->shared;
    const uint32_t rd = V3_LOAD(&sh->scope_rd);
    if (rd == V3_LOAD(&sh->scope_wr))
        return 0;
    const fsx_audio_dma_arena_t *ad = (const fsx_audio_dma_arena_t *)(uintptr_t)FSX_AD_BASE;
    const fsx_scope_slot_t *s = &ad->scope_slots[rd % FSX_SCOPE_SLOTS];
    v3_mem_copy(out, s, (uint32_t)sizeof(*out));
    V3_STORE(&sh->scope_rd, rd + 1u);
    return 1;
}

static void api_scope_stream_info(fsx_v3_scope_info_t *out)
{
    if (!v3_ptr_valid(out, (uint32_t)sizeof(*out)))
        return;
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!tops || !tops->shared) {
        v3_mem_zero(out, (uint32_t)sizeof(*out));
        return;
    }
    fsx_tx_shared_t *sh = tops->shared;
    out->enabled = V3_LOAD(&sh->scope_enabled);
    out->total_frames = V3_LOAD(&sh->scope_total_frames);
    out->dropped_frames = V3_LOAD(&sh->scope_dropped_frames);
    out->avail_slots = V3_LOAD(&sh->scope_wr) - V3_LOAD(&sh->scope_rd);
}

static int32_t api_radio_set_freq_hz(uint8_t vfo, uint64_t hz)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_RADIO_CONTROL) || !tops || !tops->shared ||
        !tops->link_ready || !tops->link_ready() || !tops->send_link_pkt)
        return FSX_V3_E_UNSUPPORTED;
    const uint32_t f32 = v3_clamp_freq_9d(hz);
    if ((vfo & 1u) == 0u)
        tops->shared->vfo_a_hz = f32;
    else
        tops->shared->vfo_b_hz = f32;
    tops->send_link_pkt(FSX_OP_SET_FREQ, vfo & 1u, f32,
                        tops->shared->link_token & FSX_LINK_TOKEN_MASK);
    return FSX_V3_OK;
}

static int32_t api_radio_set_mode(uint8_t vfo, uint8_t mode)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_RADIO_CONTROL) || !tops || !tops->shared ||
        !tops->link_ready || !tops->link_ready() || !tops->send_link_cat6)
        return FSX_V3_E_UNSUPPORTED;
    if ((vfo & 1u) == 0u)
        tops->shared->mode_a_raw = mode;
    else
        tops->shared->mode_b_raw = mode;
    char cmd[6] = { 'M', 'D', (vfo & 1u) ? '1' : '0', (char)v3_fxp_mode_to_cat_char(mode), ';', '\0' };
    tops->send_link_cat6(FSX_OP_SET_MODE, cmd);
    return FSX_V3_OK;
}

static int32_t api_radio_set_filter_hz(uint16_t hz)
{
    static const uint16_t cw_sh_table[19] = {
        500u, 50u, 100u, 150u, 200u, 250u, 300u, 350u, 400u, 450u, 500u,
        600u, 800u, 1200u, 1400u, 1700u, 2000u, 2400u, 3000u
    };
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_RADIO_CONTROL) || !tops || !tops->shared ||
        !tops->link_ready || !tops->link_ready() || !tops->send_link_cat6)
        return FSX_V3_E_UNSUPPORTED;
    fsx_tx_shared_t *sh = tops->shared;
    const uint8_t vfo = sh->active_vfo ? 1u : 0u;
    const uint8_t mode = v3_stock_mode_to_fxp(vfo ? sh->mode_b_raw : sh->mode_a_raw);
    uint32_t idx = 1u;
    if (mode == FSX_V3_MODE_CW_L || mode == FSX_V3_MODE_CW_U) {
        uint32_t best_d = 0xFFFFFFFFu;
        idx = 10u; /* 500 Hz default */
        for (uint32_t i = 1u; i <= 18u; ++i) {
            uint32_t d = (cw_sh_table[i] >= hz) ? (uint32_t)(cw_sh_table[i] - hz)
                                                : (uint32_t)(hz - cw_sh_table[i]);
            if (d < best_d) {
                best_d = d;
                idx = i;
            }
        }
        sh->filter_hz = cw_sh_table[idx];
    } else {
        idx = ((uint32_t)hz + 75u) / 150u;
        if (idx < 1u) idx = 1u;
        if (idx > 23u) idx = 23u;
        sh->filter_hz = hz;
    }
    char cmd[6] = {
        'S', 'H', vfo ? '1' : '0', '0',
        (char)('0' + (idx / 10u)), (char)('0' + (idx % 10u))
    };
    tops->send_link_cat6(FSX_OP_SET_FILTER, cmd);
    return FSX_V3_OK;
}

static int32_t api_radio_set_tx_power_dw(uint16_t deciwatts)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_RADIO_CONTROL) || !tops || !tops->shared ||
        !tops->link_ready || !tops->link_ready() || !tops->send_link_cat6)
        return FSX_V3_E_UNSUPPORTED;
    fsx_tx_shared_t *sh = tops->shared;
    uint32_t maxw = sh->spa_present ? 100u : 10u;
    uint32_t watts = ((uint32_t)deciwatts + 5u) / 10u;
    if (watts < 1u) watts = 1u;
    if (watts > maxw) watts = maxw;
    sh->tx_power_tenths = (uint16_t)(watts * 10u);
    char cmd[6] = {
        'P', 'C', sh->spa_present ? '2' : '1',
        (char)('0' + (watts / 100u) % 10u),
        (char)('0' + (watts / 10u) % 10u),
        (char)('0' + (watts % 10u))
    };
    tops->send_link_cat6(FSX_OP_SET_TX_POWER, cmd);
    return FSX_V3_OK;
}

static int32_t api_radio_set_split_hz(int32_t enabled, uint64_t tx_vfo_hz)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_RADIO_CONTROL) || !tops || !tops->shared ||
        !tops->link_ready || !tops->link_ready() ||
        !tops->send_link_pkt || !tops->send_link_cat6)
        return FSX_V3_E_UNSUPPORTED;
    fsx_tx_shared_t *sh = tops->shared;
    if (enabled) {
        uint32_t f32 = v3_clamp_freq_9d(tx_vfo_hz);
        sh->vfo_b_hz = f32;
        sh->tx_freq_hz = f32;
        sh->split_enabled = 1u;
        tops->send_link_pkt(FSX_OP_SET_FREQ, 1u, f32, 0u);
        tops->send_link_cat6(FSX_OP_SET_SPLIT, "FT1;\0");
    } else {
        sh->split_enabled = 0u;
        sh->tx_freq_hz = sh->vfo_a_hz;
        tops->send_link_cat6(FSX_OP_SET_SPLIT, "FT0;\0");
    }
    return FSX_V3_OK;
}

static int32_t api_tx_available(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_TX) || !tops || !tops->tx_available)
        return 0;
    return tops->tx_available();
}

static int32_t api_tx_start(const fsx_v3_tx_params_t *params, uint32_t *out_token)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_TX) || !tops || !tops->tx_start)
        return FSX_V3_E_UNSUPPORTED;
    if (params && !v3_ptr_valid(params, (uint32_t)sizeof(*params)))
        return FSX_V3_E_INVALID;
    if (out_token && !v3_ptr_valid(out_token, (uint32_t)sizeof(*out_token)))
        return FSX_V3_E_INVALID;
    fsx_v3_tx_params_t clamped;
    if (params) {
        clamped = *params;
    } else {
        v3_mem_zero(&clamped, (uint32_t)sizeof(clamped));
    }
    if (clamped.max_lease_ms == 0u || clamped.max_lease_ms > 30000u)
        clamped.max_lease_ms = 30000u;
    return tops->tx_start(&clamped, out_token);
}

static uint32_t api_tx_space(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_TX) || !tops || !tops->shared)
        return 0u;
    fsx_tx_shared_t *sh = tops->shared;
    uint8_t st = V3_LOAD(&sh->tx_lease_state);
    if (st != FSX_V3_TX_KEYED || V3_LOAD(&sh->tx_closing) || V3_LOAD(&sh->tx_fault))
        return 0u;
    uint32_t used = V3_LOAD(&sh->tx_wr) - V3_LOAD(&sh->tx_rd);
    if (used >= FSX_TX_RING_SLOTS)
        return 0u;
    uint32_t free_16k = (FSX_TX_RING_SLOTS - used) * FSX_TX_SAMPLES - sh->tx_accum_cnt;
    uint32_t rate = sh->sample_rate_hz ? sh->sample_rate_hz : 16000u;
    return (free_16k * rate) / 16000u;
}

static uint32_t api_tx_write(const int16_t *pcm, uint32_t samples)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_TX) || !tops || !tops->shared ||
        !tops->ad_safe || !tops->ad_safe() || !tops->push_tx_pcm_16k ||
        samples == 0u || samples > 0x08000000u ||
        !v3_ptr_valid(pcm, samples * (uint32_t)sizeof(int16_t)))
        return 0u;
    fsx_tx_shared_t *sh = tops->shared;
    if (V3_LOAD(&sh->tx_lease_state) != FSX_V3_TX_KEYED)
        return 0u;
    const uint32_t rate = sh->sample_rate_hz ? sh->sample_rate_hz : 16000u;
    uint32_t max_in = api_tx_space();
    if (max_in == 0u)
        return 0u;
    if (samples > max_in)
        samples = max_in;
    if (rate == 16000u)
        return tops->push_tx_pcm_16k(pcm, samples);

    uint32_t written = 0u;
    if (rate == 8000u) {
        for (; written < samples; ++written) {
            int16_t cur = pcm[written];
            int16_t mid = (int16_t)(((int32_t)sh->tx_prev_samp + (int32_t)cur) >> 1);
            int16_t pair[2] = { mid, cur };
            if (tops->push_tx_pcm_16k(pair, 2u) < 2u)
                break;
            sh->tx_prev_samp = cur;
        }
        return written;
    }

    const uint32_t step = (rate << 12) / 16000u;
    for (; written < samples; ++written) {
        int16_t cur = pcm[written];
        while (sh->resamp_phase_fp < 4096u) {
            int32_t a = sh->tx_prev_samp;
            int32_t b = cur;
            int32_t f = (int32_t)sh->resamp_phase_fp;
            int16_t out_s = (int16_t)(a + (((b - a) * f) >> 12));
            if (tops->push_tx_pcm_16k(&out_s, 1u) < 1u)
                return written;
            sh->resamp_phase_fp += step;
        }
        sh->resamp_phase_fp -= 4096u;
        sh->tx_prev_samp = cur;
    }
    return written;
}

static int32_t api_tx_end(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_TX) || !tops || !tops->tx_end)
        return FSX_V3_E_UNSUPPORTED;
    return tops->tx_end();
}

static void api_tx_abort(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (tops && tops->tx_abort)
        tops->tx_abort();
}

static int32_t api_tx_state(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!tops || !tops->tx_state)
        return FSX_V3_TX_IDLE;
    return tops->tx_state();
}

static int32_t api_tx_fault_reason(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!tops || !tops->tx_fault_reason)
        return FSX_V3_TX_FAULT_NONE;
    return tops->tx_fault_reason();
}

static int32_t api_tx_clear_fault(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_TX) || !tops || !tops->tx_clear_fault)
        return FSX_V3_E_UNSUPPORTED;
    return tops->tx_clear_fault();
}

static void v3_send_cw_wpm(const fsx_tx_host_ops_t *tops, uint8_t wpm)
{
    if (wpm < 4u) wpm = 4u;
    if (wpm > 60u) wpm = 60u;
    tops->shared->cw_wpm = wpm;
    char cmd[6] = { 'K', 'S', '0', (char)('0' + (wpm / 10u)), (char)('0' + (wpm % 10u)), ';' };
    tops->send_link_cat6(FSX_OP_CW_WPM, cmd);
}

static int32_t api_tx_cw_key(int32_t down, uint8_t wpm)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_CW) || !tops || !tops->shared ||
        !tops->link_ready || !tops->link_ready() ||
        !tops->sd_mounted || !tops->sd_mounted() || !tops->send_link_cat6)
        return FSX_V3_E_UNSUPPORTED;
    if (wpm)
        v3_send_cw_wpm(tops, wpm);
    tops->shared->cw_tx_queued = down ? 1u : 0u;
    tops->send_link_cat6(FSX_OP_CW_KEY, down ? "TX1;\0" : "TX0;\0");
    return FSX_V3_OK;
}

static int32_t api_tx_cw_send_text(const char *ascii, uint8_t wpm)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_CW) || !tops || !tops->shared ||
        !tops->link_ready || !tops->link_ready() ||
        !tops->sd_mounted || !tops->sd_mounted() ||
        !tops->send_link_pkt || !tops->send_link_cat6)
        return FSX_V3_E_UNSUPPORTED;
    if (!v3_cstr_valid_nonempty(ascii, 48u))
        return FSX_V3_E_INVALID;
    if (wpm)
        v3_send_cw_wpm(tops, wpm);
    uint32_t len = 0u;
    while (ascii[len] && len < 44u)
        ++len;
    for (uint32_t off = 0u; off < len; off += 4u) {
        uint32_t w = 0u;
        for (uint32_t i = 0u; i < 4u && off + i < len; ++i)
            w |= ((uint32_t)(uint8_t)ascii[off + i]) << (i * 8u);
        tops->send_link_pkt(FSX_OP_CW_CTRL, FSX_CW_SUB_TEXT_CHUNK, w, 0u);
    }
    tops->shared->cw_tx_queued = 1u;
    tops->send_link_pkt(FSX_OP_CW_CTRL, FSX_CW_SUB_TEXT_FLUSH, 0u, 0u);
    return FSX_V3_OK;
}

static void api_tx_cw_abort(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!tops || !tops->shared || !tops->send_link_pkt)
        return;
    tops->shared->cw_tx_queued = 0u;
    tops->send_link_pkt(FSX_OP_CW_CTRL, FSX_CW_SUB_ABORT, 0u, 0u);
}

static int32_t api_tx_swr_open(uint8_t span_idx)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_SWR_SCAN) || !tops || !tops->shared ||
        !tops->link_ready || !tops->link_ready() || !tops->send_link_pkt)
        return FSX_V3_E_UNSUPPORTED;
    for (uint32_t i = 0u; i < 101u; ++i)
        g_swr_latched[i] = 0u;
    tops->shared->swr_span = span_idx & 3u;
    tops->shared->swr_owned = 1u;
    tops->shared->swr_closing = 0u;
    tops->send_link_pkt(FSX_OP_SWR_CTRL, 1u, (uint32_t)(span_idx & 3u), 0u);
    return FSX_V3_OK;
}

static int32_t api_tx_swr_start(uint8_t span_idx)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_SWR_SCAN) || !tops || !tops->shared ||
        !tops->link_ready || !tops->link_ready() ||
        !tops->sd_mounted || !tops->sd_mounted() || !tops->send_link_pkt)
        return FSX_V3_E_UNSUPPORTED;
    for (uint32_t i = 0u; i < 101u; ++i)
        g_swr_latched[i] = 0u;
    tops->shared->swr_span = span_idx & 3u;
    tops->shared->swr_owned = 1u;
    tops->shared->swr_closing = 0u;
    ((volatile uint8_t *)(uintptr_t)V3_STOCK_UI_ADDR)[0x61u] = 0u;
    tops->send_link_pkt(FSX_OP_SWR_CTRL, 2u, (uint32_t)(span_idx & 3u), 0u);
    return FSX_V3_OK;
}

static int32_t api_tx_swr_stop(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!tops || !tops->send_link_pkt)
        return FSX_V3_E_UNSUPPORTED;
    tops->send_link_pkt(FSX_OP_SWR_CTRL, 3u, 0u, 0u);
    return FSX_V3_OK;
}

static int32_t api_tx_swr_close(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!tops || !tops->shared || !tops->send_link_pkt || !tops->utc_now_ms)
        return FSX_V3_E_UNSUPPORTED;
    tops->shared->swr_owned = 0u;
    tops->shared->swr_closing = 1u;
    tops->shared->swr_closing_until_ms = tops->utc_now_ms() + 1000u;
    tops->send_link_pkt(FSX_OP_SWR_CTRL, 0u, 0u, 0u);
    return FSX_V3_OK;
}

static int32_t api_tx_swr_poll(fsx_v3_swr_status_t *out)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!(g_ctx.capabilities & FSX_V3_CAP_SWR_SCAN) || !tops || !tops->shared)
        return FSX_V3_E_UNSUPPORTED;
    if (!v3_ptr_valid(out, (uint32_t)sizeof(*out)))
        return FSX_V3_E_INVALID;
    v3_mem_zero(out, (uint32_t)sizeof(*out));
    fsx_tx_shared_t *sh = tops->shared;
    const volatile uint8_t *sui = (const volatile uint8_t *)(uintptr_t)V3_STOCK_UI_ADDR;
    out->hw_open = (sui[0x6Cu] == 0xEDu) ? 1u : 0u;
    out->span_idx = sh->swr_span;
    out->center_hz = sh->vfo_a_hz ? sh->vfo_a_hz : 14074000ull;

    if (sui[0x5Eu] == 0xFFu && sui[0x5Fu] == 0x53u && sui[0x60u] == 3u &&
        sui[0x61u] <= 2u && sui[0x62u] <= 100u && sui[0x68u] != 0u) {
        const uint8_t state = sui[0x61u];
        const uint8_t point = sui[0x62u];
        const uint8_t err_or_raw = sui[0x69u];
        const uint8_t flags = sui[0x6Au];
        out->state = state;
        out->point = point;
        const uint64_t bcd_hz = v3_decode_swr_bcd_hz(sui + 0x63u);
        if (bcd_hz >= 100000ull)
            out->center_hz = bcd_hz;
        if (flags & 0x04u)
            out->error_code = err_or_raw;
        else if ((flags & 0x02u) && point <= 100u)
            g_swr_latched[point] = (flags & 0x01u) ? v3_raw_swr_to_x100(err_or_raw) : 999u;
    }
    v3_mem_copy(out->vswr_x100, g_swr_latched, (uint32_t)sizeof(out->vswr_x100));
    return FSX_V3_OK;
}

static uint32_t api_utc_now_ms(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    return (tops && tops->utc_now_ms) ? tops->utc_now_ms() : 0u;
}

static uint32_t api_utc_now_us(void)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    return (tops && tops->utc_now_us) ? tops->utc_now_us() : 0u;
}

static int32_t api_utc_get_sync(fsx_v3_time_sync_t *out)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!v3_ptr_valid(out, (uint32_t)sizeof(*out)))
        return FSX_V3_E_INVALID;
    if (!tops || !tops->utc_get_sync)
        return FSX_V3_E_UNSUPPORTED;
    return tops->utc_get_sync(out);
}

static int32_t api_utc_adjust_ms(int32_t delta_ms)
{
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!tops || !tops->utc_adjust_ms)
        return FSX_V3_E_UNSUPPORTED;
    return tops->utc_adjust_ms(delta_ms);
}

static void api_sys_request_exit(void)
{
    g_exit_requested = 1u;
}

static int32_t api_sys_fs_last_error(void)
{
    return g_fs_last_error;
}

static const char *api_sys_fs_error_string(int32_t err)
{
    uint32_t zh = (g_selected_language == FSX_LANG_ZH) ? 1u : 0u;
    switch (err) {
    case FSX_V3_OK:
        return zh ? "正常" : "OK";
    case FSX_V3_E_TOO_MANY_OPEN:
        return zh ? "同时打开的文件过多" : "Too many open files";
    case FSX_V3_E_INVALID:
        return zh ? "参数无效" : "Invalid argument";
    case FSX_V3_E_BUSY:
        return zh ? "文件系统忙" : "File system busy";
    case FSX_V3_E_IO:
    default:
        return zh ? "SD 打开或读写失败" : "SD open or I/O failed";
    }
}

static int32_t close_all_files(void)
{
    int32_t result = FSX_V3_OK;
    for (uint32_t i = 0u; i < V3_MAX_FILES; ++i) {
        if (g_files[i].fp != 0u) {
            fsx_v3_file_t handle = (g_files[i].generation << 8) | (i + 1u);
            if (api_fs_close(handle) != FSX_V3_OK)
                result = FSX_V3_E_IO;
        }
    }
    return result;
}

static int32_t close_all_dirs(void)
{
    int32_t result = FSX_V3_OK;
    for (uint32_t i = 0u; i < V3_MAX_DIRS; ++i) {
        if (g_dirs[i].dp != 0u) {
            fsx_v3_dir_t handle = (g_dirs[i].generation << 8) | (i + 1u);
            if (api_fs_closedir(handle) != FSX_V3_OK)
                result = FSX_V3_E_IO;
        }
    }
    return result;
}

static void populate_context(uint32_t actual_caps)
{
    v3_mem_zero(&g_ctx, (uint32_t)sizeof(g_ctx));

    g_ctx.abi_version = FSX_V3_ABI_VERSION;
    g_ctx.struct_size = sizeof(g_ctx);
    g_ctx.capabilities = actual_caps;
    g_ctx.language = g_selected_language;
    g_ctx.platform_version = FSX_V3_PLATFORM_VERSION;

    g_ctx.gfx.struct_size = sizeof(g_ctx.gfx);
    g_ctx.gfx.version = FSX_V3_API_VERSION;
    g_ctx.gfx.canvas_acquire = api_gfx_canvas;
    g_ctx.gfx.present = api_gfx_present;
    g_ctx.gfx.backbuffer = api_gfx_backbuffer;
    g_ctx.gfx.fill_rect = g_legacy->fill_rect;
    g_ctx.gfx.blit_rect = g_legacy->blit_rect;
    g_ctx.gfx.fill_grad_v = g_legacy->fill_grad_v;
    g_ctx.gfx.fill_rrect_aa = g_legacy->fill_rrect_aa;
    g_ctx.gfx.fill_circle_aa = g_legacy->fill_circle_aa;
    g_ctx.gfx.draw_utf8_scale = g_legacy->draw_utf8_scale;
    g_ctx.gfx.frosted_rrect = g_legacy->frosted_rrect;
    g_ctx.gfx.draw_utf8 = g_legacy->draw_utf8;
    g_ctx.gfx.draw_text_aa = g_legacy->draw_text_aa;
    g_ctx.gfx.measure_text_aa = g_legacy->measure_text_aa;
    g_ctx.gfx.screenshot_request = api_gfx_screenshot;

    g_ctx.fs.struct_size = sizeof(g_ctx.fs);
    g_ctx.fs.version = FSX_V3_API_VERSION;
    g_ctx.fs.open = api_fs_open;
    g_ctx.fs.read = api_fs_read;
    g_ctx.fs.write = api_fs_write;
    g_ctx.fs.seek = api_fs_seek;
    g_ctx.fs.close = api_fs_close;
    g_ctx.fs.mounted = g_legacy->sd_is_mounted;
    g_ctx.fs.opendir = api_fs_opendir;
    g_ctx.fs.readdir = api_fs_readdir;
    g_ctx.fs.closedir = api_fs_closedir;
    g_ctx.fs.mkdir = api_fs_mkdir;
    g_ctx.fs.remove = api_fs_remove;
    g_ctx.fs.rename = api_fs_rename;
    g_ctx.fs.stat = api_fs_stat;
    g_ctx.fs.tell = api_fs_tell;
    g_ctx.fs.reserved[0] = (actual_caps & FSX_V3_CAP_USB_TRANSPORT)
                               ? (void *)(uintptr_t)&g_fs_ext_v1 : 0;

    g_ctx.input.struct_size = sizeof(g_ctx.input);
    g_ctx.input.version = FSX_V3_API_VERSION;
    g_ctx.input.poll_touch = g_legacy->poll_touch;
    g_ctx.input.poll_keys = g_legacy->poll_keys;
    g_ctx.input.pop_key_event = g_legacy->pop_key_event;
    g_ctx.input.poll_encoder = g_legacy->poll_encoder;
    g_ctx.input.encoder_claim = g_legacy->enc_claim;
    g_ctx.input.back_pending = g_legacy->back_pending;
    g_ctx.input.get_touch_diag = g_legacy->get_touch_diag;
    g_ctx.input.set_back_mode = api_input_set_back_mode;
    g_ctx.input.set_key_passthrough = api_input_set_key_passthrough;
    g_ctx.input.beep = api_input_beep;

    g_ctx.time.struct_size = sizeof(g_ctx.time);
    g_ctx.time.version = FSX_V3_API_VERSION;
    g_ctx.time.pmccntr_read = g_legacy->pmccntr_read;
    g_ctx.time.uptime_ticks = g_legacy->get_uptime_ticks;
    g_ctx.time.delay_ticks = api_time_delay_ticks;
    g_ctx.time.rtc_bcd = g_legacy->get_rtc_bcd;
    g_ctx.time.timezone_index = g_legacy->get_tz_index;

    g_ctx.mem.struct_size = sizeof(g_ctx.mem);
    g_ctx.mem.version = FSX_V3_API_VERSION;
    g_ctx.mem.regions = api_mem_regions;
    g_ctx.mem.lease = api_mem_lease;
    g_ctx.mem.release = api_mem_release;
    g_ctx.mem.pool_alloc = g_legacy->pool_alloc;
    g_ctx.mem.pool_avail = g_legacy->pool_avail;

    g_ctx.rtos.struct_size = sizeof(g_ctx.rtos);
    g_ctx.rtos.version = g_rom_tasks_ok ? FSX_V3_API_VERSION : 0u;
    g_ctx.rtos.task_create = api_task_create;
    g_ctx.rtos.task_wait = api_task_wait;
    g_ctx.rtos.task_request_stop = api_task_request_stop;
    g_ctx.rtos.task_should_stop = api_task_should_stop;
    g_ctx.rtos.sem_create = api_rtos_sem_create;
    g_ctx.rtos.sem_delete = api_rtos_sem_delete;
    g_ctx.rtos.sem_wait = api_rtos_sem_wait;
    g_ctx.rtos.sem_signal = api_rtos_sem_signal;
    g_ctx.rtos.flg_create = api_rtos_flg_create;
    g_ctx.rtos.flg_delete = api_rtos_flg_delete;
    g_ctx.rtos.flg_set = api_rtos_flg_set;
    g_ctx.rtos.flg_clear = api_rtos_flg_clear;
    g_ctx.rtos.flg_wait = api_rtos_flg_wait;

    g_ctx.dsp.struct_size = sizeof(g_ctx.dsp);
    g_ctx.dsp.version = 0u;
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    g_ctx.audio.struct_size = sizeof(g_ctx.audio);
    g_ctx.audio.version = (g_legacy->audiocap_arm && g_legacy->audiocap_disarm &&
                           g_legacy->audiocap_status) ? FSX_V3_API_VERSION : 0u;
    g_ctx.audio.arm_rx = g_legacy->audiocap_arm;
    g_ctx.audio.disarm_rx = g_legacy->audiocap_disarm;
    g_ctx.audio.rx_status = g_legacy->audiocap_status;
    g_ctx.audio.set_sample_rate = api_audio_set_sample_rate;
    g_ctx.audio.rx_ring_enable = api_audio_rx_ring_enable;
    g_ctx.audio.rx_read = api_audio_rx_read;
    g_ctx.audio.stream_info = api_audio_stream_info;

    g_ctx.radio.struct_size = sizeof(g_ctx.radio);
    g_ctx.radio.version = g_legacy->get_radio_state ? FSX_V3_API_VERSION : 0u;
    g_ctx.radio.snapshot = api_radio_snapshot;
    g_ctx.radio.get_state_ex = api_radio_get_state_ex;
    g_ctx.radio.set_freq_hz = api_radio_set_freq_hz;
    g_ctx.radio.set_mode = api_radio_set_mode;
    g_ctx.radio.set_filter_hz = api_radio_set_filter_hz;
    g_ctx.radio.set_tx_power_dw = api_radio_set_tx_power_dw;
    g_ctx.radio.set_split_hz = api_radio_set_split_hz;
    g_ctx.radio.cat_rpc = api_radio_cat_rpc;
    g_ctx.radio.get_live_state = api_radio_get_live_state;

    g_ctx.sys.struct_size = sizeof(g_ctx.sys);
    g_ctx.sys.version = FSX_V3_API_VERSION;
    g_ctx.sys.lang = api_sys_lang;
    g_ctx.sys.platform_version = api_sys_platform_version;
    g_ctx.sys.exit_requested = api_sys_exit_requested;
    g_ctx.sys.request_exit = api_sys_request_exit;
    g_ctx.sys.vfp_enabled = api_sys_vfp_enabled;
    g_ctx.sys.vfp_fpsid = api_sys_vfp_fpsid;
    g_ctx.sys.main_msg_count = api_sys_main_msg_count;
    g_ctx.sys.check_canary = api_sys_check_canary;
    g_ctx.sys.exit_reboot = api_sys_exit_reboot;
    g_ctx.sys.memory_info = api_sys_memory_info;
    g_ctx.sys.trusted_diagnostic =
        (g_app_header->flags & FSX_V3_APP_FLAG_TRUSTED_DIAGNOSTIC) != 0u;
    g_ctx.sys.capabilities = actual_caps;
    g_ctx.sys.name_zh = g_app_header->name_zh;
    g_ctx.sys.name_en = g_app_header->name_en;
    g_ctx.sys.summary_zh = g_app_header->summary_zh;
    g_ctx.sys.summary_en = g_app_header->summary_en;
    g_ctx.sys.fs_last_error = api_sys_fs_last_error;
    g_ctx.sys.fs_error_string = api_sys_fs_error_string;

    g_ctx.tx.struct_size = sizeof(g_ctx.tx);
    g_ctx.tx.version = (tops && tops->link_ready && tops->link_ready())
                           ? FSX_V3_TX_API_VERSION : 0u;
    g_ctx.tx.available = api_tx_available;
    g_ctx.tx.start = api_tx_start;
    g_ctx.tx.space = api_tx_space;
    g_ctx.tx.write = api_tx_write;
    g_ctx.tx.end = api_tx_end;
    g_ctx.tx.abort = api_tx_abort;
    g_ctx.tx.state = api_tx_state;
    g_ctx.tx.fault_reason = api_tx_fault_reason;
    g_ctx.tx.cw_key = api_tx_cw_key;
    g_ctx.tx.cw_send_text = api_tx_cw_send_text;
    g_ctx.tx.cw_abort = api_tx_cw_abort;
    g_ctx.tx.swr_open = api_tx_swr_open;
    g_ctx.tx.swr_start = api_tx_swr_start;
    g_ctx.tx.swr_stop = api_tx_swr_stop;
    g_ctx.tx.swr_close = api_tx_swr_close;
    g_ctx.tx.swr_poll = api_tx_swr_poll;
    g_ctx.tx.clear_fault = api_tx_clear_fault;

    g_ctx.utc.struct_size = sizeof(g_ctx.utc);
    g_ctx.utc.version = tops ? FSX_V3_API_VERSION : 0u;
    g_ctx.utc.now_ms = api_utc_now_ms;
    g_ctx.utc.now_us = api_utc_now_us;
    g_ctx.utc.get_utc_sync = api_utc_get_sync;
    g_ctx.utc.adjust_utc_ms = api_utc_adjust_ms;

    g_ctx.scope.struct_size = sizeof(g_ctx.scope);
    g_ctx.scope.version = (tops && (actual_caps & FSX_V3_CAP_SCOPE) != 0u)
                              ? FSX_V3_API_VERSION : 0u;
    g_ctx.scope.rx_enable = api_scope_rx_enable;
    g_ctx.scope.rx_read = api_scope_rx_read;
    g_ctx.scope.stream_info = api_scope_stream_info;
}

static void reset_owner_tables(void)
{
    for (uint32_t i = 0u; i < V3_MAX_FILES; ++i) {
        g_files[i].fp = 0u;
        g_file_meta[i].is_write = 0u;
        g_file_meta[i].norm_path[0] = '\0';
    }
    for (uint32_t i = 0u; i < V3_MAX_DIRS; ++i)
        g_dirs[i].dp = 0u;
    for (uint32_t i = 0u; i < V3_MAX_LEASES; ++i)
        g_leases[i].active = 0u;
    for (uint32_t i = 0u; i < V3_MAX_TASKS; ++i) {
        g_tasks[i].tid = (g_host && g_host->kernel_task_ids) ?
                         g_host->kernel_task_ids[i] : 0;
        g_tasks[i].active = 0u;
        g_tasks[i].running = 0u;
        g_tasks[i].stop_requested = 0u;
        g_tasks[i].fn = 0;
        g_tasks[i].arg = 0;
    }
    int32_t *host_sems = v3_host_sem_ids();
    for (uint32_t i = 0u; i < V3_MAX_SEMS; ++i) {
        g_sems[i].semid = host_sems ? host_sems[i] : 0;
        g_sems[i].active = 0u;
        g_sems[i].waiters = 0u;
    }
    int32_t *host_flgs = v3_host_flg_ids();
    for (uint32_t i = 0u; i < V3_MAX_FLGS; ++i) {
        g_flgs[i].flgid = host_flgs ? host_flgs[i] : 0;
        g_flgs[i].active = 0u;
        g_flgs[i].waiters = 0u;
    }
    for (uint32_t i = 0u; i < 101u; ++i)
        g_swr_latched[i] = 0u;
}

int32_t fsx_v3_module_entry(const fsx_v3_host_t *host, uint32_t app_entry,
                            uint32_t required_caps_low,
                            uint32_t required_caps_high,
                            uint32_t selected_language)
{
    if (!host || host->struct_size < offsetof(fsx_v3_host_t, log_event) || host->abi_version != FSX_V3_ABI_VERSION ||
        !host->legacy || !host->app_header || !host->kernel_task_ids ||
        app_entry < FSX_V3_APP_LOAD_ADDR ||
        app_entry >= FSX_V3_APP_LOAD_ADDR + host->app_footprint ||
        (selected_language != FSX_V3_LANG_ZH && selected_language != FSX_V3_LANG_EN) ||
        !v3_app_header_valid(host, app_entry, required_caps_low,
                             required_caps_high, selected_language))
        return FSX_V3_E_INVALID;

    g_host = host;
    reset_owner_tables();
    g_legacy = host->legacy;
    g_app_header = host->app_header;
    g_selected_language = selected_language;
    g_app_footprint = host->app_footprint;
    g_exit_requested = 0u;
    g_fs_last_error = FSX_V3_OK;
    g_rom_tasks_ok = v3_rom_tasks_compatible();
    g_rom_sync_ok = (g_rom_tasks_ok != 0u && v3_rom_flg_compatible() != 0u) ? 1u : 0u;
    fsx_v3_vfp_state_ptr = (host->struct_size >= offsetof(fsx_v3_host_t, vfp_state) + sizeof(host->vfp_state))
                               ? host->vfp_state : 0;

    uint32_t actual_caps = host->capabilities_low;
    const fsx_tx_host_ops_t *tops = v3_tx_ops();
    if (!tops) {
        actual_caps &= ~(FSX_V3_CAPS_TX_GROUP | FSX_V3_CAP_AUDIO_RING | FSX_V3_CAP_SCOPE | FSX_V3_CAP_USB_TRANSPORT);
    } else {
        if (!tops->link_ready || !tops->link_ready())
            actual_caps &= ~FSX_V3_CAPS_TX_GROUP;
        if (tops->struct_size < offsetof(fsx_tx_host_ops_t, scope_rx_enable) + sizeof(tops->scope_rx_enable) ||
            !tops->scope_rx_enable)
            actual_caps &= ~FSX_V3_CAP_SCOPE;
        if (tops->struct_size < offsetof(fsx_tx_host_ops_t, cat_rpc) + sizeof(tops->cat_rpc) ||
            !tops->cat_rpc)
            actual_caps &= ~FSX_V3_CAP_CAT_RPC;
        if (!fsu_bridge_ready(tops))
            actual_caps &= ~FSX_V3_CAP_USB_TRANSPORT;
    }
    g_transport_claimed = 0u;
    g_fsu_host_poll_divider = 0u;
    int32_t *host_sem = (host->struct_size >= offsetof(fsx_v3_host_t, log_event)) ? host->kernel_sem_id : 0;
    if (g_rom_tasks_ok != 0u && host_sem && *host_sem > 0) {
        g_resource_sem = *host_sem;
    } else if (g_rom_tasks_ok != 0u && g_resource_sem <= 0) {
        v3_sem_params_t sem;
        sem.attr = 0u;
        sem.initial_count = 1;
        sem.max_count = 1;
        sem.name = "fsx-v3-lock";
        g_resource_sem = rom_cre_sem(0u, &sem);
        if (g_resource_sem <= 0) {
            g_rom_tasks_ok = 0u;
            g_rom_sync_ok = 0u;
        } else if (host_sem) {
            *host_sem = g_resource_sem;
        }
    }
    if (g_rom_tasks_ok == 0u)
        actual_caps &= ~FSX_V3_CAP_RTOS_TASKS;
    if (g_rom_sync_ok == 0u)
        actual_caps &= ~FSX_V3_CAP_RTOS_SYNC;
    if (required_caps_high != 0u || (required_caps_low & ~actual_caps) != 0u) {
        fsx_v3_vfp_state_ptr = 0;
        if (!host_sem && g_resource_sem > 0) {
            (void)rom_del_sem((uint32_t)g_resource_sem);
            g_resource_sem = -1;
        }
        return FSX_V3_E_UNSUPPORTED;
    }

    if (g_rom_tasks_ok != 0u && rom_change_priority(0u, 6) != 0) {
        g_rom_tasks_ok = 0u;
        g_rom_sync_ok = 0u;
        actual_caps &= ~(FSX_V3_CAP_RTOS_TASKS | FSX_V3_CAP_RTOS_SYNC);
        if ((required_caps_low & (FSX_V3_CAP_RTOS_TASKS | FSX_V3_CAP_RTOS_SYNC)) != 0u) {
            fsx_v3_vfp_state_ptr = 0;
            if (!host_sem && g_resource_sem > 0) {
                (void)rom_del_sem((uint32_t)g_resource_sem);
                g_resource_sem = -1;
            }
            return FSX_V3_E_UNSUPPORTED;
        }
    }
    populate_context(actual_caps);

    if (g_app_header->font_size != 0u && host->app_file != 0) {
        fsx_v3_font_service_t *font = fsx_v3_get_font_service();
        if (font && font->struct_size >= sizeof(*font) && font->mount_supplement)
            (void)font->mount_supplement(host->app_file, g_app_header->font_offset,
                                         g_app_header->font_size, g_app_header->font_crc32);
    }

    (void)api_input_set_back_mode(FSX_V3_BACK_MODE_EXIT);
    (void)api_input_set_key_passthrough(0u);

    g_app_entry = app_entry;
    g_app_result = FSX_V3_E_INVALID;
    fsx_v3_vfp_call(call_app_main, &g_ctx);
    int32_t app_rc = g_app_result;

    /* Immediately halt any active TX/CW/SWR before waiting up to 5s for worker tasks to join. */
    g_transport_claimed = 0u;
    g_fsu_host_poll_divider = 0u;
    v3_force_stop_all();
    for (uint32_t i = 0u; i < V3_MAX_TASKS; ++i) {
        if (g_tasks[i].active != 0u)
            g_tasks[i].stop_requested = 1u;
    }
    release_all_sync_waiters();
    for (uint32_t i = 0u; i < V3_MAX_TASKS; ++i) {
        if (g_tasks[i].active != 0u) {
            fsx_v3_task_t handle = (g_tasks[i].generation << 8) | (i + 1u);
            if (api_task_wait(handle, V3_TASK_JOIN_MS) != FSX_V3_OK)
                api_sys_exit_reboot();
        }
    }
    /* Clean up app-owned semaphores and event flags strictly AFTER the task join barrier. */
    cleanup_all_sync_objects();
    fsx_v3_vfp_state_ptr = 0;

    v3_force_stop_all();
    (void)api_input_set_back_mode(FSX_V3_BACK_MODE_EXIT);
    (void)api_input_set_key_passthrough(0u);
    fsx_v3_font_service_t *font = fsx_v3_get_font_service();
    if (font && font->unmount_supplement)
        font->unmount_supplement();
    if (close_all_files() != FSX_V3_OK || close_all_dirs() != FSX_V3_OK)
        api_sys_exit_reboot();
    if (fsx_v3_font_lock() == 0) {
        (void)fsx_v3_font_suspend_file_locked();
        fsx_v3_font_unlock();
    }
    if (g_legacy->enc_claim)
        (void)g_legacy->enc_claim(0u);
    for (uint32_t i = 0u; i < V3_MAX_LEASES; ++i)
        g_leases[i].active = 0u;
    /* Keep the semaphore resident: desktop and v1 rendering use this module
       after the v3 app returns, sharing the single glyph-page cache. */
    if (g_rom_tasks_ok != 0u)
        (void)rom_change_priority(0u, 8);
    return app_rc;
}

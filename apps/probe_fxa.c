#include <arm_neon.h>
#include <stdint.h>
#include "fsx_api.h"
#include "fxa_render.h"
#include "probe_norti_abi.h"

#define FXA_LANGUAGE_BITMAP FSX_LANG_BITMAP_BOTH
#define FXA_NAME_ZH "能力探针"
#define FXA_NAME_EN "PROBE"

#define DISPLAY_W 800u
#define DISPLAY_H 480u
#define PMCCNTR_HZ 5879110u
#define PAGE_BYTES 4096u
#define MAX_SAFE_SPANS 32u
#define MAX_SENTINELS 2048u
#define MAX_READONLY_PAGES 2048u
#define MAX_RTOS_TASKS 16u
#define TASK_BOOT_STACK_BYTES 512u
#define TASK_STACK_BYTES 1024u
#define AUDIO_CAPTURE_SAMPLES 48000u
#define FFT_MAX_N 8192u
#define LOG_ROW_BYTES 320u
#define CSV_LOG_CAPACITY (96u * 1024u)
#define TXT_LOG_CAPACITY (4u * 1024u)
#define TXT_LOG_FOOTER_RESERVE 512u

#define FB0_START 0x60000000u
#define FB1_START 0x600BB800u
#define FB2_START 0x60177000u
#define FB3_START 0x60232800u
#define FB4_START 0x602EE000u
#define FB_END   0x603A9800u
#define EXTRA_START 0x600BC000u
#define EXTRA_END   0x60100000u
#define MAIN_VRAM_MIN_START 0x60110000u /* 64 KiB minimum FXP code slot */
#define MAIN_VRAM_MAX_START 0x60160000u /* 384 KiB maximum FXP code slot */
#define MAIN_VRAM_END 0x60217000u
#define AUDIO_DMA_START 0x60217000u
#define AUDIO_DMA_END   0x60232800u /* conservatively include the 0x100-byte tail */
#define B0_START 0x607E8B40u
#define B0_END   0x608A8B40u
#define B1_START 0x608C478Cu
#define B1_RGB_END 0x608D878Cu
#define B1_A8_END 0x608E278Cu
#define B1_FONT_END 0x608F278Cu
#define B1_MODULE_END (B1_FONT_END + 0x00008000u)
#define B1_POOL_END 0x6091C780u
#define B1_STACK_END 0x60924780u
#define B1_END 0x6092478Cu
#define A_TAIL_START 0x609EBE30u
#define A_TAIL_CANARY 0x609FFFF0u
#define A_TAIL_END 0x60A00000u

extern void probe_norti_task_entry(uint32_t slot);
extern char __fxa_start[];
extern char __fxa_bss_end[];

enum {
    ITEM_SAFE_ALL = 0,
    ITEM_MEMORY,
    ITEM_BANDWIDTH,
    ITEM_CACHE_INFO,
    ITEM_CACHE_WB,
    ITEM_RTOS,
    ITEM_DSP,
    ITEM_AUDIO,
    ITEM_EXIT,
    ITEM_COUNT
};

enum {
    STAGE_IDLE_RX = 0,
    STAGE_SIGNAL_RX,
    STAGE_DIALS,
    STAGE_KEYS_TOUCH,
    STAGE_MAIN_LINK,
    STAGE_AUDIO,
    STAGE_COUNT
};

typedef struct {
    uint32_t base;
    uint32_t size;
    uint32_t flags;
    uint32_t kind;
} probe_span_t;

typedef struct {
    uint32_t page;
    uint32_t original[4];
    uint32_t marker[4];
    uint8_t  last_mask;
    uint8_t  active;
    uint8_t  region_kind;
    uint8_t  reserved;
} probe_sentinel_t;

typedef struct {
    uint32_t page;
    uint32_t first;
    uint32_t last;
    uint8_t  last_mask;
    uint8_t  region_kind;
    uint16_t reserved;
} probe_readonly_t;

typedef struct {
    uint32_t base;
    uint32_t size;
    uint32_t flags;
    const char *name;
    uint8_t  writable;
} probe_candidate_t;

typedef struct {
    uint32_t stack_top;
    uint32_t tid;
    uint32_t ready;
    uint32_t done;
    uint32_t run_mode;
    uint32_t target_priority;
    uint32_t iterations;
    uint32_t counter;
    uint32_t stop;
} probe_task_slot_t;

typedef struct {
    uint32_t ttbr0;
    uint32_t cpacr;
    uint32_t l1_600;
    uint32_t l1_601;
    uint32_t l1_602;
    uint32_t fpsid;
    uint32_t mvfr0;
    uint32_t mvfr1;
    uint32_t vfp_access;
    uint32_t neon_regs;
} probe_cpu_info_t;

static const char *const menu_zh[ITEM_COUNT] = {
    "全部安全项", "内存占用与哨兵", "内存带宽", "缓存/MMU 描述符",
    "危险：FB1 写回映射", "危险：NORTi 线程/信号量", "浮点与 DSP 算力",
    "音频采样率与 DMA", "返回"
};
static const char *const menu_en[ITEM_COUNT] = {
    "Run all safe probes", "Memory ownership sentinels", "Memory bandwidth",
    "Cache/MMU descriptors", "DANGER: FB1 write-back map", "DANGER: NORTi tasks/semaphores",
    "Floating point and DSP", "Audio rate and DMA", "Return"
};
static const char *const stage_zh[STAGE_COUNT] = {
    "静默收听", "接收有效信号", "转动主/副拨轮", "按键与触屏",
    "调频率/模式，等待 MAIN 通信", "探针 AUDIOCAP 录音"
};
static const char *const stage_en[STAGE_COUNT] = {
    "RX idle/listening", "RX signal present", "Turn main/sub dials", "Press keys and touch",
    "Change RX frequency/mode for MAIN traffic", "Probe AUDIOCAP recording"
};

static probe_span_t g_safe_spans[MAX_SAFE_SPANS];
static uint32_t g_safe_span_count;
static probe_sentinel_t g_sentinels[MAX_SENTINELS];
static probe_sentinel_t g_sentinel_baseline[MAX_SENTINELS];
static probe_readonly_t g_readonly[MAX_READONLY_PAGES];
static uint32_t g_sentinel_count;
static uint32_t g_sentinel_metadata_crc;
static uint32_t g_sentinel_metadata_corrupt_events;
static uint32_t g_readonly_count;
static uint32_t g_changed_sentinel_pages;
static uint32_t g_changed_readonly_pages;
static uint32_t g_bad_rom_offset;
static uint32_t g_max_bw100;
static uint32_t g_ft8_frame_eq_x100;
static uint32_t g_cw_bandwidth_hz;
static uint32_t g_csv_ok;
static uint32_t g_txt_ok;
static uint32_t g_save_ok;
static uint32_t g_csv_log_used;
static uint32_t g_txt_log_used;
static uint32_t g_csv_log_truncated;
static uint32_t g_txt_log_truncated;
static uint32_t g_csv_trunc_note_written;
static uint32_t g_txt_trunc_note_written;
static uint32_t g_csv_log_dirty;
static uint32_t g_txt_log_dirty;
static uint32_t g_unicorn_safe_test_mode;
static uint32_t g_pmccntr_rtc_ok;
static uint32_t g_pmccntr_hz = PMCCNTR_HZ;

static uint32_t probe_crc32(const uint8_t *data, uint32_t size)
{
    uint32_t crc = 0xFFFFFFFFu;
    for (uint32_t i = 0u; i < size; ++i) {
        crc ^= data[i];
        for (uint32_t bit = 0u; bit < 8u; ++bit)
            crc = (crc >> 1) ^ ((crc & 1u) ? 0xEDB88320u : 0u);
    }
    return ~crc;
}

static void probe_copy_table(uint8_t *dst, const uint8_t *src, uint32_t size)
{
    for (uint32_t i = 0u; i < size; ++i)
        dst[i] = src[i];
}
#ifdef PROBE_OFFLINE_TEST
static char g_csv_log_fallback[160u * 1024u];
static char *g_csv_log_buffer = g_csv_log_fallback;
static uint32_t g_csv_log_capacity = sizeof(g_csv_log_fallback);
#else
static char *g_csv_log_buffer;
static uint32_t g_csv_log_capacity;
#endif
static char g_txt_log_buffer[TXT_LOG_CAPACITY];
static char g_csv_path[48];
static char g_txt_path[48];
static char g_summary[128] = "等待选择测试项 / Select a probe";
static char g_save_error[96];
static uint32_t g_ui_language = FSX_LANG_EN;
#ifdef PROBE_OFFLINE_TEST
static int32_t v3_bridge_fs_last_error(void) { return 0; }
static const char *v3_bridge_fs_error_string(int32_t err) { (void)err; return 0; }
#else
extern int32_t v3_bridge_fs_last_error(void);
extern const char *v3_bridge_fs_error_string(int32_t err);
#endif
static volatile uint32_t g_task_ready_sem;
static volatile uint32_t g_task_start_sem;
static volatile uint32_t g_task_done_sem;
static volatile uint32_t g_task_stop_sem;
static volatile uint32_t g_task_cycle_count;
static volatile probe_task_slot_t g_tasks[MAX_RTOS_TASKS];
static uint8_t g_task_boot_stacks[MAX_RTOS_TASKS][TASK_BOOT_STACK_BYTES] __attribute__((aligned(8)));
static uint8_t g_task_stacks[MAX_RTOS_TASKS][TASK_STACK_BYTES] __attribute__((aligned(8)));
static int16_t g_audio_buffer[AUDIO_CAPTURE_SAMPLES] __attribute__((aligned(16)));
static float g_fft_real[FFT_MAX_N] __attribute__((aligned(16)));
static float g_fft_imag[FFT_MAX_N] __attribute__((aligned(16)));
static float g_fft_input[FFT_MAX_N] __attribute__((aligned(16)));
static float g_fft_tw_re[FFT_MAX_N / 2u] __attribute__((aligned(16)));
static float g_fft_tw_im[FFT_MAX_N / 2u] __attribute__((aligned(16)));
static int16_t g_q15_real[FFT_MAX_N] __attribute__((aligned(16)));
static int16_t g_q15_imag[FFT_MAX_N] __attribute__((aligned(16)));
static int16_t g_q15_tw_re[FFT_MAX_N / 2u] __attribute__((aligned(16)));
static int16_t g_q15_tw_im[FFT_MAX_N / 2u] __attribute__((aligned(16)));
static uint32_t g_wb_l2_601[256] __attribute__((aligned(1024)));

static inline uint32_t u32_div(uint32_t num, uint32_t den)
{
    uint32_t q = 0u, bit = 1u;
    if (den == 0u) return 0u;
    while ((den << 1) > den && (den << 1) <= num) {
        den <<= 1;
        bit <<= 1;
    }
    while (bit != 0u) {
        if (num >= den) { num -= den; q |= bit; }
        den >>= 1;
        bit >>= 1;
    }
    return q;
}

/* The flat FXA link intentionally has no C runtime; provide the ARM EABI
 * integer and memory helpers used by ordinary expressions in this diagnostic. */
void __aeabi_memclr(void *dst, uint32_t n)
{
    volatile uint8_t *p = (volatile uint8_t *)dst;
    for (uint32_t i = 0u; i < n; ++i)
        p[i] = 0u;
}

void __aeabi_memclr4(void *dst, uint32_t n)
{
    __aeabi_memclr(dst, n);
}

void __aeabi_memclr8(void *dst, uint32_t n)
{
    __aeabi_memclr(dst, n);
}

uint32_t __aeabi_uidiv(uint32_t num, uint32_t den)
{
    return u32_div(num, den);
}

uint64_t __aeabi_uidivmod(uint32_t num, uint32_t den)
{
    uint32_t quotient = u32_div(num, den);
    uint32_t remainder = den ? num - quotient * den : num;
    return ((uint64_t)remainder << 32) | quotient;
}

uint64_t __aeabi_llsr(uint64_t value, uint32_t shift)
{
    union { uint64_t value; uint32_t words[2]; } in, out;
    in.value = value;
    if (shift >= 64u) { out.words[0] = 0u; out.words[1] = 0u; }
    else if (shift == 0u) { out.value = value; }
    else if (shift >= 32u) {
        out.words[0] = in.words[1] >> (shift - 32u);
        out.words[1] = 0u;
    } else {
        out.words[0] = (in.words[0] >> shift) | (in.words[1] << (32u - shift));
        out.words[1] = in.words[1] >> shift;
    }
    return out.value;
}

uint64_t __aeabi_llsl(uint64_t value, uint32_t shift)
{
    union { uint64_t value; uint32_t words[2]; } in, out;
    in.value = value;
    if (shift >= 64u) { out.words[0] = 0u; out.words[1] = 0u; }
    else if (shift == 0u) { out.value = value; }
    else if (shift >= 32u) {
        out.words[0] = 0u;
        out.words[1] = in.words[0] << (shift - 32u);
    } else {
        out.words[0] = in.words[0] << shift;
        out.words[1] = (in.words[1] << shift) | (in.words[0] >> (32u - shift));
    }
    return out.value;
}

static uint64_t u64_div_u32(uint64_t num, uint32_t den)
{
    uint64_t quotient = 0u, rem = 0u;
    if (den == 0u) return 0u;
    for (int32_t bit = 63; bit >= 0; --bit) {
        rem = (rem << 1) | ((num >> (uint32_t)bit) & 1u);
        if (rem >= den) {
            rem -= den;
            quotient |= ((uint64_t)1u << (uint32_t)bit);
        }
    }
    return quotient;
}

static void append_char(char *dst, uint32_t cap, uint32_t *n, char c)
{
    if (*n + 1u >= cap) return;
    dst[(*n)++] = c;
    dst[*n] = '\0';
}

static void append_text(char *dst, uint32_t cap, uint32_t *n, const char *s)
{
    if (!s) return;
    while (*s) append_char(dst, cap, n, *s++);
}

static void append_u32(char *dst, uint32_t cap, uint32_t *n, uint32_t value)
{
    char digits[10];
    uint32_t used = 0u;
    do {
        uint32_t q = u32_div(value, 10u);
        digits[used++] = (char)('0' + (value - q * 10u));
        value = q;
    } while (value && used < sizeof(digits));
    while (used) append_char(dst, cap, n, digits[--used]);
}

static void append_u64(char *dst, uint32_t cap, uint32_t *n, uint64_t value)
{
    char digits[20];
    uint32_t used = 0u;
    do {
        uint64_t q = u64_div_u32(value, 10u);
        digits[used++] = (char)('0' + (uint32_t)(value - q * 10u));
        value = q;
    } while (value && used < sizeof(digits));
    while (used) append_char(dst, cap, n, digits[--used]);
}

static void append_hex32(char *dst, uint32_t cap, uint32_t *n, uint32_t value)
{
    static const char hex[] = "0123456789ABCDEF";
    append_text(dst, cap, n, "0x");
    for (int32_t shift = 28; shift >= 0; shift -= 4)
        append_char(dst, cap, n, hex[(value >> (uint32_t)shift) & 15u]);
}

static uint32_t append_log_buffer(char *dst, uint32_t capacity, uint32_t *used,
                                  uint32_t limit, uint32_t *truncated,
                                  const char *src, uint32_t length,
                                  uint32_t append_after_truncation)
{
    if (!dst || !used || !truncated || (!src && length != 0u)) return 0u;
    if (*truncated && !append_after_truncation) return 0u;
    if (limit > capacity) limit = capacity;
    if (*used > limit || length > limit - *used) {
        *truncated = 1u;
        return 0u;
    }
    for (uint32_t i = 0u; i < length; ++i)
        dst[*used + i] = src[i];
    *used += length;
    return length != 0u;
}

static void write_csv_bytes(const char *s, uint32_t n)
{
    if (!g_csv_ok || n == 0u) return;
    if (append_log_buffer(g_csv_log_buffer, g_csv_log_capacity, &g_csv_log_used,
                          g_csv_log_capacity, &g_csv_log_truncated, s, n, 0u))
        g_csv_log_dirty = 1u;
}

static void write_txt_bytes(const char *s, uint32_t n)
{
    if (!g_txt_ok || n == 0u) return;
    if (append_log_buffer(g_txt_log_buffer, sizeof(g_txt_log_buffer), &g_txt_log_used,
                          sizeof(g_txt_log_buffer) - TXT_LOG_FOOTER_RESERVE,
                          &g_txt_log_truncated, s, n, 0u))
        g_txt_log_dirty = 1u;
}

static void write_txt_footer(const char *s)
{
    uint32_t n = 0u;
    char line[LOG_ROW_BYTES];
    line[0] = '\0';
    append_text(line, sizeof(line), &n, s);
    append_text(line, sizeof(line), &n, "\r\n");
    if (append_log_buffer(g_txt_log_buffer, sizeof(g_txt_log_buffer), &g_txt_log_used,
                          sizeof(g_txt_log_buffer), &g_txt_log_truncated,
                          line, n, 1u))
        g_txt_log_dirty = 1u;
}

static void append_log_truncation_notes(void)
{
    if (g_csv_log_truncated && !g_csv_trunc_note_written) {
        write_txt_footer("TRUNCATED: CSV log buffer full; later records omitted.");
        g_csv_trunc_note_written = 1u;
    }
    if (g_txt_log_truncated && !g_txt_trunc_note_written) {
        write_txt_footer("TRUNCATED: TXT buffer full; later text omitted.");
        g_txt_trunc_note_written = 1u;
    }
}

static void set_save_error(const char *msg)
{
    uint32_t n = 0u;
    g_save_error[0] = '\0';
    if (msg)
        append_text(g_save_error, sizeof(g_save_error), &n, msg);
}

static void flush_log_file(const fsx_api_t *api, const char *path,
                           const char *buffer, uint32_t length,
                           uint32_t *dirty, uint32_t *ok)
{
    if (!ok || !*ok || !dirty || !*dirty) return;
    if (!api || !api->sd_fopen || !api->sd_fwrite || !api->sd_fclose) {
        set_save_error(g_ui_language == FSX_LANG_ZH ? "保存失败：缺少 SD 文件接口" : "Save failed: missing SD file API");
        *ok = 0u;
        return;
    }
    void *fp = api->sd_fopen(path, "wb");
    if (!fp) {
        int32_t fs_err = v3_bridge_fs_last_error();
        const char *reason = (fs_err == -9) ? v3_bridge_fs_error_string(fs_err) : 0;
        if (reason && reason[0] != '\0') {
            char msg[96];
            uint32_t n = 0u;
            msg[0] = '\0';
            append_text(msg, sizeof(msg), &n, g_ui_language == FSX_LANG_ZH ? "保存失败：" : "Save failed: ");
            append_text(msg, sizeof(msg), &n, reason);
            set_save_error(msg);
        } else {
            set_save_error(g_ui_language == FSX_LANG_ZH ? "保存失败：wb 打开失败，请检查 PROBE 目录" : "Save failed: wb open failed (check PROBE dir)");
        }
        *ok = 0u;
        return;
    }
    uint32_t wrote = (length == 0u) ? 0u : api->sd_fwrite(buffer, 1u, length, fp);
    int32_t closed = api->sd_fclose(fp);
    if (wrote != length) {
        set_save_error(g_ui_language == FSX_LANG_ZH ? "保存失败：SD 写入不完整" : "Save failed: incomplete SD write");
        *ok = 0u;
    } else if (closed != 0) {
        set_save_error(g_ui_language == FSX_LANG_ZH ? "保存失败：SD 关闭失败" : "Save failed: SD close failed");
        *ok = 0u;
    } else {
        *dirty = 0u;
    }
}

static uint32_t parse_log_basename(const char *name, uint32_t *sequence)
{
    uint32_t value = 0u;
    if (!name || !sequence || (name[0] != 'P' && name[0] != 'p')) return 0u;
    for (uint32_t i = 1u; i <= 4u; ++i) {
        if (name[i] < '0' || name[i] > '9') return 0u;
        value = value * 10u + (uint32_t)(name[i] - '0');
    }
    if (name[5] != '.' || name[6] == '\0' || name[7] == '\0' ||
        name[8] == '\0' || name[9] != '\0') return 0u;
    *sequence = value;
    return 1u;
}

static uint32_t next_log_sequence(const fsx_api_t *api, uint32_t *sequence)
{
    static const char dir_path[] = "I:\\FTX-1\\APP\\PROBE";
    if (!api || !api->sd_opendir || !api->sd_readdir || !api->sd_closedir || !sequence)
        return 0u;
    void *dp = api->sd_opendir(dir_path);
    if (!dp)
        return 0u;
    uint32_t max_seq = 0u;
    for (;;) {
        void *ent = api->sd_readdir(dp);
        if (!ent)
            break;
        if (ent == (void *)(uintptr_t)-1) {
            (void)api->sd_closedir(dp);
            return 0u;
        }
        uint32_t raw_ptr = *(const uint32_t *)ent;
        if (raw_ptr != 0u) {
            uint8_t attr = *(const uint8_t *)(uintptr_t)(raw_ptr + 0x0Bu);
            if ((attr & 0x18u) != 0u)
                continue;
        }
        const char *fname = (const char *)((const uint8_t *)ent + 0x0Au);
        uint32_t seq = 0u;
        if (parse_log_basename(fname, &seq) && seq > max_seq)
            max_seq = seq;
    }
    if (api->sd_closedir(dp) != 0 || max_seq >= 9999u)
        return 0u;
    *sequence = max_seq + 1u;
    return 1u;
}

static void append_4d(char *dst, uint32_t cap, uint32_t *n, uint32_t value)
{
    append_char(dst, cap, n, (char)('0' + ((value / 1000u) % 10u)));
    append_char(dst, cap, n, (char)('0' + ((value / 100u) % 10u)));
    append_char(dst, cap, n, (char)('0' + ((value / 10u) % 10u)));
    append_char(dst, cap, n, (char)('0' + (value % 10u)));
}

static void log_txt(const fsx_api_t *api, const char *s)
{
    (void)api;
    uint32_t n = 0u;
    char line[LOG_ROW_BYTES];
    line[0] = '\0';
    append_text(line, sizeof(line), &n, s);
    append_char(line, sizeof(line), &n, '\r');
    append_char(line, sizeof(line), &n, '\n');
    write_txt_bytes(line, n);
}

static void log_row(const fsx_api_t *api, const char *event, const char *stage,
                    const char *region, uint32_t address, uint32_t size,
                    uint32_t flags, uint32_t cycles, uint32_t value,
                    const char *detail)
{
    char row[LOG_ROW_BYTES];
    uint32_t n = 0u;
    row[0] = '\0';
    append_u32(row, sizeof(row), &n, api->get_uptime_ticks ? api->get_uptime_ticks() : 0u);
    append_char(row, sizeof(row), &n, ','); append_text(row, sizeof(row), &n, event);
    append_char(row, sizeof(row), &n, ','); append_text(row, sizeof(row), &n, stage);
    append_char(row, sizeof(row), &n, ','); append_text(row, sizeof(row), &n, region);
    append_char(row, sizeof(row), &n, ','); append_hex32(row, sizeof(row), &n, address);
    append_char(row, sizeof(row), &n, ','); append_u32(row, sizeof(row), &n, size);
    append_char(row, sizeof(row), &n, ','); append_hex32(row, sizeof(row), &n, flags);
    append_char(row, sizeof(row), &n, ','); append_u32(row, sizeof(row), &n, cycles);
    append_char(row, sizeof(row), &n, ','); append_u32(row, sizeof(row), &n, value);
    append_char(row, sizeof(row), &n, ','); append_text(row, sizeof(row), &n, detail);
    append_text(row, sizeof(row), &n, "\r\n");
    write_csv_bytes(row, n);
}

static void flush_pending_logs(const fsx_api_t *api)
{
    flush_log_file(api, g_csv_path, g_csv_log_buffer, g_csv_log_used,
                   &g_csv_log_dirty, &g_csv_ok);
    append_log_truncation_notes();
    flush_log_file(api, g_txt_path, g_txt_log_buffer, g_txt_log_used,
                   &g_txt_log_dirty, &g_txt_ok);
}

static uint32_t build_log_paths(uint32_t sequence)
{
    uint32_t n_csv = 0u, n_txt = 0u;
    g_csv_path[0] = '\0';
    g_txt_path[0] = '\0';
    append_text(g_csv_path, sizeof(g_csv_path), &n_csv, "I:\\FTX-1\\APP\\PROBE\\P");
    append_text(g_txt_path, sizeof(g_txt_path), &n_txt, "I:\\FTX-1\\APP\\PROBE\\P");
    append_4d(g_csv_path, sizeof(g_csv_path), &n_csv, sequence);
    append_4d(g_txt_path, sizeof(g_txt_path), &n_txt, sequence);
    append_text(g_csv_path, sizeof(g_csv_path), &n_csv, ".CSV");
    append_text(g_txt_path, sizeof(g_txt_path), &n_txt, ".TXT");
    return n_csv < sizeof(g_csv_path) && n_txt < sizeof(g_txt_path);
}

static uint32_t bcd_to_u32(uint8_t v)
{
    return (uint32_t)((v >> 4) * 10u + (v & 15u));
}

static uint32_t rtc_seconds_of_day(const uint8_t bcd[7])
{
    return bcd_to_u32(bcd[4]) * 3600u + bcd_to_u32(bcd[5]) * 60u + bcd_to_u32(bcd[6]);
}

static uint32_t measure_pmccntr_hz(const fsx_api_t *api, uint32_t *out_measured_ok,
                                   uint32_t *out_elapsed_sec, uint32_t *out_cycles,
                                   const char **out_reason)
{
    if (out_measured_ok) *out_measured_ok = 0u;
    if (out_elapsed_sec) *out_elapsed_sec = 0u;
    if (out_cycles) *out_cycles = 0u;
    if (!api || !api->pmccntr_read) {
        if (out_reason) *out_reason = "pmccntr_read unavailable";
        return PMCCNTR_HZ;
    }
    if (g_unicorn_safe_test_mode) {
        if (out_reason) *out_reason = "unicorn safe test mode";
        return PMCCNTR_HZ;
    }
    if (!api->get_rtc_bcd) {
        if (out_reason) *out_reason = "get_rtc_bcd unavailable";
        return PMCCNTR_HZ;
    }
    uint8_t before_bcd[7], after_bcd[7];
    if (!api->get_rtc_bcd(before_bcd)) {
        if (out_reason) *out_reason = "get_rtc_bcd returned 0";
        return PMCCNTR_HZ;
    }
    if (!api->delay_ticks) {
        if (out_reason) *out_reason = "delay_ticks unavailable";
        return PMCCNTR_HZ;
    }
    uint32_t before_sec = rtc_seconds_of_day(before_bcd);
    uint32_t before_cycles = api->pmccntr_read();
    uint32_t elapsed_sec = 0u;
    for (uint32_t guard = 0u; guard < 700u && elapsed_sec < 3u; ++guard) {
        api->delay_ticks(1);
        if (api->get_rtc_bcd(after_bcd)) {
            uint32_t now_sec = rtc_seconds_of_day(after_bcd);
            elapsed_sec = now_sec >= before_sec ? now_sec - before_sec : 86400u - before_sec + now_sec;
        }
    }
    uint32_t cycles = api->pmccntr_read() - before_cycles;
    if (out_elapsed_sec) *out_elapsed_sec = elapsed_sec;
    if (out_cycles) *out_cycles = cycles;
    if (elapsed_sec < 2u || cycles == 0u) {
        if (out_reason) *out_reason = "RTC elapsed < 2s or cycles == 0";
        return PMCCNTR_HZ;
    }
    if (out_measured_ok) *out_measured_ok = 1u;
    if (out_reason) *out_reason = "ok";
    return (cycles + elapsed_sec / 2u) / elapsed_sec;
}

static void probe_log_begin(const fsx_api_t *api, const char *item_name)
{
    static const char csv_header[] = "uptime_ticks,event,stage,region,address,size_bytes,flags,cycles,value,detail\r\n";
    uint32_t sequence = 0u;
    g_csv_ok = 0u; g_txt_ok = 0u; g_save_ok = 0u;
    g_save_error[0] = '\0';
    g_csv_log_used = 0u; g_txt_log_used = 0u;
    g_csv_log_truncated = 0u; g_txt_log_truncated = 0u;
    g_csv_trunc_note_written = 0u; g_txt_trunc_note_written = 0u;
    g_csv_log_dirty = 0u; g_txt_log_dirty = 0u;
    if (!g_csv_log_buffer || g_csv_log_capacity == 0u) {
        const char *msg = (g_ui_language == FSX_LANG_ZH)
            ? "保存失败：CSV 缓冲未分配"
            : "Save failed: CSV buffer unavailable";
        set_save_error(msg);
        g_summary[0] = '\0';
        uint32_t n = 0u; append_text(g_summary, sizeof(g_summary), &n, msg);
        return;
    }
    if (!api || !api->sd_is_mounted || !api->sd_is_mounted() || !api->sd_fopen ||
        !api->sd_fwrite || !api->sd_fclose) {
        const char *msg = (g_ui_language == FSX_LANG_ZH)
            ? "保存失败：SD 未挂载或无文件接口"
            : "Save failed: SD not mounted";
        set_save_error(msg);
        g_summary[0] = '\0';
        uint32_t n = 0u; append_text(g_summary, sizeof(g_summary), &n, msg);
        return;
    }
    if (!api->sd_opendir || !api->sd_readdir || !api->sd_closedir) {
        const char *msg = (g_ui_language == FSX_LANG_ZH)
            ? "保存失败：缺少目录枚举接口"
            : "Save failed: missing dir API";
        set_save_error(msg);
        g_summary[0] = '\0';
        uint32_t n = 0u; append_text(g_summary, sizeof(g_summary), &n, msg);
        return;
    }
    if (!next_log_sequence(api, &sequence) || !build_log_paths(sequence)) {
        const char *msg = (g_ui_language == FSX_LANG_ZH)
            ? "保存失败：读取 PROBE 目录失败或已满"
            : "Save failed: PROBE dir read error";
        set_save_error(msg);
        g_summary[0] = '\0';
        uint32_t n = 0u; append_text(g_summary, sizeof(g_summary), &n, msg);
        return;
    }
    g_csv_ok = 1u;
    g_txt_ok = 1u;
    write_csv_bytes(csv_header, sizeof(csv_header) - 1u);
    log_txt(api, "FTX-1 PROBE / capability diagnostic");
    uint32_t rtc_ok = 0u, rtc_elapsed = 0u, rtc_cycles = 0u;
    const char *rtc_reason = "unknown";
    g_pmccntr_hz = measure_pmccntr_hz(api, &rtc_ok, &rtc_elapsed, &rtc_cycles, &rtc_reason);
    g_pmccntr_rtc_ok = rtc_ok;
    char rate_text[128];
    uint32_t rate_len = 0u;
    if (rtc_ok != 0u) {
        append_text(rate_text, sizeof(rate_text), &rate_len, "PMCCNTR measured Hz=");
        append_u32(rate_text, sizeof(rate_text), &rate_len, g_pmccntr_hz);
        append_text(rate_text, sizeof(rate_text), &rate_len, " (RTC ");
        append_u32(rate_text, sizeof(rate_text), &rate_len, rtc_elapsed);
        append_text(rate_text, sizeof(rate_text), &rate_len, "-second window)");
        log_txt(api, rate_text);
        log_row(api, "pmccntr_rate_rtc", "measure", "RTC", 0u, rtc_elapsed, 1u,
                rtc_cycles, g_pmccntr_hz, "PMCCNTR Hz measured via RTC window");
    } else {
        append_text(rate_text, sizeof(rate_text), &rate_len, "RTC 测量失败，使用常数 ");
        append_u32(rate_text, sizeof(rate_text), &rate_len, g_pmccntr_hz);
        append_text(rate_text, sizeof(rate_text), &rate_len, " (");
        append_text(rate_text, sizeof(rate_text), &rate_len, rtc_reason);
        append_text(rate_text, sizeof(rate_text), &rate_len, ")");
        log_txt(api, rate_text);
        log_row(api, "pmccntr_rate_rtc", "fallback", "RTC", 0u, rtc_elapsed, 0u,
                rtc_cycles, g_pmccntr_hz, rtc_reason);
    }
    log_txt(api, "No TX, NOR, DSP, NVM or EEPROM writes are performed.");
    log_txt(api, "Per-event rows are in the CSV; this TXT contains the run summary.");
    log_txt(api, g_csv_path);
    log_txt(api, g_txt_path);
    log_txt(api, item_name);
    log_txt(api, "Measurements apply to this session; unchanged pages do not prove permanent vacancy.");
    flush_pending_logs(api);
    if (!g_csv_ok || !g_txt_ok) {
        g_csv_ok = 0u;
        g_txt_ok = 0u;
        if (g_save_error[0] == '\0') {
            set_save_error(g_ui_language == FSX_LANG_ZH
                           ? "保存失败：请检查 PROBE 目录与写权限"
                           : "Save failed: check PROBE dir/write access");
        }
        g_summary[0] = '\0';
        uint32_t n = 0u; append_text(g_summary, sizeof(g_summary), &n, g_save_error);
    }
}

static void probe_log_end(const fsx_api_t *api, const char *item_name)
{
    if (g_csv_ok && g_txt_ok) {
        flush_log_file(api, g_csv_path, g_csv_log_buffer, g_csv_log_used,
                       &g_csv_log_dirty, &g_csv_ok);
        write_txt_footer(item_name);
        write_txt_footer("Run summary:");
        write_txt_footer(g_summary);
        write_txt_footer(g_csv_ok ? "CSV buffer was rewritten with wb and closed." : "CSV write or close failed.");
        write_txt_footer(g_txt_ok ? "TXT buffer was rewritten with wb and closed." : "TXT write or close failed.");
        flush_pending_logs(api);
    }
    g_save_ok = (g_csv_ok && g_txt_ok) ? 1u : 0u;
    if (g_save_ok) {
        uint32_t n = 0u;
        while (n + 1u < sizeof(g_summary) && g_summary[n]) ++n;
        append_text(g_summary, sizeof(g_summary), &n, " | SD files saved");
    } else {
        if (g_save_error[0] == '\0') {
            set_save_error(g_ui_language == FSX_LANG_ZH
                           ? "保存失败：SD 写入或关闭失败"
                           : "Save failed: SD write/close failed");
        }
        g_summary[0] = '\0';
        uint32_t n = 0u;
        append_text(g_summary, sizeof(g_summary), &n, g_save_error);
    }
}

static void set_summary(const char *s)
{
    uint32_t n = 0u;
    g_summary[0] = '\0';
    append_text(g_summary, sizeof(g_summary), &n, s);
}

static void set_summary_two(const char *label1, uint32_t value1,
                            const char *label2, uint32_t value2,
                            const char *suffix)
{
    uint32_t n = 0u;
    g_summary[0] = '\0';
    append_text(g_summary, sizeof(g_summary), &n, label1);
    append_u32(g_summary, sizeof(g_summary), &n, value1);
    append_text(g_summary, sizeof(g_summary), &n, label2);
    append_u32(g_summary, sizeof(g_summary), &n, value2);
    append_text(g_summary, sizeof(g_summary), &n, suffix);
}

static void set_summary_hex(const char *label, uint32_t value)
{
    uint32_t n = 0u;
    g_summary[0] = '\0';
    append_text(g_summary, sizeof(g_summary), &n, label);
    append_hex32(g_summary, sizeof(g_summary), &n, value);
}

static void draw_text(const fsx_api_t *api, uint32_t fb, int32_t x, int32_t y,
                      const char *s, uint16_t color, uint32_t size)
{
    if (api->draw_text_aa) api->draw_text_aa(fb, x, y, s, color, size);
    else if (api->draw_utf8) api->draw_utf8(fb, (uint32_t)x, (uint32_t)y, s, color);
}

static uint32_t item_y(uint32_t index)
{
    return 84u + index * 37u;
}

static int32_t menu_item_from_touch(int32_t x, int32_t y)
{
    if (x < 8 || x >= 792 || y < 82 || y >= 82 + (int32_t)ITEM_COUNT * 37)
        return -1;
    int32_t row = (y - 82) / 37;
    return (row >= 0 && row < ITEM_COUNT) ? row : -1;
}

static void draw_menu_box(const fsx_api_t *api, uint32_t fb, uint32_t row_y, uint32_t h,
                          uint16_t bg, uint16_t border, uint16_t fill, uint32_t selected_bar)
{
    if (!api->fill_rect) return;
    api->fill_rect(fb, 0u, row_y, DISPLAY_W, 2u, bg);
    uint32_t box_y = row_y + 2u;
    uint32_t box_h = h - 4u;
    api->fill_rect(fb, 0u, box_y, 18u, box_h, bg);
    api->fill_rect(fb, 782u, box_y, 18u, box_h, bg);
    api->fill_rect(fb, 0u, box_y + box_h, DISPLAY_W, 2u, bg);

    api->fill_rect(fb, 18u, box_y, 764u, 1u, border);
    api->fill_rect(fb, 18u, box_y + box_h - 1u, 764u, 1u, border);
    api->fill_rect(fb, 18u, box_y + 1u, 1u, box_h - 2u, border);
    api->fill_rect(fb, 781u, box_y + 1u, 1u, box_h - 2u, border);
    if (selected_bar) {
        api->fill_rect(fb, 19u, box_y + 1u, 5u, box_h - 2u, 0xFFE0u);
        api->fill_rect(fb, 24u, box_y + 1u, 757u, box_h - 2u, fill);
    } else {
        api->fill_rect(fb, 19u, box_y + 1u, 762u, box_h - 2u, fill);
    }
}

static void draw_menu(const fsx_api_t *api, int32_t selected, const char *status)
{
    const char *const *labels = (g_ui_language == FSX_LANG_ZH) ? menu_zh : menu_en;
    uint32_t fb = api->get_back_fb ? api->get_back_fb() : 0u;
    if (!fb) return;
    const uint16_t bg = 0x0C84u;
    if (api->fill_grad_v) api->fill_grad_v(fb, 0u, 0u, DISPLAY_W, 80u, 0x0843u, bg);
    else if (api->fill_rect) api->fill_rect(fb, 0u, 0u, DISPLAY_W, 80u, 0x0843u);
    if (api->fill_rect) api->fill_rect(fb, 0u, 80u, DISPLAY_W, 2u, 0x294Bu);
    draw_text(api, fb, 26, 16, g_ui_language == FSX_LANG_ZH ? "FTX-1 能力探针" : "FTX-1 Capability Probe", 0xFFFFu, FXF_SIZE_MEDIUM);
    draw_text(api, fb, 27, 42, g_ui_language == FSX_LANG_ZH ? "旋钮选择 · 点击运行 · BACK 返回" : "Dial to select · Tap to run · BACK returns", 0xBDF7u, FXF_SIZE_SMALL);
    for (uint32_t i = 0u; i < ITEM_COUNT; ++i) {
        uint32_t row_y = 82u + i * 37u;
        uint32_t is_sel = ((int32_t)i == selected) ? 1u : 0u;
        uint16_t border = is_sel ? 0xFFE0u : 0x4B30u;
        uint16_t fill = is_sel ? 0x1A8Bu : 0x1106u;
        draw_menu_box(api, fb, row_y, 37u, bg, border, fill, is_sel);
        draw_text(api, fb, 34, (int32_t)row_y + 8, labels[i],
                  is_sel ? 0xFFFFu : 0xE73Cu, FXF_SIZE_SMALL);
    }
    if (api->fill_rect) {
        api->fill_rect(fb, 0u, 415u, DISPLAY_W, 3u, bg);
        draw_menu_box(api, fb, 418u, 40u, bg, 0x3A69u, 0x0A24u, 0u);
        api->fill_rect(fb, 0u, 458u, DISPLAY_W, DISPLAY_H - 458u, bg);
    }
    uint16_t status_col = (!g_save_ok && g_save_error[0] != '\0') ? 0xFBE0u : 0xFFE0u;
    draw_text(api, fb, 30, 428, status ? status : g_summary, status_col, FXF_SIZE_SMALL);
    if (api->flip) api->flip();
}

static void show_message(const fsx_api_t *api, const char *title, const char *line1, const char *line2)
{
    uint32_t fb = api->get_back_fb ? api->get_back_fb() : 0u;
    if (!fb) return;
    if (api->fill_grad_v) api->fill_grad_v(fb, 0u, 0u, DISPLAY_W, DISPLAY_H, 0x0843u, 0x10A5u);
    else if (api->fill_rect) api->fill_rect(fb, 0u, 0u, DISPLAY_W, DISPLAY_H, 0x0843u);
    if (api->frosted_rrect) api->frosted_rrect(fb, 20, 45, 760, 330, 22, 0x1947u, 180u);
    draw_text(api, fb, 42, 72, title, 0xFFFFu, FXF_SIZE_MEDIUM);
    draw_text(api, fb, 42, 126, line1, 0xFFE0u, FXF_SIZE_SMALL);
    draw_text(api, fb, 42, 159, line2, 0xBDF7u, FXF_SIZE_SMALL);
    const char *footer;
    if (g_csv_ok && g_txt_ok) {
        footer = (g_ui_language == FSX_LANG_ZH) ? "结果同时显示并写入 SD 卡；BACK 可返回" : "Results appear here and on SD; BACK returns";
    } else if (g_save_error[0] != '\0') {
        footer = (g_ui_language == FSX_LANG_ZH) ? "SD 保存失败（未写文件）；BACK 可返回" : "SD save failed (no files written); BACK returns";
    } else {
        footer = (g_ui_language == FSX_LANG_ZH) ? "未写入 SD 卡；BACK 可返回" : "SD not writing; BACK returns";
    }
    draw_text(api, fb, 42, 438, footer, 0xFFFFu, FXF_SIZE_SMALL);
    if (api->flip) api->flip();
}

static uint32_t api_rom_signature_ok(uint32_t offset)
{
    volatile const uint8_t *rom = (volatile const uint8_t *)(uintptr_t)(PROBE_DISPLAY_BASE + offset);
    for (uint32_t i = 0u; i < PROBE_ROM_SIGNATURE_COUNT; ++i) {
        if (probe_rom_signatures[i].offset == offset) {
            for (uint32_t j = 0u; j < sizeof(probe_rom_signatures[i].bytes); ++j)
                if (rom[j] != probe_rom_signatures[i].bytes[j]) return 0u;
            return 1u;
        }
    }
    return 0u;
}

static uint32_t api_rom_signature_group_ok(const uint32_t *offsets, uint32_t count)
{
    for (uint32_t i = 0u; i < count; ++i)
        if (!api_rom_signature_ok(offsets[i])) return 0u;
    return 1u;
}

static uint32_t api_runtime_task_gate(void)
{
    static const uint32_t task_api[] = {
        PROBE_NORTI_CREAT_TASK, PROBE_NORTI_START_TASK, PROBE_NORTI_DELAY,
        PROBE_NORTI_EXT_TASK, PROBE_NORTI_CHANGE_PRI,
        PROBE_NORTI_CREATE_FLG, PROBE_NORTI_CLEAR_FLG,
        PROBE_NORTI_SET_FLG, PROBE_NORTI_WAIT_FLG,
        PROBE_NORTI_CREATE_SEM, PROBE_NORTI_DELETE_SEM,
        PROBE_NORTI_WAIT_SEM, PROBE_NORTI_SIGNAL_SEM
    };
    for (uint32_t i = 0u; i < sizeof(task_api) / sizeof(task_api[0]); ++i) {
        if (!api_rom_signature_ok(task_api[i])) {
            g_bad_rom_offset = task_api[i];
            return 0u;
        }
    }
    g_bad_rom_offset = 0u;
    return 1u;
}

static uint32_t api_runtime_cache_gate(void)
{
    static const uint32_t cache_api[] = {
        PROBE_CACHE_CLEAN_ALL, PROBE_CACHE_INV_ICACHE, PROBE_CACHE_CLEAN_RANGE
    };
    for (uint32_t i = 0u; i < sizeof(cache_api) / sizeof(cache_api[0]); ++i) {
        if (!api_rom_signature_ok(cache_api[i])) {
            g_bad_rom_offset = cache_api[i];
            return 0u;
        }
    }
    g_bad_rom_offset = 0u;
    return 1u;
}

static uint32_t api_runtime_heap_gate(void)
{
    if (g_unicorn_safe_test_mode) return 0u;
    static const uint32_t heap_api[] = {PROBE_STOCK_MALLOC, PROBE_STOCK_FREE, PROBE_STOCK_POOL_READY};
    for (uint32_t i = 0u; i < sizeof(heap_api) / sizeof(heap_api[0]); ++i) {
        if (!api_rom_signature_ok(heap_api[i])) {
            g_bad_rom_offset = heap_api[i];
            return 0u;
        }
    }
    g_bad_rom_offset = 0u;
    return 1u;
}

static void read_ttbr_cpacr(uint32_t *ttbr0, uint32_t *cpacr)
{
    uint32_t a = 0u, b = 0u;
    __asm__ volatile("mrc p15, 0, %0, c2, c0, 0" : "=r"(a));
    __asm__ volatile("mrc p15, 0, %0, c1, c0, 2" : "=r"(b));
    if (ttbr0) *ttbr0 = a;
    if (cpacr) *cpacr = b;
}

static probe_cpu_info_t read_cpu_info(void)
{
    probe_cpu_info_t c;
    c.ttbr0 = 0u; c.cpacr = 0u; c.l1_600 = 0u; c.l1_601 = 0u; c.l1_602 = 0u;
    c.fpsid = 0u; c.mvfr0 = 0u; c.mvfr1 = 0u; c.vfp_access = 0u; c.neon_regs = 0u;
    if (g_unicorn_safe_test_mode) return c;
    read_ttbr_cpacr(&c.ttbr0, &c.cpacr);
    volatile const uint32_t *l1 = (volatile const uint32_t *)(uintptr_t)(c.ttbr0 & 0xFFFFC000u);
    if (l1) {
        c.l1_600 = l1[0x600u];
        c.l1_601 = l1[0x601u];
        c.l1_602 = l1[0x602u];
    }
    c.vfp_access = (c.cpacr >> 20) & 15u;
    if (c.vfp_access == 15u) {
        __asm__ volatile("vmrs %0, fpsid" : "=r"(c.fpsid));
        __asm__ volatile("mrc p10, 7, %0, c7, c0, 0" : "=r"(c.mvfr0));
        __asm__ volatile("vmrs %0, mvfr1" : "=r"(c.mvfr1));
        c.neon_regs = c.mvfr0 & 15u;
    }
    return c;
}

static void log_cpu_info(const fsx_api_t *api, const probe_cpu_info_t *c)
{
    log_row(api, "cpu_map", "static", "TTBR0", c->ttbr0, 0u, 0u, 0u, c->cpacr, "CPACR in value");
    log_row(api, "l1_desc", "static", "0x600", c->ttbr0, 0u, 0u, 0u, c->l1_600, "TTBR0[0x600]");
    log_row(api, "l1_desc", "static", "0x601", c->ttbr0 + 4u, 0u, 0u, 0u, c->l1_601, "TTBR0[0x601]");
    log_row(api, "l1_desc", "static", "0x602", c->ttbr0 + 8u, 0u, 0u, 0u, c->l1_602, "TTBR0[0x602]");
    log_row(api, "vfp_id", "static", "FPSID", 0u, 0u, 0u, 0u, c->fpsid,
            c->vfp_access == 15u ? "MVFR0/MVFR1 are in adjacent rows" : "VFP access disabled; register reads skipped");
    log_row(api, "vfp_id", "static", "MVFR0", 0u, 0u, 0u, 0u, c->mvfr0, "raw feature register");
    log_row(api, "vfp_id", "static", "MVFR1", 0u, 0u, 0u, 0u, c->mvfr1, "raw feature register");
    log_row(api, "vfp_layout", "static", "MVFR0_A_SIMD_regs", 0u, 0u, 0u, 0u, c->neon_regs,
            c->neon_regs == 1u ? "16 D registers (D16-class SIMD view)" :
            (c->neon_regs == 2u ? "32 D registers (D32-class SIMD view)" : "no/unknown SIMD register field"));
    log_row(api, "vfp_feature", "static", "MVFR0_SP_field", 0u, 0u, 0u, 0u,
            (c->mvfr0 >> 4) & 15u, "raw MVFR0 single-precision capability field");
    log_row(api, "vfp_feature", "static", "MVFR0_DP_field", 0u, 0u, 0u, 0u,
            (c->mvfr0 >> 8) & 15u, "raw MVFR0 double-precision capability field");
    log_row(api, "vfp_feature", "static", "MVFR1", 0u, 0u, 0u, 0u,
            c->mvfr1, "raw MVFR1 feature register; pair with VFP access and FPSID");
}

static const probe_candidate_t g_candidates[] = {
    {FB0_START, FB1_START - FB0_START, FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_FRAMEBUFFER, "FB0_GR2", 0u},
    {FB1_START, FB2_START - FB1_START, FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_FRAMEBUFFER, "FB1_GR1_EXTRA_VRAM", 1u},
    {FB2_START, FB3_START - FB2_START, FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_FRAMEBUFFER, "FB2_MAIN_DMA", 1u},
    {FB3_START, FB4_START - FB3_START, FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_FRAMEBUFFER, "FB3_GR2", 0u},
    {FB4_START, FB_END - FB4_START, FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_FRAMEBUFFER, "FB4_GR1", 1u},
    {B0_START, B0_END - B0_START, FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_CODE, "B0_total_FXA", 1u},
    {B1_START, B1_RGB_END - B1_START, FSX_MEM_READ, "B1_icon_RGB_reserved", 0u},
    {B1_RGB_END, B1_A8_END - B1_RGB_END, FSX_MEM_READ, "B1_icon_A8_reserved", 0u},
    {B1_A8_END, B1_FONT_END - B1_A8_END, FSX_MEM_READ, "B1_font_reserved", 0u},
    {B1_FONT_END, B1_MODULE_END - B1_FONT_END, FSX_MEM_READ, "B1_v3_module_reserved", 0u},
    {B1_MODULE_END, B1_POOL_END - B1_MODULE_END, FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_CACHEABLE, "B1_pool_after_v3_module", 1u},
    {B1_POOL_END, B1_STACK_END - B1_POOL_END, FSX_MEM_READ, "B1_FSX_stack_reserved", 0u},
    {B1_STACK_END, B1_END - B1_STACK_END, FSX_MEM_READ, "B1_top_guard_reserved", 0u},
    {A_TAIL_START, A_TAIL_CANARY - A_TAIL_START, FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_CACHEABLE, "A_tail_pool", 1u},
    {A_TAIL_CANARY, A_TAIL_END - A_TAIL_CANARY, FSX_MEM_READ, "A_tail_canary_reserved", 0u},
    {EXTRA_START, EXTRA_END - EXTRA_START, FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_FRAMEBUFFER, "FXP_EXTRA_VRAM_overlap_FB1", 0u},
    {MAIN_VRAM_MIN_START, MAIN_VRAM_END - MAIN_VRAM_MIN_START, FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_FRAMEBUFFER, "FXP_MAIN_VRAM_64K_slot", 0u},
    {MAIN_VRAM_MAX_START, MAIN_VRAM_END - MAIN_VRAM_MAX_START, FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_FRAMEBUFFER, "FXP_MAIN_VRAM_384K_slot", 0u},
    {AUDIO_DMA_START, AUDIO_DMA_END - AUDIO_DMA_START, FSX_MEM_READ, "FXP_audio_DMA_read_only", 0u},
};

static const char *region_name(uint32_t kind)
{
    if (kind < (uint32_t)(sizeof(g_candidates) / sizeof(g_candidates[0])))
        return g_candidates[kind].name;
    return "unknown";
}

static uint32_t safe_boundary(uint32_t addr)
{
    if ((addr >= FB0_START && addr < FB1_START) || (addr >= FB3_START && addr < FB4_START))
        return 0u; /* GR2 current/front/back buffers remain display-owned. */
    if (addr >= AUDIO_DMA_START && addr < AUDIO_DMA_END)
        return 0u; /* FXP plane-0 DMA reservation; never write even if FB2 pool overlaps it. */
    return 1u;
}

static uint32_t add_safe_span(uint32_t lo, uint32_t hi, uint32_t flags, uint32_t kind)
{
    if (lo >= hi || g_safe_span_count >= MAX_SAFE_SPANS) return 0u;
    if (g_csv_log_buffer && g_csv_log_capacity) {
        uint32_t buf0 = (uint32_t)(uintptr_t)g_csv_log_buffer;
        uint32_t buf1 = buf0 + g_csv_log_capacity;
        if (buf1 >= buf0 && !(hi <= buf0 || lo >= buf1)) {
            uint32_t ok = 0u;
            if (lo < buf0) ok |= add_safe_span(lo, buf0, flags, kind);
            if (buf1 < hi) ok |= add_safe_span(buf1, hi, flags, kind);
            return ok;
        }
    }
    /* Split out the known DMA arena; reject active GR2 buffers. */
    uint32_t b0 = hi < AUDIO_DMA_START ? hi : AUDIO_DMA_START;
    uint32_t a1 = lo > AUDIO_DMA_END ? lo : AUDIO_DMA_END;
    if (lo < b0 && !((lo >= FB0_START && lo < FB1_START) || (lo >= FB3_START && lo < FB4_START)) &&
        safe_boundary(lo) && safe_boundary(b0 - 1u) && g_safe_span_count < MAX_SAFE_SPANS)
        g_safe_spans[g_safe_span_count++] = (probe_span_t){lo, b0 - lo, flags, kind};
    if (a1 < hi && !((a1 >= FB0_START && a1 < FB1_START) || (a1 >= FB3_START && a1 < FB4_START)) &&
        safe_boundary(a1) && safe_boundary(hi - 1u) && g_safe_span_count < MAX_SAFE_SPANS)
        g_safe_spans[g_safe_span_count++] = (probe_span_t){a1, hi - a1, flags, kind};
    return 1u;
}

static uint32_t collect_safe_spans(const fsx_api_t *api)
{
    fsx_mem_region_t regions[FSX_MEM_REGION_MAX];
    g_safe_span_count = 0u;
    if (!api->mem_regions) return 0u;
    uint32_t count = api->mem_regions(regions, FSX_MEM_REGION_MAX);
    if (count > FSX_MEM_REGION_MAX) count = FSX_MEM_REGION_MAX;
    for (uint32_t i = 0u; i < count; ++i) {
        uint32_t r0 = regions[i].base;
        uint32_t r1 = r0 + regions[i].size;
        if ((regions[i].flags & FSX_MEM_WRITE) == 0u || r1 < r0) continue;
        for (uint32_t k = 0u; k < (uint32_t)(sizeof(g_candidates) / sizeof(g_candidates[0])); ++k) {
            if (!g_candidates[k].writable) continue;
            if ((g_candidates[k].flags & FSX_MEM_FRAMEBUFFER) != 0u &&
                (regions[i].flags & FSX_MEM_FRAMEBUFFER) == 0u) continue;
            uint32_t c0 = g_candidates[k].base;
            uint32_t c1 = c0 + g_candidates[k].size;
            uint32_t lo = r0 > c0 ? r0 : c0;
            uint32_t hi = r1 < c1 ? r1 : c1;
            if (lo < hi) add_safe_span(lo, hi, regions[i].flags, k);
        }
    }
    return g_safe_span_count;
}

static uint32_t addr_is_writeable(uint32_t addr)
{
    for (uint32_t i = 0u; i < g_safe_span_count; ++i)
        if (addr >= g_safe_spans[i].base && addr - g_safe_spans[i].base < g_safe_spans[i].size)
            return 1u;
    return 0u;
}

static uint32_t marker_word(uint32_t page, uint32_t index)
{
    static const uint32_t salt[4] = {0x50524F42u, 0x534E5431u, 0xA55AA55Au, 0xC001D00Du};
    return salt[index] ^ page ^ (0x11111111u * index);
}

static void sentinel_capture_page(probe_sentinel_t *s, uint32_t page, uint32_t kind)
{
    volatile uint32_t *p = (volatile uint32_t *)(uintptr_t)page;
    s->page = page;
    s->region_kind = (uint8_t)kind;
    s->last_mask = 0u;
    s->active = 1u;
    for (uint32_t j = 0u; j < 4u; ++j) {
        uint32_t addr = (j < 2u) ? page + j * 4u : page + PAGE_BYTES - 8u + (j - 2u) * 4u;
        s->original[j] = *(volatile uint32_t *)(uintptr_t)addr;
        s->marker[j] = marker_word(page, j);
    }
    for (uint32_t j = 0u; j < 4u; ++j) {
        uint32_t addr = (j < 2u) ? page + j * 4u : page + PAGE_BYTES - 8u + (j - 2u) * 4u;
        *(volatile uint32_t *)(uintptr_t)addr = s->marker[j];
    }
    (void)p;
}

static uint32_t sentinel_read_mask(const probe_sentinel_t *s, uint32_t values[4])
{
    uint32_t mask = 0u;
    for (uint32_t j = 0u; j < 4u; ++j) {
        uint32_t addr = (j < 2u) ? s->page + j * 4u : s->page + PAGE_BYTES - 8u + (j - 2u) * 4u;
        values[j] = *(volatile const uint32_t *)(uintptr_t)addr;
        if (values[j] != s->marker[j]) mask |= (1u << j);
    }
    return mask;
}

static void sentinel_restore_page(const probe_sentinel_t *s)
{
    for (uint32_t j = 0u; j < 4u; ++j) {
        uint32_t addr = (j < 2u) ? s->page + j * 4u : s->page + PAGE_BYTES - 8u + (j - 2u) * 4u;
        volatile uint32_t *p = (volatile uint32_t *)(uintptr_t)addr;
        if (*p == s->marker[j]) *p = s->original[j];
    }
}

static uint32_t is_in_writeable_page(uint32_t page)
{
    return addr_is_writeable(page) && addr_is_writeable(page + PAGE_BYTES - 1u);
}

static uint32_t append_readonly_page(uint32_t page, uint32_t kind)
{
    if (g_readonly_count >= MAX_READONLY_PAGES) return 0u;
    for (uint32_t i = 0u; i < g_readonly_count; ++i)
        if (g_readonly[i].page == page) return 1u;
    probe_readonly_t *r = &g_readonly[g_readonly_count++];
    r->page = page;
    r->first = *(volatile const uint32_t *)(uintptr_t)page;
    r->last = *(volatile const uint32_t *)(uintptr_t)(page + PAGE_BYTES - 4u);
    r->last_mask = 0u;
    r->region_kind = (uint8_t)kind;
    return 1u;
}

static void build_readonly_baseline(void)
{
    g_readonly_count = 0u;
    if (g_unicorn_safe_test_mode) return;
    for (uint32_t k = 0u; k < (uint32_t)(sizeof(g_candidates) / sizeof(g_candidates[0])); ++k) {
        uint32_t start = g_candidates[k].base;
        uint32_t end = start + g_candidates[k].size;
        if (k == 5u) {
            uint32_t app_end = (uint32_t)(uintptr_t)__fxa_bss_end;
            if (app_end > start && app_end < end) start = app_end;
        }
        uint32_t page = (start + PAGE_BYTES - 1u) & ~(PAGE_BYTES - 1u);
        while (page <= end && PAGE_BYTES <= end - page) {
            if (!is_in_writeable_page(page)) (void)append_readonly_page(page, k);
            page += PAGE_BYTES;
        }
    }
    /* FXP EXTRA/MAIN aliases are reported separately but already sampled under FB1/FB2. */
}

static uint32_t install_sentinels(const fsx_api_t *api)
{
    g_sentinel_count = 0u;
    g_changed_sentinel_pages = 0u;
    g_changed_readonly_pages = 0u;
    for (uint32_t i = 0u; i < g_safe_span_count; ++i) {
        const probe_span_t *span = &g_safe_spans[i];
        uint32_t page = (span->base + PAGE_BYTES - 1u) & ~(PAGE_BYTES - 1u);
        uint32_t end = span->base + span->size;
        while (page <= end && PAGE_BYTES <= end - page && g_sentinel_count < MAX_SENTINELS) {
            sentinel_capture_page(&g_sentinels[g_sentinel_count++], page, span->kind);
            page += PAGE_BYTES;
        }
        log_row(api, "writeable_span", "baseline", region_name(span->kind), span->base,
                span->size, span->flags, 0u, 0u, "FSX mem_regions write lease; page markers only");
    }
    build_readonly_baseline();
    for (uint32_t i = 0u; i < g_sentinel_count; ++i)
        probe_copy_table((uint8_t *)&g_sentinel_baseline[i],
                         (const uint8_t *)&g_sentinels[i],
                         (uint32_t)sizeof(g_sentinels[i]));
    g_sentinel_metadata_crc = probe_crc32((const uint8_t *)g_sentinels,
        g_sentinel_count * (uint32_t)sizeof(g_sentinels[0]));
    g_sentinel_metadata_corrupt_events = 0u;
    log_row(api, "sentinel_begin", "baseline", "owned_pages", 0u, g_sentinel_count * PAGE_BYTES,
            0u, 0u, g_sentinel_count, "four address-derived words per 4 KiB page");
    log_row(api, "readonly_begin", "baseline", "ungranted_candidates", 0u,
            g_readonly_count * PAGE_BYTES, 0u, 0u, g_readonly_count,
            "two boundary words per page; read only");
    return g_sentinel_count;
}

static uint32_t monitor_sentinels(const fsx_api_t *api, uint32_t stage_id)
{
    uint32_t changed = 0u;
    char detail[LOG_ROW_BYTES];
    const char *stage = stage_id < STAGE_COUNT ? stage_zh[stage_id] : "poll";
    uint32_t metadata_bytes = g_sentinel_count * (uint32_t)sizeof(g_sentinels[0]);
    if (g_sentinel_count <= MAX_SENTINELS &&
        probe_crc32((const uint8_t *)g_sentinels, metadata_bytes) != g_sentinel_metadata_crc) {
        uint32_t i = 0u;
        ++g_sentinel_metadata_corrupt_events;
        while (i < metadata_bytes) {
            uint32_t start = i;
            while (i < metadata_bytes && ((const uint8_t *)g_sentinels)[i] ==
                                          ((const uint8_t *)g_sentinel_baseline)[i])
                ++i;
            if (i == metadata_bytes)
                break;
            while (i < metadata_bytes && ((const uint8_t *)g_sentinels)[i] !=
                                          ((const uint8_t *)g_sentinel_baseline)[i])
                ++i;
            log_row(api, "sentinel_metadata_corrupt", stage, "probe_metadata",
                    (uint32_t)(uintptr_t)&((uint8_t *)g_sentinels)[start], i - start,
                    0u, 0u, g_sentinel_metadata_corrupt_events,
                    "metadata CRC mismatch; range is the PROBE sentinel table, not a sampled page");
        }
        for (uint32_t j = 0u; j < g_sentinel_count; ++j)
            probe_copy_table((uint8_t *)&g_sentinels[j],
                             (const uint8_t *)&g_sentinel_baseline[j],
                             (uint32_t)sizeof(g_sentinels[j]));
        g_sentinel_metadata_crc = probe_crc32((const uint8_t *)g_sentinels, metadata_bytes);
    }
    for (uint32_t i = 0u; i < g_sentinel_count; ++i) {
        uint32_t vals[4];
        uint32_t page = g_sentinels[i].page;
        uint32_t span_ok = 0u;
        if ((page & (PAGE_BYTES - 1u)) == 0u &&
            g_sentinels[i].region_kind < (uint32_t)(sizeof(g_candidates) / sizeof(g_candidates[0]))) {
            for (uint32_t span_i = 0u; span_i < g_safe_span_count; ++span_i) {
                const probe_span_t *owner = &g_safe_spans[span_i];
                if (owner->kind == g_sentinels[i].region_kind && page >= owner->base &&
                    page <= owner->base + owner->size && PAGE_BYTES <= owner->base + owner->size - page) {
                    span_ok = 1u;
                    break;
                }
            }
        }
        if (!span_ok) {
            log_row(api, "sentinel_metadata_corrupt", stage, "probe_bookkeeping", page,
                    PAGE_BYTES, 0u, 0u, g_sentinels[i].region_kind,
                    "invalid or out-of-owner sentinel page; skipped to prevent arbitrary memory access");
            continue;
        }
        uint32_t mask = sentinel_read_mask(&g_sentinels[i], vals);
        if (!mask) continue;
        ++changed;
        if (g_sentinels[i].last_mask != mask) {
            uint32_t n = 0u; detail[0] = '\0';
            append_text(detail, sizeof(detail), &n, "mask="); append_hex32(detail, sizeof(detail), &n, mask);
            append_text(detail, sizeof(detail), &n, ";observed=");
            for (uint32_t j = 0u; j < 4u; ++j) {
                if (j) append_char(detail, sizeof(detail), &n, '/');
                append_hex32(detail, sizeof(detail), &n, vals[j]);
            }
            log_row(api, "sentinel_changed", stage, region_name(g_sentinels[i].region_kind),
                    g_sentinels[i].page, PAGE_BYTES, 0u, 0u, mask, detail);
            g_sentinels[i].last_mask = (uint8_t)mask;
            ++g_changed_sentinel_pages;
        }
    }
    for (uint32_t i = 0u; i < g_sentinel_count; ++i)
        probe_copy_table((uint8_t *)&g_sentinel_baseline[i],
                         (const uint8_t *)&g_sentinels[i],
                         (uint32_t)sizeof(g_sentinels[i]));
    g_sentinel_metadata_crc = probe_crc32((const uint8_t *)g_sentinels, metadata_bytes);
    return changed;
}

static uint32_t monitor_readonly(const fsx_api_t *api, uint32_t stage_id)
{
    uint32_t changed = 0u;
    const char *stage = stage_id < STAGE_COUNT ? stage_zh[stage_id] : "poll";
    for (uint32_t i = 0u; i < g_readonly_count; ++i) {
        uint32_t first = *(volatile const uint32_t *)(uintptr_t)g_readonly[i].page;
        uint32_t last = *(volatile const uint32_t *)(uintptr_t)(g_readonly[i].page + PAGE_BYTES - 4u);
        uint32_t mask = (first != g_readonly[i].first ? 1u : 0u) | (last != g_readonly[i].last ? 2u : 0u);
        if (!mask) continue;
        ++changed;
        if (g_readonly[i].last_mask != mask) {
            char detail[96]; uint32_t n = 0u; detail[0] = '\0';
            append_text(detail, sizeof(detail), &n, "changed boundary mask="); append_u32(detail, sizeof(detail), &n, mask);
            log_row(api, "readonly_changed", stage, region_name(g_readonly[i].region_kind),
                    g_readonly[i].page, PAGE_BYTES, 0u, 0u, mask, detail);
            g_readonly[i].last_mask = (uint8_t)mask;
            ++g_changed_readonly_pages;
        }
    }
    return changed;
}

static void describe_candidates(const fsx_api_t *api)
{
    for (uint32_t k = 0u; k < (uint32_t)(sizeof(g_candidates) / sizeof(g_candidates[0])); ++k) {
        uint32_t writable = 0u;
        uint32_t c0 = g_candidates[k].base;
        uint32_t c1 = c0 + g_candidates[k].size;
        if (g_candidates[k].writable) {
            for (uint32_t i = 0u; i < g_safe_span_count; ++i) {
                uint32_t s0 = g_safe_spans[i].base;
                uint32_t s1 = s0 + g_safe_spans[i].size;
                uint32_t lo = s0 > c0 ? s0 : c0;
                uint32_t hi = s1 < c1 ? s1 : c1;
                if (lo < hi) writable += hi - lo;
            }
        }
        log_row(api, "candidate", writable ? "writeable" : "read_only", g_candidates[k].name,
                g_candidates[k].base, g_candidates[k].size, g_candidates[k].flags, 0u, writable,
                writable ? "unique bytes intersect FSX mem_regions; active GR2/DMA excluded" : "not written by probe");
    }
    uint32_t footprint = (uint32_t)((uintptr_t)__fxa_bss_end - (uintptr_t)__fxa_start);
    uint32_t app_end = B0_START + footprint;
    uint32_t tail = app_end < B0_END ? B0_END - app_end : 0u;
    log_row(api, "candidate", "probe_footprint", "PROBE_code+BSS", B0_START, footprint,
            FSX_MEM_CODE, 0u, footprint, "linker-measured FXA footprint; excluded from read-only ownership sampling");
    log_row(api, "candidate", "unleased_read_only", "B0_after_probe", app_end, tail,
            0u, 0u, tail, "theoretical tail only; writable only if FSX mem_regions explicitly grants it");
    log_row(api, "candidate", "FXP", "EXTRA_VRAM", EXTRA_START, EXTRA_END - EXTRA_START,
            FSX_MEM_FRAMEBUFFER, 0u, 0u, "overlap FB1; writable only where FSX grants it");
    log_row(api, "candidate", "FXP", "MAIN_VRAM_64K_slot", MAIN_VRAM_MIN_START,
            MAIN_VRAM_END - MAIN_VRAM_MIN_START, FSX_MEM_FRAMEBUFFER, 0u, 0u,
            "slot variable; address is conservative lower bound");
    log_row(api, "candidate", "FXP", "MAIN_VRAM_384K_slot", MAIN_VRAM_MAX_START,
            MAIN_VRAM_END - MAIN_VRAM_MAX_START, FSX_MEM_FRAMEBUFFER, 0u, 0u,
            "slot variable; address is conservative upper bound");
    log_row(api, "candidate", "FXP", "AUDIO_DMA", AUDIO_DMA_START, AUDIO_DMA_END - AUDIO_DMA_START,
            0u, 0u, 0u, "read-only; always excluded from writes even if FB2 lease overlaps");
}

static uint32_t find_heap_function(uint32_t offset)
{
    return (uint32_t)(uintptr_t)(PROBE_DISPLAY_BASE + offset);
}

static void *probe_stock_alloc(uint32_t size)
{
    typedef void *(*malloc_fn)(uint32_t);
    malloc_fn fn = (malloc_fn)(uintptr_t)find_heap_function(PROBE_STOCK_MALLOC);
    return fn(size);
}

static void probe_stock_free(void *ptr)
{
    typedef void (*free_fn)(void *);
    free_fn fn = (free_fn)(uintptr_t)find_heap_function(PROBE_STOCK_FREE);
    fn(ptr);
}

static uint32_t probe_stock_pool_ready(void)
{
    typedef int32_t (*ready_fn)(void);
    ready_fn fn = (ready_fn)(uintptr_t)find_heap_function(PROBE_STOCK_POOL_READY);
    return (uint32_t)(fn() != 0);
}

static uint32_t run_app_pool_capacity(const fsx_api_t *api)
{
    if (!api_runtime_heap_gate() || !probe_stock_pool_ready()) {
        log_row(api, "app_pool", "skip", "original_app_pool", 0u, 0u, 0u, 0u, 0u,
                "ROM prefix mismatch or allocator not initialized");
        return 0u;
    }
    uint32_t best = 0u, best_base = 0u;
    uint32_t cap = 1024u * 1024u;
    for (uint32_t size = 4096u; size <= cap; size <<= 1) {
        void *p = probe_stock_alloc(size);
        if (!p) break;
        volatile uint32_t *words = (volatile uint32_t *)p;
        words[0] = 0x50524F42u ^ size;
        words[(size / 4u) - 1u] = 0x41505050u ^ size;
        uint32_t ok = words[0] == (0x50524F42u ^ size) && words[(size / 4u) - 1u] == (0x41505050u ^ size);
        probe_stock_free(p);
        if (!ok) break;
        best = size;
        best_base = (uint32_t)(uintptr_t)p;
    }
    log_row(api, "app_pool_max_block", "allocator", "original_app_pool", best_base, best,
            0u, 0u, best, best == cap ? "at least tested cap; not total-free measurement" : "largest successful power-of-two allocation");
    return best;
}

static void run_app_pool_sentinel(const fsx_api_t *api)
{
    if (!api_runtime_heap_gate() || !probe_stock_pool_ready()) {
        log_row(api, "app_pool_sentinel", "skip", "original_app_pool", 0u, 0u, 0u, 0u, 0u,
                "ROM prefix mismatch or allocator not initialized");
        return;
    }
    const uint32_t size = 16384u;
    uint8_t *p = (uint8_t *)probe_stock_alloc(size);
    if (!p) {
        log_row(api, "app_pool_sentinel", "skip", "original_app_pool", 0u, size, 0u, 0u, 0u,
                "16 KiB allocation failed");
        return;
    }
    volatile uint32_t *first = (volatile uint32_t *)p;
    volatile uint32_t *last = (volatile uint32_t *)(p + size - 4u);
    uint32_t a = *first, b = *last;
    uint32_t ma = 0x50524F42u ^ (uint32_t)(uintptr_t)p;
    uint32_t mb = 0x41505050u ^ ((uint32_t)(uintptr_t)p + size - 4u);
    *first = ma; *last = mb;
    uint32_t duration = 10u * g_pmccntr_hz;
    uint32_t start = api->pmccntr_read ? api->pmccntr_read() : 0u;
    uint32_t last_poll = start;
    while ((uint32_t)(api->pmccntr_read() - start) < duration) {
        uint32_t now = api->pmccntr_read();
        if ((uint32_t)(now - last_poll) >= g_pmccntr_hz) {
            uint32_t mask = ((*first != ma) ? 1u : 0u) | ((*last != mb) ? 2u : 0u);
            if (mask)
                log_row(api, "app_pool_changed", "user_actions", "original_app_pool",
                        (uint32_t)(uintptr_t)p, size, 0u, now - start, mask,
                        "address-derived markers changed while allocated");
            last_poll = now;
        }
        if (api->delay_ticks) api->delay_ticks(1);
    }
    if (*first == ma) *first = a;
    if (*last == mb) *last = b;
    probe_stock_free(p);
    log_row(api, "app_pool_sentinel", "complete", "original_app_pool",
            (uint32_t)(uintptr_t)p, size, 0u, duration, 0u,
            "temporary malloc block freed; raw pool was never scanned or overwritten");
}

static void run_memory_sentinel(const fsx_api_t *api)
{
    static const char *const prompt_zh[STAGE_COUNT] = {
        "收音静默：保持 RX 约 10 秒", "提供可辨认的接收信号约 10 秒",
        "转动主/副拨轮约 10 秒", "按键并触摸屏幕约 10 秒",
        "改变接收频率或模式，产生 MAIN 通信", "探针启动 AUDIOCAP，接收音频约 3 秒"
    };
    static const char *const prompt_en[STAGE_COUNT] = {
        "Listen quietly in RX for about 10 seconds", "Provide an RX signal for about 10 seconds",
        "Turn the main/sub dials for about 10 seconds", "Press keys and touch for about 10 seconds",
        "Change RX frequency or mode to exercise MAIN traffic", "PROBE arms AUDIOCAP; receive audio for about 3 seconds"
    };
    collect_safe_spans(api);
    describe_candidates(api);
    if (api->get_fsx_mem_info) {
        uint32_t stack_base = 0u, stack_size = 0u, stack_hw = 0u;
        uint32_t icon_count = 0u, pool_used = 0u, pool_total = 0u;
        if (api->get_fsx_mem_info(&stack_base, &stack_size, &stack_hw,
                                  &icon_count, &pool_used, &pool_total)) {
            log_row(api, "fsx_stack", "metadata", "root_stack", stack_base, stack_size,
                    0u, 0u, stack_hw, "stack high-water value as reported by FSX API");
            log_row(api, "fsx_pool", "metadata", "fsx_pool", 0u, pool_total,
                    0u, 0u, pool_used, "pool_used in value; icon_count is reported in detail");
            log_row(api, "fsx_pool_icons", "metadata", "FSX", 0u, 0u,
                    0u, 0u, icon_count, "resident icon count");
        }
    }
    (void)install_sentinels(api);
    (void)run_app_pool_capacity(api);
    run_app_pool_sentinel(api);
    flush_pending_logs(api);
    for (uint32_t stage = 0u; stage < STAGE_COUNT; ++stage) {
        const char *stage_name = (g_ui_language == FSX_LANG_ZH) ? stage_zh[stage] : stage_en[stage];
        const char *prompt = (g_ui_language == FSX_LANG_ZH) ? prompt_zh[stage] : prompt_en[stage];
        show_message(api, stage_name, prompt,
                     g_ui_language == FSX_LANG_ZH ? "每秒回读哨兵与只读页；按屏幕提示操作" : "Sentinels and read-only pages are sampled once per second");
        log_row(api, "stage_begin", stage_name, "all_candidates", 0u, 10000u, 0u, 0u,
                api->get_main_msg_count ? api->get_main_msg_count() : 0u, "user-action window");
        uint32_t audio_start = 0u, audio_frames = 0u, audio_overflows = 0u, audio_armed = 0u;
        uint32_t first_header = 0u, last_header = 0u;
        uint32_t audio_ticks = 0u;
        if (stage == STAGE_AUDIO && api->audiocap_arm && api->audiocap_status) {
            audio_start = api->pmccntr_read ? api->pmccntr_read() : 0u;
            (void)api->audiocap_arm(g_audio_buffer, AUDIO_CAPTURE_SAMPLES);
        }
        uint32_t start = api->pmccntr_read ? api->pmccntr_read() : 0u;
        uint32_t last_poll = start;
        while ((uint32_t)(api->pmccntr_read() - start) < 10u * g_pmccntr_hz) {
            uint32_t now = api->pmccntr_read ? api->pmccntr_read() : start + 10u * g_pmccntr_hz;
            if ((uint32_t)(now - last_poll) >= g_pmccntr_hz) {
                uint32_t chg = monitor_sentinels(api, stage);
                uint32_t ro = monitor_readonly(api, stage);
                uint32_t main_count = api->get_main_msg_count ? api->get_main_msg_count() : 0u;
                log_row(api, "sample", stage_name, "sentinel_pages", 0u, g_sentinel_count * PAGE_BYTES,
                        0u, now - start, chg, "changed_pages in this poll");
                log_row(api, "sample", stage_name, "readonly_pages", 0u, g_readonly_count * PAGE_BYTES,
                        0u, now - start, ro, "changed_pages in this poll; includes display activity");
                log_row(api, "sample", stage_name, "MAIN", 0u, 0u, 0u, now - start, main_count,
                        "observed MAIN frame-change counter");
                if (api->check_canary && !api->check_canary()) {
                    log_row(api, "canary_failure", stage_name, "FSX", 0u, 0u, 0u, now - start, 0u,
                            "pool/stack canary failed; stopping measurement");
                    if (stage == STAGE_AUDIO && api->audiocap_disarm) api->audiocap_disarm();
                    flush_pending_logs(api);
                    return;
                }
                last_poll = now;
            }
            if (stage == STAGE_AUDIO && api->audiocap_status) {
                uint32_t samples = 0u;
                api->audiocap_status(&samples, &audio_frames, &audio_overflows, &audio_armed,
                                     &first_header, &last_header);
                if (samples >= AUDIO_CAPTURE_SAMPLES) break;
            }
            if (api->delay_ticks) api->delay_ticks(1);
        }
        if (stage == STAGE_AUDIO && api->audiocap_status) {
            uint32_t samples = 0u;
            api->audiocap_status(&samples, &audio_frames, &audio_overflows, &audio_armed,
                                 &first_header, &last_header);
            audio_ticks = api->pmccntr_read() - audio_start;
            if (api->audiocap_disarm) api->audiocap_disarm();
            uint32_t rate = audio_ticks ? (uint32_t)u64_div_u32((uint64_t)samples * g_pmccntr_hz, audio_ticks) : 0u;
            log_row(api, "audio_capture", stage_name, "FSX_AUDIOCAP", 0u, samples, 0u,
                    audio_ticks, rate, "samples_per_second; API path is documented as 16 kHz mono");
            log_row(api, "audio_frames", stage_name, "FSX_AUDIOCAP", 0u, audio_frames, 0u,
                    audio_ticks, audio_overflows, "overflows in flags/value; frame headers in TXT next rows");
            log_row(api, "audio_header", stage_name, "first", 0u, 0u, 0u, 0u, first_header, "raw 16-bit AF header");
            log_row(api, "audio_header", stage_name, "last", 0u, 0u, 0u, 0u, last_header, "raw 16-bit AF header");
        }
        log_row(api, "stage_end", stage_name, "all_candidates", 0u, 0u, 0u,
                api->pmccntr_read() - start, api->get_main_msg_count ? api->get_main_msg_count() : 0u,
                "MAIN message count at stage end");
        flush_pending_logs(api);
    }
    log_row(api, "sentinel_summary", "complete", "changed_pages", 0u, 0u, 0u, 0u,
            g_changed_sentinel_pages, "unique owned pages with changed marker values");
    log_row(api, "readonly_summary", "complete", "changed_pages", 0u, 0u, 0u, 0u,
            g_changed_readonly_pages, "unique ungranted pages changed; includes possible display activity");
    for (uint32_t i = 0u; i < g_sentinel_count; ++i)
        sentinel_restore_page(&g_sentinels[i]);
    set_summary_two("owned changed=", g_changed_sentinel_pages,
                    " readonly changed=", g_changed_readonly_pages,
                    " / see CSV for stages");
}

static void probe_memset_bytes(volatile uint32_t *dst, uint32_t bytes, uint32_t value)
{
    uint32_t words = bytes / 4u;
    for (uint32_t i = 0u; i < words; ++i) dst[i] = value ^ i;
}

static void probe_copy_bytes(volatile uint32_t *dst, const volatile uint32_t *src, uint32_t bytes)
{
    uint32_t words = bytes / 4u;
    for (uint32_t i = 0u; i < words; ++i) dst[i] = src[i];
}

static uint32_t probe_seq_read(volatile const uint32_t *src, uint32_t bytes)
{
    uint32_t sum = 0u;
    for (uint32_t i = 0u; i < bytes / 4u; ++i) sum ^= src[i] + i;
    return sum;
}

static uint32_t probe_random_read(volatile const uint32_t *src, uint32_t bytes)
{
    uint32_t words = bytes / 4u;
    uint32_t state = 0x13579BDFu;
    uint32_t sum = 0u;
    if (!words) return 0u;
    for (uint32_t i = 0u; i < words; ++i) {
        state = state * 1664525u + 1013904223u;
        sum ^= src[(state >> 8) % words] + i;
    }
    return sum;
}

static uint32_t median3(uint32_t a, uint32_t b, uint32_t c)
{
    if (a > b) { uint32_t t = a; a = b; b = t; }
    if (b > c) { uint32_t t = b; b = c; c = t; }
    if (a > b) b = a;
    return b;
}

static uint32_t mb_per_second(uint32_t bytes, uint32_t cycles)
{
    if (!cycles) return 0u;
    uint64_t bytes_per_sec = u64_div_u32((uint64_t)bytes * g_pmccntr_hz, cycles);
    return (uint32_t)u64_div_u32(bytes_per_sec * 100u, 1000000u); /* 0.01 MB/s units */
}

static void log_bandwidth(const fsx_api_t *api, const char *region, const char *op,
                          uint32_t address, uint32_t bytes, uint32_t cycles, uint32_t checksum)
{
    uint32_t mb100 = mb_per_second(bytes, cycles);
    if (mb100 > g_max_bw100) g_max_bw100 = mb100;
    char detail[96]; uint32_t n = 0u; detail[0] = '\0';
    append_text(detail, sizeof(detail), &n, op); append_text(detail, sizeof(detail), &n, " MB/s_x100=");
    append_u32(detail, sizeof(detail), &n, mb100);
    log_row(api, "bandwidth", "memory", region, address, bytes, 0u, cycles, checksum, detail);
}

static void run_bandwidth(const fsx_api_t *api)
{
    static const uint32_t sizes[] = {4096u, 65536u, 768000u};
    g_max_bw100 = 0u;
    collect_safe_spans(api);
    for (uint32_t r = 0u; r < g_safe_span_count; ++r) {
        const probe_span_t *span = &g_safe_spans[r];
        for (uint32_t z = 0u; z < sizeof(sizes) / sizeof(sizes[0]); ++z) {
            uint32_t bytes = sizes[z];
            if (span->size < bytes) {
                log_row(api, "bandwidth_skip", "memory", region_name(span->kind), span->base,
                        bytes, span->flags, 0u, span->size, "region too small for requested block size");
                continue;
            }
            volatile uint32_t *dst = (volatile uint32_t *)(uintptr_t)span->base;
            uint32_t src_base = 0u;
            for (uint32_t s = 0u; s < g_safe_span_count; ++s)
                if (s != r && g_safe_spans[s].size >= bytes) { src_base = g_safe_spans[s].base; break; }
            uint32_t t[3], sum = 0u;
            for (uint32_t k = 0u; k < 3u; ++k) {
                uint32_t start = api->pmccntr_read();
                probe_memset_bytes(dst, bytes, 0x5A000000u ^ k);
                t[k] = api->pmccntr_read() - start;
            }
            log_bandwidth(api, region_name(span->kind), "memset", span->base, bytes,
                          median3(t[0], t[1], t[2]), 0x5A5A5A5Au);
            for (uint32_t k = 0u; k < 3u; ++k) {
                uint32_t start = api->pmccntr_read();
                sum ^= probe_seq_read(dst, bytes);
                t[k] = api->pmccntr_read() - start;
            }
            log_bandwidth(api, region_name(span->kind), "sequential_read", span->base, bytes,
                          median3(t[0], t[1], t[2]), sum);
            for (uint32_t k = 0u; k < 3u; ++k) {
                uint32_t start = api->pmccntr_read();
                sum ^= probe_random_read(dst, bytes);
                t[k] = api->pmccntr_read() - start;
            }
            log_bandwidth(api, region_name(span->kind), "random_read", span->base, bytes,
                          median3(t[0], t[1], t[2]), sum);
            if (src_base) {
                for (uint32_t k = 0u; k < 3u; ++k) {
                    uint32_t start = api->pmccntr_read();
                    probe_copy_bytes(dst, (volatile const uint32_t *)(uintptr_t)src_base, bytes);
                    t[k] = api->pmccntr_read() - start;
                }
                log_bandwidth(api, region_name(span->kind), "memcpy", span->base, bytes,
                              median3(t[0], t[1], t[2]), src_base);
            } else {
                log_row(api, "bandwidth_skip", "memory", region_name(span->kind), span->base,
                        bytes, span->flags, 0u, 0u, "memcpy needs a second FSX-granted writable block");
            }
        }
    }
    set_summary_two("max MB/s x0.01=", g_max_bw100, " spans=", g_safe_span_count,
                    " / see CSV for block results");
}

static void log_cache_snapshot(const fsx_api_t *api)
{
    probe_cpu_info_t c = read_cpu_info();
    log_cpu_info(api, &c);
    log_row(api, "pmccntr_rate", g_pmccntr_rtc_ok ? "measured_rtc" : "fallback_const",
            "PMCCNTR", 0u, 0u, 0u, 0u, g_pmccntr_hz,
            g_pmccntr_rtc_ok ? "Hz measured against RTC seconds"
                             : "RTC measurement failed; using constant 5879110");
    log_row(api, "cache_map", "static", "FB1", FB1_START, FB2_START - FB1_START,
            0u, 0u, c.l1_601, "L1 0x601 descriptor value; no mapping change");
    set_summary_hex("L1 0x601=", c.l1_601);
}

static void cache_clean_all(void)
{
    typedef void (*cache_fn)(const void *, uint32_t);
    ((cache_fn)(uintptr_t)(PROBE_DISPLAY_BASE + PROBE_CACHE_CLEAN_ALL))(0, 0u);
}

static void cache_invalidate_icache(void)
{
    typedef void (*cache_fn)(const void *, uint32_t);
    ((cache_fn)(uintptr_t)(PROBE_DISPLAY_BASE + PROBE_CACHE_INV_ICACHE))(0, 0u);
}

static void cache_clean_range(const void *ptr, uint32_t bytes)
{
    typedef void (*cache_fn)(const void *, uint32_t);
    ((cache_fn)(uintptr_t)(PROBE_DISPLAY_BASE + PROBE_CACHE_CLEAN_RANGE))(ptr, bytes);
}

static void mmu_sync_tlb_probe(void)
{
    __asm__ volatile("dsb\n\tmcr p15, 0, %0, c8, c7, 0\n\tmcr p15, 0, %0, c7, c5, 6\n\tdsb\n\tisb\n\t" :: "r"(0u) : "memory");
}

static uint32_t confirm_danger(const fsx_api_t *api, const char *title, const char *risk)
{
    uint32_t start = api->pmccntr_read ? api->pmccntr_read() : 0u;
    uint32_t touch_was_down = 0u;
    while ((uint32_t)(api->pmccntr_read() - start) < 15u * g_pmccntr_hz) {
        show_message(api, title, risk,
                     g_ui_language == FSX_LANG_ZH ? "触摸右下角确认，或取消/等待返回菜单" : "Tap the lower-right confirmation area; otherwise cancel");
        int32_t x = 0, y = 0;
        uint32_t pressed = api->poll_touch ? api->poll_touch(&x, &y) : 0u;
        if (pressed && !touch_was_down && x >= 560 && y >= 400) return 1u;
        touch_was_down = pressed;
        if (api->pop_key_event) {
            uint16_t code = 0u; uint8_t subtype = 0u;
            if (api->pop_key_event(&code, &subtype) && code == 0x0301u && subtype == FSX_KEY_LONG_PRESS)
                return 1u;
        }
        if (api->back_pending && api->back_pending()) return 0u;
        if (api->delay_ticks) api->delay_ticks(10);
    }
    return 0u;
}

static uint32_t find_writable_601(const fsx_api_t *api, uint32_t *base, uint32_t *size)
{
    collect_safe_spans(api);
    for (uint32_t i = 0u; i < g_safe_span_count; ++i) {
        uint32_t lo = g_safe_spans[i].base > 0x60100000u ? g_safe_spans[i].base : 0x60100000u;
        uint32_t hi0 = g_safe_spans[i].base + g_safe_spans[i].size;
        uint32_t hi = hi0 < 0x60177000u ? hi0 : 0x60177000u;
        if (lo < hi && hi - lo >= 65536u) {
            *base = (lo + PAGE_BYTES - 1u) & ~(PAGE_BYTES - 1u);
            *size = hi - *base;
            if (*size >= 65536u) return 1u;
        }
    }
    return 0u;
}

static void run_cache_wb_experiment(const fsx_api_t *api)
{
    uint32_t page_base = 0u, page_size = 0u;
    if (!confirm_danger(api,
                        g_ui_language == FSX_LANG_ZH ? "危险项：临时修改 MMU" : "Danger: temporary MMU change",
                        g_ui_language == FSX_LANG_ZH ? "把 0x60100000 整个 1 MiB 段临时映成 FXP WB；异常时可能需看门狗重启" : "The full 0x60100000 1 MiB section is temporarily remapped WB; a watchdog reset may be needed")) {
        log_row(api, "cache_wb", "cancelled", "0x601", 0u, 0u, 0u, 0u, 0u, "user cancelled confirmation");
        set_summary("已取消缓存实验 / Cache experiment cancelled");
        return;
    }
    if (!api_runtime_cache_gate() || !find_writable_601(api, &page_base, &page_size)) {
        log_row(api, "cache_wb", "skip", "FB1", page_base, page_size, 0u, 0u, 0u,
                "cache helper ROM prefix mismatch or no 64 KiB FSX lease in inactive FB1");
        set_summary("缓存实验跳过：无安全 601 区 / WB experiment skipped");
        return;
    }
    probe_cpu_info_t c = read_cpu_info();
    volatile uint32_t *l1 = (volatile uint32_t *)(uintptr_t)(c.ttbr0 & 0xFFFFC000u);
    volatile uint32_t *desc = &l1[0x601u];
    uint32_t original = *desc;
    if (original != 0x60110C02u || (original & 3u) != 2u) {
        log_row(api, "cache_wb", "skip", "L1_601", (uint32_t)(uintptr_t)desc, 4u,
                0u, 0u, original, "not the exact stock V0110 section descriptor; no write");
        set_summary("缓存实验跳过：描述符非 stock / descriptor mismatch");
        return;
    }
    if (!confirm_danger(api,
                        g_ui_language == FSX_LANG_ZH ? "再次确认：整个 601 段写回" : "Confirm again: WB across 0x601",
                        g_ui_language == FSX_LANG_ZH ? "第二次确认后会改整段 1 MiB 属性并关中断；显示/缓存异常可能需重启" : "This changes all 1 MiB attributes with IRQs masked; display/cache faults may require reboot")) {
        log_row(api, "cache_wb", "cancelled_second_gate", "L1_601", (uint32_t)(uintptr_t)desc,
                4u, 0u, 0u, original, "second explicit confirmation cancelled; no descriptor was changed");
        set_summary("已取消缓存实验 / Cache experiment cancelled");
        return;
    }
    for (uint32_t i = 0u; i < 256u; ++i)
        g_wb_l2_601[i] = 0x60100000u + (i << 12) + 0x3Fu; /* FXP V2 WB data page format */
    uint32_t cpsr = 0u;
    __asm__ volatile("mrs %0, cpsr\n\tcpsid i" : "=r"(cpsr) :: "memory");
    cache_clean_all();
    cache_clean_range(g_wb_l2_601, sizeof(g_wb_l2_601));
    *desc = ((uint32_t)(uintptr_t)g_wb_l2_601 & 0xFFFFFC00u) | 1u;
    cache_clean_range((const void *)desc, 4u);
    mmu_sync_tlb_probe();
    uint32_t cycles[3], checksum = 0u;
    volatile uint32_t *p = (volatile uint32_t *)(uintptr_t)page_base;
    for (uint32_t r = 0u; r < 3u; ++r) {
        uint32_t t0 = api->pmccntr_read();
        probe_memset_bytes(p, 65536u, 0x57420000u ^ r);
        checksum ^= probe_seq_read(p, 65536u);
        cycles[r] = api->pmccntr_read() - t0;
    }
    *desc = original;
    cache_clean_all();
    cache_invalidate_icache();
    cache_clean_range((const void *)desc, 4u);
    mmu_sync_tlb_probe();
    __asm__ volatile("msr cpsr_c, %0" :: "r"(cpsr) : "memory");
    log_row(api, "cache_wb", "temporary", "FB1_601", page_base, 65536u,
            original, median3(cycles[0], cycles[1], cycles[2]), checksum,
            "WB test uses FXP 0x3F small-page descriptors; original L1 descriptor restored");
    log_row(api, "cache_wb_restore", "complete", "L1_601", (uint32_t)(uintptr_t)desc,
            4u, 0u, 0u, *desc, "descriptor read back after TLB sync");
    if (api->check_canary && !api->check_canary()) {
        log_row(api, "cache_wb_canary", "failure", "FSX", 0u, 0u, 0u, 0u, 0u,
                "canary failed after map restore; reboot for recovery");
        if (api->exit_reboot) api->exit_reboot();
    }
    set_summary("WB 实验完成且已恢复 / WB test restored");
}

static float probe_sin(float x)
{
    const float pi = 3.14159265358979323846f;
    const float two_pi = 6.28318530717958647692f;
    while (x > pi) x -= two_pi;
    while (x < -pi) x += two_pi;
    if (x > 1.57079632679f) x = pi - x;
    else if (x < -1.57079632679f) x = -pi - x;
    float x2 = x * x;
    return x * (1.0f + x2 * (-0.1666666716f + x2 * (0.0083333477f + x2 * (-0.0001984090f + x2 * (0.0000027526f)))));
}

static float probe_cos(float x)
{
    return probe_sin(x + 1.57079632679f);
}

static float probe_atan_unit(float x)
{
    float a = x < 0.0f ? -x : x;
    return x * (0.78539816339f + 0.273f * (1.0f - a));
}

static float probe_atan2(float y, float x)
{
    float ax = x < 0.0f ? -x : x;
    float ay = y < 0.0f ? -y : y;
    float angle;
    if (ax >= ay) angle = probe_atan_unit(ax == 0.0f ? 0.0f : ay / ax);
    else angle = 1.57079632679f - probe_atan_unit(ax / ay);
    if (x < 0.0f) angle = 3.14159265359f - angle;
    if (y < 0.0f) angle = -angle;
    return angle;
}

static float probe_log10(float x)
{
    union { float f; uint32_t u; } v;
    if (x <= 0.0f) return -30.0f;
    v.f = x;
    int32_t exponent = (int32_t)((v.u >> 23) & 255u) - 127;
    v.u = (v.u & 0x007FFFFFu) | 0x3F800000u;
    float m = v.f;
    float z = (m - 1.0f) / (m + 1.0f);
    float z2 = z * z;
    float ln = 2.0f * z * (1.0f + z2 * (0.3333333333f + z2 * (0.2f + z2 * 0.1428571428f)));
    return ((float)exponent * 0.69314718056f + ln) * 0.43429448190f;
}

static uint32_t bit_reverse(uint32_t value, uint32_t bits)
{
    uint32_t out = 0u;
    for (uint32_t i = 0u; i < bits; ++i) { out = (out << 1) | (value & 1u); value >>= 1; }
    return out;
}

static void prepare_fft_twiddles(uint32_t n)
{
    for (uint32_t k = 0u; k < n / 2u; ++k) {
        float angle = -6.28318530717958647692f * (float)k / (float)n;
        g_fft_tw_re[k] = probe_cos(angle);
        g_fft_tw_im[k] = probe_sin(angle);
    }
}

static int32_t probe_fft_real_core(uint32_t n, const float *input, float *re, float *im)
{
    if (n < 2u || n > FFT_MAX_N || (n & (n - 1u))) return -1;
    uint32_t bits = 0u;
    for (uint32_t t = n; t > 1u; t >>= 1) ++bits;
    for (uint32_t i = 0u; i < n; ++i) {
        uint32_t j = bit_reverse(i, bits);
        re[j] = input[i]; im[j] = 0.0f;
    }
    for (uint32_t len = 2u; len <= n; len <<= 1) {
        uint32_t half = len >> 1;
        uint32_t stride = n / len;
        for (uint32_t block = 0u; block < n; block += len) {
            for (uint32_t j = 0u; j < half; ++j) {
                uint32_t a = block + j, b = a + half;
                uint32_t tw = j * stride;
                float wr = g_fft_tw_re[tw], wi = g_fft_tw_im[tw];
                float tr = wr * re[b] - wi * im[b];
                float ti = wr * im[b] + wi * re[b];
                float ar = re[a], ai = im[a];
                re[a] = ar + tr; im[a] = ai + ti;
                re[b] = ar - tr; im[b] = ai - ti;
            }
        }
    }
    return 0;
}

static int32_t probe_fft_real(uint32_t n, const float *input, float *re, float *im)
{
    if (n < 2u || n > FFT_MAX_N || (n & (n - 1u))) return -1;
    prepare_fft_twiddles(n);
    return probe_fft_real_core(n, input, re, im);
}

static void make_fft_signal(uint32_t n)
{
    for (uint32_t i = 0u; i < n; ++i) {
        float a = 6.28318530718f * 7.0f * (float)i / (float)n;
        float b = 6.28318530718f * 13.0f * (float)i / (float)n;
        g_fft_input[i] = probe_sin(a) + 0.25f * probe_cos(b);
    }
}

static uint32_t fft_signal_ok(uint32_t n)
{
    float expected7 = (float)n * 0.5f;
    float expected13 = (float)n * 0.125f;
    float mag7 = g_fft_imag[7] < 0.0f ? -g_fft_imag[7] : g_fft_imag[7];
    float mag13 = g_fft_real[13] < 0.0f ? -g_fft_real[13] : g_fft_real[13];
    float err7 = mag7 > expected7 ? mag7 - expected7 : expected7 - mag7;
    float err13 = mag13 > expected13 ? mag13 - expected13 : expected13 - mag13;
    uint32_t ok7 = err7 <= expected7 * 0.002f;
    uint32_t ok13 = err13 <= expected13 * 0.002f;
    return ok7 && ok13;
}

static void run_fft_suite(const fsx_api_t *api)
{
    static const uint32_t sizes[] = {256u,512u,1024u,2048u,4096u,8192u};
    uint32_t fft8192_cycles = 0u;
    g_ft8_frame_eq_x100 = 0u;
    for (uint32_t s = 0u; s < sizeof(sizes) / sizeof(sizes[0]); ++s) {
        uint32_t n = sizes[s];
        make_fft_signal(n);
        prepare_fft_twiddles(n);
        uint32_t start = api->pmccntr_read();
        int32_t rc = probe_fft_real_core(n, g_fft_input, g_fft_real, g_fft_imag);
        uint32_t cycles = api->pmccntr_read() - start;
        uint32_t ok = rc == 0 ? fft_signal_ok(n) : 0u;
        log_row(api, "real_fft", "float", "radix2", 0u, n, 0u, cycles, ok,
                ok ? "two-tone bins 7/13 validated" : "FFT check failed; see HIL numpy comparison");
        if (n == 8192u) fft8192_cycles = cycles;
    }
    if (fft8192_cycles) {
        uint64_t sample_eq = u64_div_u32((uint64_t)g_pmccntr_hz * 8192u, fft8192_cycles);
        uint32_t frame_eq_x100 = (uint32_t)u64_div_u32(sample_eq * 100u, 12000u * 15u);
        g_ft8_frame_eq_x100 = frame_eq_x100;
        log_row(api, "ft8_estimate", "inference", "8192_fft_equivalent", 0u, 12000u, 0u,
                fft8192_cycles, frame_eq_x100,
                "FT8-frame-equivalent x100; one FFT per 8192 samples, excludes full decoder");
    }
}

static uint32_t run_fir(const fsx_api_t *api, uint32_t taps)
{
    static float coeffs[128];
    static float samples[4096];
    static volatile float output[4096];
    for (uint32_t i = 0u; i < taps; ++i) coeffs[i] = 1.0f / (float)taps;
    for (uint32_t i = 0u; i < 4096u; ++i) samples[i] = probe_sin((float)i * 0.017f);
    uint32_t start = api->pmccntr_read();
    for (uint32_t i = 0u; i < 4096u; ++i) {
        float sum = 0.0f;
        for (uint32_t k = 0u; k < taps; ++k) {
            int32_t idx = (int32_t)i - (int32_t)k;
            if (idx >= 0) sum += samples[(uint32_t)idx] * coeffs[k];
        }
        output[i] = sum;
    }
    uint32_t cycles = api->pmccntr_read() - start;
    log_row(api, "fir", "float", "tap_count", 0u, taps, 0u, cycles, 4096u,
            "4096 output samples; input and coefficients prepared before timing");
    (void)output[4095];
    return cycles;
}

__attribute__((noinline))
static uint32_t bench_scalar_float(const fsx_api_t *api)
{
    volatile float a = 1.0f, b = 1.25f, c = 0.75f, d = 0.5f;
    uint32_t start = api->pmccntr_read();
    for (uint32_t i = 0u; i < 20000u; ++i) {
        a = a * 1.000001f + b; b = b * 0.999999f + c;
        c = c * 1.000003f + d; d = d * 0.999997f + a;
    }
    uint32_t cycles = api->pmccntr_read() - start;
    (void)(a + b + c + d);
    return cycles;
}

__attribute__((noinline))
static uint32_t bench_scalar_double(const fsx_api_t *api)
{
    volatile double a = 1.0, b = 1.25, c = 0.75, d = 0.5;
    uint32_t start = api->pmccntr_read();
    for (uint32_t i = 0u; i < 20000u; ++i) {
        a = a * 1.000001 + b; b = b * 0.999999 + c;
        c = c * 1.000003 + d; d = d * 0.999997 + a;
    }
    uint32_t cycles = api->pmccntr_read() - start;
    (void)(a + b + c + d);
    return cycles;
}

__attribute__((noinline))
static uint32_t bench_neon(const fsx_api_t *api)
{
    float32x4_t a = vdupq_n_f32(1.0001f), b = vdupq_n_f32(0.9997f);
    float32x4_t c0 = vdupq_n_f32(0.5f), c1 = vdupq_n_f32(0.25f);
    uint32_t start = api->pmccntr_read();
    for (uint32_t i = 0u; i < 20000u; ++i) {
        c0 = vmlaq_f32(c0, a, b); c1 = vmlaq_f32(c1, a, b);
        c0 = vmlaq_f32(c0, b, a); c1 = vmlaq_f32(c1, b, a);
    }
    uint32_t cycles = api->pmccntr_read() - start;
    volatile float sink = vgetq_lane_f32(c0, 0) + vgetq_lane_f32(c1, 1);
    (void)sink;
    return cycles;
}

static void run_complex_multiply(const fsx_api_t *api)
{
    const uint32_t n = 1024u;
    const uint32_t repeats = 256u;
    for (uint32_t i = 0u; i < n; ++i) {
        g_fft_input[i] = (float)((i * 17u) & 255u) * (1.0f / 256.0f);
        g_fft_real[i] = (float)((i * 29u + 3u) & 255u) * (1.0f / 256.0f);
        g_fft_imag[i] = (float)((i * 43u + 11u) & 255u) * (1.0f / 256.0f);
        g_fft_tw_re[i] = (float)((i * 61u + 7u) & 255u) * (1.0f / 256.0f);
    }
    volatile float checksum = 0.0f;
    volatile float *out = (volatile float *)g_fft_tw_im;
    uint32_t start = api->pmccntr_read();
    for (uint32_t r = 0u; r < repeats; ++r) {
        for (uint32_t i = 0u; i < n; ++i) {
            float ar = g_fft_input[i], ai = g_fft_real[i];
            float br = g_fft_imag[i], bi = g_fft_tw_re[i];
            float rr = ar * br - ai * bi;
            float ri = ar * bi + ai * br;
            out[i] = rr + ri;
        }
    }
    uint32_t cycles = api->pmccntr_read() - start;
    for (uint32_t i = 0u; i < n; ++i) checksum += out[i];
    uint32_t products = n * repeats;
    uint32_t products_s = cycles ?
        (uint32_t)u64_div_u32((uint64_t)products * g_pmccntr_hz, cycles) : 0u;
    log_row(api, "complex_multiply", "float", "1024_batch", 0u, products,
            0u, cycles, products_s,
            "complex products/s; six real FLOPs each; inputs prepared before timing");
    (void)checksum;
}

static void run_math_functions(const fsx_api_t *api)
{
    volatile float sum = 0.0f;
    uint32_t start = api->pmccntr_read();
    for (uint32_t i = 0u; i < 20000u; ++i) sum += probe_sin((float)i * 0.0007f);
    uint32_t cycles = api->pmccntr_read() - start;
    log_row(api, "sinf_approx", "float", "software_polynomial", 0u, 20000u, 0u, cycles, (uint32_t)sum,
            "local polynomial approximation; no platform libc call");
    start = api->pmccntr_read(); sum = 0.0f;
    for (uint32_t i = 0u; i < 20000u; ++i) sum += probe_atan2((float)(i + 1u), (float)(20001u - i));
    cycles = api->pmccntr_read() - start;
    log_row(api, "atan2f_approx", "float", "software_polynomial", 0u, 20000u, 0u, cycles, (uint32_t)sum,
            "local approximation; not a bit-for-bit libm benchmark");
    start = api->pmccntr_read(); sum = 0.0f;
    for (uint32_t i = 1u; i <= 20000u; ++i) sum += probe_log10((float)i * 0.003f);
    cycles = api->pmccntr_read() - start;
    log_row(api, "log10f_approx", "float", "software_polynomial", 0u, 20000u, 0u, cycles, (uint32_t)sum,
            "local approximation; not a bit-for-bit libm benchmark");
}

static uint32_t parity32(uint32_t value)
{
    value ^= value >> 16; value ^= value >> 8; value ^= value >> 4; value &= 15u;
    return (0x6996u >> value) & 1u;
}

static uint32_t viterbi_proxy(const uint8_t *soft, uint32_t steps)
{
    uint16_t metric[16], next[16];
    uint8_t survivor[16];
    for (uint32_t s = 0u; s < 16u; ++s) metric[s] = (s == 0u) ? 0u : 0x3FFFu;
    uint32_t decoded = 0u;
    for (uint32_t t = 0u; t < steps; ++t) {
        uint32_t a = soft[t * 2u], b = soft[t * 2u + 1u];
        for (uint32_t state = 0u; state < 16u; ++state) {
            uint32_t input = state & 1u;
            uint32_t p0 = state >> 1;
            uint32_t p1 = p0 | 8u;
            uint32_t reg0 = (p0 << 1) | input;
            uint32_t reg1 = (p1 << 1) | input;
            uint32_t e00 = parity32(reg0 & 0x19u), e01 = parity32(reg0 & 0x17u);
            uint32_t e10 = parity32(reg1 & 0x19u), e11 = parity32(reg1 & 0x17u);
            uint32_t d0 = (a > e00 * 255u ? a - e00 * 255u : e00 * 255u - a) +
                          (b > e01 * 255u ? b - e01 * 255u : e01 * 255u - b);
            uint32_t d1 = (a > e10 * 255u ? a - e10 * 255u : e10 * 255u - a) +
                          (b > e11 * 255u ? b - e11 * 255u : e11 * 255u - b);
            uint32_t m0 = metric[p0] + d0, m1 = metric[p1] + d1;
            if (m0 <= m1) { next[state] = (uint16_t)m0; survivor[state] = 0u; }
            else { next[state] = (uint16_t)m1; survivor[state] = 1u; }
        }
        for (uint32_t s = 0u; s < 16u; ++s) metric[s] = next[s];
        decoded ^= survivor[(t * 13u) & 15u] << (t & 31u);
    }
    return decoded ^ metric[0];
}

static uint32_t golay23_encode(uint32_t data)
{
    const uint32_t poly = 0xAE3u;
    uint32_t work = (data & 0xFFFu) << 11;
    for (int32_t bit = 22; bit >= 11; --bit)
        if (work & (1u << (uint32_t)bit)) work ^= poly << (uint32_t)(bit - 11);
    return ((data & 0xFFFu) << 11) | (work & 0x7FFu);
}

static void run_integer_dsp(const fsx_api_t *api)
{
    static uint8_t soft[2048u * 2u];
    uint32_t seed = 0xC001D00Du;
    for (uint32_t i = 0u; i < sizeof(soft); ++i) { seed = seed * 1664525u + 1013904223u; soft[i] = (uint8_t)(seed >> 24); }
    uint32_t start = api->pmccntr_read();
    uint32_t decoded = viterbi_proxy(soft, 2048u);
    uint32_t cycles = api->pmccntr_read() - start;
    log_row(api, "viterbi_proxy", "integer", "K5_rate_1_2", 0u, 2048u, 0u, cycles, decoded,
            "2048 trellis steps; bit/metric workload proxy");
    start = api->pmccntr_read();
    uint32_t golay_sum = 0u;
    for (uint32_t i = 0u; i < 8192u; ++i) golay_sum ^= golay23_encode(i * 37u);
    cycles = api->pmccntr_read() - start;
    log_row(api, "golay23_proxy", "integer", "systematic_encoder", 0u, 8192u, 0u, cycles, golay_sum,
            "8192 Golay(23,12) polynomial encodes; not a full decoder");
    volatile uint32_t bit_sum = 0u;
    start = api->pmccntr_read();
    for (uint32_t i = 0u; i < 200000u; ++i) {
        uint32_t x = i * 0x9E3779B9u;
        bit_sum ^= (x >> (i & 15u)) ^ (x << ((i >> 4) & 15u)) ^ parity32(x);
    }
    cycles = api->pmccntr_read() - start;
    log_row(api, "integer_bitops", "integer", "shift_xor_parity", 0u, 200000u, 0u, cycles, bit_sum,
            "200000 shift/xor/parity iterations");
}

static void make_q15_twiddles(uint32_t n)
{
    for (uint32_t k = 0u; k < n / 2u; ++k) {
        float angle = -6.28318530718f * (float)k / (float)n;
        g_q15_tw_re[k] = (int16_t)(probe_cos(angle) * 32767.0f);
        g_q15_tw_im[k] = (int16_t)(probe_sin(angle) * 32767.0f);
    }
}

static void q15_fft(uint32_t n)
{
    uint32_t bits = 0u;
    for (uint32_t t = n; t > 1u; t >>= 1) ++bits;
    for (uint32_t i = 0u; i < n; ++i) {
        uint32_t j = bit_reverse(i, bits);
        if (i < j) {
            int16_t tr = g_q15_real[i], ti = g_q15_imag[i];
            g_q15_real[i] = g_q15_real[j]; g_q15_imag[i] = g_q15_imag[j];
            g_q15_real[j] = tr; g_q15_imag[j] = ti;
        }
    }
    for (uint32_t len = 2u; len <= n; len <<= 1) {
        uint32_t half = len >> 1, stride = n / len;
        for (uint32_t block = 0u; block < n; block += len) {
            for (uint32_t j = 0u; j < half; ++j) {
                uint32_t a = block + j, b = a + half, k = j * stride;
                int32_t br = g_q15_real[b], bi = g_q15_imag[b];
                int32_t wr = g_q15_tw_re[k], wi = g_q15_tw_im[k];
                int32_t tr = (wr * br - wi * bi) >> 15;
                int32_t ti = (wr * bi + wi * br) >> 15;
                int32_t ar = g_q15_real[a], ai = g_q15_imag[a];
                g_q15_real[a] = (int16_t)((ar + tr) >> 1);
                g_q15_imag[a] = (int16_t)((ai + ti) >> 1);
                g_q15_real[b] = (int16_t)((ar - tr) >> 1);
                g_q15_imag[b] = (int16_t)((ai - ti) >> 1);
            }
        }
    }
}

static void run_q15_fft(const fsx_api_t *api)
{
    const uint32_t n = 1024u;
    make_fft_signal(n);
    for (uint32_t i = 0u; i < n; ++i) {
        g_q15_real[i] = (int16_t)(g_fft_input[i] * 8000.0f);
        g_q15_imag[i] = 0;
    }
    make_q15_twiddles(n);
    uint32_t start = api->pmccntr_read();
    q15_fft(n);
    uint32_t cycles = api->pmccntr_read() - start;
    int32_t e7 = g_q15_imag[7] < 0 ? -g_q15_imag[7] : g_q15_imag[7];
    int32_t r13 = g_q15_real[13] < 0 ? -g_q15_real[13] : g_q15_real[13];
    uint32_t ok = (e7 > 3900 && e7 < 4200 && r13 > 900 && r13 < 1100) ? 1u : 0u;
    log_row(api, "q15_fft", "fixed", "1024", 0u, n, (uint32_t)r13, cycles, ok,
            ok ? "Q15 scaled two-tone comparison passed (flags=|re[13]|)"
               : "Q15 comparison failed");
}

static void run_dsp(const fsx_api_t *api)
{
    probe_cpu_info_t c = read_cpu_info();
    if (api->vfp_enabled == 0u || c.vfp_access != 15u) {
        log_row(api, "dsp", "skip", "VFP", 0u, 0u, 0u, 0u, api->vfp_enabled,
                "FSX reports VFP disabled; floating and NEON kernels are not called");
        run_integer_dsp(api);
        set_summary("VFP 未启用；整数测试完成 / VFP off; integer tests complete");
        return;
    }
    uint32_t float_cycles = bench_scalar_float(api);
    uint32_t float_ops_s = float_cycles ?
        (uint32_t)u64_div_u32((uint64_t)160000u * g_pmccntr_hz, float_cycles) : 0u;
    log_row(api, "scalar_float_mac", "float", "independent_accumulators", 0u, 160000u,
            0u, float_cycles, float_ops_s, "multiply-add FLOP/s; 20000 loops x 4 chains x 2 operations");
    uint32_t double_cycles = bench_scalar_double(api);
    uint32_t double_ops_s = double_cycles ?
        (uint32_t)u64_div_u32((uint64_t)160000u * g_pmccntr_hz, double_cycles) : 0u;
    log_row(api, "scalar_double_mac", "double", "independent_accumulators", 0u, 160000u,
            0u, double_cycles, double_ops_s, "multiply-add FLOP/s; 20000 loops x 4 chains x 2 operations");
    if (c.neon_regs != 0u) {
        uint32_t neon_cycles = bench_neon(api);
        uint32_t neon_ops_s = neon_cycles ?
            (uint32_t)u64_div_u32((uint64_t)640000u * g_pmccntr_hz, neon_cycles) : 0u;
        log_row(api, "neon_float_mac", "NEON", "4xfloat", 0u, 640000u,
                0u, neon_cycles, neon_ops_s, "multiply-add FLOP/s; 20000 loops x 4 vector VMLA x 4 lanes x 2 ops");
    } else {
        log_row(api, "neon_float_mac", "skip", "NEON", 0u, 0u, 0u, 0u, 0u,
                "MVFR0 A_SIMD registers field is zero");
    }
    run_fft_suite(api);
    run_complex_multiply(api);
    uint32_t fir32_cycles = run_fir(api, 32u);
    (void)run_fir(api, 64u); (void)run_fir(api, 128u);
    if (fir32_cycles) {
        uint64_t fir_samples_s = u64_div_u32((uint64_t)4096u * g_pmccntr_hz, fir32_cycles);
        uint32_t bandwidth_hz = (uint32_t)(fir_samples_s / 2u);
        if (bandwidth_hz > 6000u) bandwidth_hz = 6000u;
        g_cw_bandwidth_hz = bandwidth_hz;
        log_row(api, "cw_bandwidth_estimate", "inference", "32tap_FIR", 0u, 12000u,
                0u, fir32_cycles, bandwidth_hz,
                "rough max receive bandwidth Hz at 2x sampling; capped to 6 kHz Nyquist, excludes decoder overhead");
    }
    else g_cw_bandwidth_hz = 0u;
    run_math_functions(api);
    run_integer_dsp(api);
    run_q15_fft(api);
    set_summary_two("FT8 FFT eq/s x100=", g_ft8_frame_eq_x100,
                    " CW est Hz=", g_cw_bandwidth_hz,
                    " / see CSV for kernels");
    log_txt(api, "DSP summary: scalar float/double, NEON, FFT 256-8192, FIR and integer results are in CSV.");
    log_txt(api, g_summary);
}

static uint32_t run_audio_capture(const fsx_api_t *api)
{
    if (!api->audiocap_arm || !api->audiocap_status || !api->audiocap_disarm) {
        log_row(api, "audio", "skip", "AUDIOCAP", 0u, 0u, 0u, 0u, 0u, "FSX API lacks audio capture functions");
        return 0u;
    }
    uint32_t start = api->pmccntr_read();
    uint32_t armed = api->audiocap_arm(g_audio_buffer, AUDIO_CAPTURE_SAMPLES);
    uint32_t begin = api->pmccntr_read();
    uint32_t prev_samples = 0u, first_samples = 0u, first_cycles = 0u;
    uint32_t last_samples = 0u, last_cycles = 0u, has_first = 0u;
    uint32_t wait_limit = 3u * g_pmccntr_hz + (g_pmccntr_hz / 8u);
    while ((uint32_t)(api->pmccntr_read() - begin) < wait_limit) {
        uint32_t samples = 0u, frames = 0u, overflows = 0u, active = 0u, first = 0u, last = 0u;
        api->audiocap_status(&samples, &frames, &overflows, &active, &first, &last);
        uint32_t now_cyc = api->pmccntr_read();
        if (samples > prev_samples) {
            if (has_first == 0u) {
                has_first = 1u;
                first_samples = samples;
                first_cycles = now_cyc;
            }
            last_samples = samples;
            last_cycles = now_cyc;
            prev_samples = samples;
        }
        if (samples >= AUDIO_CAPTURE_SAMPLES || active == 0u) break;
        if (api->delay_ticks) api->delay_ticks(1);
    }
    uint32_t samples = 0u, frames = 0u, overflows = 0u, active = 0u, first = 0u, last = 0u;
    api->audiocap_status(&samples, &frames, &overflows, &active, &first, &last);
    uint32_t elapsed = api->pmccntr_read() - begin;
    api->audiocap_disarm();
    uint32_t rate = elapsed ? (uint32_t)u64_div_u32((uint64_t)samples * g_pmccntr_hz, elapsed) : 0u;
    log_row(api, "audio_capture", "probe", "AUDIOCAP_buffer", (uint32_t)(uintptr_t)g_audio_buffer,
            samples, 0u, elapsed, rate, "sample rate estimated from sample_count / PMCCNTR elapsed");
    log_row(api, "audio_frames", "probe", "AUDIOCAP", 0u, frames, 0u, elapsed, overflows,
            "overflows in value; first/last raw frame header in TXT");
    log_row(api, "audio_header", "probe", "first", 0u, 0u, 0u, 0u, first, "raw AF frame header");
    log_row(api, "audio_header", "probe", "last", 0u, 0u, 0u, 0u, last, "raw AF frame header");
    log_row(api, "audio_dma_candidate", "read_only", "FXP_plane0", AUDIO_DMA_START,
            AUDIO_DMA_END - AUDIO_DMA_START, 0u, 0u, 0u,
            "DMA arena address is inferred from FXP source; probe never writes it");
    {
        uint32_t cal_samples = 0u, cal_cycles = 0u, audio_hz = 0u;
        char audio_txt[112];
        uint32_t audio_len = 0u;
        if (has_first != 0u && last_samples > first_samples &&
            (last_samples - first_samples) >= 1600u && last_cycles > first_cycles) {
            cal_samples = last_samples - first_samples;
            cal_cycles = last_cycles - first_cycles;
        } else if (samples >= 1600u && elapsed > 0u) {
            cal_samples = samples;
            cal_cycles = elapsed;
        }
        if (cal_samples >= 1600u && cal_cycles > 0u) {
            audio_hz = (uint32_t)u64_div_u32(
                (uint64_t)cal_cycles * 16000u + (cal_samples / 2u), cal_samples);
            log_row(api, "pmccntr_rate_audio", "measure", "AUDIOCAP_16kHz", overflows,
                    cal_samples, frames, cal_cycles, audio_hz,
                    "PMCCNTR Hz derived from 16 kHz audio capture sample delta");
            append_text(audio_txt, sizeof(audio_txt), &audio_len, "PMCCNTR audio-ref Hz=");
            append_u32(audio_txt, sizeof(audio_txt), &audio_len, audio_hz);
            append_text(audio_txt, sizeof(audio_txt), &audio_len, " (delta_samples=");
            append_u32(audio_txt, sizeof(audio_txt), &audio_len, cal_samples);
            append_text(audio_txt, sizeof(audio_txt), &audio_len, ", 16000 Hz)");
        } else {
            log_row(api, "pmccntr_rate_audio", "skip", "AUDIOCAP_16kHz", overflows,
                    samples, frames, elapsed, 0u,
                    "audio samples < 1600; PMCCNTR audio calibration skipped");
            append_text(audio_txt, sizeof(audio_txt), &audio_len, "PMCCNTR audio-ref skipped: ");
            append_u32(audio_txt, sizeof(audio_txt), &audio_len, samples);
            append_text(audio_txt, sizeof(audio_txt), &audio_len, " samples (< 1600)");
        }
        log_txt(api, audio_txt);
    }
    set_summary_two(armed ? "Audio samples=" : "Audio arm failed; samples=", samples,
                    " rate=", rate, " Hz");
    (void)start;
    return samples;
}

static uint32_t norti_call(uint32_t offset)
{
    return PROBE_DISPLAY_BASE + offset;
}

typedef struct {
    uint32_t attr;
    uint32_t exinf;
    void (*entry)(uint32_t);
    uint32_t priority;
    uint32_t stack_bytes;
    void *stack;
    const char *name;
} probe_task_params_t;

static int32_t norti_create_task(uint32_t slot)
{
    typedef int32_t (*create_fn)(uint32_t, const probe_task_params_t *);
    probe_task_params_t p;
    p.attr = 0u; p.exinf = slot; p.entry = probe_norti_task_entry;
    p.priority = 8u; p.stack_bytes = TASK_BOOT_STACK_BYTES;
    p.stack = g_task_boot_stacks[slot]; p.name = "PROBE-RTOS";
    return ((create_fn)(uintptr_t)norti_call(PROBE_NORTI_CREAT_TASK))(0u, &p);
}

static int32_t norti_start_task(uint32_t tid, uint32_t slot)
{
    typedef int32_t (*start_fn)(int32_t, uint32_t);
    return ((start_fn)(uintptr_t)norti_call(PROBE_NORTI_START_TASK))((int32_t)tid, slot);
}

static int32_t norti_delay(uint32_t ticks)
{
    typedef int32_t (*delay_fn)(int32_t);
    return ((delay_fn)(uintptr_t)norti_call(PROBE_NORTI_DELAY))((int32_t)ticks);
}

static int32_t norti_create_sem(int32_t initial, int32_t max)
{
    typedef struct { uint32_t attr; int32_t initial; int32_t max; const char *name; } sem_params_t;
    typedef int32_t (*create_fn)(uint32_t, const sem_params_t *);
    sem_params_t p = {0u, initial, max, "PROBE-SEM"};
    return ((create_fn)(uintptr_t)norti_call(PROBE_NORTI_CREATE_SEM))(0u, &p);
}

__attribute__((noinline))
static int32_t norti_delete_sem(uint32_t id)
{
    typedef int32_t (*delete_fn)(uint32_t);
    return ((delete_fn)(uintptr_t)norti_call(PROBE_NORTI_DELETE_SEM))(id);
}

static int32_t norti_wait_sem(uint32_t id, int32_t timeout)
{
    typedef int32_t (*wait_fn)(uint32_t, int32_t);
    return ((wait_fn)(uintptr_t)norti_call(PROBE_NORTI_WAIT_SEM))(id, timeout);
}

static int32_t norti_signal_sem(uint32_t id)
{
    typedef int32_t (*signal_fn)(uint32_t);
    return ((signal_fn)(uintptr_t)norti_call(PROBE_NORTI_SIGNAL_SEM))(id);
}

static int32_t norti_change_priority(int32_t task_id, int32_t priority)
{
    typedef int32_t (*change_fn)(int32_t, int32_t);
    return ((change_fn)(uintptr_t)norti_call(PROBE_NORTI_CHANGE_PRI))(task_id, priority);
}

static int32_t norti_create_flag(void)
{
    typedef struct { uint32_t attr; uint32_t initial_pattern; const char *name; } flag_params_t;
    typedef int32_t (*create_fn)(uint32_t, const flag_params_t *);
    const flag_params_t p = {0u, 0u, "PROBE-FLAG"};
    return ((create_fn)(uintptr_t)norti_call(PROBE_NORTI_CREATE_FLG))(0u, &p);
}

static int32_t norti_clear_flag(uint32_t id, uint32_t pattern)
{
    typedef int32_t (*clear_fn)(uint32_t, uint32_t);
    return ((clear_fn)(uintptr_t)norti_call(PROBE_NORTI_CLEAR_FLG))(id, pattern);
}

static int32_t norti_set_flag(uint32_t id, uint32_t pattern)
{
    typedef int32_t (*set_fn)(uint32_t, uint32_t);
    return ((set_fn)(uintptr_t)norti_call(PROBE_NORTI_SET_FLG))(id, pattern);
}

static int32_t norti_wait_flag(uint32_t id, uint32_t pattern,
                               uint32_t mode, uint32_t *observed, int32_t timeout)
{
    typedef int32_t (*wait_fn)(uint32_t, uint32_t, uint32_t, uint32_t *, int32_t);
    return ((wait_fn)(uintptr_t)norti_call(PROBE_NORTI_WAIT_FLG))(
        id, pattern, mode, observed, timeout);
}

uint32_t probe_task_prepare(uint32_t slot, uint32_t *out_stack_top)
{
    if (slot >= MAX_RTOS_TASKS || !out_stack_top) return 0u;
    *out_stack_top = g_tasks[slot].stack_top;
    return *out_stack_top != 0u;
}

void probe_task_finish(uint32_t slot)
{
    if (slot < MAX_RTOS_TASKS) g_tasks[slot].done = 1u;
}

void probe_task_body(uint32_t slot)
{
    if (slot >= MAX_RTOS_TASKS) return;
    volatile probe_task_slot_t *s = &g_tasks[slot];
    uint32_t p = s->target_priority;
    if (p < 4u || p > 8u) p = 8u;
    (void)norti_change_priority(0, (int32_t)p);
    s->ready = 1u;
    (void)norti_signal_sem(g_task_ready_sem);
    if (s->run_mode == 1u) {
        for (;;) {
            if (norti_wait_sem(g_task_start_sem, 30) != 0) continue;
            if (s->stop) break;
            for (uint32_t i = 0u; i < s->iterations; ++i)
                s->counter = (s->counter * 1664525u + 1013904223u) ^ (i >> 2);
            ++g_task_cycle_count;
            (void)norti_signal_sem(g_task_done_sem);
        }
    } else if (s->run_mode == 2u) {
        while (!s->stop) {
            s->counter = s->counter * 1664525u + 1013904223u;
            ++s->iterations;
            if ((s->iterations & 0x3FFu) == 0u) (void)norti_delay(1u);
        }
    } else {
        while (norti_wait_sem(g_task_stop_sem, 30) != 0) { if (s->stop) break; }
    }
}

static uint32_t stack_used(uint32_t slot)
{
    uint8_t *p = g_task_stacks[slot];
    uint32_t keep = 0u;
    while (keep < TASK_STACK_BYTES && p[keep] == 0xA5u) ++keep;
    return TASK_STACK_BYTES - keep;
}

static uint32_t wait_task_ready(const fsx_api_t *api, uint32_t slot, uint32_t timeout_cycles)
{
    uint32_t start = api->pmccntr_read();
    while (!g_tasks[slot].ready &&
           (uint32_t)(api->pmccntr_read() - start) < timeout_cycles) {
        if (api->delay_ticks) api->delay_ticks(1);
    }
    return g_tasks[slot].ready;
}

static uint32_t wait_task_exit(const fsx_api_t *api, uint32_t slot, uint32_t timeout_cycles)
{
    uint32_t start = api->pmccntr_read();
    while (!g_tasks[slot].done &&
           (uint32_t)(api->pmccntr_read() - start) < timeout_cycles) {
        if (api->delay_ticks) api->delay_ticks(1);
    }
    return g_tasks[slot].done;
}

static void run_semaphore_roundtrip(const fsx_api_t *api, uint32_t slot)
{
    volatile probe_task_slot_t *s = &g_tasks[slot];
    s->ready = 0u; s->done = 0u; s->stop = 0u;
    s->run_mode = 1u; s->target_priority = 6u; s->iterations = 256u;
    s->counter = 0x13579BDFu; g_task_cycle_count = 0u;
    if (norti_start_task(s->tid, slot) != 0 ||
        !wait_task_ready(api, slot, 2u * g_pmccntr_hz)) {
        log_row(api, "rtos_roundtrip", "skip", "semaphore", 0u, 0u, 0u, 0u,
                (uint32_t)s->tid, "restarting dormant probe task failed");
        return;
    }

    uint32_t total_cycles = 0u, completed = 0u, failures = 0u;
    const uint32_t count = 100u;
    for (uint32_t i = 0u; i < count; ++i) {
        uint32_t start = api->pmccntr_read();
        if (norti_signal_sem(g_task_start_sem) != 0 ||
            norti_wait_sem(g_task_done_sem, 50) != 0) {
            ++failures;
            break;
        }
        total_cycles += api->pmccntr_read() - start;
        ++completed;
    }
    s->stop = 1u;
    (void)norti_signal_sem(g_task_start_sem);
    (void)wait_task_exit(api, slot, 2u * g_pmccntr_hz);
    uint32_t average = completed ? total_cycles / completed : 0u;
    log_row(api, "semaphore_roundtrip", failures ? "partial" : "complete",
            "root-task-to-worker", 0u, s->iterations, 0u, average, completed,
            failures ? "cycles per completed wake/compute/signal exchange; timeout or service error occurred" :
                      "cycles per completed wake/compute/signal exchange; 100 target round trips");
    log_row(api, "task_switch", failures ? "partial" : "complete", "probe-worker",
            0u, 0u, 0u, total_cycles, g_task_cycle_count,
            "worker exchanges completed; includes semaphore wait/signal and 256 integer iterations");
}

static void run_priority_probe(const fsx_api_t *api, uint32_t slot)
{
    static const uint32_t priorities[] = {4u, 5u, 6u, 7u, 8u};
    volatile probe_task_slot_t *s = &g_tasks[slot];
    for (uint32_t p = 0u; p < sizeof(priorities) / sizeof(priorities[0]); ++p) {
        s->ready = 0u; s->done = 0u; s->stop = 0u;
        s->run_mode = 2u; s->target_priority = priorities[p];
        s->iterations = 0u; s->counter = 0x2468ACE1u;
        if (norti_start_task(s->tid, slot) != 0 ||
            !wait_task_ready(api, slot, 2u * g_pmccntr_hz)) {
            log_row(api, "priority", "skip", "NORTi", 0u, 0u, priorities[p], 0u,
                    (uint32_t)s->tid, "restarting dormant probe task failed");
            break;
        }
        show_message(api,
                     g_ui_language == FSX_LANG_ZH ? "NORTi 优先级调度" : "NORTi priority scheduling",
                     g_ui_language == FSX_LANG_ZH ? "后台任务运行 1 秒；请按几次按键" : "Background task runs for 1 second; press keys",
                     g_ui_language == FSX_LANG_ZH ? "按键事件会计数；任务每 1024 次主动让出" : "Key events are counted; worker yields every 1024 iterations");
        uint32_t key_presses = 0u, root_loops = 0u;
        uint32_t start = api->pmccntr_read();
        while ((uint32_t)(api->pmccntr_read() - start) < g_pmccntr_hz) {
            if (api->pop_key_event) {
                uint16_t code = 0u; uint8_t subtype = 0u;
                if (api->pop_key_event(&code, &subtype) && subtype == FSX_KEY_PRESS)
                    ++key_presses;
            }
            if ((root_loops % 10u) == 0u)
                draw_menu(api, ITEM_RTOS,
                          g_ui_language == FSX_LANG_ZH ? "后台任务与菜单刷新中" : "Worker active; menu refresh running");
            if (api->delay_ticks) api->delay_ticks(1);
            ++root_loops;
        }
        uint32_t elapsed = api->pmccntr_read() - start;
        uint32_t worker_count = s->iterations;
        s->stop = 1u;
        (void)wait_task_exit(api, slot, 2u * g_pmccntr_hz);
        log_row(api, "priority", "observed", "background-task", 0u, 0u,
                priorities[p], elapsed, worker_count,
                "worker loop count during interval; root loop count and key press count in adjacent rows");
        log_row(api, "priority_root", "responsive", "FSX-root", 0u, 0u,
                priorities[p], elapsed, root_loops,
                "root iterations while worker active; higher-priority work yields every 1024 updates");
        log_row(api, "priority_keys", "observed", "FSX-input", 0u, 0u,
                priorities[p], elapsed, key_presses,
                "number of key-press events consumed during the one-second interval");
    }
}

static void run_flag_probe(const fsx_api_t *api)
{
    int32_t fid = norti_create_flag();
    if (fid <= 0) {
        log_row(api, "event_flag", "skip", "NORTi", 0u, 0u, 0u, 0u,
                (uint32_t)fid, "cre_flg failed");
        return;
    }
    uint32_t observed = 0u;
    uint32_t start = api->pmccntr_read();
    int32_t set_rc = norti_set_flag((uint32_t)fid, 1u);
    int32_t wait_rc = set_rc == 0 ? norti_wait_flag((uint32_t)fid, 1u, 4u, &observed, 30) : -1;
    int32_t clear_rc = norti_clear_flag((uint32_t)fid, 0u);
    uint32_t cycles = api->pmccntr_read() - start;
    log_row(api, "event_flag_roundtrip", (set_rc == 0 && wait_rc == 0 && (observed & 1u)) ? "complete" : "failure",
            "set/wait-clear", 0u, 0u, 0u, cycles, observed,
            "set_flg then OR+CLR twai_flg then clr_flg(0); no verified delete-flag service");
    log_row(api, "event_flag_cleanup", clear_rc == 0 ? "cleared" : "failure", "NORTi",
            0u, 0u, 0u, 0u, (uint32_t)fid,
            "flag object remains dormant until reboot because del_flg address is not verified");
}

static uint32_t run_task_count_probe(const fsx_api_t *api)
{
    if (!api_runtime_task_gate()) {
        log_row(api, "rtos", "skip", "ROM_prefix", PROBE_DISPLAY_BASE + g_bad_rom_offset,
                16u, 0u, 0u, g_bad_rom_offset,
                "first NORTi service prefix mismatch; no NORTi service called");
        return 0u;
    }
    g_task_ready_sem = (uint32_t)norti_create_sem(0, (int32_t)MAX_RTOS_TASKS + 2);
    g_task_start_sem = (uint32_t)norti_create_sem(0, 1);
    g_task_done_sem = (uint32_t)norti_create_sem(0, 1);
    g_task_stop_sem = (uint32_t)norti_create_sem(0, (int32_t)MAX_RTOS_TASKS + 2);
    if ((int32_t)g_task_ready_sem <= 0 || (int32_t)g_task_start_sem <= 0 ||
        (int32_t)g_task_done_sem <= 0 || (int32_t)g_task_stop_sem <= 0) {
        log_row(api, "rtos", "skip", "semaphore", 0u, 0u, 0u, 0u, 0u, "semaphore creation failed");
        if ((int32_t)g_task_start_sem > 0) (void)norti_delete_sem(g_task_start_sem);
        if ((int32_t)g_task_done_sem > 0) (void)norti_delete_sem(g_task_done_sem);
        if ((int32_t)g_task_stop_sem > 0) (void)norti_delete_sem(g_task_stop_sem);
        if ((int32_t)g_task_ready_sem > 0) (void)norti_delete_sem(g_task_ready_sem);
        g_task_ready_sem = 0u; g_task_start_sem = 0u; g_task_done_sem = 0u; g_task_stop_sem = 0u;
        return 0u;
    }
    uint32_t made = 0u;
    for (uint32_t slot = 0u; slot < MAX_RTOS_TASKS; ++slot) {
        g_tasks[slot].stack_top = ((uint32_t)(uintptr_t)&g_task_stacks[slot][TASK_STACK_BYTES]) & ~7u;
        g_tasks[slot].ready = 0u; g_tasks[slot].done = 0u; g_tasks[slot].stop = 0u;
        g_tasks[slot].run_mode = 0u; g_tasks[slot].target_priority = 8u;
        g_tasks[slot].counter = 0u; g_tasks[slot].iterations = 0u;
        for (uint32_t i = 0u; i < TASK_STACK_BYTES; ++i) g_task_stacks[slot][i] = 0xA5u;
        int32_t tid = norti_create_task(slot);
        if (tid <= 0) {
            log_row(api, "task_create", "limit", "NORTi", 0u, 0u, 0u, 0u, slot,
                    "cre_tsk rejected next task; all started tasks are stopped cooperatively");
            break;
        }
        g_tasks[slot].tid = (uint32_t)tid;
        if (norti_start_task((uint32_t)tid, slot) != 0) {
            log_row(api, "task_start", "failure", "NORTi", 0u, 0u, 0u, 0u, (uint32_t)tid,
                    "sta_tsk returned an error");
            break;
        }
        ++made;
        uint32_t wait_start = api->pmccntr_read();
        while (!g_tasks[slot].ready && (uint32_t)(api->pmccntr_read() - wait_start) < 2u * g_pmccntr_hz)
            if (api->delay_ticks) api->delay_ticks(1);
        log_row(api, "task_started", g_tasks[slot].ready ? "ready" : "timeout", "NORTi", 0u, TASK_STACK_BYTES, 0u,
                api->pmccntr_read() - wait_start, (uint32_t)tid,
                g_tasks[slot].ready ? "task announced ready and waits for stop; task count probe cap is 16" :
                                      "task did not announce ready before timeout; still requests cooperative stop");
    }
    for (uint32_t slot = 0u; slot < made; ++slot) {
        g_tasks[slot].stop = 1u;
        (void)norti_signal_sem(g_task_stop_sem);
    }
    uint32_t deadline = api->pmccntr_read();
    while ((uint32_t)(api->pmccntr_read() - deadline) < 3u * g_pmccntr_hz) {
        uint32_t all_done = 1u;
        for (uint32_t slot = 0u; slot < made; ++slot) if (!g_tasks[slot].done) all_done = 0u;
        if (all_done) break;
        if (api->delay_ticks) api->delay_ticks(1);
    }
    uint32_t done = 0u;
    for (uint32_t slot = 0u; slot < made; ++slot) {
        if (g_tasks[slot].done) ++done;
        log_row(api, "task_stack", "watermark", "custom_stack", (uint32_t)(uintptr_t)g_task_stacks[slot],
                TASK_STACK_BYTES, 0u, 0u, stack_used(slot), "stack bytes overwritten from 0xA5 fill");
    }
    log_row(api, "task_count", "observed", "NORTi", 0u, 0u, 0u, 0u, made,
            made == MAX_RTOS_TASKS ? "at least 16 created; probe ceiling reached" : "first create/start capacity limit observed");
    log_row(api, "task_exit", "cooperative", "NORTi", 0u, 0u, 0u, 0u, done,
            "entry returned through ext_tsk; no ter_tsk/del_tsk call was made");
    log_row(api, "task_delete", "unresolved", "NORTi", 0u, 0u, 0u, 0u, 0u,
            "FXP V2 wrapper exposes no verified del_tsk; dormant task TCBs remain until radio reboot");
    log_row(api, "ter_tsk", "skipped", "NORTi", 0u, 0u, 0u, 0u, 0u,
            "no verified entry address; forced termination while holding a semaphore is not attempted");
    if (made > 0u && g_tasks[0].done) {
        run_semaphore_roundtrip(api, 0u);
        run_priority_probe(api, 0u);
    }
    run_flag_probe(api);
    (void)norti_delete_sem(g_task_start_sem); (void)norti_delete_sem(g_task_done_sem);
    (void)norti_delete_sem(g_task_stop_sem); (void)norti_delete_sem(g_task_ready_sem);
    g_task_ready_sem = 0u; g_task_start_sem = 0u; g_task_done_sem = 0u; g_task_stop_sem = 0u;
    set_summary_two("Tasks created=", made, " exited=", done,
                    " / reboot to reclaim NORTi slots");
    log_txt(api, "RTOS summary:");
    log_txt(api, g_summary);
    return made;
}

__attribute__((weak)) uint32_t v3_bridge_rtos_available(void) { return 0u; }
__attribute__((weak)) int32_t v3_bridge_rtos_lease_stacks(uint32_t bytes, uint32_t exclude_addr,
                                                           uint32_t *out_token, void **out_base)
{ (void)bytes; (void)exclude_addr; (void)out_token; (void)out_base; return -2; }
__attribute__((weak)) int32_t v3_bridge_rtos_release(uint32_t token) { (void)token; return -2; }
__attribute__((weak)) int32_t v3_bridge_rtos_task_create(void (*entry)(void *), void *arg, void *stack,
                                                          uint32_t stack_bytes, uint32_t priority,
                                                          const char *name, uint32_t *out_task)
{ (void)entry; (void)arg; (void)stack; (void)stack_bytes; (void)priority; (void)name; (void)out_task; return -2; }
__attribute__((weak)) int32_t v3_bridge_rtos_task_wait(uint32_t task, uint32_t timeout_ms)
{ (void)task; (void)timeout_ms; return -2; }
__attribute__((weak)) int32_t v3_bridge_rtos_task_request_stop(uint32_t task) { (void)task; return -2; }
__attribute__((weak)) uint32_t v3_bridge_rtos_task_should_stop(uint32_t task) { (void)task; return 1u; }

typedef struct {
    volatile uint32_t handle;
    volatile uint32_t ready;
    volatile uint32_t done;
    volatile uint32_t stop;
    volatile uint32_t mode;
    volatile uint32_t iterations;
    volatile uint32_t counter;
} probe_v3_worker_t;

static probe_v3_worker_t g_v3_workers[5];
static uint32_t g_v3_rtos_lease_token;
static uint32_t g_v3_rtos_stack_base;
#define V3_PROBE_STACK_BYTES 2048u

static void probe_v3_worker_entry(void *arg)
{
    volatile probe_v3_worker_t *w = (volatile probe_v3_worker_t *)arg;
    if (!w)
        return;
    w->ready = 1u;
    if (w->mode == 1u) {
        (void)norti_signal_sem(g_task_ready_sem);
        while (!w->stop && !v3_bridge_rtos_task_should_stop(w->handle)) {
            if (norti_wait_sem(g_task_start_sem, 10) != 0)
                continue;
            if (w->stop || v3_bridge_rtos_task_should_stop(w->handle))
                break;
            for (uint32_t i = 0u; i < 256u; ++i)
                w->counter = (w->counter * 1664525u + 1013904223u) ^ (i >> 2);
            ++g_task_cycle_count;
            (void)norti_signal_sem(g_task_done_sem);
        }
    } else if (w->mode == 2u) {
        while (!w->stop && !v3_bridge_rtos_task_should_stop(w->handle)) {
            w->counter = w->counter * 1664525u + 1013904223u;
            ++w->iterations;
            if ((w->iterations & 0x3FFu) == 0u)
                (void)norti_delay(1u);
        }
    } else {
        while (!w->stop && !v3_bridge_rtos_task_should_stop(w->handle))
            (void)norti_delay(1u);
    }
    w->done = 1u;
}

static uint32_t v3_stack_used(uint32_t base)
{
    const uint8_t *p = (const uint8_t *)(uintptr_t)base;
    uint32_t keep = 0u;
    while (keep < V3_PROBE_STACK_BYTES && p[keep] == 0xA5u)
        ++keep;
    return V3_PROBE_STACK_BYTES - keep;
}

static void run_v3_rtos_probe(const fsx_api_t *api)
{
    void *arena = 0;
    uint32_t token = 0u;
    const uint32_t total_stack_bytes = 5u * V3_PROBE_STACK_BYTES;
    if (v3_bridge_rtos_lease_stacks(total_stack_bytes,
                                     (uint32_t)(uintptr_t)g_csv_log_buffer,
                                     &token, &arena) != 0 || !arena) {
        log_row(api, "rtos", "skip", "v3_mem_lease", 0u, total_stack_bytes, 0u, 0u, 0u,
                "failed to lease stack arena for v3 RTOS test");
        set_summary("v3 RTOS: 内存租用失败 / stack lease failed");
        return;
    }
    g_v3_rtos_lease_token = token;
    g_v3_rtos_stack_base = (uint32_t)(uintptr_t)arena;

    volatile uint8_t *sb = (volatile uint8_t *)arena;
    for (uint32_t i = 0u; i < total_stack_bytes; ++i)
        sb[i] = 0xA5u;

    uint32_t handles[5] = {0u, 0u, 0u, 0u, 0u};
    uint32_t made = 0u;
    int32_t fifth_rc = 0;
    for (uint32_t slot = 0u; slot < 5u; ++slot) {
        volatile probe_v3_worker_t *w = &g_v3_workers[slot];
        w->handle = 0u; w->ready = 0u; w->done = 0u; w->stop = 0u;
        w->mode = 0u; w->iterations = 0u; w->counter = 0x1357u + slot;
        void *stk = (void *)(uintptr_t)(g_v3_rtos_stack_base + slot * V3_PROBE_STACK_BYTES);
        uint32_t h = 0u;
        int32_t rc = v3_bridge_rtos_task_create(probe_v3_worker_entry, (void *)w,
                                                stk, V3_PROBE_STACK_BYTES, 8u,
                                                "probe-v3", &h);
        if (rc != 0) {
            fifth_rc = rc;
            log_row(api, "v3_task_limit", "observed", "v3_rtos", 0u, 0u,
                    (uint32_t)rc, 0u, slot,
                    "v3 task slot limit reached (expected 4); no TCB leaked");
            break;
        }
        w->handle = h;
        handles[made++] = h;
        uint32_t t0 = api->pmccntr_read();
        for (uint32_t wt = 0u; wt < 20u && !w->ready; ++wt) {
            if (api->delay_ticks) api->delay_ticks(1);
        }
        log_row(api, "v3_task_started", w->ready ? "ready" : "timeout", "v3_rtos",
                (uint32_t)(uintptr_t)stk, V3_PROBE_STACK_BYTES, 0u,
                api->pmccntr_read() - t0, h,
                "v3 RTOS task_create status");
    }

    uint32_t reclaimed = 0u;
    for (uint32_t i = 0u; i < made; ++i) {
        g_v3_workers[i].stop = 1u;
        (void)v3_bridge_rtos_task_request_stop(handles[i]);
    }
    for (uint32_t i = 0u; i < made; ++i) {
        if (v3_bridge_rtos_task_wait(handles[i], 2000u) == 0)
            ++reclaimed;
        uint32_t used = v3_stack_used(g_v3_rtos_stack_base + i * V3_PROBE_STACK_BYTES);
        log_row(api, "v3_task_stack", "watermark", "leased_stack",
                g_v3_rtos_stack_base + i * V3_PROBE_STACK_BYTES,
                V3_PROBE_STACK_BYTES, 0u, 0u, used,
                "stack high-water mark from 0xA5 fill");
    }
    log_row(api, "v3_task_count", "observed", "v3_rtos", 0u, 0u, (uint32_t)fifth_rc,
            0u, made, "max concurrent v3 tasks created");
    log_row(api, "v3_task_exit", reclaimed == made ? "reclaimed" : "partial", "v3_rtos",
            0u, 0u, 0u, 0u, reclaimed,
            "all v3 task slots joined and recycled via task_wait");

    /* Confirm slot reclamation by creating & joining a replacement task in slot 0. */
    uint32_t verify_reclaim = 0u;
    if (made > 0u) {
        volatile probe_v3_worker_t *w = &g_v3_workers[0];
        w->handle = 0u; w->ready = 0u; w->done = 0u; w->stop = 0u; w->mode = 0u;
        uint32_t rh = 0u;
        if (v3_bridge_rtos_task_create(probe_v3_worker_entry, (void *)w,
                                       (void *)(uintptr_t)g_v3_rtos_stack_base,
                                       V3_PROBE_STACK_BYTES, 8u, "probe-reclaim", &rh) == 0) {
            w->handle = rh;
            w->stop = 1u;
            (void)v3_bridge_rtos_task_request_stop(rh);
            if (v3_bridge_rtos_task_wait(rh, 2000u) == 0)
                verify_reclaim = 1u;
        }
        log_row(api, "v3_task_reclaim", verify_reclaim ? "complete" : "failure",
                "v3_rtos", 0u, 0u, 0u, 0u, verify_reclaim,
                "post-wait relaunch into reclaimed slot");
    }

    if (api_runtime_task_gate()) {
        g_task_ready_sem = (uint32_t)norti_create_sem(0, 2);
        g_task_start_sem = (uint32_t)norti_create_sem(0, 1);
        g_task_done_sem = (uint32_t)norti_create_sem(0, 1);
        if ((int32_t)g_task_ready_sem > 0 && (int32_t)g_task_start_sem > 0 &&
            (int32_t)g_task_done_sem > 0) {
            volatile probe_v3_worker_t *w = &g_v3_workers[0];
            w->handle = 0u; w->ready = 0u; w->done = 0u; w->stop = 0u; w->mode = 1u;
            w->counter = 0x13579BDFu; g_task_cycle_count = 0u;
            uint32_t sh = 0u;
            if (v3_bridge_rtos_task_create(probe_v3_worker_entry, (void *)w,
                                           (void *)(uintptr_t)g_v3_rtos_stack_base,
                                           V3_PROBE_STACK_BYTES, 6u, "probe-sem", &sh) == 0) {
                w->handle = sh;
                for (uint32_t wt = 0u; wt < 20u && !w->ready; ++wt) {
                    if (api->delay_ticks) api->delay_ticks(1);
                }
                uint32_t total_cycles = 0u, completed = 0u, failures = 0u;
                for (uint32_t i = 0u; i < 100u && w->ready; ++i) {
                    uint32_t st = api->pmccntr_read();
                    if (norti_signal_sem(g_task_start_sem) != 0 ||
                        norti_wait_sem(g_task_done_sem, 20) != 0) {
                        ++failures;
                        break;
                    }
                    total_cycles += api->pmccntr_read() - st;
                    ++completed;
                }
                w->stop = 1u;
                (void)v3_bridge_rtos_task_request_stop(sh);
                (void)norti_signal_sem(g_task_start_sem);
                (void)v3_bridge_rtos_task_wait(sh, 2000u);
                uint32_t average = completed ? total_cycles / completed : 0u;
                log_row(api, "semaphore_roundtrip", failures ? "partial" : "complete",
                        "v3-worker", 0u, 256u, 0u, average, completed,
                        "cycles per wait/signal exchange via v3 worker task");
                log_row(api, "task_switch", failures ? "partial" : "complete", "v3-worker",
                        0u, 0u, 0u, total_cycles, g_task_cycle_count,
                        "v3 worker exchanges completed");
            }
        }
        if ((int32_t)g_task_start_sem > 0) (void)norti_delete_sem(g_task_start_sem);
        if ((int32_t)g_task_done_sem > 0) (void)norti_delete_sem(g_task_done_sem);
        if ((int32_t)g_task_ready_sem > 0) (void)norti_delete_sem(g_task_ready_sem);
        g_task_ready_sem = 0u; g_task_start_sem = 0u; g_task_done_sem = 0u;

        static const uint32_t prios[] = {4u, 6u, 8u};
        for (uint32_t pi = 0u; pi < 3u; ++pi) {
            volatile probe_v3_worker_t *w = &g_v3_workers[0];
            w->handle = 0u; w->ready = 0u; w->done = 0u; w->stop = 0u;
            w->mode = 2u; w->iterations = 0u; w->counter = 0x2468ACE1u;
            uint32_t ph = 0u;
            if (v3_bridge_rtos_task_create(probe_v3_worker_entry, (void *)w,
                                           (void *)(uintptr_t)g_v3_rtos_stack_base,
                                           V3_PROBE_STACK_BYTES, prios[pi], "probe-pri", &ph) != 0)
                break;
            w->handle = ph;
            uint32_t t0 = api->pmccntr_read();
            uint32_t root_loops = 0u;
            for (uint32_t tk = 0u; tk < 15u; ++tk) {
                if (api->delay_ticks) api->delay_ticks(1);
                ++root_loops;
            }
            uint32_t elapsed = api->pmccntr_read() - t0;
            uint32_t worker_cnt = w->iterations;
            w->stop = 1u;
            (void)v3_bridge_rtos_task_request_stop(ph);
            (void)v3_bridge_rtos_task_wait(ph, 2000u);
            log_row(api, "priority", "observed", "v3-worker", 0u, 0u,
                    prios[pi], elapsed, worker_cnt,
                    "v3 worker loop count during scheduling window");
            log_row(api, "priority_root", "responsive", "FSX-root", 0u, 0u,
                    prios[pi], elapsed, root_loops,
                    "root iterations while v3 worker active");
        }
    } else {
        log_row(api, "semaphore_roundtrip", "skip", "ROM_prefix",
                PROBE_DISPLAY_BASE + g_bad_rom_offset, 16u, 0u, 0u, g_bad_rom_offset,
                "shared ROM signature mismatch");
    }

    (void)v3_bridge_rtos_release(g_v3_rtos_lease_token);
    g_v3_rtos_lease_token = 0u;
    g_v3_rtos_stack_base = 0u;
    set_summary_two("v3 tasks=", made, " reclaimed=", reclaimed,
                    verify_reclaim ? " / 0 leaked" : " / reclaim check failed");
    log_txt(api, "v3 RTOS summary:");
    log_txt(api, g_summary);
}

static void run_rtos(const fsx_api_t *api)
{
    if (v3_bridge_rtos_available()) {
        if (!confirm_danger(api,
                            g_ui_language == FSX_LANG_ZH ? "测试 v3 RTOS 接口与调度" : "Measure v3 RTOS tasks/semaphores",
                            g_ui_language == FSX_LANG_ZH ? "通过 v3 rtos 接口测试最多 4 个并发任务并回收全部资源" : "Measures up to 4 v3 tasks, stack watermark, semaphore roundtrip, and clean reclamation")) {
            log_row(api, "rtos", "cancelled", "v3_rtos", 0u, 0u, 0u, 0u, 0u, "user cancelled confirmation");
            set_summary("已取消 RTOS 测试 / RTOS probe cancelled");
            return;
        }
        run_v3_rtos_probe(api);
        return;
    }
    if (!confirm_danger(api,
                        g_ui_language == FSX_LANG_ZH ? "危险项：创建 NORTi 任务" : "Danger: create NORTi tasks",
                        g_ui_language == FSX_LANG_ZH ? "最多尝试 16 个协作任务；未验证 ter_tsk/del_tsk，结束后建议重启电台" : "Up to 16 cooperative tasks; no verified ter_tsk/del_tsk, reboot recommended afterward")) {
        log_row(api, "rtos", "cancelled", "NORTi", 0u, 0u, 0u, 0u, 0u, "user cancelled confirmation");
        set_summary("已取消 RTOS 测试 / RTOS probe cancelled");
        return;
    }
    (void)run_task_count_probe(api);
}

static void run_safe_all(const fsx_api_t *api)
{
    log_cache_snapshot(api);
    flush_pending_logs(api);
    run_bandwidth(api);
    flush_pending_logs(api);
    run_memory_sentinel(api);
    flush_pending_logs(api);
    run_dsp(api);
    flush_pending_logs(api);
    (void)run_audio_capture(api);
    flush_pending_logs(api);
    log_row(api, "safe_all", "complete", "safe_subset", 0u, 0u, 0u, 0u, 0u,
            "cache WB and RTOS task stress deliberately excluded from all-safe run");
    set_summary_two("max MB/s x0.01=", g_max_bw100,
                    " changed pages=", g_changed_sentinel_pages,
                    " / all safe probes complete");
}

__attribute__((used))
uint32_t probe_unicorn_menu_hit(int32_t x, int32_t y)
{
    int32_t row = menu_item_from_touch(x, y);
    return row < 0 ? 0xFFFFFFFFu : (uint32_t)row;
}

__attribute__((used))
void probe_unicorn_menu_render(const fsx_api_t *api, uint32_t selected)
{
    g_ui_language = FSX_LANG_EN;
    draw_menu(api, (int32_t)(selected % ITEM_COUNT), "Unicorn menu render");
}

__attribute__((used))
uint32_t probe_unicorn_sentinel_test(uint32_t page, uint32_t corrupt_index)
{
    probe_sentinel_t s;
    sentinel_capture_page(&s, page, 0u);
    if (corrupt_index < 4u) {
        uint32_t addr = (corrupt_index < 2u) ? page + corrupt_index * 4u : page + PAGE_BYTES - 8u + (corrupt_index - 2u) * 4u;
        *(volatile uint32_t *)(uintptr_t)addr ^= 0xFFFFFFFFu;
    }
    uint32_t values[4];
    uint32_t mask = sentinel_read_mask(&s, values);
    for (uint32_t j = 0u; j < 4u; ++j) {
        uint32_t addr = (j < 2u) ? page + j * 4u : page + PAGE_BYTES - 8u + (j - 2u) * 4u;
        *(volatile uint32_t *)(uintptr_t)addr = s.original[j];
    }
    return mask;
}

__attribute__((used))
uint32_t probe_unicorn_metadata_test(const fsx_api_t *api, char *out, uint32_t capacity)
{
    if (!api || !out || capacity == 0u)
        return 0u;
    g_safe_span_count = 1u;
    g_safe_spans[0].base = 0x21000000u;
    g_safe_spans[0].size = PAGE_BYTES;
    g_safe_spans[0].flags = FSX_MEM_READ | FSX_MEM_WRITE | FSX_MEM_CACHEABLE;
    g_safe_spans[0].kind = 0u;
    g_sentinel_count = 1u;
    g_sentinel_metadata_corrupt_events = 0u;
    sentinel_capture_page(&g_sentinels[0], g_safe_spans[0].base, 0u);
    probe_copy_table((uint8_t *)&g_sentinel_baseline[0],
                     (const uint8_t *)&g_sentinels[0],
                     (uint32_t)sizeof(g_sentinels[0]));
    g_sentinel_metadata_crc = probe_crc32((const uint8_t *)g_sentinels,
                                           (uint32_t)sizeof(g_sentinels[0]));
    g_sentinels[0].page = 0x60477064u;
    g_csv_log_used = 0u;
    g_csv_log_truncated = 0u;
    g_csv_log_dirty = 0u;
    g_csv_ok = 1u;
    g_csv_log_buffer[0] = '\0';
    (void)monitor_sentinels(api, 0u);
    uint32_t n = g_csv_log_used;
    if (n > capacity)
        n = capacity;
    for (uint32_t i = 0u; i < n; ++i)
        out[i] = g_csv_log_buffer[i];
    g_csv_ok = 0u;
    sentinel_restore_page(&g_sentinels[0]);
    return n;
}

__attribute__((used))
uint32_t probe_unicorn_log_session_test(const fsx_api_t *api)
{
    g_ui_language = FSX_LANG_EN;
    g_unicorn_safe_test_mode = 1u;
    probe_log_begin(api, "all safe probes");
    run_safe_all(api);
    log_row(api, "summary", "complete", "all safe probes", 0u, 0u, 0u, 0u,
            g_csv_ok, "CSV rows complete; TXT summary follows");
    probe_log_end(api, "all safe probes");
    g_unicorn_safe_test_mode = 0u;
    return g_save_ok;
}

__attribute__((used))
uint32_t probe_unicorn_log_truncation_test(const fsx_api_t *api)
{
    char long_line[LOG_ROW_BYTES];
    g_ui_language = FSX_LANG_EN;
    g_unicorn_safe_test_mode = 1u;
    probe_log_begin(api, "buffer truncation test");
    for (uint32_t i = 0u; i + 1u < sizeof(long_line); ++i)
        long_line[i] = 'T';
    long_line[sizeof(long_line) - 1u] = '\0';
    for (uint32_t i = 0u; i < 24u; ++i)
        log_txt(api, long_line);
    for (uint32_t i = 0u; i < 2200u; ++i)
        log_row(api, "overflow_row", "fixture", "buffer", 0x1000u, i,
                0u, i, i, "buffer growth fixture for safe truncation test");
    probe_log_end(api, "buffer truncation test");
    g_unicorn_safe_test_mode = 0u;
    return g_save_ok && g_csv_log_truncated && g_txt_log_truncated;
}

__attribute__((used))
uint32_t probe_unicorn_csv_test(char *dst, uint32_t cap)
{
    static const char header[] = "uptime_ticks,event,stage,region,address,size_bytes,flags,cycles,value,detail\r\n";
    uint32_t n = 0u;
    if (!dst || cap == 0u) return 0u;
    dst[0] = '\0';
    append_text(dst, cap, &n, header);
    append_text(dst, cap, &n, "42,sentinel_changed,knob,FB1_GR1_EXTRA_VRAM,0x600BC000,4096,0x00000010,5879110,1,mask=0x00000001\r\n");
    return n;
}

__attribute__((used))
int32_t probe_unicorn_fft_test(uint32_t n, const float *input, float *re, float *im)
{
    return probe_fft_real(n, input, re, im);
}

__attribute__((used))
int32_t probe_unicorn_q15_fft_test(uint32_t n, const int16_t *in_re, int16_t *out_re, int16_t *out_im)
{
    if (n < 16u || n > FFT_MAX_N || (n & (n - 1u)) != 0u || !in_re || !out_re || !out_im)
        return -1;
    for (uint32_t i = 0u; i < n; ++i) {
        g_q15_real[i] = in_re[i];
        g_q15_imag[i] = 0;
    }
    make_q15_twiddles(n);
    q15_fft(n);
    for (uint32_t i = 0u; i < n; ++i) {
        out_re[i] = g_q15_real[i];
        out_im[i] = g_q15_imag[i];
    }
    return 0;
}

#ifdef PROBE_OFFLINE_TEST
__attribute__((used))
uint32_t probe_unicorn_pmccntr_calibration_test(const fsx_api_t *api)
{
    g_ui_language = FSX_LANG_ZH;
    g_unicorn_safe_test_mode = 0u;
    probe_log_begin(api, "pmccntr_cal");
    (void)run_audio_capture(api);
    log_row(api, "summary", "complete", "pmccntr_cal", 0u, 0u, 0u, 0u,
            g_pmccntr_hz, "PMCCNTR calibration fixture complete");
    probe_log_end(api, "pmccntr_cal");
    return g_save_ok;
}
#endif

static int32_t poll_input(const fsx_api_t *api, int32_t *selected, uint32_t *activate,
                          uint32_t *touch_was_down)
{
    int32_t delta = api->poll_encoder ? api->poll_encoder(FSX_ENC_MAIN_DIAL) : 0;
    if (delta) {
        int32_t next = *selected + (delta > 0 ? 1 : -1);
        if (next < 0) next = ITEM_COUNT - 1;
        if (next >= ITEM_COUNT) next = 0;
        *selected = next;
    }
    int32_t x = 0, y = 0;
    uint32_t down = api->poll_touch ? api->poll_touch(&x, &y) : 0u;
    if (down && !*touch_was_down) {
        int32_t row = menu_item_from_touch(x, y);
        if (row >= 0) { *selected = row; *activate = 1u; }
    }
    *touch_was_down = down;
    if (api->pop_key_event) {
        uint16_t code = 0u; uint8_t subtype = 0u;
        if (api->pop_key_event(&code, &subtype) && subtype == FSX_KEY_PRESS) {
            if (code == 0x030Au) *selected = ITEM_EXIT;
            else if (code == 0x0301u) *activate = 1u;
        }
    }
    if (api->back_pending && api->back_pending()) *selected = ITEM_EXIT;
    return 0;
}

static void execute_item(const fsx_api_t *api, uint32_t item)
{
    static const char *const names_zh[ITEM_COUNT] = {
        "全部安全项", "内存哨兵", "内存带宽", "缓存描述符", "危险WB映射", "危险NORTi", "浮点与DSP", "音频采集", "返回"
    };
    static const char *const names_en[ITEM_COUNT] = {
        "all safe probes", "memory sentinels", "memory bandwidth", "cache descriptors", "dangerous WB map", "dangerous NORTi", "float and DSP", "audio capture", "return"
    };
    const char *name = g_ui_language == FSX_LANG_ZH ? names_zh[item] : names_en[item];
    probe_log_begin(api, name);
    if (!g_csv_ok || !g_txt_ok) {
        show_message(api,
                     g_ui_language == FSX_LANG_ZH ? "PROBE 保存失败" : "PROBE Save Failed",
                     g_save_error[0] ? g_save_error : g_summary,
                     g_ui_language == FSX_LANG_ZH ? "未写入 SD 卡；请检查 I:\\FTX-1\\APP\\PROBE" : "No SD files created; check I:\\FTX-1\\APP\\PROBE");
        if (api->delay_ticks) api->delay_ticks(1);
        return;
    }
    switch (item) {
    case ITEM_SAFE_ALL: run_safe_all(api); break;
    case ITEM_MEMORY: run_memory_sentinel(api); break;
    case ITEM_BANDWIDTH: run_bandwidth(api); break;
    case ITEM_CACHE_INFO: log_cache_snapshot(api); break;
    case ITEM_CACHE_WB: run_cache_wb_experiment(api); break;
    case ITEM_RTOS: run_rtos(api); break;
    case ITEM_DSP: run_dsp(api); break;
    case ITEM_AUDIO: (void)run_audio_capture(api); break;
    default: break;
    }
    log_row(api, "summary", "complete", name, 0u, 0u, 0u, 0u, g_csv_ok,
            g_csv_ok ? "CSV event rows closed; TXT summary follows" : "CSV write failed");
    probe_log_end(api, name);
}

__attribute__((section(".text.fxa_entry"), used))
void fxa_entry(const fsx_api_t *api)
{
    int32_t selected = ITEM_SAFE_ALL;
    uint32_t activate = 0u, touch_was_down = 0u, need_redraw = 1u;
    if (!api || api->api_version < 6u || !api->lang || !api->pmccntr_read)
        return;
    g_ui_language = api->lang();
    if (g_ui_language != FSX_LANG_ZH && g_ui_language != FSX_LANG_EN) g_ui_language = FSX_LANG_EN;
    g_save_error[0] = '\0';
    g_save_ok = 0u;
#ifndef PROBE_OFFLINE_TEST
    static const uint32_t try_caps[] = { CSV_LOG_CAPACITY, 64u * 1024u, 32u * 1024u };
    g_csv_log_buffer = 0;
    g_csv_log_capacity = 0u;
    if (api->pool_alloc) {
        for (uint32_t i = 0u; i < (uint32_t)(sizeof(try_caps) / sizeof(try_caps[0])); ++i) {
            char *buf = (char *)api->pool_alloc(try_caps[i], 16u);
            if (buf) {
                g_csv_log_buffer = buf;
                g_csv_log_capacity = try_caps[i];
                break;
            }
        }
    }
    if (!g_csv_log_buffer) {
        const char *err = (g_ui_language == FSX_LANG_ZH)
            ? "初始化失败：B1 内存池不足，无法分配 CSV 缓冲"
            : "Init failed: pool_alloc failed for CSV log buffer";
        set_save_error(err);
        show_message(api,
                     g_ui_language == FSX_LANG_ZH ? "PROBE 初始化失败" : "PROBE Init Failed",
                     err,
                     g_ui_language == FSX_LANG_ZH ? "未写入 SD 卡；按 BACK 返回桌面" : "No SD files written; press BACK to exit");
        for (;;) {
            if (api->back_pending && api->back_pending()) return;
            if (api->pop_key_event) {
                uint16_t code = 0u; uint8_t subtype = 0u;
                if (api->pop_key_event(&code, &subtype) && subtype == FSX_KEY_PRESS && code == 0x030Au)
                    return;
            }
            if (api->delay_ticks) api->delay_ticks(1);
        }
    }
#endif
    for (;;) {
        if (need_redraw) {
            draw_menu(api, selected, g_summary);
            need_redraw = 0u;
        }
        int32_t prev_selected = selected;
        (void)poll_input(api, &selected, &activate, &touch_was_down);
        if (selected == ITEM_EXIT || (api->back_pending && api->back_pending())) return;
        if (selected != prev_selected) need_redraw = 1u;
        if (activate) {
            activate = 0u;
            execute_item(api, (uint32_t)selected);
            need_redraw = 1u;
        }
        if (api->delay_ticks) api->delay_ticks(1);
    }
}

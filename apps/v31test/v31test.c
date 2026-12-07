#include <stdint.h>
#ifdef V31TEST_HOST_SIM
#include "tests/v31test_test_api.h"
#else
#include "../fsx_v3_api.h"
#endif

#define V31TEST_REQUIRED_CAPS (FSX_V3_CAPS_STAGE1 | FSX_V3_CAP_RTOS_SYNC)
#define KEY_TEST 0x0302u
#define KEY_BACK 0x030Au
#define STACK_BYTES 2048u
#define LOG_PATH "I:\\FTX-1\\FSX.LOG"
#define TEST_DIR "I:\\FTX-1\\APP\\V31T"
#define FILE_A "I:\\FTX-1\\APP\\V31T\\A.TXT"
#define FILE_B "I:\\FTX-1\\APP\\V31T\\B.TXT"
#define FILE_C "I:\\FTX-1\\APP\\V31T\\C.TXT"
#define FILE_RENAMED "I:\\FTX-1\\APP\\V31T\\RENAMED.TXT"
#define PROTECTED_FONT "I:\\FTX-1\\APP\\UI\\FONT.FXF"

enum {
    C_BG = 0x0841, C_PANEL = 0x10A2, C_WHITE = 0xFFFF, C_MUTED = 0xBDF7,
    C_CYAN = 0x7DFF, C_GREEN = 0x07E0, C_YELLOW = 0xFFE0, C_RED = 0xF800,
    C_TAB = 0x2149, C_ACTIVE = 0x057F, C_BTN = 0x296B,
};

enum { PAGE_FILES, PAGE_KEYS, PAGE_RTOS, PAGE_BACK, PAGE_RADIO, PAGE_COUNT };
enum { FILE_ROWS = 10, KEY_HISTORY = 10, LOG_BYTES = 900 };

typedef struct {
    uint16_t code;
    uint8_t action;
} key_event_t;

typedef struct {
    const fsx_v3_ctx *k;
    uint32_t fb;
    uint32_t language;
    uint32_t page;
    uint32_t modal_open;
    uint32_t log_ok;
    uint32_t file_done;
    uint32_t key_passthrough;
    uint32_t key_pass_done;
    uint32_t forward_done;
    uint32_t beep_done_mask;
    int32_t key_pass_rc;
    int32_t forward_rc;
    int32_t beep_rc[3];
    uint32_t back_press_count;
    uint32_t back_release_count;
    key_event_t key_history[KEY_HISTORY];
    uint32_t key_next;
    uint32_t key_count;
    char file_lines[FILE_ROWS][76];
    uint8_t file_ok[FILE_ROWS];
    uint32_t file_count;
    uint32_t sem_handle;
    uint32_t flag_handle;
    uint32_t sem_task;
    uint32_t flag_task;
    uint32_t sem_received;
    uint32_t flag_received;
    uint32_t logged_sem_received;
    uint32_t logged_flag_received;
    uint32_t sem_waiting;
    uint32_t flag_waiting;
    uint32_t rt_start_done;
    uint32_t sem_signal_done;
    uint32_t flag_set_done;
    int32_t rt_start_rc;
    int32_t sem_signal_rc;
    int32_t flag_set_rc;
    uint32_t rt_started;
    uint32_t rt_shutdown;
    uint32_t direct_exit;
    fsx_v3_mem_lease_t task_lease;
    uint32_t task_lease_valid;
    uint32_t radio_last_ms;
    uint32_t radio_has_snapshot;
    uint32_t radio_logged_snapshot;
    uint32_t last_draw_ms;
    uint32_t has_drawn;
    int32_t radio_rc;
    fsx_v31_radio_state_t radio;
    uint32_t now_ms;
    char value[40];
    char line[128];
    char logbuf[LOG_BYTES];
    char logmsg[LOG_BYTES];
} v31test_state_t;

typedef struct {
    const fsx_v3_ctx *k;
    uint32_t kind;
} worker_arg_t;

static v31test_state_t g_app;
static worker_arg_t g_worker_args[2];

static const char *const g_page_zh[PAGE_COUNT] = {
    "文件", "按键", "RTOS", "BACK", "电台状态"
};
static const char *const g_page_en[PAGE_COUNT] = {
    "Files", "Keys", "RTOS", "BACK", "Radio"
};

static uint32_t text_copy(char *out, uint32_t cap, const char *s)
{
    uint32_t n = 0u;
    if (!out || cap == 0u) return 0u;
    while (s && s[n] && n + 1u < cap) { out[n] = s[n]; ++n; }
    out[n] = '\0';
    return n;
}

static uint32_t text_add(char *out, uint32_t cap, uint32_t n, const char *s)
{
    if (!out || n >= cap) return n;
    while (s && s[0] && n + 1u < cap) out[n++] = *s++;
    out[n] = '\0';
    return n;
}

static uint32_t divmod_u32(uint32_t dividend, uint32_t divisor, uint32_t *remainder)
{
    uint32_t quotient = 0u, rem = 0u;
    for (int32_t bit = 31; bit >= 0; --bit) {
        uint32_t carry = rem >> 31;
        rem = (rem << 1) | ((dividend >> (uint32_t)bit) & 1u);
        if (carry || rem >= divisor) {
            rem -= divisor;
            quotient |= 1u << (uint32_t)bit;
        }
    }
    if (remainder) *remainder = rem;
    return quotient;
}

typedef struct { uint32_t high, low; } uint64_words_t;

static uint64_words_t divmod_u64_10(uint64_words_t dividend, uint32_t *remainder)
{
    uint32_t rem = 0u;
    uint32_t qhigh = divmod_u32(dividend.high, 10u, &rem);
    uint32_t qlow = 0u;
    for (int32_t bit = 31; bit >= 0; --bit) {
        rem = (rem << 1) | ((dividend.low >> (uint32_t)bit) & 1u);
        if (rem >= 10u) {
            rem -= 10u;
            qlow |= 1u << (uint32_t)bit;
        }
    }
    if (remainder) *remainder = rem;
    uint64_words_t quotient = { qhigh, qlow };
    return quotient;
}

static uint32_t add_u32(char *out, uint32_t cap, uint32_t n, uint32_t value)
{
    char rev[11];
    uint32_t count = 0u;
    do {
        uint32_t rem = 0u;
        value = divmod_u32(value, 10u, &rem);
        rev[count++] = (char)('0' + rem);
    } while (value && count < sizeof(rev));
    while (count && n + 1u < cap) out[n++] = rev[--count];
    if (cap) out[n < cap ? n : cap - 1u] = '\0';
    return n;
}

static uint32_t add_u64(char *out, uint32_t cap, uint32_t n, uint64_t value)
{
    char rev[21];
    uint32_t count = 0u;
    union { uint64_t wide; uint32_t words[2]; } split;
    split.wide = value;
    uint64_words_t words = { split.words[1], split.words[0] };
    do {
        uint32_t rem = 0u;
        words = divmod_u64_10(words, &rem);
        rev[count++] = (char)('0' + rem);
    } while ((words.high || words.low) && count < sizeof(rev));
    while (count && n + 1u < cap) out[n++] = rev[--count];
    if (cap) out[n < cap ? n : cap - 1u] = '\0';
    return n;
}

static uint32_t add_s32(char *out, uint32_t cap, uint32_t n, int32_t value)
{
    if (value < 0) {
        if (n + 1u < cap) out[n++] = '-';
        return add_u32(out, cap, n, (uint32_t)(-(value + 1)) + 1u);
    }
    return add_u32(out, cap, n, (uint32_t)value);
}

static uint32_t add_hex8(char *out, uint32_t cap, uint32_t n, uint32_t value)
{
    static const char hex[] = "0123456789ABCDEF";
    if (n + 2u < cap) { out[n++] = '0'; out[n++] = 'x'; }
    for (int32_t shift = 28; shift >= 0 && n + 1u < cap; shift -= 4)
        out[n++] = hex[(value >> (uint32_t)shift) & 0xFu];
    if (cap) out[n < cap ? n : cap - 1u] = '\0';
    return n;
}

static uint32_t add_hex4(char *out, uint32_t cap, uint32_t n, uint32_t value)
{
    static const char hex[] = "0123456789ABCDEF";
    if (n + 2u < cap) { out[n++] = '0'; out[n++] = 'x'; }
    for (int32_t shift = 12; shift >= 0 && n + 1u < cap; shift -= 4)
        out[n++] = hex[(value >> (uint32_t)shift) & 0xFu];
    if (cap) out[n < cap ? n : cap - 1u] = '\0';
    return n;
}

static void draw_text(v31test_state_t *s, uint32_t x, uint32_t y,
                      const char *text, uint16_t color)
{
    if (s->k->gfx.draw_utf8) s->k->gfx.draw_utf8(s->fb, x, y, text, color);
}

static void draw_button(v31test_state_t *s, uint32_t x, uint32_t y,
                        uint32_t w, const char *label, uint16_t color)
{
    s->k->gfx.fill_rect(s->fb, x, y, w, 42u, color);
    draw_text(s, x + 12u, y + 13u, label, C_WHITE);
}

static void log_message(v31test_state_t *s, const char *message)
{
    if (!s->k->fs.open || !s->k->fs.write || !s->k->fs.close) {
        s->log_ok = 0u;
        return;
    }
    fsx_v3_file_t f = s->k->fs.open(LOG_PATH, "ab");
    if (!f) {
        s->log_ok = 0u;
        return;
    }
    (void)text_copy(s->logmsg, sizeof(s->logmsg), message);
    uint32_t now = s->k->utc.now_ms ? s->k->utc.now_ms() : s->now_ms;
    uint32_t used = 0u;
    s->logbuf[0] = '\0';
    used = add_u32(s->logbuf, sizeof(s->logbuf), used, now);
    used = text_add(s->logbuf, sizeof(s->logbuf), used, " V31TEST ");
    used = text_add(s->logbuf, sizeof(s->logbuf), used, s->logmsg);
    if (used + 2u < sizeof(s->logbuf)) {
        s->logbuf[used++] = '\r'; s->logbuf[used++] = '\n'; s->logbuf[used] = '\0';
    }
    uint32_t written = 0u;
    int32_t rc = s->k->fs.write(f, s->logbuf, used, &written);
    int32_t close_rc = s->k->fs.close(f);
    s->log_ok = (rc == FSX_V3_OK && close_rc == FSX_V3_OK && written == used);
}

static void record_file(v31test_state_t *s, const char *name, uint32_t pass,
                        const char *detail)
{
    if (s->file_count >= FILE_ROWS) return;
    uint32_t i = s->file_count++;
    uint32_t n = text_copy(s->file_lines[i], sizeof(s->file_lines[i]), name);
    n = text_add(s->file_lines[i], sizeof(s->file_lines[i]), n,
                 pass ? (s->language == FSX_V3_LANG_ZH ? " : 通过 " : " : PASS ")
                      : (s->language == FSX_V3_LANG_ZH ? " : 失败 " : " : FAIL "));
    (void)text_add(s->file_lines[i], sizeof(s->file_lines[i]), n, detail);
    s->file_ok[i] = pass ? 1u : 0u;
}

static void flush_file_log(v31test_state_t *s)
{
    for (uint32_t i = 0u; i < s->file_count; ++i)
        log_message(s, s->file_lines[i]);
}

static void run_file_tests(v31test_state_t *s)
{
    fsx_v3_file_stat_t st;
    fsx_v3_file_t a = 0u, b = 0u;
    uint32_t tell = 0u, size = 0u;
    int32_t rc, err;
    s->file_count = 0u;

    st.size = 0u; st.is_dir = 0u; st.attr = 0u;
    rc = s->k->fs.mkdir(TEST_DIR);
    if (rc != FSX_V3_OK && s->k->fs.stat(TEST_DIR, &st) == FSX_V3_OK &&
        st.is_dir != 0u) rc = FSX_V3_OK;
    record_file(s, "mkdir V31T", rc == FSX_V3_OK, "I:\\FTX-1\\APP\\V31T");

    (void)s->k->fs.remove(FILE_A);
    (void)s->k->fs.remove(FILE_B);
    (void)s->k->fs.remove(FILE_C);
    (void)s->k->fs.remove(FILE_RENAMED);
    a = s->k->fs.open(FILE_A, "wb");
    b = s->k->fs.open(FILE_B, "wb");
    record_file(s, "two files open", a != 0u && b != 0u,
                a && b ? "A+B open together" : "open handle missing");

    uint32_t wa = 0u, wb = 0u;
    int32_t wra = a ? s->k->fs.write(a, "A", 1u, &wa) : FSX_V3_E_IO;
    int32_t wrb = b ? s->k->fs.write(b, "B", 1u, &wb) : FSX_V3_E_IO;
    record_file(s, "write A+B", wra == FSX_V3_OK && wrb == FSX_V3_OK && wa == 1u && wb == 1u,
                "1 byte each");

    fsx_v3_file_t third = s->k->fs.open(FILE_C, "wb");
    err = s->k->sys.fs_last_error ? s->k->sys.fs_last_error() : FSX_V3_E_INVALID;
    s->line[0] = '\0';
    uint32_t p = text_add(s->line, sizeof(s->line), 0u, "handle=0 err=");
    p = add_s32(s->line, sizeof(s->line), p, err);
    record_file(s, "third open", third == 0u && err == FSX_V3_E_TOO_MANY_OPEN, s->line);
    if (third) (void)s->k->fs.close(third);

    int32_t tell_pos = a ? s->k->fs.tell(a) : FSX_V3_E_IO;
    int32_t tell_rc = (tell_pos >= 0) ? FSX_V3_OK : tell_pos;
    tell = (tell_pos >= 0) ? (uint32_t)tell_pos : 0u;
    size = tell;
    s->line[0] = '\0'; p = text_add(s->line, sizeof(s->line), 0u, "tell=");
    p = add_u32(s->line, sizeof(s->line), p, tell);
    p = text_add(s->line, sizeof(s->line), p, " size=");
    p = add_u32(s->line, sizeof(s->line), p, size);
    record_file(s, "tell", tell_rc == FSX_V3_OK && tell == 1u, s->line);

    st.size = 0u; st.is_dir = 0u; st.attr = 0u;
    int32_t stat_file_rc = s->k->fs.stat(FILE_A, &st);
    uint32_t stat_size = st.size, stat_is_dir = st.is_dir;
    st.size = 0u; st.is_dir = 0u; st.attr = 0u;
    int32_t stat_dir_rc = s->k->fs.stat(TEST_DIR, &st);
    s->line[0] = '\0'; p = text_add(s->line, sizeof(s->line), 0u, "file=");
    p = add_u32(s->line, sizeof(s->line), p, stat_size);
    p = text_add(s->line, sizeof(s->line), p, " attr=");
    p = add_u32(s->line, sizeof(s->line), p, st.attr);
    p = text_add(s->line, sizeof(s->line), p, " dir=");
    p = add_u32(s->line, sizeof(s->line), p, st.is_dir);
    record_file(s, "stat file + dir", stat_file_rc == FSX_V3_OK && stat_size == 1u &&
                stat_is_dir == 0u && stat_dir_rc == FSX_V3_OK && st.is_dir != 0u, s->line);

    if (a) (void)s->k->fs.close(a);
    if (b) (void)s->k->fs.close(b);
    rc = s->k->fs.rename(FILE_B, FILE_RENAMED);
    s->line[0] = '\0'; p = text_add(s->line, sizeof(s->line), 0u, "rc=");
    p = add_s32(s->line, sizeof(s->line), p, rc);
    record_file(s, "rename B", rc == FSX_V3_OK, s->line);

    int32_t rm_a = s->k->fs.remove(FILE_A);
    int32_t rm_b = s->k->fs.remove(FILE_RENAMED);
    (void)s->k->fs.remove(FILE_C);
    s->line[0] = '\0'; p = text_add(s->line, sizeof(s->line), 0u, "A=");
    p = add_s32(s->line, sizeof(s->line), p, rm_a);
    p = text_add(s->line, sizeof(s->line), p, " B=");
    p = add_s32(s->line, sizeof(s->line), p, rm_b);
    record_file(s, "remove files", rm_a == FSX_V3_OK && rm_b == FSX_V3_OK, s->line);

    rc = s->k->fs.remove(PROTECTED_FONT);
    s->line[0] = '\0'; p = text_add(s->line, sizeof(s->line), 0u, "FONT.FXF rc=");
    p = add_s32(s->line, sizeof(s->line), p, rc);
    record_file(s, "protected FONT.FXF", rc == FSX_V3_E_INVALID, s->line);

    rc = s->k->fs.remove(TEST_DIR);
    s->line[0] = '\0'; p = text_add(s->line, sizeof(s->line), 0u, "rmdir rc=");
    p = add_s32(s->line, sizeof(s->line), p, rc);
    record_file(s, "cleanup V31T", rc == FSX_V3_OK, s->line);

    s->file_done = 1u;
    flush_file_log(s);
}

static const char *action_name(uint8_t action)
{
    if (action == FSX_V3_KEY_PRESS) return "PRESS";
    if (action == FSX_V3_KEY_RELEASE) return "RELEASE";
    if (action == FSX_V3_KEY_LONG_PRESS) return "LONG";
    return "?";
}

static const char *result_tag(uint32_t language, uint32_t done, int32_t rc)
{
    if (!done) return language == FSX_V3_LANG_ZH ? "待测" : "PENDING";
    if (rc == FSX_V3_OK) return language == FSX_V3_LANG_ZH ? "通过" : "PASS";
    return language == FSX_V3_LANG_ZH ? "失败" : "FAIL";
}

static void remember_key(v31test_state_t *s, uint16_t code, uint8_t action)
{
    key_event_t *e = &s->key_history[s->key_next];
    e->code = code; e->action = action;
    ++s->key_next;
    if (s->key_next >= KEY_HISTORY) s->key_next = 0u;
    if (s->key_count < KEY_HISTORY) ++s->key_count;
    s->line[0] = '\0';
    uint32_t n = text_add(s->line, sizeof(s->line), 0u, "key ");
    n = add_hex4(s->line, sizeof(s->line), n, code);
    n = text_add(s->line, sizeof(s->line), n, " ");
    (void)text_add(s->line, sizeof(s->line), n, action_name(action));
    log_message(s, s->line);
}

static int32_t lease_task_stacks(v31test_state_t *s)
{
    fsx_v3_mem_region_t regions[16];
    uint32_t count = s->k->mem.regions ? s->k->mem.regions(regions, 16u) : 0u;
    if (count > 16u) count = 16u;
    for (uint32_t i = 0u; i < count; ++i) {
        uint32_t rw = FSX_V3_MEM_READ | FSX_V3_MEM_WRITE;
        if ((regions[i].flags & rw) != rw || (regions[i].flags & FSX_V3_MEM_CODE)) continue;
        int32_t rc = s->k->mem.lease(i, STACK_BYTES * 2u, 8u, &s->task_lease);
        if (rc == FSX_V3_OK) { s->task_lease_valid = 1u; return rc; }
    }
    return FSX_V3_E_FULL;
}

static void semaphore_worker(void *arg)
{
    worker_arg_t *w = (worker_arg_t *)arg;
    v31test_state_t *s = &g_app;
    while (!s->rt_shutdown) {
        s->sem_waiting = 1u;
        int32_t rc = w->k->rtos.sem_wait(s->sem_handle, FSX_V3_WAIT_FOREVER);
        s->sem_waiting = 0u;
        if (rc != FSX_V3_OK || s->rt_shutdown) break;
        ++s->sem_received;
    }
}

static void flag_worker(void *arg)
{
    worker_arg_t *w = (worker_arg_t *)arg;
    v31test_state_t *s = &g_app;
    while (!s->rt_shutdown) {
        uint32_t pattern = 0u;
        s->flag_waiting = 1u;
        int32_t rc = w->k->rtos.flg_wait(s->flag_handle, 1u,
                    FSX_V3_TWF_ORW | 4u, &pattern, FSX_V3_WAIT_FOREVER);
        s->flag_waiting = 0u;
        if (rc != FSX_V3_OK || s->rt_shutdown) break;
        if (pattern & 1u) ++s->flag_received;
    }
}

static int32_t start_rtos(v31test_state_t *s)
{
    int32_t rc;
    if (s->rt_started) return FSX_V3_OK;
    if (!s->k->rtos.sem_create || !s->k->rtos.flg_create ||
        !s->k->rtos.task_create || !s->k->mem.lease)
        return FSX_V3_E_UNSUPPORTED;
    rc = s->k->rtos.sem_create(0u, 4u, &s->sem_handle);
    if (rc != FSX_V3_OK) return rc;
    rc = s->k->rtos.flg_create(0u, &s->flag_handle);
    if (rc != FSX_V3_OK) {
        (void)s->k->rtos.sem_delete(s->sem_handle); s->sem_handle = 0u;
        return rc;
    }
    rc = lease_task_stacks(s);
    if (rc != FSX_V3_OK) {
        (void)s->k->rtos.sem_delete(s->sem_handle);
        (void)s->k->rtos.flg_delete(s->flag_handle);
        s->sem_handle = 0u; s->flag_handle = 0u;
        return rc;
    }
    g_worker_args[0].k = s->k; g_worker_args[0].kind = 0u;
    g_worker_args[1].k = s->k; g_worker_args[1].kind = 1u;
    rc = s->k->rtos.task_create(semaphore_worker, &g_worker_args[0],
             s->task_lease.base, STACK_BYTES, 7u, "v31-sem", &s->sem_task);
    if (rc == FSX_V3_OK)
        rc = s->k->rtos.task_create(flag_worker, &g_worker_args[1],
             (uint8_t *)s->task_lease.base + STACK_BYTES, STACK_BYTES,
             7u, "v31-flag", &s->flag_task);
    if (rc != FSX_V3_OK) {
        s->rt_shutdown = 1u;
        (void)s->k->rtos.sem_signal(s->sem_handle);
        (void)s->k->rtos.flg_set(s->flag_handle, 1u);
        if (s->sem_task) (void)s->k->rtos.task_wait(s->sem_task, 2000u);
        (void)s->k->rtos.sem_delete(s->sem_handle);
        (void)s->k->rtos.flg_delete(s->flag_handle);
        (void)s->k->mem.release(s->task_lease.token);
        s->sem_handle = 0u; s->flag_handle = 0u; s->task_lease_valid = 0u;
        return rc;
    }
    s->rt_started = 1u;
    s->sem_waiting = 1u;
    s->flag_waiting = 1u;
    log_message(s, "rtos workers created; sem_wait/flg_wait use WAIT_FOREVER");
    return FSX_V3_OK;
}

static void request_direct_exit(v31test_state_t *s)
{
    s->direct_exit = 1u;
    s->line[0] = '\0';
    (void)text_copy(s->line, sizeof(s->line), "direct exit while workers wait");
    log_message(s, s->line);
    s->k->sys.request_exit();
}

static void cleanup_rtos(v31test_state_t *s)
{
    if (!s->rt_started) return;
    s->rt_shutdown = 1u;
    if (s->sem_handle) (void)s->k->rtos.sem_signal(s->sem_handle);
    if (s->flag_handle) (void)s->k->rtos.flg_set(s->flag_handle, 1u);
    int32_t sem_join = s->k->rtos.task_wait(s->sem_task, 2000u);
    int32_t flag_join = s->k->rtos.task_wait(s->flag_task, 2000u);
    int32_t sem_del = s->k->rtos.sem_delete(s->sem_handle);
    int32_t flag_del = s->k->rtos.flg_delete(s->flag_handle);
    int32_t lease_rc = s->task_lease_valid ? s->k->mem.release(s->task_lease.token) : FSX_V3_OK;
    s->line[0] = '\0';
    uint32_t n = text_add(s->line, sizeof(s->line), 0u, "rtos cleanup join=");
    n = add_s32(s->line, sizeof(s->line), n, sem_join);
    n = text_add(s->line, sizeof(s->line), n, ","); n = add_s32(s->line, sizeof(s->line), n, flag_join);
    n = text_add(s->line, sizeof(s->line), n, " del="); n = add_s32(s->line, sizeof(s->line), n, sem_del);
    n = text_add(s->line, sizeof(s->line), n, ","); n = add_s32(s->line, sizeof(s->line), n, flag_del);
    n = text_add(s->line, sizeof(s->line), n, " lease="); (void)add_s32(s->line, sizeof(s->line), n, lease_rc);
    log_message(s, s->line);
    s->sem_handle = 0u; s->flag_handle = 0u;
    s->rt_started = 0u; s->task_lease_valid = 0u;
}

static uint32_t field_valid(const v31test_state_t *s, uint32_t bit)
{
    return s->radio_rc == FSX_V3_OK && bit != 0u && (s->radio.valid_mask & bit) != 0u;
}

static void draw_radio_field(v31test_state_t *s, uint32_t col, uint32_t row,
                             const char *label, const char *value, uint32_t bit)
{
    uint32_t x = 18u + col * 260u;
    uint32_t y = 112u + row * 22u;
    uint32_t n = 0u;
    s->line[0] = '\0';
    n = text_add(s->line, sizeof(s->line), n, label);
    n = text_add(s->line, sizeof(s->line), n, "=");
    n = text_add(s->line, sizeof(s->line), n, value);
    n = text_add(s->line, sizeof(s->line), n,
                 field_valid(s, bit) ?
                 (s->language == FSX_V3_LANG_ZH ? " 通过" : " PASS") :
                 (s->language == FSX_V3_LANG_ZH ? " 失败" : " FAIL"));
    draw_text(s, x, y, s->line, field_valid(s, bit) ? C_GREEN : C_YELLOW);
}

static void draw_live_radio(v31test_state_t *s)
{
    const fsx_v3_radio_state_ex_t *ex;
    uint32_t col = 0u, row = 0u;
    uint32_t updated = 0u;
    if (!s->radio_has_snapshot || (uint32_t)(s->now_ms - s->radio_last_ms) >= 1000u) {
        s->radio_rc = s->k->radio.get_live_state(&s->radio);
        s->radio_last_ms = s->now_ms;
        s->radio_has_snapshot = 1u;
        updated = 1u;
    }
    ex = &s->radio.extended;
#define UFIELD(lbl, val, bit) do { s->value[0] = '\0'; (void)add_u32(s->value, sizeof(s->value), 0u, (uint32_t)(val)); draw_radio_field(s,col,row++,lbl,s->value,bit); if(row==13u){row=0u;++col;} } while(0)
#define U64FIELD(lbl, val, bit) do { s->value[0] = '\0'; (void)add_u64(s->value, sizeof(s->value), 0u, (uint64_t)(val)); draw_radio_field(s,col,row++,lbl,s->value,bit); if(row==13u){row=0u;++col;} } while(0)
#define SFIELD(lbl, val, bit) do { s->value[0] = '\0'; (void)add_s32(s->value, sizeof(s->value), 0u, (int32_t)(val)); draw_radio_field(s,col,row++,lbl,s->value,bit); if(row==13u){row=0u;++col;} } while(0)
    s->value[0] = '\0'; (void)add_hex8(s->value, sizeof(s->value), 0u, s->radio.valid_mask);
    draw_radio_field(s, 0u, 0u, "valid_mask", s->value, FSX_V31_RADIO_VALID_CACHE);
    s->value[0] = '\0'; (void)add_u32(s->value, sizeof(s->value), 0u, s->radio.last_update_ms);
    draw_radio_field(s, 0u, 1u, "update_ms", s->value, FSX_V31_RADIO_VALID_CACHE);
    UFIELD("cache.valid", s->radio.state.valid, FSX_V31_RADIO_VALID_CACHE);
    UFIELD("active_vfo", s->radio.state.active_vfo, FSX_V31_RADIO_VALID_ACTIVE_VFO);
    UFIELD("tx_active", s->radio.state.tx_active, FSX_V31_RADIO_VALID_TX_STATE);
    UFIELD("main_freq", s->radio.state.main_freq_hz, FSX_V31_RADIO_VALID_FREQUENCIES);
    UFIELD("sub_freq", s->radio.state.sub_freq_hz, FSX_V31_RADIO_VALID_FREQUENCIES);
    UFIELD("main_mode", s->radio.state.main_mode, FSX_V31_RADIO_VALID_MODES);
    UFIELD("sub_mode", s->radio.state.sub_mode, FSX_V31_RADIO_VALID_MODES);
    UFIELD("main_s_raw", s->radio.state.main_s_raw, FSX_V31_RADIO_VALID_S_METERS);
    UFIELD("main_s_cal", s->radio.state.main_s_cal, FSX_V31_RADIO_VALID_S_METERS);
    UFIELD("sub_s_raw", s->radio.state.sub_s_raw, FSX_V31_RADIO_VALID_S_METERS);
    UFIELD("sub_s_cal", s->radio.state.sub_s_cal, FSX_V31_RADIO_VALID_S_METERS);
    UFIELD("sub_meter", s->radio.state.sub_meter_raw, FSX_V31_RADIO_VALID_S_METERS);
    UFIELD("last_opcode", s->radio.state.last_opcode, FSX_V31_RADIO_VALID_CACHE);
    U64FIELD("vfo_a_hz", ex->vfo_a_hz, FSX_V31_RADIO_VALID_FREQUENCIES);
    U64FIELD("vfo_b_hz", ex->vfo_b_hz, FSX_V31_RADIO_VALID_FREQUENCIES);
    U64FIELD("tx_vfo_hz", ex->tx_vfo_hz, FSX_V31_RADIO_VALID_TX_FREQ);
    SFIELD("gps_lat_e6", ex->gps_lat_e6, 0u);
    SFIELD("gps_lon_e6", ex->gps_lon_e6, 0u);
    UFIELD("filter_hz", ex->filter_hz, 0u);
    UFIELD("cw_pitch_hz", ex->cw_pitch_hz, 0u);
    UFIELD("tx_power_dw", ex->tx_power_deciwatts, FSX_V31_RADIO_VALID_TX_POWER);
    UFIELD("swr_x100", ex->swr_x100, FSX_V31_RADIO_VALID_SWR);
    SFIELD("s_dbm", ex->s_dbm, FSX_V31_RADIO_VALID_S_METERS);
    UFIELD("af_vol", ex->af_vol, 0u);
    UFIELD("sql_level", ex->sql_level, 0u);
    UFIELD("is_tx", ex->is_tx, FSX_V31_RADIO_VALID_TX_STATE);
    UFIELD("alc_percent", ex->alc_percent, FSX_V31_RADIO_VALID_ALC);
    UFIELD("vdd_deci_volts", ex->vdd_deci_volts, FSX_V31_RADIO_VALID_VDD);
    UFIELD("gps_valid", ex->gps_valid, 0u);
    UFIELD("tx_inhibited", ex->tx_inhibited, 0u);
    UFIELD("cw_wpm", ex->cw_wpm, FSX_V31_RADIO_VALID_CW_WPM);
    UFIELD("cw_tx_queued", ex->cw_tx_queued, 0u);
    UFIELD("split_enabled", ex->split_enabled, 0u);
    UFIELD("spa_present", ex->spa_present, FSX_V31_RADIO_VALID_SPA);
    draw_radio_field(s, col, row++, "my_call", ex->my_call,
                     FSX_V31_RADIO_VALID_MY_CALL);
    if (row == 13u) { row = 0u; ++col; }
    draw_radio_field(s, col, row++, "my_grid", ex->my_grid, 0u);
#undef UFIELD
#undef U64FIELD
#undef SFIELD
    if (updated && s->radio_rc == FSX_V3_OK) {
        s->logbuf[0] = '\0';
        uint32_t n = text_add(s->logbuf, sizeof(s->logbuf), 0u, "radio mask=");
        n = add_hex8(s->logbuf, sizeof(s->logbuf), n, s->radio.valid_mask);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " active=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.active_vfo);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " main=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.main_freq_hz);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " sub=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.sub_freq_hz);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " mode=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.main_mode);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, "/");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.sub_mode);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " s=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.main_s_raw);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, "/");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.main_s_cal);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " sub_s=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.sub_s_raw);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, "/");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.sub_s_cal);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " sub_meter=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.sub_meter_raw);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " opcode=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.last_opcode);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " tx=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.state.tx_active);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " vfo_a=");
        n = add_u64(s->logbuf, sizeof(s->logbuf), n, ex->vfo_a_hz);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " vfo_b=");
        n = add_u64(s->logbuf, sizeof(s->logbuf), n, ex->vfo_b_hz);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " power=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->tx_power_deciwatts);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " swr=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->swr_x100);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " cw_pitch=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->cw_pitch_hz);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " filter=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->filter_hz);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " s_dbm=");
        n = add_s32(s->logbuf, sizeof(s->logbuf), n, ex->s_dbm);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " af=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->af_vol);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " sql=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->sql_level);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " alc=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->alc_percent);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " vdd=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->vdd_deci_volts);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " gps=");
        n = add_s32(s->logbuf, sizeof(s->logbuf), n, ex->gps_lat_e6);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, ",");
        n = add_s32(s->logbuf, sizeof(s->logbuf), n, ex->gps_lon_e6);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " gps_valid=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->gps_valid);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " inhibited=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->tx_inhibited);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " cw_wpm=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->cw_wpm);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " cw_queued=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->cw_tx_queued);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " split=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->split_enabled);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " spa=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, ex->spa_present);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " call=");
        n = text_add(s->logbuf, sizeof(s->logbuf), n, ex->my_call);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " grid=");
        n = text_add(s->logbuf, sizeof(s->logbuf), n, ex->my_grid);
        n = text_add(s->logbuf, sizeof(s->logbuf), n, " update=");
        n = add_u32(s->logbuf, sizeof(s->logbuf), n, s->radio.last_update_ms);
        log_message(s, s->logbuf);
    }
}

static void handle_key_events(v31test_state_t *s)
{
    uint16_t code;
    uint8_t action;
    if (!s->k->input.pop_key_event) return;
    while (s->k->input.pop_key_event(&code, &action)) {
        remember_key(s, code, action);
        if (code == KEY_BACK && action == FSX_V3_KEY_PRESS) {
            ++s->back_press_count;
            s->modal_open = !s->modal_open;
            log_message(s, s->modal_open ? "BACK PRESS opened confirmation" :
                                            "BACK PRESS closed confirmation");
        } else if (code == KEY_BACK && action == FSX_V3_KEY_RELEASE) {
            ++s->back_release_count;
        }
    }
}

static void draw_files_page(v31test_state_t *s)
{
    draw_text(s, 28u, 112u, s->language == FSX_V3_LANG_ZH ?
              "文件 API：mkdir / 双文件 / 第三句柄 / stat / size / tell / rename / remove" :
              "File API: mkdir / two handles / third handle / stat / size / tell / rename / remove", C_MUTED);
    if (!s->file_done) draw_text(s, 28u, 150u, s->language == FSX_V3_LANG_ZH ?
                                 "触摸运行文件测试" : "Touch to run filesystem checks", C_YELLOW);
    for (uint32_t i = 0u; i < s->file_count; ++i)
        draw_text(s, 36u, 183u + i * 23u, s->file_lines[i], s->file_ok[i] ? C_GREEN : C_RED);
    draw_button(s, 34u, 409u, 260u, s->language == FSX_V3_LANG_ZH ? "运行文件测试" : "RUN FILE TEST", C_BTN);
}

static void draw_keys_page(v31test_state_t *s)
{
    uint32_t first = s->key_next + KEY_HISTORY - s->key_count;
    if (first >= KEY_HISTORY) first -= KEY_HISTORY;
    draw_text(s, 28u, 112u, s->language == FSX_V3_LANG_ZH ?
              "最近 10 个事件（代码 / 动作）" : "Last 10 key events (code / action)", C_MUTED);
    for (uint32_t i = 0u; i < s->key_count; ++i) {
        uint32_t idx = first + i;
        if (idx >= KEY_HISTORY) idx -= KEY_HISTORY;
        key_event_t *e = &s->key_history[idx];
        s->line[0] = '\0';
        uint32_t n = add_hex4(s->line, sizeof(s->line), 0u, e->code);
        n = text_add(s->line, sizeof(s->line), n, "  ");
        (void)text_add(s->line, sizeof(s->line), n, action_name(e->action));
        draw_text(s, 42u, 132u + i * 19u, s->line, C_WHITE);
    }
    draw_button(s, 35u, 335u, 228u, s->language == FSX_V3_LANG_ZH ?
                (s->key_passthrough ? "关闭 0x0302 透传" : "开启 0x0302 透传") :
                (s->key_passthrough ? "KEY 0x0302 OFF" : "KEY 0x0302 PASS"),
                s->key_passthrough ? C_GREEN : C_BTN);
    draw_button(s, 278u, 335u, 226u, "forward RELEASE", C_BTN);
    draw_button(s, 520u, 335u, 82u, "Click", C_BTN);
    draw_button(s, 610u, 335u, 82u, "Confirm", C_BTN);
    draw_button(s, 700u, 335u, 82u, "Error", C_BTN);
    s->line[0] = '\0';
    uint32_t n = text_add(s->line, sizeof(s->line), 0u, "key ");
    n = text_add(s->line, sizeof(s->line), n,
                 result_tag(s->language, s->key_pass_done, s->key_pass_rc));
    n = text_add(s->line, sizeof(s->line), n, " rc=");
    n = add_s32(s->line, sizeof(s->line), n, s->key_pass_rc);
    n = text_add(s->line, sizeof(s->line), n, " forward ");
    n = text_add(s->line, sizeof(s->line), n,
                 result_tag(s->language, s->forward_done, s->forward_rc));
    n = text_add(s->line, sizeof(s->line), n, " rc=");
    (void)add_s32(s->line, sizeof(s->line), n, s->forward_rc);
    draw_text(s, 36u, 388u, s->line, C_MUTED);
    s->line[0] = '\0'; n = text_add(s->line, sizeof(s->line), 0u, "beep1 ");
    n = text_add(s->line, sizeof(s->line), n,
                 result_tag(s->language, s->beep_done_mask & 1u, s->beep_rc[0]));
    n = text_add(s->line, sizeof(s->line), n, " rc="); n = add_s32(s->line, sizeof(s->line), n, s->beep_rc[0]);
    n = text_add(s->line, sizeof(s->line), n, " beep2 ");
    n = text_add(s->line, sizeof(s->line), n,
                 result_tag(s->language, s->beep_done_mask & 2u, s->beep_rc[1]));
    n = text_add(s->line, sizeof(s->line), n, " rc="); n = add_s32(s->line, sizeof(s->line), n, s->beep_rc[1]);
    n = text_add(s->line, sizeof(s->line), n, " beep3 ");
    n = text_add(s->line, sizeof(s->line), n,
                 result_tag(s->language, s->beep_done_mask & 4u, s->beep_rc[2]));
    n = text_add(s->line, sizeof(s->line), n, " rc="); (void)add_s32(s->line, sizeof(s->line), n, s->beep_rc[2]);
    draw_text(s, 36u, 414u, s->line, C_MUTED);
}

static void draw_rtos_page(v31test_state_t *s)
{
    draw_text(s, 28u, 116u, s->language == FSX_V3_LANG_ZH ?
              "后台任务分别等待信号量与事件标志" :
              "Workers wait on a semaphore and an event flag", C_MUTED);
    s->line[0] = '\0';
    uint32_t n = text_add(s->line, sizeof(s->line), 0u, "sem waits=");
    n = add_u32(s->line, sizeof(s->line), n, s->sem_received);
    n = text_add(s->line, sizeof(s->line), n, s->sem_waiting ? " WAITING" : " STOPPED");
    draw_text(s, 40u, 154u, s->line, s->sem_waiting ? C_GREEN : C_YELLOW);
    s->line[0] = '\0'; n = text_add(s->line, sizeof(s->line), 0u, "flag waits=");
    n = add_u32(s->line, sizeof(s->line), n, s->flag_received);
    n = text_add(s->line, sizeof(s->line), n, s->flag_waiting ? " WAITING" : " STOPPED");
    draw_text(s, 40u, 184u, s->line, s->flag_waiting ? C_GREEN : C_YELLOW);
    s->line[0] = '\0'; n = text_add(s->line, sizeof(s->line), 0u, "create ");
    n = text_add(s->line, sizeof(s->line), n,
                 result_tag(s->language, s->rt_start_done, s->rt_start_rc));
    n = text_add(s->line, sizeof(s->line), n, " rc=");
    (void)add_s32(s->line, sizeof(s->line), n, s->rt_start_rc);
    draw_text(s, 40u, 212u, s->line, s->rt_started ? C_GREEN : C_YELLOW);
    draw_button(s, 36u, 230u, 206u, s->rt_started ? "TASKS READY" : "START WAITERS", C_BTN);
    draw_button(s, 268u, 230u, 206u, "SIGNAL SEM", C_BTN);
    draw_button(s, 500u, 230u, 206u, "SET FLAG", C_BTN);
    draw_button(s, 36u, 300u, 342u, s->language == FSX_V3_LANG_ZH ?
                "等待中直接退出（交平台回收）" : "EXIT WHILE WAITING", C_RED);
    s->line[0] = '\0'; n = text_add(s->line, sizeof(s->line), 0u, "sem ");
    n = text_add(s->line, sizeof(s->line), n,
                 result_tag(s->language, s->sem_signal_done, s->sem_signal_rc));
    n = text_add(s->line, sizeof(s->line), n, " rc="); n = add_s32(s->line, sizeof(s->line), n, s->sem_signal_rc);
    n = text_add(s->line, sizeof(s->line), n, " flag ");
    n = text_add(s->line, sizeof(s->line), n,
                 result_tag(s->language, s->flag_set_done, s->flag_set_rc));
    n = text_add(s->line, sizeof(s->line), n, " rc="); (void)add_s32(s->line, sizeof(s->line), n, s->flag_set_rc);
    draw_text(s, 395u, 300u, s->line, C_MUTED);
    draw_text(s, 395u, 330u, s->language == FSX_V3_LANG_ZH ?
              "预期：返回桌面且不重启" : "Expect desktop return without reboot", C_MUTED);
}

static void draw_back_page(v31test_state_t *s)
{
    draw_text(s, 30u, 125u, s->language == FSX_V3_LANG_ZH ?
              "短按 BACK：打开“确认退出？”；再短按：关闭弹窗。" :
              "Short BACK opens “Exit?”; short BACK again closes it.", C_WHITE);
    draw_text(s, 30u, 170u, s->language == FSX_V3_LANG_ZH ?
              "长按 BACK 由平台处理，直接回到电台。" :
              "Long BACK is handled by the platform and returns to radio.", C_YELLOW);
    draw_text(s, 30u, 220u, s->language == FSX_V3_LANG_ZH ?
              "通过 / 失败以最近按键事件和弹窗状态为准。" :
              "Check recent key events and the confirmation state.", C_MUTED);
    s->line[0] = '\0';
    uint32_t n = text_add(s->line, sizeof(s->line), 0u, "short BACK press/release=");
    n = add_u32(s->line, sizeof(s->line), n, s->back_press_count);
    n = text_add(s->line, sizeof(s->line), n, "/");
    n = add_u32(s->line, sizeof(s->line), n, s->back_release_count);
    n = text_add(s->line, sizeof(s->line), n,
                 (s->back_press_count >= 2u && s->back_release_count >= 2u) ?
                 (s->language == FSX_V3_LANG_ZH ? " 通过" : " PASS") :
                 (s->language == FSX_V3_LANG_ZH ? " 待测" : " PENDING"));
    draw_text(s, 30u, 250u, s->line, C_GREEN);
    draw_text(s, 48u, 280u, s->modal_open ?
              (s->language == FSX_V3_LANG_ZH ? "确认退出？" : "Exit application?") :
              (s->language == FSX_V3_LANG_ZH ? "弹窗：关闭" : "Dialog: closed"),
              s->modal_open ? C_CYAN : C_GREEN);
}

static void draw_radio_page(v31test_state_t *s)
{
    draw_text(s, 20u, 90u, s->language == FSX_V3_LANG_ZH ?
              "每秒刷新；OK 表示 valid_mask 含对应位，INVALID 表示无有效位。" :
              "Refreshes every second; OK means valid_mask has the field bit.", C_MUTED);
    draw_live_radio(s);
}

static void draw_screen(v31test_state_t *s)
{
    if (s->k->gfx.fill_rect)
        s->k->gfx.fill_rect(s->fb, 0u, 0u, FSX_V3_SCREEN_W, FSX_V3_SCREEN_H, C_BG);
    s->k->gfx.fill_rect(s->fb, 12u, 10u, 776u, 460u, C_PANEL);
    draw_text(s, 28u, 20u, "V31TEST | FSX 0x0301 API test", C_CYAN);
    for (uint32_t i = 0u; i < PAGE_COUNT; ++i) {
        uint32_t x = 22u + i * 151u;
        s->k->gfx.fill_rect(s->fb, x, 54u, 143u, 34u, i == s->page ? C_ACTIVE : C_TAB);
        draw_text(s, x + 12u, 64u,
                  s->language == FSX_V3_LANG_ZH ? g_page_zh[i] : g_page_en[i], C_WHITE);
    }
    if (s->page == PAGE_FILES) draw_files_page(s);
    else if (s->page == PAGE_KEYS) draw_keys_page(s);
    else if (s->page == PAGE_RTOS) draw_rtos_page(s);
    else if (s->page == PAGE_BACK) draw_back_page(s);
    else draw_radio_page(s);
    draw_text(s, 30u, 450u, s->log_ok ? "FSX.LOG: OK" : "FSX.LOG: ERROR", s->log_ok ? C_GREEN : C_RED);
    if (s->modal_open) {
        s->k->gfx.fill_rect(s->fb, 230u, 190u, 340u, 150u, C_TAB);
        draw_text(s, 292u, 208u, s->language == FSX_V3_LANG_ZH ? "确认退出？" : "Exit application?", C_WHITE);
        draw_button(s, 254u, 262u, 130u, s->language == FSX_V3_LANG_ZH ? "留在此页" : "STAY", C_BTN);
        draw_button(s, 410u, 262u, 130u, s->language == FSX_V3_LANG_ZH ? "退出" : "EXIT", C_RED);
    }
    if (s->k->gfx.present) (void)s->k->gfx.present(0u, FSX_V3_SCREEN_H);
}

static void process_touch(v31test_state_t *s, int32_t x, int32_t y)
{
    if (s->modal_open) {
        if (y >= 252 && y <= 324) {
            if (x < 400) {
                s->modal_open = 0u;
                log_message(s, "BACK dialog stayed open and was dismissed");
            } else {
                s->modal_open = 0u;
                log_message(s, "BACK dialog exit button selected");
                s->k->sys.request_exit();
            }
        }
        return;
    }
    if (y >= 54 && y < 90) {
        if (x >= 22) {
            for (uint32_t i = 0u; i < PAGE_COUNT; ++i) {
                uint32_t left = 22u + i * 151u;
                if ((uint32_t)x >= left && (uint32_t)x < left + 143u) s->page = i;
            }
        }
        return;
    }
    if (s->page == PAGE_FILES && y >= 396 && x < 300) {
        run_file_tests(s);
    } else if (s->page == PAGE_KEYS && y >= 335 && y <= 380) {
        if (x < 265) {
            uint32_t enabled = s->key_passthrough ? 0u : 1u;
            uint32_t mask = enabled ? (1u << (KEY_TEST - 0x0300u)) : 0u;
            (void)s->k->input.set_key_passthrough(mask);
            s->key_pass_rc = FSX_V3_OK;
            s->key_pass_done = 1u;
            s->key_passthrough = enabled;
            log_message(s, s->key_passthrough ? "key 0x0302 passthrough on" : "key 0x0302 passthrough off");
        } else if (x < 510) {
            s->forward_rc = FSX_V3_E_UNSUPPORTED;
            s->forward_done = 1u;
            log_message(s, "forward_key not part of 0x0301 ABI");
        } else {
            uint32_t tone = x < 608 ? 1u : (x < 698 ? 2u : 3u);
            s->beep_rc[tone - 1u] = s->k->input.beep(tone);
            s->beep_done_mask |= 1u << (tone - 1u);
            s->line[0] = '\0';
            uint32_t n = text_add(s->line, sizeof(s->line), 0u, "beep tone=");
            n = add_u32(s->line, sizeof(s->line), n, tone);
            n = text_add(s->line, sizeof(s->line), n, " rc=");
            (void)add_s32(s->line, sizeof(s->line), n, s->beep_rc[tone - 1u]);
            log_message(s, s->line);
        }
    } else if (s->page == PAGE_RTOS && y >= 220 && y <= 275) {
        if (x < 250) {
            int32_t rc = start_rtos(s);
            s->rt_start_rc = rc;
            s->rt_start_done = 1u;
            s->line[0] = '\0'; uint32_t n = text_add(s->line, sizeof(s->line), 0u, "start RTOS rc=");
            (void)add_s32(s->line, sizeof(s->line), n, rc); log_message(s, s->line);
        } else if (x < 490 && s->rt_started) {
            int32_t rc = s->k->rtos.sem_signal(s->sem_handle);
            s->sem_signal_rc = rc;
            s->sem_signal_done = 1u;
            s->line[0] = '\0'; uint32_t n = text_add(s->line, sizeof(s->line), 0u, "sem_signal rc=");
            (void)add_s32(s->line, sizeof(s->line), n, rc); log_message(s, s->line);
        } else if (x < 730 && s->rt_started) {
            int32_t rc = s->k->rtos.flg_set(s->flag_handle, 1u);
            s->flag_set_rc = rc;
            s->flag_set_done = 1u;
            s->line[0] = '\0'; uint32_t n = text_add(s->line, sizeof(s->line), 0u, "flg_set rc=");
            (void)add_s32(s->line, sizeof(s->line), n, rc); log_message(s, s->line);
        }
    } else if (s->page == PAGE_RTOS && y >= 294 && y <= 350 && x < 390) {
        if (!s->rt_started) {
            s->rt_start_rc = start_rtos(s);
            s->rt_start_done = 1u;
        }
        if (s->rt_started) request_direct_exit(s);
    }
}

static int32_t validate_api(const fsx_v3_ctx *k)
{
    if (!k || k->abi_version != FSX_V3_ABI_VERSION ||
        k->struct_size < sizeof(fsx_v3_ctx) ||
        k->platform_version < FSX_V3_PLATFORM_VERSION ||
        (k->capabilities & V31TEST_REQUIRED_CAPS) != V31TEST_REQUIRED_CAPS)
        return FSX_V3_E_UNSUPPORTED;
    if (k->fs.version != FSX_V3_API_VERSION ||
        k->input.version != FSX_V3_API_VERSION ||
        k->rtos.version != FSX_V3_API_VERSION ||
        k->radio.version != FSX_V3_API_VERSION ||
        !k->fs.mkdir || !k->fs.remove || !k->fs.rename ||
        !k->fs.stat || !k->fs.tell ||
        !k->input.set_back_mode || !k->input.set_key_passthrough || !k->input.beep ||
        !k->rtos.sem_create || !k->rtos.sem_delete || !k->rtos.sem_wait ||
        !k->rtos.sem_signal || !k->rtos.flg_create || !k->rtos.flg_delete ||
        !k->rtos.flg_wait || !k->rtos.flg_set || !k->radio.get_live_state)
        return FSX_V3_E_UNSUPPORTED;
    return FSX_V3_OK;
}

int app_main(const fsx_v3_ctx *k)
{
    volatile uint8_t *clear = (volatile uint8_t *)&g_app;
    for (uint32_t i = 0u; i < sizeof(g_app); ++i) clear[i] = 0u;
    int32_t api_rc = validate_api(k);
    if (api_rc != FSX_V3_OK || !k->gfx.canvas_acquire || !k->gfx.fill_rect ||
        !k->gfx.draw_utf8 || !k->input.poll_touch || !k->input.pop_key_event ||
        !k->sys.request_exit || !k->sys.exit_requested || !k->time.delay_ticks)
        return api_rc != FSX_V3_OK ? api_rc : FSX_V3_E_INVALID;

    g_app.k = k;
    g_app.fb = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();
    g_app.language = k->sys.lang && k->sys.lang() == FSX_V3_LANG_ZH ?
                     FSX_V3_LANG_ZH : FSX_V3_LANG_EN;
    g_app.page = PAGE_FILES;
    g_app.log_ok = 1u;
    g_app.key_pass_rc = FSX_V3_OK;
    g_app.forward_rc = FSX_V3_OK;
    for (uint32_t i = 0u; i < 3u; ++i) g_app.beep_rc[i] = FSX_V3_OK;
    if (!g_app.fb) return FSX_V3_E_INVALID;
    (void)k->input.set_back_mode(FSX_V3_BACK_MODE_KEY);
    log_message(&g_app, "start platform=0x00030100 abi=0x0301");

    while (!k->sys.exit_requested()) {
        int32_t x = 0, y = 0;
        g_app.now_ms = k->utc.now_ms ? k->utc.now_ms() :
                       (k->time.uptime_ticks ? k->time.uptime_ticks() * 10u : g_app.now_ms);
        handle_key_events(&g_app);
        if (k->input.poll_touch(&x, &y)) process_touch(&g_app, x, y);
        if (g_app.sem_received != g_app.logged_sem_received) {
            g_app.line[0] = '\0';
            uint32_t n = text_add(g_app.line, sizeof(g_app.line), 0u, "sem waiter received=");
            (void)add_u32(g_app.line, sizeof(g_app.line), n, g_app.sem_received);
            log_message(&g_app, g_app.line);
            g_app.logged_sem_received = g_app.sem_received;
        }
        if (g_app.flag_received != g_app.logged_flag_received) {
            g_app.line[0] = '\0';
            uint32_t n = text_add(g_app.line, sizeof(g_app.line), 0u, "flag waiter received=");
            (void)add_u32(g_app.line, sizeof(g_app.line), n, g_app.flag_received);
            log_message(&g_app, g_app.line);
            g_app.logged_flag_received = g_app.flag_received;
        }
        if (!g_app.has_drawn || (uint32_t)(g_app.now_ms - g_app.last_draw_ms) >= 100u) {
            draw_screen(&g_app);
            g_app.has_drawn = 1u;
            g_app.last_draw_ms = g_app.now_ms;
        }
        if (k->sys.exit_requested()) break;
        k->time.delay_ticks(1);
    }

    if (!g_app.direct_exit) {
        cleanup_rtos(&g_app);
        if (g_app.key_passthrough) {
            (void)k->input.set_key_passthrough(0u);
            log_message(&g_app, "key passthrough cleared on exit");
            g_app.key_passthrough = 0u;
        }
    }
    log_message(&g_app, g_app.direct_exit ?
                "exit with sync waiters; platform cleanup expected" : "normal exit complete");
    return FSX_V3_OK;
}

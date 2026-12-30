#include "fsu_host.h"
#include "fsu_service_core.h"
#include "fsx_v3_font.h"

#include <stddef.h>

static fsu_host_hooks_t g_fsu_hooks;
static fsu_service_t g_fsu_svc;
static uint32_t g_fsu_rng_state;
static void *g_fsu_write_fp;
static void *g_fsu_read_fp;
static char g_fsu_read_path[FSU_MAX_PATH + 1u];
static volatile uint32_t g_bridge_tx_busy;
static volatile uint32_t g_fsu_credit_pending;
static volatile uint32_t g_fsu_credit_deferred;
static uint8_t g_fsu_tx_credit_bound[2];
enum {
    FSU_BRIDGE_TX_TIMEOUT_MS = 2000u,
    FSU_REPLY_LOG_INTERVAL_MS = 10000u,
    FSU_REPLY_LOG_CAP = 4u,
    FSU_TRANSFER_IDLE_MS = 250u,
    FSU_CREDIT_REFILL_MS = 60u,
    FSU_WINDOW = 2u,
};
typedef struct {
    uint32_t queued_ms;
    uint32_t busy_count;
    uint32_t seq;
    uint8_t kind;
} fsu_bridge_tx_meta_t;
typedef struct {
    uint32_t queued_ms;
    uint32_t submit_ms;
    uint32_t busy_count;
    uint32_t seq;
    uint8_t kind;
    uint8_t result;
} fsu_reply_diag_t;
static fsu_bridge_tx_meta_t g_fsu_tx_meta[2];
static fsu_reply_diag_t g_fsu_reply_diag[FSU_REPLY_LOG_CAP];
static uint8_t g_fsu_reply_diag_head;
static uint8_t g_fsu_reply_diag_count;
static uint32_t g_fsu_reply_diag_last_ms;
static uint32_t g_fsu_reply_diag_log_started;
static uint32_t g_fsu_credit_log_ms;
static uint32_t g_fsu_credit_log_started;
static uint32_t g_fsu_error_log_ms;
static uint32_t g_fsu_error_log_started;
static uint32_t g_fsu_open_log_ms;
static uint32_t g_fsu_last_rx_ms;
static uint32_t g_fsu_rx_recent;
static uint32_t g_fsu_refill_due;
static uint32_t g_fsu_open_log_started;
static uint32_t g_fsu_open_pending;
static uint16_t g_fsu_error_pending;

static void fsu_bridge_emit_credit(const fsx_tx_host_ops_t *tops, uint32_t value);

static const char g_mode_rb[] = "rb";
static const char g_mode_wb[] = "wb";

static uint8_t fh_upper(uint8_t c)
{
    return (c >= 'a' && c <= 'z') ? (uint8_t)(c - ('a' - 'A')) : c;
}

static int fh_eq_ci(const char *a, const char *b)
{
    while (*a != '\0' && *b != '\0') {
        if (fh_upper((uint8_t)*a) != fh_upper((uint8_t)*b))
            return 0;
        ++a;
        ++b;
    }
    return *a == '\0' && *b == '\0';
}

static void fh_copy(char *dst, const char *src, uint32_t cap)
{
    uint32_t i = 0u;
    if (cap == 0u)
        return;
    while (src[i] != '\0' && i + 1u < cap) {
        dst[i] = src[i];
        ++i;
    }
    dst[i] = '\0';
}

static void to_win_path(const char *norm, char out[160])
{
    uint32_t i = 0u;
    uint32_t o = 3u;
    out[0] = 'I';
    out[1] = ':';
    out[2] = '\\';
    while (norm[i] != '\0' && o < 159u) {
        out[o++] = (norm[i] == '/') ? '\\' : norm[i];
        ++i;
    }
    out[o] = '\0';
}

static uint32_t host_now_ms(void)
{
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    if (sh && sh->tx_ops && sh->tx_ops->utc_now_ms)
        return sh->tx_ops->utc_now_ms();
    return 0u;
}

static void host_bridge_diag_reset_idle(void)
{
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    const fsx_tx_host_ops_t *tops = sh ? sh->tx_ops : 0;
    if (tops && tops->struct_size >= (uint32_t)(offsetof(fsx_tx_host_ops_t, bridge_diag_flush) +
                                                sizeof(tops->bridge_diag_flush)) &&
        tops->bridge_diag_flush)
        tops->bridge_diag_flush(0u);
}

uint32_t fsu_host_bridge_busy(void)
{
    return (g_fsu_write_fp != 0 || g_fsu_read_fp != 0 || g_bridge_tx_busy != 0u) ? 1u : 0u;
}

static void host_set_bridge_error(const fsx_tx_host_ops_t *tops, uint16_t status)
{
    if (!tops || !tops->bridge_active_ptr)
        return;
    volatile uint8_t *state = tops->bridge_active_ptr;
    uint8_t old = __atomic_load_n(state, __ATOMIC_ACQUIRE);
    for (;;) {
        const uint8_t next = (uint8_t)((old & (uint8_t)~FSX_BRIDGE_ERROR_MASK) |
                                       (((uint8_t)status & 0x0Fu) << FSX_BRIDGE_ERROR_SHIFT));
        if (__atomic_compare_exchange_n(state, &old, next, 0,
                                        __ATOMIC_RELEASE, __ATOMIC_ACQUIRE))
            return;
    }
}

static const char *host_fsu_error_code(uint16_t status)
{
    switch (status) {
    case FSU_BAD_FRAME: return "E_FSU_BAD_FRAME";
    case FSU_BAD_CRC: return "E_FSU_BAD_CRC";
    case FSU_BAD_SESSION: return "E_FSU_BAD_SESSION";
    case FSU_BUSY: return "E_FSU_BUSY";
    case FSU_DENIED: return "E_FSU_DENIED";
    case FSU_BAD_PATH: return "E_FSU_BAD_PATH";
    case FSU_NO_SPACE: return "E_FSU_NO_SPACE";
    case FSU_IO: return "E_FSU_IO";
    case FSU_BAD_PACKAGE: return "E_FSU_BAD_PACKAGE";
    case FSU_BAD_SIGNATURE: return "E_FSU_BAD_SIGNATURE";
    case FSU_UNSUPPORTED: return "E_FSU_UNSUPPORTED";
    case FSU_BAD_SEQUENCE: return "E_FSU_BAD_SEQUENCE";
    default: return "E_FSU_UNKNOWN";
    }
}

static void host_append_u32(char *out, uint32_t cap, uint32_t *used, uint32_t value)
{
    char digits[10];
    uint32_t count = 0u;
    do {
        const uint32_t q = value / 10u;
        digits[count++] = (char)('0' + value - q * 10u);
        value = q;
    } while (value != 0u && count < sizeof(digits));
    while (count != 0u && *used + 1u < cap)
        out[(*used)++] = digits[--count];
}

static uint32_t host_queue_bridge_log(const fsx_tx_host_ops_t *tops,
                                      const char *level, const char *code,
                                      const char *detail)
{
    if (!tops || tops->struct_size < (uint32_t)(offsetof(fsx_tx_host_ops_t, bridge_log_event) +
                                                sizeof(tops->bridge_log_event)) ||
        !tops->bridge_log_event)
        return 0u;
    return tops->bridge_log_event(level, code, detail);
}

enum {
    FSU_REPLY_SUBMITTED = 1u,
    FSU_REPLY_DROP_TIMEOUT = 2u,
    FSU_REPLY_DROP_QUEUE_FULL = 3u,
    FSU_REPLY_DROP_BAD_LENGTH = 4u,
    FSU_REPLY_DROP_TRANSPORT_OFF = 5u,
};

static void host_reply_diag_text(char *out, uint32_t cap, uint32_t *used, const char *text)
{
    while (*text != '\0' && *used + 1u < cap)
        out[(*used)++] = *text++;
}

static void host_reply_diag_record(const fsu_bridge_tx_meta_t *meta,
                                   uint8_t result, uint32_t submit_ms)
{
    if (g_fsu_reply_diag_count >= FSU_REPLY_LOG_CAP) {
        g_fsu_reply_diag_head = (uint8_t)((g_fsu_reply_diag_head + 1u) &
                                          (FSU_REPLY_LOG_CAP - 1u));
        g_fsu_reply_diag_count--;
    }
    const uint8_t idx = (uint8_t)((g_fsu_reply_diag_head + g_fsu_reply_diag_count) &
                                  (FSU_REPLY_LOG_CAP - 1u));
    fsu_reply_diag_t *entry = &g_fsu_reply_diag[idx];
    entry->queued_ms = meta->queued_ms;
    entry->submit_ms = submit_ms;
    entry->busy_count = meta->busy_count;
    entry->seq = meta->seq;
    entry->kind = meta->kind;
    entry->result = result;
    g_fsu_reply_diag_count++;
}

static void host_reply_diag_flush(const fsx_tx_host_ops_t *tops, uint32_t now_ms)
{
    if (g_fsu_reply_diag_count == 0u ||
        (g_fsu_reply_diag_log_started != 0u &&
         (uint32_t)(now_ms - g_fsu_reply_diag_last_ms) < FSU_REPLY_LOG_INTERVAL_MS))
        return;
    const fsu_reply_diag_t *entry = &g_fsu_reply_diag[g_fsu_reply_diag_head];
    char detail[128];
    uint32_t n = 0u;
    host_reply_diag_text(detail, sizeof(detail), &n, "seq=");
    host_append_u32(detail, sizeof(detail), &n, entry->seq);
    host_reply_diag_text(detail, sizeof(detail), &n, " kind=");
    host_append_u32(detail, sizeof(detail), &n, entry->kind);
    host_reply_diag_text(detail, sizeof(detail), &n, " queued_ms=");
    host_append_u32(detail, sizeof(detail), &n, entry->queued_ms);
    host_reply_diag_text(detail, sizeof(detail), &n, " busy=");
    host_append_u32(detail, sizeof(detail), &n, entry->busy_count);
    host_reply_diag_text(detail, sizeof(detail), &n,
                         entry->result == FSU_REPLY_SUBMITTED ? " result=submit submit_ms=" : " result=drop reason=");
    if (entry->result == FSU_REPLY_SUBMITTED) {
        host_append_u32(detail, sizeof(detail), &n, entry->submit_ms);
    } else if (entry->result == FSU_REPLY_DROP_TIMEOUT) {
        host_reply_diag_text(detail, sizeof(detail), &n, "timeout");
    } else if (entry->result == FSU_REPLY_DROP_QUEUE_FULL) {
        host_reply_diag_text(detail, sizeof(detail), &n, "queue_full");
    } else if (entry->result == FSU_REPLY_DROP_BAD_LENGTH) {
        host_reply_diag_text(detail, sizeof(detail), &n, "bad_length");
    } else {
        host_reply_diag_text(detail, sizeof(detail), &n, "transport_off");
    }
    detail[n] = '\0';
    const uint32_t submitted = entry->result == FSU_REPLY_SUBMITTED;
    if (host_queue_bridge_log(tops, submitted ? "INFO" : "WARN",
                              submitted ? "I_FSU_E9_REPLY" : "W_FSU_E9_DROP",
                              detail) != 0u) {
        g_fsu_reply_diag_head = (uint8_t)((g_fsu_reply_diag_head + 1u) &
                                          (FSU_REPLY_LOG_CAP - 1u));
        g_fsu_reply_diag_count--;
        g_fsu_reply_diag_last_ms = now_ms;
        g_fsu_reply_diag_log_started = 1u;
    }
}

static void host_bridge_diag_queue_pending(const fsx_tx_host_ops_t *tops, uint32_t now_ms,
                                            uint32_t force)
{
    if (!tops)
        return;
    if (g_fsu_error_pending != 0u &&
        (force != 0u || g_fsu_error_log_started == 0u ||
         (uint32_t)(now_ms - g_fsu_error_log_ms) >= 60000u) &&
        host_queue_bridge_log(tops, "WARN", host_fsu_error_code(g_fsu_error_pending),
                              "FSU1 request rejected") != 0u) {
        g_fsu_error_log_ms = now_ms;
        g_fsu_error_log_started = 1u;
        g_fsu_error_pending = 0u;
    }

    if (g_fsu_open_pending != 0u &&
        (force != 0u || g_fsu_open_log_started == 0u ||
         (uint32_t)(now_ms - g_fsu_open_log_ms) >= 60000u)) {
        char detail[32];
        uint32_t n = 0u;
        const char *prefix = "sessions_opened=";
        while (*prefix != '\0' && n + 1u < sizeof(detail))
            detail[n++] = *prefix++;
        host_append_u32(detail, sizeof(detail), &n, g_fsu_open_pending);
        detail[n] = '\0';
        if (host_queue_bridge_log(tops, "INFO", "I_FSU_OPEN", detail) != 0u) {
            g_fsu_open_log_ms = now_ms;
            g_fsu_open_log_started = 1u;
            g_fsu_open_pending = 0u;
        }
    }

    if (__atomic_load_n(&g_fsu_credit_pending, __ATOMIC_ACQUIRE) != 0u &&
        (force != 0u || g_fsu_credit_log_started == 0u ||
         (uint32_t)(now_ms - g_fsu_credit_log_ms) >= 60000u)) {
        const uint32_t credits = __atomic_exchange_n(&g_fsu_credit_pending, 0u, __ATOMIC_ACQ_REL);
        if (credits != 0u) {
            char detail[32];
            uint32_t n = 0u;
            const char *prefix = "credit_returns=";
            while (*prefix != '\0' && n + 1u < sizeof(detail))
                detail[n++] = *prefix++;
            host_append_u32(detail, sizeof(detail), &n, credits);
            detail[n] = '\0';
            if (host_queue_bridge_log(tops, "INFO", "I_BRIDGE_CREDIT", detail) != 0u) {
                g_fsu_credit_log_ms = now_ms;
                g_fsu_credit_log_started = 1u;
            } else {
                (void)__atomic_fetch_add(&g_fsu_credit_pending, credits, __ATOMIC_RELAXED);
            }
        }
    }
}

static void host_bridge_diag_tick(uint32_t now_ms, uint32_t idle_safe)
{
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    const fsx_tx_host_ops_t *tops = sh ? sh->tx_ops : 0;
    if (!sh || !tops)
        return;
    if (!sh->fsx || sh->fsx->desktop_visible == 0u ||
        sh->fsx->exit_requested != 0u || sh->fsx->return_radio_requested != 0u ||
        sh->fsx->in_poweroff != 0u || sh->fsx->swap_busy != 0u ||
        sh->fsx->in_anim != 0u || sh->fsx->in_plugin != 0u ||
        (sh->v3_app_active && *sh->v3_app_active != 0u) ||
        (sh->anim_io_mode && *sh->anim_io_mode != 0u) ||
        (sh->has_active_write_fd && sh->has_active_write_fd() != 0u) ||
        fsu_host_bridge_busy())
        idle_safe = 0u;

    if (idle_safe != 0u) {
        host_bridge_diag_queue_pending(tops, now_ms, 0u);
        host_reply_diag_flush(tops, now_ms);
    }
    if (tops->struct_size >= (uint32_t)(offsetof(fsx_tx_host_ops_t, bridge_diag_flush) +
                                        sizeof(tops->bridge_diag_flush)) &&
        tops->bridge_diag_flush)
        tops->bridge_diag_flush(idle_safe);
}

static void host_note_fsu_error(const fsx_tx_host_ops_t *tops, uint16_t status)
{
    host_set_bridge_error(tops, status);
    if (status != FSU_OK)
        g_fsu_error_pending = status;
}

static void close_cached_read(void)
{
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    if (g_fsu_read_fp != 0) {
        if (sh && sh->legacy_api && sh->legacy_api->sd_fclose)
            (void)sh->legacy_api->sd_fclose(g_fsu_read_fp);
        g_fsu_read_fp = 0;
    }
    g_fsu_read_path[0] = '\0';
}

static int sd_io_acquire(uint32_t *font_locked)
{
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    *font_locked = 0u;
    if (!sh || !sh->legacy_api || !sh->sd_is_mounted || sh->sd_is_mounted() == 0u)
        return -1;
    if (g_fsu_hooks.cancel_icon_prefetch != 0)
        g_fsu_hooks.cancel_icon_prefetch();
    if (fsx_v3_font_lock() != 0)
        return -1;
    *font_locked = 1u;
    if (fsx_v3_font_file_is_open_locked() != 0u &&
        fsx_v3_font_suspend_file_locked() == 0u) {
        fsx_v3_font_unlock();
        *font_locked = 0u;
        return -1;
    }
    return 0;
}

static void sd_io_release(uint32_t font_locked)
{
    if (font_locked != 0u)
        fsx_v3_font_unlock();
}

static uint32_t host_random_id(void *ctx)
{
    (void)ctx;
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    uint32_t cyc = (sh && sh->pmccntr_read) ? sh->pmccntr_read() : 0x13572468u;
    uint32_t ms = host_now_ms();
    g_fsu_rng_state ^= cyc ^ (ms * 2654435761u) ^ 0x9E3779B9u;
    g_fsu_rng_state = g_fsu_rng_state * 1664525u + 1013904223u;
    return g_fsu_rng_state != 0u ? g_fsu_rng_state : 0x5A3C1927u;
}

static int host_is_busy(void *ctx)
{
    (void)ctx;
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    if (!sh || !sh->fsx || !sh->sd_is_mounted)
        return 1;
    if (sh->fsx->desktop_visible == 0u || sh->fsx->exit_requested != 0u ||
        sh->fsx->return_radio_requested != 0u || sh->fsx->in_poweroff != 0u)
        return 1;
    if (sh->v3_app_active && *sh->v3_app_active != 0u)
        return 1;
    if (sh->fsx->swap_busy != 0u || sh->fsx->in_anim != 0u || sh->fsx->in_plugin != 0u)
        return 1;
    if (sh->anim_io_mode && *sh->anim_io_mode != 0u)
        return 1;
    if (sh->has_active_write_fd && sh->has_active_write_fd() != 0u)
        return 1;
    return 0;
}

enum {
    FSU_HOST_GATE_OPEN = 0u,
    FSU_HOST_GATE_CLAIMED = 0xffffu,
};

static uint16_t host_gate_status(const fsx_shell_host_t *sh, uint32_t transport_claimed)
{
    if (transport_claimed != 0u)
        return FSU_HOST_GATE_CLAIMED;
    if (!sh || !sh->fsx || sh->fsx->desktop_visible == 0u ||
        sh->fsx->exit_requested != 0u || sh->fsx->return_radio_requested != 0u ||
        sh->fsx->in_poweroff != 0u)
        return FSU_BUSY;
    if (sh->fsx->swap_busy != 0u || sh->fsx->in_anim != 0u ||
        sh->fsx->in_plugin != 0u || (sh->anim_io_mode && *sh->anim_io_mode != 0u))
        return FSU_BUSY;
    if (sh->tx_ops && sh->tx_ops->bridge_active_ptr &&
        ((*sh->tx_ops->bridge_active_ptr >> 1) & 7u) != FSX_TX_BRIDGE_RAM_NONE)
        return FSU_BUSY;
    if (sh->v3_app_active && *sh->v3_app_active != 0u)
        return FSU_BUSY;
    return FSU_HOST_GATE_OPEN;
}

static int host_list_page(void *ctx, const char *path, uint32_t cursor,
                          uint8_t *out, uint16_t cap, uint16_t *out_len,
                          uint32_t *next_cursor, int *done)
{
    (void)ctx;
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    uint32_t fl = 0u;
    char win_path[160];
    void *dp;
    uint32_t idx = 0u;
    uint16_t used = 0u;
    int more = 0;

    *out_len = 0u;
    *done = 1;
    *next_cursor = cursor;
    close_cached_read();
    if (g_fsu_write_fp != 0)
        return -1;
    if (sd_io_acquire(&fl) != 0)
        return -1;
    if (!sh->legacy_api->sd_opendir || !sh->legacy_api->sd_readdir || !sh->legacy_api->sd_closedir) {
        sd_io_release(fl);
        return -1;
    }
    to_win_path(path, win_path);
    dp = sh->legacy_api->sd_opendir(win_path);
    if (!dp) {
        sd_io_release(fl);
        return -1;
    }
    for (;;) {
        void *ent = sh->legacy_api->sd_readdir(dp);
        uint32_t raw_ptr;
        const uint8_t *raw;
        uint8_t attr;
        const char *ename;
        uint32_t nlen;
        uint32_t need;

        if (!ent || ent == (void *)(uintptr_t)-1)
            break;
        raw_ptr = *(const uint32_t *)ent;
        if (raw_ptr == 0u)
            continue;
        raw = (const uint8_t *)(uintptr_t)raw_ptr;
        attr = raw[0x0Bu];
        if ((attr & 0x08u) != 0u)
            continue;
        ename = (const char *)((const uint8_t *)ent + 0x0Au);
        if (ename[0] == '\0' || (ename[0] == '.' && ename[1] == '\0') ||
            (ename[0] == '.' && ename[1] == '.' && ename[2] == '\0'))
            continue;
        /* Hide UI/, SWAP.BIN, FSX.LOG, BUILD.ID, and temp files from USB listing */
        if (fh_eq_ci(ename, "UI") || fh_eq_ci(ename, "SWAP.BIN") ||
            fh_eq_ci(ename, "FSX.LOG") || fh_eq_ci(ename, "BUILD.ID") ||
            (ename[0] == '.' && fh_upper((uint8_t)ename[1]) == 'O' &&
             fh_upper((uint8_t)ename[2]) == 'T' && fh_upper((uint8_t)ename[3]) == 'A' &&
             ename[4] == '-'))
            continue;
        if (idx < cursor) {
            ++idx;
            continue;
        }
        nlen = 0u;
        while (ename[nlen] != '\0')
            ++nlen;
        need = nlen + ((attr & 0x10u) ? 2u : 1u);
        if ((uint32_t)used + need > cap) {
            more = 1;
            break;
        }
        for (uint32_t i = 0u; i < nlen; ++i)
            out[used++] = (uint8_t)ename[i];
        if ((attr & 0x10u) != 0u)
            out[used++] = '/';
        out[used++] = '\n';
        ++idx;
    }
    (void)sh->legacy_api->sd_closedir(dp);
    sd_io_release(fl);
    *out_len = used;
    *next_cursor = idx;
    *done = more ? 0 : 1;
    return 0;
}

static int host_stat(void *ctx, const char *path, uint32_t *size, int *is_dir)
{
    (void)ctx;
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    uint32_t fl = 0u;
    char win_path[160];
    char dir_buf[160];
    int32_t last_sep = -1;
    uint32_t len = 0u;
    void *dp;
    int rc = -1;

    if (size) *size = 0u;
    if (is_dir) *is_dir = 0;
    close_cached_read();
    if (g_fsu_write_fp != 0)
        return -2;
    if (sd_io_acquire(&fl) != 0)
        return -2;
    if (!sh->legacy_api->sd_opendir || !sh->legacy_api->sd_readdir || !sh->legacy_api->sd_closedir) {
        sd_io_release(fl);
        return -2;
    }
    to_win_path(path, win_path);
    while (win_path[len] != '\0') {
        if (win_path[len] == '\\')
            last_sep = (int32_t)len;
        ++len;
    }
    if (last_sep < 2) {
        sd_io_release(fl);
        return -2;
    }
    for (uint32_t i = 0u; i < (uint32_t)last_sep; ++i)
        dir_buf[i] = win_path[i];
    dir_buf[(uint32_t)last_sep] = '\0';
    const char *leaf = win_path + (uint32_t)last_sep + 1u;
    dp = sh->legacy_api->sd_opendir(dir_buf);
    if (dp) {
        for (;;) {
            void *ent = sh->legacy_api->sd_readdir(dp);
            uint32_t raw_ptr;
            const uint8_t *raw;
            uint8_t attr;
            const char *ename;
            if (!ent || ent == (void *)(uintptr_t)-1)
                break;
            raw_ptr = *(const uint32_t *)ent;
            if (raw_ptr == 0u)
                continue;
            raw = (const uint8_t *)(uintptr_t)raw_ptr;
            attr = raw[0x0Bu];
            if ((attr & 0x08u) != 0u)
                continue;
            ename = (const char *)((const uint8_t *)ent + 0x0Au);
            if (fh_eq_ci(ename, leaf)) {
                if (size)
                    *size = (uint32_t)raw[0x1Cu] |
                            ((uint32_t)raw[0x1Du] << 8) |
                            ((uint32_t)raw[0x1Eu] << 16) |
                            ((uint32_t)raw[0x1Fu] << 24);
                if (is_dir)
                    *is_dir = (attr & 0x10u) ? 1 : 0;
                rc = 0;
                break;
            }
        }
        (void)sh->legacy_api->sd_closedir(dp);
    }
    sd_io_release(fl);
    return rc;
}

static int host_read_at(void *ctx, const char *path, uint32_t offset,
                        uint8_t *out, uint16_t cap, uint16_t *out_len)
{
    (void)ctx;
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    uint32_t fl = 0u;
    char win_path[160];
    uint32_t got;

    *out_len = 0u;
    if (g_fsu_write_fp != 0)
        return -1;
    if (sd_io_acquire(&fl) != 0)
        return -1;
    if (!sh->legacy_api->sd_fopen || !sh->legacy_api->sd_fread ||
        !sh->legacy_api->sd_fseek || !sh->legacy_api->sd_fclose) {
        sd_io_release(fl);
        return -1;
    }
    if (g_fsu_read_fp == 0 || !fh_eq_ci(g_fsu_read_path, path)) {
        close_cached_read();
        to_win_path(path, win_path);
        g_fsu_read_fp = sh->legacy_api->sd_fopen(win_path, g_mode_rb);
        if (!g_fsu_read_fp) {
            sd_io_release(fl);
            return -1;
        }
        fh_copy(g_fsu_read_path, path, (uint32_t)sizeof(g_fsu_read_path));
    }
    if (offset > 0x7FFFFFFFu ||
        sh->legacy_api->sd_fseek(g_fsu_read_fp, (int32_t)offset, FSX_SEEK_SET) != 0) {
        close_cached_read();
        sd_io_release(fl);
        return -1;
    }
    got = sh->legacy_api->sd_fread(out, 1u, cap, g_fsu_read_fp);
    sd_io_release(fl);
    if (got == (uint32_t)-1 || got > cap) {
        close_cached_read();
        return -1;
    }
    *out_len = (uint16_t)got;
    return 0;
}

static int host_create_temp(void *ctx, const char *path)
{
    (void)ctx;
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    uint32_t fl = 0u;
    char win_path[160];

    close_cached_read();
    if (g_fsu_write_fp != 0)
        return -1;
    if (sd_io_acquire(&fl) != 0)
        return -1;
    if (!sh->legacy_api->sd_fopen) {
        sd_io_release(fl);
        return -1;
    }
    to_win_path(path, win_path);
    g_fsu_write_fp = sh->legacy_api->sd_fopen(win_path, g_mode_wb);
    sd_io_release(fl);
    return g_fsu_write_fp != 0 ? 0 : -1;
}

static int host_write_at(void *ctx, const char *path, uint32_t offset,
                         const uint8_t *data, uint16_t length, uint16_t *written)
{
    (void)ctx;
    (void)path;
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    uint32_t fl = 0u;
    uint32_t wrote;

    *written = 0u;
    if (g_fsu_write_fp == 0)
        return -1;
    if (sd_io_acquire(&fl) != 0)
        return -1;
    if (!sh->legacy_api->sd_fwrite || !sh->legacy_api->sd_fseek) {
        sd_io_release(fl);
        return -1;
    }
    if (offset > 0x7FFFFFFFu ||
        sh->legacy_api->sd_fseek(g_fsu_write_fp, (int32_t)offset, FSX_SEEK_SET) != 0) {
        sd_io_release(fl);
        return -1;
    }
    wrote = sh->legacy_api->sd_fwrite(data, 1u, length, g_fsu_write_fp);
    sd_io_release(fl);
    if (wrote == (uint32_t)-1 || wrote > length)
        return -1;
    *written = (uint16_t)wrote;
    return 0;
}

static int host_flush_close_write(void *ctx, const char *path)
{
    (void)ctx;
    (void)path;
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    uint32_t fl = 0u;
    int32_t rc = 0;

    close_cached_read();
    if (g_fsu_write_fp == 0)
        return 0;
    if (sd_io_acquire(&fl) != 0)
        return -1;
    if (sh->legacy_api->sd_fclose)
        rc = sh->legacy_api->sd_fclose(g_fsu_write_fp);
    else
        rc = -1;
    g_fsu_write_fp = 0;
    sd_io_release(fl);
    return rc == 0 ? 0 : -1;
}

static int host_rename_new(void *ctx, const char *from, const char *to)
{
    (void)ctx;
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    uint32_t fl = 0u;
    char from_win[160];
    char to_win[160];
    int32_t rc = -1;

    close_cached_read();
    if (host_stat(0, to, 0, 0) != -1)
        return -1;
    if (sd_io_acquire(&fl) != 0)
        return -1;
    to_win_path(from, from_win);
    to_win_path(to, to_win);
    const char *to_leaf = to_win;
    for (const char *p = to_win; *p != '\0'; ++p)
        if (*p == '\\')
            to_leaf = p + 1;
    if (sh->sd_rename && to_leaf != to_win && *to_leaf != '\0')
        rc = sh->sd_rename(from_win, to_leaf);
    else if (sh->sd_move)
        rc = sh->sd_move(from_win, to_win);
    sd_io_release(fl);
    return rc == 0 ? 0 : -1;
}

static int host_is_app_package_path(const char *path)
{
    static const char prefix[] = "FTX-1/APP/";
    uint32_t i = 0u;
    uint32_t leaf_start;

    if (path == 0)
        return 0;
    while (prefix[i] != '\0') {
        if (path[i] == '\0' || fh_upper((uint8_t)path[i]) != (uint8_t)prefix[i])
            return 0;
        ++i;
    }
    leaf_start = i;
    while (path[i] != '\0') {
        if (path[i] == '/')
            return 0;
        ++i;
    }
    return i - leaf_start >= 8u && fh_eq_ci(path + i - 8u, ".FTX1APP");
}

static int host_remove(void *ctx, const char *path)
{
    (void)ctx;
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    uint32_t fl = 0u;
    char win_path[160];
    int32_t rc = -1;

    close_cached_read();
    if (sd_io_acquire(&fl) != 0)
        return -1;
    to_win_path(path, win_path);
    if (sh->sd_remove)
        rc = sh->sd_remove(win_path);
    sd_io_release(fl);
    if (rc == 0 && host_is_app_package_path(path) && g_fsu_hooks.on_app_list_changed)
        g_fsu_hooks.on_app_list_changed();
    return rc == 0 ? 0 : -1;
}

static int host_mkdir(void *ctx, const char *path)
{
    (void)ctx;
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    uint32_t fl = 0u;
    char win_path[160];
    int32_t rc = -1;

    close_cached_read();
    if (sd_io_acquire(&fl) != 0)
        return -1;
    to_win_path(path, win_path);
    if (sh->sd_mkdir)
        rc = sh->sd_mkdir(win_path);
    sd_io_release(fl);
    return rc == 0 ? 0 : -1;
}

static int host_verify_signature(void *ctx, const char *path, uint32_t size,
                                 const uint8_t digest[FSU_SHA256_BYTES],
                                 uint32_t key_id,
                                 const uint8_t signature[FSU_SIG_BYTES])
{
    (void)ctx;
    (void)path;
    (void)size;
    /* Ed25519 verification remains deferred; service_core checks SHA-256 and the FXV3 header. */
    if (key_id != 0u)
        return 0;
    for (uint32_t i = 0u; i < FSU_SHA256_BYTES; ++i) {
        if (signature[i] != digest[i])
            return 0;
    }
    for (uint32_t i = FSU_SHA256_BYTES; i < FSU_SIG_BYTES; ++i) {
        if (signature[i] != 0u)
            return 0;
    }
    return 1;
}

void fsu_host_init(const fsu_host_hooks_t *hooks)
{
    fsu_io_t io;
    if (!hooks)
        return;
    g_fsu_hooks = *hooks;
    host_bridge_diag_reset_idle();
    g_fsu_write_fp = 0;
    g_fsu_read_fp = 0;
    g_fsu_read_path[0] = '\0';
    g_bridge_tx_busy = 0u;
    g_fsu_credit_pending = 0u;
    g_fsu_credit_deferred = 0u;
    g_fsu_tx_credit_bound[0] = 0u;
    g_fsu_tx_credit_bound[1] = 0u;
    for (uint32_t i = 0u; i < sizeof(g_fsu_tx_meta); ++i)
        ((uint8_t *)g_fsu_tx_meta)[i] = 0u;
    for (uint32_t i = 0u; i < sizeof(g_fsu_reply_diag); ++i)
        ((uint8_t *)g_fsu_reply_diag)[i] = 0u;
    g_fsu_reply_diag_head = 0u;
    g_fsu_reply_diag_count = 0u;
    g_fsu_reply_diag_last_ms = 0u;
    g_fsu_reply_diag_log_started = 0u;
    g_fsu_credit_log_ms = 0u;
    g_fsu_credit_log_started = 0u;
    g_fsu_error_log_ms = 0u;
    g_fsu_error_log_started = 0u;
    g_fsu_open_log_ms = 0u;
    g_fsu_last_rx_ms = 0u;
    g_fsu_rx_recent = 0u;
    g_fsu_refill_due = 0u;
    g_fsu_open_log_started = 0u;
    g_fsu_open_pending = 0u;
    g_fsu_error_pending = 0u;
    host_set_bridge_error(g_fsu_hooks.shost ? g_fsu_hooks.shost->tx_ops : 0, 0u);
    g_fsu_rng_state = 0x46535531u;

    for (uint32_t i = 0u; i < sizeof(io); ++i)
        ((uint8_t *)&io)[i] = 0u;
    io.ctx = 0;
    io.random_id = host_random_id;
    io.is_busy = host_is_busy;
    io.supported_capabilities = FSX_V3_CAPS_SUPPORTED;
    io.list_page = host_list_page;
    io.stat = host_stat;
    io.read_at = host_read_at;
    io.create_temp = host_create_temp;
    io.write_at = host_write_at;
    io.flush = host_flush_close_write;
    io.close_file = host_flush_close_write;
    io.rename_new = host_rename_new;
    io.remove = host_remove;
    io.mkdir = host_mkdir;
    io.free_bytes = 0;
    io.verify_signature = host_verify_signature;
    fsu_service_init(&g_fsu_svc, &io);
}

void fsu_host_set_busy(int busy)
{
    fsu_service_set_busy(&g_fsu_svc, busy);
}

void fsu_host_shutdown(void)
{
    if (g_fsu_svc.active != 0u) {
        uint8_t request_wire[FSU_MAX_FRAME];
        uint8_t response_wire[FSU_MAX_FRAME];
        uint16_t request_len = 0u;
        uint16_t response_len = 0u;
        fsu_frame_t request;
        request.kind = FSU_ABORT;
        request.flags = 0u;
        request.session_id = g_fsu_svc.session_id;
        request.seq = g_fsu_svc.last_seq + 1u;
        request.offset = 0u;
        request.payload_len = 0u;
        request.status = 0u;
        request.payload = 0;
        if (fsu_encode(&request, request_wire, (uint16_t)sizeof(request_wire), &request_len) == 0)
            (void)fsu_service_handle(&g_fsu_svc, request_wire, request_len, response_wire,
                                     (uint16_t)sizeof(response_wire), &response_len, host_now_ms());
    } else if (g_fsu_write_fp != 0) {
        (void)host_flush_close_write(0, 0);
    }
    close_cached_read();
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    const fsx_tx_host_ops_t *tops = sh ? sh->tx_ops : 0;
    if (fsu_bridge_ready(tops)) {
        fsu_bridge_flush(tops);
        (void)fsu_bridge_drop_pending(tops);
        while (fsu_bridge_credit_return(tops) != 0u) { }
    }
    g_fsu_rx_recent = 0u;
    g_fsu_refill_due = 0u;
    host_bridge_diag_queue_pending(tops, host_now_ms(), 1u);
    host_bridge_diag_reset_idle();
}

int fsu_bridge_ready(const fsx_tx_host_ops_t *tops)
{
    return tops != 0 &&
           tops->struct_size >= (uint32_t)(offsetof(fsx_tx_host_ops_t, e9_send_raw) + sizeof(tops->e9_send_raw)) &&
           tops->bridge_arena != 0 && tops->bridge_active_ptr != 0 &&
           tops->e9_send_raw != 0 && tops->ad_safe != 0 && tops->send_link_pkt != 0;
}

static void fsu_bridge_defer_credit(void)
{
    (void)__atomic_fetch_add(&g_fsu_credit_deferred, 1u, __ATOMIC_RELEASE);
}

static uint32_t fsu_bridge_bind_credit(void)
{
    uint32_t pending = __atomic_load_n(&g_fsu_credit_deferred, __ATOMIC_ACQUIRE);
    while (pending != 0u) {
        if (__atomic_compare_exchange_n(&g_fsu_credit_deferred, &pending, pending - 1u, 0,
                                       __ATOMIC_ACQ_REL, __ATOMIC_RELAXED))
            return 1u;
    }
    return 0u;
}

static void fsu_bridge_emit_credit(const fsx_tx_host_ops_t *tops, uint32_t value)
{
    if (tops && tops->bridge_active_ptr && tops->send_link_pkt &&
        (__atomic_load_n(tops->bridge_active_ptr, __ATOMIC_ACQUIRE) & 1u) != 0u) {
        tops->send_link_pkt(FSX_OP_BRIDGE_CTL, FSX_BRIDGE_CTL_CREDIT, value, 0u);
        (void)__atomic_fetch_add(&g_fsu_credit_pending, 1u, __ATOMIC_RELAXED);
    }
}

static uint32_t fsu_bridge_credit_return_value(const fsx_tx_host_ops_t *tops, uint32_t value)
{
    if (!tops)
        return 0u;
    uint32_t pending = __atomic_load_n(&g_fsu_credit_deferred, __ATOMIC_ACQUIRE);
    while (pending != 0u) {
        if (__atomic_compare_exchange_n(&g_fsu_credit_deferred, &pending, pending - 1u, 0,
                                       __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) {
            fsu_bridge_emit_credit(tops, value);
            return 1u;
        }
    }
    return 0u;
}

uint32_t fsu_bridge_credit_return(const fsx_tx_host_ops_t *tops)
{
    return fsu_bridge_credit_return_value(tops, 1u);
}

static void fsu_bridge_flush_locked(const fsx_tx_host_ops_t *tops)
{
    fsx_bridge_arena_t *br = tops->bridge_arena;
    while (__atomic_load_n(&br->tx_rd, __ATOMIC_RELAXED) !=
           __atomic_load_n(&br->tx_wr, __ATOMIC_ACQUIRE)) {
        if ((__atomic_load_n(tops->bridge_active_ptr, __ATOMIC_ACQUIRE) & 1u) == 0u ||
            tops->ad_safe() == 0u)
            break;
        const uint32_t rd = __atomic_load_n(&br->tx_rd, __ATOMIC_RELAXED);
        const uint32_t slot_idx = rd & 1u;
        const fsx_bridge_slot_t *slot = &br->tx_slots[slot_idx];
        fsu_bridge_tx_meta_t *meta = &g_fsu_tx_meta[slot_idx];
        const uint16_t len = slot->len;
        if (len > FSX_BRIDGE_RAW_MAX) {
            const uint8_t credit_bound = g_fsu_tx_credit_bound[slot_idx];
            host_reply_diag_record(meta, FSU_REPLY_DROP_BAD_LENGTH, host_now_ms());
            g_fsu_tx_credit_bound[slot_idx] = 0u;
            __atomic_store_n(&br->tx_rd, rd + 1u, __ATOMIC_RELEASE);
            host_note_fsu_error(tops, FSU_BAD_FRAME);
            if (credit_bound != 0u)
                fsu_bridge_emit_credit(tops, 1u);
            continue;
        }
        uint8_t epkt[FSX_BRIDGE_LINK_BYTES - 1u];
        epkt[0] = FSX_BRIDGE_E9_CMD;
        epkt[1] = (uint8_t)len;
        epkt[2] = (uint8_t)(len >> 8);
        for (uint16_t i = 0u; i < FSX_BRIDGE_RAW_MAX; ++i)
            epkt[3u + i] = (i < len) ? slot->data[i] : 0u;
        if (tops->e9_send_raw(epkt) != 0) {
            if (meta->busy_count != 0xffffffffu)
                meta->busy_count++;
            if ((uint32_t)(host_now_ms() - meta->queued_ms) < FSU_BRIDGE_TX_TIMEOUT_MS)
                break;
            const uint8_t credit_bound = g_fsu_tx_credit_bound[slot_idx];
            host_reply_diag_record(meta, FSU_REPLY_DROP_TIMEOUT, host_now_ms());
            g_fsu_tx_credit_bound[slot_idx] = 0u;
            __atomic_store_n(&br->tx_rd, rd + 1u, __ATOMIC_RELEASE);
            host_note_fsu_error(tops, FSU_BUSY);
            if (credit_bound != 0u)
                fsu_bridge_emit_credit(tops, 1u);
            continue;
        }
        const uint8_t credit_bound = g_fsu_tx_credit_bound[slot_idx];
        host_reply_diag_record(meta, FSU_REPLY_SUBMITTED, host_now_ms());
        g_fsu_tx_credit_bound[slot_idx] = 0u;
        __atomic_store_n(&br->tx_rd, rd + 1u, __ATOMIC_RELEASE);
        if (credit_bound != 0u)
            fsu_bridge_emit_credit(tops, 1u);
    }
}

void fsu_bridge_flush(const fsx_tx_host_ops_t *tops)
{
    if (!fsu_bridge_ready(tops) || tops->ad_safe() == 0u ||
        (__atomic_load_n(tops->bridge_active_ptr, __ATOMIC_ACQUIRE) & 1u) == 0u)
        return;
    if (__atomic_exchange_n(&g_bridge_tx_busy, 1u, __ATOMIC_ACQUIRE))
        return;
    fsu_bridge_flush_locked(tops);
    __atomic_store_n(&g_bridge_tx_busy, 0u, __ATOMIC_RELEASE);
}

/* A transport owner is gone; drop pending replies and restore their bound credits. */
uint32_t fsu_bridge_drop_pending(const fsx_tx_host_ops_t *tops)
{
    if (!fsu_bridge_ready(tops))
        return 0u;
    if (__atomic_exchange_n(&g_bridge_tx_busy, 1u, __ATOMIC_ACQUIRE))
        return 0u;
    fsx_bridge_arena_t *br = tops->bridge_arena;
    const uint32_t tx_rd = __atomic_load_n(&br->tx_rd, __ATOMIC_RELAXED);
    const uint32_t tx_wr = __atomic_load_n(&br->tx_wr, __ATOMIC_ACQUIRE);
    for (uint32_t rd = tx_rd; rd != tx_wr; ++rd) {
        const uint32_t slot_idx = rd & 1u;
        host_reply_diag_record(&g_fsu_tx_meta[slot_idx], FSU_REPLY_DROP_TRANSPORT_OFF,
                               host_now_ms());
        if (g_fsu_tx_credit_bound[slot_idx] != 0u) {
            g_fsu_tx_credit_bound[slot_idx] = 0u;
            fsu_bridge_emit_credit(tops, 1u);
        }
    }
    if (tx_rd != tx_wr)
        __atomic_store_n(&br->tx_rd, tx_wr, __ATOMIC_RELEASE);
    __atomic_store_n(&g_bridge_tx_busy, 0u, __ATOMIC_RELEASE);
    return 1u;
}

static int32_t fsu_bridge_recv_internal(const fsx_tx_host_ops_t *tops, uint8_t *out,
                                        uint16_t *out_len, uint32_t return_credit_early)
{
    if (!out || !out_len || !fsu_bridge_ready(tops) || tops->ad_safe() == 0u ||
        (__atomic_load_n(tops->bridge_active_ptr, __ATOMIC_ACQUIRE) & 1u) == 0u)
        return -1;
    *out_len = 0u;
    fsx_bridge_arena_t *br = tops->bridge_arena;
    uint32_t rd = __atomic_load_n(&br->rx_rd, __ATOMIC_RELAXED);
    if (rd == __atomic_load_n(&br->rx_wr, __ATOMIC_ACQUIRE))
        return 0;
    const fsx_bridge_slot_t *slot = &br->rx_slots[rd & 1u];
    uint16_t len = slot->len;
    if (len <= FSX_BRIDGE_RAW_MAX) {
        for (uint16_t i = 0u; i < len; ++i)
            out[i] = slot->data[i];
    }
    __atomic_store_n(&br->rx_rd, rd + 1u, __ATOMIC_RELEASE);
    fsu_bridge_defer_credit();
    /* FSU clients keep at most FSU_WINDOW requests outstanding, so restoring the full window here
     * cannot overfill the two RX slots. MAIN saturates it, and a lost credit heals on the next one. */
    if (return_credit_early != 0u)
        (void)fsu_bridge_credit_return_value(tops, FSU_WINDOW);
    if (return_credit_early != 0u) {
        g_fsu_last_rx_ms = host_now_ms();
        g_fsu_rx_recent = 1u;
        g_fsu_refill_due = 1u;
    }
    if (len > FSX_BRIDGE_RAW_MAX) {
        if (return_credit_early == 0u)
            (void)fsu_bridge_credit_return(tops);
        return -1;
    }
    *out_len = len;
    return 1;
}

int32_t fsu_bridge_recv(const fsx_tx_host_ops_t *tops, uint8_t *out, uint16_t *out_len)
{
    return fsu_bridge_recv_internal(tops, out, out_len, 0u);
}

static int32_t fsu_bridge_recv_for_fsu(const fsx_tx_host_ops_t *tops, uint8_t *out,
                                       uint16_t *out_len)
{
    return fsu_bridge_recv_internal(tops, out, out_len, 1u);
}

int32_t fsu_bridge_send(const fsx_tx_host_ops_t *tops, const uint8_t *data, uint16_t len)
{
    if (!data || len > FSX_BRIDGE_RAW_MAX || !fsu_bridge_ready(tops) || tops->ad_safe() == 0u)
        return -1;
    if ((__atomic_load_n(tops->bridge_active_ptr, __ATOMIC_ACQUIRE) & 1u) == 0u)
        return -1;
    if (__atomic_exchange_n(&g_bridge_tx_busy, 1u, __ATOMIC_ACQUIRE))
        return -1;
    fsx_bridge_arena_t *br = tops->bridge_arena;
    uint32_t wr = __atomic_load_n(&br->tx_wr, __ATOMIC_RELAXED);
    uint32_t rd = __atomic_load_n(&br->tx_rd, __ATOMIC_ACQUIRE);
    int32_t rc = -1;
    if ((uint32_t)(wr - rd) < 2u) {
        const uint32_t slot_idx = wr & 1u;
        fsx_bridge_slot_t *slot = &br->tx_slots[slot_idx];
        fsu_bridge_tx_meta_t *meta = &g_fsu_tx_meta[slot_idx];
        slot->len = len;
        for (uint16_t i = 0u; i < len; ++i)
            slot->data[i] = data[i];
        meta->queued_ms = host_now_ms();
        meta->busy_count = 0u;
        meta->kind = (len > 5u) ? data[5] : 0u;
        meta->seq = (len >= 16u) ? ((uint32_t)data[12] | ((uint32_t)data[13] << 8) |
                                    ((uint32_t)data[14] << 16) | ((uint32_t)data[15] << 24)) : 0u;
        g_fsu_tx_credit_bound[slot_idx] = (uint8_t)fsu_bridge_bind_credit();
        __atomic_store_n(&br->tx_wr, wr + 1u, __ATOMIC_RELEASE);
        fsu_bridge_flush_locked(tops);
        rc = 0;
    } else {
        fsu_bridge_tx_meta_t meta;
        meta.queued_ms = host_now_ms();
        meta.busy_count = 0u;
        meta.kind = (len > 5u) ? data[5] : 0u;
        meta.seq = (len >= 16u) ? ((uint32_t)data[12] | ((uint32_t)data[13] << 8) |
                                   ((uint32_t)data[14] << 16) | ((uint32_t)data[15] << 24)) : 0u;
        host_reply_diag_record(&meta, FSU_REPLY_DROP_QUEUE_FULL, meta.queued_ms);
    }
    __atomic_store_n(&g_bridge_tx_busy, 0u, __ATOMIC_RELEASE);
    return rc;
}

static int32_t fsu_host_reject(const fsx_tx_host_ops_t *tops, const uint8_t *request,
                               uint16_t request_len, uint16_t status,
                               uint8_t *response, uint16_t response_cap)
{
    fsu_frame_t incoming;
    fsu_frame_t reply;
    uint16_t decode_error = 0u;
    uint16_t response_len = 0u;

    if (fsu_decode(request, request_len, &incoming, &decode_error) != 0)
        return -1;
    reply.kind = FSU_NAK;
    reply.flags = 0u;
    reply.session_id = incoming.session_id;
    reply.seq = incoming.seq;
    reply.offset = 0u;
    reply.payload_len = 0u;
    reply.status = status;
    reply.payload = 0;
    if (fsu_encode(&reply, response, response_cap, &response_len) != 0 || response_len == 0u)
        return -1;
    return fsu_bridge_send(tops, response, response_len);
}

enum {
    FSU_BRIDGE_PENDING_RX = 1u,
    FSU_BRIDGE_PENDING_TX = 2u,
};

static uint32_t fsu_bridge_pending_mask(const fsx_tx_host_ops_t *tops)
{
    if (!tops || !tops->bridge_arena || !tops->bridge_active_ptr ||
        (__atomic_load_n(tops->bridge_active_ptr, __ATOMIC_ACQUIRE) & 1u) == 0u)
        return 0u;
    fsx_bridge_arena_t *br = tops->bridge_arena;
    uint32_t pending = 0u;
    if (__atomic_load_n(&br->rx_rd, __ATOMIC_RELAXED) !=
        __atomic_load_n(&br->rx_wr, __ATOMIC_ACQUIRE))
        pending |= FSU_BRIDGE_PENDING_RX;
    if (__atomic_load_n(&br->tx_rd, __ATOMIC_RELAXED) !=
        __atomic_load_n(&br->tx_wr, __ATOMIC_ACQUIRE))
        pending |= FSU_BRIDGE_PENDING_TX;
    return pending;
}

static uint32_t fsu_bridge_tx_has_room(const fsx_tx_host_ops_t *tops)
{
    if (!tops || !tops->bridge_arena)
        return 0u;
    const fsx_bridge_arena_t *br = tops->bridge_arena;
    const uint32_t wr = __atomic_load_n(&br->tx_wr, __ATOMIC_RELAXED);
    const uint32_t rd = __atomic_load_n(&br->tx_rd, __ATOMIC_ACQUIRE);
    return (uint32_t)(wr - rd) < 2u;
}

static void fsu_host_poll_reject(const fsx_tx_host_ops_t *tops, uint16_t status)
{
    uint8_t req[FSU_MAX_FRAME];
    uint8_t resp[FSU_MAX_FRAME];
    uint16_t req_len = 0u;
    fsu_bridge_flush(tops);
    if (!fsu_bridge_tx_has_room(tops))
        return;
    const int32_t recv_rc = fsu_bridge_recv_for_fsu(tops, req, &req_len);

    if (recv_rc != 1)
        return;
    if (req_len == 0u ||
        fsu_host_reject(tops, req, req_len, status, resp, (uint16_t)sizeof(resp)) != 0)
        (void)fsu_bridge_credit_return(tops);
    host_note_fsu_error(tops, status);
}

static void fsu_host_poll_service(const fsx_shell_host_t *sh)
{
    uint8_t req[FSU_MAX_FRAME];
    uint8_t resp[FSU_MAX_FRAME];
    uint16_t req_len = 0u;
    uint16_t resp_len = 0u;
    const uint32_t now_ms = host_now_ms();

    fsu_bridge_flush(sh->tx_ops);
    if (!fsu_bridge_tx_has_room(sh->tx_ops)) {
        fsu_service_tick(&g_fsu_svc, now_ms);
        return;
    }
    const int32_t recv_rc = fsu_bridge_recv_for_fsu(sh->tx_ops, req, &req_len);
    if (recv_rc == 0) {
        fsu_service_tick(&g_fsu_svc, now_ms);
        return;
    }
    if (recv_rc < 0) {
        host_note_fsu_error(sh->tx_ops, FSU_BAD_FRAME);
        return;
    }
    if (req_len == 0u) {
        (void)fsu_bridge_credit_return(sh->tx_ops);
        host_note_fsu_error(sh->tx_ops, FSU_BAD_FRAME);
        close_cached_read();
        return;
    }

    const uint8_t was_active = g_fsu_svc.active;
    const int32_t service_rc = fsu_service_handle(&g_fsu_svc, req, req_len, resp,
                                                   (uint16_t)sizeof(resp), &resp_len, now_ms);
    if (service_rc == 0 && resp_len > 0u) {
        if (fsu_bridge_send(sh->tx_ops, resp, resp_len) != 0) {
            (void)fsu_bridge_credit_return(sh->tx_ops);
            host_note_fsu_error(sh->tx_ops, FSU_BUSY);
        } else if (resp[5] == FSU_NAK) {
            const uint16_t status = (uint16_t)resp[22] | ((uint16_t)resp[23] << 8);
            host_note_fsu_error(sh->tx_ops, status);
        } else {
            host_note_fsu_error(sh->tx_ops, FSU_OK);
            if (req[5] == FSU_OPEN && was_active == 0u && g_fsu_svc.active != 0u &&
                g_fsu_open_pending != UINT32_MAX)
                ++g_fsu_open_pending;
            if (resp[5] == FSU_RESULT && g_fsu_hooks.on_app_list_changed != 0)
                g_fsu_hooks.on_app_list_changed();
        }
    } else {
        (void)fsu_bridge_credit_return(sh->tx_ops);
        host_note_fsu_error(sh->tx_ops, FSU_BAD_FRAME);
    }
    close_cached_read();
}

uint32_t fsu_host_transfer_active(void)
{
    return (g_fsu_rx_recent != 0u &&
            (uint32_t)(host_now_ms() - g_fsu_last_rx_ms) < FSU_TRANSFER_IDLE_MS) ? 1u : 0u;
}

/* Once traffic stops nothing is outstanding, so refill MAIN's window. MAIN saturates it at 2, which
 * makes this harmless normally and recovers a credit frame lost on the link. */
static void fsu_host_refill_idle_credit(const fsx_tx_host_ops_t *tops)
{
    if (g_fsu_refill_due == 0u ||
        (uint32_t)(host_now_ms() - g_fsu_last_rx_ms) < FSU_CREDIT_REFILL_MS)
        return;
    g_fsu_refill_due = 0u;
    if (fsu_bridge_ready(tops) &&
        (__atomic_load_n(tops->bridge_active_ptr, __ATOMIC_ACQUIRE) & 1u) != 0u)
        tops->send_link_pkt(FSX_OP_BRIDGE_CTL, FSX_BRIDGE_CTL_CREDIT, FSU_WINDOW, 0u);
}

void fsu_host_poll(uint32_t transport_claimed, uint32_t desktop_idle)
{
    const fsx_shell_host_t *sh = g_fsu_hooks.shost;
    if (!sh || !sh->tx_ops)
        return;
    const uint32_t idle_safe = (transport_claimed == 0u && desktop_idle != 0u) ? 1u : 0u;
    host_bridge_diag_tick(host_now_ms(), idle_safe);
    if (idle_safe == 0u)
        return;

    const uint32_t pending = fsu_bridge_pending_mask(sh->tx_ops);
    if (sh->v3_app_active && *sh->v3_app_active != 0u) {
        if ((pending & FSU_BRIDGE_PENDING_RX) != 0u)
            fsu_host_poll_reject(sh->tx_ops, FSU_BUSY);
        return;
    }
    if (pending == 0u)
        fsu_host_refill_idle_credit(sh->tx_ops);
    if (pending == 0u && g_fsu_svc.active == 0u)
        return;
    if (!fsu_bridge_ready(sh->tx_ops) || sh->tx_ops->ad_safe() == 0u)
        return;
    const uint16_t gate_status = host_gate_status(sh, 0u);
    if (gate_status != FSU_HOST_GATE_OPEN) {
        if (gate_status != FSU_HOST_GATE_CLAIMED &&
            (pending & FSU_BRIDGE_PENDING_RX) != 0u)
            fsu_host_poll_reject(sh->tx_ops, gate_status);
        return;
    }
    fsu_host_poll_service(sh);
    /* Window 2: serve the second queued request now instead of one desktop loop later. */
    if ((fsu_bridge_pending_mask(sh->tx_ops) & FSU_BRIDGE_PENDING_RX) != 0u &&
        host_gate_status(sh, 0u) == FSU_HOST_GATE_OPEN)
        fsu_host_poll_service(sh);
}

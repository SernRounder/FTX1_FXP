#include <stddef.h>
#include <stdint.h>

#include "fsx_v3_api.h"

enum { FIELD_COUNT = 26, PROBE_TICKS = 6000u, SAMPLE_EVERY_TICKS = 10u,
       RX_CHUNK_SAMPLES = 2000u, PMCCNTR_REF_HZ = 5879110u };
enum { C_BG = 0x0841, C_PANEL = 0x1082, C_WHITE = 0xFFFF, C_MUTED = 0xBDF7,
       C_CYAN = 0x5DDF, C_GREEN = 0x07E0, C_ORANGE = 0xFD20, C_RED = 0xF800 };

#define RATEPROBE_DATA_ROOT "I:\\FTX-1\\APP\\DATA"
#define RATEPROBE_DIR       "I:\\FTX-1\\APP\\DATA\\RATEPROBE"
#define RATEPROBE_CSV_PATH  "I:\\FTX-1\\APP\\DATA\\RATEPROBE\\RATEPROBE.CSV"
#define RATEPROBE_LOG_PATH  "I:\\FTX-1\\APP\\DATA\\RATEPROBE\\RATEPROBE.LOG"

static const char *const g_field_names[FIELD_COUNT] = {
    "vfo_a_hz", "vfo_b_hz", "tx_vfo_hz", "gps_lat_e6", "gps_lon_e6",
    "filter_hz", "cw_pitch_hz", "tx_power_deciwatts", "swr_x100", "s_dbm",
    "active_vfo", "mode", "s_meter_raw", "af_vol", "sql_level", "is_tx",
    "alc_percent", "vdd_deci_volts", "gps_valid", "tx_inhibited", "cw_wpm",
    "cw_tx_queued", "split_enabled", "spa_present", "my_call", "my_grid"
};

static const char *const g_zh_title = "RATEPROBE 60 秒测量";
static const char *const g_en_title = "RATEPROBE 60-second measurement";
static const char *const g_zh_note = "只读观测；不发射、不改电台设置";
static const char *const g_en_note = "Read-only; no transmit or radio changes";

static fsx_v3_radio_state_ex_t g_prev_radio;
static fsx_v3_radio_state_ex_t g_radio;
static fsx_v31_radio_state_t g_live;
static fsx_v3_audio_info_t g_audio_info;
static uint32_t g_field_changes[FIELD_COUNT];
static int16_t g_pcm[RX_CHUNK_SAMPLES];
static char g_line[384];
static char g_num[24];
static char g_status[96];
static uint32_t g_csv_write_errors;
static int32_t g_csv_last_err;

static uint32_t string_equal(const char *a, const char *b, uint32_t cap)
{
    for (uint32_t i = 0u; i < cap; ++i) {
        if (a[i] != b[i]) return 0u;
        if (a[i] == '\0') return 1u;
    }
    return 1u;
}

static void copy_radio_state(fsx_v3_radio_state_ex_t *dst,
                             const fsx_v3_radio_state_ex_t *src)
{
    volatile uint8_t *d = (volatile uint8_t *)dst;
    const volatile uint8_t *s = (const volatile uint8_t *)src;
    for (uint32_t i = 0u; i < sizeof(*dst); ++i) d[i] = s[i];
}

static uint64_t u64_div_u64(uint64_t num, uint64_t den, uint64_t *rem_out)
{
    if (den == 0ull) {
        if (rem_out) *rem_out = 0ull;
        return 0ull;
    }
    uint64_t q = 0ull;
    uint64_t r = 0ull;
    for (int bit = 63; bit >= 0; --bit) {
        r = (r << 1) | ((num >> (uint32_t)bit) & 1ull);
        if (r >= den) {
            r -= den;
            q |= (1ull << (uint32_t)bit);
        }
    }
    if (rem_out) *rem_out = r;
    return q;
}

static uint32_t append_u32(char *out, uint32_t value)
{
    char reverse[10];
    uint32_t n = 0u;
    do {
        uint32_t q = value / 10u;
        reverse[n++] = (char)('0' + (value - q * 10u));
        value = q;
    } while (value && n < sizeof(reverse));
    for (uint32_t i = 0u; i < n; ++i) out[i] = reverse[n - i - 1u];
    out[n] = '\0';
    return n;
}

static uint32_t append_u64(char *out, uint64_t value)
{
    char reverse[21];
    uint32_t n = 0u;
    do {
        uint64_t rem = 0ull;
        value = u64_div_u64(value, 10ull, &rem);
        reverse[n++] = (char)('0' + (uint32_t)rem);
    } while (value && n < sizeof(reverse));
    for (uint32_t i = 0u; i < n; ++i) out[i] = reverse[n - i - 1u];
    out[n] = '\0';
    return n;
}

static uint32_t append_s32(char *out, int32_t value)
{
    if (value < 0) {
        out[0] = '-';
        uint32_t mag = (uint32_t)(-(value + 1)) + 1u;
        return 1u + append_u32(out + 1, mag);
    }
    return append_u32(out, (uint32_t)value);
}

static uint32_t append_text(char *out, const char *text)
{
    uint32_t n = 0u;
    while (text[n]) { out[n] = text[n]; ++n; }
    out[n] = '\0';
    return n;
}

static void count_changes(const fsx_v3_radio_state_ex_t *a,
                          const fsx_v3_radio_state_ex_t *b)
{
#define CHANGED(i, expr) do { if (expr) ++g_field_changes[(i)]; } while (0)
    CHANGED(0, a->vfo_a_hz != b->vfo_a_hz);
    CHANGED(1, a->vfo_b_hz != b->vfo_b_hz);
    CHANGED(2, a->tx_vfo_hz != b->tx_vfo_hz);
    CHANGED(3, a->gps_lat_e6 != b->gps_lat_e6);
    CHANGED(4, a->gps_lon_e6 != b->gps_lon_e6);
    CHANGED(5, a->filter_hz != b->filter_hz);
    CHANGED(6, a->cw_pitch_hz != b->cw_pitch_hz);
    CHANGED(7, a->tx_power_deciwatts != b->tx_power_deciwatts);
    CHANGED(8, a->swr_x100 != b->swr_x100);
    CHANGED(9, a->s_dbm != b->s_dbm);
    CHANGED(10, a->active_vfo != b->active_vfo);
    CHANGED(11, a->mode != b->mode);
    CHANGED(12, a->s_meter_raw != b->s_meter_raw);
    CHANGED(13, a->af_vol != b->af_vol);
    CHANGED(14, a->sql_level != b->sql_level);
    CHANGED(15, a->is_tx != b->is_tx);
    CHANGED(16, a->alc_percent != b->alc_percent);
    CHANGED(17, a->vdd_deci_volts != b->vdd_deci_volts);
    CHANGED(18, a->gps_valid != b->gps_valid);
    CHANGED(19, a->tx_inhibited != b->tx_inhibited);
    CHANGED(20, a->cw_wpm != b->cw_wpm);
    CHANGED(21, a->cw_tx_queued != b->cw_tx_queued);
    CHANGED(22, a->split_enabled != b->split_enabled);
    CHANGED(23, a->spa_present != b->spa_present);
    CHANGED(24, !string_equal(a->my_call, b->my_call, sizeof(a->my_call)));
    CHANGED(25, !string_equal(a->my_grid, b->my_grid, sizeof(a->my_grid)));
#undef CHANGED
}

static uint32_t append_csv(fsx_v3_file_t file, const fsx_v3_ctx *k,
                           const char *text)
{
    if (!file || g_csv_write_errors != 0u)
        return 0u;
    uint32_t bytes = 0u;
    uint32_t len = 0u;
    while (text[len]) ++len;
    int32_t rc = k->fs.write(file, text, len, &bytes);
    if (rc != FSX_V3_OK || bytes != len) {
        ++g_csv_write_errors;
        if (g_csv_last_err == FSX_V3_OK)
            g_csv_last_err = (rc != FSX_V3_OK) ? rc : FSX_V3_E_IO;
        return 0u;
    }
    return 1u;
}

static uint32_t append_number(fsx_v3_file_t file, const fsx_v3_ctx *k,
                              uint32_t value)
{
    append_u32(g_num, value);
    return append_csv(file, k, g_num);
}

static uint32_t append_number_u64(fsx_v3_file_t file, const fsx_v3_ctx *k,
                                  uint64_t value)
{
    append_u64(g_num, value);
    return append_csv(file, k, g_num);
}

static void csv_key_value(fsx_v3_file_t file, const fsx_v3_ctx *k,
                          const char *key, uint32_t value)
{
    (void)append_csv(file, k, key);
    (void)append_csv(file, k, ",");
    (void)append_number(file, k, value);
    (void)append_csv(file, k, "\r\n");
}

static void csv_key_u64(fsx_v3_file_t file, const fsx_v3_ctx *k,
                        const char *key, uint64_t value)
{
    (void)append_csv(file, k, key);
    (void)append_csv(file, k, ",");
    (void)append_number_u64(file, k, value);
    (void)append_csv(file, k, "\r\n");
}

static void csv_field_changes(fsx_v3_file_t file, const fsx_v3_ctx *k)
{
    (void)append_csv(file, k, "field_changes,field,count\r\n");
    for (uint32_t i = 0u; i < FIELD_COUNT; ++i) {
        (void)append_csv(file, k, "field_changes,");
        (void)append_csv(file, k, g_field_names[i]);
        (void)append_csv(file, k, ",");
        (void)append_number(file, k, g_field_changes[i]);
        (void)append_csv(file, k, "\r\n");
    }
}

static int32_t ensure_dir_exists(const fsx_v3_ctx *k, const char *path)
{
    int32_t rc = k->fs.mkdir(path);
    if (rc == FSX_V3_OK)
        return FSX_V3_OK;
    if (k->fs.stat) {
        fsx_v3_file_stat_t st;
        st.size = 0u;
        st.is_dir = 0u;
        st.attr = 0u;
        if (k->fs.stat(path, &st) == FSX_V3_OK && st.is_dir != 0u)
            return FSX_V3_OK;
    }
    return rc;
}

static int32_t ensure_rateprobe_dirs(const fsx_v3_ctx *k)
{
    int32_t rc = ensure_dir_exists(k, RATEPROBE_DATA_ROOT);
    if (rc != FSX_V3_OK)
        return rc;
    return ensure_dir_exists(k, RATEPROBE_DIR);
}

static void close_csv_checked(const fsx_v3_ctx *k, fsx_v3_file_t file)
{
    if (!file)
        return;
    int32_t rc = k->fs.close(file);
    if (rc != FSX_V3_OK) {
        ++g_csv_write_errors;
        if (g_csv_last_err == FSX_V3_OK)
            g_csv_last_err = rc;
    }
}

static void draw_screen(const fsx_v3_ctx *k, uint32_t canvas,
                        uint32_t elapsed, uint32_t main_delta,
                        uint32_t samples_read, uint32_t dropped,
                        uint32_t max_slots, uint32_t key_events,
                        uint32_t touch_polls, uint32_t max_poll_gap,
                        uint32_t changes, uint32_t finished,
                        uint32_t file_ok, uint32_t log_ok,
                        int32_t csv_err, int32_t log_err)
{
    const uint32_t zh = (k->language == FSX_V3_LANG_ZH);
    k->gfx.fill_rect(canvas, 0u, 0u, FSX_V3_SCREEN_W, FSX_V3_SCREEN_H, C_BG);
    k->gfx.fill_rrect_aa(canvas, 24, 24, 752, 432, 16, C_PANEL, 255);
    k->gfx.fill_grad_v(canvas, 34u, 34u, 732u, 50u, C_CYAN, C_PANEL);
    k->gfx.draw_utf8(canvas, 52u, 49u, zh ? g_zh_title : g_en_title, C_WHITE);
    k->gfx.draw_utf8(canvas, 52u, 99u, zh ? g_zh_note : g_en_note, C_GREEN);
#define DRAW_METRIC(row, label_zh, label_en, val, color) do { \
    k->gfx.draw_utf8(canvas, 52u, 132u + (row) * 42u, zh ? (label_zh) : (label_en), C_MUTED); \
    append_u32(g_num, (val)); \
    k->gfx.draw_utf8(canvas, 440u, 132u + (row) * 42u, g_num, (color)); \
} while (0)
    DRAW_METRIC(0, "经过 ticks (10 ms/tick)", "Elapsed ticks (10 ms/tick)", elapsed, C_WHITE);
    DRAW_METRIC(1, "MAIN 缓存变化计数 Δ", "MAIN cache-change count Δ", main_delta, C_CYAN);
    DRAW_METRIC(2, "RX 已读取样本", "RX samples read", samples_read, C_GREEN);
    DRAW_METRIC(3, "丢弃样本", "Dropped samples", dropped, dropped ? C_RED : C_GREEN);
    DRAW_METRIC(4, "RX ring 最大可用槽", "RX ring max available slots", max_slots, C_WHITE);
    DRAW_METRIC(5, "按键事件 + 触摸 poll 总数", "Key events + touch polls", key_events + touch_polls, C_WHITE);
    DRAW_METRIC(6, "逐字段变化总数", "Per-field changes total", changes, C_CYAN);
    DRAW_METRIC(7, "最大输入轮询间隔 ticks", "Max input poll gap ticks", max_poll_gap, C_ORANGE);
#undef DRAW_METRIC
    const char *footer = 0;
    uint16_t footer_color = C_MUTED;
    if (!finished) {
        footer = zh ? "按 BACK 可提前结束；提前结束会记录实际时长"
                    : "BACK ends early; actual duration is recorded";
        footer_color = C_MUTED;
    } else if (file_ok && log_ok) {
        footer = zh ? "完成：已保存 DATA\\RATEPROBE\\RATEPROBE.CSV/.LOG"
                    : "Done: saved DATA\\RATEPROBE\\RATEPROBE.CSV/.LOG";
        footer_color = C_GREEN;
    } else {
        char *p = g_status;
        p += append_text(p, zh ? "保存失败：CSV=" : "Save failed: CSV=");
        p += append_s32(p, file_ok ? 0 : csv_err);
        p += append_text(p, " LOG=");
        p += append_s32(p, log_ok ? 0 : log_err);
        footer = g_status;
        footer_color = C_RED;
    }
    k->gfx.draw_utf8(canvas, 52u, 482u - 44u, footer, footer_color);
    (void)k->gfx.present(0u, FSX_V3_SCREEN_H);
}

static uint32_t read_input_clock(const fsx_v3_ctx *k)
{
    return k->time.uptime_ticks();
}

static uint32_t total_field_changes(void)
{
    uint32_t total = 0u;
    for (uint32_t i = 0u; i < FIELD_COUNT; ++i) total += g_field_changes[i];
    return total;
}

static uint32_t append_rateprobe_log(const fsx_v3_ctx *k, uint32_t elapsed,
                                     uint64_t utc_elapsed_us, uint64_t pmc_elapsed_cycles,
                                     uint32_t main_delta, uint32_t samples_read,
                                     uint32_t dropped, uint32_t key_events,
                                     int32_t *out_err)
{
    int32_t dir_rc = ensure_rateprobe_dirs(k);
    if (dir_rc != FSX_V3_OK) {
        if (out_err) *out_err = dir_rc;
        return 0u;
    }
    fsx_v3_file_t file = k->fs.open(RATEPROBE_LOG_PATH, "a");
    if (!file) {
        if (out_err)
            *out_err = k->sys.fs_last_error ? k->sys.fs_last_error() : FSX_V3_E_IO;
        return 0u;
    }
    char *p = g_line;
    p += append_text(p, "RATEPROBE elapsed_ticks=");
    p += append_u32(p, elapsed);
    p += append_text(p, " utc_elapsed_us=");
    p += append_u64(p, utc_elapsed_us);
    p += append_text(p, " pmc_cycles=");
    p += append_u64(p, pmc_elapsed_cycles);
    p += append_text(p, " main_cache_changes=");
    p += append_u32(p, main_delta);
    p += append_text(p, " rx_samples=");
    p += append_u32(p, samples_read);
    p += append_text(p, " rx_dropped=");
    p += append_u32(p, dropped);
    p += append_text(p, " key_events=");
    p += append_u32(p, key_events);
    p += append_text(p, " physical_input_latency=unavailable_without_event_timestamp\r\n");
    uint32_t len = (uint32_t)(p - g_line);
    uint32_t wrote = 0u;
    int32_t wrc = k->fs.write(file, g_line, len, &wrote);
    int32_t crc = k->fs.close(file);
    if (wrc != FSX_V3_OK || wrote != len) {
        if (out_err) *out_err = (wrc != FSX_V3_OK) ? wrc : FSX_V3_E_IO;
        return 0u;
    }
    if (crc != FSX_V3_OK) {
        if (out_err) *out_err = crc;
        return 0u;
    }
    if (out_err) *out_err = FSX_V3_OK;
    return 1u;
}

int app_main(const fsx_v3_ctx *k)
{
    if (!k || k->abi_version != FSX_V3_ABI_VERSION ||
        k->platform_version < FSX_V3_PLATFORM_VERSION ||
        k->struct_size < sizeof(fsx_v3_ctx))
        return FSX_V3_E_UNSUPPORTED;
    const uint64_t required = FSX_V3_CAPS_STAGE1 | FSX_V3_CAP_AUDIO_RING;
    if ((k->capabilities & required) != required || !k->gfx.canvas_acquire ||
        !k->fs.open || !k->fs.write || !k->fs.close || !k->fs.mkdir ||
        !k->radio.get_state_ex || !k->radio.get_live_state ||
        !k->audio.rx_read || !k->audio.stream_info || !k->input.pop_key_event)
        return FSX_V3_E_UNSUPPORTED;
    if (k->input.set_back_mode)
        (void)k->input.set_back_mode(FSX_V3_BACK_MODE_EXIT);

    g_csv_write_errors = 0u;
    g_csv_last_err = FSX_V3_OK;

    uint16_t *canvas_ptr = (uint16_t *)k->gfx.canvas_acquire();
    if (!canvas_ptr) return FSX_V3_E_FULL;
    uint32_t canvas = (uint32_t)(uintptr_t)canvas_ptr;

    int32_t csv_err = FSX_V3_OK;
    int32_t dir_rc = ensure_rateprobe_dirs(k);
    fsx_v3_file_t csv = 0u;
    if (dir_rc == FSX_V3_OK) {
        csv = k->fs.open(RATEPROBE_CSV_PATH, "w");
        if (!csv)
            csv_err = k->sys.fs_last_error ? k->sys.fs_last_error() : FSX_V3_E_IO;
    } else {
        csv_err = dir_rc;
    }
    uint32_t csv_ok = (csv != 0u);

    const uint32_t has_utc_us = (k->utc.now_us != 0 && k->utc.version != 0u) ? 1u : 0u;
    const uint32_t has_utc_ms = (k->utc.now_ms != 0 && k->utc.version != 0u) ? 1u : 0u;
    uint32_t start = k->time.uptime_ticks();
    uint32_t utc_start_us = has_utc_us ? k->utc.now_us() : 0u;
    uint32_t utc_prev_us = utc_start_us;
    uint64_t utc_elapsed_us = 0ull;
    uint32_t utc_start_ms = has_utc_ms ? k->utc.now_ms() : 0u;
    uint32_t pmc_start = k->time.pmccntr_read();
    uint32_t pmc_prev = pmc_start;
    uint64_t pmc_elapsed_cycles = 0ull;

    uint32_t main_start = k->sys.main_msg_count();
    uint32_t main_end = main_start;
    uint32_t start_valid = 0u;
    uint32_t end_valid = 0u;
    uint32_t radio_samples = 0u;
    uint32_t radio_errors = 0u;
    uint32_t live_errors = 0u;
    uint32_t valid_mask_changes = 0u;
    uint32_t has_previous = 0u;
    uint32_t samples_read = 0u;
    uint32_t rx_read_calls = 0u;
    uint32_t max_slots = 0u;
    uint32_t key_events = 0u;
    uint32_t touch_polls = 0u;
    uint32_t last_input_tick = start;
    uint32_t max_poll_gap = 0u;
    uint32_t poll_call_cycles_max = 0u;
    uint32_t last_key = 0u;
    uint32_t last_action = 0u;
    uint32_t touch_x = 0u, touch_y = 0u;
    uint32_t last_sample = start;
    uint32_t measured_rate = 0u;
    uint32_t audio_started = (k->audio.set_sample_rate(16000u) == FSX_V3_OK &&
                              k->audio.rx_ring_enable(1u) == FSX_V3_OK);
    uint32_t finished = 0u;
    uint32_t end = start;

    if (csv_ok) {
        (void)append_csv(csv, k, "metric,value\r\n");
        (void)append_csv(csv, k, "app,rateprobe-v3.1\r\n");
        (void)append_csv(csv, k, "duration_target_ticks,6000\r\n");
        (void)append_csv(csv, k, "radio_field_sample_period_ticks,10\r\n");
        (void)append_csv(csv, k, "input_event_latency,unavailable_no_event_timestamp\r\n");
    }

    while ((uint32_t)(end - start) < PROBE_TICKS && !k->sys.exit_requested()) {
        uint32_t tick = read_input_clock(k);
        uint32_t gap = tick - last_input_tick;
        if (gap > max_poll_gap) max_poll_gap = gap;
        last_input_tick = tick;
        uint32_t call_begin = k->time.pmccntr_read();
        int32_t x = 0, y = 0;
        if (k->input.poll_touch(&x, &y)) {
            touch_x = (uint32_t)x;
            touch_y = (uint32_t)y;
        }
        ++touch_polls;
        uint16_t code = 0u;
        uint8_t subtype = 0u;
        while (k->input.pop_key_event(&code, &subtype)) {
            last_key = code;
            last_action = subtype;
            ++key_events;
        }
        uint32_t call_end = k->time.pmccntr_read();
        uint32_t call_cycles = call_end - call_begin;
        if (call_cycles > poll_call_cycles_max) poll_call_cycles_max = call_cycles;
        if (k->input.back_pending()) break;

        if (audio_started) {
            uint32_t first_sample = 0u, capture_us = 0u;
            uint32_t n = k->audio.rx_read(g_pcm, RX_CHUNK_SAMPLES,
                                          &first_sample, &capture_us);
            (void)first_sample;
            (void)capture_us;
            if (n != 0u) { samples_read += n; ++rx_read_calls; }
            k->audio.stream_info(&g_audio_info);
            measured_rate = g_audio_info.sample_rate_hz;
            if (g_audio_info.rx_ring_avail_slots > max_slots)
                max_slots = g_audio_info.rx_ring_avail_slots;
        }

        end = k->time.uptime_ticks();
        if ((uint32_t)(end - last_sample) >= SAMPLE_EVERY_TICKS) {
            int32_t rc = k->radio.get_state_ex(&g_radio);
            if (rc == FSX_V3_OK) {
                if (has_previous) count_changes(&g_prev_radio, &g_radio);
                copy_radio_state(&g_prev_radio, &g_radio);
                has_previous = 1u;
                ++radio_samples;
            } else {
                ++radio_errors;
            }
            rc = k->radio.get_live_state(&g_live);
            if (rc == FSX_V3_OK) {
                if (radio_samples == 1u) start_valid = g_live.valid_mask;
                if (g_live.valid_mask != end_valid && radio_samples > 1u) ++valid_mask_changes;
                end_valid = g_live.valid_mask;
            } else {
                ++live_errors;
            }
            main_end = k->sys.main_msg_count();
            draw_screen(k, canvas, end - start, main_end - main_start,
                        samples_read, g_audio_info.rx_dropped_samples, max_slots,
                        key_events, touch_polls, max_poll_gap, total_field_changes(),
                        0u, csv_ok && g_csv_write_errors == 0u, 0u, csv_err, FSX_V3_OK);
            last_sample = end;
        }
        k->time.delay_ticks(1);
        end = k->time.uptime_ticks();
        {
            uint32_t pmc_now = k->time.pmccntr_read();
            pmc_elapsed_cycles += (uint32_t)(pmc_now - pmc_prev);
            pmc_prev = pmc_now;
        }
        if (has_utc_us) {
            uint32_t utc_now = k->utc.now_us();
            utc_elapsed_us += (uint32_t)(utc_now - utc_prev_us);
            utc_prev_us = utc_now;
        }
    }

    finished = 1u;
    end = k->time.uptime_ticks();
    {
        uint32_t pmc_now = k->time.pmccntr_read();
        pmc_elapsed_cycles += (uint32_t)(pmc_now - pmc_prev);
        pmc_prev = pmc_now;
    }
    if (has_utc_us) {
        uint32_t utc_now = k->utc.now_us();
        utc_elapsed_us += (uint32_t)(utc_now - utc_prev_us);
        utc_prev_us = utc_now;
    }
    const uint32_t elapsed = end - start;
    const uint32_t utc_end_ms = has_utc_ms ? k->utc.now_ms() : 0u;
    const uint32_t utc_elapsed_ms = has_utc_ms ? (utc_end_ms - utc_start_ms) : 0u;
    const uint64_t pmc_elapsed_us_ref = u64_div_u64(pmc_elapsed_cycles * 1000000ull,
                                                    (uint64_t)PMCCNTR_REF_HZ, 0);
    const uint32_t tick_duration_us_utc = (elapsed > 0u && has_utc_us)
        ? (uint32_t)u64_div_u64(utc_elapsed_us, (uint64_t)elapsed, 0) : 0u;
    const uint32_t rx_rate_hz_utc = (utc_elapsed_us > 0ull)
        ? (uint32_t)u64_div_u64((uint64_t)samples_read * 1000000ull, utc_elapsed_us, 0) : 0u;
    const uint32_t tick_duration_us_pmc = (elapsed > 0u)
        ? (uint32_t)u64_div_u64(pmc_elapsed_us_ref, (uint64_t)elapsed, 0) : 0u;
    const uint32_t rx_rate_hz_pmc = (pmc_elapsed_us_ref > 0ull)
        ? (uint32_t)u64_div_u64((uint64_t)samples_read * 1000000ull, pmc_elapsed_us_ref, 0) : 0u;

    main_end = k->sys.main_msg_count();
    if (audio_started) (void)k->audio.rx_ring_enable(0u);
    k->audio.stream_info(&g_audio_info);

    if (csv_ok) {
        csv_key_value(csv, k, "elapsed_ticks", elapsed);
        csv_key_value(csv, k, "utc_now_us_available", has_utc_us);
        csv_key_value(csv, k, "utc_start_us", utc_start_us);
        csv_key_value(csv, k, "utc_end_us", utc_prev_us);
        csv_key_u64(csv, k, "utc_elapsed_us", utc_elapsed_us);
        csv_key_value(csv, k, "utc_elapsed_ms", utc_elapsed_ms);
        csv_key_value(csv, k, "pmc_start_cycles", pmc_start);
        csv_key_value(csv, k, "pmc_end_cycles", pmc_prev);
        csv_key_u64(csv, k, "pmc_elapsed_cycles", pmc_elapsed_cycles);
        csv_key_value(csv, k, "pmc_ref_hz", PMCCNTR_REF_HZ);
        csv_key_u64(csv, k, "pmc_elapsed_us_ref", pmc_elapsed_us_ref);
        csv_key_value(csv, k, "tick_duration_us_utc", tick_duration_us_utc);
        csv_key_value(csv, k, "rx_sample_rate_hz_utc", rx_rate_hz_utc);
        csv_key_value(csv, k, "tick_duration_us_pmc_ref", tick_duration_us_pmc);
        csv_key_value(csv, k, "rx_sample_rate_hz_pmc_ref", rx_rate_hz_pmc);
        csv_key_value(csv, k, "main_cache_signature_changes", main_end - main_start);
        csv_key_value(csv, k, "radio_state_samples_at_10hz", radio_samples);
        csv_key_value(csv, k, "radio_state_api_errors", radio_errors);
        csv_key_value(csv, k, "radio_live_api_errors", live_errors);
        csv_key_value(csv, k, "radio_valid_mask_start", start_valid);
        csv_key_value(csv, k, "radio_valid_mask_end", end_valid);
        csv_key_value(csv, k, "radio_valid_mask_changes", valid_mask_changes);
        csv_key_value(csv, k, "audio_sample_rate_hz", measured_rate);
        csv_key_value(csv, k, "audio_rx_total_samples", g_audio_info.rx_total_samples);
        csv_key_value(csv, k, "audio_rx_dropped_samples", g_audio_info.rx_dropped_samples);
        csv_key_value(csv, k, "audio_ring_available_slots_max", max_slots);
        csv_key_value(csv, k, "audio_samples_read_by_app", samples_read);
        csv_key_value(csv, k, "audio_rx_read_calls", rx_read_calls);
        csv_key_value(csv, k, "input_key_events_seen", key_events);
        csv_key_value(csv, k, "input_touch_poll_calls", touch_polls);
        csv_key_value(csv, k, "input_poll_gap_max_ticks", max_poll_gap);
        csv_key_value(csv, k, "input_poll_call_max_pmc_cycles", poll_call_cycles_max);
        csv_key_value(csv, k, "input_last_key_code", last_key);
        csv_key_value(csv, k, "input_last_key_action", last_action);
        csv_key_value(csv, k, "input_last_touch_x", touch_x);
        csv_key_value(csv, k, "input_last_touch_y", touch_y);
        csv_field_changes(csv, k);
        close_csv_checked(k, csv);
    }

    int32_t log_err = FSX_V3_OK;
    uint32_t log_ok = append_rateprobe_log(k, elapsed, utc_elapsed_us, pmc_elapsed_cycles,
                                           main_end - main_start, samples_read,
                                           g_audio_info.rx_dropped_samples, key_events,
                                           &log_err);
    if (csv_ok && g_csv_write_errors == 0u) {
        csv = k->fs.open(RATEPROBE_CSV_PATH, "a");
        if (!csv) {
            csv_ok = 0u;
            csv_err = k->sys.fs_last_error ? k->sys.fs_last_error() : FSX_V3_E_IO;
        } else {
            csv_key_value(csv, k, "rateprobe_log_append_ok", log_ok);
            close_csv_checked(k, csv);
        }
    }

    csv_ok = (csv_ok != 0u && g_csv_write_errors == 0u) ? 1u : 0u;
    if (!csv_ok && csv_err == FSX_V3_OK)
        csv_err = (g_csv_last_err != FSX_V3_OK) ? g_csv_last_err : FSX_V3_E_IO;

    draw_screen(k, canvas, elapsed, main_end - main_start,
                samples_read, g_audio_info.rx_dropped_samples, max_slots,
                key_events, touch_polls, max_poll_gap, total_field_changes(),
                finished, csv_ok, log_ok, csv_err, log_err);
    if (k->gfx.screenshot_request) (void)k->gfx.screenshot_request();
    k->time.delay_ticks(100u);
    return FSX_V3_OK;
}

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "txtest_test_api.h"

extern int app_main(const fsx_v3_ctx *k);

#define TXTEST_SIM_MAX_MS 10000u

enum { EV_RATE = 1, EV_POWER, EV_START, EV_WRITE, EV_END, EV_ABORT };
typedef struct { uint32_t at_ms; int32_t x, y; } touch_event_t;

static uint32_t g_now_ms;
static uint32_t g_language;
static uint32_t g_touch_index;
static uint32_t g_start_count;
static uint32_t g_start_ms[4];
static uint32_t g_end_count;
static uint32_t g_end_ms;
static uint32_t g_end_seq;
static uint32_t g_abort_count;
static uint32_t g_power_count;
static uint32_t g_power_ms;
static uint32_t g_rate_count;
static uint32_t g_power_seq;
static uint32_t g_rate_seq;
static uint32_t g_start_seq[4];
static uint32_t g_seq;
static uint32_t g_current_ended;
static uint32_t g_current_aborted;
static uint32_t g_failed;
static uint32_t g_simulation_limit_exceeded;
static uint32_t g_stop_mode;
static uint32_t g_seen_freq;
static uint32_t g_seen_usb;
static uint32_t g_seen_handshake;
static uint32_t g_seen_heartbeat;
static uint32_t g_seen_ring;
static uint32_t g_seen_underruns;
static uint32_t g_seen_fault_code;
static uint32_t g_tone_samples[32];
static uint32_t g_tone_sample_count;
static uint32_t g_written_samples;
static uint32_t g_present_count;
static uint32_t g_abort_at_ms;
static const touch_event_t g_events[] = {
    {20u, 300, 425},       /* FIRE without ARM must be ignored. */
    {100u, 100, 425},      /* ARM, then allow the confirmation to expire. */
    {3120u, 300, 425},     /* Expired FIRE must not start TX. */
    {3200u, 100, 425},     /* Valid first confirmation. */
    {3300u, 300, 425},
    {8600u, 100, 425},     /* Second transmission after the first lease drains. */
    {8700u, 300, 425},
    {9100u, 600, 425},     /* STOP variant; BACK variant stops at the same time. */
};

static void fail_if(int condition, const char *message)
{
    if (condition) {
        fprintf(stderr, "TXTEST simulation: %s at %u ms\n", message, g_now_ms);
        g_failed = 1u;
    }
}

static void *canvas_acquire(void) { static uint16_t fake_fb; return &fake_fb; }
static int32_t present(uint32_t y, uint32_t height)
{
    (void)y; (void)height; ++g_present_count; return 0;
}
static void fill_rect(uint32_t fb, uint32_t x, uint32_t y, uint32_t w,
                      uint32_t h, uint16_t color)
{ (void)fb; (void)x; (void)y; (void)w; (void)h; (void)color; }
static void draw_utf8(uint32_t fb, uint32_t x, uint32_t y,
                      const char *text, uint16_t color)
{
    (void)fb; (void)x; (void)y; (void)color;
    if (strstr(text, "14.074.000") != NULL) g_seen_freq = 1u;
    if (strstr(text, "USB") != NULL) g_seen_usb = 1u;
    if (strstr(text, "MODE_CTRL") != NULL) g_seen_handshake = 1u;
    if (strstr(text, "400 ms") != NULL) g_seen_heartbeat = 1u;
    if (strstr(text, "Ring free") != NULL || strstr(text, "环形缓冲余量") != NULL)
        g_seen_ring = 1u;
    if (strstr(text, "Underruns") != NULL || strstr(text, "欠载次数") != NULL)
        g_seen_underruns = 1u;
    if (x == 230u && y == 280u && strcmp(text, "0") == 0)
        g_seen_fault_code = 1u;
}
static uint32_t poll_touch(int32_t *x, int32_t *y)
{
    if (g_touch_index + 1u == sizeof(g_events) / sizeof(g_events[0]) &&
        g_stop_mode == 0u)
        return 0u;
    if (g_touch_index < sizeof(g_events) / sizeof(g_events[0]) &&
        g_now_ms == g_events[g_touch_index].at_ms) {
        *x = g_events[g_touch_index].x;
        *y = g_events[g_touch_index].y;
        ++g_touch_index;
        return 1u;
    }
    return 0u;
}
static uint32_t back_pending(void)
{
    return g_simulation_limit_exceeded != 0u ||
           (!g_stop_mode && g_start_count >= 2u &&
            g_now_ms >= g_start_ms[1] + 400u);
}
static void delay_ticks(int32_t ticks)
{
    if (g_now_ms < 3200u)
        fail_if(g_start_count != 0u, "a touch before a valid ARM/FIRE pair started TX");
    if (g_now_ms >= 3120u && g_now_ms < 3200u)
        fail_if(g_start_count != 0u, "expired confirmation started TX");
    if (g_stop_mode && g_abort_count != 0u)
        g_now_ms += (uint32_t)(ticks > 0 ? ticks : 1) * 10u;
    else
        g_now_ms += (uint32_t)(ticks > 0 ? ticks : 1) * 10u;
    if (g_now_ms > TXTEST_SIM_MAX_MS && g_simulation_limit_exceeded == 0u) {
        fail_if(1, "simulation exceeded 10 s virtual-time limit");
        g_simulation_limit_exceeded = 1u;
    }
}
static uint32_t now_ms(void) { return g_now_ms; }
static uint32_t lang(void) { return g_language; }
static uint32_t exit_requested(void)
{
    return g_stop_mode && g_abort_count != 0u;
}
static int32_t set_sample_rate(uint32_t hz)
{
    ++g_rate_count; g_rate_seq = ++g_seq;
    if (hz != 16000u) g_failed = 1u;
    return FSX_V3_OK;
}
static void stream_info(fsx_v3_audio_info_t *out)
{
    memset(out, 0, sizeof(*out));
    out->sample_rate_hz = 16000u;
    out->tx_ring_free_samples = 160u;
    out->tx_underruns = 0u;
}
static int32_t get_state_ex(fsx_v3_radio_state_ex_t *out)
{
    memset(out, 0, sizeof(*out));
    out->vfo_a_hz = 14074000u;
    out->tx_vfo_hz = 14074000u;
    out->mode = FSX_V3_MODE_USB;
    out->tx_power_deciwatts = 10u;
    return FSX_V3_OK;
}
static int32_t set_power(uint16_t deciwatts)
{
    ++g_power_count; g_power_seq = ++g_seq; g_power_ms = g_now_ms;
    if (deciwatts != 10u) g_failed = 1u;
    return FSX_V3_OK;
}
static int32_t tx_available(void) { return 1; }
static uint32_t tx_space(void) { return 160u; }
static uint32_t tx_write(const int16_t *pcm, uint32_t samples)
{
    ++g_seq; g_written_samples += samples;
    for (uint32_t i = 0u; i < samples && g_tone_sample_count < 32u; ++i)
        g_tone_samples[g_tone_sample_count++] = (uint16_t)pcm[i];
    return samples;
}
static int32_t tx_start(const fsx_v3_tx_params_t *params, uint32_t *token)
{
    if (g_start_count >= 4u) { g_failed = 1u; return FSX_V3_E_UNSUPPORTED; }
    if (g_power_count != 1u || g_power_seq == 0u || g_rate_seq == 0u ||
        g_power_seq >= ++g_seq || g_rate_seq >= g_seq)
        g_failed = 1u;
    fail_if(params->max_lease_ms > 5000u,
            "tx.start max_lease_ms exceeds 5000 ms");
    if (params->max_lease_ms != 5000u) g_failed = 1u;
    g_start_ms[g_start_count] = g_now_ms;
    g_start_seq[g_start_count] = g_seq;
    ++g_start_count;
    g_current_ended = 0u;
    g_current_aborted = 0u;
    *token = g_start_count;
    return FSX_V3_OK;
}
static int32_t tx_end(void)
{
    ++g_end_count; g_end_ms = g_now_ms; g_current_ended = 1u; g_end_seq = ++g_seq;
    return FSX_V3_OK;
}
static void tx_abort(void)
{
    ++g_abort_count; g_abort_at_ms = g_now_ms; g_current_aborted = 1u; ++g_seq;
}
static int32_t tx_state(void)
{
    if (g_start_count == 0u || g_current_aborted != 0u)
        return FSX_V3_TX_IDLE;
    if (g_current_ended != 0u)
        return g_now_ms - g_end_ms >= 100u ? FSX_V3_TX_IDLE : FSX_V3_TX_DRAINING;
    return FSX_V3_TX_KEYED;
}
static int32_t fault_reason(void) { return FSX_V3_TX_FAULT_NONE; }
static int32_t clear_fault(void) { ++g_seq; return FSX_V3_OK; }

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    g_language = strcmp(argv[1], "zh") == 0 ? FSX_V3_LANG_ZH : FSX_V3_LANG_EN;
    g_stop_mode = strcmp(argv[1], "stop") == 0;
    fsx_v3_ctx k;
    memset(&k, 0, sizeof(k));
    k.abi_version = FSX_V3_ABI_VERSION;
    k.struct_size = sizeof(k);
    k.capabilities = FSX_V3_CAP_RADIO_CONTROL | FSX_V3_CAP_TX | FSX_V3_CAP_AUDIO_RING;
    k.gfx.canvas_acquire = canvas_acquire;
    k.gfx.present = present;
    k.gfx.fill_rect = fill_rect;
    k.gfx.draw_utf8 = draw_utf8;
    k.input.poll_touch = poll_touch;
    k.input.back_pending = back_pending;
    k.time.delay_ticks = delay_ticks;
    k.audio.set_sample_rate = set_sample_rate;
    k.audio.stream_info = stream_info;
    k.radio.get_state_ex = get_state_ex;
    k.radio.set_tx_power_dw = set_power;
    k.sys.lang = lang;
    k.sys.exit_requested = exit_requested;
    k.tx.version = FSX_V3_TX_API_VERSION;
    k.tx.available = tx_available;
    k.tx.start = tx_start;
    k.tx.space = tx_space;
    k.tx.write = tx_write;
    k.tx.end = tx_end;
    k.tx.abort = tx_abort;
    k.tx.state = tx_state;
    k.tx.fault_reason = fault_reason;
    k.tx.clear_fault = clear_fault;
    k.utc.now_ms = now_ms;

    int rc = app_main(&k);
    if (rc != FSX_V3_OK || g_power_count != 1u || g_rate_count != 1u ||
        g_start_count != 2u || g_end_count != 1u || g_abort_count == 0u ||
        g_start_ms[0] != 3300u || g_end_ms - g_start_ms[0] != 5000u ||
        g_start_ms[1] != 8700u || g_written_samples == 0u || g_tone_sample_count < 32u ||
        g_tone_samples[0] != 0u || g_tone_samples[4] != 12000u ||
        g_tone_samples[16] != g_tone_samples[0] ||
        g_tone_samples[17] != g_tone_samples[1] ||
        g_tone_samples[31] != g_tone_samples[15] ||
        g_present_count == 0u || !g_seen_freq || !g_seen_usb ||
        !g_seen_handshake || !g_seen_heartbeat || !g_seen_ring || !g_seen_underruns ||
        !g_seen_fault_code ||
        g_start_seq[0] <= g_power_seq || g_start_seq[0] <= g_rate_seq ||
        g_start_seq[1] <= g_end_seq ||
        g_failed != 0u) {
        fprintf(stderr, "rc=%d power=%u rate=%u starts=%u ends=%u aborts=%u "
                "start0=%u end=%u start1=%u samples=%u tone=%u seen=%u%u%u%u%u%u "
                "seq=%u/%u/%u failed=%u now=%u\n",
                rc, g_power_count, g_rate_count, g_start_count, g_end_count,
                g_abort_count, g_start_ms[0], g_end_ms, g_start_ms[1],
                g_written_samples, g_tone_sample_count, g_seen_freq, g_seen_usb,
                g_seen_handshake, g_seen_heartbeat, g_seen_ring, g_seen_underruns,
                g_power_seq, g_rate_seq, g_start_seq[0], g_failed, g_now_ms);
        return 1;
    }
    if (g_stop_mode) {
        if (g_abort_at_ms != 9100u) return 1;
    } else if (g_now_ms < 9100u) {
        return 1;
    }
    return 0;
}

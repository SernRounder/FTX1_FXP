#include <stdint.h>

#ifdef TXTEST_HOST_SIM
#include "txtest_test_api.h"
#else
#include "../fsx_v3_api.h"
#endif

#define TXTEST_REQUIRED_CAPS (FSX_V3_CAP_RADIO_CONTROL | FSX_V3_CAP_TX | \
                               FSX_V3_CAP_AUDIO_RING)
#define TXTEST_MIN_POWER_DW 10u
#define TXTEST_SAMPLE_RATE 16000u
#define TXTEST_MAX_LEASE_MS 5000u
#define TXTEST_CONFIRM_MS 3000u
#define TXTEST_CHUNK_SAMPLES 160u
#define TXTEST_PI16 16u

enum {
    C_BG = 0x0841, C_PANEL = 0x1082, C_WHITE = 0xFFFF, C_MUTED = 0xBDF7,
    C_GREEN = 0x07E0, C_YELLOW = 0xFFE0, C_RED = 0xF800, C_BLUE = 0x5DDF,
};

enum {
    STR_TITLE, STR_FREQ, STR_MODE, STR_POWER, STR_LINK, STR_HANDSHAKE_OK,
    STR_HANDSHAKE_WAIT, STR_HEARTBEAT, STR_HEARTBEAT_ON, STR_HEARTBEAT_WAIT,
    STR_STATE, STR_FAULT, STR_ELAPSED, STR_RING, STR_UNDERRUNS, STR_ARM,
    STR_FIRE, STR_STOP, STR_CLEAR_FAULT, STR_ARMED, STR_ARM_EXPIRED,
    STR_POWER_FAIL, STR_TX_UNAVAILABLE, STR_READY, STR_AUTO_END, STR_STOPPED,
    STR_FAULT_NONE, STR_FAULT_DMA, STR_FAULT_LINK, STR_FAULT_SWR,
    STR_FAULT_HEARTBEAT, STR_FAULT_UNKNOWN, STR_PREP_FAIL, STR_COUNT
};

static const char *const g_zh[STR_COUNT] = {
    "TXTEST 受控发射", "频率", "模式", "功率", "FXP 链路",
    "MODE_CTRL 已握手", "MODE_CTRL 未就绪", "心跳",
    "平台自动维护（400 ms）", "等待链路握手", "发射状态", "故障码",
    "已发射", "环形缓冲余量", "欠载次数", "准备 ARM", "发射",
    "停止", "清除故障", "请在 3 秒内确认发射", "准备已超时，请重新准备",
    "1 W 功率设置失败，发射已禁用", "TX 或 FXP 链路不可用",
    "就绪：1 W，16 kHz，1 kHz 单音", "5 秒租约到时，正在结束",
    "发射已停止", "无", "DMA 或键控超时", "MAIN 链路丢失",
    "SWR 过高", "心跳超时", "未知故障", "采样率或 1 W 功率初始化失败"
};

static const char *const g_en[STR_COUNT] = {
    "TXTEST controlled transmit", "Frequency", "Mode", "Power", "FXP link",
    "MODE_CTRL ready", "MODE_CTRL waiting", "Heartbeat",
    "Platform managed (400 ms)", "Waiting for link handshake", "TX state", "Fault",
    "On air", "Ring free", "Underruns", "ARM", "TRANSMIT", "STOP",
    "CLEAR FAULT", "Confirm within 3 seconds", "ARM expired; arm again",
    "1 W power setup failed; TX disabled", "TX or FXP link unavailable",
    "Ready: 1 W, 16 kHz, 1 kHz tone", "5 s lease ended; draining",
    "Transmit stopped", "None", "DMA or key timeout", "MAIN link lost",
    "High SWR", "Heartbeat timeout", "Unknown fault", "Sample rate or 1 W setup failed"
};

static const int16_t g_tone[TXTEST_PI16] = {
    0, 4592, 8507, 11109, 12000, 11109, 8507, 4592,
    0, -4592, -8507, -11109, -12000, -11109, -8507, -4592
};

typedef struct {
    const fsx_v3_ctx *k;
    uint32_t fb;
    uint32_t language;
    uint32_t armed;
    uint32_t arm_deadline_ms;
    uint32_t power_ok;
    uint32_t sample_rate_ok;
    uint32_t tx_active;
    uint32_t end_requested;
    uint32_t tone_phase;
    uint32_t tx_started_ms;
    uint32_t last_fault;
    int32_t last_error;
    fsx_v3_radio_state_ex_t radio;
    fsx_v3_audio_info_t audio;
    int16_t pcm[TXTEST_CHUNK_SAMPLES];
    char freq[20];
    char value[24];
} txtest_state_t;

static txtest_state_t g_app;

static const char *txt(uint32_t language, uint32_t id)
{
    return language == FSX_V3_LANG_ZH ? g_zh[id] : g_en[id];
}

static uint32_t elapsed_u32(uint32_t now, uint32_t then)
{
    return now - then;
}

static uint32_t expired(uint32_t now, uint32_t deadline)
{
    return (int32_t)(now - deadline) > 0;
}

static uint32_t divmod_u32(uint32_t dividend, uint32_t divisor, uint32_t *remainder)
{
    uint32_t quotient = 0u;
    uint32_t rem = 0u;
    if (divisor == 0u) {
        if (remainder != 0) *remainder = dividend;
        return 0u;
    }
    for (int32_t bit = 31; bit >= 0; --bit) {
        uint32_t carry = rem >> 31;
        rem = (rem << 1) | ((dividend >> (uint32_t)bit) & 1u);
        if (carry != 0u || rem >= divisor) {
            rem -= divisor;
            quotient |= 1u << (uint32_t)bit;
        }
    }
    if (remainder != 0)
        *remainder = rem;
    return quotient;
}

static void append_u32(char *out, uint32_t value)
{
    char reverse[11];
    uint32_t count = 0u;
    do {
        uint32_t rem = 0u;
        value = divmod_u32(value, 10u, &rem);
        reverse[count++] = (char)('0' + rem);
    } while (value != 0u && count < sizeof(reverse));
    uint32_t i = 0u;
    while (count != 0u)
        out[i++] = reverse[--count];
    out[i] = '\0';
}

static void format_frequency(char *out, uint64_t hz)
{
    uint32_t rem = 0u;
    uint32_t mhz = divmod_u32((uint32_t)hz, 1000000u, &rem);
    uint32_t khz = divmod_u32(rem, 1000u, &rem);
    uint32_t digits_rem = 0u;
    uint32_t khz_hundreds = divmod_u32(khz, 100u, &digits_rem);
    uint32_t khz_tens = divmod_u32(digits_rem, 10u, &digits_rem);
    uint32_t khz_units = digits_rem;
    uint32_t rem_hundreds = divmod_u32(rem, 100u, &digits_rem);
    uint32_t rem_tens = divmod_u32(digits_rem, 10u, &digits_rem);
    uint32_t n = 0u;
    char digits[11];
    append_u32(digits, mhz);
    while (digits[n] != '\0') { out[n] = digits[n]; ++n; }
    out[n++] = '.';
    out[n++] = (char)('0' + khz_hundreds);
    out[n++] = (char)('0' + khz_tens);
    out[n++] = (char)('0' + khz_units);
    out[n++] = '.';
    out[n++] = (char)('0' + rem_hundreds);
    out[n++] = (char)('0' + rem_tens);
    out[n++] = (char)('0' + digits_rem);
    out[n] = '\0';
}

static const char *mode_name(uint8_t mode)
{
    switch (mode) {
    case FSX_V3_MODE_LSB: return "LSB";
    case FSX_V3_MODE_USB: return "USB";
    case FSX_V3_MODE_CW_L: return "CW-L";
    case FSX_V3_MODE_CW_U: return "CW-U";
    case FSX_V3_MODE_AM: return "AM";
    case FSX_V3_MODE_AM_N: return "AM-N";
    case FSX_V3_MODE_FM: return "FM";
    case FSX_V3_MODE_FM_N: return "FM-N";
    case FSX_V3_MODE_DATA_L: return "DATA-L";
    case FSX_V3_MODE_DATA_U: return "DATA-U";
    case FSX_V3_MODE_C4FM: return "C4FM";
    case FSX_V3_MODE_D_FM_N: return "D-FM-N";
    default: return "?";
    }
}

static const char *state_name(uint32_t language, int32_t state)
{
    static const char *const zh[] = {"IDLE", "ARMED", "REQUESTING", "KEYED",
        "HANG", "DRAINING", "COOLDOWN", "FAULT"};
    static const char *const en[] = {"IDLE", "ARMED", "REQUESTING", "KEYED",
        "HANG", "DRAINING", "COOLDOWN", "FAULT"};
    if (state < FSX_V3_TX_IDLE || state > FSX_V3_TX_FAULT)
        return language == FSX_V3_LANG_ZH ? "未知" : "Unknown";
    return language == FSX_V3_LANG_ZH ? zh[state] : en[state];
}

static const char *fault_name(uint32_t language, int32_t fault)
{
    switch (fault) {
    case FSX_V3_TX_FAULT_NONE: return txt(language, STR_FAULT_NONE);
    case FSX_V3_TX_FAULT_DMA_OR_KEY_TMOUT: return txt(language, STR_FAULT_DMA);
    case FSX_V3_TX_FAULT_MAIN_LOST_LOCK: return txt(language, STR_FAULT_LINK);
    case FSX_V3_TX_FAULT_HIGH_SWR: return txt(language, STR_FAULT_SWR);
    case FSX_V3_TX_FAULT_HEARTBEAT_TIMEOUT: return txt(language, STR_FAULT_HEARTBEAT);
    default: return txt(language, STR_FAULT_UNKNOWN);
    }
}

static void draw_line(txtest_state_t *s, uint32_t y, const char *label,
                      const char *value, uint16_t value_color)
{
    s->k->gfx.draw_utf8(s->fb, 38u, y, label, C_MUTED);
    s->k->gfx.draw_utf8(s->fb, 230u, y, value, value_color);
}

static void draw_screen(txtest_state_t *s, uint32_t now_ms, uint32_t link_ready)
{
    const fsx_v3_ctx *k = s->k;
    uint32_t tx_state = (uint32_t)k->tx.state();
    int32_t fault = k->tx.fault_reason();
    uint32_t elapsed = s->tx_active ? elapsed_u32(now_ms, s->tx_started_ms) : 0u;
    uint32_t free_samples = k->tx.space();
    uint32_t underruns = 0u;
    if (k->audio.stream_info != 0) {
        k->audio.stream_info(&s->audio);
        underruns = s->audio.tx_underruns;
        if (s->audio.tx_ring_free_samples != 0u)
            free_samples = s->audio.tx_ring_free_samples;
    }
    if (k->radio.get_state_ex != 0 &&
        k->radio.get_state_ex(&s->radio) == FSX_V3_OK) {
        format_frequency(s->freq, s->radio.tx_vfo_hz != 0u
                         ? s->radio.tx_vfo_hz : s->radio.vfo_a_hz);
    } else {
        s->freq[0] = '?'; s->freq[1] = '\0';
    }

    k->gfx.fill_rect(s->fb, 0u, 0u, FSX_V3_SCREEN_W, FSX_V3_SCREEN_H, C_BG);
    k->gfx.fill_rect(s->fb, 20u, 18u, 760u, 444u, C_PANEL);
    k->gfx.draw_utf8(s->fb, 38u, 34u, txt(s->language, STR_TITLE), C_BLUE);
    draw_line(s, 82u, txt(s->language, STR_FREQ), s->freq, C_WHITE);
    draw_line(s, 112u, txt(s->language, STR_MODE), mode_name(s->radio.mode), C_WHITE);
    append_u32(s->value, divmod_u32(s->radio.tx_power_deciwatts, 10u, 0));
    uint32_t value_len = 0u;
    while (s->value[value_len] != '\0') ++value_len;
    s->value[value_len++] = ' '; s->value[value_len++] = 'W'; s->value[value_len] = '\0';
    draw_line(s, 142u, txt(s->language, STR_POWER), s->value,
              s->power_ok ? C_GREEN : C_RED);

    draw_line(s, 180u, txt(s->language, STR_LINK),
              link_ready ? txt(s->language, STR_HANDSHAKE_OK)
                         : txt(s->language, STR_HANDSHAKE_WAIT),
              link_ready ? C_GREEN : C_YELLOW);
    draw_line(s, 210u, txt(s->language, STR_HEARTBEAT),
              link_ready ? txt(s->language, STR_HEARTBEAT_ON)
                         : txt(s->language, STR_HEARTBEAT_WAIT),
              link_ready ? C_GREEN : C_YELLOW);
    draw_line(s, 250u, txt(s->language, STR_STATE), state_name(s->language, (int32_t)tx_state),
              tx_state == FSX_V3_TX_FAULT ? C_RED : C_WHITE);
    append_u32(s->value, (uint32_t)fault);
    draw_line(s, 280u, txt(s->language, STR_FAULT), s->value,
              fault == FSX_V3_TX_FAULT_NONE ? C_GREEN : C_RED);
    k->gfx.draw_utf8(s->fb, 340u, 280u, fault_name(s->language, fault),
                     fault == FSX_V3_TX_FAULT_NONE ? C_GREEN : C_RED);

    uint32_t elapsed_rem = 0u;
    append_u32(s->value, divmod_u32(elapsed, 1000u, &elapsed_rem));
    uint32_t elapsed_tenths = divmod_u32(elapsed_rem, 100u, 0);
    value_len = 0u; while (s->value[value_len] != '\0') ++value_len;
    s->value[value_len++] = '.';
    s->value[value_len++] = (char)('0' + elapsed_tenths);
    s->value[value_len++] = ' '; s->value[value_len++] = 's'; s->value[value_len] = '\0';
    draw_line(s, 312u, txt(s->language, STR_ELAPSED), s->value, C_WHITE);
    append_u32(s->value, free_samples);
    draw_line(s, 342u, txt(s->language, STR_RING), s->value, C_WHITE);
    append_u32(s->value, underruns);
    draw_line(s, 372u, txt(s->language, STR_UNDERRUNS), s->value,
              underruns == 0u ? C_GREEN : C_YELLOW);

    k->gfx.fill_rect(s->fb, 34u, 410u, 210u, 38u, C_BLUE);
    k->gfx.fill_rect(s->fb, 270u, 410u, 240u, 38u, C_GREEN);
    k->gfx.fill_rect(s->fb, 536u, 410u, 220u, 38u, C_RED);
    k->gfx.draw_utf8(s->fb, 52u, 421u, txt(s->language, STR_ARM), C_WHITE);
    k->gfx.draw_utf8(s->fb, 302u, 421u, txt(s->language, STR_FIRE), C_WHITE);
    k->gfx.draw_utf8(s->fb, 604u, 421u, txt(s->language, STR_STOP), C_WHITE);
    if (s->armed != 0u) {
        const char *hint = expired(now_ms, s->arm_deadline_ms)
                         ? txt(s->language, STR_ARM_EXPIRED)
                         : txt(s->language, STR_ARMED);
        k->gfx.draw_utf8(s->fb, 38u, 388u, hint, C_YELLOW);
    } else if (!s->power_ok || !s->sample_rate_ok) {
        k->gfx.draw_utf8(s->fb, 38u, 388u, txt(s->language, STR_PREP_FAIL), C_RED);
    } else if (!link_ready) {
        k->gfx.draw_utf8(s->fb, 38u, 388u, txt(s->language, STR_TX_UNAVAILABLE), C_YELLOW);
    } else if (s->end_requested != 0u) {
        k->gfx.draw_utf8(s->fb, 38u, 388u, txt(s->language, STR_AUTO_END), C_YELLOW);
    } else {
        k->gfx.draw_utf8(s->fb, 38u, 388u, txt(s->language, STR_READY), C_MUTED);
    }
    if (fault != FSX_V3_TX_FAULT_NONE) {
        k->gfx.fill_rect(s->fb, 560u, 270u, 190u, 34u, C_RED);
        k->gfx.draw_utf8(s->fb, 570u, 280u, txt(s->language, STR_CLEAR_FAULT), C_WHITE);
    }
    (void)k->gfx.present(0u, FSX_V3_SCREEN_H);
}

static void fill_tone(txtest_state_t *s, uint32_t count)
{
    for (uint32_t i = 0u; i < count; ++i) {
        s->pcm[i] = g_tone[s->tone_phase & (TXTEST_PI16 - 1u)];
        s->tone_phase = (s->tone_phase + 1u) & (TXTEST_PI16 - 1u);
    }
}

static void submit_audio(txtest_state_t *s)
{
    uint32_t space = s->k->tx.space();
    uint32_t count = space < TXTEST_CHUNK_SAMPLES ? space : TXTEST_CHUNK_SAMPLES;
    if (count == 0u)
        return;
    fill_tone(s, count);
    uint32_t written = s->k->tx.write(s->pcm, count);
    if (written < count) {
        /* Preserve the exact tone phase: the next write resumes after accepted samples. */
        s->tone_phase = (s->tone_phase - (count - written)) & (TXTEST_PI16 - 1u);
    }
}

static void stop_now(txtest_state_t *s)
{
    s->k->tx.abort();
    s->tx_active = 0u;
    s->end_requested = 1u;
    s->armed = 0u;
}

static void handle_touch(txtest_state_t *s, uint32_t now_ms, int32_t x, int32_t y,
                         uint32_t link_ready)
{
    if (y >= 400 && y < 470) {
        if (x >= 34 && x < 244) {
            s->armed = 1u;
            s->arm_deadline_ms = now_ms + TXTEST_CONFIRM_MS;
            s->last_error = FSX_V3_OK;
            return;
        }
        if (x >= 270 && x < 510) {
            if (s->armed == 0u || expired(now_ms, s->arm_deadline_ms)) {
                s->armed = 0u;
                s->last_error = FSX_V3_E_TIMEOUT;
                return;
            }
            s->armed = 0u;
            if (!s->power_ok || !s->sample_rate_ok || !link_ready || s->tx_active != 0u ||
                s->k->tx.state() != FSX_V3_TX_IDLE)
                return;
            fsx_v3_tx_params_t params;
            params.target_utc_us = 0u;
            params.ptt_lead_ms = 30u;
            params.hang_ms = 80u;
            params.max_lease_ms = TXTEST_MAX_LEASE_MS;
            params.max_swr_x100 = 300u;
            params.reserved = 0u;
            uint32_t token = 0u;
            s->last_error = s->k->tx.start(&params, &token);
            if (s->last_error == FSX_V3_OK) {
                s->tx_active = 1u;
                s->end_requested = 0u;
                s->tx_started_ms = now_ms;
                s->tone_phase = 0u;
            }
            return;
        }
        if (x >= 536 && x < 756) {
            stop_now(s);
            return;
        }
    }
    if (x >= 560 && x < 756 && y >= 270 && y < 308 &&
        s->k->tx.fault_reason() != FSX_V3_TX_FAULT_NONE) {
        s->last_error = s->k->tx.clear_fault();
    }
}

int app_main(const fsx_v3_ctx *k)
{
    if (k == 0 || k->abi_version != FSX_V3_ABI_VERSION ||
        k->struct_size < sizeof(fsx_v3_ctx) ||
        k->gfx.canvas_acquire == 0 || k->gfx.fill_rect == 0 ||
        k->gfx.draw_utf8 == 0 || k->gfx.present == 0 ||
        k->input.poll_touch == 0 || k->input.back_pending == 0 ||
        k->time.delay_ticks == 0 || k->utc.now_ms == 0 ||
        k->sys.lang == 0 || k->sys.exit_requested == 0 ||
        k->radio.get_state_ex == 0 || k->radio.set_tx_power_dw == 0 ||
        k->audio.set_sample_rate == 0 || k->audio.stream_info == 0 ||
        k->tx.available == 0 || k->tx.start == 0 || k->tx.space == 0 ||
        k->tx.write == 0 || k->tx.end == 0 || k->tx.abort == 0 ||
        k->tx.state == 0 || k->tx.fault_reason == 0 || k->tx.clear_fault == 0 ||
        (k->capabilities & TXTEST_REQUIRED_CAPS) != TXTEST_REQUIRED_CAPS ||
        k->tx.version != FSX_V3_TX_API_VERSION)
        return FSX_V3_E_UNSUPPORTED;

    txtest_state_t *s = &g_app;
    s->k = k;
    s->language = k->sys.lang() == FSX_V3_LANG_ZH ? FSX_V3_LANG_ZH : FSX_V3_LANG_EN;
    s->fb = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();
    if (s->fb == 0u)
        return FSX_V3_E_UNSUPPORTED;
    s->armed = 0u;
    s->tx_active = 0u;
    s->end_requested = 0u;
    s->last_fault = 0u;
    s->last_error = FSX_V3_OK;
    s->tone_phase = 0u;

    int32_t rate_rc = k->audio.set_sample_rate(TXTEST_SAMPLE_RATE);
    int32_t power_rc = k->radio.set_tx_power_dw(TXTEST_MIN_POWER_DW);
    s->sample_rate_ok = rate_rc == FSX_V3_OK ? 1u : 0u;
    s->power_ok = power_rc == FSX_V3_OK ? 1u : 0u;
    (void)k->radio.get_state_ex(&s->radio);

    uint32_t touch_latched = 0u;
    uint32_t done = 0u;
    while (done == 0u) {
        uint32_t now_ms = k->utc.now_ms();
        uint32_t link_ready = k->tx.available() != 0 &&
            (k->capabilities & (FSX_V3_CAP_RADIO_CONTROL | FSX_V3_CAP_TX)) ==
            (FSX_V3_CAP_RADIO_CONTROL | FSX_V3_CAP_TX);
        if (s->armed != 0u && expired(now_ms, s->arm_deadline_ms))
            s->armed = 0u;

        int32_t x = 0, y = 0;
        uint32_t touched = k->input.poll_touch(&x, &y);
        if (touched == 0u) {
            touch_latched = 0u;
        } else if (touch_latched == 0u) {
            touch_latched = 1u;
            handle_touch(s, now_ms, x, y, link_ready);
        }

        if (k->input.back_pending() != 0u || k->sys.exit_requested() != 0u) {
            stop_now(s);
            done = 1u;
        }

        if (s->tx_active != 0u) {
            uint32_t elapsed = elapsed_u32(now_ms, s->tx_started_ms);
            if (elapsed >= TXTEST_MAX_LEASE_MS && s->end_requested == 0u) {
                s->last_error = k->tx.end();
                s->end_requested = 1u;
            } else if (s->end_requested == 0u) {
                submit_audio(s);
            }
            int32_t tx_state = k->tx.state();
            if (tx_state == FSX_V3_TX_IDLE || tx_state == FSX_V3_TX_FAULT)
                s->tx_active = 0u;
        }

        draw_screen(s, now_ms, link_ready);
        if (done == 0u)
            k->time.delay_ticks(1);
    }
    /* Covers ordinary return after BACK, platform exit requests, and future exit paths. */
    k->tx.abort();
    return FSX_V3_OK;
}

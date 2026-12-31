/* RADIOPAD: one-file reference for keys, dials, tuning, receive audio and safe exit.
 * It never transmits. Build with --capabilities 0x85F; optional features are detected at run time. */
#include <stddef.h>
#include <stdint.h>

#include "fsx_v3_api.h"

enum { KEY_CLAR = 0x0309, KEY_BACK = 0x030A, KEY_FAST = 0x030B, KEY_SUB_DIAL = 0x0320, KEY_FUNC = 0x0322 };
enum { DIAL_MAIN = 0, DIAL_SUB = 1, DIAL_FUNC = 3 };
#define HAS(k, bits) (((k)->capabilities & (bits)) == (bits))

static int16_t pcm[800];
static const uint32_t steps[] = { 10u, 100u, 1000u, 12500u, 100000u };

static uint32_t put_u32(char *out, uint32_t n, uint32_t value)
{
    char tmp[10];
    uint32_t count = 0u;
    do {
        tmp[count++] = (char)('0' + value % 10u);
        value /= 10u;
    } while (value != 0u);
    while (count != 0u)
        out[n++] = tmp[--count];
    return n;
}

static uint32_t put_text(char *out, uint32_t n, const char *text)
{
    while (*text != '\0')
        out[n++] = *text++;
    return n;
}

int app_main(const fsx_v3_ctx *k)
{
    if (k == NULL || k->abi_version != FSX_V3_ABI_VERSION || k->struct_size < sizeof(*k))
        return FSX_V3_E_INVALID;
    const uint32_t fb = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();
    if (fb == 0u)
        return FSX_V3_E_UNSUPPORTED; /* code + BSS is above 18,432 B */

    const uint32_t zh = k->sys.lang() == FSX_V3_LANG_ZH;
    const uint32_t can_tune = HAS(k, (uint64_t)FSX_V3_CAP_RADIO_CONTROL);
    const uint32_t can_hear = HAS(k, (uint64_t)FSX_V3_CAP_AUDIO_RING);
    uint32_t step = 2u, tuning = 0u, level = 0u, last_key = 0u, running = 1u;
    uint32_t want_hz = 0u, sent_hz = 0u, settle = 0u;

    (void)k->input.set_back_mode(FSX_V3_BACK_MODE_KEY);
    if (can_hear)
        (void)k->audio.rx_ring_enable(1u);

    while (running && !k->sys.exit_requested()) {
        fsx_v31_radio_state_t radio;
        uint16_t code;
        uint8_t type;

        const int32_t rc = k->radio.get_live_state(&radio);
        const uint32_t live = rc == FSX_V3_OK && (radio.valid_mask & FSX_V31_RADIO_VALID_FREQUENCIES);
        const uint8_t vfo = (uint8_t)(radio.state.active_vfo & 1u);
        const uint32_t radio_hz = vfo ? radio.state.sub_freq_hz : radio.state.main_freq_hz;
        const uint32_t on_air = live && radio.state.tx_active;

        while (k->input.pop_key_event(&code, &type)) {
            last_key = code;
            if (type != FSX_V3_KEY_PRESS)
                continue;
            if (code == KEY_BACK)
                running = 0u;
            else if (code == KEY_FAST || code == KEY_FUNC)
                step = (step + 1u) % (sizeof(steps) / sizeof(steps[0]));
            else if (code == KEY_CLAR && can_tune) {
                /* Take the main dial over, or give it back to the radio. */
                tuning = !tuning;
                (void)k->input.encoder_claim(tuning ? 1u << DIAL_MAIN : 0u);
                (void)k->input.poll_encoder(DIAL_MAIN);
                settle = 0u;
            }
        }

        const int32_t turn = k->input.poll_encoder(DIAL_MAIN);
        if (tuning && live && !on_air) {
            if (settle == 0u)
                want_hz = radio_hz;
            if (turn != 0) {
                const int64_t next = (int64_t)want_hz + (int64_t)turn * (int64_t)steps[step];
                want_hz = next < 30000 ? 30000u : next > 470000000 ? 470000000u : (uint32_t)next;
                settle = 25u; /* trust our own value until the radio reports it back */
            }
            if (want_hz != sent_hz && settle != 0u &&
                k->radio.set_freq_hz(vfo, want_hz) == FSX_V3_OK)
                sent_hz = want_hz;
            if (settle != 0u)
                --settle;
        }

        if (can_hear) {
            uint32_t got;
            for (uint32_t i = 0u; i < 4u && (got = k->audio.rx_read(pcm, 800u, NULL, NULL)) != 0u; ++i) {
                uint32_t peak = 0u;
                for (uint32_t s = 0u; s < got; ++s) {
                    const int32_t v = pcm[s] < 0 ? -(int32_t)pcm[s] : pcm[s];
                    if ((uint32_t)v > peak)
                        peak = (uint32_t)v;
                }
                level = peak;
            }
        }

        char line[64];
        uint32_t n = 0u;
        const uint32_t shown = (tuning && settle != 0u) ? want_hz : radio_hz;
        k->gfx.fill_rect(fb, 0u, 0u, 800u, 480u, 0x0843u);
        k->gfx.draw_text_aa(fb, 40, 30, zh ? "电台控制示例" : "Radio control example", 0x7E3Fu, 1u);
        n = put_u32(line, 0u, live ? shown : 0u);
        n = put_text(line, n, " Hz");
        line[n] = '\0';
        k->gfx.draw_text_aa(fb, 40, 90, line, 0xFFFFu, 2u);
        n = put_text(line, 0u, zh ? "步进 " : "Step ");
        n = put_u32(line, n, steps[step]);
        n = put_text(line, n, tuning ? (zh ? " Hz  主旋钮: App" : " Hz  main dial: app")
                                     : (zh ? " Hz  主旋钮: 电台" : " Hz  main dial: radio"));
        line[n] = '\0';
        k->gfx.draw_text_aa(fb, 40, 170, line, 0xFFFFu, 1u);
        k->gfx.draw_text_aa(fb, 40, 210, on_air ? (zh ? "发射中" : "Transmitting") : (zh ? "接收" : "Receiving"),
                            on_air ? 0xF800u : 0x07E0u, 1u);
        n = put_text(line, 0u, zh ? "按键码 " : "Key code ");
        n = put_u32(line, n, last_key);
        line[n] = '\0';
        k->gfx.draw_text_aa(fb, 40, 250, line, 0xC67Bu, 1u);
        k->gfx.fill_rect(fb, 40u, 300u, 720u, 24u, 0x2124u);
        if (level != 0u)
            k->gfx.fill_rect(fb, 40u, 300u, 1u + level * 719u / 32768u, 24u, 0x07E0u);
        k->gfx.draw_text_aa(fb, 40, 400, zh ? "CLAR 接管主旋钮  FAST/FUNC 步进  BACK 退出"
                                            : "CLAR: take main dial   FAST/FUNC: step   BACK: exit", 0xC67Bu, 1u);
        (void)k->gfx.present(0u, 480u);
        k->time.delay_ticks(2);
    }

    if (can_hear)
        (void)k->audio.rx_ring_enable(0u);
    (void)k->input.encoder_claim(0u);
    (void)k->input.set_back_mode(FSX_V3_BACK_MODE_EXIT);
    return FSX_V3_OK;
}

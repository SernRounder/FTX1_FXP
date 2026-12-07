# Data Sources, Field Formats, and Measurement Boundaries

This document describes the readable data paths for third-party applications in FSX v3.1.3, distinguishing source contracts (`[A]`), offline simulation results (`[B]`), and inferred or hardware-measured items (`[I]`). Applications should always check `get_live_state().valid_mask`, status codes, and timestamps. [Evidence: `apps/fsx_v3_api.h:fsx_v31_radio_state_t`; `impl/TEST_TIERS.md`; A/B]

## Radio state and MAIN link

| Item | API / origin | Format, units, validity | Rate, latency, bandwidth |
|---|---|---|---|
| Frequencies, active VFO, TX state, mode, S-meter | `radio.snapshot()` / `radio.get_state_ex()` / `radio.get_live_state()`; DISPLAY MAIN status cache (offsets: active VFO `0x01`, TX `0x7B`, main freq `0x0A–0x0D`, sub freq `0xF4–0xF8`, main/sub mode `0xA3/0xEF`, main/sub S raw `0xCF/0x11B`, sub meter `0xD0`). [Evidence: `impl/fsx.c:api_get_radio_state`; A] | Main freq is 4-byte big-endian Hz; sub freq is 5-byte packed BCD Hz; `mode` selects active VFO mode as `enum fsx_v3_radio_mode`; `get_live_state()` adds `valid_mask` (`enum fsx_v31_radio_valid`) and `last_update_ms`. [Evidence: `impl/fsx.c:api_get_radio_state`; `impl/fsx_v3_module.c:api_radio_get_state_ex/api_radio_get_live_state`; A] | Polling period, UART baud rate, and end-to-end latency are not specified by source: hardware measurement required. [Evidence: `impl/fsx_tx.h:enum fsx_tx_link_proto`; I] |
| Extended radio fields & PO meter | `radio.get_state_ex()` / `radio.get_live_state()`; `0x60`/`0x62` status frames (callsign, TX freq, PO meter) and FXP telemetry at offsets 32/33. [Evidence: `impl/fsx_tx.c:fsx_on_uart_packet`; `impl/fsx_v3_module.c:api_radio_get_state_ex`; A] | `vfo_a_hz/vfo_b_hz/tx_vfo_hz` in Hz; `tx_power_deciwatts` in 0.1 W; `swr_x100` in SWR×100 (6-point calibrated curve); `po_meter_raw` (0..255) + `po_meter_valid` (from stock TX meter or FXP telemetry `101..126`); `s_dbm` derived from `s_meter_raw`. Gate telemetry fields with `valid_mask`. Unverified fields (`filter_hz`, `cw_pitch_hz`, `af_vol`, `sql_level`, `gps_*`, `my_grid`) stay 0 / empty. [Evidence: `apps/fsx_v3_api.h:fsx_v3_radio_state_ex_t/enum fsx_v31_radio_valid`; `impl/fsx_v3_module.c:api_radio_get_state_ex`; A] | Refresh rate and real-read latency: hardware measurement required. [Evidence: `impl/fsx.c:api_get_radio_state`; I] |
| Unified ASCII CAT RPC | `radio.cat_rpc(cmd, resp, resp_cap, timeout_ms)` (`FSX_V3_CAP_CAT_RPC`); 5-byte `FSX_OP_CAT_REQ (0x0C)` chunks to MAIN C4 gateway and 35-byte `0x43` response frames. [Evidence: `impl/fsx_tx.h:FSX_OP_CAT_REQ/FSX_CAT_RESP_CMD`; `impl/fsx_tx.c:cat_rpc`; A] | Max request `FSX_CAT_MAX_REQ` (55 B incl. `;`), max response `FSX_CAT_MAX_RESP` (60 B). Forwarded to stock CAT parser without platform-level filtering (MAIN only blocks `PB`); can alter settings/EEPROM at the caller's responsibility. [Evidence: `impl/fsx_tx.h`; `impl/fsx_v3_module.c:api_radio_cat_rpc`; A] | Timeout controlled by `timeout_ms`; physical UART round-trip time: hardware measurement required. [Evidence: `impl/fsx_tx.c:cat_rpc`; I] |
| MAIN change counter | `sys.main_msg_count()` reads `main_msg_count` (increments when `SNAPSHOT` / `RADIO_INIT_BUF` signature changes). [Evidence: `impl/fsx.c:main_frame_sig`, `api_main_msg_count`; A] | Counts cache signature changes, not raw UART frames. [Evidence: same; A] | Tracks observable state changes, not UART frame/s. [Evidence: same; A] |
| MAIN↔DISPLAY link | 9-byte E8/F8 command frames and `0x20`/`0x60`/`0x62`/`0x43` status/response frames. [Evidence: `impl/fsx_tx.h:FSX_LINK_COMMAND/FSX_LINK_BYTES`; `impl/fsx_tx.c:fsx_on_uart_packet`; A] | FXP offsets 9, 32, 33 are read and zeroed by the `0x604C9D00` hook with checksum restored. [Evidence: `impl/fsx_tx.h:FSX_LINK_STATUS_OFFSET/FSX_LINK_POWER_OFFSET/FSX_LINK_MODE_FLAGS_OFFSET`; A] | Physical baud, utilization, drop rate, RTT: hardware measurement required. [Evidence: `impl/fsx_tx.h:enum fsx_tx_link_proto`; I] |

## RF spectrum stream (Scope)

| Item | API / origin | Format / range | Rate, capacity, latency |
|---|---|---|---|
| RSPI2 scope stream | `scope.rx_enable()`, `scope.rx_read()`, `scope.stream_info()` (`FSX_V3_CAP_SCOPE`); hooks DISPLAY Plane 0 RSPI2 capture at `0x6044500C`. [Evidence: `impl/build_r9.py:SCOPE_CAPTURE_SITE`; `impl/fsx_tx.c:fsx_scope_capture`; A] | `fsx_v3_scope_frame_t` (828 B): monotonic `seq`, `capture_us`, 16 B raw RSPI2 header `hdr[16]`, and 800 spectrum bins `bins[800]` (`255 - frame[25 + i]`, center around bin 399/400). [Evidence: `apps/fsx_v3_api.h:fsx_v3_scope_frame_t`; `impl/fsx_tx.c:fsx_scope_capture`; A] | `FSX_SCOPE_SLOTS = 4` in AD arena; full ring increments `dropped_frames`. Physical RSPI2 frame rate and span interpretation: hardware measurement required. [Evidence: `impl/fsx_tx.h:FSX_SCOPE_SLOTS`; A/I] |

## RX audio

| Item | API / origin | Format / range | Rate, capacity, latency |
|---|---|---|---|
| Capture tap | DISPLAY audio DMA/IRQ4 tap at `0x60445170`. [Evidence: `impl/hooks.S:fsx_audiocap_hook`; `impl/fsx_tx.c:fsx_rx_ring_tap`; A] | 16-bit signed mono PCM at 16 kHz base rate; each slot records first-sample index and `capture_us`. [Evidence: `impl/fsx_api.h:audiocap_arm`; `impl/fsx_tx.c:fsx_rx_ring_tap`; A] | Physical DMA period and latency: hardware measurement required. `stream_info()` reports `rx_total_samples`, `rx_dropped_samples`, `rx_ring_avail_slots`. [Evidence: `impl/fsx_v3_module.c:api_audio_stream_info`; A/I] |
| RX ring read | `audio.rx_ring_enable(1)`, `audio.rx_read()` at 8,000 / 12,000 / 16,000 Hz. [Evidence: `impl/fsx_v3_module.c:api_audio_set_sample_rate/api_audio_rx_read`; A] | `int16_t` mono; 16 kHz direct copy, 8 kHz adjacent-sample filter decimation, 12 kHz linear interpolation. [Evidence: same; A] | 8 slots × up to 2,000 samples (~1 s @16 kHz capacity); payload rate 16 / 24 / 32 kB/s. [Evidence: `impl/fsx_tx.h:FSX_RX_RING_SLOTS/FSX_RX_MAX_SAMPLES`; I] |

## TX audio, CW, and SWR

| Item | API / origin | Format / units | Rate, limits, bounds |
|---|---|---|---|
| Audio TX | `tx.available/start/space/write/end/abort/state`; DMA hooks `0x604452B4` and `0x60463DBC`. [Evidence: `apps/fsx_v3_api.h:fsx_v3_tx_api_t`; `impl/fsx_tx.c:fsx_radio_dma_source/fsx_radio_dma_done`; A] | 16 kHz mono `int16_t` PCM (8/12 kHz resampled to 16 kHz in API wrapper). [Evidence: `impl/fsx_v3_module.c:api_tx_write`; A] | 800 samples/frame × 8 slots (400 ms @16 kHz). `max_lease_ms` is clamped to **30,000 ms** in both API and `fsx_tx` (0 defaults to 30 s). [Evidence: `impl/fsx_tx.h:FSX_TX_SAMPLES/FSX_TX_RING_SLOTS`; `impl/fsx_v3_module.c:api_tx_start`; A] |
| CW / SWR scan | `tx.cw_key/cw_send_text/cw_abort` and `tx.swr_open/start/stop/close/poll`. [Evidence: `apps/fsx_v3_api.h:fsx_v3_tx_api_t`; A] | `cw_send_text` takes ASCII + WPM; SWR spans 50 kHz / 100 kHz / 500 kHz / 1 MHz (101 pts `vswr_x100`). [Evidence: `apps/fsx_v3_api.h:fsx_v3_swr_status_t`; A] | Hardware timing, sweep duration, and RF accuracy: hardware measurement required. [Evidence: I] |

## Keys, encoders, and touch

| API | Representation | Timing / bounds |
|---|---|---|
| `input.poll_touch` / `get_touch_diag` | Current touch state/coords and raw/calibrated diagnostics. [Evidence: `impl/fsx.c:api_poll_touch/api_get_touch_diag`; A] | No hardware event timestamp; physical touch latency: hardware measurement required. [Evidence: I] |
| `input.poll_keys` / `pop_key_event` / `set_back_mode` / `set_key_passthrough` / `beep` | `uint16_t` key codes (release=0, press=1, long press=2). `set_back_mode(1)` routes short-press `KEY_BACK` (`0x030A`) to app ring; long-press BACK and power (`0x031F`) stay platform-owned. [Evidence: `impl/fsx.c:fsx_key_event`; `impl/fsx_v3_module.c:api_input_set_back_mode/api_input_set_key_passthrough/api_input_beep`; A] | No event timestamp; `beep(1..3)` requires active MAIN link. [Evidence: A/I] |
| Encoders | IDs 0–4; `poll_encoder(id)` returns delta, `encoder_claim(mask)` suppresses stock E1 forwarding. Unclaimed `MAIN_DSP` (encoder 4) passes through to stock AF volume. [Evidence: `impl/fsx.c:fsx_enc_hook`; `impl/fsx_v3_module.c:api_encoder_claim`; A] | Hardware polling period and dial latency: hardware measurement required. [Evidence: I] |

## RTC and UTC

| API / origin | Current behavior & format | Needs verification |
|---|---|---|
| `time.rtc_bcd(out[7])` | `api_get_rtc_bcd` writes nothing and returns 0. [Evidence: `impl/fsx.c:api_get_rtc_bcd`; A] | Not exposed as live BCD read. [Evidence: A] |
| `time.timezone_index()` | Reads `0x607C01C4`; 0–52 (24 = UTC+0, 30 min steps). [Evidence: `impl/fsx.c:api_get_tz_index`; `impl/fsx_api.h:timezone_index`; A] | Sync with radio menu/DST settings: hardware measurement required. [Evidence: I] |
| `utc.now_ms/now_us/get_utc_sync/adjust_utc_ms` | `sync_rtc_anchor()` subtracts stock timezone offset (`0x607C01C4`) and throttles I2C RTC polling to ~1 Hz for lock-free `get_utc_sync()`. [Evidence: `impl/fsx_tx.c:sync_rtc_anchor/utc_get_sync`; `impl/fsx_v3_module.c:api_utc_get_sync`; A] | Real-hardware RTC drift, GPS lock source, and trim accuracy: hardware measurement required. [Evidence: I] |

## Unavailable data sources

- **Direct DSP interface**: `ctx->dsp` has `version = 0`; no direct DSP register or IQ access is exposed. [Evidence: `apps/fsx_v3_api.h:fsx_v3_dsp_api_t`; A]
- **Unverified fields in `get_state_ex()`**: `filter_hz`, `cw_pitch_hz`, `af_vol`, `sql_level`, `gps_valid`, `gps_lat_e6`, `gps_lon_e6`, and `my_grid` stay 0 or empty until a verified read source exists; use `valid_mask` (or query via `cat_rpc()` when appropriate). [Evidence: `impl/fsx_v3_module.c:api_radio_get_state_ex/api_radio_get_live_state`; A]

## RATEPROBE 60-second metrics

`apps/rateprobe/` runs for 6,000 ticks (60 s) and logs field-change counts, `valid_mask`, `main_msg_count` delta, RX ring sample/drop counts, and polling intervals. **These reflect app-observed polling deltas rather than raw UART frame rate or physical input latency**; RATEPROBE does not invoke TX, CW, SWR, or `cat_rpc`. [Evidence: `apps/rateprobe/rateprobe.c`; A/I]

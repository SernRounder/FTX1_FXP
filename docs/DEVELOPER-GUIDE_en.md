# Yaesu FTX-1 DISPLAY Third-Party Developer Guide

## Target and version

This guide targets FSX **v3.1.5** (`FSX_V3_PLATFORM_VERSION = 0x00030105`, application ABI `0x0301`). v3.1.5 exposes filesystem extensions, key passthrough and `set_back_mode`, 4-slot RTOS sync primitives (semaphores and event flags), full VFPv3-D32/NEON multi-task switching, `radio.get_live_state` / `radio.cat_rpc`, and the `scope` RF spectrum ring directly inside the in-place `fsx_v3_ctx` tables. [Evidence: `apps/fsx_v3_api.h:FSX_V3_ABI_VERSION/FSX_V3_PLATFORM_VERSION/fsx_v3_ctx`; A]

---

## Tools and layout

Building and packaging apps requires `clang` + `ld.lld` (or Zig `0.14.1`), Python 3, and `Pillow` (for 64×64 PNG icon conversion). The SDK lives in `sdk/`, and built-in/reference apps live in `apps/`:

```text
sdk/
├── include/fsx_v3_api.h    # Public ABI 0x0301 application header
├── impl/fsx_v3_format.h    # FXV3 container, status codes, capability bits
├── ld/app_v3.ld            # Fixed-load B0 (0x607E8B40) linker script
├── tools/build_app.py      # Compile & package helper
├── tools/fsx_v3_pack.py    # FXV3 packer & inspector
├── template/main.c         # Minimal template app
├── examples/               # DEMO3.c, CUBE3D.c
└── README_en.md            # SDK quick start
```

To regenerate the bilingual API reference from `apps/fsx_v3_api.h`:

```sh
python3 tools/gen_api_reference.py --lang zh
python3 tools/gen_api_reference.py --lang en
```

---

## Building your first app

1. **Include and validate header fields**: Include `"fsx_v3_api.h"` and implement `int app_main(const fsx_v3_ctx *k)`. At entry, verify `k->abi_version == FSX_V3_ABI_VERSION`, `k->struct_size >= sizeof(*k)`, `k->platform_version`, and each sub-table's `struct_size` and `version`. [Evidence: `apps/fsx_v3_api.h:fsx_v3_ctx`; A]
2. **Request minimal capabilities**: Package with `sdk/tools/build_app.py --capabilities ... --min-platform 0x00030105` (or `0x00030001` / `0x00030000` if targeting v3.0.1 / v3.0 compatibility floors). RX-capable apps such as CW/FT8 should omit `FSX_V3_CAPS_TX_GROUP` from the static header and probe `k->capabilities` at runtime so they can still launch in RX-only mode when the paired MAIN link is offline. [Evidence: `apps/cw_skimmer/build_cw_v3.py`; `apps/ft8/build_ft8_v3.py`; A]
3. **Canvas and memory bounds**: Acquire the `0x607ED340` offscreen canvas with `gfx.canvas_acquire()` and submit updates via `gfx.present(y, height)`. Full B0 offscreen canvas requires code+BSS to fit within the first 18 KiB; larger apps can draw directly to `gfx.backbuffer()` or lease an inactive framebuffer via `mem.lease()`. [Evidence: `impl/fsx_api.h:FXA_OFFSCREEN_B0_ADDR/FXA_OFFSCREEN_B0_MAX`; `impl/fsx_v3_module.c:api_gfx_canvas`; A]
4. **Files and 2-handle quota**: Paths are anchored to `I:\FTX-1\APP`; the platform checks normalization, drive, root boundary, format, and length, but does not block writes to system paths. Apps must preserve `UI/`, `SWAP.BIN`, `BUILD.ID`, `FSX.LOG`, and `*.SFL` themselves. Up to **2 concurrent open files** are allowed (the runtime lazily suspends `FONT.FXF` on the 2nd open and suspends/recovers it on exit); `mkdir` on an existing directory returns `FSX_V3_OK`; `fs.stat()` reads RAM size for open files and consumes no file handle; `rename` handles same-dir and cross-dir moves; `remove` rejects open files and supports empty-directory removal. [Evidence: `impl/fsx_v3_module.c:api_fs_open/api_fs_stat/api_fs_remove/v3_normalize_path_pair`; `impl/fsx.c:api_sd_rename/api_sd_rmdir`; A]
5. **Reading radio state, scope, and audio**:
   - Use `radio.get_live_state(&live)` and gate fields with `live.valid_mask` (`enum fsx_v31_radio_valid`); fields with no verified read source (`filter_hz`, `cw_pitch_hz`, `af_vol`, `sql_level`, `gps_*`) remain 0.
   - `radio.cat_rpc()` forwards ASCII CAT commands to MAIN without platform-level command filtering and may modify settings/EEPROM; calling apps take responsibility.
   - Use `scope.rx_enable(1)` / `scope.rx_read()` for 800-bin RSPI2 spectrum frames, or `audio.set_sample_rate()` + `audio.rx_ring_enable(1)` + `audio.rx_read()` for 8/12/16 kHz RX PCM.

---

## BACK key, RTOS tasks, and sync

- **Short BACK vs. exit**: In default `FSX_V3_BACK_MODE_EXIT`, short-press BACK starts the 2.0 s (200-tick) exit grace. Apps that need short BACK for popups or TX stop can call `k->input.set_back_mode(FSX_V3_BACK_MODE_KEY)`, handle `0x030A` in `pop_key_event()`, and call `k->sys.request_exit()` when ready. Long-press BACK always stays platform-owned (healthy apps return to the desktop without rebooting; hard-hung apps trigger reboot recovery). [Evidence: `impl/fsx.c:fsx_key_event`; `impl/fsx_v3_module.c:api_input_set_back_mode`; A]
- **Key/dial passthrough and beep**: Use `input.set_key_passthrough(mask)` and `input.encoder_claim(mask)` (`KEY_POWER` and long-press `KEY_BACK` can never be bypassed); `input.beep(1..3)` plays UI tones when the MAIN link is ready. [Evidence: `impl/fsx.c:fsx_key_event/fsx_enc_hook`; `impl/fsx_v3_module.c:api_input_beep`; A]
- **Background tasks and sync**: Provide a writable stack of at least 2,048 B aligned to 8 bytes, keep it alive until task exit, and avoid overlap with other active stacks. `mem.lease()` is optional and B0 static stacks are supported. Create up to 4 worker tasks (`rtos.task_create()`, priorities 4–8) with an executable entry and full VFPv3-D32/NEON context switching. v3.1.5 also provides 4-slot semaphores (`sem_*`) and event flags (`flg_*`, `FSX_V3_CAP_RTOS_SYNC`). Always signal workers to stop before `task_wait()`; platform exit teardown also wakes blocked waiters before joining tasks. [Evidence: `impl/fsx_v3_module.c:api_task_create/release_all_sync_waiters/cleanup_all_sync_objects`; A]

---

## Debugging, HIL tools, and performance

- **Diagnostic and test apps**:
  - `apps/v31test/`: exercises 2-file quota, path normalization, key passthrough/beep, RTOS blocked-exit wakeup, BACK `KEY` mode, and `get_live_state()`.
  - `apps/rateprobe/`: 60-second sampling of `get_state_ex()` deltas, RX ring, and poll cadence (with `utc.now_us` and `PMCCNTR` real-time references) into `I:\FTX-1\APP\DATA\RATEPROBE\RATEPROBE.CSV` and `RATEPROBE.LOG`, surfacing exact error codes on failure.
  - `apps/txtest/`: minimum-power, 3 s two-step ARM, 5 s lease controlled TX probe.
  - For building the JS8 Normal dictionary (`DATA/js8/JSC/*.BIN`), see [`README_en.md`](../README_en.md) and `apps/ft8/build_js8_dictionary.py`.
- **Screenshots and logs**: Declare `FSX_V3_CAP_SCREENSHOT` and call `gfx.screenshot_request()` to save a BMP to SD; runtime errors and denials are recorded in `I:\FTX-1\APP\FSX.LOG`. [Evidence: `impl/fsx_v3_module.c:api_gfx_screenshot`; `impl/fsx.c:append_fsx_log`; A]
- **Performance**: Prefer partial `gfx.present(y, height)` updates, lease inactive framebuffers for large buffers, and avoid opening/closing files inside tight draw loops so `FONT.FXF` is not reopened unnecessarily.

See also [`docs/API-REFERENCE_en.md`](API-REFERENCE_en.md), [`docs/DATA-SOURCES_en.md`](DATA-SOURCES_en.md), [`docs/ARCHITECTURE_en.md`](ARCHITECTURE_en.md), [`docs/TX-API_en.md`](TX-API_en.md), and [`docs/TESTING_en.md`](TESTING_en.md).

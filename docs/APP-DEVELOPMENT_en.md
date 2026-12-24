# FSX v3 App Development Guide

## Target and evidence levels

This guide targets FSX v3.1.6c, platform version `0x00030106`, with app and module ABI `0x0301`. SDK headers and implementation describe source-level limits. Treat rates, latency, and radio behavior as measured device results only when explicitly marked HIL-tested. Evidence: `RELEASE-NOTES_en.md:2-4`; `docs/API-V3_en.md:6-8`; `docs/CONTRACT-V3_en.md:4-7`.

## Quick start

### SDK template and build

The SDK requires Python 3, Clang, and LLD, or Zig `0.14.1`. Start from `sdk/template/main.c` and set `TMPDIR` to a writable directory. Evidence: `sdk/README_en.md:18-29`; `sdk/template/main.c:1-30`.

```sh
mkdir -p out tmp
export TMPDIR="$PWD/tmp"
python3 sdk/tools/build_app.py sdk/template/main.c \
  --out out/MyApp.ftx1app \
  --name-zh "我的应用" --name-en "My App" \
  --summary-zh "FSX v3 示例" --summary-en "FSX v3 example" \
  --capabilities 0x49 --min-platform 0x00030106
```

`build_app.py` requires a source file, output path, Chinese and English names, and Chinese and English summaries. Icon, capabilities, minimum platform version, Clang, LLD, and temporary directory are optional arguments. The CLI defaults to capability mask `0x1FF` and minimum platform version `0x00030000`. New apps should explicitly request only the capabilities they use. The packer refuses to overwrite an existing output. Evidence: `sdk/tools/build_app.py:29-58`.

### Package format, languages, and icon

The output uses the `.ftx1app` extension, `FXV3` magic, format version `2`, ABI `0x0301`, and a `272`-byte header. It loads at B0 address `0x607E8B40`; code and BSS share a maximum of `786,432 B`. The header records the minimum platform version, capability mask, language bitmap, entry point, CRC, and bilingual metadata. Evidence: `docs/API-V3_en.md:9-22,24-49`; `sdk/impl/fsx_v3_format.h:7-19`.

Language bitmap bit 0 denotes Chinese and bit 1 denotes English; the current format requires bitmap `3`. Both Chinese and English names and summaries are required. An icon is optional. A supplied PNG is converted to a `64×64` RGB565+A8 `ICO1` block of `12,304 B`. Evidence: `docs/API-V3_en.md:38-48`; `sdk/tools/fsx_v3_pack.py:66-85,165-173`.

### Install to SD card

Place an app in `I:\FTX-1\APP\`. The runtime module is `I:\FTX-1\APP\UI\FSX.ftx1sys` and must match the accompanying firmware. For a complete platform install or upgrade, copy the entire `FTX-1` directory from one language package to the SD-card root, then update MAIN and DISPLAY with files from that same package. Do not mix languages or versions. Evidence: `docs/API-V3_en.md:57-61`; `docs/MIGRATE-FXP-V2-TO-V3_en.md:170`; `README_en.md:17-20`.

## Lifecycle and scheduling

### Main entry and periodic yielding

The platform runs one app at a time. The entry point is `int app_main(const fsx_v3_ctx *ctx)` and it returns an FSX status code. Check the context ABI and `struct_size`, each used subtable's version and `struct_size`, required capability bits, and every function pointer before calling it. Long-running loops should poll `ctx->sys.exit_requested()`, process bounded batches, and call `ctx->time.delay_ticks()` to yield. The current tick is `10 ms`; the template calls `delay_ticks(2)`, yielding for about `20 ms`, not guaranteeing a throughput rate. Evidence: `sdk/template/main.c:4-10,19-29`; `sdk/include/fsx_v3_api.h:153-162,324-348,466-495`; `impl/fsx_v3_format.h:46-81`; `docs/CONTRACT-V3_en.md:145-149`.

```c
#include <stddef.h>
#include <stdint.h>
#include "fsx_v3_api.h"

#define FIELD_END(type, field) \
    (offsetof(type, field) + sizeof(((type *)0)->field))

int app_main(const fsx_v3_ctx *ctx)
{
    if (ctx == NULL || ctx->abi_version != FSX_V3_ABI_VERSION ||
        ctx->struct_size < sizeof(*ctx) ||
        ctx->gfx.version < 3u ||
        ctx->gfx.struct_size < FIELD_END(fsx_v3_gfx_api_t, draw_text_aa) ||
        ctx->sys.version < 3u ||
        ctx->sys.struct_size < FIELD_END(fsx_v3_sys_api_t, exit_requested) ||
        ctx->time.version < 3u ||
        ctx->time.struct_size < FIELD_END(fsx_v3_time_api_t, delay_ticks) ||
        ctx->gfx.canvas_acquire == NULL || ctx->gfx.fill_rect == NULL ||
        ctx->gfx.draw_text_aa == NULL || ctx->gfx.present == NULL ||
        ctx->sys.lang == NULL || ctx->sys.exit_requested == NULL ||
        ctx->time.delay_ticks == NULL)
        return FSX_V3_E_INVALID;

    const uint64_t required = FSX_V3_CAP_GFX | FSX_V3_CAP_TIME | FSX_V3_CAP_SYS;
    if ((ctx->capabilities & required) != required)
        return FSX_V3_E_UNSUPPORTED;

    uint32_t fb = (uint32_t)(uintptr_t)ctx->gfx.canvas_acquire();
    if (fb == 0u)
        return FSX_V3_E_UNSUPPORTED;

    const char *title = ctx->sys.lang() == FSX_V3_LANG_ZH
        ? "我的 v3 应用" : "My v3 app";
    ctx->gfx.fill_rect(fb, 0u, 0u, FSX_V3_SCREEN_W,
                       FSX_V3_SCREEN_H, 0x0841u);
    ctx->gfx.draw_text_aa(fb, 64, 72, title, 0x07FFu, 2u);
    (void)ctx->gfx.present(0u, FSX_V3_SCREEN_H);

    while (ctx->sys.exit_requested() == 0u)
        ctx->time.delay_ticks(2);

    return FSX_V3_OK;
}
```

This example follows the SDK template's canvas, drawing, present, language, exit-polling, and delay calls. Evidence: `sdk/template/main.c:4-29`; `sdk/include/fsx_v3_api.h:86-114,153-162,324-348`.

### Worker tasks and exit deadline

The platform registers at most `4` worker tasks. Each stack must be at least `2,048 B`, aligned to `8` bytes, remain valid until task exit, and not overlap another active stack. Stop is cooperative: signal workers to stop, wake blocked synchronization objects, then wait for them to return. Evidence: `docs/API-V3_en.md:72,103,121`; `docs/CONTRACT-V3_en.md:83-95`; `impl/fsx_v3_module.c:1282-1360,1493-1753`.

Short-press BACK starts an exit grace of `200` ticks at `10 ms` each, about `2 s`. Stop work, release resources, and return within that grace. If the platform heartbeat does not advance during a long BACK press, recovery follows a reboot path. After the app returns, the platform joins workers one by one, with a `5,000 ms` limit per task. This is a per-task cleanup limit, not an additional shared `5 s` BACK grace. Avoid blocking computation, unbounded file operations, and loops that do not yield. Evidence: `docs/CONTRACT-V3_en.md:145-169`; `docs/API-V3_en.md:105-107`; `impl/fsx.c:829-856,2053-2057,4441-4450`; `impl/fsx_v3_module.c:3329-3369`.

## API capability boundaries and resources

Capacities, periods, and gates below come from headers or implementation. They are not measured throughput or proof that a device path is available. Capability bits describe platform declarations and runtime gates; still check table versions, function pointers, and live capability state before use. Evidence: `impl/fsx_v3_format.h:46-81`; `impl/fsx_v3_module.c:193-234,3108-3132`; `docs/CONTRACT-V3_en.md:4-7`.

| API | Operations and limits | Static capacity/rate and measurement status | Capability and ROM/callback dependency; evidence |
|---|---|---|---|
| `gfx` | Draw shapes and text, request screenshots, acquire the offscreen canvas or backbuffer, and present selected rows. Do not dereference a missing canvas; drawing pointers have no general app-memory whitelist. | Screen is `800×480`; canvas is available only when app code+BSS is at most `18,432 B`. No draw-rate or present-latency guarantee. | Bits 0 `GFX` and 7 `SCREENSHOT`. Screenshot uses a host callback. `sdk/include/fsx_v3_api.h:86-114`; `impl/fsx_v3_module.c:1888-1913,3029-3044`; `docs/CONTRACT-V3_en.md:21-26`. |
| `fs` | Read, write, seek, traverse directories, create/remove, rename, and `stat`. There is no volume-free-space query. The API does not protect system paths such as `UI/` and `SWAP.BIN`; atomic replacement semantics for `rename` are not defined. | At most `2` files and `4` directories open concurrently. Synchronous I/O latency and throughput have no upper-bound guarantee. Paths normalize under `I:\FTX-1\APP`. | Bit 1 `FS`; SD mount and FAT service must be available. Low-level FAT operations use signature checks. `sdk/include/fsx_v3_api.h:116-134`; `impl/fsx_v3_module.c:386-501,513-577,682-707`; `impl/fsx.c:2295-2342`; `docs/CONTRACT-V3_en.md:76-81,189-195`. |
| `input` | Read touch, key and event state, encoder, BACK mode, passthrough, touch diagnostics, and beep. The power key and long-press BACK remain platform-owned; beep requires the MAIN link. | Key-event ring holds `16` entries; no input sample rate or polling-latency guarantee. | Bits 2 `INPUT` and 8 `ENCODER_EXCLUSIVE`. Key behavior is handled through platform hooks. `impl/fsx_v3_module.c:1980-2013,3063-3074`; `impl/fsx.c:192,262-272,623-644`; `docs/CONTRACT-V3_en.md:197-202`. |
| `time` | Read PMCCNTR, uptime ticks, yield, timezone index, and an RTC BCD interface. `rtc_bcd()` currently returns `0` without writing its output, so it is not a valid clock reading. | Uptime tick is `10 ms`; timer precision and delay bounds are not guaranteed. | Bit 3 `TIME`; bound to platform legacy service functions. `impl/fsx_v3_module.c:3076-3082`; `impl/fsx.c:2065-2083`; `docs/CONTRACT-V3_en.md:170-175,203-209`. |
| `utc` | Read monotonic milliseconds/microseconds, query UTC synchronization, and correct time. No device-side accuracy or synchronization-quality guarantee. | The approximately `1 Hz` OEM RTC polling throttle is a static implementation description, not a measurement in this task. | Uses bit 3 `TIME`; requires TX host-ops service. Without it, `utc.version=0`. `impl/fsx_v3_module.c:2935-2962,3177-3182`; `impl/fsx_tx.c:23-30,194-213,221-260,302-342`. |
| `mem` | Enumerate regions, lease/release memory, allocate from a pool, and query availability. Do not lease code or the active backbuffer; pool allocations and leases are not fully checked for cross-overlap. | App code+BSS maximum is `786,432 B`; runtime module slot is `96 KiB`. Five pools total `2,318,644 B`, with availability affected by SWAP, animation, and display state. The FB2 lease pool is `626,560 B`; at most `16` leases. | Bit 4 `MEM`; query dynamic regions with `regions()` rather than assuming fixed availability. `impl/fsx_v3_module.c:1092-1241,1888-1902,2015-2018`; `impl/fsx.c:1629-1687,2470-2533`; `docs/CONTRACT-V3_en.md:15-56,97-108,211-216`. |
| `rtos` | Create, stop, and wait for workers; use semaphores and event flags. The caller owns entry-point validity, stack lifetime, and stack separation. | Up to `4` tasks; each stack at least `2,048 B`, aligned to `8` bytes; `4` semaphore and `4` event-flag slots; platform exit waits up to `5,000 ms` per task. | Bits 5 `RTOS_TASKS` and 19 `RTOS_SYNC`. Depends on NORTi ROM entries and function-prologue checks; failed checks disable the capability. Assembly hooks save/restore `d0–d31` and `fpscr`. `impl/fsx_v3_module.c:18-31,266-298,1282-1360,1493-1753,3250-3312`; `impl/hooks.S:601-686`. |
| `dsp` | No callable DSP operation is available; only a reserved table exists. Do not call reserved slots or infer a DSP service. | No service or rate; runtime `dsp.version=0`. | Bit 9 `DSP` is defined but is not in the supported capability set. `impl/fsx_v3_format.h:46-81`; `impl/fsx_v3_module.c:3108-3110`; `sdk/include/fsx_v3_api.h:198-202`; `docs/CONTRACT-V3_en.md:224-230`. |
| `audio` | RX audio capture and continuous PCM-ring reads; this is not a transmit API. Stop capture before releasing its buffer. | Supports `8,000`, `12,000`, and `16,000 Hz`; the RX ring has `8` slots of up to `2,000` samples each, with `16,000 Hz` internal data downsampled. The tap is on the RX AF path; whether it is specifically DSP-processed AF is an inference because the tap code does not label the DSP node. Actual sample rate, response, drops, and latency are unmeasured. | Bit 10 `AUDIO` is legacy capture; bit 16 `AUDIO_RING` is the continuous ring. The tap calls OEM `0x604450B4`; the app must supply valid buffer addresses. `impl/fsx_v3_module.c:2126-2263,3108-3120`; `impl/fsx_tx.h:101-142`; `impl/hooks.S:478-504`. (I; tap signal position needs HIL measurement) |
| `scope` | Enable/disable RSPI2 spectrum capture, read frames, and inspect stream status. Read only queued frames; frame rate is not guaranteed, and hardware timing/display load need HIL. | Each frame has `800` bins and is `828 B`; ring has `4` slots and counts dropped frames when full. Frame rate is unmeasured. | Bit 17 `SCOPE`; host-ops callback `0x60461394` must pass signature validation. `impl/fsx_v3_module.c:2494-2537,3184-3189`; `impl/fsx_tx.c:558-559,915-938,1323-1349`; `impl/hooks.S:577-598`. |
| `radio` | Read state; when enabled, set frequency, mode, filter, power, and split. Gate `get_live_state()` fields by `valid_mask`. Core sourced groups are cache, active VFO, frequencies, modes, S meters, and TX state. Host telemetry can additionally mark TX power, ALC, SWR, CW WPM, VDD, callsign metadata, TX frequency, and SPA as valid. | CAT RPC accepts at most `55` ASCII characters; no response-latency guarantee. Fields including `filter_hz`, `cw_pitch_hz`, `af_vol`, `sql_level`, and `gps_*` have no verified source and currently remain `0`; do not treat them as measured state. | Bits 11 `RADIO_READ`, 12 `RADIO_CONTROL`, and 18 `CAT_RPC`. Control/RPC are gated on MAIN E8/F8 link state. CAT RPC blocks only `PB`; other valid CAT commands can modify settings or EEPROM. `sdk/include/fsx_v3_api.h:285-322`; `impl/fsx_v3_module.c:2287-2492,2365-2388,2539-2653,3122-3132`; `impl/fsx_tx.c:558-589,954-1034`; `docs/CONTRACT-V3_en.md:238-244,323-325`. |
| `tx` | Controlled audio transmit leases, PCM writes, CW, SWR scan, and fault state. This is not an arbitrary DMA transmit API; capability, MAIN link, lease, and state-machine conditions apply. | TX ring has `8` frames of `800` samples each; single lease defaults to and is capped at `30,000 ms`; heartbeat is `400 ms`; loss of state readback for `1,500 ms` triggers a fault. SWR limits are static protection parameters, not field measurements. | Bits 13 `TX`, 14 `CW`, and 15 `SWR_SCAN`; gated on MAIN E8/F8 link state. Uses ROM state readback, DMA, and signature-checked hooks. On-radio behavior remains unverified. `impl/fsx_v3_module.c:2655-2787,2799-2932,3156-3175`; `impl/fsx_tx.h:101-119`; `impl/fsx_tx.c:632-696,788-910,1291-1295`; `impl/hooks.S:507-519,543-554`; `docs/CONTRACT-V3_en.md:305-311`. |
| `sys` | Read language/platform version, exit state, VFP, message count, canaries, memory diagnostics, and filesystem errors. Diagnostic flags do not provide address-space isolation. | Real-time query latency is undefined; canary checks cover only selected stack and pool areas. | Bit 6 `SYS`. `impl/fsx_v3_module.c:3134-3154`; `impl/fsx.c:1605-1627,2436-2468`; `docs/CONTRACT-V3_en.md:58-63,245-251`. |

### Memory, files, and measurement limits

The app image is loaded into B0, with at most `786,432 B` for code+BSS. Do not treat the radio's NORTi main heap as a private app heap budget. The contract lists five leasable regions totaling `2,318,644 B`; availability changes with SWAP, animation, and display state. The FB2 pool provides `626,560 B`; its tail is reserved for audio DMA, with a screenshot-recovery area near the start. At most `16` leases are allowed. The implementation does not fully detect overlap between pool allocations and leases, so callers must avoid double allocation. Evidence: `docs/CONTRACT-V3_en.md:15-56,97-108`; `impl/fsx_v3_module.c:1092-1241`; `impl/fsx.c:1629-1687,2470-2533`.

The filesystem supports at most `2` open files and `4` open directories; app paths resolve under `I:\FTX-1\APP`. There is no SD-volume free-space query. `rename` supports same-directory and cross-directory moves, but the source does not promise atomic replacement; do not treat it as a transaction or overwrite protection. Do not write `UI/`, `SWAP.BIN`, `BUILD.ID`, `FSX.LOG`, or firmware SFL files. Evidence: `sdk/include/fsx_v3_api.h:116-134`; `impl/fsx_v3_module.c:386-501,513-577,682-707`; `impl/fsx.c:2295-2342`.

Source buffer sizes, timing thresholds, and capability bits do not establish measured rates. Audio DMA rate/response, scope frame rate, sustained SD writes, CAT response time, and TX behavior remain unmeasured on-device. Evidence: `docs/CONTRACT-V3_en.md:308-311,376-377`.

## Display, fonts, and bilingual UI

`canvas_acquire()` returns the B0 offscreen canvas. `present(y, height)` copies those canvas rows to the display backbuffer and presents them. Drawing or blitting directly to the backbuffer followed by `present()` flips buffers without copying from B0. Obtain the backbuffer through the API; do not assume a fixed address or write to the currently visible front buffer. Evidence: `docs/API-V3_en.md:67`; `sdk/include/fsx_v3_api.h:86-114`; `docs/CONTRACT-V3_en.md:21-33`.

To reduce flicker, redraw only when state changes, prefer partial `present(y, height)`, limit refresh frequency, and complete a frame in an invisible canvas or backbuffer before presenting it. Do not clear the currently visible buffer first. For bilingual UI, provide Chinese and English names, summaries, and text; use `sys.lang()` to select the language and verify that the target fonts contain the glyphs. The platform language selects metadata and `ctx.language`; it does not translate app-provided text. The font lookup checks the supplementary font before `FONT.FXF`; when both valid fonts lack a glyph, it draws a codepoint box. If font I/O is unavailable, non-ASCII text advances without confirming glyph output. Supplementary fonts are limited to `12,288 B` and CRC-checked. The CONTRACT describes placeholder fallback more broadly than the implementation: the code draws a box when valid font sources lack a glyph, but skips non-ASCII output when no valid font source exists. Reconcile the missing-font fallback contract before promising it. Evidence: `docs/API-V3_en.md:38-48,67`; `docs/CONTRACT-V3_en.md:268-272`; `sdk/template/main.c:12-25`; `impl/fsx_shell.c:800-814,858-866,1659-1669`; `impl/fsx_v3_font.c:129,726-773,929-950,974-1017,1020-1085`.

**Case study (DMRPROBE, on-device flicker, 2026-12):** the app read the `gfx.backbuffer()` address once at startup and kept using it. Each `present` swaps the front and back buffers, so later drawing landed on the buffer being displayed; a full-screen redraw every 250 ms made the screen flicker heavily. Correct pattern: call `gfx.backbuffer()` again for every frame to get the non-displayed buffer, finish the whole frame, then `present`; for incremental updates, after present use `blit_rect` to copy the presented content into the new back buffer. Redraw only on state changes, keep timed refresh at or below 1 Hz, keep at least 200 ms between presents, and present only the progress-bar rows for progress updates. In a Unicorn load test, record each draw target address and present time, assert that no draw targets the current front buffer, and cap the present interval and full-screen redraw count. Evidence grade: A (maintainer offline reproduction and mutation test); on-device retest of the fix is pending.

## Prohibited practices

- Do not call an API slot marked `reserved`, or directly access hardware registers or OEM memory.
- Do not write DSP, NVM, or EEPROM. Do not change settings through CAT without notifying the user.
- Do not occupy the CPU for long periods. Bound long computation and I/O, and yield periodically.
- Do not put callsign or user-ID samples in the public repository.

These are app-level boundaries for using platform resources. Related public API structures and reserved slots are in `sdk/include/fsx_v3_api.h:86-114,116-134,198-202`.

## Testing and HIL

### Offline tests

- **Policy scan:** Check forbidden symbols, capability declarations, reserved-slot references, and prohibited hardware or write access. Run the scan as a separate host check.
- **Host simulation:** Use a host API shim for gfx/fs/input/audio services. Cover normal paths, resource boundaries, injected failures, and exit cleanup.
- **Unicorn loading:** Load the FXV3 package into the DISPLAY platform model and check magic, ABI, language bitmap, entry, exit, error paths, and rendering. Evidence: `docs/API-V3_en.md:9-22,38-48`.

These are recommended app-level test patterns; each app should publish corresponding tests with its source. See [`TESTING_en.md`](TESTING_en.md) for the platform-wide pipeline and mutation gate. Evidence: `docs/API-V3_en.md:9-22,38-48`; `docs/TESTING_en.md:20-37,60-75`.

### HIL checklist

- Confirm package ABI, version, language, and capability declarations against the target platform; launch both Chinese and English UI.
- Check touch, keys, encoder, and exit. Confirm that short-BACK cleanup returns from the app in about `2 s`.
- Check drawing, partial presentation, double buffering, glyph coverage, and the OEM screen after exit. Record flicker and ghosting with screenshots or layer-by-layer comparison.
- Check file quotas, paths, close handling, and failure handling. Do not infer volume free space from the API.
- For audio, scope, and radio capabilities, verify the actual path, timestamps, drops, and field-validity bits. Offline simulation does not replace device measurements.
- Review TX features separately and leave them disabled by default. Test lease, state readback, and fault shutdown only under a deliberate device-check procedure.

See `docs/TESTING_en.md:60-75` and `docs/CONTRACT-V3_en.md:4-7,308-311,376-377` for test tiers and offline/device evidence boundaries. This guide does not claim that every API has passed HIL.

## Compatibility

App and module ABI is `0x0301`. The loader requires an exact ABI match and rejects a `min_platform_version` higher than the current platform version. Apps should check context and each API subtable's `struct_size`, `version`, optional function pointers, and `ctx->capabilities`; optional link capabilities should be probed at runtime with a safe fallback. A platform upgrade does not require rebuilding an app while its ABI and structures remain compatible, but apps must not call unknown tail fields or `reserved` slots. Evidence: `RELEASE-NOTES_en.md:2-4`; `docs/API-V3_en.md:6-8,32,81-100`; `impl/fsx_v3_module.c:193-234`; `sdk/include/fsx_v3_api.h:466-495`.

Set `min_platform_version` to the lowest platform release the app actually requires. The current loader rejects declarations above the running platform version; the ABI must still match exactly. Apps that require FSX v3.1.6 platform capabilities should declare `0x00030106`. Use a lower value only after testing the API combination on that platform. Evidence: `impl/fsx_v3_module.c:217-218`; `sdk/include/fsx_v3_api.h:6-9`.

## Further reading

- [`DEVELOPER-GUIDE_en.md`](DEVELOPER-GUIDE_en.md): repository entry points and documentation map.
- [`API-V3_en.md`](API-V3_en.md) and [`API-REFERENCE_en.md`](API-REFERENCE_en.md): API tables and function details.
- [`CONTRACT-V3_en.md`](CONTRACT-V3_en.md): structures, capacities, and unmeasured behavior.
- [`TESTING_en.md`](TESTING_en.md): platform pipeline and mutation testing.
- [`CONTRIBUTING_en.md`](../CONTRIBUTING_en.md): interface, app, and release contribution process.

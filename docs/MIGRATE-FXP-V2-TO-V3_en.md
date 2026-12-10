# Migration Guide: FXP V2 to FSX v3

The platform no longer supports compatibility execution for FXP V2 (`FXP2` container, ABI `0x0200`). When desktop scanning or app launch encounters an `FXP2` file, it displays “FXP V2 is no longer supported; upgrade to v3”. This guide compares the FXP V2 SDK (`fxp_sdk.h`, `fxp_types.h`, `fxp_manifest.h`, `fxp_input.h`) with the FSX v3 interface (`apps/fsx_v3_api.h`, `impl/fsx_v3_format.h`), and describes API mappings, architectural differences, and a minimal packaging example.

See [`FXP-V2-TO-V3-PLUGIN-MIGRATION.md`](FXP-V2-TO-V3-PLUGIN-MIGRATION.md) for the per-plugin checklist for BD8DIN (SernRounder) or his agent, and [`BD8DIN-TODO.md`](BD8DIN-TODO.md) for the work list. Transmit calls, states, and lease semantics are described in [`TX-API_en.md`](TX-API_en.md).

## 1. Container and entry-point differences

| Item | FXP V2 (`fxp_manifest.h` / `fxp_sdk.h`) | FSX v3 (`fsx_v3_format.h` / `fsx_v3_api.h`) | Migration |
|---|---|---|---|
| File extension and magic | `.FXP`, magic `FXP2` (`0x32505846`), format `3`, ABI `0x0200` | `.ftx1app`, magic `FXV3` (`0x33565846`), format `2`, ABI `0x0301` | Repackage as `FXV3` with `apps/fsx_v3_pack.py` |
| Header and metadata | 512 B `struct fxp_manifest` (single-language `title`, `summary`, `icon_24x24_4bpp`) | 272 B `fsx_v3_app_header_t` (bilingual `name_zh`/`name_en`, `summary_zh`/`summary_en` required; optional 64×64 RGB565+A8 `ICO1` icon) | Provide Chinese and English names/descriptions (`language_bitmap = 3`); convert the icon from PNG to `ICO1` |
| Entry declaration | `FXP_DECLARE_PLUGIN(main_fn)` (`.fxp_entry` section), `int plugin_main(const struct fxp_v2_ctx *k)` | Linker-script `ENTRY(app_main)`, signature `int app_main(const fsx_v3_ctx *k)` | Remove `FXP_DECLARE_PLUGIN` and use `app_main(const fsx_v3_ctx *k)` |
| Load address | `FXP_PLUGIN_LOAD_BASE = 0x60100000` (flexible slot of 64 KiB–384 KiB) | `FSX_V3_APP_LOAD_ADDR = 0x607E8B40` (fixed B0 region, up to 768 KiB ending at `0x608A8B40`) | Link and rebuild with `impl/demo_v3.ld` |
| Capability declaration | No explicit capability bitmap | `required_capabilities` (64-bit bitmap) and `min_platform_version` (`0x00030105`, or `0x00030001` / `0x00030000` for earlier floors) | Declare required capabilities when packaging and check each operation table's `struct_size` / `version` at entry |
| Exit and event pump | `k->pump()` + `k->exit_requested()` | `k->sys.exit_requested()` + `k->input.back_pending()` + `k->time.delay_ticks()` | Remove `pump()` calls; call `delay_ticks()` each main-loop iteration and check `exit_requested()` |

## 2. API-group mapping

### 2.1 Graphics and display (`gfx`)

| FXP V2 (`struct fxp_gfx_ops`) | FSX v3 (`fsx_v3_gfx_api_t`) | Notes and differences |
|---|---|---|
| `acquire_back(out, wait_vsync)` | `canvas_acquire()` or `backbuffer()` | v3 has two modes: **canvas mode** calls `canvas_acquire()` and receives cacheable canvas `0x607ED340` only when code+BSS ≤ `0x4800` B; **direct backbuffer mode** calls `backbuffer()` for an uncached GR2 backbuffer address (`0x60000000` or `0x60232800`). |
| `present()` | `present(y, height)` | v3 supports full-screen `(0, 480)` and dirty-region present. **Contract:** in a session that called `canvas_acquire()`, `present()` copies from `0x607ED340` to the backbuffer and flips. In a session that did not call it (drawing directly to `backbuffer()` or blitting from a lease to `backbuffer()`), present only flips and does not overwrite the backbuffer from the canvas. |
| `fill_rect(s, x, y, w, h, color)` | `fill_rect(fb, x, y, w, h, color)` | The first v3 argument is a target framebuffer address (`uint32_t fb`), not `struct fxp_surface *`. |
| `blend_rect(...)` / `round_card(...)` / `pill(...)` | `fill_rrect_aa(...)`, `fill_grad_v(...)`, `frosted_rrect(...)`, `fill_circle_aa(...)` | v3 provides rounded rectangles, vertical gradients, frosted rounded rectangles, and antialiased circles; it does not provide the fixed `pill` widget. |
| `text(s, x, y, txt, font_px, fg, bg, flags)` | `draw_text_aa(fb, x, y, text, color, size_id)`, `measure_text_aa(text, size_id)`, `draw_utf8(...)`, `draw_utf8_scale(...)` | Antialiased fonts come from platform `FONT.FXF` and an optional app-supplied font. `size_id`: `0`=14 px, `1`=18 px, `2`=42 px. |
| `blit_rgb565(...)` | `blit_rect(dst_fb, src, dst_x, dst_y, w, h, src_stride_px)` | Both copy rows of RGB565; the v3 destination argument is `uint32_t dst_fb`. |
| `line` / `aa_line` / `aa_dot` / `blit_indexed8` / `scale_bilinear_rgb565` / `blit_bilinear_rgb565` / YCbCr / BGR888 conversion | No direct equivalent | Implement these in the app (prefer rendering into a cacheable canvas or writable cache pool, then use `blit_rect`). |
| None | `screenshot_request()` | Synchronous screenshot to SD card; call only on the foreground main thread. |

### 2.2 Input (`input`)

| FXP V2 (`struct fxp_input_ops`) | FSX v3 (`fsx_v3_input_api_t`) | Notes and differences |
|---|---|---|
| `poll(struct fxp_input_event *out)` | `poll_touch(&x, &y)`, `pop_key_event(&code, &subtype)`, `poll_keys(&last_key)`, `poll_encoder(id)` | v3 separates touch, the key-event ring, and encoder deltas. Encoder IDs: `0`=MAIN, `1`=SUB, `2`=SUB_DSP, `3`=FUNC, `4`=MAIN_DSP (note the order differs from v2 `fxp_dial_id`). |
| `set_dial_passthrough(dial_id, pass_through)` | `encoder_claim(mask)` | v3 exclusively claims encoders by bitmask (bit `i`=1 claims encoder `i` and suppresses stock E1 forwarding); the runtime releases claims at app exit. |
| No direct equivalent | `back_pending()`, `get_touch_diag(...)` | `back_pending()` checks the platform-wide short-BACK exit request. |
| `set_key_passthrough` / `forward_key` / `beep` | No equivalent | v3 does not expose key remapping/forwarding or beep control. |

### 2.3 Time (`time`)

| FXP V2 (`struct fxp_time_ops`) | FSX v3 (`fsx_v3_time_api_t`) | Notes and differences |
|---|---|---|
| `now_ms()` | `uptime_ticks()` (10 ms/tick) or `pmccntr_read()` (5,879,110 Hz) | `uptime_ticks() * 10` gives runtime in milliseconds; for short, higher-resolution intervals use `pmccntr_read() / 5879` for microseconds. |
| `now_us()` | `pmccntr_read()` | Convert using the PMCCNTR frequency and handle 32-bit wraparound. |
| `rtos.delay_ms(ms)` | `time.delay_ticks(ticks)` | One tick is 10 ms (NORTi `dly_tsk`). |
| No direct equivalent | `rtc_bcd(out_bcd[7])`, `timezone_index()` | Reads the stock BCD RTC (year/month/day/day-of-week/hour/minute/second) and the time-zone index in 30-minute steps. |
| `get_utc_sync` / `adjust_utc_ms` | No equivalent | v3 does not modify clock/GPS synchronization state; it only reads `rtc_bcd` and `timezone_index`. |

### 2.4 File system (`fs`)

| FXP V2 (`struct fxp_fs_ops`) | FSX v3 (`fsx_v3_fs_api_t`) | Notes and differences |
|---|---|---|
| `fopen(full_path, mode)` | `open(path, mode)` | Returns a generation-tagged 32-bit `fsx_v3_file_t` handle. **A v3 app may have only one file open at a time:** stock FAT allows two handles, `UI/FONT.FXF` holds one open, and `.ftx1app` is closed before `app_main`; close one file before opening another. If the quota is exceeded, the result is `0`; `k->sys.fs_last_error()` reports `FSX_V3_E_TOO_MANY_OPEN`, and `k->sys.fs_error_string()` returns “Too many open files”. |
| `fread(ptr, bytes, f)` | `read(file, buffer, bytes, &read_bytes)` | Returns `FSX_V3_OK` or a negative error code; actual bytes read are returned via `read_bytes`. |
| `fwrite(ptr, bytes, f)` | `write(file, buffer, bytes, &written_bytes)` | Likewise, actual bytes written are returned via `written_bytes`. |
| `fclose(f)` | `close(file)` | Closes the generation-tagged handle. |
| None | `seek(file, offset, origin)`, `mounted()` | `origin`: `0`=SET, `1`=CUR, `2`=END; `mounted()` queries SD-card mount state. |
| `opendir` / `readdir` / `closedir` | `opendir(path)` / `readdir(dir, out_name, capacity, &out_attr)` / `closedir(dir)` | Returns a generation-tagged `fsx_v3_dir_t` (up to four concurrent directory handles, automatically closed at exit); `readdir` returns `1`=entry, `0`=end, `<0`=error. |
| `remove` / `rename` / `mkdir` / `stat` | No equivalent | The v3 first stage does not expose delete/rename/create-directory/file-metadata operations. |

### 2.5 Memory management (`mem`)

| FXP V2 (`fxp_v2_ctx.mem` / `mem_count`) | FSX v3 (`fsx_v3_mem_api_t`) | Notes and differences |
|---|---|---|
| `k->mem[i]` (`FAST_SRAM` / `MAIN_VRAM` / `EXTRA_VRAM`) | `regions(out, max_regions)` + `lease(region_index, bytes, alignment, &out)` + `release(token)` | First query actual addresses, sizes, permissions, and cache attributes with `regions()` (`FSX_V3_MEM_CACHEABLE` / `FRAMEBUFFER` / `CODE`); then lease from a region. A lease still used by an active task stack cannot be released. |
| Manage a heap directly | `pool_alloc(bytes, alignment)`, `pool_avail()` | Monotonic platform pool allocator; the platform calls `pool_reset()` to reclaim it when the app exits. |

### 2.6 Tasks and synchronization (`rtos`)

| FXP V2 (`struct fxp_rtos_ops`) | FSX v3 (`fsx_v3_rtos_api_t`) | Notes and differences |
|---|---|---|
| `task_create(entry, arg, stack, bytes, prio, name)` | `task_create(entry, arg, stack, stack_bytes, priority, name, &out_task)` | Up to four tasks; priority `4..8`; caller-managed writable stack of at least `2048` B and 8-byte aligned. `mem.lease()` is optional and B0 static stacks are allowed; the caller must provide executable code and keep non-overlapping stacks alive until task exit. |
| `task_join(handle, timeout_ms)` | `task_wait(task, timeout_ms)` | The foreground thread blocks while waiting for task exit. If the task does not exit before the timeout (for example, `5000` ms), the platform invokes its safe reboot fallback. |
| `delay_ms` / `yield` | `time.delay_ticks(ticks)` | NORTi tick delay (10 ms per tick). |
| No direct equivalent | `task_request_stop(task)`, `task_should_stop(task)` | Cooperative stop notification: the app must request stop and join all tasks it created before returning. |
| `flg_*` (event flags), `sem_*` (semaphores) | No app-level equivalent | v3 does not expose event-flag or semaphore handles. A worker and main thread can communicate with atomic/volatile flags and `delay_ticks()`, or use Cortex-A9 memory barriers. |

### 2.7 Audio and radio (`audio` / `radio`)

| FXP V2 (`fxp_audio_ops` / `fxp_radio_ops`) | FSX v3 (`fsx_v3_audio_api_t` / `fsx_v3_radio_api_t`) | Notes and differences |
|---|---|---|
| `rx_enable` + `rx_read` | `audio.arm_rx(dst, max_samples)`, `disarm_rx()`, `rx_status(...)` | Read-only 16 kHz mono AF receive samples (IRQ4 tap) are written directly to an app-provided `int16_t` buffer; disarm before app exit. |
| `set_sample_rate` / `tx_*` / `get_stream_info` | `audio.set_sample_rate()`, `rx_ring_enable()`, `rx_read()`, `stream_info()`; audio TX uses `tx.start()`, `space()`, `write()`, `end()`, `abort()` | The RX ring supports 8/12/16 kHz output. TX uses a lease-constrained audio ring and DMA hooks and is available only with the capability bit and a ready MAIN E8/F8 link. Transmit interface: on-radio link behavior remains to be verified; developers who need transmit should adapt their apps using [`TX-API_en.md`](TX-API_en.md). |
| `radio.get_state` | `radio.snapshot(fsx_v3_radio_state_t *out)` | Read-only snapshot (VFO, TX state, main/sub frequencies, mode, S-meter calibration values, etc.). |
| `set_freq_hz` / `set_mode` / `set_filter_hz` / `set_tx_power_dw` / `set_split_hz` / `cw_*` / `swr_*` | Radio controls in `radio`; CW keying/transmission and SWR scan in `tx` | Require `FSX_V3_CAP_RADIO_CONTROL`, `FSX_V3_CAP_CW`, or `FSX_V3_CAP_SWR_SCAN` as applicable, and are exposed only when the MAIN E8/F8 handshake is ready. Calls and runtime behavior are described in [`TX-API_en.md`](TX-API_en.md). |

## 3. Features with no v3 equivalent that must be rewritten

1. **Fixed load address `0x60100000`:** v2 loads plugins at `0x60100000` (VRAM remapping region); v3 apps must link at fixed B0 base `0x607E8B40` (`impl/demo_v3.ld`) and keep code+BSS within `0x000C0000` (768 KiB). To use the cacheable canvas from `gfx.canvas_acquire()` at `0x607ED340`, code+BSS must be `<= 0x4800` (18 KiB). Larger apps should use `mem.regions()` / `mem.lease()` for an inactive framebuffer or the B1 cache pool, draw there, then `blit_rect()` to `gfx.backbuffer()` and call `present()`.
2. **`EXTRA_VRAM` write-back mapping (`0x600BC000`) and L2 page-table switching:** v3 uses the platform's native MMU mapping and does not modify page tables or remap VRAM. Code that depends on an `EXTRA_VRAM` write-back buffer must use a `FSX_V3_MEM_CACHEABLE` region returned by `mem.regions()` (B1 pool or lease), obtained with `mem.lease()` or `mem.pool_alloc()`.
3. **Audio DMA region at the end of FB2:** v2 placed the audio DMA ring at the FB2 tail. The v3 platform uses `FB2 + 0x7080` as the `FB2_POOL` segment; the first `0x7080` B are reserved for screenshot-prompt backup. Do not hard-code FB2 tail access or modify audio DMA registers. Audio capture must use `k->audio.arm_rx(dst, max_samples)` to write to a valid buffer allocated with `pool_alloc` or `mem.lease`.
4. **MAIN patches and transmit/control paths:** v2 used MAIN patches for frequency/mode changes, CW keying, audio TX, and SWR scans. FSX v3 implements the E8/F8 link on DISPLAY and exposes the corresponding capability-gated interfaces after the paired MAIN handshake is ready. Transmit interface: on-radio link behavior remains to be verified; developers who need transmit should adapt their apps using [`TX-API_en.md`](TX-API_en.md). Transmit features built into FXP apps are unaffected.
5. **DSP math library (`fxp_dsp_ops`) and synchronization primitives:** `k->dsp.version` is `0`; FFT/FIR/NCO/trigonometric lookup functions must be implemented in the app. The platform enables VFPv3-D16 (query with `k->sys.vfp_enabled()`); compile floating-point code with `-mfloat-abi=softfp -mfpu=vfpv3-d16` or `-mfloat-abi=hard`.

## 4. Minimal v3 app example and packaging command

### 4.1 Minimal source example (`min_v3.c`)

```c
#include <stdint.h>
#include "fsx_v3_api.h"

int app_main(const fsx_v3_ctx *k)
{
    if (!k || k->abi_version != FSX_V3_ABI_VERSION ||
        k->struct_size < sizeof(fsx_v3_ctx) ||
        k->gfx.canvas_acquire == 0 || k->gfx.present == 0 ||
        k->gfx.fill_rect == 0 || k->gfx.draw_text_aa == 0)
        return FSX_V3_E_INVALID;

    uint32_t canvas = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();
    if (canvas == 0u)
        return FSX_V3_E_UNSUPPORTED;

    const char *msg = (k->sys.lang() == FSX_V3_LANG_ZH)
                          ? "最小 v3 示例 (按 BACK 退出)"
                          : "Minimal v3 app (press BACK)";
    k->gfx.fill_rect(canvas, 0u, 0u, FSX_V3_SCREEN_W, FSX_V3_SCREEN_H, 0x0841u);
    k->gfx.fill_rect(canvas, 40u, 40u, 720u, 400u, 0x18E3u);
    k->gfx.draw_text_aa(canvas, 80, 220, msg, 0xFFFFu, 1u);
    (void)k->gfx.present(0u, FSX_V3_SCREEN_H);

    while (k->sys.exit_requested() == 0u)
        k->time.delay_ticks(2);
    return FSX_V3_OK;
}
```

### 4.2 Compile, link, and package

Run from the repository root:

```sh
clang --target=armv7a-none-eabi -mcpu=cortex-a9 -mthumb \
    -mfloat-abi=softfp -mfpu=vfpv3-d16 -Os -Wall -Wextra -Werror \
    -ffunction-sections -fdata-sections -fno-builtin \
    -fno-unwind-tables -fno-asynchronous-unwind-tables \
    -I apps -c min_v3.c -o tmp/min_v3.o

ld.lld -T impl/demo_v3.ld --gc-sections --no-undefined \
    tmp/min_v3.o -o tmp/min_v3.elf

python3 - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "apps")
import fsx_v3_pack

meta = fsx_v3_pack.pack_app(
    Path("tmp/min_v3.elf"),
    Path("tmp/MINV3.ftx1app"),
    name_zh="最小示例",
    name_en="Minimal Demo",
    summary_zh="FXV3 最小迁移示例",
    summary_en="Minimal FXV3 migration sample",
)
print(meta)
PY
```

Inspect the generated `.ftx1app` package:

```sh
python3 apps/fsx_v3_pack.py inspect tmp/MINV3.ftx1app
```

Copy `MINV3.ftx1app` to the SD card's `I:\FTX-1\APP\` directory, and make sure `I:\FTX-1\APP\UI\FSX.ftx1sys` matches the current DISPLAY SFL build.

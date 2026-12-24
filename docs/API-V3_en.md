# FSX Plugin API v3

Status: v3 ABI and loader contract. The interface runs trusted native code in the DISPLAY process; it is not a sandbox. CRC fields detect corruption and bind a module build to an SFL, but do not authenticate the publisher. [I]

## Entry point and dispatch

The v3 entry point is `int app_main(const fsx_v3_ctx *k)`. The context contains versioned operation groups including `gfx`, `fs`, `input`, `time`, `mem`, `rtos`, `dsp`, `audio`, `radio`, `sys`, `tx`, `utc`, and `scope`. Each group starts with `struct_size` and `version` and reserves trailing `reserved[]` slots for minor forward extensions; an app must check both before using optional operations. FSX v3.1.6c (ABI `0x0301`) retains the in-place table layout introduced in v3.1.6a, with `offsetof(fsx_v3_ctx, sys) == 556` and `offsetof(fsx_v3_ctx, scope) == 784`; `tx` uses `FSX_V3_TX_API_VERSION == 4`. The context also contains `abi_version`, `struct_size`, the capability bitmap, the active language, and the platform version (`0x00030106`). [I]

v3.1.6a adds the desktop's built-in FSU1 file channel. v3.1.6l preserves the `fsx_v3_ctx` layout and existing ABI `0x0301` offsets. The web client executes writes, installs, and deletes directly without radio-screen confirmation (2026-12-24 user decision). The channel is carried over MAIN HRI `Z` and DISPLAY E9. DISPLAY independently checks desktop, exit, SWAP, power, and App transport-claim state, and does not access SD when rejecting a request. The file service allows only `FTX-1/APP/*.ftx1app` and `FTX-1/APP/DATA/**`; system `UI/`, `SWAP.BIN`, `FSX.LOG`, `BUILD.ID`, OTA staging, `.PART`, and `.TMP` paths remain protected by the allowlist. A same-name upload is still rejected with `BUSY`, not overwritten; install and delete remain `BUSY` while an App runs. Deleting an `.ftx1app` requests a desktop rescan of registrations and icon caches. The `HELLO` 12-byte payload has a confirmation-required u16 at offset 10, now `0`; no capability bit was added, and the existing `DELETE` opcode is `10`. The platform version field remains `0x00030106` and does not encode patch suffix `l`; About and the build variant carry that suffix. An idle session expires after 60 seconds and requests using its old session return `FSU_BAD_SESSION(3)`; clients must issue `HELLO` and `OPEN` again. Valid requests in an active session refresh its idle timer. An App granted `FSX_V3_CAP_USB_TRANSPORT` (bit 20) can call `fsx_v3_get_fs_ext(k)` to retrieve the versioned `fsx_v3_fs_ext_v1_t` from `k->fs.reserved[0]`, then use `transport_claim/read/write/release`. Each `transport_read` returns at most `FSX_V3_TRANSPORT_MAX` (266) bytes. While claimed, the platform does not consume E9; requests during an unclaimed App session receive `BUSY`.

Applications continue to use the `.ftx1app` extension. The dispatcher reads the first four bytes and then dispatches by the full magic and ABI:

| Magic | Meaning | Handling |
|---|---|---|
| `FXA1` | Retired FSX v1 container | Show a localized unsupported-format message and reject it |
| `FXV3` | This v3 application format, ABI `0x0301` | Parse it and pass it to the v3 runtime loaded from the SD card |
| `FXP2` | Retired BD8DIN FXP V2 container | Show a localized upgrade-to-v3 message and reject it |
| Other | Unknown container | Reject before execution |

Only one app runs at a time. The v3 path reuses the existing SWAP, single-layer display, BACK handling, and return-to-radio flow. [A/I]

## Application container (`FXV3`, format 2)

All integers are little-endian. The fixed header is 272 bytes. CRC-32 uses the IEEE algorithm (`zlib.crc32`): for `header_crc32`, clear that field and cover all 272 bytes; `payload_crc32` covers only the code/data image beginning at `code_offset` and extending for `code_size`. An optional icon uses the existing `ICO1` 64×64 RGB565+A8 data and its CRC. Code and icon ranges must be within `file_size`, must not overlap, and all additions are checked for overflow. [A]

| Offset | Type | Field | Stage-one rule |
|---:|---|---|---|
| 0 | 4 B | `magic` | ASCII `FXV3` |
| 4 | u16 | `format_version` | `2` |
| 6 | u16 | `header_size` | `272` |
| 8 | u32 | `abi_version` | `0x0301` |
| 12 | u32 | `flags` | bit 0 Thumb entry, bit 1 fixed load, bit 2 trusted diagnostic; reject other bits |
| 16 | u64 | `required_capabilities` | Must be a subset of capabilities actually provided |
| 24 | u32 | `min_platform_version` | Must be ≤ `0x00030106` (`0x00030001`/`0x00030000` compatible) |
| 28 | u32 | `load_addr` | Fixed at B0 `0x607E8B40`; relocation records are unsupported |
| 32 | u32 | `entry_offset` | Must point inside the code image |
| 36 | u32 | `code_offset` | At least 272; points to the flat code/data image |
| 40 | u32 | `code_size` | Nonzero; check file range and B0 slot before reading |
| 44 | u32 | `bss_size` | Zeroed after copying the code image |
| 48 | u32 | `icon_offset` | Zero if there is no icon; otherwise points to an `ICO1` block |
| 52 | u32 | `icon_size` | Zero or 12,304 bytes |
| 56 | u32 | `file_size` | Must equal the FAT file length |
| 60 | u32 | `payload_crc32` | CRC-32 of the flat code/data image |
| 64 | u32 | `header_crc32` | Header CRC-32 with this field cleared |
| 68 | u32 | `language_bitmap` | bit 0 Chinese, bit 1 English; both bits are required in stage one |
| 72 | 32 B | `name_zh` | NUL-terminated UTF-8; required in stage one |
| 104 | 32 B | `name_en` | NUL-terminated UTF-8; required |
| 136 | 48 B | `summary_zh` | NUL-terminated UTF-8; required in stage one |
| 184 | 48 B | `summary_en` | NUL-terminated UTF-8; required |
| 232 | 16 B | Optional font descriptor | Offset and length are zero when absent; an optional font (≤ 12,288 B) is loaded into the tail of the 64 KiB system-font workspace before `.ftx1app` is closed, reserving only its actual size rounded up to 4-byte alignment |
| 248 | 24 B | `reserved` | Must be zero |

Before copying, the cold-start path checks the file, the code+BSS range, and entry bounds. After copying, and before entering the SFL-bound module, it checks the image payload CRC. If an optional font is present, the loader checks that it is no larger than 12,288 B and reads it into the tail of the 64 KiB system-font workspace. The glyph cache reserves only the actual font size rounded up to 4-byte alignment. The loader closes `.ftx1app` before calling `fsx_v3_module_entry`. An oversized or invalid font is rejected with a status message. The module then checks the full app-header CRC, ABI, code and icon ranges, capabilities, language metadata, reserved bytes, and entry address again before calling `app_main`; an invalid app is never executed. [A]

Applications load at `0x607E8B40` and may use the full 768 KiB B0 region through `0x608A8B40`. The off-screen canvas is `[0x607ED340, 0x608A8B40)`. A v3 app can obtain it only when the end of code+BSS is below `0x607ED340`; otherwise `gfx.canvas_acquire()` returns null, and the app can draw to the FSX backbuffer instead. [A]

The system font uses a 64 KiB B1 workspace at `[0x608E278C, 0x608F278C)`. The runtime module occupies a reserved 96 KiB B1 slot `[0x60904780, 0x6091C780)` immediately below the 32 KiB FSX main stack. The B1 plugin pool and v3 `mem.regions()` strictly exclude this module slot, so app allocations do not overlap the module. The module is outside B0 and the off-screen canvas. [A/B]

## Runtime module (`FSX.ftx1sys`, format 1)

After the entry animation, `FTX-1/APP/UI/FSX.ftx1sys` loads into the reserved B1 module slot. The file contains a 40-byte `F3SY` header (module ABI `0x0301`) and a flat image. The header contains the format, ABI, load address, entry offset, image size, BSS size, image CRC, and header CRC. The firmware build writes the IEEE CRC-32 of the complete module file into SFL code. Before calling the module, the loader rejects a missing or invalid module, a bad header/CRC, an oversized image, an incorrect load address, or an invalid entry. It then copies the image, clears BSS, cleans D-cache, invalidates I-cache, and executes DSB/ISB before entry. [A]

The module loads from the SD card independently, but its expected checksum is bound into the firmware image. It is not placed in the 5 KiB firmware tail or the 10,970-byte cold-code loading window. Build reports list the actual module file/image/BSS sizes and the 96 KiB reserved slot. [A]

## Operation groups

| Group | v3.1.6a (ABI `0x0301`) contract |
|---|---|
| `gfx` | Provides cacheable canvas acquire/present, an uncached backbuffer address, blit, fill/gradient/antialiased primitives, text, and synchronous screenshot requests. After an app acquires the canvas, `gfx.present()` copies from `0x607ED340` (`FXA_OFFSCREEN_B0_ADDR`) to the backbuffer and flips. If the app draws directly to `gfx.backbuffer()` or blits into it first, present flips without copying over it from B0. Screenshots run on the foreground app thread, serialize with v3 file operations, and complete before the callback returns. |
| `fs` | Files use `fsx_v3_file_t` (`open`/`read`/`write`/`seek`/`close`/`tell`); directories use `fsx_v3_dir_t` (`opendir`/`readdir`/`closedir`); plus `mkdir`, `remove`, `rename`, and `stat`. Paths are normalized and checked for drive, format, root boundary, and length. The plugin API does not protect platform system-file paths from writes; callers must preserve resources such as `UI/` and `SWAP.BIN`. Apps may hold up to two files concurrently: stock MiSPO NORTi FAT allows two handles, so the runtime lazily suspends `UI/FONT.FXF` for a second app file and verifies/recovers it on app exit. Exceeding two files returns `0` with `FSX_V3_E_TOO_MANY_OPEN` (`-9`). The runtime tracks and closes file and directory handles on exit. v3.1.6a optionally exposes a version 1 extension in `reserved[0]` with `FSX_V3_CAP_USB_TRANSPORT` (bit 20): call `transport_claim()`, exchange raw bytes with `transport_read()`/`transport_write()` (up to 266 bytes per operation), then call `transport_release()`. Requests from an unclaimed running App receive `BUSY`. |
| `input` | Touch, key state/events, touch-calibration diagnostics, encoder deltas, exclusive encoder claims, BACK-pending state, and V3.0.1's `set_back_mode(mode)` (`0`=EXIT, `1`=deliver short `KEY_BACK` to key ring; long BACK stays forced exit), `set_key_passthrough(mask)` (`KEY_POWER`, long `KEY_BACK`, long `KEY_SDX` permanently reserved), and `beep(type)` (`1`..`3`). `back_mode` and `key_passthrough` reset on app entry/exit. |
| `time` | PMCCNTR, the FSX runtime clock (10 ms ticks), delay, RTC BCD, and the time-zone index. It does not infer or fabricate GPS lock quality. |
| `mem` | Lists FSX regions with permission and cache-attribute flags, supports pool allocation, and leases readable/writable non-code memory. An inactive framebuffer may be leased as a temporary static canvas; the current GR2 backbuffer is rejected. A lease used by a task stack must not be released or overlapped before the task joins or exits. The runtime invalidates lease tokens when the app exits. |
| `rtos` | Registers up to four tasks with caller-managed writable stacks of at least 2,048 B aligned to 8 bytes; B0 static stacks are allowed and `mem.lease()` is not required. Apps must keep entry points executable and stacks alive and non-overlapping until each task exits. Priorities are 4–8, with cooperative stop and timed waits. The three-point NORTi hook saves/restores full 32-register VFPv3-D32/NEON context. V3.0.1 adds 4-slot semaphores and event flags (`RTOS_SYNC`, bit 19), with blocked waiters released before the task-join barrier. |
| `dsp` | Reserved version-0 table; DSP operations are not implemented. |
| `audio` | Read-only receive capture (`arm_rx`/`disarm_rx`/`rx_status`) and the continuous DMA ring (`set_sample_rate(8000/12000/16000)`, `rx_ring_enable`, `rx_read`, `stream_info`). It uses a 16 kHz ring and zero-phase polyphase decimation. [A] |
| `radio` | Read-only `snapshot`, `get_state_ex` (correct VFO-A/B mode selection via `active_vfo`, empty `my_grid` without GPS, live `po_meter_raw`/`po_meter_valid`), controls (`set_freq_hz`/`set_mode`/`set_filter_hz`/`set_tx_power_dw`/`set_split_hz` requiring `FSX_V3_CAP_RADIO_CONTROL`), and V3.0.1 unified ASCII CAT RPC `cat_rpc()` (requiring `FSX_V3_CAP_CAT_RPC`, bit 18). [A] |
| `sys` | Language/platform information, exit request and reboot, VFP/FPSID, MAIN message counters, memory diagnostics, canary status, capabilities, bilingual metadata, and `fs_last_error()`/`fs_error_string()`. `trusted_diagnostic` reports the explicit container flag. |
| `tx` | Controlled transmit core (requires capability bits 13–15 and an active MAIN E8/F8 link): eight-state audio TX (`start`/`space`/`write`/`end`/`abort`/`state`/`fault_reason`/`clear_fault`), CW keying/text (`cw_key`/`cw_send_text`/`cw_abort`), and SWR scan (`swr_open`/`swr_start`/`swr_stop`/`swr_close`/`swr_poll`). [A] |
| `utc` | Monotonic microsecond/millisecond clock and Seqlock UTC synchronization (`now_ms`/`now_us`/`get_utc_sync`/`adjust_utc_ms`). V3.0.1 subtracts the stock timezone offset (`0x607C01C4`) and throttles I2C RTC polling to ~1 Hz for lock-free `get_utc_sync()` reads. [A] |
| `scope` | V3.0.1 RSPI2 800-bin RF spectrum capture ring (`rx_enable`/`rx_read`/`stream_info`, gated by `FSX_V3_CAP_SCOPE` bit 17) in the reserved `AD` area; stops automatically on app exit or emergency stop. [A] |

### v3.1.6a capabilities and transmit safety contract

1. **Capability definitions:**
   - `bit 12` (`FSX_V3_CAP_RADIO_CONTROL`): radio frequency, mode, filter, power, and split controls.
   - `bit 13` (`FSX_V3_CAP_TX`): audio transmit and TX lease state machine.
   - `bit 14` (`FSX_V3_CAP_CW`): hardware CW keying and automatic transmission.
   - `bit 15` (`FSX_V3_CAP_SWR_SCAN`): antenna SWR scan control.
   - `bit 16` (`FSX_V3_CAP_AUDIO_RING`): continuous RX audio ring at 8/12/16 kHz.
   - `bit 17` (`FSX_V3_CAP_SCOPE`): RSPI2 800-bin RF spectrum capture ring.
   - `bit 18` (`FSX_V3_CAP_CAT_RPC`): unified DISPLAY↔MAIN ASCII CAT RPC channel (part of `FSX_V3_CAPS_TX_GROUP`).
   - `bit 19` (`FSX_V3_CAP_RTOS_SYNC`): managed NORTi semaphores and event flags (requires all `*_sem`/`*_flg` ROM prologue checks).
   - `bit 20` (`FSX_V3_CAP_USB_TRANSPORT`): version 1 USB file-channel extension, provided only when the MAIN E9 bridge is ready.
   - `FSX_V3_CAPS_TX_GROUP` (bits 12–15 and bit 18) and `tx.version = 4` are provided only when the MAIN `E8/F8` link probe is active (`tx_ops->link_ready() != 0`). Otherwise those bits are cleared and `tx.version = 0` for single-ended compatibility; local audio-ring bit 16 and scope bit 17 are unaffected.
2. **E8/F8 UART protocol and active handshake:**
   - DISPLAY-to-MAIN command frames are fixed at 9 bytes (`[0]=0xE8, [1]=len, [2]=0xF8, [3]=op, [4..8]=payload`) and sent on three queue priorities: P0 (emergency stop/PTT OFF/MODE_CTRL/CW abort), P1 (ordinary control), and P2 (heartbeat). The state-frame hook at `0x604C9D00` reads fields at offsets 9/32/33 and restores the checksum byte.
   - After FSX enters its main screen and the startup animation ends (`swap_ctx.anim_io_mode == 0`), it actively sends `MODE_CTRL(1)`. It sends a `MODE_CTRL(2)` heartbeat every 400 ms while running, and `MODE_CTRL(0)` on FSX exit, shutdown, reboot, or forced reboot after a hang. MAIN state frames no longer directly enter or exit FSX.
3. **Eight-state transmit lease and latched faults:**
   - The audio-ring memory `AD` is fixed in the FB2 reserved range `[0x60217000, 0x60232700)`. The resident kernel writes to `AD` only after the startup animation, after SWP has backed up FB2, and while in FSX mode.
   - The DMA source hook at `0x604452B4` injects TX PCM only when all of the following are true: FSX mode is active, the link is ready, the host lease is valid (`REQUESTING`/`KEYED`/`HANG`), and the stock DMA frame is the silent buffer. The completion hook at `0x60463DBC` advances ring-consumption accounting; if there are no samples to send and the hang/timeout conditions expire, it drains the stream.
   - State flow: `IDLE(0) -> ARMED(1) -> REQUESTING(2) -> KEYED(3) -> HANG(4) -> DRAINING(5) -> COOLDOWN(6) -> IDLE(0)`. Lease timeout, MAIN link loss, high SWR (continuous `> max_swr_x100` for 300 ms), or lost heartbeat during TX (`>= 1,500 ms`) triggers an emergency drain and latches `fault_reason`; `tx.state()` continues returning `FSX_V3_TX_FAULT (7)`. The app must explicitly call `tx.clear_fault()` in IDLE or call `tx.start()` again to clear the fault.
   - On normal app exit, soft/hard BACK, task-timeout forced reboot, SD-card removal, shutdown, or system reboot, the kernel immediately stops TX/CW/SWR and sends an emergency stop command.
4. **Pointer parameters:** `v3_ptr_valid()` rejects only null pointers and zero lengths. It does not validate address ranges, mappings, access permissions, or reserved regions. String interfaces still require nonempty strings with a NUL terminator within the specified maximum. Apps and the platform share an address space without MMU isolation, so callers must provide accessible buffers with sufficient capacity and follow the memory contracts.

The v3 context does not expose raw ROM entry points. Original NORTi addresses remain in the runtime adapter and are checked with read-only signatures; a mismatch prevents calls. Checked services cover all 13 task, semaphore, and event-flag entry points (`cre_tsk`/`sta_tsk`/`dly_tsk`/`chg_pri`/`ext_tsk`, `cre_sem`/`del_sem`/`twai_sem`/`sig_sem`, `cre_flg`/`clr_flg`/`set_flg`/`twai_flg`). [A/B]

## Task and resource return barrier

When `app_main` returns, the runtime requests cooperative shutdown from each registered task and waits up to five seconds per task. After tasks exit, it cleans up all held semaphores (`del_sem`) and event flags (`clr_flg(id, 0)`), stops controlled TX/scope/CW/SWR, resets `back_mode` and `key_passthrough`, unmounts supplemental fonts, closes every v3 file and directory handle, invalidates memory-lease tokens, and releases exclusive encoder claims. There is no verified NORTi forced-task-termination operation. If a task is still active or a file cannot be closed safely, the runtime uses the existing stock shutdown path; resources are not reused while a task might still reference code, stacks, or leased memory. The platform retains four dormant kernel TCBs and four event-flag objects for reuse across reloads. If the platform exhausts the foreground app's BACK grace period (200 ticks / 2.0 s), FSX reboots rather than bypassing the task-join barrier. [A/I]

## App-local migration bridge

Migrated FREQHUD, SYSINFO, AUDIOCAP, DMRDIAG, and PROBE packages use app-local adapters to preserve existing interfaces and screen logic. Adapters construct a compatibility view from the v3 context only; they do not read the platform v1 API table or call the FXA1 loader. Static screens that need a full 800×480 drawing surface lease an inactive framebuffer, draw into it, and blit to the v3 backbuffer. Large audio-capture buffers that do not fit in the cacheable B1 pool also lease an inactive framebuffer; the active backbuffer is never used as capture staging. PROBE CSV staging is allocated from the v3 B1 pool and does not count toward its B0 image. [A]

## Retired v1 and v2 containers

The scanner dispatches by magic rather than by a numeric format/version field: FXV3 uses `FXV3`, format 2, ABI `0x0301`. FSX v1 (`FXA1`) and BD8DIN FXP V2 (`FXP2`, format 3, ABI `0x0200`) are retired and will not execute. When an `FXP2` file is found on the SD card, the desktop skips it safely and shows “FXP V2 is no longer supported; upgrade to v3”. See [`docs/MIGRATE-FXP-V2-TO-V3.md`](MIGRATE-FXP-V2-TO-V3.md) for migrating FXP V2 plugins to FXV3. [A]

## Evidence and limits

- [A] Format sizes, CRC checks, address bounds, BSS clearing, and runtime dispatch are enforced directly by code and offline tests.
- [B] Runtime placement follows the checked B0/SWAP layout and FSX B1 pool/font/stack definitions; the 16 KiB module reservation remains managed by SWAP.
- [I] Native code shares the platform address space and is treated as trusted input. Display timing, touch/key behavior, task scheduling, VFP task switching, task exit, and full-radio reboot fallback still require HIL validation.

The local v3.1.6a build modifies MAIN V0113 HRI `Z` and SCI1 E9 hook sites and moves bridge state to expansion RAM; it does not modify the MAIN update receiver, boot area, or SFL update command. The protected DISPLAY image region, first `0x2B40` bytes, reset vectors, update receiver, and OTP/debug-lock data remain unchanged; the DSP image is unchanged. Normal builds still verify hook bytes and SFL round-trip CRC. Expansion RAM has not been prechecked on-device; run the RAM_PRECHECK variant before deployment. [A/I]

[简体中文](RELEASE-NOTES.md) | **English**

# Release Notes: FSX v3.1.10a (2026-12-31, tested on a real radio)

This version adjusts the size and style of the interface and corrects the old version number on the boot screen.

## Main changes since v3.1.10

- **Boot screen version**: the Chinese version now shows the current version instead of "v2.0-dev", and the English version gains an English line. Both follow the version on the About page from now on.
- **Moderate sizes**: icons go from 128 px to 104 px, and text from 28 px to about 23 px.
- **New style**: flat rounded buttons, a card behind the selected app, page dots, and a USB status light. Apps without an icon show a colored tile with the first character of their name.
- **Faster redraws**: a full redraw takes about 45% less computation than v3.1.10 in emulation.

## Upgrading

From v3.1.9 or v3.1.10, flash DISPLAY only. From v3.1.6 or earlier, flash both MAIN and DISPLAY. Update the `FTX-1` folder on the SD card in either case. The platform version field stays `0x0003010A` and the app ABI `0x0301` is unchanged, so existing apps keep working.

| File | SHA-256 |
|---|---|
| Chinese MAIN | `66ad159da22ad3309f177732b99393bfd2e36ecf61e6adc4a8946e4fce05da97` |
| Chinese DISPLAY | `5bb80f365a36047174c2c8b31427b9dc8aa320d5dc4f318e3009cd23b254b6c8` |
| English MAIN | `a2c1a83221cd70adf350227329c0a3aacbf6912ba61a88379d599393fe27290e` |
| English DISPLAY | `e14cced231ca1bcd74211aea361769e6bd5d877c29565d515fea2d34b64b2853` |

# Earlier release: FSX v3.1.10 (2026-12-31, tested on a real radio)

This version reworks the platform interface so that text and buttons are easy to read on the radio's screen. Display, speed, and web app installation were confirmed on a real radio.

## Main changes since v3.1.9

- **Larger text**: the desktop, About pages, screenshot notice, and exit screen grow from 14 px to 28 px, with smoothed strokes.
- **Larger icons**: from 64 px to 128 px, still 10 slots per page.
- **Simpler title bar**: one row instead of two, with only the page number, USB status, and three buttons. Frequency, mode, S-meter, memory, and frame rate are gone.
- **Clearer buttons**: dark fill, white text, and a white outline, with larger touch areas. "Exit (Restart)" is now "Restart" and works as before.
- **Bottom line**: shows how to operate the desktop, or the reason when something goes wrong. It shows the full name of a selected app whose label is shortened.
- **About pages**: credits corrected; now three pages instead of two.
- **Smoother apps**: the desktop loads digit glyphs in advance, so live numbers in apps no longer cause SD card reads.

## Upgrading

From v3.1.9, flash DISPLAY only. From v3.1.6 or earlier, flash both MAIN and DISPLAY. Update the `FTX-1` folder on the SD card in either case. The platform version field is `0x0003010A`; the app ABI `0x0301` is unchanged, so existing apps keep working.

| File | SHA-256 |
|---|---|
| Chinese MAIN | `66ad159da22ad3309f177732b99393bfd2e36ecf61e6adc4a8946e4fce05da97` |
| Chinese DISPLAY | `fa33303ab7f7cf0f18488d68ef4caecad834a74be892538653cf960e1a0679eb` |
| English MAIN | `a2c1a83221cd70adf350227329c0a3aacbf6912ba61a88379d599393fe27290e` |
| English DISPLAY | `ca085967a82edaa6112ea74c8a0875aa377f310b5ae23a0a1a2749261cd30075` |

# Earlier release: FSX v3.1.9 (tested on a real radio 2026-12-30)

FSX v3.1.9 focuses on USB file channel speed and reliability. It passed PC benchmarks and web app installation on a real radio, with no pauses during transfers.

## Main changes since v3.1.6l

- **Faster transfers**: in a 64 KiB benchmark, serial frames rose from 3.14 KiB/s on v3.1.7 to 5.19 KiB/s, and two overlapping frames from 4.13 to 6.38 KiB/s. Older clients that send one frame at a time also benefit.
- **Two-frame receive window**: the radio returns receive credit as soon as it takes a frame, so a client can keep 2 frames in flight.
- **Less waiting**: DISPLAY waits out the stock inter-frame gap of about 3 ms and replies at once instead of deferring to the next desktop loop. During transfers the loop shortens from 20 to 10 ms and serves up to 2 frames per pass.
- **More reliable transfers**: platform control packets no longer hold the stock wait-for-acknowledgement state; every credit restores the full window, so the next one repairs a lost credit; periodic heartbeats are spread out.
- **More compact MAIN patch code**: behavior is unchanged, leaving room for future diagnostics.
- `FSX.LOG` adds `I_BRIDGE_BUSY`, which records why the serial link was busy.
- `tools/selftest/` adds the `--bench` speed test, `--window 2` overlapping uploads, and pause statistics. Benchmarks also work without an `APP/DATA` directory on the card.

## For client developers

When using the file channel over the HRI serial port:

- MAIN requires exactly one frame per USB transfer. Space overlapping frames by at least 20 ms and keep at most 2 in flight.
- A frame's total length must not be a multiple of 64 bytes, or MAIN never completes the transfer. Path requests may carry 1 trailing pad byte; data chunks can be 1 byte shorter.
- With Web Serial, set `bufferSize` above the total bytes written in a session. Otherwise a frame that crosses the end of the buffer is split into two transfers.

## Version, compatibility, and checksums

The platform version field is `0x00030109`. Application and module ABI `0x0301` are unchanged, so existing apps do not need to be rebuilt. The first `0x2B40` bytes of DISPLAY are unchanged. Both MAIN and DISPLAY changed since v3.1.6l, so **both modules must be flashed**.

| File | SHA-256 |
|---|---|
| Chinese MAIN | `66ad159da22ad3309f177732b99393bfd2e36ecf61e6adc4a8946e4fce05da97` |
| Chinese DISPLAY | `884e92276610bc9beda024b92077fd009e807c084a02d8fcfaa912afbdc78d5c` |
| English MAIN | `a2c1a83221cd70adf350227329c0a3aacbf6912ba61a88379d599393fe27290e` |
| English DISPLAY | `5fedbee8f76c7faf1a52f78f42f25a4da93b6f9ac9f76fb2859db3b238e5678d` |

v3.1.7 and v3.1.8 were development test builds and were not released separately.

# Historical Release Notes: FSX v3.1.6 (v3.1.6l, real-radio tested 2026-12-25)

FSX v3.1.6l passed real-radio installation and operation testing. In-app frequency and meter updates worked normally.

## USB file channel

After the radio enters the FSX platform desktop, a computer can communicate with the platform through the radio's USB HRI serial port (`0x26AA:0x0030`). It supports directory listing, reading and writing data files, installing and deleting apps, and querying free space. Companion tools include the web APP platform (community market, radio apps, and file management), the PC self-test tool (shipped in the `selftest/` folder of the GitHub Release packages; on Windows run `python .\fsx_selftest.py --port COMx` in that folder), and the standalone web tool in `tools/webserial/`.

Starting with v3.1.6l, write, install, and delete operations no longer require confirmation on the radio screen. Protections remain: the path allowlist permits only `FTX-1/APP/*.ftx1app` and `FTX-1/APP/DATA/**`; FXV3 package-header and SHA-256 checks; install and delete rejection while an app is running; and no overwriting an existing name. System files and locations `APP/UI/`, `FSX.ftx1sys`, `FONT.FXF`, `BUILD.ID`, `SWAP.BIN`, and `FSX.LOG` cannot be modified or deleted. A session expires after 60 seconds of inactivity, and the client automatically reopens it.

## Major fixes

- MAIN's serial receive first-byte classification could mistake an E9 frame for the 7-byte SWR-scan reply in the SQ9PD modification, truncating the 270-byte bridge response. With the bridge open, MAIN now receives 270 bytes; with it closed, the original SQ9PD 7-byte path remains, so SWR scanning is unaffected.
- MAIN's E9 dispatch layer also bypasses the SQ9PD 7-byte branch.
- While receiving E9 byte by byte, DISPLAY no longer treats an incomplete prefix as a short frame.
- When the platform desktop is idle with no app running, MAIN periodic status frames drop to about 4 Hz to yield the serial port to the USB bridge. Full speed resumes immediately when an app starts, PTT transmits, the heartbeat times out, or the platform exits.
- The bridge heartbeat timeout increases from 1.5 to 4 seconds. DISPLAY replies retry while the serial port is busy, for up to 2 seconds. `FSX.LOG` records each reply result and heartbeat statistics.

## Version, compatibility, and checksums

The platform version field remains `0x00030106`; the patch letter is not encoded in the field. About and `BUILD.ID` show `v3.1.6l`. Application and module ABI `0x0301` are unchanged, so existing apps do not need to be rebuilt. The first `0x2B40` bytes of DISPLAY are unchanged. Both MAIN and DISPLAY changed since v3.1.5c, so both modules must be flashed.

| File | SHA-256 |
|---|---|
| Chinese MAIN | `2a5aaa2717f66c50c7bc95fe4e9d7788b7761c14e245147a54dea63f8feb3c51` |
| Chinese DISPLAY | `4307dcf7178e84d219899c6ef33625c150e45f37a06796fcac95f091708d04a5` |
| English MAIN | `a5dd5f4d02e557a07fe4f069c2ebe7740e2fe7da96652db52c4619591eec58ab` |
| English DISPLAY | `3a83ea7a14fb5f1462c6c4c0be5fdb8bd71736973efc8a60976f84f2b2e765fc` |

## v3.1.6 development process

Development first fixed E9 bridge-frame dispatch and DISPLAY bytewise receive, then improved MAIN serial scheduling, bridge heartbeat handling, and DISPLAY reply retries. The related changes were validated on a real radio in v3.1.6l.

SWR scanning and bottom-bar customization are SQ9PD's work. This release fixes the receive conflict with its 7-byte SWR-scan reply while preserving both features.

## Historical Release: FSX v3.1.5c

FSX v3.1.5 updates the DISPLAY platform version to `0x00030105`; application and module ABI `0x0301` and every table offset are unchanged. The about page and BUILD.ID show `v3.1.5c`. Passed real-device testing on 2026-12-10 (entry/exit, spectrum and waterfall history, spectrum grid, ATT/IPO/DNF/AGC panel, filter window, stock SD features).

With the scope on, entry no longer saves all five framebuffers (about 5 MB in v3.1.4b). It saves B0/B1 plus display row bands: GR1 rows y=146..420 (440,000 B, function panel and spectrum/waterfall history) and FB2 rows y=215..420 (329,600 B, spectrum grid). The stock scope draws only one new line per frame and never replays history, and the grid and function panel are only drawn on state changes, so the platform must keep these rows. They are written back after the first stock frame and before the layers are re-enabled, followed by a D-cache clean. SWAP.BIN stays 5,120,000 B with unchanged region offsets.

Device timing (v3.1.5a log): SD write about 0.5–0.7 s, read about 0.19 s; entry/exit time is dominated by the enter/exit animations (about 3.3 s / 4.8 s).

## Historical v3.1.5 changes

- SWAP mask: ordinary lean pages `0x103` (B0/B1 + GR1 band), scope pages `0x303` (plus the FB2 grid band); unsupported pages and ROM signature mismatches still use full. `0x103`/`0x303` headers written by earlier builds remain readable.
- A failed band write-back (bad address, read or CRC error) no longer reboots; the band is dropped for that exit and `W_SWAP_BAND` is logged in `FSX.LOG`.
- Tests: DUMP stock/v17 cases for scope, non-scope and legacy headers; mutations for missing band, one row short, early write-back, missing clean and wrong panel start row; verify_pipeline now checks the `build_release.py` hash locks against the release SFLs. verify_pipeline 447/447, all 79 mutations caught.
- Platform version `0x00030105`; apps declaring minimum `0x00030104` remain compatible.

# Historical Release Notes: FSX v3.1.4b

v3.1.4b updates the DISPLAY platform version to `0x00030104` while keeping application and module ABI `0x0301`. First-page icons still load synchronously before the first desktop frame. Idle background work starts immediately, prefetches the next page first, then the previous and remaining pages, using 1,024-byte chunks with an 18 ms slow-card read budget. Touch, key, or encoder activity cancels the background read and closes its handle. A page turn synchronously completes the visible page before presenting, preventing icons from appearing one at a time.

The secondary icon cache continues to borrow FB1 and can hold all 40 icons at 12,288 bytes each, totaling 480 KiB within the 768,000-byte framebuffer. App-memory handoff and invalidation at app launch/platform exit are unchanged. Each prefetch opens at most one app file and respects the existing two-file limit shared with `FONT.FXF`. The first `0x2B40` DISPLAY bytes, 23 patch sites, `0x0301` offsets, free-space gates, and cache-coherency model remain unchanged. Real-device HIL remains pending; `main` will fast-forward only after v3.1.4b passes on-device testing.

## v3.1.4b changes

- Removed the secondary-cache warmup and 8-loop delay. Idle prefetch reads 1,024-byte chunks in page priority order. The slow-card model measures a maximum 17.625 ms per chunk, within the 18 ms budget.
- Background prefetch yields and closes its file on touch, key, encoder, animation, or SWAP activity. Page turns synchronously complete missing visible icons before rendering one complete frame.
- v3.1.4a allows FB1 secondary icon caching only when animation I/O is idle and SWAP is ready. New full-frame tests cover pending full SWAP, cold-page turns, and back-and-forth paging while retaining platform version `0x00030104`.
- v3.1.4b restores all 78 top-strip rows before a partial redraw and fills them at the full-screen gradient coordinates. The dirty region includes every pixel of the second rounded status bar, preventing translucent backgrounds and stale text from accumulating.
- Synchronous first-page loading is unchanged. Returning from an app synchronously restores the current page and resumes background prefetch from the current desktop state.
- In spectrum mode, either live `SNAPSHOT[0x22]` or cached `RADIO_INIT_BUF[0x22]` containing a `0xC0` mode bit forces full SWAP and preserves all framebuffers. This fixes spectrum history turning black after a lean exit; ordinary compatible pages can still use lean. `swap_lean_runtime_ok()` resides in resident `FSX_AUX`, so the cold-code margin gate is unchanged.
- W7c adds 17 unified-scheduler unit tests covering dependency blocking, historical-duration ordering, multi-slot fairness, concurrency and memory admission, resource-plan boundaries, and manifest validation.
- The platform version is `0x00030104`; ABI `0x0301` remains unchanged. Protected ranges, patch sites, offsets, space thresholds, and cache-coherency checks are unchanged.

# Historical Release Notes: FSX v3.1.3a

v3.1.3a keeps the DISPLAY platform version to `0x00030103` while keeping ABI `0x0301`. Lean SWAP still saves B0 and B1 in full, omits five framebuffers and the A tail, validates B0/B1 before handoff, disables VDC layers, clears all five framebuffers, and re-enables the layers after the stock UI redraws its first frame. A ROM-signature or screen-state mismatch, or a build with `FSX_SWAP_LEAN=0`, uses the original full eight-region SWAP. The 192 B header, region-table offsets, and fixed preallocation size remain unchanged; mode and mask use reserved high bits of `entry_id`. Timing logs now cover SWAP, animation, module/cold loading, and first-frame redraw. Real-device HIL remains pending; `main` will fast-forward only after HIL passes.

## v3.1.3a urgent fixes

- After the cold-code CRC passes, `load_cold_code()` now cleans D-cache, invalidates I-cache and branch prediction, and executes DSB/ISB before its first cold-code call. The extension, module, app, and clear-on-exit execution paths were audited for write, sync, then execute ordering.
- The A-tail pool now begins at the 64-byte-aligned end of the cold extension, so app allocations cannot overlap live SWAP or exit-animation code.
- R9Machine enables an executable-cache consistency model by default for first fetches from cold code, extension, module, and app regions, with ordering and I-cache mutations.

## v3.1.3 changes

- Lean SWAP keeps the same header, eight-entry region table, and fixed file offsets. It saves B0/B1, skips five framebuffers and the A tail, rechecks B0/B1 before returning to stock, and lets stock redraw the display while B2 spectrum/waterfall history stays intact.
- High `entry_id` bits record mode and region mask. Unflagged v3.1.2 headers remain full-mode compatible; ROM-signature or screen-mode failure selects full SWAP.
- Logs include SWAP read/write, CRC, seek, animation validation/playback, module/cold load, and first-frame redraw timings. Animation validation checks bounds and streams CRC without decoding each frame.
- FXV3 scanning reads each app header once. The platform version is v3.1.3; ABI `0x0301` and operation-table offsets are unchanged.
- Offline simulation and builds do not replace real-device HIL. Fast-forward `main` after HIL passes.

# Historical release notes: FSX v3.1.2

v3.1.2 merges FSX v3.1.0 with **BD8DIN v3.0.2**, including upstream firmware, RTOS, UART, SUB DIAL desktop, FT8/FT4/JS8, and CW Skimmer updates. The platform is `FSX_V3_PLATFORM_VERSION = 0x00030102` (`FSX v3.1.2`); the application and module **ABI remains `0x0301`**, and the default minimum compatible platform remains `0x00030001`. The first `0x2B40` DISPLAY bytes remain unchanged, with all 23 patch sites retained.

## v3.1.2 merge and user decisions

- **BD8DIN v3.0.2 integration:** the launcher supports SUB DIAL selection across pages and press-to-launch; the merge includes RTOS waiter, 12 kHz resampling, screenshot/UART, and NORTi stack-alignment fixes, plus the updated FT8 decoder and dual-frame CW Skimmer. The MAIN `PB` CAT interceptor is removed.
- **Plugin guards removed per the user's decision:** plugin file writes are no longer denied by protected system-path rules, and non-null pointer address ranges, mappings, permissions, or reserved regions are not checked. String termination/length, path drive/root/format/length, null-pointer, and zero-length checks remain. Callers must provide accessible buffers and preserve UI, SWAP, and other system resources. Tasks may use caller-managed B0 static stacks without `mem.lease()`; the platform does not validate entry-point ranges.
- **v3.1.0 on-radio fixes retained:** tiered BACK recovery and TX-only stop, 30 s TX lease cap, `get_live_state()` / `valid_mask`, sync-waiter wakeup on exit, font/icon recovery, `stat`/`rename`/`move`/`rmdir`/idempotent `mkdir` semantics, ROM-signature safe degradation, and ABI offsets.
- **Verification and delivery:** the public regression registry removes assertions that only enforced the retired guards while retaining unrelated filesystem and memory/boot assertions. `release/` excludes test apps; the separate HIL tree carries test apps and BD8DIN plugins. The four SFL hashes are locked in `tools/build_release.py` and release checksums are in `release/SHA256SUMS.txt`; each removed guard assertion is listed in the v3.1.2 merge commit message.

## Historical: v3.1.0 platform fixes

- **Built on BD8DIN v3.0.1:** includes the 800-bin RSPI2 `scope` ring, unified ASCII CAT RPC via the MAIN C4 gateway, 2 concurrent open files (`FONT.FXF` lazy suspend), 2.0 s BACK grace and `set_back_mode`, key passthrough and `beep`, 3-point NORTi VFPv3-D32/NEON task context switching, 4-slot generational RTOS sync primitives, UTC timezone-offset fix, and UART/encoder stability fixes.
- **On-radio filesystem fixes:** unifies path normalization (`I:\...`); `fs.stat()` reads RAM `FILE* + 0x2C` size for open files; `fs.rename()` dispatches same-dir `FAT_RENAME` (leaf name) and cross-dir `FAT_MOVE` (`0x60473914`); `fs.remove()` refuses open files and removes empty directories (`0x6046BF0C`); `fs.mkdir()` returns `FSX_V3_OK` without a deny log on already-existing protected directories such as `I:\FTX-1\APP`.
- **Exit resource recovery:** suspends `UI/FONT.FXF` at both module exit and shell teardown (`suspend_file()`) and runs `desktop_recover_resources()` before returning to the desktop so system fonts and page icons stay intact.
- **Historical v3.1.0 path policy (write protection removed in v3.1.2):** BACK stops controlled TX/CW/SWR without closing the RX audio ring; long BACK keeps tiered recovery (healthy apps return without rebooting; hard-hung apps reboot; orphan long press ignored); `tx.start()` clamps leases to 30 s in both the API wrapper and `fsx_tx`; removes fabricated `get_state_ex()` defaults and adds `radio.get_live_state()`; wakes blocked sync waiters before task join; verifies NORTi/FAT ROM prologues with safe degradation on mismatch.
- **Publicized test suite:** publishes the portable offline simulation suite, contract probes, 48 fault mutations, and reproducible release pipeline (`impl/verify_pipeline.py`, `impl/mutation_checks.py`, `docs/TESTING_en.md`).

## Historical: original BD8DIN v3.0.1 changes (first carried into v3.1.0)

- **RF spectrum capture ring (`ctx->scope`, `FSX_V3_CAP_SCOPE` bit 17):** hooks DISPLAY RSPI2 spectrum transfers (`0x6044500C`) to provide a 4-slot 800-bin ring (`rx_enable`/`rx_read`/`stream_info`) inside the reserved `AD` area, fast-pathing directly to stock code when disabled and stopping automatically on app exit or emergency stop.
- **Unified ASCII CAT RPC & radio-state fixes (`ctx->radio.cat_rpc`, `FSX_V3_CAP_CAT_RPC` bit 18):**
  - Adds a unified ASCII CAT RPC gateway on MAIN (`FSX_OP_CAT_REQ = 0x0C`) with 35-byte `0x43` response chunking while preserving legacy control opcodes. On MAIN, only `PB` is blocked; other valid ASCII CAT commands forward to stock `stock_cat_dispatch()` (see X3 trust boundary in `docs/CONTRACT-V3_en.md`).
  - Fixes `radio.get_state_ex()` VFO-A/B mode selection by `active_vfo`, removes the `"PM01"` default string when GPS is invalid (returning `""`), and reports live TX power via `po_meter_raw` / `po_meter_valid`.
- **File-system extensions & 2 concurrent files (`FONT.FXF` lazy release):**
  - Adds `fs.mkdir()`, `fs.remove()`, `fs.rename()`, `fs.stat()` (via FAT directory traversal, consuming no file handle), and `fs.tell()`; `remove` and `rename` enforce system protected-file checks.
  - Temporarily closes the `UI/FONT.FXF` handle when an app opens a second concurrent file (retaining its RAM index and glyph LRU cache) so apps can keep **two files open concurrently**, reopening on demand when open files drop below 2 and a glyph cache miss occurs.
- **Extended BACK grace period & input/beep controls:**
  - Extends `BACK_GRACE_TICKS` from 30 ticks (300 ms) to **200 ticks (2.0 s)**.
  - Adds `input.set_back_mode(0=EXIT / 1=KEY)` (long BACK stays permanently reserved for forced exit), `input.set_key_passthrough(mask)`, and `input.beep(1..3)`, all reset automatically on app entry/exit.
- **Full VFPv3-D32 / NEON multi-task context switching:**
  - Hooks three NORTi context-switch points (`0x604BF700`, `0x604BF880`, `0x604BF9B4`) and upgrades `fsx_v3_task.S` to `.fpu neon` to save/restore full `d0-d31` + `fpscr` across up to 6 concurrent tasks.
- **Managed RTOS semaphores & event flags (`FSX_V3_CAP_RTOS_SYNC` bit 19):**
  - After checking all 4 `*_flg` and 4 `*_sem` ROM prologues, exposes 4-slot generation-tagged semaphores (`sem_create`/`delete`/`wait`/`signal`) and event flags (`flg_create`/`delete`/`set`/`clear`/`wait`, reusing `kernel_flg_ids[4]`), cleaned up after the task-join barrier.
- **UTC timezone-offset fix & RTC throttling:** `sync_rtc_anchor()` subtracts the stock timezone offset (`0x607C01C4`) and throttles I2C RTC polling to ~1 Hz so `utc.get_utc_sync()` remains lock-free and safe.
- **Forward-compatible sub-table layout:** every `fsx_v3_ctx` sub-table reserves trailing `reserved[]` slots.
- **On-radio stability & bug fixes:**
  - Hooks stock DISPLAY V0110 UART TX and encoder queue routines (`0x604146B4`, `0x604147E0`, `0x60414D50`, `0x60414E54`, `0x60415360`) for atomic ownership of `[0x607C02BD]`, fixing post-TX ACK clobbering and empty-bitmap semaphore leaks, plus adds a UART TX self-recovery watchdog (`0x60415470`) and 10-minute screensaver wake (`0x7B` / `0xE4`).
  - Passes `MAIN_DSP` (encoder 4) through to stock hardware volume control when unclaimed.
  - Removes the global resource lock from RTOS sync hot paths, fixes `api_blit_rect` line-stride artifacts, fixes secondary `DATA-U` TX failures, adds `ui_tid` protection, and updates the 6-point calibrated SWR curve.
- **Migrated applications (`apps/cw_skimmer/`, `apps/ft8/`):**
  - **CW Skimmer (`CW.ftx1app`):** bilingual FSX v3.0.1 UI with dual RF+AF waterfalls, multi-channel decoding, hardware CW keying, and audio TX.
  - **FT8 / FT4 / JS8 (`FT8.ftx1app`, `FT4.ftx1app`, `JS8.ftx1app`):** migrated to ABI `0x0301` with bilingual UI, CAT RPC, and guarded audio-ring/TX leases; JS8 Normal dictionary pages are generated by `apps/ft8/build_js8_dictionary.py` into `FTX-1/APP/DATA/js8/JSC/00.BIN..FF.BIN`.

## Historical: v3.1.0 integration & release-engineering details

- **FXP MAIN C4 relocation:** places the incremental FXP MAIN C4 segment inside `0xFFF7C880..0xFFF7D4E4` (1,264 B written at `0xFFF7C880–0xFFF7CD6F`), strictly after `mic-func-cjk` (`0xFFF7C600..0xFFF7C869`) with zero overlap, preserving all Chinese MAIN recipes and locking all four release SFL SHA-256 hashes in `tools/build_release.py`.
- **Bilingual firmware & core app rebuild:** rebuilds zh/en `FSX.ftx1sys` and the 10 built-in platform `.ftx1app` packages in `release/{zh,en}/FTX-1/`.
- **Contract hardening & regression coverage:** updates `docs/CONTRACT-V3*.md` (X3 unfiltered `cat_rpc` forwarding boundary and X1 30,000 ms hard lease clamp), adds zero-initialized unknown-field checks in `impl/contract_checks/verify_v31.py`, and adds the `w2c-fake-defaults` mutation check in `impl/mutation_checks.py`.
- **On-radio filesystem fixes & unified path semantics:**
  - Normalizes mixed-case and `/` / `\` paths to stock `I:\...` via `v3_normalize_path_pair()`.
  - `fs.stat()` reads the RAM size (`FILE* + 0x2C`) for currently open files (fixing on-radio `size=0` reads before `fclose`).
  - `fs.rename()` extracts the leaf filename for same-directory `FAT_RENAME` and uses `FAT_MOVE` (`0x60473914`) across directories (fixing `-7` failures when passing full paths to `FAT_RENAME`).
  - `fs.remove()` refuses currently open files (`FSX_V3_E_BUSY`) and supports removing empty directories via the `fsx_allow_rmdir`-gated hook at `0x6046BF0C` (23 patch sites total) while rejecting non-empty directories.
  - `fs.mkdir()` idempotently returns `FSX_V3_OK` without logging `deny write` when the target already exists as a directory (including `I:\FTX-1\APP`, eliminating spurious startup logs in FT8/JS8), while keeping nonexistent protected dirs and protected files blocked.
- **On-radio post-exit missing text & icons fix:**
  - Suspends `UI/FONT.FXF` at both module exit and shell teardown (`suspend_file()`) so closing app-reopened font handles never leaves a dangling `FILE *` into reused FAT slots or corrupts `.ftx1app` icon reads.
  - Runs `desktop_recover_resources()` before returning to the desktop to validate/recover the font service (`recover_system()` + atlas fallback) and synchronously restore current-page icons.
- **`RATEPROBE` & test-suite alignment:** `apps/rateprobe/` writes to `DATA\RATEPROBE\RATEPROBE.CSV` and `RATEPROBE.LOG`, checks all I/O return codes, surfaces failures on screen, and logs `utc.now_us` / `PMCCNTR` real-time references; `R9Machine`'s FAT model matches stock DISPLAY V01-10 disassembly; `impl/test_verify_pipeline.py` pre-existing `KeyError`s are fixed; and 48 mutation checks (including `w2c-fake-defaults`, `w2d-exit-resource-recovery`, `w2e-mkdir-existing-protected`) pass.
- **Publicized test suite & bilingual documentation:** strips machine-local paths from tests and probes; adds `docs/TESTING*.md`, `docs/ARCHITECTURE*.md`, `docs/DATA-SOURCES*.md`, `docs/DEVELOPER-GUIDE*.md`, and generates `docs/API-REFERENCE*.md` directly from `apps/fsx_v3_api.h`.

---

# Release Notes: FSX v3.0.0

## Features

- The platform and application interfaces use v3. The FXV3 application ABI is `0x0300`, and the minimum platform version is `0x00030000`.
- The launcher registers up to 40 applications. Icons for the current page stay in the 10-slot B1 primary cache. While the desktop is active, FB1 is also borrowed for a secondary icon cache holding up to 40 icons. The secondary cache is invalidated before an app starts, and the memory is handed to the app unchanged, so the app's available memory is unchanged.
- A page turn submits one screen update. Icons that are not ready yet use a blank placeholder; once loaded, only that icon's region is updated. Rapid dial rotation jumps to the final page.
- The bilingual About page shows the platform version, build information, contributor credits, and project status.
- The DISPLAY runtime module and applications load from the SD card. Complete Chinese and English SD-card trees are included.
- Documentation covers the updated animation, paged-font, and application SDK formats.

## Transmit interface

Transmit interface: on-radio link behavior remains to be verified; developers who need transmit should adapt their apps using the [TX API documentation](docs/TX-API_en.md). Transmit features built into FXP applications are unaffected.

## Integrated contributions

- Simplified Chinese support, menu localization, Chinese frequency entry, microphone/APRS customization, and the ATAS CAT fix — By BI7KGD
- CW and FT8 decoding, and the FXP plugin platform — By BD8DIN
- 98–99 MHz fix — By BD7PPA
- SWR scan and four-page bottom-bar customization — By SQ9PD

## Fixes in this release

- Fixed screen flicker when turning pages with the dial (the same page was being submitted more than once).
- Fixed icons briefly showing the default image for about half a second when turning pages or returning from an app.
- Fixed stack overflow and FB2 pool overrun on the app-return path, and the inability to leave an app after a hard BACK hang (a long BACK press forces a return).
- Moved the runtime module and launcher to the SD card to free resident memory and improve app stability.
- Added capability bits and link-state gating to the transmit, audio-ring, and radio-control interfaces.

## Known limitations

See section 9 of `docs/CONTRACT-V3.md`. Known limitations include the absence of MMU app isolation and incomplete pointer validation for some interfaces. The `docs/TX-API_en.md` document describes transmit calls and runtime behavior.

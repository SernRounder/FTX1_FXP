# FSX v3.1.5 Architecture

## Version and evidence levels

This document describes the DISPLAY-side platform architecture and third-party application interface for FSX v3.1.5 (`FSX_V3_PLATFORM_VERSION = 0x00030105`). Both the application ABI and runtime-module ABI are `0x0301`, using in-place sub-tables with trailing `reserved[]` slots (`offsetof(fsx_v3_ctx, sys) == 556`, `offsetof(fsx_v3_ctx, scope) == 784`). [Evidence: `apps/fsx_v3_api.h:FSX_V3_ABI_VERSION/FSX_V3_API_VERSION/FSX_V3_PLATFORM_VERSION`, `fsx_v3_ctx`, static ABI assertions; A]

`[A]` indicates facts directly established from source files, headers, or build manifests; `[B]` indicates offline simulation results; `[I]` indicates inferences or items requiring on-radio validation. Simulation results are never presented as hardware measurements. [Evidence: `impl/TEST_TIERS.md`; B]

## Firmware composition and scope

Layer composition, baseline inputs, and build hashes for MAIN and DISPLAY are documented in [`COMPOSITION_en.md`](../COMPOSITION_en.md) (Chinese: [`COMPOSITION.md`](../COMPOSITION.md)). On MAIN (Renesas RX651), the unified ASCII CAT RPC gateway sits in the C4 dead-code region `0xFFF7C880..0xFFF7D4E4`, strictly disjoint from the relocated Chinese MIC menu block at `0xFFF7C600..0xFFF7C869`. This document focuses on the DISPLAY side (Renesas RZ/A1H, ARM Cortex-A9). [Evidence: `COMPOSITION_en.md`; `release-inputs/vendor/fxp/build_fxp_main.py`; `impl/fsx_tx.h:enum fsx_tx_link_proto`; `apps/fsx_v3_api.h:fsx_v3_dsp_api_t`; A]

## Subsystems and data paths

```text
                         ┌─────────────────────────────────────────┐
 MAIN controller  ◄─────►│ DISPLAY controller / stock UI           │
  E8/F8 + 0x43 serial    │  UART, RSPI2 scope, touch, enc, keys    │
                         └───────┬───────────────┬─────────────────┘
                                 │               │
                  FSX hooks/cache│               │Framebuffers & input events
                                 ▼               ▼
                       ┌──────────────────────────────┐
                       │ FSX shell + FXV3 runtime mod │
                       │ Launcher(40), lifecycle, caps│
                       └──────────────┬───────────────┘
                                      │ ctx API (ABI 0x0301)
                                      ▼
                       ┌──────────────────────────────┐
                       │ Third-party app_main / tasks │
                       └──────────────────────────────┘

 MAIN / RX audio   → DISPLAY audio DMA buffer → FSX RX ring → audio.rx_read()
 DISPLAY RSPI2     → 0x6044500C hook → AD arena 4-slot 800-bin ring → scope.rx_read()
 App PCM TX ring   → FSX TX DMA source hook → DISPLAY DMA → E8/F8 / MAIN
 Unified CAT RPC   → FSX_OP_CAT_REQ (0x0C) chunks → MAIN C4 → 0x43 frames → radio.cat_rpc()
 DSP API table: reserved placeholder (version = 0); direct DSP calls are not implemented.
```

MAIN and DISPLAY communicate via 9-byte E8/F8 command frames and 35-byte `0x43` CAT response frames. FSX maintains the MAIN status cache and exposes the `radio` API (including `get_live_state` and `cat_rpc`). RX audio and RSPI2 spectrum frames are tapped from DISPLAY DMA/RSPI2 callbacks; TX PCM replaces the stock silence buffer only when all safety preconditions hold. [Evidence: `impl/fsx_tx.h:enum fsx_tx_link_proto`; `impl/fsx_tx.c:fsx_on_uart_packet`, `fsx_rx_ring_tap`, `fsx_scope_capture`, `fsx_radio_dma_source`, `cat_rpc`; `apps/fsx_v3_api.h:fsx_v3_dsp_api_t`; A]

The DISPLAY manifest registers **23 patch sites** covering FSX root entry/sleep return, touch/key/FUNC/label/APP-button gates, UART RX/TX and encoder TX/drain fixes, audio tap, TX DMA source (`0x604452B4`) and done (`0x60463DBC`), UART status readback (`0x604C9D00`), RSPI2 scope capture (`0x6044500C`), the gated empty-directory `FAT_REMOVE` hook (`0x6046BF0C`, enabled only while `fsx_allow_rmdir != 0`), and 3 NORTi VFPv3-D32/NEON task-switch hooks (`0x604BF700`, `0x604BF880`, `0x604BF9B4`). The first `0x2B40` bytes and 6 protected boot/recovery ranges remain unchanged. Cold code is split between `.second_payload` and `.second_ext_payload`, staged in A-tail at runtime; both pieces are CRC-checked from `SWAP.BIN` so resident `.stub_payload` retains > 12 KiB headroom. [Evidence: `impl/build_r9.py`; `impl/contract_checks/b2a/verify_b2a.py`; A]

## App switching, icon cache, and teardown

1. The stock DISPLAY root loop branches into FSX, saves context, switches to the B1 stack, verifies and loads both cold-code pieces plus `UI/FSX.ftx1sys` from SD, and protects stock UI regions. Cold metadata v2 binds each piece's size and CRC; the A-tail extension is temporary while FSX runs. [Evidence: `impl/hooks.S:fsx_save_ctx_and_enter`; `impl/fsx.c:load_cold_code`, `fsx_main`, `fsx_main_on_b1_stack`; A]
2. The shell scans `I:\FTX-1\APP` for `.ftx1app` files, sorts case-insensitively, and registers up to 40 entries. Active-page icons live in the 10-slot B1 primary cache; while on the desktop, idle FB1 serves as a secondary cache (up to 40 icons). Page turns present one complete frame; background prefetches read 512 B/step and commit single-cell updates; apps without icons (or failed loads) render the deterministic default icon. [Evidence: `impl/fsx_shell.c:scan_sd_plugins`, `insert_sorted_plugin`, `render_launcher_app_icon`; `impl/fsx_shell_abi.h:MAX_PLUGINS`; A]
3. Before launching an app, the launcher invalidates the FB1 secondary cache, validates headers/CRCs, copies code to B0, clears BSS, and invokes `app_main()`. Worker tasks created via `rtos.task_create()` preserve full VFPv3-D32/NEON context. [Evidence: `impl/fsx_shell.c:launch_v3_plugin_with_anim`, `icon_secondary_invalidate`; `impl/fsx_v3_task.S`; `impl/fsx_v3_module.c:fsx_v3_module_entry`; A]
5. BACK handling: short-press BACK triggers a 200-tick (2.0 s) exit grace in `FSX_V3_BACK_MODE_EXIT` or queues `KEY_BACK` in `FSX_V3_BACK_MODE_KEY`. Long-press BACK stays platform-owned: healthy apps (heartbeat advancing) return to the desktop without rebooting, while hard-hung apps enter emergency TX stop and stock reboot recovery. Receiving BACK stops controlled TX/CW/SWR without closing the RX audio ring. [Evidence: `impl/fsx.c:fsx_key_event`, `fsx_tx_stop_for_back`; A]
6. SWAP keeps its file size, 192 B header, eight-entry region table, and every file offset unchanged. Reserved `entry_id` bits record the mode and saved-region mask. Spectrum/waterfall pages use `lean+scope-band` (`0x303`: lean `0x03` + GR1 band `0x100` + FB2 grid band `0x200`): with B1 and B0, they save 206 rows at y=215..420 from both GR1 and FB2 (329,600 B each). The GR1 history uses region 2's file slot; the static FB2 grid uses region 3's slot. Legacy W11b `0x103` headers remain valid and restore only the GR1 band. Ordinary pages use pure lean (`0x03`); legacy unflagged headers, signature mismatches, and full mode still save every region. Save computes each region CRC and combines them with `crc32_combine`; restore verifies regions and rechecks B0/B1 before handoff. [Evidence: `impl/fsx.c:swap_setup_region_layout`, `swap_header_regions_crc`, `swap_read_region_range`, `swap_finish_restore_on_temp`; A]
7. Lean return disables VDC layers, clears all five framebuffers, and invalidates stock page state. After the stock root loop completes its first frame, the TID 64 sleep-return hook restores the band to both GR1 buffers before reopening the layers. If the GR1 front is not FB1/FB4, a band seek/read fails, or its CRC differs, the platform closes and clears the SWAP handle, logs `W_SWAP_BAND`, discards the history band, and continues layer reopening and exit cleanup without rebooting the radio. Other unrecoverable SWAP checks still use the stock reboot fallback. An entry-signature or screen-state mismatch selects full mode for that entry; redraw timeout also re-enables layers and is logged. Entry and exit timing lines are written to `FSX.LOG` at SWAP-safe points. [Evidence: `impl/fsx.c:swap_lean_runtime_ok`, `swap_finish_restore_on_temp`, `swap_restore_scope_band_after_frame`, `fsx_root_redraw_progress`, `append_swap_timing`; A]

## Memory layout

Static layout for v3.1.5; apps must query `mem.regions()` and `mem.lease()` at runtime instead of hardcoding free ranges. [Evidence: `impl/fsx.c:api_mem_regions`; `impl/fsx_v3_module.c:api_mem_lease`; A]

| Region | Address / size | Purpose and bounds |
|---|---|---|
| B0 app area | `0x607E8B40`, `0xC0000` B (768 KiB) | FXV3 load span; offscreen canvas starts at `0x607ED340` (+18 KiB). Apps needing the full canvas must keep code+BSS below `0x607ED340`. [Evidence: `impl/fsx_api.h:FXA_LOAD_ADDR/FXA_MAX_SIZE/FXA_OFFSCREEN_B0_ADDR/FXA_OFFSCREEN_B0_MAX`; A] |
| B1 | From `0x608C478C`, 384 KiB | 10-slot icon primary cache (120 KiB), font workspace (64 KiB: `0x608E278C–0x608F278C`), staging pool (`0x608F278C–0x60904780`, 73,716 B), 96 KiB module slot (`0x60904780–0x6091C780`), and 32 KiB FSX stack (`0x6091C780–0x60924780`). [Evidence: `impl/fsx_shell_abi.h:B1_START/B1_POOL_START/FSX_STACK_BOTTOM/FSX_STACK_TOP`; `impl/fsx_v3_format.h:FSX_V3_MODULE_LOAD_ADDR/FSX_V3_MODULE_SLOT_BYTES`; A] |
| A tail | From `0x609EBE30`, 82,368 B pool | Full mode backs up the original contents before temporary code staging and restores them after the exit animation. Lean does not save A-tail to SWAP; the leading portion temporarily carries cold extension code while FSX runs. The final 16 B at `0x609FFFF0` remain a canary. [Evidence: `impl/fsx.c:A_TAIL_START/A_TAIL_SIZE/A_TAIL_SWAP_SIZE`, `swap_presave_a_tail`; A] |
| FB0 | `0x60000000–0x600BB800` | 800×480 RGB565 framebuffer (768,000 B). [Evidence: `impl/fsx_shell_abi.h:FB0_ADDR/FB_BYTES`; A] |
| FB1 | `0x600BB800–0x60177000` | Used as 40-slot secondary icon cache only on desktop; invalidated and handed to apps (768,000 B pool) on launch. [Evidence: `impl/fsx_shell_abi.h:FB1_ADDR`; `impl/fsx_shell.c:icon_secondary_invalidate`; `impl/fsx.c:api_mem_regions`; A] |
| FB2 | `0x60177000–0x60232800` | Leading 28,800 B capture toast save area, 626,560 B leasable pool, and `AD` audio/scope DMA arena `0x60217000–0x60232700` (112,384 B) with 256 B trailing gap. [Evidence: `impl/fsx_shell_abi.h:FB2_ADDR/CAPTURE_TOAST_SAVE_BYTES`; `impl/fsx.c:api_mem_regions`; `impl/fsx_tx.h:FSX_AD_BASE/FSX_AD_END/FSX_AD_BYTES`; A] |
| FB3 | `0x60232800–0x602EE000` | 800×480 RGB565 framebuffer (768,000 B). [Evidence: `impl/fsx_shell_abi.h:FB3_ADDR`; A] |
| FB4 | `0x602EE000–0x603AA800` | 800×480 display buffer; available as ~768,000 B pool when layer rules allow. [Evidence: `impl/fsx_shell_abi.h:FB4_ADDR`; `impl/fsx.c:api_mem_regions`; A] |

## Tasks, clock, and sync primitives

`app_main()` runs on the foreground task (NORTi priority 6); up to 4 background tasks may be created at priorities 4–8 with caller-managed writable stacks (B0 static stacks are allowed; `mem.lease()` is optional). Apps must provide executable entries and keep non-overlapping stacks alive until each task exits. System ticks run at 100 Hz (10 ms/tick). Four semaphore slots (`cre_sem`/`del_sem` on demand) and four lazily-reused event-flag slots (`kernel_flg_ids[4]`) are gated behind `FSX_V3_CAP_RTOS_SYNC` and 8 verified NORTi ROM prologues. [Evidence: `impl/fsx_v3_module.c:fsx_v3_module_entry`, `api_task_create`, `check_sync_rom_signatures`; `impl/fsx_shell_abi.h:PMCCNTR_TICK_HZ`; `impl/fsx_v3_rom_signatures.json`; A]

## SD layout and 2-file quota

Apps live in `I:\FTX-1\APP`, logs in `I:\FTX-1\APP\FSX.LOG`, UI files in `I:\FTX-1\APP\UI`, and SWAP in `I:\FTX-1\APP\SWAP.BIN`. All FS APIs normalize paths via `v3_normalize_path_pair()`, rejecting traversal, non-`I:` drives, malformed paths, and overlong paths; the plugin API does not block writes to system paths, so apps must preserve system resources. `mkdir` on an existing directory returns `FSX_V3_OK`; `stat` reads `FILE* + 0x2C` from RAM for open files; `rename` handles same-directory (`FAT_RENAME`) and cross-directory (`FAT_MOVE @ 0x60473914`); and `remove` rejects open files and supports empty-directory deletion via the gated hook at `0x6046BF0C`. Because stock MiSPO NORTi FAT allows at most 2 open handles, opening a 2nd app file lazily closes `UI/FONT.FXF` (retaining RAM index and glyph LRU cache) and reopens it when concurrent open handles drop below 2; app exit suspends `FONT.FXF` and `recover_system()` verifies it before returning to the desktop. [Evidence: `impl/fsx_v3_module.c:v3_normalize_path_pair/api_fs_open/api_fs_stat/api_fs_remove`; `impl/fsx.c:api_sd_rename/api_sd_rmdir`; `impl/fsx_v3_font.c`; A]

## Hardware boundaries

- **Direct DSP interface**: `ctx->dsp` has `version = 0` and exposes no callable operations. [Evidence: `apps/fsx_v3_api.h:fsx_v3_dsp_api_t`; A]
- **UART baud rate and hardware latencies**: Defined at hardware/stock level and require on-radio measurement. [Evidence: `impl/fsx_tx.h:enum fsx_tx_link_proto`; I]

# FSX v3 Platform Contract (CONTRACT-V3)

- **Platform version:** `FSX_V3_PLATFORM_VERSION = 0x00030106` (FSX v3.1.6l, ABI `0x0301`; the patch suffix is not encoded in the u32 field).
- **Applicable baseline:** FSX v3.1.6l release sources (platform source, application SDK headers, and registered tests).
- **Evidence levels:** `[A]` is directly established by source, headers, static assertions, or build manifests; `[B]` is corroborated by source and platform simulation tests; `[I]` is an inference from code boundaries or an item not yet confirmed on hardware.
- **Status meanings:** **Implemented** means the current baseline contains an implementation for the stated guarantee; **Partially implemented** means this document identifies a boundary or execution gap; **Not implemented** means the interface or feature is currently unavailable. A platform simulation test passing does not constitute hardware validation.
- **General app requirements:** Apps must check compatibility using `abi_version`, `platform_version`, capability bits, and each interface table's `struct_size` / `version`. They must not depend on memory layouts marked as implementation details or pass invalid pointers to platform interfaces.
- **Test names:** Test names below are from `impl/TEST_TIERS.md` and `impl/run_tests.py`; contract-check scripts are shown as repository-relative paths.

---

## FSU1 | Web file-channel contract (v3.1.6l)

- The web client executes writes, installs, and deletes directly without radio-screen confirmation (2026-12-24 user decision). The `HELLO` confirmation-required field at payload offset 10 is `0`; FSU1 framing, ABI `0x0301`, and the `CAPS` firmware-write flag remain unchanged, with no new capability bit. The platform version remains `0x00030106`; About and the build variant carry patch suffix `l`.
- Writable and deletable paths are limited to `FTX-1/APP/*.ftx1app` and `FTX-1/APP/DATA/**`. `APP/UI/`, including platform files such as `FSX.ftx1sys` and `FONT.FXF`, plus `SWAP.BIN`, `FSX.LOG`, `BUILD.ID`, OTA staging, `.PART`, and `.TMP` files cannot be overwritten or deleted. A same-name App upload returns `FSU_BUSY(4)` and does not overwrite. Install and delete return `FSU_BUSY(4)` while an App runs.
- Successful App-package deletion requests a desktop rescan of registrations and icon caches. An active FSU session expires after 60 seconds idle; requests using the old session return `FSU_BAD_SESSION(3)`, and clients must issue `HELLO` + `OPEN` again. Valid requests in a session refresh its idle timer.
- **Status: Implemented.** `impl/fsu_service_core.c` enforces FSU paths and package checks; `impl/fsu_host.c` and `impl/fsx_shell.c` implement filesystem callbacks and desktop rescans. Passing offline FSU/Unicorn regressions does not replace hardware verification.

## M | Memory contract

### M1: Application load region

- The platform loads v3 apps at fixed B0 address `0x607E8B40`; code plus BSS may total at most `786,432 B` (768 KiB). The entry point must be inside the code range. The platform checks the package header, code CRC, and bounds, clears BSS, and synchronizes instruction/data caches. SWAP restores the original region after the app exits. [A]
- Apps must be linked at this address with `FSX_V3_APP_FLAG_FIXED_LOAD` set and must not use relocations. They must stay within the limit and keep the entry point inside the code range.
- **Status: Implemented.** Evidence: `FSX_V3_APP_LOAD_ADDR` / `FSX_V3_APP_MAX_BYTES` in `impl/fsx_v3_format.h`; `launch_v3_plugin_with_anim()` in `impl/fsx_shell.c`; `v3_app_header_valid()` in `impl/fsx_v3_module.c`.
- **Verification:** `test_v3.V3FormatTests.test_bss_may_fill_b0_exactly_but_may_not_overflow`; `test_fsx_r9.FSXR9FullTests.test_17_v3_demo_launch_present_and_return`. [B]

### M2: B0 off-screen canvas

- When code plus BSS is no larger than `18,432 B`, `gfx.canvas_acquire()` may return an 800×480 RGB565 off-screen canvas; larger apps receive `NULL`. After a successful acquire, `gfx.present(y, height)` copies the specified rows to the display backbuffer and submits them. [A]
- Apps must not access the canvas address if `canvas_acquire()` returns `NULL`; they should use `gfx.backbuffer()` and supported drawing operations instead.
- **Implementation gap:** With larger apps, `api_mem_regions()` in `impl/fsx.c` may omit the remaining B0 region outside the canvas. Therefore, `mem.regions()` does not guarantee that this remaining area is available. [A]
- **Status: Partially implemented.** Evidence: `FXA_OFFSCREEN_B0_ADDR` / `FXA_OFFSCREEN_B0_MAX` in `impl/fsx_api.h`; `api_gfx_canvas()` in `impl/fsx_v3_module.c`; `api_mem_regions()` in `impl/fsx.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_62_mem_regions_excludes_active_b0_offscreen_canvas`; `test_fsx_r9.FSXR9FullTests.test_70_large_plugin_power_notice_never_writes_b0_canvas`. [B]

### M3: Display buffers and app-leasable regions

- The display uses 800×480 RGB565 double buffering. The current front buffer is not exposed through the app memory interface; `gfx.backbuffer()` provides the backbuffer. When available, inactive FB1, FB4, and the FB2 safe pool can be queried through `mem.regions()` and leased according to the interface flags. [A]
- Apps must determine addresses using `gfx.backbuffer()`, `mem.regions()`, and successful `mem.lease()` results; they must not hard-code framebuffer addresses.
- **Status: Implemented.** Evidence: `api_get_back_fb()` and `api_mem_regions()` in `impl/fsx.c`; `api_mem_lease()` in `impl/fsx_v3_module.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_20_r5_pool_alloc_excludes_stack_font_atlas_b2_and_fb2`; `test_fsx_r9.FSXR9FullTests.test_62_mem_regions_excludes_active_b0_offscreen_canvas`. [B]

### M4: Memory pools, runtime-module slot, and capacity

- The five queryable app pools are the B1 staging region, A tail, FB1, FB4, and FB2 safe pool. When unallocated and enabled, their capacities are **73,716 B, 82,368 B, 768,000 B, 768,000 B, and 626,560 B**, respectively, for a total of **2,318,644 B**. This includes 156,084 B of cacheable memory and 2,162,560 B of framebuffer pools. Availability during runtime depends on SWAP, animation, and display state; apps must use the values returned by `mem.regions()` / `mem.pool_avail()`. [A]
- The runtime-module slot in B1 is **96 KiB**, from `0x60904780` up to the bottom of the FSX main stack; the B1 staging region ends at the start of this slot. Apps must not depend on fixed pool capacities or addresses.
- `mem.pool_alloc()` is monotonic, while `mem.lease()` has an independent lease table. Current `pool_alloc()` does not check active leases, so mixing both allocators within the same pool segment can cause overlap. [A]
- **Status: Partially implemented.** Evidence: `FSX_V3_MODULE_SLOT_BYTES` in `impl/fsx_v3_format.h`; B1 layout constants in `impl/fsx_shell_abi.h`; `pool_reset()` / `api_pool_alloc()` in `impl/fsx.c`; `api_mem_lease()` in `impl/fsx_v3_module.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_68_v3_module_reservation_is_excluded_from_b1_pool_and_mem_regions`; `test_contract_probes.ContractProbeTests.test_contract_R4_lease_release_invalidates_token`; `test_contract_probes.ContractProbeTests.test_contract_R5_pool_exhaustion_returns_null_and_recovers_on_exit`. [B]

### M5: FB2 reserved regions

- The FB2 pool covers only `0x6017E080` through `0x60217000`, a total of **626,560 B**. The first **28,800 B** are reserved to restore screenshot prompts; the final **112,640 B** are reserved for audio DMA and safety margin. These ranges must not be returned by `mem.regions()`, `mem.lease()`, or `mem.pool_alloc()`. [A]
- Apps must not read or write either reserved region. Compile-time size assertions in `fsx_tx.h` constrain the actual audio DMA structure size; the FB2 tail reservation defines its region boundary.
- **Status: Implemented.** Evidence: `FB2_POOL_ADDR` / `FB2_POOL_BYTES` in `impl/fsx.c`; `FSX_AD_BASE` / `FSX_AD_END` and size assertions in `impl/fsx_tx.h`.
- **Verification:** `test_batch1_regressions.Batch1RegressionTests.test_contract_M5_fb2_excludes_audio_dma_region`; `impl/contract_checks/verify_02_fb2_bounds.py`. [B]

### M6: System memory and pointer arguments

- Platform regions such as system code, kernel state, the module slot, font workspace, FSX stack, canaries, and audio DMA are not app allocation pools. `mem.regions()` explicitly splits out and excludes regions such as the module slot. [A]
- `v3_ptr_valid()` rejects null pointers and zero lengths only. It does not check address ranges, mappings, access permissions, or reserved regions. String arguments still require a nonempty string with a NUL terminator within the documented limit. Apps and the platform share an address space without MMU isolation. [A]
- **App obligation:** Supply accessible pointers with sufficient capacity and keep buffers valid for the full operation. Native apps must honor the memory-region and device-use contracts; the platform does not provide pointer isolation. [A]
- **Status: Implemented as basic argument validation; address isolation is not provided.** Evidence: `v3_ptr_valid()` / `v3_cstr_valid()` in `impl/fsx_v3_module.c`; `list_regions_unlocked()` reports allocation regions but does not gate pointers. [A]
- **Verification:** Null/zero argument checks are covered by the interface-specific contract tests, including `test_batch1_regressions.Batch1RegressionTests.test_contract_A8_audio_null_and_overflow_are_rejected`. [B]

### M7: Stack and pool canaries

- The platform maintains canaries at the bottom of the FSX main stack and the end of the A-tail pool, and exposes `sys.check_canary()`. If a checked canary has been overwritten, it returns failure and the desktop shows a stack/pool error notice. [A]
- Canaries do not currently cover every memory boundary. The module slot, B1 staging, font workspace, each v3 task stack, and SWAP header-shadow CRC are still not fully covered. Canary damage is not guaranteed to produce an automatic log or app recovery. [A]
- **Status: Partially implemented.** Evidence: `check_stack_canary()` / `check_pool_canary()` / `api_check_canary()` in `impl/fsx.c`.
- **Verification:** `test_batch1_regressions.Batch1RegressionTests.test_contract_M7_restore_stack_guard_zone`; `test_fsx_r9.FSXR9FullTests.test_04_r4_stack_canary_and_high_water`. [B]

### M8: App limit and desktop icon caches

- The desktop registers at most **40** apps, sorted by filename. Excess apps are ignored and recorded as `E_APP_LIMIT`. Each app table entry is 128 B. Scanning reads package-header metadata and does not decode icons. [A]
- The resident B1 primary icon cache remains at **10 slots**, 12 KiB each. While the desktop is visible and no app is running, a secondary cache borrows FB1 and holds up to **40 × 12 KiB = 491,520 B**. Before an app starts, all secondary-cache valid bits are cleared and FB1 is handed to the app under the original memory-pool rules; the secondary cache must not be treated as valid app data while the app runs. Icons may be prefetched in the background after returning to the desktop. [A]
- **Status: Implemented.** Evidence: `MAX_PLUGINS` / `ICON_CACHE_SLOTS` in `impl/fsx_shell_abi.h`; `plugin_entry_t`, `icon_secondary_invalidate()`, `launch_v3_plugin_with_anim()`, and `icon_prefetch_step()` in `impl/fsx_shell.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_63_u2_scan_limits_sorting_and_header_only_reads`; `test_fsx_r9.FSXR9FullTests.test_71_u3_secondary_cache_serves_11_and_40_app_page_roundtrips`; `test_fsx_r9.FSXR9FullTests.test_73_u3_app_pool_handoff_invalidates_secondary_and_keeps_primary`; `test_fsx_r9.FSXR9FullTests.test_78_t6_real_launch_clears_secondary_cache_and_restores_page_images`. [B]

---

## R | Resource contract

### R1: File and directory handles

- An app may have up to **two files** and **four directories** open concurrently. File/directory handles carry generation tags; stale handles or repeated closes are rejected. The platform closes residual handles when an app returns. Stock MiSPO NORTi FAT allows two concurrent file handles; when an app opens a second concurrent file, the runtime temporarily suspends the `UI/FONT.FXF` handle (retaining its RAM index and glyph LRU cache) and reopens it on demand once open app files drop below 2 and a glyph cache miss occurs (misses while 2 app files are open degrade gracefully to `FTX_GLYPH_UNAVAILABLE` per F2). On app exit, the platform suspends `UI/FONT.FXF` at both module return (`fsx_v3_module_entry`) and shell teardown (`finish_plugin_exit_prepare()`), then validates/recovers the system font and current-page icons (`desktop_recover_resources()`) before returning to the desktop so closing app handles never leaves a dangling slot pointer. `stat()` reads the RAM `FILE* + 0x2C` size for currently open files and traverses directory entries without consuming a file handle otherwise. [A]
- Apps should close handles promptly and release all open files and directories before exit.
- **Status: Implemented.** Evidence: `V3_MAX_FILES` / `V3_MAX_DIRS`, `api_fs_open()` / `api_fs_stat()` / `close_all_files()` / `close_all_dirs()` in `impl/fsx_v3_module.c`, `fsx_v3_font_suspend_file_locked()` / `font_recover_system()` in `impl/fsx_v3_font.c`, and `finish_plugin_exit_prepare()` / `desktop_recover_resources()` in `impl/fsx_shell.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_53_abi_v4_sd_fat_wrappers_read_write_seek_dir`; `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v3_loader_closes_app_file_and_enforces_one_file_quota_with_error`; `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v31_exit_without_close_recovers_font_and_icons`. [B]

### R2: Background tasks

- At most four background tasks may run concurrently. Each task must provide a non-null entry and caller-managed writable stack of at least 2,048 B aligned to 8 bytes; a `mem.lease()` allocation is not required, and B0 static stacks are allowed. The app is responsible for an executable entry, stack lifetime, and non-overlap with other active stacks. Priorities are restricted to 4 through 8. On app return, the platform requests all tasks to stop and waits up to 5,000 ms; a timeout enters the platform reboot fallback. The three-point NORTi context-switch hook (`0x604BF700`/`0x604BF880`/`0x604BF9B4`) saves and restores full VFPv3-D32/NEON (`d0-d31` + `fpscr`) context. [A]
- Apps should check `task_should_stop()` periodically and stop background work before exit; keep each stack alive until its task exits.
- **Status: Implemented** (NORTi scheduling on an actual device still requires hardware confirmation `[I]`). Evidence: `V3_MAX_TASKS` / `V3_TASK_JOIN_MS`, `api_task_create()` / `api_task_wait()` in `impl/fsx_v3_module.c`, and VFP context switching in `impl/fsx_v3_task.S` and `impl/hooks.S`.
- **Verification:** `test_contract_probes.ContractProbeTests.test_contract_R2_four_task_capacity_and_reuse_after_exit`; `test_v3_runtime.V3RuntimeTests.test_static_b0_task_stack_and_live_timeout_fallback`. [B]

### R3: Resource locks and synchronization

- The platform uses resident synchronization objects to protect shared resource tables and the shared font cache. After verifying all 13 NORTi task, semaphore, and event-flag ROM prologues, V3.0.1 exposes 4-slot generation-tagged semaphores (`sem_create`/`delete`/`wait`/`signal`) and 4-slot event flags (`flg_create`/`delete`/`set`/`clear`/`wait`, reusing platform-held `kernel_flg_ids[4]`) via `FSX_V3_CAP_RTOS_SYNC` (bit 19). All app-owned sync objects are cleaned up after the background-task join barrier. If NORTi service signatures do not match, task and sync capabilities are disabled. [A]
- Apps must not bypass the SDK to acquire stock-kernel synchronization objects.
- **Status: Implemented.** Evidence: `resource_lock()` / `resource_unlock()`, `v3_rom_tasks_compatible()` / `v3_rom_flg_compatible()`, `api_rtos_sem_*()` / `api_rtos_flg_*()`, and `cleanup_all_sync_objects()` in `impl/fsx_v3_module.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_19_r5_radio_state_15_opcode_gate_blocks_0x43`; `test_fsx_r9.FSXR9FullTests.test_69_r14_slow_sd_block_cost_above_frame_budget_still_progresses`. [B]

### R4: Memory leases

- At most 16 leases may be active concurrently. Invalid region or size, insufficient space, lack of lease slots, stale tokens, and releasing a lease that overlaps an active task stack return corresponding errors. The platform reclaims the lease table when the app exits. Task stacks may be caller-managed and do not have to use a lease. [A]
- **Status: Implemented.** Evidence: `V3_MAX_LEASES`, `api_mem_lease()` / `api_mem_release()` / `lease_find()` in `impl/fsx_v3_module.c`.
- **Verification:** `test_contract_probes.ContractProbeTests.test_contract_R4_lease_release_invalidates_token`; `test_contract_probes.ContractProbeTests.test_contract_R2_four_task_capacity_and_reuse_after_exit`. [B]

### R5: Pool allocation and exit reclamation

- `mem.pool_alloc()` allocates monotonically from currently enabled pool segments, and `mem.pool_avail()` reports the remaining total. Zero-byte requests or requests without enough contiguous space return a null pointer. The platform resets pool state and related app resources at app-entry/exit boundaries. [A]
- Pool blocks cannot be freed individually; use `mem.lease()` / `mem.release()` when an independently releasable block is needed. Do not interleave pool allocation and leases within one segment because the current implementation does not check overlap between the two allocators (see M4).
- **Status: Implemented** (pool boundaries and exit reset are covered; the allocator-mixing gap is described in M4). Evidence: `pool_reset()` / `api_pool_alloc()` in `impl/fsx.c`; lease table in `impl/fsx_v3_module.c`.
- **Verification:** `test_contract_probes.ContractProbeTests.test_contract_R5_pool_exhaustion_returns_null_and_recovers_on_exit`; `test_fsx_r9.FSXR9FullTests.test_20_r5_pool_alloc_excludes_stack_font_atlas_b2_and_fb2`. [B]

---

## P | Application package contract

### P1: Scanning, format classification, and app limit

- The desktop scans `.ftx1app` packages in `FTX-1/APP` and accepts `FXV3`. Legacy or unknown magic values do not launch, and the desktop displays the rejection reason. If scanning finds more than 40 valid apps, it keeps the first 40 in sorted order, reports the number ignored, and records `E_APP_LIMIT`. [A]
- Scanning reads only package-header metadata; icon data is read when needed for display. Rejection information for ordinary bad packages appears during scanning, but not every reason is guaranteed to be written to the log. App launch failures are logged. [A]
- **Status: Partially implemented** (the app limit and `E_APP_LIMIT` are implemented; not every scan rejection is persisted to the log). Evidence: `scan_sd_plugins()` / `insert_sorted_plugin()` / `set_reject_reason_ex()` in `impl/fsx_shell.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_63_u2_scan_limits_sorting_and_header_only_reads`; `test_batch1_regressions.Batch1RegressionTests.test_contract_P1_launch_magic_rejection_is_logged`. [B]

### P2: FXV3 header and capability gating

- The header is a 272 B little-endian structure, format version 2, ABI `0x0301`. The fixed-load flag is required, and the minimum platform version must not exceed `0x00030105` (packages targeting earlier floors such as `0x00030001` or `0x00030000` remain compatible). The platform validates header CRC, flags, address, capabilities, language fields, reserved fields, and related offsets; an invalid package does not enter `app_main()`. [A]
- Header metadata is used first for scanning; the full compatibility check occurs at app load. The current loader first stages code in B0, after which the runtime module rejects invalid packages. Thus, rejection before execution is guaranteed; rejection before copying is not. [A]
- **Status: Implemented** (execution is gated; preflight before copying to B0 is not guaranteed). Evidence: format constants in `impl/fsx_v3_format.h`; `v3_app_header_valid()` in `impl/fsx_v3_module.c`.
- **Verification:** `test_v3.V3FormatTests.test_bad_magic_and_header_crc_rejected`; `test_v3.V3FormatTests.test_oversize_and_unsupported_capability_rejected`; `test_v3.V3FormatTests.test_fixed_load_flag_is_required`. [B]

### P3: Payload, size, BSS, and entry point

- Payload CRC, package file ranges, combined code/BSS limit, entry offset, and overlapping sections are checked. An app with a bad code CRC or out-of-bounds BSS does not execute. Valid BSS is zeroed before entry. [A]
- **Status: Implemented.** Evidence: `validate_v3_app_header()` / `launch_v3_plugin_with_anim()` in `impl/fsx_shell.c`; `v3_app_header_valid()` in `impl/fsx_v3_module.c`.
- **Verification:** `test_v3.V3FormatTests.test_valid_app_header_and_payload`; `test_v3.V3FormatTests.test_bad_payload_crc_rejected`; `test_v3.V3FormatTests.test_bss_may_fill_b0_exactly_but_may_not_overflow`. [B]

### P4: Icons, supplemental fonts, and bilingual metadata

- Packages contain Chinese and English names, descriptions, a language bitmap, and an optional icon. Icons with incorrect dimensions/format or CRC are not treated as valid. Optional fonts are checked for size, bounds, and CRC; oversized or corrupted fonts are rejected when mounted. [A]
- **Status: Implemented.** Evidence: `fsx_v3_app_header_t` in `impl/fsx_v3_format.h`; `scan_v3_plugin_metadata()` in `impl/fsx_shell.c`; supplemental-font loading in `impl/fsx_v3_font.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_29_r6_reject_corrupt_icon_bad_header_and_oversize`; `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v3_supplement_font_in_memory_and_oversize_rejected`; `test_font_runtime.FontRuntimeTests.test_app_supplement_mount_lookup_and_unmount`. [B]

---

## T | Timing and exit contract

### T1: Yielding and cooperative exit

- `time.delay_ticks()` yields the current task, and platform time advances in 10 ms ticks. `gfx.present()` and the platform main loop also advance scheduling and state updates. [A]
- During continuous work, apps should yield periodically and check `sys.exit_requested()` / `input.back_pending()`. They should stop work and return promptly after an exit request.
- **Status: Implemented.** Evidence: `api_task_wait()` / `populate_context()` in `impl/fsx_v3_module.c`; `api_get_uptime_ticks()` in `impl/fsx.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo`; `test_fsx_r9.FSXR9FullTests.test_69_r14_slow_sd_block_cost_above_frame_budget_still_progresses`. [B]

### T2: BACK notification and soft-hang grace period

- Under the default mode (`FSX_V3_BACK_MODE_EXIT = 0`), a short BACK press sets the exit-pending flag; calling `input.set_back_mode(FSX_V3_BACK_MODE_KEY)` delivers short `KEY_BACK` presses to the app key ring, while long BACK always remains reserved for forced platform exit. The platform gives the app **200 ticks (about 2.0 s)** to clean up; if a v3 app does not return within the grace period, it triggers the reboot fallback. `back_mode = 0` is reset automatically on app entry and exit. [A]
- After an exit request, apps should stop background tasks, end audio/spectrum capture, close files/directories, release leases, and return. Do not rely on the platform preserving the current session if BACK is ignored.
- **Status: Implemented.** Evidence: `fsx_key_event()` / `check_back_force_reenter()` and `BACK_GRACE_TICKS = 200u` in `impl/fsx.c`; `api_input_set_back_mode()` in `impl/fsx_v3_module.c`.
- **Verification:** `test_batch1_regressions.Batch1RegressionTests.test_contract_T3_back_grace_and_hard_hang_paths`; `test_v31_contract.V31ControlledTransmitTests.test_v31_back_soft_hang_has_stop_barrier`. [B]

### T3: Hard hang and long BACK press

- If the app does not advance the platform heartbeat, a long BACK press uses the independent key-event path to log a fatal error, immediately stop controlled transmit, and return to the radio through the stock reboot entry point. [A]
- **Status: Implemented** (reliable preemption by the key task on target hardware still requires confirmation `[I]`). Evidence: `fsx_key_event()` / `reboot_after_plugin_hang()` in `impl/fsx.c`.
- **Verification:** `test_batch1_regressions.Batch1RegressionTests.test_contract_T3_back_hard_hang_reboots`; `impl/contract_checks/verify_07_back_hard_hang.py`. [B]

### T4: Background-task exit barrier

- After `app_main()` returns, the platform requests all background tasks to stop and waits up to **5,000 ms**. A timeout enters the reboot fallback to avoid reclaiming a stack or app code still in use. [A]
- **Status: Implemented.** Evidence: `V3_TASK_JOIN_MS`, `api_task_wait()`, and `fsx_v3_module_entry()` in `impl/fsx_v3_module.c`.
- **Verification:** `test_v3_runtime.V3RuntimeTests.test_static_b0_task_stack_and_live_timeout_fallback`. [B]

### T5: Time and RTC

- `uptime_ticks()` returns the 10 ms tick count while FSX is running; `pmccntr_read()` provides CPU cycle counts; `timezone_index()` returns the radio's time-zone index. Currently `rtc_bcd()` returns 0 and does not write to its output buffer. [A]
- Apps must not treat the output of `rtc_bcd()` as a valid date/time.
- **Status: Implemented.** Evidence: `api_get_uptime_ticks()` / `api_get_rtc_bcd()` / `api_get_tz_index()` in `impl/fsx.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo`. [B]

---

## A | Interface contract

### A1: `gfx` drawing interface and desktop paging

- `gfx` provides canvas acquisition, drawing, backbuffer access, present, and screenshot operations. `present()` returns an error for zero height or a region beyond the screen. Apps must draw only to a valid canvas, backbuffer, or leased framebuffer. [A]
- A desktop page turn must submit the complete new page once; missing icons first use a blank placeholder. A page turn calls present only once. Rapid dial input may be coalesced to the final page. Background icon loading updates only that icon cell; it must not submit a blank full page or an intermediate frame first. [B]
- Some interfaces do not yet fully validate app range and capacity for `fb`, image-source, or text pointers. Apps remain responsible for valid addresses, strides, buffer capacity, and NUL termination. [A]
- **Status: Partially implemented.** Evidence: `api_gfx_canvas()` / `api_gfx_present()` in `impl/fsx_v3_module.c`; `render_and_present_launcher()` / `render_and_present_launcher_icon()` in `impl/fsx_shell.c`.
- **Verification:** Desktop behavior is covered by `test_fsx_r9.FSXR9FullTests.test_75_u4_11_and_40_app_page_flip_presents_one_complete_frame`, `test_fsx_r9.FSXR9FullTests.test_76_u4_fast_func_dial_delta_presents_only_the_last_page`, and `test_fsx_r9.FSXR9FullTests.test_77_u4_background_icon_refill_changes_only_its_grid_cell`. [B]

### A2: `fs` file interface

- The file interface provides open, read/write, seek, tell (`tell`), close, directory iteration, and `mkdir`/`remove`/`rename`/`stat`. All paths are normalized to `I:\...` via `v3_normalize_path_pair()` before calling stock FAT; stale handles, invalid parameters, an unmounted SD card, and exceeding the concurrent-file quota return errors. An app may have at most **two files** (via lazy `FONT.FXF` release) and **four directories** open concurrently; `stat()` reads `FILE* + 0x2C` from RAM for open files and uses directory traversal without consuming a file handle otherwise. [A]
- Paths are normalized to the `I:` drive and checked for format, root boundary, and length; path traversal and malformed paths are rejected. The plugin API does not apply a protected-system-path write denylist, so apps are responsible for preserving UI resources, SWAP, build metadata, and other system files. `fs.mkdir()` is idempotent for an existing directory; `fs.rename()` uses `FAT_RENAME` within a directory and `FAT_MOVE` (`0x60473914`) across directories, and refuses an open source file; `fs.remove()` refuses an open file (`FSX_V3_E_BUSY`) and removes empty directories through the gated hook at `0x6046BF0C`. Reads/writes and handle close check SD and lower-level I/O status. The app must provide accessible buffers with sufficient capacity. [A]
- **Status: Partially implemented.** Evidence: `v3_normalize_path_pair()` / `api_fs_open()` / `api_fs_read()` / `api_fs_write()` / `api_fs_readdir()` / `api_fs_mkdir()` / `api_fs_remove()` / `api_fs_rename()` / `api_fs_stat()` / `api_fs_tell()` in `impl/fsx_v3_module.c`, `api_sd_rename()` / `api_sd_rmdir()` in `impl/fsx.c`, and `fsx_fat_remove_dir_hook` in `impl/hooks.S`.
- **Verification:** Path normalization and UI-file writes are covered by `test_batch1_regressions.Batch1RegressionTests.test_contract_A2_path_normalization_and_ui_write`; existing-directory behavior by `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_w2e_mkdir_existing_dir_is_idempotent`; SD file services and `stat`/`rename`/`remove`/`rmdir` semantics by `test_fsx_r9.FSXR9FullTests.test_53_abi_v4_sd_fat_wrappers_read_write_seek_dir` and `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v31_v31test_files_page_sequence_and_normalization`. [B]

### A3: `input` interface

- The input group provides touch, key state/events, key events, encoder deltas, encoder claims, BACK state, touch diagnostics, and V3.0.1's `set_back_mode()`, `set_key_passthrough()`, and `beep()`. Invalid encoder indices are handled as safe empty values. `KEY_POWER`, long `KEY_BACK`, and long `KEY_SDX` remain permanently reserved by the platform and cannot be passed through; `back_mode` and `key_passthrough_mask` reset automatically on app entry and exit. [A]
- Null output pointers are handled per function; non-null invalid addresses are not covered by a unified pointer allowlist. Apps must provide valid writable buffers for all non-null outputs. [A]
- **Status: Partially implemented.** Evidence: `populate_context()` in `impl/fsx_v3_module.c` and input-service functions in `impl/fsx.c`.
- **Verification:** Input events are covered by `test_fsx_r9.FSXR9FullTests.test_46_t8_3_key_event_ring_and_pop_key_event`. [B]

### A4: `time` interface

- The time group provides cycle counts, uptime, delay, RTC BCD, and time-zone index. RTC BCD is currently unavailable: it returns 0 and does not write output. [A]
- Apps must treat an RTC call returning 0 as unavailable time data.
- **Status: Implemented.** Evidence: `populate_context()` in `impl/fsx_v3_module.c` and time-service functions in `impl/fsx.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo`. [B]

### A5: `mem` interface

- The memory group provides region enumeration, leases, release, pool allocation, and available-space queries. Lease alignment must be a power of two no greater than 4,096; alignments below 4 are raised by the implementation. Invalid indices, out-of-range addresses, an active backbuffer, code memory, and stale tokens are rejected. [A]
- Output pointers to `regions()` / `lease()` do not receive complete address/capacity validation. `pool_alloc()` and `lease()` also lack cross-allocator conflict detection. Apps must check return codes and null pointers and follow M4. [A]
- **Status: Partially implemented.** Evidence: `api_mem_regions()` / `api_mem_lease()` / `api_mem_release()` in `impl/fsx_v3_module.c`; `api_pool_alloc()` in `impl/fsx.c`.
- **Verification:** Lease/exhaustion behavior is covered by `test_contract_probes.ContractProbeTests.test_contract_R4_lease_release_invalidates_token` and `test_contract_probes.ContractProbeTests.test_contract_R5_pool_exhaustion_returns_null_and_recovers_on_exit`. [B]

### A6: `rtos` background-task interface

- Task creation validates task count, non-null entry/stack/output handle, stack size/alignment and range overflow, priority, and overlap with other active stacks. It does not check that the entry lies within the app image or require the stack to come from a lease; the caller must provide executable code and a valid writable stack. `task_wait()`, stop requests, and stop state use generation-tagged handles. [A]
- Apps must provide valid memory for `out_task`, name, and other parameters; uniform read/write address validation does not cover all arguments.
- **Status: Partially implemented.** Evidence: `api_task_create()` / `api_task_wait()` in `impl/fsx_v3_module.c`.
- **Verification:** Task capacity and reuse are covered by `test_contract_probes.ContractProbeTests.test_contract_R2_four_task_capacity_and_reuse_after_exit` and `test_v3_runtime.V3RuntimeTests.test_module_rejects_unavailable_task_capability_before_app`; B0 static stack use and timeout fallback by `test_v3_runtime.V3RuntimeTests.test_static_b0_task_stack_and_live_timeout_fallback`. [B]

### A7: `dsp` interface

- The DSP table remains reserved for compatibility, with `version` 0 and null reserved pointers. The platform does not declare `FSX_V3_CAP_DSP`; there are no callable DSP services. [A]
- Apps may call DSP only when both the capability bit and table version indicate it is available. Do not use reserved slots in v3.1.5.
- **Status: Implemented** (the contract goal is to report that DSP is unavailable). Evidence: `fsx_v3_dsp_api_t` in `apps/fsx_v3_api.h`; `populate_context()` in `impl/fsx_v3_module.c`.
- **Verification:** `test_v3.V3FormatTests.test_oversize_and_unsupported_capability_rejected`. [B]

### A8: `audio` interface

- The audio group supports receive capture, a ring buffer, sample-rate selection, and audio status. The ring supports 8 kHz, 12 kHz, and 16 kHz. DMA data is accessed only in safe states, and frame/buffer boundaries are checked. [A]
- `arm_rx()` rejects a null target, zero length, and arithmetic overflow, but does not prove that an arbitrary non-null address is app-writable memory. All non-null output buffers must be valid; apps should stop capture before exit or before releasing its buffer. [A]
- **Status: Partially implemented.** Evidence: `api_audiocap_arm()` / `fsx_audiocap_tap()` in `impl/fsx.c`; `api_audio_rx_read()` / `api_audio_set_sample_rate()` in `impl/fsx_v3_module.c`.
- **Verification:** Null/overflow handling is covered by `test_batch1_regressions.Batch1RegressionTests.test_contract_A8_audio_null_and_overflow_are_rejected`. [B]

### A9: `radio` state and controls

- `radio` provides read-only state snapshots, extended state (`get_state_ex`, distinguishing VFO-A/B mode via `active_vfo`, clearing `my_grid` when GPS is invalid, and reporting live TX power `po_meter_raw`/`po_meter_valid`), frequency/mode/filter/power/split controls, and V3.0.1's unified ASCII CAT RPC `cat_rpc()` (requiring `FSX_V3_CAP_CAT_RPC` and a ready MAIN link). [A]
- Output structures must be in accessible writable caller-provided buffers. The platform does not validate address ranges or permissions. Actual radio behavior requires hardware confirmation. [I]
- **Status: Partially implemented.** Evidence: `api_radio_snapshot()` / `api_radio_get_state_ex()` / `api_radio_cat_rpc()` / `api_radio_set_freq_hz()` / `api_radio_set_tx_power_dw()` in `impl/fsx_v3_module.c`.
- **Verification:** Link/state paths are covered by `test_v31_contract.V31ControlledTransmitTests.test_v31_e8_f8_protocol_uart_and_heartbeat`. [B]

### A10: `sys` system information and exit interface

- The system group provides language, platform version, exit requests, reboot, VFP, message counts, canaries, memory information, and file-error queries. `memory_info()` permits a null output pointer. Diagnostic access is indicated by a package flag. [A]
- A non-null `memory_info()` output pointer is checked only for non-nullity; callers must provide accessible writable storage. The diagnostic flag is not MMU or runtime security isolation. [A]
- **Status: Partially implemented.** Evidence: `api_sys_memory_info()` / `api_sys_exit_reboot()` / `populate_context()` in `impl/fsx_v3_module.c`.
- **Verification:** System-information calls are covered by `test_fsx_r9.FSXR9FullTests.test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo`. [B]

### A11: `scope` RF spectrum capture interface

- V3.0.1 adds an RSPI2 800-bin RF spectrum capture ring (`rx_enable`, `rx_read`, `stream_info`), gated by `FSX_V3_CAP_SCOPE` (bit 17). The 4-slot ring resides in the reserved `AD` area; the capture hook (`0x6044500C`) fast-paths directly to stock code when disabled and stops automatically on app exit or emergency stop. [A]
- **Status: Implemented** (real-hardware RSPI2 timing and display load still require hardware confirmation `[I]`). Evidence: `fsx_scope_hook` in `impl/hooks.S`, `fsx_scope_capture()` in `impl/fsx_tx.c`, and `api_scope_*()` in `impl/fsx_v3_module.c`.

---

## F | Fault and recovery contract

### F1: Runtime module missing, corrupted, or mismatched

- `FSX.ftx1sys` uses an `F3SY` header, ABI/address/capacity checks, an image CRC, and a full-file CRC bound in firmware. If the module is missing or mismatched, it is not executed and the platform takes the safe return-to-radio path. [A]
- **Status: Implemented.** Evidence: `verify_v3_module_file()` / `load_v3_font_module()` in `impl/fsx.c`; module-format constants in `impl/fsx_v3_format.h`.
- **Verification:** `test_v3_runtime.V3RuntimeTests.test_loader_rejects_module_file_crc_mismatch`; `test_v3.V3FormatTests.test_module_integrity_and_expected_crc_binding`. [B]

### F2: System font missing or corrupted

- `UI/FONT.FXF` is checked for header, index, bounds, and page CRC. If missing or corrupted, the platform can continue running, showing a placeholder for unknown Chinese glyphs. Text rendering must not assume the system font is always available. [A]
- **Status: Implemented.** Evidence: font loading and page-cache logic in `impl/fsx_v3_font.c`.
- **Verification:** `test_font_runtime.FontRuntimeTests.test_missing_or_invalid_system_font_skips_unknown_and_real_missing_glyph_gets_box`; `test_font_runtime.FontRuntimeTests.test_cache_hit_eviction_and_io_gate`. [B]

### F3: Entry/exit animation missing or corrupted

- Animations are data files. If a file is missing, has a bad header/payload checksum, or fails during reading, the platform skips it and continues desktop switching or SWAP. Animation files are not required for platform operation. [A]
- **Status: Implemented.** Evidence: `anim_validate_file()` and animation playback/fallback paths in `impl/fsx.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_25_r13_missing_or_corrupt_animation_skips_and_sample_runs`; `test_fsx_r9.FSXR9FullTests.test_67_data_animation_rejects_bad_crc_oversize_and_zero_frames`. [B]

### F4: SWAP missing, corrupted, or checksum failure

- SWAP keeps its fixed file size, 192 B header, eight-entry region table, and every file offset; high `entry_id` bits record mode and the saved-region mask. Lean saves all of B0/B1 and omits FB0–FB4 and A-tail. Spectrum/waterfall pages use `lean+scope-band` (`0x303`: lean `0x03` + GR1 band `0x100` + FB2 grid band `0x200`) to save 206 rows at y=215..420 from both GR1 and FB2 (329,600 B each). The GR1 history reuses region 2's file slot; the static FB2 grid uses region 3's slot. Legacy W11b `0x103` headers remain valid and restore only the GR1 band. Unflagged v3.1.2 headers mean full mode; compile-time or runtime signature/page mismatch also selects full. [A]
- Save computes one CRC per saved region and combines them with `crc32_combine`; restore reads and verifies each region in order, then rechecks B0/B1 before handoff. A regular SWAP restore-check failure calls the stock reboot path. Lean return disables VDC layers and clears all five framebuffers; after the stock root completes its first frame, the TID 64 sleep-return hook restores the band to both GR1 buffers and reopens the layers. If GR1 front is not FB1/FB4, band seek/read fails, or its CRC mismatches, the platform closes and clears the SWAP handle, logs `W_SWAP_BAND`, drops the history band, continues layer/exit cleanup, and does not reboot. A bounded redraw timeout also reopens the layers and logs the timeout. [A]
- Entry and exit PMCCNTR timing are written as structured `FSX.LOG` lines only at SWAP-safe points. Invalid SWAP makes inactive framebuffer pools unavailable. [A]
- **Status: Implemented.** Evidence: `swap_restore_on_temp()` / `swap_restore_reboot_fallback()` and SWAP region CRC checks in `impl/fsx.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_55_t7_1_swap_roundtrip_entry0_0x60443ae8`; `test_fsx_r9.FSXR9FullTests.test_57_t7_1_swap_fault_fallbacks`; `test_fsx_r9.FSXR9FullTests.test_65_r13c_bad_cold_code_crc_fails_closed_as_missing_swap`. [B]

### F5: SD-card failure

- If the SD card is not mounted, file interfaces report I/O errors and stop further operations. Removing the card while an app is running triggers resource cleanup and a return/reboot fallback. Failed log or screenshot writes must not block platform exit. [A]
- Whether the stock SDMMC driver can block permanently during actual hot removal or hardware failure cannot be guaranteed by offline tests. [I]
- **Status: Partially implemented** (interface error paths are implemented; hot-removal driver behavior requires hardware confirmation). Evidence: `api_fs_read()` / `api_fs_write()` in `impl/fsx_v3_module.c`; mount and return paths in `impl/fsx.c`.
- **Verification:** `test_batch1_regressions.Batch1RegressionTests.test_contract_F5_sd_pull_io_errors`; `test_contract_probes.ContractProbeTests.test_contract_F1_sd_removed_during_app_returns_to_desktop`. [B]

### F6: Return to radio and hardware-fault boundary

- Normal exit restores stock display/runtime state after SWAP checks. Unrecoverable regular SWAP, task, or handle errors return to the radio through the stock reboot path. Failure to write back either the GR1 or FB2 scope-history band logs `W_SWAP_BAND` and continues exit without rebooting. The physical power key follows the stock path. [A]
- Exception vectors are not dynamically switched. The platform may not recover from an app's undefined-instruction or data/instruction abort. Actual hardware watchdog behavior is not proven by platform simulation. [I]
- **Status: Partially implemented.** Evidence: `swap_restore_and_return_to_root()` / `reboot_after_plugin_hang()` / power-key handling in `impl/fsx.c`.
- **Verification:** `test_fsx_r9.FSXR9FullTests.test_54_root_and_restore_ram_write_watch`; `test_fsx_r9.FSXR9FullTests.test_57_t7_1_swap_fault_fallbacks`; hardware layer: exception vectors and watchdog recovery. [B/I]

---

## X | Restricted-operation contract

### X1: Controlled transmit

- The platform provides a `tx` group and capability bits for transmit audio, CW, SWR, and radio control; the corresponding capabilities are provided when the MAIN E8/F8 handshake is ready. Transmit interface: on-radio link behavior remains to be verified; developers who need transmit should adapt their apps using [`docs/TX-API_en.md`](TX-API_en.md). Transmit features built into FXP apps are outside this clause. [A/I]
- TXTEST's app-level ARM confirmation expires after **3 seconds**, and the app requests a **5-second** single lease. Generic `tx.start()` uses `max_lease_ms`; it defaults to 30,000 ms when 0 and otherwise uses the caller-supplied value hard-clamped to `<= 30,000 ms` (`impl/fsx_tx.c`). The platform sends the MAIN heartbeat every **400 ms** and automatically renews at half of the remaining lease. No valid MAIN state readback for **1.5 seconds** enters the heartbeat fault and stops transmit. Fault codes 1–4 mean DMA/keying timeout, MAIN link loss, high SWR, and heartbeat timeout; a fault can be cleared after returning to `IDLE`. [A/B]
- BACK sets the pending-exit state. The module exit path performs unified stop cleanup when the app returns; if the app does not return within the BACK grace period, the platform uses its forced-reboot fallback. Shutdown, system reboot, SD-card removal, and forced-reboot paths also invoke unified stop cleanup. [A/I]
- **Status: Partially implemented.** Evidence: TX table, states, and fault codes in `apps/fsx_v3_api.h`; heartbeat constants in `impl/fsx_tx.h`; lease renewal and stop paths in `impl/fsx_tx.c`; BACK event in `impl/fsx.c`; TXTEST's 3-second confirmation and 5-second lease request in `apps/txtest/txtest.c`.
- **Verification:** `test_v31_contract.V31ControlledTransmitTests.test_v31_e8_f8_protocol_uart_and_heartbeat`; `test_v31_contract.V31ControlledTransmitTests.test_v31_fsm_all_states_faults_and_clear`; `test_v31_contract.V31ControlledTransmitTests.test_v31_return_radio_stops_keyed_tx`; `test_txtest.TXTestTests.test_txtest_bilingual_package_two_step_lease_and_stop_mutations`. [B]

### X2: NOR erase/write prohibited

- Ordinary apps must not erase or write NOR, SPIBSC, firmware-update payloads, or display boot packages. The SDK does not provide these operations, and build/package audits check known prohibited symbols, addresses, and instruction patterns. [A]
- The platform does not enable MMU isolation and cannot claim to block arbitrary native machine code from directly accessing hardware registers or stock functions at runtime. [A]
- **Status: Partially implemented** (the prohibition and offline audit exist; runtime hardware isolation is not implemented). Evidence: `impl/audit_r9.py`, `impl/signature_policy_scan.py`, and stock-region protection-list checks.
- **Verification:** Build audits `impl/audit_r9.py` / `impl/signature_policy_scan.py`; runtime isolation is not applicable. [A]

### X3: NVM, EEPROM, and system configuration writes prohibited

- Ordinary apps must not write EEPROM, NVM, system configuration, shutdown guard words, or audio DMA control state. The SDK exposes no low-level NVM/EEPROM write operations, and offline scans block known dangerous addresses and kernel calls. [A]
- **CAT RPC exception and trust boundary:** V3.0.1's `radio.cat_rpc()` (requiring `FSX_V3_CAP_CAT_RPC` and a ready MAIN E8/F8 link) blocks only voice-memory TX (`PB`) and forwards all other valid ASCII CAT commands directly to the stock MAIN parser `stock_cat_dispatch()` without platform-level command filtering. Configuration-writing CAT commands such as `EX...;` can therefore alter radio settings or EEPROM via stock logic; callers holding `CAP_CAT_RPC` are responsible for such writes. [A]
- The platform has no MMU isolation and cannot prevent unaudited native code from writing system addresses directly; this relies on app obligations and release audits. [A]
- **Status: Partially implemented** (the prohibition and offline audit exist, while `CAT_RPC` has no platform command filtering and runtime hardware isolation is not implemented). Evidence: `impl/signature_policy_scan.py`, `impl/audit_r9.py`, `apps/fsx_v3_api.h`, and `cat_exec_frame()` in `release-inputs/vendor/fxp/firmware/fxp_main.c`.
- **Verification:** Build audits `impl/audit_r9.py` / `impl/signature_policy_scan.py`; runtime isolation is not applicable. [A]

---

## V | Version and compatibility contract

### V1: Platform version

- The platform version is `0x00030105`, FSX v3.1.5. Packages with ABI `0x0301` and `min_platform_version` at or below `0x00030105` (including `0x00030001` and `0x00030000`) are accepted without recompilation; packages with `min_platform_version` above `0x00030105` are incompatible and rejected. [A]
- **Status: Implemented.** Evidence: `impl/fsx_v3_format.h`, `FSX_V3_PLATFORM_VERSION` in `apps/fsx_v3_api.h`, and `v3_app_header_valid()` in `impl/fsx_v3_module.c`.
- **Verification:** `impl/contract_checks/verify_06_version_v20.py` (the script name is retained, and its asserted value is `0x00030105`); `test_v3_runtime.V3RuntimeTests.test_min_platform_v301_package_accepted_on_v312_platform`. [B]

### V2: ABI and structure layout

- The application ABI is `0x0301` (module ABI is also `0x0301`); package format version is 2 with a 272 B header. Ordinary API tables use version 3; the TX API table uses version 4. Every sub-table reserves trailing `reserved[]` slots. Apps must check context/interface table sizes and versions before use and must not rely on current values in reserved slots. [A]
- Existing member offsets and call signatures must not change within the same ABI version; incompatible changes require an ABI upgrade. [A/I]
- **Status: Implemented** (ABI gates and layout assertions exist; the versioning process protects the freeze commitment). Evidence: size assertions in `impl/fsx_v3_format.h`, API structures in `apps/fsx_v3_api.h`, and entry validation in `impl/fsx_v3_module.c`.
- **Verification:** `test_v3.V3FormatTests.test_v1_v3_v2_dispatch_magic_is_not_numeric_version`; `test_fsx_r9.FSXR9FullTests.test_51_abi_v6_host_table_remains_private_to_v3_bridge`. [B]

### V3: Contract revision rules

- This contract defines guarantees for FSX v3.1.5. Without an ABI change, revisions must not tighten existing app obligations or revoke existing guarantees. An incompatible change requires an ABI upgrade, and the package-header check must reject incompatible apps. [A/I]
- Apps should use platform version, ABI, and capability bits to determine available features; they must not infer compatibility from build date or unpublished memory characteristics.
- **Status: Implemented** (compatibility gates are implemented; governance is handled in release review). Evidence: `v3_app_header_valid()` / `fsx_v3_module_entry()` in `impl/fsx_v3_module.c`.
- **Verification:** `test_v3.V3FormatTests.test_oversize_and_unsupported_capability_rejected`; `impl/contract_checks/verify_06_version_v20.py`. [B]

### V4: Capability bits and runtime-module binding

- Capabilities declared by an app must be a subset of platform-supported capabilities. The platform derives `capabilities` from actual link and service state; an app that requires unavailable capabilities is rejected. DSP is unavailable; controlled transmit/radio-control capabilities are gated by link state. [A]
- `FSX.ftx1sys` is bound to the current SFL by an identifier CRC stored in firmware. A mismatched module must not execute. [A]
- **Status: Implemented.** Evidence: capability set in `impl/fsx_v3_format.h`; `v3_app_header_valid()` / `populate_context()` in `impl/fsx_v3_module.c`; module CRC check in `impl/fsx.c`.
- **Verification:** `test_v3.V3FormatTests.test_oversize_and_unsupported_capability_rejected`; `test_v3.V3FormatTests.test_module_integrity_and_expected_crc_binding`; `test_v3_runtime.V3RuntimeTests.test_loader_rejects_module_file_crc_mismatch`. [B]

### V5: Build identity and logging

- The same source, toolchain, and inputs should produce a reproducible build. The build-identity file deployed on the SD card records the matching firmware identity. Platform logs use a unified format and rotate within a size limit. [A]
- Apps must not modify platform build-identity or log files.
- **Status: Implemented.** Evidence: build-identity generation in `impl/build_r9.py`; `append_fsx_log()` and rotation logic in `impl/fsx.c`.
- **Verification:** `impl/contract_checks/verify_05_reproducible_build.py`; `impl/contract_checks/verify_04_fsx_log_unified.py`. [B]

---

## 9 | Known limitations in v3.1.5 and follow-up work

- **Controlled transmit and CAT RPC interfaces:** capability bits and the `tx` table version are gated by the MAIN E8/F8 handshake. The platform sends a heartbeat every 400 ms and automatically renews according to `max_lease_ms`; generic `tx.start()` defaults 0 to 30,000 ms and clamps nonzero values to the 30,000 ms hard cap. `radio.cat_rpc()` (blocking only `PB`) forwards directly to stock `stock_cat_dispatch()` without filtering configuration/EEPROM-writing commands such as `EX`. BACK sets the pending-exit state; unified stop cleanup runs when the app returns, and an app that does not return within the BACK grace period enters the forced-reboot fallback. On-radio link behavior remains to be verified. See `docs/TX-API_en.md` for calls. [A/I]
- **No MMU isolation:** the platform does not switch to isolated app page tables. Runtime protection for X2/X3 relies on audits and cannot constrain arbitrary native code. [A]
- **No pointer isolation:** pointer helpers reject null pointers and zero lengths only; they do not check address ranges, mappings, permissions, or reserved regions. Strings retain their termination/length checks, and callers remain responsible for accessible buffers and the documented memory contracts. [A]
- **Memory-allocation gaps:** the M2 B0 remainder-enumeration gap and M4 conflict between pool allocation and leases have not been closed. [A]
- **Limited canary coverage:** current canaries cover the bottom of the FSX main stack and the A-tail pool boundary. Protection for the module slot, staging, font workspace, and all task stacks remains incomplete. [A]
- **Exit paths:** the BACK soft-hang grace period has been extended to 200 ticks (2.0 s); a v3 app that does not return in time currently causes a reboot fallback. CPU exception-vector capture and recovery on real hardware remain follow-up work and require hardware confirmation. [A/I]
- **Hardware validation items:** controlled transmit, CAT RPC, RSPI2 spectrum capture, NORTi three-point VFP/NEON task preemption, SD hot-removal behavior, radio controls, exception recovery, and watchdog recovery cannot be established by offline simulation alone. [I]

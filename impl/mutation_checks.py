#!/usr/bin/env python3
"""Inject test-harness faults and require the selected regression test to fail."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from test_resources import detect_resource_plan, print_plan

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

TARGETS = {
    "root-register": (
        "test_fsx_r9.FSXR9FullTests.test_14_r4_root_sleep_return_replays_original_ldr_and_preserves_regs",
        "root-sleep-return register corruption",
    ),
    "swap-byte": (
        "test_fsx_r9.FSXR9FullTests.test_55_t7_1_swap_roundtrip_entry0_0x60443ae8",
        "one-byte SWAP-region corruption",
    ),
    "nor-write": (
        "test_dmrdiag.DMRDiagTests.test_02_desktop_launch_render_back_and_nor_safety",
        "NOR erase/write stub call",
    ),
    "ram-write": (
        "test_fsx_r9.FSXR9FullTests.test_54_root_and_restore_ram_write_watch",
        "write outside the audited RAM whitelist",
    ),
    "app-file-leak": (
        "test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v3_app_screenshot_request_writes_bmp_in_r9_vfs",
        "keep .ftx1app open across v3 app execution",
    ),
    "demo3-screenshot-deadlock": (
        "test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_demo3_desktop_screenshot_button_writes_bmp_and_returns_on_back",
        "hold resource_lock across g_host->screenshot_request in DEMO3",
    ),
    "v3-sem-leak": (
        "test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_fsx_reentry_preserves_kernel_sem_across_22_cycles",
        "zero host fsx_v3_kernel_sem_id before FSX module reload so bounded cre_sem exhausts",
    ),
    "freqhud-visible-draw": (
        "test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_freqhud_multiframe_no_alternation_and_within_fb_budget",
        "restore pre-fix FREQHUD static backbuffer selection across flips (draw into visible FB)",
    ),
    "dmrdiag-visible-draw": (
        "test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_dmrdiag_multiframe_no_alternation_and_no_visible_draw",
        "restore pre-fix DMRDIAG stale backbuffer reuse across flips (draw into visible FB)",
    ),
    "contract-f1-missed-unmount": (
        "test_contract_probes.ContractProbeTests.test_contract_F1_sd_removed_during_app_returns_to_desktop",
        "drop the simulated card-removal callback during app execution",
    ),
    "contract-r4-stale-lease": (
        "test_contract_probes.ContractProbeTests.test_contract_R4_lease_release_invalidates_token",
        "invert the stale-token check in the lease probe app",
    ),
    "contract-r5-pool-budget": (
        "test_contract_probes.ContractProbeTests.test_contract_R5_pool_exhaustion_returns_null_and_recovers_on_exit",
        "stop pool allocation before exhausting the 64 KiB block budget",
    ),
    "contract-r2-task-signature": (
        "test_contract_probes.ContractProbeTests.test_contract_R2_four_task_capacity_and_reuse_after_exit",
        "disable checked task-service compatibility in an isolated firmware copy",
    ),
    "contract-b15-a8": (
        "test_batch1_regressions.Batch1RegressionTests.test_contract_A8_audio_null_and_overflow_are_rejected",
        "remove the NULL audio-buffer guard in an isolated firmware copy",
    ),
    "contract-b15-f5": (
        "test_batch1_regressions.Batch1RegressionTests.test_contract_F5_sd_pull_io_errors",
        "remove SD-mounted checks from read/write in an isolated firmware copy",
    ),
    "contract-b15-p1": (
        "test_batch1_regressions.Batch1RegressionTests.test_contract_P1_launch_magic_rejection_is_logged",
        "disable launch-rejection logging in an isolated firmware copy",
    ),
    "v31-app-return-stop": (
        "test_v31_contract.V31ControlledTransmitTests.test_v31_app_return_stops_tx_after_keyed_probe",
        "delete the post-app-return TX force-stop call and rebuild",
    ),
    "v31-back-soft-stop": (
        "test_v31_contract.V31ControlledTransmitTests.test_v31_back_soft_hang_has_stop_barrier",
        "delete the BACK soft-hang reentry TX force-stop call and rebuild",
    ),
    "v31-sd-pull-stop": (
        "test_v31_contract.V31ControlledTransmitTests.test_v31_sd_back_hang_and_poweroff_stops",
        "delete the SD-pull TX force-stop call and rebuild",
    ),
    "v31-shutdown-stop": (
        "test_v31_contract.V31ControlledTransmitTests.test_v31_shutdown_stops_keyed_tx",
        "delete the shutdown TX force-stop call and rebuild",
    ),
    "v31-return-radio-stop": (
        "test_v31_contract.V31ControlledTransmitTests.test_v31_return_radio_stops_keyed_tx",
        "delete the return-to-radio TX force-stop call and rebuild",
    ),
    "v31-module-missing-stop": (
        "test_v31_contract.V31ControlledTransmitTests.test_v31_module_missing_stops_keyed_tx",
        "delete the missing-module TX force-stop call and rebuild",
    ),
    "v31a-fs-multiopen": (
        "test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v31_filesystem_multiopen_mutations_and_font_suspend_resume",
        "restore the one-app-file limit and require the two-handle probe to catch it",
    ),
    "v31a-input-reserved": (
        "test_v31a_contract.V31AContractTests.test_v31a_input_rtos_radio_back_and_lease",
        "allow an app to pass through reserved BACK/POWER keys",
    ),
    "v31a-rtos-flag-reuse": (
        "test_v31a_contract.V31AContractTests.test_v31a_input_rtos_radio_back_and_lease",
        "leave deleted event-flag bits set when a pool slot is reused",
    ),
    "v31a-back-events": (
        "test_v31a_contract.V31AContractTests.test_v31a_input_rtos_radio_back_and_lease",
        "ignore the app-declared short-BACK event mode",
    ),
    "v31a-back-stop-scope": (
        "test_v31a_contract.V31AContractTests.test_back_stops_tx_without_disabling_handled_back_receive",
        "restore unconditional BACK force-stop and require the receive-ring probe to catch it",
    ),
    "v31a-back-long-not-delivered": (
        "test_v31a_contract.V31AContractTests.test_handles_back_long_press_not_delivered_after_exit",
        "queue BACK LONG_PRESS for a HANDLES_BACK app and require the exit-drain probe to catch it",
    ),
    "v31a-radio-unknown-zero": (
        "test_v31a_contract.V31AContractTests.test_v31a_input_rtos_radio_back_and_lease",
        "reintroduce a fabricated filter value before a valid status frame",
    ),
    "v31a-lease-cap": (
        "test_v31a_contract.V31AContractTests.test_v31a_input_rtos_radio_back_and_lease",
        "remove both 30-second platform lease caps",
    ),
    "v31b-sync-exit-wakeup": (
        "test_v31a_contract.V31AContractTests.test_v31b_sync_exit_wakes_blocked_waiters_without_reboot",
        "omit release_all_sync_waiters before task join on app exit",
    ),
    "w2a-rom-sig-guard": (
        "test_v31a_contract.V31AContractTests.test_rom_sig_mismatch_degrades_safely",
        "bypass ROM signature guard before calling STOCK_UART_TX_RESET",
    ),
    "w2c-fake-defaults": (
        "test_v31_contract.V31ControlledTransmitTests.test_v31_app_return_stops_tx_after_keyed_probe",
        "restore fabricated cw_pitch=900 and filter=2400 defaults in radio.get_state_ex",
    ),
    "w2d-exit-resource-recovery": (
        "test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v31_exit_without_close_recovers_font_and_icons",
        "skip suspend_file and desktop_recover_resources on app exit",
    ),
    "w2e-mkdir-existing": (
        "test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_w2e_mkdir_existing_dir_is_idempotent",
        "break idempotent mkdir behavior for an already-existing directory",
    ),
    "u2-scan-limit": (
        "test_fsx_r9.FSXR9FullTests.test_63_u2_scan_limits_sorting_and_header_only_reads",
        "reduce the registered application limit from 40 to 39",
    ),
    "u2-icon-chunk": (
        "test_fsx_r9.FSXR9FullTests.test_64_u2_page_icon_cache_is_chunked_bounded_and_evictable",
        "raise the lazy icon read chunk above the 512 B per-step budget",
    ),
    "u2-launch-last": (
        "test_fsx_r9.FSXR9FullTests.test_65_u2_launches_the_40th_sorted_app_after_paging",
        "reduce the registered application limit so sorted entry 40 is unreachable",
    ),
    "u2-case-sort-sensitive": (
        "test_fsx_r9.FSXR9FullTests.test_66_u2_mixed_case_sort_and_truncation_boundary",
        "make the U2 filename comparator case-sensitive",
    ),
    "u3-page-roundtrip": (
        "test_fsx_r9.FSXR9FullTests.test_71_u3_secondary_cache_serves_11_and_40_app_page_roundtrips",
        "skip the secondary-to-primary RGB565 page-cache copy",
    ),
    "u3-blank-placeholder": (
        "test_fsx_r9.FSXR9FullTests.test_72_u3_unloaded_app_slots_render_blank_placeholders",
        "draw the default icon while a page icon is still loading",
    ),
    "u3-app-handoff": (
        "test_fsx_r9.FSXR9FullTests.test_73_u3_app_pool_handoff_invalidates_secondary_and_keeps_primary",
        "keep secondary cache entries valid while handing FB1 to an app",
    ),
    "u3-secondary-refill": (
        "test_fsx_r9.FSXR9FullTests.test_74_u3_secondary_refills_in_background_with_512_byte_reads",
        "raise the background icon refill chunk above 512 B",
    ),
    "u4-secondary-present": (
        "test_fsx_r9.FSXR9FullTests.test_75_u4_11_and_40_app_page_flip_presents_one_complete_frame",
        "present the page again for each secondary-to-primary cache copy",
    ),
    "u4-fast-dial": (
        "test_fsx_r9.FSXR9FullTests.test_76_u4_fast_func_dial_delta_presents_only_the_last_page",
        "discard the accumulated FUNC dial delta and advance only one page",
    ),
    "u4-full-icon-redraw": (
        "test_fsx_r9.FSXR9FullTests.test_77_u4_background_icon_refill_changes_only_its_grid_cell",
        "redraw and present the full launcher after a single icon refill",
    ),
    "u5-no-icon-default": (
        "test_fsx_r9.FSXR9FullTests.test_80_u5_missing_icon_defaults_and_failures_commit_locally",
        "render a blank placeholder for an app with no icon",
    ),
    "w6-no-disable": (
        "test_fsx_r9.FSXR9FullTests.test_55_t7_1_swap_roundtrip_entry0_0x60443ae8",
        "skip closing radio VDC layers before the full-page redraw",
    ),
    "w6-no-fb-clear": (
        "test_fsx_r9.FSXR9FullTests.test_55_t7_1_swap_roundtrip_entry0_0x60443ae8",
        "skip framebuffer clearing before the stock redraw",
    ),
    "w6-no-stock-refresh": (
        "test_fsx_r9.FSXR9FullTests.test_90_v313_unsupported_page_and_timeout_refresh_before_layer_enable",
        "skip the stock page refresh when the saved screen is unsupported",
    ),
    "w6b-ma": (
        "test_fsx_r9.FSXR9FullTests.test_92_w6b_bad_stock_rom_signatures_force_full_swap",
        "remove all ROM signature checks from the lean compatibility probe",
    ),
    "w6b-mb": (
        "test_fsx_r9.FSXR9FullTests.test_55_t7_1_swap_roundtrip_entry0_0x60443ae8",
        "skip clearing RADIO_INIT_BUF before the first stock frame",
    ),
    "w6b-mc": (
        "test_fsx_r9.FSXR9FullTests.test_92_w6b_bad_stock_rom_signatures_force_full_swap",
        "seek before every full-mode asynchronous SWAP read chunk",
    ),
    "w6c-a-tail-pool-boundary": (
        "test_fsx_r9.FSXR9FullTests.test_94_w6c_a_tail_cold_extension_stays_read_only_through_pool_lease_and_exit",
        "restore the v3.1.3 A-tail pool start that overlaps the cold extension",
    ),
    "w6c-cold-code-cache-order": (
        "test_fsx_r9.FSXR9FullTests.test_94_w6c_a_tail_cold_extension_stays_read_only_through_pool_lease_and_exit",
        "execute swap_lean_runtime_ok before synchronizing freshly loaded cold code",
    ),
    "w6c-module-no-icache-invalidate": (
        "test_fsx_r9.FSXR9FullTests.test_94_w6c_a_tail_cold_extension_stays_read_only_through_pool_lease_and_exit",
        "remove I-cache invalidation after loading FSX.ftx1sys",
    ),
    "w6c-app-no-icache-invalidate": (
        "test_fsx_r9.FSXR9FullTests.test_94_w6c_a_tail_cold_extension_stays_read_only_through_pool_lease_and_exit",
        "remove I-cache invalidation after loading an .ftx1app image",
    ),
    "w6-no-reenable": (
        "test_fsx_r9.FSXR9FullTests.test_90_v313_unsupported_page_and_timeout_refresh_before_layer_enable",
        "skip reopening radio VDC layers after the redraw",
    ),
    "w6-crc-combine": (
        "test_fsx_r9.FSXR9FullTests.test_91_v313_crc32_combine_matches_stream_crc",
        "corrupt the combined CRC result",
    ),
    "w8-top-strip-no-bg-restore": (
        "test_fsx_r9.FSXR9FullTests.test_105_w8_top_strip_redraw_restores_background_without_accumulation",
        "remove the background reset before a translucent top-strip repaint",
    ),
    "w8-old-prefetch-pacing": (
        "test_fsx_r9.FSXR9FullTests.test_82_w8_idle_prefetches_the_next_page_before_flip",
        "restore the old warmup and background-loop delay",
    ),
    "w8-no-sync-page-turn": (
        "test_fsx_r9.FSXR9FullTests.test_84_w8_page_turn_synchronously_fills_unready_icons",
        "remove synchronous icon completion before a page-turn frame",
    ),
    "w10-fb1-pending-borrow": (
        "test_fsx_r9.FSXR9FullTests.test_100_w10_full_swap_pending_page_flip_presents_one_complete_frame",
        "remove animation-I/O and SWAP-ready gates from FB1 secondary-cache use",
    ),
    "w10-page-flip-no-sync": (
        "test_fsx_r9.FSXR9FullTests.test_100_w10_full_swap_pending_page_flip_presents_one_complete_frame",
        "remove synchronous icon completion before a pending-SWAP page-turn frame",
    ),
    "w10-fb1-mx1-no-swap-ready": (
        "test_fsx_r9.FSXR9FullTests.test_103_w10_fb1_not_borrowed_when_swap_is_not_ready",
        "MX1: remove the SWAP-ready gate from FB1 secondary-cache use",
    ),
    "w10-fb1-mx2-no-anim-idle": (
        "test_fsx_r9.FSXR9FullTests.test_104_w10_fb1_not_borrowed_during_async_restore",
        "MX2: remove the animation-I/O idle gate from FB1 secondary-cache use",
    ),
    "w11-no-band-save": (
        "test_fsx_r9.FSXR9FullTests.test_95_w11_scope_mode_40_saves_history_band",
        "drop the extended GR1 panel rows while retaining the old scope band",
    ),
    "w11-no-fb2-band-save": (
        "test_fsx_r9.FSXR9FullTests.test_95_w11_scope_mode_40_saves_history_band",
        "omit the FB2 spectrum-grid band while retaining the legacy GR1 history band",
    ),
    "w11-band-one-row-short": (
        "test_fsx_r9.FSXR9FullTests.test_95_w11_scope_mode_40_saves_history_band",
        "shorten the saved scope history band by one row",
    ),
    "w11-panel-band-y0": (
        "test_fsx_r9.FSXR9FullTests.test_109_w11_plain_lean_preserves_top_panel_band",
        "move the top-panel band start back to y=215",
    ),
    "w11-no-gr1-band-clean": (
        "test_fsx_r9.FSXR9FullTests.test_109_w11_plain_lean_preserves_top_panel_band",
        "skip D-cache clean for the restored GR1 extended band",
    ),
    "w11-no-fb2-band-clean": (
        "test_fsx_r9.FSXR9FullTests.test_95_w11_scope_mode_40_saves_history_band",
        "skip D-cache clean for the restored FB2 grid band",
    ),
    "w11-restore-before-frame": (
        "test_fsx_r9.FSXR9FullTests.test_95_w11_scope_mode_40_saves_history_band",
        "restore the saved spectrum band before the first stock frame completes",
    ),
    "w11-band-failure-reboots": (
        "test_fsx_r9.FSXR9FullTests.test_105_w11_scope_band_bad_front_drops_band_without_reboot",
        "restore the reboot fallback when deferred scope-band restoration fails",
    ),
    "pipeline-release-sums-hash": (
        "test_verify_pipeline.ReleaseSumsValidationTests.test_release_sums_rejects_hash_mismatch",
        "corrupt one SHA256SUMS hash and require release verification to reject it",
    ),
    "pipeline-release-hash-lock-one-char": (
        "test_verify_pipeline.ReleaseSumsValidationTests.test_build_release_hash_locks_reject_one_character_change",
        "change one character in a strict build_release.py SFL lock and require release verification to reject it",
    ),
    "pipeline-dependency": (
        "test_verify_pipeline.UnifiedSchedulerTests.test_dependencies_wait_for_success_and_block_descendants",
        "allow a task to start before all dependencies succeed",
    ),
    "pipeline-order": (
        "test_verify_pipeline.UnifiedSchedulerTests.test_ready_tasks_start_by_historical_duration_descending",
        "schedule ready tasks from shorter to longer historical duration",
    ),
    "resource-jobs-floor": (
        "test_verify_pipeline.ResourcePlanningTests.test_jobs_stay_at_least_one_when_memory_is_below_reserve",
        "remove the resource planner jobs lower bound of one",
    ),
    "w21-credit-window-one": (
        "test_w21_usb_bridge.W21UsbBridgeTests.test_03_unicorn_display_enter_heartbeat_leave_and_e9_tx_path",
        "revert DISPLAY BRIDGE_CTL_ON from a two-credit window to one",
    ),
    "w21-credit-early-return-revoked": (
        "test_w21_usb_bridge.W21UsbBridgeTests.test_02_main_bridge_c_behavior_and_rx_elf_hooks",
        "defer RX credit until the FSU reply is sent",
    ),
    "w21-tx-gap-wait-removed": (
        "test_w21_usb_bridge.W21UsbBridgeTests.test_22_unicorn_reply_waits_out_stock_tx_gap_in_same_poll",
        "send replies only when the stock inter-frame gap already elapsed",
    ),
    "w21-credit-no-heal": (
        "test_w21_usb_bridge.W21UsbBridgeTests.test_25_lost_credit_heals_on_next_request",
        "return a single credit per request instead of restoring the window",
    ),
    "w21-main-bridge-gate": (
        "test_w21_usb_bridge.W21UsbBridgeTests.test_02_main_bridge_c_behavior_and_rx_elf_hooks",
        "remove the MAIN bridge gate check",
    ),
    "w21-display-authoritative-gate": (
        "test_w21_usb_bridge.W21UsbBridgeTests.test_06_display_gate_precedes_service_and_detects_gate_mutation",
        "bypass the DISPLAY gate before FSU/SD service",
    ),
    "w21-ui-path-allowlist": (
        "test_w21_usb_bridge.W21UsbBridgeTests.test_01_fsu1_service_core_loopback_and_webserial",
        "allow writes beneath FTX-1/APP/UI/",
    ),
    "w21-enable-screen-confirmation": (
        "test_w21_usb_bridge.W21UsbBridgeTests.test_01_fsu1_service_core_loopback_and_webserial",
        "advertise a radio-screen confirmation requirement",
    ),
    "w21-exit-heartbeat": (
        "test_w21_usb_bridge.W21UsbBridgeTests.test_03_unicorn_display_enter_heartbeat_leave_and_e9_tx_path",
        "keep the bridge heartbeat active after desktop exit",
    ),
    "w21-drop-credit": (
        "test_w21_usb_bridge.W21UsbBridgeTests.test_08_unicorn_display_queue_drop_returns_credit_and_busy",
        "remove DISPLAY credit restitution after dropping an E9 frame",
    ),
    "w21-e8-ack-claim": (
        "test_w21_usb_bridge.W21UsbBridgeTests.test_19_unicorn_fsx_e8_opcodes_raw_and_stock_e8_ack",
        "route recognized FSX E8 commands back through the ACK-active claim",
    ),
}

INFRASTRUCTURE_MUTATIONS = {
    "pipeline-dependency", "pipeline-order", "resource-jobs-floor",
    "pipeline-release-sums-hash", "pipeline-release-hash-lock-one-char",
}


FIRMWARE_MUTATIONS = {
    "contract-r2-task-signature", "contract-b15-a8",
    "contract-b15-f5", "contract-b15-p1",
    "v31-app-return-stop", "v31-back-soft-stop", "v31-sd-pull-stop",
    "v31-shutdown-stop", "v31-return-radio-stop", "v31-module-missing-stop",
    "v31a-fs-multiopen", "v31a-input-reserved", "v31a-rtos-flag-reuse",
    "v31a-back-events", "v31a-back-stop-scope", "v31a-back-long-not-delivered",
    "v31a-radio-unknown-zero", "v31a-lease-cap",
    "v31b-sync-exit-wakeup", "w2a-rom-sig-guard", "w2c-fake-defaults",
    "w2d-exit-resource-recovery", "w2e-mkdir-existing",
    "u2-scan-limit", "u2-icon-chunk", "u2-launch-last", "u2-case-sort-sensitive",
    "u3-page-roundtrip", "u3-blank-placeholder", "u3-app-handoff", "u3-secondary-refill",
    "u4-secondary-present", "u4-fast-dial", "u4-full-icon-redraw",
    "u5-no-icon-default", "w6b-ma", "w6b-mb", "w6b-mc", "w6c-a-tail-pool-boundary",
    "w6c-cold-code-cache-order", "w6c-module-no-icache-invalidate",
    "w6c-app-no-icache-invalidate", "w8-top-strip-no-bg-restore",
    "w8-old-prefetch-pacing", "w8-no-sync-page-turn",
    "w10-fb1-pending-borrow", "w10-page-flip-no-sync",
    "w10-fb1-mx1-no-swap-ready", "w10-fb1-mx2-no-anim-idle",
    "w11-no-band-save", "w11-no-fb2-band-save", "w11-band-one-row-short",
    "w11-panel-band-y0", "w11-no-gr1-band-clean", "w11-no-fb2-band-clean",
    "w11-restore-before-frame", "w11-band-failure-reboots",
    "w21-credit-window-one", "w21-credit-early-return-revoked",
    "w21-tx-gap-wait-removed", "w21-credit-no-heal",
    "w21-main-bridge-gate", "w21-display-authoritative-gate", "w21-ui-path-allowlist",
    "w21-enable-screen-confirmation", "w21-exit-heartbeat", "w21-drop-credit",
    "w21-e8-ack-claim",
}

EXPECTED_ASSERTIONS = {
    "root-register": "self.assertEqual(m.mu.reg_read(UC_ARM_REG_R1), 0x22222222)",
    "swap-byte": "One-byte SWAP corruption must be detected by exact B0 restoration.",
    "nor-write": "DMRDIAG must never issue NOR erase/write services",
    "ram-write": "FSX wrote outside SWAP-covered regions:",
    "app-file-leak": "v3 app return leaked a filesystem handle",
    "demo3-screenshot-deadlock": "Deadlock: twai_sem",
    "v3-sem-leak": "platform must retain its single resource-lock semaphore across FSX re-entry",
    "freqhud-visible-draw": "directly to visible FB before flip",
    "dmrdiag-visible-draw": "directly to visible FB before flip",
    "contract-f1-missed-unmount": "the SD card must be removed while the app is active",
    "contract-r4-stale-lease": "LEASE.TXT",
    "contract-r5-pool-budget": "one more 64 KiB allocation after exhaustion must return NULL",
    "w6-no-disable": "Lean mode must close all radio layers before returning.",
    "w6-no-fb-clear": "Lean return must clear transient framebuffer",
    "w6-no-stock-refresh": "Unsupported stock screen and redraw timeout must force one full page refresh.",
    "w6-no-reenable": "All radio layers must reopen after the page refresh or timeout.",
    "w6-crc-combine": "crc32_combine must equal the CRC of the streamed concatenated regions.",
    "w6b-ma": "Compatibility failure or overlay must select full SWAP and save all regions.",
    "w6b-mb": "Lean exit must clear RADIO_INIT_BUF before the first stock frame.",
    "w6b-mc": "Full async SWAP region",
    "w6c-a-tail-pool-boundary": "A-tail pool must start at or beyond the 64-byte-aligned cold extension end.",
    "w6c-cold-code-cache-order": "I-cache execution hazard",
    "w6c-module-no-icache-invalidate": "I-cache execution hazard",
    "w6c-app-no-icache-invalidate": "I-cache execution hazard",
    "w8-top-strip-no-bg-restore": "Repeated top-only refreshes must not accumulate translucent pixels.",
    "w8-old-prefetch-pacing": "The next page must be fully prefetched before the FUNC dial flips it.",
    "w8-no-sync-page-turn": "Final page 1 is incomplete: icon slot 0 is not ready.",
    "w10-fb1-mx1-no-swap-ready": (
        "FB1 was written while SWAP was not ready, including the page turn and background prefetch."),
    "w10-fb1-mx2-no-anim-idle": (
        "FB1 was written while animation I/O was active, including the page turn and background prefetch."),
    "w11-no-band-save": "GR1 history must cover the panel rows and the 215..420 scope band.",
    "w11-no-fb2-band-save": "Scope lean must save B1, B0, both history bands, and the top panel band.",
    "w11-band-one-row-short": "GR1 history must cover the panel rows and the 215..420 scope band.",
    "w11-panel-band-y0": "The GR1 band must include the panel rows y=146..214 on every lean page.",
    "w11-no-gr1-band-clean": "CACHE_CLEAN_DCACHE must cover the GR1 front extended-band writeback.",
    "w11-no-fb2-band-clean": "CACHE_CLEAN_DCACHE must cover the FB2 grid writeback range.",
    "w11-restore-before-frame": "Framebuffer history must not be restored before the first completed stock frame.",
    "w11-band-failure-reboots": "A failed scope history writeback must never reboot the radio.",
    "w21-credit-window-one": "fsx_tx_enter_mode must emit BRIDGE_CTL_ON",
    "w21-credit-early-return-revoked": "credit must be emitted before fsu_service_handle starts",
    "w21-tx-gap-wait-removed": "both window requests must finish in one poll",
    "w21-credit-no-heal": "one surviving credit must restore the full window",
    "w21-main-bridge-gate": "closed bridge must return CLOSED before queue-credit checks",
    "w21-display-authoritative-gate": "DISPLAY gate must run before file service and app-active requests must stay busy",
    "w21-ui-path-allowlist": "UI subtree must remain outside the path allowlist",
    "w21-enable-screen-confirmation": "HELLO must advertise that screen confirmation is not required",
    "w21-exit-heartbeat": "fsx_tx_poll must not emit bridge heartbeat after leaving mode",
    "w21-drop-credit": "DISPLAY must return one bridge credit when dropping E9",
    "w21-e8-ack-claim": "FSX custom E8 opcode 0x02 must reach raw checksum",
}


def _install_mutation(name: str):
    if name == "contract-f1-missed-unmount":
        import test_contract_probes as probes
        original = probes.run_r9_desktop_lifecycle
        triggered = {"value": False}

        def omit_unmount(machine, package, filename, **kwargs):
            triggered["value"] = True
            kwargs.pop("on_delay_extra", None)
            return original(machine, package, filename, **kwargs)

        probes.run_r9_desktop_lifecycle = omit_unmount
        return lambda: setattr(probes, "run_r9_desktop_lifecycle", original), triggered

    if name == "contract-r4-stale-lease":
        import test_contract_probes as probes
        original = probes._build_inline_v3_pkg
        triggered = {"value": False}

        def invert_stale_release(build_dir, slug, c_src, **kwargs):
            if slug == "lease_release":
                needle = "if (k->mem.release(token) == FSX_V3_OK) return -4;"
                if needle in c_src:
                    triggered["value"] = True
                    c_src = c_src.replace(needle,
                                          "if (k->mem.release(token) != FSX_V3_OK) return -4;")
            return original(build_dir, slug, c_src, **kwargs)

        probes._build_inline_v3_pkg = invert_stale_release
        return lambda: setattr(probes, "_build_inline_v3_pkg", original), triggered

    if name == "contract-r5-pool-budget":
        import test_contract_probes as probes
        original = probes._build_inline_v3_pkg
        triggered = {"value": False}

        def cap_pool(build_dir, slug, c_src, **kwargs):
            if slug == "pool_exhaustion":
                needle = "n < 128"
                if needle in c_src:
                    triggered["value"] = True
                    c_src = c_src.replace(needle, "n < 1", 1)
            return original(build_dir, slug, c_src, **kwargs)

        probes._build_inline_v3_pkg = cap_pool
        return lambda: setattr(probes, "_build_inline_v3_pkg", original), triggered

    if name == "root-register":
        import test_fsx_r9 as fsx
        from unicorn import UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_R1

        original_init = fsx.R9Machine.__init__
        triggered = {"value": False}

        def mutated_init(self, *args, **kwargs):
            original_init(self, *args, **kwargs)

            def corrupt_return_register(uc, _address, _size, _user_data):
                triggered["value"] = True
                uc.reg_write(UC_ARM_REG_R1, 0xDEADBEEF)

            self.mu.hook_add(UC_HOOK_CODE, corrupt_return_register,
                             begin=0x60443B18, end=0x60443B18)

        fsx.R9Machine.__init__ = mutated_init
        return lambda: setattr(fsx.R9Machine, "__init__", original_init), triggered

    if name == "swap-byte":
        import test_fsx_r9 as fsx
        original = fsx.R9Machine._on_code
        triggered = {"value": False}

        def corrupt_restored_byte(self, uc, address, size, user_data):
            original(self, uc, address, size, user_data)
            if (address == fsx.STOCK_ROOT_TARGET and not triggered["value"]
                    and any(event[0] == "read" and event[1] == "SWAP.BIN"
                            for event in self.io_events)):
                current = uc.mem_read(fsx.B0_START, 1)[0]
                uc.mem_write(fsx.B0_START, bytes((current ^ 1,)))
                triggered["value"] = True

        fsx.R9Machine._on_code = corrupt_restored_byte
        return lambda: setattr(fsx.R9Machine, "_on_code", original), triggered

    if name in ("w6-no-disable", "w6-no-fb-clear", "w6-no-stock-refresh", "w6-no-reenable"):
        import test_fsx_r9 as fsx
        original_code = fsx.R9Machine._on_code
        original_init = fsx.R9Machine.__init__
        triggered = {"value": False}

        def mutated_code(self, uc, address, size, user_data):
            skip = (
                (name == "w6-no-disable" and address == fsx.VDC5_LAYER_DISABLE)
                or (name == "w6-no-reenable" and address == fsx.VDC5_LAYER_ENABLE)
                or (name == "w6-no-stock-refresh" and address == fsx.STOCK_PAGE_REFRESH)
            )
            if skip:
                triggered["value"] = True
                self._ret(0)
                return
            original_code(self, uc, address, size, user_data)

        def mutated_init(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            if name == "w6-no-fb-clear":
                clear_addr = self.syms["swap_zero_framebuffer"] & ~1

                def skip_clear(uc, _address, _size, _user_data):
                    triggered["value"] = True
                    self._ret(0)

                self.mu.hook_add(fsx.UC_HOOK_CODE, skip_clear,
                                 begin=clear_addr, end=clear_addr)

        fsx.R9Machine._on_code = mutated_code
        fsx.R9Machine.__init__ = mutated_init
        def restore():
            fsx.R9Machine._on_code = original_code
            fsx.R9Machine.__init__ = original_init
        return restore, triggered

    if name == "w6-crc-combine":
        import test_fsx_r9 as fsx
        original_init = fsx.R9Machine.__init__
        triggered = {"value": False}

        def mutated_init(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            combine_addr = self.syms["crc32_combine"] & ~1

            def corrupt_result(_uc, _address, _size, _user_data):
                triggered["value"] = True
                self._ret(0xDEADBEEF)

            self.mu.hook_add(fsx.UC_HOOK_CODE, corrupt_result,
                             begin=combine_addr, end=combine_addr)

        fsx.R9Machine.__init__ = mutated_init
        return lambda: setattr(fsx.R9Machine, "__init__", original_init), triggered

    if name == "nor-write":
        import test_dmrdiag as dmr
        original = dmr.run_r9_desktop_lifecycle
        triggered = {"value": False}

        def call_nor_stub(machine, *args, **kwargs):
            result = original(machine, *args, **kwargs)
            machine.nor_erase_write_calls.append(0x6040580C)
            triggered["value"] = True
            return result

        dmr.run_r9_desktop_lifecycle = call_nor_stub
        return lambda: setattr(dmr, "run_r9_desktop_lifecycle", original), triggered

    if name == "ram-write":
        import test_fsx_r9 as fsx
        from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1
        original = fsx.R9Machine.run_from_root_hook
        triggered = {"value": False}

        def emit_forbidden_store(self, *args, **kwargs):
            if not triggered["value"]:
                code = 0x60FF0100
                self.mu.mem_write(code, bytes.fromhex("000081E51EFF2FE1"))
                self.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
                self.mu.reg_write(UC_ARM_REG_LR, fsx.SENTINEL_RET)
                self.mu.reg_write(UC_ARM_REG_R0, 0xBAD0C0DE)
                self.mu.reg_write(UC_ARM_REG_R1, 0x60400000)
                self.mu.emu_start(code, fsx.SENTINEL_RET, count=8)
                triggered["value"] = True
            original(self, *args, **kwargs)

        fsx.R9Machine.run_from_root_hook = emit_forbidden_store
        return lambda: setattr(fsx.R9Machine, "run_from_root_hook", original), triggered

    if name == "app-file-leak":
        import test_fsx_r9 as fsx
        from unicorn.arm_const import UC_ARM_REG_R0
        original = fsx.R9Machine._on_code
        triggered = {"value": False}

        def leak_app_handle_on_close(self, uc, address, size, user_data):
            if address == fsx.FAT_FCLOSE and not self.dir_open:
                fd = uc.reg_read(UC_ARM_REG_R0)
                key = self.file_key_by_fd.get(fd, "").upper()
                entry = self.open_files.get(fd)
                if entry is not None and key.endswith((".FXA", ".FTX1APP")) and entry[3] > 272:
                    triggered["value"] = True
                    self.fclose_calls += 1
                    self._ret(0)
                    return
            original(self, uc, address, size, user_data)

        fsx.R9Machine._on_code = leak_app_handle_on_close
        return lambda: setattr(fsx.R9Machine, "_on_code", original), triggered

    if name == "demo3-screenshot-deadlock":
        import test_fsx_r9 as fsx
        from elf32 import Elf32
        from unicorn import UC_HOOK_CODE

        module_elf = HERE.parent / "tmp" / "build-zh" / "fsx_v3_module.elf"
        if not module_elf.is_file():
            module_elf = HERE.parent / "tmp" / "build-en" / "fsx_v3_module.elf"
        mod_syms = Elf32(module_elf).symbols()
        shot_addr = mod_syms["api_gfx_screenshot"] & ~1
        sem_var = mod_syms["g_resource_sem"]
        original_init = fsx.R9Machine.__init__
        triggered = {"value": False}

        def mutated_init(self, *args, **kwargs):
            original_init(self, *args, **kwargs)

            def hold_lock(_uc, _addr, _size, _ud):
                sem_id = self.read_u32(sem_var)
                tracker = self._norti_sem_tracker
                if sem_id in tracker.sems and int(tracker.sems[sem_id]["count"]) > 0:
                    tracker.sems[sem_id]["count"] = int(tracker.sems[sem_id]["count"]) - 1
                    tracker.sems[sem_id]["last_acquire_lr"] = shot_addr
                    triggered["value"] = True

            self.mu.hook_add(UC_HOOK_CODE, hold_lock, begin=shot_addr, end=shot_addr)

        fsx.R9Machine.__init__ = mutated_init
        return lambda: setattr(fsx.R9Machine, "__init__", original_init), triggered

    if name == "v3-sem-leak":
        import test_fsx_r9 as fsx
        from unicorn import UC_HOOK_CODE
        original_init = fsx.R9Machine.__init__
        triggered = {"value": False}

        def mutated_init(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            sem_holder_addr = self.syms["fsx_v3_kernel_sem_id"]
            load_mod_addr = self.syms["load_v3_font_module"] & ~1

            def drop_sem_on_reload(_uc, _addr, _size, _ud):
                self.write_u32(sem_holder_addr, 0)
                triggered["value"] = True

            self.mu.hook_add(UC_HOOK_CODE, drop_sem_on_reload,
                             begin=load_mod_addr, end=load_mod_addr)

        fsx.R9Machine.__init__ = mutated_init
        return lambda: setattr(fsx.R9Machine, "__init__", original_init), triggered

    if name in ("freqhud-visible-draw", "dmrdiag-visible-draw"):
        import test_fsx_r9 as fsx
        from unicorn import UC_HOOK_CODE
        original_init = fsx.R9Machine.__init__
        triggered = {"value": False}
        deny_offscreen = (name == "freqhud-visible-draw")

        def mutated_init(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            offscreen_addr = self.syms["api_get_offscreen_fb"] & ~1
            back_addr = self.syms["api_get_back_fb"] & ~1
            v3_present_addr = self.syms["v3_present_canvas"] & ~1
            state = {"presents": 0, "latched_fb": None}

            def count_present(_uc, _addr, _size, _ud):
                if self.read_u32(self.syms["fsx"] + 0x124):
                    state["presents"] += 1

            def force_zero_offscreen(_uc, _addr, _size, _ud):
                if self.read_u32(self.syms["fsx"] + 0x124):
                    self._ret(0)

            def force_stale_back(_uc, _addr, _size, _ud):
                if not self.read_u32(self.syms["fsx"] + 0x124):
                    return
                if state["latched_fb"] is None:
                    cur_front = self.read_u32(fsx.GR2_SHADOW_PTR)
                    state["latched_fb"] = fsx.FB3_ADDR if cur_front == fsx.FB0_ADDR else fsx.FB0_ADDR
                if state["presents"] >= 1:
                    triggered["value"] = True
                    self._ret(state["latched_fb"])

            self.mu.hook_add(UC_HOOK_CODE, count_present, begin=v3_present_addr, end=v3_present_addr)
            if deny_offscreen:
                self.mu.hook_add(UC_HOOK_CODE, force_zero_offscreen, begin=offscreen_addr, end=offscreen_addr)
            self.mu.hook_add(UC_HOOK_CODE, force_stale_back, begin=back_addr, end=back_addr)

        fsx.R9Machine.__init__ = mutated_init
        return lambda: setattr(fsx.R9Machine, "__init__", original_init), triggered

    raise ValueError(f"unknown mutation: {name}")


def _run_release_sums_mutation(name: str) -> dict[str, object]:
    from verify_pipeline import validate_release_sha256sums

    case, description = TARGETS[name]
    task_tmp = Path(os.environ.get("FSX_TASK_TMPDIR", HERE.parent.parent / "tmp")).resolve()
    task_tmp.mkdir(parents=True, exist_ok=True)
    failure = "validator accepted a corrupted SHA256SUMS hash"
    caught = False
    with tempfile.TemporaryDirectory(prefix="mutation-release-sums-", dir=task_tmp) as temp:
        release = Path(temp) / "release"
        release.mkdir()
        payload = release / "payload.bin"
        payload.write_bytes(b"release sums mutation fixture")
        actual_hash = hashlib.sha256(payload.read_bytes()).hexdigest()
        wrong_hash = ("0" if actual_hash[0] != "0" else "1") + actual_hash[1:]
        sums_path = release / "SHA256SUMS.txt"
        sums_path.write_text(f"{wrong_hash}  release/payload.bin\n", encoding="utf-8")
        try:
            validate_release_sha256sums(release)
        except ValueError as exc:
            failure = str(exc)
            caught = "SHA-256 mismatch for release/payload.bin" in failure
    record = {"mutation": name, "description": description, "case": case,
              "injected": True, "caught": caught, "failure_excerpt": failure}
    print("MUTATION_RESULT " + json.dumps(record, sort_keys=True), flush=True)
    return record


def _run_build_release_hash_lock_mutation(name: str) -> dict[str, object]:
    from verify_pipeline import validate_build_release_sha256_locks

    case, description = TARGETS[name]
    task_tmp = Path(os.environ.get("FSX_TASK_TMPDIR", HERE.parent.parent / "tmp")).resolve()
    task_tmp.mkdir(parents=True, exist_ok=True)
    failure = "validator accepted a one-character-corrupted build_release.py lock"
    caught = False
    with tempfile.TemporaryDirectory(prefix="mutation-release-lock-", dir=task_tmp) as temp:
        root = Path(temp)
        release = root / "release"
        mapping = {
            "ZH_MAIN_RELEASE_SHA256": "zh/FTX-1/FTX-1_MAIN_V0113.SFL",
            "ZH_DISPLAY_RELEASE_SHA256": "zh/FTX-1/FTX-1_DISPLAY_V0110.SFL",
            "EN_MAIN_RELEASE_SHA256": "en/FTX-1/FTX-1_MAIN_V0113.SFL",
            "EN_DISPLAY_RELEASE_SHA256": "en/FTX-1/FTX-1_DISPLAY_V0110.SFL",
        }
        locks: dict[str, str] = {}
        for index, (name_key, relative) in enumerate(mapping.items()):
            path = release / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"release lock mutation fixture {index}".encode("ascii"))
            locks[name_key] = hashlib.sha256(path.read_bytes()).hexdigest()
        build_release = root / "build_release.py"
        source = "\n".join(f'{name_key} = "{digest}"'
                            for name_key, digest in locks.items()) + "\n"
        build_release.write_text(source, encoding="utf-8")
        validate_build_release_sha256_locks(release, build_release)

        first_hash = next(iter(locks.values()))
        wrong_hash = ("0" if first_hash[0] != "0" else "1") + first_hash[1:]
        build_release.write_text(source.replace(first_hash, wrong_hash, 1), encoding="utf-8")
        try:
            validate_build_release_sha256_locks(release, build_release)
        except ValueError as exc:
            failure = str(exc)
            caught = "SHA-256 lock mismatch" in failure
    record = {"mutation": name, "description": description, "case": case,
              "injected": True, "caught": caught, "failure_excerpt": failure}
    print("MUTATION_RESULT " + json.dumps(record, sort_keys=True), flush=True)
    return record


def _run_infrastructure_mutation(name: str) -> dict[str, object]:
    if name == "pipeline-release-sums-hash":
        return _run_release_sums_mutation(name)
    if name == "pipeline-release-hash-lock-one-char":
        return _run_build_release_hash_lock_mutation(name)
    case, description = TARGETS[name]
    copy_root = HERE.parent / "tmp" / "mutation-checks" / f"infrastructure-{name}-{os.getpid()}"
    if copy_root.exists():
        raise RuntimeError(f"refusing to overwrite existing mutation workspace: {copy_root}")
    copy_impl = copy_root / "impl"
    copy_impl.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(HERE, copy_impl, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    if name == "pipeline-dependency":
        _replace_once(
            copy_impl / "verify_pipeline.py",
            '             and all(status[dep]["status"] == "success" for dep in spec.get("deps", []))]',
            "]",
        )
    elif name == "pipeline-order":
        _replace_once(
            copy_impl / "verify_pipeline.py",
            '-float(status[name]["estimated_duration_seconds"])',
            'float(status[name]["estimated_duration_seconds"])',
        )
    elif name == "resource-jobs-floor":
        _replace_once(
            copy_impl / "test_resources.py",
            "memory_jobs = max(1, (mem_available - reserve_kib) // max(1, estimate))",
            "memory_jobs = (mem_available - reserve_kib) // max(1, estimate)",
        )
        _replace_once(
            copy_impl / "test_resources.py",
            "detected_jobs = max(1, min(idle_cpus, int(memory_jobs)))",
            "detected_jobs = min(idle_cpus, int(memory_jobs))",
        )
    else:
        raise ValueError(f"unknown infrastructure mutation: {name}")

    env = os.environ.copy()
    task_tmp = Path(env.get("FSX_TASK_TMPDIR", HERE.parent.parent / "tmp")).resolve()
    task_tmp.mkdir(parents=True, exist_ok=True)
    env["TMPDIR"] = str(task_tmp)
    env["FSX_TASK_TMPDIR"] = str(task_tmp)
    env["PYTHONPATH"] = str(copy_impl)
    ulimit_kb = int(env.get("FSX_TEST_ULIMIT_KB", "16000000"))
    command = ["bash", "-c", f'ulimit -v {ulimit_kb}; exec "$@"',
               "mutation-infrastructure-ulimit", sys.executable, "-m", "unittest", "-v", case]
    proc = subprocess.run(command, cwd=copy_impl, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=120)
    expected = {
        "pipeline-dependency": "a task must wait until every dependency succeeds",
        "pipeline-order": "ready tasks must use historical longest-processing-time order",
        "resource-jobs-floor": "jobs must stay clamped to one below the memory reserve",
    }[name]
    caught = proc.returncode != 0 and expected in proc.stdout
    record = {"mutation": name, "description": description, "case": case,
              "injected": True, "caught": caught, "mutated_copy": str(copy_impl),
              "failure_excerpt": proc.stdout[-1200:]}
    print("MUTATION_RESULT " + json.dumps(record, sort_keys=True), flush=True)
    return record



def _run_mutation(name: str) -> dict[str, object]:
    if name in INFRASTRUCTURE_MUTATIONS:
        return _run_infrastructure_mutation(name)
    if name in FIRMWARE_MUTATIONS:
        return _run_firmware_mutation(name)
    case, description = TARGETS[name]
    restore, triggered = _install_mutation(name)
    try:
        suite = unittest.defaultTestLoader.loadTestsFromName(case)
        result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
    finally:
        restore()

    trace = "\n".join(text for _test, text in result.failures + result.errors)
    caught = (not result.wasSuccessful() and triggered["value"]
              and EXPECTED_ASSERTIONS[name] in trace)
    record = {
        "mutation": name,
        "description": description,
        "case": case,
        "injected": triggered["value"],
        "caught": caught,
        "failure_excerpt": trace[-1200:],
    }
    print("MUTATION_RESULT " + json.dumps(record, sort_keys=True), flush=True)
    return record


def _set_memory_limit() -> None:
    limit = int(os.environ.get("FSX_TEST_ULIMIT_KB", "16000000")) * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def _replace_once(path: Path, old: str, new: str, *, count: int = 1) -> None:
    source = path.read_text(encoding="utf-8")
    found = source.count(old)
    if found < count:
        raise RuntimeError(f"{path}: expected at least {count} mutation sites, found {found}")
    source = source.replace(old, new, count)
    path.write_text(source, encoding="utf-8")


def _mutate_firmware_copy(name: str, copy_root: Path) -> None:
    module = copy_root / "impl" / "fsx_v3_module.c"
    fsx = copy_root / "impl" / "fsx.c"
    if name.startswith("w21-"):
        bridge_main = copy_root / "release-inputs" / "vendor" / "fxp" / "firmware" / "fxp_main.c"
        bridge_tx = copy_root / "impl" / "fsx_tx.c"
        fsu_host = copy_root / "impl" / "fsu_host.c"
        fsu_core = copy_root / "impl" / "fsu_service_core.c"
        if name == "w21-credit-window-one":
            _replace_once(
                bridge_tx,
                "send_link_pkt(FSX_OP_BRIDGE_CTL, FSX_BRIDGE_CTL_ON, 2u, 0u);",
                "send_link_pkt(FSX_OP_BRIDGE_CTL, FSX_BRIDGE_CTL_ON, 1u, 0u);",
            )
        elif name == "w21-credit-no-heal":
            _replace_once(
                fsu_host,
                "fsu_bridge_credit_return_value(tops, FSU_WINDOW);",
                "fsu_bridge_credit_return_value(tops, 1u);",
            )
        elif name == "w21-tx-gap-wait-removed":
            _replace_once(
                bridge_tx,
                "spin < TX_GAP_MAX_SPINS && uart_tx_gap_only()",
                "spin < 0u && uart_tx_gap_only()",
            )
        elif name == "w21-credit-early-return-revoked":
            _replace_once(
                fsu_host,
                "    if (return_credit_early != 0u)\n        (void)fsu_bridge_credit_return_value(tops, FSU_WINDOW);",
                "    if (return_credit_early != 0u)\n        (void)0;",
            )
        elif name == "w21-main-bridge-gate":
            _replace_once(
                bridge_main,
                "    if (!br->gate) {\n        br_enqueue_err(FXP_BRIDGE_ERR_CLOSED);\n        return;\n    }",
                "    if (0) {\n        br_enqueue_err(FXP_BRIDGE_ERR_CLOSED);\n        return;\n    }",
            )
        elif name == "w21-display-authoritative-gate":
            _replace_once(fsu_host, "    const uint16_t gate_status = host_gate_status(sh, 0u);",
                          "    (void)host_gate_status(sh, 0u);\n"
                          "    const uint16_t gate_status = FSU_HOST_GATE_OPEN;")
        elif name == "w21-ui-path-allowlist":
            _replace_once(
                fsu_core,
                '        if (segment_equals(folded, starts[i], ends[i], "UI") ||\n',
                '        if ((0u && segment_equals(folded, starts[i], ends[i], "UI")) ||\n',
            )
            _replace_once(
                fsu_core,
                "    if (is_data) {\n",
                '    if (count >= 4u && segment_equals(folded, starts[2], ends[2], "UI")) {\n'
                "        sc_memcpy(output, parts, (uint32_t)length + 1u);\n"
                "        return 0;\n"
                "    }\n"
                "    if (is_data) {\n",
            )
        elif name == "w21-enable-screen-confirmation":
            _replace_once(
                fsu_core,
                "        put_u16(reply_payload + 10, 0u); /* no radio-screen confirmation required */\n",
                "        put_u16(reply_payload + 10, 1u); /* injected confirmation requirement */\n",
            )
        elif name == "w21-exit-heartbeat":
            _replace_once(bridge_tx, "    g_tx_rt.link_active_mode = 0u;",
                          "    /* injected: retain active link mode */")
            _replace_once(bridge_tx, "    g_tx_rt.bridge_active &= 0x0Eu;",
                          "    /* injected: retain bridge active bit */")
        elif name == "w21-drop-credit":
            _replace_once(
                bridge_tx,
                "            tx_bridge_return_credit();\n            if (queue_full)\n                tx_bridge_busy_reply(packet + 3u, blen);",
                "            if (queue_full)\n                tx_bridge_busy_reply(packet + 3u, blen);",
            )
        elif name == "w21-e8-ack-claim":
            _replace_once(copy_root / "impl" / "hooks.S",
                          "    cmp r0, #0xE8\n", "    cmp r0, #0xE7\n")
        else:
            raise ValueError(f"unknown W21 mutation: {name}")
        return
    if name == "contract-r2-task-signature":
        _replace_once(module,
                      "return v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_CREATE), create_sig) &&",
                      "return 0u && v3_equal((const volatile uint8_t *)(uintptr_t)(V3_NORTI_BASE + V3_ROM_CREATE), create_sig) &&")
    elif name == "contract-b15-a8":
        _replace_once(fsx, "if (!dst_buf || max_samples == 0u || max_samples > 0x7FFFFFFFu ||",
                      "if (max_samples == 0u || max_samples > 0x7FFFFFFFu ||")
    elif name == "contract-b15-f5":
        _replace_once(module, "g_legacy->sd_is_mounted && g_legacy->sd_is_mounted() == 0u", "0u", count=5)
    elif name == "contract-b15-p1":
        # Batch 2a moved the launcher (and record_launch_failure) into the shell module.
        _replace_once(copy_root / "impl" / "fsx_shell.c",
                      "    set_reject_reason_ex(plugins[idx].filename, detail, 1u);",
                      "    set_reject_reason_ex(plugins[idx].filename, detail, 0u);")
    elif name.startswith("v31-"):
        shell = copy_root / "impl" / "fsx_shell.c"
        tx = copy_root / "impl" / "fsx_tx.c"
        if name == "v31-app-return-stop":
            _replace_once(shell,
                          "    g_shost->audiocap_disarm();\n    if (g_shost->tx_ops && g_shost->tx_ops->force_stop_all)\n        g_shost->tx_ops->force_stop_all();",
                          "    g_shost->audiocap_disarm();")
        elif name == "v31-back-soft-stop":
            _replace_once(shell,
                          "    g_shost->init_stack_canary();\n    (void)g_shost->close_all_plugin_fds();\n    g_shost->audiocap_disarm();\n    if (g_shost->tx_ops && g_shost->tx_ops->force_stop_all)\n        g_shost->tx_ops->force_stop_all();",
                          "    g_shost->init_stack_canary();\n    (void)g_shost->close_all_plugin_fds();\n    g_shost->audiocap_disarm();")
        elif name == "v31-sd-pull-stop":
            _replace_once(tx,
                          "        if (lease != FSX_V3_TX_IDLE || g_tx_rt.s.cw_tx_queued ||\n            g_tx_rt.s.swr_owned || LOAD(&fsx_rx_ring_enabled) || LOAD(&fsx_scope_enabled))\n            fsx_tx_force_stop_all();",
                          "        if (lease != FSX_V3_TX_IDLE || g_tx_rt.s.cw_tx_queued ||\n            g_tx_rt.s.swr_owned || LOAD(&fsx_rx_ring_enabled) || LOAD(&fsx_scope_enabled))\n            (void)0;")
        else:
            _replace_once(tx, "    fsx_tx_force_stop_all();\n    tx_bridge_diag_flush_internal(1u);\n    (void)fsx_tx_set_desktop_idle(0u, 0u);\n    g_tx_rt.link_active_mode = 0u;",
                          "    tx_bridge_diag_flush_internal(1u);\n    (void)fsx_tx_set_desktop_idle(0u, 0u);\n    g_tx_rt.link_active_mode = 0u;")
    elif name.startswith("v31a-"):
        if name == "v31a-fs-multiopen":
            _replace_once(module,
                          "if (index >= V3_MAX_FILES || open_files >= 2u)",
                          "if (index >= V3_MAX_FILES || open_files >= 1u)")
        elif name == "v31a-input-reserved":
            _replace_once(fsx,
                          "            if (code == KEY_BACK) {",
                          "            if (code == KEY_BACK && (fsx_key_passthrough_mask & (1u << 10u)) == 0u) {")
        elif name == "v31a-rtos-flag-reuse":
            _replace_once(module,
                          "(void)rom_clr_flg((uint32_t)flgid, 0u);\n    if (init_ptn != 0u)",
                          "(void)0;\n    if (init_ptn != 0u)")
            _replace_once(module,
                          "        if (g_flgs[(uint32_t)slot].waiters == 0u)\n"
                          "            (void)rom_clr_flg((uint32_t)flgid, 0u);",
                          "        if (g_flgs[(uint32_t)slot].waiters == 0u)\n"
                          "            (void)0;")
        elif name == "v31a-back-events":
            _replace_once(fsx, "fsx_back_mode = (mode != 0u) ? 1u : 0u;",
                          "fsx_back_mode = (mode != 0u) ? 0u : 0u;")
        elif name == "v31a-back-stop-scope":
            _replace_once(fsx, "fsx_tx_stop_for_back();", "fsx_tx_force_stop_all();")
        elif name == "v31a-back-long-not-delivered":
            _replace_once(
                fsx,
                "                        /* Heartbeat advanced: not a hard hang; force exit grace path. */\n"
                "                        fsx_back_pending = 1u;\n"
                "                        fsx_back_grace_ticks = 0u;",
                "                        /* Heartbeat advanced: not a hard hang; force exit grace path. */\n"
                "                        push_key_ring(code, subtype);\n"
                "                        fsx_back_pending = 1u;\n"
                "                        fsx_back_grace_ticks = 0u;",
            )
        elif name == "v31a-radio-unknown-zero":
            _replace_once(module,
                          "    if (!live_valid)\n        return FSX_V3_OK;",
                          "    if (!live_valid) {\n        out->filter_hz = 2400u;\n        return FSX_V3_OK;\n    }")
        elif name == "v31a-lease-cap":
            _replace_once(module,
                          "if (clamped.max_lease_ms == 0u || clamped.max_lease_ms > 30000u)",
                          "if (clamped.max_lease_ms == 0u)")
            _replace_once(copy_root / "impl" / "fsx_tx.c",
                          "if (lease_ms > 30000u)",
                          "if (0u && lease_ms > 30000u)")
    elif name == "v31b-sync-exit-wakeup":
        _replace_once(module,
                      "static void release_all_sync_waiters(void)\n{\n    if (!g_rom_sync_ok)\n        return;",
                      "static void release_all_sync_waiters(void)\n{\n    if (1 || !g_rom_sync_ok)\n        return;")
    elif name == "w2a-rom-sig-guard":
        _replace_once(copy_root / "impl" / "fsx_tx.c",
                      '        "bl fsx_rom_sig_equal\\n"',
                      '        "movs r0, #1\\n"')
    elif name == "w2c-fake-defaults":
        _replace_once(module,
                      "    out->my_grid[0] = '\\0';\n",
                      "    out->my_grid[0] = '\\0';\n"
                      "    out->cw_pitch_hz = 900u;\n"
                      "    out->filter_hz = 2400u;\n")
    elif name == "w2d-exit-resource-recovery":
        _replace_once(copy_root / "impl" / "fsx_shell.c",
                      "if (fs && fs->struct_size >= offsetof(fsx_v3_font_service_t, suspend_file) + sizeof(fs->suspend_file) &&\n"
                      "        fs->suspend_file)\n"
                      "        (void)fs->suspend_file();",
                      "(void)0;")
        _replace_once(copy_root / "impl" / "fsx_shell.c",
                      "desktop_recover_resources();",
                      "(void)0;")
        _replace_once(copy_root / "impl" / "fsx_v3_module.c",
                      "(void)fsx_v3_font_suspend_file_locked();",
                      "(void)0;")
    elif name == "w2e-mkdir-existing":
        _replace_once(module,
                      "    if (g_legacy && g_legacy->sd_opendir && g_legacy->sd_closedir) {\n"
                      "        void *dp = g_legacy->sd_opendir(win_path);\n"
                      "        if (dp) {\n"
                      "            (void)g_legacy->sd_closedir(dp);\n"
                      "            g_fs_last_error = FSX_V3_OK;\n"
                      "            resource_unlock();\n"
                      "            return FSX_V3_OK;\n"
                      "        }\n"
                      "    }\n",
                      "    /* mutated: reject already-existing protected dirs */\n")
    elif name.startswith(("u2-", "u3-", "u4-", "u5-")):
        shell = copy_root / "impl" / "fsx_shell.c"
        abi = copy_root / "impl" / "fsx_shell_abi.h"
        if name in ("u2-scan-limit", "u2-launch-last"):
            _replace_once(abi, "#define MAX_PLUGINS         40u",
                          "#define MAX_PLUGINS         39u")
        elif name == "u2-icon-chunk":
            _replace_once(shell, "#define ICON_PREFETCH_CHUNK_BYTES 512u",
                          "#define ICON_PREFETCH_CHUNK_BYTES 1024u")
        elif name == "u2-case-sort-sensitive":
            _replace_once(shell,
                          "        char la = sh_ascii_tolower(*pa);\n"
                          "        char lb = sh_ascii_tolower(*pb);",
                          "        char la = *pa;\n"
                          "        char lb = *pb;")
        elif name == "u3-page-roundtrip":
            _replace_once(shell,
                          "    sh_copy_bytes((uint8_t *)icon_rgb_ptr(slot), (const volatile uint8_t *)src,\n"
                          "                  FXA_ICON_PIXELS * 2u);",
                          "    (void)src; /* injected: omit RGB565 primary-cache copy */")
        elif name == "u3-blank-placeholder":
            _replace_once(shell,
                          "        draw_icon_placeholder(target, dx, dy, sz);",
                          "                draw_default_icon(target, dx, dy, sz, idx, is_pressed ? 215u : 255u);")
        elif name == "u3-app-handoff":
            _replace_once(shell, "        icon_secondary_valid[i] = 0u;",
                          "        icon_secondary_valid[i] = 1u;")
        elif name == "u3-secondary-refill":
            _replace_once(shell, "#define ICON_PREFETCH_CHUNK_BYTES 512u",
                          "#define ICON_PREFETCH_CHUNK_BYTES 1024u")
        elif name == "u4-secondary-present":
            _replace_once(shell,
                          "                icon_primary_copy_from_secondary(idx);\n"
                          "                /* Secondary pixels were already drawn on the page; this copy is invisible. */\n"
                          "                return 0u;",
                          "                icon_primary_copy_from_secondary(idx);\n"
                          "                /* injected: redraw after cache copy */\n"
                          "                return ICON_PREFETCH_FULL_REDRAW;")
        elif name == "u4-fast-dial":
            _replace_once(shell,
                          "            int32_t next_page = (int32_t)g_shost->fsx->cur_page + page_delta;",
                          "            int32_t next_page = (int32_t)g_shost->fsx->cur_page +\n"
                          "                                ((page_delta > 0) ? 1 : -1);")
        elif name == "u4-full-icon-redraw":
            _replace_once(shell,
                          "            render_and_present_launcher_icon(icon_ready_idx);",
                          "            render_and_present_launcher(0u); /* injected full redraw */")
        elif name == "u5-no-icon-default":
            _replace_once(shell,
                          "        draw_default_icon(target, dx, dy, sz, idx, is_pressed ? 215u : 255u);",
                          "        draw_icon_placeholder(target, dx, dy, sz);")
    elif name == "w8-top-strip-no-bg-restore":
        shell = copy_root / "impl" / "fsx_shell.c"
        _replace_once(shell,
                      "        fill_desktop_bg_rect(fb, 0, 0, (int32_t)DISPLAY_W, (int32_t)DESKTOP_TOP_STRIP_HEIGHT);\n",
                      "        /* injected: skip top-strip background restoration */\n")
    elif name == "w8-old-prefetch-pacing":
        shell = copy_root / "impl" / "fsx_shell.c"
        _replace_once(shell,
                      "#define ICON_SECONDARY_WARMUP_FRAMES 0u\n#define ICON_BACKGROUND_DELAY_LOOPS 1u",
                      "#define ICON_SECONDARY_WARMUP_FRAMES 32u\n#define ICON_BACKGROUND_DELAY_LOOPS 8u")
    elif name == "w8-no-sync-page-turn":
        shell = copy_root / "impl" / "fsx_shell.c"
        _replace_once(shell,
                      "            preload_current_page_icons_sync();\n            redraw = 1u;",
                      "            /* injected: omit synchronous page icon completion */\n            redraw = 1u;")
    elif name == "w10-fb1-pending-borrow":
        shell = copy_root / "impl" / "fsx_shell.c"
        _replace_once(shell,
                      "           g_shost->anim_io_mode != 0 &&\n"
                      "           *g_shost->single_layer != 0u && *g_shost->anim_io_mode == 0u &&\n"
                      "           g_shost->fsx->swap_ready != 0u && g_shost->fsx->in_plugin == 0u &&\n",
                      "           *g_shost->single_layer != 0u && g_shost->fsx->in_plugin == 0u &&\n")
    elif name == "w10-fb1-mx1-no-swap-ready":
        shell = copy_root / "impl" / "fsx_shell.c"
        _replace_once(shell,
                      "           g_shost->fsx->swap_ready != 0u && g_shost->fsx->in_plugin == 0u &&\n",
                      "           g_shost->fsx->in_plugin == 0u &&\n")
    elif name == "w10-fb1-mx2-no-anim-idle":
        shell = copy_root / "impl" / "fsx_shell.c"
        _replace_once(shell,
                      "           *g_shost->single_layer != 0u && *g_shost->anim_io_mode == 0u &&\n",
                      "           *g_shost->single_layer != 0u &&\n")
    elif name == "w10-page-flip-no-sync":
        shell = copy_root / "impl" / "fsx_shell.c"
        _replace_once(shell,
                      "            preload_current_page_icons_sync();\n            redraw = 1u;",
                      "            /* injected: omit synchronous page icon completion */\n            redraw = 1u;")
    elif name == "w11-no-band-save":
        _replace_once(fsx,
                      "        h->regions[2].size = SCOPE_BAND_EXT_BYTES;",
                      "        h->regions[2].size = SCOPE_BAND_BYTES; "
                      "/* injected: omit panel rows */")
    elif name == "w11-no-fb2-band-save":
        _replace_once(
            fsx,
            "    uint32_t mask = use_scope_band != 0u ?\n"
            "                    (SWAP_REGION_LEAN_MASK | SWAP_REGION_SCOPE_BAND |\n"
            "                     SWAP_REGION_FB2_GRID_BAND) :\n",
            "    uint32_t mask = use_scope_band != 0u ?\n"
            "                    (SWAP_REGION_LEAN_MASK | SWAP_REGION_SCOPE_BAND) "
            "/* injected: omit FB2 grid band */ :\n",
        )
    elif name == "w11-band-one-row-short":
        _replace_once(fsx,
                      "#define SCOPE_BAND_Y1       421u /* exclusive; keep the stock refresh margin */",
                      "#define SCOPE_BAND_Y1       420u /* injected one-row-short band */")
    elif name == "w11-panel-band-y0":
        _replace_once(fsx,
                      "#define PANEL_BAND_Y0       146u /* ATT/IPO/DNF/AGC and filter-panel rows */",
                      "#define PANEL_BAND_Y0       215u /* injected panel-band-start fault */")
    elif name == "w11-no-gr1-band-clean":
        _replace_once(
            fsx,
            "    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(\n"
            "        (void *)(uintptr_t)(front + row_offset), r->size);\n",
            "    /* injected: omit GR1 front-band D-cache clean */\n",
        )
    elif name == "w11-no-fb2-band-clean":
        _replace_once(
            fsx,
            "        CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(\n"
            "            (void *)(uintptr_t)swap_ctx.hdr.regions[3].ram_addr, SCOPE_BAND_BYTES);\n",
            "        /* injected: omit FB2 grid-band D-cache clean */\n",
        )
    elif name == "w11-restore-before-frame":
        _replace_once(fsx,
                      "    if (swap_ctx.anim_io_error == 0u && swap_ctx.async_region >= 7u)\n"
                      "        swap_ctx.anim_io_mode = 0u;",
                      "    if (swap_ctx.anim_io_error == 0u && swap_ctx.async_region >= 7u) {\n"
                      "        swap_ctx.anim_io_mode = 0u;\n"
                      "        (void)swap_restore_scope_band_after_frame();\n"
                      "    }")
    elif name == "w11-band-failure-reboots":
        _replace_once(
            fsx,
            "    append_fsx_log(swap_band_log_level, swap_band_log_code,\n"
            "                   swap_band_log_subsystem, swap_band_log_target,\n"
            "                   swap_band_log_detail);\n"
            "    return 0u;",
            "    swap_restore_reboot_fallback();")
    elif name.startswith("w6b-"):
        if name == "w6b-ma":
            source = fsx.read_text(encoding="utf-8")
            start = "    uint32_t stock_ok =\n"
            end = "fsx_rom_sig_equal(VDC5_CHANGE_READ, vdc_change_read_sig);"
            if source.count(start) != 1:
                raise RuntimeError(f"{fsx}: expected one lean ROM signature check block")
            lo = source.index(start)
            hi = source.index(end, lo) + len(end)
            fsx.write_text(source[:lo] + "    uint32_t stock_ok = 1u;" + source[hi:], encoding="utf-8")
        elif name == "w6b-mb":
            _replace_once(
                fsx,
                "        for (uint32_t i = 0u; i < SNAPSHOT_SIZE; ++i)\n"
                "            radio_page[i] = 0u;\n",
                "        (void)radio_page;\n",
            )
        elif name == "w6b-mc":
            _replace_once(
                fsx,
                "    if (swap_ctx.async_offset == 0u) {\n"
                "        swap_ctx.async_region_crc = 0xFFFFFFFFu;\n"
                "        if (swap_fseek(fp, r->file_offset) != 0)\n"
                "            return 0u;\n"
                "    }\n"
                "    uint32_t rem = r->size - swap_ctx.async_offset;\n"
                "    uint32_t chunk = (rem > SWAP_CHUNK_BYTES) ? SWAP_CHUNK_BYTES : rem;\n"
                "    uint8_t *dst",
                "    if (swap_ctx.async_offset == 0u)\n"
                "        swap_ctx.async_region_crc = 0xFFFFFFFFu;\n"
                "    if (swap_fseek(fp, r->file_offset + swap_ctx.async_offset) != 0)\n"
                "        return 0u;\n"
                "    uint32_t rem = r->size - swap_ctx.async_offset;\n"
                "    uint32_t chunk = (rem > SWAP_CHUNK_BYTES) ? SWAP_CHUNK_BYTES : rem;\n"
                "    uint8_t *dst",
            )
        else:
            raise ValueError(f"unknown W6b mutation: {name}")
    elif name == "w6c-a-tail-pool-boundary":
        _replace_once(
            fsx,
            "    pool_segs[1].base = tail_pool_start;\n"
            "    pool_segs[1].size = swap_idle ? (A_TAIL_CANARY_ADDR - tail_pool_start) : 0u;",
            "    pool_segs[1].base = A_TAIL_START;\n"
            "    pool_segs[1].size = swap_idle ? (A_TAIL_CANARY_ADDR - A_TAIL_START) : 0u;",
        )
    elif name == "w6c-cold-code-cache-order":
        _replace_once(
            fsx,
            "    /* The compatibility probe is cold code. Publish the verified bytes and\n"
            "       invalidate I-cache/branch prediction before the first cold instruction. */\n"
            "    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(\n"
            "        (void *)(uintptr_t)COLD_CODE_ADDR, meta.size);\n"
            "    CALL(void (*)(uint32_t, uint32_t), CACHE_INV_ICACHE)(0u, 0u);\n"
            "    __asm__ volatile(\"dsb sy\\n\\tisb sy\" ::: \"memory\");\n",
            "    /* injected: cold code cache sync delayed until after first call */\n",
        )
    elif name == "w6c-module-no-icache-invalidate":
        _replace_once(
            fsx,
            "    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(\n"
            "        (void *)(uintptr_t)FSX_V3_MODULE_LOAD_ADDR, header.image_size + header.bss_size);\n"
            "    CALL(void (*)(uint32_t, uint32_t), CACHE_INV_ICACHE)(0u, 0u);\n",
            "    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(\n"
            "        (void *)(uintptr_t)FSX_V3_MODULE_LOAD_ADDR, header.image_size + header.bss_size);\n"
            "    /* injected: omit module I-cache/branch-predictor invalidation */\n",
        )
    elif name == "w6c-app-no-icache-invalidate":
        shell = copy_root / "impl" / "fsx_shell.c"
        _replace_once(
            shell,
            "    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(\n"
            "        (void *)(uintptr_t)FSX_V3_APP_LOAD_ADDR, header.code_size + header.bss_size);\n"
            "    CALL(void (*)(uint32_t, uint32_t), CACHE_INV_ICACHE)(0u, 0u);\n",
            "    CALL(void (*)(void *, uint32_t), CACHE_CLEAN_DCACHE)(\n"
            "        (void *)(uintptr_t)FSX_V3_APP_LOAD_ADDR, header.code_size + header.bss_size);\n"
            "    /* injected: omit app I-cache/branch-predictor invalidation */\n",
        )
    else:
        raise ValueError(f"unknown firmware mutation: {name}")


def _build_artifact_hashes(copy_root: Path) -> dict[str, object]:
    sfl = copy_root / "out" / "FTX-1_DISPLAY_V0110.SFL"
    if not sfl.is_file():
        raise RuntimeError(f"mutated build produced no SFL: {sfl}")
    elfs = sorted(
        (path for root in (copy_root / "out", copy_root / "tmp")
         if root.is_dir() for path in root.rglob("*.elf") if path.is_file()),
        key=lambda path: path.relative_to(copy_root).as_posix(),
    )
    if not elfs:
        raise RuntimeError(f"mutated build produced no ELF files: {copy_root}")
    return {
        "sfl_sha256": hashlib.sha256(sfl.read_bytes()).hexdigest(),
        "elf_sha256": {
            path.relative_to(copy_root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in elfs
        },
    }


def _run_firmware_mutation(name: str) -> dict[str, object]:
    from v3_test_support import (
        ensure_sq9pd_display_sfl,
        resolve_fonts_dir,
        resolve_stock_display_sfl,
        resolve_zh_baseline_sfl,
        resolve_zig,
    )
    case, description = TARGETS[name]
    stock_sfl = resolve_stock_display_sfl(HERE.parent)
    en_sfl = ensure_sq9pd_display_sfl(HERE.parent)
    zh_sfl = resolve_zh_baseline_sfl(HERE.parent)
    if stock_sfl is None or en_sfl is None or zh_sfl is None:
        raise RuntimeError(
            "Missing official/baseline DISPLAY SFL for firmware mutation; "
            "set FSX_STOCK_BASELINE_SFL and FSX_ZH_BASELINE_SFL"
        )
    task_tmp = Path(os.environ.get("FSX_TASK_TMPDIR", HERE.parent / "tmp")).resolve()
    task_tmp.mkdir(parents=True, exist_ok=True)
    copy_root = task_tmp / "mutation-checks" / f"{name}-{os.getpid()}"
    if copy_root.exists():
        raise RuntimeError(f"refusing to overwrite existing mutation workspace: {copy_root}")
    copy_root.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(HERE.parent, copy_root,
                    ignore=shutil.ignore_patterns("tmp", "out", "__pycache__", ".git", "release-root"))
    stock_dst = copy_root / "apps" / "tmp" / "sq9pd-v35" / "FTX-1_DISPLAY_V0110.SFL"
    stock_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(en_sfl, stock_dst)
    (copy_root / "tmp").mkdir(exist_ok=True)
    _mutate_firmware_copy(name, copy_root)

    env = os.environ.copy()
    task_tmp = Path(env.get("FSX_TASK_TMPDIR", HERE.parent.parent / "tmp")).resolve()
    env["TMPDIR"] = str(task_tmp)
    env["FSX_TASK_TMPDIR"] = str(task_tmp)
    env["FSX_TMP_BUILD_ROOT"] = str(copy_root / "tmp")
    if (env.get("FSX_BUILD_CCACHE") == "1"
            and shutil.which("ccache") and shutil.which("clang")):
        env.setdefault("CCACHE_DIR", env.get("FSX_CCACHE_DIR", str(task_tmp / "ccache")))
        env["CCACHE_BASEDIR"] = str(copy_root)
        env.setdefault("CCACHE_COMPILERCHECK", "content")
    if name.startswith("w10-"):
        env["FSX_SWAP_LEAN"] = "0"
    else:
        env.setdefault("FSX_SWAP_LEAN", "1")
    env["FSX_FXP_ROOT"] = str(copy_root / "release-inputs" / "vendor" / "fxp")
    zig = resolve_zig(HERE.parent)
    if zig is not None:
        env.setdefault("FXP_ZIG", str(zig))
    if not env.get("FXP_RX_TOOLCHAIN"):
        rx_gcc = shutil.which("rx-elf-gcc")
        if rx_gcc:
            env["FXP_RX_TOOLCHAIN"] = str(Path(rx_gcc).resolve().parent)
    fonts_dir = resolve_fonts_dir(HERE.parent)
    if fonts_dir is not None:
        env.setdefault("FSX_FONTS_DIR", str(fonts_dir))
    env["FSX_STOCK_BASELINE_SFL"] = str(stock_sfl.resolve())
    env["FSX_ZH_BASELINE_SFL"] = str(zh_sfl.resolve())
    env["FSX_EN_BASELINE_SFL"] = str(stock_dst)
    env["PYTHONPATH"] = os.pathsep.join((str(copy_root / "impl"), str(copy_root / "apps"),
                                         env.get("PYTHONPATH", "")))
    build_log = copy_root / "tmp" / "mutation-build.log"
    py = sys.executable
    with build_log.open("w", encoding="utf-8") as log:
        build = subprocess.run(
            [py, "-u", "impl/build_r9.py"],
            cwd=copy_root, env=env, stdout=log, stderr=subprocess.STDOUT,
            timeout=900, preexec_fn=_set_memory_limit,
        )
    if build.returncode != 0:
        raise RuntimeError(f"mutated firmware build failed; see {build_log}")
    artifact_hashes = _build_artifact_hashes(copy_root)
    proc = subprocess.run(
        [py, "-m", "unittest", "-v", case],
        cwd=copy_root / "impl", env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, timeout=900, preexec_fn=_set_memory_limit,
    )
    output = proc.stdout
    expected = {
        "contract-r2-task-signature": "probe did not start",
        "contract-b15-a8": "api_audiocap_arm(NULL) must return 0",
        "contract-b15-f5": "Pull read must return",
        "contract-b15-p1": "missing log entry",
        "v31-app-return-stop": "application return handler must force-stop TX",
        "v31-back-soft-stop": "desktop soft-hang reentry must stop TX",
        "v31-sd-pull-stop": "SD card removal path must force-stop active TX",
        "v31-shutdown-stop": "shutdown: active TX must send TX_STOP",
        "v31-return-radio-stop": "return-radio: active TX must send TX_STOP",
        "v31-module-missing-stop": "module-missing: active TX must send TX_STOP",
        "v31a-fs-multiopen": "v3.1 filesystem operations or font handle restoration failed",
        "v31a-input-reserved": "reserved BACK key must never be bypassed to stock E0",
        "v31a-rtos-flag-reuse": "app did not reach delay",
        "v31a-back-events": "app-declared short BACK mode must be active while the app runs",
        "v31a-back-stop-scope": "handled BACK must leave the receive ring enabled",
        "v31a-back-long-not-delivered": "HANDLES_BACK app must not receive LONG_PRESS after exit",
        "v31a-radio-unknown-zero": "app did not reach delay",
        "v31a-lease-cap": "a requested 180 s lease must be capped at 30 s",
        "v31b-sync-exit-wakeup": "sync exit wakeup must unblock waiters and return cleanly",
        "w2a-rom-sig-guard": "mismatched ROM signature must skip STOCK_UART_TX_RESET",
        "w2c-fake-defaults": "Unknown CW pitch must be zero until a valid source is available",
        "w2d-exit-resource-recovery": "desktop exit recovery must reload current page icons synchronously",
        "w2e-mkdir-existing": "mkdir on an already-existing directory must return FSX_V3_OK",
        "u2-scan-limit": "U2 cap mismatch for 40 files",
        "u2-icon-chunk": "A slow-card read step exceeded its 512 B frame budget.",
        "u2-launch-last": "The shell launched an app other than sorted entry 40.",
        "u2-case-sort-sensitive": "U2 filenames must be sorted case-insensitively.",
        "u3-page-roundtrip": "Secondary-cached page icon had the wrong primary RGB565 pixels.",
        "u3-blank-placeholder": "Unloaded app slots must use the blank placeholder.",
        "u3-app-handoff": "Secondary icon valid bit survived app-pool handoff.",
        "u3-secondary-refill": "A background secondary refill read exceeded 512 B.",
        "u4-secondary-present": "must produce exactly one present.",
        "u4-fast-dial": "The first presented frame was not the final page.",
        "u4-full-icon-redraw": "Background icon completion must use the single-cell renderer.",
        "u5-no-icon-default": "No-icon app must render default icon pixels in the first frame.",
        "w6b-ma": "Compatibility failure or overlay must select full SWAP and save all regions.",
        "w6b-mb": "Lean exit must clear RADIO_INIT_BUF before the first stock frame.",
        "w6b-mc": "Full async SWAP region",
        "w6c-a-tail-pool-boundary": "A-tail pool must start at or beyond the 64-byte-aligned cold extension end.",
        "w6c-cold-code-cache-order": "I-cache execution hazard",
        "w6c-module-no-icache-invalidate": "I-cache execution hazard",
        "w6c-app-no-icache-invalidate": "I-cache execution hazard",
        "w8-top-strip-no-bg-restore": "Repeated top-only refreshes must not accumulate translucent pixels.",
        "w8-old-prefetch-pacing": "The next page must be fully prefetched before the FUNC dial flips it.",
        "w8-no-sync-page-turn": "Final page 1 is incomplete: icon slot 0 is not ready.",
        "w10-fb1-pending-borrow": "The launcher must not borrow FB1 before full SWAP saves it.",
        "w10-page-flip-no-sync": "The pending-SWAP frame must contain all visible page icons.",
        "w10-fb1-mx1-no-swap-ready": (
            "FB1 was written while SWAP was not ready, including the page turn and background prefetch."),
        "w10-fb1-mx2-no-anim-idle": (
            "FB1 was written while animation I/O was active, including the page turn and background prefetch."),
        "w11-no-band-save": "GR1 history must cover the panel rows and the 215..420 scope band.",
        "w11-no-fb2-band-save": "Scope lean must save B1, B0, both history bands, and the top panel band.",
        "w11-band-one-row-short": "GR1 history must cover the panel rows and the 215..420 scope band.",
        "w11-panel-band-y0": "The GR1 band must include the panel rows y=146..214 on every lean page.",
        "w11-no-gr1-band-clean": "CACHE_CLEAN_DCACHE must cover the GR1 front extended-band writeback.",
        "w11-no-fb2-band-clean": "CACHE_CLEAN_DCACHE must cover the FB2 grid writeback range.",
        "w11-restore-before-frame": "Framebuffer history must not be restored before the first completed stock frame.",
        "w11-band-failure-reboots": "A failed scope history writeback must never reboot the radio.",
        "w21-credit-window-one": "fsx_tx_enter_mode must emit BRIDGE_CTL_ON",
        "w21-credit-early-return-revoked": "credit must be emitted before fsu_service_handle starts",
        "w21-tx-gap-wait-removed": "both window requests must finish in one poll",
        "w21-credit-no-heal": "one surviving credit must restore the full window",
        "w21-main-bridge-gate": "closed bridge must return CLOSED before queue-credit checks",
        "w21-display-authoritative-gate": "DISPLAY gate must run before file service and app-active requests must stay busy",
        "w21-ui-path-allowlist": "UI subtree must remain outside the path allowlist",
        "w21-enable-screen-confirmation": "HELLO must advertise that screen confirmation is not required",
        "w21-exit-heartbeat": "fsx_tx_poll must not emit bridge heartbeat after leaving mode",
        "w21-drop-credit": "DISPLAY must return one bridge credit when dropping E9",
        "w21-e8-ack-claim": "FSX custom E8 opcode 0x02 must reach raw checksum",
    }[name]
    caught = proc.returncode != 0 and expected in output
    record = {"mutation": name, "description": description, "case": case,
              "injected": True, "caught": caught, "mutated_copy": str(copy_root),
              "build_log": str(build_log), "artifact_hashes": artifact_hashes,
              "failure_excerpt": output[-1200:]}
    print("MUTATION_RESULT " + json.dumps(record, sort_keys=True), flush=True)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mutation", nargs="?", choices=(*TARGETS, "all"))
    parser.add_argument("--result-file", type=Path)
    parser.add_argument("--jobs", type=int, help="parallel mutation workers; defaults to shared resource plan")
    parser.add_argument("--mem-reserve-gb", type=float)
    parser.add_argument("--assume-cpus", type=int)
    parser.add_argument("--assume-mem-gb", type=float)
    parser.add_argument("--plan-only", action="store_true", help="print the resource plan without running")
    parser.add_argument("--worker", choices=tuple(TARGETS), help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker:
        _set_memory_limit()
        result = _run_mutation(args.worker)
        return 0 if result["caught"] else 1
    if args.mutation is None:
        if not args.plan_only:
            parser.error("mutation must be one of the named checks or all")

    names = (list(TARGETS) if args.mutation in (None, "all") else [args.mutation])
    plan_already_printed = os.environ.get("FSX_RESOURCE_PLAN_PRINTED") == "1"
    if plan_already_printed:
        class _PoolPlan:
            jobs = int(os.environ.get("FSX_TEST_JOBS", "1"))
        plan = _PoolPlan()
    else:
        workloads = [TARGETS[name][0] for name in names]
        plan = detect_resource_plan(
            stats_path=HERE / "test_stats.json",
            workload_cases=workloads,
            jobs_override=args.jobs,
            mem_reserve_gb=args.mem_reserve_gb,
            assume_cpus=args.assume_cpus,
            assume_mem_gb=args.assume_mem_gb,
        )
        print_plan(plan)
    if args.plan_only:
        print(f"变异工作集: {len(names)} 项")
        return 0

    if args.mutation == "all":
        results_by_name = {}
        ulimit_kb = int(os.environ.get("FSX_TEST_ULIMIT_KB", "16000000"))
        for batch_start in range(0, len(names), plan.jobs):
            batch = names[batch_start:batch_start + plan.jobs]
            children = {
                name: subprocess.Popen(
                    ["bash", "-c", f"ulimit -v {ulimit_kb}; exec \"$@\"", "mutation-ulimit",
                     sys.executable, str(Path(__file__).resolve()), "--worker", name],
                    cwd=HERE, env=os.environ.copy(), stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True,
                )
                for name in batch
            }
            for name in batch:
                proc = children[name]
                output, _ = proc.communicate()
                print(output, end="")
                record = None
                for line in output.splitlines():
                    if line.startswith("MUTATION_RESULT "):
                        record = json.loads(line[len("MUTATION_RESULT "):])
                if record is None:
                    record = {"mutation": name, "description": TARGETS[name][1],
                              "case": TARGETS[name][0], "injected": False, "caught": False,
                              "failure_excerpt": f"worker exited {proc.returncode} without a result"}
                results_by_name[name] = record
        results = [results_by_name[name] for name in names]
    else:
        _set_memory_limit()
        results = [_run_mutation(name) for name in names]
    if args.result_file:
        args.result_file.parent.mkdir(parents=True, exist_ok=True)
        args.result_file.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n",
                                    encoding="utf-8")
    return 0 if all(item["caught"] for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

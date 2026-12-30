# 测试分层清单

每个发现的用例恰好一行。`platform` 与 `apps` 都是 full 发布门槛的组成部分。

| 用例 | 层级 | 理由 |
|---|---|---|
| `test_fsx_r9.FSXR9FullTests.test_01_r13_single_layer_desktop_disables_gr0_gr1_and_flips_gr2` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_01_r13_single_layer_desktop_disables_gr0_gr1_and_flips_gr2 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_02_r13_single_layer_selects_gr2_flm2_when_shadow_zero` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_02_r13_single_layer_selects_gr2_flm2_when_shadow_zero 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_03_r13_unidentified_gr2_uses_fb0_fallback_without_gr1_drawing` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_fsx_r9.test_03_r13_unidentified_gr2_uses_fb0_fallback_without_gr1_drawing 直接检查（T2/T3/T4） |
| `test_fsx_r9.FSXR9FullTests.test_04_r4_stack_canary_and_high_water` | platform | 平台门槛：检查栈或保护字的完整性及越界告警；由 test_fsx_r9.test_04_r4_stack_canary_and_high_water 直接检查（M7） |
| `test_fsx_r9.FSXR9FullTests.test_05_r4_exit_button_calls_stock_shutdown_and_back_key_r12` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_fsx_r9.test_05_r4_exit_button_calls_stock_shutdown_and_back_key_r12 直接检查（T2/T3/T4） |
| `test_fsx_r9.FSXR9FullTests.test_06_r4_no_p12_0x604c9d00_stock_s4_and_exact_diff_vs_v2dev` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_06_r4_no_p12_0x604c9d00_stock_s4_and_exact_diff_vs_v2dev 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_07_r4_key_chain_wup_tsk_call_state` | platform | 平台门槛：验证按键、触摸、旋钮钩子与输入事件边界；由 test_fsx_r9.test_07_r4_key_chain_wup_tsk_call_state 直接检查（A3） |
| `test_fsx_r9.FSXR9FullTests.test_08_r4_sender_short_press_interleave_and_page_50` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_08_r4_sender_short_press_interleave_and_page_50 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_09_r4_active_sender_swallows_non_power_keys` | platform | 平台门槛：验证按键、触摸、旋钮钩子与输入事件边界；由 test_fsx_r9.test_09_r4_active_sender_swallows_non_power_keys 直接检查（A3） |
| `test_fsx_r9.FSXR9FullTests.test_100_w10_full_swap_pending_page_flip_presents_one_complete_frame` | platform | 平台门槛：验证 full SWAP、FB1 独立保护状态和完整帧翻页 |
| `test_fsx_r9.FSXR9FullTests.test_101_w10_cold_page_flip_presents_complete_frame_after_swap` | platform | 平台门槛：验证 full SWAP、FB1 独立保护状态和完整帧翻页 |
| `test_fsx_r9.FSXR9FullTests.test_102_w10_full_swap_pending_back_and_forth_pages_are_atomic` | platform | 平台门槛：验证 full SWAP、FB1 独立保护状态和完整帧翻页 |
| `test_fsx_r9.FSXR9FullTests.test_103_w10_fb1_not_borrowed_when_swap_is_not_ready` | platform | 平台门槛：验证 full SWAP、FB1 独立保护状态和完整帧翻页 |
| `test_fsx_r9.FSXR9FullTests.test_104_w10_fb1_not_borrowed_during_async_restore` | platform | 平台门槛：验证 full SWAP、FB1 独立保护状态和完整帧翻页 |
| `test_fsx_r9.FSXR9FullTests.test_105_w11_scope_band_bad_front_drops_band_without_reboot` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_105_w11_scope_band_bad_front_drops_band_without_reboot 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_105_w8_top_strip_redraw_restores_background_without_accumulation` | platform | 平台门槛：验证顶部横条局部刷新恢复背景且不累积半透明像素 |
| `test_fsx_r9.FSXR9FullTests.test_106_title_bar_buttons_are_legible_and_radio_data_is_gone` | platform | 平台门槛：标题栏按钮对比度、字高与触摸区一致，桌面不再显示频率等电台数据 |
| `test_fsx_r9.FSXR9FullTests.test_106_w11_scope_band_read_failure_drops_band_without_reboot` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_106_w11_scope_band_read_failure_drops_band_without_reboot 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_107_w11_scope_band_crc_failure_drops_band_without_reboot` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_fsx_r9.test_107_w11_scope_band_crc_failure_drops_band_without_reboot 直接检查（P1/P2/P3） |
| `test_fsx_r9.FSXR9FullTests.test_108_w11_legacy_scope_header_remains_valid` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_fsx_r9.test_108_w11_legacy_scope_header_remains_valid 直接检查（P1/P2/P3） |
| `test_fsx_r9.FSXR9FullTests.test_109_w11_plain_lean_preserves_top_panel_band` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_109_w11_plain_lean_preserves_top_panel_band 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_10_r4_non_func_sender_exhaustively_equivalent_35x3x2` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_10_r4_non_func_sender_exhaustively_equivalent_35x3x2 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_110_w11_legacy_scope_grid_header_remains_valid` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_fsx_r9.test_110_w11_legacy_scope_grid_header_remains_valid 直接检查（P1/P2/P3） |
| `test_fsx_r9.FSXR9FullTests.test_11_r4_queue_overflow_flushes_and_returns_idle` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_fsx_r9.test_11_r4_queue_overflow_flushes_and_returns_idle 直接检查（T2/T3/T4） |
| `test_fsx_r9.FSXR9FullTests.test_12_r4_touch_gate_byte_equivalent_and_legacy_ee_ef_filter` | platform | 平台门槛：验证按键、触摸、旋钮钩子与输入事件边界；由 test_fsx_r9.test_12_r4_touch_gate_byte_equivalent_and_legacy_ee_ef_filter 直接检查（A3） |
| `test_fsx_r9.FSXR9FullTests.test_13_r4_root_hook_without_request_preserves_original_call` | platform | 平台门槛：验证按键/钩子路径保留原厂恢复边界；由 test_fsx_r9.test_13_r4_root_hook_without_request_preserves_original_call 直接检查（T3/F6） |
| `test_fsx_r9.FSXR9FullTests.test_14_r4_root_sleep_return_replays_original_ldr_and_preserves_regs` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_fsx_r9.test_14_r4_root_sleep_return_replays_original_ldr_and_preserves_regs 直接检查（T2/T3/T4） |
| `test_fsx_r9.FSXR9FullTests.test_15_r5_256_label_equivalence_vs_v17` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_15_r5_256_label_equivalence_vs_v17 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_16_r5_app_softkey_main_screen_intercept_and_non_main_passthrough` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_fsx_r9.test_16_r5_app_softkey_main_screen_intercept_and_non_main_passthrough 直接检查（P1/P2/P3） |
| `test_fsx_r9.FSXR9FullTests.test_17_v3_demo_launch_present_and_return` | platform | 平台门槛：用随包 v3 可执行包覆盖真实加载器入口、present 翻页和 BACK 回桌面链路（P3/M3/T2）；最小退出/资源路径另由 contract probes 覆盖 |
| `test_fsx_r9.FSXR9FullTests.test_18_r5_sd_busy_and_bad_v3_crc_rejection` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_fsx_r9.test_18_r5_sd_busy_and_bad_v3_crc_rejection 直接检查（R1/F5） |
| `test_fsx_r9.FSXR9FullTests.test_19_r5_radio_state_15_opcode_gate_blocks_0x43` | platform | 平台门槛：验证平台互斥信号量跨应用进出保持可用；由 test_fsx_r9.test_19_r5_radio_state_15_opcode_gate_blocks_0x43 直接检查（R3） |
| `test_fsx_r9.FSXR9FullTests.test_20_r5_pool_alloc_excludes_stack_font_atlas_b2_and_fb2` | platform | 平台门槛：核对画布/帧缓冲/FB2 的边界与保留区排除；由 test_fsx_r9.test_20_r5_pool_alloc_excludes_stack_font_atlas_b2_and_fb2 直接检查（M2/M3/M5） |
| `test_fsx_r9.FSXR9FullTests.test_21_r5_vfp_cpacr_stuck_zero_graceful_fallback` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_fsx_r9.test_21_r5_vfp_cpacr_stuck_zero_graceful_fallback 直接检查（T2/T3/T4） |
| `test_fsx_r9.FSXR9FullTests.test_22_r5_fxv3_packages_and_data_animation_artifacts` | platform | 平台门槛：验证动画数据校验、缺失回退和显示切换；由 test_fsx_r9.test_22_r5_fxv3_packages_and_data_animation_artifacts 直接检查（F3） |
| `test_fsx_r9.FSXR9FullTests.test_23_r6_data_animation_playback_keyframes_and_gif` | platform | 平台门槛：验证动画数据校验、缺失回退和显示切换；由 test_fsx_r9.test_23_r6_data_animation_playback_keyframes_and_gif 直接检查（F3） |
| `test_fsx_r9.FSXR9FullTests.test_24_r6_splash_touch_does_not_skip_full_animation` | platform | 平台门槛：验证动画数据校验、缺失回退和显示切换；由 test_fsx_r9.test_24_r6_splash_touch_does_not_skip_full_animation 直接检查（F3） |
| `test_fsx_r9.FSXR9FullTests.test_25_r13_missing_or_corrupt_animation_skips_and_sample_runs` | platform | 平台门槛：验证动画数据校验、缺失回退和显示切换；由 test_fsx_r9.test_25_r13_missing_or_corrupt_animation_skips_and_sample_runs 直接检查（F3） |
| `test_fsx_r9.FSXR9FullTests.test_26_r13_two_page_desktop_uses_func_dial_not_touch_arrows` | platform | 平台门槛：验证按键、触摸、旋钮钩子与输入事件边界；由 test_fsx_r9.test_26_r13_two_page_desktop_uses_func_dial_not_touch_arrows 直接检查（A3） |
| `test_fsx_r9.FSXR9FullTests.test_27_r6_icon_press_zoom_freqhud_and_return_anim` | apps | 应用层：检查 FREQHUD/VFPBENCH/AUDIOCAP 自身绘制或采集结果；平台 API 契约由探针覆盖（A1/A8） |
| `test_fsx_r9.FSXR9FullTests.test_28_r6_vfpbench_execution_and_return` | apps | 应用层：检查 FREQHUD/VFPBENCH/AUDIOCAP 自身绘制或采集结果；平台 API 契约由探针覆盖（A1/A8） |
| `test_fsx_r9.FSXR9FullTests.test_29_r6_reject_corrupt_icon_bad_header_and_oversize` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_fsx_r9.test_29_r6_reject_corrupt_icon_bad_header_and_oversize 直接检查（P1/P2/P3） |
| `test_fsx_r9.FSXR9FullTests.test_30_r6_empty_sd_state_and_rescan` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_fsx_r9.test_30_r6_empty_sd_state_and_rescan 直接检查（R1/F5） |
| `test_fsx_r9.FSXR9FullTests.test_31_r7_p0_1_real_touch_up_ev1_zero_zero_clicks_not_drags` | platform | 平台门槛：验证按键、触摸、旋钮钩子与输入事件边界；由 test_fsx_r9.test_31_r7_p0_1_real_touch_up_ev1_zero_zero_clicks_not_drags 直接检查（A3） |
| `test_fsx_r9.FSXR9FullTests.test_32_r7_p0_2_leftover_app_tap_does_not_shorten_splash` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_fsx_r9.test_32_r7_p0_2_leftover_app_tap_does_not_shorten_splash 直接检查（P1/P2/P3） |
| `test_fsx_r9.FSXR9FullTests.test_33_r7_p0_3_physical_power_key_0x031f_passes_through_while_active` | platform | 平台门槛：验证按键、触摸、旋钮钩子与输入事件边界；由 test_fsx_r9.test_33_r7_p0_3_physical_power_key_0x031f_passes_through_while_active 直接检查（A3） |
| `test_fsx_r9.FSXR9FullTests.test_34_r7_p1_idle_10s_zero_redraws` | platform | 平台门槛：验证绘图、画布呈现与可见帧缓冲隔离；由 test_fsx_r9.test_34_r7_p1_idle_10s_zero_redraws 直接检查（A1/M3） |
| `test_fsx_r9.FSXR9FullTests.test_35_r7_p1_paged_font_load_and_corrupt_fallback` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_fsx_r9.test_35_r7_p1_paged_font_load_and_corrupt_fallback 直接检查（T2/T3/T4） |
| `test_fsx_r9.FSXR9FullTests.test_36_r8_splash_to_desktop_dual_buffer_identical_and_no_flicker` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_36_r8_splash_to_desktop_dual_buffer_identical_and_no_flicker 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_37_r8_power_long_press_main_silence_calls_0x60414468` | platform | 平台门槛：验证按键/钩子路径保留原厂恢复边界；由 test_fsx_r9.test_37_r8_power_long_press_main_silence_calls_0x60414468 直接检查（T3/F6） |
| `test_fsx_r9.FSXR9FullTests.test_38_r8_power_short_press_or_active_main_does_not_poweroff` | platform | 平台门槛：验证按键/钩子路径保留原厂恢复边界；由 test_fsx_r9.test_38_r8_power_short_press_or_active_main_does_not_poweroff 直接检查（T3/F6） |
| `test_fsx_r9.FSXR9FullTests.test_39_t7_3_poll_touch_raw_calls_0x60404c60_and_saves_diag` | platform | 平台门槛：验证按键、触摸、旋钮钩子与输入事件边界；由 test_fsx_r9.test_39_t7_3_poll_touch_raw_calls_0x60404c60_and_saves_diag 直接检查（A3） |
| `test_fsx_r9.FSXR9FullTests.test_40_t7_3_raw5_atomic_tap_raw6_release_and_raw4_repress` | platform | 平台门槛：验证租约句柄有效期、释放和槽位回收；由 test_fsx_r9.test_40_t7_3_raw5_atomic_tap_raw6_release_and_raw4_repress 直接检查（R4） |
| `test_fsx_r9.FSXR9FullTests.test_41_t7_3_drag_does_not_flip_page_func_dial_does` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_41_t7_3_drag_does_not_flip_page_func_dial_does 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_42_t7_3_full_cell_hitboxes_for_each_page_and_wide_buttons` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_42_t7_3_full_cell_hitboxes_for_each_page_and_wide_buttons 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_43_r13_touch_dev_page_removed_from_platform` | platform | 平台门槛：验证按键、触摸、旋钮钩子与输入事件边界；由 test_fsx_r9.test_43_r13_touch_dev_page_removed_from_platform 直接检查（A3） |
| `test_fsx_r9.FSXR9FullTests.test_43a_touchcal_is_packaged_as_v3_for_runtime_lifecycle_suite` | apps | 应用层：检查 TOUCHCAL 示例包元数据（P4） |
| `test_fsx_r9.FSXR9FullTests.test_44_t8_3_encoder_hook_inactive_byte_equivalent_5types_pos_neg` | platform | 平台门槛：验证按键、触摸、旋钮钩子与输入事件边界；由 test_fsx_r9.test_44_t8_3_encoder_hook_inactive_byte_equivalent_5types_pos_neg 直接检查（A3） |
| `test_fsx_r9.FSXR9FullTests.test_45_t8_3_encoder_hook_active_forwards_dials_and_enc_claim` | platform | 平台门槛：验证按键、触摸、旋钮钩子与输入事件边界；由 test_fsx_r9.test_45_t8_3_encoder_hook_active_forwards_dials_and_enc_claim 直接检查（A3） |
| `test_fsx_r9.FSXR9FullTests.test_46_t8_3_key_event_ring_and_pop_key_event` | platform | 平台门槛：验证按键、触摸、旋钮钩子与输入事件边界；由 test_fsx_r9.test_46_t8_3_key_event_ring_and_pop_key_event 直接检查（A3） |
| `test_fsx_r9.FSXR9FullTests.test_47_t8_4b_audiocap_passthrough_when_disarmed` | apps | 应用层：检查 FREQHUD/VFPBENCH/AUDIOCAP 自身绘制或采集结果；平台 API 契约由探针覆盖（A1/A8） |
| `test_fsx_r9.FSXR9FullTests.test_48_t8_4b_audiocap_armed_copies_samples_and_counts_overflow` | apps | 应用层：检查 FREQHUD/VFPBENCH/AUDIOCAP 自身绘制或采集结果；平台 API 契约由探针覆盖（A1/A8） |
| `test_fsx_r9.FSXR9FullTests.test_49_t7_2_power_wait_until_released_and_telemetry` | platform | 平台门槛：验证租约句柄有效期、释放和槽位回收；由 test_fsx_r9.test_49_t7_2_power_wait_until_released_and_telemetry 直接检查（R4） |
| `test_fsx_r9.FSXR9FullTests.test_50_t7_2_power_wait_8s_timeout_still_calls_0x60414468` | platform | 平台门槛：验证按键/钩子路径保留原厂恢复边界；由 test_fsx_r9.test_50_t7_2_power_wait_8s_timeout_still_calls_0x60414468 直接检查（T3/F6） |
| `test_fsx_r9.FSXR9FullTests.test_51_abi_v6_host_table_remains_private_to_v3_bridge` | platform | 平台门槛：核对 ABI/平台版本、能力门控与包兼容性；由 test_fsx_r9.test_51_abi_v6_host_table_remains_private_to_v3_bridge 直接检查（V1/V2/V4） |
| `test_fsx_r9.FSXR9FullTests.test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo` | platform | 平台门槛：检查栈或保护字的完整性及越界告警；由 test_fsx_r9.test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo 直接检查（M7） |
| `test_fsx_r9.FSXR9FullTests.test_53_abi_v4_sd_fat_wrappers_read_write_seek_dir` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_fsx_r9.test_53_abi_v4_sd_fat_wrappers_read_write_seek_dir 直接检查（R1/F5） |
| `test_fsx_r9.FSXR9FullTests.test_54_root_and_restore_ram_write_watch` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_fsx_r9.test_54_root_and_restore_ram_write_watch 直接检查（F4） |
| `test_fsx_r9.FSXR9FullTests.test_55_t7_1_swap_roundtrip_entry0_0x60443ae8` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_fsx_r9.test_55_t7_1_swap_roundtrip_entry0_0x60443ae8 直接检查（F4） |
| `test_fsx_r9.FSXR9FullTests.test_56_t7_1_swap_roundtrip_entry1_0x60443b14` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_fsx_r9.test_56_t7_1_swap_roundtrip_entry1_0x60443b14 直接检查（F4） |
| `test_fsx_r9.FSXR9FullTests.test_57_t7_1_swap_fault_fallbacks` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_fsx_r9.test_57_t7_1_swap_fault_fallbacks 直接检查（F4） |
| `test_fsx_r9.FSXR9FullTests.test_58_r13_optional_exit_data_file_and_missing_fallback_skips` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_fsx_r9.test_58_r13_optional_exit_data_file_and_missing_fallback_skips 直接检查（R1/F5） |
| `test_fsx_r9.FSXR9FullTests.test_59_t7_2_power_long_press_root_fix_and_wup_suppress` | platform | 平台门槛：验证按键/钩子路径保留原厂恢复边界；由 test_fsx_r9.test_59_t7_2_power_long_press_root_fix_and_wup_suppress 直接检查（T3/F6） |
| `test_fsx_r9.FSXR9FullTests.test_60_launcher_displays_only_first_10_plugins` | platform | 平台门槛：验证 U2/U3 分页缓存、FB1 池交还、占位绘制和 SD 预算 |
| `test_fsx_r9.FSXR9FullTests.test_61_t8_4b_audiocap_real_d1_header_768_0x01f4_and_1998_1999_boundary` | apps | 应用层：检查 FREQHUD/VFPBENCH/AUDIOCAP 自身绘制或采集结果；平台 API 契约由探针覆盖（A1/A8） |
| `test_fsx_r9.FSXR9FullTests.test_62_mem_regions_excludes_active_b0_offscreen_canvas` | platform | 平台门槛：核对画布/帧缓冲/FB2 的边界与保留区排除；由 test_fsx_r9.test_62_mem_regions_excludes_active_b0_offscreen_canvas 直接检查（M2/M3/M5） |
| `test_fsx_r9.FSXR9FullTests.test_62_touch_during_swap_animations_preserves_all_regions` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_fsx_r9.test_62_touch_during_swap_animations_preserves_all_regions 直接检查（F4） |
| `test_fsx_r9.FSXR9FullTests.test_63_r13c_bilingual_sfl_keeps_cold_image_region_and_binds_swap_payload` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_fsx_r9.test_63_r13c_bilingual_sfl_keeps_cold_image_region_and_binds_swap_payload 直接检查（F4） |
| `test_fsx_r9.FSXR9FullTests.test_63_u2_scan_limits_sorting_and_header_only_reads` | platform | 平台门槛：验证 U2/U3 分页缓存、FB1 池交还、占位绘制和 SD 预算 |
| `test_fsx_r9.FSXR9FullTests.test_64_r13c_swap_io_uses_delay_budget_and_prepaints_animation_frames` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_fsx_r9.test_64_r13c_swap_io_uses_delay_budget_and_prepaints_animation_frames 直接检查（F4） |
| `test_fsx_r9.FSXR9FullTests.test_64_u2_page_icon_cache_is_chunked_bounded_and_evictable` | platform | 平台门槛：验证 U2/U3 分页缓存、FB1 池交还、占位绘制和 SD 预算 |
| `test_fsx_r9.FSXR9FullTests.test_65_r13c_bad_cold_code_crc_fails_closed_as_missing_swap` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_fsx_r9.test_65_r13c_bad_cold_code_crc_fails_closed_as_missing_swap 直接检查（F4） |
| `test_fsx_r9.FSXR9FullTests.test_65_u2_launches_the_40th_sorted_app_after_paging` | platform | 平台门槛：验证 U2/U3 分页缓存、FB1 池交还、占位绘制和 SD 预算 |
| `test_fsx_r9.FSXR9FullTests.test_66_r13c_cross_language_swap_fails_closed_and_shows_mismatch` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_fsx_r9.test_66_r13c_cross_language_swap_fails_closed_and_shows_mismatch 直接检查（F4） |
| `test_fsx_r9.FSXR9FullTests.test_66_u2_mixed_case_sort_and_truncation_boundary` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_66_u2_mixed_case_sort_and_truncation_boundary 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_67_data_animation_rejects_bad_crc_oversize_and_zero_frames` | platform | 平台门槛：验证动画数据校验、缺失回退和显示切换；由 test_fsx_r9.test_67_data_animation_rejects_bad_crc_oversize_and_zero_frames 直接检查（F3） |
| `test_fsx_r9.FSXR9FullTests.test_68_v3_module_reservation_is_excluded_from_b1_pool_and_mem_regions` | platform | 平台门槛：验证契约 R5 的平台边界；由 test_fsx_r9.test_68_v3_module_reservation_is_excluded_from_b1_pool_and_mem_regions 直接检查（R5） |
| `test_fsx_r9.FSXR9FullTests.test_69_r14_slow_sd_block_cost_above_frame_budget_still_progresses` | platform | 平台门槛：验证平台互斥信号量跨应用进出保持可用；由 test_fsx_r9.test_69_r14_slow_sd_block_cost_above_frame_budget_still_progresses 直接检查（R3） |
| `test_fsx_r9.FSXR9FullTests.test_70_fast_display_timeline` | platform | 平台门槛：验证绘图、画布呈现与可见帧缓冲隔离；由 test_fsx_r9.test_70_fast_display_timeline 直接检查（A1/M3） |
| `test_fsx_r9.FSXR9FullTests.test_70_large_plugin_power_notice_never_writes_b0_canvas` | platform | 平台门槛：核对画布/帧缓冲/FB2 的边界与保留区排除；由 test_fsx_r9.test_70_large_plugin_power_notice_never_writes_b0_canvas 直接检查（M2/M3/M5） |
| `test_fsx_r9.FSXR9FullTests.test_70_missing_animation_keeps_radio_until_desktop` | platform | 平台门槛：验证动画数据校验、缺失回退和显示切换；由 test_fsx_r9.test_70_missing_animation_keeps_radio_until_desktop 直接检查（F3） |
| `test_fsx_r9.FSXR9FullTests.test_70_slow_display_timeline` | platform | 平台门槛：验证绘图、画布呈现与可见帧缓冲隔离；由 test_fsx_r9.test_70_slow_display_timeline 直接检查（A1/M3） |
| `test_fsx_r9.FSXR9FullTests.test_71_r15_v1_and_v3_plugin_exit_keeps_front_until_animation_flip` | platform | 平台门槛：验证动画数据校验、缺失回退和显示切换；由 test_fsx_r9.test_71_r15_v1_and_v3_plugin_exit_keeps_front_until_animation_flip 直接检查（F3） |
| `test_fsx_r9.FSXR9FullTests.test_71_u3_secondary_cache_serves_11_and_40_app_page_roundtrips` | platform | 平台门槛：验证 U2/U3 分页缓存、FB1 池交还、占位绘制和 SD 预算 |
| `test_fsx_r9.FSXR9FullTests.test_72_r15_end_to_end_v1_v3_back_exit_display_timeline` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_fsx_r9.test_72_r15_end_to_end_v1_v3_back_exit_display_timeline 直接检查（T2/T3/T4） |
| `test_fsx_r9.FSXR9FullTests.test_72_u3_unloaded_app_slots_render_blank_placeholders` | platform | 平台门槛：验证 U2/U3 分页缓存、FB1 池交还、占位绘制和 SD 预算 |
| `test_fsx_r9.FSXR9FullTests.test_73_r15d_slow_sd_entry_to_first_frame_within_budget` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_fsx_r9.test_73_r15d_slow_sd_entry_to_first_frame_within_budget 直接检查（R1/F5） |
| `test_fsx_r9.FSXR9FullTests.test_73_u3_app_pool_handoff_invalidates_secondary_and_keeps_primary` | platform | 平台门槛：验证 U2/U3 分页缓存、FB1 池交还、占位绘制和 SD 预算 |
| `test_fsx_r9.FSXR9FullTests.test_74_u3_secondary_refills_in_background_with_512_byte_reads` | platform | 平台门槛：验证 U2/U3 分页缓存、FB1 池交还、占位绘制和 SD 预算 |
| `test_fsx_r9.FSXR9FullTests.test_75_u4_11_and_40_app_page_flip_presents_one_complete_frame` | platform | 平台门槛：验证 U4 逐帧翻页、最终页合并和单格图标补填 |
| `test_fsx_r9.FSXR9FullTests.test_76_u4_fast_func_dial_delta_presents_only_the_last_page` | platform | 平台门槛：验证 U4 逐帧翻页、最终页合并和单格图标补填 |
| `test_fsx_r9.FSXR9FullTests.test_77_u4_background_icon_refill_changes_only_its_grid_cell` | platform | 平台门槛：验证 U4 逐帧翻页、最终页合并和单格图标补填 |
| `test_fsx_r9.FSXR9FullTests.test_78_t6_real_launch_clears_secondary_cache_and_restores_page_images` | platform | 平台门槛：真实启动 FB1 探针并返回，验证契约 M（内存）的二级缓存失效与图标行为 |
| `test_fsx_r9.FSXR9FullTests.test_79_t6_removed_launch_invalidation_fails_on_cache_and_pixels` | platform | 平台门槛：真实启动 FB1 探针并返回，验证契约 M（内存）的二级缓存失效与图标行为 |
| `test_fsx_r9.FSXR9FullTests.test_80_u5_missing_icon_defaults_and_failures_commit_locally` | platform | 平台门槛：验证无图标默认图、载入占位和图标失败后的单格恢复 |
| `test_fsx_r9.FSXR9FullTests.test_81_w4b_sub_dial_selects_across_pages_and_press_launches` | platform | 平台门槛：验证 SUB DIAL 跨分页选择与按压启动（A3） |
| `test_fsx_r9.FSXR9FullTests.test_82_w8_idle_prefetches_the_next_page_before_flip` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_82_w8_idle_prefetches_the_next_page_before_flip 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_83_w8_app_return_restarts_next_page_prefetch` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_fsx_r9.test_83_w8_app_return_restarts_next_page_prefetch 直接检查（P1/P2/P3） |
| `test_fsx_r9.FSXR9FullTests.test_84_w8_page_turn_synchronously_fills_unready_icons` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_84_w8_page_turn_synchronously_fills_unready_icons 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_85_w8_continuous_touch_yields_to_background_prefetch` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_fsx_r9.test_85_w8_continuous_touch_yields_to_background_prefetch 直接检查（T2/T3/T4） |
| `test_fsx_r9.FSXR9FullTests.test_90_v313_unsupported_page_and_timeout_refresh_before_layer_enable` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_90_v313_unsupported_page_and_timeout_refresh_before_layer_enable 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_91_v313_crc32_combine_matches_stream_crc` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_fsx_r9.test_91_v313_crc32_combine_matches_stream_crc 直接检查（P1/P2/P3） |
| `test_fsx_r9.FSXR9FullTests.test_92_w6b_bad_stock_rom_signatures_force_full_swap` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_fsx_r9.test_92_w6b_bad_stock_rom_signatures_force_full_swap 直接检查（F4） |
| `test_fsx_r9.FSXR9FullTests.test_93_w6b_overlay_screen_forces_full_swap` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_fsx_r9.test_93_w6b_overlay_screen_forces_full_swap 直接检查（F4） |
| `test_fsx_r9.FSXR9FullTests.test_94_w6c_a_tail_cold_extension_stays_read_only_through_pool_lease_and_exit` | platform | 平台门槛：验证契约 R5 的平台边界；由 test_fsx_r9.test_94_w6c_a_tail_cold_extension_stays_read_only_through_pool_lease_and_exit 直接检查（R5） |
| `test_fsx_r9.FSXR9FullTests.test_95_w11_scope_mode_40_saves_history_band` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_95_w11_scope_mode_40_saves_history_band 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_96_w11_scope_mode_80_saves_history_band` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_96_w11_scope_mode_80_saves_history_band 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_97_w11_scope_mode_c0_saves_history_band` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_97_w11_scope_mode_c0_saves_history_band 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_98_w11_live_scope_mode_alone_saves_history_band` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_98_w11_live_scope_mode_alone_saves_history_band 直接检查（M1/F6） |
| `test_fsx_r9.FSXR9FullTests.test_99_w11_cached_scope_mode_alone_saves_history_band` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_fsx_r9.test_99_w11_cached_scope_mode_alone_saves_history_band 直接检查（M1/F6） |
| `test_dmrdiag.DMRDiagTests.test_01_dmrdiag_v3_metadata_and_payload_checks` | apps | 应用层：test_dmrdiag 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_dmrdiag.DMRDiagTests.test_02_desktop_launch_render_back_and_nor_safety` | apps | 应用层：test_dmrdiag 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_dmrdiag.DMRDiagTests.test_03_v16_sample_equivalence_and_structural_negative_logs` | apps | 应用层：test_dmrdiag 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_dmrdiag.DMRDiagTests.test_04_single_and_positive_batch_samples_write_verified_outputs` | apps | 应用层：test_dmrdiag 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_dmrdiag.DMRDiagTests.test_05_pagination_encoder_and_func_navigation_remain_live` | apps | 应用层：test_dmrdiag 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_dmrdiag.DMRDiagTests.test_06_missing_sd_and_corrupt_request_fail_safely` | apps | 应用层：test_dmrdiag 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_dmrdiag.DMRDiagTests.test_07_mid_batch_sd_removal_and_retry_keeps_desktop_live` | apps | 应用层：test_dmrdiag 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_dmrdiag.DMRDiagTests.test_08_write_open_close_and_readback_faults_release_handles` | apps | 应用层：test_dmrdiag 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_dmrdiag.DMRDiagTests.test_09_user_cancel_during_batch_is_safe_and_retryable` | apps | 应用层：test_dmrdiag 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_dmrdiag.DMRDiagTests.test_10_expected_error_codes_and_v1_code_compatibility` | apps | 应用层：test_dmrdiag 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_dmrdiag.DMRDiagTests.test_11_device_fixture_and_fixed_sample_are_consumed_by_v3_app` | apps | 应用层：test_dmrdiag 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_3d_apps.Test3DApps.test_01_cube3d_v3_package_integrity` | apps | 应用层：test_3d_apps 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_3d_apps.Test3DApps.test_02_cube3d_render_modes_encoder_soak_exit_and_fb_write_guard` | apps | 应用层：test_3d_apps 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_3d_apps.Test3DApps.test_03_cube3d_launch_animation_has_no_glyph_boxes` | apps | 应用层：test_3d_apps 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_3d_apps.Test3DApps.test_04_cube3d_warm_frames_have_zero_font_io_and_match_r13b_budget` | apps | 应用层：test_3d_apps 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_3d_apps.Test3DApps.test_05_demo3_presents_within_one_framebuffer` | apps | 应用层：test_3d_apps 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_3d_apps.Test3DApps.test_05_probe_presents_within_one_framebuffer` | apps | 应用层：test_3d_apps 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_sysinfo.SysinfoStandaloneTests.test_00_sysinfo_production_package_has_v3_metadata` | apps | 应用层：检查 SYSINFO 自身输出与包元数据（P4） |
| `test_sysinfo.SysinfoRealFSXTests.test_01_desktop_pages_render_visible_nonblack_frames` | apps | 应用层：在真实桌面中检查 SYSINFO 页面内容与基准功能（P4）；平台生命周期由最小探针覆盖 |
| `test_sysinfo.SysinfoRealFSXTests.test_02_input_page_clear_button_and_encoder_api_stay_live` | apps | 应用层：在真实桌面中检查 SYSINFO 页面内容与基准功能（P4）；平台生命周期由最小探针覆盖 |
| `test_sysinfo.SysinfoRealFSXTests.test_04_sd_unmounted_and_open_failure_are_graceful` | apps | 应用层：在真实桌面中检查 SYSINFO 页面内容与基准功能（P4）；平台生命周期由最小探针覆盖 |
| `test_sysinfo.SysinfoRealFSXTests.test_05_vfp_disabled_uses_safe_desktop_renderer` | apps | 应用层：在真实桌面中检查 SYSINFO 页面内容与基准功能（P4）；平台生命周期由最小探针覆盖 |
| `test_sysinfo.SysinfoRealFSXTests.test_06_reboot_button_routes_through_platform_shutdown` | apps | 应用层：在真实桌面中检查 SYSINFO 页面内容与基准功能（P4）；平台生命周期由最小探针覆盖 |
| `test_sysinfo.SysinfoRealFSXTests.test_07_real_desktop_runs_all_pages_benchmark_and_returns` | apps | 应用层：在真实桌面中检查 SYSINFO 页面内容与基准功能（P4）；平台生命周期由最小探针覆盖 |
| `test_sysinfo.SysinfoRealFSXTests.test_08_signature_policy_scan_keeps_sysinfo_package_clean` | apps | 应用层：在真实桌面中检查 SYSINFO 页面内容与基准功能（P4）；平台生命周期由最小探针覆盖 |
| `test_audiocap.TestAudiocap.test_01_fxa_package_footprint_and_vfp` | apps | 应用层：test_audiocap 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_audiocap.TestAudiocap.test_02_production_package_uses_fxv3_runtime` | apps | 应用层：test_audiocap 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_audiocap.TestAudiocap.test_03_standalone_abi_v4_auto_stop_5s_and_wav_save` | apps | 应用层：test_audiocap 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_audiocap.TestAudiocap.test_04_fm_and_data_fm_mode_tagged_wav_txt` | apps | 应用层：test_audiocap 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_audiocap.TestAudiocap.test_05_exit_reboot_while_armed_and_gr2_fallback_and_unmounted_sd` | apps | 应用层：test_audiocap 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_audiocap.TestAudiocap.test_06_signature_policy_negative_scan` | apps | 应用层：test_audiocap 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_r12.FsxR12Tests.test_01_r12_thumb_aeabi_div_shims_edge_cases` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_02_r12_2_1_dial_tuning_claim_and_freq_readback` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_03_audiocap_back_exit_and_relaunch` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_03_cube3d_back_exit_and_relaunch` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_03_demo_back_exit_and_relaunch` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_03_dmrdiag_back_exit_and_relaunch` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_03_freqhud_back_exit_and_relaunch` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_03_sysinfo_back_exit_and_relaunch` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_03_touchcal_back_exit_and_relaunch` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_03_vfpbench_back_exit_and_relaunch` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_04_audiocap_v3_recording_back_and_write_handle_cleanup` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_05_r12_2_2_desktop_back_swap_roundtrip_and_discard_guards` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_06_r12_2_2_20_forced_back_roundtrips_constant_pool_and_stack` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_07_r13_sdx_gr2_single_layer_bmp_numbering_persistence_and_toast` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_08_capture_inside_audiocap_plugin` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_08_capture_inside_cube3d_plugin` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_08_capture_inside_demo_plugin` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_08_capture_inside_dmrdiag_plugin` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_08_capture_inside_freqhud_plugin` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_08_capture_inside_sysinfo_plugin` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_08_capture_inside_touchcal_plugin` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_08_capture_inside_vfpbench_plugin` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_r12.FsxR12Tests.test_08_r13_png_option_is_ignored_and_bmp_capture_stays_safe` | apps | 逐个验证随包应用的功能或兼容性 |
| `test_plugin_render_guard.PluginRenderPolicyTests.test_all_packaged_plugins_select_cacheable_render_target` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_plugin_render_guard.test_all_packaged_plugins_select_cacheable_render_target 直接检查（P1/P2/P3） |
| `test_plugin_render_guard.PluginRenderPolicyTests.test_cube3d_uses_r12_top_bar_and_tap_target` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_plugin_render_guard.test_cube3d_uses_r12_top_bar_and_tap_target 直接检查（M1/F6） |
| `test_plugin_render_guard.PluginRenderPolicyTests.test_production_sd_package_contains_only_v3_apps` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_plugin_render_guard.test_production_sd_package_contains_only_v3_apps 直接检查（R1/F5） |
| `test_plugin_render_guard.PluginRenderPolicyTests.test_render_buffer_selectors_enforce_renderer_class` | platform | 平台门槛：验证绘图、画布呈现与可见帧缓冲隔离；由 test_plugin_render_guard.test_render_buffer_selectors_enforce_renderer_class 直接检查（A1/M3） |
| `test_run_tests_memory.MemoryAdmissionTests.test_default_reserve_is_four_gib_and_gate_adds_two_gib` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_run_tests_memory.test_default_reserve_is_four_gib_and_gate_adds_two_gib 直接检查（M1/F6） |
| `test_run_tests_memory.MemoryAdmissionTests.test_eta_scales_history_by_observed_pace` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_run_tests_memory.test_eta_scales_history_by_observed_pace 直接检查（M1/F6） |
| `test_run_tests_memory.MemoryAdmissionTests.test_eta_uses_history_for_queued_work_and_active_remaining` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_run_tests_memory.test_eta_uses_history_for_queued_work_and_active_remaining 直接检查（M1/F6） |
| `test_run_tests_memory.MemoryAdmissionTests.test_latency_priority_selects_top_historical_durations` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_run_tests_memory.test_latency_priority_selects_top_historical_durations 直接检查（M1/F6） |
| `test_run_tests_memory.MemoryAdmissionTests.test_memavailable_gate_reserves_system_headroom_before_each_launch` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_run_tests_memory.test_memavailable_gate_reserves_system_headroom_before_each_launch 直接检查（M1/F6） |
| `test_run_tests_memory.MemoryAdmissionTests.test_status_payload_reports_counts_running_case_and_eta` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_run_tests_memory.test_status_payload_reports_counts_running_case_and_eta 直接检查（M1/F6） |
| `test_run_tests_memory.MemoryAdmissionTests.test_worker_priority_reserves_normal_nice_for_longest_cases` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_run_tests_memory.test_worker_priority_reserves_normal_nice_for_longest_cases 直接检查（M1/F6） |
| `test_run_tests_memory.MemoryAdmissionTests.test_worker_utilization_is_relative_to_slot_wall_time` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_run_tests_memory.test_worker_utilization_is_relative_to_slot_wall_time 直接检查（M1/F6） |
| `test_v3.V3FormatTests.test_bad_magic_and_header_crc_rejected` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_v3.test_bad_magic_and_header_crc_rejected 直接检查（P1/P2/P3） |
| `test_v3.V3FormatTests.test_bad_payload_crc_rejected` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_v3.test_bad_payload_crc_rejected 直接检查（P1/P2/P3） |
| `test_v3.V3FormatTests.test_bss_may_fill_b0_exactly_but_may_not_overflow` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_v3.test_bss_may_fill_b0_exactly_but_may_not_overflow 直接检查（M1/F6） |
| `test_v3.V3FormatTests.test_fixed_load_flag_is_required` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_v3.test_fixed_load_flag_is_required 直接检查（M1/F6） |
| `test_v3.V3FormatTests.test_module_integrity_and_expected_crc_binding` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_v3.test_module_integrity_and_expected_crc_binding 直接检查（P1/P2/P3） |
| `test_v3.V3FormatTests.test_module_reservation_is_b1_pool_head_and_disjoint_from_canvas` | platform | 平台门槛：核对画布/帧缓冲/FB2 的边界与保留区排除；由 test_v3.test_module_reservation_is_b1_pool_head_and_disjoint_from_canvas 直接检查（M2/M3/M5） |
| `test_v3.V3FormatTests.test_optional_font_segment_round_trip_and_crc` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_v3.test_optional_font_segment_round_trip_and_crc 直接检查（P1/P2/P3） |
| `test_v3.V3FormatTests.test_oversize_and_unsupported_capability_rejected` | platform | 平台门槛：核对 ABI/平台版本、能力门控与包兼容性；由 test_v3.test_oversize_and_unsupported_capability_rejected 直接检查（V1/V2/V4） |
| `test_v3.V3FormatTests.test_v1_v3_v2_dispatch_magic_is_not_numeric_version` | platform | 平台门槛：核对 ABI/平台版本、能力门控与包兼容性；由 test_v3.test_v1_v3_v2_dispatch_magic_is_not_numeric_version 直接检查（V1/V2/V4） |
| `test_v3.V3FormatTests.test_valid_app_header_and_payload` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_v3.test_valid_app_header_and_payload 直接检查（P1/P2/P3） |
| `test_v3.AboutPageTests.test_bilingual_about_content_and_navigation_contract` | platform | 平台门槛：验证关于页双语内容、动态构建字段、无按钮分页和 BACK 返回提示 |
| `test_v3.NortiSignatureTests.test_runtime_literals_match_signature_registry` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_v3.test_runtime_literals_match_signature_registry 直接检查（M1/F6） |
| `test_v3.NortiSignatureTests.test_service_prologues_match_both_r14_images_and_fxp_base` | platform | 平台门槛：验证契约 V5 的平台边界；由 test_v3.test_service_prologues_match_both_r14_images_and_fxp_base 直接检查（V5） |
| `test_v3.NortiSignatureTests.test_w1_rom_literals_match_signature_registry` | platform | 平台门槛：验证按键/钩子路径保留原厂恢复边界；由 test_v3.test_w1_rom_literals_match_signature_registry 直接检查（T3/F6） |
| `test_v3.BuiltArtifactTests.test_bilingual_builds_ship_demo_and_sfl_bound_runtime` | platform | 平台门槛：验证契约 V5 的平台边界；由 test_v3.test_bilingual_builds_ship_demo_and_sfl_bound_runtime 直接检查（V5） |
| `test_v3.BuiltArtifactTests.test_flat_package_boundaries_and_v3_alignment_gap_load` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_v3.test_flat_package_boundaries_and_v3_alignment_gap_load 直接检查（P1/P2/P3） |
| `test_v3_runtime.V3RuntimeTests.test_audiocap_v3_runtime_lifecycle` | apps | 验证指定随包应用的运行时行为 |
| `test_v3_runtime.V3RuntimeTests.test_canvas_fullscreen_write_preserves_module_image_and_returns` | platform | 平台门槛：核对画布/帧缓冲/FB2 的边界与保留区排除；由 test_v3_runtime.test_canvas_fullscreen_write_preserves_module_image_and_returns 直接检查（M2/M3/M5） |
| `test_v3_runtime.V3RuntimeTests.test_cube3d_v3_runtime_lifecycle` | apps | 验证指定随包应用的运行时行为 |
| `test_v3_runtime.V3RuntimeTests.test_demo_v3_runtime_lifecycle` | apps | 验证指定随包应用的运行时行为 |
| `test_v3_runtime.V3RuntimeTests.test_dmrdiag_v3_runtime_lifecycle` | apps | 验证指定随包应用的运行时行为 |
| `test_v3_runtime.V3RuntimeTests.test_freqhud_v3_runtime_lifecycle` | apps | 验证指定随包应用的运行时行为 |
| `test_v3_runtime.V3RuntimeTests.test_loader_rejects_module_file_crc_mismatch` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_v3_runtime.test_loader_rejects_module_file_crc_mismatch 直接检查（R1/F5） |
| `test_v3_runtime.V3RuntimeTests.test_migrated_apps_present_draw_and_return_on_back` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_v3_runtime.test_migrated_apps_present_draw_and_return_on_back 直接检查（T2/T3/T4） |
| `test_v3_runtime.V3RuntimeTests.test_min_platform_v301_package_accepted_on_v319_platform` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_v3_runtime.test_min_platform_v301_package_accepted_on_v319_platform 直接检查（P1/P2/P3） |
| `test_v3_runtime.V3RuntimeTests.test_module_calls_app_and_returns_result` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_v3_runtime.test_module_calls_app_and_returns_result 直接检查（P1/P2/P3） |
| `test_v3_runtime.V3RuntimeTests.test_module_rejects_unavailable_task_capability_before_app` | platform | 平台门槛：验证后台任务创建、停止、join 或能力降级；由 test_v3_runtime.test_module_rejects_unavailable_task_capability_before_app 直接检查（R2） |
| `test_v3_runtime.V3RuntimeTests.test_packaged_demo3_runs_presents_and_returns_on_back` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_v3_runtime.test_packaged_demo3_runs_presents_and_returns_on_back 直接检查（P1/P2/P3） |
| `test_v3_runtime.V3RuntimeTests.test_probe_v3_runtime_lifecycle` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_v3_runtime.test_probe_v3_runtime_lifecycle 直接检查（M1/F6） |
| `test_v3_runtime.V3RuntimeTests.test_static_b0_task_stack_and_live_timeout_fallback` | platform | 平台门槛：检查栈或保护字的完整性及越界告警；由 test_v3_runtime.test_static_b0_task_stack_and_live_timeout_fallback 直接检查（M7） |
| `test_v3_runtime.V3RuntimeTests.test_sysinfo_v3_runtime_lifecycle` | apps | 验证指定随包应用的运行时行为 |
| `test_v3_runtime.V3RuntimeTests.test_touchcal_v3_runtime_lifecycle` | apps | 验证指定随包应用的运行时行为 |
| `test_v3_runtime.V3RuntimeTests.test_trusted_diagnostic_flag_is_explicit_context_metadata` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_v3_runtime.test_trusted_diagnostic_flag_is_explicit_context_metadata 直接检查（M1/F6） |
| `test_v3_runtime.V3RuntimeTests.test_vfpbench_v3_runtime_lifecycle` | apps | 验证指定随包应用的运行时行为 |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_audiocap_desktop_launch_draw_and_back_return` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_cube3d_desktop_launch_draw_and_back_return` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_demo3_desktop_launch_draw_and_back_return` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_v3_desktop_apps.test_demo3_desktop_launch_draw_and_back_return 直接检查（T2/T3/T4） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_demo3_desktop_screenshot_button_writes_bmp_and_returns_on_back` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_v3_desktop_apps.test_demo3_desktop_screenshot_button_writes_bmp_and_returns_on_back 直接检查（T2/T3/T4） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_demo3_screenshot_held_lock_mutation_reports_deadlock` | platform | 平台门槛：验证平台互斥信号量跨应用进出保持可用；由 test_v3_desktop_apps.test_demo3_screenshot_held_lock_mutation_reports_deadlock 直接检查（R3） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_demo_desktop_launch_draw_and_back_return` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_desktop_rejects_fxp2_with_bilingual_message` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_v3_desktop_apps.test_desktop_rejects_fxp2_with_bilingual_message 直接检查（M1/F6） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_dmrdiag_desktop_launch_draw_and_back_return` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_dmrdiag_multiframe_no_alternation_and_no_visible_draw` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_freqhud_desktop_launch_draw_and_back_return` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_freqhud_multiframe_no_alternation_and_within_fb_budget` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_fsx_reentry_preserves_kernel_sem_across_22_cycles` | platform | 平台门槛：验证平台互斥信号量跨应用进出保持可用；由 test_v3_desktop_apps.test_fsx_reentry_preserves_kernel_sem_across_22_cycles 直接检查（R3） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_launch_failure_shows_explicit_status_and_writes_fsx_log_en` | platform | 平台门槛：验证契约 V5 的平台边界；由 test_v3_desktop_apps.test_launch_failure_shows_explicit_status_and_writes_fsx_log_en 直接检查（V5） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_launch_failure_shows_explicit_status_and_writes_fsx_log_zh` | platform | 平台门槛：验证契约 V5 的平台边界；由 test_v3_desktop_apps.test_launch_failure_shows_explicit_status_and_writes_fsx_log_zh 直接检查（V5） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_malformed_package_matrix_is_logged_and_desktop_remains_live` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_v3_desktop_apps.test_malformed_package_matrix_is_logged_and_desktop_remains_live 直接检查（P1/P2/P3） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_probe_desktop_launch_draw_and_back_return` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_rateprobe_writes_csv_and_shows_write_error` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_sysinfo_desktop_launch_draw_and_back_return` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_touchcal_desktop_launch_draw_and_back_return` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v30_manifest_lists_expected_precompiled_apps` | platform | 平台门槛：使用未重编译的 v3.0 应用二进制验证 v3.1 启动、绘制、BACK 返回与资源回收 |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v30_precompiled_cube3d_runs_without_rebuild_and_reclaims_resources` | platform | 平台门槛：使用未重编译的 v3.0 应用二进制验证 v3.1 启动、绘制、BACK 返回与资源回收 |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v30_precompiled_demo3_runs_without_rebuild_and_reclaims_resources` | platform | 平台门槛：使用未重编译的 v3.0 应用二进制验证 v3.1 启动、绘制、BACK 返回与资源回收 |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v30_precompiled_dmrdiag_runs_without_rebuild_and_reclaims_resources` | platform | 平台门槛：使用未重编译的 v3.0 应用二进制验证 v3.1 启动、绘制、BACK 返回与资源回收 |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v30_precompiled_probe_runs_without_rebuild_and_reclaims_resources` | platform | 平台门槛：使用未重编译的 v3.0 应用二进制验证 v3.1 启动、绘制、BACK 返回与资源回收 |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v30_precompiled_sysinfo_runs_without_rebuild_and_reclaims_resources` | platform | 平台门槛：使用未重编译的 v3.0 应用二进制验证 v3.1 启动、绘制、BACK 返回与资源回收 |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v31_exit_without_close_recovers_font_and_icons` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_v3_desktop_apps.test_v31_exit_without_close_recovers_font_and_icons 直接检查（T2/T3/T4） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v31_filesystem_multiopen_mutations_and_font_suspend_resume` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_v3_desktop_apps.test_v31_filesystem_multiopen_mutations_and_font_suspend_resume 直接检查（R1/F5） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v31_v31test_files_page_sequence_and_normalization` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_v3_desktop_apps.test_v31_v31test_files_page_sequence_and_normalization 直接检查（R1/F5） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v3_app_displays_too_many_open_files_reason` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_v3_desktop_apps.test_v3_app_displays_too_many_open_files_reason 直接检查（R1/F5） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v3_app_screenshot_request_writes_bmp_in_r9_vfs` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_v3_desktop_apps.test_v3_app_screenshot_request_writes_bmp_in_r9_vfs 直接检查（P1/P2/P3） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v3_canvas_geometry_corners_center_and_top_clean` | platform | 平台门槛：核对画布/帧缓冲/FB2 的边界与保留区排除；由 test_v3_desktop_apps.test_v3_canvas_geometry_corners_center_and_top_clean 直接检查（M2/M3/M5） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_v3_supplement_font_in_memory_and_oversize_rejected` | platform | 平台门槛：验证系统字库读取、损坏拒绝和渲染回退；由 test_v3_desktop_apps.test_v3_supplement_font_in_memory_and_oversize_rejected 直接检查（F2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_vfpbench_desktop_launch_draw_and_back_return` | apps | 应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2） |
| `test_v3_desktop_apps.V3DesktopAppLifecycleTests.test_w2e_mkdir_existing_dir_is_idempotent` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_v3_desktop_apps.test_w2e_mkdir_existing_dir_is_idempotent 直接检查（M1/F6） |
| `test_font_runtime.FontFormatTests.test_about_source_character_without_any_cmap_glyph_fails_build` | platform | 平台门槛：验证契约 V5 的平台边界；由 test_font_runtime.test_about_source_character_without_any_cmap_glyph_fails_build 直接检查（V5） |
| `test_font_runtime.FontFormatTests.test_default_charset_has_gb2312_and_technical_symbols` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_font_runtime.test_default_charset_has_gb2312_and_technical_symbols 直接检查（M1/F6） |
| `test_font_runtime.FontFormatTests.test_default_letters_and_technical_symbols_render_real_cmap_glyphs` | platform | 平台门槛：验证绘图、画布呈现与可见帧缓冲隔离；由 test_font_runtime.test_default_letters_and_technical_symbols_render_real_cmap_glyphs 直接检查（A1/M3） |
| `test_font_runtime.FontFormatTests.test_gbk_gb18030_and_character_file_modes` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_font_runtime.test_gbk_gb18030_and_character_file_modes 直接检查（R1/F5） |
| `test_font_runtime.FontFormatTests.test_header_crc_truncation_and_index_bounds_are_rejected` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_font_runtime.test_header_crc_truncation_and_index_bounds_are_rejected 直接检查（P1/P2/P3） |
| `test_font_runtime.FontRuntimeTests.test_app_supplement_mount_lookup_and_unmount` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_font_runtime.test_app_supplement_mount_lookup_and_unmount 直接检查（R1/F5） |
| `test_font_runtime.FontRuntimeTests.test_cache_hit_eviction_and_io_gate` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_font_runtime.test_cache_hit_eviction_and_io_gate 直接检查（M1/F6） |
| `test_font_runtime.FontRuntimeTests.test_every_platform_and_plugin_codepoint_has_runtime_glyphs` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_font_runtime.test_every_platform_and_plugin_codepoint_has_runtime_glyphs 直接检查（P1/P2/P3） |
| `test_font_runtime.FontRuntimeTests.test_missing_or_invalid_system_font_skips_unknown_and_real_missing_glyph_gets_box` | platform | 平台门槛：验证系统字库读取、损坏拒绝和渲染回退；由 test_font_runtime.test_missing_or_invalid_system_font_skips_unknown_and_real_missing_glyph_gets_box 直接检查（F2） |
| `test_font_runtime.FontRuntimeTests.test_platform_strings_render_group_0_at_both_sizes` | platform | 平台门槛：验证系统字库读取、损坏拒绝和渲染回退；由 test_font_runtime.test_platform_strings_render_group_0_at_both_sizes 直接检查（F2） |
| `test_font_runtime.FontRuntimeTests.test_platform_strings_render_group_1_at_both_sizes` | platform | 平台门槛：验证系统字库读取、损坏拒绝和渲染回退；由 test_font_runtime.test_platform_strings_render_group_1_at_both_sizes 直接检查（F2） |
| `test_font_runtime.FontRuntimeTests.test_platform_strings_render_group_2_at_both_sizes` | platform | 平台门槛：验证系统字库读取、损坏拒绝和渲染回退；由 test_font_runtime.test_platform_strings_render_group_2_at_both_sizes 直接检查（F2） |
| `test_font_runtime.FontRuntimeTests.test_platform_strings_render_group_3_at_both_sizes` | platform | 平台门槛：验证系统字库读取、损坏拒绝和渲染回退；由 test_font_runtime.test_platform_strings_render_group_3_at_both_sizes 直接检查（F2） |
| `test_font_runtime.FontRuntimeTests.test_supplement_font_oversize_rejected_without_crash` | platform | 平台门槛：验证系统字库读取、损坏拒绝和渲染回退；由 test_font_runtime.test_supplement_font_oversize_rejected_without_crash 直接检查（F2） |
| `test_probe.ProbeOfflineTests.test_01_fat_limits_and_safe_all_log_flow` | apps | 应用层：test_probe 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe.ProbeOfflineTests.test_02_probe_is_trusted_v3_with_b0_headroom` | apps | 应用层：test_probe 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe.ProbeOfflineTests.test_03_probe_desktop_menu_option_boxes_and_screenshot` | apps | 应用层：test_probe 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe.ProbeOfflineTests.test_04_probe_desktop_safe_all_writes_verified_sd_logs` | apps | 应用层：test_probe 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe.ProbeOfflineTests.test_04_probe_safe_all_continues_numbering_after_existing_log` | apps | 应用层：test_probe 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe.ProbeOfflineTests.test_05_probe_dir_read_failure_mutation_and_error_prompt` | apps | 应用层：test_probe 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe.ProbeOfflineTests.test_06_probe_desktop_ten_relaunches_in_one_session` | apps | 应用层：test_probe 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe.ProbeOfflineTests.test_07_probe_v3_rtos_benchmark_and_relaunch` | apps | 应用层：test_probe 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe_unicorn_suite.ProbeUnicornTests.test_csv` | apps | 应用层：test_probe_unicorn_suite 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe_unicorn_suite.ProbeUnicornTests.test_fft` | apps | 应用层：test_probe_unicorn_suite 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe_unicorn_suite.ProbeUnicornTests.test_log_session` | apps | 应用层：test_probe_unicorn_suite 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe_unicorn_suite.ProbeUnicornTests.test_main_sequence_matches_case_list` | apps | 应用层：test_probe_unicorn_suite 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe_unicorn_suite.ProbeUnicornTests.test_menu` | apps | 应用层：test_probe_unicorn_suite 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe_unicorn_suite.ProbeUnicornTests.test_q15_fft` | apps | 应用层：test_probe_unicorn_suite 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe_unicorn_suite.ProbeUnicornTests.test_rtc_and_audio_pmccntr_calibration` | apps | 应用层：test_probe_unicorn_suite 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe_unicorn_suite.ProbeUnicornTests.test_sentinel` | apps | 应用层：test_probe_unicorn_suite 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_probe_unicorn_suite.ProbeUnicornTests.test_sentinel_metadata_crc` | apps | 应用层：test_probe_unicorn_suite 检查随包应用的输出、协议或功能，不作为平台发布门槛 |
| `test_contract_probes.ContractProbeTests.test_contract_F1_sd_removed_during_app_returns_to_desktop` | platform | 平台门槛：最小 v3 探针验证契约 F1，不依赖随包应用功能 |
| `test_contract_probes.ContractProbeTests.test_contract_R2_four_task_capacity_and_reuse_after_exit` | platform | 平台门槛：最小 v3 探针验证契约 R2，不依赖随包应用功能 |
| `test_contract_probes.ContractProbeTests.test_contract_R4_lease_release_invalidates_token` | platform | 平台门槛：最小 v3 探针验证契约 R4，不依赖随包应用功能 |
| `test_contract_probes.ContractProbeTests.test_contract_R5_pool_exhaustion_returns_null_and_recovers_on_exit` | platform | 平台门槛：最小 v3 探针验证契约 R5，不依赖随包应用功能 |
| `test_v31_contract.V31ControlledTransmitTests.test_v31_app_return_stops_tx_after_keyed_probe` | platform | 平台门槛：验证 X1 受控发射、退出急停、DMA 静音替换条件与 V3-1 ROM 跳板契约 |
| `test_v31_contract.V31ControlledTransmitTests.test_v31_back_soft_hang_has_stop_barrier` | platform | 平台门槛：验证 X1 受控发射、退出急停、DMA 静音替换条件与 V3-1 ROM 跳板契约 |
| `test_v31_contract.V31ControlledTransmitTests.test_v31_dma_preconditions_and_ring_resampling` | platform | 平台门槛：验证 X1 受控发射、退出急停、DMA 静音替换条件与 V3-1 ROM 跳板契约 |
| `test_v31_contract.V31ControlledTransmitTests.test_v31_e8_f8_protocol_uart_and_heartbeat` | platform | 平台门槛：验证 X1 受控发射、退出急停、DMA 静音替换条件与 V3-1 ROM 跳板契约 |
| `test_v31_contract.V31ControlledTransmitTests.test_v31_explicit_fault_mutations` | platform | 平台门槛：验证 X1 受控发射、退出急停、DMA 静音替换条件与 V3-1 ROM 跳板契约 |
| `test_v31_contract.V31ControlledTransmitTests.test_v31_fsm_all_states_faults_and_clear` | platform | 平台门槛：验证 X1 受控发射、退出急停、DMA 静音替换条件与 V3-1 ROM 跳板契约 |
| `test_v31_contract.V31ControlledTransmitTests.test_v31_module_missing_stops_keyed_tx` | platform | 平台门槛：验证 X1 受控发射、退出急停、DMA 静音替换条件与 V3-1 ROM 跳板契约 |
| `test_v31_contract.V31ControlledTransmitTests.test_v31_return_radio_stops_keyed_tx` | platform | 平台门槛：验证 X1 受控发射、退出急停、DMA 静音替换条件与 V3-1 ROM 跳板契约 |
| `test_v31_contract.V31ControlledTransmitTests.test_v31_sd_back_hang_and_poweroff_stops` | platform | 平台门槛：验证 X1 受控发射、退出急停、DMA 静音替换条件与 V3-1 ROM 跳板契约 |
| `test_v31_contract.V31ControlledTransmitTests.test_v31_shutdown_stops_keyed_tx` | platform | 平台门槛：验证 X1 受控发射、退出急停、DMA 静音替换条件与 V3-1 ROM 跳板契约 |
| `test_v31a_contract.V31AContractTests.test_back_stops_tx_without_disabling_handled_back_receive` | platform | 平台门槛：验证 v3.1a 输入、同步、BACK、radio 有效位和 TX 租约行为 |
| `test_v31a_contract.V31AContractTests.test_handles_back_long_press_not_delivered_after_exit` | platform | 平台门槛：验证 v3.1a 输入、同步、BACK、radio 有效位和 TX 租约行为 |
| `test_v31a_contract.V31AContractTests.test_rom_sig_mismatch_degrades_safely` | platform | 平台门槛：验证 v3.1a 输入、同步、BACK、radio 有效位和 TX 租约行为 |
| `test_v31a_contract.V31AContractTests.test_v31a_input_rtos_radio_back_and_lease` | platform | 平台门槛：验证 v3.1a 输入、同步、BACK、radio 有效位和 TX 租约行为 |
| `test_v31a_contract.V31AContractTests.test_v31b_sync_exit_wakes_blocked_waiters_without_reboot` | platform | 平台门槛：验证 v3.1a 输入、同步、BACK、radio 有效位和 TX 租约行为 |
| `test_txtest.TXTestTests.test_txtest_bilingual_package_two_step_lease_and_stop_mutations` | platform | 平台门槛：验证 X1 TXTEST 的最低功率、两步确认、5 秒租约、音频单音与停止路径 |
| `test_txtest.TXTestTests.test_txtest_tx_start_lease_is_capped_and_simulation_is_bounded` | platform | 平台门槛：验证 X1 TXTEST 的最低功率、两步确认、5 秒租约、音频单音与停止路径 |
| `test_batch1_regressions.Batch1RegressionTests.test_contract_A2_path_normalization_and_ui_write` | platform | 平台门槛：正式回归验证契约 A2 的第 1 批平台行为 |
| `test_batch1_regressions.Batch1RegressionTests.test_contract_A8_audio_null_and_overflow_are_rejected` | platform | 平台门槛：正式回归验证契约 A8 的第 1 批平台行为 |
| `test_batch1_regressions.Batch1RegressionTests.test_contract_F5_sd_pull_io_errors` | platform | 平台门槛：正式回归验证契约 F5 的第 1 批平台行为 |
| `test_batch1_regressions.Batch1RegressionTests.test_contract_M5_fb2_excludes_audio_dma_region` | platform | 平台门槛：正式回归验证契约 M5 的第 1 批平台行为 |
| `test_batch1_regressions.Batch1RegressionTests.test_contract_M7_restore_stack_guard_zone` | platform | 平台门槛：正式回归验证契约 M7 的第 1 批平台行为 |
| `test_batch1_regressions.Batch1RegressionTests.test_contract_P1_launch_magic_rejection_is_logged` | platform | 平台门槛：正式回归验证契约 P1 的第 1 批平台行为 |
| `test_batch1_regressions.Batch1RegressionTests.test_contract_T3_back_grace_and_hard_hang_paths` | platform | 平台门槛：正式回归验证契约 T3 的第 1 批平台行为 |
| `test_batch1_regressions.Batch1RegressionTests.test_contract_T3_back_hard_hang_reboots` | platform | 平台门槛：正式回归验证契约 T3 的第 1 批平台行为 |
| `test_batch1_regressions.Batch1RegressionTests.test_contract_V1_platform_version_is_v319` | platform | 平台门槛：正式回归验证契约 V1 的第 1 批平台行为 |
| `test_batch1_regressions.Batch1RegressionTests.test_contract_V5_fsx_log_format_path_and_rotation` | platform | 平台门槛：正式回归验证契约 V5 的第 1 批平台行为 |
| `test_batch1_regressions.Batch1RegressionTests.test_contract_V5_reproducible_build_identity` | platform | 平台门槛：正式回归验证契约 V5 的第 1 批平台行为 |
| `test_verify_pipeline.PipelineDefinitionTests.test_affected_mapping_covers_cases_and_filters_pipeline_work` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_build_and_test_work_items_form_the_unified_dag` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_changed_since_ignores_nested_reference_snapshot` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_default_memory_reserve_and_job_limit` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_every_mutation_target_is_scheduled` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_full_suite_duplicates_are_not_scheduled_as_extra_steps` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_impact_map_rejects_case_lists_in_tag_definitions` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_path_mapping_covers_c_changes_without_parsed_functions` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_quick_needs_an_explicit_changed_since_baseline` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_sfl_payload_cache_preserves_unpack_metadata_and_recovers` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_sfl_transform_matches_legacy_and_rebuilds_corrupt_cache` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_snapshot_cache_checks_hash_and_no_snapshot_override` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.PipelineDefinitionTests.test_test_fingerprints_include_sfl_and_snapshot_support` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.UnifiedSchedulerTests.test_dependencies_wait_for_success_and_block_descendants` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.UnifiedSchedulerTests.test_fake_executor_never_exceeds_the_planned_concurrency` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.UnifiedSchedulerTests.test_heavy_tasks_are_limited_to_two` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.UnifiedSchedulerTests.test_memory_gate_pauses_start_until_reserve_and_rss_fit` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.UnifiedSchedulerTests.test_missing_worker_result_is_recorded_as_crash` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.UnifiedSchedulerTests.test_multi_slot_task_is_not_bypassed_by_single_slot_tasks` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.UnifiedSchedulerTests.test_priority_warmup_runs_before_long_unrelated_tasks` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.UnifiedSchedulerTests.test_ready_tasks_start_by_historical_duration_descending` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ResourcePlanningTests.test_all_cores_busy_keeps_jobs_at_one` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ResourcePlanningTests.test_eight_cpus_and_sixteen_gib_default_reserve_plan_seven_jobs` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ResourcePlanningTests.test_jobs_stay_at_least_one_when_memory_is_below_reserve` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ResourcePlanningTests.test_p95_planning_uses_fifty_percent_margin_and_twenty_gib_reserve` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ResourcePlanningTests.test_pipeline_state_rss_reader_uses_observed_step_peaks` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ResourcePlanningTests.test_process_tree_rss_sampler_reads_current_process` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ResourcePlanningTests.test_step_rss_estimate_uses_history_then_case_then_one_gib_fallback` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ResourcePlanningTests.test_unknown_rss_history_falls_back_to_one_gib` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ResourcePlanningTests.test_zero_cpu_quota_keeps_jobs_at_one` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ManifestValidationTests.test_manifest_rejects_unregistered_or_factory_image_diff` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ManifestValidationTests.test_manifest_requires_exactly_six_unchanged_protections` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ManifestValidationTests.test_valid_manifest_reports_lowest_diff_and_hash_consistency` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ReleaseSumsValidationTests.test_build_release_hash_locks_reject_one_character_change` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ReleaseSumsValidationTests.test_release_file_list_generation_and_validation` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ReleaseSumsValidationTests.test_release_sums_cover_exact_file_list_and_hashes` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ReleaseSumsValidationTests.test_release_sums_reject_unlisted_release_file` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_verify_pipeline.ReleaseSumsValidationTests.test_release_sums_rejects_hash_mismatch` | platform | 平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册 |
| `test_w9_spectrum_unicorn.W9SpectrumDumpTests.test_d1_scope_history_band_restore_for_stock_and_v17` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_w9_spectrum_unicorn.test_d1_scope_history_band_restore_for_stock_and_v17 直接检查（F4） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_00_client_accepts_legacy_and_no_confirm_flags` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_w21_usb_bridge.test_00_client_accepts_legacy_and_no_confirm_flags 直接检查（M1/F6） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_01_fsu1_service_core_loopback_and_webserial` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_w21_usb_bridge.test_01_fsu1_service_core_loopback_and_webserial 直接检查（T2/T3/T4） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_02_main_bridge_c_behavior_and_rx_elf_hooks` | platform | 平台门槛：验证按键/钩子路径保留原厂恢复边界；由 test_w21_usb_bridge.test_02_main_bridge_c_behavior_and_rx_elf_hooks 直接检查（T3/F6） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_03_unicorn_display_enter_heartbeat_leave_and_e9_tx_path` | platform | 平台门槛：验证绘图、画布呈现与可见帧缓冲隔离；由 test_w21_usb_bridge.test_03_unicorn_display_enter_heartbeat_leave_and_e9_tx_path 直接检查（A1/M3） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_04_unicorn_display_direct_upload_delete_and_path_allowlist` | platform | 平台门槛：验证绘图、画布呈现与可见帧缓冲隔离；由 test_w21_usb_bridge.test_04_unicorn_display_direct_upload_delete_and_path_allowlist 直接检查（A1/M3） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_05_unicorn_app_busy_and_abi_0x0301_transport_claim` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_w21_usb_bridge.test_05_unicorn_app_busy_and_abi_0x0301_transport_claim 直接检查（P1/P2/P3） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_06_display_gate_precedes_service_and_detects_gate_mutation` | platform | 平台门槛：验证绘图、画布呈现与可见帧缓冲隔离；由 test_w21_usb_bridge.test_06_display_gate_precedes_service_and_detects_gate_mutation 直接检查（A1/M3） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_07_unicorn_display_uart_rx_bytewise_e9_end_to_end` | platform | 平台门槛：验证绘图、画布呈现与可见帧缓冲隔离；由 test_w21_usb_bridge.test_07_unicorn_display_uart_rx_bytewise_e9_end_to_end 直接检查（A1/M3） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_08_unicorn_display_queue_drop_returns_credit_and_busy` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_w21_usb_bridge.test_08_unicorn_display_queue_drop_returns_credit_and_busy 直接检查（T2/T3/T4） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_09_unicorn_display_short_e9_drop_returns_credit` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_w21_usb_bridge.test_09_unicorn_display_short_e9_drop_returns_credit 直接检查（T2/T3/T4） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_10_bridge_diagnostics_and_desktop_status_contract` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_w21_usb_bridge.test_10_bridge_diagnostics_and_desktop_status_contract 直接检查（M1/F6） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_11_bridge_log_queue_defers_and_throttles_sd_writes` | platform | 平台门槛：验证 FAT 句柄、挂载状态及 SD 故障后的清理；由 test_w21_usb_bridge.test_11_bridge_log_queue_defers_and_throttles_sd_writes 直接检查（R1/F5） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_12_unicorn_display_e9_swapped_length_mutation_fails` | platform | 平台门槛：验证 SWAP 区域保存、回读、CRC 与失败回退；由 test_w21_usb_bridge.test_12_unicorn_display_e9_swapped_length_mutation_fails 直接检查（F4） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_13_unicorn_e9_drop_reasons_and_first_header_are_separate` | platform | 平台门槛：验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性；由 test_w21_usb_bridge.test_13_unicorn_e9_drop_reasons_and_first_header_are_separate 直接检查（P1/P2/P3） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_14_unicorn_previous_e9_hook_reproduces_per_byte_drops` | platform | 平台门槛：验证按键/钩子路径保留原厂恢复边界；由 test_w21_usb_bridge.test_14_unicorn_previous_e9_hook_reproduces_per_byte_drops 直接检查（T3/F6） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_15_unicorn_fsu_reply_retries_busy_and_logs_submission` | platform | 平台门槛：验证契约 V5 的平台边界；由 test_w21_usb_bridge.test_15_unicorn_fsu_reply_retries_busy_and_logs_submission 直接检查（V5） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_16_unicorn_bridge_hb_stats_and_fsx_log_output` | platform | 平台门槛：验证契约 V5 的平台边界；由 test_w21_usb_bridge.test_16_unicorn_bridge_hb_stats_and_fsx_log_output 直接检查（V5） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_17_unicorn_fsu_reply_timeout_has_distinct_drop_event` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_w21_usb_bridge.test_17_unicorn_fsu_reply_timeout_has_distinct_drop_event 直接检查（M1/F6） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_18_unicorn_host_gate_busy_nak_is_not_reply_drop` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_w21_usb_bridge.test_18_unicorn_host_gate_busy_nak_is_not_reply_drop 直接检查（M1/F6） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_19_unicorn_fsx_e8_opcodes_raw_and_stock_e8_ack` | platform | 平台门槛：核对应用装载范围与电台恢复路径边界；由 test_w21_usb_bridge.test_19_unicorn_fsx_e8_opcodes_raw_and_stock_e8_ack 直接检查（M1/F6） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_20_unicorn_bridge_busy_source_counts_keep_log_cadence` | platform | 平台门槛：验证契约 V5 的平台边界；由 test_w21_usb_bridge.test_20_unicorn_bridge_busy_source_counts_keep_log_cadence 直接检查（V5） |
| `test_w21_usb_bridge.W21UsbBridgeTests.test_21_unicorn_window_two_credit_and_reply_backpressure` | platform | 平台门槛：验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障；由 test_w21_usb_bridge.test_21_unicorn_window_two_credit_and_reply_backpressure 直接检查（T2/T3/T4） |

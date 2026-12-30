#!/usr/bin/env python3
"""Run FSX simulator tests with per-case LPT scheduling and an RSS budget."""
from __future__ import annotations

import argparse
import ast
import difflib
import fnmatch
import hashlib
import json
import os
import re
import resource
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from test_resources import case_rss_estimate_kib, detect_resource_plan, print_plan

SUITES = (
    ("test_fsx_r9", "FSXR9FullTests"),
    ("test_dmrdiag", "DMRDiagTests"),
    ("test_3d_apps", "Test3DApps"),
    ("test_sysinfo", "SysinfoStandaloneTests"),
    ("test_sysinfo", "SysinfoRealFSXTests"),
    ("test_audiocap", "TestAudiocap"),
    ("test_r12", "FsxR12Tests"),
    ("test_plugin_render_guard", "PluginRenderPolicyTests"),
    ("test_run_tests_memory", "MemoryAdmissionTests"),
    ("test_v3", "V3FormatTests"),
    ("test_v3", "AboutPageTests"),
    ("test_v3", "NortiSignatureTests"),
    ("test_v3", "BuiltArtifactTests"),
    ("test_v3_runtime", "V3RuntimeTests"),
    ("test_v3_desktop_apps", "V3DesktopAppLifecycleTests"),
    ("test_font_runtime", "FontFormatTests"),
    ("test_font_runtime", "FontRuntimeTests"),
    ("test_probe", "ProbeOfflineTests"),
    ("test_probe_unicorn_suite", "ProbeUnicornTests"),
    ("test_contract_probes", "ContractProbeTests"),
    ("test_v31_contract", "V31ControlledTransmitTests"),
    ("test_v31a_contract", "V31AContractTests"),
    ("test_txtest", "TXTestTests"),
    ("test_batch1_regressions", "Batch1RegressionTests"),
    ("test_verify_pipeline", "PipelineDefinitionTests"),
    ("test_verify_pipeline", "UnifiedSchedulerTests"),
    ("test_verify_pipeline", "ResourcePlanningTests"),
    ("test_verify_pipeline", "ManifestValidationTests"),
    ("test_verify_pipeline", "ReleaseSumsValidationTests"),
    ("test_w9_spectrum_unicorn", "W9SpectrumDumpTests"),
    ("test_w21_usb_bridge", "W21UsbBridgeTests"),
)

SMOKE_CASES = (
    "test_fsx_r9.FSXR9FullTests.test_01_r13_single_layer_desktop_disables_gr0_gr1_and_flips_gr2",
    "test_fsx_r9.FSXR9FullTests.test_14_r4_root_sleep_return_replays_original_ldr_and_preserves_regs",
    "test_fsx_r9.FSXR9FullTests.test_17_v3_demo_launch_present_and_return",
    "test_fsx_r9.FSXR9FullTests.test_37_r8_power_long_press_main_silence_calls_0x60414468",
    "test_fsx_r9.FSXR9FullTests.test_44_t8_3_encoder_hook_inactive_byte_equivalent_5types_pos_neg",
    "test_fsx_r9.FSXR9FullTests.test_45_t8_3_encoder_hook_active_forwards_dials_and_enc_claim",
    "test_fsx_r9.FSXR9FullTests.test_55_t7_1_swap_roundtrip_entry0_0x60443ae8",
    "test_fsx_r9.FSXR9FullTests.test_56_t7_1_swap_roundtrip_entry1_0x60443b14",
    "test_fsx_r9.FSXR9FullTests.test_43a_touchcal_is_packaged_as_v3_for_runtime_lifecycle_suite",
    "test_dmrdiag.DMRDiagTests.test_02_desktop_launch_render_back_and_nor_safety",
    "test_fsx_r9.FSXR9FullTests.test_05_r4_exit_button_calls_stock_shutdown_and_back_key_r12",
    "test_sysinfo.SysinfoStandaloneTests.test_00_sysinfo_production_package_has_v3_metadata",
    "test_fsx_r9.FSXR9FullTests.test_23_r6_data_animation_playback_keyframes_and_gif",
    "test_fsx_r9.FSXR9FullTests.test_25_r13_missing_or_corrupt_animation_skips_and_sample_runs",
    "test_fsx_r9.FSXR9FullTests.test_58_r13_optional_exit_data_file_and_missing_fallback_skips",
    "test_fsx_r9.FSXR9FullTests.test_64_r13c_swap_io_uses_delay_budget_and_prepaints_animation_frames",
    "test_fsx_r9.FSXR9FullTests.test_67_data_animation_rejects_bad_crc_oversize_and_zero_frames",
    "audit_r9.py",
)

SNAPSHOT_SAFE_CASES = {
    "test_fsx_r9.FSXR9FullTests.test_17_v3_demo_launch_present_and_return",
    "test_fsx_r9.FSXR9FullTests.test_21_r5_vfp_cpacr_stuck_zero_graceful_fallback",
    "test_fsx_r9.FSXR9FullTests.test_26_r6_two_page_desktop_button_paging",
    "test_fsx_r9.FSXR9FullTests.test_27_r6_icon_press_zoom_freqhud_and_return_anim",
    "test_fsx_r9.FSXR9FullTests.test_28_r6_vfpbench_execution_and_return",
    "test_fsx_r9.FSXR9FullTests.test_29_r6_reject_corrupt_icon_bad_header_and_oversize",
    "test_fsx_r9.FSXR9FullTests.test_31_r7_p0_1_real_touch_up_ev1_zero_zero_clicks_not_drags",
    "test_fsx_r9.FSXR9FullTests.test_33_r7_p0_3_physical_power_key_0x031f_passes_through_while_active",
    "test_fsx_r9.FSXR9FullTests.test_34_r7_p1_idle_10s_zero_redraws",
    "test_fsx_r9.FSXR9FullTests.test_37_r8_power_long_press_main_silence_calls_0x60414468",
    "test_fsx_r9.FSXR9FullTests.test_38_r8_power_short_press_or_active_main_does_not_poweroff",
    "test_fsx_r9.FSXR9FullTests.test_40_t7_3_raw5_atomic_tap_raw6_release_and_raw4_repress",
    "test_fsx_r9.FSXR9FullTests.test_41_t7_3_drag_does_not_flip_page_button_click_does",
    "test_fsx_r9.FSXR9FullTests.test_42_t7_3_full_cell_hitboxes_for_each_page_and_wide_buttons",
    "test_fsx_r9.FSXR9FullTests.test_43_t7_3_developer_mode_crosshair_pageA_and_5pt_pageB_zero_black",
    "test_fsx_r9.FSXR9FullTests.test_46_t8_3_key_event_ring_and_pop_key_event",
    "test_fsx_r9.FSXR9FullTests.test_48_t8_4b_audiocap_armed_copies_samples_and_counts_overflow",
    "test_fsx_r9.FSXR9FullTests.test_49_t7_2_power_wait_until_released_and_telemetry",
    "test_fsx_r9.FSXR9FullTests.test_50_t7_2_power_wait_8s_timeout_still_calls_0x60414468",
    "test_fsx_r9.FSXR9FullTests.test_51_abi_v6_host_table_remains_private_to_v3_bridge",
    "test_fsx_r9.FSXR9FullTests.test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo",
    "test_fsx_r9.FSXR9FullTests.test_58_t7_1_exit_fxs_and_builtin_fallback_zero_black",
    "test_fsx_r9.FSXR9FullTests.test_61_t8_4b_audiocap_real_d1_header_768_0x01f4_and_1998_1999_boundary",
    "test_r12.FsxR12Tests.test_03_r12_2_2_back_key_all_8_plugins_and_relaunch",
    "test_r12.FsxR12Tests.test_04_r12_2_2_audiocap_recording_back_and_leaked_write_fd_cleanup",
    "test_r12.FsxR12Tests.test_06_r12_2_2_20_forced_back_roundtrips_constant_pool_and_stack",
    "test_r12.FsxR12Tests.test_07_r13_sdx_3layer_bmp_numbering_persistence_and_toast",
    "test_r12.FsxR12Tests.test_08_r12_2_3_png_cfg_all_8_plugins_deferral_errors_and_write_watch",
    "test_fsx_r9.FSXR9FullTests.test_01_r13_single_layer_desktop_disables_gr0_gr1_and_flips_gr2",
    "test_fsx_r9.FSXR9FullTests.test_02_r13_single_layer_selects_gr2_flm2_when_shadow_zero",
    "test_fsx_r9.FSXR9FullTests.test_03_r13_unidentified_gr2_uses_fb0_fallback_without_gr1_drawing",
    "test_fsx_r9.FSXR9FullTests.test_04_r4_stack_canary_and_high_water",
    "test_fsx_r9.FSXR9FullTests.test_09_r4_active_sender_swallows_non_power_keys",
    "test_fsx_r9.FSXR9FullTests.test_30_r6_empty_sd_state_and_rescan",
    "test_fsx_r9.FSXR9FullTests.test_32_r7_p0_2_leftover_app_tap_does_not_shorten_splash",
    "test_fsx_r9.FSXR9FullTests.test_43_r13_touch_dev_page_removed_from_platform",
    "test_fsx_r9.FSXR9FullTests.test_60_launcher_displays_only_first_10_plugins",
    "test_fsx_r9.FSXR9FullTests.test_63_u2_scan_limits_sorting_and_header_only_reads",
    "test_fsx_r9.FSXR9FullTests.test_64_u2_page_icon_cache_is_chunked_bounded_and_evictable",
    "test_fsx_r9.FSXR9FullTests.test_66_u2_mixed_case_sort_and_truncation_boundary",
    "test_fsx_r9.FSXR9FullTests.test_67_data_animation_rejects_bad_crc_oversize_and_zero_frames",
    "test_fsx_r9.FSXR9FullTests.test_70_missing_animation_keeps_radio_until_desktop",
    "test_fsx_r9.FSXR9FullTests.test_71_u3_secondary_cache_serves_11_and_40_app_page_roundtrips",
    "test_fsx_r9.FSXR9FullTests.test_73_u3_app_pool_handoff_invalidates_secondary_and_keeps_primary",
    "test_fsx_r9.FSXR9FullTests.test_74_u3_secondary_refills_in_background_with_512_byte_reads",
    "test_fsx_r9.FSXR9FullTests.test_77_u4_background_icon_refill_changes_only_its_grid_cell",
    "test_fsx_r9.FSXR9FullTests.test_80_u5_missing_icon_defaults_and_failures_commit_locally",
    "test_fsx_r9.FSXR9FullTests.test_82_w8_idle_prefetches_the_next_page_before_flip",
    "test_fsx_r9.FSXR9FullTests.test_83_w8_app_return_restarts_next_page_prefetch",
    "test_fsx_r9.FSXR9FullTests.test_84_w8_page_turn_synchronously_fills_unready_icons",
    "test_fsx_r9.FSXR9FullTests.test_85_w8_continuous_touch_yields_to_background_prefetch",
}

RESULT_MARKER = "@@TESTOPT_CASE@@"
WORKER_MARKER = "@@TESTOPT_WORKER@@"
ULIMIT_KB = os.environ.get("FSX_TEST_ULIMIT_KB", "16000000")
HIGH_RSS_KB = 4 * 1024 * 1024
DEFAULT_TEST_RSS_KB = 232 * 1024
POLL_INTERVAL_S = 0.25
GIB_KB = 1024 * 1024
DEFAULT_MEM_RESERVE_GB = 4.0
DEFAULT_MEM_RESERVE_KB = int(DEFAULT_MEM_RESERVE_GB * GIB_KB)
SYSTEM_MEMORY_RESERVE_KB = DEFAULT_MEM_RESERVE_KB
MIN_LAUNCH_MEM_AVAILABLE_KB = SYSTEM_MEMORY_RESERVE_KB + 2 * GIB_KB
EXPECTED_UNITTEST_CASES = 383

LATENCY_CRITICAL_CASES: frozenset[str] = frozenset()
LATENCY_CRITICAL_COUNT = 11
TEST_DURATION_HINTS = {
    "test_font_runtime.FontRuntimeTests.test_platform_strings_render_group_0_at_both_sizes": 200.0,
    "test_font_runtime.FontRuntimeTests.test_platform_strings_render_group_1_at_both_sizes": 200.0,
    "test_font_runtime.FontRuntimeTests.test_platform_strings_render_group_2_at_both_sizes": 200.0,
    "test_font_runtime.FontRuntimeTests.test_platform_strings_render_group_3_at_both_sizes": 200.0,
}


def _worker_command(case: str, worker_args: list[str]) -> list[str]:
    """Build a resource-limited worker command with critical-path CPU priority."""
    priority = "exec \"$@\"" if case in LATENCY_CRITICAL_CASES else "exec nice -n 10 \"$@\""
    return ["bash", "-c", f"ulimit -v {ULIMIT_KB}; {priority}", "testopt-ulimit",
            sys.executable, str(Path(__file__).resolve()), *worker_args]


def _order_cases(tasks: list[str], durations: dict[str, float],
                 scheduled: list[str]) -> list[str]:
    """Start critical-path cases first, then use LPT within each priority tier."""
    return sorted(tasks, key=lambda case: (
        case not in LATENCY_CRITICAL_CASES,
        -durations.get(case, 60.0),
        scheduled.index(case),
    ))


def _select_latency_critical_cases(cases: list[str],
                                  durations: dict[str, float],
                                  count: int = LATENCY_CRITICAL_COUNT) -> frozenset[str]:
    """Prioritize the N slowest cases using measured history, with duration hints as fallback."""
    return frozenset(sorted(cases, key=lambda case: (-durations.get(case, 60.0), case))[:count])


def _collect_full_cases(impl_dir: Path) -> list[str]:
    cases: list[str] = []
    for module, class_name in SUITES:
        tree = ast.parse((impl_dir / f"{module}.py").read_text(encoding="utf-8"))
        class_node = next((node for node in tree.body
                           if isinstance(node, ast.ClassDef) and node.name == class_name), None)
        if class_node is None:
            raise RuntimeError(f"Missing test class {class_name} in {module}.py")
        methods = sorted(node.name for node in class_node.body
                         if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                         and node.name.startswith("test_"))
        cases.extend(f"{module}.{class_name}.{method}" for method in methods)
    return cases


def _tier_for_case(case: str) -> tuple[str, str]:
    """Classify tests with a clause-specific reason for the release-tier manifest."""
    module, rest = case.split(".", 1)
    method = rest.rsplit(".", 1)[-1]
    lower = method.lower()
    if module == "test_verify_pipeline":
        return "platform", "平台门槛：验证统一任务池、资源计划、manifest 校验及变异目标注册"
    if module == "test_v3" and method == "test_bilingual_about_content_and_navigation_contract":
        return "platform", "平台门槛：验证关于页双语内容、动态构建字段、无按钮分页和 BACK 返回提示"
    if module == "test_fsx_r9" and method.startswith("test_105_w8_top_strip_"):
        return "platform", "平台门槛：验证顶部横条局部刷新恢复背景且不累积半透明像素"
    if module == "test_fsx_r9" and method.startswith((
            "test_75_u4_", "test_76_u4_", "test_77_u4_")):
        return "platform", "平台门槛：验证 U4 逐帧翻页、最终页合并和单格图标补填"
    if module == "test_fsx_r9" and method.startswith((
            "test_100_w10_", "test_101_w10_", "test_102_w10_",
            "test_103_w10_", "test_104_w10_")):
        return "platform", "平台门槛：验证 full SWAP、FB1 独立保护状态和完整帧翻页"
    if module == "test_fsx_r9" and method.startswith(("test_78_t6_", "test_79_t6_")):
        return "platform", "平台门槛：真实启动 FB1 探针并返回，验证契约 M（内存）的二级缓存失效与图标行为"
    if module == "test_fsx_r9" and method.startswith("test_81_w4b_"):
        return "platform", "平台门槛：验证 SUB DIAL 跨分页选择与按压启动（A3）"
    if module == "test_fsx_r9" and method.startswith("test_80_u5_"):
        return "platform", "平台门槛：验证无图标默认图、载入占位和图标失败后的单格恢复"
    if module == "test_fsx_r9" and method.startswith((
            "test_60_launcher_displays_only_first_10_plugins",
            "test_63_u2_", "test_64_u2_", "test_65_u2_", "test_71_u3_",
            "test_72_u3_", "test_73_u3_", "test_74_u3_")):
        return "platform", "平台门槛：验证 U2/U3 分页缓存、FB1 池交还、占位绘制和 SD 预算"
    if module in {"test_dmrdiag", "test_3d_apps", "test_audiocap", "test_probe",
                  "test_probe_unicorn_suite"}:
        return "apps", f"应用层：{module} 检查随包应用的输出、协议或功能，不作为平台发布门槛"
    if module == "test_sysinfo" and rest.startswith("SysinfoStandaloneTests."):
        return "apps", "应用层：检查 SYSINFO 自身输出与包元数据（P4）"
    if module == "test_sysinfo" and rest.startswith("SysinfoRealFSXTests."):
        return "apps", "应用层：在真实桌面中检查 SYSINFO 页面内容与基准功能（P4）；平台生命周期由最小探针覆盖"
    if module == "test_v3_runtime" and method.startswith((
            "test_demo_v3_", "test_cube3d_", "test_touchcal_", "test_vfpbench_",
            "test_freqhud_", "test_sysinfo_", "test_audiocap_", "test_dmrdiag_")):
        return "apps", "验证指定随包应用的运行时行为"
    if module == "test_fsx_r9" and method.startswith("test_43a_touchcal_"):
        return "apps", "应用层：检查 TOUCHCAL 示例包元数据（P4）"
    if module == "test_fsx_r9" and method.startswith(("test_27_", "test_28_", "test_47_", "test_48_", "test_61_")):
        return "apps", "应用层：检查 FREQHUD/VFPBENCH/AUDIOCAP 自身绘制或采集结果；平台 API 契约由探针覆盖（A1/A8）"
    if module == "test_fsx_r9" and method.startswith("test_17_v3_demo_launch_present_and_return"):
        return "platform", "平台门槛：用随包 v3 可执行包覆盖真实加载器入口、present 翻页和 BACK 回桌面链路（P3/M3/T2）；最小退出/资源路径另由 contract probes 覆盖"
    if module == "test_r12" and method.startswith((
            "test_01_", "test_02_", "test_03_", "test_04_", "test_05_",
            "test_06_", "test_07_", "test_08_")):
        return "apps", "逐个验证随包应用的功能或兼容性"
    if module == "test_v3_desktop_apps" and method.startswith("test_v30_"):
        return "platform", "平台门槛：使用未重编译的 v3.0 应用二进制验证 v3.1 启动、绘制、BACK 返回与资源回收"
    if module == "test_v3_desktop_apps" and method.startswith((
            "test_demo_", "test_cube3d_", "test_touchcal_", "test_vfpbench_",
            "test_freqhud_", "test_sysinfo_", "test_audiocap_", "test_dmrdiag_",
            "test_probe_", "test_rateprobe_")):
        return "apps", "应用层：检查指定随包应用的桌面生命周期或绘制；平台装载/退出由 contract probes 覆盖（P3/T2）"
    if module in {"test_v31_contract", "test_v31a_contract"}:
        if module == "test_v31a_contract":
            return "platform", "平台门槛：验证 v3.1a 输入、同步、BACK、radio 有效位和 TX 租约行为"
        return "platform", "平台门槛：验证 X1 受控发射、退出急停、DMA 静音替换条件与 V3-1 ROM 跳板契约"
    if module == "test_txtest":
        return "platform", "平台门槛：验证 X1 TXTEST 的最低功率、两步确认、5 秒租约、音频单音与停止路径"
    if module == "test_contract_probes":
        clause = method.split("_", 3)[2] if method.startswith("test_contract_") else "F1"
        return "platform", f"平台门槛：最小 v3 探针验证契约 {clause}，不依赖随包应用功能"
    if module == "test_batch1_regressions":
        clause = method.split("_", 3)[2] if method.startswith("test_contract_") else "M1"
        return "platform", f"平台门槛：正式回归验证契约 {clause} 的第 1 批平台行为"
    clause = _contract_clause(module, lower)
    detail = _contract_reason(module, lower, clause)
    return "platform", f"平台门槛：{detail}（{clause}）"


def _contract_clause(module: str, method: str) -> str:
    if "swap" in method or "restore" in method: return "F4"
    if "animation" in method or "anim" in method: return "F3"
    if "fb2" in method or "canvas" in method or "framebuffer" in method: return "M2/M3/M5"
    if "pool" in method: return "R5"
    if "canary" in method or "stack" in method or "guard" in method: return "M7"
    if "lease" in method: return "R4"
    if "task" in method or "thread" in method: return "R2"
    if "sem" in method or "signal" in method or "lock" in method: return "R3"
    if "file" in method or "fat" in method or "sd" in method or "mount" in method: return "R1/F5"
    if "package" in method or "header" in method or "crc" in method or "plugin" in method or "app_" in method: return "P1/P2/P3"
    if "back" in method or "hang" in method or "exit" in method or "return" in method: return "T2/T3/T4"
    if "key" in method or "touch" in method or "encoder" in method or "input" in method: return "A3"
    if "radio" in method or "freq" in method: return "A9"
    if "audio" in method or "capture" in method: return "A8"
    if "font" in method or "string" in method: return "F2"
    if "version" in method or "abi" in method or "capabilit" in method: return "V1/V2/V4"
    if "build" in method or "log" in method: return "V5"
    if "render" in method or "draw" in method or "present" in method or "display" in method or "vfp" in method: return "A1/M3"
    if "power" in method or "root" in method or "hook" in method or "rom" in method: return "T3/F6"
    return "M1/F6"


def _contract_reason(module: str, method: str, clause: str) -> str:
    details = {
        "F4": "验证 SWAP 区域保存、回读、CRC 与失败回退",
        "F3": "验证动画数据校验、缺失回退和显示切换",
        "M2/M3/M5": "核对画布/帧缓冲/FB2 的边界与保留区排除",
        "M7": "检查栈或保护字的完整性及越界告警",
        "R4": "验证租约句柄有效期、释放和槽位回收",
        "R2": "验证后台任务创建、停止、join 或能力降级",
        "R3": "验证平台互斥信号量跨应用进出保持可用",
        "R1/F5": "验证 FAT 句柄、挂载状态及 SD 故障后的清理",
        "P1/P2/P3": "验证应用包头/CRC/尺寸检查、拒载提示和桌面可用性",
        "T2/T3/T4": "验证 BACK 通知、软卡死宽限、硬卡死恢复或退出屏障",
        "A3": "验证按键、触摸、旋钮钩子与输入事件边界",
        "A9": "验证只读电台快照和频率/模式状态不变",
        "A8": "验证采集缓冲、帧边界及音频接口安全行为",
        "F2": "验证系统字库读取、损坏拒绝和渲染回退",
        "V1/V2/V4": "核对 ABI/平台版本、能力门控与包兼容性",
        "A1/M3": "验证绘图、画布呈现与可见帧缓冲隔离",
        "T3/F6": "验证按键/钩子路径保留原厂恢复边界",
        "M1/F6": "核对应用装载范围与电台恢复路径边界",
    }
    detail = details.get(clause, f"验证契约 {clause} 的平台边界")
    return f"{detail}；由 {module}.{method} 直接检查"


def _write_tier_manifest(impl_dir: Path, cases: list[str]) -> None:
    rows = ["# 测试分层清单", "", "每个发现的用例恰好一行。`platform` 与 `apps` 都是 full 发布门槛的组成部分。", "",
            "| 用例 | 层级 | 理由 |", "|---|---|---|"]
    rows.extend(f"| `{case}` | {tier} | {reason} |" for case in cases
                for tier, reason in [_tier_for_case(case)])
    (impl_dir / "TEST_TIERS.md").write_text("\n".join(rows) + "\n", encoding="utf-8")


def _tier_cases(impl_dir: Path, cases: list[str], tier: str) -> list[str]:
    if tier == "full":
        return cases
    return [case for case in cases if _tier_for_case(case)[0] == tier]


def _quick_harness_cases(cases: list[str]) -> list[str]:
    return [case for case in cases if case.startswith("test_verify_pipeline.")]


def _cache_eligible(case: str, suite: str) -> bool:
    return not (suite == "quick" and case.startswith("test_verify_pipeline."))


def _quick_baseline(changed_since: str | None) -> Path | None:
    """Only an explicit directory snapshot enables quick impact selection."""
    return Path(changed_since).resolve() if changed_since else None


def _rss_kb() -> int:
    try:
        with open("/proc/self/statm", encoding="ascii") as stream:
            resident_pages = int(stream.read().split()[1])
        return resident_pages * os.sysconf("SC_PAGE_SIZE") // 1024
    except (OSError, IndexError, ValueError):
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


class RssSampler:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._active = False
        self._peak = 0
        self._thread = threading.Thread(target=self._sample, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _sample(self) -> None:
        while not self._stop.wait(0.05):
            rss = _rss_kb()
            with self._lock:
                if self._active:
                    self._peak = max(self._peak, rss)

    def begin_case(self) -> None:
        with self._lock:
            self._active = True
            self._peak = _rss_kb()

    def end_case(self) -> int:
        rss = _rss_kb()
        with self._lock:
            self._peak = max(self._peak, rss)
            self._active = False
            return self._peak

    def stop(self) -> None:
        self._stop.set()
        self._thread.join()


def _set_snapshot_test(test_id: str) -> None:
    enabled = (test_id in SNAPSHOT_SAFE_CASES
               and os.environ.get("FSX_NO_SNAPSHOT") != "1")
    for module_name in ("test_fsx_r9", "test_r12"):
        module = sys.modules.get(module_name)
        machine = getattr(module, "R9Machine", None) if module else None
        if machine is not None:
            machine._ALLOW_DESKTOP_SNAPSHOT = enabled


def _worker_snapshot_warmup(impl_dir: Path) -> int:
    os.chdir(impl_dir)
    sys.path.insert(0, str(impl_dir))
    import test_fsx_r9

    captures, restores = test_fsx_r9.warm_desktop_snapshot()
    print(f"desktop snapshot warmup: captures={captures} restores={restores}", flush=True)
    return 0


def _worker_case(case: str, impl_dir: Path) -> int:
    import unittest

    os.chdir(impl_dir)
    sys.path.insert(0, str(impl_dir))
    sampler = RssSampler()
    sampler.start()

    class TimedResult(unittest.TextTestResult):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.records: list[dict[str, object]] = []
            self._pending_class_setup = False
            self._class_setup_started = None

        def begin_class_setup(self):
            self._class_setup_started = time.perf_counter()
            sampler.begin_case()

        def end_class_setup(self):
            self._pending_class_setup = True

        def startTest(self, test):
            now = time.perf_counter()
            if self._pending_class_setup:
                self._case_started = self._class_setup_started
                self._pending_class_setup = False
            else:
                self._case_started = now
                sampler.begin_case()
            self._case_status = "pass"
            _set_snapshot_test(test.id())
            super().startTest(test)

        def addSuccess(self, test):
            if self._case_status not in ("fail", "error"):
                self._case_status = "pass"
            super().addSuccess(test)

        def addFailure(self, test, err):
            self._case_status = "fail"
            super().addFailure(test, err)

        def addError(self, test, err):
            self._case_status = "error"
            super().addError(test, err)

        def addSkip(self, test, reason):
            self._case_status = "skip"
            super().addSkip(test, reason)

        def addExpectedFailure(self, test, err):
            self._case_status = "xfail"
            super().addExpectedFailure(test, err)

        def addUnexpectedSuccess(self, test):
            self._case_status = "xpass"
            super().addUnexpectedSuccess(test)

        def addSubTest(self, test, subtest, err):
            if err is not None:
                self._case_status = "fail" if issubclass(err[0], test.failureException) else "error"
            super().addSubTest(test, subtest, err)

        def stopTest(self, test):
            elapsed = time.perf_counter() - self._case_started
            peak_rss = sampler.end_case()
            self.records.append({
                "case": test.id(),
                "status": self._case_status,
                "test_s": elapsed,
                "peak_rss_kb": peak_rss,
            })
            _set_snapshot_test("")
            super().stopTest(test)

    class TimedSuite(unittest.TestSuite):
        def _handleClassSetUp(self, test, result):
            result.begin_class_setup()
            try:
                super()._handleClassSetUp(test, result)
            finally:
                result.end_class_setup()

    try:
        suite = unittest.defaultTestLoader.loadTestsFromName(case)
        result = unittest.TextTestRunner(stream=sys.stdout, verbosity=1,
                                         resultclass=TimedResult).run(TimedSuite([suite]))
        records = result.records
        if not records:
            records = [{"case": case, "status": "crash", "test_s": None,
                        "peak_rss_kb": _rss_kb()}]
    except BaseException as exc:
        records = [{"case": case, "status": "crash", "test_s": None,
                    "peak_rss_kb": _rss_kb(), "error": repr(exc)}]
        print(f"worker exception: {exc!r}", file=sys.stderr, flush=True)
    finally:
        sampler.stop()
    snapshot_module = sys.modules.get("test_fsx_r9")
    machine = getattr(snapshot_module, "R9Machine", None) if snapshot_module else None
    sfl_module = sys.modules.get("sfl_tool")
    for record in records:
        record["desktop_snapshot_captures"] = int(
            getattr(machine, "_DESKTOP_SNAPSHOT_CAPTURES", 0))
        record["desktop_snapshot_restores"] = int(
            getattr(machine, "_DESKTOP_SNAPSHOT_RESTORES", 0))
        record["sfl_transform_cache_hits"] = int(
            getattr(sfl_module, "_TRANSFORM_CACHE_HITS", 0))
        record["sfl_payload_cache_hits"] = int(
            getattr(sfl_module, "_PAYLOAD_CACHE_HITS", 0))
        print(f"{RESULT_MARKER}{json.dumps(record, sort_keys=True)}", flush=True)
    worker_data = {"case": case, "successful": all(
        row.get("status") in ("pass", "skip", "xfail") for row in records), "records": records}
    print(f"{WORKER_MARKER}{json.dumps(worker_data, sort_keys=True)}", flush=True)
    return 0 if worker_data["successful"] else 1


def _worker_audit(impl_dir: Path) -> int:
    started = time.perf_counter()
    proc = subprocess.run([sys.executable, str(impl_dir / "audit_r9.py")], cwd=impl_dir)
    record = {
        "case": "audit_r9.py",
        "status": "pass" if proc.returncode == 0 else "fail",
        "test_s": time.perf_counter() - started,
        "peak_rss_kb": int(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss),
    }
    print(f"{RESULT_MARKER}{json.dumps(record, sort_keys=True)}", flush=True)
    return proc.returncode


def _copy_sandbox(source_impl: Path, target: Path) -> Path:
    source_root = source_impl.parent
    source_out = source_root / "out"
    source_device_logs = source_root / "device-logs"
    source_tools = source_root / "tools"
    source_samples = source_root / "samples"
    impl_copy = target / "impl"
    shutil.copytree(source_impl, impl_copy,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    if source_out.is_dir():
        shutil.copytree(source_out, target / "out", ignore=shutil.ignore_patterns("audit"))
    if source_tools.is_dir():
        shutil.copytree(source_tools, target / "tools",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    if source_samples.is_dir():
        shutil.copytree(source_samples, target / "samples")
    # v3 artifact checks need linker symbols for packaged applications and the
    # runtime module. Carry only those ELF fixtures into the sandbox.
    source_tmp = source_root / "tmp"
    for language in ("zh", "en"):
        for elf_name in (
            "demo3.elf", "fsx_v3_module.elf", "demo_v3.elf", "cube3d_v3.elf",
            "touchcal_v3.elf", "vfpbench_v3.elf", "freqhud_v3.elf",
            "sysinfo_v3.elf", "audiocap_v3.elf", "dmrdiag_v3.elf",
        ):
            source_elf = source_tmp / f"build-{language}" / elf_name
            if source_elf.is_file():
                target_elf = target / "tmp" / f"build-{language}" / elf_name
                target_elf.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_elf, target_elf)
    for probe_elf_name in ("PROBE.elf", "PROBE-offline.elf"):
        source_probe_elf = source_tmp / "probe-build" / probe_elf_name
        if source_probe_elf.is_file():
            target_probe_elf = target / "tmp" / "probe-build" / probe_elf_name
            target_probe_elf.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_probe_elf, target_probe_elf)
    source_apps = source_root / "apps"
    if source_apps.is_dir():
        shutil.copytree(source_apps, target / "apps",
                        ignore=shutil.ignore_patterns("tmp", "__pycache__", "*.pyc"))
        fixture_src = source_apps / "tmp" / "sq9pd-v35"
        if fixture_src.is_dir():
            shutil.copytree(fixture_src, target / "apps" / "tmp" / "sq9pd-v35")
        else:
            from v3_test_support import ensure_sq9pd_display_sfl
            en_sfl = ensure_sq9pd_display_sfl(source_root)
            if en_sfl is not None and en_sfl.is_file():
                dst_sq = target / "apps" / "tmp" / "sq9pd-v35" / "FTX-1_DISPLAY_V0110.SFL"
                dst_sq.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(en_sfl, dst_sq)
        plugin_elf_src = source_apps / "tmp" / "plugin-build" / "build"
        if plugin_elf_src.is_dir():
            plugin_elf_dst = target / "apps" / "tmp" / "plugin-build" / "build"
            plugin_elf_dst.mkdir(parents=True, exist_ok=True)
            for source_elf in plugin_elf_src.glob("*.elf"):
                shutil.copy2(source_elf, plugin_elf_dst / source_elf.name)
        legacy_audiocap = (source_apps / "tmp" / "plugin-build" / "SD" / "FTX-1" /
                           "APP" / "AUDIOCAP.ftx1app")
        if legacy_audiocap.is_file():
            legacy_audiocap_dst = (target / "apps" / "tmp" / "plugin-build" / "SD" /
                                   "FTX-1" / "APP" / "AUDIOCAP.ftx1app")
            legacy_audiocap_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(legacy_audiocap, legacy_audiocap_dst)
    if source_device_logs.is_dir():
        shutil.copytree(source_device_logs, target / "device-logs")
    source_release_inputs = source_root / "release-inputs"
    if source_release_inputs.is_dir() and not (target / "release-inputs").exists():
        try:
            (target / "release-inputs").symlink_to(source_release_inputs)
        except OSError:
            shutil.copytree(source_release_inputs, target / "release-inputs")
    source_fonts = source_root / "fonts"
    if source_fonts.is_dir() and not (target / "fonts").exists():
        try:
            (target / "fonts").symlink_to(source_fonts)
        except OSError:
            shutil.copytree(source_fonts, target / "fonts")
    return impl_copy


def _proc_table() -> dict[int, dict[str, object]]:
    table: dict[int, dict[str, object]] = {}
    page_kb = os.sysconf("SC_PAGE_SIZE") // 1024
    try:
        entries = os.listdir("/proc")
    except OSError:
        return table
    for entry in entries:
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            stat = Path(f"/proc/{entry}/stat").read_text(encoding="ascii")
            tail = stat[stat.rfind(")") + 1:].split()
            ppid = int(tail[1])
            rss_kb = int(Path(f"/proc/{entry}/statm").read_text(encoding="ascii").split()[1]) * page_kb
            cmd_raw = Path(f"/proc/{entry}/cmdline").read_bytes().replace(b"\0", b" ")
            cmd = cmd_raw.decode("utf-8", errors="replace").strip()
        except (OSError, IndexError, ValueError):
            continue
        table[pid] = {"pid": pid, "ppid": ppid, "rss_kb": rss_kb, "cmd": cmd}
    return table


def _looks_like_test(cmd: str) -> bool:
    lowered = cmd.lower()
    return ("-m unittest" in lowered or "pytest" in lowered or "--worker-case" in lowered
            or "--worker-audit" in lowered or "audit_r9.py" in lowered
            or "test_fsx_r9." in lowered or "test_r12." in lowered
            or "test_dmrdiag." in lowered or "test_sysinfo." in lowered
            or "test_audiocap." in lowered or "test_3d_apps." in lowered
            or "test_plugin_render_guard." in lowered)


def _test_processes() -> list[dict[str, object]]:
    table = _proc_table()
    roots = {pid for pid, row in table.items() if _looks_like_test(str(row["cmd"]))}
    included = set(roots)
    changed = True
    while changed:
        changed = False
        for pid, row in table.items():
            if pid not in included and int(row["ppid"]) in included:
                included.add(pid)
                changed = True
    return [table[pid] for pid in included if pid in table]


def _mem_available_kb(meminfo_path: Path = Path("/proc/meminfo")) -> int:
    try:
        for line in meminfo_path.read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return 1024 * 1024


def _memory_admission(mem_available_kb: int, configured_budget_kb: int,
                      reserve_kb: int = SYSTEM_MEMORY_RESERVE_KB
                      ) -> tuple[bool, int, str | None]:
    """Return whether a case may start and the live RSS budget in KiB."""
    live_budget_kb = max(0, min(configured_budget_kb, mem_available_kb - reserve_kb))
    if mem_available_kb < reserve_kb:
        return False, live_budget_kb, f"MemAvailable is below the {reserve_kb / GIB_KB:g} GiB system hard floor"
    if mem_available_kb < reserve_kb + 2 * GIB_KB:
        return False, live_budget_kb, ("MemAvailable is below the "
                                      f"{reserve_kb / GIB_KB + 2:g} GiB launch threshold")
    return True, live_budget_kb, None


def _system_cpu_ticks() -> tuple[int, int] | None:
    try:
        fields = Path("/proc/stat").read_text(encoding="ascii").splitlines()[0].split()[1:]
        values = [int(value) for value in fields]
        total = sum(values)
        idle = values[3] + (values[4] if len(values) > 4 else 0)
        return total, idle
    except (OSError, ValueError, IndexError):
        return None


class RunMonitor:
    def __init__(self) -> None:
        self.started = time.monotonic()
        self.peak_total_rss_kb = 0
        self.max_process_rss_kb = 0
        self.max_process_pid: int | None = None
        self.high_rss_warnings: list[dict[str, object]] = []
        self._warned: set[int] = set()
        self.cpu_peak_pct = 0.0
        self.cpu_pct_sum = 0.0
        self.cpu_samples = 0
        self._cpu_last = _system_cpu_ticks()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _sample(self) -> None:
        while not self._stop.wait(0.5):
            self.observe_rss()
            cpu_now = _system_cpu_ticks()
            if self._cpu_last and cpu_now:
                total_delta = cpu_now[0] - self._cpu_last[0]
                idle_delta = cpu_now[1] - self._cpu_last[1]
                if total_delta > 0:
                    pct = max(0.0, min(100.0, 100.0 * (total_delta - idle_delta) / total_delta))
                    self.cpu_pct_sum += pct
                    self.cpu_samples += 1
                    self.cpu_peak_pct = max(self.cpu_peak_pct, pct)
            self._cpu_last = cpu_now

    def observe_rss(self) -> None:
        rows = _test_processes()
        total = sum(int(row["rss_kb"]) for row in rows)
        self.peak_total_rss_kb = max(self.peak_total_rss_kb, total)
        for row in rows:
            rss = int(row["rss_kb"])
            pid = int(row["pid"])
            if rss > self.max_process_rss_kb:
                self.max_process_rss_kb, self.max_process_pid = rss, pid
            if rss > HIGH_RSS_KB and pid not in self._warned:
                warning = {"pid": pid, "rss_kb": rss, "cmd": row["cmd"]}
                self.high_rss_warnings.append(warning)
                self._warned.add(pid)
                print(f"WARNING test process {pid} RSS {rss} KiB exceeds 4 GiB: {row['cmd']}",
                      file=sys.stderr, flush=True)

    def stop(self) -> None:
        self._stop.set()
        self._thread.join()

    @property
    def cpu_avg_pct(self) -> float:
        return self.cpu_pct_sum / self.cpu_samples if self.cpu_samples else 0.0


def _read_stats(impl_dir: Path) -> dict[str, dict[str, float | int]]:
    stats: dict[str, dict[str, float | int]] = {}
    fallback = impl_dir.parent / "tmp" / "baseline-full.json"
    if fallback.is_file():
        try:
            data = json.loads(fallback.read_text(encoding="utf-8"))
            stats.update({str(row["case"]): {"test_s": float(row.get("test_s") or 60),
                                              "peak_rss_kb": int(row.get("peak_rss_kb") or DEFAULT_TEST_RSS_KB)}
                          for row in data.get("cases", [])})
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            pass
    stats_path = impl_dir / "test_stats.json"
    if stats_path.is_file():
        try:
            raw = json.loads(stats_path.read_text(encoding="utf-8"))
            rows = raw.get("cases", raw)
            stats.update({str(case): value for case, value in rows.items()
                          if isinstance(value, dict) and value.get("test_s") is not None})
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    return stats


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _digest_tree(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    files: list[Path] = []
    for root in paths:
        if root.is_file():
            files.append(root)
        elif root.is_dir():
            for directory, names, filenames in os.walk(root):
                names[:] = sorted(name for name in names if name not in {"__pycache__", ".git"})
                for filename in sorted(filenames):
                    path = Path(directory) / filename
                    if path.suffix == ".pyc":
                        continue
                    files.append(path)
    for path in sorted(set(files)):
        try:
            rel = str(path)
            digest.update(rel.encode("utf-8", errors="surrogateescape"))
            digest.update(b"\0")
            digest.update(bytes.fromhex(_sha256_file(path)))
        except OSError:
            digest.update(b"missing\0" + str(path).encode())
    return digest.hexdigest()


def _fingerprints(impl_dir: Path, cases: list[str]) -> dict[str, str]:
    source_root = impl_dir.parent
    sfl = source_root / "out" / "FTX-1_DISPLAY_V0110.SFL"
    if not sfl.is_file():
        candidates = list((source_root / "out").glob("*.SFL")) if (source_root / "out").is_dir() else []
        sfl = candidates[0] if candidates else sfl
    shared_paths = [source_root / "apps", source_root / "device-logs", source_root / "out" / "SD",
                    impl_dir / "build_r9.py", impl_dir / "mutation_checks.py",
                    impl_dir / "test_impact.json", impl_dir / "verify_pipeline.py",
                    impl_dir / "v3_test_support.py", source_root / "tools" / "sfl_tool.py"]
    shared_digest = _digest_tree(shared_paths)
    runner_digest = _sha256_file(Path(__file__).resolve())
    sfl_digest = _sha256_file(sfl) if sfl.is_file() else "missing"
    result: dict[str, str] = {}
    for case in cases:
        module = case.split(".", 1)[0]
        test_file = impl_dir / f"{module}.py"
        digest = hashlib.sha256()
        digest.update(case.encode())
        digest.update(_sha256_file(test_file).encode() if test_file.is_file() else b"missing-test")
        digest.update(sfl_digest.encode())
        digest.update(shared_digest.encode())
        digest.update(runner_digest.encode())
        result[case] = digest.hexdigest()
    return result


def _load_cache(cache_path: Path) -> dict[str, dict[str, object]]:
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        return payload.get("cases", {})
    except (OSError, json.JSONDecodeError, AttributeError):
        return {}


def _parse_c_functions(text: str) -> tuple[dict[str, str], str]:
    """Return top-level C function bodies and all source outside those bodies."""
    masked = list(text)
    i = 0
    state = "code"
    while i < len(text):
        if state == "code":
            if text.startswith("//", i):
                state = "line"
                masked[i:i + 2] = "  "
                i += 2
                continue
            if text.startswith("/*", i):
                state = "block"
                masked[i:i + 2] = "  "
                i += 2
                continue
            if text[i] == '"':
                state = "string"
                masked[i] = " "
            elif text[i] == "'":
                state = "char"
                masked[i] = " "
        elif state == "line":
            if text[i] == "\n":
                state = "code"
            else:
                masked[i] = " "
        elif state == "block":
            if text.startswith("*/", i):
                masked[i:i + 2] = "  "
                state = "code"
                i += 2
                continue
            if text[i] != "\n":
                masked[i] = " "
        else:
            if text[i] == "\\" and i + 1 < len(text):
                masked[i] = masked[i + 1] = " "
                i += 2
                continue
            end = '"' if state == "string" else "'"
            if text[i] == end:
                state = "code"
            if text[i] != "\n":
                masked[i] = " "
        i += 1
    code = "".join(masked)
    functions: dict[str, str] = {}
    ranges: list[tuple[int, int]] = []
    depth = 0
    segment_start = 0
    brace_start = None
    for pos, char in enumerate(code):
        if char == "{" and depth == 0:
            header = code[segment_start:pos].strip()
            match = re.search(r"([A-Za-z_]\w*)\s*\([^;{}]*\)\s*(?:__attribute__\s*\([^{}]*\)\s*)?$", header)
            if match and match.group(1) not in {"if", "for", "while", "switch"}:
                brace_start = pos
            else:
                brace_start = None
            depth = 1
        elif char == "{" and depth:
            depth += 1
        elif char == "}" and depth:
            depth -= 1
            if depth == 0:
                if brace_start is not None:
                    name = match.group(1)
                    start = segment_start
                    end = pos + 1
                    functions[name] = text[start:end]
                    ranges.append((start, end))
                segment_start = pos + 1
                brace_start = None
        elif char == ";" and depth == 0:
            segment_start = pos + 1
    outside: list[str] = []
    cursor = 0
    for start, end in ranges:
        outside.append(text[cursor:start])
        cursor = end
    outside.append(text[cursor:])
    return functions, "".join(outside)


def _asm_labels(text: str) -> dict[str, str]:
    lines = text.splitlines(keepends=True)
    labels: dict[str, str] = {}
    name = "<before-first-label>"
    body: list[str] = []
    for line in lines:
        match = re.match(r"^\s*([A-Za-z_.$][\w.$]*):\s*(?:[#;].*)?$", line.rstrip("\n"))
        if match:
            labels[name] = "".join(body)
            name, body = match.group(1), [line]
        else:
            body.append(line)
    labels[name] = "".join(body)
    return labels


def _load_impact(impl_dir: Path) -> dict[str, object]:
    path = impl_dir / "test_impact.json"
    if not path.is_file():
        raise RuntimeError(f"Missing impact map: {path}")
    impact = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(impact, dict):
        raise RuntimeError(f"Invalid impact map: {path}: root must be an object")
    tags = impact.get("tags")
    tests = impact.get("tests")
    if not isinstance(tags, dict):
        raise RuntimeError(f"Invalid impact map: {path}: tags must be an object")
    if not isinstance(tests, dict):
        raise RuntimeError(f"Invalid impact map: {path}: tests must be an object")
    for tag, config in tags.items():
        if not isinstance(tag, str) or not isinstance(config, dict):
            raise RuntimeError(f"Invalid impact map: {path}: tags.{tag} must be an object")
        for field in ("paths", "fsx_functions", "asm_labels"):
            values = config.get(field, [])
            if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
                raise RuntimeError(f"Invalid impact map: {path}: tags.{tag}.{field} must be a string list")
    for case, case_tags in tests.items():
        if (not isinstance(case, str) or not isinstance(case_tags, list)
                or any(not isinstance(tag, str) for tag in case_tags)):
            raise RuntimeError(f"Invalid impact map: {path}: tests.{case} must be a string list")
        unknown_tags = sorted(set(case_tags) - set(tags))
        if unknown_tags:
            raise RuntimeError(f"Invalid impact map: {path}: tests.{case} has unknown tags {unknown_tags}")
    return impact


def _compare_dirs(current_root: Path, baseline_root: Path) -> list[str]:
    current_root = current_root.resolve()
    baseline_root = baseline_root.resolve()
    ignore_dirs = {"__pycache__", ".git", "tmp"}
    ignore_root_files = {"codex.log", "codex-last.txt", "impl/test_stats.json"}

    def collect(root: Path, *, skip_reference_copy: bool = False) -> dict[str, Path]:
        found: dict[str, Path] = {}
        if not root.exists():
            return found
        for directory, names, filenames in os.walk(root):
            names[:] = sorted(
                name for name in names
                if name not in ignore_dirs and not name.startswith("out")
                and not (skip_reference_copy and name == "release-root")
            )
            for filename in filenames:
                path = Path(directory) / filename
                relative = path.relative_to(root).as_posix()
                if (relative in ignore_root_files or filename.endswith((".pyc", ".swp", ".tmp"))):
                    continue
                found[relative] = path
        return found

    nested_reference = baseline_root == current_root / "release-root"
    current = collect(current_root, skip_reference_copy=nested_reference)
    baseline = collect(baseline_root)
    changed: list[str] = []
    for relative in sorted(set(current) | set(baseline)):
        a, b = current.get(relative), baseline.get(relative)
        if a is None or b is None or a.read_bytes() != b.read_bytes():
            changed.append(relative)
    return changed


def _function_changes(current: Path | None, baseline: Path | None, relative: str) -> tuple[list[str], bool]:
    old = baseline.read_text(encoding="utf-8", errors="replace") if baseline and baseline.is_file() else ""
    new = current.read_text(encoding="utf-8", errors="replace") if current and current.is_file() else ""
    import re
    if relative.endswith(".c"):
        old_functions, old_outside = _parse_c_functions(old)
        new_functions, new_outside = _parse_c_functions(new)
        changed = sorted(name for name in set(old_functions) | set(new_functions)
                         if old_functions.get(name) != new_functions.get(name))
        return changed, old_outside != new_outside
    old_labels, new_labels = _asm_labels(old), _asm_labels(new)
    changed = sorted(name for name in set(old_labels) | set(new_labels)
                     if old_labels.get(name) != new_labels.get(name) and name != "<before-first-label>")
    return changed, old_labels.get("<before-first-label>") != new_labels.get("<before-first-label>")


def _changed_lines(current: Path | None, baseline: Path | None) -> str:
    old = baseline.read_text(encoding="utf-8", errors="replace").splitlines() if baseline and baseline.is_file() else []
    new = current.read_text(encoding="utf-8", errors="replace").splitlines() if current and current.is_file() else []
    return "\n".join(line[1:] for line in difflib.unified_diff(old, new, lineterm="")
                      if line.startswith(("+", "-")) and not line.startswith(("+++", "---")))


def _plan_impact(impl_dir: Path, baseline_root: Path | None, impact: dict[str, object],
                 full_cases: list[str]) -> dict[str, object]:
    current_root = impl_dir.parent
    tags_config = impact.get("tags", {})
    if baseline_root is None:
        return {
            "changed_files": [], "changed_functions": {}, "tags": [], "affected_cases": full_cases,
            "selected_cases": full_cases, "fallback_full": True,
            "reasons": ["缺少 --changed-since 基准目录，按未知危险改动回退 full"],
            "dangerous": True, "danger_reasons": ["改动无法分析，按危险处理"],
        }
    changed_files = _compare_dirs(current_root, baseline_root)
    changed_functions: dict[str, list[str]] = {}
    found_tags: set[str] = set()
    reasons: list[str] = []
    unknown: list[str] = []
    dangerous_paths = impact.get("dangerous_path_patterns", [])
    danger_reasons: list[str] = []
    for relative in changed_files:
        changed_text = _changed_lines(current_root / relative, baseline_root / relative)
        if (relative.endswith((".c", ".S", ".h", ".ld"))
                and re.search(r"(?i)\b(nor|flash|erase|eeprom|nvm|transmit|transmitter|tx|power_key|poweroff|bootloader|reset_vector)\b|0x6040(?:0000|0020|1000)", changed_text)):
            danger_reasons.append(f"改动内容命中硬件/引导/功率关键词：{relative}")
        if any(fnmatch.fnmatch(relative, pattern) for pattern in dangerous_paths):
            danger_reasons.append(f"危险路径改动：{relative}")
        if relative == "impl/fsx.c":
            names, outside_changed = _function_changes(current_root / relative, baseline_root / relative,
                                                        relative)
            changed_functions[relative] = names
            function_tags: set[str] = set()
            for tag, config in tags_config.items():
                for function in config.get("fsx_functions", []):
                    if function in names:
                        function_tags.add(tag)
            if outside_changed:
                unknown.append(f"{relative}: 文件级/全局区域变化未映射")
            unmapped = [name for name in names if not any(name in cfg.get("fsx_functions", [])
                                                          for cfg in tags_config.values())]
            if unmapped:
                unknown.append(f"{relative}: 未登记函数 {', '.join(unmapped)}")
            if not names and not outside_changed:
                unknown.append(f"{relative}: 无法解析差异")
            found_tags.update(function_tags)
            continue
        if relative.endswith(".S"):
            names, outside_changed = _function_changes(current_root / relative, baseline_root / relative,
                                                        relative)
            changed_functions[relative] = names
            mapped = set()
            for tag, config in tags_config.items():
                if set(names) & set(config.get("asm_labels", [])):
                    mapped.add(tag)
            if outside_changed or any(not any(name in cfg.get("asm_labels", [])
                                              for cfg in tags_config.values()) for name in names):
                unknown.append(f"{relative}: 存在未登记或无法解析的汇编标签")
            found_tags.update(mapped)
        elif relative.endswith(".c"):
            names, outside_changed = _function_changes(current_root / relative, baseline_root / relative,
                                                        relative)
            changed_functions[relative] = names
            path_registered = any(
                fnmatch.fnmatch(relative, pattern)
                for config in tags_config.values()
                for pattern in config.get("paths", [])
            )
            if outside_changed and not path_registered:
                unknown.append(f"{relative}: 文件级/全局区域变化未映射")
        matched = False
        for tag, config in tags_config.items():
            if any(fnmatch.fnmatch(relative, pattern) for pattern in config.get("paths", [])):
                found_tags.add(tag)
                matched = True
        if not matched:
            unknown.append(f"{relative}: 文件路径未登记")
    if unknown:
        reasons.extend(unknown)
    tests = impact.get("tests", {})
    affected = sorted({case for case, case_tags in tests.items() if set(case_tags) & found_tags})
    safe_cases = set(impact.get("always_run_cases", []))
    invalid_map = sorted(safe_cases - set(full_cases))
    if invalid_map:
        raise RuntimeError("Impact map contains unknown always-run tests: " + ", ".join(invalid_map))
    danger_tags = set(impact.get("dangerous_tags", []))
    hit_danger_tags = sorted(found_tags & danger_tags)
    if hit_danger_tags:
        danger_reasons.append("危险标签：" + ", ".join(hit_danger_tags))
    fallback_full = bool(unknown or danger_reasons)
    selected = list(full_cases) if fallback_full else sorted(set(affected) | safe_cases,
                                                             key=full_cases.index)
    if unknown:
        reasons.append("包含未登记文件/函数，安全默认回退 full")
    elif danger_reasons:
        reasons.append("改动命中危险路径/标签，回退 full")
    return {
        "changed_files": changed_files,
        "changed_functions": changed_functions,
        "tags": sorted(found_tags),
        "affected_cases": affected,
        "selected_cases": selected,
        "fallback_full": fallback_full,
        "reasons": reasons,
        "dangerous": bool(danger_reasons or unknown),
        "danger_reasons": danger_reasons + (["未分类变化按危险处理"] if unknown else []),
    }


def _normalize_affected_files(impl_dir: Path, changed_files: list[str]) -> list[str]:
    root = impl_dir.resolve().parent
    normalized: set[str] = set()
    for raw in changed_files:
        value = os.fspath(raw)
        if not value or "\0" in value:
            raise ValueError("--affected paths must be non-empty file names")
        path = Path(value)
        if path.is_absolute():
            try:
                relative = path.resolve(strict=False).relative_to(root).as_posix()
            except ValueError as exc:
                raise ValueError(f"affected path is outside the project tree: {value}") from exc
        else:
            value = value.replace("\\", "/")
            while value.startswith("./"):
                value = value[2:]
            parts = value.split("/")
            if ".." in parts:
                raise ValueError(f"affected path must stay inside the project tree: {value}")
            relative = "/".join(part for part in parts if part not in ("", "."))
        if not relative:
            raise ValueError("--affected paths must name files inside the project tree")
        normalized.add(relative)
    return sorted(normalized)


def _plan_affected_files(impl_dir: Path, changed_files: list[str],
                         impact: dict[str, object], full_cases: list[str]) -> dict[str, object]:
    normalized = _normalize_affected_files(impl_dir, changed_files)
    tags_config = impact.get("tags", {})
    tests = impact.get("tests", {})
    if not isinstance(tags_config, dict) or not isinstance(tests, dict):
        raise RuntimeError("Impact map must define tag and test mappings")

    mapping_errors: list[str] = []
    always_cases = set(impact.get("always_run_cases", []))
    invalid_always = sorted(always_cases - set(full_cases))
    missing_cases = sorted(set(full_cases) - set(tests) - always_cases)
    stale_cases = sorted(set(tests) - set(full_cases))
    if invalid_always:
        mapping_errors.append("未知 always-run 用例：" + ", ".join(invalid_always))
    if missing_cases:
        mapping_errors.append("未登记测试用例：" + ", ".join(missing_cases))
    if stale_cases:
        mapping_errors.append("映射表残留旧用例：" + ", ".join(stale_cases))

    found_tags: set[str] = set()
    unknown_paths: list[str] = []
    danger_reasons: list[str] = []
    dangerous_paths = impact.get("dangerous_path_patterns", [])
    for relative in normalized:
        matched = False
        for tag, config in tags_config.items():
            paths = config.get("paths", []) if isinstance(config, dict) else []
            if any(fnmatch.fnmatchcase(relative, pattern) for pattern in paths):
                found_tags.add(tag)
                matched = True
        if not matched:
            unknown_paths.append(relative)
        for pattern in dangerous_paths:
            if fnmatch.fnmatchcase(relative, pattern):
                danger_reasons.append(f"危险路径改动：{relative}")
                break

    invalid_tags = sorted({tag for case_tags in tests.values()
                           if isinstance(case_tags, list) for tag in case_tags
                           if tag not in tags_config})
    if invalid_tags:
        mapping_errors.append("映射表含未知标签：" + ", ".join(invalid_tags))
    affected = sorted(
        (case for case, case_tags in tests.items()
         if case in full_cases and isinstance(case_tags, list)
         and set(case_tags) & found_tags),
        key=full_cases.index,
    )
    hit_danger_tags = sorted(found_tags & set(impact.get("dangerous_tags", [])))
    if hit_danger_tags:
        danger_reasons.append("危险标签：" + ", ".join(hit_danger_tags))
    if not normalized:
        mapping_errors.append("没有提供可分析的改动文件")
    if unknown_paths:
        mapping_errors.append("未登记改动路径：" + ", ".join(unknown_paths))

    fallback_full = bool(mapping_errors or danger_reasons)
    selected = (list(full_cases) if fallback_full else
                sorted(set(affected) | always_cases, key=full_cases.index))
    reasons = list(mapping_errors)
    if danger_reasons:
        reasons.append("改动命中危险路径或标签，安全默认回退 full")
    return {
        "changed_files": normalized,
        "changed_functions": {},
        "tags": sorted(found_tags),
        "affected_cases": affected,
        "selected_cases": selected,
        "fallback_full": fallback_full,
        "reasons": reasons,
        "dangerous": bool(danger_reasons or mapping_errors),
        "danger_reasons": danger_reasons,
        "mapping_errors": mapping_errors,
    }


def _format_plan(plan: dict[str, object]) -> None:
    print("影响分析：")
    for path in plan.get("changed_files", []):
        print(f"  changed: {path}")
        for function in plan.get("changed_functions", {}).get(path, []):
            print(f"    function: {function}")
    print("  tags: " + (", ".join(plan.get("tags", [])) or "(none)"))
    print(f"  fallback_full: {str(bool(plan.get('fallback_full'))).lower()}")
    for reason in plan.get("reasons", []):
        print(f"  reason: {reason}")
    print(f"  dangerous: {str(bool(plan.get('dangerous'))).lower()}")
    for reason in plan.get("danger_reasons", []):
        print(f"  danger_reason: {reason}")
    print(f"  selected_cases: {len(plan.get('selected_cases', []))}")


def _read_worker_record(log_path: Path, expected: str) -> dict[str, object]:
    found = None
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith(RESULT_MARKER):
            row = json.loads(line[len(RESULT_MARKER):])
            if row.get("case") == expected:
                found = row
    return found or {"case": expected, "status": "crash", "test_s": None, "peak_rss_kb": None}


def _tail(path: Path, count: int) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()[-count:]
    except OSError:
        return []


def _pace_ratio(results: dict[str, dict[str, object]] | None,
                durations: dict[str, float]) -> float:
    """Observed/historical duration ratio of finished cases, clamped to [0.5, 4]."""
    actual = hist = 0.0
    for case, row in (results or {}).items():
        if row.get("status") == "cached-pass" or durations.get(case, 0) <= 0:
            continue
        actual += float(row.get("test_s") or 0)
        hist += durations[case]
    if hist < 30.0:
        return 1.0
    return min(4.0, max(0.5, actual / hist))


def _eta_seconds(pending: list[str], active: dict[int, dict[str, object]],
                 durations: dict[str, float], jobs: int,
                 results: dict[str, dict[str, object]] | None = None) -> float:
    ratio = _pace_ratio(results, durations)
    def estimate(case: str) -> float:
        value = durations.get(case, 60.0)
        return (value if value > 0 else 60.0) * ratio
    queued = sum(estimate(case) for case in pending)
    active_remaining = [max(0.0, estimate(str(row["case"])) -
                            (time.monotonic() - float(row["started_mono"])))
                        for row in active.values()]
    return max(active_remaining, default=0.0) + queued / max(1, jobs)


def _status_payload(suite: str, started_iso: str, started_mono: float,
                    scheduled: list[str], results: dict[str, dict[str, object]],
                    active: dict[int, dict[str, object]], pending: list[str],
                    durations: dict[str, float], jobs: int,
                    recent_failure: dict[str, object] | None) -> dict[str, object]:
    rows = list(results.values())
    return {
        "suite": suite,
        "started_at": started_iso,
        "total": len(scheduled),
        "completed": len(rows),
        "passed": sum(row.get("status") in ("pass", "cached-pass", "xfail") for row in rows),
        "failed": sum(row.get("status") in ("fail", "error", "crash") for row in rows),
        "skipped": sum(row.get("status") == "skip" for row in rows),
        "running": [{"case": row["case"], "started_at": row["started_at"],
                     "elapsed_s": round(time.monotonic() - float(row["started_mono"]), 1)}
                    for row in active.values()],
        "remaining_s": round(_eta_seconds(pending, active, durations, jobs, results), 1),
        "recent_failure": recent_failure,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "elapsed_s": round(time.monotonic() - started_mono, 1),
    }


def _print_status_file(path: Path) -> int:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"无法读取状态文件 {path}: {exc}", file=sys.stderr)
        return 2
    total, done = int(data.get("total", 0)), int(data.get("completed", 0))
    print(f"套件: {data.get('suite', '?')} | 进度: {done}/{total} | "
          f"通过 {data.get('passed', 0)} 失败 {data.get('failed', 0)} 跳过 {data.get('skipped', 0)}")
    print(f"开始: {data.get('started_at', '?')} | 已用 {float(data.get('elapsed_s', 0)):.1f}s | "
          f"预计剩余 {float(data.get('remaining_s', 0)):.1f}s")
    running = data.get("running", [])
    print(f"运行中 ({len(running)}):")
    for row in running:
        print(f"  {row['case']} | {float(row['elapsed_s']):.1f}s")
    failure = data.get("recent_failure")
    if failure:
        print(f"最近失败: {failure.get('case')} | 日志: {failure.get('log_path')}")
        for line in failure.get("last_20_lines", []):
            print(f"  {line}")
    return 0


def _default_jobs() -> int:
    return detect_resource_plan(
        stats_path=Path(__file__).resolve().with_name("test_stats.json"),
    ).jobs


def _worker_utilization_pct(busy_s: float, wall_elapsed_s: float) -> float:
    """Return a worker slot's share of elapsed wall time spent running tests."""
    return 100.0 * busy_s / max(0.001, wall_elapsed_s)


def _quick_build(impl_dir: Path, scratch_root: Path) -> int:
    """Refresh both DISPLAY builds before impact-selected quick tests."""
    root = impl_dir.parent
    task_tmp = (root.parent / "tmp").resolve()
    task_tmp.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TMPDIR"] = str(task_tmp)
    env["FSX_TASK_TMPDIR"] = str(task_tmp)
    env["FSX_TMP_BUILD_ROOT"] = str(root / "tmp")
    env["FSX_TEST_TIER"] = "dev"
    ulimit_kb = int(os.environ.get("FSX_TEST_ULIMIT_KB", "16000000"))
    builds = (
        ("zh", [sys.executable, "-u", str(root / "impl/build_r9.py")]),
        ("en", [sys.executable, "-u", str(root / "impl/build_r9.py"),
                 "--lang", "en", "--output-dir", "out/en"]),
    )
    scratch_root.mkdir(parents=True, exist_ok=True)
    for language, command in builds:
        log_path = scratch_root / f"quick-build-{language}.log"
        print(f"quick build {language}: {log_path}", flush=True)
        with log_path.open("w", encoding="utf-8") as log:
            result = subprocess.run(
                ["bash", "-c", f"ulimit -v {ulimit_kb}; exec \"$@\"", "quick-ulimit", *command],
                cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT, check=False,
            )
        if result.returncode != 0:
            print(f"quick build {language} failed with exit {result.returncode}; see {log_path}",
                  file=sys.stderr, flush=True)
            return result.returncode
    return 0


def _run_suite(args: argparse.Namespace) -> int:
    started = time.perf_counter()
    impl_dir = Path(args.impl_dir).resolve()
    scratch_root = Path(args.scratch_root).resolve()
    full_cases = _collect_full_cases(impl_dir)
    if len(full_cases) != EXPECTED_UNITTEST_CASES:
        print(f"WARNING expected {EXPECTED_UNITTEST_CASES} unittest methods, discovered {len(full_cases)}",
              file=sys.stderr)
    impact = _load_impact(impl_dir)
    if args.affected and args.changed_since:
        raise ValueError("--affected and --changed-since cannot be combined")
    baseline_root = (_quick_baseline(args.changed_since)
                     if args.suite == "quick" else
                     (Path(args.changed_since).resolve() if args.changed_since else None))
    plan = (_plan_affected_files(impl_dir, args.affected, impact, full_cases)
            if args.affected else _plan_impact(impl_dir, baseline_root, impact, full_cases))

    if args.suite in ("full", "platform", "apps"):
        _write_tier_manifest(impl_dir, full_cases)
        cases = _tier_cases(impl_dir, full_cases, args.suite)
        include_audit = True
    elif args.suite == "smoke":
        cases = [case for case in SMOKE_CASES if case != "audit_r9.py"]
        include_audit = True
        unknown = sorted(set(cases) - set(full_cases))
        if unknown:
            raise RuntimeError("Unknown smoke cases: " + ", ".join(unknown))
    else:
        cases = list(plan["selected_cases"])
        include_audit = True
        if args.suite == "quick" and not args.affected:
            cases = list(dict.fromkeys([*cases, *_quick_harness_cases(full_cases)]))
    if args.affected:
        selected_cases = set(plan["selected_cases"])
        cases = [case for case in cases if case in selected_cases]
        include_audit = bool(
            plan["fallback_full"] or "impl/audit_r9.py" in plan["changed_files"])
    scheduled = cases + (["audit_r9.py"] if include_audit else [])
    plan["suite_cases"] = cases
    plan["suite"] = args.suite
    if args.plan_only:
        _format_plan(plan)
        print(json.dumps(plan, indent=2, sort_keys=True))
        return 0

    available_kb = _mem_available_kb()
    min_mem_available_kb = available_kb
    reserve_kb = int(args.mem_reserve_gb * GIB_KB)
    mem_budget_kb = (int(args.mem_budget_gb * GIB_KB) if args.mem_budget_gb is not None
                     else max(0, available_kb - reserve_kb))
    if mem_budget_kb <= 0:
        raise RuntimeError("Memory budget must be positive")
    stats = _read_stats(impl_dir)
    max_historical_peak = max((int(row.get("peak_rss_kb", DEFAULT_TEST_RSS_KB)) for row in stats.values()),
                              default=DEFAULT_TEST_RSS_KB)
    durations = {
        case: (float(stats[case]["test_s"]) if case in stats
               else TEST_DURATION_HINTS.get(case, 60.0))
        for case in scheduled
    }
    global LATENCY_CRITICAL_CASES
    LATENCY_CRITICAL_CASES = _select_latency_critical_cases(scheduled, durations)
    peaks = {case: case_rss_estimate_kib(stats, case, max(DEFAULT_TEST_RSS_KB, 512 * 1024))
             for case in scheduled}
    fingerprints = _fingerprints(impl_dir, cases)
    cache_path = Path(args.cache_file).resolve() if args.cache_file else scratch_root / "test_cache.json"
    cache = _load_cache(cache_path)
    cached: dict[str, dict[str, object]] = {}
    tasks: list[str] = []
    for case in cases:
        row = cache.get(case, {})
        requested_tier = os.environ.get("FSX_TEST_TIER", "full")
        cached_tier = row.get("tier", "full")
        tier_compatible = cached_tier == requested_tier or (requested_tier == "dev" and cached_tier == "full")
        if (_cache_eligible(case, args.suite) and not args.no_cache
                and row.get("fingerprint") == fingerprints[case]
                and row.get("status") == "pass" and tier_compatible):
            cached[case] = row
        else:
            tasks.append(case)
    tasks.extend(case for case in scheduled if case == "audit_r9.py")

    if (tasks and os.environ.get("FSX_NO_SNAPSHOT") != "1"
            and any(case in SNAPSHOT_SAFE_CASES for case in tasks)):
        warmup = subprocess.run(
            _worker_command("snapshot-warmup", [
                "--worker-snapshot-warmup", "--impl-dir", str(impl_dir),
            ]), cwd=impl_dir,
        )
        if warmup.returncode != 0:
            raise RuntimeError(f"desktop snapshot warmup failed with exit {warmup.returncode}")

    run_id = f"{args.suite}-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    if args.suite == "quick":
        run_id += f"-{time.time_ns()}"
    run_root = scratch_root / "sandboxes" / run_id
    run_root.mkdir(parents=True, exist_ok=False)
    log_dir = scratch_root / "logs" / run_id
    log_dir.mkdir(parents=True, exist_ok=True)
    slot_count = min(args.jobs, max(1, len(tasks)))
    sandboxes = [_copy_sandbox(impl_dir, run_root / f"worker-{index}") for index in range(slot_count)]
    ordered_tasks = _order_cases(tasks, durations, scheduled)
    pending = list(ordered_tasks)
    free_slots = list(range(slot_count))
    active: dict[int, dict[str, object]] = {}
    results: dict[str, dict[str, object]] = {}
    slot_busy_s = [0.0] * slot_count
    recent_failure: dict[str, object] | None = None
    started_iso = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    status_path = Path(args.run_status_file).resolve() if args.run_status_file else scratch_root / "status" / f"{run_id}.json"
    started_mono = time.monotonic()
    last_progress_notice = started_mono
    for case, row in cached.items():
        results[case] = {
            "case": case, "status": "cached-pass", "test_s": 0.0,
            "cached_test_s": row.get("test_s"), "peak_rss_kb": row.get("peak_rss_kb"),
            "fingerprint": fingerprints[case],
        }

    monitor = RunMonitor()
    monitor.start()
    last_wait_notice = 0.0
    try:
        _write_json_atomic(status_path, _status_payload(args.suite, started_iso, started_mono,
                                                        scheduled, results, active, pending,
                                                        durations, args.jobs, recent_failure))
        while pending or active:
            completed: list[int] = []
            for pid, state in list(active.items()):
                proc = state["proc"]
                code = proc.poll()
                if code is None:
                    continue
                completed.append(pid)
                log_handle = state["log"]
                log_handle.close()
                row = _read_worker_record(state["log_path"], state["case"])
                if code and row.get("status") in ("pass", "skip", "xfail"):
                    row["status"] = "fail"
                row["fingerprint"] = fingerprints.get(str(state["case"]))
                row_peak = int(row.get("peak_rss_kb") or 0)
                if row_peak > HIGH_RSS_KB and not any(
                        int(warning.get("pid", -1)) == int(proc.pid)
                        for warning in monitor.high_rss_warnings):
                    warning = {"pid": int(proc.pid), "rss_kb": row_peak,
                               "cmd": f"completed {state['case']} peak"}
                    monitor.high_rss_warnings.append(warning)
                    print(f"WARNING test process {proc.pid} peak RSS {row_peak} KiB exceeds 4 GiB",
                          file=sys.stderr, flush=True)
                results[str(state["case"])] = row
                slot_busy_s[int(state["slot"])] += time.monotonic() - float(state["started_mono"])
                stats[str(state["case"])] = {
                    "test_s": float(row.get("test_s") or durations.get(str(state["case"]), 60.0)),
                    "peak_rss_kb": int(row.get("peak_rss_kb") or peaks.get(str(state["case"]), DEFAULT_TEST_RSS_KB)),
                }
                if state["case"] == "audit_r9.py":
                    stats["audit_r9.py"] = stats[str(state["case"])]
                if row.get("status") == "pass" and state["case"] != "audit_r9.py":
                    cache[str(state["case"])] = {
                        "fingerprint": fingerprints[str(state["case"])], "status": "pass",
                        "test_s": row.get("test_s"), "peak_rss_kb": row.get("peak_rss_kb"),
                        "tier": os.environ.get("FSX_TEST_TIER", "full"),
                    }
                elif state["case"] != "audit_r9.py":
                    cache.pop(str(state["case"]), None)
                if row.get("status") not in ("pass", "skip", "xfail"):
                    log_path = Path(state["log_path"])
                    tail30 = _tail(log_path, 30)
                    recent_failure = {"case": state["case"], "log_path": str(log_path),
                                      "last_20_lines": _tail(log_path, 20)}
                    print(f"\n失败用例 {state['case']} 日志最后 30 行:", flush=True)
                    for line in tail30:
                        print(line, flush=True)
                done_n = len(results)
                elapsed_total = time.monotonic() - started_mono
                remaining_eta = _eta_seconds(pending, active, durations, args.jobs, results)
                print(f"[{done_n}/{len(scheduled)}] {row.get('status')} {state['case']} "
                      f"耗时 {float(row.get('test_s') or 0):.2f}s | 运行中 {len(active)} "
                      f"| 已用时间 {elapsed_total:.1f}s | 预计剩余 {remaining_eta:.1f}s", flush=True)
                free_slots.append(int(state["slot"]))
                del active[pid]
            if completed:
                _write_json_atomic(impl_dir / "test_stats.json", {"version": 1, "cases": stats})
                _write_json_atomic(cache_path, {"version": 1, "cases": cache})

            launched = False
            while pending and free_slots:
                case = pending[0]
                mem_available_now_kb = _mem_available_kb()
                can_start, live_mem_budget_kb, memory_reason = _memory_admission(
                    mem_available_now_kb, mem_budget_kb, reserve_kb)
                min_mem_available_kb = min(min_mem_available_kb, mem_available_now_kb)
                if not can_start:
                    now = time.monotonic()
                    if now - last_wait_notice > 10:
                        prefix = "WARNING " if mem_available_now_kb < reserve_kb else ""
                        print(f"{prefix}memory gate: {memory_reason}; MemAvailable "
                              f"{mem_available_now_kb} KiB; waiting to start {case}", flush=True)
                        last_wait_notice = now
                    break
                current_rows = _test_processes()
                current_rss = sum(int(row["rss_kb"]) for row in current_rows)
                expected_peak = peaks.get(case, max_historical_peak)
                if current_rss + expected_peak > live_mem_budget_kb:
                    if expected_peak > mem_budget_kb and not active and not current_rows:
                        raise RuntimeError(
                            f"{case} historical peak {expected_peak} KiB exceeds memory budget {mem_budget_kb} KiB")
                    now = time.monotonic()
                    if now - last_wait_notice > 10:
                        print(f"memory gate: RSS {current_rss} KiB + next peak {expected_peak} KiB "
                              f"> live budget {live_mem_budget_kb} KiB "
                              f"(configured ceiling {mem_budget_kb} KiB, MemAvailable "
                              f"{mem_available_now_kb} KiB); waiting", flush=True)
                        last_wait_notice = now
                    break
                pending.pop(0)
                slot = free_slots.pop(0)
                log_path = log_dir / f"{len(results) + len(active):03d}-{case.replace('.', '_')}.log"
                if case == "audit_r9.py":
                    worker_args = ["--worker-audit", "--impl-dir", str(sandboxes[slot])]
                else:
                    worker_args = ["--worker-case", case, "--impl-dir", str(sandboxes[slot])]
                command = _worker_command(str(case), worker_args)
                log_handle = log_path.open("wb")
                proc = subprocess.Popen(command, cwd=sandboxes[slot], stdout=log_handle,
                                        stderr=subprocess.STDOUT)
                active[proc.pid] = {"proc": proc, "case": case, "slot": slot,
                                    "log_path": log_path, "log": log_handle,
                                    "started_mono": time.monotonic(),
                                    "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
                monitor.observe_rss()
                launched = True
            if pending or active:
                if not completed and not launched:
                    time.sleep(POLL_INTERVAL_S)
            now = time.monotonic()
            if now - last_progress_notice >= 30:
                for state in active.values():
                    case = str(state["case"])
                    elapsed = now - float(state["started_mono"])
                    hist = durations.get(case, 60.0)
                    risk = " | 超时风险" if elapsed > hist * 2 else ""
                    print(f"仍在运行: {case} | 已运行 {elapsed:.1f}s{risk}", flush=True)
                last_progress_notice = now
            _write_json_atomic(status_path, _status_payload(args.suite, started_iso, started_mono,
                                                            scheduled, results, active, pending,
                                                            durations, args.jobs, recent_failure))
    finally:
        monitor.stop()

    ordered = [results.get(case, {"case": case, "status": "crash", "test_s": None,
                                  "peak_rss_kb": None}) for case in scheduled]
    wall_elapsed = time.perf_counter() - started
    pass_statuses = ("pass", "skip", "xfail", "cached-pass")
    payload = {
        "suite": args.suite,
        "impl_dir": str(impl_dir),
        "sfl_sha256": _sha256_file(impl_dir.parent / "out" / "FTX-1_DISPLAY_V0110.SFL")
        if (impl_dir.parent / "out" / "FTX-1_DISPLAY_V0110.SFL").is_file() else None,
        "jobs": args.jobs,
        "mem_budget_kb": mem_budget_kb,
        "mem_budget_live_cap_min_kb": max(
            0, min(mem_budget_kb, min_mem_available_kb - reserve_kb)),
        "mem_available_at_start_kb": available_kb,
        "mem_available_min_kb": min_mem_available_kb,
        "memory_reserve_kb": reserve_kb,
        "memory_launch_threshold_kb": reserve_kb + 2 * GIB_KB,
        "memory_limit_kb": int(ULIMIT_KB),
        "run_id": run_id,
        "wall_elapsed_s": wall_elapsed,
        "sum_test_s": sum(float(item.get("test_s") or 0) for item in ordered),
        "cases": ordered,
        "executed_cases": [str(item["case"]) for item in ordered if item.get("status") != "cached-pass"],
        "cached_cases": [str(item["case"]) for item in ordered if item.get("status") == "cached-pass"],
        "passed": sum(item.get("status") in pass_statuses for item in ordered),
        "failed": sum(item.get("status") not in pass_statuses for item in ordered),
        "peak_total_test_rss_kb": monitor.peak_total_rss_kb,
        "max_single_test_process_rss_kb": monitor.max_process_rss_kb,
        "max_single_test_process_pid": monitor.max_process_pid,
        "high_rss_warnings": monitor.high_rss_warnings,
        "system_cpu_avg_pct": monitor.cpu_avg_pct,
        "system_cpu_peak_pct": monitor.cpu_peak_pct,
        "impact_analysis": plan,
        "workers": [],
        "status_file": str(status_path),
    }
    for slot, busy_s in enumerate(slot_busy_s):
        payload["workers"].append({"slot": slot, "busy_s": round(busy_s, 2),
                                   "utilization_pct": round(
                                       _worker_utilization_pct(busy_s, wall_elapsed), 1)})
    result_path = Path(args.result_file).resolve() if args.result_file else scratch_root / "results" / f"{run_id}.json"
    _write_json_atomic(result_path, payload)

    slowest = sorted((row for row in ordered if row.get("test_s") is not None),
                     key=lambda row: float(row["test_s"]), reverse=True)[:10]
    critical = max((float(row.get("test_s") or 0) for row in ordered), default=0.0)
    print("最慢 10 项:")
    for row in slowest:
        print(f"  {float(row['test_s']):8.2f}s {row['case']}")
    print(f"关键路径最长单项 {critical:.2f}s，占测试用例耗时合计 "
          f"{(100 * critical / max(0.001, sum_test := sum(float(item.get('test_s') or 0) for item in ordered))):.1f}%")
    for worker in payload["workers"]:
        print(f"worker {worker['slot']}: 忙碌 {worker['busy_s']:.2f}s, "
              f"利用率 {worker['utilization_pct']:.1f}%")

    for item in ordered:
        rss = item.get("peak_rss_kb")
        rss_text = f"{rss} KiB" if rss is not None else "RSS unavailable"
        elapsed = item.get("test_s")
        time_text = f"{float(elapsed):8.2f}s" if elapsed is not None else "     n/a"
        print(f"{item['status']:11} {time_text} {rss_text:>16}  {item['case']}")
    print(f"{payload['passed']} passed, {payload['failed']} failed; wall {wall_elapsed:.2f}s; "
          f"RSS peak {monitor.peak_total_rss_kb / 1024:.1f} MiB; CPU avg/peak "
          f"{monitor.cpu_avg_pct:.1f}%/{monitor.cpu_peak_pct:.1f}%; results: {result_path}")
    if args.suite in ("full", "platform") and payload["failed"] == 0:
        print(f"平台门槛结论：通过（{args.suite} 套件通过）。")
    elif payload["failed"]:
        print("实机结论：暂不放行（本次测试失败）。")
    elif plan["dangerous"]:
        print("实机结论：暂不放行（危险或无法判定的改动需先通过 full）。")
    else:
        print("实机结论：quick 通过，可以上机；建议后台补跑 full 并随后补报。")
    return 0 if payload["failed"] == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", nargs="?", help="quick, smoke, full, platform, apps, or status")
    parser.add_argument("status_file", nargs="?", help="status JSON path when suite is status")
    parser.add_argument("--impl-dir", default=str(Path(__file__).resolve().parent))
    parser.add_argument("--jobs", type=int,
                        help="maximum concurrent test processes (default: shared resource plan or FSX_TEST_JOBS)")
    parser.add_argument("--mem-reserve-gb", type=float,
                        help="memory to reserve for the system in GiB (default: max(4 GiB, 15%% of MemTotal))")
    parser.add_argument("--mem-budget-gb", type=float,
                        help="RSS budget ceiling in GiB; default is startup MemAvailable minus reserve")
    parser.add_argument("--scratch-root", default=os.environ.get("TMPDIR", "testflow/tmp"))
    parser.add_argument("--result-file")
    parser.add_argument("--status-file", dest="run_status_file",
                        help="write the live run status JSON to this path")
    parser.add_argument("--cache-file")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--changed-since", help="directory snapshot to compare for impact analysis")
    parser.add_argument("--affected", nargs="+", metavar="PATH",
                        help="git-style changed project paths; unknown or dangerous paths run full")
    parser.add_argument("--plan-only", action="store_true", help="print impact analysis without running")
    parser.add_argument("--resource-plan-only", action="store_true",
                        help="print the adaptive resource plan without scheduling tests")
    parser.add_argument("--assume-cpus", type=int, help="simulate a host with at most this many CPUs")
    parser.add_argument("--assume-mem-gb", type=float, help="simulate this MemTotal and available-memory ratio")
    parser.add_argument("--worker-case", help=argparse.SUPPRESS)
    parser.add_argument("--worker-audit", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--worker-snapshot-warmup", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.jobs is not None and args.jobs <= 0:
        parser.error("--jobs must be a positive integer")
    if args.mem_budget_gb is not None and args.mem_budget_gb <= 0:
        parser.error("--mem-budget-gb must be positive")
    if args.mem_reserve_gb is not None and args.mem_reserve_gb < 0:
        parser.error("--mem-reserve-gb must be non-negative")
    impl_dir = Path(args.impl_dir).resolve()
    if args.worker_case:
        return _worker_case(args.worker_case, impl_dir)
    if args.worker_audit:
        return _worker_audit(impl_dir)
    if args.worker_snapshot_warmup:
        return _worker_snapshot_warmup(impl_dir)
    if args.suite == "status":
        if not args.status_file:
            parser.error("status requires a status JSON path")
        return _print_status_file(Path(args.status_file).resolve())
    if args.suite not in ("quick", "smoke", "full", "platform", "apps"):
        parser.error("suite must be quick, smoke, full, platform, apps or status")
    if args.suite is None:
        parser.error("suite must be quick, smoke or full")
    if args.affected and args.changed_since:
        parser.error("--affected and --changed-since cannot be combined")
    scratch_root = Path(args.scratch_root).resolve()
    os.environ.setdefault("FSX_SFL_CACHE_DIR", str(scratch_root / "sfl-cache"))
    os.environ.setdefault("FSX_DESKTOP_SNAPSHOT_CACHE_DIR",
                          str(scratch_root / "desktop-snapshots"))
    os.environ.setdefault("FSX_TEST_TIER", "dev" if args.suite == "quick" else "full")
    impl_dir = Path(args.impl_dir).resolve()
    full_cases = _collect_full_cases(impl_dir)
    if args.suite in ("full", "platform", "apps"):
        planned_cases = _tier_cases(impl_dir, full_cases, args.suite)
    elif args.suite == "smoke":
        planned_cases = [case for case in SMOKE_CASES if case != "audit_r9.py"]
    else:
        if args.suite == "quick":
            baseline = _quick_baseline(args.changed_since)
            impact = _load_impact(impl_dir)
            planned_cases = list(_plan_impact(impl_dir, baseline, impact, full_cases)["selected_cases"])
        else:
            planned_cases = full_cases
    resource_plan = detect_resource_plan(
        stats_path=impl_dir / "test_stats.json",
        workload_cases=planned_cases,
        jobs_override=args.jobs,
        mem_reserve_gb=args.mem_reserve_gb,
        assume_cpus=args.assume_cpus,
        assume_mem_gb=args.assume_mem_gb,
        default_worker_rss_kib=512 * 1024,
    )
    print_plan(resource_plan)
    args.jobs = resource_plan.jobs
    args.mem_reserve_gb = resource_plan.reserve_kib / GIB_KB
    if args.resource_plan_only:
        print(f"测试工作集: {len(planned_cases)} 个用例；tier={os.environ['FSX_TEST_TIER']}")
        return 0
    if args.suite == "quick":
        quick_scratch = Path(args.scratch_root).resolve()
        build_rc = _quick_build(impl_dir, quick_scratch)
        if build_rc != 0:
            return build_rc
    return _run_suite(args)


if __name__ == "__main__":
    raise SystemExit(main())

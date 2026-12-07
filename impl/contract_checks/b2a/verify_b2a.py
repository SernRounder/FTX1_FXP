#!/usr/bin/env python3
"""Offline verification suite for FSX v3 Batch 2a (F3)."""
from __future__ import annotations

import json
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
IMPL = ROOT / "impl"
APPS = ROOT / "apps"
sys.path.insert(0, str(IMPL))
sys.path.insert(0, str(APPS))
sys.path.insert(0, str(ROOT / "tools"))

from elf32 import Elf32  # noqa: E402
import fsx_v3_pack  # noqa: E402
from test_fsx_r9 import (  # noqa: E402
    FB4_ADDR, FB_BYTES, FAT_MOUNT_FLAGS, FSX_STACK_BOTTOM, FSX_STACK_TOP,
    GR1_SHADOW_PTR,
    IMAGE_BASE, R9Machine, plugin_launch_dcache_clean_calls,
)
from test_v3_desktop_apps import _build_inline_v3_pkg  # noqa: E402
from v3_test_support import install_v3_rom_stubs  # noqa: E402

FIRST_0x2B40 = None


def check_1_build_margins_and_safety() -> None:
    zh_man = json.loads((ROOT / "out" / "FSX-R9-manifest.json").read_text(encoding="utf-8"))
    en_man = json.loads((ROOT / "out" / "en" / "FSX-R9-manifest.json").read_text(encoding="utf-8"))
    for label, man, out_dir in (("ZH", zh_man, ROOT / "out"), ("EN", en_man, ROOT / "out" / "en")):
        assert man["fsx_code_free_bytes"] >= 12288, (
            f"{label}: .stub_payload free {man['fsx_code_free_bytes']} < 12288"
        )
        assert man["second_code_free_bytes"] >= 512, (
            f"{label}: .second_payload free {man['second_code_free_bytes']} < 512"
        )
        assert man["v3"]["module_slot_bytes"] == 0x18000 == 98304
        rt = man["v3"]["runtime_module"]
        rt_used = int(rt["image_size"]) + int(rt["bss_size"])
        rt_free = 98304 - rt_used
        # ABI sets a 20 KiB hard minimum for runtime module free space.
        assert rt_free >= 20480, f"{label}: module slot free {rt_free} < 20480"
        assert len(man["writes"]) == 23, f"{label}: patch site count {len(man['writes'])} != 23"

        elf = Elf32(out_dir / "fsx-r9.elf")
        mod_elf = Elf32(out_dir / "fsx_v3_module.elf")
        for sym in ("scan_sd_plugins", "render_launcher", "render_top_strip",
                    "draw_about_screen", "handle_pending_capture", "fsx_desktop_loop"):
            assert sym not in elf.symbols(), f"{label}: {sym} must not reside in fsx-r9.elf"
        for sym in ("scan_sd_plugins", "launch_plugin_with_anim", "launcher_hit_btn",
                    "hit_test_grid", "handle_pending_capture", "fsx_v3_get_shell_service"):
            assert sym in mod_elf.symbols(), f"{label}: {sym} missing from fsx_v3_module.elf"

        # Check forbidden NOR erase/write targets not embedded
        for elf_path in (out_dir / "fsx-r9.elf", out_dir / "fsx_v3_module.elf"):
            raw = elf_path.read_bytes()
            for forbidden in (0x60400004, 0x607C0092):
                assert struct.pack("<I", forbidden) not in raw, (
                    f"{elf_path.name} references forbidden addr {forbidden:#x}"
                )

        # Verify first 0x2B40 bytes match stock baseline SFL when supplied
        from sfl_tool import unpack_sfl
        from v3_test_support import resolve_stock_display_sfl
        stock_sfl = resolve_stock_display_sfl(ROOT)
        if stock_sfl is not None:
            stock_payload, _ = unpack_sfl(stock_sfl.read_bytes())
            out_payload, _ = unpack_sfl((out_dir / "FTX-1_DISPLAY_V0110.SFL").read_bytes())
            assert out_payload[:0x2B40] == stock_payload[:0x2B40], f"{label}: first 0x2B40 bytes changed!"
        else:
            print(f"SKIP {label} 0x2B40 stock comparison: set FSX_STOCK_BASELINE_SFL")

    print(
        f"PASS check_1_build_margins_and_safety: "
        f"ZH stub_free={zh_man['fsx_code_free_bytes']} B, "
        f"cold_free={zh_man['second_code_free_bytes']} B, "
        f"mod_free={98304 - int(zh_man['v3']['runtime_module']['image_size']) - int(zh_man['v3']['runtime_module']['bss_size'])} B"
    )


def check_2_b1_layout_and_pool_exclusion(mutate_leak_module: bool = False) -> None:
    m = R9Machine(skip_splash=True)
    cold = zlib.crc32
    from test_fsx_r9 import seed_verified_cold_code_for_isolated_api_test
    seed_verified_cold_code_for_isolated_api_test(m, m.vfs["SWAP.BIN"])
    m.call_thumb(m.syms["init_stack_canary"])
    m.call_thumb(m.syms["pool_reset"])
    pool_seg = m.syms["pool_segs"]
    if mutate_leak_module:
        # Mutation: restore old 152 KiB seg[0] size that overlapped 96 KiB module slot
        m.write_u32(pool_seg + 4, 0x6091C780 - 0x608F278C)
    base, size = struct.unpack("<2I", bytes(m.mu.mem_read(pool_seg, 8)))
    assert base == 0x608F278C, f"B1 staging base={base:#x}"
    assert size == 0x60904780 - 0x608F278C == 73716, f"B1 staging size={size}"

    out = 0x609F1000
    m.mu.mem_write(out, b"\0" * (8 * 12))
    cnt = m.call_thumb(m.syms["api_mem_regions"], out, 8)
    regions = [struct.unpack("<III", bytes(m.mu.mem_read(out + i * 12, 12))) for i in range(cnt)]
    for lo, sz, _ in regions:
        hi = lo + sz
        assert hi <= 0x60904780 or lo >= 0x6091C780, f"mem_regions leaks module slot: {lo:#x}..{hi:#x}"
        assert hi <= FSX_STACK_BOTTOM or lo >= FSX_STACK_TOP, f"mem_regions leaks stack: {lo:#x}..{hi:#x}"

    # Pool exhaustion test (B1 staging + A tail) leaves stack/pool canaries intact
    n_allocs = 0
    while m.call_thumb(m.syms["api_pool_alloc"], 4096, 16) != 0:
        n_allocs += 1
        assert n_allocs < 256
    assert m.call_thumb(m.syms["api_pool_alloc"], 4096, 16) == 0
    for seg_idx in range(2):
        seg_size, seg_used, seg_act = struct.unpack("<3I", bytes(m.mu.mem_read(pool_seg + seg_idx * 16 + 4, 12)))
        if seg_act:
            assert (seg_size - seg_used) < 4096, f"seg[{seg_idx}] still has {seg_size - seg_used} free"
    assert m.call_thumb(m.syms["api_check_canary"]) == 1, "Canary tripped on pool exhaustion"
    print(f"PASS check_2_b1_layout_and_pool_exclusion: staging=73716 B, {n_allocs}x4K allocs OK, canary OK")


def _run_missing_or_corrupt_case(mode: str, *, with_swap: bool, skip_intercept_mutation: bool = False) -> None:
    m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
    if not with_swap:
        m.fail_swap_save_open = True
    if mode == "missing":
        m.vfs_ui.pop("FSX.ftx1sys", None)
    elif mode == "bad_hdr":
        raw = bytearray(m.vfs_ui["FSX.ftx1sys"])
        raw[0:4] = b"BAD!"
        m.vfs_ui["FSX.ftx1sys"] = bytes(raw)
    elif mode == "bad_crc":
        raw = bytearray(m.vfs_ui["FSX.ftx1sys"])
        raw[-1] ^= 0x55
        m.vfs_ui["FSX.ftx1sys"] = bytes(raw)

    banner_capture: dict[str, bytes] = {}

    if skip_intercept_mutation:
        from unicorn import UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
        mismatch_fn = m.syms["show_module_mismatch_and_return"] & ~1
        ret_root = m.syms["fsx_return_to_root"] & ~1
        def skip_banner_and_return(uc, _a, _s, _d):
            m.write_u32(m.syms["fsx_active"], 0)
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_R1, 0)
            uc.reg_write(UC_ARM_REG_R2, 0)
            uc.reg_write(UC_ARM_REG_PC, ret_root)
        m.mu.hook_add(UC_HOOK_CODE, skip_banner_and_return, begin=mismatch_fn, end=mismatch_fn)

    def cap_on_delay(mach, cnt):
        if mach.delay_args and mach.delay_args[-1] == 100 and "frame" not in banner_capture:
            if mach.flip_calls:
                fb = mach.flip_calls[-1][3]
            elif mach.read_u32(mach.syms["fsx_fallback_active"]):
                # The no-SWAP compatibility path draws the prompt to FB4
                # directly because it has no active GR1 flip chain.
                fb = FB4_ADDR
            else:
                # With no usable SWAP, the back buffer can alias the current
                # GR1 front; capture that visible surface even without a flip.
                fb = mach.read_u32(GR1_SHADOW_PTR)
            banner_capture["frame"] = bytes(mach.mu.mem_read(fb, FB_BYTES))
    m.on_delay_cb = cap_on_delay

    m.run_from_root_hook(max_ticks=20, stop_on_root_return=True)

    assert not m.shutdown_called, f"{mode} (swap={with_swap}): must return to radio without reboot/crash!"
    assert m.root_original_calls >= 1, f"{mode} (swap={with_swap}): failed to return cleanly to radio root!"
    assert m.read_u32(m.syms["fsx_active"]) == 0, f"{mode}: fsx_active must be 0 after return"
    assert m.read_u32(m.syms["fsx_v3_module_loaded"]) == 0, f"{mode}: module_loaded must remain 0"
    assert m.opendir_calls == 0, f"{mode}: desktop scan_sd_plugins must NEVER be entered!"
    assert "frame" in banner_capture, (
        f"{mode}: no prompt frame captured before return; delay_args={m.delay_args[-8:]}, "
        f"flips={m.flip_calls[-8:]}, opens={m.open_modes[-8:]}, "
        f"module_loaded={m.read_u32(m.syms['fsx_v3_module_loaded'])}, "
        f"active={m.read_u32(m.syms['fsx_active'])}, "
        f"fallback={m.read_u32(m.syms['fsx_fallback_active'])}, "
        f"single_layer={m.read_u32(m.syms['fsx_single_layer'])}, "
        f"anim_io_mode={m.read_u32(m.syms['swap_ctx'] + 248)}, "
        f"gr2_front_saved={m.mu.mem_read(m.syms['swap_ctx'] + 290, 1)[0]}"
    )
    frame = banner_capture["frame"]
    # Verify non-black banner box (0x0842) + bright text pixels (0xFFFF)
    bg_px = struct.pack("<H", 0x0842)
    fg_px = struct.pack("<H", 0xFFFF)
    box_row = frame[(232 * 800 + 130) * 2:(232 * 800 + 670) * 2]
    assert bg_px in box_row and fg_px in frame, f"{mode}: prompt box/text missing (black screen)!"


def check_3_missing_and_corrupt_module_interception() -> None:
    for mode in ("missing", "bad_hdr", "bad_crc"):
        for with_swap in (True, False):
            _run_missing_or_corrupt_case(mode, with_swap=with_swap)
    print("PASS check_3_missing_and_corrupt_module_interception: 6/6 scenarios intercepted & returned cleanly")


def check_4_sorted_app_limit_zh_and_en(*, force_dir_order_mutation: bool = False) -> None:
    tpl = (ROOT / "out" / "SD" / "FTX-1" / "APP" / "DEMO3.ftx1app").read_bytes()
    cases = [
        ("ZH", ROOT / "out", "已忽略 2"),
        ("EN", ROOT / "out" / "en", "Ignored 2 apps"),
    ]
    for label, out_dir, expected_status in cases:
        m = R9Machine(
            sfl_path=out_dir / "FTX-1_DISPLAY_V0110.SFL",
            elf_path=out_dir / "fsx-r9.elf",
            skip_splash=True,
        )
        sd_ui = out_dir / "SD" / "FTX-1" / "APP" / "UI"
        m.vfs["SWAP.BIN"] = (out_dir / "SD" / "FTX-1" / "APP" / "SWAP.BIN").read_bytes()
        m.vfs_ui["FSX.ftx1sys"] = (sd_ui / "FSX.ftx1sys").read_bytes()
        m.vfs_ui["FONT.FXF"] = (sd_ui / "FONT.FXF").read_bytes()
        m.preserve_vfs_dir_order = True
        # Insert 42 valid apps in reverse order to prove top-40 selection and sort stability.
        for i in range(42, 0, -1):
            m.vfs[f"Z{i:02d}_APP.ftx1app"] = tpl

        if force_dir_order_mutation:
            from unicorn import UC_HOOK_CODE
            cmp_addr = m.mod_syms["sh_fname_cmp"] & ~1
            m.mu.hook_add(UC_HOOK_CODE, lambda _uc, _a, _s, _d, mach=m: mach._ret(1),
                          begin=cmp_addr, end=cmp_addr)

        m.run_from_root_hook(max_ticks=20)
        fsx_base = m.syms["fsx"]
        assert m.read_u32(fsx_base + 0x5C) == 40, f"{label}: plugin_count != 40"
        plugins_base = m.mod_syms["plugins"]
        registered = [
            bytes(m.mu.mem_read(plugins_base + i * 128, 64)).split(b"\0", 1)[0].decode("ascii")
            for i in range(40)
        ]
        expected_names = [f"Z{i:02d}_APP.ftx1app" for i in range(1, 41)]
        assert registered == expected_names, f"{label}: expected sorted {expected_names}, got {registered}"
        status = bytes(m.mu.mem_read(fsx_base + 0x130, 48)).split(b"\0", 1)[0].decode("utf-8")
        assert expected_status in status, f"{label}: status={status!r} missing {expected_status!r}"
        assert "FSX.LOG" in m.vfs, f"{label}: FSX.LOG missing"
        log_txt = m.vfs["FSX.LOG"].decode("utf-8", errors="replace")
        assert "[WARN][E_APP_LIMIT][SHELL] I:\\FTX-1\\APP | ignored=2 max=40" in log_txt, log_txt

    print("PASS check_4_sorted_app_limit_zh_and_en: sorted top-40 + ZH/EN status + WARN FSX.LOG verified")


def check_5_migrated_shell_smoke() -> None:
    m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
    m.cap_dir_exists = True
    m.vfs["FREQHUD.FXA"] = (ROOT / "out" / "test-fixtures" / "APP" / "FREQHUD.FXA").read_bytes()
    install_v3_rom_stubs(m.mu, root=ROOT, complete_task_on_delay=True)

    # Boot into desktop, verify all 8 offloaded g_fsx_api_v2 gfx pointers populated
    m.run_from_root_hook(max_ticks=12)
    api_base = m.syms["g_fsx_api_v2"]
    for idx in range(3, 50):
        ptr = m.read_u32(api_base + idx * 4)
        assert ptr != 0, f"g_fsx_api_v2[{idx}] is null"
    for gfx_idx in (6, 17, 18, 19, 20, 21, 22, 23):
        ptr = m.read_u32(api_base + gfx_idx * 4)
        assert 0x60904780 <= (ptr & ~1) < 0x6091C780, (
            f"g_fsx_api_v2[{gfx_idx}]={ptr:#x} not inside 96 KiB FSX.ftx1sys slot!"
        )

    # 1. Capture via migrated handle_pending_capture
    m.invoke_sender(0x0301, 2)
    m.call_thumb(m.mod_syms["handle_pending_capture"], count=150_000_000)
    assert "FSX00001.BMP" in m.vfs_cap, "Screenshot failed via migrated module"

    # 2. About screen render via migrated draw_about_screen
    m.call_thumb(m.mod_syms["draw_about_screen"], 0, count=100_000_000)

    # 3. Launch v3 app via migrated launch_plugin_with_anim & return via BACK
    state = {"ticks": 0}
    def on_d(_mach, _cnt):
        if _mach.read_u32(_mach.syms["fsx"] + 0x124) != 0:
            state["ticks"] += 1
            if state["ticks"] == 5:
                _mach.touch_queue.extend([(2, 580, 20), (1, 0, 0), (0, 0, 0)])
    m.on_delay_cb = on_d
    m.max_delays = 80
    # 指令预算只用于防止卡死。U1 关于页用小号字绘制更多文字，之后的桌面重绘要重新载入字形，
    # 实测 5 亿不够、20 亿可以通过，这里取 10 亿。
    m.call_thumb(m.mod_syms["launch_plugin_with_anim"], 0, count=1_000_000_000)
    assert m.read_u32(m.syms["fsx"] + 0x124) == 0
    print("PASS check_5_migrated_shell_smoke: g_fsx_api_v2 in module, capture, About, and app launch/return OK")


def main() -> None:
    check_1_build_margins_and_safety()
    check_2_b1_layout_and_pool_exclusion()
    check_3_missing_and_corrupt_module_interception()
    check_4_sorted_app_limit_zh_and_en()
    check_5_migrated_shell_smoke()
    print("ALL VERIFY-B2A CHECKS PASSED")


if __name__ == "__main__":
    main()

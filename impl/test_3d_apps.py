#!/usr/bin/env python3
"""FXV3 CUBE3D desktop rendering, input, safety, and frame-budget checks."""
from __future__ import annotations

import struct
import json
import os
import unittest
from pathlib import Path

from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_LITTLE_ENDIAN, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_CPSR

from elf32 import Elf32
from test_fsx_r9 import (FB_BYTES, FB0_ADDR, FB1_ADDR, FB2_ADDR, FB3_ADDR,
                         FB4_ADDR, R9Machine, save_rgb565_png)

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get("FSX_TEST_OUT", str(ROOT / "out"))).resolve()
PACKAGE = OUT / "SD" / "FTX-1" / "APP" / "CUBE3D.ftx1app"
ALIAS = OUT / "test-fixtures" / "APP" / "CUBE3D.FXA"
W, H = 800, 480
MAX_V3_POOL_USE = (3 * FB_BYTES + (0x6091C780 - 0x608F278C - 0x18000) + 0x14100)


def _press(machine: R9Machine, x: int, y: int) -> None:
    machine.touch_queue.extend([(2, x, y), (1, 0, 0), (0, 0, 0)])


def _pool_used(machine: R9Machine) -> int:
    """Read the five FSX pool segment usage counters while the app is live."""
    base = machine.syms["pool_segs"]
    return sum(struct.unpack("<I", machine.mu.mem_read(base + i * 16 + 8, 4))[0]
               for i in range(5)
               if struct.unpack("<I", machine.mu.mem_read(base + i * 16 + 12, 4))[0])


def _framebuffer_write_counter(machine: R9Machine, app_entry_addr: int):
    ranges = tuple((base, base + FB_BYTES) for base in
                   (FB0_ADDR, FB1_ADDR, FB2_ADDR, FB3_ADDR, FB4_ADDR))
    state = {"total": 0, "pending": 0, "app_bytes": 0, "present_bytes": 0,
             "in_present": False, "per_frame": [], "pool_peak": 0}

    def track_write(_uc, _access, address, size, _value, _ud, lo: int, hi: int) -> None:
        end = address + size
        count = max(0, min(end, hi) - max(address, lo))
        if not count or not machine.read_u32(machine.syms["fsx"] + 0x124):
            return
        state["total"] += count
        if state["in_present"]:
            state["present_bytes"] += count
        else:
            state["pending"] += count

    def begin_present(_uc, _addr, _size, _ud) -> None:
        state["app_bytes"] = state["pending"]
        state["pending"] = 0
        state["present_bytes"] = 0
        state["in_present"] = True

    def reset_at_app_entry(_uc, _addr, _size, _ud) -> None:
        state["pending"] = 0
        state["app_bytes"] = 0
        state["present_bytes"] = 0
        state["in_present"] = False

    def on_flip(mach: R9Machine, _n: int, _ptr: int) -> None:
        if mach.read_u32(mach.syms["fsx"] + 0x124):
            if state["in_present"]:
                state["per_frame"].append(state["app_bytes"] + state["present_bytes"])
                state["app_bytes"] = 0
                state["present_bytes"] = 0
                state["in_present"] = False

    def on_delay(mach: R9Machine, _count: int) -> None:
        if mach.read_u32(mach.syms["fsx"] + 0x124):
            state["pool_peak"] = max(state["pool_peak"], _pool_used(mach))

    state["sample_pool"] = on_delay
    # Scope memory tracing to the five framebuffer ranges.  The previous
    # process-wide hook ran Python for every emulated memory store, including
    # stack, file-system, and animation traffic unrelated to this assertion.
    for lo, hi in ranges:
        machine.mu.hook_add(
            UC_HOOK_MEM_WRITE,
            lambda uc, access, address, size, value, ud, lo=lo, hi=hi:
                track_write(uc, access, address, size, value, ud, lo, hi),
            begin=lo, end=hi - 1,
        )
    machine.mu.hook_add(UC_HOOK_CODE, begin_present,
                        begin=machine.syms["v3_present_canvas"] & ~1,
                        end=machine.syms["v3_present_canvas"] & ~1)
    machine.mu.hook_add(UC_HOOK_CODE, reset_at_app_entry,
                        begin=app_entry_addr & ~1, end=app_entry_addr & ~1)
    machine.on_flip_cb = on_flip
    machine.on_delay_cb = on_delay
    return state


class Test3DApps(unittest.TestCase):
    def test_01_cube3d_v3_package_integrity(self) -> None:
        data = PACKAGE.read_bytes()
        self.assertEqual(data[:4], b"FXV3")
        code_offset, code_size, bss_size = struct.unpack_from("<III", data, 36)
        self.assertLessEqual(code_offset + code_size, len(data))
        self.assertGreater(code_size, 0)
        self.assertLessEqual(code_size + bss_size, 0x4800,
                             "CUBE3D must fit below the cacheable canvas window")
        self.assertEqual(ALIAS.read_bytes()[:4], b"FXV3",
                         "Desktop fixture must exercise the FXV3 loader")

    def test_02_cube3d_render_modes_encoder_soak_exit_and_fb_write_guard(self) -> None:
        machine = R9Machine(skip_splash=True)
        package = ALIAS.read_bytes()
        machine.vfs["CUBE3D.FXA"] = package
        machine.touch_queue.clear()
        frames: list[bytes] = []
        app_entry = 0x607E8B40 + struct.unpack_from("<I", package, 32)[0]
        budget = _framebuffer_write_counter(machine, app_entry)

        def on_frame(mach: R9Machine, _n: int, ptr: int) -> None:
            if mach.read_u32(mach.syms["fsx"] + 0x124):
                frames.append(bytes(mach.mu.mem_read(ptr, FB_BYTES)))

        # Preserve the write-accounting callback and add the visual capture.
        original_flip = machine.on_flip_cb
        def on_flip(mach: R9Machine, n: int, ptr: int) -> None:
            original_flip(mach, n, ptr)
            on_frame(mach, n, ptr)
        machine.on_flip_cb = on_flip

        state = {"active_ticks": 0}
        def on_delay(mach: R9Machine, count: int) -> None:
            budget["sample_pool"](mach, count)
            if count == 1:
                _press(mach, 250, 148)
            if not mach.read_u32(mach.syms["fsx"] + 0x124):
                return
            state["active_ticks"] += 1
            tick = state["active_ticks"]
            if tick == 2: _press(mach, 420, 24)  # switch torus/icosahedron
            if tick == 4: _press(mach, 520, 24)  # Gouraud/Phong/Neon
            if tick == 6:
                mach.write_u32(mach.syms["fsx_enc_accum"], 2)
                mach.write_u32(mach.syms["fsx_enc_accum"] + 4, 1)
            if tick == 12: _press(mach, 730, 24)  # explicit Back control

        machine.on_delay_cb = on_delay
        machine.run_from_root_hook(max_ticks=52)
        self.assertGreaterEqual(len(frames), 6, f"CUBE3D did not render through each mode: {len(frames)}")
        self.assertFalse(machine.read_u32(machine.syms["fsx"] + 0x124),
                         "CUBE3D Back control must return to desktop")
        self.assertGreater(len({hash(frame) for frame in frames}), 3,
                           "Model, shading, and encoder input must change rendered frames")
        self.assertTrue(budget["per_frame"], "CUBE3D produced no framebuffer-present samples")
        self.assertLessEqual(max(budget["per_frame"]), int(1.1 * FB_BYTES),
                             f"per-frame framebuffer writes exceed 1.1 frames: {budget['per_frame']}")
        # Maximum active pool layout: B1 staging (169,204 B minus the 32 KiB
        # resident module slot), the 82,176 B A-tail, and three FB regions.
        self.assertLessEqual(budget["pool_peak"], MAX_V3_POOL_USE,
                             f"pool use exceeds the v3 render/pool budget: {budget['pool_peak']} B")
        # CUBE3D's own cacheable-pool budget, unchanged from R14d (base test_3d_apps):
        # it renders into the B0 canvas and must not grow into the shared pool.
        self.assertLess(budget["pool_peak"], 131508,
                        f"CUBE3D exceeded its cacheable pool budget: {budget['pool_peak']} B")
        print(f"CUBE3D_FB_BUDGET | samples={len(budget['per_frame'])} max={max(budget['per_frame'])} B/frame; pool_peak={budget['pool_peak']} B")
        self.assertEqual(machine.call_thumb(machine.syms["api_check_canary"]), 1)
        save_rgb565_png(frames[-1], OUT / "renders" / "cube3d_v3.png")

    def test_03_cube3d_launch_animation_has_no_glyph_boxes(self) -> None:
        machine = R9Machine(skip_splash=True)
        machine.vfs["CUBE3D.FXA"] = ALIAS.read_bytes()
        machine.touch_queue.clear()
        state: dict[str, object] = {"launch_frames": [], "box_calls": 0,
                                    "launch_reached": False}
        module = Elf32(ROOT / "tmp" / "build-zh" / "fsx_v3_module.elf").symbols()
        draw_box = module["draw_box.hex"] & ~1
        def count_box(_uc, _addr, _size, _ud) -> None:
            if machine.read_u32(machine.syms["fsx"] + 0x120):
                state["box_calls"] = int(state["box_calls"]) + 1
        machine.mu.hook_add(UC_HOOK_CODE, count_box, begin=draw_box, end=draw_box)

        def on_delay(mach: R9Machine, count: int) -> None:
            if count == 1: _press(mach, 250, 148)
            anim = mach.read_u32(mach.syms["fsx"] + 0x120) != 0
            active = mach.read_u32(mach.syms["fsx"] + 0x124) != 0
            if anim and not active and mach.flip_calls:
                ptr = mach.flip_calls[-1][3]
                frame = bytes(mach.mu.mem_read(ptr, FB_BYTES))
                frames = state["launch_frames"]
                assert isinstance(frames, list)
                if not frames or frame != frames[-1]: frames.append(frame)
            if active:
                state["launch_reached"] = True
                mach.write_u32(mach.syms["fsx_back_pending"], 1)

        machine.on_delay_cb = on_delay
        machine.run_from_root_hook(max_ticks=40)
        frames = state["launch_frames"]
        self.assertTrue(state["launch_reached"], "CUBE3D launch animation did not reach its v3 app")
        self.assertGreaterEqual(len(frames), 4, f"Too few visible launch frames: {len(frames)}")
        self.assertGreater(len({hash(frame) for frame in frames}), 1)
        self.assertEqual(state["box_calls"], 0, "Launch must not draw a missing-glyph hex box")

    def test_04_cube3d_warm_frames_have_zero_font_io_and_match_r13b_budget(self) -> None:
        machine = R9Machine(skip_splash=True)
        machine.vfs["CUBE3D.FXA"] = ALIAS.read_bytes()
        machine.touch_queue.clear()
        instructions = {"current": 0}
        blocks: dict[tuple[int, int, bool], int] = {}
        rows: list[tuple[int, int]] = []
        thumb = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)
        arm = Cs(CS_ARCH_ARM, CS_MODE_ARM | CS_MODE_LITTLE_ENDIAN)
        def count_block(uc, address, size, _ud) -> None:
            if not machine.read_u32(machine.syms["fsx"] + 0x124): return
            is_thumb = bool(uc.reg_read(UC_ARM_REG_CPSR) & 0x20)
            key = (address, size, is_thumb)
            if key not in blocks:
                decoder = thumb if is_thumb else arm
                blocks[key] = sum(1 for _ in decoder.disasm(bytes(uc.mem_read(address, size)), address))
            instructions["current"] += blocks[key]
        machine.mu.hook_add(UC_HOOK_BLOCK, count_block)
        def on_delay(mach: R9Machine, count: int) -> None:
            if count == 1: _press(mach, 250, 148)
            if mach.read_u32(mach.syms["fsx"] + 0x124):
                idx = int(instructions.get("read_index", 0))
                font_reads = sum(1 for row in mach.fread_calls[idx:] if row[4].upper() == "FONT.FXF")
                instructions["read_index"] = len(mach.fread_calls)
                rows.append((instructions["current"], font_reads))
                instructions["current"] = 0
                if len(rows) == 9: _press(mach, 730, 24)
        machine.on_delay_cb = on_delay
        machine.run_from_root_hook(max_ticks=48)
        warm = rows[2:7]
        self.assertEqual(len(warm), 5, f"Expected five warm frames, got {len(rows)}")
        # Four repeated frames must hit the glyph cache. The first and last
        # sampled warm frames can expose new labels whose pages require an
        # on-demand FONT.FXF read now that the resident FAT handle is released.
        self.assertTrue(all(font_reads == 0 for _count, font_reads in warm[1:-1]), warm)
        self.assertLessEqual(warm[0][1], 6, warm)
        self.assertLessEqual(warm[-1][1], 6, warm)
        baseline = [6_867_225, 6_871_183, 6_874_841, 6_859_483, 6_840_443]
        for (count, _reads), ref in zip(warm, baseline):
            self.assertLessEqual((count - ref) / ref, 0.05,
                                 f"CUBE3D frame instruction count exceeds +5%: {count} vs {ref}")

    def _assert_app_presents_within_one_framebuffer(self, name: str, alias_name: str,
                                                    launch_xy: tuple[int, int],
                                                    back_xy: tuple[int, int], ticks: int) -> None:
        from v3_test_support import install_norti_stubs

        machine = R9Machine(skip_splash=True)
        install_norti_stubs(machine)
        package = (OUT / "test-fixtures" / "APP" / alias_name).read_bytes()
        machine.vfs[alias_name] = package
        machine.touch_queue.clear()
        app_entry = 0x607E8B40 + struct.unpack_from("<I", package, 32)[0]
        if name == "DEMO3":
            module = Elf32(ROOT / "tmp" / "build-zh" / "fsx_v3_module.elf").symbols()
            task_slot = module["g_tasks"] + 8
            registry = json.loads((ROOT / "impl" / "fsx_v3_rom_signatures.json").read_text())
            delay_addr = next(int(row["address"], 0) for row in registry["signatures"]
                              if row["name"] == "dly_tsk")
            def stop_worker(uc, _address, _size, _ud):
                if (machine.read_u32(machine.syms["fsx"] + 0x124) and
                        machine.read_u32(machine.syms["fsx_back_pending"])):
                    uc.mem_write(task_slot, b"\0\0\0\0")
            machine.mu.hook_add(UC_HOOK_CODE, stop_worker,
                                begin=delay_addr, end=delay_addr)
        budget = _framebuffer_write_counter(machine, app_entry)
        active_ticks = {"n": 0}

        def on_delay(mach: R9Machine, count: int) -> None:
            budget["sample_pool"](mach, count)
            if count == 1:
                _press(mach, *launch_xy)
            if not mach.read_u32(mach.syms["fsx"] + 0x124):
                return
            active_ticks["n"] += 1
            if active_ticks["n"] == ticks:
                _press(mach, *back_xy)
                mach.write_u32(mach.syms["fsx_back_pending"], 1)

        machine.on_delay_cb = on_delay
        machine.run_from_root_hook(max_ticks=ticks + 24)
        self.assertFalse(machine.read_u32(machine.syms["fsx"] + 0x124),
                         f"{name} failed to return to desktop")
        self.assertTrue(budget["per_frame"], f"{name} produced no framebuffer presents")
        self.assertLessEqual(max(budget["per_frame"]), int(1.1 * FB_BYTES),
                             f"{name} per-frame framebuffer writes: {budget['per_frame']}")
        self.assertLessEqual(budget["pool_peak"], MAX_V3_POOL_USE,
                             f"{name} exceeded the v3 pool budget: {budget['pool_peak']} B")
        print(f"{name}_FB_BUDGET | samples={len(budget['per_frame'])} max={max(budget['per_frame'])} B/frame; pool_peak={budget['pool_peak']} B")

    def test_05_demo3_presents_within_one_framebuffer(self) -> None:
        self._assert_app_presents_within_one_framebuffer(
            "DEMO3", "DEMO3.FXA", (250, 148), (60, 400), 10,
        )

    def test_05_probe_presents_within_one_framebuffer(self) -> None:
        self._assert_app_presents_within_one_framebuffer(
            "PROBE", "PROBE.FXA", (250, 148), (60, 24), 4,
        )



if __name__ == "__main__":
    unittest.main(verbosity=2)

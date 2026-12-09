from __future__ import annotations

import os
import struct
import subprocess
import sys
import unittest
from pathlib import Path

from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0
from test_fsx_r9 import (FB_BYTES, OUT, PNG_DIR, R9Machine, UC_HOOK_CODE, WORK,
                         save_rgb565_png)
from elf32 import Elf32
from v3_test_support import install_norti_stubs
from test_tier import test_repeat_count
sys.path.insert(0, str(WORK / "apps"))
import fsx_v3_pack


class ProbeOfflineTests(unittest.TestCase):
    def _build_probe(self) -> None:
        env = os.environ.copy()
        env["TMPDIR"] = str(WORK / "tmp")
        result = subprocess.run(
            [sys.executable, str(WORK / "apps" / "build_probe.py")],
            cwd=WORK,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=180,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_01_fat_limits_and_safe_all_log_flow(self) -> None:
        self._build_probe()
        env = os.environ.copy()
        env["TMPDIR"] = str(WORK / "tmp")
        result = subprocess.run(
            [sys.executable, str(WORK / "apps" / "test_probe_unicorn.py")],
            cwd=WORK,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=180,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("FAT_LOG | actual safe-all flow:", result.stdout)
        self.assertIn("Q15_FFT | n=1024", result.stdout)
        self.assertIn("PMCCNTR_CAL | RTC pass/fail honesty", result.stdout)
        self.assertIn("all offline Unicorn checks passed", result.stdout)

    def test_02_probe_is_trusted_v3_with_b0_headroom(self) -> None:
        self._build_probe()
        probe_path = OUT / "probe" / "PROBE.ftx1app"
        self.assertTrue(probe_path.is_file(), f"missing built probe package: {probe_path}")
        package = probe_path.read_bytes()
        meta = fsx_v3_pack.inspect_app(probe_path)
        magic, _format, _header, _abi, flags = struct.unpack_from("<4sHHII", package, 0)
        self.assertEqual(magic, b"FXV3")
        self.assertTrue(flags & 4)
        load_addr = meta["load_addr"]
        entry_off = meta["entry_offset"]
        code_size = meta["code_size"]
        bss_size = meta["bss_size"]
        elf_path = WORK / "tmp" / "probe-build" / "PROBE.elf"
        symbols = Elf32(elf_path).symbols()
        self.assertEqual(code_size, symbols["__v3_bss_start"] - load_addr)
        self.assertEqual(bss_size, symbols["__v3_bss_end"] - symbols["__v3_bss_start"])
        footprint = code_size + bss_size
        b0_end = 0x608A8B40
        self.assertLessEqual(footprint, 0xC0000, "PROBE exceeds the 768 KiB v3 B0 load window")
        self.assertLessEqual(load_addr + footprint, b0_end, "PROBE code+BSS escapes B0")
        self.assertGreaterEqual(b0_end - (load_addr + footprint), 32 * 1024,
                                "PROBE must leave at least 32 KiB free in B0")
        plugin_range = (load_addr, load_addr + footprint)
        protected_ranges = {
            "FB0-FB4 framebuffer": (0x60000000, 0x603A9800),
            "B1 plugin staging": (0x608F278C, 0x60904780),
            "B1 v3 module": (0x60904780, 0x6091C780),
        }
        for label, (start, end) in protected_ranges.items():
            self.assertFalse(plugin_range[0] < end and start < plugin_range[1],
                             f"PROBE code+BSS overlaps {label}: {plugin_range}")
        self.assertLess(entry_off, code_size)
        # Exercise the actual desktop loader and stop at the first application
        # instruction. The v3 loader must zero the complete BSS before entry.
        alias = WORK / "out" / "test-fixtures" / "APP" / "PROBE.FXA"
        self.assertTrue(alias.is_file(), "PROBE v3 desktop alias is missing")
        machine = R9Machine(skip_splash=True)
        machine.vfs["PROBE.FXA"] = alias.read_bytes()
        machine.touch_queue.clear()
        entry = (load_addr + entry_off) & ~1
        entered = {"value": False}
        def stop_at_entry(uc, _addr, _size, _ud):
            entered["value"] = True
            uc.emu_stop()
        machine.mu.hook_add(UC_HOOK_CODE, stop_at_entry, begin=entry, end=entry)
        def launch(m, tick):
            if tick == 2:
                m.touch_queue.extend([(0, 0, 0), (2, 240, 150),
                                      (1, 0, 0), (0, 0, 0)])
        machine.on_delay_cb = launch
        machine.run_from_root_hook(max_ticks=80)
        self.assertTrue(entered["value"], "PROBE did not reach its FXV3 entry via desktop")
        self.assertFalse(any(machine.mu.mem_read(load_addr + code_size, bss_size)),
                         "FXV3 loader must zero every byte of PROBE BSS")
        print(f"PROBE_FOOTPRINT | trusted=true code={code_size} B BSS={bss_size} B total={footprint} B; B0 free={b0_end - (load_addr + footprint)} B; no FB/B1/module overlap")

    def _probe_package_bytes(self) -> bytes:
        sd_pkg = OUT / "SD" / "FTX-1" / "APP" / "PROBE.ftx1app"
        probe_pkg = sd_pkg if sd_pkg.is_file() else (OUT / "probe" / "PROBE.ftx1app")
        if not probe_pkg.is_file():
            self._build_probe()
            probe_pkg = OUT / "probe" / "PROBE.ftx1app"
        data = probe_pkg.read_bytes()
        self.assertEqual(data[:4], b"FXV3")
        return data

    def _run_probe_e2e(
        self,
        *,
        tap_safe_all: bool,
        preseed: dict[str, bytes] | None = None,
        fail_bridge_readdir: bool = False,
        idle_ticks: int = 8,
    ) -> tuple[R9Machine, list[bytes], dict[str, object]]:
        pkg = self._probe_package_bytes()
        elf_path = WORK / "tmp" / "probe-build" / "PROBE.elf"
        self.assertTrue(elf_path.is_file(), f"missing PROBE.elf: {elf_path}")
        syms = Elf32(elf_path).symbols()

        machine = R9Machine(skip_splash=True)
        install_norti_stubs(machine)
        machine.enable_pmccntr_io_model()
        # Stock NORTi malloc (0x60476F24) invokes svc #0 at 0x60478A1C inside
        # Unicorn without a full NORTi kernel; stub app_pool_ready (0x6047703C,
        # from apps/probe_rom_audit.py) to 0 so run_safe_all runs its offline-safe
        # probes cleanly while logging app_pool=skip.
        def skip_norti_heap_probe(uc, _addr, _size, _ud) -> None:
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        machine.mu.hook_add(UC_HOOK_CODE, skip_norti_heap_probe,
                            begin=0x6047703C, end=0x6047703C)
        machine.vfs["PROBE.FXA"] = pkg
        if preseed:
            machine.vfs.update(preseed)
        machine.touch_queue.clear()

        readdir_faults = {"count": 0}
        if fail_bridge_readdir:
            bridge_readdir_addr = syms["bridge_sd_readdir"] & ~1
            def fault_readdir(uc, _addr, _size, _ud) -> None:
                readdir_faults["count"] += 1
                uc.reg_write(UC_ARM_REG_R0, 0xFFFFFFFF)
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
            machine.mu.hook_add(UC_HOOK_CODE, fault_readdir,
                                begin=bridge_readdir_addr, end=bridge_readdir_addr)

        frames: list[bytes] = []
        state: dict[str, object] = {
            "active_ticks": 0,
            "launched": False,
            "phase": "idle",
            "save_ok": None,
            "summary": "",
            "save_error": "",
        }

        def read_cstr(addr: int, max_len: int = 128) -> str:
            raw = bytes(machine.mu.mem_read(addr, max_len))
            return raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace")

        def on_flip(mach: R9Machine, _n: int, ptr: int) -> None:
            if mach.read_u32(mach.syms["fsx"] + 0x124):
                frames.append(bytes(mach.mu.mem_read(ptr, FB_BYTES)))

        def finish_and_back(mach: R9Machine) -> None:
            state["save_ok"] = mach.read_u32(syms["g_save_ok"])
            state["summary"] = read_cstr(syms["g_summary"], 128)
            state["save_error"] = read_cstr(syms["g_save_error"], 96)
            state["phase"] = "backing"
            mach.touch_queue.extend([(2, 60, 24), (1, 0, 0), (0, 0, 0)])
            mach.write_u32(mach.syms["fsx_back_pending"], 1)

        def on_delay(mach: R9Machine, count: int) -> None:
            if count == 2:
                mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
            if not mach.read_u32(mach.syms["fsx"] + 0x124):
                return
            state["launched"] = True
            state["active_ticks"] = int(state["active_ticks"]) + 1
            at = int(state["active_ticks"])
            if not tap_safe_all:
                if at >= idle_ticks and state["phase"] != "backing":
                    finish_and_back(mach)
                return
            if at == 2 and state["phase"] == "idle":
                state["phase"] = "running"
                mach.touch_queue.extend([(2, 200, 98), (1, 0, 0), (0, 0, 0)])
            elif state["phase"] == "running":
                mach.pmccntr_virtual_cycles += 1175822
                expected_flips = 3 if fail_bridge_readdir else 8
                if len(frames) >= expected_flips:
                    finish_and_back(mach)

        machine.on_flip_cb = on_flip
        machine.on_delay_cb = on_delay
        # SAFE_ALL includes six 10-second sentinel observation windows. Model
        # the full app run so the existing save and BACK assertions observe a
        # completed diagnostic instead of truncating it at 25 seconds.
        machine.run_from_root_hook(max_ticks=7000 if tap_safe_all else 80)
        self.assertTrue(state["launched"], "PROBE failed to launch from desktop")
        self.assertFalse(machine.read_u32(machine.syms["fsx"] + 0x124),
                         "PROBE failed to return to desktop on BACK")
        self.assertEqual(machine.nor_erase_write_calls, [])
        self.assertEqual(machine.open_files_without_system_font(), {})
        state["readdir_faults"] = readdir_faults["count"]
        return machine, frames, state

    def test_03_probe_desktop_menu_option_boxes_and_screenshot(self) -> None:
        _m, frames, _state = self._run_probe_e2e(tap_safe_all=False, idle_ticks=8)
        self.assertEqual(len(frames), 1,
                         f"Static PROBE menu must render once during idle wait, got {len(frames)} flips")
        frame = frames[0]
        save_rgb565_png(frame, PNG_DIR / "probe_menu.png")

        def px(x: int, y: int) -> int:
            return struct.unpack_from("<H", frame, (y * 800 + x) * 2)[0]

        # Selected row 0: gold border, left accent bar, highlighted fill
        self.assertEqual(px(18, 100), 0xFFE0, "row 0 left border must be gold highlight")
        self.assertEqual(px(400, 84), 0xFFE0, "row 0 top border must be gold highlight")
        self.assertEqual(px(400, 116), 0xFFE0, "row 0 bottom border must be gold highlight")
        self.assertEqual(px(781, 100), 0xFFE0, "row 0 right border must be gold highlight")
        self.assertEqual(px(21, 100), 0xFFE0, "row 0 must show 5px highlight accent bar")
        self.assertEqual(px(28, 88), 0x1A8B, "row 0 interior must use active highlight fill")
        self.assertEqual(px(8, 100), 0x0C84, "outer gutter must keep dark background")

        # Unselected rows 1..8: framed slate border + card fill distinct from gutter
        for idx in range(1, 9):
            box_y = 82 + idx * 37 + 2
            self.assertEqual(px(18, box_y + 15), 0x4B30, f"row {idx} left box border missing")
            self.assertEqual(px(400, box_y), 0x4B30, f"row {idx} top box border missing")
            self.assertEqual(px(400, box_y + 32), 0x4B30, f"row {idx} bottom box border missing")
            self.assertEqual(px(781, box_y + 15), 0x4B30, f"row {idx} right box border missing")
            self.assertEqual(px(28, box_y + 4), 0x1106, f"row {idx} card interior missing")

        # Bottom status bar box
        self.assertEqual(px(400, 420), 0x3A69)
        self.assertEqual(px(400, 455), 0x3A69)
        self.assertEqual(px(25, 424), 0x0A24)

    def test_04_probe_desktop_safe_all_writes_verified_sd_logs(self) -> None:
        m1, frames1, st1 = self._run_probe_e2e(tap_safe_all=True)
        self.assertEqual(st1["save_ok"], 1, f"PROBE save failed: {st1}")
        self.assertGreater(m1.opendir_calls, 0, "v3 PROBE must enumerate I:\\FTX-1\\APP\\PROBE via v3 opendir")
        self.assertFalse(any("P9999" in p.upper() for p, _ in m1.open_modes),
                         "PROBE must not brute-force P9999..P0001 with sd_fopen")
        self.assertIn("PROBE/P0001.CSV", m1.vfs)
        self.assertIn("PROBE/P0001.TXT", m1.vfs)
        csv_text = m1.vfs["PROBE/P0001.CSV"].decode("utf-8")
        txt_text = m1.vfs["PROBE/P0001.TXT"].decode("utf-8")
        self.assertTrue(csv_text.startswith("uptime_ticks,event,stage,region,address,size_bytes,flags,cycles,value,detail\r\n"))
        for marker in ("cache_map", "bandwidth", "sentinel_summary", "viterbi_proxy",
                       "pmccntr_rate_rtc,fallback,RTC", "pmccntr_rate,fallback_const,PMCCNTR",
                       "audio_capture", "pmccntr_rate_audio",
                       "safe_all,complete,safe_subset", "summary,complete"):
            self.assertIn(marker, csv_text)
        self.assertNotIn("Q15 comparison failed", csv_text)
        self.assertNotIn("PMCCNTR measured Hz=", txt_text)
        for marker in ("FTX-1 PROBE / capability diagnostic", "RTC 测量失败，使用常数",
                       "I:\\FTX-1\\APP\\PROBE\\P0001.CSV", "Run summary:",
                       "CSV buffer was rewritten with wb and closed.",
                       "TXT buffer was rewritten with wb and closed."):
            self.assertIn(marker, txt_text)
        self.assertIn("SD files saved", str(st1["summary"]))
        save_rgb565_png(frames1[-1], PNG_DIR / "probe_safe_all_menu.png")

    def test_04_probe_safe_all_continues_numbering_after_existing_log(self) -> None:
        # Independent second scenario split from test_04 so the two runs go in parallel.
        m2, _frames2, st2 = self._run_probe_e2e(
            tap_safe_all=True,
            preseed={"PROBE/P0042.CSV": b"older data\r\n"},
        )
        self.assertEqual(st2["save_ok"], 1, f"PROBE P0043 save failed: {st2}")
        self.assertIn("PROBE/P0043.CSV", m2.vfs)
        self.assertIn("PROBE/P0043.TXT", m2.vfs)
        self.assertEqual(m2.vfs["PROBE/P0042.CSV"], b"older data\r\n")

    def test_05_probe_dir_read_failure_mutation_and_error_prompt(self) -> None:
        m, frames, st = self._run_probe_e2e(
            tap_safe_all=True,
            preseed={"PROBE/P0042.CSV": b"older data\r\n"},
            fail_bridge_readdir=True,
        )
        self.assertGreater(int(st["readdir_faults"]), 0, "Fault must hit bridge_sd_readdir")
        self.assertEqual(st["save_ok"], 0, "PROBE must report save_ok=0 when bridge dir read fails")
        self.assertNotIn("PROBE/P0043.CSV", m.vfs)
        self.assertNotIn("PROBE/P0043.TXT", m.vfs)
        self.assertNotIn("SD files saved", str(st["summary"]))
        combined = f"{st['summary']} {st['save_error']}"
        self.assertTrue("Save failed" in combined or "保存失败" in combined,
                        f"Expected explicit error prompt on failure, got: {st}")
        save_rgb565_png(frames[-1], PNG_DIR / "probe_dir_error.png")
        with self.assertRaises(AssertionError):
            self.assertIn("PROBE/P0043.CSV", m.vfs)

    def _module_syms(self) -> dict[str, int]:
        for sub in ("build-zh", "build-en"):
            p = WORK / "tmp" / sub / "fsx_v3_module.elf"
            if p.is_file():
                return Elf32(p).symbols()
        raise FileNotFoundError("missing fsx_v3_module.elf")

    def test_06_probe_desktop_ten_relaunches_in_one_session(self) -> None:
        pkg = self._probe_package_bytes()
        probe_elf = WORK / "tmp" / "probe-build" / "PROBE.elf"
        probe_syms = Elf32(probe_elf).symbols()
        mod_syms = self._module_syms()

        machine = R9Machine(skip_splash=True)
        install_norti_stubs(machine)
        machine.enable_pmccntr_io_model()
        def skip_norti_heap_probe(uc, _addr, _size, _ud) -> None:
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        machine.mu.hook_add(UC_HOOK_CODE, skip_norti_heap_probe,
                            begin=0x6047703C, end=0x6047703C)
        machine.vfs["PROBE.FXA"] = pkg
        machine.touch_queue.clear()

        # Verify B1 pool segment 0 used bytes == 0 on exit (avoids calling api_pool_avail inside hook).
        pool_segs_addr = machine.syms["pool_segs"]
        # Exercises 10 consecutive PROBE launches in a single FSX desktop session:
        # launch 0 runs ITEM_DSP; 1 and 9 run ITEM_AUDIO; 2..8 verify full menu+exit cycles.
        all_modes = ("dsp", "audio", "exit", "exit", "exit", "exit", "exit", "exit", "exit", "audio")
        modes = all_modes[:test_repeat_count(len(all_modes), 5)]
        state: dict[str, object] = {
            "cycle": 0,
            "in_app": False,
            "desktop_idle": 0,
            "app_ticks": 0,
            "item_tapped": False,
            "back_sent": False,
            "completed": 0,
            "pending_launch": False,
        }

        def read_cstr(addr: int, max_len: int = 128) -> str:
            return bytes(machine.mu.mem_read(addr, max_len)).split(b"\x00", 1)[0].decode("utf-8", errors="replace")

        def verify_clean_exit(idx: int) -> None:
            self.assertEqual(machine.read_u32(machine.syms["fsx"] + 0x124), 0, f"cycle {idx}: still in plugin")
            self.assertEqual(machine.read_u32(machine.syms["fsx_audiocap_armed"]), 0, f"cycle {idx}: audiocap still armed")
            self.assertEqual(machine.open_files_without_system_font(), {}, f"cycle {idx}: leaked open FDs")
            self.assertEqual(machine.read_u32(machine.syms["fsx"] + 0x88), 0, f"cycle {idx}: sd_status_code indicates failure")
            for seg_i in range(5):
                seg_base = pool_segs_addr + seg_i * 16
                self.assertEqual(machine.read_u32(seg_base + 8), 0, f"cycle {idx}: pool seg {seg_i} used != 0")
            tracker = machine._norti_sem_tracker
            self.assertEqual(tracker.created_count, 1,
                             f"cycle {idx}: persistent host resource semaphore count={tracker.created_count}")
            self.assertEqual(len(tracker.sems), 1,
                             f"cycle {idx}: leaked app semaphore count={len(tracker.sems)}")
            g_tasks = mod_syms["g_tasks"]
            for s_idx in range(4):
                slot_addr = g_tasks + s_idx * 568
                self.assertEqual(machine.read_u32(slot_addr + 4), 0, f"cycle {idx}: task slot {s_idx} active")
                self.assertEqual(machine.read_u32(slot_addr + 8), 0, f"cycle {idx}: task slot {s_idx} running")
            g_sems = mod_syms["g_sems"]
            for sem_idx in range(4):
                self.assertEqual(machine.read_u32(g_sems + sem_idx * 16 + 8), 0,
                                 f"cycle {idx}: semaphore slot {sem_idx} remained owned")
                self.assertEqual(machine.read_u32(g_sems + sem_idx * 16 + 12), 0,
                                 f"cycle {idx}: semaphore slot {sem_idx} retained waiters")
            g_leases = mod_syms["g_leases"]
            for l_idx in range(16):
                self.assertEqual(machine.read_u32(g_leases + l_idx * 24 + 20), 0, f"cycle {idx}: lease {l_idx} leaked")

        def on_delay(mach: R9Machine, _count: int) -> None:
            idx = int(state["cycle"])
            if idx >= len(modes):
                mach.mu.emu_stop()
                return
            in_plugin = bool(mach.read_u32(mach.syms["fsx"] + 0x124))
            if not in_plugin:
                if state["in_app"]:
                    state["in_app"] = False
                    verify_clean_exit(idx)
                    state["completed"] = int(state["completed"]) + 1
                    state["cycle"] = idx + 1
                    state["desktop_idle"] = 0
                    state["app_ticks"] = 0
                    state["item_tapped"] = False
                    state["back_sent"] = False
                    state["pending_launch"] = False
                    if int(state["cycle"]) >= len(modes):
                        mach.mu.emu_stop()
                        return
                state["desktop_idle"] = int(state["desktop_idle"]) + 1
                if not state["pending_launch"] and int(state["desktop_idle"]) >= 2:
                    state["pending_launch"] = True
                    mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
                return

            state["in_app"] = True
            state["app_ticks"] = int(state["app_ticks"]) + 1
            at = int(state["app_ticks"])
            mode = modes[idx]
            if mode == "exit":
                if at >= 2 and not state["back_sent"]:
                    state["back_sent"] = True
                    mach.touch_queue.extend([(2, 200, 394), (1, 0, 0), (0, 0, 0)])
                return
            if at == 2 and not state["item_tapped"]:
                state["item_tapped"] = True
                target_y = 320 if mode == "dsp" else 357
                mach.touch_queue.extend([(2, 200, target_y), (1, 0, 0), (0, 0, 0)])
            elif state["item_tapped"] and not state["back_sent"]:
                mach.pmccntr_virtual_cycles += 1175822
                if mach.read_u32(probe_syms["g_save_ok"]) == 1:
                    self.assertEqual(read_cstr(probe_syms["g_save_error"], 96), "",
                                     f"cycle {idx}: unexpected PROBE save_error")
                    state["back_sent"] = True
                    mach.touch_queue.extend([(2, 200, 394), (1, 0, 0), (0, 0, 0)])

        machine.on_delay_cb = on_delay
        machine.run_from_root_hook(max_ticks=3000, max_insns=6_000_000_000)
        self.assertEqual(state["completed"], len(modes),
                         f"Expected {len(modes)} completed PROBE cycles, got {state}")
        self.assertIn("PROBE/P0003.CSV", machine.vfs)
        p3_csv = machine.vfs["PROBE/P0003.CSV"].decode("utf-8")
        self.assertIn("audio_capture", p3_csv)

    def test_07_probe_v3_rtos_benchmark_and_relaunch(self) -> None:
        pkg = self._probe_package_bytes()
        probe_elf = WORK / "tmp" / "probe-build" / "PROBE.elf"
        probe_syms = Elf32(probe_elf).symbols()
        mod_syms = self._module_syms()

        machine = R9Machine(skip_splash=True)
        install_norti_stubs(machine)
        machine.enable_pmccntr_io_model()
        def skip_norti_heap_probe(uc, _addr, _size, _ud) -> None:
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        machine.mu.hook_add(UC_HOOK_CODE, skip_norti_heap_probe,
                            begin=0x6047703C, end=0x6047703C)
        machine.vfs["PROBE.FXA"] = pkg
        machine.touch_queue.clear()

        g_tasks_addr = mod_syms["g_tasks"]
        g_workers_addr = probe_syms["g_v3_workers"]
        slot_stride = 568
        worker_stride = 28

        def step_v3_workers(uc) -> None:
            for i in range(4):
                s_addr = g_tasks_addr + i * slot_stride
                active = machine.read_u32(s_addr + 4)
                running = machine.read_u32(s_addr + 8)
                if not (active and running):
                    continue
                stop_req = machine.read_u32(s_addr + 12)
                stack_base = machine.read_u32(s_addr + 24)
                stack_size = machine.read_u32(s_addr + 28)
                w_addr = machine.read_u32(s_addr + 36)
                if g_workers_addr <= w_addr < g_workers_addr + 5 * worker_stride:
                    machine.write_u32(w_addr + 4, 1)  # ready = 1
                    if stack_base and stack_size >= 256:
                        uc.mem_write(stack_base + stack_size - 256, b"\x5a" * 256)
                    mode = machine.read_u32(w_addr + 16)
                    if mode == 2:
                        iters = machine.read_u32(w_addr + 20)
                        machine.write_u32(w_addr + 20, iters + 128)
                    w_stop = machine.read_u32(w_addr + 12)
                    if stop_req or w_stop:
                        machine.write_u32(w_addr + 8, 1)  # done = 1
                        machine.write_u32(s_addr + 8, 0)  # running = 0

        def on_dly_tsk(uc, _addr, _size, _ud) -> None:
            step_v3_workers(uc)
            machine.pmccntr_virtual_cycles += 60000

        orig_sem_handle = machine._norti_sem_tracker.handle

        def wrapped_sem_handle(uc, name: str) -> None:
            sem_id = uc.reg_read(UC_ARM_REG_R0)
            orig_sem_handle(uc, name)
            if name != "sig_sem":
                return
            start_sem = machine.read_u32(probe_syms["g_task_start_sem"])
            done_sem = machine.read_u32(probe_syms["g_task_done_sem"])
            tracker = machine._norti_sem_tracker
            if not (start_sem and done_sem and sem_id == start_sem and done_sem in tracker.sems):
                return
            w_addr = g_workers_addr
            if machine.read_u32(w_addr + 16) == 1 and machine.read_u32(w_addr + 12) == 0:
                if start_sem in tracker.sems and int(tracker.sems[start_sem]["count"]) > 0:
                    tracker.sems[start_sem]["count"] = int(tracker.sems[start_sem]["count"]) - 1
                cnt = machine.read_u32(w_addr + 24)
                machine.write_u32(w_addr + 24, (cnt * 1664525 + 1013904223) & 0xFFFFFFFF)
                cyc_cnt = machine.read_u32(probe_syms["g_task_cycle_count"])
                machine.write_u32(probe_syms["g_task_cycle_count"], cyc_cnt + 1)
                tracker.sems[done_sem]["count"] = int(tracker.sems[done_sem]["count"]) + 1

        machine._norti_sem_tracker.handle = wrapped_sem_handle
        machine.mu.hook_add(UC_HOOK_CODE, on_dly_tsk, begin=0x604797C8, end=0x604797C8)

        state: dict[str, object] = {
            "cycle": 0, "in_app": False, "desktop_idle": 0, "app_ticks": 0,
            "step": "launch", "confirm_sent": False, "completed": 0,
        }

        def on_delay(mach: R9Machine, _count: int) -> None:
            step_v3_workers(mach.mu)
            c = int(state["cycle"])
            if c >= 2:
                mach.mu.emu_stop()
                return
            in_plugin = bool(mach.read_u32(mach.syms["fsx"] + 0x124))
            if not in_plugin:
                if state["in_app"]:
                    state["in_app"] = False
                    state["completed"] = int(state["completed"]) + 1
                    state["cycle"] = c + 1
                    state["desktop_idle"] = 0
                    state["app_ticks"] = 0
                    state["step"] = "launch"
                    state["confirm_sent"] = False
                    if int(state["cycle"]) >= 2:
                        mach.mu.emu_stop()
                        return
                state["desktop_idle"] = int(state["desktop_idle"]) + 1
                if state["step"] == "launch" and int(state["desktop_idle"]) >= 2:
                    state["step"] = "launching"
                    mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
                return

            state["in_app"] = True
            state["app_ticks"] = int(state["app_ticks"]) + 1
            at = int(state["app_ticks"])
            if c == 0:
                if state["step"] == "launching" and at >= 2:
                    state["step"] = "confirm"
                    mach.touch_queue.extend([(2, 200, 283), (1, 0, 0), (0, 0, 0)])  # ITEM_RTOS
                elif state["step"] == "confirm" and not state["confirm_sent"] and at >= 4:
                    state["confirm_sent"] = True
                    state["step"] = "running"
                    mach.touch_queue.extend([(2, 650, 430), (1, 0, 0), (0, 0, 0)])  # confirm_danger lower-right
                elif state["step"] == "running" and mach.read_u32(probe_syms["g_save_ok"]) == 1:
                    state["step"] = "backing"
                    mach.touch_queue.extend([(2, 200, 394), (1, 0, 0), (0, 0, 0)])
            else:
                if at >= 2 and state["step"] != "backing":
                    state["step"] = "backing"
                    mach.touch_queue.extend([(2, 200, 394), (1, 0, 0), (0, 0, 0)])

        machine.on_delay_cb = on_delay
        machine.run_from_root_hook(max_ticks=600)
        self.assertEqual(state["completed"], 2, f"PROBE v3 RTOS + relaunch did not complete: {state}")
        self.assertIn("PROBE/P0001.CSV", machine.vfs)
        csv_text = machine.vfs["PROBE/P0001.CSV"].decode("utf-8")
        self.assertNotIn("rtos,skip,ROM_prefix", csv_text)
        for marker in (
            "v3_task_limit,observed,v3_rtos",
            "v3_task_count,observed,v3_rtos,0x00000000,0,0xFFFFFFFD,0,4,",
            "v3_task_stack,watermark,leased_stack,",
            "v3_task_exit,reclaimed,v3_rtos,0x00000000,0,0x00000000,0,4,",
            "v3_task_reclaim,complete,v3_rtos,0x00000000,0,0x00000000,0,1,",
            "semaphore_roundtrip,complete,v3-worker,0x00000000,256,0x00000000,",
            "task_switch,complete,v3-worker,0x00000000,0,0x00000000,",
            "priority,observed,v3-worker,",
        ):
            self.assertIn(marker, csv_text)
        self.assertEqual(machine._norti_sem_tracker.created_count, 4,
                         "persistent resource semaphore plus benchmark semaphores must be created")
        self.assertEqual(len(machine._norti_sem_tracker.sems), 1,
                         "only the persistent host resource semaphore must remain allocated")
        for sem_idx in range(4):
            self.assertEqual(machine.read_u32(mod_syms["g_sems"] + sem_idx * 16 + 8), 0,
                             f"worker semaphore slot {sem_idx} remained owned")
            self.assertEqual(machine.read_u32(mod_syms["g_sems"] + sem_idx * 16 + 12), 0,
                             f"worker semaphore slot {sem_idx} retained waiters")
        self.assertEqual(machine.open_files_without_system_font(), {})
        for l_idx in range(16):
            self.assertEqual(machine.read_u32(mod_syms["g_leases"] + l_idx * 24 + 20), 0)


if __name__ == "__main__":
    unittest.main()

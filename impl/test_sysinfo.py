#!/usr/bin/env python3
"""Production FXV3 package and SD policy checks for SYSINFO."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "apps"))
sys.path.insert(0, str(HERE))
import fsx_v3_pack
from audit_r9 import scan_sd_payload
from test_fsx_r9 import FB_BYTES, R9Machine
from unicorn.arm_const import UC_ARM_REG_C1_C0_2

PACKAGE = ROOT / "out" / "SD" / "FTX-1" / "APP" / "SYSINFO.ftx1app"
APP_DIR = PACKAGE.parent
NOR_FIXTURE = 0x183E0000


class SysinfoStandaloneTests(unittest.TestCase):
    def test_00_sysinfo_production_package_has_v3_metadata(self) -> None:
        meta = fsx_v3_pack.inspect_app(PACKAGE)
        self.assertEqual(meta["magic"], "FXV3")
        self.assertEqual(meta["name_en"], "SYSINFO")
        self.assertGreater(meta["code_size"], 0)
        self.assertGreaterEqual(meta["required_capabilities"], 0)


class SysinfoRealFSXTests(unittest.TestCase):
    def _run_ui(self, points: dict[int, tuple[int, int]], *, sd_fault_at: int = 0,
                vfp_off: bool = False):
        machine = R9Machine(skip_splash=True)
        machine.mu.mem_map(NOR_FIXTURE, 0x20000)
        machine.mu.mem_write(NOR_FIXTURE, b"\xff" * 0x20000)
        machine.vfs["SYSINFO.FXA"] = (ROOT / "out" / "test-fixtures" / "APP" / "SYSINFO.FXA").read_bytes()
        if vfp_off:
            machine.mu.reg_write(UC_ARM_REG_C1_C0_2, 0)
        machine.touch_queue.clear()
        frames: list[bytes] = []
        def on_flip(m, _n, ptr):
            if m.read_u32(m.syms["fsx"] + 0x124):
                frames.append(bytes(m.mu.mem_read(ptr, FB_BYTES)))
        state = {"ticks": 0}
        def on_delay(m, tick):
            if tick == 1:
                m.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
            if not m.read_u32(m.syms["fsx"] + 0x124):
                return
            state["ticks"] += 1
            t = state["ticks"]
            if sd_fault_at == t:
                m.sd_busy = True
            if t in points:
                x, y = points[t]
                m.touch_queue.extend([(2, x, y), (1, 0, 0), (0, 0, 0)])
        machine.on_flip_cb = on_flip
        machine.on_delay_cb = on_delay
        machine.run_from_root_hook(max_ticks=max(points, default=18) + 28)
        return machine, frames

    def test_07_real_desktop_runs_all_pages_benchmark_and_returns(self) -> None:
        result = scan_sd_payload(PACKAGE)
        self.assertTrue(result["ok"], f"SYSINFO FXV3 package audit failed: {result}")
        machine = R9Machine(skip_splash=True)
        machine.mu.mem_map(NOR_FIXTURE, 0x20000)
        machine.mu.mem_write(NOR_FIXTURE, b"\xff" * 0x20000)
        machine.vfs["SYSINFO.FXA"] = PACKAGE.read_bytes()
        machine.touch_queue.clear()
        frames: list[bytes] = []
        def on_flip(m, _n, ptr):
            if m.read_u32(m.syms["fsx"] + 0x124):
                frames.append(bytes(m.mu.mem_read(ptr, FB_BYTES)))
        state = {"ticks": 0, "launched": False, "pages": set()}
        def on_delay(m, n):
            if n == 1:
                m.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
            if not m.read_u32(m.syms["fsx"] + 0x124):
                return
            state["launched"] = True
            state["ticks"] += 1
            t = state["ticks"]
            # Visit the seven tabs, invoke the SD benchmark, then use the
            # app's visible Back control. Every action traverses v3 input.
            points = {3: (66, 60), 6: (177, 60), 9: (288, 60),
                      12: (399, 60), 15: (510, 60), 18: (621, 60),
                      21: (732, 60), 24: (660, 160), 36: (610, 24)}
            if t in points:
                x, y = points[t]
                m.touch_queue.extend([(2, x, y), (1, 0, 0), (0, 0, 0)])
                if t <= 21:
                    state["pages"].add((t - 3) // 3)
        machine.on_flip_cb = on_flip
        machine.on_delay_cb = on_delay
        machine.run_from_root_hook(max_ticks=75)
        self.assertTrue(state["launched"], "SYSINFO did not launch from the desktop")
        self.assertEqual(len(state["pages"]), 7, "all seven SYSINFO tabs must be visited")
        self.assertGreaterEqual(len({hash(frame) for frame in frames}), 6,
                                "tab changes must produce distinct visible frames")
        self.assertFalse(machine.read_u32(machine.syms["fsx"] + 0x124),
                         "SYSINFO Back must return to the desktop")
        self.assertTrue(any("SDBENCH.LOG" in path.upper() for path in machine.vfs),
                        "the SD benchmark must leave its result log")
        self.assertTrue(all(any(frame) for frame in frames), "SYSINFO pages must not render all-black frames")

    def test_01_desktop_pages_render_visible_nonblack_frames(self) -> None:
        m, frames = self._run_ui({3: (66, 60), 6: (177, 60), 9: (288, 60),
                                  12: (399, 60), 15: (510, 60), 18: (621, 60),
                                  21: (732, 60), 27: (610, 24)})
        self.assertGreaterEqual(len({hash(frame) for frame in frames}), 6)
        self.assertTrue(all(any(frame) for frame in frames))
        self.assertEqual(m.open_files_without_system_font(), {})

    def test_02_input_page_clear_button_and_encoder_api_stay_live(self) -> None:
        m, frames = self._run_ui({3: (621, 60), 7: (700, 414), 12: (610, 24)})
        self.assertGreater(len({hash(frame) for frame in frames}), 1)
        self.assertEqual(m.read_u32(m.syms["fsx_enc_claim_mask"]), 0,
                         "SYSINFO must release the encoder claim when it returns")

    def test_04_sd_unmounted_and_open_failure_are_graceful(self) -> None:
        m, frames = self._run_ui({4: (732, 60), 8: (660, 160), 16: (610, 24)}, sd_fault_at=3)
        self.assertTrue(frames)
        self.assertEqual(m.open_files_without_system_font(), {})
        self.assertTrue(m.sd_busy)

    def test_05_vfp_disabled_uses_safe_desktop_renderer(self) -> None:
        m, frames = self._run_ui({4: (66, 60), 10: (610, 24)}, vfp_off=True)
        self.assertTrue(frames)
        self.assertEqual(m.open_files_without_system_font(), {})

    def test_06_reboot_button_routes_through_platform_shutdown(self) -> None:
        m, _frames = self._run_ui({5: (720, 24)})
        self.assertTrue(m.shutdown_called, "SYSINFO reboot button must call exit_reboot")

    def test_08_signature_policy_scan_keeps_sysinfo_package_clean(self) -> None:
        self.assertEqual(PACKAGE.read_bytes()[:4], b"FXV3")
        result = scan_sd_payload(PACKAGE)
        self.assertTrue(result["ok"], f"SYSINFO package audit failed: {result}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

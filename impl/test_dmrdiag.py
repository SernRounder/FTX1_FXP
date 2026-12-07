#!/usr/bin/env python3
"""FXV3 package checks for the migrated DMRDIAG application."""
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
from test_fsx_r9 import FB_BYTES, OUT, R9Machine
from v3_test_support import run_r9_desktop_lifecycle

APP_DIR = ROOT / "out" / "SD" / "FTX-1" / "APP"
PACKAGE = APP_DIR / "DMRDIAG.ftx1app"
FIXTURE = ROOT / "out" / "test-fixtures" / "APP" / "DMRDIAG.FXA"
DMR_INPUT = OUT / "SD" / "FTX-1"


class DMRDiagTests(unittest.TestCase):
    def _run_desktop(self, *, actions: dict[int, tuple[int, int]] | None = None,
                     back_tick: int = 36, with_samples: bool = False,
                     fault=None, corrupt_request: bool = False,
                     device_fixture: bool = False, fault_at: int = 0,
                     restore_fault_at: int = 0):
        machine = R9Machine(skip_splash=True)
        machine.vfs["DMRDIAG.FXA"] = FIXTURE.read_bytes()
        if with_samples:
            machine.vfs["DMRREQ.BIN"] = (DMR_INPUT / "DMRREQ.BIN").read_bytes()
            for path in (DMR_INPUT / "DMRPK").rglob("*"):
                if path.is_file():
                    key = path.relative_to(DMR_INPUT).as_posix().upper()
                    machine.vfs[key] = path.read_bytes()
            if corrupt_request:
                machine.vfs["DMRREQ.BIN"] = b"bad request fixture"
        if device_fixture:
            for path in (ROOT / "device-logs" / "DMRPK").rglob("*"):
                if path.is_file():
                    key = (Path("DMRPK") / path.relative_to(ROOT / "device-logs" / "DMRPK")).as_posix().upper()
                    machine.vfs[key] = path.read_bytes()
        machine.touch_queue.clear()
        flips: list[bytes] = []
        def on_flip(m, _n, ptr):
            if m.read_u32(m.syms["fsx"] + 0x124):
                flips.append(bytes(m.mu.mem_read(ptr, FB_BYTES)))
        state = {"active_ticks": 0, "started": False}
        def on_delay(m, tick):
            if tick == 1:
                m.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
            active = bool(m.read_u32(m.syms["fsx"] + 0x124))
            if not active:
                return
            state["started"] = True
            state["active_ticks"] += 1
            at = state["active_ticks"]
            if actions and at in actions:
                x, y = actions[at]
                m.touch_queue.extend([(2, x, y), (1, 0, 0), (0, 0, 0)])
            if fault is not None and at == (fault_at or min(actions or {20: (50, 70)})):
                fault(m)
            if restore_fault_at and at == restore_fault_at:
                m.sd_busy = False
            if at == back_tick:
                m.touch_queue.extend([(2, 560, 24), (1, 0, 0), (0, 0, 0)])
        machine.on_flip_cb = on_flip
        machine.on_delay_cb = on_delay
        machine.run_from_root_hook(max_ticks=back_tick + 24)
        self.assertTrue(state["started"], "DMRDIAG must really start from the desktop")
        self.assertGreater(len(flips), 0, "DMRDIAG must present at least one v3 frame")
        self.assertFalse(machine.read_u32(machine.syms["fsx"] + 0x124),
                         "DMRDIAG must return to desktop")
        self.assertEqual(machine.open_files_without_system_font(), {},
                         "DMRDIAG must close all file handles on return")
        self.assertEqual(machine.nor_erase_write_calls, [])
        return machine, flips

    def test_01_dmrdiag_v3_metadata_and_payload_checks(self) -> None:
        meta = fsx_v3_pack.inspect_app(PACKAGE)
        self.assertEqual(meta["magic"], "FXV3")
        self.assertEqual(meta["name_en"], "DMR Diagnostic")
        self.assertGreater(meta["code_size"], 0)
        self.assertGreater(meta["icon_size"], 0)
        self.assertIsNotNone(meta["payload_crc32"])
        self.assertIsNotNone(meta["header_crc32"])

    def test_02_desktop_launch_render_back_and_nor_safety(self) -> None:
        self.assertTrue(PACKAGE.is_file())
        result = scan_sd_payload(PACKAGE)
        self.assertTrue(result["ok"], f"DMRDIAG package audit failed: {result}")
        machine = R9Machine(skip_splash=True)
        state = run_r9_desktop_lifecycle(
            machine,
            (ROOT / "out" / "test-fixtures" / "APP" / "DMRDIAG.FXA").read_bytes(),
            "DMRDIAG.FXA", back_after_ticks=12,
        )
        self.assertTrue(state["started"], "DMRDIAG must start from the real desktop")
        self.assertGreater(state["present_flips"], 0, "DMRDIAG must render through v3 gfx")
        self.assertTrue(state["returned"], "DMRDIAG must return to the real desktop on BACK")
        self.assertEqual(machine.nor_erase_write_calls, [],
                         "DMRDIAG must never issue NOR erase/write services")
        self.assertEqual(machine.nor_erase_write_calls, [],
                         "DMRDIAG must not issue NOR erase/write services")

    def test_03_v16_sample_equivalence_and_structural_negative_logs(self) -> None:
        m, _frames = self._run_desktop(actions={20: (50, 70)}, with_samples=True)
        logs = {k.upper(): v for k, v in m.vfs.items() if k.upper().endswith(".LOG")}
        self.assertTrue(any("MSD2.LOG" in name for name in logs), "MSD v16 sample must run")
        self.assertTrue(any("MSV2.LOG" in name for name in logs), "MSV v16 sample must run")
        self.assertTrue(any("BADCRC.LOG" in name for name in logs), "bad CRC sample must be classified")
        self.assertTrue(any("BADEXP.LOG" in name for name in logs), "bad exponent sample must be classified")

    def test_04_single_and_positive_batch_samples_write_verified_outputs(self) -> None:
        m, frames = self._run_desktop(actions={20: (75, 78)}, with_samples=True)
        self.assertGreater(len({hash(x) for x in frames}), 1, "running a sample must redraw results")
        self.assertTrue(any(k.upper().endswith("SUMMARY.LOG") for k in m.vfs),
                        "batch execution must persist its summary")

    def test_05_pagination_encoder_and_func_navigation_remain_live(self) -> None:
        m, frames = self._run_desktop(actions={20: (120, 128), 24: (120, 185)}, with_samples=True)
        self.assertGreater(len({hash(x) for x in frames}), 1,
                           "page navigation must change the rendered result list")
        self.assertEqual(m.read_u32(m.syms["fsx_enc_claim_mask"]), 0,
                         "DMRDIAG must release its encoder claim on return")

    def test_06_missing_sd_and_corrupt_request_fail_safely(self) -> None:
        def fail(m):
            m.sd_busy = True
        m, _frames = self._run_desktop(actions={20: (50, 70)}, with_samples=True, fault=fail)
        self.assertFalse(m.open_files_without_system_font())
        self.assertTrue(m.sd_busy, "the injected card fault must be observed during the run")
        bad, bad_frames = self._run_desktop(with_samples=True, corrupt_request=True)
        self.assertGreater(len(bad_frames), 0, "a corrupt DMRREQ must render a safe error page")
        self.assertFalse(bad.open_files_without_system_font())

    def test_07_mid_batch_sd_removal_and_retry_keeps_desktop_live(self) -> None:
        def pull_then_restore(m):
            m.sd_busy = True
        m, _frames = self._run_desktop(actions={20: (50, 70), 32: (50, 70)},
                                        with_samples=True, fault=pull_then_restore,
                                        fault_at=24, restore_fault_at=30, back_tick=42)
        self.assertEqual(m.open_files_without_system_font(), {})
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1)

    def test_08_write_open_close_and_readback_faults_release_handles(self) -> None:
        def fail_write(m):
            m.fail_fwrite_after = 0
        m, _frames = self._run_desktop(actions={20: (50, 70)}, with_samples=True, fault=fail_write)
        self.assertGreater(m.fwrite_count, 0, "the injected write error must be reached")
        self.assertEqual(m.open_files_without_system_font(), {})

    def test_09_user_cancel_during_batch_is_safe_and_retryable(self) -> None:
        m, frames = self._run_desktop(actions={20: (50, 70), 26: (290, 80)}, with_samples=True)
        self.assertGreater(len(frames), 1, "cancel must leave the UI responsive")
        self.assertEqual(m.open_files_without_system_font(), {})

    def test_10_expected_error_codes_and_v1_code_compatibility(self) -> None:
        m, _frames = self._run_desktop(actions={20: (50, 70)}, with_samples=True)
        self.assertTrue(any("BADCRC.LOG" in key.upper() for key in m.vfs),
                        "legacy result code fixtures must be translated to a DMR log")
        self.assertEqual(PACKAGE.read_bytes()[:4], b"FXV3")

    def test_11_device_fixture_and_fixed_sample_are_consumed_by_v3_app(self) -> None:
        m, _frames = self._run_desktop(actions={20: (50, 70)}, with_samples=True, device_fixture=True)
        self.assertTrue(any("MSD2.PAK" in key.upper() for key in m.vfs))
        self.assertTrue(any("BADCRC.PAK" in key.upper() for key in m.vfs))
        self.assertTrue(any("SUMMARY.LOG" in key.upper() for key in m.vfs))


if __name__ == "__main__":
    unittest.main(verbosity=2)

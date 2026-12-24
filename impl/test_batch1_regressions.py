"""Formal platform-layer unittest wrappers for Batch 1 and Batch 1.5 checks."""
from __future__ import annotations

import runpy
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERIFY = ROOT / "impl" / "contract_checks"
VERIFY_B15 = VERIFY / "b15"


class Batch1RegressionTests(unittest.TestCase):
    def _run(self, script: str) -> None:
        """Run the migrated check in-process so assertions remain unittest failures."""
        runpy.run_path(str(VERIFY / script), run_name="__main__")

    def test_contract_M7_restore_stack_guard_zone(self) -> None:
        """contract_M7: ensure EXIT LZ4 decode stays inside the protected restore stack."""
        self._run("verify_01_restore_stack.py")

    def test_contract_M5_fb2_excludes_audio_dma_region(self) -> None:
        """contract_M5: ensure FB2 allocations stop before the reserved DMA range."""
        self._run("verify_02_fb2_bounds.py")

    def test_contract_T3_back_grace_and_hard_hang_paths(self) -> None:
        """contract_T3: check BACK grace behavior and forced return on a frozen app."""
        self._run("verify_03_back_hang_3s.py")

    def test_contract_V5_fsx_log_format_path_and_rotation(self) -> None:
        """contract_V5: check unified log path, record format, and size rotation."""
        self._run("verify_04_fsx_log_unified.py")

    def test_contract_V5_reproducible_build_identity(self) -> None:
        """contract_V5: require identical SFL hashes from identical build inputs."""
        self._run("verify_05_reproducible_build.py")

    def test_contract_V1_platform_version_is_v316(self) -> None:
        """contract_V1: require v3.1.6l and gate-aware SCI1 E9 RX in release metadata."""
        self._run("verify_06_version_v20.py")
        self._run("verify_07_main_sci1_e9_rx.py")

    def _run_b15(self, script: str) -> None:
        runpy.run_path(str(VERIFY_B15 / script), run_name="__main__")

    def test_contract_A2_path_normalization_and_ui_write(self) -> None:
        """contract_A2: allow UI writes while retaining normalized path length checks."""
        self._run_b15("verify_a2_path_normalization.py")

    def test_contract_A8_audio_null_and_overflow_are_rejected(self) -> None:
        """contract_A8: reject NULL capture buffers and sample-size overflow."""
        self._run_b15("verify_a8_audio_arm_null_overflow.py")

    def test_contract_F5_sd_pull_io_errors(self) -> None:
        """contract_F5: report I/O errors after SD removal."""
        self._run_b15("verify_f5_sd_pull_io.py")

    def test_contract_P1_launch_magic_rejection_is_logged(self) -> None:
        """contract_P1: log launch-time bad and obsolete app magic."""
        self._run_b15("verify_p1_launch_magic_log.py")

    def test_contract_T3_back_hard_hang_reboots(self) -> None:
        """contract_T3: require the long BACK gesture to recover a hard-hung app."""
        self._run("verify_07_back_hard_hang.py")


if __name__ == "__main__":
    unittest.main(verbosity=2)

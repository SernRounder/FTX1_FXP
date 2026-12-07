"""Platform gate for the bilingual controlled-transmit test app (X1)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "apps" / "txtest"
TMP = ROOT / "tmp" / "txtest-simulation"
OUT = ROOT / "out" / "test-apps" / "TXTEST.ftx1app"  # 测试应用不进入正式 SD 包
sys.path.insert(0, str(ROOT / "apps"))
import fsx_v3_pack  # noqa: E402


def compile_sim(source: Path, output: Path) -> None:
    compiler = shutil.which("cc") or shutil.which("clang")
    if compiler is None:
        raise AssertionError("a host C compiler is required for TXTEST simulation")
    subprocess.run([
        compiler, "-std=c11", "-Wall", "-Wextra", "-Werror",
        "-DTXTEST_HOST_SIM=1", "-I", str(APP / "tests"),
        str(APP / "tests" / "txtest_sim.c"), str(source), "-o", str(output),
    ], check=True, env={**os.environ, "TMPDIR": str(ROOT / "tmp")})


class TXTestTests(unittest.TestCase):
    def test_txtest_bilingual_package_two_step_lease_and_stop_mutations(self) -> None:
        TMP.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "TMPDIR": str(ROOT / "tmp")}
        subprocess.run([sys.executable, str(APP / "build_txtest.py")], check=True, env=env)
        self.assertTrue(OUT.is_file())
        metadata = fsx_v3_pack.inspect_app(OUT)
        self.assertEqual(metadata["name_en"], "TXTEST")
        self.assertEqual(metadata["name_zh"], "受控发射测试")
        self.assertEqual(metadata["required_capabilities"],
                         fsx_v3_pack.CAP_RADIO_CONTROL | fsx_v3_pack.CAP_TX |
                         fsx_v3_pack.CAP_AUDIO_RING)

        source = APP / "txtest.c"
        clean_exe = TMP / "txtest-clean"
        compile_sim(source, clean_exe)
        for language in ("zh", "en", "stop"):
            subprocess.run([str(clean_exe), language], check=True,
                           env={**os.environ, "TMPDIR": str(ROOT / "tmp")})

        original = source.read_text(encoding="utf-8")
        power_call = "int32_t power_rc = k->radio.set_tx_power_dw(TXTEST_MIN_POWER_DW);"
        self.assertEqual(original.count(power_call), 1)
        no_power = TMP / "txtest-no-power.c"
        no_power.write_text(original.replace(power_call,
            "int32_t power_rc = FSX_V3_OK; /* mutation: omit the power command */"),
            encoding="utf-8")
        no_power_exe = TMP / "txtest-no-power"
        compile_sim(no_power, no_power_exe)
        result = subprocess.run([str(no_power_exe), "en"], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertNotEqual(result.returncode, 0,
                            "removing minimum-power setup must fail the simulation")

        confirm_guard = "if (s->armed == 0u || expired(now_ms, s->arm_deadline_ms)) {"
        self.assertEqual(original.count(confirm_guard), 1)
        no_confirm = TMP / "txtest-no-confirm.c"
        no_confirm.write_text(original.replace(confirm_guard,
            "if (0) { /* mutation: bypass the ARM confirmation */"), encoding="utf-8")
        no_confirm_exe = TMP / "txtest-no-confirm"
        compile_sim(no_confirm, no_confirm_exe)
        result = subprocess.run([str(no_confirm_exe), "en"], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertNotEqual(result.returncode, 0,
                            "removing ARM confirmation must fail the simulation")

    def test_txtest_tx_start_lease_is_capped_and_simulation_is_bounded(self) -> None:
        TMP.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "TMPDIR": str(ROOT / "tmp")}
        executable = TMP / "txtest-lease-bound"
        compile_sim(APP / "txtest.c", executable)
        result = subprocess.run([str(executable), "en"], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, timeout=10)
        self.assertEqual(result.returncode, 0,
                         "TXTEST lease-bound simulation failed:\n"
                         f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}")


if __name__ == "__main__":
    unittest.main()

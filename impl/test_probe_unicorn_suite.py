"""Run each apps/test_probe_unicorn.py check as its own unittest case.

The script's checks are independent; as separate cases run_tests.py can
schedule them in parallel instead of one process running them in sequence.
Each case builds a fresh ArmProbe so no case depends on another's state.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parent.parent
SCRIPT = WORK / "apps" / "test_probe_unicorn.py"


def _load():
    spec = importlib.util.spec_from_file_location("probe_unicorn_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ProbeUnicornTests(unittest.TestCase):
    mod = None

    @classmethod
    def setUpClass(cls) -> None:
        elf = WORK / "tmp" / "probe-build" / "PROBE-offline.elf"
        if not elf.is_file():
            env = os.environ.copy()
            env["TMPDIR"] = str(WORK / "tmp")
            result = subprocess.run([sys.executable, str(WORK / "apps" / "build_probe.py")],
                                    cwd=WORK, env=env, text=True, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=300, check=False)
            if result.returncode != 0:
                raise RuntimeError(result.stdout)
        cls.mod = _load()

    def _run(self, name: str) -> None:
        getattr(self.mod, name)(self.mod.ArmProbe())

    def test_menu(self) -> None:
        self._run("test_menu")

    def test_sentinel(self) -> None:
        self._run("test_sentinel")

    def test_sentinel_metadata_crc(self) -> None:
        self._run("test_sentinel_metadata_crc")

    def test_csv(self) -> None:
        self._run("test_csv")

    def test_log_session(self) -> None:
        self._run("test_log_session")

    def test_fft(self) -> None:
        self._run("test_fft")

    def test_q15_fft(self) -> None:
        self._run("test_q15_fft")

    def test_rtc_and_audio_pmccntr_calibration(self) -> None:
        self.mod.test_rtc_and_audio_pmccntr_calibration()

    def test_main_sequence_matches_case_list(self) -> None:
        # Guard: every check the script's main() runs must have a case here.
        import ast
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        called = {n.func.id for n in ast.walk(main)
                  if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                  and n.func.id.startswith("test_")}
        mine = {n[len("test_"):] for n in dir(self) if n.startswith("test_")}
        self.assertTrue(called, "no checks found in main()")
        missing = {c for c in called if c[len("test_"):] not in mine}
        self.assertFalse(missing, f"checks without a unittest case: {sorted(missing)}")


if __name__ == "__main__":
    unittest.main()

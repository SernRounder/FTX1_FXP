#!/usr/bin/env python3
"""Verify Batch 1 #5: Reproducible build (no __DATE__, identical SFL SHA-256 across builds)."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD_PY = ROOT / "impl" / "build_r9.py"
OUT1 = ROOT / "tmp" / "verify-b1" / "repro-1"
OUT2 = ROOT / "tmp" / "verify-b1" / "repro-2"
OUT3 = ROOT / "tmp" / "verify-b1" / "repro-epoch"
TASK_TMP = Path(os.environ.get("FSX_TASK_TMPDIR", ROOT.parent / "tmp")).resolve()


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run_build(out_dir: Path, epoch: str | None = None) -> dict:
    env = dict(os.environ)
    TASK_TMP.mkdir(parents=True, exist_ok=True)
    env["TMPDIR"] = str(TASK_TMP)
    env["FSX_TASK_TMPDIR"] = str(TASK_TMP)
    env["FSX_TMP_BUILD_ROOT"] = str(TASK_TMP)
    if epoch is None:
        env.pop("SOURCE_DATE_EPOCH", None)
    else:
        env["SOURCE_DATE_EPOCH"] = epoch
    subprocess.run(
        [sys.executable, str(BUILD_PY), "--lang", "zh", "--output-dir", str(out_dir)],
        env=env, check=True, stdout=subprocess.DEVNULL,
    )
    return json.loads((out_dir / "FSX-R9-manifest.json").read_text(encoding="utf-8"))


def main() -> None:
    # Check fsx.c has no __DATE__ or __TIME__
    fsx_src = (ROOT / "impl" / "fsx.c").read_text(encoding="utf-8")
    shell_src = (ROOT / "impl" / "fsx_shell.c").read_text(encoding="utf-8")
    assert "__DATE__" not in fsx_src and "__TIME__" not in fsx_src, "__DATE__/__TIME__ still in fsx.c!"
    assert "__DATE__" not in shell_src and "__TIME__" not in shell_src, "__DATE__/__TIME__ still in fsx_shell.c!"

    m1 = run_build(OUT1)
    m2 = run_build(OUT2)
    h1 = sha256(OUT1 / "FTX-1_DISPLAY_V0110.SFL")
    h2 = sha256(OUT2 / "FTX-1_DISPLAY_V0110.SFL")
    assert h1 == h2, f"Two identical builds produced different SFL hashes: {h1} vs {h2}"
    assert sha256(OUT1 / "SD/FTX-1/APP/UI/FSX.ftx1sys") == sha256(OUT2 / "SD/FTX-1/APP/UI/FSX.ftx1sys")
    assert sha256(OUT1 / "SD/FTX-1/APP/SWAP.BIN") == sha256(OUT2 / "SD/FTX-1/APP/SWAP.BIN")

    # Verify SOURCE_DATE_EPOCH overrides FSX_BUILD_DATE cleanly
    m3 = run_build(OUT3, epoch="1700000000")
    assert m3["build_date"] == "2023-11-14", f"Unexpected SOURCE_DATE_EPOCH date: {m3['build_date']}"
    elf3 = (OUT3 / "fsx-r9.elf").read_bytes()
    mod_elf3 = (OUT3 / "fsx_v3_module.elf").read_bytes()
    sys3 = (OUT3 / "SD" / "FTX-1" / "APP" / "UI" / "FSX.ftx1sys").read_bytes()
    assert b"2023-11-14\x00" in sys3 and b"2023-11-14\x00" in mod_elf3, (
        "FSX_BUILD_DATE from SOURCE_DATE_EPOCH not embedded in FSX.ftx1sys"
    )
    assert elf3, "fsx-r9.elf empty"

    print(f"PASS verify_05_reproducible_build: SFL sha256={h1} identical across builds, "
          f"SOURCE_DATE_EPOCH -> {m3['build_date']}")


if __name__ == "__main__":
    main()

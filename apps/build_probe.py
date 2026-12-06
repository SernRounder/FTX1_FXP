#!/usr/bin/env python3
"""Build the standalone bilingual PROBE.ftx1app HIL diagnostic plugin."""
from __future__ import annotations

import hashlib
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parent
IMPL = WORK / "impl"
OUT_DIR = Path(os.environ.get("FSX_OUTPUT_DIR", WORK / "out")) / "probe"
TMP_BUILD_ROOT = Path(os.environ.get("FSX_TMP_BUILD_ROOT", WORK.parent / "tmp")).resolve()
BUILD_DIR = TMP_BUILD_ROOT / "probe-build"
TEST_LINKER = IMPL / "demo_fxa.ld"
V3_LINKER = IMPL / "demo_v3.ld"
sys.path.insert(0, str(ROOT))
import fsx_v3_pack  # noqa: E402


def run(args: list[str]) -> None:
    resolved = shutil.which(args[0])
    if resolved:
        args = [resolved, *args[1:]]
    subprocess.run(args, check=True)


def main() -> None:
    os.environ["TMPDIR"] = str(TMP_BUILD_ROOT)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    audit = ROOT / "probe_rom_audit.py"
    run([sys.executable, str(audit), "--json-out", str(BUILD_DIR / "rom-audit.json")])

    common = [
        "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mfloat-abi=softfp",
        "-mfpu=neon-vfpv3", "-Oz", "-Wall", "-Wextra", "-Werror",
        "-Wno-unused-function", "-Wno-unused-const-variable", "-ffunction-sections",
        "-fdata-sections", "-fno-builtin", "-fno-unwind-tables",
        "-fno-asynchronous-unwind-tables", "-I", str(ROOT),
    ]
    c_obj = BUILD_DIR / "probe_fxa.o"
    v3_c_obj = BUILD_DIR / "probe_v3.o"
    bridge_obj = BUILD_DIR / "probe_v3_bridge.o"
    asm_obj = BUILD_DIR / "probe_norti.o"
    elf = BUILD_DIR / "PROBE.elf"
    offline_elf = BUILD_DIR / "PROBE-offline.elf"
    package = OUT_DIR / "PROBE.ftx1app"
    run(common + ["-mthumb", "-DPROBE_OFFLINE_TEST=1", "-c", str(ROOT / "probe_fxa.c"), "-o", str(c_obj)])
    run(common + ["-mthumb", "-I", str(ROOT.parent / "impl"), "-c", str(ROOT / "probe_fxa.c"), "-o", str(v3_c_obj)])
    run(common + ["-mthumb", "-I", str(ROOT.parent / "impl"),
                  "-DFSX_V3_REQUIRE_TRUSTED_DIAGNOSTIC=1", "-c",
                  str(ROOT / "v3_legacy_bridge.c"), "-o", str(bridge_obj)])
    run(["clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mfpu=neon-vfpv3",
         "-marm", "-c", str(ROOT / "probe_norti.S"), "-o", str(asm_obj)])
    run(["ld.lld", "-T", str(TEST_LINKER), "--gc-sections", "--no-undefined",
         "-u", "probe_unicorn_menu_hit", "-u", "probe_unicorn_menu_render",
         "-u", "probe_unicorn_sentinel_test", "-u", "probe_unicorn_csv_test",
         "-u", "probe_unicorn_metadata_test",
         "-u", "probe_unicorn_fft_test", "-u", "probe_unicorn_q15_fft_test",
         "-u", "probe_unicorn_pmccntr_calibration_test", "-u", "probe_unicorn_log_session_test",
         "-u", "probe_unicorn_log_truncation_test",
         f"-Map={BUILD_DIR / 'PROBE-offline.map'}", str(c_obj), str(asm_obj), "-o", str(offline_elf)])
    run(["ld.lld", "-T", str(V3_LINKER), "--gc-sections", "--no-undefined",
         f"-Map={BUILD_DIR / 'PROBE.map'}", str(v3_c_obj), str(bridge_obj), str(asm_obj), "-o", str(elf)])
    fsx_v3_pack.pack_app(
        elf, package, name_en="PROBE", name_zh="能力探针",
        summary_en="Trusted platform diagnostics",
        summary_zh="受信任平台诊断与能力探针", trusted_diagnostic=True)
    blob = package.read_bytes()
    code_size = struct.unpack_from("<I", blob, 36)[0]
    bss_size = struct.unpack_from("<I", blob, 40)[0]
    print(f"artifact={package}")
    print(f"file_bytes={len(blob)} code_bytes={code_size} bss_bytes={bss_size}")
    print(f"sha256={hashlib.sha256(blob).hexdigest()}")


if __name__ == "__main__":
    main()

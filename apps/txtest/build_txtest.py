#!/usr/bin/env python3
"""Build and package the bilingual TXTEST v3 diagnostic application."""
from __future__ import annotations

import hashlib
import os
import struct
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parents[1]
BUILD = WORK / "tmp" / "txtest-build"
OUT = WORK / "out" / "test-apps" / "TXTEST.ftx1app"  # 测试应用不进入正式 SD 包
LINKER = WORK / "impl" / "demo_v3.ld"


def main() -> None:
    os.environ["TMPDIR"] = str(Path(os.environ.get("FSX_TASK_TMPDIR", WORK / "tmp")).resolve())
    BUILD.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    obj = BUILD / "txtest.o"
    elf = BUILD / "TXTEST.elf"
    subprocess.run([
        "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
        "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Oz", "-Wall", "-Wextra",
        "-Werror", "-ffreestanding", "-fno-builtin", "-fno-unwind-tables",
        "-fno-asynchronous-unwind-tables", "-ffunction-sections", "-fdata-sections",
        "-I", str(ROOT), "-c", str(ROOT / "txtest.c"), "-o", str(obj),
    ], check=True)
    subprocess.run([
        "ld.lld", "-T", str(LINKER), "--gc-sections", "--no-undefined",
        f"-Map={BUILD / 'TXTEST.map'}", str(obj), "-o", str(elf),
    ], check=True)
    import sys
    sys.path.insert(0, str(ROOT.parent))
    import fsx_v3_pack
    fsx_v3_pack.pack_app(
        elf, OUT, name_zh="受控发射测试", name_en="TXTEST",
        summary_zh="1 W 单音发射与链路安全测试",
        summary_en="1 W tone transmit and link safety test",
        capabilities=fsx_v3_pack.CAP_RADIO_CONTROL | fsx_v3_pack.CAP_TX |
                     fsx_v3_pack.CAP_AUDIO_RING)
    blob = OUT.read_bytes()
    code_bytes = struct.unpack_from("<I", blob, 40)[0]
    bss_bytes = struct.unpack_from("<I", blob, 44)[0]
    print(f"artifact={OUT}")
    print(f"file_bytes={len(blob)} code_bytes={code_bytes} bss_bytes={bss_bytes}")
    print(f"sha256={hashlib.sha256(blob).hexdigest()}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Build the isolated bilingual V31TEST package for v3.1.4 device testing."""
from __future__ import annotations

import hashlib
import os
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parents[1]
BUILD = WORK / "tmp" / "v31test-build"
OUT = WORK / "out" / "test-apps" / "V31TEST.ftx1app"
LINKER = WORK / "impl" / "demo_v3.ld"


def main() -> None:
    os.environ["TMPDIR"] = str(Path(os.environ.get("FSX_TASK_TMPDIR", WORK / "tmp")).resolve())
    BUILD.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    obj = BUILD / "v31test.o"
    elf = BUILD / "V31TEST.elf"
    subprocess.run([
        "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
        "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Oz", "-Wall", "-Wextra",
        "-Werror", "-ffreestanding", "-fno-builtin", "-fno-unwind-tables",
        "-fno-asynchronous-unwind-tables", "-ffunction-sections", "-fdata-sections",
        "-I", str(ROOT), "-c", str(ROOT / "v31test.c"), "-o", str(obj),
    ], check=True, env=os.environ.copy())
    subprocess.run([
        "ld.lld", "-T", str(LINKER), "--gc-sections", "--no-undefined",
        f"-Map={BUILD / 'V31TEST.map'}", str(obj), "-o", str(elf),
    ], check=True, env=os.environ.copy())
    sys.path.insert(0, str(ROOT.parent))
    import fsx_v3_pack

    caps = (fsx_v3_pack.CAPS_STAGE1 | fsx_v3_pack.CAP_RTOS_SYNC)
    info = fsx_v3_pack.pack_app(
        elf, OUT, name_zh="0x0301 接口测试", name_en="V31TEST",
        summary_zh="0x0301 文件按键 RTOS 状态测试",
        summary_en="0x0301 interface and state checks",
        capabilities=caps, min_platform=fsx_v3_pack.PLATFORM_VERSION)
    blob = OUT.read_bytes()
    flags = struct.unpack_from("<I", blob, 12)[0]
    min_platform = struct.unpack_from("<I", blob, 24)[0]
    if min_platform != fsx_v3_pack.PLATFORM_VERSION:
        raise SystemExit(f"V31TEST header must require 0x{fsx_v3_pack.PLATFORM_VERSION:08X}")
    print(f"artifact={OUT}")
    print(f"file_bytes={len(blob)} code_bytes={info['code_size']} bss_bytes={info['bss_size']}")
    print(f"flags=0x{flags:08X} min_platform=0x{min_platform:08X}")
    print(f"sha256={hashlib.sha256(blob).hexdigest()}")


if __name__ == "__main__":
    main()

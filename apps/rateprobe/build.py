#!/usr/bin/env python3
"""Build and package RATEPROBE.ftx1app against the 0x0301 ABI."""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parents[1]
BUILD = WORK / "tmp" / "rateprobe-build"
OUT = WORK / "out" / "test-apps" / "RATEPROBE.ftx1app"
LINKER = WORK / "impl" / "demo_v3.ld"


def main() -> None:
    os.environ["TMPDIR"] = str(Path(os.environ.get("FSX_TASK_TMPDIR", WORK / "tmp")).resolve())
    BUILD.mkdir(parents=True, exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(WORK / "impl"))
    from v3_test_support import resolve_zig
    zig = resolve_zig(WORK)
    if zig is None:
        raise FileNotFoundError("zig not found; set FXP_ZIG or install Zig 0.14.1")
    obj = BUILD / "rateprobe.o"
    elf = BUILD / "RATEPROBE.elf"
    common = [
        str(zig), "cc",
        "-target", "thumb-freestanding-eabihf",
        "-mcpu=cortex_a9",
        "-mfloat-abi=softfp",
        "-mfpu=vfpv3-d16",
        "-ffreestanding",
        "-fno-builtin",
        "-fno-stack-protector",
        "-fno-unwind-tables",
        "-fno-asynchronous-unwind-tables",
        "-ffunction-sections",
        "-fdata-sections",
        "-I", str(ROOT.parent),
    ]
    subprocess.run([
        *common, "-Oz", "-Wall", "-Wextra", "-Werror",
        "-c", str(ROOT / "rateprobe.c"), "-o", str(obj),
    ], check=True, env=os.environ.copy())
    subprocess.run([
        *common, "-Wl,-e,app_main", "-Wl,--gc-sections", "-Wl,--no-undefined",
        f"-Wl,-T,{LINKER}", str(obj), "-o", str(elf),
    ], check=True, env=os.environ.copy())
    sys.path.insert(0, str(ROOT.parent))
    import fsx_v3_pack

    caps = fsx_v3_pack.CAPS_STAGE1 | fsx_v3_pack.CAP_AUDIO_RING
    info = fsx_v3_pack.pack_app(
        elf, OUT, name_zh="RATEPROBE 测量", name_en="RATEPROBE",
        summary_zh="60 秒电台状态、RX ring 和输入采样",
        summary_en="60 s radio, RX ring and input sampling",
        capabilities=caps, min_platform=fsx_v3_pack.PLATFORM_VERSION,
        icon_path=ROOT / "icon.png")
    blob = OUT.read_bytes()
    print(f"artifact={OUT}")
    print(f"file_bytes={len(blob)} code_bytes={info['code_size']} bss_bytes={info['bss_size']}")
    print(f"sha256={hashlib.sha256(blob).hexdigest()}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Build CW.ftx1app (FSX V3.0.1 / ABI 0x0301) and optional native host-sim DLL."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CW_DIR = Path(__file__).resolve().parent
APPS_DIR = CW_DIR.parent
REPO_ROOT = APPS_DIR.parent
IMPL_DIR = REPO_ROOT / "impl"
V3_LINKER = IMPL_DIR / "demo_v3.ld"

sys.path.insert(0, str(APPS_DIR))
import fsx_v3_pack  # noqa: E402

# Truly mandatory base DISPLAY capabilities only (NO TX_GROUP bits!):
# TX / CW / CAT_RPC / RADIO_CONTROL / SCOPE / AUDIO_RING / RTOS_TASKS / RTOS_SYNC
# are probed dynamically at runtime via k->capabilities so RX-only mode launches cleanly
# even when the MAIN E8/F8 link is offline.
CAP_GFX = 1 << 0
CAP_FS = 1 << 1
CAP_INPUT = 1 << 2
CAP_TIME = 1 << 3
CAP_MEM = 1 << 4
CAP_SYS = 1 << 6
CAP_ENCODER_EXCLUSIVE = 1 << 8
CAP_AUDIO = 1 << 10
CAP_RADIO_READ = 1 << 11

REQUIRED_CAPS = (
    CAP_GFX
    | CAP_FS
    | CAP_INPUT
    | CAP_TIME
    | CAP_MEM
    | CAP_SYS
    | CAP_ENCODER_EXCLUSIVE
    | CAP_AUDIO
    | CAP_RADIO_READ
)

APP_NAME_ZH = "CW 译码"
APP_NAME_EN = "CW SKIMMER"
APP_SUMMARY_ZH = "双瀑布图 4 通道 CW 译码与发射"
APP_SUMMARY_EN = "Dual RF+AF 4-CH CW decoder & TX"


def resolve_zig() -> Path:
    for key in ("FSX_ZIG", "FXP_ZIG", "ZIG"):
        val = os.environ.get(key)
        if val and Path(val).exists():
            return Path(val)
    found = shutil.which("zig")
    if found:
        return Path(found)
    local_default = REPO_ROOT.parent / "work" / "tools" / "zig-x86_64-windows-0.14.1" / "zig.exe"
    if local_default.exists():
        return local_default
    raise FileNotFoundError("zig.exe not found (set FSX_ZIG or install Zig 0.14.1)")


def configure_zig_cache(zig: Path, fallback_root: Path) -> None:
    work_dir = REPO_ROOT.parent / "work"
    if work_dir.exists():
        os.environ.setdefault("ZIG_GLOBAL_CACHE_DIR", str(work_dir / "zig_global"))
        os.environ.setdefault("ZIG_LOCAL_CACHE_DIR", str(work_dir / "zig_local"))
    else:
        os.environ.setdefault("ZIG_GLOBAL_CACHE_DIR", str(fallback_root / "zig_global"))
        os.environ.setdefault("ZIG_LOCAL_CACHE_DIR", str(fallback_root / "zig_local"))
    _ = zig


def make_cw_icon(out_png: Path) -> Path:
    """Render supersampled 256x256 -> 64x64 FSX V3 style icon for CW Skimmer."""
    from PIL import Image, ImageDraw

    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    px = im.load()
    for y in range(256):
        t = y / 255.0
        c = (int(10 + 10 * t), int(34 + 38 * (1 - t)), int(88 + 56 * (1 - t)), 255)
        for x in range(256):
            px[x, y] = c
    d = ImageDraw.Draw(im)
    # Mini dark-glass waterfall pane
    d.rounded_rectangle(
        (30, 32, 226, 152),
        radius=20,
        fill=(10, 22, 46, 235),
        outline=(92, 236, 255, 255),
        width=6,
    )
    # Subtle grid lines
    for gy in (72, 112):
        d.line((42, gy, 214, gy), fill=(40, 88, 130, 120), width=3)
    # 3 glowing CW waterfall tracks (amber, cyan, emerald)
    tracks = [
        (78, (255, 196, 52, 255), [(46, 70), (80, 92), (104, 138)]),
        (128, (64, 232, 255, 255), [(46, 58), (68, 102), (114, 138)]),
        (178, (76, 240, 150, 255), [(46, 86), (98, 114), (124, 138)]),
    ]
    for tx, col, segs in tracks:
        d.line((tx, 44, tx, 140), fill=(col[0], col[1], col[2], 65), width=18)
        for y0, y1 in segs:
            d.rounded_rectangle((tx - 7, y0, tx + 7, y1), radius=5, fill=col)
    # Glowing Morse "-.-." (C) / CW keyer bar below
    d.rounded_rectangle((34, 178, 92, 206), radius=14, fill=(255, 202, 56, 255))
    d.ellipse((104, 178, 132, 206), fill=(92, 236, 255, 255))
    d.rounded_rectangle((144, 178, 202, 206), radius=14, fill=(255, 202, 56, 255))
    d.ellipse((212, 178, 232, 198), fill=(76, 240, 150, 255))
    d.rounded_rectangle((54, 218, 202, 228), radius=5, fill=(255, 255, 255, 68))

    resamp = getattr(Image, "Resampling", Image).LANCZOS
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.resize((64, 64), resamp).save(out_png)
    return out_png


def build_arm_app(out_app: Path, bdir: Path, zig: Path) -> dict[str, object]:
    bdir.mkdir(parents=True, exist_ok=True)
    elf = bdir / "CW.elf"
    icon_png = make_cw_icon(bdir / "cw_icon_64.png")

    common_arm = [
        str(zig),
        "cc",
        "-target", "thumb-freestanding-eabi",
        "-mcpu=cortex_a9",
        "-mfpu=neon",
        "-mfloat-abi=softfp",
        "-ffp-contract=off",
        "-mstrict-align",
        "-ffreestanding",
        "-fno-builtin",
        "-fno-stack-protector",
        "-fno-unwind-tables",
        "-fno-asynchronous-unwind-tables",
        "-ffunction-sections",
        "-fdata-sections",
        "-DCW_SKIMMER_HOST=1",
        f"-I{APPS_DIR}",
        f"-I{IMPL_DIR}",
        f"-I{CW_DIR}",
    ]
    # Zig 0.14 translates thumb-freestanding-eabi with -mno-implicit-float and -vfp2,
    # which breaks LLVM NEON vector legalization under -mfloat-abi=softfp.
    compile_neon_fix = [
        "-mimplicit-float",
        "-Xclang", "-target-feature", "-Xclang", "+vfp2",
    ]

    objs: list[Path] = []
    for name in ("cw_v3_core.c", "cw_v3_ui.c", "cw_v3_dsp.c"):
        src = CW_DIR / name
        obj = bdir / f"{src.stem}.o"
        subprocess.run(
            [
                *common_arm,
                *compile_neon_fix,
                "-Oz",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Wframe-larger-than=2048",
                "-c",
                str(src),
                "-o",
                str(obj),
            ],
            check=True,
        )
        objs.append(obj)

    skim_obj = bdir / "cw_skimmer.o"
    subprocess.run(
        [
            *common_arm,
            *compile_neon_fix,
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Wframe-larger-than=5120",
            "-c",
            str(CW_DIR / "cw_skimmer.c"),
            "-o",
            str(skim_obj),
        ],
        check=True,
    )
    objs.append(skim_obj)

    # Link using zig cc (which links Zig's freestanding compiler-rt for __aeabi_* helpers)
    # against the fixed B0 V3.0.1 linker script.
    subprocess.run(
        [
            *common_arm,
            "-Wl,-e,app_main",
            "-Wl,--gc-sections",
            "-Wl,--no-undefined",
            f"-Wl,-T,{V3_LINKER}",
            *(str(o) for o in objs),
            "-o", str(elf),
        ],
        check=True,
    )

    out_app.parent.mkdir(parents=True, exist_ok=True)
    meta = fsx_v3_pack.pack_app(
        elf,
        out_app,
        name_zh=APP_NAME_ZH,
        name_en=APP_NAME_EN,
        summary_zh=APP_SUMMARY_ZH,
        summary_en=APP_SUMMARY_EN,
        capabilities=REQUIRED_CAPS,
        min_platform=fsx_v3_pack.DEFAULT_MIN_PLATFORM,
        icon_path=icon_png,
    )
    return meta


def make_host_api_header(dst_dir: Path) -> Path:
    """Create a 64-bit host-compatible copy of fsx_v3_api.h (guards 32-bit ptr size checks)."""
    src = (APPS_DIR / "fsx_v3_api.h").read_text(encoding="utf-8")
    lines = src.splitlines()
    out_lines: list[str] = []
    for line in lines:
        if line.strip() == '#include "../impl/fsx_v3_format.h"':
            out_lines.append('#include "fsx_v3_format.h"')
        elif "fsx_v3_audio_api_size_check" in line or "fsx_v3_radio_api_size_check" in line or \
             "fsx_v3_scope_api_size_check" in line or "fsx_v3_sys_offset_v0301" in line or \
             "fsx_v3_scope_offset_v0301" in line:
            out_lines.append(f"/* host64: {line} */")
        else:
            out_lines.append(line)
    hdr = dst_dir / "fsx_v3_api_host.h"
    hdr.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return hdr


def build_sim_dll(out_dll: Path, bdir: Path, zig: Path) -> Path:
    """Build native host shared library with CW_SIM_TEST exports for verifier testing."""
    bdir.mkdir(parents=True, exist_ok=True)
    out_dll.parent.mkdir(parents=True, exist_ok=True)
    make_host_api_header(bdir)
    target = "x86_64-windows-gnu" if os.name == "nt" else "native"
    subprocess.run(
        [
            str(zig),
            "cc",
            "-target", target,
            "-shared",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-DCW_SKIMMER_HOST=1",
            "-DCW_SIM_TEST=1",
            '-DCW_SIM_HOST_API_H="fsx_v3_api_host.h"',
            "-Wl,--export-all-symbols",
            f"-I{bdir}",
            f"-I{APPS_DIR}",
            f"-I{IMPL_DIR}",
            f"-I{CW_DIR}",
            str(CW_DIR / "cw_v3_core.c"),
            str(CW_DIR / "cw_v3_ui.c"),
            str(CW_DIR / "cw_v3_dsp.c"),
            str(CW_DIR / "cw_skimmer.c"),
            "-o", str(out_dll),
        ],
        check=True,
    )
    return out_dll


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    default_out = Path(os.environ.get("FSX_OUTPUT_DIR", REPO_ROOT / "out")) / "cw_skimmer" / "CW.ftx1app"
    parser.add_argument("-o", "--out", type=Path, default=default_out, help="Output CW.ftx1app path")
    parser.add_argument("--sim-dll", type=Path, default=None, help="Also build host simulator DLL at this path")
    parser.add_argument("--build-dir", type=Path, default=None, help="Optional persistent temp build directory")
    args = parser.parse_args()

    zig = resolve_zig()
    if args.build_dir is not None:
        bdir = args.build_dir.resolve()
        configure_zig_cache(zig, bdir)
        meta = build_arm_app(args.out.resolve(), bdir, zig)
        if args.sim_dll is not None:
            build_sim_dll(args.sim_dll.resolve(), bdir / "sim", zig)
    else:
        with tempfile.TemporaryDirectory(prefix="cw_v3_build_") as tmp:
            bdir = Path(tmp)
            configure_zig_cache(zig, bdir)
            meta = build_arm_app(args.out.resolve(), bdir, zig)
            if args.sim_dll is not None:
                build_sim_dll(args.sim_dll.resolve(), bdir / "sim", zig)

    blob = args.out.resolve().read_bytes()
    meta["sha256"] = hashlib.sha256(blob).hexdigest()
    meta["b0_footprint"] = int(meta["code_size"]) + int(meta["bss_size"])
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

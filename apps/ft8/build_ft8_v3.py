#!/usr/bin/env python3
"""Build FT8.ftx1app, FT4.ftx1app, and JS8.ftx1app (FSX V3.0.1 / ABI 0x0301) and optional host-sim DLLs."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

FT8_DIR = Path(__file__).resolve().parent
APPS_DIR = FT8_DIR.parent
REPO_ROOT = APPS_DIR.parent
IMPL_DIR = REPO_ROOT / "impl"
V3_LINKER = IMPL_DIR / "demo_v3.ld"
DEFAULT_FT8_LIB = REPO_ROOT.parent / "work" / "ft8_lib"
DEFAULT_OUT_DIR = REPO_ROOT.parent / "outputs" / "fsx-v3.0.1-test"

sys.path.insert(0, str(APPS_DIR))
import fsx_v3_pack  # noqa: E402

# Mandatory base DISPLAY capabilities only (NO FSX_V3_CAPS_TX_GROUP bits!):
# TX / RADIO_CONTROL / CAT_RPC / AUDIO_RING / RTOS_TASKS / RTOS_SYNC are probed
# dynamically at runtime so RX-only mode launches cleanly when MAIN link is offline.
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

MODE_SPECS = {
    "ft8": {
        "mode_id": 0,
        "filename": "FT8.ftx1app",
        "need_ft8_lib": True,
        "need_js8": False,
        "name_zh": "FT8 数字模式",
        "name_en": "FT8 DIGITAL",
        "summary_zh": "FT8 深度译码、自动通联与发射",
        "summary_en": "FT8 deep decoder, Auto QSO & TX",
        "accent": (64, 224, 255),   # Electric Cyan
        "accent2": (72, 240, 150),  # Emerald
        "tag": "8",
    },
    "ft4": {
        "mode_id": 1,
        "filename": "FT4.ftx1app",
        "need_ft8_lib": True,
        "need_js8": False,
        "name_zh": "FT4 快速模式",
        "name_en": "FT4 CONTEST",
        "summary_zh": "FT4 7.5s 深度译码、自动通联与发射",
        "summary_en": "FT4 7.5s deep decoder, Auto QSO & TX",
        "accent": (255, 196, 52),   # Warm Amber Gold
        "accent2": (255, 118, 72),  # Coral Orange
        "tag": "4",
    },
    "js8": {
        "mode_id": 2,
        "filename": "JS8.ftx1app",
        "need_ft8_lib": False,
        "need_js8": True,
        "name_zh": "JS8 通联聊天",
        "name_en": "JS8 NORMAL",
        "summary_zh": "JS8 Normal 深度译码与多帧文本发射",
        "summary_en": "JS8 Normal deep decoder & text TX",
        "accent": (92, 242, 168),   # Mint Emerald
        "accent2": (180, 140, 255), # Lavender
        "tag": "J",
    },
}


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


def configure_zig_cache(fallback_root: Path) -> None:
    work_dir = REPO_ROOT.parent / "work"
    if work_dir.exists():
        os.environ.setdefault("ZIG_GLOBAL_CACHE_DIR", str(work_dir / "zig_global"))
        os.environ.setdefault("ZIG_LOCAL_CACHE_DIR", str(work_dir / "zig_local"))
    else:
        os.environ.setdefault("ZIG_GLOBAL_CACHE_DIR", str(fallback_root / "zig_global"))
        os.environ.setdefault("ZIG_LOCAL_CACHE_DIR", str(fallback_root / "zig_local"))


def make_mode_icon(mode: str, out_png: Path) -> Path:
    """Render supersampled 256x256 -> 64x64 FSX V3 dark-glass icon for FT8 / FT4 / JS8."""
    from PIL import Image, ImageDraw

    spec = MODE_SPECS[mode]
    c1 = spec["accent"]
    c2 = spec["accent2"]

    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    px = im.load()
    for y in range(256):
        t = y / 255.0
        r = int(10 + 10 * t + (c1[0] // 14) * (1 - t))
        g = int(28 + 30 * (1 - t) + (c1[1] // 16) * (1 - t))
        b = int(76 + 52 * (1 - t) + (c1[2] // 16) * (1 - t))
        col = (min(255, r), min(255, g), min(255, b), 255)
        for x in range(256):
            px[x, y] = col

    d = ImageDraw.Draw(im)
    # Dark glass waterfall window (top half)
    d.rounded_rectangle(
        (26, 26, 230, 146),
        radius=20,
        fill=(8, 18, 40, 238),
        outline=(c1[0], c1[1], c1[2], 255),
        width=6,
    )
    # Subtle grid lines
    for gy in (64, 104):
        d.line((38, gy, 218, gy), fill=(48, 86, 128, 115), width=3)

    # Mode-specific FSK tone tracks inside waterfall
    if mode == "ft8":
        # 8-FSK vertical dense band tracks
        tones = [
            (58, 132, c1, 14),
            (92, 116, c2, 14),
            (126, 134, (255, 206, 64), 16),
            (162, 122, c1, 14),
            (196, 130, c2, 14),
        ]
        for tx, y1, col, bw in tones:
            d.rounded_rectangle((tx - bw // 2, 42, tx + bw // 2, y1), radius=5, fill=(*col, 245))
            d.rounded_rectangle((tx - bw // 2 - 4, 42, tx + bw // 2 + 4, y1), radius=7, fill=(*col, 55))
    elif mode == "ft4":
        # Fast 4-FSK alternating short bursts (7.5s)
        bursts = [
            (62, 42, 82, c1), (62, 96, 134, c2),
            (108, 56, 94, c2), (108, 106, 136, c1),
            (154, 42, 78, c1), (154, 92, 132, (255, 236, 112)),
            (198, 58, 96, c2), (198, 108, 136, c1),
        ]
        for tx, y0, y1, col in bursts:
            d.rounded_rectangle((tx - 10, y0, tx + 10, y1), radius=6, fill=(*col, 245))
    else:
        # JS8 chat bubbles + tone bars
        d.rounded_rectangle((46, 44, 168, 76), radius=12, fill=(*c1, 225))
        d.rounded_rectangle((88, 88, 210, 120), radius=12, fill=(*c2, 225))
        d.rounded_rectangle((56, 56, 136, 64), radius=4, fill=(8, 22, 36, 220))
        d.rounded_rectangle((100, 100, 186, 108), radius=4, fill=(14, 14, 38, 220))

    # Bottom glowing mode badge (block vector letters for crisp 64x64 downsample)
    d.rounded_rectangle(
        (26, 164, 230, 230),
        radius=18,
        fill=(12, 24, 52, 235),
        outline=(c2[0], c2[1], c2[2], 235),
        width=5,
    )
    # 3-character bold vector glyphs: FT8 / FT4 / JS8
    def draw_glyph(ch: str, ox: int, oy: int, col: tuple[int, int, int]) -> None:
        w, h, t = 38, 42, 9
        fc = (*col, 255)
        if ch == "F":
            d.rectangle((ox, oy, ox + t, oy + h), fill=fc)
            d.rectangle((ox, oy, ox + w, oy + t), fill=fc)
            d.rectangle((ox, oy + 17, ox + w - 8, oy + 17 + t), fill=fc)
        elif ch == "T":
            d.rectangle((ox, oy, ox + w, oy + t), fill=fc)
            d.rectangle((ox + (w - t) // 2, oy, ox + (w + t) // 2, oy + h), fill=fc)
        elif ch == "J":
            d.rectangle((ox + w - t, oy, ox + w, oy + h - 8), fill=fc)
            d.rectangle((ox + 6, oy + h - t, ox + w - 4, oy + h), fill=fc)
            d.rectangle((ox, oy + h - 16, ox + t, oy + h - 6), fill=fc)
        elif ch == "S":
            d.rectangle((ox, oy, ox + w, oy + t), fill=fc)
            d.rectangle((ox, oy, ox + t, oy + 21), fill=fc)
            d.rectangle((ox, oy + 17, ox + w, oy + 17 + t), fill=fc)
            d.rectangle((ox + w - t, oy + 17, ox + w, oy + h), fill=fc)
            d.rectangle((ox, oy + h - t, ox + w, oy + h), fill=fc)
        elif ch == "8":
            d.rounded_rectangle((ox, oy, ox + w, oy + 24), radius=7, outline=fc, width=t)
            d.rounded_rectangle((ox, oy + 18, ox + w, oy + h), radius=7, outline=fc, width=t)
        elif ch == "4":
            d.rectangle((ox, oy, ox + t, oy + 24), fill=fc)
            d.rectangle((ox, oy + 19, ox + w, oy + 19 + t), fill=fc)
            d.rectangle((ox + w - t - 4, oy, ox + w - 4, oy + h), fill=fc)

    label = mode.upper()
    draw_glyph(label[0], 56, 176, (240, 248, 255))
    draw_glyph(label[1], 108, 176, (240, 248, 255))
    draw_glyph(label[2], 162, 176, c1)

    resamp = getattr(Image, "Resampling", Image).LANCZOS
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.resize((64, 64), resamp).save(out_png)
    return out_png


def verify_fxv3_container(path: Path, expected_caps: int) -> dict[str, object]:
    blob = path.read_bytes()
    if len(blob) < 272:
        raise AssertionError(f"{path.name}: file too short ({len(blob)} B)")
    (
        magic, fmt, hdr_sz, abi, flags, req_caps, min_plat,
        load_addr, entry_off, code_off, code_sz, bss_sz,
        icon_off, icon_sz, file_sz, payload_crc, header_crc, lang_bm,
    ) = struct.unpack_from("<4sHHIIQIIIIIIIIIIII", blob, 0)
    assert magic == b"FXV3", f"bad magic: {magic!r}"
    assert fmt == 2, f"bad format: {fmt}"
    assert hdr_sz == 272, f"bad header_size: {hdr_sz}"
    assert abi == 0x0301, f"bad abi: 0x{abi:04X}"
    assert min_plat == 0x00030001, f"bad min_platform: 0x{min_plat:08X}"
    assert req_caps == expected_caps, f"caps mismatch: 0x{req_caps:X} != 0x{expected_caps:X}"
    assert (req_caps & ((1 << 12) | (1 << 13) | (1 << 14) | (1 << 15) | (1 << 18))) == 0, "TX_GROUP bit set!"
    assert load_addr == 0x607E8B40, f"bad load_addr: 0x{load_addr:08X}"
    assert file_sz == len(blob), f"file_size mismatch: {file_sz} != {len(blob)}"
    assert code_off >= 272 and code_off + code_sz <= file_sz
    assert code_sz + bss_sz <= 768 * 1024, f"{path.name} exceeds 768 KiB B0 span: {code_sz + bss_sz}"
    assert lang_bm == 0x3, f"expected bilingual bitmap 0x3, got 0x{lang_bm:X}"
    assert icon_off >= 272 and icon_off + icon_sz <= file_sz and icon_sz == 12304, f"bad icon: off={icon_off} sz={icon_sz}"
    assert icon_off + icon_sz <= code_off or icon_off >= code_off + code_sz, "icon overlaps code"
    assert blob[icon_off : icon_off + 4] == b"ICO1", "bad icon magic"
    calc_payload_crc = zlib.crc32(blob[code_off : code_off + code_sz]) & 0xFFFFFFFF
    assert calc_payload_crc == payload_crc, "payload CRC mismatch"
    hdr_zero = bytearray(blob[:272])
    struct.pack_into("<I", hdr_zero, 64, 0)
    calc_hdr_crc = zlib.crc32(hdr_zero) & 0xFFFFFFFF
    assert calc_hdr_crc == header_crc, "header CRC mismatch"
    return {
        "file": str(path),
        "file_size": file_sz,
        "code_size": code_sz,
        "bss_size": bss_sz,
        "b0_footprint": code_sz + bss_sz,
        "capabilities": f"0x{req_caps:04X}",
        "abi_version": f"0x{abi:04X}",
        "sha256": hashlib.sha256(blob).hexdigest(),
    }


def build_arm_app(
    mode: str,
    out_app: Path,
    bdir: Path,
    zig: Path,
    ft8_lib: Path,
    *,
    extra_cflags: list[str] | None = None,
    name_zh_override: str | None = None,
    name_en_override: str | None = None,
) -> dict[str, object]:
    spec = MODE_SPECS[mode]
    mode_id = int(spec["mode_id"])
    bdir.mkdir(parents=True, exist_ok=True)
    elf = bdir / f"{out_app.stem}.elf"
    icon_png = make_mode_icon(mode, bdir / f"{mode}_icon_64.png")

    common_arm = [
        str(zig),
        "cc",
        "-target", "thumb-freestanding-eabihf",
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
        "-DFT8_RADIO",
        f"-DFT8_SINGLE_MODE={mode_id}",
        *(extra_cflags or []),
        f"-I{APPS_DIR}",
        f"-I{IMPL_DIR}",
        f"-I{FT8_DIR}",
        f"-I{ft8_lib}",
    ]

    objs: list[Path] = []
    for name in ("ft8_v3_core.c", "ft8_v3_ui.c", "ft8_log.c", "ft8_v3_tlsf.c"):
        src = FT8_DIR / name
        obj = bdir / f"{src.stem}.o"
        subprocess.run(
            [*common_arm, "-Oz", "-Wall", "-Wextra", "-Werror", "-Wframe-larger-than=1536",
             "-c", str(src), "-o", str(obj)],
            check=True,
        )
        objs.append(obj)

    for name, max_frame in (("ft8_v3_dsp.c", 1024), ("ft8_dsp.c", 1024), ("ft8_deep.c", 1024)):
        src = FT8_DIR / name
        obj = bdir / f"{src.stem}.o"
        subprocess.run(
            [*common_arm, "-O2", "-Wall", "-Wextra", "-Werror", f"-Wframe-larger-than={max_frame}",
             "-c", str(src), "-o", str(obj)],
            check=True,
        )
        objs.append(obj)

    if spec["need_js8"]:
        src = FT8_DIR / "js8_codec.c"
        obj = bdir / "js8_codec.o"
        subprocess.run(
            [*common_arm, "-O2", "-Wall", "-Wextra", "-Werror", "-Wframe-larger-than=1536",
             "-c", str(src), "-o", str(obj)],
            check=True,
        )
        objs.append(obj)

    if spec["need_ft8_lib"]:
        lib_srcs = [
            ft8_lib / "ft8/constants.c",
            ft8_lib / "ft8/crc.c",
            ft8_lib / "ft8/decode.c",
            ft8_lib / "ft8/encode.c",
            ft8_lib / "ft8/ldpc.c",
            ft8_lib / "ft8/message.c",
            ft8_lib / "ft8/text.c",
        ]
        for src in lib_srcs:
            obj = bdir / f"ft8lib_{src.stem}.o"
            subprocess.run(
                [
                    *common_arm,
                    "-O2", "-w",
                    f"-I{FT8_DIR / 'libc_shim'}",
                    "-include", str(FT8_DIR / "libc_shim/compat_libc.h"),
                    "-c", str(src), "-o", str(obj),
                ],
                check=True,
            )
            objs.append(obj)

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
    fsx_v3_pack.pack_app(
        elf,
        out_app,
        name_zh=name_zh_override if name_zh_override is not None else str(spec["name_zh"]),
        name_en=name_en_override if name_en_override is not None else str(spec["name_en"]),
        summary_zh=str(spec["summary_zh"]),
        summary_en=str(spec["summary_en"]),
        capabilities=REQUIRED_CAPS,
        min_platform=fsx_v3_pack.DEFAULT_MIN_PLATFORM,
        icon_path=icon_png,
    )
    return verify_fxv3_container(out_app, REQUIRED_CAPS)


def make_host_api_header(dst_dir: Path) -> Path:
    """Create a 64-bit host-compatible copy of fsx_v3_api.h (guards 32-bit ptr size checks)."""
    src = (APPS_DIR / "fsx_v3_api.h").read_text(encoding="utf-8")
    out_lines: list[str] = []
    for line in src.splitlines():
        if line.strip() == '#include "../impl/fsx_v3_format.h"':
            out_lines.append('#include "fsx_v3_format.h"')
        elif any(
            k in line
            for k in (
                "fsx_v3_audio_api_size_check",
                "fsx_v3_radio_api_size_check",
                "fsx_v3_scope_api_size_check",
                "fsx_v3_sys_offset_v0301",
                "fsx_v3_scope_offset_v0301",
            )
        ):
            out_lines.append(f"/* host64: {line} */")
        else:
            out_lines.append(line)
    hdr = dst_dir / "fsx_v3_api_host.h"
    hdr.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return hdr


def build_sim_dll(mode: str, out_dll: Path, bdir: Path, zig: Path, ft8_lib: Path) -> Path:
    """Build native host shared library with FT8_SIM_TEST exports for verifier testing."""
    spec = MODE_SPECS[mode]
    mode_id = int(spec["mode_id"])
    bdir.mkdir(parents=True, exist_ok=True)
    out_dll.parent.mkdir(parents=True, exist_ok=True)
    make_host_api_header(bdir)
    target = "x86_64-windows-gnu" if os.name == "nt" else "native"

    common = [
        str(zig),
        "cc",
        "-target", target,
        "-O2",
        f"-DFT8_SINGLE_MODE={mode_id}",
        "-DFT8_SIM_TEST=1",
        '-DFT8_SIM_HOST_API_H="fsx_v3_api_host.h"',
        f"-I{bdir}",
        f"-I{APPS_DIR}",
        f"-I{IMPL_DIR}",
        f"-I{FT8_DIR}",
        f"-I{ft8_lib}",
    ]

    objs: list[Path] = []
    app_srcs = ["ft8_v3_core.c", "ft8_v3_ui.c", "ft8_v3_dsp.c", "ft8_v3_tlsf.c",
                "ft8_log.c", "ft8_dsp.c", "ft8_deep.c"]
    if spec["need_js8"]:
        app_srcs.append("js8_codec.c")

    for name in app_srcs:
        src = FT8_DIR / name
        obj = bdir / f"{src.stem}.o"
        subprocess.run(
            [*common, "-Wall", "-Wextra", "-Werror", "-c", str(src), "-o", str(obj)],
            check=True,
        )
        objs.append(obj)

    if spec["need_ft8_lib"]:
        shim = FT8_DIR / "libc_shim"
        for rel in (
            "ft8/constants.c", "ft8/crc.c", "ft8/decode.c",
            "ft8/encode.c", "ft8/ldpc.c", "ft8/message.c", "ft8/text.c",
        ):
            src = ft8_lib / rel
            obj = bdir / f"ft8lib_{src.stem}.o"
            subprocess.run(
                [
                    *common, "-w",
                    f"-I{shim}", "-include", str(shim / "compat_libc.h"),
                    "-c", str(src), "-o", str(obj),
                ],
                check=True,
            )
            objs.append(obj)

    subprocess.run(
        [
            str(zig), "cc", "-target", target, "-shared",
            "-Wl,--export-all-symbols",
            *(str(o) for o in objs),
            "-o", str(out_dll),
        ],
        check=True,
    )
    return out_dll


def main() -> int:
    from build_js8_dictionary import build_js8_dictionary

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--modes", nargs="+", choices=["ft8", "ft4", "js8"], default=["ft8", "ft4", "js8"],
        help="Which app packages to build (default: all 3)",
    )
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory")
    parser.add_argument("--ft8-lib", type=Path, default=DEFAULT_FT8_LIB, help="Path to work/ft8_lib")
    parser.add_argument("--sim-dir", type=Path, default=None, help="Also build host simulator DLLs here")
    parser.add_argument("--build-dir", type=Path, default=None, help="Persistent temp build dir")
    parser.add_argument("--install-sd", action="store_true", help="Copy apps & JS8 JSC into en/zh FTX-1/APP under out-dir")
    parser.add_argument("--js8-source", type=Path, default=None, help="Local JS8Call v3.0.3 source checkout")
    parser.add_argument(
        "--tx-diag", action="store_true",
        help="Build diagnostic FT8 app (TXDBG.ftx1app) with -DFT8_TX_DIAG_LOG=1 without overwriting FT8.ftx1app",
    )
    args = parser.parse_args()

    zig = resolve_zig()
    ft8_lib = args.ft8_lib.resolve()
    out_dir = args.out_dir.resolve()
    results: dict[str, dict[str, object]] = {}

    def run_all(broot: Path) -> None:
        configure_zig_cache(broot)
        if args.tx_diag:
            out_app = out_dir / "TXDBG.ftx1app"
            results["txdbg"] = build_arm_app(
                "ft8",
                out_app,
                broot / "arm_txdbg",
                zig,
                ft8_lib,
                extra_cflags=["-DFT8_TX_DIAG_LOG=1"],
                name_zh_override="FT8诊断",
                name_en_override="FT8-DBG",
            )
            if args.install_sd:
                for lang in ("en", "zh"):
                    app_dir = out_dir / lang / "FTX-1" / "APP"
                    if app_dir.is_dir():
                        shutil.copy2(out_app, app_dir / "TXDBG.ftx1app")
            return
        for mode in args.modes:
            spec = MODE_SPECS[mode]
            out_app = out_dir / str(spec["filename"])
            results[mode] = build_arm_app(mode, out_app, broot / f"arm_{mode}", zig, ft8_lib)
            if args.sim_dir is not None:
                dll_ext = ".dll" if os.name == "nt" else ".so"
                build_sim_dll(mode, args.sim_dir.resolve() / f"{mode}_v3_sim{dll_ext}",
                              broot / f"sim_{mode}", zig, ft8_lib)
            if args.install_sd:
                for lang in ("en", "zh"):
                    app_dir = out_dir / lang / "FTX-1" / "APP"
                    if app_dir.is_dir():
                        shutil.copy2(out_app, app_dir / str(spec["filename"]))
        if args.install_sd and "js8" in args.modes:
            for lang in ("en", "zh"):
                app_dir = out_dir / lang / "FTX-1" / "APP"
                if app_dir.is_dir():
                    build_js8_dictionary(app_dir / "DATA" / "js8" / "JSC", args.js8_source)

    if args.build_dir is not None:
        run_all(args.build_dir.resolve())
    else:
        with tempfile.TemporaryDirectory(prefix="ft8_v3_build_") as tmp:
            run_all(Path(tmp))

    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

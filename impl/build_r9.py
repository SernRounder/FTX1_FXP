#!/usr/bin/env python3
"""Build FSX-R13 DISPLAY firmware with 8 apps and data-only animations."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
TMP = Path(os.environ.get("FSX_OUTPUT_DIR", WORK / "out"))
TEMP_ROOT = Path(os.environ.get("FSX_TMP_BUILD_ROOT", WORK.parent / "tmp")).resolve()
SD_ROOT = TMP / "SD"
SD_FTX = SD_ROOT / "FTX-1"
SD_APP = SD_FTX / "APP"
SD_UI = SD_APP / "UI"
APPS_DIR = TMP / "apps"
PLUGIN_DIR = WORK / "apps"
ICONS_DIR = TMP / "icons"
ABOUT_DIR = WORK / "apps" / "about"
ABOUT_HEADER = TEMP_ROOT / "about_data.h"
TMP_BUILD = TEMP_ROOT / "build"
FIRMWARE = WORK / "release-inputs"
REPO = Path(os.environ.get("FSX_PATCH_DATA_ROOT", FIRMWARE / "vendor" / "recipes"))

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PLUGIN_DIR))
sys.path.insert(0, str(WORK / "tools"))
sys.path.insert(0, str(REPO / "tools"))

from elf32 import Elf32  # noqa: E402
import startup_caption  # noqa: E402
import fsx_v3_pack  # noqa: E402
import gen_dmr_samples  # noqa: E402
import make_ftx1font  # noqa: E402
from sfl_tool import pack_sfl, unpack_sfl  # noqa: E402

ZH_BASELINE_SFL = Path(os.environ.get(
    "FSX_ZH_BASELINE_SFL",
    FIRMWARE / "baselines" / "zh" / "FTX-1_DISPLAY_V0110.SFL"))
ZH_BASELINE_SHA256 = "f7edc06917483fcfefcf9519bd6f20863338600d21530e69a9d2fe27d794e9ac"
EN_BASELINE_SFL = Path(os.environ.get(
    "FSX_EN_BASELINE_SFL",
    WORK / "apps" / "tmp" / "sq9pd-v35" / "FTX-1_DISPLAY_V0110.SFL"))
EN_BASELINE_SHA256 = "82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c"
BASELINE_STOCK = Path(os.environ.get(
    "FSX_STOCK_BASELINE_SFL",
    FIRMWARE / "official" / "FTX-1_DISPLAY_V0110.SFL"))
BUILD_LANG = os.environ.get("FSX_BUILD_LANG", "zh")
PROTECTED = REPO / "baselines/DISPLAY/V0110/protected.json"

IMAGE_BASE = 0x60400000
TAIL = (0x606C2FBC, 0x606CDBC7)
MAX_CODE_END = 0x606CD3C0
COLD_REGION_START = 0x6052C66A
COLD_CODE_START = 0x6052C670
COLD_REGION_END = 0x6052F14A
COLD_CODE_MIN_FREE = 512
COLD_META_OFFSET = 256
COLD_PAYLOAD_OFFSET = 2048
COLD_META_MAGIC = 0x31444346  # "FCD1"
COLD_META_VERSION = 2
SWAP_DATA_OFFSET = 0x4000
SWAP_A_TAIL_FILE_OFFSET = SWAP_DATA_OFFSET + 0x60000 + 0xC0000 + 3 * 0xBB800
A_TAIL_START = 0x609EBE30
A_TAIL_CANARY = 0x609FFFF0

SENDER_SITE = 0x604128B0
ROOT_SITE = 0x60443AE8
TOUCH_SEND_SITE = 0x60423474
ROOT_SLEEP_RETURN_SITE = 0x60443B14
ENC_SEND_SITE = 0x60414EB0
ENC_SEND_STOCK = bytes.fromhex("38402de9")
PROTO_CLAIM_SITE = 0x604146B4
PROTO_CLAIM_STOCK = bytes.fromhex("0510d5e5")
PROTO_COMMIT_SITE = 0x604147E0
PROTO_COMMIT_STOCK = bytes.fromhex("8db402eb")
ENC_CLAIM_SITE = 0x60414D50
ENC_CLAIM_STOCK = bytes.fromhex("0500d6e5")
ENC_COMMIT_SITE = 0x60414E54
ENC_COMMIT_STOCK = bytes.fromhex("f0b202eb")
ENC_DRAIN_SEM_SITE = 0x60415360
ENC_DRAIN_SEM_STOCK = bytes.fromhex("08d08de2")
FUNC_CURSOR_SITE = 0x6041086C
FUNC_CURSOR_STOCK = bytes.fromhex("18ce00eb")
AUDIOCAP_SITE = 0x60445170
AUDIOCAP_STOCK = bytes.fromhex("cfffffeb")
DMA_TX_SOURCE_SITE = 0x604452B4
DMA_TX_SOURCE_STOCK = bytes.fromhex("c00086e5")
DMA_TX_DONE_SITE = 0x60463DBC
DMA_TX_DONE_STOCK = bytes.fromhex("000081e5")
MAIN_STATUS_SITE = 0x604C9D00
MAIN_STATUS_STOCK = bytes.fromhex("55feffeb")
SCOPE_CAPTURE_SITE = 0x6044500C
SCOPE_CAPTURE_STOCK = bytes.fromhex("e07000eb")
VFP_IRQ_SW_SITE = 0x604BF700
VFP_IRQ_SW_STOCK = bytes.fromhex("0010c0e5")
VFP_SVC_SW_SITE = 0x604BF880
VFP_SVC_SW_STOCK = bytes.fromhex("0000d0e5")
VFP_EXT_SW_SITE = 0x604BF9B4
VFP_EXT_SW_STOCK = bytes.fromhex("0040c0e5")
LABEL_HOOK_SITE = 0x6041F3A8
THUMB_GATE_SITE = 0x604C04D6
THUMB_GATE_PATCH = bytes.fromhex("0e2b")
FAT_REMOVE_DIR_SITE = 0x6046BF0C
UART_RX_E9_SITE = 0x604C98F4
UART_RX_E9_STOCK = bytes.fromhex("0500a0e1")
FIXED_PATCH_SITE_COUNT = 23
BOOT_LOGO_SITE = 0x60442F48
BOOT_LOGO_STOCK = bytes.fromhex("32 7e 00 eb")
FAT_REMOVE_DIR_STOCK = bytes.fromhex("100010e3")

os.environ["TMPDIR"] = str(TMP_BUILD)
TMP_BUILD.mkdir(parents=True, exist_ok=True)


def resolve_zig() -> Path | None:
    for env_key in ("FSX_ZIG", "FXP_ZIG", "ZIG"):
        raw = os.environ.get(env_key)
        if raw:
            p = Path(raw).expanduser().resolve()
            if p.is_file():
                return p
    found = shutil.which("zig")
    if found:
        return Path(found).resolve()
    local_default = WORK.parent / "work" / "tools" / "zig-x86_64-windows-0.14.1" / "zig.exe"
    if local_default.is_file():
        return local_default
    return None


def translate_tool_cmd(argv: list[str]) -> list[str]:
    if not argv:
        return argv
    tool = argv[0]
    if tool == "clang" and os.environ.get("FSX_BUILD_CCACHE") == "1":
        ccache = shutil.which("ccache")
        clang = shutil.which("clang")
        if ccache and clang:
            return [ccache, clang, *argv[1:]]
    if tool == "clang" and shutil.which("clang") is None:
        zig = resolve_zig()
        if zig is None:
            raise FileNotFoundError("clang not found on PATH and zig fallback unavailable")
        rest = argv[1:]
        is_arm = "-marm" in rest
        is_hard = "-mfloat-abi=hard" in rest
        target = f"{'arm' if is_arm else 'thumb'}-freestanding-{'eabihf' if is_hard else 'eabi'}"
        out = [str(zig), "cc"]
        for arg in rest:
            if arg == "--target=armv7a-none-eabi":
                out.extend(["-target", target])
            elif arg == "-mcpu=cortex-a9":
                out.append("-mcpu=cortex_a9")
            elif arg in ("-mthumb", "-marm"):
                continue
            else:
                out.append(arg)
        return out
    if tool == "ld.lld" and shutil.which("ld.lld") is None:
        zig = resolve_zig()
        if zig is None:
            raise FileNotFoundError("ld.lld not found on PATH and zig fallback unavailable")
        return [str(zig), "ld.lld", *argv[1:]]
    return argv


def ensure_zig_shims(shim_dir: Path) -> dict[str, str] | None:
    if shutil.which("clang") is not None and shutil.which("ld.lld") is not None:
        return None
    zig = resolve_zig()
    if zig is None:
        return None
    shim_dir.mkdir(parents=True, exist_ok=True)
    py_shim = shim_dir / "zig_shim.py"
    py_shim.write_text(
        "import subprocess, sys\n"
        f"ZIG = {str(zig)!r}\n"
        "tool, rest = sys.argv[1], sys.argv[2:]\n"
        "if tool == 'clang':\n"
        "    is_arm = '-marm' in rest\n"
        "    is_hard = '-mfloat-abi=hard' in rest\n"
        "    tgt = f\"{'arm' if is_arm else 'thumb'}-freestanding-{'eabihf' if is_hard else 'eabi'}\"\n"
        "    cmd = [ZIG, 'cc']\n"
        "    for a in rest:\n"
        "        if a == '--target=armv7a-none-eabi': cmd.extend(['-target', tgt])\n"
        "        elif a == '-mcpu=cortex-a9': cmd.append('-mcpu=cortex_a9')\n"
        "        elif a in ('-mthumb', '-marm'): continue\n"
        "        else: cmd.append(a)\n"
        "else:\n"
        "    cmd = [ZIG, 'ld.lld', *rest]\n"
        "raise SystemExit(subprocess.run(cmd).returncode)\n",
        encoding="utf-8",
    )
    if os.name == "nt":
        for name in ("clang", "ld.lld"):
            (shim_dir / f"{name}.cmd").write_text(
                f'@echo off\r\n"{sys.executable}" "{py_shim}" {name} %*\r\n',
                encoding="ascii",
            )
    else:
        for name in ("clang", "ld.lld"):
            p = shim_dir / name
            p.write_text(
                f'#!/bin/sh\nexec "{sys.executable}" "{py_shim}" {name} "$@"\n',
                encoding="utf-8",
            )
            p.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = str(shim_dir) + os.pathsep + env.get("PATH", "")
    return env


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_build_date() -> str:
    """Return a deterministic YYYY-MM-DD date from SOURCE_DATE_EPOCH or a fixed release date."""
    raw = os.environ.get("SOURCE_DATE_EPOCH")
    if raw is not None and raw.strip():
        return datetime.fromtimestamp(int(raw.strip()), tz=timezone.utc).strftime("%Y-%m-%d")
    return "2026-12-31"


def run(*args: object, env: dict[str, str] | None = None) -> None:
    argv = [str(arg) for arg in args]
    if (argv and argv[0] == "clang"
            and (os.environ.get("FSX_BUILD_CCACHE") == "1"
                 or os.environ.get("FSX_REPRODUCIBLE_PATHS") == "1")):
        source_root = str(HERE.parent.resolve())
        prefix_maps = [
            f"-ffile-prefix-map={source_root}=/fsx-build",
            f"-fdebug-prefix-map={source_root}=/fsx-build",
            f"-fmacro-prefix-map={source_root}=/fsx-build",
        ]
        argv[1:1] = prefix_maps
    cmd = translate_tool_cmd(argv)
    subprocess.run(cmd, check=True, env=env)


def branch_a32(site: int, target: int, link: bool = False) -> bytes:
    displacement = target - (site + 8)
    if displacement & 3 or not -(1 << 25) <= displacement < (1 << 25):
        raise ValueError(f"A32 branch out of range/alignment: {site:#x}->{target:#x}")
    opcode = 0xEB000000 if link else 0xEA000000
    return struct.pack("<I", opcode | ((displacement >> 2) & 0x00FFFFFF))


def verify_second_region_registry() -> None:
    free_path = REPO / "baselines" / "DISPLAY" / "V0110" / "free-regions.json"
    claims_path = REPO / "registry" / "DISPLAY" / "V0110" / "claims.json"
    start, end = 0x6052C670, 0x6052F14A
    free = json.loads(free_path.read_text(encoding="utf-8"))
    covered = any(
        int(zone["start"], 16) <= start and int(zone["end"], 16) >= end
        for zone in free.get("zones", [])
    )
    if not covered:
        raise SystemExit(f"Second code range {start:#x}-{end:#x} is not registered free")
    claims = json.loads(claims_path.read_text(encoding="utf-8"))
    for claim in claims.get("claims", []):
        claim_start = int(claim["start"], 16)
        claim_end = int(claim["end"], 16)
        if claim_start < end and start < claim_end:
            # DECISIONS.md D1: ft8-cw-rx is mutually exclusive with both approved R13
            # baselines (v2-dev and EN SQ9PD V35 contain no ft8-cw-rx), so its claim on
            # FILL-PIXELS is exempt. Any other overlapping claim still aborts the build.
            if claim.get("patch") == "ft8-cw-rx":
                print("ft8-cw-rx claim exempt by DECISIONS.md D1 "
                      f"({claim['start']}-{claim['end']}); baseline excludes ft8-cw-rx")
                continue
            raise SystemExit(
                f"Second code range conflicts with {claim.get('patch')} claim "
                f"{claim['start']}-{claim['end']}"
            )


def verify_patch_point_registry() -> None:
    site = UART_RX_E9_SITE
    end = site + 4
    claims_path = REPO / "registry" / "DISPLAY" / "V0110" / "claims.json"
    claims = json.loads(claims_path.read_text(encoding="utf-8")).get("claims", [])
    registered = [row for row in claims if row.get("patch") == "usb-file-bridge-e9-rx"]
    if len(registered) != 1 or int(registered[0]["start"], 16) != site or \
            int(registered[0]["end"], 16) != end:
        raise SystemExit(f"E9 RX patch point {site:#010x}-{end:#010x} is not exactly registered")
    for row in claims:
        claim_start = int(row["start"], 16)
        claim_end = int(row["end"], 16)
        if claim_start < end and site < claim_end and row is not registered[0]:
            raise SystemExit(f"E9 RX patch point overlaps {row.get('patch')} claim")

    protected = json.loads(PROTECTED.read_text(encoding="utf-8"))
    for row in protected["regions"]:
        region_start = int(row["start"], 16)
        region_end = int(row["end"], 16)
        if region_start < end and site < region_end:
            raise SystemExit(f"E9 RX patch point intersects protected region {row['start']}-{row['end']}")
    print(f"Registered E9 RX patch point {site:#010x}-{end:#010x}; protected regions remain unchanged")


def verify_protected(stock_payload: bytes, cand_payload: bytes) -> list[dict[str, object]]:
    protected = json.loads(PROTECTED.read_text(encoding="utf-8"))
    checked = []
    assert stock_payload[:0x2B40] == cand_payload[:0x2B40], "First 0x2B40 bytes modified!"
    for row in protected["regions"]:
        start, end = int(row["start"], 16), int(row["end"], 16)
        lo, hi = start - IMAGE_BASE, end - IMAGE_BASE
        if lo < 0 or hi > len(stock_payload) or stock_payload[lo:hi] != cand_payload[lo:hi]:
            raise ValueError(f"Protected region changed: {start:#010x}-{end:#010x}")
        checked.append({
            "start": row["start"],
            "end_exclusive": row["end"],
            "safety": row.get("safety"),
            "what": row["what"],
            "unchanged": True,
        })
    return checked


def make_ios_icons() -> dict[str, Path]:
    """Render supersampled 256x256 -> 64x64 iOS-style icons for all 7 built FXA apps."""
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    (APPS_DIR / "icons").mkdir(parents=True, exist_ok=True)
    resampling = getattr(Image, "Resampling", Image).LANCZOS
    out: dict[str, Path] = {}

    # 1. FREQHUD: teal-blue dial & needle
    im1 = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    px1 = im1.load()
    for y in range(256):
        t = y / 255.0
        c = (int(12 + 18 * t), int(112 - 48 * t), int(168 - 44 * t), 255)
        for x in range(256):
            px1[x, y] = c
    d1 = ImageDraw.Draw(im1)
    d1.arc((40, 56, 216, 232), start=195, end=345, fill=(90, 245, 160, 255), width=20)
    d1.arc((40, 56, 216, 232), start=295, end=345, fill=(255, 115, 65, 255), width=20)
    d1.line((128, 178, 186, 94), fill=(255, 242, 120, 255), width=14)
    d1.ellipse((110, 160, 146, 196), fill=(255, 255, 255, 255))
    d1.rounded_rectangle((62, 198, 194, 224), radius=10, fill=(255, 255, 255, 52))
    out["FREQHUD.FXA"] = ICONS_DIR / "freqhud_icon.png"
    im1.resize((64, 64), resampling).save(out["FREQHUD.FXA"])

    # 2. VFPBENCH: deep violet orbs
    im2 = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    px2 = im2.load()
    for y in range(256):
        t = y / 255.0
        c = (int(78 - 34 * t), int(52 - 18 * t), int(186 - 56 * t), 255)
        for x in range(256):
            px2[x, y] = c
    d2 = ImageDraw.Draw(im2)
    d2.ellipse((42, 48, 134, 140), fill=(64, 238, 255, 240))
    d2.ellipse((118, 40, 208, 130), fill=(255, 176, 52, 240))
    d2.ellipse((84, 106, 178, 200), fill=(96, 248, 148, 245))
    d2.rounded_rectangle((46, 202, 210, 224), radius=10, fill=(255, 255, 255, 190))
    out["VFPBENCH.FXA"] = ICONS_DIR / "vfpbench_icon.png"
    im2.resize((64, 64), resampling).save(out["VFPBENCH.FXA"])

    # 3. SYSINFO: indigo-slate chip + telemetry bars
    im3 = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    px3 = im3.load()
    for y in range(256):
        t = y / 255.0
        c = (int(22 + 12 * t), int(46 + 18 * (1 - t)), int(112 + 40 * (1 - t)), 255)
        for x in range(256):
            px3[x, y] = c
    d3 = ImageDraw.Draw(im3)
    for k in range(4):
        pin = 74 + k * 34
        d3.rectangle((pin, 38, pin + 12, 64), fill=(150, 220, 255, 230))
        d3.rectangle((pin, 192, pin + 12, 218), fill=(150, 220, 255, 230))
        d3.rectangle((38, pin, 64, pin + 12), fill=(150, 220, 255, 230))
        d3.rectangle((192, pin, 218, pin + 12), fill=(150, 220, 255, 230))
    d3.rounded_rectangle((60, 60, 196, 196), radius=24, fill=(28, 84, 150, 255), outline=(120, 240, 255, 255), width=8)
    d3.rectangle((86, 136, 108, 174), fill=(90, 255, 170, 255))
    d3.rectangle((117, 108, 139, 174), fill=(255, 224, 90, 255))
    d3.rectangle((148, 88, 170, 174), fill=(90, 225, 255, 255))
    out["SYSINFO.FXA"] = ICONS_DIR / "sysinfo_icon.png"
    s3 = im3.resize((64, 64), resampling)
    s3.save(out["SYSINFO.FXA"])
    s3.save(APPS_DIR / "sysinfo_icon.png")

    # 4. CUBE3D: exact 3D torus icon matching test_3d_apps.py
    im4 = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    px4 = im4.load()
    for y in range(256):
        t = y / 255.0
        c = (int(28 + 38 * t), int(22 + 24 * t), int(96 + 74 * (1 - t)), 255)
        for x in range(256):
            px4[x, y] = c
    d4 = ImageDraw.Draw(im4)
    d4.ellipse((40, 56, 216, 204), outline=(45, 225, 255, 255), width=28)
    d4.arc((40, 56, 216, 204), start=200, end=350, fill=(255, 210, 95, 255), width=18)
    d4.ellipse((174, 42, 198, 66), fill=(255, 255, 255, 240))
    d4.ellipse((54, 178, 72, 196), fill=(120, 255, 200, 230))
    out["CUBE3D.FXA"] = ICONS_DIR / "cube3d_icon.png"
    s4 = im4.resize((64, 64), resampling)
    s4.save(out["CUBE3D.FXA"])
    s4.save(APPS_DIR / "icons" / "cube3d_icon.png")

    # 6. DMRDIAG: emerald-teal gradient + digital burst frame + sync badge
    im6 = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    px6 = im6.load()
    for y in range(256):
        t = y / 255.0
        c = (int(12 + 12 * t), int(96 - 30 * t), int(92 + 44 * (1 - t)), 255)
        for x in range(256):
            px6[x, y] = c
    d6 = ImageDraw.Draw(im6)
    d6.rounded_rectangle((36, 52, 220, 198), radius=24, fill=(14, 48, 56, 220), outline=(92, 248, 188, 255), width=6)
    pts6 = [(52, 126), (78, 126), (78, 86), (104, 86), (104, 162), (128, 162), (128, 92), (154, 92), (154, 152), (178, 152), (178, 126), (204, 126)]
    d6.line(pts6, fill=(102, 255, 178, 255), width=12)
    d6.ellipse((162, 162, 218, 218), fill=(48, 212, 120, 255), outline=(255, 255, 255, 255), width=5)
    d6.line([(176, 190), (188, 202), (206, 178)], fill=(255, 255, 255, 255), width=8)
    out["DMRDIAG.FXA"] = ICONS_DIR / "dmrdiag_icon.png"
    s6 = im6.resize((64, 64), resampling)
    s6.save(out["DMRDIAG.FXA"])
    (TMP_BUILD / "dmrdiag").mkdir(parents=True, exist_ok=True)
    s6.save(TMP_BUILD / "dmrdiag" / "dmrdiag_icon.png")
    (TMP / "tmp" / "dmrdiag").mkdir(parents=True, exist_ok=True)
    s6.save(TMP / "tmp" / "dmrdiag" / "dmrdiag_icon.png")

    # 7. AUDIOCAP: deep ocean-cyan gradient + AF waveform + FFT bars
    im7 = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    px7 = im7.load()
    for y in range(256):
        t = y / 255.0
        c = (int(14 + 20 * t), int(78 + 42 * (1 - t)), int(142 - 28 * t), 255)
        for x in range(256):
            px7[x, y] = c
    d7 = ImageDraw.Draw(im7)
    d7.rounded_rectangle((36, 44, 220, 140), radius=18, fill=(10, 34, 62, 220), outline=(96, 228, 255, 240), width=5)
    d7.line([(48, 92), (72, 62), (96, 124), (120, 56), (144, 128), (168, 68), (192, 112), (208, 92)], fill=(90, 255, 168, 255), width=11)
    bar_hs = [38, 62, 48, 72, 34, 56, 42]
    for idx, bh in enumerate(bar_hs):
        bx = 52 + idx * 23
        col = (255, 182, 64, 255) if bh >= 60 else (80, 224, 255, 255)
        d7.rounded_rectangle((bx, 220 - bh, bx + 15, 220), radius=4, fill=col)
    out["AUDIOCAP.FXA"] = ICONS_DIR / "audiocap_icon.png"
    s7 = im7.resize((64, 64), resampling)
    s7.save(out["AUDIOCAP.FXA"])
    (TMP_BUILD / "audiocap_test").mkdir(parents=True, exist_ok=True)
    s7.save(TMP_BUILD / "audiocap_test" / "audiocap_icon.png")

    return out


def compile_v3_runtime_module(output: Path) -> dict[str, object]:
    """Build the fixed-address v3 runtime and package its complete-file CRC."""
    c_obj = TMP_BUILD / "fsx_v3_module.o"
    font_obj = TMP_BUILD / "fsx_v3_font.o"
    shell_obj = TMP_BUILD / "fsx_shell.o"
    vfp_obj = TMP_BUILD / "fsx_vfp_mod.o"
    fsu_sha_obj = TMP_BUILD / "fsu_sha256.o"
    fsu_core_obj = TMP_BUILD / "fsu_service_core.o"
    fsu_host_obj = TMP_BUILD / "fsu_host.o"
    asm_obj = TMP_BUILD / "fsx_v3_task.o"
    elf_path = TMP_BUILD / "fsx_v3_module.elf"
    common_flags = [
        "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
        "-Wall", "-Wextra", "-Werror", "-ffunction-sections", "-fdata-sections",
        "-fno-builtin", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
    ]
    outliner = ["-mllvm", "-enable-machine-outliner=always"]
    # Keep glyph-cache hot paths out of machine outlining; preserve module, shell, and VFP codegen.
    run(*common_flags, "-mfloat-abi=soft", "-Oz", *outliner,
        "-I", PLUGIN_DIR, "-c", HERE / "fsx_v3_module.c", "-o", c_obj)
    verify_soft_float_elf(c_obj)
    run(*common_flags, "-mfloat-abi=soft", "-Oz", *outliner,
        "-c", HERE / "fsu_sha256.c", "-o", fsu_sha_obj)
    verify_soft_float_elf(fsu_sha_obj)
    run(*common_flags, "-mfloat-abi=soft", "-Oz", *outliner,
        "-c", HERE / "fsu_service_core.c", "-o", fsu_core_obj)
    verify_soft_float_elf(fsu_core_obj)
    run(*common_flags, "-mfloat-abi=soft", "-Oz", *outliner,
        "-I", PLUGIN_DIR, "-I", HERE, "-c", HERE / "fsu_host.c", "-o", fsu_host_obj)
    verify_soft_float_elf(fsu_host_obj)
    run(*common_flags, "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os",
        "-I", HERE, "-c", HERE / "fsx_v3_font.c", "-o", font_obj)
    run(*common_flags, "-mfloat-abi=soft", "-Oz", *outliner,
        "-Wno-unused-function", "-Wno-unused-const-variable",
        f'-DFSX_BUILD_DATE="{resolve_build_date()}"',
        "-I", HERE, "-I", TEMP_ROOT, "-c", HERE / "fsx_shell.c", "-o", shell_obj)
    run(*common_flags, "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Oz", *outliner,
        "-Wno-unused-function", "-I", HERE, "-c", HERE / "fsx_vfp.c", "-o", vfp_obj)
    run("clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-marm",
        "-mfloat-abi=softfp", "-mfpu=neon", "-c", HERE / "fsx_v3_task.S",
        "-o", asm_obj)
    run("ld.lld", "-T", HERE / "fsx_v3_module.ld", "--gc-sections", "--icf=all", "--no-undefined",
        f"-Map={TMP_BUILD / 'fsx_v3_module.map'}",
        asm_obj, c_obj, font_obj, shell_obj, vfp_obj,
        fsu_sha_obj, fsu_core_obj, fsu_host_obj, "-o", elf_path)
    return fsx_v3_pack.pack_module(elf_path, output)


def compile_v3_demo(output: Path) -> dict[str, object]:
    obj = TMP_BUILD / "demo3.o"
    elf_path = TMP_BUILD / "demo3.elf"
    run("clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
        "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os", "-Wall", "-Wextra", "-Werror",
        "-ffunction-sections", "-fdata-sections", "-fno-builtin",
        "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
        "-c", PLUGIN_DIR / "demo3.c", "-o", obj)
    run("ld.lld", "-T", HERE / "demo_v3.ld", "--gc-sections", "--no-undefined",
        f"-Map={TMP_BUILD / 'demo3.map'}", obj, "-o", elf_path)
    return fsx_v3_pack.pack_app(
        elf_path, output, name_zh="FSX v3 示例", name_en="FSX v3 Demo",
        summary_zh="双语界面、受管任务与截图示例",
        summary_en="Bilingual UI, owned task, and screenshot demo",
    )


def compile_v3_compat_app(source_name: str, stem: str, output: Path, *,
                          name_zh: str, name_en: str,
                          summary_zh: str, summary_en: str,
                          icon_path: Path | None, float_abi: str = "softfp",
                          opt: str = "-Os") -> dict[str, object]:
    """Package a migrated app as FXV3 while preserving its existing UI/render loop."""
    source_obj = TMP_BUILD / f"{stem}_v3_body.o"
    bridge_obj = TMP_BUILD / f"{stem}_v3_bridge.o"
    elf_path = TMP_BUILD / f"{stem}_v3.elf"
    flags = ["clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
             f"-mfloat-abi={float_abi}", "-mfpu=vfpv3-d16", opt, "-Wall", "-Wextra",
             "-Werror", "-ffunction-sections", "-fdata-sections", "-fno-builtin",
             "-fno-unwind-tables", "-fno-asynchronous-unwind-tables", "-I", PLUGIN_DIR,
             "-I", HERE]
    run(*flags, "-c", PLUGIN_DIR / source_name, "-o", source_obj)
    run(*flags, "-c", PLUGIN_DIR / "v3_legacy_bridge.c", "-o", bridge_obj)
    run("ld.lld", "-T", HERE / "demo_v3.ld", "--gc-sections", "--no-undefined",
        f"-Map={TMP_BUILD / (stem + '_v3.map')}", source_obj, bridge_obj, "-o", elf_path)
    meta = fsx_v3_pack.pack_app(
        elf_path, output, name_zh=name_zh, name_en=name_en,
        summary_zh=summary_zh, summary_en=summary_en, icon_path=icon_path)
    shutil.copy2(elf_path, TMP / f"{stem}.elf")
    return meta


def verify_soft_float_elf(elf_path: Path) -> None:
    from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, Cs
    md_th = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    md_arm = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    elf = Elf32(elf_path)
    # Collect ELF mapping symbols ($t, $a, $d) per section index so constant pools ($d) are skipped.
    maps: dict[int, list[tuple[int, str]]] = {}
    for sec in elf.sections:
        if sec["type"] != 2:
            continue
        strings = elf._section_bytes(elf.sections[sec["link"]])
        raw = elf._section_bytes(sec)
        for off in range(0, len(raw), 16):
            name_off, val, _sz, _info, _oth, shndx = struct.unpack_from("<IIIBBH", raw, off)
            if not name_off:
                continue
            name = elf._string(strings, name_off)
            if name in ("$t", "$a", "$d") or name.startswith(("$t.", "$a.", "$d.")):
                maps.setdefault(shndx, []).append((val, name[:2]))
    for shndx, sh in enumerate(elf.sections):
        if not ((sh["name"].startswith(".text") or sh["name"].startswith(".second_code")) and sh["size"] > 0):
            continue
        code_bytes = elf._section_bytes(sh)
        sec_map = sorted(maps.get(shndx, [(sh["addr"], "$t")]))
        for idx, (start_v, tag) in enumerate(sec_map):
            if tag == "$d":
                continue
            rel_s = start_v - sh["addr"]
            rel_e = (sec_map[idx + 1][0] - sh["addr"]) if idx + 1 < len(sec_map) else sh["size"]
            if rel_e <= rel_s:
                continue
            md = md_arm if tag == "$a" else md_th
            for insn in md.disasm(code_bytes[rel_s:rel_e], start_v):
                mn = insn.mnemonic.lower()
                if mn.startswith(("v", "fld", "fst", "fmrx", "fmxr")):
                    raise ValueError(
                        f"FORBIDDEN VFP/NEON insn {insn.mnemonic} {insn.op_str} at "
                        f"{insn.address:#x} in {elf_path.name} ({sh['name']})"
                    )


def compile_fsx_r9(v3_module_crc: int, font_service_offset: int,
                   shell_service_offset: int) -> Path:
    swap_lean = os.environ.get("FSX_SWAP_LEAN", "1")
    if swap_lean not in ("0", "1"):
        raise ValueError("FSX_SWAP_LEAN must be 0 or 1")
    TMP.mkdir(parents=True, exist_ok=True)
    hooks = TMP / "hooks.o"
    vfp = TMP / "vfp.o"
    fsx_o = TMP / "fsx-r9.o"
    tx_o = TMP / "fsx_tx.o"
    elf_path = TMP / "fsx-r9.elf"

    caption_flags: list[object] = []
    if BUILD_LANG == "en":
        font_payload, font_info = unpack_sfl(ZH_BASELINE_SFL.read_bytes())
        assert font_info["crc_matches"]
        (TMP / "boot_caption.inc").write_text(startup_caption.english_include(
            font_payload, startup_caption.firmware_version(HERE / "fsx_shell.c")), encoding="ascii")
        caption_flags = ["-DFSX_BOOT_CAPTION", "-I", TMP]
    run("clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-marm",
        "-mfloat-abi=soft", *caption_flags, "-c", HERE / "hooks.S", "-o", hooks)
    run("clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-marm",
        "-mfloat-abi=soft", "-c", HERE / "vfp.S", "-o", vfp)
    lang_value = 1 if BUILD_LANG == "zh" else 2
    common_c_flags = [
        "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
        "-mfloat-abi=soft", "-Oz", "-Wall", "-Wextra", "-Werror",
        "-fomit-frame-pointer", "-mllvm", "-enable-machine-outliner=always",
        "-Wno-unused-function", "-Wno-unused-const-variable",
        "-ffunction-sections", "-fdata-sections", "-fno-builtin",
        "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
    ]
    run(*common_c_flags,
        "-DFSX_DLY_TSK=0x604797C8", f"-DFSX_LANG={lang_value}",
        f"-DFSX_SWAP_LEAN={swap_lean}",
        f"-DFSX_V3_MODULE_FILE_CRC=0x{v3_module_crc:08X}u",
        f"-DFSX_V3_FONT_SERVICE_OFFSET=0x{font_service_offset:08X}u",
        f"-DFSX_V3_SHELL_SERVICE_OFFSET=0x{shell_service_offset:08X}u",
        f'-DFSX_BUILD_DATE="{resolve_build_date()}"',
        "-c", HERE / "fsx.c", "-o", fsx_o)
    run(*common_c_flags, "-I", HERE, "-c", HERE / "fsx_tx.c", "-o", tx_o)
    verify_soft_float_elf(tx_o)
    verify_soft_float_elf(fsx_o)
    run("ld.lld", "-T", HERE / "linker.ld", "--gc-sections", "--icf=all",
        "-u", "verify_v3_module_file",
        *(("-u", "fsx_boot_caption_hook") if BUILD_LANG == "en" else ()),
        "--no-undefined", f"-Map={TMP / 'fsx-r9.map'}",
        hooks, vfp, fsx_o, tx_o, "-o", elf_path)
    elf = Elf32(elf_path)
    symbols = elf.symbols()
    payload_addr, payload = elf.section(".stub_payload")
    crc_addr = symbols["fsx_v3_expected_module_crc"] & ~1
    crc_offset = crc_addr - payload_addr
    if crc_offset < 0 or crc_offset + 4 > len(payload) or \
       struct.unpack_from("<I", payload, crc_offset)[0] != v3_module_crc:
        raise ValueError("SFL payload does not embed the complete v3 runtime-module CRC")
    return elf_path


def main() -> None:
    global BUILD_LANG, TMP, TEMP_ROOT, TMP_BUILD, ABOUT_HEADER, SD_ROOT, SD_FTX, SD_APP, SD_UI, APPS_DIR, ICONS_DIR
    parser = argparse.ArgumentParser(description="Build an FSX-R13 DISPLAY SFL and SD package")
    parser.add_argument("--lang", choices=("zh", "en"), default=BUILD_LANG)
    parser.add_argument("--output-dir", type=Path, default=TMP)
    args = parser.parse_args()
    BUILD_LANG = args.lang
    TMP = args.output_dir.resolve()
    os.environ["FSX_OUTPUT_DIR"] = str(TMP)
    TEMP_ROOT = Path(os.environ.get("FSX_TMP_BUILD_ROOT", WORK.parent / "tmp")).resolve()
    SD_ROOT = TMP / "SD"
    SD_FTX = SD_ROOT / "FTX-1"
    SD_APP = SD_FTX / "APP"
    SD_UI = SD_APP / "UI"
    APPS_DIR = TMP / "apps"
    ICONS_DIR = TMP / "icons"
    ABOUT_HEADER = TEMP_ROOT / "about_data.h"
    TMP_BUILD = TEMP_ROOT / f"build-{BUILD_LANG}"
    os.environ["TMPDIR"] = str(TEMP_ROOT)
    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    TMP_BUILD.mkdir(parents=True, exist_ok=True)
    verify_second_region_registry()
    verify_patch_point_registry()
    TMP.mkdir(parents=True, exist_ok=True)
    if SD_ROOT.exists():
        shutil.rmtree(SD_ROOT)
    SD_APP.mkdir(parents=True, exist_ok=True)
    SD_UI.mkdir(parents=True, exist_ok=True)
    APPS_DIR.mkdir(parents=True, exist_ok=True)
    for stale in APPS_DIR.glob("*.FXA"):
        stale.unlink()

    run(sys.executable, ABOUT_DIR / "gen_about.py", "--source-dir", ABOUT_DIR,
        "--output", ABOUT_HEADER)

    # 1. Generate icons, built-in ASCII fallback, and paged 4-bit AA FONT.FXF
    icons = make_ios_icons()
    fxf_path = SD_UI / "FONT.FXF"
    reuse_fxf = os.environ.get("FSX_REUSE_FONT_FXF", "").strip()
    if reuse_fxf:
        shutil.copy2(Path(reuse_fxf).expanduser().resolve(), fxf_path)
        fxf_meta = {"reused_from": reuse_fxf, "size": fxf_path.stat().st_size}
    else:
        try:
            default_font_codepoints = make_ftx1font.charset_codepoints("default")
            source_font_codepoints = make_ftx1font.collect_source_codepoint_sources(WORK)
            font_codepoints = default_font_codepoints | set(source_font_codepoints)
            fxf_meta = make_ftx1font.build_font(
                fxf_path, font_codepoints, default_codepoints=default_font_codepoints,
                required_sources=source_font_codepoints)
        except (FileNotFoundError, RuntimeError, SystemExit) as exc:
            fallback_fxf = WORK / "release" / BUILD_LANG / "FTX-1" / "APP" / "UI" / "FONT.FXF"
            if not fallback_fxf.is_file():
                fallback_fxf = WORK / "release" / "zh" / "FTX-1" / "APP" / "UI" / "FONT.FXF"
            if not fallback_fxf.is_file():
                raise
            print(f"Font generator unavailable ({exc}); reusing prebuilt {fallback_fxf}")
            shutil.copy2(fallback_fxf, fxf_path)
            fxf_meta = {"reused_from": str(fallback_fxf), "size": fxf_path.stat().st_size}
    run(sys.executable, HERE / "check_font_coverage.py", fxf_path)
    fxf_meta["sha256"] = sha256(fxf_path.read_bytes())

    # Animation data is generated from simulator-rendered frames and contains no code.
    sd_items: dict[str, dict[str, object]] = {}
    anim_tool = WORK / "tools" / "make_ftx1anim.py"
    for anim_name in ("ENTER.ftx1on", "EXIT.ftx1off"):
        anim_source = WORK / "samples" / anim_name
        run(sys.executable, anim_tool, "check", anim_source)
        anim_path = SD_UI / anim_name
        shutil.copy2(anim_source, anim_path)
        sd_items[f"UI/{anim_name}"] = {
            "path": str(anim_path), "size": anim_path.stat().st_size,
            "sha256": sha256(anim_path.read_bytes()), "source": str(anim_source),
        }

    # Stages 1-2 package legacy UI bodies behind an app-local adapter populated
    # only from the v3 context. CUBE3D retains its cacheable-canvas frame loop.
    v3_migrations = (
        ("demo_fxa.c", "demo", "DEMO.ftx1app", "双语示例", "Bilingual Demo",
         "双语界面与触摸返回示例", "Bilingual UI and touch-to-return demo", None, "softfp", "-Os"),
        ("cube3d_fxa.c", "cube3d", "CUBE3D.ftx1app", "CUBE3D：立体模型演示", "CUBE3D: 3D Model Demo",
         "缓存画布整帧渲染的 3D 模型", "3D models rendered on a cacheable canvas", icons["CUBE3D.FXA"], "hard", "-O2"),
        ("touchcal_fxa.c", "touchcal", "TOUCHCAL.ftx1app", "触摸校准", "Touch Calibration",
         "触摸信息与五点精度测试", "Touch status and five-point accuracy test", None, "softfp", "-Os"),
        ("vfpbench_fxa.c", "vfpbench", "VFPBENCH.ftx1app", "VFP 性能测试", "VFP Benchmark",
         "浮点运算与动画帧测试", "Floating point and animated frame benchmark", icons["VFPBENCH.FXA"], "softfp", "-Os"),
        ("freqhud_fxa.c", "freqhud", "FREQHUD.ftx1app", "频率仪表", "FREQHUD",
         "实时频率与信号强度表", "Live frequency and signal meter", icons["FREQHUD.FXA"], "softfp", "-Os"),
        ("sysinfo_fxa.c", "sysinfo", "SYSINFO.ftx1app", "系统信息", "SYSINFO",
         "系统、无线电与存储诊断", "System, radio, and storage diagnostics", icons["SYSINFO.FXA"], "softfp", "-Os"),
        ("audiocap_fxa.c", "audiocap", "AUDIOCAP.ftx1app", "音频采集", "AUDIOCAP",
         "接收音频采集与频谱分析", "Receive audio capture and spectrum analysis", icons["AUDIOCAP.FXA"], "softfp", "-Oz"),
        ("dmrdiag_fxa.c", "dmrdiag", "DMRDIAG.ftx1app", "DMR 同步诊断", "DMR Diagnostic",
         "DMR 请求文件批量诊断", "Batch DMR request diagnostics", icons["DMRDIAG.FXA"], "softfp", "-Os"),
    )
    for source_name, stem, package_name, name_zh, name_en, summary_zh, summary_en, icon_path, fabi, opt in v3_migrations:
        package_path = SD_APP / package_name
        meta = compile_v3_compat_app(
            source_name, stem, package_path, name_zh=name_zh, name_en=name_en,
            summary_zh=summary_zh, summary_en=summary_en, icon_path=icon_path,
            float_abi=fabi, opt=opt)
        shutil.copy2(package_path, APPS_DIR / package_name)
        meta["source"] = f"apps/{source_name} + apps/v3_legacy_bridge.c"
        meta["sha256"] = sha256(package_path.read_bytes())
        sd_items[package_name] = {
            "path": str(package_path), "size": package_path.stat().st_size,
            "sha256": meta["sha256"], "app": meta,
        }
        print(f"Migrated {package_name} to FXV3: {meta['file_size']} B, "
              f"code={meta['code_size']} B, BSS={meta['bss_size']} B")
    packaged_apps = list(SD_APP.glob("*.ftx1app"))
    assert len(packaged_apps) == 8, f"Expected 8 FXV3 SD applications, found {len(packaged_apps)}"
    # Keep the generated FTX1 file produced above. The tracked FONT.FXF is the
    # previous atlas and would silently replace the paged system font here.
    with fxf_path.open("rb") as font_file:
        assert font_file.read(4) == b"FTX1", "Generated system font was overwritten"
    sd_items["UI/FONT.FXF"] = {"path": str(SD_UI / "FONT.FXF"),
                                "size": (SD_UI / "FONT.FXF").stat().st_size,
                                "sha256": sha256((SD_UI / "FONT.FXF").read_bytes())}

    # The SFL embeds the complete-file CRC; put the matching runtime and demo
    # in the same SD package before compiling either language image.
    runtime_path = SD_UI / "FSX.ftx1sys"
    runtime_meta = compile_v3_runtime_module(runtime_path)
    runtime_meta["sha256"] = sha256(runtime_path.read_bytes())
    runtime_meta["source"] = "impl/fsx_v3_module.c + impl/fsx_v3_task.S"
    shutil.copy2(runtime_path, APPS_DIR / runtime_path.name)
    shutil.copy2(TMP_BUILD / "fsx_v3_module.elf", TMP / "fsx_v3_module.elf")
    sd_items["UI/FSX.ftx1sys"] = {
        "path": str(runtime_path), "size": runtime_path.stat().st_size,
        "sha256": runtime_meta["sha256"], "module": runtime_meta,
    }

    demo3_path = SD_APP / "DEMO3.ftx1app"
    demo3_meta = compile_v3_demo(demo3_path)
    demo3_meta["sha256"] = sha256(demo3_path.read_bytes())
    demo3_meta["source"] = "apps/demo3.c"
    shutil.copy2(demo3_path, APPS_DIR / demo3_path.name)
    sd_items[demo3_path.name] = {
        "path": str(demo3_path), "size": demo3_path.stat().st_size,
        "sha256": demo3_meta["sha256"], "app": demo3_meta,
    }
    print(f"Built v3 runtime: {runtime_meta['file_size']} B file, "
          f"{runtime_meta['image_size']} B image + {runtime_meta['bss_size']} B BSS; "
          f"CRC32={runtime_meta['file_crc32']}")
    print(f"Built {demo3_path.name}: {demo3_meta['file_size']} B, "
          f"code={demo3_meta['code_size']} B, BSS={demo3_meta['bss_size']} B")

    probe_dir = SD_APP / "PROBE"
    probe_dir.mkdir(parents=True, exist_ok=True)
    probe_env = ensure_zig_shims(TMP_BUILD / "shims")
    run(sys.executable, PLUGIN_DIR / "build_probe.py", env=probe_env)
    probe_built = TMP / "probe" / "PROBE.ftx1app"
    if not probe_built.is_file():
        raise FileNotFoundError(f"PROBE build did not produce {probe_built}")
    probe_path = SD_APP / "PROBE.ftx1app"
    shutil.copy2(probe_built, probe_path)
    shutil.copy2(probe_path, APPS_DIR / probe_path.name)
    sd_items[probe_path.name] = {
        "path": str(probe_path), "size": probe_path.stat().st_size,
        "sha256": sha256(probe_path.read_bytes()), "source": "apps/build_probe.py",
        "app": fsx_v3_pack.inspect_app(probe_path),
    }
    packaged_apps = list(SD_APP.glob("*.ftx1app"))
    assert len(packaged_apps) == 10, (
        f"Expected 8 migrated apps, DEMO3, and PROBE; found {len(packaged_apps)}")
    assert all(package.read_bytes()[:4] == b"FXV3" for package in packaged_apps), (
        "Every SD application must use the FXV3 container")

    # Test-only aliases contain FXV3 packages; no FXA1 package is generated.
    fixture_dir = TMP / "test-fixtures" / "APP"
    if fixture_dir.parent.exists():
        shutil.rmtree(fixture_dir.parent)
    fixture_dir.mkdir(parents=True, exist_ok=True)
    fixture_ui = fixture_dir / "UI"
    fixture_ui.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SD_UI / "FONT.FXF", fixture_ui / "FONT.FXF")
    shutil.copy2(SD_UI / "FSX.ftx1sys", fixture_ui / "FSX.ftx1sys")
    for anim_name in ("ENTER.ftx1on", "EXIT.ftx1off"):
        shutil.copy2(SD_UI / anim_name, fixture_ui / anim_name)
    for package in SD_APP.glob("*.ftx1app"):
        shutil.copy2(package, fixture_dir / f"{package.stem}.FXA")
        shutil.copy2(package, APPS_DIR / f"{package.stem}.FXA")

    # 3. Generate DMR sample packages (FTX-1/DMRREQ.BIN + FTX-1/DMRPK/9A0D001/*.PAK + FTX-1/SUMS.TXT)
    dmr_meta = gen_dmr_samples.generate_samples(SD_ROOT, run_id="9A0D001", positive_only=False)
    gen_dmr_samples.generate_samples(APPS_DIR / "dmr_samples", run_id="9A0D001", positive_only=False)
    print(f"Generated DMR samples into {SD_FTX}: RUN={dmr_meta['run_id']}, DMRREQ.BIN={dmr_meta['req_bytes']} B, {len(dmr_meta['packages'])} PAKs")

    # 4. Pre-allocate fixed-size SWAP.BIN for every region borrowed by plugins.
    swap_file_size = 0x004E2000  # Original 0x4DF000 file plus the 12 KiB cold-code reserve
    swap_regions = [
        {"name": "B1", "addr": "0x608C478C", "size": 0x00060000},
        {"name": "B0", "addr": "0x607E8B40", "size": 0x000C0000},
        {"name": "GR2_BACK", "addr": "dynamic(FB3/FB0)", "size": 0x000BB800},
        {"name": "GR2_FRONT", "addr": "dynamic(FB0/FB3)", "size": 0x000BB800},
        {"name": "FB2", "addr": "0x60177000", "size": 0x000BB800},
        {"name": "A_TAIL", "addr": "0x609EBE30", "size": 0x60A00000 - 0x609EBE30},
        {"name": "FB1", "addr": "0x600BB800", "size": 0x000BB800},
        {"name": "FB4", "addr": "0x602EE000", "size": 0x000BB800},
    ]
    swap_offset = SWAP_DATA_OFFSET
    for region in swap_regions:
        region["offset"] = swap_offset
        swap_offset += region["size"]
    swap_dst = SD_APP / "SWAP.BIN"
    swap_bytes = b"\x00" * swap_file_size
    swap_dst.write_bytes(swap_bytes)
    if swap_offset > swap_file_size:
        raise SystemExit(f"SWAP.BIN too small: need {swap_offset}, have {swap_file_size}")
    sd_items["SWAP.BIN"] = {
        "path": str(swap_dst),
        "size": swap_file_size,
        "min_required_bytes": swap_offset,
        "alignment": 4096,
        "sha256": sha256(swap_bytes),
        "regions": swap_regions,
    }
    print(f"Pre-allocated SWAP.BIN: {swap_file_size} B ({len(swap_regions)} regions, 4 KiB aligned)")
    shutil.copy2(swap_dst, fixture_dir / "SWAP.BIN")

    # 5. Load the exact language baseline and verify the reserved code window.
    if BUILD_LANG not in ("zh", "en"):
        raise SystemExit(f"Unsupported BUILD_LANG={BUILD_LANG}")
    baseline_sfl = ZH_BASELINE_SFL if BUILD_LANG == "zh" else EN_BASELINE_SFL
    baseline_sha = ZH_BASELINE_SHA256 if BUILD_LANG == "zh" else EN_BASELINE_SHA256
    baseline_raw = baseline_sfl.read_bytes()
    assert sha256(baseline_raw) == baseline_sha, f"Unexpected {BUILD_LANG} DISPLAY baseline hash"
    baseline_payload, baseline_info = unpack_sfl(baseline_raw)
    assert baseline_info["crc_matches"]
    cold_region_size = COLD_REGION_END - COLD_REGION_START
    cold_code_capacity = COLD_REGION_END - COLD_CODE_START
    cold_region_offset = COLD_REGION_START - IMAGE_BASE
    cold_region_baseline = baseline_payload[cold_region_offset:cold_region_offset + cold_region_size]
    assert len(cold_region_baseline) == cold_region_size and cold_region_baseline == b"\xFF" * cold_region_size, (
        "R13c cold-code image region must be all 0xFF in the baseline"
    )
    stock_payload, stock_info = unpack_sfl(BASELINE_STOCK.read_bytes())
    assert stock_info["crc_matches"]

    # 6. Compile FSX-R13
    module_crc = int(str(runtime_meta["file_crc32"]), 16)
    font_service_offset = int(runtime_meta["font_service_offset"])
    shell_service_offset = int(runtime_meta["shell_service_offset"])
    elf_path = compile_fsx_r9(module_crc, font_service_offset, shell_service_offset)
    elf = Elf32(elf_path)
    assert elf.e_machine == 40 and (elf.e_flags & 0x400) == 0
    symbols = elf.symbols()
    code_addr, code = elf.section(".stub_payload")
    second_code_addr, second_code = elf.section(".second_payload")
    ext_code_addr, ext_code = elf.section(".second_ext_payload")
    max_sz = MAX_CODE_END - TAIL[0]
    assert code_addr == TAIL[0] and code_addr + len(code) <= MAX_CODE_END, (
        f"FSX-R9 code/data {code_addr:#x}+{len(code):#x} exceeds {MAX_CODE_END:#x}"
    )
    code_free = max_sz - len(code)
    assert code_free >= 4096, f"FSX-R13c tail free space {code_free} B is below 4096 B"
    cold_code_free = cold_code_capacity - len(second_code)
    assert second_code_addr == COLD_CODE_START and cold_code_free >= COLD_CODE_MIN_FREE, (
        f"FSX cold code leaves only {cold_code_free} B; {COLD_CODE_MIN_FREE} B required"
    )
    assert ext_code_addr == A_TAIL_START and ext_code_addr + len(ext_code) <= A_TAIL_CANARY, (
        f"Temporary animation code {ext_code_addr:#x}+{len(ext_code):#x} overlaps A-tail guard"
    )
    cold_payload_size = len(second_code) + len(ext_code)
    assert cold_payload_size <= SWAP_DATA_OFFSET - COLD_PAYLOAD_OFFSET
    print(f"FSX-v3 .stub_payload: {len(code)} / {max_sz} B, free={max_sz - len(code)} B")
    print(f"FSX-v3 cold code: {len(second_code)} / {cold_code_capacity} B, free={cold_code_free} B; "
          f"A-tail extension={len(ext_code)} B; SWAP payload={cold_payload_size} B")

    # Keep the linked cold code in SWAP.BIN's reserved pre-region area. The SFL
    # keeps the original image bytes at COLD_REGION_START..COLD_REGION_END.
    cold_crc32 = zlib.crc32(second_code) & 0xFFFFFFFF
    cold_ext_crc32 = zlib.crc32(ext_code) & 0xFFFFFFFF
    code_image = bytearray(code)
    for name, value in (("cold_expected_size", len(second_code)),
                        ("cold_expected_crc", cold_crc32),
                        ("cold_expected_ext_size", len(ext_code)),
                        ("cold_expected_ext_crc", cold_ext_crc32)):
        address = symbols[name] & ~1
        offset = address - code_addr
        assert code_addr <= address and offset + 4 <= len(code_image), (
            f"{name} is outside the linked SFL code/data payload: {address:#010x}"
        )
        assert struct.unpack_from("<I", code_image, offset)[0] == 0, (
            f"{name} placeholder must be zero before SFL binding"
        )
        struct.pack_into("<I", code_image, offset, value)
    code = bytes(code_image)
    swap_blob = bytearray(swap_dst.read_bytes())
    meta = struct.pack("<6I", COLD_META_MAGIC, COLD_META_VERSION, len(second_code),
                       cold_crc32, len(ext_code), cold_ext_crc32)
    swap_blob[COLD_META_OFFSET:COLD_META_OFFSET + len(meta)] = meta
    swap_blob[COLD_PAYLOAD_OFFSET:COLD_PAYLOAD_OFFSET + len(second_code)] = second_code
    swap_blob[COLD_PAYLOAD_OFFSET + len(second_code):
              COLD_PAYLOAD_OFFSET + cold_payload_size] = ext_code
    swap_dst.write_bytes(swap_blob)
    shutil.copy2(swap_dst, fixture_dir / "SWAP.BIN")
    sd_items["SWAP.BIN"].update({
        "sha256": sha256(swap_blob),
        "cold_code": {
            "magic": "FCD1",
            "version": COLD_META_VERSION,
            "metadata_offset": COLD_META_OFFSET,
            "payload_offset": COLD_PAYLOAD_OFFSET,
            "size": len(second_code),
            "crc32": f"0x{cold_crc32:08X}",
            "ext_address": f"0x{ext_code_addr:08X}",
            "ext_size": len(ext_code),
            "ext_crc32": f"0x{cold_ext_crc32:08X}",
            "total_payload_size": cold_payload_size,
        },
    })
    print(f"Stored cold code in SWAP.BIN: {len(second_code)} B (CRC32={cold_crc32:08X})")

    for sym in ("fsx_sender_hook", "fsx_sender_original", "fsx_root_hook",
                "fsx_root_sleep_return_hook", "fsx_save_ctx_and_enter",
                "fsx_call_on_stack", "fsx_return_to_root", "fsx_touch_frame_hook",
                "fsx_entry", "fsx_enc_hook", "fsx_proto_claim_hook",
                "fsx_proto_tx_commit_hook", "fsx_enc_claim_hook",
                "fsx_enc_tx_commit_hook", "fsx_enc_drain_sem_fix",
                "fsx_func_cursor_hook",
                "fsx_enc_exchange_zero", "fsx_audiocap_hook",
                "fsx_dma_tx_source", "fsx_dma_tx_done", "fsx_uart_readback",
                "fsx_scope_hook", "fsx_vfp_irq_sw", "fsx_vfp_svc_sw", "fsx_vfp_ext_sw",
                "fsx_vfp_enable_asm", "fsx_fast_copy32"):
        assert (symbols[sym] & 1) == 0, f"{sym} must be A32"
    for sym in ("fsx_app_label_hook", "fsx_check_app_softkey", "fsx_key_event",
                "fsx_current_framebuffer", "fsx_framebuffer_failed",
                "fsx_root_wake_request", "fsx_observe_root_task",
                "fsx_audiocap_tap", "fsx_rx_ring_tap", "fsx_scope_capture",
                "fsx_radio_dma_source", "fsx_radio_dma_done",
                "fsx_on_uart_packet", "fsx_main"):
        assert (symbols[sym] & 1) == 1, f"{sym} must be Thumb"

    for forbidden in (0x60400004, 0x607C0092, 0x6040580C):
        assert struct.pack("<I", forbidden) not in code + second_code, (
            f"FORBIDDEN: {forbidden:#010x} found in FSX!"
        )
    tail_bytes = code + b"\xFF" * (TAIL[1] - TAIL[0] - len(code))
    assert not any(tok in tail_bytes for tok in (b"FT8", b"CW_DEC", b"6052C670"))

    # 7. Patch the selected DISPLAY baseline using recorded input bytes.
    tail_start_off = TAIL[0] - IMAGE_BASE
    tail_end_off = TAIL[1] - IMAGE_BASE
    if len(baseline_payload) < tail_start_off:
        raise ValueError("Baseline DISPLAY ends before the registered FSX code window")
    baseline_extended = bytearray(baseline_payload)
    if len(baseline_extended) < tail_end_off:
        baseline_extended.extend(b"\xFF" * (tail_end_off - len(baseline_extended)))
    baseline_tail = bytes(baseline_extended[tail_start_off:tail_end_off])
    image = bytearray(baseline_extended)
    writes: list[dict[str, object]] = []

    def put(addr: int, data: bytes, purpose: str, expected: bytes | None = None) -> None:
        off = addr - IMAGE_BASE
        old = bytes(image[off : off + len(data)])
        if expected is not None and old != expected:
            raise ValueError(f"Unexpected original bytes at {addr:#010x}: original SHA-256={sha256(old)}")
        image[off : off + len(data)] = data
        row = {
            "addr": f"0x{addr:08X}",
            "size": len(data),
            "orig_sha256": sha256(old),
            "new_sha256": sha256(data),
            "purpose": purpose,
        }
        if len(old) <= 32:
            row["orig_hex"] = old.hex(" ").upper()
        writes.append(row)

    if BUILD_LANG == "zh":
        expected = {
            SENDER_SITE: bytes.fromhex("c1 c1 0a ea"),
            ROOT_SITE: bytes.fromhex("49 fd 09 ea"),
            TOUCH_SEND_SITE: bytes.fromhex("18 7f 0a ea"),
            ROOT_SLEEP_RETURN_SITE: bytes.fromhex("5e fd 09 ea"),
            ENC_SEND_SITE: ENC_SEND_STOCK,
            PROTO_CLAIM_SITE: PROTO_CLAIM_STOCK,
            PROTO_COMMIT_SITE: PROTO_COMMIT_STOCK,
            ENC_CLAIM_SITE: ENC_CLAIM_STOCK,
            ENC_COMMIT_SITE: ENC_COMMIT_STOCK,
            ENC_DRAIN_SEM_SITE: ENC_DRAIN_SEM_STOCK,
            FUNC_CURSOR_SITE: FUNC_CURSOR_STOCK,
            AUDIOCAP_SITE: AUDIOCAP_STOCK,
            DMA_TX_SOURCE_SITE: DMA_TX_SOURCE_STOCK,
            DMA_TX_DONE_SITE: DMA_TX_DONE_STOCK,
            MAIN_STATUS_SITE: MAIN_STATUS_STOCK,
            SCOPE_CAPTURE_SITE: SCOPE_CAPTURE_STOCK,
            VFP_IRQ_SW_SITE: VFP_IRQ_SW_STOCK,
            VFP_SVC_SW_SITE: VFP_SVC_SW_STOCK,
            VFP_EXT_SW_SITE: VFP_EXT_SW_STOCK,
            LABEL_HOOK_SITE: bytes.fromhex("df f8 00 f0 ed 31 6c 60"),
            THUMB_GATE_SITE: bytes.fromhex("0e 2b"),
            FAT_REMOVE_DIR_SITE: FAT_REMOVE_DIR_STOCK,
            UART_RX_E9_SITE: UART_RX_E9_STOCK,
        }
    else:
        expected = {
            SENDER_SITE: bytes.fromhex("f0 40 2d e9"),
            ROOT_SITE: bytes.fromhex("2f b4 01 fa"),
            TOUCH_SEND_SITE: bytes.fromhex("68 c5 ff eb"),
            ROOT_SLEEP_RETURN_SITE: bytes.fromhex("94 02 9f e5"),
            ENC_SEND_SITE: ENC_SEND_STOCK,
            PROTO_CLAIM_SITE: PROTO_CLAIM_STOCK,
            PROTO_COMMIT_SITE: PROTO_COMMIT_STOCK,
            ENC_CLAIM_SITE: ENC_CLAIM_STOCK,
            ENC_COMMIT_SITE: ENC_COMMIT_STOCK,
            ENC_DRAIN_SEM_SITE: ENC_DRAIN_SEM_STOCK,
            FUNC_CURSOR_SITE: FUNC_CURSOR_STOCK,
            AUDIOCAP_SITE: AUDIOCAP_STOCK,
            DMA_TX_SOURCE_SITE: DMA_TX_SOURCE_STOCK,
            DMA_TX_DONE_SITE: DMA_TX_DONE_STOCK,
            MAIN_STATUS_SITE: MAIN_STATUS_STOCK,
            SCOPE_CAPTURE_SITE: SCOPE_CAPTURE_STOCK,
            VFP_IRQ_SW_SITE: VFP_IRQ_SW_STOCK,
            VFP_SVC_SW_SITE: VFP_SVC_SW_STOCK,
            VFP_EXT_SW_SITE: VFP_EXT_SW_STOCK,
            LABEL_HOOK_SITE: bytes.fromhex("bc f1 08 0f 03 d8 03 49"),
            THUMB_GATE_SITE: bytes.fromhex("09 2b"),
            FAT_REMOVE_DIR_SITE: FAT_REMOVE_DIR_STOCK,
            UART_RX_E9_SITE: UART_RX_E9_STOCK,
        }
    if len(expected) != FIXED_PATCH_SITE_COUNT:
        raise ValueError(f"Expected {FIXED_PATCH_SITE_COUNT} fixed patch sites, got {len(expected)}")
    for address, raw in expected.items():
        off = address - IMAGE_BASE
        if bytes(image[off:off + len(raw)]) != raw:
            raise ValueError(f"Baseline bytes mismatch at {address:#010x}")

    put(TAIL[0], tail_bytes, "FSX-R13 platform core", expected=baseline_tail)
    if image[cold_region_offset:cold_region_offset + cold_region_size] != cold_region_baseline:
        raise ValueError("FSX-R13c changed the original image resource region")
    for site, target, link, purpose in (
        (SENDER_SITE, symbols["fsx_sender_hook"], False, "A32 sender hook"),
        (ROOT_SITE, symbols["fsx_root_hook"], False, "A32 root hook"),
        (TOUCH_SEND_SITE, symbols["fsx_touch_frame_hook"], False, "A32 touch frame hook"),
        (ROOT_SLEEP_RETURN_SITE, symbols["fsx_root_sleep_return_hook"], False, "A32 root sleep-return hook"),
        (ENC_SEND_SITE, symbols["fsx_enc_hook"], False, "A32 encoder hook"),
        (PROTO_CLAIM_SITE, symbols["fsx_proto_claim_hook"], False, "A32 proto TX atomic claim hook"),
        (PROTO_COMMIT_SITE, symbols["fsx_proto_tx_commit_hook"], False, "A32 proto TX ACK-safe commit hook"),
        (ENC_CLAIM_SITE, symbols["fsx_enc_claim_hook"], False, "A32 encoder TX atomic claim hook"),
        (ENC_COMMIT_SITE, symbols["fsx_enc_tx_commit_hook"], False, "A32 encoder TX ACK-safe commit hook"),
        (ENC_DRAIN_SEM_SITE, symbols["fsx_enc_drain_sem_fix"], False, "A32 encoder drain semaphore leak fix"),
        (FUNC_CURSOR_SITE, symbols["fsx_func_cursor_hook"], True, "A32 FUNC cursor hook"),
        (AUDIOCAP_SITE, symbols["fsx_audiocap_hook"], True, "A32 audio capture hook"),
        (DMA_TX_SOURCE_SITE, symbols["fsx_dma_tx_source"], False, "A32 DMA TX source hook"),
        (DMA_TX_DONE_SITE, symbols["fsx_dma_tx_done"], False, "A32 DMA TX done hook"),
        (MAIN_STATUS_SITE, symbols["fsx_uart_readback"], True, "A32 MAIN UART readback hook"),
        (SCOPE_CAPTURE_SITE, symbols["fsx_scope_hook"], True, "A32 RSPI2 RF scope tap hook"),
        (VFP_IRQ_SW_SITE, symbols["fsx_vfp_irq_sw"], False, "A32 NORTi IRQ VFP switch hook"),
        (VFP_SVC_SW_SITE, symbols["fsx_vfp_svc_sw"], False, "A32 NORTi SVC VFP switch hook"),
        (VFP_EXT_SW_SITE, symbols["fsx_vfp_ext_sw"], False, "A32 NORTi EXT VFP switch hook"),
        (FAT_REMOVE_DIR_SITE, symbols["fsx_fat_remove_dir_hook"], False, "A32 FAT_REMOVE empty dir gate hook"),
        (UART_RX_E9_SITE, symbols["fsx_uart_rx_e9_hook"], False, "A32 UART RX 0xE9 frame hook"),
    ):
        put(site, branch_a32(site, target, link=link), purpose, expected[site])

    label_tramp = bytes.fromhex("dff800f0") + struct.pack("<I", symbols["fsx_app_label_hook"])
    put(LABEL_HOOK_SITE, label_tramp, "Thumb label hook", expected[LABEL_HOOK_SITE])
    put(THUMB_GATE_SITE, THUMB_GATE_PATCH, "BUTTON SETUP gate", expected[THUMB_GATE_SITE])
    version = startup_caption.firmware_version(HERE / "fsx_shell.c")
    caption = b""
    caption_addr = IMAGE_BASE + startup_caption.CAPTION_OFFSET
    if BUILD_LANG == "zh":
        caption = startup_caption.build_caption(baseline_payload, version)
        put(caption_addr, caption, "Boot-screen version caption (data only)")
    else:
        put(BOOT_LOGO_SITE, branch_a32(BOOT_LOGO_SITE, symbols["fsx_boot_caption_hook"], link=True),
            "A32 boot logo caption hook", BOOT_LOGO_STOCK)

    diff_ranges = []
    i = 0
    n = len(image)
    while i < n:
        if image[i] != baseline_extended[i]:
            start = i
            while i < n and image[i] != baseline_extended[i]:
                i += 1
            diff_ranges.append({
                "start": f"0x{IMAGE_BASE + start:08X}",
                "end_exclusive": f"0x{IMAGE_BASE + i:08X}",
                "size": i - start,
            })
        else:
            i += 1

    allowed = [(TAIL[0], TAIL[1])]
    allowed.extend((site, site + len(data)) for site, data in expected.items())
    allowed.append((caption_addr, caption_addr + len(caption)) if BUILD_LANG == "zh"
                   else (BOOT_LOGO_SITE, BOOT_LOGO_SITE + 4))
    for dr in diff_ranges:
        s, e = int(dr["start"], 16), int(dr["end_exclusive"], 16)
        assert any(as_ <= s and e <= ae for as_, ae in allowed), f"Unexpected diff vs {BUILD_LANG}: {dr}"

    prot_checked = verify_protected(stock_payload, bytes(image[: len(stock_payload)]))
    result_sfl = pack_sfl(baseline_raw[:576], bytes(image), str(baseline_info["tag"]))
    decoded, result_info = unpack_sfl(result_sfl)
    assert result_info["crc_matches"] and decoded == bytes(image) and len(decoded) <= 0xC00000
    assert decoded[cold_region_offset:cold_region_offset + cold_region_size] == cold_region_baseline

    out_sfl = TMP / "FTX-1_DISPLAY_V0110.SFL"
    out_sfl.write_bytes(result_sfl)
    sfl_hash = sha256(result_sfl)
    build_date = resolve_build_date()
    variant = f"FSX-{version}-{BUILD_LANG.upper()}"
    build_id_path = SD_UI / "BUILD.ID"
    build_id = f"{sfl_hash}\n{variant} {build_date}\n".encode("ascii")
    build_id_path.write_bytes(build_id)
    sd_items["APP/UI/BUILD.ID"] = {
        "path": str(build_id_path), "size": len(build_id), "sha256": sha256(build_id),
        "contains_sfl_sha256": sfl_hash,
        "variant": variant,
    }

    manifest = {
        "schema": "fsx-r13-display-v1",
        "variant": variant,
        "build_date": build_date,
        "language": BUILD_LANG,
        "baseline_path": str(baseline_sfl),
        "baseline_sha256": baseline_sha,
        "second_code_size": len(second_code),
        "second_code_capacity": cold_code_capacity,
        "second_code_free_bytes": cold_code_free,
        "second_code_min_free_bytes": COLD_CODE_MIN_FREE,
        "second_code_ext_size": len(ext_code),
        "second_code_total_payload_size": cold_payload_size,
        "cold_code": {
            "image_region": {"start": f"0x{COLD_REGION_START:08X}",
                              "end_exclusive": f"0x{COLD_REGION_END:08X}",
                              "baseline_and_output_all_ff": True},
            "sfl_expected_size": len(second_code),
            "sfl_expected_crc32": f"0x{cold_crc32:08X}",
            "free_bytes": cold_code_free,
            "minimum_free_bytes": COLD_CODE_MIN_FREE,
            "swap_metadata_offset": COLD_META_OFFSET,
            "swap_payload_offset": COLD_PAYLOAD_OFFSET,
            "swap_payload_size": len(second_code),
            "swap_payload_crc32": f"0x{cold_crc32:08X}",
            "swap_ext_payload_size": len(ext_code),
            "swap_ext_payload_crc32": f"0x{cold_ext_crc32:08X}",
            "swap_total_payload_size": cold_payload_size,
            "ext_runtime_address": f"0x{ext_code_addr:08X}",
        },
        "output": {
            "sfl": str(out_sfl),
            "sfl_sha256": sha256(result_sfl),
            "payload_sha256": sha256(decoded),
            "declared_crc": result_info["declared_crc"],
            "crc_matches": result_info["crc_matches"],
            "size": len(result_sfl),
            "payload_size": len(decoded),
        },
        "fsx_code_data_size": len(code),
        "fsx_code_max_size": max_sz,
        "fsx_code_free_bytes": code_free,
        "exact_diff_vs_v2_dev": diff_ranges,
        "font_atlas": fxf_meta,
        "v3": {
            "platform_version": "0x0003010A",
            "abi_version": "0x0301",
            "runtime_module": runtime_meta,
            "demo_app": demo3_meta,
            "module_slot_bytes": fsx_v3_pack.MODULE_SLOT_BYTES,
            "app_load_bytes_max": fsx_v3_pack.APP_MAX_BYTES,
        },
        "sd_payloads": sd_items,
        "dmr_samples": dmr_meta,
        "writes": writes,
        "protected_regions": prot_checked,
    }
    (TMP / "FSX-R9-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Built DISPLAY SFL: {out_sfl} (sha256={manifest['output']['sfl_sha256']})")


if __name__ == "__main__":
    main()

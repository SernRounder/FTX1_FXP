#!/usr/bin/env python3
"""Full 60-test Unicorn verification suite for FSX-R9 (38 R8 regressions + 15 Wave 1 + 7 Wave 3 tests).

Uses REAL stock TOUCH_GET (0x604040E0) enum protocol + stock TOUCH_CAL (0x60404C60):
  0 = IDLE (0, 0), 2 = PRESS/DOWN (x, y), 3/4 = HOLD/MOVE (x, y), 1/5/6 = RELEASE/UP.
"""
from __future__ import annotations

import copy
import gc
import hashlib
import json
import os
import pickle
import struct
import subprocess
import sys
import unittest
import zlib
from pathlib import Path

import numpy as np
from PIL import Image
from unicorn import (
    UcError, UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_INVALID, UC_HOOK_MEM_WRITE,
    UC_MODE_ARM, UC_PROT_ALL, Uc,
)
from unicorn.arm_const import (
    UC_ARM_REG_C1_C0_2, UC_ARM_REG_CPSR, UC_ARM_REG_FPEXC, UC_ARM_REG_LR,
    UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
    UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP,
    UC_CPU_ARM_CORTEX_A9,
)

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
OUT = Path(os.environ.get("FSX_TEST_OUT", str(WORK / "out"))).resolve()
TMP = OUT
SD_APP = OUT / "test-fixtures" / "APP"
PNG_DIR = OUT / "renders"
# Launcher geometry: five 160 px columns, two 188 px rows, 104 px icons under a 64 px title bar.
DESK_ICON = 104
DESK_BAR = 64


def desk_icon_xy(slot: int) -> tuple[int, int]:
    return 28 + (slot % 5) * 160, 80 + (slot // 5) * 188
PNG_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(WORK / "tools"))
from elf32 import Elf32  # noqa: E402
from fxa_pack import inspect_fxa  # noqa: E402
from make_ftx1anim import (  # noqa: E402
    COMP_LZ4 as ANIM_COMP_LZ4, FRAME_HEADER_SIZE as ANIM_FRAME_HEADER_SIZE,
    HEADER as ANIM_HEADER, HEADER_SIZE as ANIM_HEADER_SIZE, MAGIC as ANIM_MAGIC,
    MAX_FILE_BYTES as ANIM_MAX_FILE_BYTES, VERSION as ANIM_VERSION,
    inspect_file as inspect_animation,
)
from sfl_tool import unpack_sfl  # noqa: E402
from v3_test_support import (  # noqa: E402
    build_inline_v3_pkg,
    install_v3_rom_stubs,
    load_desktop_snapshot,
    resolve_stock_display_sfl,
    resolve_zh_baseline_sfl,
    store_desktop_snapshot,
)

DISP_SFL = OUT / "FTX-1_DISPLAY_V0110.SFL"
FSX_ELF = OUT / "fsx-r9.elf"
FSX_MAP = OUT / "fsx-r9.map"
BASELINE_SFL = resolve_stock_display_sfl(WORK)
V2_DEV_DISP_SFL = resolve_zh_baseline_sfl(WORK)
V17_DISP_SFL = Path(os.environ["FSX_V17_DISPLAY_SFL"]) if os.environ.get("FSX_V17_DISPLAY_SFL") else V2_DEV_DISP_SFL
R8_SD_APP = Path(os.environ["FSX_R8_SD_APP"]) if os.environ.get("FSX_R8_SD_APP") else None
D1_RAM_607A9800 = Path(os.environ["FSX_D1_RAM_DUMP"]) if os.environ.get("FSX_D1_RAM_DUMP") else None
_DESKTOP_SNAPSHOT_CODE_HASH = hashlib.sha256(
    Path(__file__).read_bytes() + (HERE / "v3_test_support.py").read_bytes()
).digest()
_DESKTOP_SNAPSHOT_ENV_KEYS = (
    "FSX_SWAP_LEAN", "FSX_TEST_TIER", "FSX_D1_RAM_DUMP", "FSX_R8_SD_APP",
    "FSX_STOCK_BASELINE_SFL", "FSX_ZH_BASELINE_SFL", "FSX_EN_BASELINE_SFL",
    "FSX_FONTS_DIR", "FSX_V17_DISPLAY_SFL",
)


def map_symbol_range(name: str) -> tuple[int, int]:
    for line in FSX_MAP.read_text(encoding="ascii").splitlines():
        fields = line.split()
        if len(fields) >= 5 and fields[-1] == name:
            return int(fields[0], 16), int(fields[2], 16)
    raise AssertionError(f"Missing {name} in R11 build map: {FSX_MAP}")


IMAGE_BASE = 0x60400000
FB0_ADDR = 0x60000000
FB1_ADDR = 0x600BB800
FB2_ADDR = 0x60177000
FB3_ADDR = 0x60232800
FB4_ADDR = 0x602EE000
FB_BYTES = 0xBB800

GR1_SHADOW_PTR = 0x60939E80
GR2_SHADOW_PTR = 0x60939E90
GR1_FLM_RD = 0xFCFF7D04
GR1_FLM2 = 0xFCFF7D0C
GR2_FLM_RD = 0xFCFF7704
GR2_FLM2 = 0xFCFF770C
GPIO_PPR2 = 0xFCFE3208

SENDER_SITE = 0x604128B0
SENDER_CONT = 0x604128B4
ROOT_SITE = 0x60443AE8
ROOT_SLEEP_RETURN = 0x60443B14
TOUCH_GATE = 0x60423474
ENC_SEND_SITE = 0x60414EB0
ENC_SEND_CONT = 0x60414EB4
ENC_E1_BUILD = 0x60414D30
FUNC_CURSOR_SITE = 0x6041086C
FUNC_CURSOR_AFTER = 0x60410870
FUNC_CURSOR_TARGET = 0x604440D4
FUNC_CURSOR_STATE = 0x607C0AD2
AUDIOCAP_SITE = 0x60445170
AUDIOCAP_AFTER = 0x60445174
AUDIOCAP_ORIG = 0x604450B4
AUDIO_DMA_FLAG = 0x607C0092

TOUCH_GET = 0x604040E0
TOUCH_CAL = 0x60404C60
TOUCH_CAL_COEFFS = 0x607C5700
TOUCH_ADC_X = 0x607C005E
TOUCH_ADC_Y = 0x607C0060
TOUCH_RTOUCH = 0x607C0064
DLY_TSK = 0x604797C8
PMCCNTR_TICK_CYCLES = 58791
PMCCNTR_CYCLES_PER_IO_BYTE = 1
WUP_TSK = 0x6047C288
VDC5_CHANGE_READ = 0x60416C98
VDC5_LAYER_ENABLE = 0x60416CF8
VDC5_LAYER_DISABLE = 0x60416D3C
VDC5_COLOR_KEY = 0x60417050
STOCK_REDRAW_ENTRY = 0x6044374C
STOCK_PAGE_REFRESH = 0x604410D0
STOCK_SHUTDOWN_EXEC = 0x6041445C
STOCK_POWEROFF_EXEC = 0x60414468
STOCK_ROOT_TARGET = 0x604B0BAC
STOCK_TOUCH_SEND = 0x60414A1C
STOCK_TIME_US = 0x6041669C
STOCK_RTC_GET = 0x604135D4
STOCK_TZ_INDEX = 0x607C01C4
KEY_SLOTS = 0x607C01DE

FAT_FOPEN = 0x6046995C
FAT_FREAD = 0x6046A8F8
FAT_FWRITE = 0x6046B51C
FAT_FSEEK = 0x6046B5F0
FAT_FTELL = 0x6046B660
FAT_FFLUSH = 0x6046CC1C
FAT_FCLOSE = 0x60469E90
FAT_OPENDIR = 0x60475148
FAT_READDIR = 0x60475784
FAT_CLOSEDIR = 0x604751F0
FAT_MKDIR = 0x60474C24
FAT_RENAME = 0x6046BCB8
FAT_MOVE = 0x60473914
FAT_REMOVE = 0x6046C080
FAT_VOL_PTR = 0x607C6474
FILE_STRUCT_BASE = 0x607E0400
STOCK_ROOT_SLEEP_TARGET = 0x60443B18
ROOT_SLEEP_LIT = 0x60443DB0

CACHE_CLEAN_DCACHE = 0x60402FA8
CACHE_INV_DCACHE = 0x60403000
CACHE_INV_ICACHE = 0x60402EFC

FAT_MOUNT_FLAGS = 0x607C0078
SNAPSHOT = 0x608AE9E0
RADIO_INIT_BUF = 0x60935BB4
RADIO_INIT_READY_ADDR = 0x607C07B4
RADIO_INIT_PAGE_SIZE = 0x313
SCOPE_MODE_OFFSET = 0x22
SCOPE_MODE_MASK = 0xC0
DISPLAY_W = 800
PANEL_BAND_Y0 = 146
PANEL_BAND_Y1 = 215
PANEL_BAND_OFFSET = PANEL_BAND_Y0 * DISPLAY_W * 2
PANEL_BAND_BYTES = (PANEL_BAND_Y1 - PANEL_BAND_Y0) * DISPLAY_W * 2
SCOPE_BAND_Y0 = 215
SCOPE_BAND_Y1 = 421
SCOPE_BAND_OFFSET = SCOPE_BAND_Y0 * DISPLAY_W * 2
SCOPE_BAND_BYTES = (SCOPE_BAND_Y1 - SCOPE_BAND_Y0) * DISPLAY_W * 2
SCOPE_BAND_EXT_BYTES = (SCOPE_BAND_Y1 - PANEL_BAND_Y0) * DISPLAY_W * 2
UI_SCREEN_GUARD = 0x60939942
B0_START = 0x607E8B40
B0_SIZE = 0x000C0000
B1_START = 0x608C478C
B1_SIZE = 0x00060000
FSX_STACK_BOTTOM = 0x6091C780
FSX_STACK_TOP = 0x60924780
A_TAIL_START = 0x609EBE30
A_TAIL_CANARY_ADDR = 0x609FFFF0
A_TAIL_SWAP_SIZE = 0x60A00000 - A_TAIL_START
FILE_ASSET_CACHE: dict[tuple[str, int, int], bytes] = {}
SWAP_DATA_OFFSET = 0x4000
SWAP_CHUNK_BYTES = 32 * 1024
SWAP_TOTAL_DATA = B1_SIZE + B0_SIZE + FB_BYTES * 5 + A_TAIL_SWAP_SIZE
SWAP_MIN_FILE_BYTES = SWAP_DATA_OFFSET + SWAP_TOTAL_DATA
COLD_REGION_START = 0x6052C66A
COLD_CODE_ADDR = 0x6052C670
COLD_REGION_END = 0x6052F14A
COLD_META_OFFSET = 256
COLD_PAYLOAD_OFFSET = 2048
COLD_META_MAGIC = 0x31444346
COLD_META_VERSION = 2
SWAP_HEADER_MODE_LEAN = 0x40000000
SWAP_HEADER_FLAGS_VALID = 0x80000000
SWAP_HEADER_MASK_SHIFT = 16
SWAP_REGION_SCOPE_BAND = 0x100
SWAP_REGION_FB2_GRID_BAND = 0x200
SWAP_REGION_MASK_VALID = 0x3FF
B2_START = 0x609682C0
B2_END = 0x609682C0 + 531251

SENTINEL_RET = 0x60000004


def ram_watch_ranges(covered: list[tuple[str, int, int]], start: int = 0x60000000,
                     end: int = 0x60A00000, overlap: int = 64) -> list[tuple[int, int]]:
    """Return the audited-range complement, expanded to catch boundary-straddling stores."""
    merged: list[tuple[int, int]] = []
    for _name, lo, hi in sorted(covered, key=lambda item: item[1]):
        lo = max(start, lo)
        hi = min(end, hi)
        if lo >= hi:
            continue
        if merged and lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))

    gaps: list[tuple[int, int]] = []
    cursor = start
    for lo, hi in merged:
        if cursor < lo:
            gaps.append((max(start, cursor - overlap), min(end - 1, lo + overlap - 1)))
        cursor = max(cursor, hi)
    if cursor < end:
        gaps.append((max(start, cursor - overlap), min(end - 1, end - 1)))
    return gaps


def verified_cold_code_from_swap(machine, swap_blob: bytes) -> bytes:
    """Validate the SWAP cold-code payload against the SFL-bound constants."""
    if len(swap_blob) < COLD_PAYLOAD_OFFSET:
        raise AssertionError("Cold-code SWAP fixture is truncated before its payload")
    magic, version, size, crc, ext_size, ext_crc = struct.unpack_from(
        "<6I", swap_blob, COLD_META_OFFSET)
    expected_size = machine.read_u32(machine.syms["cold_expected_size"])
    expected_crc = machine.read_u32(machine.syms["cold_expected_crc"])
    expected_ext_size = machine.read_u32(machine.syms["cold_expected_ext_size"])
    expected_ext_crc = machine.read_u32(machine.syms["cold_expected_ext_crc"])
    code = swap_blob[COLD_PAYLOAD_OFFSET:COLD_PAYLOAD_OFFSET + size]
    ext_start = COLD_PAYLOAD_OFFSET + size
    ext_code = swap_blob[ext_start:ext_start + ext_size]
    if (magic != COLD_META_MAGIC or version != COLD_META_VERSION or size != expected_size
            or crc != expected_crc or ext_size != expected_ext_size or ext_crc != expected_ext_crc
            or len(code) != size or zlib.crc32(code) & 0xFFFFFFFF != crc
            or len(ext_code) != ext_size or zlib.crc32(ext_code) & 0xFFFFFFFF != ext_crc
            or ext_start + ext_size > SWAP_DATA_OFFSET):
        raise AssertionError("Cold-code SWAP fixture does not match the SFL-bound image")
    return code


def seed_verified_cold_code_for_isolated_api_test(machine, swap_blob: bytes) -> bytes:
    """Provide direct API tests the verified post-loader image they call."""
    code = verified_cold_code_from_swap(machine, swap_blob)
    machine.mu.mem_write(COLD_CODE_ADDR, code)
    _magic, _version, size, _crc, ext_size, _ext_crc = struct.unpack_from(
        "<6I", swap_blob, COLD_META_OFFSET)
    machine.mu.mem_write(A_TAIL_START,
                         swap_blob[COLD_PAYLOAD_OFFSET + size:
                                   COLD_PAYLOAD_OFFSET + size + ext_size])
    return code


def plugin_launch_dcache_clean_calls(machine) -> list[tuple[int, int]]:
    """Exclude platform cold-code, cold extension, and module cleans from launch evidence."""
    cold_ext_size = machine.read_u32(machine.syms["cold_expected_ext_size"])
    return [
        (addr, size) for addr, size in machine.dcache_clean_calls
        if ((addr + size <= COLD_REGION_START or addr >= COLD_REGION_END) and
            (addr + size <= 0x60904780 or addr >= 0x6091C780) and
            (addr + size <= A_TAIL_START or addr >= A_TAIL_START + cold_ext_size))
    ]


def fb_to_image(fb_bytes: bytes) -> tuple[Image.Image, int]:
    img = Image.new("RGB", (800, 480))
    px = img.load()
    zero_count = 0
    for y in range(480):
        row_off = y * 800 * 2
        for x in range(800):
            v = struct.unpack_from("<H", fb_bytes, row_off + x * 2)[0]
            if v == 0:
                zero_count += 1
            r = ((v >> 11) & 0x1F) * 255 // 31
            g = ((v >> 5) & 0x3F) * 255 // 63
            b = (v & 0x1F) * 255 // 31
            px[x, y] = (r, g, b)
    return img, zero_count


def save_rgb565_png(fb_bytes: bytes, path: Path) -> int:
    img, zeros = fb_to_image(fb_bytes)
    img.save(path)
    return zeros


def cached_file_bytes(path: Path) -> bytes:
    stat = path.stat()
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    if key not in FILE_ASSET_CACHE:
        FILE_ASSET_CACHE[key] = path.read_bytes()
    return FILE_ASSET_CACHE[key]


class R9Machine:
    _DESKTOP_MEMORY_RANGES = (
        (0x60000000, 0x00A00000), (0x60F00000, 0x00100000),
        (0xFCFE3000, 0x00001000), (0xFCFF7000, 0x00002000),
        (0xE8200000, 0x00001000),
    )
    _DESKTOP_REGISTERS = (
        UC_ARM_REG_CPSR, UC_ARM_REG_FPEXC, UC_ARM_REG_LR, UC_ARM_REG_PC,
        UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
        UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
        UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
        UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_C1_C0_2,
    )
    _DESKTOP_SNAPSHOTS: dict[bytes, tuple[object, tuple[bytes, ...], dict]] = {}
    _DESKTOP_SNAPSHOT_CAPTURES = 0
    _DESKTOP_SNAPSHOT_RESTORES = 0
    _SFL_ASSET_CACHE: dict[tuple[str, int, int], tuple[bytes, dict]] = {}
    _ALLOW_DESKTOP_SNAPSHOT = False

    def __init__(self, sfl_path: Path = DISP_SFL, load_d1: bool = True,
                 use_shadow: bool = True, use_flm2: bool = False,
                 skip_splash: bool = True, load_font: bool = True,
                 elf_path: Path = FSX_ELF) -> None:
        sfl_stat = sfl_path.stat()
        sfl_key = (str(sfl_path.resolve()), sfl_stat.st_mtime_ns, sfl_stat.st_size)
        if sfl_key not in self._SFL_ASSET_CACHE:
            self._SFL_ASSET_CACHE[sfl_key] = unpack_sfl(sfl_path.read_bytes())
        self.payload, self.info = self._SFL_ASSET_CACHE[sfl_key]
        self.syms = Elf32(elf_path).symbols()
        mod_elf = elf_path.with_name("fsx_v3_module.elf")
        if not mod_elf.is_file():
            mod_elf = WORK / "tmp" / "build" / "fsx_v3_module.elf"
        self.mod_syms = Elf32(mod_elf).symbols() if mod_elf.is_file() else {}
        self.pmccntr_read_addr = self.syms["pmccntr_read"] & ~1
        self.pmccntr_virtual_enabled = False
        self.pmccntr_virtual_cycles = 0
        self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A9)

        self.mu.mem_map(0x60000000, 0x00A00000, UC_PROT_ALL)
        self.mu.mem_map(0x60F00000, 0x00100000, UC_PROT_ALL)
        self.mu.mem_map(0xFCFE3000, 0x00001000, UC_PROT_ALL)  # GPIO (PPR2 @ 0xFCFE3208)
        self.mu.mem_map(0xFCFF7000, 0x00002000, UC_PROT_ALL)  # VDC50
        self.mu.mem_map(0xE8200000, 0x00001000, UC_PROT_ALL)  # DMAC3 status/regs
        self.time_us: int | None = None

        load_len = min(len(self.payload), 0x002E0000)
        self.mu.mem_write(IMAGE_BASE, self.payload[:load_len])

        if load_d1 and D1_RAM_607A9800 is not None and D1_RAM_607A9800.exists():
            d1 = cached_file_bytes(D1_RAM_607A9800)
            self.mu.mem_write(0x607A9800, d1[: min(len(d1), 0x60A00000 - 0x607A9800)])
        else:
            # Fallback RAM seeds when external hardware RAM dump (FSX_D1_RAM_DUMP) is absent:
            # 1. Identity touch calibration matrix (code-derived neutral transform)
            self.mu.mem_write(TOUCH_CAL_COEFFS, struct.pack("<6d", 1.0, 0.0, 0.0, 0.0, 1.0, 0.0))
            # 2. Stock radio RAM defaults recorded from on-radio RAM dump (0x607A9800 region):
            #    - 0x607C0598[0..1] = 0x01, 0x01: UART/key sender ready flags read at 0x60415CFC
            #    - 0x607C07CA[0]    = 0x01: sender pass-through active flag read at 0x604128F0
            #    - 0x607C1F94[0..3] = 51 12 4F 00: page-50 key map entry (0x1251) read at 0x6044420C
            #    - 0x607C4012 (u16) = 0x01F4 (500): stock audio DMA output gate > 0xFF read by fsx_radio_dma_source
            self.mu.mem_write(0x607C0598, b"\x01\x01")
            self.mu.mem_write(0x607C07CA, b"\x01")
            self.mu.mem_write(0x607C1F94, bytes.fromhex("51124f00"))
            self.mu.mem_write(0x607C4012, struct.pack("<H", 0x01F4))

        self.mu.mem_write(FSX_STACK_BOTTOM, b"\xCC" * (FSX_STACK_TOP - FSX_STACK_BOTTOM))
        self.fb2_pattern = b"\x5A" * 4096
        self.mu.mem_write(FB2_ADDR, self.fb2_pattern)
        # Default P2.0 = 1 (power key released, active-low)
        self.mu.mem_write(GPIO_PPR2, struct.pack("<H", 0x0001))

        if use_shadow:
            self.mu.mem_write(GR1_SHADOW_PTR, struct.pack("<I", FB1_ADDR))
            self.mu.mem_write(GR2_SHADOW_PTR, struct.pack("<I", FB0_ADDR))
        else:
            self.mu.mem_write(GR1_SHADOW_PTR, struct.pack("<I", 0))
            self.mu.mem_write(GR2_SHADOW_PTR, struct.pack("<I", 0))
        if use_flm2:
            self.mu.mem_write(GR1_FLM_RD, struct.pack("<I", 1))
            self.mu.mem_write(GR1_FLM2, struct.pack("<I", FB1_ADDR))
            self.mu.mem_write(GR2_FLM_RD, struct.pack("<I", 1))
            self.mu.mem_write(GR2_FLM2, struct.pack("<I", FB0_ADDR))
        else:
            self.mu.mem_write(GR1_FLM_RD, struct.pack("<I", 0))
            self.mu.mem_write(GR2_FLM_RD, struct.pack("<I", 0))

        self.mu.mem_write(FAT_MOUNT_FLAGS, struct.pack("<I", 0x000000C0))
        self.mu.mem_write(KEY_SLOTS, b"\x00" * 8)

        page = bytearray(0x13A)
        page[0x00] = 0x20
        page[0x01] = 0x00
        struct.pack_into(">I", page, 0x0A, 14074019)
        page[0x7B] = 0x00
        page[0xA3] = 0x09
        page[0xCF] = 0x7F
        page[0xEF] = 0x11
        page[0xF4:0xF9] = bytes.fromhex("0145775000")
        page[0x11B] = 0x40
        self.mu.mem_write(RADIO_INIT_BUF, bytes(page))
        self.mu.mem_write(SNAPSHOT, bytes(page))

        self.wup_calls: list[tuple[int, int]] = []
        self.flip_calls: list[tuple[int, int, int, int, int]] = []
        self.vdc_layer_calls: list[tuple[str, int, int]] = []
        self.vdc_color_key_calls: list[tuple[int, int]] = []
        self.io_events: list[tuple[str, str, int]] = []
        self.shutdown_called = False
        self.shutdown_cpsr = 0
        self.root_original_calls = 0
        self.root_target_lr = 0
        self.root_target_regs: tuple[int, ...] = ()
        self.sender_body_calls: list[tuple[int, int]] = []
        self.sender_events: list[tuple[bytes, int]] = []
        self.dcache_clean_calls: list[tuple[int, int]] = []
        self.dcache_inv_calls: list[tuple[int, int]] = []
        self.icache_inv_calls: list[tuple[int, int]] = []
        self.cache_exec_records: list[dict[str, object]] = []
        self.cache_exec_fetches: list[dict[str, object]] = []
        self.cache_model_violation: str | None = None
        self.cache_branch_predictor_invalidations = 0
        ext_start = int(self.syms.get("__fsx_second_ext_start", A_TAIL_START)) & ~1
        ext_end = int(self.syms.get("__fsx_second_ext_end", A_TAIL_START)) & ~1
        self.cache_exec_regions = {
            "cold_code": (COLD_CODE_ADDR, COLD_REGION_END),
            "cold_extension": (ext_start, ext_end),
            "v3_module": (0x60904780, 0x6091C780),
            "v3_app": (B0_START, B0_START + B0_SIZE),
        }
        self._cache_region_hooks: dict[str, int] = {}
        self.touch_cal_calls: list[tuple[int, int]] = []
        self.e1_build_calls: list[tuple[int, int]] = []
        self.nor_erase_write_calls: list[int] = []
        self.touch_queue: list[tuple[int, int, int]] = (
            [(0, 0, 0), (2, 10, 10), (1, 0, 0), (0, 0, 0)] if skip_splash else []
        )
        self.delay_count = 0
        self.delay_ticks_total = 0
        self.delay_args: list[int] = []
        self.max_delays = 60
        self.on_delay_cb = None
        self.on_flip_cb = None
        self.on_vdc_event_cb = None

        self.vfs: dict[str, bytes] = {}
        swap_path = SD_APP / "SWAP.BIN"
        if swap_path.exists():
            self.vfs["SWAP.BIN"] = cached_file_bytes(swap_path)
        self.vfs_ui: dict[str, bytes] = {}
        self.vfs_cap: dict[str, bytes] = {}
        self.ftx_dir_exists = True
        self.cap_dir_exists = False
        self.probe_dir_exists = True
        self.mkdir_calls: list[str] = []
        self.vfs_dirs: set[str] = set()
        self.mkdir_fail_path: str | None = None
        font_path = SD_APP / "UI" / "FONT.FXF"
        if load_font and font_path.exists():
            self.vfs_ui["FONT.FXF"] = cached_file_bytes(font_path)
        runtime_path = SD_APP / "UI" / "FSX.ftx1sys"
        if runtime_path.exists():
            self.vfs_ui["FSX.ftx1sys"] = cached_file_bytes(runtime_path)
        self.sd_busy = False
        self.preserve_vfs_dir_order = False
        self.dir_entries: list[str] = []
        self.dir_idx = 0
        self.dir_open = False
        # Stock NORTi FAT max_dirs = 2 (0x607C508C = 2 @ 0x60472A30).
        self.open_dirs: dict[int, dict[str, object]] = {}
        self.max_open_dirs = 2
        # fd -> [store_dict, key, bytearray_data, pos, mode, orig_size]
        self.open_files: dict[int, list] = {}
        self.file_key_by_fd: dict[int, str] = {}
        self.max_open_files = 2
        self.fopen_limit_rejects = 0
        self.opendir_calls = 0
        self.closedir_calls = 0
        self.fopen_calls = 0
        self.fclose_calls = 0
        self.fflush_calls: list[int] = []
        self.fwrite_calls: list[tuple[int, int, int, str, int]] = []
        self.fread_calls: list[tuple[int, int, int, int, str]] = []
        self.fail_fread_at: tuple[str, int] | None = None
        self.fread_failures = 0
        self.fseek_calls: list[tuple[str, int, int, int, int]] = []
        self.open_modes: list[tuple[str, str]] = []
        self.wup_tsk_rc = 0
        self.fail_fwrite_after: int | None = None
        self.fail_fwrite_path_after: tuple[str, int] | None = None
        self.fwrite_count = 0
        self.fwrite_count_by_path: dict[str, int] = {}
        self.fflush_rc = 0
        self.fclose_rc = 0
        self.fwrite_oob_attempted = False
        self.fail_swap_save_open = False
        self.root_target_full_regs: dict[str, int] = {}
        self.stock_page_refresh_calls: list[tuple[int, int, int, int, bytes]] = []
        self.rtc_bcd = bytes([0x26, 0x11, 0x28, 0x05, 0x01, 0x30, 0x00])
        self.rtc_get_calls = 0

        self.emulate_cpacr = True
        self.cpacr_writes = 0
        self.vector_writes: list[int] = []
        self.poweroff_called = False
        self.mu.hook_add(UC_HOOK_MEM_WRITE, self._on_write, begin=0x60400000, end=0x6040003F)
        for region_name in ("cold_code", "cold_extension"):
            start, end = self.cache_exec_regions[region_name]
            if end > start:
                self.mu.hook_add(UC_HOOK_MEM_WRITE, self._cache_model_guest_write,
                                 begin=start, end=end - 1, user_data=region_name)
        hook_addrs = [
            SENTINEL_RET, SENDER_CONT, WUP_TSK, VDC5_CHANGE_READ, VDC5_LAYER_ENABLE,
            VDC5_LAYER_DISABLE, VDC5_COLOR_KEY, TOUCH_GET, TOUCH_CAL, DLY_TSK,
            STOCK_SHUTDOWN_EXEC, STOCK_POWEROFF_EXEC, STOCK_ROOT_TARGET, STOCK_TOUCH_SEND,
            STOCK_PAGE_REFRESH,
            STOCK_TIME_US, STOCK_RTC_GET, CACHE_CLEAN_DCACHE, CACHE_INV_DCACHE, CACHE_INV_ICACHE,
            FAT_OPENDIR, FAT_READDIR, FAT_CLOSEDIR, FAT_MKDIR, FAT_RENAME, FAT_MOVE, FAT_REMOVE,
            FAT_FOPEN, FAT_FREAD, FAT_FWRITE,
            FAT_FSEEK, FAT_FTELL, FAT_FFLUSH, FAT_FCLOSE,
            0x6040580C,
            self.pmccntr_read_addr,
        ]
        vfp_fn = self.syms["fsx_vfp_enable_asm"] & ~1
        vfp_bytes = bytes(self.mu.mem_read(vfp_fn, 128))
        for off in range(0, len(vfp_bytes), 4):
            w = struct.unpack_from("<I", vfp_bytes, off)[0]
            if w in (0xEE012F50, 0xEE113F50):
                hook_addrs.append(vfp_fn + off)
        for ha in hook_addrs:
            self.mu.hook_add(UC_HOOK_CODE, self._on_code, begin=ha, end=ha)

        # Use the shared, registry-checked NORTi boundary for all v3 app
        # scenarios. This models services without executing kernel internals.
        from v3_test_support import install_norti_stubs
        install_norti_stubs(self)

        self.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        self.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)

    def _ret(self, rv: int | None = None) -> None:
        if rv is not None:
            self.mu.reg_write(UC_ARM_REG_R0, rv & 0xFFFFFFFF)
        lr = self.mu.reg_read(UC_ARM_REG_LR)
        self.mu.reg_write(UC_ARM_REG_PC, lr)

    def enable_pmccntr_io_model(self) -> None:
        """Model PMCCNTR progress from SWAP I/O and RTOS sleep in Unicorn."""
        self.pmccntr_virtual_cycles = 0
        self.pmccntr_virtual_enabled = True

    def _read_cstr(self, addr: int, max_len: int = 128) -> str:
        raw = bytes(self.mu.mem_read(addr, max_len))
        nul = raw.find(b"\x00")
        if nul >= 0:
            raw = raw[:nul]
        return raw.decode("utf-8", errors="replace")

    def _on_write(self, uc, access, address, size, value, user_data) -> None:
        self.vector_writes.append(address)

    def _cache_model_guest_write(self, _uc, _access, address, size, value, region_name) -> None:
        # The host-side FAT stub records file reads separately. This hook covers
        # CPU stores that can modify resident cold/extension instructions.
        if region_name == "cold_code" and (value & 0xFF) == 0xFF:
            expect_exec = False  # clear_cold_code() fills the slot with 0xFF.
        else:
            expect_exec = True
        self._cache_model_record_exec_write(
            region_name, address, size, "guest-store", expect_exec=expect_exec)

    def _cache_model_record_exec_write(self, region_name: str, address: int, size: int,
                                       source: str, *, expect_exec: bool = True) -> None:
        if size <= 0 or region_name not in self.cache_exec_regions:
            return
        region_start, region_end = self.cache_exec_regions[region_name]
        start = max(address, region_start)
        end = min(address + size, region_end)
        if end <= start:
            return
        # A later write replaces the bytes in its interval, regardless of
        # which file or guest store produced the older record. Retain only
        # unaffected fragments so rejected/overwritten payloads cannot cause
        # a stale cache hazard on a subsequent valid load at the same address.
        remaining = []
        for row in self.cache_exec_records:
            if row["region"] != region_name:
                remaining.append(row)
                continue
            old_start = int(row["start"])
            old_end = int(row["end"])
            if end <= old_start or start >= old_end:
                remaining.append(row)
                continue
            if old_start < start:
                left = dict(row)
                left["end"] = start
                remaining.append(left)
            if end < old_end:
                right = dict(row)
                right["start"] = end
                remaining.append(right)
        self.cache_exec_records[:] = remaining
        self.cache_exec_records.append({
            "region": region_name, "start": start, "end": end,
            "source": source, "expect_exec": expect_exec,
            "dcache_clean": False, "icache_invalidated": False,
            "first_fetch": False,
        })
        if region_name not in self._cache_region_hooks:
            hook_start, hook_end = self.cache_exec_regions[region_name]
            callback = lambda uc, pc, sz, ud, region=region_name: \
                self._cache_model_instruction_fetch(uc, region, pc, sz)
            self._cache_region_hooks[region_name] = self.mu.hook_add(
                UC_HOOK_CODE, callback, begin=hook_start, end=hook_end - 1)

    def _cache_model_fat_read(self, destination: int, size: int, filename: str) -> None:
        upper = filename.replace("\\", "/").upper()
        if size <= 0:
            return
        if destination == COLD_CODE_ADDR and upper.endswith("SWAP.BIN"):
            self._cache_model_record_exec_write("cold_code", destination, size,
                                                "SWAP.BIN:cold")
        elif destination == A_TAIL_START and upper.endswith("SWAP.BIN"):
            self._cache_model_record_exec_write("cold_extension", destination, size,
                                                "SWAP.BIN:extension")
        elif destination == 0x60904780 and upper.endswith("FSX.FTX1SYS"):
            self._cache_model_record_exec_write("v3_module", destination, size,
                                                "FSX.ftx1sys")
        elif destination == B0_START and upper.endswith((".FTX1APP", ".FXA")):
            self._cache_model_record_exec_write("v3_app", destination, size,
                                                filename)

    def _cache_model_dcache_clean(self, address: int, size: int) -> None:
        end = address + size
        for row in self.cache_exec_records:
            if (not row["icache_invalidated"] and size > 0 and
                    address <= int(row["start"]) and end >= int(row["end"])):
                row["dcache_clean"] = True

    def _cache_model_icache_invalidate(self, address: int, size: int) -> None:
        global_invalidate = address == 0 and size == 0
        end = address + size
        if global_invalidate:
            self.cache_branch_predictor_invalidations += 1
        for row in self.cache_exec_records:
            covered = (global_invalidate or
                       (size > 0 and address <= int(row["start"]) and end >= int(row["end"])))
            if covered and row["dcache_clean"]:
                row["icache_invalidated"] = True
        for region_name, hook in list(self._cache_region_hooks.items()):
            fetch_pending = any(
                row["region"] == region_name and row["expect_exec"] and
                not row["first_fetch"]
                for row in self.cache_exec_records
            )
            # Keep hooks for coherent payloads until the first instruction fetch,
            # so the model verifies the write -> clean -> invalidate -> execute order.
            if not fetch_pending:
                self.mu.hook_del(hook)
                del self._cache_region_hooks[region_name]

    def _cache_model_instruction_fetch(self, uc, region_name: str,
                                       address: int, _size: int) -> None:
        matching = [row for row in self.cache_exec_records
                    if row["region"] == region_name and row["expect_exec"] and
                    int(row["start"]) <= address < int(row["end"])]
        if not matching:
            return
        unsafe = next((row for row in matching
                       if not row["dcache_clean"] or not row["icache_invalidated"]), None)
        if unsafe is not None:
            self.cache_model_violation = (
                "I-cache execution hazard: first fetch from dirty executable bytes "
                f"region={region_name} source={unsafe['source']} "
                f"range=0x{int(unsafe['start']):08X}-0x{int(unsafe['end']):08X} "
                f"pc=0x{address:08X} dcache_clean={bool(unsafe['dcache_clean'])} "
                f"icache_invalidated={bool(unsafe['icache_invalidated'])}"
            )
            uc.emu_stop()
            return
        for row in matching:
            if not row["first_fetch"]:
                row["first_fetch"] = True
                self.cache_exec_fetches.append({
                    "region": region_name, "source": row["source"],
                    "start": int(row["start"]), "end": int(row["end"]),
                    "pc": address, "dcache_clean": True,
                    "icache_invalidated": True,
                })
        hook = self._cache_region_hooks.pop(region_name, None)
        if hook is not None:
            self.mu.hook_del(hook)

    def _cache_model_raise_if_unsafe(self) -> None:
        if self.cache_model_violation:
            raise AssertionError(self.cache_model_violation)

    @staticmethod
    def _fat_path_valid(path: str) -> bool:
        """Stock MiSPO 0x6046F924: requires [A-Za-z]:\\, rejects '/' and max len <= 0x102."""
        if not path or len(path) > 0x102 or "/" in path:
            return False
        if not path[0].isalpha() or not path[0].isascii() or len(path) < 3:
            return False
        if path[1] != ":" or path[2] != "\\":
            return False
        for seg in path[3:].split("\\"):
            if any(ch in '*?"<>|:' for ch in seg):
                return False
        return True

    @staticmethod
    def _vfs_find_key(store: dict[str, bytes] | None, key: str) -> str:
        """Stock MiSPO 0x6046EB68/0x6046EA80: case-insensitive FAT entry lookup."""
        if store is None or key in store:
            return key
        up = key.upper()
        for existing in store:
            if existing.upper() == up:
                return existing
        return key

    def _is_file_open_key(self, store: dict[str, bytes] | None, key: str) -> bool:
        if store is None:
            return False
        up = key.upper()
        for entry in self.open_files.values():
            if entry[0] is store and entry[1].upper() == up:
                return True
        return False

    def _resolve_vfs(self, path: str) -> tuple[dict[str, bytes] | None, str]:
        if not self._fat_path_valid(path):
            return None, ""
        up = path.upper()
        ui_prefix = "I:\\FTX-1\\APP\\UI\\"
        app_prefix = "I:\\FTX-1\\APP\\"
        cap_prefix = "I:\\FTX-1\\CAPTURE\\"
        if up.startswith(ui_prefix):
            return (self.vfs_ui if self.ftx_dir_exists else None), self._vfs_find_key(
                self.vfs_ui if self.ftx_dir_exists else None, path[len(ui_prefix):])
        if up.startswith(app_prefix):
            tail = path[len(app_prefix):].replace("\\", "/")
            if tail.upper().startswith("PROBE/") and not self.probe_dir_exists:
                return None, ""
            store = self.vfs if self.ftx_dir_exists else None
            return store, self._vfs_find_key(store, tail)
        if up.startswith(cap_prefix):
            store = self.vfs_cap if self.cap_dir_exists else None
            return store, self._vfs_find_key(store, path[len(cap_prefix):])
        root_prefix = "I:\\FTX-1\\"
        if up.startswith(root_prefix):
            store = self.vfs if self.ftx_dir_exists else None
            return store, self._vfs_find_key(store, path[len(root_prefix):].replace("\\", "/").upper())
        return None, ""

    def _on_code(self, uc, address, size, user_data) -> None:
        if address == SENTINEL_RET:
            uc.emu_stop()
            return
        if address == self.pmccntr_read_addr and self.pmccntr_virtual_enabled:
            self._ret(self.pmccntr_virtual_cycles)
            return
        if address == 0x6040580C:
            self.nor_erase_write_calls.append(address)
            uc.emu_stop()
            return
        if self.emulate_cpacr and size == 4 and 0x606C2FBC <= address < 0x606CD3C0:
            word = struct.unpack("<I", uc.mem_read(address, 4))[0]
            if word == 0xEE012F50:
                self.cpacr_writes += 1
                uc.reg_write(UC_ARM_REG_C1_C0_2, uc.reg_read(UC_ARM_REG_R2))
                uc.reg_write(UC_ARM_REG_PC, address + 4)
                return
            if word == 0xEE113F50:
                uc.reg_write(UC_ARM_REG_R3, uc.reg_read(UC_ARM_REG_C1_C0_2))
                uc.reg_write(UC_ARM_REG_PC, address + 4)
                return
        if address == SENDER_CONT:
            self.sender_body_calls.append((uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)))
            return
        if address == WUP_TSK:
            self.wup_calls.append((uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_CPSR)))
            self._ret(self.wup_tsk_rc)
            return
        if address == VDC5_CHANGE_READ:
            ch = uc.reg_read(UC_ARM_REG_R0)
            gr = uc.reg_read(UC_ARM_REG_R1)
            ptr = uc.reg_read(UC_ARM_REG_R2)
            val = struct.unpack("<I", uc.mem_read(ptr, 4))[0]
            self.flip_calls.append((ch, gr, ptr, val, uc.reg_read(UC_ARM_REG_CPSR)))
            self.io_events.append(("flip", "", val))
            if self.on_vdc_event_cb:
                self.on_vdc_event_cb(self, "read", gr, val)
            if self.on_flip_cb:
                self.on_flip_cb(self, len(self.flip_calls), val)
            self._ret(0)
            return
        if address == VDC5_LAYER_DISABLE:
            layer = uc.reg_read(UC_ARM_REG_R1)
            self.vdc_layer_calls.append(("disable", layer, 0))
            if self.on_vdc_event_cb:
                self.on_vdc_event_cb(self, "disable", layer, 0)
            self._ret(0)
            return
        if address == VDC5_LAYER_ENABLE:
            layer = uc.reg_read(UC_ARM_REG_R1)
            mode_ref = uc.reg_read(UC_ARM_REG_R2)
            mode_ptr = struct.unpack("<I", uc.mem_read(mode_ref, 4))[0]
            mode = uc.mem_read(mode_ptr, 1)[0]
            self.vdc_layer_calls.append(("enable", layer, mode))
            if self.on_vdc_event_cb:
                self.on_vdc_event_cb(self, "enable", layer, mode)
            self._ret(0)
            return
        if address == VDC5_COLOR_KEY:
            layer = uc.reg_read(UC_ARM_REG_R1)
            enabled = uc.reg_read(UC_ARM_REG_R2)
            self.vdc_color_key_calls.append((layer, enabled))
            if self.on_vdc_event_cb:
                self.on_vdc_event_cb(self, "color_key", layer, enabled)
            self._ret(0)
            return
        if address == STOCK_PAGE_REFRESH:
            self.stock_page_refresh_calls.append((
                uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1),
                uc.reg_read(UC_ARM_REG_R2), uc.reg_read(UC_ARM_REG_R3),
                b"".join(bytes(uc.mem_read(addr, 4)) for addr in
                         (FB0_ADDR, FB1_ADDR, FB2_ADDR, FB3_ADDR, FB4_ADDR)),
            ))
            self._ret(0)
            return
        if address == TOUCH_GET:
            out_ptr = uc.reg_read(UC_ARM_REG_R0)
            t, x, y = self.touch_queue.pop(0) if self.touch_queue else (0, 0, 0)
            uc.mem_write(out_ptr, struct.pack("<Iii", t, x, y))
            self._ret(0)
            return
        if address == TOUCH_CAL:
            px = struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R0)))[0]
            py = struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R1)))[0]
            self.touch_cal_calls.append((px, py))
            return
        if address == DLY_TSK:
            self.delay_count += 1
            delay_arg = uc.reg_read(UC_ARM_REG_R0)
            self.delay_args.append(delay_arg)
            self.delay_ticks_total += delay_arg
            if self.pmccntr_virtual_enabled:
                self.pmccntr_virtual_cycles += delay_arg * PMCCNTR_TICK_CYCLES
            if self.on_delay_cb:
                self.on_delay_cb(self, self.delay_count)
            if (getattr(self, "_desktop_snapshot_capture", False)
                    and self.delay_count >= self._desktop_snapshot_after
                    and self.read_u32(self.syms["fsx"] + 0x120) == 0
                    and self.read_u32(self.syms["fsx"] + 0x124) == 0):
                self._desktop_snapshot_reached = True
                uc.emu_stop()
                return
            if self.delay_count >= self.max_delays:
                uc.emu_stop()
                return
            self._ret(0)
            return
        if address == STOCK_SHUTDOWN_EXEC:
            self.shutdown_called = True
            self.shutdown_cpsr = uc.reg_read(UC_ARM_REG_CPSR)
            uc.emu_stop()
            return
        if address == STOCK_POWEROFF_EXEC:
            self.poweroff_called = True
            uc.emu_stop()
            return
        if address == STOCK_ROOT_TARGET:
            self.root_original_calls += 1
            self.root_target_lr = uc.reg_read(UC_ARM_REG_LR)
            self.root_target_regs = (
                uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1),
                uc.reg_read(UC_ARM_REG_R2), uc.reg_read(UC_ARM_REG_R3),
            )
            self.root_target_full_regs = {
                "r0": uc.reg_read(UC_ARM_REG_R0), "r1": uc.reg_read(UC_ARM_REG_R1),
                "r2": uc.reg_read(UC_ARM_REG_R2), "r3": uc.reg_read(UC_ARM_REG_R3),
                "r4": uc.reg_read(UC_ARM_REG_R4), "r5": uc.reg_read(UC_ARM_REG_R5),
                "r6": uc.reg_read(UC_ARM_REG_R6), "r7": uc.reg_read(UC_ARM_REG_R7),
                "r8": uc.reg_read(UC_ARM_REG_R8), "r9": uc.reg_read(UC_ARM_REG_R9),
                "r10": uc.reg_read(UC_ARM_REG_R10), "r11": uc.reg_read(UC_ARM_REG_R11),
                "r12": uc.reg_read(UC_ARM_REG_R12), "sp": uc.reg_read(UC_ARM_REG_SP),
                "lr": uc.reg_read(UC_ARM_REG_LR), "cpsr": uc.reg_read(UC_ARM_REG_CPSR),
            }
            self._ret(0)
            return
        if address == STOCK_TOUCH_SEND:
            buf_p = uc.reg_read(UC_ARM_REG_R0)
            ln = uc.reg_read(UC_ARM_REG_R1)
            self.sender_events.append((bytes(uc.mem_read(buf_p, min(ln, 64))), ln))
            self._ret(0)
            return
        if address == STOCK_TIME_US:
            val = self.time_us if self.time_us is not None else self.delay_ticks_total * 10000
            self._ret(val & 0xFFFFFFFF)
            return
        if address == STOCK_RTC_GET:
            self.rtc_get_calls += 1
            out_p = uc.reg_read(UC_ARM_REG_R0)
            uc.mem_write(out_p, self.rtc_bcd)
            self._ret(self.rtc_bcd[4] & ~0x40)
            return
        if address == CACHE_CLEAN_DCACHE:
            clean_addr = uc.reg_read(UC_ARM_REG_R0)
            clean_size = uc.reg_read(UC_ARM_REG_R1)
            self.dcache_clean_calls.append((clean_addr, clean_size))
            self._cache_model_dcache_clean(clean_addr, clean_size)
            self._ret(0)
            return
        if address == CACHE_INV_DCACHE:
            self.dcache_inv_calls.append((uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)))
            self._ret(0)
            return
        if address == CACHE_INV_ICACHE:
            inv_addr = uc.reg_read(UC_ARM_REG_R0)
            inv_size = uc.reg_read(UC_ARM_REG_R1)
            self.icache_inv_calls.append((inv_addr, inv_size))
            self._cache_model_icache_invalidate(inv_addr, inv_size)
            uc.ctl_flush_tb()
            self._ret(0)
            return
        if address == FAT_MKDIR:
            path = self._read_cstr(uc.reg_read(UC_ARM_REG_R0))
            self.mkdir_calls.append(path)
            if self.sd_busy or (self.read_u32(FAT_MOUNT_FLAGS) & 0xC0) != 0xC0:
                self._ret(-1)
                return
            if not self._fat_path_valid(path):
                self._ret(-1)
                return
            if self.mkdir_fail_path is not None and path.lower() == self.mkdir_fail_path.lower():
                self._ret(-1)
                return
            up = path.rstrip("\\").upper()
            if up == "I:\\FTX-1":
                if self.ftx_dir_exists:
                    self._ret(-1)
                    return
                self.ftx_dir_exists = True
                self._ret(0)
                return
            if up == "I:\\FTX-1\\CAPTURE":
                if not self.ftx_dir_exists or self.cap_dir_exists:
                    self._ret(-1)
                    return
                self.cap_dir_exists = True
                self._ret(0)
                return
            store, key = self._resolve_vfs(path)
            if store is None or key in store:
                self._ret(-1)
                return
            norm_dir = key.upper().replace("\\", "/").strip("/")
            # Stock 0x604747A0 returns -4 -> -1 if target directory already exists.
            if not norm_dir or norm_dir in self.vfs_dirs:
                self._ret(-1)
                return
            self.vfs_dirs.add(norm_dir)
            self._ret(0)
            return
        if address == FAT_REMOVE:
            path = self._read_cstr(uc.reg_read(UC_ARM_REG_R0))
            if self.sd_busy or (self.read_u32(FAT_MOUNT_FLAGS) & 0xC0) != 0xC0:
                self._ret(-1)
                return
            store, key = self._resolve_vfs(path)
            if store is None or self._is_file_open_key(store, key):
                self._ret(-1)
                return
            if key in store:
                del store[key]
                self._ret(0)
                return
            # Stock 0x6046BF08..0x6046BF10 rejects directories (attr & 0x10 -> -3) unless our
            # fsx_fat_remove_dir_hook sees fsx_allow_rmdir != 0.
            norm_dir = key.upper().replace("\\", "/").strip("/")
            if store is self.vfs and norm_dir in self.vfs_dirs:
                allow_rmdir = (
                    self.read_u32(self.syms["fsx_allow_rmdir"])
                    if "fsx_allow_rmdir" in self.syms else 0
                )
                if allow_rmdir == 0:
                    self._ret(-1)
                    return
                prefix = norm_dir + "/"
                has_files = any(k.upper().replace("\\", "/").startswith(prefix) for k in self.vfs)
                has_open = any(
                    entry[0] is self.vfs and entry[1].upper().replace("\\", "/").startswith(prefix)
                    for entry in self.open_files.values()
                )
                has_subdirs = any(d.startswith(prefix) for d in self.vfs_dirs)
                if has_files or has_open or has_subdirs:
                    self._ret(-1)
                    return
                self.vfs_dirs.remove(norm_dir)
                self._ret(0)
                return
            self._ret(-1)
            return
        if address == FAT_RENAME:
            old_path = self._read_cstr(uc.reg_read(UC_ARM_REG_R0))
            new_leaf = self._read_cstr(uc.reg_read(UC_ARM_REG_R1))
            if self.sd_busy or (self.read_u32(FAT_MOUNT_FLAGS) & 0xC0) != 0xC0:
                self._ret(-1)
                return
            # Stock FAT_RENAME (0x6046BCB8) calls 0x6046F874(new_name): rejects any \/:*?"<>|.
            if not new_leaf or any(ch in '\\/:*?"<>|' for ch in new_leaf):
                self._ret(-1)
                return
            old_store, old_key = self._resolve_vfs(old_path)
            if (old_store is None or old_key not in old_store or
                    self._is_file_open_key(old_store, old_key)):
                self._ret(-1)
                return
            parent = old_key.rsplit("/", 1)[0] + "/" if "/" in old_key else ""
            new_key = parent + new_leaf
            if self._vfs_find_key(old_store, new_key) in old_store:
                self._ret(-1)
                return
            old_store[new_key] = old_store.pop(old_key)
            self._ret(0)
            return
        if address == FAT_MOVE:
            old_path = self._read_cstr(uc.reg_read(UC_ARM_REG_R0))
            new_path = self._read_cstr(uc.reg_read(UC_ARM_REG_R1))
            if self.sd_busy or (self.read_u32(FAT_MOUNT_FLAGS) & 0xC0) != 0xC0:
                self._ret(-1)
                return
            if (not old_path or not new_path or
                    old_path[0].upper() != new_path[0].upper()):
                self._ret(-1)
                return
            old_store, old_key = self._resolve_vfs(old_path)
            new_store, new_key = self._resolve_vfs(new_path)
            if (old_store is None or new_store is not old_store or
                    old_key not in old_store or new_key in new_store or
                    self._is_file_open_key(old_store, old_key)):
                self._ret(-1)
                return
            old_store[new_key] = old_store.pop(old_key)
            self._ret(0)
            return
        if address == FAT_OPENDIR:
            path = self._read_cstr(uc.reg_read(UC_ARM_REG_R0))
            self.opendir_calls += 1
            if self.sd_busy or (self.read_u32(FAT_MOUNT_FLAGS) & 0xC0) != 0xC0:
                self._ret(0)
                return
            if len(self.open_dirs) >= self.max_open_dirs:
                self._ret(0)
                return
            if not (path in ("\\", "/") or (len(path) == 2 and path[0].isalpha() and path[1] == ":")):
                if not self._fat_path_valid(path):
                    self._ret(0)
                    return
            up = path.upper()
            exact_store, exact_key = self._resolve_vfs(path)
            if exact_store is not None and exact_key in exact_store:
                self._ret(0)
                return
            opendir_subdirs: set[str] = set()
            opendir_store = self.vfs
            if up.rstrip("\\") == "I:\\FTX-1\\CAPTURE":
                if not self.cap_dir_exists:
                    self._ret(0)
                    return
                opendir_store = self.vfs_cap
                entries = sorted(self.vfs_cap.keys())
            elif up.rstrip("\\") == "I:\\FTX-1\\APP\\UI":
                if not self.ftx_dir_exists:
                    self._ret(0)
                    return
                opendir_store = self.vfs_ui
                entries = sorted(self.vfs_ui.keys())
            elif "DMRPK" in up:
                prefix = up.split("I:\\FTX-1\\", 1)[-1].replace("\\", "/").rstrip("/") + "/"
                entries = sorted({
                    tail.split("/", 1)[0]
                    for key in self.vfs
                    if key.upper().replace("\\", "/").startswith(prefix)
                    for tail in (key.replace("\\", "/")[len(prefix):],)
                    if tail
                })
            elif up.startswith("I:\\FTX-1\\APP\\") and up[len("I:\\FTX-1\\APP\\"):].strip("\\/"):
                if not self.ftx_dir_exists:
                    self._ret(0)
                    return
                sub = up[len("I:\\FTX-1\\APP\\"):].replace("\\", "/").strip("/")
                if sub == "PROBE" and not self.probe_dir_exists:
                    self._ret(0)
                    return
                prefix = sub + "/"
                children = sorted({
                    tail.split("/", 1)[0]
                    for key in self.vfs
                    if key.upper().replace("\\", "/").startswith(prefix)
                    for tail in (key.replace("\\", "/")[len(prefix):],)
                    if tail
                })
                open_sub = sorted({
                    tail.split("/", 1)[0]
                    for f_entry in self.open_files.values()
                    if f_entry[0] is self.vfs and f_entry[1].upper().replace("\\", "/").startswith(prefix)
                    for tail in (f_entry[1].replace("\\", "/")[len(prefix):],)
                    if tail and tail.split("/", 1)[0] not in children
                })
                sub_dirs = sorted({
                    d[len(prefix):].split("/", 1)[0]
                    for d in self.vfs_dirs
                    if d.startswith(prefix) and d[len(prefix):]
                })
                opendir_subdirs = set(sub_dirs)
                entries = sorted(set(children) | set(open_sub) | opendir_subdirs)
                empty_probe_dir = sub == "PROBE" and self.probe_dir_exists
                if not entries and sub not in self.vfs_dirs and not empty_probe_dir:
                    self._ret(0)
                    return
            elif up.rstrip("\\") == "I:\\FTX-1":
                if not self.ftx_dir_exists:
                    self._ret(0)
                    return
                opendir_subdirs = {"APP"}
                if self.cap_dir_exists:
                    opendir_subdirs.add("Capture")
                entries = sorted(opendir_subdirs)
            else:
                if up.rstrip("\\/") not in ("I:\\FTX-1\\APP", "", "I:"):
                    self._ret(0)
                    return
                if not self.ftx_dir_exists:
                    self._ret(0)
                    return
                top_files = [key for key in self.vfs if "/" not in key and "\\" not in key]
                open_top = [
                    entry[1] for entry in self.open_files.values()
                    if entry[0] is self.vfs and "/" not in entry[1] and "\\" not in entry[1]
                    and entry[1] not in top_files
                ]
                top_dirs = sorted(
                    d for d in self.vfs_dirs
                    if d and "/" not in d and d not in top_files and d not in open_top
                )
                opendir_subdirs = set(top_dirs)
                all_entries = top_files + open_top + top_dirs
                entries = sorted(all_entries) if not self.preserve_vfs_dir_order else all_entries
            sub_norm = ""
            if up.startswith("I:\\FTX-1\\APP\\"):
                sub_norm = up[len("I:\\FTX-1\\APP\\"):].replace("\\", "/").strip("/")
            elif "DMRPK" in up:
                sub_norm = up.split("I:\\FTX-1\\", 1)[-1].replace("\\", "/").strip("/")
            dp_slots = ((0x607E0000, 0x607E0100, 0x607E0220), (0x607E0C00, 0x607E0D00, 0x607E0E20))
            dp, ent_addr, raw_addr = next(row for row in dp_slots if row[0] not in self.open_dirs)
            self.open_dirs[dp] = {
                "store": opendir_store,
                "subdirs": opendir_subdirs,
                "entries": entries,
                "idx": 0,
                "sub_norm": sub_norm,
                "ent_addr": ent_addr,
                "raw_addr": raw_addr,
            }
            self._opendir_subdirs = opendir_subdirs
            self._opendir_store = opendir_store
            self.dir_entries = entries
            self.dir_idx = 0
            self.dir_open = True
            self._ret(dp)
            return
        if address == FAT_READDIR:
            dp = uc.reg_read(UC_ARM_REG_R0)
            dslot = self.open_dirs.get(dp)
            if dslot is None:
                self._ret(0)
                return
            entries = dslot["entries"]
            idx = int(dslot["idx"])
            if idx >= len(entries):
                self._ret(0)
                return
            name = entries[idx]
            dslot["idx"] = idx + 1
            self.dir_idx = idx + 1
            raw_dir = bytearray(32)
            subdirs = dslot["subdirs"]
            store = dslot["store"]
            sub_norm = str(dslot["sub_norm"])
            full_key = f"{sub_norm}/{name}" if sub_norm else name
            if name in subdirs:
                raw_dir[0x0B] = 0x10
            else:
                raw_dir[0x0B] = 0x20
                resolved_key = self._vfs_find_key(store, full_key)
                # Stock FAT_FWRITE (0x6046B318) does NOT update DIR_FileSize until FAT_FCLOSE
                # (0x60469CD8), so FAT_READDIR only sees the committed disk size (0 for new wb files).
                data = store.get(resolved_key)
                if data is None:
                    data = b""
                struct.pack_into("<I", raw_dir, 0x1C, len(data))
            raw_addr = int(dslot["raw_addr"])
            ent_addr = int(dslot["ent_addr"])
            uc.mem_write(raw_addr, bytes(raw_dir))
            ent = bytearray(0x110)
            struct.pack_into("<I", ent, 0, raw_addr)
            nb = name.encode("utf-8")[:255] + b"\x00"
            ent[0x0A : 0x0A + len(nb)] = nb
            uc.mem_write(ent_addr, bytes(ent))
            self._ret(ent_addr)
            return
        if address == FAT_CLOSEDIR:
            self.closedir_calls += 1
            dp = uc.reg_read(UC_ARM_REG_R0)
            if dp in self.open_dirs:
                del self.open_dirs[dp]
            elif len(self.open_dirs) == 1:
                self.open_dirs.clear()
            self.dir_open = bool(self.open_dirs)
            self._ret(0)
            return
        if address == FAT_FOPEN:
            self.fopen_calls += 1
            path = self._read_cstr(uc.reg_read(UC_ARM_REG_R0))
            mode = self._read_cstr(uc.reg_read(UC_ARM_REG_R1))
            self.open_modes.append((path, mode))
            if self.fail_swap_save_open and path.upper().endswith("SWAP.BIN") and mode == "r+b":
                self._ret(0)
                return
            if self.sd_busy or (self.read_u32(FAT_MOUNT_FLAGS) & 0xC0) != 0xC0:
                self._ret(0)
                return
            if len(self.open_files) >= self.max_open_files:
                self.fopen_limit_rejects += 1
                self._ret(0)
                return
            store, key = self._resolve_vfs(path)
            if store is None:
                self._ret(0)
                return
            if "w" in mode:
                data = bytearray()
                pos = 0
            elif "a" in mode:
                data = bytearray(store.get(key, b""))
                pos = len(data)
            elif key in store:
                data = bytearray(store[key])
                pos = 0
            else:
                self._ret(0)
                return
            fd = 0
            for slot in range(16):
                cand = FILE_STRUCT_BASE + slot * 64
                if cand not in self.open_files:
                    fd = cand
                    break
            if fd == 0:
                self._ret(0)
                return
            uc.mem_write(fd, b"\x00" * 64)
            uc.mem_write(fd + 0x00, struct.pack("<I", FAT_VOL_PTR))
            uc.mem_write(fd + 0x28, struct.pack("<II", pos, len(data)))
            self.open_files[fd] = [store, key, data, pos, mode, len(data)]
            self.file_key_by_fd[fd] = key.upper()
            self._ret(fd)
            return
        if address == FAT_FREAD:
            dst = uc.reg_read(UC_ARM_REG_R0)
            sz = uc.reg_read(UC_ARM_REG_R1)
            nmemb = uc.reg_read(UC_ARM_REG_R2)
            fd = uc.reg_read(UC_ARM_REG_R3)
            if self.pmccntr_virtual_enabled:
                self.pmccntr_virtual_cycles += sz * nmemb * getattr(self, 'pmccntr_cycles_per_io_byte', PMCCNTR_CYCLES_PER_IO_BYTE)
            sp = uc.reg_read(UC_ARM_REG_SP)
            if fd not in self.open_files:
                self._ret(0)
                return
            entry = self.open_files[fd]
            _store, _key, data, pos, _mode, _orig = entry
            self.io_events.append(("read", _key, pos))
            want = sz * nmemb
            self.fread_calls.append((fd, pos, want, sp, _key))
            if self.fail_fread_at == (_key.upper(), pos):
                self.fread_failures += 1
                self._ret(0)
                return
            chunk = bytes(data[pos : pos + want])
            if chunk:
                uc.mem_write(dst, chunk)
                self._cache_model_fat_read(dst, len(chunk), _key)
            npos = pos + len(chunk)
            entry[3] = npos
            uc.mem_write(fd + 0x28, struct.pack("<I", npos))
            self._ret(len(chunk) // sz if sz else 0)
            return
        if address == FAT_FWRITE:
            src = uc.reg_read(UC_ARM_REG_R0)
            sz = uc.reg_read(UC_ARM_REG_R1)
            nmemb = uc.reg_read(UC_ARM_REG_R2)
            fd = uc.reg_read(UC_ARM_REG_R3)
            if self.pmccntr_virtual_enabled:
                self.pmccntr_virtual_cycles += sz * nmemb * getattr(self, 'pmccntr_cycles_per_io_byte', PMCCNTR_CYCLES_PER_IO_BYTE)
            sp = uc.reg_read(UC_ARM_REG_SP)
            if fd not in self.open_files:
                self._ret(0)
                return
            entry = self.open_files[fd]
            _store, _key, data, pos, mode, orig_sz = entry
            self.io_events.append(("write", _key, pos))
            if "r" in mode and "+" not in mode:
                self._ret(0)
                return
            total = sz * nmemb
            self.fwrite_count += 1
            self.fwrite_calls.append((fd, pos, total, mode, sp))
            fail_write = (self.fail_fwrite_after is not None and
                          self.fwrite_count > self.fail_fwrite_after)
            if self.fail_fwrite_path_after is not None:
                target, after = self.fail_fwrite_path_after
                path_key = _key.upper()
                self.fwrite_count_by_path[path_key] = self.fwrite_count_by_path.get(path_key, 0) + 1
                fail_write = (path_key.endswith(target.upper()) and
                              self.fwrite_count_by_path[path_key] > after)
            if fail_write:
                short_nmemb = nmemb // 2 if nmemb > 1 else 0
                self._ret(short_nmemb)
                return
            if "r" in mode and "+" in mode and pos + total > orig_sz:
                self.fwrite_oob_attempted = True
                self._ret(0)
                return
            chunk = bytes(uc.mem_read(src, total))
            if pos + total > len(data):
                data.extend(b"\x00" * (pos + total - len(data)))
            data[pos : pos + total] = chunk
            npos = pos + total
            entry[3] = npos
            uc.mem_write(fd + 0x28, struct.pack("<II", npos, len(data)))
            self._ret(nmemb if sz else 0)
            return
        if address == FAT_FSEEK:
            fd = uc.reg_read(UC_ARM_REG_R0)
            off = struct.unpack("<i", struct.pack("<I", uc.reg_read(UC_ARM_REG_R1)))[0]
            whence = uc.reg_read(UC_ARM_REG_R2)
            if fd not in self.open_files:
                self._ret(-1)
                return
            entry = self.open_files[fd]
            _store, _key, data, pos, _mode, _orig = entry
            if whence == 0:
                npos = off
            elif whence == 1:
                npos = pos + off
            elif whence == 2:
                npos = len(data) + off
            else:
                self._ret(-1)
                return
            if npos < 0 or npos > len(data):
                self._ret(-1)
                return
            self.fseek_calls.append((entry[1].upper(), off, whence, pos, npos))
            entry[3] = npos
            uc.mem_write(fd + 0x28, struct.pack("<I", npos))
            self._ret(0)
            return
        if address == FAT_FTELL:
            fd = uc.reg_read(UC_ARM_REG_R0)
            if fd not in self.open_files:
                self._ret(-1)
                return
            self._ret(self.open_files[fd][3])
            return
        if address == FAT_FFLUSH:
            vol = uc.reg_read(UC_ARM_REG_R0)
            self.fflush_calls.append(vol)
            self._ret(self.fflush_rc)
            return
        if address == FAT_FCLOSE:
            self.fclose_calls += 1
            fd = uc.reg_read(UC_ARM_REG_R0)
            entry = self.open_files.pop(fd, None)
            if entry is not None:
                store, key, data, _pos, mode, _orig = entry
                if ("w" in mode or "a" in mode or "+" in mode) and self.fclose_rc == 0:
                    store[key] = bytes(data)
            self._ret(self.fclose_rc)
            return

    def invoke_sender(self, code: int, subtype: int) -> None:
        self.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        self.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        self.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
        self.mu.reg_write(UC_ARM_REG_R0, code)
        self.mu.reg_write(UC_ARM_REG_R1, subtype)
        self.mu.emu_start(SENDER_SITE, SENTINEL_RET, count=100_000)

    def call_thumb(self, sym_addr: int, *args: int, count: int = 500_000,
                   stack_top: int = FSX_STACK_TOP) -> int:
        self.mu.reg_write(UC_ARM_REG_CPSR, 0x3F)
        self.mu.reg_write(UC_ARM_REG_SP, stack_top)
        self.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET | 1)
        regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        for r, v in zip(regs, args[:4]):
            self.mu.reg_write(r, v & 0xFFFFFFFF)
        if len(args) > 4:
            sp = stack_top - 4 * (len(args) - 4)
            sp &= ~7
            self.mu.reg_write(UC_ARM_REG_SP, sp)
            for idx, v in enumerate(args[4:]):
                self.mu.mem_write(sp + idx * 4, struct.pack("<I", v & 0xFFFFFFFF))
        self.mu.emu_start(sym_addr, SENTINEL_RET, count=count)
        self._cache_model_raise_if_unsafe()
        pc = self.mu.reg_read(UC_ARM_REG_PC)
        if pc != SENTINEL_RET:
            raise AssertionError(f"call_thumb({sym_addr:#x}) stopped at {pc:#x} != SENTINEL_RET")
        return self.mu.reg_read(UC_ARM_REG_R0)

    def _desktop_snapshot_key(self) -> bytes | None:
        if self.on_delay_cb is not None or self.on_flip_cb is not None:
            return None
        omitted = {"mu", "on_delay_cb", "on_flip_cb", "_desktop_snapshot_capture",
                   "_desktop_snapshot_reached", "_desktop_snapshot_after"}
        state = {name: value for name, value in self.__dict__.items() if name not in omitted}
        try:
            serialized = pickle.dumps(state, protocol=5)
        except (pickle.PickleError, TypeError, AttributeError):
            return None
        digest = hashlib.sha256(serialized)
        digest.update(_DESKTOP_SNAPSHOT_CODE_HASH)
        for env_name in _DESKTOP_SNAPSHOT_ENV_KEYS:
            digest.update(env_name.encode("utf-8") + b"\0")
            digest.update(os.environ.get(env_name, "").encode("utf-8") + b"\0")
        for address, size in self._DESKTOP_MEMORY_RANGES:
            digest.update(self.mu.mem_read(address, size))
        for register in self._DESKTOP_REGISTERS:
            try:
                digest.update(struct.pack("<II", register & 0xFFFFFFFF,
                                          self.mu.reg_read(register) & 0xFFFFFFFF))
            except Exception:
                return None
        return digest.digest()

    def _capture_desktop_snapshot(self, key: bytes) -> None:
        omitted = {"mu", "on_delay_cb", "on_flip_cb", "_desktop_snapshot_capture",
                   "_desktop_snapshot_reached", "_desktop_snapshot_after"}
        state = copy.deepcopy({name: value for name, value in self.__dict__.items()
                               if name not in omitted})
        context = self.mu.context_save()
        memory = tuple(bytes(self.mu.mem_read(address, size))
                       for address, size in self._DESKTOP_MEMORY_RANGES)
        if len(self._DESKTOP_SNAPSHOTS) >= 16:
            self._DESKTOP_SNAPSHOTS.pop(next(iter(self._DESKTOP_SNAPSHOTS)))
        snapshot = (context, memory, state)
        self._DESKTOP_SNAPSHOTS[key] = snapshot
        type(self)._DESKTOP_SNAPSHOT_CAPTURES += 1
        try:
            store_desktop_snapshot(key, snapshot, WORK)
        except Exception:
            pass

    def _restore_desktop_snapshot(self, key: bytes, max_delays: int) -> bool:
        snapshot = self._DESKTOP_SNAPSHOTS.get(key)
        if snapshot is None:
            snapshot = load_desktop_snapshot(key, WORK)
        if snapshot is None:
            return False
        try:
            context, memory, state = snapshot
            if len(memory) != len(self._DESKTOP_MEMORY_RANGES):
                raise ValueError("snapshot memory map differs from this machine")
            self.mu.context_restore(context)
            for (address, size), data in zip(self._DESKTOP_MEMORY_RANGES, memory):
                if len(data) != size:
                    raise ValueError("snapshot memory range has the wrong size")
                self.mu.mem_write(address, data)
            self.__dict__.update(copy.deepcopy(state))
        except Exception:
            self._DESKTOP_SNAPSHOTS.pop(key, None)
            return False
        self._DESKTOP_SNAPSHOTS[key] = snapshot
        self.max_delays = max_delays
        type(self)._DESKTOP_SNAPSHOT_RESTORES += 1
        return True

    def run_from_root_hook(self, max_ticks: int = 12, *, stop_on_root_return: bool = False,
                           max_insns: int = 3_000_000_000) -> None:
        root_return_hook = None
        if stop_on_root_return:
            root_return_hook = self.mu.hook_add(
                UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                begin=0x60443AEC, end=0x60443AEC,
            )
        try:
            self._run_from_root_hook_impl(max_ticks, max_insns=max_insns)
        finally:
            if root_return_hook is not None:
                self.mu.hook_del(root_return_hook)
        self._cache_model_raise_if_unsafe()
        tracker = getattr(self, "_norti_sem_tracker", None)
        if tracker is not None and tracker.deadlock_error is not None:
            raise tracker.deadlock_error

    def _run_from_root_hook_impl(self, max_ticks: int, *, max_insns: int = 3_000_000_000) -> None:
        # R11: The splash cannot be skipped. Keep the full path for startup-sensitive tests.
        splash_budget = 36 if "ENTER.ftx1on" in self.vfs_ui else 24
        max_delays = max_ticks + splash_budget
        snapshot_key = None
        if (type(self)._ALLOW_DESKTOP_SNAPSHOT and max_ticks > 0
                and os.environ.get("FSX_NO_SNAPSHOT") != "1"):
            snapshot_key = self._desktop_snapshot_key()
        self._desktop_snapshot_after = splash_budget + 1
        if snapshot_key is not None and self._restore_desktop_snapshot(snapshot_key, max_delays):
            self._ret(0)
            pc = self.mu.reg_read(UC_ARM_REG_PC) | (
                1 if (self.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
            self.mu.emu_start(pc, 0, count=max_insns)
            return

        self.write_u32(self.syms["fsx_key_state"], 3)
        self.max_delays = max_delays
        self.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        self.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        self._desktop_snapshot_capture = snapshot_key is not None
        self._desktop_snapshot_reached = False
        self.mu.emu_start(ROOT_SITE, 0, count=max_insns)
        if snapshot_key is not None and self._desktop_snapshot_reached:
            self._desktop_snapshot_capture = False
            self._capture_desktop_snapshot(snapshot_key)
            self._ret(0)
            pc = self.mu.reg_read(UC_ARM_REG_PC) | (
                1 if (self.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
            self.mu.emu_start(pc, 0, count=max_insns)

    def stack_high_water(self) -> int:
        buf = bytes(self.mu.mem_read(FSX_STACK_BOTTOM + 64, (FSX_STACK_TOP - FSX_STACK_BOTTOM) - 64))
        for idx, b in enumerate(buf):
            if b != 0xCC:
                return len(buf) - idx
        return 0

    def read_u32(self, addr: int) -> int:
        return struct.unpack("<I", self.mu.mem_read(addr, 4))[0]

    def read_i32(self, addr: int) -> int:
        return struct.unpack("<i", self.mu.mem_read(addr, 4))[0]

    def write_u32(self, addr: int, val: int) -> None:
        self.mu.mem_write(addr, struct.pack("<I", val & 0xFFFFFFFF))

    def open_files_without_system_font(self) -> dict[int, list]:
        """Ignore only the resident desktop FONT.FXF handle."""
        return {
            fd: entry for fd, entry in self.open_files.items()
            if self.file_key_by_fd.get(fd) != "FONT.FXF"
        }


def warm_desktop_snapshot() -> tuple[int, int]:
    if os.environ.get("FSX_NO_SNAPSHOT") == "1":
        return 0, 0
    old_mode = R9Machine._ALLOW_DESKTOP_SNAPSHOT
    captures_before = R9Machine._DESKTOP_SNAPSHOT_CAPTURES
    restores_before = R9Machine._DESKTOP_SNAPSHOT_RESTORES
    machine = None
    R9Machine._ALLOW_DESKTOP_SNAPSHOT = True
    try:
        machine = R9Machine()
        machine.run_from_root_hook(max_ticks=1)
        return (R9Machine._DESKTOP_SNAPSHOT_CAPTURES - captures_before,
                R9Machine._DESKTOP_SNAPSHOT_RESTORES - restores_before)
    finally:
        R9Machine._ALLOW_DESKTOP_SNAPSHOT = old_mode
        if machine is not None:
            del machine
        gc.collect()


class VdcDisplayTimeline:
    """Capture composed visible frames at every VDC state change and animation delay."""

    WIDTH = 800
    HEIGHT = 480
    PIXELS = WIDTH * HEIGHT
    BLACK_OR_UNIFORM_LIMIT = 0.995

    def __init__(self, machine: R9Machine) -> None:
        self.machine = machine
        self.phase = "entry"
        self.layers = {3: True, 4: True, 5: True}
        self.color_key = {3: True, 4: True, 5: True}
        self.read_ptrs = {
            3: FB2_ADDR,
            4: machine.read_u32(GR1_SHADOW_PTR),
            5: machine.read_u32(GR2_SHADOW_PTR),
        }
        self.seen_enter = False
        self.seen_exit = False
        self.stop_at_desktop = False
        self.exit_returns_desktop = False
        self.samples: list[dict[str, object]] = []
        machine.on_vdc_event_cb = self.on_vdc_event
        machine.on_delay_cb = self.on_delay
        self.record("initial")

    def _open_animation(self, suffix: str) -> bool:
        needle = suffix.upper()
        active = any(needle in self.machine.file_key_by_fd.get(fd, "").upper()
                     for fd in self.machine.open_files)
        if active and suffix == "ENTER.ftx1on":
            self.seen_enter = True
        if active and suffix == "EXIT.ftx1off":
            self.seen_exit = True
        return active

    def _stage(self) -> str:
        m = self.machine
        in_anim = m.read_u32(m.syms["fsx"] + 0x120) != 0
        if self.phase == "entry":
            enter_open = self._open_animation("ENTER.ftx1on")
            if m.opendir_calls and not enter_open:
                return "desktop"
            if enter_open or (in_anim and self.seen_enter):
                return "animation"
            return "desktop" if m.opendir_calls else "radio"

        exit_open = self._open_animation("EXIT.ftx1off")
        if exit_open or (in_anim and self.seen_exit):
            return "animation"
        if self.seen_exit and not in_anim:
            return "desktop" if self.exit_returns_desktop else "radio"
        return "application" if self.exit_returns_desktop else "desktop"

    def _compose(self) -> tuple[str, float, dict[str, str]]:
        visible = np.zeros(self.PIXELS, dtype="<u2")
        summaries: dict[str, str] = {}
        for layer, addr in ((3, FB2_ADDR), (4, self.read_ptrs[4]), (5, self.read_ptrs[5])):
            if not self.layers[layer] or addr not in (FB0_ADDR, FB1_ADDR, FB2_ADDR, FB3_ADDR, FB4_ADDR):
                continue
            raw = bytes(self.machine.mu.mem_read(addr, FB_BYTES))
            pixels = np.frombuffer(raw, dtype="<u2")
            summaries[str(layer)] = hashlib.blake2s(raw, digest_size=8).hexdigest()
            if self.color_key[layer]:
                np.copyto(visible, pixels, where=(pixels != 0))
            else:
                visible[:] = pixels
        counts = np.bincount(visible, minlength=65536)
        dominant = float(counts.max()) / self.PIXELS
        digest = hashlib.blake2s(visible.tobytes(), digest_size=12).hexdigest()
        return digest, dominant, summaries

    def record(self, event: str) -> None:
        digest, dominant, summaries = self._compose()
        self.samples.append({
            "phase": self.phase,
            "stage": self._stage(),
            "event": event,
            "digest": digest,
            "dominant_ratio": dominant,
            "layers": dict(self.layers),
            "color_key": dict(self.color_key),
            "read_ptrs": dict(self.read_ptrs),
            "layer_digests": summaries,
        })

    def on_vdc_event(self, _machine: R9Machine, kind: str, layer: int, value: int) -> None:
        if kind == "read" and layer in (4, 5):
            self.read_ptrs[layer] = value
        elif kind == "enable" and layer in self.layers:
            self.layers[layer] = True
        elif kind == "disable" and layer in self.layers:
            self.layers[layer] = False
        elif kind == "color_key" and layer in self.color_key:
            self.color_key[layer] = bool(value)
        self.record(f"vdc:{kind}:{layer}:{value:#x}")

    def on_delay(self, _machine: R9Machine, _count: int) -> None:
        m = self.machine
        # Refresh animation-open state even on delays that do not otherwise
        # produce a VDC event; EXIT can render directly into the current layer.
        self._stage()
        in_anim = m.read_u32(m.syms["fsx"] + 0x120) != 0
        if self.phase == "entry" and in_anim and self.seen_enter:
            self.record("animation-delay")
        elif self.phase == "exit" and in_anim and self.seen_exit:
            self.record("animation-delay")
        elif self.phase == "entry" and self.stop_at_desktop and m.opendir_calls:
            self.record("desktop-delay")
            m.mu.emu_stop()

    def phase_samples(self, phase: str) -> list[dict[str, object]]:
        return [sample for sample in self.samples if sample["phase"] == phase]

    @classmethod
    def assert_no_black_or_uniform(cls, samples: list[dict[str, object]], label: str) -> None:
        bad = [sample for sample in samples
               if float(sample["dominant_ratio"]) >= cls.BLACK_OR_UNIFORM_LIMIT]
        if bad:
            sample = bad[0]
            raise AssertionError(
                f"{label}: black/uniform visible frame at {sample['event']}; "
                f"dominant={float(sample['dominant_ratio']):.5f}, "
                f"stage={sample['stage']}, layers={sample['layers']}, "
                f"layer_digests={sample['layer_digests']}"
            )

    @staticmethod
    def collapsed_stages(samples: list[dict[str, object]]) -> list[str]:
        stages: list[str] = []
        for sample in samples:
            stage = str(sample["stage"])
            if not stages or stages[-1] != stage:
                stages.append(stage)
        return stages


class FSXR9FullTests(unittest.TestCase):
    @staticmethod
    def _seed_verified_cold_code_for_isolated_api_test(m: R9Machine) -> None:
        """Give direct API unit tests the post-loader code image they call."""
        seed_verified_cold_code_for_isolated_api_test(m, m.vfs["SWAP.BIN"])

    @staticmethod
    def _seed_timeline_radio(m: R9Machine) -> None:
        # Use the same nonuniform stock image in front/back buffers so a pointer
        # change remains the same radio scene; eight colors make uniform/black
        # transitions unambiguous to the timeline compositor.
        strip = struct.pack("<8H", 0x0842, 0x18C3, 0x2945, 0x39C6,
                            0x4A48, 0x5AC9, 0x6B4B, 0x7BCD)
        radio = strip * (FB_BYTES // len(strip))
        for addr in (FB0_ADDR, FB1_ADDR, FB2_ADDR, FB3_ADDR, FB4_ADDR):
            m.mu.mem_write(addr, radio)

    def tearDown(self) -> None:
        gc.collect()

    # --- Part A: 14 R4 Regressions ---
    def test_01_r13_single_layer_desktop_disables_gr0_gr1_and_flips_gr2(self) -> None:
        m = R9Machine(use_shadow=True, skip_splash=True)
        m.run_from_root_hook(max_ticks=12)
        self.assertIn(("disable", 3, 0), m.vdc_layer_calls)
        self.assertIn(("disable", 4, 0), m.vdc_layer_calls)
        self.assertIn((5, 0), m.vdc_color_key_calls)
        self.assertGreaterEqual(len(m.flip_calls), 2)
        self.assertEqual(m.flip_calls[0][:4], (0, 5, GR2_SHADOW_PTR, FB0_ADDR))
        self.assertEqual(bytes(m.mu.mem_read(FB2_ADDR, 4096)), m.fb2_pattern)

    def test_02_r13_single_layer_selects_gr2_flm2_when_shadow_zero(self) -> None:
        m = R9Machine(use_shadow=False, use_flm2=True, skip_splash=True)
        m.run_from_root_hook(max_ticks=10)
        self.assertEqual(m.read_u32(m.syms["fsx_gr1_src"]), 2)
        self.assertEqual(m.read_u32(m.syms["fsx_fallback_active"]), 0)
        self.assertGreaterEqual(len(m.flip_calls), 2)
        self.assertTrue(all(call[1] == 5 for call in m.flip_calls))

    def test_03_r13_unidentified_gr2_uses_fb0_fallback_without_gr1_drawing(self) -> None:
        m = R9Machine(use_shadow=False, use_flm2=False, skip_splash=True)
        m.run_from_root_hook(max_ticks=10)
        self.assertEqual(m.read_u32(m.syms["fsx_fallback_active"]), 1)
        self.assertGreaterEqual(len(m.flip_calls), 1)
        self.assertTrue(all(call[1] == 5 for call in m.flip_calls))

    def test_04_r4_stack_canary_and_high_water(self) -> None:
        m = R9Machine(use_shadow=True, skip_splash=True)
        m.vfs["FREQHUD.FXA"] = (SD_APP / "FREQHUD.FXA").read_bytes()
        m.run_from_root_hook(max_ticks=10)
        hw = m.stack_high_water()
        print(f" [stack_high_water={hw} B / 32704 B] ", end="")
        self.assertGreater(hw, 0)
        self.assertLess(hw, 8192)
        self.assertEqual(m.call_thumb(m.syms["check_stack_canary"]), 1)
        m.mu.mem_write(FSX_STACK_BOTTOM + 8, b"\xDE\xAD\xBE\xEF")
        self.assertEqual(m.call_thumb(m.syms["check_stack_canary"]), 0)

    def test_05_r4_exit_button_calls_stock_shutdown_and_back_key_r12(self) -> None:
        m = R9Machine(use_shadow=True, skip_splash=False)
        m.mu.mem_write(KEY_SLOTS, struct.pack("<H", 0x030A))
        m.touch_queue = [(0, 0, 0), (2, 10, 10), (1, 0, 0), (0, 0, 0), (2, 700, 20), (1, 0, 0)]
        m.run_from_root_hook(max_ticks=20)
        self.assertTrue(m.shutdown_called)
        self.assertEqual(m.shutdown_cpsr & 0x20, 0)
        del m
        gc.collect()

        # R12: Cold-boot desktop (no valid SWAP): long-press BACK discarded, short-press BACK stays
        m_cold = R9Machine(use_shadow=True, skip_splash=True)

        def on_cold_delay(mach: R9Machine, n: int) -> None:
            if n == 5:
                mach.invoke_sender(0x030A, 1)
                mach.invoke_sender(0x030A, 2)
                mach.invoke_sender(0x030A, 0)
            elif n == 8:
                self.assertEqual(mach.read_u32(mach.syms["fsx_back_pending"]), 0)
                mach.invoke_sender(0x030A, 1)
                mach.invoke_sender(0x030A, 0)

        m_cold.on_delay_cb = on_cold_delay
        m_cold.run_from_root_hook(max_ticks=15)
        self.assertFalse(m_cold.shutdown_called)
        self.assertEqual(m_cold.root_original_calls, 0)
        del m_cold
        gc.collect()

    def test_06_r4_no_p12_0x604c9d00_stock_s4_and_exact_diff_vs_v2dev(self) -> None:
        if BASELINE_SFL is None or not BASELINE_SFL.is_file():
            self.skipTest("Missing official DISPLAY SFL; set FSX_STOCK_BASELINE_SFL")
        if V2_DEV_DISP_SFL is None or not V2_DEV_DISP_SFL.is_file():
            self.skipTest("Missing Chinese baseline SFL; set FSX_ZH_BASELINE_SFL")
        base_pay, _ = unpack_sfl(BASELINE_SFL.read_bytes())
        v2_pay, _ = unpack_sfl(V2_DEV_DISP_SFL.read_bytes())
        r9_pay, _ = unpack_sfl(DISP_SFL.read_bytes())
        self.assertEqual(len(v2_pay), len(r9_pay))
        self.assertEqual(base_pay[:0x2B40], r9_pay[:0x2B40])
        for addr in (0x604448CC, 0x604448D4, 0x60444D50, 0x60444D58,
                     0x60444EA8, 0x60460BD8, 0x60460D04, 0x60460D94):
            off = addr - IMAGE_BASE
            self.assertEqual(r9_pay[off : off + 4], base_pay[off : off + 4])
        self.assertNotEqual(r9_pay[0x604452B4 - IMAGE_BASE : 0x604452B8 - IMAGE_BASE], bytes.fromhex("c00086e5"))
        self.assertNotEqual(r9_pay[0x60463DBC - IMAGE_BASE : 0x60463DC0 - IMAGE_BASE], bytes.fromhex("000081e5"))
        self.assertNotEqual(r9_pay[0x604C9D00 - IMAGE_BASE : 0x604C9D04 - IMAGE_BASE], bytes.fromhex("55feffeb"))
        allowed = (
            (0x606C2FBC, 0x606CDBC7),
            (SENDER_SITE, SENDER_SITE + 4),
            (ROOT_SITE, ROOT_SITE + 4),
            (TOUCH_GATE, TOUCH_GATE + 4),
            (ROOT_SLEEP_RETURN, ROOT_SLEEP_RETURN + 4),
            (ENC_SEND_SITE, ENC_SEND_SITE + 4),
            (FUNC_CURSOR_SITE, FUNC_CURSOR_SITE + 4),
            (AUDIOCAP_SITE, AUDIOCAP_SITE + 4),
            (0x604452B4, 0x604452B8),
            (0x60463DBC, 0x60463DC0),
            (0x604C9D00, 0x604C9D04),
            # W21: E9 RX hook implements the USB file bridge; TX reuses PROTO_CLAIM.
            (0x604C98F4, 0x604C98F8),
            (0x6041F3A8, 0x6041F3B0),
            (0x604C04D6, 0x604C04D8),
            # V3.0.1 upstream: proto/enc TX hooks, enc_drain_sem_fix, scope hook, NORTi VFP task switch
            (0x604146B4, 0x604146B8),
            (0x604147E0, 0x604147E4),
            (0x60414D50, 0x60414D54),
            (0x60414E54, 0x60414E58),
            (0x60415360, 0x60415364),
            (0x6044500C, 0x60445010),
            (0x604BF700, 0x604BF704),
            (0x604BF880, 0x604BF884),
            (0x604BF9B4, 0x604BF9B8),
            # W2d: FAT_REMOVE directory check bypass gated on fsx_allow_rmdir
            (0x6046BF0C, 0x6046BF10),
            # DECISIONS.md D1 explicitly authorizes the second code region.
            (0x6052C670, 0x6052F148),
        )
        # The boot-screen version caption is data only: exactly the generated block may differ.
        import startup_caption
        caption = startup_caption.build_caption(
            v2_pay, startup_caption.firmware_version(Path(__file__).with_name("fsx_shell.c")))
        caption_at = startup_caption.CAPTION_OFFSET
        self.assertEqual(r9_pay[caption_at:caption_at + len(caption)], caption)
        allowed += ((IMAGE_BASE + caption_at, IMAGE_BASE + caption_at + len(caption)),)
        for idx, (a, b) in enumerate(zip(v2_pay, r9_pay)):
            if a != b:
                addr = IMAGE_BASE + idx
                self.assertTrue(any(lo <= addr < hi for lo, hi in allowed),
                                f"Unexpected diff vs v2-dev at {addr:#x}")

    def test_07_r4_key_chain_wup_tsk_call_state(self) -> None:
        m = R9Machine()
        m.invoke_sender(0x0322, 1)
        m.invoke_sender(0x0322, 2)
        self.assertEqual(m.read_u32(m.syms["fsx_key_state"]), 3)
        self.assertEqual(len(m.wup_calls), 1)
        self.assertEqual(m.wup_calls[0][0], 64)
        self.assertEqual(m.wup_calls[0][1] & 0x20, 0)

    def test_08_r4_sender_short_press_interleave_and_page_50(self) -> None:
        m = R9Machine()
        m.invoke_sender(0x0322, 1)
        self.assertEqual(m.read_u32(m.syms["fsx_key_state"]), 1)
        m.invoke_sender(0x030A, 1)
        m.invoke_sender(0x0322, 0)
        self.assertEqual(m.read_u32(m.syms["fsx_key_state"]), 0)
        self.assertEqual(m.sender_body_calls, [(0x0322, 1), (0x030A, 1), (0x0322, 0)])

        page = R9Machine()
        page.mu.mem_write(0x607C07CA, b"\x01")
        rewritten = []
        h1 = page.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: page._ret(1), begin=0x6042A368, end=0x6042A368)
        h2 = page.mu.hook_add(
            UC_HOOK_CODE,
            lambda uc, _a, _s, _d: rewritten.append(bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_SP), 5))),
            begin=0x60412940, end=0x60412940,
        )
        page.invoke_sender(0x0322, 1)
        page.invoke_sender(0x0322, 0)
        page.mu.hook_del(h1)
        page.mu.hook_del(h2)
        self.assertEqual([f[:4] for f in rewritten], [bytes((0xE0, 1, 0x12, 0x51)), bytes((0xE0, 0, 0x12, 0x51))])

    def test_09_r4_active_sender_swallows_non_power_keys(self) -> None:
        m = R9Machine(skip_splash=True)
        m.run_from_root_hook(max_ticks=10)
        before_calls = list(m.sender_body_calls)
        before_events = list(m.sender_events)
        for code, sub in ((0x0322, 0), (0x030A, 1), (0x0323, 2), (0x0300, 1)):
            m.invoke_sender(code, sub)
        self.assertEqual(m.sender_body_calls, before_calls)
        self.assertEqual(m.sender_events, before_events)

    def test_10_r4_non_func_sender_exhaustively_equivalent_35x3x2(self) -> None:
        if BASELINE_SFL is None or not BASELINE_SFL.is_file():
            self.skipTest("Missing official DISPLAY SFL; set FSX_STOCK_BASELINE_SFL")
        base_payload, info = unpack_sfl(BASELINE_SFL.read_bytes())
        self.assertTrue(info["crc_matches"])
        off = SENDER_SITE - IMAGE_BASE
        for page50 in (False, True):
            cand = R9Machine()
            stock = R9Machine()
            stock.mu.mem_write(SENDER_SITE, base_payload[off : off + 4])
            if page50:
                cand.mu.mem_write(0x607C07CA, b"\x01")
                stock.mu.mem_write(0x607C07CA, b"\x01")
                cand.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: cand._ret(1), begin=0x6042A368, end=0x6042A368)
                stock.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: stock._ret(1), begin=0x6042A368, end=0x6042A368)
            for code in range(0x0300, 0x0324):
                if code == 0x0322:
                    continue
                for sub in range(3):
                    ce0, se0 = len(cand.sender_events), len(stock.sender_events)
                    cand.invoke_sender(code, sub)
                    stock.invoke_sender(code, sub)
                    self.assertEqual(cand.sender_events[ce0:], stock.sender_events[se0:])
                    for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                                UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_CPSR):
                        self.assertEqual(cand.mu.reg_read(reg), stock.mu.reg_read(reg))
            self.assertEqual(cand.mu.mem_read(0x607C0000, 0x240000), stock.mu.mem_read(0x607C0000, 0x240000))

    def test_11_r4_queue_overflow_flushes_and_returns_idle(self) -> None:
        m = R9Machine()
        m.invoke_sender(0x0322, 1)
        for i in range(16):
            m.invoke_sender(0x0300 + i, 1)
        self.assertEqual(m.read_u32(m.syms["fsx_key_state"]), 0)
        m.invoke_sender(0x0322, 2)
        m.invoke_sender(0x0322, 0)
        self.assertEqual(m.sender_body_calls[-2:], [(0x0322, 2), (0x0322, 0)])

    def test_12_r4_touch_gate_byte_equivalent_and_legacy_ee_ef_filter(self) -> None:
        m = R9Machine()
        ptr = 0x60FE0000

        def invoke_gate(frame: bytes, active: int) -> None:
            m.mu.mem_write(ptr, frame)
            m.write_u32(m.syms["fsx_active"], active)
            m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
            m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
            m.mu.reg_write(UC_ARM_REG_R0, ptr)
            m.mu.reg_write(UC_ARM_REG_R1, len(frame))
            h = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(), begin=0x60423478, end=0x60423478)
            m.mu.emu_start(TOUCH_GATE, SENTINEL_RET, count=10_000)
            m.mu.hook_del(h)

        invoke_gate(bytes((0xE0, 1, 0x05, 0x96, 0x7F)), 0)
        invoke_gate(bytes((0xE0, 1, 0x05, 0x97, 0x7F)), 0)
        self.assertEqual(m.sender_events, [])
        samples = [
            bytes((0xE0, 1, 0x05, 0x98, 0x7F)),
            bytes((0xE0, 1, 0x03, 0x22, 0x00)),
            bytes((0xE1, 0x02, 0x00, 0x01, 0x00)),
            bytes((0xE0, 0x01, 0x00)),
            bytes((0xE0, 0x01, 0x00, 0x06, 0x00)),
        ]
        for f in samples:
            invoke_gate(f, 0)
        self.assertEqual(m.sender_events, [(f, len(f)) for f in samples])
        invoke_gate(bytes((0xE0, 1, 0x03, 0x22, 0x7F)), 1)
        self.assertEqual(len(m.sender_events), len(samples))

    def test_13_r4_root_hook_without_request_preserves_original_call(self) -> None:
        m = R9Machine()
        incoming = (0x11111111, 0x22222222, 0x33333333, 0x44444444)
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
        for reg, val in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), incoming):
            m.mu.reg_write(reg, val)
        h = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(), begin=0x60443AEC, end=0x60443AEC)
        m.mu.emu_start(ROOT_SITE, SENTINEL_RET, count=100_000)
        m.mu.hook_del(h)
        self.assertEqual(m.root_original_calls, 1)
        self.assertEqual(m.root_target_lr, 0x60443AEC)
        self.assertEqual(m.root_target_regs, incoming)

    def test_14_r4_root_sleep_return_replays_original_ldr_and_preserves_regs(self) -> None:
        m = R9Machine()
        m.write_u32(m.syms["fsx_key_state"], 0)
        m.mu.reg_write(UC_ARM_REG_CPSR, 0xA000001F)
        m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        m.mu.reg_write(UC_ARM_REG_LR, ROOT_SLEEP_RETURN)
        m.mu.reg_write(UC_ARM_REG_R0, 0x11111111)
        m.mu.reg_write(UC_ARM_REG_R1, 0x22222222)
        m.mu.reg_write(UC_ARM_REG_R2, 0x33333333)
        m.mu.reg_write(UC_ARM_REG_R3, 0x44444444)
        m.mu.reg_write(UC_ARM_REG_R12, 0xCCCCCCCC)
        h = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(), begin=0x60443B18, end=0x60443B18)
        m.mu.emu_start(ROOT_SLEEP_RETURN, SENTINEL_RET, count=10_000)
        m.mu.hook_del(h)
        self.assertEqual(m.mu.reg_read(UC_ARM_REG_PC), 0x60443B18)
        self.assertEqual(m.mu.reg_read(UC_ARM_REG_R0), m.read_u32(0x60443DB0))
        self.assertEqual(m.mu.reg_read(UC_ARM_REG_R1), 0x22222222)
        self.assertEqual(m.mu.reg_read(UC_ARM_REG_R12), 0xCCCCCCCC)
        self.assertEqual(m.mu.reg_read(UC_ARM_REG_CPSR) & 0xF0000000, 0xA0000000)

    # --- Part B: 8 R5 Regressions ---
    def test_15_r5_256_label_equivalence_vs_v17(self) -> None:
        def run_all_256(sfl_path: Path) -> dict[int, tuple[int, str]]:
            payload, _ = unpack_sfl(sfl_path.read_bytes())
            mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
            mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A9)
            mu.mem_map(0x60000000, 0x00A00000, UC_PROT_ALL)
            mu.mem_write(IMAGE_BASE, payload[: min(len(payload), 0x002E0000)])
            tbl = 0x60700000
            for idx in range(0xBD):
                s_addr = 0x60701000 + idx * 16
                mu.mem_write(s_addr, f"STK_{idx:02X}\x00".encode("ascii"))
                mu.mem_write(tbl + idx * 4, struct.pack("<I", s_addr))
            res = {}
            for bid in range(256):
                mu.reg_write(UC_ARM_REG_CPSR, 0x3F)
                mu.reg_write(UC_ARM_REG_SP, 0x606CD000)
                mu.reg_write(UC_ARM_REG_R0, tbl)
                mu.reg_write(UC_ARM_REG_R4, bid)
                mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET | 1)
                mu.emu_start(0x6041F3A4 | 1, SENTINEL_RET, count=200)
                ptr = mu.reg_read(UC_ARM_REG_R1)
                txt = ""
                if 0x60000000 <= ptr < 0x609FFF00:
                    raw = bytes(mu.mem_read(ptr, 32))
                    nul = raw.find(b"\x00")
                    txt = raw[:nul].decode("ascii", errors="replace") if nul >= 0 else ""
                res[bid] = (ptr, txt)
            return res

        if V17_DISP_SFL is None or not V17_DISP_SFL.is_file():
            self.skipTest("Missing baseline DISPLAY SFL; set FSX_ZH_BASELINE_SFL or FSX_V17_DISPLAY_SFL")
        v17_res = run_all_256(V17_DISP_SFL)
        r9_res = run_all_256(DISP_SFL)
        for bid in list(range(0x00, 0xBD)) + list(range(0xE0, 0xEE)):
            self.assertEqual(r9_res[bid], v17_res[bid])
        self.assertEqual(r9_res[0xEE][1], "APP")
        for bid in list(range(0xBD, 0xE0)) + list(range(0xEF, 0x100)):
            self.assertEqual(r9_res[bid][1], "")

    def test_16_r5_app_softkey_main_screen_intercept_and_non_main_passthrough(self) -> None:
        m = R9Machine()
        m.mu.mem_write(RADIO_INIT_BUF + 0x26 + 3 * 14, b"\xee")

        def send_frame(frame: bytes) -> None:
            m.mu.mem_write(0x607E1000, frame)
            m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
            m.mu.reg_write(UC_ARM_REG_R0, 0x607E1000)
            m.mu.reg_write(UC_ARM_REG_R1, len(frame))
            m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
            m.mu.emu_start(TOUCH_GATE, 0x60423478, count=300)

        app_press = bytes([0xE0, 0x01, 0x00, 0x03, 0x00])
        app_rel = bytes([0xE0, 0x00, 0x00, 0x03, 0x00])
        for off, val in ((2, 1), (8, 1), (0x0F, 1), (0x0B, 0x20)):
            g = bytearray(16)
            g[off] = val
            m.mu.mem_write(UI_SCREEN_GUARD, bytes(g))
            before = len(m.sender_events)
            send_frame(app_press)
            send_frame(app_rel)
            self.assertEqual(m.sender_events[before:], [(app_press, 5), (app_rel, 5)])
            self.assertEqual(m.read_u32(m.syms["fsx_key_state"]), 0)

        m.mu.mem_write(UI_SCREEN_GUARD, bytes(16))
        before = len(m.sender_events)
        send_frame(app_press)
        send_frame(app_rel)
        self.assertEqual(len(m.sender_events), before)
        self.assertEqual(m.read_u32(m.syms["fsx_key_state"]), 3)

    def test_17_v3_demo_launch_present_and_return(self) -> None:
        m = R9Machine(skip_splash=False)
        m.vfs["DEMO.FXA"] = (SD_APP / "DEMO.FXA").read_bytes()
        m.vfs_ui["ENTER.ftx1on"] = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        m.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()
        captured = {}
        m.touch_queue = []

        def on_delay(mach: R9Machine, cnt: int) -> None:
            if cnt == 1:
                # Startup now skips missing animation files; queue the interaction after the desktop first draws.
                mach.touch_queue.extend([
                    (2, 250, 148), (1, 0, 0), (0, 0, 0),
                    (2, 400, 380), (1, 0, 0), (0, 0, 0),
                    (2, 700, 20), (1, 0, 0),
                ])
            if cnt == 18:
                front = mach.flip_calls[-1][3]
                captured["demo"] = save_rgb565_png(bytes(mach.mu.mem_read(front, FB_BYTES)), PNG_DIR / "r9_demo_v1.png")

        m.on_delay_cb = on_delay
        m.run_from_root_hook(max_ticks=45)
        self.assertTrue(m.shutdown_called)
        self.assertEqual(captured.get("demo"), 0)
        self.assertEqual(len(m.open_files), 0)

    def test_18_r5_sd_busy_and_bad_v3_crc_rejection(self) -> None:
        m1 = R9Machine(skip_splash=True)
        m1.sd_busy = True
        m1.run_from_root_hook(max_ticks=12, stop_on_root_return=True)
        self.assertEqual(m1.read_u32(m1.syms["fsx_active"]), 0,
                         "Without a readable SWAP cold image, FSX must fail closed.")
        self.assertEqual(m1.root_original_calls, 1)
        self.assertEqual(m1.opendir_calls, 0, "A fail-closed startup must not scan plugin files.")
        self.assertEqual(m1.open_files_without_system_font(), {})
        self.assertEqual(m1.delay_args, [100], "The mismatch prompt must be shown before returning.")
        self.assertEqual(bytes(m1.mu.mem_read(COLD_REGION_START, COLD_REGION_END - COLD_REGION_START)),
                         b"\xFF" * (COLD_REGION_END - COLD_REGION_START))
        self.assertEqual(plugin_launch_dcache_clean_calls(m1), [])

        m2 = R9Machine(skip_splash=False)
        bad = bytearray((SD_APP / "DEMO.FXA").read_bytes())
        code_offset = struct.unpack_from("<I", bad, 36)[0]
        bad[code_offset + 3] ^= 0xFF
        m2.vfs["DEMO.FXA"] = bytes(bad)
        m2.touch_queue = [(0, 0, 0), (2, 10, 10), (1, 0, 0), (0, 0, 0), (2, 250, 148), (1, 0, 0)]
        m2.run_from_root_hook(max_ticks=18)
        self.assertEqual(plugin_launch_dcache_clean_calls(m2), [])
        self.assertEqual(m2.open_files_without_system_font(), {})

    def test_19_r5_radio_state_15_opcode_gate_blocks_0x43(self) -> None:
        m = R9Machine()
        bad_pkt = bytearray(0x13A)
        bad_pkt[0] = 0x43
        struct.pack_into(">I", bad_pkt, 0x0A, 0xDEADBEEF)
        m.mu.mem_write(SNAPSHOT, bytes(bad_pkt))
        out_addr = 0x607E2000
        m.call_thumb(m.syms["api_get_radio_state"], out_addr)
        valid, _vfo, _tx, main_hz, sub_hz = struct.unpack("<5I", m.mu.mem_read(out_addr, 20))
        self.assertEqual((valid, main_hz, sub_hz), (1, 14074019, 145775000))

    def test_20_r5_pool_alloc_excludes_stack_font_atlas_b2_and_fb2(self) -> None:
        m = R9Machine()
        self._seed_verified_cold_code_for_isolated_api_test(m)
        m.call_thumb(m.syms["init_stack_canary"])
        font_blob = m.vfs_ui.get("FONT.FXF")
        self.assertIsNotNone(font_blob, "Frozen SD image must contain UI/FONT.FXF")
        m.call_thumb(m.syms["init_api_tables"])
        reads_before = len(m.fread_calls)
        module_image_bytes, module_bss_bytes = struct.unpack_from("<II", m.vfs_ui["FSX.ftx1sys"], 20)
        # The loader reads, checksums twice, and clears the larger v3.1.6b module.
        module_load_step_budget = 2_000_000 + (module_image_bytes + module_bss_bytes) * 64
        self.assertEqual(m.call_thumb(m.syms["load_v3_font_module"],
                                      count=module_load_step_budget), 1)
        m.call_thumb(m.syms["load_sd_font_atlas"], count=10_000_000)
        font_reads = [row for row in m.fread_calls[reads_before:]
                      if row[4] == "FONT.FXF"]
        self.assertEqual(len(font_reads), 2, "Mount reads only the FTX1 header and index.")
        index_bytes = struct.unpack_from("<I", font_blob, 40)[0]
        self.assertEqual([(pos, count) for _fd, pos, count, _sp, _key in font_reads],
                         [(0, 64), (64, index_bytes)])
        self.assertGreater(len(font_blob), 64 * 1024,
                           "The SD font stays larger than its bounded RAM workspace.")

        m.call_thumb(m.syms["pool_reset"])
        pool_seg = m.syms["pool_segs"]
        pool_start = m.read_u32(pool_seg)
        pool_size = m.read_u32(pool_seg + 4)
        pool_end = pool_start + pool_size
        font_start = 0x608E278C
        font_end = 0x608F278C
        module_start = 0x60904780
        module_end = 0x6091C780
        self.assertEqual(pool_start, font_end)
        self.assertEqual(pool_end, module_start)
        self.assertEqual(m.read_u32(m.syms["fsx_font_service"]) != 0, True)

        info = 0x607E2000
        self.assertEqual(m.call_thumb(
            m.syms["api_get_fsx_mem_info"],
            info, info + 4, info + 8, info + 12, info + 16, info + 20,
        ), 1)
        stack_bottom, stack_size = struct.unpack("<2I", m.mu.mem_read(info, 8))
        pool_total = m.read_u32(info + 20)
        stack_top = stack_bottom + stack_size
        self.assertLess(pool_start, pool_end)
        self.assertLessEqual(pool_end, stack_bottom)

        allocated = []
        while True:
            p = m.call_thumb(m.syms["api_pool_alloc"], 16384, 16)
            if p == 0:
                break
            allocated.append(p)
            self.assertFalse(p < stack_top and (p + 16384) > stack_bottom)
            self.assertFalse(p < font_end and (p + 16384) > font_start)
            self.assertFalse(p < module_end and (p + 16384) > module_start)
            self.assertFalse(p < B2_END and (p + 16384) > B2_START)
            self.assertFalse(p < FB2_ADDR + FB_BYTES and (p + 16384) > FB2_ADDR)
            self.assertFalse(p < 0x60A00000 and (p + 16384) > A_TAIL_CANARY_ADDR)
        self.assertGreater(len(allocated), 0)
        self.assertLessEqual(len(allocated) * 16384, pool_total,
                             "pool allocations must stay within the reported R13 pool capacity")
        self.assertEqual(m.call_thumb(m.syms["api_check_canary"]), 1)

    def test_21_r5_vfp_cpacr_stuck_zero_graceful_fallback(self) -> None:
        m = R9Machine(skip_splash=False)
        m.emulate_cpacr = False
        m.vfs["FREQHUD.FXA"] = (SD_APP / "FREQHUD.FXA").read_bytes()
        m.touch_queue = [
            (0, 0, 0), (2, 10, 10), (1, 0, 0),
            (0, 0, 0), (2, 250, 148), (1, 0, 0),
            (0, 0, 0), (2, 560, 20), (0, 0, 0),
            (0, 0, 0), (2, 700, 20), (1, 0, 0),
        ]
        m.run_from_root_hook(max_ticks=45)
        self.assertTrue(m.shutdown_called)
        self.assertEqual(m.mu.reg_read(UC_ARM_REG_FPEXC), 0)

    def test_22_r5_fxv3_packages_and_data_animation_artifacts(self) -> None:
        for name in ("DEMO.FXA", "FREQHUD.FXA", "VFPBENCH.FXA"):
            package = SD_APP / name
            self.assertEqual(package.read_bytes()[:4], b"FXV3")
        self.assertEqual(inspect_animation(SD_APP / "UI" / "ENTER.ftx1on")["frames"], 36)
        self.assertEqual(inspect_animation(SD_APP / "UI" / "EXIT.ftx1off")["frames"], 20)
        self.assertFalse((SD_APP / "SPLASH.FXS").exists())
        self.assertFalse((SD_APP / "EXIT.FXS").exists())

    # --- Part C: 8 R6 Feature Regressions ---
    def test_23_r6_data_animation_playback_keyframes_and_gif(self) -> None:
        m = R9Machine(skip_splash=False)
        m.vfs_ui["ENTER.ftx1on"] = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        gif_frames: list[Image.Image] = []

        def on_flip(mach: R9Machine, n: int, fb_addr: int) -> None:
            if n in (1, 8, 16, 24, 32):
                img, z = fb_to_image(bytes(mach.mu.mem_read(fb_addr, FB_BYTES)))
                # R13 single-layer GR2 allows pure black frames in an optional data animation.
                gif_frames.append(img)
                if n in (1, 16, 32):
                    img.save(PNG_DIR / f"splash_kf_{n:02d}.png")

        m.on_flip_cb = on_flip
        m.run_from_root_hook(max_ticks=40)
        self.assertGreaterEqual(len(gif_frames), 5)
        gif_frames[0].save(PNG_DIR / "splash_preview.gif", save_all=True, append_images=gif_frames[1:], duration=140, loop=0)

    def test_24_r6_splash_touch_does_not_skip_full_animation(self) -> None:
        m = R9Machine(skip_splash=False)
        m.vfs_ui["ENTER.ftx1on"] = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        injected = False

        def inject_during_splash(mach: R9Machine, n: int, _fb: int) -> None:
            nonlocal injected
            if n == 4 and not injected:
                injected = True
                mach.touch_queue = [(2, 400, 240), (1, 0, 0), (0, 0, 0)]

        m.on_flip_cb = inject_during_splash
        m.run_from_root_hook(max_ticks=45)
        self.assertTrue(injected)
        self.assertGreaterEqual(len(m.flip_calls), 36)
        self.assertEqual(sum(path.endswith("ENTER.ftx1on") for path, _mode in m.open_modes), 1)
        self.assertEqual(m.touch_queue, [])
        self.assertEqual(m.open_files_without_system_font(), {})

    def test_25_r13_missing_or_corrupt_animation_skips_and_sample_runs(self) -> None:
        m1 = R9Machine(skip_splash=False)
        m1.run_from_root_hook(max_ticks=12)
        # The platform may probe the optional SD file; absence must leave no open handle or playback.
        self.assertTrue(any(path.endswith("ENTER.ftx1on") for path, _mode in m1.open_modes))
        self.assertEqual(m1.open_files_without_system_font(), {})
        self.assertNotIn("run_builtin_splash", m1.syms)

        m2 = R9Machine(skip_splash=False)
        m2.vfs_ui["ENTER.ftx1on"] = b"bad"
        m2.run_from_root_hook(max_ticks=12)
        self.assertEqual(m2.open_files_without_system_font(), {})

        m3 = R9Machine(skip_splash=False)
        m3.vfs_ui["ENTER.ftx1on"] = (WORK / "samples" / "RADAR.ftx1on").read_bytes()
        m3.run_from_root_hook(max_ticks=14)
        self.assertEqual(sum(path.endswith("ENTER.ftx1on") for path, _mode in m3.open_modes), 1)

    def test_26_r13_two_page_desktop_uses_func_dial_not_touch_arrows(self) -> None:
        m = R9Machine(skip_splash=False)
        app = (SD_APP / "FREQHUD.FXA").read_bytes()
        for k in range(10):
            m.vfs[f"APP{k:02d}.FXA"] = app
        captured: dict[str, bytes] = {}
        injected = {"done": False}

        def on_delay(mach: R9Machine, cnt: int) -> None:
            if cnt == 25 and mach.flip_calls:
                front = mach.flip_calls[-1][3]
                captured["p1"] = bytes(mach.mu.mem_read(front, FB_BYTES))
                if not injected["done"]:
                    mach.mu.mem_write(mach.syms["fsx_enc_accum"] + 3 * 4, struct.pack("<i", 1))
                    injected["done"] = True
            elif cnt == 27 and mach.flip_calls:
                front = mach.flip_calls[-1][3]
                captured["p2"] = bytes(mach.mu.mem_read(front, FB_BYTES))

        m.on_delay_cb = on_delay
        m.run_from_root_hook(max_ticks=40)
        self.assertTrue(injected["done"])
        self.assertIn("p1", captured)
        self.assertIn("p2", captured)
        self.assertNotEqual(captured["p1"], captured["p2"], "FUNC dial did not change desktop page.")
        save_rgb565_png(captured["p1"], PNG_DIR / "desktop_page1.png")
        save_rgb565_png(captured["p2"], PNG_DIR / "desktop_page2.png")
        self.assertEqual(m.call_thumb(m.mod_syms["launcher_hit_btn"], 760, 430), 0,
                         "Touch coordinates in the old arrow area must not change pages.")
        self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 0, 0) & 0xFFFFFFFF, 0xFFFFFFFE)
        self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 0, 9), 8)
        self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 1, 0), 9)

    def test_27_r6_icon_press_zoom_freqhud_and_return_anim(self) -> None:
        m = R9Machine(skip_splash=False)
        m.vfs["FREQHUD.FXA"] = (SD_APP / "FREQHUD.FXA").read_bytes()
        m.touch_queue = []
        active_ticks = [0]

        def drive_app_back(machine: R9Machine, cnt: int) -> None:
            if cnt == 1:
                machine.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
            if machine.read_u32(machine.syms["fsx"] + 0x124) != 0:
                active_ticks[0] += 1
                if active_ticks[0] == 20:
                    machine.touch_queue.extend([(2, 580, 20), (1, 0, 0), (0, 0, 0)])

        m.on_delay_cb = drive_app_back
        m.run_from_root_hook(max_ticks=120)
        self.assertGreaterEqual(len(m.dcache_clean_calls), 1, "FREQHUD was not launched.")
        self.assertEqual(m.read_u32(m.syms["fsx"] + 0x124), 0,
                         "FREQHUD must return to the desktop after the Back tap.")
        self.assertEqual(m.open_files_without_system_font(), {})
        front = m.flip_calls[-1][3]
        self.assertEqual(save_rgb565_png(bytes(m.mu.mem_read(front, FB_BYTES)),
                                         PNG_DIR / "return_desktop.png"), 0)

    def test_28_r6_vfpbench_execution_and_return(self) -> None:
        m = R9Machine(skip_splash=False)
        m.vfs["VFPBENCH.FXA"] = (SD_APP / "VFPBENCH.FXA").read_bytes()
        m.touch_queue = [
            (0, 0, 0), (2, 10, 10), (1, 0, 0),
            (0, 0, 0), (2, 250, 148), (1, 0, 0),
            (0, 0, 0), (0, 0, 0), (2, 560, 20), (0, 0, 0),
        ]
        m.run_from_root_hook(max_ticks=80)
        self.assertGreaterEqual(len(m.dcache_clean_calls), 1, "VFPBENCH was not launched.")
        self.assertEqual(m.open_files_without_system_font(), {})
        front = m.flip_calls[-1][3]
        self.assertEqual(save_rgb565_png(bytes(m.mu.mem_read(front, FB_BYTES)),
                                         PNG_DIR / "vfpbench_running.png"), 0)

    def test_29_r6_reject_corrupt_icon_bad_header_and_oversize(self) -> None:
        m = R9Machine(skip_splash=True)
        m.vfs["GOOD.FXA"] = (SD_APP / "FREQHUD.FXA").read_bytes()
        bad_ico = bytearray((SD_APP / "VFPBENCH.FXA").read_bytes())
        bad_ico[120] ^= 0xFF
        m.vfs["BADICO.FXA"] = bytes(bad_ico)
        oversize = bytearray((SD_APP / "DEMO.FXA").read_bytes())
        struct.pack_into("<I", oversize, 16, 0x000D0000)
        m.vfs["BIG.FXA"] = bytes(oversize)
        m.vfs["BADMAG.FXA"] = b"NOPE" + b"\x00" * 100
        m.vfs["OLDV1.ftx1app"] = b"FXA1" + b"\x00" * 128
        m.run_from_root_hook(max_ticks=30)
        self.assertEqual(m.open_files_without_system_font(), {})
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1,
                         "An FXA1 file must be rejected without stopping FSX.")
        self.assertGreater(m.read_u32(m.syms["fsx"] + 0x60), 0,
                           "The removed v1 file must appear in the rejection count.")
        front = m.flip_calls[-1][3]
        self.assertEqual(save_rgb565_png(bytes(m.mu.mem_read(front, FB_BYTES)), PNG_DIR / "desktop_rejected.png"), 0)

    def test_30_r6_empty_sd_state_and_rescan(self) -> None:
        m = R9Machine(skip_splash=False)
        m.touch_queue = [(0, 0, 0), (2, 10, 10), (1, 0, 0), (0, 0, 0), (2, 570, 24), (1, 0, 0)]
        m.run_from_root_hook(max_ticks=35)
        self.assertGreaterEqual(m.opendir_calls, 2)
        front = m.flip_calls[-1][3]
        self.assertEqual(save_rgb565_png(bytes(m.mu.mem_read(front, FB_BYTES)), PNG_DIR / "desktop_empty.png"), 0)

    # --- Part D: 5 R7 P0 & P1 Verification Tests ---
    def test_31_r7_p0_1_real_touch_up_ev1_zero_zero_clicks_not_drags(self) -> None:
        m = R9Machine(skip_splash=False)
        m.vfs["FREQHUD.FXA"] = (SD_APP / "FREQHUD.FXA").read_bytes()
        m.touch_queue = [
            (0, 0, 0), (2, 10, 10), (1, 0, 0),
            (0, 0, 0),
            (2, 250, 148),
            (3, 260, 150),
            (1, 0, 0),
            (0, 0, 0), (2, 560, 20), (0, 0, 0),
            (0, 0, 0),
            (2, 700, 22),
            (1, 0, 0),
        ]
        m.run_from_root_hook(max_ticks=40)
        self.assertGreaterEqual(len(m.dcache_clean_calls), 1)
        self.assertTrue(m.shutdown_called)

    def test_32_r7_p0_2_leftover_app_tap_does_not_shorten_splash(self) -> None:
        m = R9Machine(skip_splash=False)
        m.vfs_ui["ENTER.ftx1on"] = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        m.touch_queue = [(3, 400, 450), (1, 0, 0), (0, 0, 0)]
        m.run_from_root_hook(max_ticks=45)
        self.assertGreaterEqual(len(m.flip_calls), 36)

    def test_33_r7_p0_3_physical_power_key_0x031f_passes_through_while_active(self) -> None:
        m = R9Machine(skip_splash=True)
        m.run_from_root_hook(max_ticks=10)
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1)
        before_body = len(m.sender_body_calls)
        before_ev = len(m.sender_events)
        for sub in (1, 2, 0):
            m.invoke_sender(0x031F, sub)
        self.assertEqual(m.sender_body_calls[before_body:], [(0x031F, 1), (0x031F, 2), (0x031F, 0)])
        self.assertEqual(
            m.sender_events[before_ev:],
            [(b"\xe0\x01\x03\x1f\x00", 5), (b"\xe0\x02\x03\x1f\x00", 5)],
        )

    def test_34_r7_p1_idle_10s_zero_redraws(self) -> None:
        m = R9Machine(skip_splash=False)
        m.vfs["FREQHUD.FXA"] = (SD_APP / "FREQHUD.FXA").read_bytes()
        m.touch_queue = [(0, 0, 0), (2, 10, 10), (1, 0, 0)]
        flips_after_desktop = []

        def on_delay(mach: R9Machine, cnt: int) -> None:
            if cnt == 30:
                flips_after_desktop.append(len(mach.flip_calls))

        m.on_delay_cb = on_delay
        m.run_from_root_hook(max_ticks=512)
        self.assertEqual(len(flips_after_desktop), 1)
        self.assertEqual(len(m.flip_calls), flips_after_desktop[0])

    def test_35_r7_p1_paged_font_load_and_corrupt_fallback(self) -> None:
        m1 = R9Machine(skip_splash=True, load_font=True)
        m1.run_from_root_hook(max_ticks=30)
        self.assertEqual(m1.open_files_without_system_font(), {},
                         "Paged font misses must not leak non-font handles.")
        self.assertLessEqual(len(m1.open_files), 1,
                             "At most the single lazy-yield FONT.FXF handle may remain open.")

        m2 = R9Machine(skip_splash=True, load_font=False)
        bad_fxf = bytearray((SD_APP / "UI" / "FONT.FXF").read_bytes())
        bad_fxf[100] ^= 0xFF
        m2.vfs_ui["FONT.FXF"] = bytes(bad_fxf)
        m2.run_from_root_hook(max_ticks=30)
        self.assertEqual(len(m2.open_files), 0)
        front = m2.flip_calls[-1][3]
        self.assertEqual(save_rgb565_png(bytes(m2.mu.mem_read(front, FB_BYTES)), PNG_DIR / "desktop_font_fallback.png"), 0)

    # --- Part E: 3 R8 Regression Tests ---
    def test_36_r8_splash_to_desktop_dual_buffer_identical_and_no_flicker(self) -> None:
        m = R9Machine(skip_splash=False)
        m.vfs_ui["ENTER.ftx1on"] = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        m.vfs["FREQHUD.FXA"] = (SD_APP / "FREQHUD.FXA").read_bytes()
        flips_after_radio = []
        body_hash_initial = []
        warmup_addr = m.mod_syms["icon_secondary_warmup"]
        prefetch_addr = m.mod_syms["icon_prefetch_step"] & ~1
        warmup_held = {"value": False}

        def hold_cache_until_after_splash(uc, _address: int, _size: int, _user_data: object) -> None:
            if (not warmup_held["value"] and
                    m.read_u32(m.syms["fsx"] + 0x284) != 0):
                m.write_u32(warmup_addr, 0x7FFFFFFF)
                warmup_held["value"] = True

        m.mu.hook_add(UC_HOOK_CODE, hold_cache_until_after_splash,
                      begin=prefetch_addr, end=prefetch_addr)

        def on_delay(mach: R9Machine, cnt: int) -> None:
            if cnt == 45:
                fb1 = bytes(mach.mu.mem_read(FB1_ADDR, FB_BYTES))
                fb4 = bytes(mach.mu.mem_read(FB4_ADDR, FB_BYTES))
                self.assertEqual(fb1, fb4)
                body_hash_initial.append(fb1[80 * 800 * 2:])
                mach.mu.mem_write(RADIO_INIT_BUF + 0xCF, bytes([0x30]))
            elif cnt == 47:
                fb1 = bytes(mach.mu.mem_read(FB1_ADDR, FB_BYTES))
                fb4 = bytes(mach.mu.mem_read(FB4_ADDR, FB_BYTES))
                self.assertEqual(fb1, fb4)
                self.assertEqual(fb1[80 * 800 * 2:], body_hash_initial[0])
                mach.mu.mem_write(RADIO_INIT_BUF + 0xCF, bytes([0x55]))
            elif cnt == 49:
                fb1 = bytes(mach.mu.mem_read(FB1_ADDR, FB_BYTES))
                fb4 = bytes(mach.mu.mem_read(FB4_ADDR, FB_BYTES))
                self.assertEqual(fb1, fb4)
                self.assertEqual(fb1[80 * 800 * 2:], body_hash_initial[0])
                flips_after_radio.append(len(mach.flip_calls))

        m.on_delay_cb = on_delay
        m.run_from_root_hook(max_ticks=299)
        self.assertTrue(warmup_held["value"],
                        "The splash buffer check must finish before FB1 becomes the secondary cache.")
        self.assertEqual(len(flips_after_radio), 1)
        self.assertEqual(len(m.flip_calls), flips_after_radio[0])
        self.assertTrue(all(call[1] == 5 for call in m.flip_calls))

    def test_37_r8_power_long_press_main_silence_calls_0x60414468(self) -> None:
        m = R9Machine(skip_splash=True)
        # This legacy power-off case models a cold SWAP-save failure. The default
        # R13c machine now carries the valid SWAP.BIN needed by the cold loader.
        # Keep the modeled stock page eligible for lean SWAP so this test reaches
        # the power path with a failed save rather than the full-mode pre-save guard.
        m.mu.mem_write(RADIO_INIT_READY_ADDR + 0x18, b"\x01")
        m.fail_swap_save_open = True
        m.run_from_root_hook(max_ticks=8)
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1)
        ctx = m.mu.context_save()
        m.invoke_sender(0x031F, 2)
        m.mu.context_restore(ctx)
        self.assertEqual(m.read_u32(m.syms["fsx_pwr_long_pending"]), 1)
        m.delay_count = 0
        m.max_delays = 100
        m._ret(0)
        pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        m.mu.emu_start(pc, SENTINEL_RET, count=80_000_000)
        self.assertTrue(m.poweroff_called)
        self.assertFalse(m.shutdown_called)
        self.assertEqual(m.read_u32(m.syms["fsx_pwr_timeout"]), 0)
        self.assertEqual(m.read_u32(m.syms["fsx_pwr_last_level"]), 1)
        front = m.flip_calls[-1][3]
        self.assertEqual(save_rgb565_png(bytes(m.mu.mem_read(front, FB_BYTES)), PNG_DIR / "poweroff_screen.png"), 0)
        self.assertTrue(all(call[1] == 5 for call in m.flip_calls))

    def test_38_r8_power_short_press_or_active_main_does_not_poweroff(self) -> None:
        m1 = R9Machine(skip_splash=True)
        m1.run_from_root_hook(max_ticks=8)
        ctx1 = m1.mu.context_save()
        m1.invoke_sender(0x031F, 1)
        m1.invoke_sender(0x031F, 0)
        m1.mu.context_restore(ctx1)
        self.assertEqual(m1.read_u32(m1.syms["fsx_pwr_long_pending"]), 0)
        m1.delay_count = 0
        m1.max_delays = 100
        m1._ret(0)
        pc1 = m1.mu.reg_read(UC_ARM_REG_PC) | (1 if (m1.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        m1.mu.emu_start(pc1, SENTINEL_RET, count=80_000_000)
        self.assertFalse(m1.poweroff_called)

        m2 = R9Machine(skip_splash=True)
        m2.run_from_root_hook(max_ticks=8)
        ctx2 = m2.mu.context_save()
        m2.invoke_sender(0x031F, 2)
        m2.mu.context_restore(ctx2)
        self.assertEqual(m2.read_u32(m2.syms["fsx_pwr_long_pending"]), 1)

        def keep_main_alive(mach: R9Machine, cnt: int) -> None:
            mach.mu.mem_write(SNAPSHOT + 0x10, struct.pack("<I", cnt + 1))

        m2.on_delay_cb = keep_main_alive
        m2.delay_count = 0
        m2.max_delays = 120
        m2._ret(0)
        pc2 = m2.mu.reg_read(UC_ARM_REG_PC) | (1 if (m2.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        m2.mu.emu_start(pc2, SENTINEL_RET, count=80_000_000)
        self.assertFalse(m2.poweroff_called)

    # --- Part F: 15 NEW R9 Wave 1 Tests (T7-3, T8-3, T8-4b, T7-2, ABI v4) ---
    def test_39_t7_3_poll_touch_raw_calls_0x60404c60_and_saves_diag(self) -> None:
        m = R9Machine(load_d1=True)
        diag_buf = 0x607E2000
        out_xy = 0x607E2100

        # IDLE (0) & UP (1) must NOT call TOUCH_CAL
        m.touch_queue = [(0, 0, 0), (1, 0, 0)]
        self.assertEqual(m.call_thumb(m.syms["poll_touch_raw"], out_xy, out_xy + 4), 0)
        self.assertEqual(m.call_thumb(m.syms["poll_touch_raw"], out_xy, out_xy + 4), 1)
        self.assertEqual(m.touch_cal_calls, [])

        # Types 2..6 MUST call TOUCH_CAL and preserve pre_x/pre_y & calibrated x/y
        samples = [(2, 400, 240), (3, 410, 242), (4, 120, 180), (5, 700, 20), (6, 20, 460)]
        m.touch_queue = list(samples)
        for t, px, py in samples:
            got_t = m.call_thumb(m.syms["poll_touch_raw"], out_xy, out_xy + 4)
            self.assertEqual(got_t, t)
            cx = m.read_i32(out_xy)
            cy = m.read_i32(out_xy + 4)
            # D1 calibration adds +0.5 rounding before truncating
            c0, c1, c2, c3, c4, c5 = struct.unpack("<6d", m.mu.mem_read(TOUCH_CAL_COEFFS, 48))
            exp_x = max(0, min(799, int(c0 * px + c1 * py + c2 + 0.5)))
            exp_y = max(0, min(479, int(c3 * px + c4 * py + c5 + 0.5)))
            self.assertEqual((cx, cy), (exp_x, exp_y))

            active = m.call_thumb(
                m.syms["api_get_touch_diag"],
                diag_buf, diag_buf + 4, diag_buf + 8, diag_buf + 12, diag_buf + 16,
            )
            self.assertEqual(active, 1)
            self.assertEqual(
                struct.unpack("<iiiiI", m.mu.mem_read(diag_buf, 20)),
                (cx, cy, px, py, t),
            )
        self.assertEqual(m.touch_cal_calls, [(px, py) for _, px, py in samples])

    def test_40_t7_3_raw5_atomic_tap_raw6_release_and_raw4_repress(self) -> None:
        startup_touch = [(0, 0, 0), (2, 10, 10), (1, 0, 0), (0, 0, 0)]

        # 1. raw==5 atomic tap launches the first app (slot 1; slot 0 is About).
        m1 = R9Machine(load_d1=False, skip_splash=False)
        m1.vfs["DEMO.FXA"] = (SD_APP / "DEMO.FXA").read_bytes()
        m1.touch_queue = startup_touch + [(5, 250, 148), (0, 0, 0), (0, 0, 0), (5, 560, 20)]
        m1.run_from_root_hook(max_ticks=35)
        self.assertGreaterEqual(len(plugin_launch_dcache_clean_calls(m1)), 1,
                                "raw==5 must trigger atomic tap!")

        # 2. raw==2 + raw==6 inside same slot launches; raw==6 in DIFFERENT slot cancels!
        m2 = R9Machine(load_d1=False, skip_splash=False)
        m2.vfs["01_A.FXA"] = (SD_APP / "DEMO.FXA").read_bytes()
        m2.vfs["02_B.FXA"] = (SD_APP / "DEMO.FXA").read_bytes()
        m2.touch_queue = startup_touch + [
            (2, 100, 148), (6, 250, 148),  # press About cell, release in app cell -> MUST CANCEL!
            (0, 0, 0),
        ]
        m2.run_from_root_hook(max_ticks=35)
        self.assertEqual(plugin_launch_dcache_clean_calls(m2), [],
                         "raw==6 release in another cell must cancel launch!")

        m3 = R9Machine(load_d1=False, skip_splash=False)
        m3.vfs["01_A.FXA"] = (SD_APP / "DEMO.FXA").read_bytes()
        m3.vfs["02_B.FXA"] = (SD_APP / "DEMO.FXA").read_bytes()
        m3.touch_queue = startup_touch + [
            (2, 240, 148), (6, 255, 155),  # press & release both in slot 1 -> launches!
            (0, 0, 0), (0, 0, 0), (5, 560, 20),
        ]
        m3.run_from_root_hook(max_ticks=35)
        self.assertGreaterEqual(len(plugin_launch_dcache_clean_calls(m3)), 1,
                                "raw==6 release in same cell must launch!")

        # 3. raw==4 acts as NEW press (replaces slot 0 press with slot 1 press)
        m4 = R9Machine(load_d1=False, skip_splash=False)
        demo_b = (SD_APP / "DEMO.FXA").read_bytes()
        freqhud_b = (SD_APP / "FREQHUD.FXA").read_bytes()
        m4.vfs["01_A.FXA"] = demo_b
        m4.vfs["02_B.FXA"] = freqhud_b
        m4.touch_queue = startup_touch + [
            (2, 100, 148), (4, 410, 148), (1, 0, 0),
            (0, 0, 0), (0, 0, 0), (5, 560, 20),
        ]
        m4.run_from_root_hook(max_ticks=35)
        self.assertGreaterEqual(len(plugin_launch_dcache_clean_calls(m4)), 1)
        freq_code_sz = struct.unpack_from("<I", freqhud_b, 40)[0] + struct.unpack_from("<I", freqhud_b, 44)[0]
        demo_code_sz = struct.unpack_from("<I", demo_b, 40)[0] + struct.unpack_from("<I", demo_b, 44)[0]
        self.assertNotEqual(freq_code_sz, demo_code_sz)
        self.assertEqual(
            plugin_launch_dcache_clean_calls(m4),
            [(0x607E8B40, freq_code_sz)],
            "raw==4 must launch slot 1 (FREQHUD), not slot 0 (DEMO)!",
        )

    def test_41_t7_3_drag_does_not_flip_page_func_dial_does(self) -> None:
        m = R9Machine(load_d1=False, skip_splash=False)
        fb_b = (SD_APP / "FREQHUD.FXA").read_bytes()
        for k in range(10):
            m.vfs[f"{k:02d}_APP{k:02d}.FXA"] = fb_b

        captured: dict[str, bytes] = {}

        def on_delay(mach: R9Machine, cnt: int) -> None:
            if cnt == 25:
                front = mach.flip_calls[-1][3]
                captured["page1_before"] = bytes(mach.mu.mem_read(front, FB_BYTES))
                mach.touch_queue = [(2, 600, 250), (3, 350, 270), (1, 0, 0)]
            elif cnt == 28:
                front = mach.flip_calls[-1][3]
                captured["page1_after_drag"] = bytes(mach.mu.mem_read(front, FB_BYTES))
            elif cnt == 29:
                # R13 has no touch arrows; page changes come from the FUNC encoder.
                mach.mu.mem_write(mach.syms["fsx_enc_accum"] + 3 * 4, struct.pack("<i", 1))
            elif cnt == 31:
                front = mach.flip_calls[-1][3]
                captured["page2"] = bytes(mach.mu.mem_read(front, FB_BYTES))

        m.on_delay_cb = on_delay
        m.run_from_root_hook(max_ticks=36)
        self.assertEqual(captured["page1_before"], captured["page1_after_drag"],
                         "Dragging must not move the desktop to another page.")
        self.assertNotEqual(captured["page1_before"], captured["page2"],
                            "FUNC dial must change the desktop page.")
        self.assertEqual(m.call_thumb(m.mod_syms["launcher_hit_btn"], 760, 430), 0,
                         "The old arrow area is not a page button in R13.")
        self.assertEqual(plugin_launch_dcache_clean_calls(m), [],
                         "Desktop drag must not launch an app.")

    def test_42_t7_3_full_cell_hitboxes_for_each_page_and_wide_buttons(self) -> None:
        m = R9Machine(load_d1=False, skip_splash=False)
        fb_b = (SD_APP / "DEMO.FXA").read_bytes()
        for k in range(10):
            m.vfs[f"{k:02d}_APP{k:02d}.FXA"] = fb_b
        m.run_from_root_hook(max_ticks=30)

        # R13 uses 5 columns x 160 px and rows [64,252), [252,440).
        cases = [
            (0, 64, 0), (159, 251, 0),
            (160, 64, 1), (319, 251, 1),
            (320, 64, 2), (479, 251, 2),
            (480, 64, 3), (639, 251, 3),
            (640, 64, 4), (799, 251, 4),
            (0, 252, 5), (159, 439, 5),
            (160, 252, 6), (319, 439, 6),
            (320, 252, 7), (479, 439, 7),
            (480, 252, 8), (639, 439, 8),
            (640, 252, 9), (799, 439, 9),
            (100, 63, 0xFFFFFFFF), (100, 440, 0xFFFFFFFF),
        ]
        for tx, ty, expected in cases:
            got = m.call_thumb(m.mod_syms["hit_test_grid"], tx, ty)
            self.assertEqual(got, expected, f"hit_test_grid({tx}, {ty}) expected {expected}, got {got}")

        # Page changes are encoder driven in R13; test the second-page hit map
        # directly after the first-page geometry checks.
        m.write_u32(m.syms["fsx"] + 104, 1)  # fsx_state.cur_page
        for tx, ty, expected in ((0, 64, 0), (159, 251, 0),
                                 (160, 64, 0xFFFFFFFF), (640, 64, 0xFFFFFFFF),
                                 (0, 252, 0xFFFFFFFF), (799, 439, 0xFFFFFFFF)):
            got = m.call_thumb(m.mod_syms["hit_test_grid"], tx, ty)
            self.assertEqual(got, expected, f"page 2 hit_test_grid({tx}, {ty}) returned {got}")
        # Former lower-corner page arrows/buttons were removed; only top-strip
        # information/status hit regions remain active.
        for tx, ty in ((8, 392), (87, 471), (712, 392), (791, 471)):
            self.assertEqual(m.call_thumb(m.mod_syms["launcher_hit_btn"], tx, ty), 0)

    def test_43_r13_touch_dev_page_removed_from_platform(self) -> None:
        m = R9Machine(load_d1=False, skip_splash=False)
        m.run_from_root_hook(max_ticks=30)
        self.assertNotIn("run_touch_dev_mode", m.syms)
        self.assertNotIn("draw_crosshair_mark", m.syms)
        self.assertNotIn("dev_mode_requested", m.syms)

    def test_43a_touchcal_is_packaged_as_v3_for_runtime_lifecycle_suite(self) -> None:
        package = SD_APP / "TOUCHCAL.FXA"
        self.assertTrue(package.is_file())
        self.assertEqual(package.read_bytes()[:4], b"FXV3")
        m = R9Machine(skip_splash=True)
        from v3_test_support import run_r9_desktop_lifecycle
        state = run_r9_desktop_lifecycle(m, package.read_bytes(), "TOUCHCAL.FXA", back_after_ticks=12)
        self.assertTrue(state["started"], "TOUCHCAL must launch from the desktop")
        self.assertGreater(state["present_flips"], 0, "TOUCHCAL must draw its calibration UI")
        self.assertTrue(state["returned"], "TOUCHCAL must return through v3 BACK handling")
        self.assertNotIn("g_fsx_api_v1", m.syms)
        self.assertEqual(m.open_files_without_system_font(), {})

    def test_44_t8_3_encoder_hook_inactive_byte_equivalent_5types_pos_neg(self) -> None:
        if BASELINE_SFL is None or not BASELINE_SFL.is_file():
            self.skipTest("Missing official DISPLAY SFL; set FSX_STOCK_BASELINE_SFL")
        base_payload, _ = unpack_sfl(BASELINE_SFL.read_bytes())
        off = ENC_SEND_SITE - IMAGE_BASE
        buf_cand = 0x60FE0100
        buf_stock = 0x60FE0100

        for lcd_ready in (0, 1):
            cand = R9Machine()
            stock = R9Machine()
            stock.mu.mem_write(ENC_SEND_SITE, base_payload[off : off + 4])
            for mach in (cand, stock):
                mach.write_u32(mach.syms["fsx_active"], 0)
                mach.mu.mem_write(0x607C07CB, bytes([lcd_ready]))
                mach.mu.mem_write(0x607C07CA, bytes([1]))
                mach.mu.mem_write(0x60935BB4, bytes([0x20, 0x00]))
                # Hook 0x60415CF8 -> return 1 (active), and ENC_E1_BUILD (0x60414D30) -> record & return
                mach.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d, mk=mach: mk._ret(1),
                                 begin=0x60415CF8, end=0x60415CF8)

            def make_e1_cb(mach: R9Machine):
                def cb(uc, _a, _s, _d):
                    p = uc.reg_read(UC_ARM_REG_R0)
                    t, d = struct.unpack("<Bb", uc.mem_read(p, 2))
                    mach.e1_build_calls.append((t, d))
                    mach._ret(0)
                return cb

            cand.mu.hook_add(UC_HOOK_CODE, make_e1_cb(cand), begin=ENC_E1_BUILD, end=ENC_E1_BUILD)
            stock.mu.hook_add(UC_HOOK_CODE, make_e1_cb(stock), begin=ENC_E1_BUILD, end=ENC_E1_BUILD)

            for enc_type in range(5):
                for delta in (-128, -5, -1, 1, 5, 127):
                    pkt = struct.pack("<BbBBB", enc_type, delta, 0, 0, 0)
                    cand.mu.mem_write(buf_cand, pkt)
                    stock.mu.mem_write(buf_stock, pkt)
                    for mach, bp in ((cand, buf_cand), (stock, buf_stock)):
                        mach.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
                        mach.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
                        mach.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
                        mach.mu.reg_write(UC_ARM_REG_R0, bp)
                        mach.mu.reg_write(UC_ARM_REG_R4, 0x44444444)
                        mach.mu.reg_write(UC_ARM_REG_R5, 0x55555555)
                        mach.mu.emu_start(ENC_SEND_SITE, SENTINEL_RET, count=50_000)
                    self.assertEqual(cand.e1_build_calls, stock.e1_build_calls)
                    self.assertEqual(cand.sender_events, stock.sender_events)
                    for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                                UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_CPSR):
                        self.assertEqual(cand.mu.reg_read(reg), stock.mu.reg_read(reg))
            self.assertEqual(cand.mu.mem_read(0x607C0000, 0x200000), stock.mu.mem_read(0x607C0000, 0x200000))

    def test_45_t8_3_encoder_hook_active_forwards_dials_and_enc_claim(self) -> None:
        m = R9Machine()
        m.write_u32(m.syms["fsx_active"], 1)
        m.write_u32(m.syms["fsx_enc_claim_mask"], 0)
        m.mu.mem_write(0x607C07CB, bytes([0]))
        m.mu.mem_write(0x607C07CA, bytes([1]))
        m.mu.mem_write(0x60935BB4, bytes([0x20, 0x00]))
        m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: m._ret(1), begin=0x60415CF8, end=0x60415CF8)

        def on_e1(uc, _a, _s, _d) -> None:
            p = uc.reg_read(UC_ARM_REG_R0)
            t, d = struct.unpack("<Bb", uc.mem_read(p, 2))
            m.e1_build_calls.append((t, d))
            m._ret(0)

        m.mu.hook_add(UC_HOOK_CODE, on_e1, begin=ENC_E1_BUILD, end=ENC_E1_BUILD)
        buf = 0x60FE0100

        deltas_by_type = {0: [1, 4, -2], 1: [-5, 2], 2: [10], 3: [-1, -3], 4: [7, -7, 3]}
        for enc_type, ds in deltas_by_type.items():
            for d in ds:
                m.mu.mem_write(buf, struct.pack("<BbBBB", enc_type, d, 0, 0, 0))
                m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
                m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
                m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
                m.mu.reg_write(UC_ARM_REG_R0, buf)
                m.mu.reg_write(UC_ARM_REG_R4, 0x12345678)
                m.mu.emu_start(ENC_SEND_SITE, SENTINEL_RET, count=50_000)
                self.assertEqual(m.mu.reg_read(UC_ARM_REG_R4), 0x12345678)

        # V3.0.1: Unclaimed MAIN_DIAL (0), SUB_DIAL (1), and MAIN_DSP/AF_VOL (4) forward to stock E1; 2/3 suppressed
        self.assertEqual(
            m.e1_build_calls,
            [(0, 1), (0, 4), (0, -2), (1, -5), (1, 2), (4, 7), (4, -7), (4, 3)],
            "Unclaimed dials 0/1/4 must forward to E1 while 2/3 stay suppressed!",
        )
        for enc_type, ds in deltas_by_type.items():
            got = struct.unpack("<i", struct.pack("<I", m.call_thumb(m.syms["api_poll_encoder"], enc_type)))[0]
            self.assertEqual(got, sum(ds))
            got2 = m.call_thumb(m.syms["api_poll_encoder"], enc_type)
            self.assertEqual(got2, 0, "Second poll_encoder must return 0!")
        self.assertEqual(m.call_thumb(m.syms["api_poll_encoder"], 99), 0)

        # Claiming dials 0 & 1 suppresses E1 forwarding while still accumulating deltas
        m.e1_build_calls.clear()
        prev_mask = m.call_thumb(m.syms["api_enc_claim"], 0x3)
        self.assertEqual(prev_mask, 0)
        for enc_type, d in ((0, 3), (1, -4)):
            m.mu.mem_write(buf, struct.pack("<BbBBB", enc_type, d, 0, 0, 0))
            m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
            m.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET)
            m.mu.reg_write(UC_ARM_REG_R0, buf)
            m.mu.reg_write(UC_ARM_REG_R4, 0x12345678)
            m.mu.emu_start(ENC_SEND_SITE, SENTINEL_RET, count=50_000)
            self.assertEqual(m.mu.reg_read(UC_ARM_REG_R4), 0x12345678)
        self.assertEqual(m.e1_build_calls, [], "Claimed dials 0/1 must suppress E1 frames!")
        self.assertEqual(m.call_thumb(m.syms["api_poll_encoder"], 0), 3)
        self.assertEqual(
            struct.unpack("<i", struct.pack("<I", m.call_thumb(m.syms["api_poll_encoder"], 1)))[0],
            -4,
        )
        self.assertEqual(m.call_thumb(m.syms["api_enc_claim"], 0), 3)

        # Test FUNC cursor hook at 0x6041086C
        m.mu.mem_write(FUNC_CURSOR_STATE, bytes([0, 0, 0, 2, 10, 5, 0]))
        m.write_u32(m.syms["fsx_active"], 1)
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        m.mu.reg_write(UC_ARM_REG_R0, 3)
        m.mu.emu_start(FUNC_CURSOR_SITE, FUNC_CURSOR_AFTER, count=10_000)
        self.assertEqual(m.mu.mem_read(FUNC_CURSOR_STATE + 3, 1)[0], 2, "Active FSX must skip 0x604440D4!")

        m.write_u32(m.syms["fsx_active"], 0)
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        m.mu.reg_write(UC_ARM_REG_R0, 3)
        m.mu.emu_start(FUNC_CURSOR_SITE, FUNC_CURSOR_AFTER, count=10_000)
        self.assertEqual(m.mu.mem_read(FUNC_CURSOR_STATE + 3, 1)[0], 5, "Inactive FSX must execute 0x604440D4!")

    def test_46_t8_3_key_event_ring_and_pop_key_event(self) -> None:
        m = R9Machine(skip_splash=True)
        m.run_from_root_hook(max_ticks=8)
        code_p = 0x607E2000
        sub_p = 0x607E2004
        # Empty initially
        self.assertEqual(m.call_thumb(m.syms["api_pop_key_event"], code_p, sub_p), 0)

        # R12: KEY_BACK (0x030A) is consumed globally by FSX platform, not pushed into plugin key ring
        for s in (1, 2, 0):
            m.invoke_sender(0x030A, s)
        self.assertEqual(m.call_thumb(m.syms["api_pop_key_event"], code_p, sub_p), 0)

        events = [(0x0304, 1), (0x0304, 2), (0x0304, 0), (0x0322, 1), (0x031F, 1)]
        for c, s in events:
            m.invoke_sender(c, s)

        popped = []
        while m.call_thumb(m.syms["api_pop_key_event"], code_p, sub_p) == 1:
            c = struct.unpack("<H", m.mu.mem_read(code_p, 2))[0]
            s = m.mu.mem_read(sub_p, 1)[0]
            popped.append((c, s))
        self.assertEqual(popped, events)

        # Overflow test: send 20 non-BACK events, first 16 preserved
        ring_codes = [0x0300 + k for k in range(13) if k != 0x0A]
        for i in range(20):
            m.invoke_sender(ring_codes[i % len(ring_codes)], i % 3)
        overflow_pop = []
        while m.call_thumb(m.syms["api_pop_key_event"], code_p, sub_p) == 1:
            c = struct.unpack("<H", m.mu.mem_read(code_p, 2))[0]
            s = m.mu.mem_read(sub_p, 1)[0]
            overflow_pop.append((c, s))
        self.assertEqual(len(overflow_pop), 16)
        self.assertEqual(overflow_pop, [(ring_codes[i % len(ring_codes)], i % 3) for i in range(16)])

    def test_47_t8_4b_audiocap_passthrough_when_disarmed(self) -> None:
        m = R9Machine()
        m.mu.mem_write(AUDIO_DMA_FLAG, b"\x00")
        m.mu.mem_write(FB3_ADDR, b"\xAA" * 4096)
        frame = 0x603ABB20
        m.mu.mem_write(frame, struct.pack("<HH", 1600, 0x1234))
        m.mu.mem_write(frame + 4, b"\x11\x22" * 1600)

        # Set stock 0x604450B4 target struct pointer [0x60445424]
        ptr_var = struct.unpack("<I", m.mu.mem_read(0x604450B4 + 8 + 0x368, 4))[0]
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        m.mu.reg_write(UC_ARM_REG_R0, frame)
        m.mu.emu_start(AUDIOCAP_SITE, AUDIOCAP_AFTER, count=10_000)

        self.assertEqual(m.read_u32(ptr_var + 0x0C), frame)
        self.assertEqual(struct.unpack("<H", m.mu.mem_read(ptr_var + 2, 2))[0], 0x1234)
        self.assertEqual(bytes(m.mu.mem_read(FB3_ADDR, 4096)), b"\xAA" * 4096)
        self.assertEqual(m.mu.mem_read(AUDIO_DMA_FLAG, 1), b"\x00")
        self.assertEqual(m.dcache_inv_calls, [])

    def test_48_t8_4b_audiocap_armed_copies_samples_and_counts_overflow(self) -> None:
        m = R9Machine(use_shadow=True, skip_splash=True)
        m.run_from_root_hook(max_ticks=8)
        m.mu.mem_write(AUDIO_DMA_FLAG, b"\x00")
        gr2_back = m.call_thumb(m.syms["api_get_gr2_back_fb"])
        self.assertEqual(gr2_back, FB3_ADDR)

        # NULL dst must be rejected; explicit GR2 back FB succeeds
        self.assertEqual(m.call_thumb(m.syms["api_audiocap_arm"], 0, 2500), 0)
        self.assertEqual(m.call_thumb(m.syms["api_audiocap_arm"], gr2_back, 2500), 1)
        frame1 = 0x603ABB20
        frame2 = 0x603ADD80
        samples1 = [(i * 13 - 10000) for i in range(1600)]
        samples2 = [(i * 7 + 500) for i in range(1200)]
        m.mu.mem_write(frame1, struct.pack("<HH", 1600, 0x1234) + struct.pack("<1600h", *samples1))
        m.mu.mem_write(frame2, struct.pack("<HH", 1200, 0x1234) + struct.pack("<1200h", *samples2))

        for fr in (frame1, frame2):
            m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
            m.mu.reg_write(UC_ARM_REG_R0, fr)
            m.mu.emu_start(AUDIOCAP_SITE, AUDIOCAP_AFTER, count=50_000)

        st_buf = 0x607E2000
        m.call_thumb(m.syms["api_audiocap_status"], st_buf, st_buf + 4, st_buf + 8, st_buf + 12)
        cap_s, frames_seen, overflows, armed = struct.unpack("<4I", m.mu.mem_read(st_buf, 16))
        self.assertEqual((cap_s, frames_seen, overflows, armed), (2500, 2, 1, 1))
        got_pcm = list(struct.unpack("<2500h", m.mu.mem_read(FB3_ADDR, 2500 * 2)))
        self.assertEqual(got_pcm, samples1 + samples2[:900])
        self.assertEqual(m.mu.mem_read(AUDIO_DMA_FLAG, 1), b"\x00")
        self.assertEqual(len(m.dcache_inv_calls), 2)

        # Disarm and send another frame -> must not increment
        m.call_thumb(m.syms["api_audiocap_disarm"])
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        m.mu.reg_write(UC_ARM_REG_R0, frame1)
        m.mu.emu_start(AUDIOCAP_SITE, AUDIOCAP_AFTER, count=10_000)
        m.call_thumb(m.syms["api_audiocap_status"], st_buf, st_buf + 4, st_buf + 8, st_buf + 12)
        cap_s2, frames_seen2, overflows2, armed2 = struct.unpack("<4I", m.mu.mem_read(st_buf, 16))
        self.assertEqual((cap_s2, frames_seen2, overflows2, armed2), (2500, 2, 1, 0))

    def test_49_t7_2_power_wait_until_released_and_telemetry(self) -> None:
        m = R9Machine(skip_splash=True)
        # Keep cold-code loading valid, but model a failed SWAP save so the
        # direct stock-poweroff fallback is the path under test.
        m.mu.mem_write(RADIO_INIT_READY_ADDR + 0x18, b"\x01")
        m.fail_swap_save_open = True
        m.run_from_root_hook(max_ticks=8)
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1)
        self.assertEqual(m.read_u32(m.syms["fsx"] + 0x10C), 0)
        # Press power key (P2.0 = 0 active-low)
        m.mu.mem_write(GPIO_PPR2, struct.pack("<H", 0x0000))
        ctx = m.mu.context_save()
        m.invoke_sender(0x031F, 2)
        m.mu.context_restore(ctx)

        prompts = []

        def on_delay(mach: R9Machine, cnt: int) -> None:
            # At cnt==76..80, still pressed (P2.0=0) -> must NOT power off yet; release at cnt==80
            if cnt == 76:
                prompts.append(bytes(mach.mu.mem_read(mach.flip_calls[-1][3], FB_BYTES)))
                self.assertFalse(mach.poweroff_called)
            if cnt == 80:
                self.assertFalse(mach.poweroff_called)
                mach.mu.mem_write(GPIO_PPR2, struct.pack("<H", 0x0001))

        m.on_delay_cb = on_delay
        m.delay_count = 0
        m.max_delays = 110
        m._ret(0)
        pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        m.mu.emu_start(pc, SENTINEL_RET, count=100_000_000)
        self.assertTrue(m.poweroff_called)
        self.assertEqual(m.read_u32(m.syms["fsx_pwr_timeout"]), 0)
        self.assertEqual(m.read_u32(m.syms["fsx_pwr_last_level"]), 1)
        self.assertGreaterEqual(m.read_u32(m.syms["fsx_pwr_wait_ticks"]), 50)
        self.assertEqual(save_rgb565_png(prompts[0], PNG_DIR / "poweroff_wait_release.png"), 0)

    def test_50_t7_2_power_wait_8s_timeout_still_calls_0x60414468(self) -> None:
        m = R9Machine(skip_splash=True)
        # The valid read-only cold payload still enters FSX; only the startup
        # snapshot save fails, which selects the direct shutdown fallback.
        m.mu.mem_write(RADIO_INIT_READY_ADDR + 0x18, b"\x01")
        m.fail_swap_save_open = True
        m.run_from_root_hook(max_ticks=8)
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1)
        self.assertEqual(m.read_u32(m.syms["fsx"] + 0x10C), 0)
        # Keep P2.0 pressed (0) permanently -> 800-tick (8s) timeout
        m.mu.mem_write(GPIO_PPR2, struct.pack("<H", 0x0000))
        ctx = m.mu.context_save()
        m.invoke_sender(0x031F, 2)
        m.mu.context_restore(ctx)
        m.delay_count = 0
        m.max_delays = 200
        m._ret(0)
        pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        m.mu.emu_start(pc, SENTINEL_RET, count=200_000_000)
        self.assertTrue(m.poweroff_called, "8s timeout must still call 0x60414468!")
        self.assertEqual(m.read_u32(m.syms["fsx_pwr_timeout"]), 1)
        self.assertEqual(m.read_u32(m.syms["fsx_pwr_wait_ticks"]), 800)
        self.assertEqual(m.read_u32(m.syms["fsx_pwr_last_level"]), 0)

    def test_51_abi_v6_host_table_remains_private_to_v3_bridge(self) -> None:
        m = R9Machine(skip_splash=True)
        m.run_from_root_hook(max_ticks=20)
        self.assertNotEqual(m.read_u32(m.syms["fsx_font_service"]), 0,
                            "The font service is resident before desktop API use.")
        v6_addr = m.syms["g_fsx_api_v2"]
        self.assertNotIn("g_fsx_api_v1", m.syms,
                         "The platform must not export or initialize a v1 API table.")
        self.assertEqual(m.read_u32(v6_addr), 6)
        v6_words = struct.unpack("<50I", m.mu.mem_read(v6_addr, 200))
        for idx in range(3, 50):
            self.assertNotEqual(v6_words[idx], 0, f"API slot {idx} (off={idx*4}) must be non-zero!")
        self.assertEqual(v6_words[24], m.syms["api_poll_encoder"])
        self.assertEqual(v6_words[45], m.syms["api_get_fsx_mem_info"])
        self.assertEqual(v6_words[46], m.syms["api_enc_claim"])
        self.assertEqual(v6_words[47], m.syms["api_back_pending"])
        self.assertEqual(v6_words[48], m.syms["api_lang"])
        self.assertEqual(v6_words[49], m.syms["api_mem_regions"])
        self.assertEqual(m.call_thumb(m.syms["api_lang"]),
                         m.read_u32(m.syms["fsx_lang_platform"]))

        # Check the public v3 context's stable leading offsets independently
        # of the private host-service table above. These are the ABI boundary
        # consumed by every migrated package.
        api_header = (WORK / "apps" / "fsx_v3_api.h").read_text()
        self.assertIn("typedef struct fsx_v3_ctx", api_header)
        self.assertLess(api_header.index("uint64_t capabilities;"),
                        api_header.index("fsx_v3_gfx_api_t gfx;"))
        self.assertLess(api_header.index("fsx_v3_gfx_api_t gfx;"),
                        api_header.index("fsx_v3_fs_api_t fs;"))
        self.assertLess(api_header.index("fsx_v3_radio_api_t radio;"),
                        api_header.index("fsx_v3_sys_api_t sys;"))
        self.assertIn("uint32_t trusted_diagnostic;", api_header)
        layout = subprocess.run(
            ["clang", "--target=armv7a-none-eabi", "-Xclang",
             "-fdump-record-layouts-complete", "-fsyntax-only", "-I", str(WORK),
             "-x", "c", "-"], input='#include "apps/fsx_v3_api.h"\nfsx_v3_ctx x;\n',
            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True,
        ).stdout
        for expected in (
                "24 |   fsx_v3_gfx_api_t gfx", "104 |   fsx_v3_fs_api_t fs",
                "184 |   fsx_v3_input_api_t input", "248 |   fsx_v3_time_api_t time",
                "292 |   fsx_v3_mem_api_t mem", "336 |   fsx_v3_rtos_api_t rtos",
                "412 |   fsx_v3_dsp_api_t dsp", "452 |   fsx_v3_audio_api_t audio",
                "504 |   fsx_v3_radio_api_t radio", "556 |   fsx_v3_sys_api_t sys",
                "652 |   fsx_v3_tx_api_t tx", "744 |   fsx_v3_utc_api_t utc",
                "784 |   fsx_v3_scope_api_t scope", "sizeof=824, align=8"):
            self.assertIn(expected, layout, f"v3 ABI context layout changed: {expected}")

        # Run prebuilt R8 plugins (FREQHUD.FXA & VFPBENCH.FXA) unmodified on R13 when supplied.
        if R8_SD_APP is not None and (R8_SD_APP / "FREQHUD.FXA").exists():
            m2 = R9Machine(skip_splash=False)
            m2.vfs["FREQHUD.FXA"] = (R8_SD_APP / "FREQHUD.FXA").read_bytes()
            m2.vfs["VFPBENCH.FXA"] = (R8_SD_APP / "VFPBENCH.FXA").read_bytes()
            m2.touch_queue = [
                (0, 0, 0), (2, 10, 10), (1, 0, 0), (0, 0, 0),
                (2, 250, 148), (1, 0, 0),
                (0, 0, 0), (2, 560, 20), (0, 0, 0),
                (0, 0, 0),
                (2, 400, 148), (1, 0, 0),
                (0, 0, 0), (2, 560, 20), (0, 0, 0),
            ]
            m2.run_from_root_hook(max_ticks=65)
            self.assertGreaterEqual(len(m2.dcache_clean_calls), 2)
            front = m2.flip_calls[-1][3]
            self.assertEqual(save_rgb565_png(bytes(m2.mu.mem_read(front, FB_BYTES)), PNG_DIR / "r8_legacy_compat.png"), 0)

    def test_52_abi_v4_rtc_tz_uptime_main_msg_canary_meminfo(self) -> None:
        m = R9Machine(skip_splash=True)
        m.vfs["FREQHUD.FXA"] = (SD_APP / "FREQHUD.FXA").read_bytes()
        m.run_from_root_hook(max_ticks=10)

        # RTC access is disabled until the stock mutex path has a bounded implementation.
        bcd_buf = 0x607E2000
        before_rtc = m.rtc_get_calls
        self.assertEqual(m.call_thumb(m.syms["api_get_rtc_bcd"], bcd_buf), 0)
        self.assertEqual(m.rtc_get_calls, before_rtc)
        self.assertEqual(m.call_thumb(m.syms["api_get_rtc_bcd"], 0), 0)
        m.mu.mem_write(STOCK_TZ_INDEX, b"\x28")
        self.assertEqual(m.call_thumb(m.syms["api_get_tz_index"]), 40)

        # Uptime & main msg count
        up0 = m.call_thumb(m.syms["api_get_uptime_ticks"])
        self.assertGreater(up0, 0)
        mc0 = m.call_thumb(m.syms["api_get_main_msg_count"])
        m.mu.mem_write(SNAPSHOT + 0x20, b"\xAB\xCD")
        mc1 = m.call_thumb(m.syms["api_get_main_msg_count"])
        self.assertEqual(mc1, mc0 + 1)

        # Memory info
        info_buf = 0x607E2020
        self.assertEqual(m.call_thumb(
            m.syms["api_get_fsx_mem_info"],
            info_buf, info_buf + 4, info_buf + 8, info_buf + 12, info_buf + 16, info_buf + 20,
        ), 1)
        sbase, ssz, shw, icnt, pused, ptot = struct.unpack("<6I", m.mu.mem_read(info_buf, 24))
        self.assertEqual((sbase, ssz, icnt), (FSX_STACK_BOTTOM, 32768, 1))
        self.assertGreater(shw, 0)
        self.assertGreater(ptot, 0)

        # Canary checks (both stack and pool)
        self.assertEqual(m.call_thumb(m.syms["api_check_canary"]), 1)
        m.write_u32(A_TAIL_CANARY_ADDR, 0xDEAD0001)
        self.assertEqual(m.call_thumb(m.syms["api_check_canary"]), 0)
        m.call_thumb(m.syms["init_pool_canary"])
        self.assertEqual(m.call_thumb(m.syms["api_check_canary"]), 1)

    def test_53_abi_v4_sd_fat_wrappers_read_write_seek_dir(self) -> None:
        m = R9Machine(skip_splash=True)
        self._seed_verified_cold_code_for_isolated_api_test(m)
        m.vfs["TEST.BIN"] = b"0123456789ABCDEF" * 4

        path_p = 0x607E2000
        mode_p = 0x607E2080
        dir_p = 0x607E20C0
        buf_p = 0x607E2100
        m.mu.mem_write(path_p, b"I:\\FTX-1\\APP\\TEST.BIN\x00")
        m.mu.mem_write(mode_p, b"r+b\x00")
        m.mu.mem_write(dir_p, b"I:\\FTX-1\\APP\x00")

        self.assertEqual(m.call_thumb(m.syms["api_sd_is_mounted"]), 1)
        fp = m.call_thumb(m.syms["api_sd_fopen"], path_p, mode_p)
        self.assertNotEqual(fp, 0)
        self.assertEqual(m.call_thumb(m.syms["api_sd_fseek"], fp, 16, 0), 0)
        m.mu.mem_write(buf_p, b"FSX9_OK!")
        self.assertEqual(m.call_thumb(m.syms["api_sd_fwrite"], buf_p, 1, 8, fp), 8)
        self.assertEqual(m.call_thumb(m.syms["api_sd_fseek"], fp, 16, 0), 0)
        m.mu.mem_write(buf_p + 0x40, b"\x00" * 16)
        self.assertEqual(m.call_thumb(m.syms["api_sd_fread"], buf_p + 0x40, 1, 8, fp), 8)
        self.assertEqual(bytes(m.mu.mem_read(buf_p + 0x40, 8)), b"FSX9_OK!")
        self.assertEqual(m.call_thumb(m.syms["api_sd_fclose"], fp), 0)
        self.assertEqual(m.vfs["TEST.BIN"][16:24], b"FSX9_OK!")

        dp = m.call_thumb(m.syms["api_sd_opendir"], dir_p)
        self.assertNotEqual(dp, 0)
        ent = m.call_thumb(m.syms["api_sd_readdir"], dp)
        self.assertNotEqual(ent, 0)
        self.assertEqual(m.call_thumb(m.syms["api_sd_closedir"], dp), 0)

        # Unmounted card check
        m.write_u32(FAT_MOUNT_FLAGS, 0)
        self.assertEqual(m.call_thumb(m.syms["api_sd_is_mounted"]), 0)
        self.assertEqual(m.call_thumb(m.syms["api_sd_fopen"], path_p, mode_p), 0)
        self.assertEqual(m.call_thumb(m.syms["api_sd_opendir"], dir_p), 0)

    # --- Part G: 7 NEW Wave 3 Tests (T7-1 SWAP, EXIT.FXS, T7-2 root fix, Audiocap 1998 bound) ---
    @staticmethod
    def _seed_pattern(addr: int, size: int, salt: int) -> bytes:
        # Deterministic fast pseudo-random pattern covering entire buffer including head/mid/tail
        words = size // 4
        out = bytearray(size)
        x = (0x9E3779B9 ^ (addr + salt)) & 0xFFFFFFFF
        for i in range(0, words):
            x = (x * 1664525 + 1013904223) & 0xFFFFFFFF
            struct.pack_into("<I", out, i * 4, x)
        for j in range(words * 4, size):
            out[j] = (j ^ salt) & 0xFF
        return bytes(out)

    def test_54_root_and_restore_ram_write_watch(self) -> None:
        m = R9Machine(load_d1=True, skip_splash=False)
        m.vfs["FREQHUD.FXA"] = (SD_APP / "FREQHUD.FXA").read_bytes()
        m.vfs["VFPBENCH.FXA"] = (SD_APP / "VFPBENCH.FXA").read_bytes()
        cube_alias = WORK / "out" / "test-fixtures" / "APP" / "CUBE3D.FXA"
        self.assertTrue(cube_alias.is_file(), "the v3 CUBE3D desktop fixture must exist")
        m.vfs["CUBE3D.FXA"] = cube_alias.read_bytes()
        expected_cold_code = verified_cold_code_from_swap(m, m.vfs["SWAP.BIN"])

        # Run the complete splash and desktop startup without gesture-based paging.
        covered = [
            ("GR2_FB0", FB0_ADDR, FB0_ADDR + FB_BYTES),
            ("GR2_FB3", FB3_ADDR, FB3_ADDR + FB_BYTES),
            ("GR1_FB1", FB1_ADDR, FB1_ADDR + FB_BYTES),
            ("GR1_FB4", FB4_ADDR, FB4_ADDR + FB_BYTES),
            ("GR0_FB2", FB2_ADDR, FB2_ADDR + FB_BYTES),
            ("B0", B0_START, B0_START + B0_SIZE),
            ("B1", B1_START, B1_START + B1_SIZE),
            ("A_TAIL", A_TAIL_START, 0x60A00000),
            ("GR1_SHADOW_PTR", GR1_SHADOW_PTR, GR1_SHADOW_PTR + 4),
            ("GR2_SHADOW_PTR", GR2_SHADOW_PTR, GR2_SHADOW_PTR + 4),
            ("FSX_TAIL_RAM", 0x606C2FBC, 0x606CD3C0),
        ]
        writes: list[tuple[int, int, int]] = []
        app_ticks = {"active": 0}

        def exercise_v3_app(mach: R9Machine, tick: int) -> None:
            if tick == 3:
                mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
            if mach.read_u32(mach.syms["fsx"] + 0x124):
                app_ticks["active"] += 1
                if app_ticks["active"] == 8:
                    mach.write_u32(mach.syms["fsx_back_pending"], 1)

        m.on_delay_cb = exercise_v3_app

        def on_ram_write(uc, _access, addr, size, _val, _ud) -> None:
            if (len(writes) < 64
                    and not any(lo <= addr and addr + size <= hi for _name, lo, hi in covered)):
                writes.append((addr, size, uc.reg_read(UC_ARM_REG_PC)))

        watch_ranges = ram_watch_ranges(covered)
        h_list = [m.mu.hook_add(UC_HOOK_MEM_WRITE, on_ram_write, begin=lo, end=hi)
                  for lo, hi in watch_ranges]
        m.run_from_root_hook(max_ticks=80)
        for h in h_list:
            m.mu.hook_del(h)
        self.assertEqual(bytes(m.mu.mem_read(COLD_CODE_ADDR, len(expected_cold_code))),
                         expected_cold_code,
                         "Cold-code load must copy the exact SFL-bound SWAP payload.")
        self.assertGreater(app_ticks["active"], 0,
                           "the all-RAM write audit must include a running v3 application")

        # Hook intervals include a boundary margin, so writes wholly inside audited regions are ignored.
        uncovered = writes
        self.assertEqual(
            uncovered, [],
            "FSX wrote outside SWAP-covered regions: " +
            ", ".join(f"{a:#x}+{s}@{p:#x}" for a, s, p in uncovered[:10]),
        )
        # FXV3 app lifecycle and package return are covered by test_v3_runtime;
        # this case keeps its independent root-write audit and explicit restore checks.

        mrestore = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        mrestore.vfs["SWAP.BIN"] = (SD_APP / "SWAP.BIN").read_bytes()
        mrestore.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()
        expected_restore_cold_code = verified_cold_code_from_swap(
            mrestore, mrestore.vfs["SWAP.BIN"])
        restore_cold_baseline = bytes(mrestore.mu.mem_read(
            COLD_REGION_START, COLD_REGION_END - COLD_REGION_START))
        restore_writes: list[tuple[int, int, int, int]] = []
        cold_restore_writes: list[tuple[int, int, int]] = []
        restore_gr2_shadow_before = mrestore.read_u32(GR2_SHADOW_PTR)
        # The restore path calls fsx_fast_copy32 on the saved root SP; its push {r4-r10,lr}
        # reserves exactly 32 B below SP. Do not permit writes above SP or outside this frame.

        def on_restore_write(uc, _access, addr, size, value, _ud) -> None:
            touches_gr2 = addr < GR2_SHADOW_PTR + 4 and addr + size > GR2_SHADOW_PTR
            touches_cold = addr < COLD_REGION_END and addr + size > COLD_REGION_START
            if touches_cold:
                if (COLD_REGION_START <= addr and addr + size <= COLD_REGION_END
                        and size == 1 and value == 0xFF):
                    cold_restore_writes.append((addr, size, value))
                else:
                    restore_writes.append((addr, size, value & 0xFFFFFFFF,
                                           uc.reg_read(UC_ARM_REG_PC)))
                return
            in_cov = any(lo <= addr and addr + size <= hi for _n, lo, hi in covered)
            in_rsp = root_temp_stack_lo <= addr and addr + size <= root_saved_sp
            valid_gr2 = addr == GR2_SHADOW_PTR and size == 4 and value in (FB0_ADDR, FB3_ADDR)
            violation = (touches_gr2 and not valid_gr2) or (not touches_gr2 and not in_cov and not in_rsp)
            if violation and len(restore_writes) < 64:
                restore_writes.append((addr, size, value & 0xFFFFFFFF, uc.reg_read(UC_ARM_REG_PC)))

        mrestore.write_u32(mrestore.syms["fsx_key_state"], 3)
        mrestore.max_delays = 600  # R11: SWAP 保存期间 SPLASH.FXS 不可跳过且每帧多次 dly_tsk（分块写），60 不够
        mrestore.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        mrestore.mu.reg_write(UC_ARM_REG_SP, 0x606E3800)
        root_saved_sp = mrestore.mu.reg_read(UC_ARM_REG_SP)
        root_temp_stack_lo = root_saved_sp - 0x20
        hrestore_list = [
            mrestore.mu.hook_add(UC_HOOK_MEM_WRITE, on_restore_write, begin=lo, end=hi)
            for lo, hi in watch_ranges
        ]
        mrestore.mu.emu_start(ROOT_SITE, 0, count=900_000_000)
        self.assertEqual(bytes(mrestore.mu.mem_read(COLD_CODE_ADDR, len(expected_restore_cold_code))),
                         expected_restore_cold_code,
                         "Cold-code entry must load the exact verified SWAP payload.")
        mrestore.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
        h_return = mrestore.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                                        begin=0x60443AEC, end=0x60443AEC)
        mrestore.delay_count = 0
        mrestore.max_delays = 100
        mrestore._ret(0)
        restore_pc = mrestore.mu.reg_read(UC_ARM_REG_PC) | (
            1 if (mrestore.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        mrestore.mu.emu_start(restore_pc, SENTINEL_RET, count=900_000_000)
        mrestore.mu.hook_del(h_return)
        # The root-return hook stops before the stock TID 64 hook runs. Model
        # the first completed stock frame that releases the cold-code mapping
        # while the write watch is still active.
        mrestore.call_thumb(mrestore.syms["fsx_root_redraw_progress"], count=500_000)
        for hrestore in hrestore_list:
            mrestore.mu.hook_del(hrestore)
        self.assertTrue(any(event[0] == "read" and event[1] == "SWAP.BIN"
                            for event in mrestore.io_events), "SWAP restore path was not exercised.")
        restore_gr2_writes = [event for event in restore_writes
                              if event[0] < GR2_SHADOW_PTR + 4 and event[0] + event[1] > GR2_SHADOW_PTR]
        self.assertTrue(all(a == GR2_SHADOW_PTR and size == 4 and value in (FB0_ADDR, FB3_ADDR)
                            for a, size, value, _pc in restore_gr2_writes),
                        "GR2 shadow pointer must remain within the registered framebuffer pair.")
        self.assertEqual(mrestore.read_u32(GR2_SHADOW_PTR), restore_gr2_shadow_before)
        cold_region_after_return = bytes(mrestore.mu.mem_read(
            COLD_REGION_START, COLD_REGION_END - COLD_REGION_START))
        self.assertEqual(cold_region_after_return, restore_cold_baseline,
                         "After one FSX entry/return cycle, the cold region must match the SFL baseline.")
        self.assertEqual(cold_region_after_return,
                         b"\xFF" * (COLD_REGION_END - COLD_REGION_START))
        self.assertEqual(
            cold_restore_writes,
            [(COLD_REGION_START + i, 1, 0xFF)
             for i in range(COLD_REGION_END - COLD_REGION_START)],
            "Returning to stock root may only fill the cold region with 0xFF.",
        )
        restore_uncovered = [
            (a, s, p) for a, s, value, p in restore_writes
            if not any(lo <= a and a + s <= hi for _n, lo, hi in covered)
            and not (root_temp_stack_lo <= a and a + s <= root_saved_sp)
            and not (a == GR2_SHADOW_PTR and s == 4 and value in (FB0_ADDR, FB3_ADDR))
        ]
        self.assertEqual(restore_uncovered, [],
                         "SWAP-restore writes must remain inside audited RAM ranges: " +
                         ", ".join(f"{a:#x}+{s}@{p:#x}" for a, s, p in restore_uncovered[:10]))

        # Explicit negative guards: FB2, B2, stock root stack 0x606E0000..0x606E4028, and 0x607C4BAC/B0 untouched
        self.assertEqual(m.mu.mem_read(FB2_ADDR, len(m.fb2_pattern)), m.fb2_pattern)
        for lo, hi, label in (
            (B2_START, B2_END, "B2"),
            (0x606CD3C0, 0x607C0000, "STOCK_DATA_&_ROOT_STACK"),
            (0x607C4BAC, 0x607C4BB4, "STOCK_PAGE_IDX"),
        ):
            hits = [(a, s, p) for a, s, p in writes if not (a + s <= lo or a >= hi)]
            self.assertEqual(hits, [], f"Forbidden writes in {label}: {hits[:5]}")

    def test_55_t7_1_swap_roundtrip_entry0_0x60443ae8(self) -> None:
        self._run_swap_roundtrip()

    def test_92_w6b_bad_stock_rom_signatures_force_full_swap(self) -> None:
        self._run_swap_roundtrip("rom-signature-mismatch")

    def test_93_w6b_overlay_screen_forces_full_swap(self) -> None:
        self._run_swap_roundtrip("overlay-screen")

    def test_95_w11_scope_mode_40_saves_history_band(self) -> None:
        self._run_swap_roundtrip("scope-history-40")

    def test_96_w11_scope_mode_80_saves_history_band(self) -> None:
        self._run_swap_roundtrip("scope-history-80")

    def test_97_w11_scope_mode_c0_saves_history_band(self) -> None:
        self._run_swap_roundtrip("scope-history-c0")

    def test_98_w11_live_scope_mode_alone_saves_history_band(self) -> None:
        self._run_swap_roundtrip("scope-live-only-40")

    def test_99_w11_cached_scope_mode_alone_saves_history_band(self) -> None:
        self._run_swap_roundtrip("scope-cache-only-80")

    def test_105_w11_scope_band_bad_front_drops_band_without_reboot(self) -> None:
        self._run_swap_roundtrip("scope-fault-front")

    def test_106_w11_scope_band_read_failure_drops_band_without_reboot(self) -> None:
        self._run_swap_roundtrip("scope-fault-read")

    def test_107_w11_scope_band_crc_failure_drops_band_without_reboot(self) -> None:
        self._run_swap_roundtrip("scope-fault-crc")

    def test_108_w11_legacy_scope_header_remains_valid(self) -> None:
        self._run_swap_roundtrip("scope-legacy-header")

    def test_109_w11_plain_lean_preserves_top_panel_band(self) -> None:
        self._run_swap_roundtrip("plain-panel")

    def test_110_w11_legacy_scope_grid_header_remains_valid(self) -> None:
        self._run_swap_roundtrip("scope-legacy-header-303")

    def _run_swap_roundtrip(self, compatibility_case: str | None = None) -> None:
        m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        m.enable_pmccntr_io_model()
        lean_build = os.environ.get("FSX_SWAP_LEAN", "1") == "1"
        if lean_build:
            # Give the runtime compatibility probe a supported stock page fixture.
            m.mu.mem_write(SNAPSHOT, b"\x20")
            m.mu.mem_write(RADIO_INIT_READY_ADDR + 0x18, b"\x01")
        if compatibility_case == "rom-signature-mismatch":
            for addr in (STOCK_REDRAW_ENTRY, STOCK_PAGE_REFRESH):
                signature = bytes(m.mu.mem_read(addr, 12))
                m.mu.mem_write(addr, bytes((signature[0] ^ 0xFF,)) + signature[1:])
        elif compatibility_case == "overlay-screen":
            m.mu.mem_write(SNAPSHOT, b"\x43")
        elif compatibility_case is not None and compatibility_case.startswith("scope-history-"):
            mode = int(compatibility_case.rsplit("-", 1)[1], 16)
            if mode not in (0x40, 0x80, 0xC0):
                raise ValueError(f"unknown scope history mode: {mode:#x}")
            m.mu.mem_write(SNAPSHOT + SCOPE_MODE_OFFSET, bytes((mode,)))
            m.mu.mem_write(RADIO_INIT_BUF + SCOPE_MODE_OFFSET, bytes((mode,)))
        elif compatibility_case == "scope-live-only-40":
            m.mu.mem_write(SNAPSHOT + SCOPE_MODE_OFFSET, b"\x40")
            m.mu.mem_write(RADIO_INIT_BUF + SCOPE_MODE_OFFSET, b"\x00")
        elif compatibility_case == "scope-cache-only-80":
            m.mu.mem_write(SNAPSHOT + SCOPE_MODE_OFFSET, b"\x00")
            m.mu.mem_write(RADIO_INIT_BUF + SCOPE_MODE_OFFSET, b"\x80")
        elif compatibility_case in ("scope-fault-front", "scope-fault-read", "scope-fault-crc",
                                     "scope-legacy-header", "scope-legacy-header-303"):
            m.mu.mem_write(SNAPSHOT + SCOPE_MODE_OFFSET, b"\x40")
            m.mu.mem_write(RADIO_INIT_BUF + SCOPE_MODE_OFFSET, b"\x40")
        elif compatibility_case == "plain-panel":
            m.mu.mem_write(SNAPSHOT + SCOPE_MODE_OFFSET, b"\x00")
            m.mu.mem_write(RADIO_INIT_BUF + SCOPE_MODE_OFFSET, b"\x00")
        elif compatibility_case is not None:
            raise ValueError(f"unknown SWAP compatibility probe: {compatibility_case}")
        scope_band_case = compatibility_case is not None and (
            compatibility_case.startswith("scope-history-") or
            compatibility_case in ("scope-live-only-40", "scope-cache-only-80",
                                   "scope-fault-front", "scope-fault-read", "scope-fault-crc",
                                   "scope-legacy-header", "scope-legacy-header-303")
        )
        plain_panel_case = compatibility_case == "plain-panel"
        expect_scope_band = lean_build and scope_band_case
        expect_fb2_grid_band = expect_scope_band and compatibility_case != "scope-legacy-header"
        expect_lean = lean_build and (compatibility_case is None or scope_band_case or plain_panel_case)
        expect_panel_band = expect_lean
        expect_panel_restore = expect_panel_band and compatibility_case not in (
            "scope-legacy-header", "scope-legacy-header-303")
        fallback_state: list[tuple[object, ...]] = []
        swap_ctx_addr = m.syms["swap_ctx"]
        frame_completed = False
        scope_restore_order: list[bool] = []
        if expect_scope_band or expect_panel_band:
            scope_restore_addr = m.syms["swap_restore_scope_band_after_frame"] & ~1

            def mark_scope_restore(uc, _address, _size, _ud) -> None:
                scope_restore_order.append(frame_completed)

            m.mu.hook_add(UC_HOOK_CODE, mark_scope_restore,
                          begin=scope_restore_addr, end=scope_restore_addr)

        def capture_restore_fallback(uc, _address, _size, _ud) -> None:
            ctx_words = tuple(
                struct.unpack("<I", uc.mem_read(swap_ctx_addr + off, 4))[0]
                for off in (248, 252, 256, 260, 264)
            )
            blob = m.vfs.get("SWAP.BIN", b"")
            mismatches = []
            for idx in range(8):
                addr, size, foff = struct.unpack_from("<III", blob, 56 + idx * 16)
                if bytes(uc.mem_read(addr, size)) != blob[foff:foff + size]:
                    mismatches.append(idx)
            fallback_state.append((ctx_words, uc.reg_read(UC_ARM_REG_LR),
                                   tuple(m.fread_calls[-5:]), tuple(mismatches)))

        fallback_addr = m.syms["swap_restore_reboot_fallback"] & ~1
        m.mu.hook_add(UC_HOOK_CODE, capture_restore_fallback,
                      begin=fallback_addr, end=fallback_addr)
        orig_swap_bytes = (SD_APP / "SWAP.BIN").read_bytes()
        m.vfs["SWAP.BIN"] = orig_swap_bytes
        splash_bytes = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        m.vfs_ui["ENTER.ftx1on"] = splash_bytes
        m.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()
        m.vfs["FREQHUD.FXA"] = (SD_APP / "FREQHUD.FXA").read_bytes()

        first_splash_data_bytes: list[int] = []

        self.assertNotIn("swap_draw_progress", m.syms,
                         "legacy SWAP progress renderer must not be linked into the animation build.")

        def mark_first_splash_frame(uc, _address, _size, _ud) -> None:
            if first_splash_data_bytes:
                return
            first_splash_data_bytes.append(sum(
                total for _fd, pos, total, mode, _sp in m.fwrite_calls
                if mode == "r+b" and pos >= SWAP_DATA_OFFSET
            ))

        decoder_addr = m.syms["anim_decode_frame"] & ~1
        m.mu.hook_add(UC_HOOK_CODE, mark_first_splash_frame,
                      begin=decoder_addr, end=decoder_addr)

        # Seed distinctive patterns in all 8 SWAP regions and the stock root stack.
        p_b0 = self._seed_pattern(B0_START, B0_SIZE, 0x11)
        p_b1 = self._seed_pattern(B1_START, B1_SIZE, 0x22)
        p_fb1 = self._seed_pattern(FB1_ADDR, FB_BYTES, 0x33)
        p_fb4 = self._seed_pattern(FB4_ADDR, FB_BYTES, 0x34)
        p_fb2 = self._seed_pattern(FB2_ADDR, FB_BYTES, 0x35)
        p_gr2_f = self._seed_pattern(FB0_ADDR, FB_BYTES, 0x44)
        p_gr2_b = self._seed_pattern(FB3_ADDR, FB_BYTES, 0x55)
        p_tail = self._seed_pattern(A_TAIL_START, A_TAIL_SWAP_SIZE, 0x66)
        p_stack = self._seed_pattern(0x606E0028, 0x4000, 0x77)

        m.mu.mem_write(B0_START, p_b0)
        m.mu.mem_write(B1_START, p_b1)
        m.mu.mem_write(FB1_ADDR, p_fb1)
        m.mu.mem_write(FB4_ADDR, p_fb4)
        m.mu.mem_write(FB2_ADDR, p_fb2)
        m.mu.mem_write(FB0_ADDR, p_gr2_f)
        m.mu.mem_write(FB3_ADDR, p_gr2_b)
        m.mu.mem_write(A_TAIL_START, p_tail)
        m.mu.mem_write(0x606E0028, p_stack)

        root_sp = 0x606E3800
        saved_regs = {
            UC_ARM_REG_R0: 0x01020304, UC_ARM_REG_R1: 0x11121314,
            UC_ARM_REG_R2: 0x21222324, UC_ARM_REG_R3: 0x31323334,
            UC_ARM_REG_R4: 0x41424344, UC_ARM_REG_R5: 0x51525354,
            UC_ARM_REG_R6: 0x61626364, UC_ARM_REG_R7: 0x71727374,
            UC_ARM_REG_R8: 0x81828384, UC_ARM_REG_R9: 0x91929394,
            UC_ARM_REG_R10: 0xA1A2A3A4, UC_ARM_REG_R11: 0xB1B2B3B4,
            UC_ARM_REG_R12: 0xC1C2C3C4, UC_ARM_REG_SP: root_sp,
            UC_ARM_REG_LR: 0x60443111, UC_ARM_REG_CPSR: 0x9000001F,  # N=1, V=1
        }
        m.write_u32(m.syms["fsx_key_state"], 3)
        for r, v in saved_regs.items():
            m.mu.reg_write(r, v)

        # Enter FSX via ROOT_SITE (0x60443AE8), play data animation -> desktop -> return.
        # First let desktop settle and verify SWAP.BIN save, then trigger tap (470, 24)!
        m.max_delays = 600  # SWAP chunks are interleaved with each animation frame delay.
        m.mu.emu_start(ROOT_SITE, 0, count=3_000_000_000)
        self.assertEqual(len(first_splash_data_bytes), 1, "SPLASH entry was not observed.")
        if compatibility_case is not None and not scope_band_case and not plain_panel_case:
            probe_hdr = m.vfs["SWAP.BIN"][:192]
            probe_entry_id = struct.unpack_from("<I", probe_hdr, 48)[0]
            probe_mask = ((probe_entry_id >> SWAP_HEADER_MASK_SHIFT) & SWAP_REGION_MASK_VALID
                          if probe_entry_id & 0x80000000 else 0xFF)
            self.assertEqual(
                (bool(probe_entry_id & SWAP_HEADER_MODE_LEAN), probe_mask),
                (False, 0xFF),
                "Compatibility failure or overlay must select full SWAP and save all regions.",
            )
            if lean_build:
                probe_log = m.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace")
                self.assertIn("swap_mode=full fallback=compat", probe_log,
                              "Compatibility fallback must be recorded in the SWAP timing log.")
        elif expect_scope_band:
            probe_entry_id = struct.unpack_from("<I", m.vfs["SWAP.BIN"][:192], 48)[0]
            probe_mask = ((probe_entry_id >> SWAP_HEADER_MASK_SHIFT) & SWAP_REGION_MASK_VALID
                          if probe_entry_id & SWAP_HEADER_FLAGS_VALID else 0xFF)
            self.assertEqual((bool(probe_entry_id & SWAP_HEADER_MODE_LEAN), probe_mask),
                             (True, 0x03 | SWAP_REGION_SCOPE_BAND |
                              SWAP_REGION_FB2_GRID_BAND),
                             "Scope lean must save B1, B0, both history bands, and the top panel band.")
        elif expect_panel_band:
            probe_entry_id = struct.unpack_from("<I", m.vfs["SWAP.BIN"][:192], 48)[0]
            probe_mask = ((probe_entry_id >> SWAP_HEADER_MASK_SHIFT) & SWAP_REGION_MASK_VALID
                          if probe_entry_id & SWAP_HEADER_FLAGS_VALID else 0xFF)
            self.assertEqual((bool(probe_entry_id & SWAP_HEADER_MODE_LEAN), probe_mask),
                             (True, 0x03 | SWAP_REGION_SCOPE_BAND),
                             "Plain lean must save the extended GR1 band in region 2.")
        self.assertLessEqual(first_splash_data_bytes[0], 2_000_000,
                             "SWAP data synchronously written before first SPLASH frame exceeded 2 MB.")
        cold_magic, cold_ver, cold_size, cold_crc, cold_ext_size, cold_ext_crc = struct.unpack_from(
            "<6I", orig_swap_bytes, COLD_META_OFFSET)
        self.assertEqual((cold_magic, cold_ver), (COLD_META_MAGIC, COLD_META_VERSION))
        cold_payload = orig_swap_bytes[COLD_PAYLOAD_OFFSET:COLD_PAYLOAD_OFFSET + cold_size]
        cold_ext = orig_swap_bytes[COLD_PAYLOAD_OFFSET + cold_size:
                                    COLD_PAYLOAD_OFFSET + cold_size + cold_ext_size]
        self.assertEqual(zlib.crc32(cold_payload) & 0xFFFFFFFF, cold_crc)
        self.assertEqual(zlib.crc32(cold_ext) & 0xFFFFFFFF, cold_ext_crc)
        self.assertEqual(bytes(m.mu.mem_read(COLD_CODE_ADDR, cold_size)), cold_payload,
                         "Cold code must be loaded and CRC-checked before animation playback.")
        self.assertEqual(bytes(m.mu.mem_read(A_TAIL_START, cold_ext_size)), cold_ext,
                         "Temporary A-tail extension must be loaded and CRC-checked before playback.")

        # Verify fixed-size SWAP save semantics, all regions, and write locations.
        self.assertFalse(m.fwrite_oob_attempted)
        swap_opens = [(p, md) for p, md in m.open_modes if p.endswith("SWAP.BIN")]
        expected_swap_modes = (["rb", "rb", "r+b"] if expect_lean
                               else ["rb", "r+b", "rb", "r+b"])
        self.assertEqual(swap_opens, [("I:\\FTX-1\\APP\\SWAP.BIN", mode)
                                      for mode in expected_swap_modes],
                         f"SWAP open sequence must follow compatibility mode {compatibility_case!r}.")
        expected_flushes = 2 if expect_lean else 3
        self.assertEqual(len(m.fflush_calls), expected_flushes,
                         "Tail backup (full only), SWAP finalization and timing log flush at safe points.")
        self.assertTrue(all(vol == FAT_VOL_PTR for vol in m.fflush_calls),
                        "FAT_FFLUSH must receive VOL* (*(void**)fp)!")
        self.assertIn("FSX.LOG", m.vfs)
        entry_timing = [line for line in m.vfs["FSX.LOG"].decode("utf-8", errors="replace").splitlines()
                        if "I_SWAP_TIMING" in line]
        self.assertEqual(len(entry_timing), 1)
        expected_log_mode = ("swap_mode=lean+scope-band"
                             if expect_scope_band or expect_panel_band else
                             "swap_mode=lean" if expect_lean else "swap_mode=full")
        for field in ("swap_save_ms=", "swap_restore_ms=", "sd_read_ms=", "sd_write_ms=",
                      "crc_ms=", "seek_count=", "read_bytes=", "write_bytes=",
                      "anim_validate_ms=", "anim_play_ms=", "module_load_ms=", "cold_load_ms=",
                      "exit_redraw_ms=", expected_log_mode):
            self.assertIn(field, entry_timing[0])
        self.assertEqual(len(m.vfs["SWAP.BIN"]), len(orig_swap_bytes))

        # B1 is saved on the private temporary stack outside the SWAP regions.
        b1_writes = [(pos, tot, sp) for _fd, pos, tot, md, sp in m.fwrite_calls
                     if md == "r+b" and SWAP_DATA_OFFSET <= pos < SWAP_DATA_OFFSET + B1_SIZE]
        self.assertGreater(len(b1_writes), 0)
        restore_stack_start, restore_stack_size = map_symbol_range("fsx_restore_stack")
        restore_stack_end = restore_stack_start + restore_stack_size
        for pos, tot, sp in b1_writes:
            self.assertTrue(restore_stack_start <= sp <= restore_stack_end,
                            f"B1 save at {pos} used bad SP {sp:#x}, outside private stack")
        other_writes = [(pos, tot, sp) for _fd, pos, tot, md, sp in m.fwrite_calls
                        if md == "r+b" and pos >= SWAP_DATA_OFFSET + B1_SIZE]
        self.assertGreater(len(other_writes), 0)
        a_tail_backup_start = SWAP_DATA_OFFSET + B1_SIZE + B0_SIZE + FB_BYTES * 3
        # Keep the exact expected stack depth while deriving its address from
        # the linked map; absolute SP values shift when the preceding image
        # layout changes.
        restore_stack_top = restore_stack_end & ~7
        expected_tail_depth = 0x78 if compatibility_case is not None else 0xE8
        for pos, tot, sp in other_writes:
            if a_tail_backup_start <= pos < a_tail_backup_start + A_TAIL_SWAP_SIZE:
                self.assertTrue(restore_stack_start <= sp <= restore_stack_end,
                                f"A-tail pre-save at {pos} used bad SP {sp:#x}, "
                                "outside the map-defined restore stack.")
                self.assertEqual(sp, restore_stack_top - expected_tail_depth,
                                 f"A-tail pre-save at {pos} must preserve its exact "
                                 "resident startup stack depth.")
            else:
                self.assertTrue(FSX_STACK_BOTTOM < sp <= FSX_STACK_TOP,
                                f"Non-B1 save at {pos} used bad SP {sp:#x} (expected B1 stack)")

        # Capture the single-layer GR2 desktop; RGB565 pure black is valid in R13.
        front = m.flip_calls[-1][3]
        save_rgb565_png(bytes(m.mu.mem_read(front, FB_BYTES)), PNG_DIR / "desktop_swap_ready.png")

        # Verify the 8-region SWAP header and its CRC.
        hdr_raw = m.vfs["SWAP.BIN"][:192]
        magic, ver, rcnt, tot_data = struct.unpack_from("<4I", hdr_raw, 0)
        self.assertEqual((magic, ver, rcnt, tot_data), (0x50575346, 2, 8, SWAP_TOTAL_DATA))
        restore_stack_start, restore_stack_size = map_symbol_range("fsx_restore_stack")
        restore_stack_end = restore_stack_start + restore_stack_size
        self.assertGreater(restore_stack_size, 0)
        swap_ranges = [
            struct.unpack_from("<II", hdr_raw, 56 + i * 16)
            for i in range(rcnt)
        ]
        swap_file_ranges = [
            (struct.unpack_from("<I", hdr_raw, 56 + i * 16 + 8)[0],
             struct.unpack_from("<I", hdr_raw, 56 + i * 16 + 4)[0])
            for i in range(rcnt)
        ]
        for region_start, region_size in swap_ranges:
            self.assertTrue(
                restore_stack_end <= region_start or region_start + region_size <= restore_stack_start,
                f"Restore stack [{restore_stack_start:#x}, {restore_stack_end:#x}) "
                f"overlaps SWAP region [{region_start:#x}, {region_start + region_size:#x})",
            )
        data_crc, hdr_crc = struct.unpack_from("<2I", hdr_raw, 184)
        self.assertEqual(hdr_crc, zlib.crc32(hdr_raw[:188]) & 0xFFFFFFFF)
        entry_id = struct.unpack_from("<I", hdr_raw, 48)[0]
        region_mask = ((entry_id >> SWAP_HEADER_MASK_SHIFT) & SWAP_REGION_MASK_VALID
                       if entry_id & 0x80000000 else 0xFF)
        lean_mode = bool(entry_id & SWAP_HEADER_MODE_LEAN)
        self.assertEqual(region_mask, (0x03 | SWAP_REGION_SCOPE_BAND |
                                       SWAP_REGION_FB2_GRID_BAND)
                         if expect_scope_band else
                         (0x03 | SWAP_REGION_SCOPE_BAND) if expect_panel_band else
                         0x03 if lean_mode else 0xFF)
        scope_saved_band = None
        fb2_saved_band = None
        panel_saved_band = None
        if expect_scope_band:
            band_addr, band_size, band_offset, band_crc = struct.unpack_from("<4I", hdr_raw, 56 + 2 * 16)
            grid_addr, grid_size, grid_offset, grid_crc = struct.unpack_from("<4I", hdr_raw, 56 + 3 * 16)
            saved_gr1_front = m.read_u32(swap_ctx_addr + 200)
            saved_gr1_back = m.read_u32(swap_ctx_addr + 204)
            self.assertEqual(band_addr, saved_gr1_back + PANEL_BAND_OFFSET)
            self.assertEqual(band_size, SCOPE_BAND_EXT_BYTES,
                             "GR1 history must cover the panel rows and the 215..420 scope band.")
            self.assertEqual(band_offset, SWAP_DATA_OFFSET + B1_SIZE + B0_SIZE)
            self.assertEqual(grid_addr, FB2_ADDR + SCOPE_BAND_OFFSET)
            self.assertEqual(grid_size, SCOPE_BAND_BYTES)
            self.assertEqual(grid_offset, SWAP_DATA_OFFSET + B1_SIZE + B0_SIZE + FB_BYTES)
            self.assertEqual(region_mask & (1 << 2), 0,
                             "GR1 history uses the extension mask bit, not a full-framebuffer bit.")
            self.assertEqual(region_mask & (1 << 3), 0,
                             "FB2 grid uses its extension flag, not a full GR2-front bit.")
            self.assertEqual(region_mask & SWAP_REGION_SCOPE_BAND, SWAP_REGION_SCOPE_BAND)
            self.assertEqual(region_mask & SWAP_REGION_FB2_GRID_BAND,
                             SWAP_REGION_FB2_GRID_BAND)
            scope_saved_band = m.vfs["SWAP.BIN"][band_offset:band_offset + band_size]
            fb2_saved_band = m.vfs["SWAP.BIN"][grid_offset:grid_offset + grid_size]
            source = p_fb1 if saved_gr1_front == FB1_ADDR else p_fb4 if saved_gr1_front == FB4_ADDR else None
            self.assertIsNotNone(source, f"Unexpected saved GR1 front {saved_gr1_front:#x}.")
            self.assertEqual(scope_saved_band,
                             source[PANEL_BAND_OFFSET:PANEL_BAND_OFFSET + SCOPE_BAND_EXT_BYTES],
                             "SWAP must save the exact 275-row band from the entry GR1 front buffer.")
            self.assertEqual(fb2_saved_band,
                             p_fb2[SCOPE_BAND_OFFSET:SCOPE_BAND_OFFSET + SCOPE_BAND_BYTES],
                             "SWAP must save the exact 206-row band from FB2 in its fixed slot.")
            self.assertEqual(band_crc, zlib.crc32(scope_saved_band) & 0xFFFFFFFF)
            self.assertEqual(grid_crc, zlib.crc32(fb2_saved_band) & 0xFFFFFFFF)
        if expect_panel_band:
            if scope_saved_band is None:
                band_addr, band_size, band_offset, band_crc = struct.unpack_from(
                    "<4I", hdr_raw, 56 + 2 * 16)
                saved_gr1_front = m.read_u32(swap_ctx_addr + 200)
                saved_gr1_back = m.read_u32(swap_ctx_addr + 204)
                self.assertEqual(
                    band_addr, saved_gr1_back + PANEL_BAND_OFFSET,
                    "The GR1 band must include the panel rows y=146..214 on every lean page.",
                )
                self.assertEqual(band_size, SCOPE_BAND_EXT_BYTES,
                                 "The GR1 band must include the panel rows y=146..214 on every lean page.")
                self.assertEqual(band_offset, SWAP_DATA_OFFSET + B1_SIZE + B0_SIZE)
                scope_saved_band = m.vfs["SWAP.BIN"][band_offset:band_offset + band_size]
                source = p_fb1 if saved_gr1_front == FB1_ADDR else p_fb4 if saved_gr1_front == FB4_ADDR else None
                self.assertIsNotNone(source, f"Unexpected saved GR1 front {saved_gr1_front:#x}.")
                self.assertEqual(scope_saved_band,
                                 source[PANEL_BAND_OFFSET:PANEL_BAND_OFFSET + SCOPE_BAND_EXT_BYTES])
                self.assertEqual(band_crc, zlib.crc32(scope_saved_band) & 0xFFFFFFFF)
            panel_saved_band = scope_saved_band[:PANEL_BAND_BYTES]
            self.assertEqual(panel_saved_band,
                             source[PANEL_BAND_OFFSET:PANEL_BAND_OFFSET + PANEL_BAND_BYTES],
                             "The 146..214 panel rows must be present in every lean GR1 history band.")
            self.assertLessEqual(SCOPE_BAND_EXT_BYTES, FB_BYTES,
                                 "The extended GR1 band must fit the unchanged region 2 framebuffer slot.")
            self.assertEqual(region_mask & SWAP_REGION_SCOPE_BAND, SWAP_REGION_SCOPE_BAND)
        saved_bytes = b"".join(
            m.vfs["SWAP.BIN"][offset:offset + size]
            for i, (offset, size) in enumerate(swap_file_ranges)
            if (region_mask & (1 << i)) or
               (i == 2 and region_mask & SWAP_REGION_SCOPE_BAND) or
               (i == 3 and region_mask & SWAP_REGION_FB2_GRID_BAND)
        )
        self.assertEqual(data_crc, zlib.crc32(saved_bytes) & 0xFFFFFFFF)

        if compatibility_case in ("scope-legacy-header", "scope-legacy-header-303"):
            # Re-encode a valid W11b/W11c record with its original GR1 band length.
            # Keep the W11c FB2 extension only for the legacy 0x303 header.
            legacy_swap = bytearray(m.vfs["SWAP.BIN"])
            legacy_header = bytearray(legacy_swap[:192])
            region2 = 56 + 2 * 16
            legacy_offset = SCOPE_BAND_OFFSET - PANEL_BAND_OFFSET
            legacy_band = scope_saved_band[legacy_offset:legacy_offset + SCOPE_BAND_BYTES]
            legacy_swap[band_offset:band_offset + SCOPE_BAND_BYTES] = legacy_band
            struct.pack_into("<II", legacy_header, region2,
                             saved_gr1_back + SCOPE_BAND_OFFSET, SCOPE_BAND_BYTES)
            struct.pack_into("<I", legacy_header, region2 + 12,
                             zlib.crc32(legacy_band) & 0xFFFFFFFF)
            legacy_entry_id = struct.unpack_from("<I", legacy_header, 48)[0]
            legacy_mask = ((legacy_entry_id >> SWAP_HEADER_MASK_SHIFT) & SWAP_REGION_MASK_VALID)
            if compatibility_case == "scope-legacy-header":
                legacy_mask &= ~SWAP_REGION_FB2_GRID_BAND
                struct.pack_into("<II", legacy_header, 56 + 3 * 16,
                                 m.read_u32(swap_ctx_addr + 208), FB_BYTES)
                struct.pack_into("<I", legacy_header, 56 + 3 * 16 + 12, 0)
                struct.pack_into("<II", legacy_header, 56 + 4 * 16, FB2_ADDR, FB_BYTES)
                struct.pack_into("<I", legacy_header, 56 + 4 * 16 + 12, 0)
            legacy_entry_id = ((legacy_entry_id & ~(SWAP_REGION_MASK_VALID << SWAP_HEADER_MASK_SHIFT)) |
                               (legacy_mask << SWAP_HEADER_MASK_SHIFT))
            struct.pack_into("<I", legacy_header, 48, legacy_entry_id)
            legacy_saved = b"".join(
                legacy_swap[offset:offset + (
                    SCOPE_BAND_BYTES if i == 2 or
                    (i == 3 and legacy_mask & SWAP_REGION_FB2_GRID_BAND) else size)]
                for i, (offset, size) in enumerate(swap_file_ranges)
                if (legacy_mask & (1 << i)) or
                   (i == 2 and legacy_mask & SWAP_REGION_SCOPE_BAND) or
                   (i == 3 and legacy_mask & SWAP_REGION_FB2_GRID_BAND)
            )
            struct.pack_into("<I", legacy_header, 184, zlib.crc32(legacy_saved) & 0xFFFFFFFF)
            struct.pack_into("<I", legacy_header, 188, zlib.crc32(legacy_header[:188]) & 0xFFFFFFFF)
            legacy_swap[:192] = legacy_header
            m.vfs["SWAP.BIN"] = legacy_swap

        swap_writes = [event for event in m.io_events if event[0] == "write" and event[1] == "SWAP.BIN"]
        if lean_mode:
            self.assertGreaterEqual(len(swap_writes), 38,
                                    "Lean SWAP must write both required RAM regions and both headers.")
        else:
            self.assertGreaterEqual(len(swap_writes), 82)  # historical full-mode minimum
        self.assertEqual(struct.unpack_from("<I", m.vfs["SWAP.BIN"])[0], 0x50575346,
                         "The SWAP header must be finalized before plugin mode begins.")

        # Dirty all 8 SWAP regions, both shadow pointers, and FLM2 before returning to radio.
        m.mu.mem_write(B0_START, b"\xAA\x55" * (B0_SIZE // 2))
        m.mu.mem_write(B1_START + 0x100, b"\xDE\xAD\xBE\xEF" * 1024)
        m.mu.mem_write(FB1_ADDR, b"\x12\x34" * (FB_BYTES // 2))
        m.mu.mem_write(FB4_ADDR, b"\x23\x45" * (FB_BYTES // 2))
        m.mu.mem_write(FB2_ADDR, b"\x34\x56" * (FB_BYTES // 2))
        m.mu.mem_write(FB0_ADDR, b"\x56\x78" * (FB_BYTES // 2))
        m.mu.mem_write(FB3_ADDR, b"\x9A\xBC" * (FB_BYTES // 2))
        # Do not overwrite A-tail while the temporary cold-code extension runs there.
        m.write_u32(GR2_SHADOW_PTR, FB3_ADDR)
        m.write_u32(GR1_FLM2, FB4_ADDR)
        m.write_u32(GR2_FLM2, FB3_ADDR)

        if expect_lean:
            # Lean restore must hand a blank radio-init page to the stock root before its first frame.
            m.mu.mem_write(RADIO_INIT_BUF, bytes((0xC7,)) * RADIO_INIT_PAGE_SIZE)
            m.mu.mem_write(RADIO_INIT_READY_ADDR + 5, b"\x00")

        # Tap [返回电台] at (470, 24) and wait for return to STOCK_ROOT_TARGET -> 0x60443AEC
        m.fread_calls.clear()
        m.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
        restore_delay_start = 0  # delay_count is reset to zero immediately below.
        injected_restore_touch = False

        def inject_restore_touch(mach: R9Machine, n: int) -> None:
            nonlocal injected_restore_touch
            # 只在 EXIT 动画已开始（EXIT.FXS 已打开）后注入，避免覆盖桌面按钮尚未处理的松开事件
            exit_started = any(p.endswith("EXIT.ftx1off") for p, _m in mach.open_modes)
            if n > restore_delay_start and exit_started and not injected_restore_touch:
                injected_restore_touch = True
                mach.touch_queue = [(2, 400, 240), (1, 0, 0), (0, 0, 0)]

        m.on_delay_cb = inject_restore_touch
        h_ret = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                              begin=0x60443AEC, end=0x60443AEC)
        m.delay_count = 0
        # Full compatibility fallback renders the same EXIT sequence while
        # carrying five saved framebuffers; let its asynchronous I/O pacing finish.
        m.max_delays = 100
        m._ret(0)
        pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        m.mu.emu_start(pc, SENTINEL_RET, count=3_000_000_000)
        m.mu.hook_del(h_ret)

        if expect_scope_band or expect_panel_band:
            self.assertEqual(scope_restore_order, [],
                             "Framebuffer history must not be restored before the first completed stock frame.")
        self.assertFalse(m.shutdown_called,
                         f"SWAP restore fallback diagnostics={fallback_state}")
        if lean_mode:
            self.assertEqual(bytes(m.mu.mem_read(RADIO_INIT_BUF, RADIO_INIT_PAGE_SIZE)),
                             b"\x00" * RADIO_INIT_PAGE_SIZE,
                             "Lean exit must clear RADIO_INIT_BUF before the first stock frame.")
            self.assertEqual(m.mu.mem_read(RADIO_INIT_READY_ADDR + 5, 1), b"\x01",
                             "Lean exit must set the radio-init ready flag before the first stock frame.")

        sync_restore_indices = (1, 7)  # B0 plus the fixed EXIT animation target
        sync_restore_bytes = sum(
            total for _fd, pos, total, _sp, file_key in m.fread_calls
            if file_key == "SWAP.BIN" and
            any(start <= pos < start + size for start, size in
                   (swap_file_ranges[i] for i in sync_restore_indices))
        )
        self.assertEqual(sync_restore_bytes, B0_SIZE + (0 if lean_mode else FB_BYTES))
        self.assertLessEqual(sync_restore_bytes, 1_560_000,
                             "Post-animation synchronous restore exceeded the R12-sized target.")

        self.assertTrue(injected_restore_touch, "No touch was injected during the EXIT animation.")
        self.assertGreaterEqual(sum(path.endswith("EXIT.ftx1off") for path, _mode in m.open_modes), 1,
                                f"EXIT animation did not play. opens={m.open_modes[-8:]}")
        self.assertEqual(
            m.root_original_calls, 1,
            f"SWAP return did not reach the original root; mode={(entry_timing[0] if entry_timing else 'unknown')}; "
            f"PC={m.mu.reg_read(UC_ARM_REG_PC):#x}; fallback={fallback_state}; "
            f"delay_count={m.delay_count}; delay_ticks={m.delay_ticks_total}; "
            f"anim_io_mode={m.read_u32(swap_ctx_addr + 248)}; "
            f"async_region={m.read_u32(swap_ctx_addr + 252)}; "
            f"async_offset={m.read_u32(swap_ctx_addr + 256)}; "
            f"anim_io_error={m.read_u32(swap_ctx_addr + 260)}; "
            f"reads={m.fread_calls[-8:]}; log={m.vfs.get('FSX.LOG', b'')[-1024:]!r}; "
            f"opens={m.open_modes[-10:]}",
        )
        self.assertEqual(m.mu.reg_read(UC_ARM_REG_PC), 0x60443AEC)
        if lean_mode:
            self.assertEqual(
                m.vdc_layer_calls[-3:],
                [("disable", 3, 0), ("disable", 4, 0), ("disable", 5, 0)],
                "Lean mode must close all radio layers before returning.",
            )
        # Verify SP during B1 restore is inside the dedicated map-defined stack.
        b1_reads = [(pos, tot, sp) for _fd, pos, tot, sp, file_key in m.fread_calls
                    if file_key == "SWAP.BIN"
                    and SWAP_DATA_OFFSET <= pos < SWAP_DATA_OFFSET + B1_SIZE]
        self.assertGreater(len(b1_reads), 0)
        for pos, tot, sp in b1_reads:
            self.assertTrue(restore_stack_start <= sp <= restore_stack_end,
                            f"B1 restore at {pos} used SP {sp:#x}, outside "
                            f"fsx_restore_stack [{restore_stack_start:#x}, {restore_stack_end:#x}]")

        # Verify byte-exact restoration of all 8 SWAP regions, shadows, FLM2, and CPU context.
        self.assertEqual(bytes(m.mu.mem_read(B0_START, B0_SIZE)), p_b0,
                         "One-byte SWAP corruption must be detected by exact B0 restoration.")
        self.assertEqual(bytes(m.mu.mem_read(B1_START, B1_SIZE)), p_b1)
        if lean_mode:
            for addr in (FB0_ADDR, FB1_ADDR, FB2_ADDR, FB3_ADDR, FB4_ADDR):
                self.assertEqual(bytes(m.mu.mem_read(addr, FB_BYTES)), b"\x00" * FB_BYTES,
                                 f"Lean return must clear transient framebuffer {addr:#x}.")
            self.assertEqual(bytes(m.mu.mem_read(A_TAIL_START, cold_ext_size)), cold_ext,
                             "Lean mode leaves the temporary extension staged until cold cleanup.")
        else:
            self.assertEqual(bytes(m.mu.mem_read(FB1_ADDR, FB_BYTES)), p_fb1)
            self.assertEqual(bytes(m.mu.mem_read(FB4_ADDR, FB_BYTES)), p_fb4)
            self.assertEqual(bytes(m.mu.mem_read(FB2_ADDR, FB_BYTES)), p_fb2)
            self.assertEqual(bytes(m.mu.mem_read(FB0_ADDR, FB_BYTES)), p_gr2_f)
            self.assertEqual(bytes(m.mu.mem_read(FB3_ADDR, FB_BYTES)), p_gr2_b)
            self.assertEqual(bytes(m.mu.mem_read(A_TAIL_START, A_TAIL_SWAP_SIZE)), p_tail)

        # Verify active root caller stack [root_sp, 0x606E4028) and deep unused stack [0x606E0028, root_sp-64)
        # remain untouched (entry push + exit fast_copy32 prologue only touch the 32 B scratch below root_sp)
        live_off = root_sp - 0x606E0028
        self.assertEqual(bytes(m.mu.mem_read(root_sp, 0x4000 - live_off)), p_stack[live_off:])
        self.assertEqual(bytes(m.mu.mem_read(0x606E0028, live_off - 64)), p_stack[: live_off - 64])
        self.assertEqual(m.read_u32(GR1_SHADOW_PTR), FB1_ADDR)
        self.assertEqual(m.read_u32(GR2_SHADOW_PTR), FB0_ADDR)
        self.assertEqual(m.read_u32(GR1_FLM2), FB1_ADDR)
        self.assertEqual(m.read_u32(GR2_FLM2), FB0_ADDR)
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 0)
        self.assertEqual(m.read_u32(m.syms["fsx_key_state"]), 0)

        # Verify root registers r0..r11, sp, lr=0x60443AEC, and CPSR_f=0x90000000 at 0x604B0BAC call site
        fr = m.root_target_full_regs
        for i, key in enumerate(("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10", "r11")):
            reg_enum = UC_ARM_REG_R0 + i if i <= 7 else (UC_ARM_REG_R8 + (i - 8))
            self.assertEqual(fr[key], saved_regs[reg_enum], f"Mismatch in {key}")
        self.assertEqual(fr["sp"], root_sp)
        self.assertEqual(fr["lr"], 0x60443AEC)
        self.assertEqual(fr["cpsr"] & 0xF0000000, 0x90000000)

        # Model one completed stock TID 64 frame by entering its sleep-return
        # hook, where the frame-progress callback releases the radio layers.
        frame_layer_start = len(m.vdc_layer_calls)
        h_frame_return = m.mu.hook_add(
            UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
            begin=STOCK_ROOT_SLEEP_TARGET, end=STOCK_ROOT_SLEEP_TARGET)
        # Model one 40 ms stock frame in the virtual PMCCNTR before the
        # sleep-return hook reports that the page redraw has completed.
        m.pmccntr_virtual_cycles = (m.pmccntr_virtual_cycles + 40 * 5879) & 0xFFFFFFFF
        m.mu.reg_write(UC_ARM_REG_SP, root_sp)
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        frame_completed = True
        if compatibility_case == "scope-fault-front":
            m.write_u32(GR1_SHADOW_PTR, FB2_ADDR)
        elif compatibility_case in ("scope-fault-read", "scope-fault-crc"):
            band_offset = m.read_u32(swap_ctx_addr + 56 + 2 * 16 + 8)
            if compatibility_case == "scope-fault-read":
                m.fail_fread_at = ("SWAP.BIN", band_offset)
            else:
                swap_fp = m.read_u32(swap_ctx_addr + 192)
                self.assertIn(swap_fp, m.open_files,
                              "The deferred scope restore must retain its SWAP handle until the band read.")
                swap_entry = m.open_files[swap_fp]
                self.assertEqual(swap_entry[1].upper(), "SWAP.BIN")
                swap_entry[2][band_offset] ^= 0x01
        m.mu.emu_start(ROOT_SLEEP_RETURN, SENTINEL_RET, count=3_000_000_000)
        m.mu.hook_del(h_frame_return)
        if compatibility_case in ("scope-fault-front", "scope-fault-read", "scope-fault-crc"):
            self.assertFalse(m.shutdown_called,
                             "A failed scope history writeback must never reboot the radio.")
        self.assertEqual(m.mu.reg_read(UC_ARM_REG_PC), STOCK_ROOT_SLEEP_TARGET,
                         "The stock root must finish one frame before the VDC layers reopen.")
        if compatibility_case in ("scope-fault-front", "scope-fault-read", "scope-fault-crc"):
            expected_reason = "GR1 front/read/CRC fail"
            self.assertEqual(m.read_u32(swap_ctx_addr + 192), 0,
                             "Failed scope restore must clear the SWAP file pointer.")
            self.assertFalse(any(entry[1].upper() == "SWAP.BIN" for entry in m.open_files.values()),
                             "Failed scope restore must close its SWAP file handle.")
            self.assertEqual(
                m.vdc_layer_calls[frame_layer_start:frame_layer_start + 3],
                [("enable", 3, 2), ("enable", 4, 3), ("enable", 5, 3)],
                "A failed scope restore must reopen all radio layers.",
            )
            self.assertEqual(scope_restore_order, [True],
                             "Failure handling must run after the completed stock frame.")
            log = m.vfs.get("FSX.LOG", b"").decode("utf-8", errors="replace")
            self.assertIn("W_SWAP_BAND", log)
            self.assertIn(expected_reason, log)
            if compatibility_case == "scope-fault-front":
                self.assertEqual(m.read_u32(GR1_SHADOW_PTR), FB2_ADDR)
            elif compatibility_case == "scope-fault-read":
                self.assertEqual(m.fread_failures, 1,
                                 "The read-failure case must fail the deferred band read.")
            else:
                self.assertTrue(any(row[1] == band_offset and row[4].upper() == "SWAP.BIN"
                                    for row in m.fread_calls),
                                "The CRC case must read the corrupted band bytes.")
            self.assertEqual(bytes(m.mu.mem_read(COLD_REGION_START,
                                                 COLD_REGION_END - COLD_REGION_START)),
                             b"\xFF" * (COLD_REGION_END - COLD_REGION_START),
                             "Failed scope restore must continue through cold-code cleanup.")
            return
        def cache_clean_covers(address: int, size: int) -> bool:
            return any(start <= address and start + length >= address + size
                       for start, length in m.dcache_clean_calls)

        if expect_scope_band:
            self.assertEqual(scope_restore_order, [True],
                             "FB2 and GR1 history must restore after the first completed stock frame.")
            if expect_fb2_grid_band:
                self.assertEqual(bytes(m.mu.mem_read(FB2_ADDR + SCOPE_BAND_OFFSET,
                                                     SCOPE_BAND_BYTES)),
                                 fb2_saved_band,
                                 "The FB2 grid band must be restored after the first stock frame.")
                self.assertTrue(cache_clean_covers(FB2_ADDR + SCOPE_BAND_OFFSET, SCOPE_BAND_BYTES),
                                "CACHE_CLEAN_DCACHE must cover the FB2 grid writeback range.")
        if expect_panel_restore:
            if not expect_scope_band:
                self.assertEqual(scope_restore_order, [True],
                                 "Plain-lean framebuffer rows must restore after the first stock frame.")
            self.assertIsNotNone(scope_saved_band)
            self.assertIsNotNone(panel_saved_band)
            for addr in (FB1_ADDR, FB4_ADDR):
                self.assertEqual(bytes(m.mu.mem_read(addr + PANEL_BAND_OFFSET,
                                                     SCOPE_BAND_EXT_BYTES)),
                                 scope_saved_band,
                                 f"The extended GR1 band must restore to both buffers ({addr:#x}).")
                self.assertEqual(bytes(m.mu.mem_read(addr, PANEL_BAND_OFFSET)),
                                 b"\x00" * PANEL_BAND_OFFSET,
                                 "The extended band must not restore pixels above y=146.")
                band_end = PANEL_BAND_OFFSET + SCOPE_BAND_EXT_BYTES
                self.assertEqual(bytes(m.mu.mem_read(addr + band_end, FB_BYTES - band_end)),
                                 b"\x00" * (FB_BYTES - band_end),
                                 "The extended band must not restore pixels below y=420.")
            live_front = m.read_u32(GR1_SHADOW_PTR)
            self.assertIn(live_front, (FB1_ADDR, FB4_ADDR))
            live_back = FB4_ADDR if live_front == FB1_ADDR else FB1_ADDR
            self.assertTrue(cache_clean_covers(live_front + PANEL_BAND_OFFSET,
                                               SCOPE_BAND_EXT_BYTES),
                            "CACHE_CLEAN_DCACHE must cover the GR1 front extended-band writeback.")
            self.assertTrue(cache_clean_covers(live_back + PANEL_BAND_OFFSET,
                                               SCOPE_BAND_EXT_BYTES),
                            "CACHE_CLEAN_DCACHE must cover the GR1 back extended-band writeback.")
        elif expect_scope_band:
            legacy_offset = SCOPE_BAND_OFFSET - PANEL_BAND_OFFSET
            legacy_band = scope_saved_band[legacy_offset:legacy_offset + SCOPE_BAND_BYTES]
            for addr in (FB1_ADDR, FB4_ADDR):
                self.assertEqual(bytes(m.mu.mem_read(addr + SCOPE_BAND_OFFSET, SCOPE_BAND_BYTES)),
                                 legacy_band,
                                 f"The legacy GR1 scope band must restore to both buffers ({addr:#x}).")
                self.assertEqual(bytes(m.mu.mem_read(addr, SCOPE_BAND_OFFSET)),
                                 b"\x00" * SCOPE_BAND_OFFSET)
            live_front = m.read_u32(GR1_SHADOW_PTR)
            live_back = FB4_ADDR if live_front == FB1_ADDR else FB1_ADDR
            self.assertTrue(cache_clean_covers(live_front + SCOPE_BAND_OFFSET, SCOPE_BAND_BYTES),
                            "CACHE_CLEAN_DCACHE must cover the legacy GR1 front scope writeback.")
            self.assertTrue(cache_clean_covers(live_back + SCOPE_BAND_OFFSET, SCOPE_BAND_BYTES),
                            "CACHE_CLEAN_DCACHE must cover the legacy GR1 back scope writeback.")
        if lean_mode:
            self.assertEqual(
                m.vdc_layer_calls[frame_layer_start:frame_layer_start + 3],
                [("enable", 3, 2), ("enable", 4, 3), ("enable", 5, 3)],
                "The redraw callback must re-enable all radio layers after the completed stock frame.",
            )
        else:
            self.assertEqual(
                m.vdc_layer_calls[frame_layer_start - 3:frame_layer_start],
                [("enable", 3, 2), ("enable", 4, 3), ("enable", 5, 3)],
                "Full mode must have restored all radio layers before returning to the root.",
            )
        self.assertEqual(bytes(m.mu.mem_read(COLD_REGION_START, COLD_REGION_END - COLD_REGION_START)),
                         b"\xFF" * (COLD_REGION_END - COLD_REGION_START),
                         "Normal radio return must erase and cache-clean the full cold-code image region.")
        exit_timing = [line for line in m.vfs["FSX.LOG"].decode("utf-8", errors="replace").splitlines()
                       if "I_SWAP_TIMING" in line]
        self.assertEqual(len(exit_timing), 2, "Entry and post-redraw exit timing must both be logged.")
        self.assertIn("exit_redraw_ms=", exit_timing[-1])

        def timing_value(field: str) -> int:
            token = next(part for part in exit_timing[-1].split() if part.startswith(field + "="))
            return int(token.split("=", 1)[1])

        for field in ("swap_save_ms", "swap_restore_ms", "sd_read_ms", "sd_write_ms",
                      "crc_ms", "anim_validate_ms", "anim_play_ms", "module_load_ms",
                      "cold_load_ms", "exit_redraw_ms", "read_bytes", "write_bytes"):
            self.assertGreaterEqual(timing_value(field), 0,
                                    f"{field} must be a non-negative PMCCNTR-derived value.")
        self.assertGreater(timing_value("swap_save_ms"), 0)
        self.assertGreater(timing_value("swap_restore_ms"), 0)
        self.assertGreater(timing_value("sd_read_ms"), 0)
        self.assertGreater(timing_value("sd_write_ms"), 0)
        if expect_scope_band:
            expected_band_ms = (170 if expect_panel_restore else 152) if expect_fb2_grid_band else 96
            self.assertEqual(timing_value("exit_redraw_ms"), expected_band_ms,
                             "The stock frame and deferred GR1/FB2 history restore must be timed.")
        else:
            expected_plain_redraw_ms = 114 if expect_panel_restore else 40
            self.assertEqual(timing_value("exit_redraw_ms"), expected_plain_redraw_ms,
                             "The plain lean stock frame and panel-band restore must be timed.")
        swap_ctx = m.syms["swap_ctx"]
        swap_read_bytes = m.read_u32(swap_ctx + 292)
        swap_write_bytes = m.read_u32(swap_ctx + 296)
        expected_gr1_read_bytes = (SCOPE_BAND_EXT_BYTES if expect_panel_restore else
                                   SCOPE_BAND_BYTES if expect_scope_band else 0)
        expected_fb2_read_bytes = SCOPE_BAND_BYTES if expect_fb2_grid_band else 0
        expected_read_data_bytes = (B1_SIZE + B0_SIZE + expected_gr1_read_bytes +
                                    expected_fb2_read_bytes if lean_mode else SWAP_TOTAL_DATA)
        expected_gr1_write_bytes = (SCOPE_BAND_EXT_BYTES if expect_panel_band else
                                    SCOPE_BAND_BYTES if expect_scope_band else 0)
        expected_fb2_write_bytes = SCOPE_BAND_BYTES if expect_scope_band else 0
        expected_write_data_bytes = (B1_SIZE + B0_SIZE + expected_gr1_write_bytes +
                                     expected_fb2_write_bytes if lean_mode else SWAP_TOTAL_DATA)
        self.assertEqual(swap_read_bytes, expected_read_data_bytes + 192,
                         "SWAP read bytes must equal the selected saved regions plus one header.")
        self.assertEqual(swap_write_bytes, expected_write_data_bytes + (384 if lean_mode else 388),
                         "SWAP write bytes must include selected data and the exact invalid/final headers.")
        self.assertEqual(timing_value("read_bytes"), swap_read_bytes)
        self.assertEqual(timing_value("write_bytes"), swap_write_bytes)
        if lean_mode:
            data_seek_offsets = [off for key, off, whence, _old, _new in m.fseek_calls
                                 if key == "SWAP.BIN" and whence == 0 and
                                 SWAP_DATA_OFFSET <= off < SWAP_DATA_OFFSET + SWAP_TOTAL_DATA]
            expected_seek_offsets = [
                SWAP_DATA_OFFSET, SWAP_DATA_OFFSET, SWAP_DATA_OFFSET + 0x57000,
                SWAP_DATA_OFFSET + B1_SIZE, SWAP_DATA_OFFSET + B1_SIZE,
            ]
            if expect_scope_band or expect_panel_band:
                expected_seek_offsets.extend((SWAP_DATA_OFFSET + B1_SIZE + B0_SIZE,) * 2)
            if expect_scope_band:
                grid_seek = SWAP_DATA_OFFSET + B1_SIZE + B0_SIZE + FB_BYTES
                expected_seek_offsets.append(grid_seek)
                if expect_fb2_grid_band:
                    expected_seek_offsets.append(grid_seek)
            self.assertEqual(sorted(data_seek_offsets), sorted(expected_seek_offsets),
                             "Lean save/restore must seek once per selected region pass, not once per chunk.")
        else:
            for idx in (2, 3, 4, 6):
                region_offset, region_size = swap_file_ranges[idx]
                region_end = region_offset + region_size
                region_seek_count = sum(
                    1 for key, off, whence, _old, _new in m.fseek_calls
                    if key == "SWAP.BIN" and whence == 0 and region_offset <= off < region_end
                )
                self.assertEqual(
                    region_seek_count, 2,
                    f"Full async SWAP region {idx} must seek once for save and once for restore, not once per chunk.",
                )
        print(
            "[v3.1.3 simulated SWAP] "
            f"mode={'lean' if lean_mode else 'full'} "
            f"read_bytes={swap_read_bytes} write_bytes={swap_write_bytes} "
            f"seek_count={m.read_u32(swap_ctx + 240)} "
            f"sd_read_cycles={m.read_u32(swap_ctx + 220)} "
            f"sd_write_cycles={m.read_u32(swap_ctx + 228)} "
            f"crc_cycles={m.read_u32(swap_ctx + 232)} "
            f"entry={entry_timing[0]} exit={exit_timing[-1]}", flush=True)

        # 3) Verify second FSX re-entry after returning to radio!
        m.fflush_calls.clear()
        m.touch_queue = [(0, 0, 0)]
        m.delay_count = 0
        m.max_delays = 600  # R11: SWAP 保存期间 SPLASH.FXS 不可跳过且每帧多次 dly_tsk（分块写），60 不够
        m.write_u32(m.syms["fsx_key_state"], 3)
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, root_sp)
        m.mu.emu_start(ROOT_SITE, 0, count=900_000_000)
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1)
        self.assertEqual(len(m.fflush_calls), expected_flushes,
                         "Re-entry flush count must include its selected SWAP mode and timing log.")

    def test_90_v313_unsupported_page_and_timeout_refresh_before_layer_enable(self) -> None:
        def prepare(opcode: int, redraw_start: int) -> tuple[R9Machine, int]:
            machine = R9Machine(skip_splash=True)
            machine.enable_pmccntr_io_model()
            self._seed_verified_cold_code_for_isolated_api_test(machine)
            ctx = machine.syms["swap_ctx"]
            machine.write_u32(ctx + 48, 0xC0030000)  # valid flags, lean mode, B1+B0 mask
            machine.write_u32(ctx + 320, redraw_start)
            machine.write_u32(ctx + 324, 0)
            machine.write_u32(ctx + 328, 1)
            machine.write_u32(ctx + 332, 0)
            machine.mu.mem_write(SNAPSHOT, bytes((opcode,)))
            machine.mu.mem_write(RADIO_INIT_READY_ADDR + 0x18, b"\x01")
            for addr in (FB0_ADDR, FB1_ADDR, FB2_ADDR, FB3_ADDR, FB4_ADDR):
                machine.mu.mem_write(addr, b"\x00" * FB_BYTES)
            return machine, ctx

        for label, opcode, redraw_start, expected_timeout in (
            ("unsupported-page", 0x43, 0, 0),
            ("redraw-timeout", 0x20, 0xFFFFFFFF - 7_000_000, 1),
        ):
            with self.subTest(label=label):
                m, ctx = prepare(opcode, redraw_start)
                m.call_thumb(m.syms["fsx_root_redraw_progress"], count=500_000)
                self.assertEqual(len(m.stock_page_refresh_calls), 1,
                                 "Unsupported stock screen and redraw timeout must force one full page refresh.")
                args = m.stock_page_refresh_calls[0]
                self.assertEqual(args[:4], (SNAPSHOT, RADIO_INIT_BUF, 1,
                                            m.mu.mem_read(UI_SCREEN_GUARD + 5, 1)[0]))
                self.assertEqual(args[4], b"\x00" * (5 * 4),
                                 "Stock page refresh must start only after all framebuffer heads were cleared.")
                self.assertEqual(m.read_u32(ctx + 328), 1,
                                 "Layers must remain disabled until the redraw stage completes.")
                m.call_thumb(m.syms["fsx_root_redraw_progress"], count=500_000)
                self.assertEqual(m.read_u32(ctx + 328), 0)
                self.assertEqual(m.read_u32(ctx + 332), expected_timeout)
                self.assertEqual(len(m.stock_page_refresh_calls), 1,
                                 "Stock page refresh must run exactly once before the layers reopen.")
                self.assertEqual(m.vdc_layer_calls,
                                 [("enable", 3, 2), ("enable", 4, 3), ("enable", 5, 3)],
                                 "All radio layers must reopen after the page refresh or timeout.")
                self.assertIn("FSX.LOG", m.vfs)
                log = m.vfs["FSX.LOG"].decode("utf-8", errors="replace")
                self.assertIn("I_SWAP_TIMING", log)
                if expected_timeout:
                    self.assertIn("redraw=timeout", log)

    def test_91_v313_crc32_combine_matches_stream_crc(self) -> None:
        m = R9Machine(skip_splash=True)
        self._seed_verified_cold_code_for_isolated_api_test(m)
        prefix = b"FTX-1 DISPLAY FSX v3.1.3 prefix\r\n"
        suffix = bytes(range(256)) * 17 + b"region boundary"
        combined = m.call_thumb(
            m.syms["crc32_combine"], zlib.crc32(prefix) & 0xFFFFFFFF,
            zlib.crc32(suffix) & 0xFFFFFFFF, len(suffix), count=1_000_000,
        )
        self.assertEqual(combined, zlib.crc32(prefix + suffix) & 0xFFFFFFFF,
                         "crc32_combine must equal the CRC of the streamed concatenated regions.")

    def test_94_w6c_a_tail_cold_extension_stays_read_only_through_pool_lease_and_exit(self) -> None:
        m = R9Machine(skip_splash=True)
        self._seed_verified_cold_code_for_isolated_api_test(m)
        ext_size = m.read_u32(m.syms["cold_expected_ext_size"])
        ext_end = A_TAIL_START + ext_size
        pool_start_expected = (ext_end + 63) & ~63
        self.assertGreater(ext_size, 0)
        self.assertLessEqual(pool_start_expected, A_TAIL_CANARY_ADDR)

        m.call_thumb(m.syms["pool_reset"])
        tail_seg = m.syms["pool_segs"] + 16
        pool_base, pool_size, _used, active = struct.unpack(
            "<4I", bytes(m.mu.mem_read(tail_seg, 16)))
        self.assertEqual(active, 1)
        self.assertGreaterEqual(
            pool_base, pool_start_expected,
            "A-tail pool must start at or beyond the 64-byte-aligned cold extension end.")
        self.assertEqual(pool_base, pool_start_expected,
                         "A-tail pool must begin at the aligned cold extension boundary.")
        self.assertEqual(pool_size, A_TAIL_CANARY_ADDR - pool_start_expected)

        regions_out = 0x607E2000
        m.mu.mem_write(regions_out, b"\x00" * (8 * 12))
        region_count = m.call_thumb(m.syms["api_mem_regions"], regions_out, 8)
        regions = [struct.unpack("<3I", bytes(m.mu.mem_read(regions_out + i * 12, 12)))
                   for i in range(region_count)]
        overlaps = [(base, base + size) for base, size, _flags in regions
                    if base < ext_end and base + size > A_TAIL_START]
        self.assertEqual(overlaps, [],
                         f"mem_regions must keep the staged extension out of app leases: {regions!r}")
        self.assertIn((pool_start_expected, pool_size),
                      [(base, size) for base, size, _flags in regions])

        b1_base = m.read_u32(m.syms["pool_segs"])
        b1_size = m.read_u32(m.syms["pool_segs"] + 4)
        self.assertEqual(m.call_thumb(m.syms["api_pool_alloc"], b1_size, 4), b1_base)
        tail_ptr = m.call_thumb(m.syms["api_pool_alloc"], pool_size, 64)
        self.assertEqual(tail_ptr, pool_start_expected,
                         "pool_alloc must return only the safe A-tail range after B1 is used.")
        ext_before = bytes(m.mu.mem_read(A_TAIL_START, ext_size))
        ext_crc_before = zlib.crc32(ext_before) & 0xFFFFFFFF
        canary_before = bytes(m.mu.mem_read(A_TAIL_CANARY_ADDR, 16))
        m.mu.mem_write(tail_ptr, b"\x5A" * pool_size)
        self.assertEqual(bytes(m.mu.mem_read(A_TAIL_START, ext_size)), ext_before,
                         "Filling the whole A-tail pool must not overwrite cold extension bytes.")
        self.assertEqual(zlib.crc32(bytes(m.mu.mem_read(A_TAIL_START, ext_size))) & 0xFFFFFFFF,
                         ext_crc_before,
                         "Cold extension CRC must survive a full A-tail pool allocation.")
        self.assertEqual(bytes(m.mu.mem_read(A_TAIL_CANARY_ADDR, 16)), canary_before,
                         "A-tail pool capacity must stop before the pool canary.")

        package_source = r'''#include <stdint.h>
#include "fsx_v3_api.h"

int app_main(const fsx_v3_ctx *k) {
    if (!k || !k->mem.regions || !k->mem.lease || !k->mem.release ||
        !k->mem.pool_alloc || !k->sys.exit_requested || !k->time.delay_ticks ||
        !k->gfx.canvas_acquire || !k->gfx.fill_rect || !k->gfx.present)
        return -1;
    fsx_v3_mem_region_t regions[16];
    fsx_v3_mem_lease_t lease;
    uint32_t count = k->mem.regions(regions, 16u);
    uint32_t tail_index = 0xFFFFFFFFu;
    for (uint32_t i = 0u; i < count && i < 16u; ++i) {
        if (regions[i].base >= 0x609EBE30u && regions[i].base < 0x60A00000u) {
            tail_index = i;
            break;
        }
    }
    if (tail_index == 0xFFFFFFFFu ||
        k->mem.lease(tail_index, regions[tail_index].size, 64u, &lease) != FSX_V3_OK)
        return -2;
    volatile uint8_t *leased = (volatile uint8_t *)lease.base;
    for (uint32_t i = 0u; i < lease.size; ++i) leased[i] = 0xA5u;
    if (k->mem.release(lease.token) != FSX_V3_OK) return -3;

    const uint32_t chunks[] = {4096u, 256u, 16u};
    for (uint32_t c = 0u; c < 3u; ++c) {
        void *p;
        while ((p = k->mem.pool_alloc(chunks[c], 16u)) != 0) {
            volatile uint8_t *dst = (volatile uint8_t *)p;
            for (uint32_t i = 0u; i < chunks[c]; ++i) dst[i] = 0x5Au;
        }
    }
    uint32_t canvas = (uint32_t)(uintptr_t)k->gfx.canvas_acquire();
    if (!canvas) return -4;
    k->gfx.fill_rect(canvas, 0u, 0u, 800u, 480u, 0x0841u);
    if (k->gfx.present(0u, 480u) != FSX_V3_OK) return -5;
    while (!k->sys.exit_requested()) k->time.delay_ticks(1u);
    return FSX_V3_OK;
}
'''
        task_tmp = Path(os.environ["FSX_TASK_TMPDIR"])
        package = build_inline_v3_pkg(
            task_tmp / "w6c-a-tail-app", "w6c_a_tail_app", package_source,
            name_zh="A尾段边界", name_en="A-tail Boundary",
            summary_zh="租约和池耗尽回归", summary_en="Lease and pool exhaustion regression")
        from v3_test_support import run_r9_desktop_lifecycle
        app_machine = R9Machine(skip_splash=True)
        app_machine.mu.mem_write(SNAPSHOT, b"\x20")
        app_machine.mu.mem_write(RADIO_INIT_READY_ADDR + 0x18, b"\x01")
        app_machine.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()
        swap_blob = app_machine.vfs["SWAP.BIN"]
        cold_meta = struct.unpack_from("<6I", swap_blob, COLD_META_OFFSET)
        cold_size, cold_ext_size, cold_ext_crc = cold_meta[2], cold_meta[4], cold_meta[5]
        cold_ext = swap_blob[COLD_PAYLOAD_OFFSET + cold_size:
                             COLD_PAYLOAD_OFFSET + cold_size + cold_ext_size]
        self.assertEqual(zlib.crc32(cold_ext) & 0xFFFFFFFF, cold_ext_crc)
        platform_return = {"app_seen": False, "requested": False}

        def return_to_radio_after_app(mach: R9Machine, _tick: int) -> None:
            active = bool(mach.read_u32(mach.syms["fsx"] + 0x124))
            if active:
                platform_return["app_seen"] = True
            elif platform_return["app_seen"] and not platform_return["requested"]:
                tail_bytes = bytes(mach.mu.mem_read(A_TAIL_START, cold_ext_size))
                platform_return["tail_crc_after_app"] = zlib.crc32(tail_bytes) & 0xFFFFFFFF
                tail_seg_addr = mach.syms["pool_segs"] + 16
                platform_return["tail_pool"] = struct.unpack(
                    "<4I", bytes(mach.mu.mem_read(tail_seg_addr, 16)))
                mach.touch_queue.extend([(2, 470, 24), (1, 0, 0), (0, 0, 0)])
                platform_return["requested"] = True

        try:
            app_state = run_r9_desktop_lifecycle(
                app_machine, package, "W6CPOOL.FTX1APP", back_after_ticks=4,
                on_delay_extra=return_to_radio_after_app)
        except UcError as exc:
            ext_now = bytes(app_machine.mu.mem_read(A_TAIL_START, cold_ext_size))
            tail_seg_addr = app_machine.syms["pool_segs"] + 16
            tail_pool_now = struct.unpack("<4I", bytes(app_machine.mu.mem_read(tail_seg_addr, 16)))
            raise AssertionError(
                f"Pool exhaustion exit emulator fault: {exc}; "
                f"PC={app_machine.mu.reg_read(UC_ARM_REG_PC):#x}, "
                f"LR={app_machine.mu.reg_read(UC_ARM_REG_LR):#x}, "
                f"tail_crc={zlib.crc32(ext_now) & 0xFFFFFFFF:#x}/{cold_ext_crc:#x}, "
                f"tail_pool={tail_pool_now}, transition={platform_return}") from exc
        self.assertTrue(app_state["started"],
                        f"Pool exhaustion probe did not start from the desktop: {app_state}, "
                        f"opens={app_machine.open_modes[-12:]}, "
                        f"log={app_machine.vfs.get('FSX.LOG', b'')[-512:]!r}")
        self.assertGreater(app_state["present_flips"], 0,
                           "Pool exhaustion probe must present before returning to the desktop.")
        self.assertTrue(app_state["returned"], "Pool exhaustion probe did not return to the desktop.")
        self.assertTrue(platform_return["app_seen"], "Pool exhaustion probe never became the active app.")
        self.assertTrue(platform_return["requested"], "Return-to-radio was not requested after the app returned.")
        self.assertEqual(platform_return.get("tail_crc_after_app"), cold_ext_crc,
                         "The app must not change the cold extension before SWAP restore begins.")
        entry_id = struct.unpack_from("<I", app_machine.vfs["SWAP.BIN"], 48)[0]
        mask = (entry_id >> SWAP_HEADER_MASK_SHIFT) & SWAP_REGION_MASK_VALID
        self.assertEqual((bool(entry_id & SWAP_HEADER_MODE_LEAN), mask),
                         (True, 0x03 | SWAP_REGION_SCOPE_BAND),
                         "This lean exit must save B1, B0, and the extended GR1 band only.")
        self.assertEqual(bytes(app_machine.mu.mem_read(A_TAIL_START, cold_ext_size)), cold_ext,
                         "Cold extension bytes must remain intact after app lease/pool exhaustion.")
        self.assertEqual(zlib.crc32(bytes(app_machine.mu.mem_read(A_TAIL_START, cold_ext_size))) & 0xFFFFFFFF,
                         cold_ext_crc,
                         "Cold extension CRC must be unchanged after the app returns.")
        exit_opens = sum(path.endswith("EXIT.ftx1off") for path, _mode in app_machine.open_modes)
        self.assertGreaterEqual(
            exit_opens, 1,
            "Pool exhaustion must still execute the exit animation path. "
            f"state={app_state}, opens={app_machine.open_modes[-12:]}, "
            f"reject={bytes(app_machine.mu.mem_read(app_machine.syms['fsx'] + 0x160, 64))!r}, "
            f"log={app_machine.vfs.get('FSX.LOG', b'')[-512:]!r}")
        self.assertEqual(app_machine.root_original_calls, 1,
                         "The platform must complete SWAP restore and return to the stock root.")
        redraw_ctx = app_machine.syms["swap_ctx"]
        self.assertEqual(app_machine.read_u32(redraw_ctx + 328), 1,
                         "The deferred GR1 band must remain pending until the first stock frame.")
        open_files = app_machine.open_files_without_system_font()
        self.assertEqual({app_machine.file_key_by_fd.get(fd) for fd in open_files}, {"SWAP.BIN"},
                         "Only the deferred SWAP handle may remain open before the stock redraw.")
        app_machine.call_thumb(app_machine.syms["fsx_root_redraw_progress"], count=3_000_000_000)
        self.assertEqual(app_machine.read_u32(redraw_ctx + 328), 0,
                         "The first stock frame must complete deferred GR1 band restoration.")
        self.assertEqual(app_machine.open_files_without_system_font(), {},
                         "Deferred SWAP must close after the stock frame restores the panel band.")
        cache_fetch_regions = {row["region"] for row in app_machine.cache_exec_fetches}
        self.assertEqual(
            cache_fetch_regions,
            {"cold_code", "cold_extension", "v3_module", "v3_app"},
            f"The cache model must observe synced cold, extension, module and app first fetches: "
            f"writes={app_machine.cache_exec_records!r}, fetches={app_machine.cache_exec_fetches!r}",
        )
        self.assertIsNone(app_machine.cache_model_violation)
        self.assertGreaterEqual(app_machine.cache_branch_predictor_invalidations, 4,
                                "Executable loads must invalidate I-cache and branch prediction.")

    def test_56_t7_1_swap_roundtrip_entry1_0x60443b14(self) -> None:
        m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        m.enable_pmccntr_io_model()
        m.vfs["SWAP.BIN"] = (SD_APP / "SWAP.BIN").read_bytes()
        m.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()

        # Use opposite GR1 buffer polarity: GR1_FRONT = FB4, GR1_BACK = FB1 (temp stack = FB1 top)!
        m.write_u32(GR1_SHADOW_PTR, FB4_ADDR)
        m.write_u32(GR1_FLM2, FB4_ADDR)

        p_b0 = self._seed_pattern(B0_START, B0_SIZE, 0xA1)
        p_b1 = self._seed_pattern(B1_START, B1_SIZE, 0xB2)
        p_gr1_f = self._seed_pattern(FB4_ADDR, FB_BYTES, 0xC3)
        p_gr1_b = bytes(m.mu.mem_read(FB1_ADDR, FB_BYTES))
        p_gr2_f = self._seed_pattern(FB0_ADDR, FB_BYTES, 0xD4)
        p_gr2_b = self._seed_pattern(FB3_ADDR, FB_BYTES, 0xE5)
        p_tail = self._seed_pattern(A_TAIL_START, A_TAIL_SWAP_SIZE, 0xF6)
        m.mu.mem_write(B0_START, p_b0)
        m.mu.mem_write(B1_START, p_b1)
        m.mu.mem_write(FB4_ADDR, p_gr1_f)
        m.mu.mem_write(FB0_ADDR, p_gr2_f)
        m.mu.mem_write(FB3_ADDR, p_gr2_b)
        m.mu.mem_write(A_TAIL_START, p_tail)

        root_sp = 0x606E3900
        saved = {
            UC_ARM_REG_R1: 0x10101010, UC_ARM_REG_R2: 0x20202020, UC_ARM_REG_R3: 0x30303030,
            UC_ARM_REG_R4: 0x40404040, UC_ARM_REG_R5: 0x50505050, UC_ARM_REG_R6: 0x60606060,
            UC_ARM_REG_R7: 0x70707070, UC_ARM_REG_R8: 0x80808080, UC_ARM_REG_R9: 0x90909090,
            UC_ARM_REG_R10: 0xA0A0A0A0, UC_ARM_REG_R11: 0xB0B0B0B0, UC_ARM_REG_R12: 0xC0C0C0C0,
            UC_ARM_REG_SP: root_sp, UC_ARM_REG_LR: 0x60443777, UC_ARM_REG_CPSR: 0x6000001F,  # Z=1, C=1
        }
        m.write_u32(m.syms["fsx_key_state"], 3)
        for r, v in saved.items():
            m.mu.reg_write(r, v)

        m.max_delays = 600  # R11: SWAP 保存期间 SPLASH.FXS 不可跳过且每帧多次 dly_tsk（分块写），60 不够
        m.mu.emu_start(ROOT_SLEEP_RETURN, 0, count=900_000_000)

        # B1 writes must use the private temporary stack, outside SWAP-covered buffers.
        b1_writes = [sp for _fd, pos, _t, _md, sp in m.fwrite_calls
                     if SWAP_DATA_OFFSET <= pos < SWAP_DATA_OFFSET + B1_SIZE]
        self.assertGreater(len(b1_writes), 0)
        save_stack_start, save_stack_size = map_symbol_range("fsx_restore_stack")
        self.assertTrue(all(save_stack_start <= sp <= save_stack_start + save_stack_size for sp in b1_writes))

        # Dirty RAM, tap (470, 24), wait until landing on 0x60443B18
        m.mu.mem_write(B0_START, b"\x99" * B0_SIZE)
        # A-tail is executing the staged extension until restore has returned.
        m.fread_calls.clear()
        m.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
        restore_delay_start = 0  # delay_count is reset to zero immediately below.
        injected_restore_touch = False

        def inject_restore_touch(mach: R9Machine, n: int) -> None:
            nonlocal injected_restore_touch
            # 只在 EXIT 动画已开始（EXIT.FXS 已打开）后注入，避免覆盖桌面按钮尚未处理的松开事件
            exit_started = any(p.endswith("EXIT.ftx1off") for p, _m in mach.open_modes)
            if n > restore_delay_start and exit_started and not injected_restore_touch:
                injected_restore_touch = True
                mach.touch_queue = [(2, 400, 240), (1, 0, 0), (0, 0, 0)]

        m.on_delay_cb = inject_restore_touch
        h_sleep = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                                begin=STOCK_ROOT_SLEEP_TARGET, end=STOCK_ROOT_SLEEP_TARGET)
        m.delay_count = 0
        m.max_delays = 100
        m._ret(0)
        pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        m.mu.emu_start(pc, SENTINEL_RET, count=900_000_000)
        m.mu.hook_del(h_sleep)

        self.assertEqual(m.mu.reg_read(UC_ARM_REG_PC), STOCK_ROOT_SLEEP_TARGET)
        self.assertTrue(injected_restore_touch, "No touch was injected during the EXIT animation.")
        self.assertGreaterEqual(sum(path.endswith("EXIT.ftx1off") for path, _mode in m.open_modes), 1,
                                "EXIT animation did not play.")
        self.assertEqual(m.mu.reg_read(UC_ARM_REG_R0), m.read_u32(ROOT_SLEEP_LIT))
        for r in (UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                  UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
                  UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12,
                  UC_ARM_REG_SP, UC_ARM_REG_LR):
            self.assertEqual(m.mu.reg_read(r), saved[r], f"Mismatch on reg {r}")
        self.assertEqual(m.mu.reg_read(UC_ARM_REG_CPSR) & 0xF0000000, 0x60000000)
        self.assertEqual(bytes(m.mu.mem_read(B0_START, B0_SIZE)), p_b0)
        self.assertEqual(bytes(m.mu.mem_read(B1_START, B1_SIZE)), p_b1)
        swap_entry_id = struct.unpack_from("<I", m.vfs["SWAP.BIN"], 48)[0]
        lean_mode = bool(swap_entry_id & SWAP_HEADER_MODE_LEAN)
        if lean_mode:
            for addr in (FB0_ADDR, FB1_ADDR, FB2_ADDR, FB3_ADDR, FB4_ADDR):
                self.assertEqual(bytes(m.mu.mem_read(addr, FB_BYTES)), b"\x00" * FB_BYTES,
                                 f"Lean return must clear transient framebuffer {addr:#x}.")
        else:
            self.assertEqual(bytes(m.mu.mem_read(FB4_ADDR, FB_BYTES)), p_gr1_f)
            self.assertEqual(bytes(m.mu.mem_read(FB1_ADDR, FB_BYTES)), p_gr1_b)
            self.assertEqual(bytes(m.mu.mem_read(FB0_ADDR, FB_BYTES)), p_gr2_f)
            self.assertEqual(bytes(m.mu.mem_read(FB3_ADDR, FB_BYTES)), p_gr2_b)
            self.assertEqual(bytes(m.mu.mem_read(A_TAIL_START, A_TAIL_SWAP_SIZE)), p_tail)

    def test_57_t7_1_swap_fault_fallbacks(self) -> None:
        # Part A: Save failure cases must set swap_ready=0, ignore (470, 24), keep [退出(重启)]
        swap_full = (SD_APP / "SWAP.BIN").read_bytes()
        save_faults = [
            ("sd_unmounted", lambda m: m.write_u32(FAT_MOUNT_FLAGS, 0)),
            ("missing_swap", lambda m: setattr(m, "fail_swap_save_open", True)),
            ("undersized_swap", lambda m: m.vfs.__setitem__("SWAP.BIN", swap_full[:3_000_000])),
            ("short_fwrite", lambda m: (m.vfs.__setitem__("SWAP.BIN", swap_full), setattr(m, "fail_fwrite_after", 4))),
            ("fflush_fail", lambda m: (m.vfs.__setitem__("SWAP.BIN", swap_full), setattr(m, "fflush_rc", -1))),
            ("fclose_fail", lambda m: (m.vfs.__setitem__("SWAP.BIN", swap_full), setattr(m, "fclose_rc", -1))),
        ]
        for label, setup in save_faults:
            m = R9Machine(skip_splash=True)
            setup(m)
            if label not in ("sd_unmounted", "undersized_swap"):
                # These cases exercise the save-failure UI on a compatible stock
                # main page. Unsupported pages require a full pre-save of A-tail.
                m.mu.mem_write(RADIO_INIT_READY_ADDR + 0x18, b"\x01")
            if label in ("sd_unmounted", "undersized_swap"):
                # R13c requires a readable, correctly sized SWAP cold payload
                # before entry. These fixtures must return to stock root.
                m.run_from_root_hook(max_ticks=40, stop_on_root_return=True)
                self.assertEqual(m.read_u32(m.syms["fsx_active"]), 0, label)
                self.assertEqual(m.root_original_calls, 1, label)
                self.assertFalse(m.shutdown_called, label)
                self.assertEqual(m.delay_args, [100], label)
                self.assertEqual(
                    bytes(m.mu.mem_read(COLD_REGION_START, COLD_REGION_END - COLD_REGION_START)),
                    b"\xFF" * (COLD_REGION_END - COLD_REGION_START), label,
                )
                continue
            # Run desktop, tap (470, 24) (must be ignored!), then tap [退出(重启)] (700, 20)
            m.touch_queue = [
                (0, 0, 0), (2, 10, 10), (1, 0, 0), (0, 0, 0),
                (2, 470, 24), (1, 0, 0), (0, 0, 0),
                (2, 700, 20), (1, 0, 0),
            ]
            m.run_from_root_hook(max_ticks=40)
            self.assertTrue(m.shutdown_called, f"{label}: [退出] should trigger shutdown cleanly")
            self.assertEqual(m.root_original_calls, 0, f"{label}: (470, 24) must NOT return to root!")
            del m
            gc.collect()

        # Part B: Restore failure cases (corrupt header CRC, corrupt GR2 region CRC, corrupt B1 CRC, missing SWAP.BIN)
        # Must immediately call STOCK_SHUTDOWN_EXEC (0x6041445C), NEVER return to root!
        def corrupt_bytes(blob: bytes, ofs: int) -> bytes:
            ba = bytearray(blob)
            ba[ofs] ^= 0xFF
            return bytes(ba)

        swap_entry_id = struct.unpack_from("<I", swap_full, 48)[0]
        fixture_lean = bool(swap_entry_id & SWAP_HEADER_MODE_LEAN)
        restore_faults = [
            ("bad_hdr_crc", lambda m: m.vfs.__setitem__("SWAP.BIN", corrupt_bytes(m.vfs["SWAP.BIN"], 156))),
            ("bad_b1_crc", lambda m: m.vfs.__setitem__("SWAP.BIN", corrupt_bytes(m.vfs["SWAP.BIN"], SWAP_DATA_OFFSET + 1024))),
            ("swap_deleted", lambda m: m.vfs.pop("SWAP.BIN", None)),
        ]
        if fixture_lean:
            # Lean stores only B1/B0. Corruption checks therefore target its second saved region.
            restore_faults.insert(1, ("bad_b0_crc", lambda m: m.vfs.__setitem__(
                "SWAP.BIN", corrupt_bytes(m.vfs["SWAP.BIN"], SWAP_DATA_OFFSET + B1_SIZE + 100))))
        else:
            # Full mode keeps the historical GR2 corruption case on saved framebuffer bytes.
            restore_faults.insert(1, ("bad_gr2_crc", lambda m: m.vfs.__setitem__(
                "SWAP.BIN", corrupt_bytes(m.vfs["SWAP.BIN"],
                    SWAP_DATA_OFFSET + B1_SIZE + B0_SIZE + 3 * FB_BYTES + 100))))
        for label, corruptor in restore_faults:
            m = R9Machine(skip_splash=True)
            m.vfs["SWAP.BIN"] = swap_full
            m.run_from_root_hook(max_ticks=60)
            corruptor(m)
            m.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
            m.delay_count = 0
            m.max_delays = 80
            m._ret(0)
            pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
            m.mu.emu_start(pc, SENTINEL_RET, count=900_000_000)
            self.assertTrue(
                m.shutdown_called,
                f"{label}: restore failure must trigger 0x6041445C reboot! "
                f"root_calls={m.root_original_calls}, active={m.read_u32(m.syms['fsx_active'])}, "
                f"swap_busy={m.read_u32(m.syms['fsx'] + 0x110)}, delay_count={m.delay_count}, "
                f"PC={m.mu.reg_read(UC_ARM_REG_PC):#x}, open_files={list(m.open_files)}, "
                f"recent_reads={[e for e in m.io_events if e[0] == 'read'][-8:]}",
            )
            self.assertEqual(m.root_original_calls, 0, f"{label}: must NEVER return to root with corrupt RAM!")
            del m
            gc.collect()

    def test_58_r13_optional_exit_data_file_and_missing_fallback_skips(self) -> None:
        swap_full = (SD_APP / "SWAP.BIN").read_bytes()

        # 1) Data-only EXIT playback on single-layer GR1; pure black remains valid.
        m1 = R9Machine(skip_splash=True)
        m1.vfs["SWAP.BIN"] = swap_full
        m1.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()
        m1.run_from_root_hook(max_ticks=60)
        exit_frames = []
        def sample_exit_frame(mach: R9Machine, _n: int) -> None:
            if (mach.read_u32(mach.syms["fsx"] + 0x120) != 0
                    and any(path.endswith("EXIT.ftx1off") for path, _mode in mach.open_modes)):
                # R13b restores one saved GR1 buffer asynchronously and draws
                # each EXIT frame into the other, currently displayed buffer.
                front = mach.read_u32(GR1_SHADOW_PTR)
                exit_frames.append(bytes(mach.mu.mem_read(front, FB_BYTES)))
        m1.on_delay_cb = sample_exit_frame
        m1.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
        h_ret1 = m1.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                                begin=0x60443AEC, end=0x60443AEC)
        m1.delay_count = 0
        # Let the full animation and interleaved SWAP restore complete.
        m1.max_delays = 600
        m1._ret(0)
        pc1 = m1.mu.reg_read(UC_ARM_REG_PC) | (1 if (m1.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        m1.mu.emu_start(pc1, SENTINEL_RET, count=900_000_000)
        m1.mu.hook_del(h_ret1)
        self.assertGreaterEqual(len(exit_frames), 18)
        self.assertGreaterEqual(len(set(exit_frames)), 18,
                                "EXIT animation must draw at least 18 distinct frames in the saved front buffer.")
        self.assertLessEqual(save_rgb565_png(exit_frames[10], PNG_DIR / "exit_anim.png"), 800 * 480)
        del m1
        gc.collect()

        # 2) Missing optional exit file skips animation but still completes SWAP restore.
        m2 = R9Machine(skip_splash=True)
        m2.vfs["SWAP.BIN"] = swap_full
        m2.run_from_root_hook(max_ticks=60)
        m2.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
        m2.delay_count = 0
        m2.max_delays = 600
        h_ret2 = m2.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                                begin=0x60443AEC, end=0x60443AEC)
        m2._ret(0)
        pc2 = m2.mu.reg_read(UC_ARM_REG_PC) | (1 if (m2.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        m2.mu.emu_start(pc2, SENTINEL_RET, count=900_000_000)
        m2.mu.hook_del(h_ret2)
        self.assertFalse(m2.shutdown_called)
        self.assertEqual(m2.root_original_calls, 1)
        self.assertEqual(m2.open_files_without_system_font(), {})
        self.assertNotIn("run_builtin_exit_anim", m2.syms)

    def test_59_t7_2_power_long_press_root_fix_and_wup_suppress(self) -> None:
        m = R9Machine(load_d1=True, skip_splash=True)
        m.enable_pmccntr_io_model()
        m.vfs["SWAP.BIN"] = (SD_APP / "SWAP.BIN").read_bytes()
        m.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()

        p_b0 = self._seed_pattern(B0_START, B0_SIZE, 0x31)
        p_b1 = self._seed_pattern(B1_START, B1_SIZE, 0x42)
        p_gr1 = self._seed_pattern(FB1_ADDR, FB_BYTES, 0x53)
        m.mu.mem_write(B0_START, p_b0)
        m.mu.mem_write(B1_START, p_b1)
        m.mu.mem_write(FB1_ADDR, p_gr1)

        # Simulate wup_tsk returning E_QOVR (-43) on initial wake AND verify tolerance
        m.wup_tsk_rc = -43
        m.invoke_sender(0x0322, 1)
        m.invoke_sender(0x0322, 2)
        self.assertEqual(len(m.wup_calls), 1)

        m.max_delays = 60
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, 0x606E3800)
        m.mu.emu_start(ROOT_SITE, 0, count=900_000_000)
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1)

        # Suppress wup_tsk(64) across 260 events (> 255 count cap!) while FSX active
        ctx = m.mu.context_save()
        for i in range(260):
            m.invoke_sender(0x0300 + (i % 10), 1)
        self.assertEqual(len(m.wup_calls), 1, "Must NEVER call wup_tsk(64) again while fsx_active != 0!")

        # Power short-press (sub=1, 0) keeps FSX running
        m.invoke_sender(0x031F, 1)
        m.invoke_sender(0x031F, 0)
        m.mu.context_restore(ctx)
        self.assertEqual(m.read_u32(m.syms["fsx_pwr_long_pending"]), 0)

        # Power long-press (0x031F, 2) with swap_ready==1 -> passes to MAIN, restores RAM via SWAP, returns to root!
        before_ev = len(m.sender_events)
        m.invoke_sender(0x031F, 2)
        self.assertEqual(m.sender_events[before_ev:], [(b"\xe0\x02\x03\x1f\x00", 5)])
        m.mu.context_restore(ctx)
        self.assertEqual(m.read_u32(m.syms["fsx_pwr_long_pending"]), 1)

        h_ret = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                              begin=0x60443AEC, end=0x60443AEC)
        injected_restore_touch = False
        exit_api_frames = 0
        exit_visible_frames = 0
        last_exit_frame: bytes | None = None

        def count_exit_api_frame(uc, _address, _size, _ud) -> None:
            nonlocal exit_api_frames, exit_visible_frames, last_exit_frame
            exit_started = (m.read_u32(m.syms["fsx"] + 0x120) != 0
                            and any(path.endswith("EXIT.ftx1off") for path, _mode in m.open_modes))
            if exit_started:
                exit_api_frames += 1
                front = m.read_u32(GR1_SHADOW_PTR)
                frame = bytes(m.mu.mem_read(front, FB_BYTES))
                if frame != last_exit_frame:
                    exit_visible_frames += 1
                    last_exit_frame = frame
                m.io_events.append(("exit-frame", "", front))

        h_exit_api_frames = m.mu.hook_add(
            UC_HOOK_CODE, count_exit_api_frame,
            begin=m.syms["flip_gr1_to_back"] & ~1,
            end=m.syms["flip_gr1_to_back"] & ~1)

        def inject_restore_touch(mach: R9Machine, _n: int) -> None:
            nonlocal injected_restore_touch
            # 只在 EXIT 动画已开始（EXIT.FXS 已打开）后注入，避免覆盖桌面按钮尚未处理的松开事件
            exit_started = (mach.read_u32(mach.syms["fsx"] + 0x120) != 0
                            and any(p.endswith("EXIT.ftx1off") for p, _m in mach.open_modes))
            if exit_started:
                if not injected_restore_touch:
                    injected_restore_touch = True
                    mach.touch_queue = [(2, 400, 240), (1, 0, 0), (0, 0, 0)]

        m.on_delay_cb = inject_restore_touch
        m.delay_count = 0
        m.max_delays = 600
        m._ret(0)
        pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        try:
            m.mu.emu_start(pc, SENTINEL_RET, count=900_000_000)
        except Exception as exc:
            fail_pc = m.mu.reg_read(UC_ARM_REG_PC)
            fail_cpsr = m.mu.reg_read(UC_ARM_REG_CPSR)
            raise AssertionError(
                f"Desktop long-press recovery stopped at PC=0x{fail_pc:08X}, "
                f"CPSR=0x{fail_cpsr:08X}, SP=0x{m.mu.reg_read(UC_ARM_REG_SP):08X}, "
                f"active={m.read_u32(m.syms['fsx_active'])}, "
                f"pending={m.read_u32(m.syms['fsx_pwr_long_pending'])}"
            ) from exc
        m.mu.hook_del(h_ret)
        m.mu.hook_del(h_exit_api_frames)

        self.assertFalse(m.poweroff_called, "T7-2 root fix must return to root instead of calling 0x60414468!")
        self.assertTrue(injected_restore_touch, "No touch was injected during the EXIT animation.")
        self.assertGreaterEqual(exit_api_frames, 20,
                                "EXIT.FXS stopped before rendering a full animation cycle.")
        self.assertEqual(exit_api_frames % 20, 0, "A touch interrupted an EXIT animation cycle.")
        self.assertGreaterEqual(exit_visible_frames, 18,
                                "EXIT.FXS did not show a full set of distinct frames.")
        self.assertEqual(m.root_original_calls, 1)
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 0)
        self.assertEqual(bytes(m.mu.mem_read(B0_START, B0_SIZE)), p_b0)
        self.assertEqual(bytes(m.mu.mem_read(B1_START, B1_SIZE)), p_b1)
        self.assertEqual(bytes(m.mu.mem_read(FB1_ADDR, FB_BYTES)), p_gr1)

        # Async restore spans indices 2..6 in the R13c order:
        # B1, B0, GR2 back, GR2 front, FB2, A tail, GR1 back, GR1 front.
        async_start = SWAP_DATA_OFFSET + B1_SIZE + B0_SIZE
        async_end = async_start + FB_BYTES * 4 + A_TAIL_SWAP_SIZE
        async_reads = [
            (i, event) for i, event in enumerate(m.io_events)
            if event[0] == "read" and event[1] == "SWAP.BIN" and async_start <= event[2] < async_end
        ]
        expected_async_chunks = (
            4 * ((FB_BYTES + SWAP_CHUNK_BYTES - 1) // SWAP_CHUNK_BYTES) +
            ((A_TAIL_SWAP_SIZE + SWAP_CHUNK_BYTES - 1) // SWAP_CHUNK_BYTES)
        )
        self.assertEqual(len(async_reads), expected_async_chunks)
        frame_indices = [i for i, event in enumerate(m.io_events) if event[0] == "exit-frame"]
        frames_during_restore = [i for i in frame_indices
                                 if async_reads[0][0] < i < async_reads[-1][0]]
        self.assertGreaterEqual(len(frames_during_restore), 18,
                                "Async SWAP restore did not progress while EXIT frames were displayed.")

        # Physical long-press while the real FREQHUD entry is running must pass through MAIN,
        # then restore SWAP and resume the saved stock-root context without powering off directly.
        running = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
        running.enable_pmccntr_io_model()
        running.vfs["FREQHUD.FXA"] = (SD_APP / "FREQHUD.FXA").read_bytes()
        running.vfs["SWAP.BIN"] = (SD_APP / "SWAP.BIN").read_bytes()
        running.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()
        p_b0_run = self._seed_pattern(B0_START, B0_SIZE, 0x61)
        p_b1_run = self._seed_pattern(B1_START, B1_SIZE, 0x72)
        p_gr1_run = self._seed_pattern(FB1_ADDR, FB_BYTES, 0x83)
        running.mu.mem_write(B0_START, p_b0_run)
        running.mu.mem_write(B1_START, p_b1_run)
        running.mu.mem_write(FB1_ADDR, p_gr1_run)

        plugin_state = {"entered": False, "stopped": False}
        plugin_stack_sp: list[int] = []

        def stop_at_plugin_delay(machine, _ticks) -> None:
            if machine.read_u32(machine.syms["fsx"] + 0x124) != 0:
                plugin_state["entered"] = True
                if not plugin_state["stopped"]:
                    plugin_state["stopped"] = True
                    plugin_stack_sp.append(machine.mu.reg_read(UC_ARM_REG_SP))
                    machine.mu.emu_stop()

        running.on_delay_cb = stop_at_plugin_delay
        running.touch_queue = [
            (0, 0, 0), (2, 10, 10), (1, 0, 0), (0, 0, 0),
            (2, 250, 148), (1, 0, 0),
        ]
        running.write_u32(running.syms["fsx_key_state"], 3)
        running.max_delays = 240
        running.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        running.mu.reg_write(UC_ARM_REG_SP, 0x606E3800)
        running.mu.emu_start(ROOT_SITE, 0, count=900_000_000)
        self.assertTrue(plugin_state["entered"], "FREQHUD did not enter its packaged plugin code.")
        self.assertTrue(plugin_state["stopped"], "FREQHUD did not reach its delay callback while active.")
        self.assertEqual(running.read_u32(running.syms["fsx_active"]), 1)

        # Short press is forwarded once and leaves the running plugin active.
        power_ctx = running.mu.context_save()
        power_event_start = len(running.sender_events)
        running.invoke_sender(0x031F, 1)
        self.assertEqual(running.sender_events[power_event_start:], [(b"\xe0\x01\x03\x1f\x00", 5)])
        running.mu.context_restore(power_ctx)
        self.assertEqual(running.read_u32(running.syms["fsx_pwr_long_pending"]), 0)
        self.assertEqual(running.read_u32(running.syms["fsx_active"]), 1)

        self.assertEqual(running.read_u32(running.syms["fsx_active"]), 1)
        self.assertFalse(running.poweroff_called)

        # A physical long press while FREQHUD is active must be forwarded once,
        # terminate the plugin, restore SWAP, and resume the original root path.
        long_event_start = len(running.sender_events)
        long_ctx = running.mu.context_save()
        running.invoke_sender(0x031F, 2)
        self.assertEqual(running.sender_events[long_event_start:], [(b"\xe0\x02\x03\x1f\x00", 5)])
        running.mu.context_restore(long_ctx)
        self.assertEqual(running.read_u32(running.syms["fsx_pwr_long_pending"]), 1)
        self.assertEqual(running.read_u32(running.syms["fsx_active"]), 1)

        h_root = running.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                                     begin=0x60443AEC, end=0x60443AEC)
        restore_stack_sp: list[int] = []
        restore_entry = running.syms["swap_restore_on_temp"] & ~1

        def track_restore_stack(uc, _address, _size, _ud) -> None:
            restore_stack_sp.append(uc.reg_read(UC_ARM_REG_SP))

        h_restore = running.mu.hook_add(UC_HOOK_CODE, track_restore_stack,
                                        begin=restore_entry, end=restore_entry)
        restore_path_hits: list[str] = []
        restore_min_sp = [0xFFFFFFFF]
        path_hooks = []

        def mark_path(name: str):
            def callback(uc, _address, _size, _ud) -> None:
                restore_min_sp[0] = min(restore_min_sp[0], uc.reg_read(UC_ARM_REG_SP))
                restore_path_hits.append(
                    f"{name}@sp={uc.reg_read(UC_ARM_REG_SP):08x},"
                    f"r0={uc.reg_read(UC_ARM_REG_R0):08x},r1={uc.reg_read(UC_ARM_REG_R1):08x},"
                    f"lr={uc.reg_read(UC_ARM_REG_LR):08x}"
                )
            return callback

        for name in ("swap_restore_on_temp", "run_exit_anim", "swap_read_region_range",
                     "swap_finish_restore_on_temp", "render_exit_and_shutdown", "fsx_return_to_root",
                     "fsx_restore_unexpected_return"):
            address = running.syms[name] & ~1
            path_hooks.append(running.mu.hook_add(UC_HOOK_CODE, mark_path(name),
                                                  begin=address, end=address))
        invalid_mem: list[tuple[int, ...]] = []

        def trace_invalid_mem(uc, access, address, size, value, _ud) -> bool:
            invalid_mem.append((access, address, size, uc.reg_read(UC_ARM_REG_PC),
                                uc.reg_read(UC_ARM_REG_SP), uc.reg_read(UC_ARM_REG_R0),
                                uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2),
                                uc.reg_read(UC_ARM_REG_R3), uc.reg_read(UC_ARM_REG_LR)))
            return False

        h_invalid = running.mu.hook_add(UC_HOOK_MEM_INVALID, trace_invalid_mem)
        running.delay_count = 0
        running.max_delays = 240
        resume_pc = running.mu.reg_read(UC_ARM_REG_PC) | (
            1 if (running.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        try:
            running.mu.emu_start(resume_pc, SENTINEL_RET, count=900_000_000)
        except Exception as exc:
            pc = running.mu.reg_read(UC_ARM_REG_PC)
            cpsr = running.mu.reg_read(UC_ARM_REG_CPSR)
            ctx_addr = running.syms["fsx_root_ctx"]
            root_state = tuple(running.read_u32(ctx_addr + off) for off in (0, 0x38, 0x3C, 0x40))
            plugin_regs = tuple(running.mu.reg_read(reg) for reg in (
                UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                UC_ARM_REG_SP, UC_ARM_REG_LR))
            fsx_active = running.read_u32(running.syms["fsx_active"])
            pwr_pending = running.read_u32(running.syms["fsx_pwr_long_pending"])
            raise AssertionError(
                f"Long-press recovery stopped at PC=0x{pc:08X}, CPSR=0x{cpsr:08X}, "
                f"root(entry,sp,lr,cpsr)={root_state}, root_calls={running.root_original_calls}, "
                f"fsx_active={fsx_active}, pending={pwr_pending}, regs={plugin_regs}, "
                f"plugin_sp={plugin_stack_sp}, restore_sp={restore_stack_sp}, "
                f"stack_lowest_sp=0x{restore_min_sp[0]:08X}, "
                f"stack_range=0x{running.syms['fsx_restore_stack']:08X}.."
                f"0x{running.syms['fsx_restore_stack'] + 2048:08X}, "
                f"swap_ready={running.read_u32(running.syms['fsx'] + 0x10C)}, "
                f"swap_busy={running.read_u32(running.syms['fsx'] + 0x110)}, "
                f"restore_path={restore_path_hits}, shutdown={running.shutdown_called}, "
                f"invalid_mem={invalid_mem}, open_modes={running.open_modes[-6:]}, "
                f"b0_window={bytes(running.mu.mem_read(B0_START + 0xA0, 16)).hex()}, "
                f"min_path_sp=0x{restore_min_sp[0]:08X}"
            ) from exc
        running.mu.hook_del(h_root)
        running.mu.hook_del(h_restore)
        running.mu.hook_del(h_invalid)
        for hook in path_hooks:
            running.mu.hook_del(hook)
        # `h_root` stops before the first stock frame. Complete the redraw
        # handoff so the deferred cold-code clear is observed at its real point.
        # call_thumb uses FSX_STACK_TOP inside B1; the real first stock frame
        # runs on the restored stock-root stack, outside the saved B1 image.
        root_context = running.mu.context_save()
        running.mu.reg_write(UC_ARM_REG_CPSR, 0x3F)
        running.mu.reg_write(UC_ARM_REG_SP, 0x606E3800)
        running.mu.reg_write(UC_ARM_REG_LR, SENTINEL_RET | 1)
        running.mu.emu_start(running.syms["fsx_root_redraw_progress"],
                             SENTINEL_RET, count=500_000)
        self.assertEqual(running.mu.reg_read(UC_ARM_REG_PC), SENTINEL_RET,
                         "The simulated first stock frame must complete the redraw handoff.")
        running.mu.context_restore(root_context)

        self.assertFalse(running.poweroff_called,
                         "Plugin power long press must return to root, not call DISPLAY power-off directly.")
        self.assertEqual(running.root_original_calls, 1,
                         "The no-request path must resume the original root call exactly once.")
        self.assertEqual(len(plugin_stack_sp), 1)
        self.assertEqual(len(restore_stack_sp), 1,
                         "The common SWAP restore entry must run exactly once.")
        # R13 enlarged the isolated recovery stack to 4 KiB.
        restore_stack_top = (running.syms["fsx_restore_stack"] + 4096) & ~7
        self.assertEqual(restore_stack_sp[0], restore_stack_top,
                         "SWAP recovery must start at the dedicated FSX temporary stack top.")
        self.assertTrue(0x606C2FBC <= restore_stack_sp[0] <= 0x606CD3C0,
                        "The temporary stack must remain inside the unswapped FSX core payload.")
        self.assertNotEqual(restore_stack_sp[0], plugin_stack_sp[0],
                            "Recovery must not use the plugin's stack.")
        self.assertEqual(running.read_u32(running.syms["fsx_active"]), 0,
                         "The plugin must be terminated before root resumes.")
        self.assertEqual(bytes(running.mu.mem_read(COLD_REGION_START, COLD_REGION_END - COLD_REGION_START)),
                         b"\xFF" * (COLD_REGION_END - COLD_REGION_START),
                         "Power-long-press radio return must erase the cold-code image region.")
        self.assertEqual(running.read_u32(running.syms["fsx_pwr_long_pending"]), 0)
        self.assertEqual(bytes(running.mu.mem_read(B0_START, B0_SIZE)), p_b0_run)
        self.assertEqual(bytes(running.mu.mem_read(B1_START, B1_SIZE)), p_b1_run)
        self.assertEqual(bytes(running.mu.mem_read(FB1_ADDR, FB_BYTES)), p_gr1_run)
        self.assertTrue(any(event[0] == "read" and event[1] == "SWAP.BIN"
                            for event in running.io_events), "SWAP data was not restored.")
        power_frames = [event for event in running.sender_events[long_event_start:]
                        if event[0] == b"\xe0\x02\x03\x1f\x00"]
        self.assertEqual(power_frames, [(b"\xe0\x02\x03\x1f\x00", 5)],
                         "0x031F long press must be delivered to MAIN exactly once.")

    def test_63_r13c_bilingual_sfl_keeps_cold_image_region_and_binds_swap_payload(self) -> None:
        hashes: dict[str, str] = {}
        for language, build_dir in (("zh", OUT), ("en", OUT / "en")):
            manifest_path = build_dir / "FSX-R9-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["language"], language)
            sfl_path = build_dir / "FTX-1_DISPLAY_V0110.SFL"
            self.assertEqual(hashlib.sha256(sfl_path.read_bytes()).hexdigest(),
                             manifest["output"]["sfl_sha256"])
            payload, info = unpack_sfl(sfl_path.read_bytes())
            baseline, baseline_info = unpack_sfl(Path(manifest["baseline_path"]).read_bytes())
            self.assertTrue(info["crc_matches"])
            self.assertTrue(baseline_info["crc_matches"])
            cold_lo = COLD_REGION_START - IMAGE_BASE
            cold_hi = COLD_REGION_END - IMAGE_BASE
            self.assertEqual(payload[cold_lo:cold_hi], baseline[cold_lo:cold_hi])
            self.assertEqual(payload[cold_lo:cold_hi],
                             b"\xFF" * (COLD_REGION_END - COLD_REGION_START))

            swap = (build_dir / "SD" / "FTX-1" / "APP" / "SWAP.BIN").read_bytes()
            magic, version, size, crc, ext_size, ext_crc = struct.unpack_from(
                "<6I", swap, COLD_META_OFFSET)
            self.assertEqual((magic, version), (COLD_META_MAGIC, COLD_META_VERSION))
            code = swap[COLD_PAYLOAD_OFFSET:COLD_PAYLOAD_OFFSET + size]
            ext = swap[COLD_PAYLOAD_OFFSET + size:COLD_PAYLOAD_OFFSET + size + ext_size]
            self.assertEqual(zlib.crc32(code) & 0xFFFFFFFF, crc)
            self.assertEqual(zlib.crc32(ext) & 0xFFFFFFFF, ext_crc)
            linked = Elf32(build_dir / "fsx-r9.elf").section(".second_payload")[1]
            self.assertEqual(code, linked)
            linked_ext = Elf32(build_dir / "fsx-r9.elf").section(".second_ext_payload")[1]
            self.assertEqual(ext, linked_ext)
            symbols = Elf32(build_dir / "fsx-r9.elf").symbols()
            expected_size, expected_crc = struct.unpack_from(
                "<II", payload, symbols["cold_expected_size"] - IMAGE_BASE)
            self.assertEqual((expected_size, expected_crc),
                             (size, crc), "SFL cold-code constants must bind this language's SWAP payload.")
            expected_ext_size, expected_ext_crc = struct.unpack_from(
                "<II", payload, symbols["cold_expected_ext_size"] - IMAGE_BASE)
            self.assertEqual((expected_ext_size, expected_ext_crc), (ext_size, ext_crc))
            self.assertLessEqual(COLD_PAYLOAD_OFFSET + size + ext_size, SWAP_DATA_OFFSET)
            hashes[language] = manifest["output"]["sfl_sha256"]
        self.assertNotEqual(hashes["zh"], hashes["en"])

    def test_69_r14_slow_sd_block_cost_above_frame_budget_still_progresses(self) -> None:
        """HIL regression: one 32 KiB SD block costs more than a whole animation
        delay. Entry and exit must still make SWAP progress and finish."""

        class SlowSDMachine(R9Machine):
            _ALLOW_DESKTOP_SNAPSHOT = False

        m = SlowSDMachine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=False)
        m.enable_pmccntr_io_model()
        # A 32 KiB block costs 131k cycles (~2.3 ticks): slower than a frame
        # budget while avoiding the redundant multi-cycle wait of the 12-cycle case.
        m.pmccntr_cycles_per_io_byte = 4
        m.vfs_ui["ENTER.ftx1on"] = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        m.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()
        zero_progress: list[int] = []

        def on_delay(mach: R9Machine, _n: int) -> None:
            if mach.read_u32(mach.syms["fsx_anim_io_budget_cycles"]) != 0:
                chunks = mach.read_u32(mach.syms["fsx_anim_io_chunks_last_delay"])
                if chunks == 0:
                    zero_progress.append(mach.delay_count)

        m.on_delay_cb = on_delay
        m.run_from_root_hook(max_ticks=400)
        # Slow-SD entry decodes many animation frames per SWAP block; give the
        # emulator more instruction budget (this is not device time).
        for _ in range(6):
            if m.opendir_calls or m.delay_count >= m.max_delays:
                break
            pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
            m.mu.emu_start(pc, SENTINEL_RET, count=900_000_000)
        self.assertEqual(zero_progress, [],
                         f"A delay with active SWAP I/O made no progress (slow SD stall): {zero_progress[:8]}")
        self.assertGreaterEqual(m.opendir_calls, 1,
                                "Entry never reached the desktop plugin scan with a slow SD card.")
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1)

        m.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
        m.delay_count = 0
        m.delay_args.clear()
        m._ret(0)
        pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        h_ret = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                              begin=0x60443AEC, end=0x60443AEC)
        m.max_delays = 2000
        for _ in range(6):
            if m.root_original_calls:
                break
            pc = m.mu.reg_read(UC_ARM_REG_PC) | (
                1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
            m.mu.emu_start(pc, SENTINEL_RET, count=1_500_000_000)
        m.mu.hook_del(h_ret)
        self.assertEqual(zero_progress, [],
                         f"An exit delay with active SWAP I/O made no progress: {zero_progress[:8]}")
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 0,
                         "Exit never returned to the radio with a slow SD card.")

    def test_71_r15_v1_and_v3_plugin_exit_keeps_front_until_animation_flip(self) -> None:
        # Both loaders share the single-layer return path. Seed the plugin's
        # final frame, exercise the shared clear helper, then model the first
        # zoom frame and GR2 page flip in the composed display timeline.
        for app_kind in ("v1 CUBE3D", "v3 DEMO3"):
            with self.subTest(app=app_kind):
                m = R9Machine(use_shadow=True, use_flm2=True, skip_splash=True)
                self._seed_timeline_radio(m)
                m.write_u32(GR2_SHADOW_PTR, FB0_ADDR)
                m.write_u32(m.syms["fsx"] + 16, FB0_ADDR)
                m.write_u32(m.syms["fsx_single_layer"], 1)
                m.write_u32(m.syms["fsx"] + 0x124, 1)
                timeline = VdcDisplayTimeline(m)
                timeline.phase = "exit"
                timeline.layers[3] = False
                timeline.layers[4] = False
                timeline.layers[5] = True
                timeline.color_key[5] = False
                timeline.seen_exit = True
                timeline.record("application-last-frame")
                last_frame = str(timeline.samples[-1]["digest"])

                def emulate_fill_rect(uc, _address, _size, _data):
                    target = uc.reg_read(UC_ARM_REG_R0)
                    if target in (FB0_ADDR, FB3_ADDR):
                        uc.mem_write(target, bytes(FB_BYTES))
                    uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

                fill_hook = m.mu.hook_add(
                    UC_HOOK_CODE, emulate_fill_rect,
                    begin=m.syms["fill_rect"] & ~1, end=m.syms["fill_rect"] & ~1)
                try:
                    m.call_thumb(m.syms["clear_gr2_overlay"])
                finally:
                    m.mu.hook_del(fill_hook)
                timeline.record("exit-clear")
                VdcDisplayTimeline.assert_no_black_or_uniform(
                    timeline.phase_samples("exit"), f"{app_kind} after exit clear")
                self.assertEqual(str(timeline.samples[-1]["digest"]), last_frame,
                                 f"{app_kind}: exit clear changed the visible application frame.")

                # Model the first completed zoom render in the inactive buffer,
                # followed by the GR2 page flip observed by the timeline.
                zoom_strip = struct.pack("<8H", 0xFFFF, 0xE71C, 0xC618, 0xA514,
                                         0x8410, 0x630C, 0x4208, 0x2104)
                m.mu.mem_write(FB3_ADDR, zoom_strip * (FB_BYTES // len(zoom_strip)))
                timeline.on_vdc_event(m, "read", 5, FB3_ADDR)
                timeline.record("animation-delay")
                exit_samples = timeline.phase_samples("exit")
                VdcDisplayTimeline.assert_no_black_or_uniform(exit_samples, f"{app_kind} exit")
                self.assertNotEqual(str(exit_samples[-1]["digest"]), last_frame,
                                    f"{app_kind}: first zoom frame did not replace the application frame.")
                del m
                gc.collect()

    def test_72_r15_end_to_end_v1_v3_back_exit_display_timeline(self) -> None:
        """Run real v1/v3 apps through the launcher and capture their BACK return."""
        cases = (
            ("v1 CUBE3D", "CUBE3D.FXA", SD_APP / "CUBE3D.FXA"),
            ("v3 DEMO3", "DEMO3.FTX1APP", OUT / "SD" / "FTX-1" / "APP" / "DEMO3.ftx1app"),
        )
        exit_data = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()

        for label, filename, app_path in cases:
            with self.subTest(app=label):
                m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=False)
                self._seed_timeline_radio(m)
                if label.startswith("v3 "):
                    install_v3_rom_stubs(m.mu, root=WORK, complete_task_on_delay=True)
                m.vfs[filename] = app_path.read_bytes()
                m.vfs_ui["EXIT.ftx1off"] = exit_data
                timeline = VdcDisplayTimeline(m)
                timeline.exit_returns_desktop = True
                state = {"app_delays": 0, "present_flips": 0,
                         "back_sent": False, "app_tap_queued": False}
                m.delay_count = 0
                start_flip = len(m.flip_calls)

                def capture_before_zoom(uc, _address, _size, _ud) -> None:
                    if timeline.phase == "exit" and uc.reg_read(UC_ARM_REG_R1) == 1:
                        timeline.seen_exit = True
                        mutation = os.environ.get("R15_MUTATE_EXIT_CLEAR", "")
                        if ((mutation == "v1" and label.startswith("v1 ")) or
                                (mutation == "v3" and label.startswith("v3 "))):
                            # Model the old clear_gr2_overlay side effect at the
                            # post-plugin/pre-zoom call site, without editing firmware.
                            front = timeline.read_ptrs[5]
                            uc.mem_write(front, bytes(FB_BYTES))
                        timeline.record("before-exit-zoom")
                        timeline.samples[-1]["stage"] = "animation"

                h_zoom = m.mu.hook_add(
                    UC_HOOK_CODE, capture_before_zoom,
                    begin=m.mod_syms["animate_launch_zoom"] & ~1,
                    end=m.mod_syms["animate_launch_zoom"] & ~1)

                def observe_app(mach: R9Machine, _n: int) -> None:
                    if not state["app_tap_queued"]:
                        state["app_tap_queued"] = True
                        # Select the sole app from the real desktop grid.
                        mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
                        return
                    timeline.on_delay(mach, _n)
                    if mach.read_u32(mach.syms["fsx"] + 0x124) == 0:
                        return
                    state["app_delays"] += 1
                    # The first layer-5 read-pointer change after the app enters
                    # is its own present; launch zoom runs before in_plugin=1.
                    app_flips = [f for f in mach.flip_calls[start_flip:] if f[1] in (4, 5)]
                    if not app_flips:
                        return
                    state["present_flips"] += 1
                    if state["back_sent"]:
                        return
                    state["back_sent"] = True
                    timeline.phase = "exit"
                    timeline.seen_exit = False
                    timeline.record("application-last-frame")
                    timeline.samples[-1]["stage"] = "application"
                    mach._ret(0)
                    mach.mu.emu_stop()

                m.on_delay_cb = observe_app
                try:
                    m.run_from_root_hook(max_ticks=400)
                except UcError as exc:
                    raise AssertionError(
                        f"{label}: emulator failed during desktop launch; "
                        f"PC={m.mu.reg_read(UC_ARM_REG_PC):#x}, "
                        f"LR={m.mu.reg_read(UC_ARM_REG_LR):#x}, "
                        f"CPSR={m.mu.reg_read(UC_ARM_REG_CPSR):#x}, "
                        f"in_plugin={m.read_u32(m.syms['fsx'] + 0x124)}, "
                        f"files={m.open_modes[-8:]}, callbacks={state}"
                    ) from exc
                self.assertTrue(state["back_sent"], f"{label}: app did not present before BACK")
                self.assertGreaterEqual(m.opendir_calls, 1, f"{label}: desktop was not reached")
                ctx = m.mu.context_save()
                m.invoke_sender(0x030A, 1)
                m.invoke_sender(0x030A, 0)
                m.mu.context_restore(ctx)
                m.max_delays = 1200
                pc = m.mu.reg_read(UC_ARM_REG_PC) | (
                    1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
                for _ in range(12):
                    try:
                        m.mu.emu_start(pc, 0, count=1_500_000_000)
                    except UcError as exc:
                        raise AssertionError(
                            f"{label}: emulator failed while resuming after BACK; "
                            f"PC={m.mu.reg_read(UC_ARM_REG_PC):#x}, "
                            f"LR={m.mu.reg_read(UC_ARM_REG_LR):#x}, "
                            f"CPSR={m.mu.reg_read(UC_ARM_REG_CPSR):#x}, "
                            f"back={state}, in_plugin={m.read_u32(m.syms['fsx'] + 0x124)}"
                        ) from exc
                    pc = m.mu.reg_read(UC_ARM_REG_PC) | (
                        1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
                    if (m.read_u32(m.syms["fsx"] + 0x124) == 0 and
                            m.read_u32(m.syms["fsx"] + 0x120) == 0):
                        break
                m.on_delay_cb = None
                m.mu.hook_del(h_zoom)
                self.assertGreaterEqual(state["present_flips"], 1,
                                        f"{label}: app did not present before BACK; "
                                        f"state={state}, plugins={m.read_u32(m.syms['fsx'] + 23 * 4)}, "
                                        f"opens={m.open_modes[-12:]}, files={list(m.vfs)}, "
                                        f"PC={m.mu.reg_read(UC_ARM_REG_PC):#x}")
                self.assertEqual(m.read_u32(m.syms["fsx"] + 0x124), 0,
                                 f"{label}: BACK did not exit the application")
                self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1,
                                 f"{label}: BACK must return to the FSX desktop")
                timeline.record("desktop-stable")
                timeline.samples[-1]["stage"] = "desktop"
                samples = timeline.phase_samples("exit")
                VdcDisplayTimeline.assert_no_black_or_uniform(samples, label)
                stages = VdcDisplayTimeline.collapsed_stages(samples)
                self.assertEqual(stages, ["application", "animation", "desktop"],
                                 f"{label}: unexpected visible sequence {stages}")
                app_digest = next(str(s["digest"]) for s in samples
                                  if s["event"] == "application-last-frame")
                anim = [s for s in samples if s["stage"] == "animation"
                        and s["event"] != "before-exit-zoom"]
                self.assertGreaterEqual(len(anim), 8, f"{label}: exit animation was not observed")
                self.assertTrue(all(str(s["digest"]) != app_digest for s in anim),
                                f"{label}: stale application frame reappeared during exit animation")
                del m
                gc.collect()

    def _assert_display_timeline(self, speed: str, cycles_per_byte: int) -> None:
        enter_data = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        exit_data = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()
        m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=False)
        self._seed_timeline_radio(m)
        m.enable_pmccntr_io_model()
        m.pmccntr_cycles_per_io_byte = cycles_per_byte
        m.vfs_ui["ENTER.ftx1on"] = enter_data
        m.vfs_ui["EXIT.ftx1off"] = exit_data
        timeline = VdcDisplayTimeline(m)
        timeline.stop_at_desktop = True

        m.run_from_root_hook(max_ticks=200)
        for _ in range(6):
            if m.opendir_calls or m.delay_count >= m.max_delays:
                break
            pc = m.mu.reg_read(UC_ARM_REG_PC) | (
                1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
            m.mu.emu_start(pc, SENTINEL_RET, count=900_000_000)
        self.assertGreaterEqual(m.opendir_calls, 1,
                                f"{speed}: entry never reached the desktop.")
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1)
        timeline.record("entry-desktop")
        entry = timeline.phase_samples("entry")
        VdcDisplayTimeline.assert_no_black_or_uniform(entry, f"{speed} entry")
        self.assertEqual(VdcDisplayTimeline.collapsed_stages(entry),
                         ["radio", "animation", "desktop"],
                         f"{speed} entry displayed an unexpected stage sequence.")
        radio_signature = str(entry[0]["digest"])
        entry_frames = [sample for sample in entry
                        if sample["event"] == "animation-delay"
                        and sample["stage"] == "animation"]
        self.assertGreaterEqual(len(entry_frames), 36,
                                f"{speed}: entry did not play one full 36-frame cycle.")
        self.assertEqual(len(entry_frames) % 36, 0,
                         f"{speed}: entry stopped between animation cycles.")
        self.assertTrue(all(sample["digest"] != radio_signature for sample in entry_frames),
                        f"{speed}: the original radio frame reappeared during entry animation.")
        entry_desktop_signature = str(entry[-1]["digest"])
        self.assertNotEqual(entry_frames[-1]["digest"], entry_desktop_signature,
                            f"{speed}: the last entry animation frame remained after the desktop appeared.")
        if speed == "fast":
            self.assertEqual(len(entry_frames), 36,
                             "Fast SD must finish after exactly one complete entry animation.")
        else:
            self.assertGreater(len(entry_frames), 36,
                               "Slow SD must replay entry from frame zero until SWAP save completes.")

        timeline.phase = "exit"
        timeline.record("exit-desktop-start")
        m.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
        m.delay_count = 0
        m.delay_args.clear()
        m.max_delays = 1200
        h_return = m.mu.hook_add(
            UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
            begin=0x60443AEC, end=0x60443AEC)
        try:
            m._ret(0)
            for _ in range(6):
                if m.root_original_calls:
                    break
                pc = m.mu.reg_read(UC_ARM_REG_PC) | (
                    1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
                m.mu.emu_start(pc, SENTINEL_RET, count=1_500_000_000)
        finally:
            m.mu.hook_del(h_return)
        self.assertFalse(m.shutdown_called, f"{speed}: valid SWAP must return to root.")
        self.assertEqual(m.root_original_calls, 1,
                         f"{speed}: exit did not return to the stock radio root.")
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 0)
        timeline.record("exit-radio")

        exit_samples = timeline.phase_samples("exit")
        VdcDisplayTimeline.assert_no_black_or_uniform(exit_samples, f"{speed} exit")
        self.assertEqual(VdcDisplayTimeline.collapsed_stages(exit_samples),
                         ["desktop", "animation", "radio"],
                         f"{speed} exit displayed an unexpected stage sequence.")
        exit_frames = [sample for sample in exit_samples
                       if sample["event"] == "animation-delay"
                       and sample["stage"] == "animation"]
        self.assertGreaterEqual(len(exit_frames), 20,
                                f"{speed}: exit did not play one full 20-frame cycle.")
        self.assertEqual(len(exit_frames) % 20, 0,
                         f"{speed}: exit stopped between animation cycles.")
        self.assertTrue(all(sample["digest"] != entry_desktop_signature
                            for sample in exit_frames),
                        f"{speed}: a stale desktop frame reappeared during exit animation.")
        self.assertEqual(str(exit_samples[-1]["digest"]), radio_signature,
                         f"{speed}: final displayed frame does not match the restored radio image.")
        if speed == "fast":
            self.assertEqual(len(exit_frames), 20,
                             "Fast SD must finish after exactly one complete exit animation.")
        else:
            self.assertGreater(len(exit_frames), 20,
                               "Slow SD must replay exit from frame zero until SWAP restore completes.")
        del m
        gc.collect()

    def test_70_fast_display_timeline(self) -> None:
        self._assert_display_timeline("fast", PMCCNTR_CYCLES_PER_IO_BYTE)

    def test_70_slow_display_timeline(self) -> None:
        self._assert_display_timeline("slow", 4)

    def test_70_missing_animation_keeps_radio_until_desktop(self) -> None:
        m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=False)
        self._seed_timeline_radio(m)
        m.enable_pmccntr_io_model()
        timeline = VdcDisplayTimeline(m)
        timeline.stop_at_desktop = True
        m.run_from_root_hook(max_ticks=80)
        timeline.record("missing-animation-desktop")
        no_anim_entry = timeline.phase_samples("entry")
        VdcDisplayTimeline.assert_no_black_or_uniform(no_anim_entry, "missing entry animation")
        self.assertEqual(VdcDisplayTimeline.collapsed_stages(no_anim_entry), ["radio", "desktop"])
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 1)

    def test_64_r13c_swap_io_uses_delay_budget_and_prepaints_animation_frames(self) -> None:
        m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=False)
        m.enable_pmccntr_io_model()
        m.vfs_ui["ENTER.ftx1on"] = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        m.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()
        splash_first: list[tuple[int, bool]] = []
        exit_first: list[tuple[int, bool]] = []
        splash_tick_sum = 0
        splash_chunk_deltas: list[int] = []
        exit_tick_sum = 0
        exit_chunk_deltas: list[int] = []
        budget_checks: list[tuple[int, int, int, int]] = []
        exit_budget_checks: list[tuple[int, int, int, int]] = []
        last_splash_writes = 0
        last_exit_reads = 0
        initial_gr2 = m.read_u32(GR2_SHADOW_PTR)
        first_splash_target = FB3_ADDR if initial_gr2 == FB0_ADDR else FB0_ADDR
        offscreen = 0x607ED340
        initial_target_bytes = bytes(m.mu.mem_read(first_splash_target, FB_BYTES))
        initial_b0_bytes = bytes(m.mu.mem_read(offscreen, FB_BYTES))
        async_start = SWAP_DATA_OFFSET + B1_SIZE + B0_SIZE
        async_end = async_start + FB_BYTES * 4 + A_TAIL_SWAP_SIZE

        def on_flip(mach: R9Machine, _n: int, fb: int) -> None:
            nonlocal last_splash_writes
            layer = mach.flip_calls[-1][1]
            in_anim = mach.read_u32(mach.syms["fsx"] + 0x120) != 0
            exit_open = any(path.endswith("EXIT.ftx1off") for path, _mode in mach.open_modes)
            splash_open = any(path.endswith("ENTER.ftx1on") for path, _mode in mach.open_modes)
            if in_anim and splash_open and not exit_open and layer == 5 and fb == first_splash_target:
                target = bytes(mach.mu.mem_read(fb, FB_BYTES))
                canvas = bytes(mach.mu.mem_read(offscreen, FB_BYTES))
                # Direct frame-0 decode writes straight into saved_gr2_back without
                # clobbering unsaved B0; after B0 finishes saving, target matches canvas.
                b0_safe = (canvas == initial_b0_bytes) or (target == canvas)
                splash_first.append((fb, b0_safe and target != initial_target_bytes and len(set(target)) > 1))
            if in_anim and exit_open and layer == 4 and not exit_first:
                target = bytes(mach.mu.mem_read(fb, FB_BYTES))
                canvas = bytes(mach.mu.mem_read(offscreen, FB_BYTES))
                exit_first.append((fb, target == canvas and len(set(target)) > 1))

        def on_delay(mach: R9Machine, _n: int) -> None:
            nonlocal splash_tick_sum, exit_tick_sum, last_splash_writes, last_exit_reads
            in_anim = mach.read_u32(mach.syms["fsx"] + 0x120) != 0
            if not in_anim or not mach.delay_args:
                return
            arg = mach.delay_args[-1]
            exit_open = any(path.endswith("EXIT.ftx1off") for path, _mode in mach.open_modes)
            chunks = mach.read_u32(mach.syms["fsx_anim_io_chunks_last_delay"])
            reason = mach.read_u32(mach.syms["fsx_anim_io_stop_reason"])
            budget = mach.read_u32(mach.syms["fsx_anim_io_budget_cycles"])
            elapsed = mach.read_u32(mach.syms["fsx_anim_io_elapsed_cycles"])
            if exit_open:
                exit_tick_sum += arg
                if budget != 0:
                    exit_budget_checks.append((chunks, reason, budget, elapsed))
                current = sum(1 for kind, name, pos in mach.io_events
                              if kind == "read" and name == "SWAP.BIN" and async_start <= pos < async_end)
                exit_chunk_deltas.append(current - last_exit_reads)
                last_exit_reads = current
            else:
                splash_tick_sum += arg
                if budget != 0:
                    budget_checks.append((chunks, reason, budget, elapsed))
                # Sync pre-entry writes save only B1 stack top (0x9000 B) and GR2_back;
                # async entry writes stream B1 bottom, B0, and regions 3..6 during animation delays.
                b1_stack_off = SWAP_DATA_OFFSET + B1_SIZE - 0x9000
                b0_off = SWAP_DATA_OFFSET + B1_SIZE
                post_gr2_back_off = b0_off + B0_SIZE + FB_BYTES
                current = sum(
                    1 for kind, name, pos in mach.io_events
                    if kind == "write" and name == "SWAP.BIN" and (
                        (SWAP_DATA_OFFSET <= pos < b1_stack_off)
                        or (b0_off <= pos < b0_off + B0_SIZE)
                        or (pos >= post_gr2_back_off)
                    )
                )
                splash_chunk_deltas.append(current - last_splash_writes)
                last_splash_writes = current

        m.on_flip_cb = on_flip
        m.on_delay_cb = on_delay
        m.run_from_root_hook(max_ticks=100)
        self.assertTrue(splash_first, "SPLASH never switched to its prepared GR2 target.")
        self.assertEqual(splash_first[0][0], first_splash_target)
        self.assertTrue(splash_first[0][1],
                        "The full SPLASH frame must be present before the GR2 display pointer switches.")
        self.assertLessEqual(splash_tick_sum, 200,
                             f"Entry animation delay budget exceeded the R12 ~2 s target: {splash_tick_sum} ticks.")
        self.assertTrue(splash_chunk_deltas and splash_chunk_deltas[0] >= 2,
                        f"Entry delay did not use its time budget for multiple SWAP blocks: {splash_chunk_deltas[:4]}")
        self.assertTrue(budget_checks, "Entry SWAP-delay budget telemetry was not exercised.")
        self.assertTrue(all(chunks >= 2 or (reason in (2, 3) and elapsed < budget)
                            for chunks, reason, budget, elapsed in budget_checks),
                        f"An entry delay with active SWAP I/O neither used multiple blocks nor stopped at its measured block budget: {budget_checks[:8]}")

        m.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
        m.delay_count = 0
        m.delay_args.clear()
        m._ret(0)
        pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        h_ret = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                              begin=0x60443AEC, end=0x60443AEC)
        m.max_delays = 600
        m.mu.emu_start(pc, SENTINEL_RET, count=900_000_000)
        m.mu.hook_del(h_ret)
        self.assertTrue(exit_first, "EXIT never switched to its prepared GR1 target.")
        self.assertTrue(exit_first[0][1],
                        "The full EXIT frame must be present before the GR1 display pointer switches.")
        self.assertLessEqual(exit_tick_sum, 200,
                             f"Exit animation delay budget exceeded the R12 ~2 s target: {exit_tick_sum} ticks.")
        self.assertTrue(exit_chunk_deltas and exit_chunk_deltas[0] >= 2,
                        f"Exit delay did not use its time budget for multiple SWAP blocks: {exit_chunk_deltas[:4]}")
        self.assertTrue(exit_budget_checks, "Exit SWAP-delay budget telemetry was not exercised.")
        self.assertTrue(all(chunks >= 2 or (reason in (2, 3) and elapsed < budget)
                            for chunks, reason, budget, elapsed in exit_budget_checks),
                        f"An exit delay with active SWAP I/O neither used multiple blocks nor stopped at its measured block budget: {exit_budget_checks[:8]}")
        print(f" [R13c animation delay ticks: entry={splash_tick_sum}, exit={exit_tick_sum}; "
              f"first-blocks={splash_chunk_deltas[0]}/{exit_chunk_deltas[0]}] ", end="")

    def test_73_r15d_slow_sd_entry_to_first_frame_within_budget(self) -> None:
        class SlowEntryMachine(R9Machine):
            _ALLOW_DESKTOP_SNAPSHOT = False

        m = SlowEntryMachine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=False)
        m.enable_pmccntr_io_model()
        m.pmccntr_cycles_per_io_byte = 4
        m.vfs_ui["ENTER.ftx1on"] = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        m.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()

        entry_start_cyc = m.pmccntr_virtual_cycles
        first_frame_cyc: list[int] = []
        present_sym = m.syms["present_splash_first_frame_if_ready"] & ~1

        def on_first_frame(uc, _addr, _size, _ud) -> None:
            if not first_frame_cyc:
                first_frame_cyc.append(m.pmccntr_virtual_cycles - entry_start_cyc)

        h_first = m.mu.hook_add(UC_HOOK_CODE, on_first_frame, begin=present_sym, end=present_sym)
        try:
            m.run_from_root_hook(max_ticks=400)
            for _ in range(6):
                if m.opendir_calls or m.delay_count >= m.max_delays:
                    break
                pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
                m.mu.emu_start(pc, SENTINEL_RET, count=900_000_000)
        finally:
            m.mu.hook_del(h_first)

        self.assertTrue(first_frame_cyc, "present_splash_first_frame_if_ready was never reached.")
        measured_cyc = first_frame_cyc[0]
        budget_cyc = int(round(12_434_964 * 1.20))
        self.assertLessEqual(
            measured_cyc, budget_cyc,
            f"Slow-SD entry-to-first-frame cycles regressed: {measured_cyc} > {budget_cyc}")
        self.assertGreaterEqual(m.opendir_calls, 1, "Slow-SD entry never reached desktop.")
        sys_opens = sum(1 for p, _mode in m.open_modes if p.upper().endswith("FSX.FTX1SYS"))
        sys_reads = sum(1 for kind, name, _pos in m.io_events
                        if kind == "read" and name.upper().endswith("FSX.FTX1SYS"))
        self.assertEqual(sys_opens, 1, f"FSX.ftx1sys must be opened once, got {sys_opens}")
        self.assertLessEqual(sys_reads, 2, f"FSX.ftx1sys read count must be <=2, got {sys_reads}")
        print(f" [R15d slow-SD first-frame: {measured_cyc} cyc ({measured_cyc / 5879.110:.1f} ms), "
              f"FSX.ftx1sys opens={sys_opens} reads={sys_reads}] ", end="")

    def test_65_r13c_bad_cold_code_crc_fails_closed_as_missing_swap(self) -> None:
        m = R9Machine(skip_splash=True)
        swap = bytearray(m.vfs["SWAP.BIN"])
        swap[COLD_PAYLOAD_OFFSET + 9] ^= 0x80
        m.vfs["SWAP.BIN"] = bytes(swap)
        m.write_u32(m.syms["fsx_key_state"], 3)
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, 0x606E3800)
        h_root_return = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                                      begin=0x60443AEC, end=0x60443AEC)
        m.mu.emu_start(ROOT_SITE, SENTINEL_RET, count=900_000_000)
        m.mu.hook_del(h_root_return)
        self.assertEqual(m.read_u32(m.syms["fsx_active"]), 0)
        self.assertEqual(m.root_original_calls, 1,
                         "Bad cold-code CRC must return to the stock root without entering FSX.")
        self.assertEqual(bytes(m.mu.mem_read(COLD_REGION_START, COLD_REGION_END - COLD_REGION_START)),
                         b"\xFF" * (COLD_REGION_END - COLD_REGION_START))

    def test_66_r13c_cross_language_swap_fails_closed_and_shows_mismatch(self) -> None:
        cases = (
            ("zh", OUT, OUT / "en" / "SD" / "FTX-1" / "APP" / "SWAP.BIN"),
            ("en", OUT / "en", OUT / "SD" / "FTX-1" / "APP" / "SWAP.BIN"),
        )
        for language, build_dir, wrong_swap_path in cases:
            with self.subTest(language=language):
                m = R9Machine(
                    sfl_path=build_dir / "FTX-1_DISPLAY_V0110.SFL",
                    elf_path=build_dir / "fsx-r9.elf",
                    skip_splash=True,
                )
                m.vfs["SWAP.BIN"] = wrong_swap_path.read_bytes()
                m.write_u32(m.syms["fsx_key_state"], 3)
                m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
                m.mu.reg_write(UC_ARM_REG_SP, 0x606E3800)
                h_root_return = m.mu.hook_add(
                    UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                    begin=0x60443AEC, end=0x60443AEC)
                execution_error = None
                try:
                    m.mu.emu_start(ROOT_SITE, SENTINEL_RET, count=900_000_000)
                except UcError as exc:
                    execution_error = str(exc)
                m.mu.hook_del(h_root_return)

                self.assertEqual(m.read_u32(m.syms["fsx_active"]), 0,
                                 "A SWAP built for the other language must not enter FSX; "
                                 f"execution error was {execution_error!r}.")
                self.assertEqual(m.root_original_calls, 1)
                self.assertEqual(m.delay_args, [100],
                                 "The stock framebuffer must show the mismatch prompt for about one second.")
                frame = FB1_ADDR
                banner_pixel = frame + (220 * 800 + 150) * 2
                self.assertEqual(struct.unpack("<H", bytes(m.mu.mem_read(banner_pixel, 2)))[0], 0x0842,
                                 "The mismatch banner must be drawn before the root UI resumes.")
                text_pixels = 0
                for y in range(232, 248):
                    row = bytes(m.mu.mem_read(frame + (y * 800 + 272) * 2, 248 * 2))
                    text_pixels += sum(
                        1 for x in range(248)
                        if struct.unpack_from("<H", row, x * 2)[0] == 0xFFFF
                    )
                self.assertGreater(text_pixels, 0,
                                   "The cold fail path must render its English mismatch text.")
                self.assertEqual(bytes(m.mu.mem_read(COLD_REGION_START,
                                                      COLD_REGION_END - COLD_REGION_START)),
                                 b"\xFF" * (COLD_REGION_END - COLD_REGION_START),
                                 "Cross-language SWAP rejection must leave the cold image area erased.")

    def test_68_v3_module_reservation_is_excluded_from_b1_pool_and_mem_regions(self) -> None:
        m = R9Machine(skip_splash=True)
        self._seed_verified_cold_code_for_isolated_api_test(m)
        m.call_thumb(m.syms["pool_reset"])
        pool_seg = m.syms["pool_segs"]
        pool_base, pool_size = struct.unpack("<2I", bytes(m.mu.mem_read(pool_seg, 8)))
        staging_start = 0x608F278C
        module_start = 0x60904780
        module_end = 0x6091C780
        self.assertEqual(pool_base, staging_start)
        self.assertEqual(pool_size, module_start - staging_start)

        out = 0x609F1000
        m.mu.mem_write(out, b"\0" * (8 * 12))
        count = m.call_thumb(m.syms["api_mem_regions"], out, 8)
        regions = [struct.unpack("<III", bytes(m.mu.mem_read(out + i * 12, 12)))
                   for i in range(count)]
        overlaps = [(base, base + size) for base, size, _flags in regions
                    if base < module_end and base + size > module_start]
        self.assertEqual(overlaps, [], f"mem_regions exposes v3 module reservation: {regions!r}")
        self.assertIn((pool_base, pool_size), [(base, size) for base, size, _flags in regions])

    def test_70_large_plugin_power_notice_never_writes_b0_canvas(self) -> None:
        m = R9Machine(skip_splash=True)
        self._seed_verified_cold_code_for_isolated_api_test(m)
        # Simulate the R14d PROBE footprint and FSX's power-key shutdown notice.
        m.write_u32(m.syms["fsx"] + 46 * 4, 774540)
        m.write_u32(m.syms["fsx"] + 73 * 4, 1)
        m.write_u32(m.syms["fsx"] + 2 * 4, FB4_ADDR)
        message = 0x609F1000
        m.mu.mem_write(message, b"Power release\0")
        writes: list[int] = []

        def record_b0_write(_uc, access, address, size, _value, _ud):
            if address < 0x608A8B40 and address + size > 0x607E8B40:
                writes.append(address)

        hook = m.mu.hook_add(UC_HOOK_MEM_WRITE, record_b0_write,
                             begin=0x607E8B40, end=0x608A8B3F)
        m.call_thumb(m.syms["draw_poweroff_box"], message)
        m.mu.hook_del(hook)
        self.assertEqual(writes, [], "power-off notice must not overwrite large-plugin BSS")
        sample = FB4_ADDR + (200 * 800 + 200) * 2
        self.assertEqual(struct.unpack("<H", bytes(m.mu.mem_read(sample, 2)))[0], 0x218A,
                         "the notice must be drawn to the inactive display framebuffer")

    def test_67_data_animation_rejects_bad_crc_oversize_and_zero_frames(self) -> None:
        corrupt = bytearray((SD_APP / "UI" / "ENTER.ftx1on").read_bytes())
        corrupt[-1] ^= 0x80
        oversized = b"X" * (ANIM_MAX_FILE_BYTES + 1)
        zero = bytearray(ANIM_HEADER.pack(
            ANIM_MAGIC, ANIM_VERSION, ANIM_HEADER_SIZE, 800, 480, 0, 0,
            0, 40, 0x0843, ANIM_COMP_LZ4, 0, ANIM_FRAME_HEADER_SIZE, 0,
            0, 0, 0, b"\x00" * 20,
        ))
        struct.pack_into("<I", zero, 40, zlib.crc32(zero[:40]) & 0xFFFFFFFF)

        for label, data in (("CRC", bytes(corrupt)), ("oversize", oversized),
                            ("zero frames", bytes(zero))):
            with self.subTest(label=label):
                m = R9Machine(skip_splash=False)
                m.vfs_ui["ENTER.ftx1on"] = data
                m.run_from_root_hook(max_ticks=12)
                self.assertEqual(m.open_files_without_system_font(), {},
                                 f"{label}: animation file handle leaked")
                self.assertTrue(any(path.endswith("ENTER.ftx1on") for path, _mode in m.open_modes))
                self.assertFalse(any(path.upper().endswith(".FXS") for path, _mode in m.open_modes),
                                 "The platform must not open executable FXS animations.")
                del m
                gc.collect()

    def test_62_mem_regions_excludes_active_b0_offscreen_canvas(self) -> None:
        m = R9Machine(skip_splash=True)
        self._seed_verified_cold_code_for_isolated_api_test(m)
        # fsx_state_t.active_plugin_footprint and in_plugin are stable internal
        # fields; emulate the API state immediately after a small plugin loads.
        m.write_u32(m.syms["fsx"] + 46 * 4, 0x1000)
        m.write_u32(m.syms["fsx"] + 73 * 4, 1)
        out = FSX_STACK_TOP - 0x1000
        count = m.call_thumb(m.syms["api_mem_regions"], out, 8)
        canvas = m.call_thumb(m.syms["api_get_offscreen_fb"])
        self.assertEqual(canvas, 0x607ED340)
        regions = [struct.unpack("<III", bytes(m.mu.mem_read(out + i * 12, 12)))
                   for i in range(count)]
        canvas_end = canvas + FB_BYTES
        overlaps = [(base, base + size) for base, size, _flags in regions
                    if base < canvas_end and base + size > canvas]
        self.assertEqual(overlaps, [], f"mem_regions overlaps B0 offscreen canvas: {regions!r}")

    def test_63_u2_scan_limits_sorting_and_header_only_reads(self) -> None:
        m = R9Machine(skip_splash=True)
        m.run_from_root_hook(max_ticks=8)
        template = (SD_APP / "FREQHUD.FXA").read_bytes()
        model_ms_by_count: dict[int, float] = {}

        for file_count in (10, 11, 40, 41):
            with self.subTest(file_count=file_count):
                m.vfs = {"SWAP.BIN": (SD_APP / "SWAP.BIN").read_bytes()}
                m.vfs.update({f"APP{i:02d}.FXA": template for i in range(file_count)})
                m.fread_calls.clear()
                m.call_thumb(m.mod_syms["scan_sd_plugins"])

                expected_count = min(file_count, 40)
                self.assertEqual(m.read_u32(m.syms["fsx"] + 0x5C), expected_count,
                                 f"U2 cap mismatch for {file_count} files")
                expected_pages = 1 if expected_count <= 9 else 1 + (expected_count - 9 + 9) // 10
                self.assertEqual(m.read_u32(m.syms["fsx"] + 0x64), expected_pages)
                plugin_base = m.mod_syms["plugins"]
                names = [
                    bytes(m.mu.mem_read(plugin_base + i * 128, 64))
                    .split(b"\0", 1)[0].decode("ascii")
                    for i in range(expected_count)
                ]
                self.assertEqual(names, [f"APP{i:02d}.FXA" for i in range(expected_count)])
                self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 0, 1), 0)
                self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 0, 9), 8)
                self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 1, 0), 9)
                if expected_count > 10:
                    self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 1, 1), 10)
                if expected_count == 40:
                    self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 4, 0), 39)
                    self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 4, 1), 0xFFFFFFFF)

                app_reads = [row for row in m.fread_calls if row[4].upper().endswith(".FXA")]
                self.assertEqual(len(app_reads), file_count,
                                 "Each app's magic and fixed header must be read in one operation.")
                self.assertEqual(sum(row[2] for row in app_reads), file_count * 272,
                                 "Scanning must not decode or read icon pixels.")
                self.assertLessEqual(max(row[2] for row in app_reads), 272)
                model_ms_by_count[file_count] = sum(2.0 + row[2] * 1000.0 / 65536.0
                                                   for row in app_reads)

                status = bytes(m.mu.mem_read(m.syms["fsx"] + 0x130, 48))
                status = status.split(b"\0", 1)[0].decode("utf-8")
                if file_count > 40:
                    self.assertIn("已忽略 1", status)
                else:
                    self.assertNotIn("已忽略", status)

        self.assertLess(model_ms_by_count[40] - model_ms_by_count[10], 250.0,
                        "The 40-app slow-card scan budget must add less than 250 ms vs 10 apps.")

    def test_64_u2_page_icon_cache_is_chunked_bounded_and_evictable(self) -> None:
        m = R9Machine(skip_splash=True)
        m.run_from_root_hook(max_ticks=8)
        template = (SD_APP / "FREQHUD.FXA").read_bytes()
        m.vfs = {"SWAP.BIN": (SD_APP / "SWAP.BIN").read_bytes()}
        m.vfs.update({f"APP{i:02d}.FXA": template for i in range(20)})
        m.call_thumb(m.mod_syms["scan_sd_plugins"])
        self.assertEqual(m.read_u32(m.syms["fsx"] + 0x5C), 20)

        info = 0x607E2000

        def cached_icon_count() -> int:
            self.assertEqual(m.call_thumb(m.syms["api_get_fsx_mem_info"],
                                          info, info + 4, info + 8, info + 12,
                                          info + 16, info + 20), 1)
            return m.read_u32(info + 12)

        def fill_visible_page(indices: range) -> list[tuple[int, int, int, int, str]]:
            step_addr = m.mod_syms["icon_prefetch_step"]
            reads_before = len(m.fread_calls)
            for _ in range(400):
                if all(m.call_thumb(m.mod_syms["icon_cache_is_ready"], idx) == 1
                       for idx in indices):
                    break
                m.call_thumb(step_addr)
            self.assertTrue(all(m.call_thumb(m.mod_syms["icon_cache_is_ready"], idx) == 1
                                for idx in indices),
                            "Visible page icons did not finish their background cache fill.")
            return m.fread_calls[reads_before:]

        page0_reads = fill_visible_page(range(0, 9))
        self.assertTrue(page0_reads)
        self.assertEqual(cached_icon_count(), 9)
        self.assertTrue(all(row[2] <= 512 for row in page0_reads),
                        "A slow-card read step exceeded its 512 B frame budget.")
        self.assertEqual(sum(row[2] for row in page0_reads), 9 * (16 + 12288))
        model_step_ms = max(2.0 + row[2] * 1000.0 / 65536.0 for row in page0_reads)
        self.assertLessEqual(model_step_ms, 10.0,
                             "Each icon read must fit within one 10 ms slow-card frame model.")

        owner_addr = m.mod_syms["icon_cache_owner"]
        self.assertEqual([m.read_u32(owner_addr + i * 4) for i in range(9)], list(range(9)))
        self.assertEqual(m.read_u32(owner_addr + 9 * 4), 0xFFFFFFFF)
        for idx in range(9):
            self.assertEqual(m.call_thumb(m.mod_syms["icon_cache_is_ready"], idx), 1,
                             f"Cached page-0 app {idx} was not a cache hit.")

        icon_offset = struct.unpack_from("<I", template, 48)[0]
        icon_pixels = template[icon_offset + 16:icon_offset + 16 + 12288]
        self.assertEqual(bytes(m.mu.mem_read(B1_START, 8192)), icon_pixels[:8192])
        self.assertEqual(bytes(m.mu.mem_read(B1_START + 10 * 8192, 4096)), icon_pixels[8192:])

        m.fread_calls.clear()
        self.assertEqual(m.call_thumb(m.mod_syms["icon_prefetch_step"]), 0,
                         "A fully populated page must be a cache hit with no new read.")
        self.assertEqual(m.fread_calls, [])
        m.write_u32(m.syms["fsx"] + 0x68, 1)
        self.assertEqual(m.fread_calls, [],
                         "Changing pages must not synchronously read icons before the next loop step.")
        page1_reads = fill_visible_page(range(9, 19))
        self.assertEqual(sum(row[2] for row in page1_reads), 10 * (16 + 12288))
        self.assertTrue(all(row[2] <= 512 for row in page1_reads))
        self.assertEqual([m.read_u32(owner_addr + i * 4) for i in range(10)],
                         [10, 11, 12, 13, 14, 15, 16, 17, 18, 9])
        for idx in range(9, 19):
            self.assertEqual(m.call_thumb(m.mod_syms["icon_cache_is_ready"], idx), 1)
        self.assertEqual(B1_START + 10 * 12288, 0x608E278C,
                         "The 120 KiB cache must end at the unchanged font workspace boundary.")
        self.assertLessEqual(m.mod_syms["__v3_bss_end"], FSX_STACK_BOTTOM,
                             "Runtime BSS must stay below the unchanged 32 KiB stack boundary.")

    def test_65_u2_launches_the_40th_sorted_app_after_paging(self) -> None:
        m = R9Machine(skip_splash=False)
        template = build_inline_v3_pkg(
            WORK / "tmp" / "u2-last-app",
            "u2_last_app",
            "int app_main(void) { return 0; }\n",
            name_zh="末项测试", name_en="Last App",
            summary_zh="验证第四十项应用启动", summary_en="Verify app 40 launch",
        )
        m.vfs.update({f"APP{i:02d}.FXA": template for i in range(40)})
        state = {"page_selected": False, "page_tick": 0}

        def select_last_page_and_stop(machine: R9Machine, count: int) -> None:
            fsx = machine.syms["fsx"]
            if machine.opendir_calls and not state["page_selected"]:
                machine.write_u32(fsx + 0x68, 4)
                machine.touch_queue.extend([(2, 80, 148), (1, 0, 0), (0, 0, 0)])
                state["page_selected"] = True
                state["page_tick"] = count
            last = machine.read_u32(fsx + 0x128)
            active = machine.read_u32(fsx + 0x124)
            if last == 39 and active == 0:
                machine.max_delays = count
            elif state["page_selected"] and count >= state["page_tick"] + 20:
                machine.max_delays = count

        m.on_delay_cb = select_last_page_and_stop
        m.run_from_root_hook(max_ticks=60)
        self.assertTrue(state["page_selected"], "The last desktop page was not reached.")
        self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 4, 0), 39,
                         "The shell launched an app other than sorted entry 40.")
        self.assertGreaterEqual(len(plugin_launch_dcache_clean_calls(m)), 1,
                                "The 40th sorted app was not launched from page 5.")
        self.assertEqual(m.read_u32(m.syms["fsx"] + 0x128), 39,
                         "The shell launched an app other than sorted entry 40.")
        self.assertEqual(m.read_u32(m.syms["fsx"] + 0x124), 0,
                         "The launched app did not return to the desktop.")
        self.assertEqual(m.open_files_without_system_font(), {},
                         "The page icon reader or app loader left an FXA file open.")

    def test_66_u2_mixed_case_sort_and_truncation_boundary(self) -> None:
        m = R9Machine(skip_splash=True)
        m.run_from_root_hook(max_ticks=8)
        template = (SD_APP / "FREQHUD.FXA").read_bytes()
        swap = (SD_APP / "SWAP.BIN").read_bytes()

        def scan(names: list[str]) -> tuple[list[str], str]:
            m.vfs = {"SWAP.BIN": swap}
            m.vfs.update({name: template for name in names})
            m.fread_calls.clear()
            m.call_thumb(m.mod_syms["scan_sd_plugins"])
            count = m.read_u32(m.syms["fsx"] + 0x5C)
            plugin_base = m.mod_syms["plugins"]
            registered = [
                bytes(m.mu.mem_read(plugin_base + i * 128, 64))
                .split(b"\0", 1)[0].decode("ascii")
                for i in range(count)
            ]
            status = bytes(m.mu.mem_read(m.syms["fsx"] + 0x130, 48))
            return registered, status.split(b"\0", 1)[0].decode("utf-8")

        mixed_names = ["cube3d.ftx1app", "DEMO.ftx1app", "Beta.FXA"]
        ordered, _status = scan(mixed_names)
        self.assertEqual(ordered, ["Beta.FXA", "cube3d.ftx1app", "DEMO.ftx1app"],
                         "U2 filenames must be sorted case-insensitively.")

        common = [f"APP{i:02d}.FXA" for i in range(39)]
        boundary_a = common + ["beta.FXA", "DEMO.ftx1app"]
        selected_a, status_a = scan(boundary_a)
        expected_a = common + ["beta.FXA"]
        self.assertEqual(len(selected_a), 40)
        self.assertEqual(selected_a, expected_a,
                         "Case-insensitive sorting must choose the correct 40-app cutoff.")
        self.assertIn("已忽略 1", status_a)

        boundary_b = common + ["BETA.FXA", "demo.ftx1app"]
        selected_b, status_b = scan(boundary_b)
        expected_b = common + ["BETA.FXA"]
        self.assertEqual(len(selected_b), 40)
        self.assertEqual(selected_b, expected_b,
                         "Changing candidate filename case must not change the 40-app cutoff.")
        self.assertIn("已忽略 1", status_b)
        self.assertEqual([name.casefold() for name in selected_a],
                         [name.casefold() for name in selected_b],
                         "Registered applications must be case-invariant at the cutoff.")

    def test_71_u3_secondary_cache_serves_11_and_40_app_page_roundtrips(self) -> None:
        template = (SD_APP / "FREQHUD.FXA").read_bytes()
        icon_offset = struct.unpack_from("<I", template, 48)[0]
        icon_pixels = template[icon_offset + 16:icon_offset + 16 + 12288]

        for app_count in (11, 40):
            m = R9Machine(skip_splash=True)
            m.run_from_root_hook(max_ticks=8)
            m.vfs = {"SWAP.BIN": (SD_APP / "SWAP.BIN").read_bytes()}
            m.vfs.update({f"APP{i:02d}.FXA": template for i in range(app_count)})
            m.call_thumb(m.mod_syms["scan_sd_plugins"])
            self.assertEqual(m.read_u32(m.syms["fsx"] + 0x5C), app_count)

            secondary_valid = m.mod_syms["icon_secondary_valid"]
            for idx in range(app_count):
                m.mu.mem_write(FB1_ADDR + idx * 12288, icon_pixels)
                m.mu.mem_write(secondary_valid + idx, b"\x01")

            page_count = m.read_u32(m.syms["fsx"] + 0x64)
            page_order = [0, 1, 0, page_count - 1, 0]
            owner_addr = m.mod_syms["icon_cache_owner"]
            m.fread_calls.clear()
            for page in page_order:
                m.write_u32(m.syms["fsx"] + 0x68, page)
                first = 0 if page == 0 else 9 + (page - 1) * 10
                limit = 9 if page == 0 else 10
                visible = range(first, min(app_count, first + limit))
                for idx in visible:
                    self.assertEqual(m.call_thumb(m.mod_syms["icon_cache_is_ready"], idx), 1,
                                     "A warmed secondary icon must render immediately on page return.")
                    for _ in range(10):
                        if m.read_u32(owner_addr + (idx % 10) * 4) == idx:
                            break
                        m.call_thumb(m.mod_syms["icon_prefetch_step"])
                    self.assertEqual(m.read_u32(owner_addr + (idx % 10) * 4), idx,
                                     "Secondary-cached page icon was not copied into the primary cache.")
                    self.assertEqual(bytes(m.mu.mem_read(B1_START + (idx % 10) * 8192, 8192)),
                                     icon_pixels[:8192],
                                     "Secondary-cached page icon had the wrong primary RGB565 pixels.")
                    self.assertEqual(bytes(m.mu.mem_read(B1_START + 10 * 8192 + (idx % 10) * 4096,
                                                         4096)), icon_pixels[8192:],
                                     "Secondary-cached page icon had the wrong primary A8 pixels.")
            self.assertEqual(m.fread_calls, [],
                             f"Page roundtrips for {app_count} apps must not read icons from SD.")
            self.assertLessEqual(app_count * 12288, FB_BYTES,
                                 "The 40-icon secondary cache must fit inside the borrowed FB1 pool.")

    def test_72_u3_unloaded_app_slots_render_blank_placeholders(self) -> None:
        shell_source = Path(__file__).with_name("fsx_shell.c").read_text(encoding="utf-8")
        icon_renderer_start = shell_source.index("static void render_launcher_app_icon(")
        icon_renderer_end = shell_source.index("\n}\n", icon_renderer_start) + 3
        app_icon_body = shell_source[icon_renderer_start:icon_renderer_end]
        app_branch = app_icon_body.index("if (plugins[idx].has_icon != 0u)")
        ready_branch = app_icon_body.index("if (icon_cache_is_ready(idx))", app_branch)
        no_icon_branch = app_icon_body.index(
            "    } else {\n        draw_default_icon(target, dx, dy, sz, idx,", ready_branch)
        unready_branch = app_icon_body[ready_branch:no_icon_branch]
        self.assertIn("draw_icon_placeholder(target, dx, dy, sz);", unready_branch,
                      "Unloaded app slots must use the blank placeholder.")
        self.assertNotIn("draw_default_icon(target, dx, dy, sz, idx", unready_branch,
                         "The default icon must not flash while an app icon is loading.")
        self.assertIn("draw_default_icon(target, dx, dy, sz, idx, is_pressed ? 215u : 255u);",
                      app_icon_body[no_icon_branch:],
                      "Apps without an icon must use the deterministic default icon.")

        placeholder_start = shell_source.index("void draw_icon_placeholder(")
        placeholder_end = shell_source.index("void animate_launch_zoom", placeholder_start)
        placeholder_body = shell_source[placeholder_start:placeholder_end]
        self.assertIn("sh_fill_rrect_aa", placeholder_body,
                      "The blank icon placeholder must retain a rounded frame.")
        self.assertIn("desktop_background_color_at(row)", placeholder_body,
                      "The blank placeholder must blend with the desktop background.")

    def test_80_u5_missing_icon_defaults_and_failures_commit_locally(self) -> None:
        build_dir = WORK / "tmp" / "u5-icon-fixtures"
        icon_path = build_dir / "u5-icon.png"
        icon_path.parent.mkdir(parents=True, exist_ok=True)
        if not icon_path.exists():
            Image.new("RGBA", (64, 64), (0x35, 0x91, 0xD2, 255)).save(icon_path)
        app_source = "int app_main(void) { return 0; }\n"
        no_icon_package = build_inline_v3_pkg(
            build_dir, "u5_no_icon", app_source,
            name_zh="无图标应用", name_en="No icon app",
            summary_zh="无图标夹具", summary_en="No icon fixture",
        )
        icon_package = build_inline_v3_pkg(
            build_dir, "u5_with_icon", app_source,
            name_zh="带图标应用", name_en="Icon app",
            summary_zh="图标夹具", summary_en="Icon fixture",
            icon_path=icon_path,
        )
        icon_offset = struct.unpack_from("<I", icon_package, 48)[0]
        swap = cached_file_bytes(SD_APP / "SWAP.BIN")

        def start_with_packages(app_count: int, packages: list[bytes]) -> R9Machine:
            machine = R9Machine(skip_splash=True)
            machine.run_from_root_hook(max_ticks=8)
            machine.vfs = {"SWAP.BIN": swap}
            machine.vfs.update({f"APP{idx:02d}.ftx1app": packages[idx]
                                for idx in range(app_count)})
            machine.call_thumb(machine.mod_syms["scan_sd_plugins"])
            self.assertEqual(machine.read_u32(machine.syms["fsx"] + 0x5C), app_count)
            return machine

        def frame_pixel(frame: bytes, x: int, y: int) -> int:
            return struct.unpack_from("<H", frame, (y * 800 + x) * 2)[0]

        def initial_pixels(frame: bytes, slot: int) -> int:
            x, y = desk_icon_xy(slot)
            shot = np.frombuffer(frame, dtype="<u2").reshape(480, 800)
            return int(np.count_nonzero(shot[y + 26:y + 78, x + 26:x + 78] == 0xFFFF))

        # The first composed page must distinguish an absent icon from an icon
        # that is still being filled by the bounded SD reader.
        for app_count in (11, 40):
            packages = [no_icon_package] * app_count
            packages[1] = icon_package
            machine = start_with_packages(app_count, packages)
            plugins = machine.mod_syms["plugins"]
            self.assertEqual(machine.mu.mem_read(plugins + 124, 1), b"\x00",
                             "The no-icon fixture must scan as an app without an icon.")
            self.assertEqual(machine.mu.mem_read(plugins + 128 + 124, 1), b"\x01",
                             "The icon fixture must scan as an app with an icon.")
            self.assertEqual(machine.call_thumb(machine.mod_syms["icon_cache_is_ready"], 1), 0,
                             "The first page icon must be unready before its initial render.")
            flips_before = len(machine.flip_calls)
            machine.call_thumb(machine.mod_syms["render_and_present_launcher"], 0,
                               count=100_000_000)
            self.assertEqual(len(machine.flip_calls) - flips_before, 1,
                             "The initial page must be committed as one complete frame.")
            front = machine.flip_calls[-1][3]
            frame = bytes(machine.mu.mem_read(front, FB_BYTES))
            # App 0 is slot 1 because slot 0 is the About tile.  Its center and
            # base pixels prove the default icon is present in the first frame.
            self.assertGreater(initial_pixels(frame, 1), 60,
                               "No-icon app must render default icon pixels in the first frame.")
            self.assertEqual(frame_pixel(frame, 240, 88), 0x1A6B,
                             "No-icon app must retain the default icon background.")
            # App 1 is slot 2; an unready icon remains the blank background-colored placeholder.
            self.assertEqual(frame_pixel(frame, 400, 132), 0x0864,
                             "An icon that is still loading must remain a blank placeholder.")
            del machine
            gc.collect()

        # Exercise both icon-data CRC failure and a short SD read after metadata
        # has already been accepted. Each visible failure must return the
        # affected index for one local cell present and then stop reading it.
        for app_count, failure_kind in ((11, "crc"), (40, "short-read")):
            packages = [no_icon_package] * app_count
            packages[0] = icon_package
            machine = start_with_packages(app_count, packages)
            icon_key = "APP00.ftx1app"
            if failure_kind == "crc":
                damaged = bytearray(icon_package)
                damaged[icon_offset + 16] ^= 0x01
                machine.vfs[icon_key] = bytes(damaged)
            else:
                # Preserve the valid app header and icon header; truncate only
                # after scan so the incremental pixel read receives a short block.
                machine.vfs[icon_key] = icon_package[:icon_offset + 16 + 128]

            machine.call_thumb(machine.mod_syms["render_and_present_launcher"], 0,
                               count=100_000_000)
            before_frame = bytes(machine.mu.mem_read(B0_START, FB_BYTES))
            result = 0
            for _ in range(100):
                result = machine.call_thumb(machine.mod_syms["icon_prefetch_step"])
                if result != 0:
                    break
            self.assertEqual(result, 1,
                             f"{failure_kind}: failed icon must schedule only app 0's local redraw.")
            self.assertEqual(machine.mu.mem_read(machine.mod_syms["plugins"] + 124, 1), b"\x00",
                             f"{failure_kind}: failed icon must transition to the no-icon state.")
            reads_after_failure = len(machine.fread_calls)
            for _ in range(4):
                self.assertEqual(machine.call_thumb(machine.mod_syms["icon_prefetch_step"]), 0)
            self.assertEqual(len(machine.fread_calls), reads_after_failure,
                             f"{failure_kind}: a failed icon must not trigger another SD read.")

            machine.call_thumb(machine.mod_syms["render_launcher_app_icon"], B0_START, 1, 0,
                               count=20_000_000)
            rendered_frame = bytes(machine.mu.mem_read(B0_START, FB_BYTES))
            before = np.frombuffer(before_frame, dtype="<u2").reshape(480, 800)
            rendered = np.frombuffer(rendered_frame, dtype="<u2").reshape(480, 800)
            changed_y, changed_x = np.nonzero(before != rendered)
            self.assertGreater(changed_x.size, 0,
                               f"{failure_kind}: the local default icon was not drawn.")
            self.assertTrue(np.all((changed_x >= 160) & (changed_x < 320) &
                                   (changed_y >= 64) & (changed_y < 252)),
                            f"{failure_kind}: icon failure changed pixels outside app 0's grid cell.")

            flips_before = len(machine.flip_calls)
            machine.call_thumb(machine.syms["present_buffer_ex"], B0_START, 80, DESK_ICON, 1,
                               count=20_000_000)
            self.assertEqual(len(machine.flip_calls) - flips_before, 1,
                             f"{failure_kind}: the default icon must use one local present.")
            after_addr = machine.flip_calls[-1][3]
            after_frame = bytes(machine.mu.mem_read(after_addr, FB_BYTES))
            self.assertGreater(initial_pixels(after_frame, 1), 60,
                               f"{failure_kind}: failed icon must end on the default icon pixels.")
            del machine
            gc.collect()

    def test_73_u3_app_pool_handoff_invalidates_secondary_and_keeps_primary(self) -> None:
        m = R9Machine(skip_splash=True)
        m.run_from_root_hook(max_ticks=8)
        template = (SD_APP / "FREQHUD.FXA").read_bytes()
        m.vfs = {"SWAP.BIN": (SD_APP / "SWAP.BIN").read_bytes()}
        m.vfs.update({f"APP{i:02d}.FXA": template for i in range(11)})
        m.call_thumb(m.mod_syms["scan_sd_plugins"])

        for _ in range(400):
            if all(m.call_thumb(m.mod_syms["icon_cache_is_ready"], idx) == 1 for idx in range(9)):
                break
            m.call_thumb(m.mod_syms["icon_prefetch_step"])
        owner_addr = m.mod_syms["icon_cache_owner"]
        primary_before = bytes(m.mu.mem_read(B1_START, 9 * 8192))
        owners_before = [m.read_u32(owner_addr + i * 4) for i in range(9)]
        info = 0x607E2000

        def pool_total() -> int:
            self.assertEqual(m.call_thumb(m.syms["api_get_fsx_mem_info"],
                                          info, info + 4, info + 8, info + 12,
                                          info + 16, info + 20), 1)
            return m.read_u32(info + 20)

        total_before = pool_total()
        m.call_thumb(m.mod_syms["icon_secondary_invalidate"])
        valid_addr = m.mod_syms["icon_secondary_valid"]
        self.assertEqual(bytes(m.mu.mem_read(valid_addr, 40)), b"\x00" * 40,
                         "Secondary icon valid bit survived app-pool handoff.")
        m.call_thumb(m.syms["pool_reset"])
        self.assertEqual(pool_total(), total_before,
                         "Borrowing FB1 for desktop icons must not reduce the app memory pool.")
        self.assertGreaterEqual(total_before, FB_BYTES,
                                "The complete FB1 region must remain available to applications.")
        m.mu.mem_write(FB1_ADDR, b"\xA5" * 4096)
        self.assertEqual([m.read_u32(owner_addr + i * 4) for i in range(9)], owners_before,
                         "App-pool reuse must not clear the resident B1 page cache.")
        self.assertEqual(bytes(m.mu.mem_read(B1_START, 9 * 8192)), primary_before,
                         "App-pool reuse must preserve the resident B1 icon pixels.")
        self.assertTrue(all(m.call_thumb(m.mod_syms["icon_cache_is_ready"], idx) == 1
                            for idx in range(9)),
                        "Current-page icons must remain ready after returning from an app.")
        shell_source = Path(__file__).with_name("fsx_shell.c").read_text(encoding="utf-8")
        launch_start = shell_source.index("static void launch_v3_plugin_with_anim")
        launch_end = shell_source.index("void launch_plugin_with_anim", launch_start)
        launch_body = shell_source[launch_start:launch_end]
        self.assertLess(launch_body.index("icon_secondary_invalidate();"),
                        launch_body.index("g_shost->pool_reset();"),
                        "Secondary invalidation must precede app pool_reset.")

    def test_74_u3_secondary_refills_in_background_with_512_byte_reads(self) -> None:
        m = R9Machine(skip_splash=True)
        m.run_from_root_hook(max_ticks=8)
        template = (SD_APP / "FREQHUD.FXA").read_bytes()
        m.vfs = {"SWAP.BIN": (SD_APP / "SWAP.BIN").read_bytes()}
        m.vfs.update({f"APP{i:02d}.FXA": template for i in range(11)})
        m.call_thumb(m.mod_syms["scan_sd_plugins"])
        for _ in range(400):
            if all(m.call_thumb(m.mod_syms["icon_cache_is_ready"], idx) == 1 for idx in range(9)):
                break
            m.call_thumb(m.mod_syms["icon_prefetch_step"])

        m.call_thumb(m.mod_syms["icon_secondary_invalidate"])
        m.mu.mem_write(FB1_ADDR, b"\xA5" * (40 * 12288))
        m.fread_calls.clear()
        valid_addr = m.mod_syms["icon_secondary_valid"]
        for _ in range(1200):
            before = len(m.fread_calls)
            m.call_thumb(m.mod_syms["icon_prefetch_step"])
            step_reads = m.fread_calls[before:]
            self.assertLessEqual(len(step_reads), 1,
                                 "One background round must issue at most one SD read.")
            self.assertTrue(all(row[2] <= 512 for row in step_reads),
                            "A background secondary refill read exceeded 512 B.")
            if all(m.mu.mem_read(valid_addr + idx, 1)[0] != 0 for idx in range(11)):
                break
        self.assertTrue(all(m.mu.mem_read(valid_addr + idx, 1)[0] != 0 for idx in range(11)),
                        "Invalidated secondary icons were not refilled in the desktop background.")
        info = 0x607E2000
        self.assertEqual(m.call_thumb(m.syms["api_get_fsx_mem_info"],
                                      info, info + 4, info + 8, info + 12,
                                      info + 16, info + 20), 1)
        self.assertEqual(m.read_u32(info + 12), 9,
                         "Background secondary fills must not consume primary B1 cache slots.")
        app_reads = [row for row in m.fread_calls if row[4].upper().endswith(".FXA")]
        self.assertTrue(app_reads)
        self.assertLessEqual(max(row[2] for row in app_reads), 512)

    @staticmethod
    def _w8_icon_app(slug: str) -> bytes:
        build_dir = WORK / "tmp" / "w8-icon-prefetch"
        build_dir.mkdir(parents=True, exist_ok=True)
        icon_path = build_dir / f"{slug}.png"
        if not icon_path.is_file():
            Image.new("RGBA", (64, 64), (255, 0, 255, 255)).save(icon_path)
        return build_inline_v3_pkg(
            build_dir, slug, "int app_main(void) { return 0; }\n",
            name_zh="预读测试", name_en="Prefetch test",
            summary_zh="桌面预读夹具", summary_en="Desktop prefetch fixture",
            icon_path=icon_path,
        )

    @staticmethod
    def _w8_resume_desktop(machine: R9Machine, on_delay, max_delays: int) -> None:
        machine.on_delay_cb = on_delay
        machine.max_delays = max_delays
        machine._ret(0)
        pc = machine.mu.reg_read(UC_ARM_REG_PC) | (
            1 if (machine.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        machine.mu.emu_start(pc, 0, count=1_500_000_000)

    def test_82_w8_idle_prefetches_the_next_page_before_flip(self) -> None:
        package = self._w8_icon_app("w8_idle")
        m = R9Machine(skip_splash=True)
        m.enable_pmccntr_io_model()
        m.vfs = {"SWAP.BIN": cached_file_bytes(SD_APP / "SWAP.BIN")}
        m.vfs.update({f"APP{i:02d}.ftx1app": package for i in range(19)})
        old_snapshot_mode = R9Machine._ALLOW_DESKTOP_SNAPSHOT
        R9Machine._ALLOW_DESKTOP_SNAPSHOT = False
        try:
            m.run_from_root_hook(max_ticks=8)
        finally:
            R9Machine._ALLOW_DESKTOP_SNAPSHOT = old_snapshot_mode

        self.assertEqual(m.read_u32(m.syms["fsx"] + 0x5C), 19)
        m.fread_calls.clear()
        valid_addr = m.mod_syms["icon_secondary_valid"]
        state: dict[str, object] = {
            "start_delay": m.delay_count,
            "turn_injected": False,
            "ready_before_turn": False,
            "ready_at_delay": None,
            "page_frame": None,
            "frame_cycle_delta": None,
            "frame_read_delta": None,
            "reads_at_turn": 0,
            "cycles_at_turn": 0,
            "previous_reads": 0,
            "max_reads_per_loop": 0,
            "max_read_ms": 0.0,
        }
        wait_limit = int(state["start_delay"]) + 180

        def on_vdc_event(machine: R9Machine, kind: str, layer: int, value: int) -> None:
            if (kind == "read" and layer == 5 and state["turn_injected"] and
                    state["page_frame"] is None and
                    machine.read_u32(machine.syms["fsx"] + 0x68) == 1):
                raw = bytes(machine.mu.mem_read(value, FB_BYTES))
                state["page_frame"] = {"page": 1, "raw": raw}
                state["frame_cycle_delta"] = (
                    machine.pmccntr_virtual_cycles - int(state["cycles_at_turn"]))
                state["frame_read_delta"] = len(machine.fread_calls) - int(state["reads_at_turn"])

        def on_delay(machine: R9Machine, count: int) -> None:
            start = int(state["previous_reads"])
            rows = [row for row in machine.fread_calls[start:]
                    if row[4].upper().endswith((".FXA", ".FTX1APP"))]
            state["previous_reads"] = len(machine.fread_calls)
            state["max_reads_per_loop"] = max(int(state["max_reads_per_loop"]), len(rows))
            if not state["turn_injected"]:
                for row in rows:
                    model_ms = 2.0 + row[2] * 1000.0 / 65536.0
                    state["max_read_ms"] = max(float(state["max_read_ms"]), model_ms)
                    if row[2] > 1024 or model_ms > 18.0:
                        state["read_budget_violation"] = True
            valid = all(machine.mu.mem_read(valid_addr + idx, 1)[0] != 0
                        for idx in range(9, 19))
            if valid and state["ready_at_delay"] is None:
                state["ready_at_delay"] = count
            if (not state["turn_injected"] and
                    (valid or count >= wait_limit)):
                state["ready_before_turn"] = valid
                state["unrelated_page_ready"] = all(
                    machine.mu.mem_read(valid_addr + idx, 1)[0] != 0 for idx in range(9))
                state["reads_at_turn"] = len(machine.fread_calls)
                state["cycles_at_turn"] = machine.pmccntr_virtual_cycles
                state["turn_injected"] = True
                machine.mu.mem_write(machine.syms["fsx_enc_accum"] + 12,
                                     struct.pack("<i", 1))
            if state["page_frame"] is not None:
                machine.mu.emu_stop()

        m.on_vdc_event_cb = on_vdc_event
        self._w8_resume_desktop(m, on_delay, wait_limit + 4)
        self.assertTrue(state["ready_before_turn"],
                        "The next page must be fully prefetched before the FUNC dial flips it.")
        self.assertFalse(state["unrelated_page_ready"],
                         "Idle prefetch must prioritize the next page before copying other pages.")
        self.assertIsNotNone(state["page_frame"], "The FUNC dial did not present page 2.")
        self._u4_assert_page_icons(self, state["page_frame"], 19, 1)
        self.assertEqual(state["frame_read_delta"], 0,
                         "A prefetched page turn must not read icon data after input.")
        self.assertLessEqual(int(state["max_reads_per_loop"]), 1)
        self.assertNotIn("read_budget_violation", state,
                         "Idle icon reads must stay within the 18 ms frame budget.")
        print("W8_PAGE_FRAME " + json.dumps({
            "idle_prefetch_loops": int(state["ready_at_delay"]) - int(state["start_delay"]),
            "page_flip_icon_reads": state["frame_read_delta"],
            "page_flip_io_cycles": state["frame_cycle_delta"],
            "max_background_read_ms": round(float(state["max_read_ms"]), 3),
        }, sort_keys=True))
        self.assertEqual(m.fopen_limit_rejects, 0,
                         "Icon prefetch must not exceed the two-file FAT limit.")
        self.assertLessEqual(len(m.open_files), 2)
        del m
        gc.collect()

    def test_83_w8_app_return_restarts_next_page_prefetch(self) -> None:
        package = self._w8_icon_app("w8_return")
        m = R9Machine(skip_splash=True)
        m.enable_pmccntr_io_model()
        m.vfs = {"SWAP.BIN": cached_file_bytes(SD_APP / "SWAP.BIN")}
        m.vfs.update({f"APP{i:02d}.ftx1app": package for i in range(11)})
        old_snapshot_mode = R9Machine._ALLOW_DESKTOP_SNAPSHOT
        R9Machine._ALLOW_DESKTOP_SNAPSHOT = False
        try:
            m.run_from_root_hook(max_ticks=8)
        finally:
            R9Machine._ALLOW_DESKTOP_SNAPSHOT = old_snapshot_mode

        state: dict[str, object] = {
            "launch_requested": False,
            "launch_started": False,
            "returned": False,
            "return_frame": False,
            "idle_start": None,
            "turn_injected": False,
            "ready_before_turn": False,
            "page_frame": None,
            "reads_at_turn": 0,
            "cycles_at_turn": 0,
            "frame_read_delta": None,
            "frame_cycle_delta": None,
        }
        valid_addr = m.mod_syms["icon_secondary_valid"]
        launch_addr = m.mod_syms["launch_plugin_with_anim"] & ~1

        def on_launch(_uc, _address: int, _size: int, _user_data: object) -> None:
            state["launch_started"] = True

        m.mu.hook_add(UC_HOOK_CODE, on_launch, begin=launch_addr, end=launch_addr)

        def on_vdc_event(machine: R9Machine, kind: str, layer: int, value: int) -> None:
            if kind != "read" or layer != 5:
                return
            page = machine.read_u32(machine.syms["fsx"] + 0x68)
            in_anim = machine.read_u32(machine.syms["fsx"] + 0x120)
            in_plugin = machine.read_u32(machine.syms["fsx"] + 0x124)
            launch_idx = machine.read_u32(machine.syms["fsx"] + 0x58)
            if (state["launch_started"] and not state["return_frame"] and page == 0 and
                    in_anim == 0 and in_plugin == 0 and launch_idx == 0):
                state["returned"] = True
                state["return_frame"] = True
            elif state["turn_injected"] and state["page_frame"] is None and page == 1:
                raw = bytes(machine.mu.mem_read(value, FB_BYTES))
                state["page_frame"] = {"page": 1, "raw": raw}
                state["frame_read_delta"] = len(machine.fread_calls) - int(state["reads_at_turn"])
                state["frame_cycle_delta"] = (
                    machine.pmccntr_virtual_cycles - int(state["cycles_at_turn"]))

        def on_delay(machine: R9Machine, count: int) -> None:
            if not state["launch_requested"]:
                state["launch_requested"] = True
                machine.write_u32(machine.syms["fsx"] + 0x58, 1)
            if state["return_frame"] and state["idle_start"] is None:
                state["idle_start"] = count
            idle_start = state["idle_start"]
            if idle_start is not None and not state["turn_injected"]:
                ready = all(machine.mu.mem_read(valid_addr + idx, 1)[0] != 0
                            for idx in (9, 10))
                if ready or count >= int(idle_start) + 60:
                    state["ready_before_turn"] = ready
                    state["reads_at_turn"] = len(machine.fread_calls)
                    state["cycles_at_turn"] = machine.pmccntr_virtual_cycles
                    state["turn_injected"] = True
                    machine.mu.mem_write(machine.syms["fsx_enc_accum"] + 12,
                                         struct.pack("<i", 1))
            if state["page_frame"] is not None:
                machine.mu.emu_stop()

        m.on_vdc_event_cb = on_vdc_event
        self._w8_resume_desktop(m, on_delay, m.delay_count + 2000)
        self.assertTrue(state["returned"], "The v3 app did not return to the desktop.")
        self.assertTrue(state["return_frame"], "The desktop did not redraw after app return.")
        self.assertTrue(state["ready_before_turn"],
                        "App return must restart next-page prefetch before the page turn.")
        self.assertIsNotNone(state["page_frame"], "The post-return page turn was not presented.")
        self._u4_assert_page_icons(self, state["page_frame"], 11, 1)
        self.assertEqual(state["frame_read_delta"], 0,
                         "A post-return prefetched page must not read icons during the turn.")
        self.assertEqual(m.fopen_limit_rejects, 0,
                         "App return and prefetch must respect the two-file FAT limit.")
        self.assertEqual(m.open_files_without_system_font(), {},
                         "App return or background prefetch leaked an app file handle.")
        print("W8_RETURN_PREFETCH " + json.dumps({
            "page_flip_icon_reads": state["frame_read_delta"],
            "page_flip_io_cycles": state["frame_cycle_delta"],
            "open_files_at_stop": len(m.open_files),
        }, sort_keys=True))
        del m
        gc.collect()

    def test_84_w8_page_turn_synchronously_fills_unready_icons(self) -> None:
        package = self._w8_icon_app("w8_sync")
        m = R9Machine(skip_splash=True)
        m.enable_pmccntr_io_model()
        m.vfs = {"SWAP.BIN": cached_file_bytes(SD_APP / "SWAP.BIN")}
        m.vfs.update({f"APP{i:02d}.ftx1app": package for i in range(11)})
        old_snapshot_mode = R9Machine._ALLOW_DESKTOP_SNAPSHOT
        R9Machine._ALLOW_DESKTOP_SNAPSHOT = False
        try:
            m.run_from_root_hook(max_ticks=8)
        finally:
            R9Machine._ALLOW_DESKTOP_SNAPSHOT = old_snapshot_mode
        valid_addr = m.mod_syms["icon_secondary_valid"]
        owner_addr = m.mod_syms["icon_cache_owner"]
        self.assertEqual(m.open_files_without_system_font(), {},
                         "The idle prefetch must close its app file before the turn.")
        for cache_slot in (9,):
            m.write_u32(owner_addr + cache_slot * 4, 0xFFFFFFFF)
        m.mu.mem_write(valid_addr + 9, b"\x00\x00")
        self.assertEqual(bytes(m.mu.mem_read(valid_addr + 9, 2)), b"\x00\x00")
        m.fread_calls.clear()

        state: dict[str, object] = {
            "cycles_before_turn": m.pmccntr_virtual_cycles,
            "reads_before_turn": len(m.fread_calls),
            "page_frame": None,
            "frame_cycle_delta": None,
            "frame_reads": None,
        }

        def on_vdc_event(machine: R9Machine, kind: str, layer: int, value: int) -> None:
            if (kind == "read" and layer == 5 and state["page_frame"] is None and
                    machine.read_u32(machine.syms["fsx"] + 0x68) == 1):
                raw = bytes(machine.mu.mem_read(value, FB_BYTES))
                state["page_frame"] = {"page": 1, "raw": raw}
                state["frame_cycle_delta"] = (
                    machine.pmccntr_virtual_cycles - int(state["cycles_before_turn"]))
                state["frame_reads"] = machine.fread_calls[int(state["reads_before_turn"]):]

        def on_delay(machine: R9Machine, _count: int) -> None:
            if state["page_frame"] is not None:
                machine.mu.emu_stop()

        m.on_vdc_event_cb = on_vdc_event
        m.mu.mem_write(m.syms["fsx_enc_accum"] + 12, struct.pack("<i", 1))
        self._w8_resume_desktop(m, on_delay, m.delay_count + 4)
        self.assertIsNotNone(state["page_frame"], "The synchronous page turn did not present a frame.")
        frame_reads = state["frame_reads"]
        app_reads = [row for row in frame_reads
                     if row[4].upper().endswith((".FXA", ".FTX1APP"))]
        pixels = [struct.unpack_from("<H", state["page_frame"]["raw"],
                                     ((desk_icon_xy(slot)[1] + DESK_ICON // 2) * 800 +
                                      desk_icon_xy(slot)[0] + DESK_ICON // 2) * 2)[0]
                  for slot in range(2)]
        print("W8_SYNC_FRAME " + json.dumps({
            "first_frame_icon_pixels_ready": sum(pixel == 0xF81F for pixel in pixels),
            "first_frame_slow_card_io_ms": round(
                sum(2.0 + row[2] * 1000.0 / 65536.0 for row in app_reads), 3),
            "pmccntr_virtual_elapsed_ms": round(
                int(state["frame_cycle_delta"]) * 1000.0 / 5879110.0, 3),
            "first_frame_fread_calls": len(app_reads),
            "first_frame_read_bytes": sum(row[2] for row in app_reads),
        }, sort_keys=True))
        self._u4_assert_page_icons(self, state["page_frame"], 11, 1)
        self.assertGreaterEqual(len(app_reads), 6,
                                "An unready two-icon page must load both icons before presenting.")
        self.assertEqual(sum(row[2] for row in app_reads), 2 * (16 + 12288))
        self.assertGreater(int(state["frame_cycle_delta"]), 0,
                           "Synchronous completion must account for SD reads before the frame.")
        del m
        gc.collect()

    def test_85_w8_continuous_touch_yields_to_background_prefetch(self) -> None:
        m = R9Machine(skip_splash=True)
        m.enable_pmccntr_io_model()
        template = cached_file_bytes(SD_APP / "FREQHUD.FXA")
        m.vfs = {"SWAP.BIN": cached_file_bytes(SD_APP / "SWAP.BIN")}
        m.vfs.update({f"APP{i:02d}.FXA": template for i in range(19)})
        old_snapshot_mode = R9Machine._ALLOW_DESKTOP_SNAPSHOT
        R9Machine._ALLOW_DESKTOP_SNAPSHOT = False
        try:
            m.run_from_root_hook(max_ticks=8)
        finally:
            R9Machine._ALLOW_DESKTOP_SNAPSHOT = old_snapshot_mode
        m.fread_calls.clear()
        m.touch_queue.clear()
        m.touch_queue.append((3, 100, 150))
        start = m.delay_count
        previous_reads = [0]
        app_read_bytes = [0]

        def on_delay(machine: R9Machine, count: int) -> None:
            machine.touch_queue.append((3, 100, 150))
            rows = [row for row in machine.fread_calls[previous_reads[0]:]
                    if row[4].upper().endswith((".FXA", ".FTX1APP"))]
            previous_reads[0] = len(machine.fread_calls)
            app_read_bytes[0] += sum(row[2] for row in rows)
            if count >= start + 24:
                machine.mu.emu_stop()

        self._w8_resume_desktop(m, on_delay, start + 26)
        self.assertEqual(app_read_bytes[0], 0,
                         "Continuous touch input must immediately yield icon background reads.")
        self.assertEqual(m.open_files_without_system_font(), {},
                         "Yielding to touch must close the background icon file handle.")
        self.assertEqual(m.read_u32(m.syms["fsx"] + 0x68), 0)

        for flag_offset, label in ((0x120, "animation"), (0x110, "SWAP I/O")):
            m.touch_queue.clear()
            m.write_u32(m.syms["fsx"] + 0x78, 0)
            m.write_u32(m.syms["fsx"] + flag_offset, 1)
            m.fread_calls.clear()
            gate_start = m.delay_count

            def hold_gate(machine: R9Machine, count: int) -> None:
                if count >= gate_start + 8:
                    machine.mu.emu_stop()

            self._w8_resume_desktop(m, hold_gate, gate_start + 10)
            gated_reads = [row for row in m.fread_calls
                           if row[4].upper().endswith((".FXA", ".FTX1APP"))]
            self.assertEqual(gated_reads, [],
                             f"Background prefetch must yield during {label}.")
            self.assertEqual(m.open_files_without_system_font(), {},
                             f"The {label} gate must close the icon file handle.")
            m.write_u32(m.syms["fsx"] + flag_offset, 0)
        del m
        gc.collect()

    def _u4_page_trace(self, app_count: int, dial_delta: int, *, warm_secondary: bool,
                       stop_after_frames: int | None = None,
                       swap_pending: bool = False,
                       start_page: int | None = None,
                       measure_page_io: bool = False,
                       page_deltas_after_first: tuple[int, ...] = (),
                       anim_io_mode_state: int | None = None,
                       swap_ready_state: int | None = None,
                       swap_restore_pending: bool = False) -> tuple[R9Machine, bytes, list[dict[str, object]], list[tuple[int, int]]]:
        template = (SD_APP / "FREQHUD.FXA").read_bytes()
        machine = R9Machine(skip_splash=True)
        machine.vfs = {"SWAP.BIN": (SD_APP / "SWAP.BIN").read_bytes()}
        machine.vfs.update({f"APP{i:02d}.FXA": template for i in range(app_count)})

        old_snapshot_mode = R9Machine._ALLOW_DESKTOP_SNAPSHOT
        R9Machine._ALLOW_DESKTOP_SNAPSHOT = True
        try:
            machine.run_from_root_hook(max_ticks=8)
        finally:
            R9Machine._ALLOW_DESKTOP_SNAPSHOT = old_snapshot_mode
        self.assertEqual(machine.read_u32(machine.syms["fsx"] + 0x5C), app_count,
                         "The timeline fixture did not scan the requested app count.")
        self.assertEqual(machine.read_u32(machine.syms["fsx"] + 0x68), 0,
                         "The measured desktop must start on page zero.")
        if start_page is not None:
            self.assertLess(start_page, machine.read_u32(machine.syms["fsx"] + 0x64),
                            "The requested initial page must exist in the fixture.")
            machine.write_u32(machine.syms["fsx"] + 0x68, start_page)
            first_idx = 0 if start_page == 0 else 9 + (start_page - 1) * 10
            machine.write_u32(machine.mod_syms["g_selected_idx"], first_idx)
            sig_addr = machine.syms["fsx"] + 0x9C
            machine.write_u32(sig_addr, machine.read_u32(sig_addr) ^ 1)

        swap_ctx_addr = machine.syms["swap_ctx"]
        normal_swap_state = {
            "mode": machine.read_u32(swap_ctx_addr + 248),
            "ready": machine.read_u32(machine.syms["fsx"] + 0x10C),
        }
        self.assertEqual(normal_swap_state, {"mode": 0, "ready": 1},
                         "Desktop entry must wait until the initial SWAP save completes.")
        swap_io_state = {"steps": 0}
        if measure_page_io:
            machine.enable_pmccntr_io_model()
        if swap_pending or swap_restore_pending:
            self.assertEqual(os.environ.get("FSX_SWAP_LEAN", "1"), "0",
                             "The pending-SWAP page trace must use a full-SWAP build.")
            machine.enable_pmccntr_io_model()
            machine.write_u32(swap_ctx_addr + 248, 2 if swap_restore_pending else 1)
            machine.write_u32(swap_ctx_addr + 252, 0)
            machine.write_u32(swap_ctx_addr + 268, 0)
            machine.write_u32(machine.syms["fsx"] + 0x10C, 1 if swap_restore_pending else 0)
            machine.write_u32(machine.syms["fsx"] + 0x110, 1)

            # Keep the modeled full-SWAP I/O pending while charging one I/O block per step.
            def pending_swap_step(uc, _address: int, _size: int, _user_data: object) -> None:
                swap_io_state["steps"] += 1
                machine.pmccntr_virtual_cycles += PMCCNTR_TICK_CYCLES // 2
                uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

            swap_step_addr = machine.syms["swap_anim_io_step"] & ~1
            machine.mu.hook_add(UC_HOOK_CODE, pending_swap_step,
                                begin=swap_step_addr, end=swap_step_addr)

        if anim_io_mode_state is not None:
            machine.write_u32(swap_ctx_addr + 248, anim_io_mode_state)
        if swap_ready_state is not None:
            machine.write_u32(machine.syms["fsx"] + 0x10C, swap_ready_state)

        timeline = VdcDisplayTimeline(machine)
        state: dict[str, object] = {"capture": False, "stop": False}
        frames: list[dict[str, object]] = []
        front = timeline.read_ptrs[5]
        before = bytes(machine.mu.mem_read(front, FB_BYTES))

        def capture_frame() -> dict[str, object]:
            visible = timeline.read_ptrs[5]
            raw = bytes(machine.mu.mem_read(visible, FB_BYTES))
            frame: dict[str, object] = {
                "page": machine.read_u32(machine.syms["fsx"] + 0x68),
                "front": visible,
                "digest": hashlib.blake2s(raw, digest_size=12).hexdigest(),
                "raw": raw,
                "swap_mode": machine.read_u32(swap_ctx_addr + 248),
                "swap_ready": machine.read_u32(machine.syms["fsx"] + 0x10C),
                "anim_io_mode": machine.read_u32(swap_ctx_addr + 248),
            }
            page = int(frame["page"])
            first_idx = 0 if page == 0 else 9 + (page - 1) * 10
            page_slots = 9 if page == 0 else 10
            visible_indices = range(
                first_idx, min(machine.read_u32(machine.syms["fsx"] + 0x5C),
                               first_idx + page_slots))
            owner_addr = machine.mod_syms["icon_cache_owner"]
            active_apps = set()
            for fd, key in machine.file_key_by_fd.items():
                if fd not in machine.open_files:
                    continue
                stem = Path(key).stem
                if stem.startswith("APP") and stem[3:].isdigit():
                    active_apps.add(int(stem[3:]))
            ready_count = 0
            for idx in visible_indices:
                primary_ready = (machine.read_u32(owner_addr + (idx % 10) * 4) == idx and
                                 idx not in active_apps)
                secondary_ready = machine.mu.mem_read(
                    machine.mod_syms["icon_secondary_valid"] + idx, 1)[0] != 0
                ready_count += 1 if primary_ready or secondary_ready else 0
            icon_reads = [row for row in machine.fread_calls[page_io_baseline["reads"]:]
                          if row[4].upper().endswith((".FXA", ".FTX1APP"))]
            frame["ready_icon_count"] = ready_count
            frame["page_icon_reads"] = len(icon_reads)
            frame["page_icon_read_bytes"] = sum(row[2] for row in icon_reads)
            frame["page_io_cycles"] = (
                machine.pmccntr_virtual_cycles - page_io_baseline["cycles"])
            return frame

        def on_vdc_event(_machine: R9Machine, kind: str, layer: int, value: int) -> None:
            if kind == "read" and layer in (4, 5):
                timeline.read_ptrs[layer] = value
            elif kind == "enable" and layer in timeline.layers:
                timeline.layers[layer] = True
            elif kind == "disable" and layer in timeline.layers:
                timeline.layers[layer] = False
            elif kind == "color_key" and layer in timeline.color_key:
                timeline.color_key[layer] = bool(value)
            if state["capture"] and kind == "read" and layer == 5:
                frames.append(capture_frame())

        machine.on_vdc_event_cb = on_vdc_event
        visible_writes: list[tuple[int, int]] = []
        secondary_writes: list[tuple[int, int]] = []

        def on_mem_write(uc, _access: int, address: int, size: int, _value: int, _ud: object) -> None:
            current_front = timeline.read_ptrs[5]
            if current_front <= address < current_front + FB_BYTES:
                visible_writes.append((address, size))
            if FB1_ADDR <= address < FB1_ADDR + FB_BYTES:
                secondary_writes.append((address, size))

        machine.mu.hook_add(UC_HOOK_MEM_WRITE, on_mem_write,
                            begin=FB0_ADDR, end=FB4_ADDR + FB_BYTES - 1)

        if warm_secondary:
            rgb = struct.pack("<H", 0xF81F) * 4096
            opaque = b"\xFF" * 4096
            cache_icon = rgb + opaque
            machine.mu.mem_write(FB1_ADDR, cache_icon * app_count)
            machine.mu.mem_write(machine.mod_syms["icon_secondary_valid"], b"\x01" * app_count)
        else:
            machine.mu.mem_write(machine.mod_syms["icon_secondary_valid"], b"\x00" * 40)

        state["capture"] = True
        machine.mu.mem_write(machine.syms["fsx_enc_accum"] + 12, struct.pack("<i", dial_delta))

        next_delta_index = 0

        def on_delay(mach: R9Machine, _count: int) -> None:
            nonlocal next_delta_index
            if len(frames) > next_delta_index and next_delta_index < len(page_deltas_after_first):
                delta = page_deltas_after_first[next_delta_index]
                next_delta_index += 1
                mach.mu.mem_write(mach.syms["fsx_enc_accum"] + 12, struct.pack("<i", delta))
            if stop_after_frames is not None and len(frames) >= stop_after_frames:
                state["stop"] = True
                mach.mu.emu_stop()

        machine.on_delay_cb = on_delay
        machine.max_delays = machine.delay_count + (64 if stop_after_frames is not None else 8)
        machine._ret(0)
        page_io_baseline = {
            "reads": len(machine.fread_calls),
            "cycles": machine.pmccntr_virtual_cycles,
        }
        pc = machine.mu.reg_read(UC_ARM_REG_PC) | (
            1 if (machine.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        machine.mu.emu_start(pc, SENTINEL_RET, count=1_500_000_000)
        machine._w10_swap_io_steps = swap_io_state["steps"]
        machine._w10_secondary_writes = secondary_writes
        machine._w10_normal_swap_state = normal_swap_state
        return machine, before, frames, visible_writes

    @staticmethod
    def _u4_assert_page_icons(test: unittest.TestCase, frame: dict[str, object],
                              app_count: int, expected_page: int) -> None:
        raw = bytes(frame["raw"])
        page = int(frame["page"])
        test.assertEqual(page, expected_page, "The first presented frame was not the final page.")
        first_idx = 0 if page == 0 else 9 + (page - 1) * 10
        first_slot = 1 if page == 0 else 0
        slots = 9 if page == 0 else 10
        visible_count = max(0, min(slots, app_count - first_idx))
        for offset in range(visible_count):
            slot = first_slot + offset
            x, y = (value + DESK_ICON // 2 for value in desk_icon_xy(slot))
            pixel = struct.unpack_from("<H", raw, (y * 800 + x) * 2)[0]
            test.assertEqual(pixel, 0xF81F,
                             f"Final page {page} is incomplete: icon slot {slot} is not ready.")

    def test_75_u4_11_and_40_app_page_flip_presents_one_complete_frame(self) -> None:
        for app_count in (11, 40):
            machine, before, frames, visible_writes = self._u4_page_trace(
                app_count, 1, warm_secondary=True)
            self.assertEqual(len(frames), 1,
                             f"A warmed {app_count}-app page turn must produce exactly one present.")
            self.assertNotEqual(frames[0]["digest"], hashlib.blake2s(before, digest_size=12).hexdigest(),
                                "The FUNC dial did not present the new page.")
            self._u4_assert_page_icons(self, frames[0], app_count, 1)
            self.assertEqual(visible_writes, [],
                             "Launcher drawing wrote directly into the visible framebuffer.")
            del machine
            gc.collect()

    def test_76_u4_fast_func_dial_delta_presents_only_the_last_page(self) -> None:
        machine, _before, frames, visible_writes = self._u4_page_trace(
            40, 4, warm_secondary=True)
        self.assertEqual(len(frames), 1,
                         "A coalesced fast FUNC dial turn must present only its final page.")
        self._u4_assert_page_icons(self, frames[0], 40, 4)
        self.assertEqual(visible_writes, [],
                         "Launcher drawing wrote directly into the visible framebuffer.")

    def test_81_w4b_sub_dial_selects_across_pages_and_press_launches(self) -> None:
        template = (SD_APP / "FREQHUD.FXA").read_bytes()
        machine = R9Machine(skip_splash=True)
        machine.vfs = {"SWAP.BIN": (SD_APP / "SWAP.BIN").read_bytes()}
        machine.vfs.update({f"APP{i:02d}.FXA": template for i in range(11)})
        injected = {"value": False}
        launch_args: list[int] = []

        def stop_at_launch(uc, _address, _size, _user_data) -> None:
            launch_args.append(uc.reg_read(UC_ARM_REG_R0))
            uc.emu_stop()

        launch_addr = machine.mod_syms["launch_plugin_with_anim"] & ~1
        machine.mu.hook_add(UC_HOOK_CODE, stop_at_launch,
                            begin=launch_addr, end=launch_addr)

        def inject_sub_dial(mach: R9Machine, _count: int) -> None:
            if injected["value"] or not mach.flip_calls or mach.read_u32(mach.syms["fsx"] + 0x5C) != 11:
                return
            mach.mu.mem_write(mach.syms["fsx_enc_accum"] + 4, struct.pack("<i", 9))
            head_addr = mach.syms["fsx_key_ring_head"]
            tail_addr = mach.syms["fsx_key_ring_tail"]
            head = mach.read_u32(head_addr)
            self.assertEqual(head, mach.read_u32(tail_addr), "The desktop key queue must be drained before injection.")
            ring_addr = mach.syms["fsx_key_ring"] + (head & 15) * 4
            mach.mu.mem_write(ring_addr, struct.pack("<HBB", 0x0320, 1, 0))
            mach.write_u32(head_addr, head + 1)
            injected["value"] = True

        machine.on_delay_cb = inject_sub_dial
        machine.max_delays = 80
        machine.run_from_root_hook(max_ticks=56)
        self.assertTrue(injected["value"], "The SUB DIAL selection event was not injected.")
        self.assertEqual(machine.read_u32(machine.mod_syms["g_selected_idx"]), 9,
                         "SUB DIAL delta must select app 10 across the page boundary.")
        self.assertEqual(machine.read_u32(machine.syms["fsx"] + 0x68), 1,
                         "SUB DIAL selection must switch to the selected app's page.")
        self.assertEqual(launch_args, [9], "SUB DIAL press must launch the selected app.")

    def test_77_u4_background_icon_refill_changes_only_its_grid_cell(self) -> None:
        machine = R9Machine(skip_splash=True)
        template = cached_file_bytes(SD_APP / "FREQHUD.FXA")
        machine.vfs = {"SWAP.BIN": cached_file_bytes(SD_APP / "SWAP.BIN")}
        machine.vfs.update({f"APP{i:02d}.FXA": template for i in range(11)})
        old_snapshot_mode = R9Machine._ALLOW_DESKTOP_SNAPSHOT
        R9Machine._ALLOW_DESKTOP_SNAPSHOT = False
        try:
            machine.run_from_root_hook(max_ticks=8)
        finally:
            R9Machine._ALLOW_DESKTOP_SNAPSHOT = old_snapshot_mode
        machine.write_u32(machine.mod_syms["g_selected_idx"], 9)
        machine.write_u32(machine.syms["fsx"] + 0x68, 1)
        machine.write_u32(machine.syms["fsx"] + 0x54, 1)
        timeline = VdcDisplayTimeline(machine)
        frames: list[bytes] = []
        original_vdc_event = timeline.on_vdc_event

        def capture_vdc_event(guest: R9Machine, kind: str, layer: int, value: int) -> None:
            original_vdc_event(guest, kind, layer, value)
            if kind == "read" and layer == 5:
                frames.append(bytes(guest.mu.mem_read(value, FB_BYTES)))

        machine.on_vdc_event_cb = capture_vdc_event
        visible_writes: list[tuple[int, int]] = []

        def on_mem_write(uc, _access: int, address: int, size: int, _value: int, _ud: object) -> None:
            current_front = timeline.read_ptrs[5]
            if current_front <= address < current_front + FB_BYTES:
                visible_writes.append((address, size))

        machine.mu.hook_add(UC_HOOK_MEM_WRITE, on_mem_write,
                            begin=FB0_ADDR, end=FB4_ADDR + FB_BYTES - 1)
        machine.fread_calls.clear()
        read_start = 0

        def on_delay(guest: R9Machine, _count: int) -> None:
            if len(frames) >= 2:
                guest.mu.emu_stop()

        self._w8_resume_desktop(machine, on_delay, machine.delay_count + 100)
        self.assertEqual(machine.read_u32(machine.syms["fsx"] + 0x68), 1,
                         "Background refill did not remain on the selected page.")
        self.assertEqual(len(frames), 2,
                         "Expected one complete page frame and one single-icon refill frame.")
        before, after = frames
        before_pixels = np.frombuffer(before, dtype="<u2").reshape(480, 800)
        after_pixels = np.frombuffer(after, dtype="<u2").reshape(480, 800)
        changed_y, changed_x = np.nonzero(before_pixels != after_pixels)
        self.assertGreater(changed_x.size, 0,
                           "The completed background icon did not change the presented frame.")
        self.assertTrue(np.all((changed_x >= 0) & (changed_x < 160) &
                               (changed_y >= 64) & (changed_y < 252)),
                        "Background icon completion changed pixels outside the single grid cell.")
        reads = machine.fread_calls[read_start:]
        app_reads = [row for row in reads
                     if row[4].upper().endswith((".FXA", ".FTX1APP"))]
        self.assertTrue(app_reads)
        self.assertTrue(all(row[2] <= 512 for row in app_reads),
                        "The current-page incremental reader must retain its 512 B chunks.")
        self.assertEqual(visible_writes, [],
                         "Launcher drawing wrote directly into the visible framebuffer.")

        shell_source = Path(__file__).with_name("fsx_shell.c").read_text(encoding="utf-8")
        desktop_start = shell_source.index("static void fsx_desktop_loop(void)")
        desktop_end = shell_source.index("static void fsx_shell_desktop_main(void)", desktop_start)
        desktop_body = shell_source[desktop_start:desktop_end]
        self.assertIn("render_and_present_launcher_icon(icon_ready_idx);", desktop_body,
                      "Background icon completion must use the single-cell renderer.")
        self.assertIn("ICON_SLOT_DIRTY_HEIGHT, 1u", shell_source,
                      "Background icon completion must present only the icon row band.")

    def test_105_w8_top_strip_redraw_restores_background_without_accumulation(self) -> None:
        machine = R9Machine(skip_splash=True)
        machine.run_from_root_hook(max_ticks=8)
        machine.enable_pmccntr_io_model()
        render = machine.mod_syms["render_and_present_launcher"]
        fsx_state = machine.syms["fsx"]
        num_pages, cur_page = fsx_state + 100, fsx_state + 104
        machine.write_u32(num_pages, 2)

        band_bytes = 800 * DESK_BAR * 2

        def read_band() -> np.ndarray:
            return np.frombuffer(bytes(machine.mu.mem_read(B0_START, band_bytes)),
                                 dtype="<u2").reshape(DESK_BAR, 800).copy()

        def render_band(top_only: int) -> np.ndarray:
            machine.call_thumb(render, top_only, count=100_000_000)
            return read_band()

        def pixel_diff(left: np.ndarray, right: np.ndarray) -> int:
            return int(np.count_nonzero(left != right))

        original_vfp_enabled = machine.read_u32(fsx_state + 0x44)
        vfp_modes = (0, 1) if original_vfp_enabled != 0 else (0,)
        results = []

        for vfp_enabled in vfp_modes:
            machine.write_u32(fsx_state + 0x44, vfp_enabled)
            machine.write_u32(cur_page, 0)
            baseline = render_band(0)
            before_full = bytes(machine.mu.mem_read(B0_START, FB_BYTES))

            machine.write_u32(cur_page, 1)
            alternate_first = render_band(1)
            alternate_second = render_band(1)
            repeated_diff = pixel_diff(alternate_first, alternate_second)

            machine.write_u32(cur_page, 0)
            restored = render_band(1)
            restored_diff = pixel_diff(baseline, restored)
            changed_rows = np.flatnonzero(np.any(baseline != alternate_first, axis=1)).tolist()
            after_full = np.frombuffer(bytes(machine.mu.mem_read(B0_START, FB_BYTES)),
                                       dtype="<u2").reshape(480, 800)
            before_pixels = np.frombuffer(before_full, dtype="<u2").reshape(480, 800)
            outside_diff = int(np.count_nonzero(before_pixels[DESK_BAR:] != after_full[DESK_BAR:]))
            results.append({
                "vfp_enabled": vfp_enabled,
                "page_change_pixels": pixel_diff(baseline, alternate_first),
                "page_change_rows": [changed_rows[0], changed_rows[-1]] if changed_rows else [],
                "repeated_refresh_diff_pixels": repeated_diff,
                "restored_refresh_diff_pixels": restored_diff,
                "outside_top_strip_diff_pixels": outside_diff,
            })

        machine.write_u32(fsx_state + 0x44, original_vfp_enabled)
        print("W8_TOP_STRIP_PIXEL_DIFF " + json.dumps(results, sort_keys=True))
        self.assertTrue(all(item["page_change_pixels"] > 0 for item in results),
                        "Changing the page number must change visible title-bar pixels.")
        self.assertTrue(all(item["repeated_refresh_diff_pixels"] == 0 for item in results),
                        "Repeated top-only refreshes must not accumulate translucent pixels.")
        self.assertTrue(all(item["restored_refresh_diff_pixels"] == 0 for item in results),
                        "Returning to the original page number must reproduce the full-rendered top strip.")
        self.assertTrue(all(item["outside_top_strip_diff_pixels"] == 0 for item in results),
                        "A top-only refresh must not change pixels below its dirty rows.")

    def test_106_title_bar_buttons_are_legible_and_radio_data_is_gone(self) -> None:
        machine = R9Machine(skip_splash=True)
        machine.run_from_root_hook(max_ticks=8)
        fsx_state = machine.syms["fsx"]
        swap_ready = fsx_state + 0x10C

        def frame() -> np.ndarray:
            machine.call_thumb(machine.mod_syms["render_launcher"], B0_START, count=400_000_000)
            return np.frombuffer(bytes(machine.mu.mem_read(B0_START, FB_BYTES)),
                                 dtype="<u2").reshape(480, 800).copy()

        def luminance(pixel: int) -> float:
            channels = ((pixel >> 11) / 31.0, ((pixel >> 5) & 63) / 63.0, (pixel & 31) / 31.0)
            linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
            return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

        for language in (1, 2):
            machine.write_u32(machine.syms["fsx_lang_platform"], language)
            machine.write_u32(swap_ready, 1)
            shot = frame()
            # Text is about 23 px high: 5/3 of the 14 px font.
            for button, left, width in ((3, 372, 144), (1, 524, 128), (2, 660, 128)):
                inside = shot[12:52, left + 8:left + width - 8]
                fill = int(shot[14, left + width // 2])
                ratio = (luminance(0xFFFF) + 0.05) / (luminance(fill) + 0.05)
                self.assertGreaterEqual(ratio, 7.0, f"button {button} fill {fill:#06x}")
                rows, cols = np.nonzero(inside == 0xFFFF)
                self.assertGreaterEqual(int(rows.max() - rows.min()) + 1, 15,
                                        f"button {button} text is too small in language {language}")
                self.assertGreater(int(cols.min()), 0, f"button {button} text touches its edge")
                self.assertLess(int(cols.max()), inside.shape[1] - 1)
                for tx in (left, left + width - 1):
                    for ty in (8, 55):
                        self.assertEqual(machine.call_thumb(machine.mod_syms["launcher_hit_btn"], tx, ty),
                                         button, f"touch ({tx}, {ty})")
            machine.write_u32(swap_ready, 0)
            self.assertEqual(machine.call_thumb(machine.mod_syms["launcher_hit_btn"], 400, 30), 0,
                             "A hidden return button must not react to touch.")
            before = frame()
            snapshot = bytearray(machine.mu.mem_read(0x608AE9E0, 0x313))
            struct.pack_into(">I", snapshot, 0x0A, 7074000)
            machine.mu.mem_write(0x608AE9E0, bytes(snapshot))
            self.assertTrue(np.array_equal(before, frame()),
                            "The launcher must not show frequency or other radio data.")

    def test_100_w10_full_swap_pending_page_flip_presents_one_complete_frame(self) -> None:
        machine, _before, frames, visible_writes = self._u4_page_trace(
            11, 1, warm_secondary=False, stop_after_frames=3, swap_pending=True)
        print("W10_SWAP_PENDING_PAGE " + json.dumps({
            "normal_swap_state": machine._w10_normal_swap_state,
            "frames": [{
                "page": frame["page"],
                "digest": frame["digest"],
                "ready_icons": frame.get("ready_icon_count"),
                "swap_mode": frame["swap_mode"],
                "swap_ready": frame["swap_ready"],
            } for frame in frames],
            "swap_io_steps": machine._w10_swap_io_steps,
            "secondary_fb1_writes": len(machine._w10_secondary_writes),
        }, sort_keys=True))
        self.assertEqual(len(frames), 1,
                         "A page turn during full SWAP must produce exactly one present.")
        self.assertEqual([frame["page"] for frame in frames], [1],
                         "The full-SWAP page turn did not present page 2.")
        self.assertEqual([frame["ready_icon_count"] for frame in frames], [2],
                         "The pending-SWAP frame must contain all visible page icons.")
        self.assertTrue(all(frame["swap_mode"] == 1 for frame in frames),
                        "Each page-turn present must happen while full SWAP remains active.")
        self.assertTrue(all(frame["swap_ready"] == 0 for frame in frames),
                        "Each page-turn present must happen before SWAP becomes ready.")
        self.assertGreater(machine._w10_swap_io_steps, 0,
                           "The pending full-SWAP writer did not make modeled I/O progress.")
        self.assertEqual(machine._w10_secondary_writes, [],
                         "The launcher must not borrow FB1 before full SWAP saves it.")
        self.assertEqual(visible_writes, [],
                         "Launcher drawing wrote directly into the visible framebuffer.")

    def test_102_w10_full_swap_pending_back_and_forth_pages_are_atomic(self) -> None:
        machine, _before, frames, visible_writes = self._u4_page_trace(
            11, 1, warm_secondary=False, stop_after_frames=3, swap_pending=True,
            page_deltas_after_first=(-1, 1))
        print("W10_SWAP_PENDING_ROUNDTRIP " + json.dumps({
            "pages": [frame["page"] for frame in frames],
            "ready_icons": [frame["ready_icon_count"] for frame in frames],
            "swap_modes": [frame["swap_mode"] for frame in frames],
            "swap_ready": [frame["swap_ready"] for frame in frames],
            "secondary_fb1_writes": len(machine._w10_secondary_writes),
        }, sort_keys=True))
        self.assertEqual([frame["page"] for frame in frames], [1, 0, 1])
        self.assertEqual([frame["ready_icon_count"] for frame in frames], [2, 9, 2],
                         "Every back-and-forth page turn must present a complete page.")
        self.assertTrue(all(frame["swap_mode"] == 1 for frame in frames))
        self.assertTrue(all(frame["swap_ready"] == 0 for frame in frames))
        self.assertEqual(machine._w10_secondary_writes, [],
                         "The launcher must not borrow FB1 before full SWAP saves it.")
        self.assertEqual(visible_writes, [])

    def test_103_w10_fb1_not_borrowed_when_swap_is_not_ready(self) -> None:
        machine, _before, frames, visible_writes = self._u4_page_trace(
            11, 1, warm_secondary=False, stop_after_frames=3,
            anim_io_mode_state=0, swap_ready_state=0)
        self.assertEqual(len(frames), 1,
                         "A page turn without a saved SWAP must present one complete frame.")
        self.assertEqual(frames[0]["ready_icon_count"], 2,
                         "The page turn must present both visible icons ready.")
        self.assertEqual(frames[0]["anim_io_mode"], 0)
        self.assertEqual(frames[0]["swap_ready"], 0)
        self.assertEqual(machine._w10_secondary_writes, [],
                         "FB1 was written while SWAP was not ready, including the page turn and background prefetch.")
        self.assertEqual(visible_writes, [],
                         "Launcher drawing wrote directly into the visible framebuffer.")

    def test_104_w10_fb1_not_borrowed_during_async_restore(self) -> None:
        machine, _before, frames, visible_writes = self._u4_page_trace(
            11, 1, warm_secondary=False, stop_after_frames=3,
            swap_restore_pending=True)
        self.assertEqual(len(frames), 1,
                         "A page turn during asynchronous restore must present one complete frame.")
        self.assertEqual(frames[0]["ready_icon_count"], 2,
                         "The page turn must present both visible icons ready.")
        self.assertEqual(frames[0]["anim_io_mode"], 2)
        self.assertEqual(frames[0]["swap_ready"], 1)
        self.assertEqual(machine.read_u32(machine.syms["swap_ctx"] + 248), 2)
        self.assertEqual(machine.read_u32(machine.syms["fsx"] + 0x10C), 1)
        self.assertEqual(machine._w10_secondary_writes, [],
                         "FB1 was written while animation I/O was active, including the page turn and background prefetch.")
        self.assertEqual(visible_writes, [],
                         "Launcher drawing wrote directly into the visible framebuffer.")

    def test_101_w10_cold_page_flip_presents_complete_frame_after_swap(self) -> None:
        machine, _before, frames, visible_writes = self._u4_page_trace(
            11, 1, warm_secondary=False, stop_after_frames=3, measure_page_io=True)
        print("W10_COLD_PAGE " + json.dumps({
            "normal_swap_state": machine._w10_normal_swap_state,
            "frames": [{
                "page": frame["page"],
                "digest": frame["digest"],
                "ready_icons": frame.get("ready_icon_count"),
                "page_icon_reads": frame.get("page_icon_reads"),
                "page_icon_read_bytes": frame.get("page_icon_read_bytes"),
                "page_io_cycles": frame.get("page_io_cycles"),
                "swap_mode": frame["swap_mode"],
                "swap_ready": frame["swap_ready"],
            } for frame in frames],
        }, sort_keys=True))
        self.assertEqual(len(frames), 1,
                         "A cold page turn after SWAP must produce exactly one present.")
        self.assertEqual(frames[0]["page"], 1,
                         "The cold page turn did not present page 2.")
        self.assertEqual(frames[0]["ready_icon_count"], 2,
                         "The first visible frame must contain both page-2 icons.")
        self.assertEqual(frames[0]["swap_mode"], 0)
        self.assertEqual(frames[0]["swap_ready"], 1)
        self.assertEqual(visible_writes, [],
                         "Launcher drawing wrote directly into the visible framebuffer.")

    def test_60_launcher_displays_only_first_10_plugins(self) -> None:
        m = R9Machine(skip_splash=True)
        m.preserve_vfs_dir_order = True
        template = (SD_APP / "FREQHUD.FXA").read_bytes()
        for i in reversed(range(42)):
            m.vfs[f"P{i:02d}.FXA"] = template
        m.run_from_root_hook(max_ticks=300)

        info = 0x607E2000
        self.assertEqual(m.call_thumb(m.syms["api_get_fsx_mem_info"],
                                      info, info + 4, info + 8, info + 12,
                                      info + 16, info + 20), 1)
        self.assertEqual(m.read_u32(info + 12), 9,
                         "Only the nine visible first-page app icons should be cached.")
        self.assertEqual(m.read_u32(m.syms["fsx"] + 0x5C), 40)
        self.assertEqual(m.read_u32(m.syms["fsx"] + 0x64), 5)
        plugins_base = m.mod_syms["plugins"]
        names = [
            bytes(m.mu.mem_read(plugins_base + i * 128, 64)).split(b"\0", 1)[0].decode("ascii")
            for i in range(40)
        ]
        self.assertEqual(names, [f"P{i:02d}.FXA" for i in range(40)],
                         "Top 40 registered apps must follow sorted filename order.")
        self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 4, 0), 39)
        self.assertEqual(m.call_thumb(m.mod_syms["launcher_slot_item"], 4, 1), 0xFFFFFFFF)
        self.assertEqual(m.mod_syms["__v3_bss_end"] <= FSX_STACK_BOTTOM, True,
                         "The expanded table must remain below the fixed module/stack boundary.")
        self.assertEqual(B1_START + 10 * 12288, 0x608E278C,
                         "The fixed 120 KiB icon cache must not move the font workspace.")
        status = bytes(m.mu.mem_read(m.syms["fsx"] + 0x130, 48)).split(b"\0", 1)[0].decode("utf-8")
        self.assertIn("已忽略 2", status)
        self.assertIn("FSX.LOG", m.vfs)
        log = m.vfs["FSX.LOG"].decode("utf-8", errors="replace")
        self.assertIn("[WARN][E_APP_LIMIT][SHELL]", log)

    def test_61_t8_4b_audiocap_real_d1_header_768_0x01f4_and_1998_1999_boundary(self) -> None:
        m = R9Machine(use_shadow=True, skip_splash=True)
        m.run_from_root_hook(max_ticks=8)
        m.mu.mem_write(AUDIO_DMA_FLAG, b"\x00")
        self.assertEqual(m.call_thumb(m.syms["api_audiocap_arm"], 0, 4000), 0)
        self.assertEqual(m.call_thumb(m.syms["api_audiocap_arm"], FB3_ADDR, 4000), 1)

        # Real D1 left-half frame: count=768, hdr_hi=0x01F4 (bytes 00 03 F4 01), right-half at +4000 untouched
        frame = 0x603ABB20
        right_sentinel = struct.pack("<HH", 768, 0x01F4) + b"\x7E" * 60
        m.mu.mem_write(frame + 4000, right_sentinel)

        d1_samples = [(i * 29 - 15000) for i in range(768)]
        m.mu.mem_write(frame, struct.pack("<HH", 768, 0x01F4) + struct.pack("<768h", *d1_samples))
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        m.mu.reg_write(UC_ARM_REG_R0, frame)
        m.mu.emu_start(AUDIOCAP_SITE, AUDIOCAP_AFTER, count=50_000)
        self.assertEqual(m.dcache_inv_calls[-1], (frame, 4000))

        # Exact max left-half boundary: count == 1998 samples (4 + 1998*2 = 4000 B)
        s_1998 = [((i * 17) & 0x3FFF) - 8192 for i in range(1998)]
        m.mu.mem_write(frame, struct.pack("<HH", 1998, 0x01F4) + struct.pack("<1998h", *s_1998))
        m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
        m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
        m.mu.reg_write(UC_ARM_REG_R0, frame)
        m.mu.emu_start(AUDIOCAP_SITE, AUDIOCAP_AFTER, count=80_000)

        # Rejected boundary: count == 1999 & 2000 must overflow WITHOUT reading right-half +4000!
        for bad_cnt in (1999, 2000):
            m.mu.mem_write(frame, struct.pack("<HH", bad_cnt, 0x01F4))
            m.mu.reg_write(UC_ARM_REG_CPSR, 0x1F)
            m.mu.reg_write(UC_ARM_REG_SP, 0x60FF0000)
            m.mu.reg_write(UC_ARM_REG_R0, frame)
            m.mu.emu_start(AUDIOCAP_SITE, AUDIOCAP_AFTER, count=20_000)

        st_buf = 0x607E2000
        m.call_thumb(m.syms["api_audiocap_status"], st_buf, st_buf + 4, st_buf + 8,
                     st_buf + 12, st_buf + 16, st_buf + 20)
        cap_s, frames_seen, overflows, armed, first_header, last_header = struct.unpack(
            "<6I", m.mu.mem_read(st_buf, 24))
        self.assertEqual((cap_s, frames_seen, overflows, armed), (768 + 1998, 4, 2, 1))
        self.assertEqual(first_header, 0x01F40300)
        self.assertEqual(last_header, 0x01F407D0)
        got_pcm = list(struct.unpack(f"<{cap_s}h", m.mu.mem_read(FB3_ADDR, cap_s * 2)))
        self.assertEqual(got_pcm, d1_samples + s_1998)
        self.assertEqual(bytes(m.mu.mem_read(frame + 4000, len(right_sentinel))), right_sentinel)

    def test_62_touch_during_swap_animations_preserves_all_regions(self) -> None:
        m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=False)
        m.enable_pmccntr_io_model()
        m.vfs["SWAP.BIN"] = (SD_APP / "SWAP.BIN").read_bytes()
        m.vfs_ui["ENTER.ftx1on"] = (SD_APP / "UI" / "ENTER.ftx1on").read_bytes()
        m.vfs_ui["EXIT.ftx1off"] = (SD_APP / "UI" / "EXIT.ftx1off").read_bytes()
        save_frames = 0
        splash_frames = 0
        splash_delay_frames = 0
        exit_api_frames = 0
        save_touch_injected = False

        def count_anim_api_frame(uc, _address, _size, _ud) -> None:
            nonlocal splash_frames, exit_api_frames
            if m.read_u32(m.syms["fsx"] + 0x120) == 0:
                return
            if any(path.endswith("EXIT.ftx1off") for path, _mode in m.open_modes):
                exit_api_frames += 1
            elif any(path.endswith("ENTER.ftx1on") for path, _mode in m.open_modes):
                splash_frames += 1

        h_anim_api_frames = m.mu.hook_add(
            UC_HOOK_CODE, count_anim_api_frame,
            begin=m.syms["flip_gr1_to_back"] & ~1,
            end=m.syms["flip_gr1_to_back"] & ~1)

        def inject_save_touch(mach: R9Machine, _n: int, _fb: int) -> None:
            nonlocal save_frames, save_touch_injected
            # fsx_state_t.swap_busy is at offset 0x110; ignore unrelated desktop flips.
            if mach.read_u32(mach.syms["fsx"] + 0x110) != 0:
                save_frames += 1
                if save_frames == 2:
                    save_touch_injected = True
                    mach.touch_queue = [(2, 400, 240), (1, 0, 0), (0, 0, 0)]

        def count_splash_delay(mach: R9Machine, _n: int) -> None:
            nonlocal splash_delay_frames
            if mach.read_u32(mach.syms["fsx"] + 0x120) == 0:
                return
            if any(path.endswith("ENTER.ftx1on") for path, _mode in mach.open_modes) and not any(
                    path.endswith("EXIT.ftx1off") for path, _mode in mach.open_modes):
                splash_delay_frames += 1

        m.on_delay_cb = count_splash_delay
        m.on_flip_cb = inject_save_touch
        m.run_from_root_hook(max_ticks=60)
        self.assertGreaterEqual(save_frames, 2, "Could not inject a touch during asynchronous SWAP save.")
        self.assertGreaterEqual(splash_delay_frames, 36, "A touch shortened the 36-frame SWAP-save splash.")
        # R15d draws frame 0 directly; team-lead measured 32 flips for the 36-frame
        # animation in this scenario (38 animation delays). Keep that as the floor.
        self.assertGreaterEqual(splash_frames, 32, "A touch reduced the presented splash flips.")
        self.assertTrue(save_touch_injected)
        self.assertGreaterEqual(sum(path.endswith("ENTER.ftx1on") for path, _mode in m.open_modes), 1)
        b2_probe_before = bytes(m.mu.mem_read(B2_START, 256))

        swap = m.vfs["SWAP.BIN"]
        magic, version, region_count, _total = struct.unpack_from("<4I", swap, 0)
        self.assertEqual((magic, version, region_count), (0x50575346, 2, 8))
        saved_regions = []
        entry_id = struct.unpack_from("<I", swap, 48)[0]
        region_mask = ((entry_id >> SWAP_HEADER_MASK_SHIFT) & SWAP_REGION_MASK_VALID
                       if entry_id & SWAP_HEADER_FLAGS_VALID else 0xFF)
        expect_scope_band = bool(region_mask & SWAP_REGION_SCOPE_BAND)
        expect_fb2_grid_band = bool(region_mask & SWAP_REGION_FB2_GRID_BAND)
        swap_ctx_addr = m.syms["swap_ctx"]
        cold_ext_size = m.read_u32(m.syms["cold_expected_ext_size"])
        for i in range(region_count):
            if ((region_mask & (1 << i)) == 0 and
                    not (i == 2 and region_mask & SWAP_REGION_SCOPE_BAND) and
                    not (i == 3 and region_mask & SWAP_REGION_FB2_GRID_BAND)):
                continue
            addr, size, offset, _crc = struct.unpack_from("<4I", swap, 56 + i * 16)
            saved_regions.append((i, addr, size, swap[offset:offset + size]))
            if addr == B1_START:
                continue
            if addr == A_TAIL_START:
                # Keep the live cold extension executable through restore; the
                # remainder is still dirtied and must be restored in full mode.
                self.assertLess(cold_ext_size, size)
                m.mu.mem_write(addr + cold_ext_size, bytes((0xA5,)) * (size - cold_ext_size))
            elif expect_scope_band and i == 2:
                saved_gr1_front = m.read_u32(swap_ctx_addr + 200)
                m.mu.mem_write(saved_gr1_front + SCOPE_BAND_OFFSET,
                               bytes((0xA5,)) * SCOPE_BAND_BYTES)
            elif expect_fb2_grid_band and i == 3:
                m.mu.mem_write(addr, bytes((0xA5,)) * size)
            else:
                m.mu.mem_write(addr, bytes((0xA5,)) * size)
        m.write_u32(GR1_SHADOW_PTR, FB4_ADDR)
        m.write_u32(GR2_SHADOW_PTR, FB3_ADDR)
        m.write_u32(GR1_FLM2, FB4_ADDR)
        m.write_u32(GR2_FLM2, FB3_ADDR)

        restore_state = {"in_exit": False, "complete": False, "touch": False,
                         "frames": 0, "last_frame": None}
        restore_mismatches: list[int] = []

        def mark_exit_animation(uc, _address, _size, _ud) -> None:
            restore_state["in_exit"] = True

        def verify_restored_regions(uc, _address, _size, _ud) -> None:
            restore_state["complete"] = True
            for idx, addr, size, expected in saved_regions:
                # B1 是 FSX 自身工作区，在 swap_finish_restore_on_temp 内部才恢复，
                # 返回 root 时再比对（见下方 b1_after_return）。
                if addr == B1_START:
                    continue
                if ((expect_scope_band and idx == 2) or
                        (expect_fb2_grid_band and idx == 3)):
                    continue  # Scope bands are deferred until the first stock frame completes.
                if bytes(uc.mem_read(addr, size)) != expected:
                    restore_mismatches.append(addr)

        m.mu.hook_add(UC_HOOK_CODE, mark_exit_animation,
                      begin=m.syms["run_exit_anim"] & ~1,
                      end=m.syms["run_exit_anim"] & ~1)
        m.mu.hook_add(UC_HOOK_CODE, verify_restored_regions,
                      begin=m.syms["swap_finish_restore_on_temp"] & ~1,
                      end=m.syms["swap_finish_restore_on_temp"] & ~1)

        def inject_restore_touch(mach: R9Machine, _n: int) -> None:
            if restore_state["in_exit"] and not restore_state["complete"]:
                front = mach.read_u32(GR1_SHADOW_PTR)
                frame = bytes(mach.mu.mem_read(front, FB_BYTES))
                if frame != restore_state["last_frame"]:
                    restore_state["frames"] += 1
                    restore_state["last_frame"] = frame
                if not restore_state["touch"]:
                    restore_state["touch"] = True
                    mach.touch_queue = [(2, 400, 240), (1, 0, 0), (0, 0, 0)]

        m.on_delay_cb = inject_restore_touch
        m.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
        h_return = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                                 begin=0x60443AEC, end=0x60443AEC)
        m.delay_count = 0
        m.max_delays = 600
        m._ret(0)
        pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
        m.mu.emu_start(pc, SENTINEL_RET, count=900_000_000)
        m.mu.hook_del(h_return)
        m.mu.hook_del(h_anim_api_frames)

        self.assertTrue(restore_state["touch"], "No touch was injected during the EXIT animation.")
        self.assertGreaterEqual(exit_api_frames, 20,
                                "EXIT.FXS stopped before rendering a complete animation cycle.")
        self.assertEqual(exit_api_frames % 20, 0,
                         "Touch interrupted an EXIT animation cycle before its final frame.")
        self.assertTrue(restore_state["complete"], "SWAP did not reach its final restore phase.")
        self.assertEqual(restore_mismatches, [], "A SWAP region was not restored byte-for-byte.")
        b1_after_return = [addr for idx, addr, size, expected in saved_regions
                           if addr == B1_START and bytes(m.mu.mem_read(addr, size)) != expected]
        self.assertEqual(b1_after_return, [], "B1 was not restored byte-for-byte at root return.")
        saved_scope = {idx: data for idx, _addr, _size, data in saved_regions}
        if expect_scope_band:
            for addr in (m.read_u32(swap_ctx_addr + 200), m.read_u32(swap_ctx_addr + 204)):
                self.assertEqual(
                    bytes(m.mu.mem_read(addr + SCOPE_BAND_OFFSET, SCOPE_BAND_BYTES)),
                    saved_scope[2],
                    "GR1 scope history must be restored to both framebuffers after the first stock frame.",
                )
        if expect_fb2_grid_band:
            self.assertEqual(
                bytes(m.mu.mem_read(FB2_ADDR + SCOPE_BAND_OFFSET, SCOPE_BAND_BYTES)),
                saved_scope[3],
                "FB2 spectrum grid must be restored after the first stock frame.",
            )
        self.assertFalse(m.shutdown_called, "Valid SWAP state must return to the stock root.")
        self.assertEqual(m.root_original_calls, 1)
        self.assertEqual(bytes(m.mu.mem_read(B2_START, 256)), b2_probe_before,
                         "B2 waterfall history must remain untouched by lean/full SWAP.")
        if entry_id & SWAP_HEADER_MODE_LEAN:
            transient_buffers = ((FB0_ADDR, FB3_ADDR) if expect_scope_band else
                                 (FB0_ADDR, FB1_ADDR, FB2_ADDR, FB3_ADDR, FB4_ADDR))
            for addr in transient_buffers:
                self.assertEqual(bytes(m.mu.mem_read(addr, FB_BYTES)), b"\x00" * FB_BYTES,
                                 f"Lean restore must clear transient framebuffer {addr:#x}.")
        self.assertEqual(m.read_u32(GR1_SHADOW_PTR), FB1_ADDR)
        self.assertEqual(m.read_u32(GR2_SHADOW_PTR), FB0_ADDR)
        self.assertEqual(sum(path.endswith("EXIT.ftx1off") for path, _mode in m.open_modes), 1,
                         "EXIT data is opened once and reused while replaying complete cycles.")

    def _t6_probe_package(self) -> bytes:
        build_dir = WORK / "tmp" / "t6-secondary-icon-probe"
        icon_path = build_dir / "probe-icon.png"
        icon_path.parent.mkdir(parents=True, exist_ok=True)
        if not icon_path.exists():
            Image.new("RGBA", (64, 64), (0x35, 0x91, 0xD2, 255)).save(icon_path)
        source = r'''#include "fsx_v3_api.h"
#define FB1_ADDR 0x600BB800u
#define T6_FILL_BYTES (40u * 12288u)
#define T6_FILL_WORD 0xFFFFu

static void fill_region(void *base, uint32_t bytes) {
    volatile uint16_t *pixels = (volatile uint16_t *)base;
    for (uint32_t i = 0u; i < bytes / 2u; ++i) pixels[i] = T6_FILL_WORD;
}

int app_main(const fsx_v3_ctx *k) {
    if (!k || !k->mem.regions || !k->mem.lease || !k->mem.release ||
        !k->mem.pool_alloc || !k->sys.exit_requested || !k->time.delay_ticks)
        return -1;
    fsx_v3_mem_region_t regions[16];
    fsx_v3_mem_lease_t lease;
    uint32_t count = k->mem.regions(regions, 16u);
    int32_t lease_rc = FSX_V3_E_UNSUPPORTED;
    for (uint32_t i = 0u; i < count && i < 16u; ++i) {
        if (regions[i].base != FB1_ADDR || regions[i].size < 12288u) continue;
        uint32_t bytes = regions[i].size < T6_FILL_BYTES ? regions[i].size : T6_FILL_BYTES;
        lease_rc = k->mem.lease(i, bytes, 8u, &lease);
        if (lease_rc == FSX_V3_OK && (uint32_t)(uintptr_t)lease.base == FB1_ADDR &&
            lease.size >= bytes) {
            fill_region(lease.base, lease.size);
            (void)k->mem.release(lease.token);
            lease_rc = FSX_V3_OK;
            break;
        }
        lease_rc = FSX_V3_E_UNSUPPORTED;
    }
    if (lease_rc != FSX_V3_OK) {
        void *pool = k->mem.pool_alloc(T6_FILL_BYTES, 8u);
        if ((uint32_t)(uintptr_t)pool != FB1_ADDR) return -2;
        fill_region(pool, T6_FILL_BYTES);
    }
    while (!k->sys.exit_requested()) k->time.delay_ticks(1u);
    return 0;
}
'''
        return build_inline_v3_pkg(
            build_dir, "t6_secondary_icon_probe", source,
            name_zh="二级缓存探针", name_en="Secondary cache probe",
            summary_zh="临时覆写 FB1 图标区", summary_en="Overwrite the FB1 icon area",
            icon_path=icon_path,
        )

    @staticmethod
    def _t6_page_items(app_count: int, page: int) -> list[tuple[int, int]]:
        if page == 0:
            return [(idx, idx + 1) for idx in range(min(app_count, 9))]
        first = 9 + (page - 1) * 10
        return [(idx, idx - first) for idx in range(first, min(app_count, first + 10))]

    @staticmethod
    def _t6_icon_crop(frame: bytes, slot: int) -> bytes:
        x, y = desk_icon_xy(slot)
        rows = []
        for row in range(DESK_ICON):
            start = ((y + row) * 800 + x) * 2
            rows.append(frame[start:start + DESK_ICON * 2])
        return b"".join(rows)

    def _t6_render_icon(self, machine: R9Machine, page: int, idx: int, slot: int) -> bytes:
        machine.write_u32(machine.syms["fsx"] + 0x68, page)
        machine.mu.mem_write(FB0_ADDR, struct.pack("<H", 0x0843) * (FB_BYTES // 2))
        machine.call_thumb(machine.mod_syms["render_launcher_app_icon"], FB0_ADDR, slot, idx,
                           count=3_000_000)
        return bytes(machine.mu.mem_read(FB0_ADDR, FB_BYTES))

    @staticmethod
    def _t6_find_opaque_icon_pixel(package: bytes) -> tuple[int, int, int]:
        icon_offset = struct.unpack_from("<I", package, 48)[0]
        rgb_start = icon_offset + 16
        alpha_start = rgb_start + 8192
        for y in range(16, 48):
            for x in range(16, 48):
                pixel = y * 64 + x
                if package[alpha_start + pixel] == 0xFF:
                    rgb = struct.unpack_from("<H", package, rgb_start + pixel * 2)[0]
                    return x, y, rgb
        raise AssertionError("The T6 test icon has no fully opaque pixel to verify on screen.")

    def _t6_remove_launch_invalidation_in_copy(self, machine: R9Machine) -> int:
        """NOP the launch call in this isolated Unicorn image, leaving source files intact."""
        from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
        from capstone.arm import ARM_INS_BL

        start = machine.mod_syms["launch_plugin_with_anim"] & ~1
        end = machine.mod_syms["record_launch_failure"] & ~1
        target = machine.mod_syms["icon_secondary_invalidate"] & ~1
        body = bytes(machine.mu.mem_read(start, end - start))
        decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        decoder.detail = True
        matches = [insn.address for insn in decoder.disasm(body, start)
                   if insn.id == ARM_INS_BL and (insn.operands[0].imm & ~1) == target]
        self.assertEqual(len(matches), 1,
                         "The launch path must contain one call to secondary invalidation.")
        site = matches[0]
        machine.mu.mem_write(site, b"\x00\xBF\x00\xBF")
        self.assertEqual(bytes(machine.mu.mem_read(site, 4)), b"\x00\xBF\x00\xBF",
                         "The isolated launch image did not receive the NOP mutation.")
        recover_start = machine.mod_syms["finish_plugin_exit_recover"] & ~1
        recover_end = machine.mod_syms["icon_page_has_pending"] & ~1
        recover_body = bytes(machine.mu.mem_read(recover_start, recover_end - recover_start))
        recover_matches = [insn.address for insn in decoder.disasm(recover_body, recover_start)
                           if insn.id == ARM_INS_BL and (insn.operands[0].imm & ~1) == target]
        self.assertEqual(len(recover_matches), 1,
                         "The app-return cleanup must contain one secondary invalidation call.")
        recover_site = recover_matches[0]
        machine.mu.mem_write(recover_site, b"\x00\xBF\x00\xBF")
        self.assertEqual(bytes(machine.mu.mem_read(recover_site, 4)), b"\x00\xBF\x00\xBF",
                         "The isolated app-return image did not receive the NOP mutation.")
        return site

    def _t6_run_launch_scenario(self, app_count: int, *, mutate: bool) -> tuple[R9Machine, dict[str, object]]:
        template = (SD_APP / "FREQHUD.FXA").read_bytes()
        probe = self._t6_probe_package()
        machine = R9Machine(skip_splash=True)
        machine.vfs = {"SWAP.BIN": (SD_APP / "SWAP.BIN").read_bytes(),
                       "00T6POISON.FXA": probe}
        machine.vfs.update({f"APP{i:02d}.FXA": template for i in range(app_count - 1)})
        machine.touch_queue.clear()
        valid_addr = machine.mod_syms["icon_secondary_valid"]
        owner_addr = machine.mod_syms["icon_cache_owner"]
        state: dict[str, object] = {
            "active_seen": False,
            "active_ticks": 0,
            "launch_touch_sent": False,
            "warm_ready": False,
            "warmup_deferred": False,
            "returned": False,
            "warmed_frame": b"",
            "return_frame": b"",
            "valid_before_launch": b"",
            "valid_after_return": b"",
            "mutation_site": 0,
            "owners_before": [],
            "primary_before": (b"", b""),
            "placeholder_crops": {},
            "page_count": 0,
            "probe_package": probe,
            "template_package": template,
        }
        warmup_addr = machine.mod_syms["icon_secondary_warmup"]

        def drive_real_launch(mach: R9Machine, count: int) -> None:
            if (not state["warm_ready"] and
                    mach.read_u32(mach.syms["fsx"] + 0x5C) == app_count):
                if not state["warmup_deferred"]:
                    mach.write_u32(warmup_addr, 0x7FFFFFFF)
                    state["warmup_deferred"] = True
                owners = [mach.read_u32(owner_addr + idx * 4) for idx in range(9)]
                if owners == list(range(9)):
                    packages = [probe] + [template] * (app_count - 1)
                    for idx, package in enumerate(packages):
                        icon_offset = struct.unpack_from("<I", package, 48)[0]
                        pixels = package[icon_offset + 16:icon_offset + 16 + 12288]
                        self.assertEqual(len(pixels), 12288,
                                         f"App {idx} has no complete RGB565/A8 icon fixture.")
                        mach.mu.mem_write(FB1_ADDR + idx * 12288, pixels)
                    warm_bits = b"\x01" * app_count + b"\x00" * (40 - app_count)
                    mach.mu.mem_write(valid_addr, warm_bits)
                    state["valid_before_launch"] = warm_bits
                    state["owners_before"] = owners
                    state["primary_before"] = (
                        bytes(mach.mu.mem_read(B1_START, 9 * 8192)),
                        bytes(mach.mu.mem_read(B1_START + 10 * 8192, 9 * 4096)),
                    )
                    state["page_count"] = mach.read_u32(mach.syms["fsx"] + 0x64)
                    if mach.flip_calls:
                        front = mach.flip_calls[-1][3]
                        state["warmed_frame"] = bytes(mach.mu.mem_read(front, FB_BYTES))
                    if mutate:
                        state["mutation_site"] = self._t6_remove_launch_invalidation_in_copy(mach)
                    mach.touch_queue.extend([(2, 250, 148), (1, 0, 0), (0, 0, 0)])
                    state["warm_ready"] = True
                    state["launch_touch_sent"] = True

            if not state["launch_touch_sent"]:
                return
            active = bool(mach.read_u32(mach.syms["fsx"] + 0x124))
            in_anim = bool(mach.read_u32(mach.syms["fsx"] + 0x120))
            if active:
                state["active_seen"] = True
                state["active_ticks"] = int(state["active_ticks"]) + 1
                if state["active_ticks"] == 3:
                    mach.write_u32(mach.syms["fsx_back_pending"], 1)
            elif state["active_seen"] and not in_anim:
                state["returned"] = True
                state["valid_after_return"] = bytes(mach.mu.mem_read(valid_addr, 40))
                if mach.flip_calls:
                    front = mach.flip_calls[-1][3]
                    state["return_frame"] = bytes(mach.mu.mem_read(front, FB_BYTES))
                mach.max_delays = count

        machine.on_delay_cb = drive_real_launch
        machine.run_from_root_hook(max_ticks=1000)
        self.assertEqual(machine.read_u32(machine.syms["fsx"] + 0x5C), app_count,
                         f"The desktop did not register exactly {app_count} test applications.")
        self.assertTrue(state["warm_ready"],
                        f"All {app_count} secondary slots must be ready before the real launch click.")
        expected_warm = b"\x01" * app_count + b"\x00" * (40 - app_count)
        self.assertEqual(state["valid_before_launch"], expected_warm,
                         "The test must enter the launch path with every existing app icon warm.")
        self.assertTrue(state["launch_touch_sent"], "The real desktop click was not injected.")
        self.assertTrue(state["active_seen"], "The clicked probe did not enter the running-app state.")
        self.assertGreaterEqual(int(state["active_ticks"]), 3,
                                "The probe did not execute its FB1 fill before BACK was requested.")
        self.assertTrue(state["returned"], "The probe did not return through the desktop launch path.")
        self.assertFalse(machine.read_u32(machine.syms["fsx"] + 0x124),
                         "The platform did not finish returning from the probe.")
        warmed_frame = bytes(state["warmed_frame"])
        self.assertEqual(len(warmed_frame), FB_BYTES,
                         "The fully warmed current-page frame was not captured before launch.")
        state["warmed_crops"] = {
            0: {idx: self._t6_icon_crop(warmed_frame, slot)
                for idx, slot in self._t6_page_items(app_count, 0)}
        }
        placeholder_crops: dict[int, dict[int, bytes]] = {}
        original_valid = bytes(machine.mu.mem_read(valid_addr, 40))
        try:
            if any(original_valid):
                machine.mu.mem_write(valid_addr, b"\x00" * 40)
            for page in range(1, int(state["page_count"])):
                items = self._t6_page_items(app_count, page)
                placeholder_crops[page] = {
                    idx: self._t6_icon_crop(self._t6_render_icon(machine, page, idx, slot), slot)
                    for idx, slot in items
                }
        finally:
            machine.mu.mem_write(valid_addr, original_valid)
        state["placeholder_crops"] = placeholder_crops
        machine.write_u32(machine.syms["fsx"] + 0x68, 0)
        return machine, state

    def test_78_t6_real_launch_clears_secondary_cache_and_restores_page_images(self) -> None:
        for app_count in (11, 40):
            machine, state = self._t6_run_launch_scenario(app_count, mutate=False)
            valid = bytes(state["valid_after_return"])
            self.assertEqual(valid, b"\x00" * 40,
                             "A real app launch must clear every secondary-cache valid bit.")
            poisoned = bytes(machine.mu.mem_read(FB1_ADDR, 40 * 12288))
            self.assertGreater(poisoned.count(b"\xFF"), len(poisoned) * 0.98,
                               "The probe did not fill the FB1 icon area before returning.")
            owners = [machine.read_u32(machine.mod_syms["icon_cache_owner"] + idx * 4)
                      for idx in range(9)]
            self.assertEqual(owners, state["owners_before"],
                             "Returning from the app must retain current-page B1 cache ownership.")
            primary_after = (
                bytes(machine.mu.mem_read(B1_START, 9 * 8192)),
                bytes(machine.mu.mem_read(B1_START + 10 * 8192, 9 * 4096)),
            )
            self.assertEqual(primary_after, state["primary_before"],
                             "The app's FB1 writes must not damage current-page B1 icon pixels.")

            return_frame = bytes(state["return_frame"])
            self.assertEqual(len(return_frame), FB_BYTES,
                             "The first desktop frame after the real launch was not captured.")
            for idx, slot in self._t6_page_items(app_count, 0):
                package = state["probe_package"] if idx == 0 else state["template_package"]
                px, py, source_rgb = self._t6_find_opaque_icon_pixel(package)
                cache_rgb = struct.unpack_from("<H", state["primary_before"][0],
                                               (idx % 10) * 8192 + (py * 64 + px) * 2)[0]
                cache_alpha = state["primary_before"][1][(idx % 10) * 4096 + py * 64 + px]
                self.assertEqual(cache_rgb, source_rgb,
                                 f"Current-page icon {idx} was not resident in its B1 RGB cache slot.")
                self.assertEqual(cache_alpha, 0xFF,
                                 f"Current-page icon {idx} lost its opaque B1 alpha pixel.")
                x = desk_icon_xy(slot)[0] + px * DESK_ICON // 64
                y = desk_icon_xy(slot)[1] + py * DESK_ICON // 64
                visible_rgb = struct.unpack_from("<H", return_frame, (y * 800 + x) * 2)[0]
                self.assertEqual(visible_rgb, cache_rgb,
                                 f"Current-page icon {idx} was not immediately presented from B1.")

            page_count = int(state["page_count"])
            for page in range(1, page_count):
                for idx, slot in self._t6_page_items(app_count, page):
                    frame = self._t6_render_icon(machine, page, idx, slot)
                    primary_owner = machine.read_u32(
                        machine.mod_syms["icon_cache_owner"] + (idx % 10) * 4)
                    secondary_ready = machine.mu.mem_read(
                        machine.mod_syms["icon_secondary_valid"] + idx, 1)[0] != 0
                    self.assertNotEqual(primary_owner, idx,
                                        f"Page {page} app {idx} unexpectedly replaced the current-page B1 icon.")
                    self.assertFalse(secondary_ready,
                                     f"Page {page} app {idx} became ready before the immediate post-return check.")
                    expected = state["placeholder_crops"][page][idx]
                    self.assertEqual(self._t6_icon_crop(frame, slot), expected,
                                     f"Page {page} app {idx} showed neither its cached icon nor a blank placeholder.")

    def test_79_t6_removed_launch_invalidation_fails_on_cache_and_pixels(self) -> None:
        machine, state = self._t6_run_launch_scenario(11, mutate=True)
        self.assertGreater(int(state["mutation_site"]), 0,
                           "The temporary runtime copy did not remove the launch invalidation call.")
        valid = bytes(state["valid_after_return"])
        with self.assertRaisesRegex(AssertionError, "secondary-cache valid bit"):
            self.assertEqual(valid, b"\x00" * 40,
                             "secondary-cache valid bit must be cleared after launch")
        self.assertEqual(valid[:11], b"\x01" * 11,
                         "Without launch invalidation, warmed app icons must remain marked valid.")

        machine.write_u32(machine.syms["fsx"] + 0x68, 1)
        blank = state["placeholder_crops"][1]
        for idx, slot in self._t6_page_items(11, 1):
            page_frame = self._t6_render_icon(machine, 1, idx, slot)
            x, y = desk_icon_xy(slot)
            center = struct.unpack_from("<H", page_frame, ((y + DESK_ICON // 2) * 800 + x + DESK_ICON // 2) * 2)[0]
            self.assertEqual(center, 0xFFFF,
                             f"Mutated launch failed to hide probe pixels in app {idx}'s icon.")
            self.assertNotEqual(self._t6_icon_crop(page_frame, slot), blank[idx],
                                f"Mutated launch unexpectedly rendered a blank placeholder for app {idx}.")


if __name__ == "__main__":
    unittest.main(verbosity=2)

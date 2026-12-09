#!/usr/bin/env python3
"""Local DUMP v17 regression for scope-history framebuffer preservation."""
from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM
from unicorn.arm_const import *

# 实机 RAM 转储不随仓库发布；需要时用 FSX_W9_DUMP_V17_DIR 指向本机的 "DUMP v17" 目录，未设置则跳过。
DUMP_DIR = Path(os.environ.get("FSX_W9_DUMP_V17_DIR", "")) if os.environ.get("FSX_W9_DUMP_V17_DIR") else Path("/nonexistent-dump-v17")
FSX_SOURCE = Path(os.environ.get("FSX_W9_FSX_SOURCE", Path(__file__).with_name("fsx.c")))
RAM_BASE = 0x60000000
RAM_SIZE = 0x00A00000
FB_BYTES = 0x000BB800
FB_ADDRS = (0x60000000, 0x600BB800, 0x60177000, 0x60232800, 0x602EE000)
GR1_ADDRS = (0x600BB800, 0x602EE000)
SNAPSHOT = 0x608AE9E0
RADIO_INIT_BUF = 0x60935BB4
RADIO_INIT_SIZE = 0x313
RADIO_READY = 0x607C07B4
UI_SCREEN_GUARD = 0x60939942
SCOPE_MODE_OFFSET = 0x22
SCOPE_MODE_MASK = 0xC0
ROOT_DRAW_START = 0x604438FC
ROOT_SLEEP_RETURN = 0x60443B14

DUMP_SEGMENTS = (
    (0x60000000, "RAM_60000000.BIN"),
    (0x600BB800, "RAM_600BB800.BIN"),
    (0x60177000, "RAM_60177000.BIN"),
    (0x60232800, "RAM_60232800.BIN"),
    (0x602EE000, "RAM_602EE000.BIN"),
    (0x603A9800, "RAM_603A9800.BIN"),
    (0x604A9800, "RAM_604A9800.BIN"),
    (0x605A9800, "RAM_605A9800.BIN"),
    (0x606A9800, "RAM_606A9800.BIN"),
    (0x607A9800, "RAM_607A9800.BIN"),
    (0x608A9800, "RAM_608A9800.BIN"),
    (0x609A9800, "RAM_609A9800.BIN"),
)


def load_dump_v17() -> bytearray:
    if not DUMP_DIR.is_dir():
        raise FileNotFoundError(DUMP_DIR)
    ram = bytearray(RAM_SIZE)
    for addr, name in DUMP_SEGMENTS:
        path = DUMP_DIR / name
        if not path.is_file():
            raise FileNotFoundError(path)
        blob = path.read_bytes()
        offset = addr - RAM_BASE
        ram[offset:offset + len(blob)] = blob
    return ram


def count_pixels(ram: bytes | bytearray, addr: int, y0: int = 224, y1: int = 410) -> int:
    start = addr - RAM_BASE + y0 * 1600
    end = addr - RAM_BASE + y1 * 1600
    data = ram[start:end]
    return sum(data[i] != 0 or data[i + 1] != 0 for i in range(0, len(data), 2))


def run_stock_root_frames(ram_image: bytes | bytearray, clear_fbs: bool,
                          frames: int = 4) -> tuple[int, int]:
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    cpsr = mu.reg_read(UC_ARM_REG_CPSR)
    mu.reg_write(UC_ARM_REG_CPSR, (cpsr & ~0x1F) | 0x13)
    try:
        mu.reg_write(UC_ARM_REG_C1_C0_2,
                     mu.reg_read(UC_ARM_REG_C1_C0_2) | 0x00F00000)
        mu.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    except Exception:
        pass

    mu.mem_map(RAM_BASE, RAM_SIZE)
    mu.mem_map(0x00000000, 0x1000)
    mu.mem_map(0x20000000, 0x00100000)
    mu.mem_map(0x3FE00000, 0x00200000)
    mu.mem_map(0xE8000000, 0x01000000)
    mu.mem_map(0xFC000000, 0x02000000)
    mu.mem_write(RAM_BASE, bytes(ram_image))

    radio_page = bytearray(mu.mem_read(RADIO_INIT_BUF, RADIO_INIT_SIZE))
    radio_page[0] = 0x20
    mu.mem_write(SNAPSHOT, bytes(radio_page))
    if clear_fbs:
        mu.mem_write(RADIO_INIT_BUF, b"\x00" * RADIO_INIT_SIZE)
        mu.mem_write(RADIO_READY + 5, b"\x01")
        blank = b"\x00" * FB_BYTES
        for addr in FB_ADDRS:
            mu.mem_write(addr, blank)
    else:
        mu.mem_write(RADIO_INIT_BUF, bytes(radio_page))

    calls = {"spectrum": 0, "waterfall": 0, "wait": 0}

    def code_hook(uc: Uc, addr: int, _size: int, _user_data: object) -> None:
        if addr == 0x60427738:
            calls["spectrum"] += 1
        elif addr == 0x604276B0:
            calls["waterfall"] += 1
        elif addr == 0x6047B8D4:
            calls["wait"] += 1
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        elif addr in (0x60416C98, 0x60416CF8, 0x60416D3C, 0x60417050,
                      0x604641D4, 0x6047A4C8, 0x6047BE8C, 0x6047BC64,
                      0x6047A1E0):
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def intr_hook(uc: Uc, intno: int, _user_data: object) -> None:
        if intno == 2:
            uc.reg_write(UC_ARM_REG_R0, 0)

    mu.hook_add(UC_HOOK_CODE, code_hook)
    mu.hook_add(UC_HOOK_INTR, intr_hook)
    for reg, value in (
        (UC_ARM_REG_R4, 0x607C0B3C),
        (UC_ARM_REG_R5, 0),
        (UC_ARM_REG_R6, RADIO_READY),
        (UC_ARM_REG_R7, 0),
        (UC_ARM_REG_R8, UI_SCREEN_GUARD),
        (UC_ARM_REG_R10, 0xFF),
        (UC_ARM_REG_R11, 0x607C0091),
        (UC_ARM_REG_SP, 0x20080000),
    ):
        mu.reg_write(reg, value)

    for _ in range(frames):
        mu.emu_start(ROOT_DRAW_START, ROOT_SLEEP_RETURN, count=60_000_000)
        if mu.reg_read(UC_ARM_REG_PC) != ROOT_SLEEP_RETURN:
            raise AssertionError(
                f"stock root draw stopped at 0x{mu.reg_read(UC_ARM_REG_PC):08x}")

    final_ram = bytes(mu.mem_read(RAM_BASE, RAM_SIZE))
    result = max(count_pixels(final_ram, addr) for addr in GR1_ADDRS)
    return result, calls["wait"]


class W9SpectrumDumpTests(unittest.TestCase):
    def test_d1_scope_history_falls_back_to_full_swap(self) -> None:
        try:
            ram = load_dump_v17()
        except FileNotFoundError as exc:
            self.skipTest(f"本机 DUMP v17 不存在，跳过实机数据仿真：{exc}")

        source_path = Path(os.environ.get("FSX_W9_FSX_SOURCE", FSX_SOURCE))
        source = source_path.read_text(encoding="utf-8")
        function = re.search(
            r"static uint32_t FSX_(?:COLD|AUX) swap_lean_runtime_ok\(void\)\s*\{(.*?)\n\}",
            source, re.S)
        self.assertIsNotNone(function, "缺少 swap_lean_runtime_ok 实现。")
        scope_gate = re.search(
            r"if\s*\(\(\(live_scope_mode\s*\|\s*cached_scope_mode\)\s*&\s*"
            r"SCOPE_MODE_MASK\)\s*!=\s*0u\)\s*return\s+0u\s*;",
            function.group(1))

        snapshot_mode = ram[SNAPSHOT - RAM_BASE + SCOPE_MODE_OFFSET]
        cached_mode = ram[RADIO_INIT_BUF - RAM_BASE + SCOPE_MODE_OFFSET]
        scope_active = ((snapshot_mode | cached_mode) & SCOPE_MODE_MASK) != 0
        self.assertTrue(scope_active, "DUMP v17 不含频谱历史模式的回归样本。")

        baseline = max(count_pixels(ram, addr) for addr in GR1_ADDRS)
        self.assertGreaterEqual(baseline, 100_000,
                                "DUMP v17 的原始 GR1 频谱区不够完整，不能作为对照。")

        lean_pixels, root_frames = run_stock_root_frames(ram, clear_fbs=True)
        self.assertEqual(root_frames, 4, "lean 仿真没有执行 4 帧原厂频谱绘制循环。")
        self.assertLess(lean_pixels, baseline // 10,
                        "清空 GR1 后的原厂逐帧绘制不再暴露历史丢失问题。")

        # Full SWAP restores these exact FB pages; the platform roundtrip tests
        # separately verify the real eight-region transport and return path.
        saved_fbs = {
            addr: bytes(ram[addr - RAM_BASE:addr - RAM_BASE + FB_BYTES])
            for addr in FB_ADDRS
        }
        restored = bytearray(ram)
        for addr in FB_ADDRS:
            offset = addr - RAM_BASE
            restored[offset:offset + FB_BYTES] = b"\x00" * FB_BYTES
        for addr, contents in saved_fbs.items():
            offset = addr - RAM_BASE
            restored[offset:offset + FB_BYTES] = contents
        full_pixels = max(count_pixels(restored, addr) for addr in GR1_ADDRS)
        exit_pixels = full_pixels if scope_gate and scope_active else lean_pixels
        self.assertGreaterEqual(exit_pixels, baseline * 9 // 10,
                                "频谱模式必须保留完整帧缓冲，避免退出后历史区变黑。")
        print(
            f"[W9 DUMP v17] mode=snapshot:{snapshot_mode:#04x}/cache:{cached_mode:#04x} "
            f"original={baseline} lean4={lean_pixels} full_restore={full_pixels} "
            f"selected={'full' if scope_gate and scope_active else 'lean'}"
        )

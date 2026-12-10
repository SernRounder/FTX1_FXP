#!/usr/bin/env python3
"""Local DUMP v17 regression for scope-history framebuffer preservation."""
from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM
from unicorn.arm_const import *

# 实机 RAM 转储不随仓库发布；正式管线通过 FSX_W9_DUMP_V17_DIR 提供 v17，stock 默认取同级的 "DUMP stock"，也可用 FSX_W9_DUMP_STOCK_DIR 指定。
DUMP_DIR = Path(os.environ.get("FSX_W9_DUMP_V17_DIR", "")) if os.environ.get("FSX_W9_DUMP_V17_DIR") else Path("/nonexistent-dump-v17")
DUMP_STOCK_DIR = (Path(os.environ["FSX_W9_DUMP_STOCK_DIR"]) if os.environ.get("FSX_W9_DUMP_STOCK_DIR")
                  else DUMP_DIR.parent / "DUMP stock")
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
PANEL_BAND_Y0 = 146
PANEL_BAND_Y1 = 215
PANEL_BAND_OFFSET = PANEL_BAND_Y0 * 1600
PANEL_BAND_BYTES = (PANEL_BAND_Y1 - PANEL_BAND_Y0) * 1600
SCOPE_BAND_Y0 = 215
SCOPE_BAND_Y1 = 421
SCOPE_BAND_OFFSET = SCOPE_BAND_Y0 * 1600
SCOPE_BAND_BYTES = (SCOPE_BAND_Y1 - SCOPE_BAND_Y0) * 1600
SCOPE_BAND_EXT_BYTES = (SCOPE_BAND_Y1 - PANEL_BAND_Y0) * 1600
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


def load_dump(dump_dir: Path) -> bytearray:
    if not dump_dir.is_dir():
        raise FileNotFoundError(dump_dir)
    ram = bytearray(RAM_SIZE)
    for addr, name in DUMP_SEGMENTS:
        path = dump_dir / name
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


def run_stock_root_frames(
    ram_image: bytes | bytearray,
    clear_fbs: bool,
    frames: int = 4,
    mode_fields: tuple[int, int, int, int, int] | None = None,
    after_frame: object | None = None,
    scope_mode: int | None = None,
) -> tuple[bytes, int, list[int]]:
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
    if mode_fields is not None:
        snap1, snap3, guard6, guard7, guard_e = mode_fields
        radio_page[1], radio_page[3] = snap1, snap3
        mu.mem_write(UI_SCREEN_GUARD + 6, bytes((guard6,)))
        mu.mem_write(UI_SCREEN_GUARD + 7, bytes((guard7,)))
        mu.mem_write(UI_SCREEN_GUARD + 0xE, bytes((guard_e,)))
    if scope_mode is not None:
        radio_page[SCOPE_MODE_OFFSET] = scope_mode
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
    frame_activity: list[int] = []
    previous_wait_count = 0
    for frame_no in range(1, frames + 1):
        mu.emu_start(ROOT_DRAW_START, ROOT_SLEEP_RETURN, count=60_000_000)
        if mu.reg_read(UC_ARM_REG_PC) != ROOT_SLEEP_RETURN:
            raise AssertionError(
                f"stock root draw stopped at 0x{mu.reg_read(UC_ARM_REG_PC):08x}")
        frame_activity.append(calls["wait"] - previous_wait_count)
        previous_wait_count = calls["wait"]
        if after_frame is not None:
            after_frame(mu, frame_no)

    final_ram = bytes(mu.mem_read(RAM_BASE, RAM_SIZE))
    return final_ram, calls["wait"], frame_activity


class W9SpectrumDumpTests(unittest.TestCase):
    def test_d1_scope_history_band_restore_for_stock_and_v17(self) -> None:
        sources: list[tuple[str, Path]] = [("v17", DUMP_DIR), ("stock", DUMP_STOCK_DIR)]
        modes = (
            ("spectrum_waterfall", (0x00, 0x12, 0x00, 0x12, 0x00)),
            ("waterfall_3dss_state", (0x60, 0x12, 0x00, 0x12, 0x03)),
            ("waterfall_guard_y7", (0x00, 0x50, 0x00, 0x50, 0x00)),
            ("spectrum_guard_y6", (0x08, 0x12, 0x01, 0x12, 0x00)),
            ("plain_lean_page", (0x00, 0x00, 0x00, 0x00, 0x00)),
        )
        missing: list[str] = []
        summaries: list[str] = []
        for label, dump_dir in sources:
            try:
                ram = load_dump(dump_dir)
            except FileNotFoundError as exc:
                if label == "v17":
                    self.skipTest(f"官方管线未提供 DUMP v17：{exc}")
                missing.append(str(exc))
                continue

            snapshot_opcode = ram[SNAPSHOT - RAM_BASE]
            self.assertEqual(snapshot_opcode, 0x43,
                             f"{label} raw DUMP must identify its modal GR2 overlay page.")
            original_gr2_front = bytes(ram[FB_ADDRS[0] - RAM_BASE:
                                           FB_ADDRS[0] - RAM_BASE + FB_BYTES])
            original_gr2_back = bytes(ram[FB_ADDRS[3] - RAM_BASE:
                                          FB_ADDRS[3] - RAM_BASE + FB_BYTES])
            self.assertEqual(original_gr2_front, original_gr2_back,
                             f"{label} DUMP GR2 front/back overlays must match at entry.")
            gr2_overlay_pixels = sum(
                original_gr2_front[i] != 0 or original_gr2_front[i + 1] != 0
                for i in range(0, len(original_gr2_front), 2)
            )
            self.assertGreaterEqual(gr2_overlay_pixels, 300_000,
                                    f"{label} DUMP overlay is too small to exercise GR2 fallback.")

            band_offset = PANEL_BAND_OFFSET
            band_size = SCOPE_BAND_EXT_BYTES
            scope_offset = SCOPE_BAND_OFFSET
            scope_size = SCOPE_BAND_BYTES
            top_offset = 30 * 1600
            top_size = (215 - 30) * 1600
            bottom_offset = 421 * 1600
            bottom_size = (480 - 421) * 1600
            fb1 = GR1_ADDRS[0] - RAM_BASE
            fb4 = GR1_ADDRS[1] - RAM_BASE
            fb2 = FB_ADDRS[2] - RAM_BASE
            original_gr1_top = bytes(ram[fb1:fb1 + PANEL_BAND_OFFSET])
            original_gr1_bottom = bytes(ram[fb1 + bottom_offset:fb1 + bottom_offset + bottom_size])
            gr1_top_original_nonzero = sum(
                original_gr1_top[i] != 0 or original_gr1_top[i + 1] != 0
                for i in range(0, len(original_gr1_top), 2)
            )
            gr1_bottom_original_nonzero = sum(
                original_gr1_bottom[i] != 0 or original_gr1_bottom[i + 1] != 0
                for i in range(0, len(original_gr1_bottom), 2)
            )
            original_band = bytes(ram[fb1 + band_offset:fb1 + band_offset + band_size])
            original_panel_band = original_band[:PANEL_BAND_BYTES]
            original_fb2_band = bytes(ram[fb2 + scope_offset:fb2 + scope_offset + scope_size])
            original_fb2_top = bytes(ram[fb2 + top_offset:fb2 + top_offset + top_size])
            original_fb2_bottom = bytes(ram[fb2 + bottom_offset:fb2 + bottom_offset + bottom_size])
            self.assertEqual(original_band,
                             bytes(ram[fb4 + band_offset:fb4 + band_offset + band_size]),
                             f"{label} 的 GR1 前后景频谱行带基线应一致。")
            panel_original_nonzero = sum(
                original_panel_band[i] != 0 or original_panel_band[i + 1] != 0
                for i in range(0, len(original_panel_band), 2)
            )
            self.assertGreaterEqual(panel_original_nonzero, 1000,
                                    f"{label} 的 ATT/IPO/DNF/AGC 功能面板基线不足。")
            fb2_original_nonzero = sum(
                original_fb2_band[i] != 0 or original_fb2_band[i + 1] != 0
                for i in range(0, len(original_fb2_band), 2)
            )
            self.assertGreaterEqual(fb2_original_nonzero, 10_000,
                                    f"{label} 的 FB2 频谱网格基线不足，不能作为对照。")
            fb2_top_original_nonzero = sum(
                original_fb2_top[i] != 0 or original_fb2_top[i + 1] != 0
                for i in range(0, len(original_fb2_top), 2)
            )
            fb2_bottom_original_nonzero = sum(
                original_fb2_bottom[i] != 0 or original_fb2_bottom[i + 1] != 0
                for i in range(0, len(original_fb2_bottom), 2)
            )
            original_nonzero = sum(
                original_band[i] != 0 or original_band[i + 1] != 0
                for i in range(0, len(original_band), 2)
            )
            self.assertGreaterEqual(original_nonzero, 100_000,
                                    f"{label} 的原始 GR1 频谱行带不够完整，不能作为对照。")
            source_band = original_band
            first_frame_capture: list[tuple[bytes, bytes]] = []
            first_frame_fb2: list[bytes] = []
            fb2_pre_restore_pixels: list[int] = []
            fb2_other_pre_restore_pixels: list[tuple[int, int]] = []
            gr1_other_pre_restore_pixels: list[tuple[int, int]] = []

            for mode_name, fields in modes:
                # Start each case from the untouched DUMP, then model the lean
                # exit's framebuffer clear and first completed stock root frame.
                first_frame_capture.clear()
                first_frame_fb2.clear()
                scope_mode = mode_name != "plain_lean_page"
                restored_once = False
                post_frame_bands: list[tuple[bytes, bytes]] = []
                panel_pre_restore_pixels: list[int] = []

                def restore_after_first_frame(mu: Uc, frame_no: int) -> None:
                    nonlocal restored_once
                    if frame_no == 1:
                        pre_restore = bytes(mu.mem_read(FB_ADDRS[2] + scope_offset,
                                                        scope_size))
                        fb2_pre_restore_pixels.append(sum(
                            pre_restore[i] != 0 or pre_restore[i + 1] != 0
                            for i in range(0, len(pre_restore), 2)
                        ))
                        panel_pre = bytes(mu.mem_read(GR1_ADDRS[0] + PANEL_BAND_OFFSET,
                                                      PANEL_BAND_BYTES))
                        panel_pre_restore_pixels.append(sum(
                            panel_pre[i] != 0 or panel_pre[i + 1] != 0
                            for i in range(0, len(panel_pre), 2)
                        ))
                        gr1_top_pre = bytes(mu.mem_read(GR1_ADDRS[0], PANEL_BAND_OFFSET))
                        gr1_bottom_pre = bytes(mu.mem_read(
                            GR1_ADDRS[0] + bottom_offset, bottom_size))
                        gr1_other_pre_restore_pixels.append((
                            sum(gr1_top_pre[i] != 0 or gr1_top_pre[i + 1] != 0
                                for i in range(0, len(gr1_top_pre), 2)),
                            sum(gr1_bottom_pre[i] != 0 or gr1_bottom_pre[i + 1] != 0
                                for i in range(0, len(gr1_bottom_pre), 2)),
                        ))
                        top_pre_restore = bytes(mu.mem_read(FB_ADDRS[2] + top_offset,
                                                           top_size))
                        bottom_pre_restore = bytes(mu.mem_read(FB_ADDRS[2] + bottom_offset,
                                                              bottom_size))
                        fb2_other_pre_restore_pixels.append((
                            sum(top_pre_restore[i] != 0 or top_pre_restore[i + 1] != 0
                                for i in range(0, len(top_pre_restore), 2)),
                            sum(bottom_pre_restore[i] != 0 or bottom_pre_restore[i + 1] != 0
                                for i in range(0, len(bottom_pre_restore), 2)),
                        ))
                        if scope_mode:
                            mu.mem_write(FB_ADDRS[2] + scope_offset, original_fb2_band)
                            first_frame_fb2[:] = [bytes(mu.mem_read(
                                FB_ADDRS[2] + scope_offset, scope_size))]
                        for addr in GR1_ADDRS:
                            mu.mem_write(addr + band_offset, source_band)
                        first_frame_capture[:] = [
                            bytes(mu.mem_read(addr + band_offset, band_size)) for addr in GR1_ADDRS
                        ]
                        restored_once = True
                    post_frame_bands.append(tuple(
                        bytes(mu.mem_read(addr + band_offset, band_size)) for addr in GR1_ADDRS
                    ))

                final_ram, wait_count, frame_activity = run_stock_root_frames(
                    ram, clear_fbs=True, frames=4, mode_fields=fields,
                    after_frame=restore_after_first_frame,
                    scope_mode=0x40 if scope_mode else 0x00)
                self.assertTrue(restored_once, f"{label}/{mode_name}: first-frame restore callback did not run.")
                self.assertEqual(panel_pre_restore_pixels[-1], 0,
                                 f"{label}/{mode_name}: stock root must leave GR1 panel rows blank before deferred restoration.")
                if scope_mode:
                    self.assertLessEqual(
                        fb2_pre_restore_pixels[-1] * 100, fb2_original_nonzero,
                        f"{label}/{mode_name}: the v3.1.5c exit flow unexpectedly rebuilt the FB2 spectrum grid.")
                    self.assertEqual(first_frame_fb2, [original_fb2_band],
                                     f"{label}/{mode_name}: the exact FB2 grid band must be restored after frame 1.")
                else:
                    self.assertEqual(first_frame_fb2, [],
                                     f"{label}/{mode_name}: plain lean must not restore scope-only FB2 grid rows.")
                self.assertEqual(first_frame_capture, [source_band, source_band],
                                 f"{label}/{mode_name}: exact extended band was not restored to both GR1 buffers.")
                self.assertEqual(wait_count, 4,
                                 f"{label}/{mode_name}: stock renderer did not complete 4 frame waits.")
                self.assertEqual(len(frame_activity), 4)
                for gr2_addr in (FB_ADDRS[0], FB_ADDRS[3]):
                    gr2_offset = gr2_addr - RAM_BASE
                    self.assertEqual(final_ram[gr2_offset:gr2_offset + FB_BYTES],
                                     b"\x00" * FB_BYTES,
                                     f"{label}/{mode_name}: normal-page lean must not restore the DUMP's GR2 overlay.")
                for frame_no, activity in enumerate(frame_activity[1:], start=2):
                    self.assertEqual(activity, 1,
                                     f"{label}/{mode_name}: stock root did not complete frame {frame_no}.")
                for frame_no, frame_bands in enumerate(post_frame_bands[1:], start=2):
                    for buffer_no, frame_band in enumerate(frame_bands):
                        exact_after_frame = sum(
                            (source_band[i] != 0 or source_band[i + 1] != 0)
                            if frame_band[i:i + 2] == source_band[i:i + 2] else False
                            for i in range(0, len(source_band), 2)
                        )
                        self.assertGreaterEqual(
                            exact_after_frame * 100, original_nonzero * 99,
                            f"{label}/{mode_name}: frame {frame_no} changed >1% of the original "
                            f"spectrum pixels in GR1 buffer {GR1_ADDRS[buffer_no]:#x}.")
                guard_values = (
                    final_ram[UI_SCREEN_GUARD - RAM_BASE + 6],
                    final_ram[UI_SCREEN_GUARD - RAM_BASE + 7],
                    final_ram[UI_SCREEN_GUARD - RAM_BASE + 0xE],
                )
                self.assertEqual(guard_values, (fields[2], fields[3], fields[4]))

                for addr in GR1_ADDRS:
                    offset = addr - RAM_BASE + band_offset
                    final_band = final_ram[offset:offset + band_size]
                    exact_pixels = sum(
                        source_band[i] != 0 or source_band[i + 1] != 0
                        if final_band[i:i + 2] == source_band[i:i + 2] else False
                        for i in range(0, len(source_band), 2)
                    )
                    self.assertGreaterEqual(exact_pixels * 100, original_nonzero * 99,
                                            f"{label}/{mode_name}: >1% of original spectrum pixels changed after continuation.")
                if scope_mode:
                    final_fb2_band = final_ram[fb2 + scope_offset:fb2 + scope_offset + scope_size]
                    fb2_exact_pixels = sum(
                        (original_fb2_band[i] != 0 or original_fb2_band[i + 1] != 0)
                        if final_fb2_band[i:i + 2] == original_fb2_band[i:i + 2] else False
                        for i in range(0, len(original_fb2_band), 2)
                    )
                    self.assertGreaterEqual(
                        fb2_exact_pixels * 100, fb2_original_nonzero * 99,
                        f"{label}/{mode_name}: >1% of original FB2 spectrum-grid pixels changed after continuation.")
                    fb2_summary = f"{fb2_pre_restore_pixels[-1]}->{fb2_exact_pixels}/{fb2_original_nonzero}"
                else:
                    fb2_summary = "not-restored"

                summaries.append(f"{label}/{mode_name}:guard={guard_values!r} "
                                 f"GR1_top={gr1_other_pre_restore_pixels[-1][0]}/"
                                 f"{gr1_top_original_nonzero} "
                                 f"panel={panel_pre_restore_pixels[-1]}/{panel_original_nonzero} "
                                 f"scope_band={original_nonzero} "
                                 f"GR1_bottom={gr1_other_pre_restore_pixels[-1][1]}/"
                                 f"{gr1_bottom_original_nonzero} "
                                 f"FB2_grid={fb2_summary} "
                                 f"FB2_other={fb2_other_pre_restore_pixels[-1][0]}/"
                                 f"{fb2_top_original_nonzero},"
                                 f"{fb2_other_pre_restore_pixels[-1][1]}/"
                                 f"{fb2_bottom_original_nonzero} GR2_overlay={gr2_overlay_pixels}")

        self.assertFalse(missing, "DUMP stock is required alongside DUMP v17: " + "; ".join(missing))
        print("[W11 DUMP spectrum band] " + " | ".join(summaries), flush=True)

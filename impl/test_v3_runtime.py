#!/usr/bin/env python3
"""Focused Unicorn checks for the fixed-address v3 module entry and task barrier."""
from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import unittest
import zlib
from pathlib import Path

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM, Uc
from unicorn.arm_const import (
    UC_ARM_REG_C1_C0_2, UC_ARM_REG_CPSR, UC_ARM_REG_FPEXC, UC_ARM_REG_LR,
    UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_SP,
    UC_CPU_ARM_CORTEX_A9,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get("FSX_TEST_OUT", str(ROOT / "out"))).resolve()
sys.path.insert(0, str(ROOT / "apps"))
import fsx_v3_pack as pack  # noqa: E402
sys.path.insert(0, str(ROOT / "impl"))
from test_fsx_r9 import R9Machine  # noqa: E402
from v3_test_support import install_v3_rom_stubs  # noqa: E402

SFL_MODULE = OUT / "SD" / "FTX-1" / "APP" / "UI" / "FSX.ftx1sys"
APP_ADDR = pack.APP_LOAD_ADDR
MODULE_ADDR = int(os.environ.get("FSX_V3_TEST_MODULE_ADDR",
                                  hex(pack.MODULE_LOAD_ADDR)), 0)
MODULE_SLOT_BYTES = int(os.environ.get("FSX_V3_TEST_MODULE_SLOT_BYTES",
                                       hex(pack.MODULE_SLOT_BYTES)), 0)
SENTINEL = 0x60000004
CANVAS_ADDR = 0x607ED340
CANVAS_BYTES = 800 * 480 * 2
HOST_ADDR = 0x609F0000
LEGACY_ADDR = 0x609F0100
HEADER_ADDR = 0x609F0200
TASK_IDS_ADDR = 0x609F0300
STACK_TOP = 0x609F7000

CB_UPTIME = 0x60401000
CB_REBOOT = 0x60401004
CB_MEM_REGIONS = 0x60401008
CB_CANVAS = 0x6040100C
CB_PRESENT = 0x60401010
CB_TOUCH = 0x60401014
CB_BACK = 0x60401018
CB_NOOP = 0x6040101C
CB_SCREENSHOT = 0x60401020
CB_BACKBUFFER = 0x60401024
CB_ALLOC = 0x60401028
LEASE_BASE = 0x60980000
LEASE_SIZE = 0x00010000
LEGACY_API_BYTES = 200
LEGACY_EXIT_REBOOT = 56
LEGACY_UPTIME_TICKS = 108
LEGACY_MEM_REGIONS = 196

class V3RuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.module = SFL_MODULE.read_bytes()
        cls.module_meta = pack.inspect_module(SFL_MODULE)

    def _machine(self, app_code: bytes, app_bss: int = 0, entry_offset: int = 1,
                 *, with_rom: bool = False,
                 required_caps: int = 0, demo_callbacks: bool = False,
                 complete_task_on_delay: bool = False,
                 trusted_diagnostic: bool = False) -> tuple[Uc, list[int]]:
        mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A9)
        mu.mem_map(0x60400000, 0x00600000)
        mu.mem_map(0x60000000, 0x00400000)

        module_image = self.module[pack.MODULE_HEADER_BYTES:]
        mu.mem_write(MODULE_ADDR, module_image)
        mu.mem_write(MODULE_ADDR + len(module_image), b"\0" * self.module_meta["bss_size"])
        mu.mem_write(APP_ADDR, app_code)
        if app_bss:
            mu.mem_write(APP_ADDR + len(app_code), b"\0" * app_bss)

        legacy = bytearray(LEGACY_API_BYTES)
        struct.pack_into("<I", legacy, LEGACY_EXIT_REBOOT, CB_REBOOT)
        struct.pack_into("<I", legacy, LEGACY_UPTIME_TICKS, CB_UPTIME)
        struct.pack_into("<I", legacy, LEGACY_MEM_REGIONS, CB_MEM_REGIONS)
        if demo_callbacks:
            for offset, address in (
                (12, CB_BACKBUFFER), (16, CB_NOOP), (20, CB_NOOP), (24, CB_NOOP),
                (28, CB_TOUCH), (32, CB_NOOP), (36, CB_NOOP), (40, CB_NOOP),
                (44, CB_ALLOC), (48, CB_NOOP), (52, CB_NOOP), (56, CB_REBOOT),
                (60, CB_CANVAS), (64, CB_NOOP), (68, CB_NOOP), (72, CB_NOOP),
                (76, CB_NOOP), (80, CB_NOOP), (84, CB_NOOP), (88, CB_NOOP),
                (92, CB_NOOP), (96, CB_NOOP), (100, CB_NOOP), (104, CB_NOOP),
                (108, CB_UPTIME), (112, CB_NOOP), (116, CB_NOOP), (188, CB_BACK),
            ):
                struct.pack_into("<I", legacy, offset, address)
            # Keep the stage-1 FS capability advertised by CAPS_STAGE1. The
            # fixture only needs valid service pointers here; empty-storage
            # stubs return zero/NULL to any optional probe performed by apps.
            for offset in range(128, 164, 4):
                struct.pack_into("<I", legacy, offset, CB_NOOP)
        mu.mem_write(LEGACY_ADDR, bytes(legacy))
        app_entry_offset = entry_offset & ~1
        app_flags = 2 | (1 if (entry_offset & 1) else 0) | (4 if trusted_diagnostic else 0)
        app_header = pack.build_app_header(
            icon_offset=0, icon_size=0, code_offset=pack.APP_HEADER_BYTES,
            code_size=len(app_code), bss_size=app_bss,
            file_size=pack.APP_HEADER_BYTES + len(app_code),
            entry_offset=app_entry_offset, flags=app_flags,
            capabilities=required_caps, min_platform=pack.PLATFORM_VERSION,
            language_bitmap=pack.LANG_BOTH, name_zh="测试应用", name_en="Test App",
            summary_zh="运行时夹具", summary_en="Runtime fixture",
            payload_crc=zlib.crc32(app_code) & 0xFFFFFFFF,
        )
        mu.mem_write(HEADER_ADDR, app_header)
        mu.mem_write(TASK_IDS_ADDR, b"\0" * 20)

        flag_ids_addr = 0x609F0400
        sync_sem_ids_addr = 0x609F0420
        flag_generations_addr = 0x609F0440
        sync_sem_generations_addr = 0x609F0460
        for address in (flag_ids_addr, sync_sem_ids_addr,
                        flag_generations_addr, sync_sem_generations_addr):
            mu.mem_write(address, b"\0" * 32)
        host = struct.pack(
            "<24I", 96, pack.ABI_VERSION, pack.CAPS_STAGE1, 0, pack.LANG_ZH,
            len(app_code) + app_bss, LEGACY_ADDR, HEADER_ADDR, TASK_IDS_ADDR,
            CB_PRESENT if demo_callbacks else 0,
            CB_SCREENSHOT if demo_callbacks else 0,
            0, TASK_IDS_ADDR + 16, 0, 0,
            flag_ids_addr, sync_sem_ids_addr,
            0, 0, 0, 0, 0, 0, 0,
        )
        mu.mem_write(HOST_ADDR, host)
        mu.mem_write(STACK_TOP, struct.pack("<I", pack.LANG_ZH))

        callback_state = [0, 0, 0, 0, 0, 0, LEASE_BASE, 0]

        def ret(uc, address: int, _size: int, _ud) -> None:
            value = 0
            if address == CB_UPTIME:
                callback_state[0] += 1
                value = callback_state[0]
            elif address == CB_REBOOT:
                callback_state[1] += 1
            elif address == CB_MEM_REGIONS:
                out = uc.reg_read(UC_ARM_REG_R0)
                maximum = uc.reg_read(UC_ARM_REG_R1)
                if maximum:
                    uc.mem_write(out, struct.pack("<3I", LEASE_BASE, LEASE_SIZE, 11) +
                                 struct.pack("<3I", 0x600BB800, 0x000BB800, 19))
                    value = 2
                else:
                    value = 0
            elif address == CB_CANVAS:
                value = CANVAS_ADDR
            elif address == CB_PRESENT:
                callback_state[2] += 1
            elif address == CB_ALLOC:
                size = uc.reg_read(UC_ARM_REG_R0)
                align = max(4, uc.reg_read(UC_ARM_REG_R1))
                base = (callback_state[6] + align - 1) & ~(align - 1)
                callback_state[6] = base + size + 16
                value = base
            elif address == CB_TOUCH:
                if demo_callbacks:
                    x_ptr = uc.reg_read(UC_ARM_REG_R0)
                    y_ptr = uc.reg_read(UC_ARM_REG_R1)
                    uc.mem_write(x_ptr, struct.pack("<i", 10))
                    uc.mem_write(y_ptr, struct.pack("<i", 400))
                    value = 1
            elif address == CB_BACK:
                callback_state[7] += 1
                value = 1 if (demo_callbacks and callback_state[7] >= 2) else 0
            elif address == CB_BACKBUFFER:
                value = 0x60000000
            elif address == CB_NOOP:
                callback_state[5] += 1
            uc.reg_write(UC_ARM_REG_R0, value & 0xFFFFFFFF)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        callback_addrs = [
            CB_UPTIME, CB_REBOOT, CB_MEM_REGIONS, CB_CANVAS, CB_PRESENT,
            CB_TOUCH, CB_BACK, CB_NOOP, CB_SCREENSHOT, CB_BACKBUFFER, CB_ALLOC,
        ]
        for address in callback_addrs:
            mu.hook_add(UC_HOOK_CODE, ret, begin=address, end=address)

        if with_rom:
            install_v3_rom_stubs(
                mu, root=ROOT, complete_task_on_delay=complete_task_on_delay)

        app_entry = APP_ADDR + entry_offset
        mu.reg_write(UC_ARM_REG_CPSR, 0x3F)  # SYS mode, Thumb state; CP15 access is enabled.
        mu.reg_write(UC_ARM_REG_SP, STACK_TOP)
        mu.reg_write(UC_ARM_REG_LR, SENTINEL | 1)
        mu.reg_write(UC_ARM_REG_R0, HOST_ADDR)
        mu.reg_write(UC_ARM_REG_R1, app_entry)
        mu.reg_write(UC_ARM_REG_R2, required_caps)
        mu.reg_write(UC_ARM_REG_R3, 0)
        return mu, callback_state

    def _run_module(self, mu: Uc, *, language: int = pack.LANG_ZH) -> int:
        mu.mem_write(STACK_TOP, struct.pack("<I", language))
        entry = MODULE_ADDR + int(self.module_meta["entry_offset"])
        mu.emu_start(entry | 1, SENTINEL, count=10_000_000)
        self.assertEqual(mu.reg_read(UC_ARM_REG_PC), SENTINEL)
        return mu.reg_read(UC_ARM_REG_R0)

    def test_module_calls_app_and_returns_result(self) -> None:
        # Thumb: movs r0, #42; bx lr.
        mu, _state = self._machine(bytes.fromhex("2a207047"))
        self.assertEqual(self._run_module(mu), 42)

    def test_module_rejects_unavailable_task_capability_before_app(self) -> None:
        # The mapped ROM has no matching NORTi signatures, so task capability is withheld.
        mu, _state = self._machine(
            bytes.fromhex("2a207047"), required_caps=pack.CAP_RTOS_TASKS,
        )
        self.assertEqual(self._run_module(mu), 0xFFFFFFFE)  # FSX_V3_E_UNSUPPORTED

        # A structurally loaded app must still be rejected if its header CRC is corrupt.
        bad_header_mu, _state = self._machine(bytes.fromhex("2a207047"))
        header = bytearray(bad_header_mu.mem_read(HEADER_ADDR, pack.APP_HEADER_BYTES))
        header[64] ^= 1
        bad_header_mu.mem_write(HEADER_ADDR, bytes(header))
        self.assertEqual(self._run_module(bad_header_mu), 0xFFFFFFFF)  # FSX_V3_E_INVALID

    def test_static_b0_task_stack_and_live_timeout_fallback(self) -> None:
        tmp = ROOT / "tmp" / "v3-runtime"
        tmp.mkdir(parents=True, exist_ok=True)
        source = tmp / "task_probe.c"
        obj = tmp / "task_probe.o"
        elf = tmp / "task_probe.elf"
        source.write_text(
            '#include "fsx_v3_api.h"\n'
            'static void worker(void *arg) { (void)arg; }\n'
            'static uint8_t worker_stack[4096] __attribute__((aligned(8)));\n'
            'int app_main(const fsx_v3_ctx *k) {\n'
            '  fsx_v3_task_t task = 0;\n'
            '  return k->rtos.task_create(worker, 0, worker_stack, sizeof(worker_stack), 8, "probe", &task);\n'
            '}\n', encoding="ascii")
        subprocess.run([
            "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
            "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os", "-ffreestanding",
            "-fno-builtin", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
            "-I", str(ROOT / "apps"), "-c", str(source), "-o", str(obj),
        ], check=True, capture_output=True, text=True)
        subprocess.run([
            "ld.lld", "-T", str(ROOT / "impl" / "demo_v3.ld"), "--gc-sections",
            "--no-undefined", str(obj), "-o", str(elf),
        ], check=True, capture_output=True, text=True)
        code, _load, entry_offset, bss_size, thumb = pack.extract_flat_elf(
            elf, "__v3_app_start", "__v3_app_load_end", "__v3_bss_start",
            "__v3_bss_end", "app_main", (".text", ".rodata", ".data"),
        )
        mu, callback_state = self._machine(
            code, bss_size, entry_offset | int(thumb), with_rom=True,
            required_caps=pack.CAP_RTOS_TASKS,
        )
        result = self._run_module(mu)
        self.assertEqual(result, 0)
        self.assertEqual(callback_state[1], 1, "A live task must force the reboot fallback.")
        self.assertEqual(struct.unpack("<4i", mu.mem_read(TASK_IDS_ADDR, 16)), (17, 0, 0, 0))

    def test_packaged_demo3_runs_presents_and_returns_on_back(self) -> None:
        app_path = ROOT / "out" / "SD" / "FTX-1" / "APP" / "DEMO3.ftx1app"
        data = app_path.read_bytes()
        code_offset = struct.unpack_from("<I", data, 36)[0]
        code_size = struct.unpack_from("<I", data, 40)[0]
        bss_size = struct.unpack_from("<I", data, 44)[0]
        entry_offset = struct.unpack_from("<I", data, 32)[0]
        flags = struct.unpack_from("<I", data, 12)[0]
        required_caps = struct.unpack_from("<I", data, 16)[0]
        self.assertEqual(data[:4], b"FXV3")
        mu, callback_state = self._machine(
            data[code_offset:code_offset + code_size], bss_size,
            entry_offset | (flags & 1), with_rom=True,
            required_caps=required_caps, demo_callbacks=True,
            complete_task_on_delay=True,
        )
        self.assertEqual(self._run_module(mu), 0)
        self.assertGreater(callback_state[2], 0, "DEMO3 must present its bilingual UI.")
        self.assertEqual(callback_state[1], 0, "Cooperative task exit must join without reboot.")
        self.assertEqual(struct.unpack("<4i", mu.mem_read(TASK_IDS_ADDR, 16)), (17, 0, 0, 0))

    def _assert_migrated_app_lifecycle(self, name: str) -> None:
        app_dir = ROOT / "out" / "SD" / "FTX-1" / "APP"
        package_path = app_dir / f"{name}.ftx1app"
        if name == "PROBE":
            package_path = ROOT / "out" / "probe" / "PROBE.ftx1app"
        data = package_path.read_bytes()
        self.assertEqual(data[:4], b"FXV3", f"{name} must be packaged as v3")
        code_offset = struct.unpack_from("<I", data, 36)[0]
        code_size = struct.unpack_from("<I", data, 40)[0]
        bss_size = struct.unpack_from("<I", data, 44)[0]
        entry_offset = struct.unpack_from("<I", data, 32)[0]
        flags = struct.unpack_from("<I", data, 12)[0]
        caps = struct.unpack_from("<I", data, 16)[0]
        code = data[code_offset:code_offset + code_size]
        if name in ("DEMO", "CUBE3D", "TOUCHCAL", "VFPBENCH"):
            self.assertLess(len(code) + bss_size, CANVAS_ADDR - APP_ADDR,
                            f"{name} must leave the B0 canvas disjoint from its image")
        mu, state = self._machine(code, bss_size, entry_offset | (flags & 1),
                                  with_rom=True, demo_callbacks=True,
                                  complete_task_on_delay=True,
                                  required_caps=caps,
                                  trusted_diagnostic=bool(flags & 4))
        if name == "PROBE":
            mu.reg_write(UC_ARM_REG_C1_C0_2, 0x00F00000)
            mu.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        self.assertEqual(self._run_module(mu), 0, f"{name} must return cleanly")
        self.assertGreater(state[2], 0, f"{name} must present a rendered frame")
        if name == "PROBE":
            self.assertTrue(flags & 4, "PROBE must be marked as trusted diagnostic")
        self.assertGreater(state[5], 0, f"{name} must call drawing services")

    def test_migrated_apps_present_draw_and_return_on_back(self) -> None:
        """Keep a compact matrix assertion in addition to per-app regressions."""
        for name in ("DEMO", "CUBE3D", "TOUCHCAL", "VFPBENCH", "FREQHUD",
                     "SYSINFO", "AUDIOCAP", "DMRDIAG", "PROBE"):
            with self.subTest(app=name):
                self._assert_migrated_app_lifecycle(name)

    def test_demo_v3_runtime_lifecycle(self) -> None: self._assert_migrated_app_lifecycle("DEMO")
    def test_cube3d_v3_runtime_lifecycle(self) -> None: self._assert_migrated_app_lifecycle("CUBE3D")
    def test_touchcal_v3_runtime_lifecycle(self) -> None: self._assert_migrated_app_lifecycle("TOUCHCAL")
    def test_vfpbench_v3_runtime_lifecycle(self) -> None: self._assert_migrated_app_lifecycle("VFPBENCH")
    def test_freqhud_v3_runtime_lifecycle(self) -> None: self._assert_migrated_app_lifecycle("FREQHUD")
    def test_sysinfo_v3_runtime_lifecycle(self) -> None: self._assert_migrated_app_lifecycle("SYSINFO")
    def test_audiocap_v3_runtime_lifecycle(self) -> None: self._assert_migrated_app_lifecycle("AUDIOCAP")
    def test_dmrdiag_v3_runtime_lifecycle(self) -> None: self._assert_migrated_app_lifecycle("DMRDIAG")
    def test_probe_v3_runtime_lifecycle(self) -> None: self._assert_migrated_app_lifecycle("PROBE")

    def test_trusted_diagnostic_flag_is_explicit_context_metadata(self) -> None:
        tmp = ROOT / "tmp" / "v3-runtime"
        tmp.mkdir(parents=True, exist_ok=True)
        source = tmp / "trusted_flag.c"
        obj = tmp / "trusted_flag.o"
        elf = tmp / "trusted_flag.elf"
        source.write_text(
            '#include "fsx_v3_api.h"\n'
            'int app_main(const fsx_v3_ctx *k) { return (int)k->sys.trusted_diagnostic; }\n',
            encoding="ascii")
        subprocess.run([
            "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
            "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os", "-ffreestanding",
            "-fno-builtin", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
            "-I", str(ROOT / "apps"), "-c", str(source), "-o", str(obj),
        ], check=True, capture_output=True, text=True)
        subprocess.run([
            "ld.lld", "-T", str(ROOT / "impl" / "demo_v3.ld"), "--gc-sections",
            "--no-undefined", str(obj), "-o", str(elf),
        ], check=True, capture_output=True, text=True)
        code, _load, entry, bss, thumb = pack.extract_flat_elf(
            elf, "__v3_app_start", "__v3_app_load_end", "__v3_bss_start",
            "__v3_bss_end", "app_main", (".text", ".rodata", ".data"))
        mu, _state = self._machine(code, bss, entry | int(thumb), trusted_diagnostic=True)
        self.assertEqual(self._run_module(mu), 1)

    def test_canvas_fullscreen_write_preserves_module_image_and_returns(self) -> None:
        module_end = MODULE_ADDR + MODULE_SLOT_BYTES
        canvas_end = CANVAS_ADDR + CANVAS_BYTES
        self.assertTrue(module_end <= CANVAS_ADDR or MODULE_ADDR >= canvas_end,
                        f"runtime module slot overlaps the full-screen canvas: "
                        f"module=[{MODULE_ADDR:#x},{module_end:#x}), "
                        f"canvas=[{CANVAS_ADDR:#x},{canvas_end:#x})")

        tmp = ROOT / "tmp" / "v3-runtime"
        tmp.mkdir(parents=True, exist_ok=True)
        source = tmp / "canvas_probe.c"
        obj = tmp / "canvas_probe.o"
        elf = tmp / "canvas_probe.elf"
        source.write_text(
            '#include <stdint.h>\n'
            '#include "fsx_v3_api.h"\n'
            'int app_main(const fsx_v3_ctx *k) {\n'
            '  volatile uint16_t *p = (volatile uint16_t *)k->gfx.canvas_acquire();\n'
            '  if (!p) return -101;\n'
            '  for (uint32_t i = 0; i < 800u * 480u; ++i) p[i] = (uint16_t)(i ^ 0x5A5Au);\n'
            '  if (k->gfx.present(0u, 480u) != FSX_V3_OK) return -102;\n'
            '  return 23;\n'
            '}\n', encoding="ascii")
        subprocess.run([
            "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
            "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os", "-ffreestanding",
            "-fno-builtin", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
            "-I", str(ROOT / "apps"), "-c", str(source), "-o", str(obj),
        ], check=True, capture_output=True, text=True)
        subprocess.run([
            "ld.lld", "-T", str(ROOT / "impl" / "demo_v3.ld"), "--gc-sections",
            "--no-undefined", str(obj), "-o", str(elf),
        ], check=True, capture_output=True, text=True)
        code, _load, entry_offset, bss_size, thumb = pack.extract_flat_elf(
            elf, "__v3_app_start", "__v3_app_load_end", "__v3_bss_start",
            "__v3_bss_end", "app_main", (".text", ".rodata", ".data"),
        )
        self.assertLess(len(code) + bss_size, CANVAS_ADDR - APP_ADDR,
                        "The fixture app must leave the B0 canvas untouched before drawing.")
        mu, callback_state = self._machine(
            code, bss_size, entry_offset | int(thumb), with_rom=True,
            demo_callbacks=True,
        )
        module_image_before = bytes(mu.mem_read(MODULE_ADDR, self.module_meta["image_size"]))
        self.assertEqual(self._run_module(mu), 23,
                         "The app must finish the full-screen draw and return normally.")
        self.assertEqual(callback_state[2], 1, "The complete canvas must be presented once.")
        self.assertEqual(bytes(mu.mem_read(MODULE_ADDR, self.module_meta["image_size"])),
                         module_image_before,
                         "Canvas writes must leave every runtime-module image byte unchanged.")

    def test_loader_rejects_module_file_crc_mismatch(self) -> None:
        machine = R9Machine()
        swap = machine.vfs["SWAP.BIN"]
        magic, version, size, crc, ext_size, ext_crc = struct.unpack_from("<6I", swap, 0x100)
        cold = swap[0x800:0x800 + size]
        ext = swap[0x800 + size:0x800 + size + ext_size]
        self.assertEqual((magic, version, len(cold)), (0x31444346, 2, size))
        self.assertEqual(zlib.crc32(cold) & 0xFFFFFFFF, crc)
        self.assertEqual(zlib.crc32(ext) & 0xFFFFFFFF, ext_crc)
        self.assertLessEqual(0x800 + size + ext_size, 0x4000)
        machine.mu.mem_write(0x6052C670, cold)
        good = bytearray(self.module)
        machine.vfs_ui["FSX.ftx1sys"] = bytes(good)
        out_header = 0x607E2000
        self.assertEqual(machine.call_thumb(
            machine.syms["verify_v3_module_file"], out_header, count=1_000_000,
        ), 1)

        good[-1] ^= 0x01
        machine.vfs_ui["FSX.ftx1sys"] = bytes(good)
        self.assertEqual(machine.call_thumb(
            machine.syms["verify_v3_module_file"], out_header, count=1_000_000,
        ), 0)

    def test_min_platform_v301_package_accepted_on_v319_platform(self) -> None:
        """Packages built with older min_platform values run on the 0x0003010A platform."""
        tmp = ROOT / "tmp" / "v3-runtime"
        tmp.mkdir(parents=True, exist_ok=True)
        source = tmp / "compat_v301.c"
        obj = tmp / "compat_v301.o"
        elf = tmp / "compat_v301.elf"
        pkg = tmp / "compat_v301.ftx1app"
        source.write_text(
            '#include "fsx_v3_api.h"\n'
            'int app_main(const fsx_v3_ctx *k) {\n'
            '  if (k->abi_version != 0x0301u) return -1;\n'
            '  if (k->platform_version != 0x0003010Au) return -2;\n'
            '  if (k->sys.platform_version() != 0x0003010Au) return -3;\n'
            '  return 31;\n'
            '}\n', encoding="ascii")
        subprocess.run([
            "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
            "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os", "-ffreestanding",
            "-fno-builtin", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
            "-I", str(ROOT / "apps"), "-c", str(source), "-o", str(obj),
        ], check=True, capture_output=True, text=True)
        subprocess.run([
            "ld.lld", "-T", str(ROOT / "impl" / "demo_v3.ld"), "--gc-sections",
            "--no-undefined", str(obj), "-o", str(elf),
        ], check=True, capture_output=True, text=True)
        meta = pack.pack_app(
            elf, pkg, name_zh="兼容测试", name_en="Compat301",
            summary_zh="0x00030001 下限包兼容测试",
            summary_en="0x00030001 floor package compatibility",
            capabilities=pack.CAPS_STAGE1, min_platform=0x00030001,
        )
        self.assertEqual(meta["min_platform_version"], 0x00030001)
        code, _load, entry, bss, thumb = pack.extract_flat_elf(
            elf, "__v3_app_start", "__v3_app_load_end", "__v3_bss_start",
            "__v3_bss_end", "app_main", (".text", ".rodata", ".data"),
        )
        for min_ver, expected_rc in ((0x00030000, 31), (0x00030001, 31),
                                     (0x00030100, 31), (0x00030101, 31),
                                     (0x00030103, 31), (0x00030104, 31),
                                     (0x00030105, 31), (0x00030106, 31), (0x00030107, 31),
                                     (0x00030108, 31), (0x00030109, 31), (0x0003010A, 31), (0x0003010B, 0xFFFFFFFF)):
            mu, _state = self._machine(code, bss, entry | int(thumb), with_rom=True)
            hdr = bytearray(mu.mem_read(HEADER_ADDR, pack.APP_HEADER_BYTES))
            struct.pack_into("<I", hdr, 24, min_ver)
            struct.pack_into("<I", hdr, 64, 0)
            struct.pack_into("<I", hdr, 64, zlib.crc32(hdr) & 0xFFFFFFFF)
            mu.mem_write(HEADER_ADDR, bytes(hdr))
            self.assertEqual(self._run_module(mu), expected_rc,
                             f"min_platform=0x{min_ver:08X} returned unexpected status")


if __name__ == "__main__":
    unittest.main(verbosity=2)

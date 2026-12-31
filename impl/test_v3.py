#!/usr/bin/env python3
"""Offline v3 container, module-binding, and V0110 ROM-signature checks."""
from __future__ import annotations

import json
import hashlib
import re
import subprocess
import struct
import sys
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps"))
sys.path.insert(0, str(ROOT / "impl"))
sys.path.insert(0, str(ROOT / "tools"))

import fsx_v3_pack as pack  # noqa: E402
import fxa_pack  # noqa: E402
from elf32 import Elf32  # noqa: E402
from sfl_tool import unpack_sfl  # noqa: E402
from v3_test_support import (  # noqa: E402
    ensure_sq9pd_display_sfl,
    resolve_stock_display_sfl,
    resolve_zh_baseline_sfl,
)


class V3FormatTests(unittest.TestCase):
    def valid_app(self, font_package: bytes = b"") -> bytes:
        code = b"\x00\xBF\x70\x47" * 4
        font_offset = pack.APP_HEADER_BYTES + len(code) if font_package else 0
        header = pack.build_app_header(
            icon_offset=0, icon_size=0, code_offset=pack.APP_HEADER_BYTES,
            code_size=len(code), bss_size=64,
            file_size=pack.APP_HEADER_BYTES + len(code) + len(font_package),
            entry_offset=0, flags=3, capabilities=pack.CAPS_STAGE1,
            min_platform=pack.PLATFORM_VERSION, language_bitmap=pack.LANG_BOTH,
            name_zh="示例", name_en="Example", summary_zh="离线示例",
            summary_en="Offline fixture", payload_crc=zlib.crc32(code) & 0xFFFFFFFF,
            font_offset=font_offset, font_size=len(font_package),
            font_crc=zlib.crc32(font_package) & 0xFFFFFFFF if font_package else 0)
        return header + code + font_package

    def test_module_reservation_is_b1_pool_head_and_disjoint_from_canvas(self) -> None:
        self.assertEqual(pack.MODULE_LOAD_ADDR, 0x60904780)
        self.assertEqual(pack.MODULE_SLOT_BYTES, 0x18000)
        module_end = pack.MODULE_LOAD_ADDR + pack.MODULE_SLOT_BYTES
        canvas_start = 0x607ED340
        canvas_end = 0x608A8B40
        self.assertGreaterEqual(pack.MODULE_LOAD_ADDR, canvas_end)
        self.assertLessEqual(module_end, 0x6091C780)
        self.assertTrue(module_end <= canvas_start or pack.MODULE_LOAD_ADDR >= canvas_end)

    def test_valid_app_header_and_payload(self) -> None:
        path = ROOT / "tmp" / "v3-valid.ftx1app"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.valid_app())
        result = pack.inspect_app(path)
        self.assertEqual(result["magic"], "FXV3")
        self.assertEqual(result["name_en"], "Example")
        path.unlink()

    def test_optional_font_segment_round_trip_and_crc(self) -> None:
        font_package = b"FTX1 supplemental glyph fixture"
        path = ROOT / "tmp" / "v3-font-segment.ftx1app"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.valid_app(font_package))
        result = pack.inspect_app(path)
        self.assertEqual(result["font_size"], len(font_package))
        self.assertEqual(result["font_offset"], pack.APP_HEADER_BYTES + 16)
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "font CRC"):
            pack.inspect_app(path)
        path.unlink()

    def test_bad_magic_and_header_crc_rejected(self) -> None:
        data = bytearray(self.valid_app())
        data[0:4] = b"BAD!"
        path = ROOT / "tmp" / "v3-bad-magic.ftx1app"
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "magic"):
            pack.inspect_app(path)
        data = bytearray(self.valid_app())
        data[72] ^= 1
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "header CRC"):
            pack.inspect_app(path)
        for offset, value in ((4, 3), (8, pack.ABI_VERSION + 1)):
            data = bytearray(self.valid_app())
            struct.pack_into("<I" if offset == 8 else "<H", data, offset, value)
            struct.pack_into("<I", data, 64, 0)
            struct.pack_into("<I", data, 64,
                             zlib.crc32(data[:pack.APP_HEADER_BYTES]) & 0xFFFFFFFF)
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "magic, format, or ABI"):
                pack.inspect_app(path)
        path.unlink()

    def test_bad_payload_crc_rejected(self) -> None:
        data = bytearray(self.valid_app())
        data[-1] ^= 1
        path = ROOT / "tmp" / "v3-bad-payload.ftx1app"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "payload CRC"):
            pack.inspect_app(path)
        path.unlink()

    def test_oversize_and_unsupported_capability_rejected(self) -> None:
        data = bytearray(self.valid_app())
        struct.pack_into("<I", data, 44, pack.APP_MAX_BYTES)
        struct.pack_into("<I", data, 64, 0)
        struct.pack_into("<I", data, 64, zlib.crc32(data[:pack.APP_HEADER_BYTES]) & 0xFFFFFFFF)
        path = ROOT / "tmp" / "v3-too-large.ftx1app"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "image bounds"):
            pack.inspect_app(path)
        data = bytearray(self.valid_app())
        struct.pack_into("<Q", data, 16, pack.CAPS_SUPPORTED)
        struct.pack_into("<I", data, 64, 0)
        struct.pack_into("<I", data, 64, zlib.crc32(data[:pack.APP_HEADER_BYTES]) & 0xFFFFFFFF)
        path = ROOT / "tmp" / "v3-supported-caps.ftx1app"
        path.write_bytes(data)
        self.assertEqual(pack.inspect_app(path)["required_capabilities"], pack.CAPS_SUPPORTED)
        path.unlink()
        data = bytearray(self.valid_app())
        struct.pack_into("<Q", data, 16, pack.CAPS_SUPPORTED | (1 << 24))
        struct.pack_into("<I", data, 64, 0)
        struct.pack_into("<I", data, 64, zlib.crc32(data[:pack.APP_HEADER_BYTES]) & 0xFFFFFFFF)
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "unsupported capability"):
            pack.inspect_app(path)
        # v3.1 supports applications whose minimum platform predates v3.1.
        data = bytearray(self.valid_app())
        struct.pack_into("<I", data, 24, 0x00030001)
        struct.pack_into("<I", data, 64, 0)
        struct.pack_into("<I", data, 64, zlib.crc32(data[:pack.APP_HEADER_BYTES]) & 0xFFFFFFFF)
        path.write_bytes(data)
        self.assertEqual(pack.inspect_app(path)["min_platform_version"], 0x00030001)
        for bad_ver in (pack.PLATFORM_VERSION + 1, 0x000E0001, 0x00140000):
            data = bytearray(self.valid_app())
            struct.pack_into("<I", data, 24, bad_ver)
            struct.pack_into("<I", data, 64, 0)
            struct.pack_into("<I", data, 64, zlib.crc32(data[:pack.APP_HEADER_BYTES]) & 0xFFFFFFFF)
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "platform"):
                pack.inspect_app(path)
        path.unlink()

    def test_bss_may_fill_b0_exactly_but_may_not_overflow(self) -> None:
        data = bytearray(self.valid_app())
        code_size = struct.unpack_from("<I", data, 40)[0]
        path = ROOT / "tmp" / "v3-bss-boundary.ftx1app"
        path.parent.mkdir(parents=True, exist_ok=True)

        # The loader clears BSS immediately after the app image in B0. Exercise
        # the inclusive capacity edge and the first byte that would cross it.
        for bss_size, should_accept in (
            (pack.APP_MAX_BYTES - code_size, True),
            (pack.APP_MAX_BYTES - code_size + 1, False),
        ):
            struct.pack_into("<I", data, 44, bss_size)
            struct.pack_into("<I", data, 64, 0)
            struct.pack_into("<I", data, 64,
                             zlib.crc32(data[:pack.APP_HEADER_BYTES]) & 0xFFFFFFFF)
            path.write_bytes(data)
            if should_accept:
                self.assertEqual(pack.inspect_app(path)["bss_size"], bss_size)
            else:
                with self.assertRaisesRegex(ValueError, "image bounds"):
                    pack.inspect_app(path)
        path.unlink()

    def test_fixed_load_flag_is_required(self) -> None:
        data = bytearray(self.valid_app())
        struct.pack_into("<I", data, 12, 1)
        struct.pack_into("<I", data, 64, 0)
        struct.pack_into("<I", data, 64, zlib.crc32(data[:pack.APP_HEADER_BYTES]) & 0xFFFFFFFF)
        path = ROOT / "tmp" / "v3-relocatable.ftx1app"
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "flags"):
            pack.inspect_app(path)
        path.unlink()

    def test_module_integrity_and_expected_crc_binding(self) -> None:
        image = b"\x00\xBF\x70\x47" * 8
        header = bytearray(pack.MODULE_HEADER_BYTES)
        struct.pack_into("<4sHHIIIIIIII", header, 0, pack.MODULE_MAGIC, 1,
                         pack.MODULE_HEADER_BYTES, pack.ABI_VERSION,
                         pack.MODULE_LOAD_ADDR, 0, len(image), 128, 0,
                         zlib.crc32(image) & 0xFFFFFFFF, 0)
        struct.pack_into("<I", header, 36, zlib.crc32(header) & 0xFFFFFFFF)
        data = bytes(header) + image
        path = ROOT / "tmp" / "v3-runtime.ftx1sys"
        path.write_bytes(data)
        result = pack.inspect_module(path)
        expected_crc = zlib.crc32(data) & 0xFFFFFFFF
        self.assertEqual(result["file_crc32"], f"0x{expected_crc:08X}")
        self.assertNotEqual(expected_crc, zlib.crc32(data + b"x") & 0xFFFFFFFF)
        corrupted = bytearray(data)
        corrupted[-1] ^= 1
        path.write_bytes(corrupted)
        with self.assertRaisesRegex(ValueError, "payload CRC"):
            pack.inspect_module(path)
        path.unlink()

    def test_v1_v3_v2_dispatch_magic_is_not_numeric_version(self) -> None:
        self.assertEqual(pack.classify_magic(b"FXA1"), "v1")
        self.assertEqual(pack.classify_magic(b"FXV3"), "v3")
        self.assertEqual(pack.classify_magic(b"FXP2"), "v2-unsupported")
        self.assertEqual(pack.classify_magic(b"BAD!"), "unknown")


class AboutPageTests(unittest.TestCase):
    def test_bilingual_about_content_and_navigation_contract(self) -> None:
        about_dir = ROOT / "apps" / "about"
        zh_pages = (about_dir / "about_zh.txt").read_text(encoding="utf-8").split("---PAGE---")
        en_pages = (about_dir / "about_en.txt").read_text(encoding="utf-8").split("---PAGE---")
        self.assertEqual(len(zh_pages), 3)
        self.assertEqual(len(en_pages), 3)
        zh = [page.strip().splitlines() for page in zh_pages]
        en = [page.strip().splitlines() for page in en_pages]
        self.assertEqual(zh[0][:5], ["FSX v3", "平台版本：", "构建日期：", "SFL 短哈希：", "语言："])
        self.assertEqual(en[0][:5], ["FSX v3", "Platform version:", "Build date:",
                                     "SFL short hash:", "Language:"])
        # 28 px text: at most 9 lines fit, and a line holds 26 full-width characters.
        for page in zh + en:
            self.assertLessEqual(len(page), 9)
            for line in page:
                cells = sum(2 if ord(ch) > 0x2000 else 1 for ch in line)
                self.assertLessEqual(cells, 52, line)

        authors = ("SQ9PD", "BI7KGD", "BD7PPA", "BD8DIN")
        # The platform is joint work by two authors; the others contributed separate features.
        for lines, prefix in ((zh[0], "FSX 平台 By"), (en[0], "FSX platform By")):
            platform = [line for line in lines if line.startswith(prefix)]
            self.assertEqual(len(platform), 1, prefix)
            self.assertEqual({a for a in authors if a in platform[0]}, {"BI7KGD", "BD8DIN"}, prefix)
        for lines in (zh[1], en[1]):
            self.assertTrue(all(" By " in line for line in lines[1:]), lines)
            self.assertEqual({a for a in authors if any(line.endswith(a) for line in lines)},
                             set(authors))
            owner = {key: next(line for line in lines if key in line).rsplit(" ", 1)[-1]
                     for key in ("ATAS", "CW", "SWR SCAN", "98-99 MHz")}
            self.assertEqual(owner, {"ATAS": "BI7KGD", "CW": "BD8DIN",
                                     "SWR SCAN": "SQ9PD", "98-99 MHz": "BD7PPA"})
        self.assertEqual(zh[2][0], "状态与修复")
        self.assertEqual(en[2][0], "Status and fixes")

        shell = (ROOT / "impl" / "fsx_shell.c").read_text(encoding="utf-8")
        draw_start = shell.index("void draw_about_screen(uint32_t page)\n{")
        draw_end = shell.index("static void load_about_sfl_hash(void)", draw_start)
        draw_source = shell[draw_start:draw_end]
        app_start = shell.index("static void run_about_application(void)")
        app_end = shell.index("uint32_t launcher_hit_btn", app_start)
        app_source = shell[app_start:app_end]
        self.assertIn("FSX_BUILD_DATE", draw_source)
        self.assertIn("about_sfl_hash[i]", draw_source)
        self.assertIn("ui_text(FSX_UI_ABOUT_LABEL)", draw_source)
        self.assertIn('"按 BACK 返回"', draw_source)
        self.assertIn('"Press BACK to return"', draw_source)
        self.assertNotIn("draw_pill_btn", draw_source)
        self.assertNotIn("about_button_at", shell)
        self.assertIn("about_page_from_touch_swipe", app_source)
        self.assertIn("FSX_ENC_FUNC", app_source)


class NortiSignatureTests(unittest.TestCase):
    def test_runtime_literals_match_signature_registry(self) -> None:
        registry = json.loads((ROOT / "impl" / "fsx_v3_rom_signatures.json").read_text())
        module = (ROOT / "impl" / "fsx_v3_module.c").read_text()
        runtime_names = {
            "cre_tsk": "create_sig", "sta_tsk": "start_sig",
            "dly_tsk": "delay_sig", "chg_pri": "pri_sig", "ext_tsk": "exit_sig",
            "cre_sem": "cre_sem_sig", "del_sem": "del_sem_sig",
            "twai_sem": "wait_sem_sig", "sig_sem": "sig_sem_sig",
        }
        for row in registry["signatures"]:
            if row["name"] not in runtime_names:
                continue
            c_name = runtime_names[row["name"]]
            match = re.search(
                rf"static const uint8_t {c_name}\[12\]\s*=\s*\{{([^}}]+)\}}", module)
            self.assertIsNotNone(match, c_name)
            actual = bytes(int(token.strip().removesuffix("u"), 16)
                           for token in match.group(1).split(","))
            self.assertEqual(actual.hex(), row["bytes"], row["name"])

    def test_w1_rom_literals_match_signature_registry(self) -> None:
        registry = json.loads((ROOT / "impl" / "fsx_v3_rom_signatures.json").read_text())
        fsx_c = (ROOT / "impl" / "fsx.c").read_text()
        fsx_tx_c = (ROOT / "impl" / "fsx_tx.c").read_text()
        mapping = {
            "fat_mkdir": (fsx_c, "fat_mkdir_sig"),
            "fat_remove": (fsx_c, "fat_remove_sig"),
            "fat_rename": (fsx_c, "fat_rename_sig"),
            "fat_move": (fsx_c, "fat_move_sig"),
            "fat_ftell": (fsx_c, "fat_ftell_sig"),
            "stock_uart_tx_reset": (fsx_tx_c, "uart_tx_reset_sig"),
            "scope_cb_60461394": (fsx_tx_c, "scope_cb_sig"),
            "uart_tx_604c1a1c": (fsx_tx_c, "uart_tx_commit_sig"),
            "sta_alm": (fsx_tx_c, "sta_alm_sig"),
        }
        for row in registry["signatures"]:
            if row["name"] not in mapping:
                continue
            src, c_name = mapping[row["name"]]
            match = re.search(
                rf"static const uint8_t {c_name}\[12\]\s*(?:FSX_RODATA\s*)?=\s*\{{([^}}]+)\}}",
                src,
            )
            self.assertIsNotNone(match, c_name)
            actual = bytes(int(token.strip().removesuffix("u"), 16)
                           for token in match.group(1).split(","))
            self.assertEqual(actual.hex(), row["bytes"], row["name"])

    def test_service_prologues_match_both_r14_images_and_fxp_base(self) -> None:
        registry = json.loads((ROOT / "impl" / "fsx_v3_rom_signatures.json").read_text())
        stock_sfl = resolve_stock_display_sfl(ROOT)
        zh_sfl = resolve_zh_baseline_sfl(ROOT)
        en_sfl = ensure_sq9pd_display_sfl(ROOT)
        if stock_sfl is None or en_sfl is None:
            self.skipTest("Missing official DISPLAY SFL; set FSX_STOCK_BASELINE_SFL (or FSX_EN_BASELINE_SFL)")
        if zh_sfl is None:
            self.skipTest("Missing Chinese baseline SFL; set FSX_ZH_BASELINE_SFL")
        paths = (stock_sfl, zh_sfl, en_sfl)
        for path in paths:
            image, meta = unpack_sfl(path.read_bytes())
            self.assertTrue(meta["crc_matches"], path)
            for row in registry["signatures"]:
                addr = int(row["address"], 0)
                offset = addr - int(registry["image_base"], 0)
                self.assertEqual(image[offset:offset + 12].hex(), row["bytes"],
                                 f"{path}: {row['name']} at {row['address']}")


class BuiltArtifactTests(unittest.TestCase):
    def test_flat_package_boundaries_and_v3_alignment_gap_load(self) -> None:
        v3_elfs = {"DEMO": "demo", "VFPBENCH": "vfpbench",
                   "CUBE3D": "cube3d", "TOUCHCAL": "touchcal",
                   "FREQHUD": "freqhud", "SYSINFO": "sysinfo",
                   "AUDIOCAP": "audiocap", "DMRDIAG": "dmrdiag"}
        build_dirs = [ROOT / "out"]
        english_output = ROOT / "out" / "en"
        if (english_output / "FSX-R9-manifest.json").is_file():
            if all((english_output / "SD" / "FTX-1" / "APP" / f"{name}.ftx1app").is_file() and
                   (english_output / "SD" / "FTX-1" / "APP" / f"{name}.ftx1app").read_bytes()[:4] == b"FXV3"
                   for name in v3_elfs):
                build_dirs.append(english_output)

        for build_dir in build_dirs:
            manifest = json.loads((build_dir / "FSX-R9-manifest.json").read_text())
            language = str(manifest["language"])
            sd_app = build_dir / "SD" / "FTX-1" / "APP"
            v3_elf_dir = ROOT / "tmp" / f"build-{language}"
            for app_name, elf_stem in v3_elfs.items():
                with self.subTest(build=str(build_dir), package=app_name):
                    package_meta = pack.inspect_app(sd_app / f"{app_name}.ftx1app")
                    symbols = Elf32(v3_elf_dir / f"{elf_stem}_v3.elf").symbols()
                    self.assertEqual(
                        package_meta["code_size"],
                        symbols["__v3_bss_start"] - symbols["__v3_app_start"],
                    )

            probe_meta = pack.inspect_app(sd_app / "PROBE.ftx1app")
            probe_symbols = Elf32(ROOT / "tmp" / "probe-build" / "PROBE.elf").symbols()
            self.assertEqual(
                probe_meta["code_size"],
                probe_symbols["__v3_bss_start"] - probe_symbols["__v3_app_start"],
            )

            elf_build_dir = ROOT / "tmp" / f"build-{language}"
            demo_symbols = Elf32(elf_build_dir / "demo3.elf").symbols()
            demo_meta = pack.inspect_app(sd_app / "DEMO3.ftx1app")
            self.assertEqual(
                demo_meta["code_size"],
                demo_symbols["__v3_bss_start"] - demo_symbols["__v3_app_start"],
            )

            module_symbols = Elf32(elf_build_dir / "fsx_v3_module.elf").symbols()
            runtime_meta = pack.inspect_module(sd_app / "UI" / "FSX.ftx1sys")
            self.assertEqual(
                runtime_meta["image_size"],
                module_symbols["__v3_bss_start"] - module_symbols["__v3_module_start"],
            )

        # Force a known gap in a small v3 ELF, then package and apply the
        # loader's contiguous code+BSS placement to memory prefilled with junk.
        fixture_dir = ROOT / "tmp" / "v3-bss-gap"
        fixture_dir.mkdir(parents=True, exist_ok=True)
        source = fixture_dir / "gap_app.c"
        obj = fixture_dir / "gap_app.o"
        elf_path = fixture_dir / "gap_app.elf"
        app_path = fixture_dir / "gap_app.ftx1app"
        linker = fixture_dir / "gap_app.ld"
        source.write_text(
            "#include <stdint.h>\n"
            "volatile uint32_t bss_probe[8];\n"
            "volatile uint32_t init_data = 0x12345678u;\n"
            "int app_main(void) { bss_probe[0] = init_data; return (int)bss_probe[0]; }\n",
            encoding="ascii",
        )
        linker.write_text(
            'OUTPUT_FORMAT("elf32-littlearm")\n'
            'OUTPUT_ARCH(arm)\n'
            'ENTRY(app_main)\n'
            'SECTIONS {\n'
            '  . = 0x607E8B40;\n'
            '  __v3_app_start = .;\n'
            '  .text : { *(.text .text.*) }\n'
            '  .rodata : { *(.rodata .rodata.*) }\n'
            '  .data : { *(.data .data.*) }\n'
            '  __v3_app_load_end = .;\n'
            '  . = __v3_app_start + 0x400;\n'
            '  __v3_bss_start = .;\n'
            '  .bss (NOLOAD) : { *(.bss .bss.*) *(COMMON) }\n'
            '  __v3_bss_end = .;\n'
            '  ASSERT(__v3_app_load_end < __v3_bss_start, "fixture must contain a load/BSS gap")\n'
            '  ASSERT(__v3_bss_end <= 0x608A8B40, "fixture exceeds B0")\n'
            '  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.ARM.extab*) *(.ARM.exidx*) *(.ARM.attributes) }\n'
            '}\n',
            encoding="ascii",
        )
        subprocess.run([
            "clang", "--target=armv7a-none-eabi", "-mcpu=cortex-a9", "-mthumb",
            "-mfloat-abi=softfp", "-mfpu=vfpv3-d16", "-Os", "-ffreestanding",
            "-fno-builtin", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
            "-ffunction-sections", "-fdata-sections", "-c", str(source), "-o", str(obj),
        ], check=True, capture_output=True, text=True)
        subprocess.run([
            "ld.lld", "-T", str(linker), "--gc-sections", "--no-undefined",
            str(obj), "-o", str(elf_path),
        ], check=True, capture_output=True, text=True)

        symbols = Elf32(elf_path).symbols()
        start = symbols["__v3_app_start"]
        load_end = symbols["__v3_app_load_end"]
        bss_start = symbols["__v3_bss_start"]
        bss_end = symbols["__v3_bss_end"]
        self.assertGreater(bss_start, load_end)
        packed = pack.pack_app(
            elf_path, app_path, name_zh="间隙测试", name_en="Gap Test",
            summary_zh="BSS 对齐测试", summary_en="BSS alignment test",
        )
        blob = app_path.read_bytes()
        code_offset = struct.unpack_from("<I", blob, 36)[0]
        code_size = int(packed["code_size"])
        bss_size = int(packed["bss_size"])
        code = blob[code_offset:code_offset + code_size]
        self.assertEqual(code_size, bss_start - start)
        self.assertEqual(code[load_end - start:], bytes(bss_start - load_end))
        self.assertEqual(bss_size, bss_end - bss_start)

        loaded = bytearray(b"\xA5" * (code_size + bss_size))
        loaded[:code_size] = code
        loaded[code_size:] = bytes(bss_size)
        probe = symbols["bss_probe"] - start
        self.assertGreaterEqual(probe, code_size)
        self.assertLess(probe + 32, code_size + bss_size + 1)
        self.assertEqual(loaded[code_size:], bytes(bss_size))
        self.assertEqual(loaded[probe:probe + 32], bytes(32))

    def test_bilingual_builds_ship_demo_and_sfl_bound_runtime(self) -> None:
        build_dirs = [ROOT / "out"]
        english_output = ROOT / "out" / "en"
        if (english_output / "FSX-R9-manifest.json").is_file():
            build_dirs.append(english_output)
        for build_dir in build_dirs:
            with self.subTest(build=str(build_dir)):
                manifest = json.loads((build_dir / "FSX-R9-manifest.json").read_text())
                sd_app = build_dir / "SD" / "FTX-1" / "APP"
                runtime_path = sd_app / "UI" / "FSX.ftx1sys"
                demo_path = sd_app / "DEMO3.ftx1app"
                runtime = pack.inspect_module(runtime_path)
                demo = pack.inspect_app(demo_path)
                expected_crc = int(manifest["v3"]["runtime_module"]["file_crc32"], 16)
                self.assertEqual(int(runtime["file_crc32"], 16), expected_crc)
                self.assertEqual(demo["magic"], "FXV3")
                self.assertTrue(manifest["output"]["crc_matches"])

                elf = Elf32(build_dir / "fsx-r9.elf")
                crc_symbol = elf.symbols()["fsx_v3_expected_module_crc"] & ~1
                payload_addr, payload = elf.section(".stub_payload")
                payload_value = struct.unpack_from("<I", payload, crc_symbol - payload_addr)[0]
                self.assertEqual(payload_value, expected_crc)

                sfl_path = build_dir / "FTX-1_DISPLAY_V0110.SFL"
                sfl_bytes = sfl_path.read_bytes()
                image, sfl_meta = unpack_sfl(sfl_bytes)
                self.assertTrue(sfl_meta["crc_matches"])
                self.assertEqual(hashlib.sha256(sfl_bytes).hexdigest(),
                                 manifest["output"]["sfl_sha256"])
                self.assertEqual(struct.unpack_from("<I", image, crc_symbol - 0x60400000)[0],
                                 expected_crc)

                tampered = bytearray(runtime_path.read_bytes())
                tampered[-1] ^= 1
                self.assertNotEqual(zlib.crc32(tampered) & 0xFFFFFFFF, expected_crc)


if __name__ == "__main__":
    unittest.main(verbosity=2)

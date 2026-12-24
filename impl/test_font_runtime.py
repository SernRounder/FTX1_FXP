#!/usr/bin/env python3
"""FTX1 format checks and Unicorn coverage of the resident font service."""
from __future__ import annotations

import struct
import sys
import unittest
import unicodedata
import zlib
from tempfile import TemporaryDirectory
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "apps"))
sys.path.insert(0, str(ROOT / "impl"))
import make_ftx1font  # noqa: E402
import fsx_v3_pack  # noqa: E402
from test_fsx_r9 import (  # noqa: E402
    FAT_FCLOSE, FAT_FOPEN, FB3_ADDR, FB4_ADDR, FB_BYTES, R9Machine,
)

FONT_PATH = ROOT / "out" / "SD" / "FTX-1" / "APP" / "UI" / "FONT.FXF"
FONT_WORKSPACE = 0x608E278C
FONT_WORKSPACE_BYTES = 0x10000
FONT_TEXT_ADDR = 0x607E3000
FONT_ADVANCE_ADDR = 0x607E5000
FONT_STATS_ADDR = 0x607E5020


class FontFormatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.font = FONT_PATH.read_bytes()
        cls.info = make_ftx1font.inspect_font(cls.font)

    def test_default_charset_has_gb2312_and_technical_symbols(self) -> None:
        cps = make_ftx1font.charset_codepoints("default")
        self.assertEqual(sum(0x4E00 <= cp <= 0x9FFF for cp in cps), 6763)
        self.assertTrue(set(map(ord, "≥≤±°µΩ→←")).issubset(cps))
        printable_latin1 = set(range(0x20, 0x7F)) | set(range(0xA0, 0x100))
        self.assertTrue(printable_latin1.issubset(cps))
        self.assertTrue(all(not 0x7F <= cp < 0xA0 for cp in cps))
        self.assertEqual([row["px"] for row in self.info["sizes"]], [14, 18])
        self.assertEqual(self.info["page_glyphs"], 32)

    def test_gbk_gb18030_and_character_file_modes(self) -> None:
        gbk = make_ftx1font.charset_codepoints("gbk")
        bmp = make_ftx1font.charset_codepoints("gb18030-bmp")
        self.assertIn(ord("中"), gbk)
        self.assertEqual(len(bmp), 63488)
        self.assertTrue(all(cp <= 0xFFFF for cp in bmp))
        path = ROOT / "tmp" / "font-charset-fixture.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("A中🧪", encoding="utf-8")
        self.assertEqual(make_ftx1font._chars_from_file(path), {ord("A"), ord("中"), ord("🧪")})
        path.unlink()

    def test_about_source_character_without_any_cmap_glyph_fails_build(self) -> None:
        with TemporaryDirectory(prefix="font-about-missing-", dir=ROOT / "tmp") as temp:
            fixture = Path(temp)
            about = fixture / "apps" / "about" / "about_zh.txt"
            about.parent.mkdir(parents=True)
            about.write_text("新增泰米尔字母：அ\n", encoding="utf-8")
            source_map = make_ftx1font.collect_source_codepoint_sources(fixture)
            self.assertIn(0x0B85, source_map)
            with self.assertRaisesRegex(ValueError, r"U\+0B85.*apps/about/about_zh\.txt"):
                make_ftx1font.build_font(
                    fixture / "FONT.FXF", {0x0B85}, default_codepoints=set(),
                    required_sources=source_map,
                )

    def test_default_letters_and_technical_symbols_render_real_cmap_glyphs(self) -> None:
        primary_path = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
        primary = make_ftx1font.FontFace(
            primary_path, 2, "Noto Sans CJK SC", "SIL Open Font License 1.1")
        fallback = make_ftx1font.FontFace(
            Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"), 0,
            "Noto Sans Regular", "SIL Open Font License 1.1")
        fallback2 = make_ftx1font.FontFace(
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), 0,
            "DejaVu Sans", "Bitstream Vera license")
        faces = [primary, fallback, fallback2]
        default_cps = make_ftx1font.charset_codepoints("default")
        assignments, missing = make_ftx1font.resolve_font_coverage(default_cps, faces)
        self.assertGreater(len(missing), 0, "unassigned Unicode slots must be pruned")
        self.assertNotIn(0x0B85, assignments)

        greek_cyrillic_letters = {
            cp for cp in default_cps
            if ((0x0370 <= cp < 0x0400) or (0x0400 <= cp < 0x0500))
            and unicodedata.category(chr(cp)).startswith("L")
        }
        technical = set(map(ord, "≥≤±°µΩ→←"))
        self.assertTrue(greek_cyrillic_letters)
        self.assertTrue(technical.issubset(assignments))
        checked = sorted(greek_cyrillic_letters | technical)

        def glyph_bitmap(face: make_ftx1font.FontFace, cp: int) -> tuple[int, int, bytes]:
            font = ImageFont.truetype(str(face.path), 16, index=face.index)
            ch = chr(cp)
            bbox = font.getbbox(ch, anchor="la")
            if bbox is None or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
                return 0, 0, b""
            left, top, right, bottom = bbox
            image = Image.new("L", (right - left, bottom - top), 0)
            ImageDraw.Draw(image).text((-left, -top), ch, fill=255, font=font, anchor="la")
            return image.width, image.height, image.tobytes()

        # U+0B85 is absent from all three cmaps, so Pillow renders that face's
        # .notdef box; every selected default character must differ from it.
        for cp in checked:
            face = faces[assignments[cp]]
            self.assertNotEqual(glyph_bitmap(face, cp), glyph_bitmap(face, 0x0B85),
                                f"U+{cp:04X} matched .notdef from {face.name}")
        self.assertGreaterEqual(len(checked), 150)

        # Exercise the fallback path itself: Noto Sans omits arrows that
        # DejaVu Sans supplies, so U+2192 must select the second face.
        test_faces = [fallback, fallback2]
        arrow_assignment, arrow_missing = make_ftx1font.resolve_font_coverage(
            {ord("→")}, test_faces)
        self.assertEqual(arrow_missing, [])
        self.assertEqual(arrow_assignment[ord("→")], 1)
        self.assertNotEqual(glyph_bitmap(fallback2, ord("→")),
                            glyph_bitmap(fallback2, 0x0B85))

    def test_header_crc_truncation_and_index_bounds_are_rejected(self) -> None:
        for length in (127, 128, 129, 255, 256, 257):
            raw = bytes(i % 251 for i in range(length))
            self.assertEqual(make_ftx1font.unpack_rle(make_ftx1font.pack_rle(raw), length), raw,
                             f"RLE literal boundary round trip failed at {length} bytes")
        with self.assertRaisesRegex(ValueError, "header CRC"):
            make_ftx1font.inspect_font(self.font[:60] + bytes([self.font[60] ^ 1]) + self.font[61:])
        with self.assertRaisesRegex(ValueError, "file length"):
            make_ftx1font.inspect_font(self.font[:-1])

        malformed = bytearray(self.font)
        fields = make_ftx1font.HEADER.unpack_from(malformed)
        data_offset = fields[14]
        index_crc_offset = 64
        size_offset = fields[11]
        _px, _line, _glyphs, _pages, dir_offset = make_ftx1font.SIZE.unpack_from(
            malformed, size_offset)
        struct.pack_into("<I", malformed, dir_offset, fields[5] + 0x100)
        struct.pack_into("<I", malformed, 44,
                         zlib.crc32(malformed[index_crc_offset:data_offset]) & 0xFFFFFFFF)
        struct.pack_into("<I", malformed, 60, 0)
        struct.pack_into("<I", malformed, 60, zlib.crc32(malformed[:64]) & 0xFFFFFFFF)
        with self.assertRaisesRegex(ValueError, "page data index out of bounds"):
            make_ftx1font.inspect_font(bytes(malformed))


class FontRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source_strings = sorted(make_ftx1font.collect_source_strings(ROOT))
        cls.source_codepoints = sorted(make_ftx1font.collect_source_codepoints(ROOT))

    def _machine(self, *, load_font: bool = True) -> tuple[R9Machine, int]:
        machine = R9Machine(skip_splash=True, load_font=load_font)
        machine.run_from_root_hook(max_ticks=20)
        service = machine.read_u32(machine.syms["fsx_font_service"])
        self.assertNotEqual(service, 0, "The runtime font module must stay resident in desktop mode.")
        return machine, service

    @staticmethod
    def _service_fn(machine: R9Machine, service: int, offset: int) -> int:
        pointer = machine.read_u32(service + offset)
        if pointer == 0:
            raise AssertionError(f"Font service callback at +{offset} is null")
        return pointer

    def test_every_platform_and_plugin_codepoint_has_runtime_glyphs(self) -> None:
        machine, service = self._machine()
        glyph_fn = self._service_fn(machine, service, 28)
        font_reads_before = sum(
            1 for row in machine.fread_calls if row[4].upper().endswith("FONT.FXF")
        )
        about_first_page = (ROOT / "apps" / "about" / "about_zh.txt").read_text(
            encoding="utf-8").split("---PAGE---", 1)[0]
        for cp in sorted({ord(ch) for ch in about_first_page if ch not in "\r\n"}):
            self.assertEqual(machine.call_thumb(
                glyph_fn, FB4_ADDR, 8, 8, cp, 0xFFFF, 0, 1,
                FONT_ADVANCE_ADDR, count=20_000_000,
            ), 1)
        font_reads_after = sum(
            1 for row in machine.fread_calls if row[4].upper().endswith("FONT.FXF")
        )
        self.assertEqual(
            font_reads_after, font_reads_before,
            "First-page About glyphs must already be cached on first desktop render.",
        )
        missing: list[str] = []
        for cp in self.source_codepoints:
            for size_id in (0, 1):
                rc = machine.call_thumb(glyph_fn, FB4_ADDR, 8, 8, cp, 0xFFFF,
                                        size_id, 1, FONT_ADVANCE_ADDR,
                                        count=20_000_000)
                if rc == 0:
                    missing.append(f"U+{cp:04X}")
        self.assertEqual(missing, [], f"FTX1 fallback glyphs would be needed: {missing[:20]}")

    def _assert_platform_strings_render_group(self, group_index: int, groups: int = 4) -> None:
        machine, service = self._machine()
        draw_fn = self._service_fn(machine, service, 20)
        visible_sources = [
            source for source in self.source_strings
            if "".join(ch if ord(ch) >= 0x20 else " " for ch in source).strip()
        ]
        self.assertGreater(len(visible_sources) * 2, 3000)
        rendered = 0
        expected = sum(
            1 for index, source in enumerate(self.source_strings)
            if index % groups == group_index
            and "".join(ch if ord(ch) >= 0x20 else " " for ch in source).strip()
        )
        for size_id in (0, 1):
            for index, source in enumerate(self.source_strings):
                if index % groups != group_index:
                    continue
                visible = "".join(ch if ord(ch) >= 0x20 else " " for ch in source)
                if not visible.strip():
                    continue
                machine.mu.mem_write(FONT_TEXT_ADDR, visible.encode("utf-8") + b"\0")
                machine.call_thumb(draw_fn, FB4_ADDR, 8, (index % 22) * 20,
                                    FONT_TEXT_ADDR, 0xFFFF, size_id, 1,
                                    count=100_000_000)
                rendered += 1
        self.assertEqual(rendered, expected * 2)
        self.assertGreater(rendered, 700)
        frame = bytes(machine.mu.mem_read(FB4_ADDR, FB_BYTES))
        self.assertIn(b"\xFF\xFF", frame)

    def test_platform_strings_render_group_0_at_both_sizes(self) -> None:
        self._assert_platform_strings_render_group(0)

    def test_platform_strings_render_group_1_at_both_sizes(self) -> None:
        self._assert_platform_strings_render_group(1)

    def test_platform_strings_render_group_2_at_both_sizes(self) -> None:
        self._assert_platform_strings_render_group(2)

    def test_platform_strings_render_group_3_at_both_sizes(self) -> None:
        self._assert_platform_strings_render_group(3)

    def test_cache_hit_eviction_and_io_gate(self) -> None:
        machine, service = self._machine()
        shutdown = self._service_fn(machine, service, 16)
        initialize = self._service_fn(machine, service, 4)
        machine.call_thumb(shutdown)
        initialized = machine.call_thumb(
            initialize, machine.syms["g_fsx_api_v2"], FONT_WORKSPACE,
            FONT_WORKSPACE_BYTES, machine.syms["font_sd_io_allowed"],
            machine.mod_syms["draw_ascii_scale"], count=100_000_000,
        )
        self.assertEqual(initialized, 1)

        glyph_fn = self._service_fn(machine, service, 28)
        stats_fn = self._service_fn(machine, service, 32)
        cache_info_fn = self._service_fn(machine, service, 44)
        resident_ptr, used_ptr, capacity_ptr = (FONT_STATS_ADDR + 20,
                                                FONT_STATS_ADDR + 24,
                                                FONT_STATS_ADDR + 28)

        def cache_info() -> tuple[int, int, int]:
            machine.call_thumb(cache_info_fn, resident_ptr, used_ptr, capacity_ptr)
            return (machine.read_u32(resident_ptr), machine.read_u32(used_ptr),
                    machine.read_u32(capacity_ptr))

        def glyph_region() -> bytes:
            return b"".join(bytes(machine.mu.mem_read(
                FB4_ADDR + ((100 + row) * 800 + 90) * 2, 96 * 2)) for row in range(36))

        blank = b"\0" * FB_BYTES
        machine.mu.mem_write(FB4_ADDR, blank)
        reads_start = len(machine.fread_calls)
        self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 100, 100, ord("A"),
                                            0xFFFF, 0, 1, FONT_ADVANCE_ADDR,
                                            count=20_000_000), 1)
        self.assertGreater(len(machine.fread_calls), reads_start,
                           "The first uncached glyph must read FONT.FXF.")
        original_glyph = glyph_region()

        fillers = [cp for cp in self.source_codepoints if cp >= 0x20 and cp != ord("A")]
        self.assertGreaterEqual(len(fillers), 320)
        # A gets a fresh LRU stamp before the 161st insertion, so it survives.
        for cp in fillers[:159]:
            self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 100, 100, cp,
                                                0xFFFF, 0, 1, FONT_ADVANCE_ADDR,
                                                count=20_000_000), 1)
        self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 100, 100, ord("A"),
                                            0xFFFF, 0, 1, FONT_ADVANCE_ADDR,
                                            count=20_000_000), 1)
        self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 100, 100, fillers[159],
                                            0xFFFF, 0, 1, FONT_ADVANCE_ADDR,
                                            count=20_000_000), 1)
        self.assertEqual(cache_info()[0], 160)
        reads_before_hit = len(machine.fread_calls)
        machine.mu.mem_write(FB4_ADDR, blank)
        self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 100, 100, ord("A"),
                                            0xFFFF, 0, 1, FONT_ADVANCE_ADDR,
                                            count=20_000_000), 1)
        self.assertEqual(len(machine.fread_calls), reads_before_hit,
                         "The recently used glyph must survive the first LRU eviction.")
        self.assertEqual(glyph_region(), original_glyph)

        # More than one full cache turnover must evict A and reload its same pixels.
        for cp in fillers[160:320]:
            self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 100, 100, cp,
                                                0xFFFF, 0, 1, FONT_ADVANCE_ADDR,
                                                count=20_000_000), 1)
        before_reload = len(machine.fread_calls)
        machine.mu.mem_write(FB4_ADDR, blank)
        self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 100, 100, ord("A"),
                                            0xFFFF, 0, 1, FONT_ADVANCE_ADDR,
                                            count=20_000_000), 1)
        self.assertGreater(len(machine.fread_calls), before_reload,
                           "A must be read again after newer glyphs evict it.")
        self.assertEqual(glyph_region(), original_glyph,
                         "Eviction and reload must preserve the glyph bitmap.")

        hits = FONT_STATS_ADDR
        misses, evictions = FONT_STATS_ADDR + 4, FONT_STATS_ADDR + 8
        sys_index, supplement_index = FONT_STATS_ADDR + 12, FONT_STATS_ADDR + 16
        machine.call_thumb(stats_fn, hits, misses, evictions, sys_index, supplement_index)
        self.assertGreaterEqual(machine.read_u32(hits), 1)
        self.assertGreaterEqual(machine.read_u32(misses), 320)
        self.assertGreaterEqual(machine.read_u32(evictions), 2)
        self.assertEqual(machine.read_u32(sys_index), make_ftx1font.inspect_font(FONT_PATH.read_bytes())["index_bytes"])
        resident, used, capacity = cache_info()
        self.assertLessEqual(resident, 160)
        self.assertLessEqual(used, capacity)
        self.assertEqual(machine.read_u32(sys_index) + 160 * 14 + 256 * 2 + capacity,
                         FONT_WORKSPACE_BYTES,
                         "Index, cache index, and glyph payload must fit in 64 KiB.")

        # in_anim alone allows reads; only swap_ctx.anim_io_mode closes the gate.
        fsx = machine.syms["fsx"]
        in_anim_offset = 288
        saved = machine.read_u32(fsx + in_anim_offset)
        machine.call_thumb(shutdown)
        self.assertEqual(machine.call_thumb(
            initialize, machine.syms["g_fsx_api_v2"], FONT_WORKSPACE,
            FONT_WORKSPACE_BYTES, machine.syms["font_sd_io_allowed"],
            machine.mod_syms["draw_ascii_scale"], count=100_000_000), 1)
        machine.write_u32(fsx + in_anim_offset, 1)
        self.assertEqual(machine.call_thumb(machine.syms["font_sd_io_allowed"]), 1)
        before_allowed = len(machine.fread_calls)
        self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 70, 10, ord("中"),
                                            0xFFFF, 0, 1, FONT_ADVANCE_ADDR,
                                            count=20_000_000), 1)
        self.assertGreater(len(machine.fread_calls), before_allowed)

        # Remount to clear the cache. During SWAP I/O, known uncached CJK is
        # skipped and must not draw the hexadecimal missing-glyph box.
        machine.write_u32(fsx + in_anim_offset, saved)
        machine.call_thumb(shutdown)
        self.assertEqual(machine.call_thumb(
            initialize, machine.syms["g_fsx_api_v2"], FONT_WORKSPACE,
            FONT_WORKSPACE_BYTES, machine.syms["font_sd_io_allowed"],
            machine.mod_syms["draw_ascii_scale"], count=100_000_000), 1)
        swap_ctx = machine.syms["swap_ctx"]
        anim_mode_offset = 248
        old_anim_mode = machine.read_u32(swap_ctx + anim_mode_offset)
        machine.write_u32(fsx + in_anim_offset, 1)
        machine.write_u32(swap_ctx + anim_mode_offset, 1)
        self.assertEqual(machine.call_thumb(machine.syms["font_sd_io_allowed"]), 0)
        draw_fn = self._service_fn(machine, service, 20)
        machine.mu.mem_write(FONT_TEXT_ADDR, "中".encode("utf-8") + b"\0")
        machine.mu.mem_write(FB4_ADDR, blank)
        before_blocked = len(machine.fread_calls)
        machine.call_thumb(draw_fn, FB4_ADDR, 100, 100, FONT_TEXT_ADDR, 0xFFFF, 0, 1)
        self.assertEqual(len(machine.fread_calls), before_blocked,
                         "anim_io_mode must block FONT.FXF page reads.")
        self.assertEqual(glyph_region(), b"\0" * len(glyph_region()),
                         "Known glyphs skipped during SWAP I/O must have no hex box.")
        machine.write_u32(swap_ctx + anim_mode_offset, old_anim_mode)
        machine.write_u32(fsx + in_anim_offset, saved)

    def test_app_supplement_mount_lookup_and_unmount(self) -> None:
        machine, service = self._machine()
        cp = 0x3400  # CJK Extension A glyph outside the default GB2312 set.
        package_path = ROOT / "tmp" / "font-supplement.ftx1font"
        package_path.parent.mkdir(parents=True, exist_ok=True)
        make_ftx1font.build_font(package_path, {cp})
        package = package_path.read_bytes()
        prefix = b"APP-FONT-SEG"  # 12 bytes: prove the segment uses its app-file offset.
        machine.vfs["FONT_TEST.FTX1APP"] = prefix + package
        path_ptr, mode_ptr = FONT_TEXT_ADDR, FONT_TEXT_ADDR + 0x100
        machine.mu.mem_write(path_ptr, b"I:\\FTX-1\\APP\\FONT_TEST.FTX1APP\0")
        machine.mu.mem_write(mode_ptr, b"rb\0")
        app_file = machine.call_thumb(FAT_FOPEN, path_ptr, mode_ptr)
        self.assertNotEqual(app_file, 0)
        mount = self._service_fn(machine, service, 8)
        unmount = self._service_fn(machine, service, 12)
        stats_fn = self._service_fn(machine, service, 32)
        glyph_fn = self._service_fn(machine, service, 28)
        cache_info_fn = self._service_fn(machine, service, 44)
        self.assertEqual(machine.call_thumb(mount, app_file, len(prefix), len(package),
                                            zlib.crc32(package) & 0xFFFFFFFF,
                                            count=50_000_000), 1)
        cache_used = FONT_STATS_ADDR + 40
        cache_capacity = FONT_STATS_ADDR + 44
        sys_index = FONT_STATS_ADDR + 48
        supplement_index = FONT_STATS_ADDR + 52
        machine.call_thumb(stats_fn, FONT_STATS_ADDR, FONT_STATS_ADDR + 4,
                           FONT_STATS_ADDR + 8, sys_index, supplement_index)
        machine.call_thumb(cache_info_fn, FONT_STATS_ADDR + 56, cache_used, cache_capacity)
        expected_capacity = (FONT_WORKSPACE_BYTES - ((len(package) + 3) & ~3)
                             - machine.read_u32(sys_index) - machine.read_u32(supplement_index)
                             - (160 * 14 + 256 * 2))
        self.assertEqual(machine.read_u32(cache_capacity), expected_capacity,
                         "Supplement font must reserve only its aligned payload bytes from the system cache")
        machine.call_thumb(FAT_FCLOSE, app_file)
        self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 10, 40, cp, 0xFFFF,
                                            0, 1, FONT_ADVANCE_ADDR,
                                            count=20_000_000), 1)
        machine.call_thumb(unmount)
        self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 10, 40, cp, 0xFFFF,
                                            0, 1, FONT_ADVANCE_ADDR,
                                            count=20_000_000), 0)
        package_path.unlink()

    def test_supplement_font_oversize_rejected_without_crash(self) -> None:
        machine, service = self._machine()
        oversize = b"FTX1" + b"\x00" * 12285  # 12289 B > 12288 B FSX_FONT_SUPPLEMENT_MAX_BYTES
        machine.vfs["FONT_BIG.FTX1APP"] = oversize
        path_ptr, mode_ptr = FONT_TEXT_ADDR, FONT_TEXT_ADDR + 0x100
        machine.mu.mem_write(path_ptr, b"I:\\FTX-1\\APP\\FONT_BIG.FTX1APP\0")
        machine.mu.mem_write(mode_ptr, b"rb\0")
        app_file = machine.call_thumb(FAT_FOPEN, path_ptr, mode_ptr)
        self.assertNotEqual(app_file, 0)
        mount = self._service_fn(machine, service, 8)
        self.assertEqual(machine.call_thumb(mount, app_file, 0, len(oversize),
                                            zlib.crc32(oversize) & 0xFFFFFFFF,
                                            count=20_000_000), 0)
        machine.call_thumb(FAT_FCLOSE, app_file)

    def test_missing_or_invalid_system_font_skips_unknown_and_real_missing_glyph_gets_box(self) -> None:
        machine, service = self._machine(load_font=False)
        draw = self._service_fn(machine, service, 20)
        text = "ASCII 中"
        machine.mu.mem_write(FONT_TEXT_ADDR, text.encode("utf-8") + b"\0")
        machine.mu.mem_write(FB4_ADDR, b"\x41\x08" * (FB_BYTES // 2))
        machine.call_thumb(draw, FB4_ADDR, 20, 20, FONT_TEXT_ADDR, 0xFFFF, 0, 1)
        after = bytes(machine.mu.mem_read(FB4_ADDR, FB_BYTES))
        self.assertNotEqual(after, b"\x41\x08" * (FB_BYTES // 2))

        machine.mu.mem_write(FB4_ADDR, b"\0\0" * (FB_BYTES // 2))
        machine.mu.mem_write(FONT_TEXT_ADDR, "中".encode("utf-8") + b"\0")
        machine.call_thumb(draw, FB4_ADDR, 20, 20, FONT_TEXT_ADDR, 0xFFFF, 0, 1)
        unknown_without_index = bytes(machine.mu.mem_read(FB4_ADDR, FB_BYTES))
        self.assertEqual(unknown_without_index, b"\0\0" * (FB_BYTES // 2),
                         "Without a valid cmap, an unavailable glyph must be skipped without a box.")

        valid_machine, valid_service = self._machine()
        valid_draw = self._service_fn(valid_machine, valid_service, 20)
        valid_machine.mu.mem_write(FB4_ADDR, b"\0\0" * (FB_BYTES // 2))
        valid_machine.mu.mem_write(FONT_TEXT_ADDR, "\U0010FFFF".encode("utf-8") + b"\0")
        valid_machine.call_thumb(valid_draw, FB4_ADDR, 20, 20, FONT_TEXT_ADDR, 0xFFFF, 0, 1)
        truly_missing = bytes(valid_machine.mu.mem_read(FB4_ADDR, FB_BYTES))
        self.assertNotEqual(truly_missing, b"\0\0" * (FB_BYTES // 2),
                            "A codepoint absent from a valid font index must retain its hex box.")

        cp = 0x3400
        package_path = ROOT / "tmp" / "font-supplement-without-system.ftx1font"
        package_path.parent.mkdir(parents=True, exist_ok=True)
        make_ftx1font.build_font(package_path, {cp})
        package = package_path.read_bytes()
        prefix = b"APP-FONT-SEG"
        machine.vfs["FONT_TEST.FTX1APP"] = prefix + package
        path_ptr, mode_ptr = FONT_TEXT_ADDR, FONT_TEXT_ADDR + 0x100
        machine.mu.mem_write(path_ptr, b"I:\\FTX-1\\APP\\FONT_TEST.FTX1APP\0")
        machine.mu.mem_write(mode_ptr, b"rb\0")
        app_file = machine.call_thumb(FAT_FOPEN, path_ptr, mode_ptr)
        self.assertNotEqual(app_file, 0)
        mount = self._service_fn(machine, service, 8)
        unmount = self._service_fn(machine, service, 12)
        glyph_fn = self._service_fn(machine, service, 28)
        self.assertEqual(machine.call_thumb(mount, app_file, len(prefix), len(package),
                                            zlib.crc32(package) & 0xFFFFFFFF,
                                            count=50_000_000), 1)
        self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 10, 40, cp, 0xFFFF,
                                            0, 1, FONT_ADVANCE_ADDR,
                                            count=20_000_000), 1)
        machine.call_thumb(unmount)
        self.assertEqual(machine.call_thumb(glyph_fn, FB4_ADDR, 10, 40, cp, 0xFFFF,
                                            0, 1, FONT_ADVANCE_ADDR,
                                            count=20_000_000), 0)
        # The FSX plugin loader owns and closes this handle after unmount.
        package_path.unlink()


if __name__ == "__main__":
    unittest.main(verbosity=2)

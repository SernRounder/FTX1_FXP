#!/usr/bin/env python3
"""Build and inspect paged FTX1 4-bit antialiased font files."""
from __future__ import annotations

import argparse
import ast
import os
import json
import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

from PIL import Image, ImageDraw, ImageFont

MAGIC = b"FTX1"
VERSION = 1
HEADER_BYTES = 64
PAGE_GLYPHS = 32
HEADER = struct.Struct("<4sHHIIIIIHHIIIIIIII")
RANGE = struct.Struct("<IHI")  # start codepoint, run length, first glyph ordinal
SIZE = struct.Struct("<HHIII")
PAGE = struct.Struct("<IHH")  # file offset, encoded size (high bit = stored raw), raw size
GLYPH = struct.Struct("<BBbbBBH")
MAX_PAGE_RAW = 0x1800
TECHNICAL = "≥≤±°µΩ→←"
FULLWIDTH = "　，。．・：；？！゛゜´｀¨＾￣＿ヽヾゝゞ〃仝々〆〇ー—―‐／＼～∥｜…‥‘’“”（）〔〕［］｛｝〈〉《》「」『』【】＋－×÷＝≠＜＞≦≧∞∴♂♀℃￥＄￠￡％＃＆＊＠§☆★○●◎◇◆□■△▲▽▼※〒〓"


def find_noto_cjk() -> tuple[Path, int]:
    external_dir = os.environ.get("FSX_FONTS_DIR")
    if external_dir:
        path = Path(external_dir) / "NotoSansCJK-Regular.ttc"
        if not path.is_file():
            raise FileNotFoundError(f"外置 Noto CJK 字体缺失：{path}")
        return path, 2
    candidates = (
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc", 2),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),
        ("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", 2),
    )
    for filename, index in candidates:
        path = Path(filename)
        if path.is_file():
            return path, index
    raise FileNotFoundError("Noto Sans CJK SC is not installed")


@dataclass(frozen=True)
class FontFace:
    path: Path
    index: int
    name: str
    license: str


def discover_font_faces(font_path: Path | None = None,
                        ttc_index: int | None = None) -> list[FontFace]:
    """Return the primary CJK face followed by installed Latin fallback faces."""
    path, default_index = find_noto_cjk()
    primary_path = font_path or path
    primary_index = default_index if ttc_index is None else ttc_index
    faces = [FontFace(primary_path, primary_index, "Noto Sans CJK SC",
                      "SIL Open Font License 1.1")]
    external_dir = os.environ.get("FSX_FONTS_DIR")
    fallback_candidates = (
        (str(Path(external_dir) / "NotoSans-Regular.ttf") if external_dir else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", 0,
         "Noto Sans Regular", "SIL Open Font License 1.1"),
        (str(Path(external_dir) / "DejaVuSans.ttf") if external_dir else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0,
         "DejaVu Sans", "Bitstream Vera license; DejaVu changes are public domain"),
    )
    for filename, index, name, license_name in fallback_candidates:
        fallback_path = Path(filename)
        if external_dir and not fallback_path.is_file():
            raise FileNotFoundError(f"外置字体缺失：{fallback_path}")
        if fallback_path.is_file() and (fallback_path, index) != (primary_path, primary_index):
            faces.append(FontFace(fallback_path, index, name, license_name))
    return faces


def font_cmap(face: FontFace) -> set[int]:
    """Read real Unicode cmap entries; fail closed if cmap inspection is unavailable."""
    try:
        from fontTools.ttLib import TTFont
    except ImportError as exc:
        raise RuntimeError("fontTools is required to validate font cmap coverage") from exc
    font = TTFont(str(face.path), fontNumber=face.index, lazy=True)
    try:
        best = font.getBestCmap() or {}
        return {cp for cp, glyph_name in best.items()
                if glyph_name != ".notdef" and font.getGlyphID(glyph_name) != 0}
    finally:
        font.close()


def resolve_font_coverage(codepoints: Iterable[int],
                          faces: list[FontFace]) -> tuple[dict[int, int], list[int]]:
    """Map codepoints to the first face with a real cmap glyph and return missing ones."""
    cmaps = [font_cmap(face) for face in faces]
    assignments: dict[int, int] = {}
    missing: list[int] = []
    for cp in sorted(set(codepoints)):
        face_index = next((i for i, cmap in enumerate(cmaps) if cp in cmap), None)
        if face_index is None:
            missing.append(cp)
        else:
            assignments[cp] = face_index
    return assignments, missing


def _decode_pair(codec: str, first: int, second: int) -> int | None:
    try:
        value = bytes((first, second)).decode(codec)
    except (UnicodeDecodeError, LookupError):
        return None
    return ord(value) if len(value) == 1 else None


def charset_codepoints(charset: str) -> set[int]:
    if charset == "default":
        # C0/C1 controls are not renderable text, and Pillow's RAQM layout
        # rejects some of them (notably U+0085). Include printable ASCII and
        # the printable Latin-1 block instead.
        cps = set(range(0x20, 0x7F)) | set(range(0xA0, 0x100))
        cps.update(range(0x370, 0x400))
        cps.update(range(0x400, 0x500))
        cps.update(map(ord, TECHNICAL + FULLWIDTH))
        for lead in range(0xA1, 0xF8):
            for trail in range(0xA1, 0xFF):
                cp = _decode_pair("gb2312", lead, trail)
                if cp is not None:
                    cps.add(cp)
        return cps
    if charset == "gbk":
        cps = set(range(0x20, 0x7F)) | set(range(0xA0, 0x100))
        for lead in range(0x81, 0xFF):
            for trail in range(0x40, 0xFF):
                if trail == 0x7F:
                    continue
                cp = _decode_pair("gbk", lead, trail)
                if cp is not None:
                    cps.add(cp)
        return cps
    if charset == "gb18030-bmp":
        cps: set[int] = set()
        for cp in range(0x10000):
            try:
                encoded = chr(cp).encode("gb18030")
                if encoded.decode("gb18030") == chr(cp):
                    cps.add(cp)
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
        return cps
    raise ValueError(f"unsupported charset: {charset}")


def collect_source_string_sources(root: Path) -> list[tuple[str, str]]:
    strings: list[tuple[str, str]] = []
    paths = [*root.joinpath("apps").rglob("*.c"), *root.joinpath("apps").rglob("*.h")]
    paths += [
        root / "impl" / "fsx.c",
        root / "impl" / "fsx_shell.c",
        root / "impl" / "fsx_v3_module.c",
        root / "impl" / "fsx_strings.h",
    ]
    paths += list((root / "apps" / "about").glob("about_*.txt"))
    for path in paths:
        relative = path.relative_to(root)
        if not path.is_file() or any(part in ("tmp", "__pycache__") for part in relative.parts):
            continue
        source = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix.lower() in (".c", ".h"):
            source = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)
            for literal in re.findall(r'"(?:\\.|[^"\\])*"', source):
                try:
                    value = ast.literal_eval(literal)
                except (SyntaxError, ValueError):
                    continue
                if isinstance(value, str) and value.strip():
                    strings.append((value, relative.as_posix()))
        else:
            if source.strip():
                strings.append((source, relative.as_posix()))
    manifest = root / "apps" / "plugin_manifest.json"
    if manifest.is_file():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        for app in data.get("apps", []):
            for value in app.values():
                if isinstance(value, str):
                    if value.strip():
                        strings.append((value, "apps/plugin_manifest.json"))
    return strings


def collect_source_strings(root: Path) -> set[str]:
    return {value for value, _source in collect_source_string_sources(root)}


def _is_renderable_source_character(ch: str) -> bool:
    cp = ord(ch)
    return cp >= 0x20 and not 0x7F <= cp < 0xA0 and not ch.isspace()


def collect_source_codepoint_sources(root: Path) -> dict[int, set[str]]:
    sources: dict[int, set[str]] = {}
    for value, source in collect_source_string_sources(root):
        for ch in value:
            if _is_renderable_source_character(ch):
                sources.setdefault(ord(ch), set()).add(source)
    return sources


def collect_source_codepoints(root: Path) -> set[int]:
    return set(collect_source_codepoint_sources(root))


def pack_rle(raw: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(raw):
        run = 1
        while i + run < len(raw) and raw[i + run] == raw[i] and run < 130:
            run += 1
        if run >= 3:
            out.extend((0x80 | (run - 3), raw[i]))
            i += run
            continue
        start = i
        i += run
        while i < len(raw) and i - start < 128:
            next_run = 1
            while i + next_run < len(raw) and raw[i + next_run] == raw[i] and next_run < 3:
                next_run += 1
            if next_run >= 3:
                break
            take = min(next_run, 128 - (i - start))
            i += take
            if take < next_run:
                break
        literal = raw[start:i]
        out.append(len(literal) - 1)
        out.extend(literal)
    return bytes(out)


def unpack_rle(data: bytes, expected_size: int) -> bytes:
    out = bytearray()
    i = 0
    while i < len(data):
        token = data[i]
        i += 1
        if token < 0x80:
            count = token + 1
            if i + count > len(data):
                raise ValueError("truncated literal run")
            out.extend(data[i:i + count])
            i += count
        else:
            count = (token & 0x7F) + 3
            if i >= len(data):
                raise ValueError("truncated repeat run")
            out.extend(bytes((data[i],)) * count)
            i += 1
        if len(out) > expected_size:
            raise ValueError("page expands beyond declared size")
    if len(out) != expected_size:
        raise ValueError("page output length mismatch")
    return bytes(out)


def rasterize(font: ImageFont.FreeTypeFont, cp: int, raster_px: int) -> tuple[int, int, int, int, int, bytes]:
    ch = chr(cp)
    bbox = font.getbbox(ch, anchor="la")
    advance = int(round(font.getlength(ch)))
    if advance < 1:
        advance = max(4, raster_px // 2)
    if bbox is None or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
        return 0, 0, 0, 0, min(255, advance), b""
    left, top, right, bottom = bbox
    width = min(64, right - left)
    height = min(64, bottom - top)
    image = Image.new("L", (width, height), 0)
    ImageDraw.Draw(image).text((-left, -top), ch, fill=255, font=font, anchor="la")
    pixels = image.load()
    row_bytes = (width + 1) // 2
    bits = bytearray(row_bytes * height)
    for y in range(height):
        for x in range(width):
            alpha = min(15, (pixels[x, y] + 8) // 17)
            pos = y * row_bytes + (x >> 1)
            bits[pos] |= alpha << 4 if (x & 1) == 0 else alpha
    return (width, height, max(-128, min(127, left)), max(-128, min(127, top)),
            min(255, advance), bytes(bits))


def make_ranges(codepoints: list[int]) -> list[tuple[int, int, int]]:
    rows: list[tuple[int, int, int]] = []
    start = previous = codepoints[0]
    first = 0
    for index, cp in enumerate(codepoints[1:], 1):
        if cp != previous + 1:
            if previous - start + 1 > 0xFFFF:
                raise ValueError("FTX1 codepoint range exceeds 65535 glyphs")
            rows.append((start, previous - start + 1, first))
            start, first = cp, index
        previous = cp
    if previous - start + 1 > 0xFFFF:
        raise ValueError("FTX1 codepoint range exceeds 65535 glyphs")
    rows.append((start, previous - start + 1, first))
    return rows


def build_font(output: Path, codepoints: Iterable[int], font_path: Path | None = None,
               ttc_index: int | None = None, *,
               default_codepoints: Iterable[int] | None = None,
               required_sources: Mapping[int, Iterable[str]] | None = None) -> dict[str, object]:
    requested = {cp for cp in codepoints if 0 <= cp <= 0x10FFFF}
    source_map = {cp: sorted(set(sources)) for cp, sources in (required_sources or {}).items()}
    requested.update(cp for cp in source_map if 0 <= cp <= 0x10FFFF)
    default_set = ({cp for cp in default_codepoints if 0 <= cp <= 0x10FFFF}
                   if default_codepoints is not None else set())
    if default_codepoints is None:
        # Explicit character sets and debug subsets are strict unless the caller
        # separately marks them as default-only candidates.
        source_map.update({cp: ["requested character set"] for cp in requested
                           if cp not in source_map})
    if not requested:
        raise ValueError("character set is empty")
    faces = discover_font_faces(font_path, ttc_index)
    assignments, missing = resolve_font_coverage(requested, faces)
    missing_set = set(missing)
    missing_source = sorted(set(source_map) & missing_set)
    if missing_source:
        details = []
        for cp in missing_source:
            locations = ", ".join(source_map.get(cp, ())) or "unknown source"
            details.append(f"U+{cp:04X} at {locations}")
        raise ValueError("font coverage failed for source characters: " + "; ".join(details))
    missing_default = sorted((default_set - set(source_map)) & missing_set)
    if missing_default:
        examples = ", ".join(f"U+{cp:04X}" for cp in missing_default[:24])
        suffix = " …" if len(missing_default) > 24 else ""
        print(f"Dropped {len(missing_default)} default-only codepoints with no real glyph: "
              f"{examples}{suffix}")
    cps = sorted(set(requested) - missing_set)
    if not cps:
        raise ValueError("character set has no glyphs in the primary or fallback fonts")
    used_face_indices = sorted({assignments[cp] for cp in cps})
    print("Font cmap order: " + " -> ".join(face.name for face in faces))
    print("Font faces used: " + ", ".join(faces[i].name for i in used_face_indices))
    ranges = make_ranges(cps)
    size_specs = ((14, 18, 13), (18, 22, 16))
    pages_by_size: list[list[tuple[bytes, int, int, int]]] = []
    for _px, _line, raster_px in size_specs:
        fonts = [ImageFont.truetype(str(face.path), raster_px, index=face.index)
                 for face in faces]
        pages: list[tuple[bytes, int, int, int]] = []
        for start in range(0, len(cps), PAGE_GLYPHS):
            page_cps = cps[start:start + PAGE_GLYPHS]
            glyph_data = bytearray()
            bitmaps = bytearray()
            for cp in page_cps:
                font = fonts[assignments[cp]]
                width, height, xoff, yoff, advance, bits = rasterize(font, cp, raster_px)
                data_off = 4 + len(page_cps) * GLYPH.size + len(bitmaps)
                if data_off > 0xFFFF:
                    raise ValueError("glyph page data offset exceeds FTX1 limit")
                glyph_data.extend(GLYPH.pack(width, height, xoff, yoff,
                                             advance, 0, data_off))
                bitmaps.extend(bits)
            raw = struct.pack("<HH", len(page_cps), 0) + glyph_data + bitmaps
            if len(raw) > MAX_PAGE_RAW:
                raise ValueError(f"page exceeds {MAX_PAGE_RAW} B: {len(raw)} B")
            packed = pack_rle(raw)
            if len(packed) >= len(raw):
                packed = raw
                page_flags = 1
            else:
                page_flags = 0
            pages.append((packed, len(raw), zlib.crc32(raw) & 0xFFFFFFFF, page_flags))
        pages_by_size.append(pages)

    range_offset = HEADER_BYTES
    size_offset = range_offset + len(ranges) * RANGE.size
    dir_offset = size_offset + len(size_specs) * SIZE.size
    page_dir_offsets: list[int] = []
    next_dir = dir_offset
    page_counts = (len(pages_by_size[0]), len(pages_by_size[1]))
    for count in page_counts:
        page_dir_offsets.append(next_dir)
        next_dir += count * PAGE.size
    data_offset = next_dir
    index_bytes = data_offset - HEADER_BYTES
    page_offsets: list[list[int]] = [[], []]
    file_cursor = data_offset
    for size_index, pages in enumerate(pages_by_size):
        for packed, _raw_size, _raw_crc, _flags in pages:
            page_offsets[size_index].append(file_cursor)
            file_cursor += 4 + len(packed)  # raw CRC then raw or RLE bytes

    index = bytearray()
    for row in ranges:
        index.extend(RANGE.pack(*row))
    for (px, line_h, _raster), page_count, dir_off in zip(size_specs, page_counts, page_dir_offsets):
        index.extend(SIZE.pack(px, line_h, len(cps), page_count, dir_off))
    for size_index, pages in enumerate(pages_by_size):
        for page_index, (packed, raw_size, _raw_crc, flags) in enumerate(pages):
            encoded_size = len(packed) | (0x8000 if flags else 0)
            index.extend(PAGE.pack(page_offsets[size_index][page_index], encoded_size, raw_size))
    if len(index) != index_bytes:
        raise AssertionError("FTX1 index layout mismatch")
    payload = bytearray()
    for size_index, pages in enumerate(pages_by_size):
        for packed, _raw_size, raw_crc, _flags in pages:
            payload.extend(struct.pack("<I", raw_crc))
            payload.extend(packed)
    index_crc = zlib.crc32(index) & 0xFFFFFFFF
    file_size = data_offset + len(payload)
    header = bytearray(HEADER.pack(MAGIC, VERSION, HEADER_BYTES, 0, 0x10FFFF,
                                   file_size, len(cps), len(ranges), len(size_specs),
                                   PAGE_GLYPHS, range_offset, size_offset, index_bytes,
                                   index_crc, data_offset, 0, 0, 0))
    struct.pack_into("<I", header, 60, zlib.crc32(header) & 0xFFFFFFFF)
    blob = bytes(header + index + payload)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(blob)
    info = inspect_font(blob)
    info.update({
        "path": str(output),
        "font_source": faces[0].path.name,
        "fonts_used": [{"name": faces[i].name, "path": str(faces[i].path),
                        "license": faces[i].license} for i in used_face_indices],
        "fallback_search_order": [{"name": face.name, "path": str(face.path),
                                   "license": face.license} for face in faces[1:]],
        "requested_glyph_count": len(requested),
        "dropped_default_codepoints": missing_default,
        "source_required_glyph_count": len(source_map),
    })
    print(f"Built {output.name}: {len(blob)} B, {len(cps)} glyphs, {len(ranges)} ranges, "
          f"index={index_bytes} B, CRC={info['index_crc32']}")
    return info


def _make_raw_page(font: ImageFont.FreeTypeFont, cps: list[int], raster_px: int) -> bytes:
    entries = bytearray()
    bitmaps = bytearray()
    for cp in cps:
        width, height, xoff, yoff, advance, bits = rasterize(font, cp, raster_px)
        data_off = 4 + len(cps) * GLYPH.size + len(bitmaps)
        entries.extend(GLYPH.pack(width, height, xoff, yoff,
                                  advance, 0, data_off))
        bitmaps.extend(bits)
    return struct.pack("<HH", len(cps), 0) + entries + bitmaps


def inspect_font(blob: bytes) -> dict[str, object]:
    if len(blob) < HEADER_BYTES:
        raise ValueError("FTX1 header truncated")
    (magic, version, header_bytes, flags, unicode_max, file_size, glyph_count,
     range_count, size_count, page_glyphs, range_offset, size_offset,
     index_bytes, index_crc, data_offset, reserved0, reserved1, header_crc) = HEADER.unpack_from(blob)
    header = bytearray(blob[:HEADER_BYTES])
    struct.pack_into("<I", header, 60, 0)
    if magic != MAGIC or version != VERSION or header_bytes != HEADER_BYTES:
        raise ValueError("invalid FTX1 magic/version/header size")
    if flags or reserved0 or reserved1 or unicode_max != 0x10FFFF or page_glyphs == 0:
        raise ValueError("unsupported FTX1 flags or reserved fields")
    if zlib.crc32(header) & 0xFFFFFFFF != header_crc:
        raise ValueError("FTX1 header CRC mismatch")
    if file_size != len(blob) or data_offset != HEADER_BYTES + index_bytes:
        raise ValueError("FTX1 file length or index bounds invalid")
    if range_offset != HEADER_BYTES or size_offset != range_offset + range_count * RANGE.size:
        raise ValueError("FTX1 range table bounds invalid")
    if size_offset + size_count * SIZE.size > data_offset or glyph_count == 0:
        raise ValueError("FTX1 size table bounds invalid")
    index = blob[HEADER_BYTES:data_offset]
    if zlib.crc32(index) & 0xFFFFFFFF != index_crc:
        raise ValueError("FTX1 index CRC mismatch")
    ranges = [RANGE.unpack_from(blob, range_offset + i * RANGE.size) for i in range(range_count)]
    expected_first = 0
    previous_end = -1
    for start, count, first in ranges:
        if count == 0 or start > unicode_max or start + count - 1 > unicode_max or first != expected_first or start <= previous_end:
            raise ValueError("FTX1 codepoint range/index bounds invalid")
        expected_first += count
        previous_end = start + count - 1
    if expected_first != glyph_count:
        raise ValueError("FTX1 codepoint ranges do not cover glyph count")
    size_rows = []
    expected_dir_offset = size_offset + size_count * SIZE.size
    previous_page_end = data_offset
    for i in range(size_count):
        px, line_h, count, pages, dir_off = SIZE.unpack_from(blob, size_offset + i * SIZE.size)
        if px == 0 or line_h == 0 or count != glyph_count or pages != (count + page_glyphs - 1) // page_glyphs:
            raise ValueError("FTX1 size entry is invalid")
        if dir_off != expected_dir_offset or dir_off + pages * PAGE.size > data_offset:
            raise ValueError("FTX1 page index bounds invalid")
        expected_dir_offset += pages * PAGE.size
        for page_i in range(pages):
            page_off, encoded_size, raw_size = PAGE.unpack_from(blob, dir_off + page_i * PAGE.size)
            comp_size = encoded_size & 0x7FFF
            if raw_size < 4 or raw_size > MAX_PAGE_RAW or comp_size == 0:
                raise ValueError("FTX1 page descriptor invalid")
            if page_off < data_offset or page_off + 4 + comp_size > file_size:
                raise ValueError("FTX1 page data index out of bounds")
            if page_off < previous_page_end:
                raise ValueError("FTX1 page data overlaps or is out of order")
            previous_page_end = page_off + 4 + comp_size
            expected_crc = struct.unpack_from("<I", blob, page_off)[0]
            payload = blob[page_off + 4:page_off + 4 + comp_size]
            raw = payload if encoded_size & 0x8000 else unpack_rle(payload, raw_size)
            if len(raw) != raw_size or zlib.crc32(raw) & 0xFFFFFFFF != expected_crc:
                raise ValueError("FTX1 page CRC mismatch")
            expected_page_glyphs = min(page_glyphs, glyph_count - page_i * page_glyphs)
            if len(raw) < 4 or struct.unpack_from("<HH", raw) != (expected_page_glyphs, 0):
                raise ValueError("FTX1 page glyph header invalid")
            table_end = 4 + expected_page_glyphs * GLYPH.size
            if table_end > raw_size:
                raise ValueError("FTX1 page glyph table exceeds page")
            for glyph_i in range(expected_page_glyphs):
                width, height, _xoff, _yoff, _advance, flags, data_off = GLYPH.unpack_from(
                    raw, 4 + glyph_i * GLYPH.size)
                bitmap_bytes = ((width + 1) // 2) * height
                if (flags != 0 or data_off < table_end or data_off > raw_size or
                        bitmap_bytes > raw_size - data_off):
                    raise ValueError("FTX1 glyph data bounds invalid")
        size_rows.append({"px": px, "line_h": line_h, "glyphs": count, "pages": pages})
    if expected_dir_offset != data_offset or previous_page_end != file_size:
        raise ValueError("FTX1 directory or payload bounds invalid")
    return {"magic": MAGIC.decode("ascii"), "version": version, "file_size": file_size,
            "glyph_count": glyph_count, "range_count": range_count, "page_glyphs": page_glyphs,
            "index_bytes": index_bytes, "index_crc32": f"0x{index_crc:08X}",
            "header_crc32": f"0x{header_crc:08X}", "sizes": size_rows}


def _chars_from_file(path: Path) -> set[int]:
    text = path.read_text(encoding="utf-8-sig")
    return {ord(ch) for ch in text if not ch.isspace()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--charset", choices=("default", "gbk", "gb18030-bmp"), default="default")
    parser.add_argument("--charset-file", type=Path, help="UTF-8 file containing characters to include")
    parser.add_argument("--subset", action="store_true", help="debug mode: generate only source-used characters")
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--font", type=Path)
    parser.add_argument("--ttc-index", type=int)
    parser.add_argument("--inspect", type=Path, help="validate an existing FTX1 file and print metadata")
    args = parser.parse_args()
    if args.inspect:
        print(json.dumps(inspect_font(args.inspect.read_bytes()), ensure_ascii=False, indent=2))
        return
    source_map = collect_source_codepoint_sources(args.source_root)
    if args.subset:
        cps = set(source_map)
        default_cps: set[int] = set()
    else:
        default_cps = charset_codepoints(args.charset)
        cps = set(default_cps)
        cps.update(source_map)
    if args.charset_file:
        file_cps = _chars_from_file(args.charset_file)
        cps.update(file_cps)
        for cp in file_cps:
            source_map.setdefault(cp, set()).add(str(args.charset_file))
    meta = build_font(args.output, cps, args.font, args.ttc_index,
                      default_codepoints=default_cps, required_sources=source_map)
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

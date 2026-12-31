"""Boot-screen version caption of the Chinese DISPLAY image.

The baseline already contains the drawing code and a bitmap block behind the CJK
font. Only the block's data is regenerated here: the bitmap keeps its width and
the block keeps its length, so no boot code changes. The English image has neither font nor block, so the resident
platform code draws a small 1-bit bitmap there instead (see hooks.S).
"""
from __future__ import annotations

import io
import re
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

CAPTION_OFFSET = 0x4BD4A0
FONT_OFFSET, FONT_END = 0x2D0010, 0x4BD484
FONT_SIZE = 15
CAPTION_PREFIX = "简中免费开源"
CAPTION_PREFIX_EN = "Free & Open Source "
LOGO_WIDTH, LOGO_HEIGHT = 486, 56
CAPTION_BELOW_LOGO_TOP = 69
HEADER = struct.Struct("<4sIIIHHHHII")
RUN_OFFSET = 0x20


def firmware_version(shell_source: Path) -> str:
    """The About page is the single source of the displayed version."""
    found = re.findall(r'"FSX (v\d+\.\d+\.\d+[a-z]?)"', shell_source.read_text(encoding="utf-8"))
    if len(found) != 1:
        raise ValueError(f"Expected one About version in {shell_source}, found {found}")
    return found[0]


def _crc32(data: bytes, table: tuple[int, ...]) -> int:
    crc = 0
    for byte in data:
        crc = table[(crc ^ byte) & 0xFF] ^ (crc >> 8)
    return crc


def _header(payload: bytes) -> tuple[int, int, int, int, int, int, int]:
    magic, crc, length, table, width, height, count, _zero, runs, pixels = HEADER.unpack_from(
        payload, CAPTION_OFFSET)
    if magic != b"CAP1" or runs != RUN_OFFSET or table != length + 0x10:
        raise ValueError("The image has no boot caption block")
    return crc, length, table, width, height, count, pixels


def _table(payload: bytes, table: int) -> tuple[int, ...]:
    return struct.unpack_from("<256I", payload, CAPTION_OFFSET + table)


def decode_caption(payload: bytes) -> list[tuple[int, int]]:
    """Return the runs of the stored caption after checking its CRC, as the boot code does."""
    crc, _length, table, _width, _height, count, _pixels = _header(payload)
    data = payload[CAPTION_OFFSET + 0x10:CAPTION_OFFSET + table]
    if _crc32(data, _table(payload, table)) != crc:
        raise ValueError("Boot caption CRC mismatch")
    return [struct.unpack_from("<HH", payload, CAPTION_OFFSET + RUN_OFFSET + 4 * i)
            for i in range(count)]


def render_runs(payload: bytes, version: str) -> list[tuple[int, int]]:
    """Rasterize the caption with the image's own font, centred in the existing bitmap."""
    *_rest, width, height, _count, _pixels = _header(payload)
    text = CAPTION_PREFIX + version
    font = ImageFont.truetype(io.BytesIO(payload[FONT_OFFSET:FONT_END]), FONT_SIZE)
    left, top, right, bottom = font.getbbox(text)
    if right - left > width or bottom - top > height:
        raise ValueError(f"Boot caption {text!r} does not fit {width}x{height}")
    image = Image.new("L", (width, height), 0)
    ImageDraw.Draw(image).text(((width - (right - left)) // 2 - left, -top), text,
                               font=font, fill=255)
    raw = image.tobytes()
    runs: list[tuple[int, int]] = []
    for y in range(height):
        x = 0
        while x < width:
            start = x
            while x < width and raw[y * width + x] > 128:
                x += 1
            if x > start:
                runs.append((y * width + start, x - start))
            x += 1
    return runs


def english_bitmap(font_payload: bytes, version: str) -> tuple[int, int, bytes]:
    """Return width, height and MSB-first rows, using the font of the Chinese image."""
    text = CAPTION_PREFIX_EN + version
    font = ImageFont.truetype(io.BytesIO(font_payload[FONT_OFFSET:FONT_END]), FONT_SIZE)
    left, top, right, bottom = font.getbbox(text)
    width, height = right - left, bottom - top
    if width > LOGO_WIDTH:
        raise ValueError(f"Boot caption {text!r} is wider than the logo")
    image = Image.new("L", (width, height), 0)
    ImageDraw.Draw(image).text((-left, -top), text, font=font, fill=255)
    raw = image.tobytes()
    row_bytes = (width + 7) // 8
    rows = bytearray(row_bytes * height)
    for y in range(height):
        for x in range(width):
            if raw[y * width + x] > 128:
                rows[y * row_bytes + x // 8] |= 0x80 >> (x % 8)
    return width, height, bytes(rows)


def english_include(font_payload: bytes, version: str) -> str:
    """Assembler definitions for the boot caption in hooks.S."""
    width, height, rows = english_bitmap(font_payload, version)
    data = "\n".join("    .byte " + ", ".join(f"0x{b:02X}" for b in rows[i:i + 16])
                     for i in range(0, len(rows), 16))
    return (f".equ CAPTION_W, {width}\n.equ CAPTION_H, {height}\n"
            f".equ CAPTION_ROW_BYTES, {(width + 7) // 8}\n"
            f".equ CAPTION_DX, {(LOGO_WIDTH - width) // 2}\n"
            f".equ CAPTION_DY, {CAPTION_BELOW_LOGO_TOP}\n"
            f".macro CAPTION_BITS\n{data}\n.endm\n")


def build_caption(payload: bytes, version: str) -> bytes:
    """Return replacement bytes for the caption header and data (the CRC table is unchanged)."""
    _crc, length, table, width, height, _count, _pixels = _header(payload)
    runs = render_runs(payload, version)
    pixels = RUN_OFFSET + 4 * len(runs)
    body = b"".join(struct.pack("<HH", *run) for run in runs)
    body += b"\xFF\xFF" * sum(size for _start, size in runs)
    room = table - RUN_OFFSET
    if len(body) > room:
        raise ValueError(f"Boot caption needs {len(body)} B, only {room} B available")
    body += b"\x00" * (room - len(body))
    descriptor = struct.pack("<HHHHII", width, height, len(runs), 0, RUN_OFFSET, pixels)
    crc = _crc32(descriptor + body, _table(payload, table))
    return struct.pack("<4sIII", b"CAP1", crc, length, table) + descriptor + body

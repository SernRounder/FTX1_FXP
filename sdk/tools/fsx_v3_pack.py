#!/usr/bin/env python3
"""Pack and inspect the fixed-address FSX v3 app and runtime module formats."""
from __future__ import annotations

import argparse
import json
import struct
import sys
import zlib
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from elf32 import Elf32

APP_MAGIC = b"FXV3"
MODULE_MAGIC = b"F3SY"
APP_HEADER_BYTES = 272
MODULE_HEADER_BYTES = 40
APP_LOAD_ADDR = 0x607E8B40
APP_MAX_BYTES = 0x000C0000
MODULE_LOAD_ADDR = 0x60904780
MODULE_SLOT_BYTES = 0x00018000
PLATFORM_VERSION = 0x00030106
DEFAULT_MIN_PLATFORM = 0x00030001
ABI_VERSION = 0x0301
CAPS_STAGE1 = 0xDFF
CAP_RTOS_TASKS = 1 << 5
CAP_RADIO_CONTROL = 1 << 12
CAP_TX = 1 << 13
CAP_CW = 1 << 14
CAP_SWR_SCAN = 1 << 15
CAP_AUDIO_RING = 1 << 16
CAP_SCOPE = 1 << 17
CAP_CAT_RPC = 1 << 18
CAP_RTOS_SYNC = 1 << 19
CAP_USB_TRANSPORT = 1 << 20
CAPS_SUPPORTED = (CAPS_STAGE1 | CAP_RADIO_CONTROL | CAP_TX | CAP_CW |
                  CAP_SWR_SCAN | CAP_AUDIO_RING | CAP_SCOPE | CAP_CAT_RPC |
                  CAP_RTOS_SYNC | CAP_USB_TRANSPORT)
LANG_ZH = 1
LANG_EN = 2
LANG_BOTH = 3
ICON_MAGIC = b"ICO1"
ICON_BYTES = 12304


def classify_magic(magic: bytes) -> str:
    if magic == b"FXA1":
        return "v1"
    if magic == APP_MAGIC:
        return "v3"
    if magic == b"FXP2":
        return "v2-unsupported"
    return "unknown"


def _field(value: str, max_bytes: int, label: str, required: bool) -> bytes:
    encoded = value.encode("utf-8")
    if "\x00" in value or len(encoded) > max_bytes - 1 or (required and not encoded):
        raise ValueError(f"{label} must be UTF-8 and fit in {max_bytes - 1} bytes")
    return encoded.ljust(max_bytes, b"\0")


def png_to_icon(path: Path) -> bytes:
    image = Image.open(path).convert("RGBA")
    if image.size != (64, 64):
        resampling = getattr(Image, "Resampling", Image).LANCZOS
        image = image.resize((64, 64), resampling)
    rgb = bytearray(64 * 64 * 2)
    alpha = bytearray(64 * 64)
    px = image.load()
    for y in range(64):
        for x in range(64):
            red, green, blue, a = px[x, y]
            color = ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)
            if color == 0 and a:
                color = 0x0841
            offset = (y * 64 + x)
            struct.pack_into("<H", rgb, offset * 2, color)
            alpha[offset] = a
    data = bytes(rgb + alpha)
    return struct.pack("<4sHHHHI", ICON_MAGIC, 64, 64, 1, 0,
                       zlib.crc32(data) & 0xFFFFFFFF) + data


def build_app_header(*, icon_offset: int, icon_size: int, code_offset: int,
                     code_size: int, bss_size: int, file_size: int,
                     entry_offset: int, flags: int, capabilities: int,
                     min_platform: int, language_bitmap: int,
                     name_zh: str, name_en: str,
                     summary_zh: str, summary_en: str,
                     payload_crc: int, font_offset: int = 0,
                     font_size: int = 0, font_crc: int = 0) -> bytes:
    header = bytearray(APP_HEADER_BYTES)
    struct.pack_into("<4sHHIIQIIIIIIIIIIII", header, 0,
                     APP_MAGIC, 2, APP_HEADER_BYTES, ABI_VERSION, flags,
                     capabilities, min_platform, APP_LOAD_ADDR, entry_offset,
                     code_offset, code_size, bss_size, icon_offset, icon_size,
                     file_size, payload_crc, 0, language_bitmap)
    header[72:104] = _field(name_zh, 32, "name_zh", bool(language_bitmap & 1))
    header[104:136] = _field(name_en, 32, "name_en", True)
    header[136:184] = _field(summary_zh, 48, "summary_zh", bool(language_bitmap & 1))
    header[184:232] = _field(summary_en, 48, "summary_en", True)
    struct.pack_into("<IIII", header, 232, font_offset, font_size, font_crc, 0)
    header[248:272] = bytes(24)
    struct.pack_into("<I", header, 64, zlib.crc32(header) & 0xFFFFFFFF)
    return bytes(header)


def extract_flat_elf(path: Path, start_name: str, end_name: str,
                     bss_start_name: str, bss_end_name: str,
                     entry_name: str, section_names: tuple[str, ...]) -> tuple[bytes, int, int, int, bool]:
    elf = Elf32(path)
    symbols = elf.symbols()
    start = symbols[start_name]
    end = symbols[end_name]
    bss_start = symbols[bss_start_name]
    bss_end = symbols[bss_end_name]
    entry_symbol = symbols[entry_name]
    if end < start or bss_start < end or bss_end < bss_start:
        raise ValueError("invalid ELF load/BSS bounds")
    # The loader clears BSS at load_addr + code_size. Include alignment bytes
    # between load_end and bss_start so that this address is the ELF's real BSS
    # start, just as fxa_pack does for v1/v2 applications.
    image = bytearray(bss_start - start)
    for name in section_names:
        try:
            section_addr, data = elf.section(name)
        except ValueError:
            continue
        if not data:
            continue
        offset = section_addr - start
        if offset < 0 or offset + len(data) > end - start:
            raise ValueError(f"section {name} lies outside the image bounds")
        image[offset:offset + len(data)] = data
    return bytes(image), start, (entry_symbol & ~1) - start, bss_end - bss_start, bool(entry_symbol & 1)


def pack_app(elf_path: Path, output: Path, *, name_zh: str, name_en: str,
             summary_zh: str, summary_en: str, capabilities: int = CAPS_STAGE1,
             min_platform: int = DEFAULT_MIN_PLATFORM, icon_path: Path | None = None,
             font_package: Path | None = None,
             trusted_diagnostic: bool = False) -> dict[str, object]:
    code, load_addr, entry_offset, bss_size, thumb = extract_flat_elf(
        elf_path, "__v3_app_start", "__v3_app_load_end", "__v3_bss_start",
        "__v3_bss_end", "app_main", (".text", ".rodata", ".data"))
    if load_addr != APP_LOAD_ADDR or not code or entry_offset >= len(code):
        raise ValueError("ELF must be linked to the v3 B0 base with an in-image app_main")
    if len(code) + bss_size > APP_MAX_BYTES:
        raise ValueError("v3 app code+BSS exceeds the 768 KiB B0 span")
    icon = png_to_icon(icon_path) if icon_path else b""
    font_blob = font_package.read_bytes() if font_package else b""
    icon_offset = APP_HEADER_BYTES if icon else 0
    code_offset = APP_HEADER_BYTES + len(icon)
    font_offset = code_offset + len(code) if font_blob else 0
    file_size = code_offset + len(code) + len(font_blob)
    flags = 2 | (1 if thumb else 0) | (4 if trusted_diagnostic else 0)
    if capabilities & ~CAPS_SUPPORTED:
        raise ValueError("requested capability is not implemented")
    if min_platform > PLATFORM_VERSION:
        raise ValueError("minimum platform version exceeds the platform version")
    header = build_app_header(
        icon_offset=icon_offset, icon_size=len(icon), code_offset=code_offset,
        code_size=len(code), bss_size=bss_size, file_size=file_size,
        entry_offset=entry_offset, flags=flags, capabilities=capabilities,
        min_platform=min_platform, language_bitmap=LANG_BOTH,
        name_zh=name_zh, name_en=name_en, summary_zh=summary_zh,
        summary_en=summary_en, payload_crc=zlib.crc32(code) & 0xFFFFFFFF,
        font_offset=font_offset, font_size=len(font_blob),
        font_crc=zlib.crc32(font_blob) & 0xFFFFFFFF if font_blob else 0)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(header + icon + code + font_blob)
    return inspect_app(output)


def inspect_app(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    if len(data) < APP_HEADER_BYTES:
        raise ValueError("short v3 app header")
    header = bytearray(data[:APP_HEADER_BYTES])
    fields = struct.unpack_from("<4sHHIIQIIIIIIIIIIII", header, 0)
    (magic, fmt, header_size, abi, flags, caps, min_platform, load_addr,
     entry_offset, code_offset, code_size, bss_size, icon_offset, icon_size,
     file_size, payload_crc, header_crc, language_bitmap) = fields
    struct.pack_into("<I", header, 64, 0)
    if magic != APP_MAGIC or fmt != 2 or header_size != APP_HEADER_BYTES or abi != ABI_VERSION:
        raise ValueError("unsupported v3 app magic, format, or ABI")
    if (zlib.crc32(header) & 0xFFFFFFFF) != header_crc:
        raise ValueError("v3 app header CRC mismatch")
    if file_size != len(data) or load_addr != APP_LOAD_ADDR or \
       flags & ~7 or not (flags & 2):
        raise ValueError("v3 app file size, fixed load address, or flags invalid")
    if code_size == 0 or code_size + bss_size > APP_MAX_BYTES or entry_offset >= code_size:
        raise ValueError("v3 app image bounds invalid")
    if code_offset < APP_HEADER_BYTES or code_offset + code_size > file_size:
        raise ValueError("v3 app code range outside file")
    if caps & ~CAPS_SUPPORTED or min_platform > PLATFORM_VERSION:
        raise ValueError("v3 app requires unsupported capability or platform")
    if language_bitmap != LANG_BOTH:
        raise ValueError("v3 app language bitmap must contain English and may contain Chinese")
    if icon_size:
        if icon_size != ICON_BYTES or icon_offset < APP_HEADER_BYTES or icon_offset + icon_size > file_size:
            raise ValueError("v3 app icon bounds invalid")
        if not (icon_offset + icon_size <= code_offset or code_offset + code_size <= icon_offset):
            raise ValueError("v3 app icon overlaps code")
        icon_data = data[icon_offset:icon_offset + icon_size]
        magic_i, width, height, fmt_i, _reserved, icon_crc = struct.unpack_from("<4sHHHHI", icon_data, 0)
        if magic_i != ICON_MAGIC or width != 64 or height != 64 or fmt_i != 1 or \
           (zlib.crc32(icon_data[16:]) & 0xFFFFFFFF) != icon_crc:
            raise ValueError("v3 app icon header or CRC invalid")
    elif icon_offset != 0:
        raise ValueError("v3 app has an icon offset without icon data")
    code = data[code_offset:code_offset + code_size]
    if (zlib.crc32(code) & 0xFFFFFFFF) != payload_crc:
        raise ValueError("v3 app payload CRC mismatch")
    for start, width, required in ((72, 32, bool(language_bitmap & 1)),
                                   (104, 32, True),
                                   (136, 48, bool(language_bitmap & 1)),
                                   (184, 48, True)):
        field = data[start:start + width]
        if b"\0" not in field or (required and field[0] == 0):
            raise ValueError("v3 app bilingual metadata is invalid")
    font_offset, font_size, font_crc, font_flags = struct.unpack_from("<IIII", data, 232)
    if font_flags != 0:
        raise ValueError("v3 app reserved header bytes must be zero")
    if font_size:
        if font_offset < APP_HEADER_BYTES or font_offset > file_size or font_size > file_size - font_offset:
            raise ValueError("v3 app supplemental font bounds invalid")
        if font_offset < code_offset + code_size and code_offset < font_offset + font_size:
            raise ValueError("v3 app supplemental font overlaps code")
        if icon_size and font_offset < icon_offset + icon_size and icon_offset < font_offset + font_size:
            raise ValueError("v3 app supplemental font overlaps icon")
        if (zlib.crc32(data[font_offset:font_offset + font_size]) & 0xFFFFFFFF) != font_crc:
            raise ValueError("v3 app supplemental font CRC mismatch")
    elif font_offset != 0 or font_crc != 0:
        raise ValueError("v3 app has supplemental font metadata without data")
    if any(data[248:272]):
        raise ValueError("v3 app reserved header bytes must be zero")
    return {
        "magic": "FXV3", "format_version": fmt, "abi_version": abi,
        "flags": flags, "code_offset": code_offset,
        "required_capabilities": caps, "min_platform_version": min_platform,
        "load_addr": load_addr, "entry_offset": entry_offset,
        "code_size": code_size, "bss_size": bss_size, "file_size": file_size,
        "payload_crc32": f"0x{payload_crc:08X}",
        "header_crc32": f"0x{header_crc:08X}", "icon_size": icon_size,
        "font_offset": font_offset, "font_size": font_size,
        "font_crc32": f"0x{font_crc:08X}" if font_size else None,
        "name_zh": data[72:104].split(b"\0", 1)[0].decode("utf-8"),
        "name_en": data[104:136].split(b"\0", 1)[0].decode("utf-8"),
    }


def pack_module(elf_path: Path, output: Path) -> dict[str, object]:
    elf = Elf32(elf_path)
    symbols = elf.symbols()
    load_addr = symbols["__v3_module_start"]
    image_end = symbols["__v3_image_end"]
    bss_start = symbols["__v3_bss_start"]
    bss_end = symbols["__v3_bss_end"]
    entry = symbols["fsx_v3_module_entry"]
    font_service_entry = symbols["fsx_v3_get_font_service"]
    shell_service_entry = symbols["fsx_v3_get_shell_service"]
    image_addr, image = elf.section(".v3_image")
    if image_addr != load_addr or image_end < load_addr or image_end - load_addr != len(image):
        raise ValueError("v3 module ELF image is not flat")
    if bss_start < image_end or bss_end < bss_start:
        raise ValueError("v3 module has invalid image/BSS bounds")
    # F3SY's loader also starts its contiguous BSS clear immediately after the
    # stored image. Preserve any linker alignment gap as zero-filled image data.
    image += bytes(bss_start - image_end)
    if load_addr != MODULE_LOAD_ADDR or \
       len(image) + (bss_end - bss_start) > MODULE_SLOT_BYTES:
        raise ValueError("v3 module exceeds its fixed 96 KiB B1 slot")
    if entry & ~1 < load_addr or entry & ~1 >= image_end:
        raise ValueError("v3 module entry outside image")
    header = bytearray(MODULE_HEADER_BYTES)
    entry_offset = ((entry & ~1) - load_addr) | (entry & 1)
    struct.pack_into("<4sHHIIIIIIII", header, 0, MODULE_MAGIC, 1, MODULE_HEADER_BYTES,
                     ABI_VERSION, load_addr, entry_offset, len(image),
                     bss_end - bss_start, 0,
                     zlib.crc32(image) & 0xFFFFFFFF, 0)
    struct.pack_into("<I", header, 36, zlib.crc32(header) & 0xFFFFFFFF)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(bytes(header) + image)
    module_crc = zlib.crc32(output.read_bytes()) & 0xFFFFFFFF
    return {
        "magic": "F3SY", "module_abi": ABI_VERSION, "load_addr": load_addr,
        "entry_offset": entry_offset, "image_size": len(image),
        "bss_size": bss_end - bss_start, "slot_size": MODULE_SLOT_BYTES,
        "font_service_offset": (font_service_entry & ~1) - load_addr | (font_service_entry & 1),
        "shell_service_offset": (shell_service_entry & ~1) - load_addr | (shell_service_entry & 1),
        "file_size": output.stat().st_size,
        "image_crc32": f"0x{zlib.crc32(image) & 0xFFFFFFFF:08X}",
        "file_crc32": f"0x{module_crc:08X}",
    }


def inspect_module(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    if len(data) < MODULE_HEADER_BYTES:
        raise ValueError("short v3 module header")
    magic, fmt, size, abi, load, entry, image_size, bss_size, flags, image_crc, header_crc = \
        struct.unpack_from("<4sHHIIIIIIII", data, 0)
    header = bytearray(data[:MODULE_HEADER_BYTES])
    struct.pack_into("<I", header, 36, 0)
    if magic != MODULE_MAGIC or fmt != 1 or size != MODULE_HEADER_BYTES or abi != ABI_VERSION:
        raise ValueError("unsupported v3 module magic, format, or ABI")
    if load != MODULE_LOAD_ADDR or image_size + bss_size > MODULE_SLOT_BYTES or \
       len(data) != MODULE_HEADER_BYTES + image_size:
        raise ValueError("v3 module load slot or length invalid")
    if (entry & ~1) >= image_size or flags != 0 or (zlib.crc32(header) & 0xFFFFFFFF) != header_crc:
        raise ValueError("v3 module entry, flags, or header CRC invalid")
    image = data[MODULE_HEADER_BYTES:]
    if (zlib.crc32(image) & 0xFFFFFFFF) != image_crc:
        raise ValueError("v3 module payload CRC mismatch")
    return {"magic": "F3SY", "module_abi": abi, "load_addr": load,
            "entry_offset": entry, "image_size": image_size, "bss_size": bss_size,
            "file_size": len(data), "file_crc32": f"0x{zlib.crc32(data) & 0xFFFFFFFF:08X}"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    inspect = sub.add_parser("inspect")
    inspect.add_argument("path", type=Path)
    args = parser.parse_args()
    result = inspect_module(args.path) if args.path.suffix.lower() == ".ftx1sys" else inspect_app(args.path)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

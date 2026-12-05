#!/usr/bin/env python3
"""FXA v1/v2 & FXS (Splash) Packaging and PNG-to-Icon Tool for FTX-1 FSX-R6.

Subcommands:
  pack     Package an ELF32 (or flat .bin) + optional PNG icon into .FXA or .FXS
  inspect  Verify CRC32s, dump FXA/FXS metadata, and optionally extract icon PNG
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
if (HERE / "elf32.py").exists():
    sys.path.insert(0, str(HERE))
    from elf32 import Elf32  # type: ignore
else:
    Elf32 = None  # type: ignore

FXA_MAGIC = b"FXA1"
FXA_LOAD_ADDR = 0x607E8B40
FXA_MAX_SIZE = 0x000C0000
ICON_MAGIC = b"ICO1"
ICON_W = 64
ICON_H = 64
ICON_FMT_RGB565_A8 = 1

FLAG_NEEDS_VFP = 1 << 0
FLAG_THUMB_ENTRY = 1 << 1
FLAG_HAS_ICON = 1 << 2
FLAG_ROLE_SPLASH = 1 << 3

LANG_BIT_ZH = 1 << 0
LANG_BIT_EN = 1 << 1
LANG_BITMAP_BOTH = LANG_BIT_ZH | LANG_BIT_EN
FXA_HEADER_BASE_SIZE = 64
FXA_HEADER_V3_SIZE = 132


def _name_field(value: str, field: str) -> bytes:
    encoded = value.encode("utf-8")
    if not value or "\x00" in value or len(encoded) > 31:
        raise ValueError(f"{field} must be non-empty UTF-8 <=31 bytes without NUL")
    return encoded.ljust(32, b"\x00")


def png_to_icon_section(png_path: Path) -> bytes:
    """Convert any PNG to 64x64 RGB565 + A8 with 16-byte ICO1 header (12,304 bytes total)."""
    img = Image.open(png_path).convert("RGBA")
    if img.size != (ICON_W, ICON_H):
        resampling = getattr(Image, "Resampling", Image).LANCZOS
        img = img.resize((ICON_W, ICON_H), resampling)

    rgb565_buf = bytearray(ICON_W * ICON_H * 2)
    alpha_buf = bytearray(ICON_W * ICON_H)
    px = img.load()
    for y in range(ICON_H):
        for x in range(ICON_W):
            r, g, b, a = px[x, y]
            rgb565 = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
            # Never emit 0x0000 on visible pixels (reserved for GR1/GR2 chroma key)
            if rgb565 == 0 and a > 0:
                rgb565 = 0x0841
            idx = y * ICON_W + x
            struct.pack_into("<H", rgb565_buf, idx * 2, rgb565)
            alpha_buf[idx] = a

    data = bytes(rgb565_buf) + bytes(alpha_buf)
    icon_crc = zlib.crc32(data) & 0xFFFFFFFF
    icon_hdr = struct.pack("<4sHHHHI", ICON_MAGIC, ICON_W, ICON_H, ICON_FMT_RGB565_A8, 0, icon_crc)
    assert len(icon_hdr) == 16 and len(data) == ICON_W * ICON_H * 3
    return icon_hdr + data


def extract_elf_payload(elf_path: Path, entry_name: str = "fxa_entry") -> tuple[bytes, int, int, int, bool]:
    """Extract flat loadable payload, load_addr, entry_offset, bss_size, is_thumb from ELF32."""
    if Elf32 is None:
        raise RuntimeError("elf32.py not found next to fxa_pack.py; pass --bin instead of --elf")
    elf = Elf32(elf_path)
    syms = elf.symbols()
    load_addr = syms.get("__fxa_start", FXA_LOAD_ADDR)
    load_end = syms["__fxa_load_end"]
    bss_start = syms["__fxa_bss_start"]
    bss_end = syms["__fxa_bss_end"]
    entry_sym = syms[entry_name]
    is_thumb = bool(entry_sym & 1)
    entry_offset = (entry_sym & ~1) - load_addr

    # The FXA header describes BSS as beginning immediately after code_size.
    # Preserve the ELF's alignment gap as zero padding in the file payload so
    # the loader's contiguous BSS clear starts at the actual .bss address.
    # Without this, aligned .bss symbols can leave the last bytes uninitialized.
    if bss_start < load_end:
        raise ValueError("ELF BSS begins before the end of the loadable payload")
    flat = bytearray(bss_start - load_addr)
    for sec_name in (".text", ".rodata", ".data"):
        try:
            s_addr, s_data = elf.section(sec_name)
        except (KeyError, ValueError):
            continue
        if s_data:
            off = s_addr - load_addr
            flat[off : off + len(s_data)] = s_data
    return bytes(flat), load_addr, entry_offset, (bss_end - bss_start), is_thumb


def pack_fxa(
    code_bytes: bytes,
    out_path: Path,
    name: str,
    version: int = 2,
    load_addr: int = FXA_LOAD_ADDR,
    entry_offset: int = 0,
    bss_size: int = 0,
    needs_vfp: bool = True,
    thumb_entry: bool = True,
    role_splash: bool = False,
    icon_png: Path | None = None,
    language_bitmap: int = LANG_BITMAP_BOTH,
    name_zh: str | None = None,
    name_en: str | None = None,
) -> dict[str, object]:
    if load_addr != FXA_LOAD_ADDR:
        raise ValueError(f"load_addr must be 0x{FXA_LOAD_ADDR:08X}, got 0x{load_addr:08X}")
    if len(code_bytes) == 0 or len(code_bytes) + bss_size > FXA_MAX_SIZE:
        raise ValueError(f"code+bss ({len(code_bytes)}+{bss_size}) exceeds 0x{FXA_MAX_SIZE:X}")
    if entry_offset >= len(code_bytes):
        raise ValueError(f"entry_offset 0x{entry_offset:X} >= code_size 0x{len(code_bytes):X}")

    if role_splash:
        version = 2
    if version not in (1, 2, 3):
        raise ValueError("FXA version must be 1, 2, or 3")

    flags = 0
    if needs_vfp:
        flags |= FLAG_NEEDS_VFP
    if thumb_entry:
        flags |= FLAG_THUMB_ENTRY
    if role_splash:
        flags |= FLAG_ROLE_SPLASH

    language_extension = b""
    if version == 3:
        if language_bitmap == 0 or language_bitmap & ~LANG_BITMAP_BOTH:
            raise ValueError(f"Invalid language_bitmap={language_bitmap:#x}")
        if (language_bitmap & LANG_BIT_EN) == 0:
            raise ValueError("FXA v3 requires English support")
        name_en = name if name_en is None else name_en
        if (language_bitmap & LANG_BIT_ZH) != 0:
            if name_zh is None:
                raise ValueError("FXA v3 Chinese support requires name_zh")
            zh_bytes = _name_field(name_zh, "name_zh")
        else:
            if name_zh not in (None, ""):
                raise ValueError("name_zh must be empty when Chinese is not supported")
            zh_bytes = b"\x00" * 32
        en_bytes = _name_field(name_en, "name_en")
        name_bytes = en_bytes
        language_extension = struct.pack("<I32s32s", language_bitmap, zh_bytes, en_bytes)
    else:
        if name_zh is not None or name_en is not None:
            raise ValueError("Bilingual names require FXA v3")
        name_bytes = _name_field(name, "name")
        language_bitmap = LANG_BIT_EN

    icon_section = b""
    if icon_png is not None:
        if version < 2:
            raise ValueError("Embedded icon requires FXA version 2")
        icon_section = png_to_icon_section(icon_png)
        flags |= FLAG_HAS_ICON

    payload_crc = zlib.crc32(code_bytes) & 0xFFFFFFFF
    header = struct.pack(
        "<4sHHIIIIII32s",
        FXA_MAGIC,
        version,
        flags,
        load_addr,
        entry_offset,
        len(code_bytes),
        bss_size,
        payload_crc,
        len(icon_section),
        name_bytes,
    )
    assert len(header) == FXA_HEADER_BASE_SIZE
    assert len(language_extension) == (FXA_HEADER_V3_SIZE - FXA_HEADER_BASE_SIZE if version == 3 else 0)
    blob = header + language_extension + icon_section + code_bytes
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)
    return {
        "path": str(out_path),
        "size": len(blob),
        "version": version,
        "flags": f"0x{flags:04X}",
        "load_addr": f"0x{load_addr:08X}",
        "entry_offset": f"0x{entry_offset:X}",
        "code_size": len(code_bytes),
        "bss_size": bss_size,
        "payload_crc32": f"0x{payload_crc:08X}",
        "icon_size": len(icon_section),
        "name": name,
    }


def inspect_fxa(fxa_path: Path, extract_icon: Path | None = None) -> dict[str, object]:
    data = fxa_path.read_bytes()
    if len(data) < FXA_HEADER_BASE_SIZE:
        raise ValueError(f"File smaller than {FXA_HEADER_BASE_SIZE}B FXA header")
    (
        magic, version, flags, load_addr, entry_offset,
        code_size, bss_size, payload_crc, icon_size, name_raw,
    ) = struct.unpack_from("<4sHHIIIIII32s", data, 0)
    if magic != FXA_MAGIC:
        raise ValueError(f"Bad magic: {magic!r}")
    if version not in (1, 2, 3):
        raise ValueError(f"Unsupported FXA version {version}")
    if b"\x00" not in name_raw:
        raise ValueError("FXA display name is not NUL terminated")
    name = name_raw.split(b"\x00", 1)[0].decode("utf-8", errors="strict")

    language_bitmap = LANG_BIT_EN
    name_zh = ""
    name_en = name
    off = FXA_HEADER_BASE_SIZE
    if version == 3:
        if len(data) < FXA_HEADER_V3_SIZE:
            raise ValueError("Truncated FXA v3 language header")
        language_bitmap, name_zh_raw, name_en_raw = struct.unpack_from("<I32s32s", data, off)
        if language_bitmap == 0 or language_bitmap & ~LANG_BITMAP_BOTH or not language_bitmap & LANG_BIT_EN:
            raise ValueError(f"Invalid FXA v3 language bitmap {language_bitmap:#x}")
        if b"\x00" not in name_zh_raw or b"\x00" not in name_en_raw:
            raise ValueError("FXA v3 names must be NUL terminated")
        name_zh = name_zh_raw.split(b"\x00", 1)[0].decode("utf-8", errors="strict")
        name_en = name_en_raw.split(b"\x00", 1)[0].decode("utf-8", errors="strict")
        if not name_en or ((language_bitmap & LANG_BIT_ZH) and not name_zh) or name != name_en:
            raise ValueError("FXA v3 bilingual names are invalid or inconsistent")
        off = FXA_HEADER_V3_SIZE

    icon_ok = None
    if version >= 2 and (flags & FLAG_HAS_ICON):
        if len(data) < off + icon_size or icon_size != 16 + ICON_W * ICON_H * 3:
            raise ValueError(f"Invalid icon_size={icon_size}")
        imagic, iw, ih, ifmt, _ires, icrc = struct.unpack_from("<4sHHHHI", data, off)
        idata = data[off + 16 : off + icon_size]
        actual_icrc = zlib.crc32(idata) & 0xFFFFFFFF
        icon_ok = (imagic == ICON_MAGIC and iw == ICON_W and ih == ICON_H and ifmt == ICON_FMT_RGB565_A8 and actual_icrc == icrc)
        if not icon_ok:
            raise ValueError(f"Icon CRC/header mismatch (expected {icrc:#010x}, got {actual_icrc:#010x})")
        if extract_icon is not None:
            img = Image.new("RGBA", (iw, ih))
            px = img.load()
            alpha_off = iw * ih * 2
            for y in range(ih):
                for x in range(iw):
                    idx = y * iw + x
                    v = struct.unpack_from("<H", idata, idx * 2)[0]
                    r = ((v >> 11) & 0x1F) * 255 // 31
                    g = ((v >> 5) & 0x3F) * 255 // 63
                    b = (v & 0x1F) * 255 // 31
                    a = idata[alpha_off + idx]
                    px[x, y] = (r, g, b, a)
            img.save(extract_icon)
        off += icon_size

    payload = data[off : off + code_size]
    if len(payload) != code_size:
        raise ValueError(f"Truncated payload: expected {code_size}, got {len(payload)}")
    actual_crc = zlib.crc32(payload) & 0xFFFFFFFF
    if actual_crc != payload_crc:
        raise ValueError(f"Payload CRC mismatch: expected {payload_crc:#010x}, got {actual_crc:#010x}")

    return {
        "file": str(fxa_path),
        "size": len(data),
        "version": version,
        "flags": f"0x{flags:04X}",
        "role": "splash" if (flags & FLAG_ROLE_SPLASH) else "app",
        "has_icon": bool(flags & FLAG_HAS_ICON),
        "icon_ok": icon_ok,
        "load_addr": f"0x{load_addr:08X}",
        "entry_offset": f"0x{entry_offset:X}",
        "code_size": code_size,
        "bss_size": bss_size,
        "payload_crc32": f"0x{payload_crc:08X}",
        "payload_crc_ok": True,
        "name": name,
        "language_bitmap": language_bitmap,
        "name_zh": name_zh,
        "name_en": name_en,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="FTX-1 FXA v1/v2/v3 & FXS Packaging Tool")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_pack = sub.add_parser("pack", help="Package ELF or raw binary into .FXA/.FXS")
    src = p_pack.add_mutually_exclusive_group(required=True)
    src.add_argument("--elf", type=Path, help="Input ELF32 linked at 0x607E8B40")
    src.add_argument("--bin", type=Path, help="Input flat binary")
    p_pack.add_argument("-o", "--output", type=Path, required=True, help="Output .FXA or .FXS file")
    p_pack.add_argument("--name", required=True, help="UTF-8 display name (max 31 bytes)")
    p_pack.add_argument("--icon", type=Path, help="Optional PNG icon (converted to 64x64 RGB565+A8)")
    p_pack.add_argument("--version", type=int, choices=(1, 2, 3), default=2, help="FXA format version (default 2)")
    p_pack.add_argument("--language-bitmap", type=lambda x: int(x, 0), default=LANG_BITMAP_BOTH,
                        help="v3 language bitmap, bit0=zh and bit1=en")
    p_pack.add_argument("--name-zh", help="v3 Chinese display name")
    p_pack.add_argument("--name-en", help="v3 English display name")
    p_pack.add_argument("--role", choices=("app", "splash"), default="app", help="Payload role (app or splash)")
    p_pack.add_argument("--entry-offset", type=lambda x: int(x, 0), default=0, help="Entry offset for --bin")
    p_pack.add_argument("--bss-size", type=lambda x: int(x, 0), default=0, help="BSS size for --bin")
    p_pack.add_argument("--arm-entry", action="store_true", help="Entry is A32 ARM instead of Thumb (for --bin)")
    p_pack.add_argument("--no-vfp", action="store_true", help="Clear needs_vfp flag")

    p_insp = sub.add_parser("inspect", help="Validate and inspect .FXA/.FXS file")
    p_insp.add_argument("file", type=Path, help=".FXA or .FXS file")
    p_insp.add_argument("--extract-icon", type=Path, help="Extract embedded icon to PNG")

    args = ap.parse_args()
    if args.cmd == "pack":
        if args.elf is not None:
            code, laddr, eoff, bss, thumb = extract_elf_payload(args.elf)
        else:
            code = args.bin.read_bytes()
            laddr, eoff, bss, thumb = FXA_LOAD_ADDR, args.entry_offset, args.bss_size, (not args.arm_entry)
        meta = pack_fxa(
            code,
            args.output,
            name=args.name,
            version=args.version,
            load_addr=laddr,
            entry_offset=eoff,
            bss_size=bss,
            needs_vfp=(not args.no_vfp),
            thumb_entry=thumb,
            role_splash=(args.role == "splash"),
            icon_png=args.icon,
            language_bitmap=args.language_bitmap,
            name_zh=args.name_zh,
            name_en=args.name_en,
        )
        print(meta)
    elif args.cmd == "inspect":
        print(inspect_fxa(args.file, args.extract_icon))


if __name__ == "__main__":
    main()

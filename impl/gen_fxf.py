#!/usr/bin/env python3
"""Generate 4-bit antialiased smooth font atlas (FONT.FXF) from open-source Noto Sans CJK SC
(SIL Open Font License 1.1) in 3 sizes:
  - Size 0 (Small):  14 px (ASCII 0x20..0x7E + all UI Hanzi)
  - Size 1 (Medium): 18 px (ASCII 0x20..0x7E + all UI Hanzi)
  - Size 2 (Large):  42 px (ASCII 0x20..0x7E for big frequency HUD & splash title)
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FXF_MAGIC = b"FXF1"
FXF_VERSION = 1

HAN_BASE = (
    "退出重启物理电源键可关机正在插件平台刷新运行返回"
    "目录点击启动电台演示不可用已安全降级回到列表"
    "未挂载忙请重试找到就绪头校验失败读取不完整"
    "扫描卡将放入后，。…：（）轻触屏幕跳过替代动画"
    "大字频率与模拟表信号强度数据来自实时状态帧缓存"
    "性能测试离屏渲染基准直写清屏耗时峰值帧未开启"
    "浮点弹球实测桌面页横向滑动翻页内置无效图标损坏"
    "截断超大已拒绝文件不足版本基址错误代码空"
)


def find_noto_cjk() -> tuple[str, int]:
    candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    ]
    for p in candidates:
        if Path(p).exists():
            # Index 2 in NotoSansCJK*.ttc is Simplified Chinese (SC)
            return p, 2
    raise FileNotFoundError("NotoSansCJK*.ttc not found in /usr/share/fonts/opentype/noto/")


def collect_han() -> list[int]:
    chars = set(HAN_BASE)
    about_dir = HERE.parent / "apps" / "about"
    sources = sorted(HERE.glob("*.c")) + [
        HERE / "build_r9.py", HERE / "fsx_strings.h",
        about_dir / "about_zh.txt", about_dir / "about_en.txt",
    ]
    for path in sources:
        if path.exists():
            for ch in path.read_text(encoding="utf-8"):
                if 0x0800 <= ord(ch) <= 0xFFFF:
                    chars.add(ch)
    return sorted(ord(c) for c in chars)


def rasterize_glyph(font: ImageFont.FreeTypeFont, ch: str, px_size: int) -> tuple[int, int, int, int, int, bytes]:
    bbox = font.getbbox(ch, anchor="la")
    adv = int(round(font.getlength(ch)))
    if adv < 1:
        adv = max(4, px_size // 2)
    if bbox is None or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
        return 0, 0, 0, 0, adv, b""
    left, top, right, bottom = bbox
    w = min(64, right - left)
    h = min(64, bottom - top)
    img = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(img)
    draw.text((-left, -top), ch, fill=255, font=font, anchor="la")
    px = img.load()
    # Pack 4-bit alpha: 2 pixels per byte (high nibble = even x, low nibble = odd x), row-aligned
    row_bytes = (w + 1) // 2
    out = bytearray(row_bytes * h)
    for y in range(h):
        base = y * row_bytes
        for x in range(w):
            a4 = (px[x, y] + 8) // 17  # 0..15 rounded
            if a4 > 15:
                a4 = 15
            if (x & 1) == 0:
                out[base + (x >> 1)] |= (a4 << 4)
            else:
                out[base + (x >> 1)] |= a4
    xoff = max(-128, min(127, left))
    yoff = max(-128, min(127, top))
    return w, h, xoff, yoff, min(255, adv), bytes(out)


def build_fxf(out_path: Path) -> dict[str, object]:
    font_path, ttc_idx = find_noto_cjk()
    ascii_cps = list(range(0x20, 0x7F))
    han_cps = collect_han()

    specs = [
        (14, 18, ascii_cps + han_cps),
        (18, 22, ascii_cps + han_cps),
        (42, 48, ascii_cps),
    ]

    size_entries = []
    glyph_entries = []
    bitmap_pool = bytearray()

    for px_size, line_h, cps in specs:
        cps = sorted(set(cps))
        font = ImageFont.truetype(font_path, px_size, index=ttc_idx)
        first_idx = len(glyph_entries)
        for cp in cps:
            w, h, xoff, yoff, xadv, bits = rasterize_glyph(font, chr(cp), px_size)
            data_off = len(bitmap_pool)
            bitmap_pool.extend(bits)
            glyph_entries.append((cp, w, h, xoff, yoff, xadv, data_off))
        size_entries.append((px_size, line_h, first_idx, len(cps)))

    # Serialize payload (size_table + glyph_table + bitmap_pool)
    payload = bytearray()
    for px_size, line_h, first_idx, cnt in size_entries:
        payload += struct.pack("<HHII", px_size, line_h, first_idx, cnt)
    for cp, w, h, xoff, yoff, xadv, data_off in glyph_entries:
        payload += struct.pack("<HBBbbBBI", cp, w, h, xoff, yoff, xadv, 0, data_off)
    payload += bitmap_pool

    crc = zlib.crc32(payload) & 0xFFFFFFFF
    header = struct.pack(
        "<4sHHIIII",
        FXF_MAGIC, FXF_VERSION, len(size_entries), len(glyph_entries),
        crc, len(payload), 0,
    )
    assert len(header) == 24
    blob = header + bytes(payload)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(blob)
    meta = {
        "path": str(out_path),
        "font_source": Path(font_path).name,
        "license": "SIL Open Font License 1.1 (Noto Sans CJK SC)",
        "size_bytes": len(blob),
        "total_glyphs": len(glyph_entries),
        "sizes": [{"px": s[0], "line_h": s[1], "count": s[3]} for s in size_entries],
        "payload_crc32": f"0x{crc:08X}",
    }
    print(f"Built {out_path.name}: {len(blob)} B, {len(glyph_entries)} glyphs, CRC={crc:#010x} ({meta['font_source']})")
    return meta


if __name__ == "__main__":
    out = HERE.parent / "out" / "SD" / "FTX-1" / "APP" / "UI" / "FONT.FXF"
    build_fxf(out)

"""cjk-font-locator 配方构建（仅适用于 DISPLAY V0110；地址全部来自该版本，新版本不可直接使用）。

把字体文件打成 CJKT 包放在应用载荷 0x2D0000，字体定位函数 0x60415BAC 入口改为跳到 P1 中的
定位代码。字体由 font-source 配方（cjk-font）生成；本脚本只做代码与包的字节改写。
nor-dump 是独立配方，由 nor-dump/src/nor_dump_build.py 写入。产物由 tools/profile_tool.py 逐字节核对。

用法: python -I cjk_font_locator.py build --sfl <官方 V0110 SFL> --font <字体> --out <DIR>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "tools"))
import sfl_tool  # noqa: E402

IMAGE_BASE = 0x60400000
SFL_HEADER_SIZE = 576

LOCATOR_FN = 0x60415BAC               # 字体定位函数（唯一调用者 0x604238A8）
LOCATOR_ORIG = bytes.fromhex("40009fe5")    # ldr r0,[pc,#0x40] (=0x18004000)
LOCATOR_RESULT = 0x607C058C           # 原函数写入的 {ptr, len} 静态结构
LOCATOR_ADDR = 0x18004000             # NOR 0x4000 定位器
LOC_HOOK_ADDR = 0x60481C9C            # P1 死区（v6 主钩子位置，v7 不再使用字形钩子）
ZONE_P1 = (0x60481C9C, 0x604820D0)

NOR_WINDOW = 0x18000000
NOR_WINDOW_END = 0x19000000
SCAN_STEP = 0x10000
PKG_OFFSET = 0x2D0000                 # 字体包在应用载荷中的偏移（64 KiB 对齐）
SLOT_PAYLOAD = 0x600000
PKG_MAGIC = b"CJKT"
PKG_VERSION = 1
PKG_HDR = 16
FONT_LIMIT = SLOT_PAYLOAD - PKG_OFFSET - PKG_HDR


class PatchError(RuntimeError):
    pass


def build_package(font: bytes) -> bytes:
    if len(font) > FONT_LIMIT:
        raise PatchError(f"font {len(font)} B > {FONT_LIMIT} B available in slot")
    if font[:4] not in (b"\x00\x01\x00\x00", b"true"):
        raise PatchError("not a TrueType (glyf) font")
    crc = zlib.crc32(font) & 0xFFFFFFFF
    return struct.pack("<4sHHII", PKG_MAGIC, PKG_VERSION, 0, len(font), crc) + font


# ---------------------------------------------------------------------------
# 字体定位钩子
# ---------------------------------------------------------------------------
def locator_source(expect_crc: int) -> str:
    return f"""
    @ font_locator() -> r0 = &{{ptr, len}} @ {LOCATOR_RESULT:#x}  (same contract as 0x60415BAC)
loc_entry:
    push {{r4-r8, lr}}
    movw r4, #{NOR_WINDOW & 0xFFFF}
    movt r4, #{NOR_WINDOW >> 16}
loc_scan:
    ldr  r0, [r4]
    movw r1, #0x4a43             @ 'CJKT' little endian = 0x544b4a43
    movt r1, #0x544b
    cmp  r0, r1
    bne  loc_next
    ldrh r0, [r4, #4]
    cmp  r0, #{PKG_VERSION}
    bne  loc_next
    ldr  r5, [r4, #8]            @ font_len
    cmp  r5, #0
    beq  loc_next
    movw r1, #{FONT_LIMIT & 0xFFFF}
    movt r1, #{FONT_LIMIT >> 16}
    cmp  r5, r1
    bhi  loc_next
    add  r1, r4, #{PKG_HDR}
    add  r1, r1, r5              @ font must end inside the window
    movw r2, #{NOR_WINDOW_END & 0xFFFF}
    movt r2, #{NOR_WINDOW_END >> 16}
    cmp  r1, r2
    bhi  loc_next
    ldr  r0, [r4, #12]           @ stored crc must equal the build's crc
    ldr  r1, loc_expect
    cmp  r0, r1
    bne  loc_next
    @ v8: no byte-by-byte CRC at boot. v7 hashed 2.2 MB from the NOR window inside the
    @ root task before scheduling (+22.9 M instructions) and the device hung at the logo.
    @ Integrity is already guaranteed by the SFL CRC and the updater's read-back verify.
    @ Cheap sanity check instead: the font must start with a TrueType sfnt version tag.
    ldr  r0, [r4, #{PKG_HDR}]
    movw r1, #0x0100             @ 00 01 00 00 little endian = 0x00000100
    cmp  r0, r1
    bne  loc_next
    @ ---- found: publish {{ptr, len}} exactly like the original function
    movw r1, #{LOCATOR_RESULT & 0xFFFF}
    movt r1, #{LOCATOR_RESULT >> 16}
    add  r0, r4, #{PKG_HDR}
    str  r0, [r1]
    str  r5, [r1, #4]
    mov  r0, r1
    pop  {{r4-r8, pc}}
loc_next:
    add  r4, r4, #{SCAN_STEP:#x}
    movw r1, #{NOR_WINDOW_END & 0xFFFF}
    movt r1, #{NOR_WINDOW_END >> 16}
    cmp  r4, r1
    blo  loc_scan
    @ ---- not found: original logic (NOR 0x4000 locator)
    movw r0, #{LOCATOR_ADDR & 0xFFFF}
    movt r0, #{LOCATOR_ADDR >> 16}
    ldr  r1, [r0, #4]
    ldr  r2, [r0]
    sub  r1, r1, r2
    add  r2, r1, #{NOR_WINDOW:#x}
    movw r1, #{LOCATOR_RESULT & 0xFFFF}
    movt r1, #{LOCATOR_RESULT >> 16}
    str  r2, [r1]
    ldr  r0, [r0, #8]
    str  r0, [r1, #4]
    mov  r0, r1
    pop  {{r4-r8, pc}}
    .align 2
loc_expect:
    .word 0x{expect_crc:08x}
"""


def assemble_locator(expect_crc: int) -> bytes:
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
    ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)
    try:
        code, _ = ks.asm(locator_source(expect_crc), LOC_HOOK_ADDR)
    except Exception as exc:
        raise PatchError(f"locator assembly failed: {exc}") from exc
    code = bytes(code)
    if LOC_HOOK_ADDR + len(code) > ZONE_P1[1]:
        raise PatchError(f"locator {len(code)} B overruns P1")
    return code


# ---------------------------------------------------------------------------
# 打补丁
# ---------------------------------------------------------------------------
def _b(site: int, target: int) -> bytes:
    rel = target - (site + 8)
    if not (-0x2000000 <= rel < 0x2000000) or rel & 3:
        raise PatchError(f"branch {site:#x}->{target:#x} out of range")
    return struct.pack("<I", 0xEA000000 | ((rel >> 2) & 0xFFFFFF))




def patch_image(image: bytes, expect_crc: int) -> tuple[bytes, list[dict]]:
    img = bytearray(image)
    patches: list[dict] = []

    def put(addr: int, data: bytes, want: bytes | None, what: str):
        off = addr - IMAGE_BASE
        cur = bytes(img[off:off + len(data)])
        if want is not None and cur[:len(want)] != want:
            raise PatchError(f"{what}: {addr:#x} holds {cur[:4].hex()}, expected {want.hex()}")
        img[off:off + len(data)] = data
        patches.append({"addr": f"{addr:#x}", "purpose": what, "size": len(data),
                        "orig_sha256": hashlib.sha256(cur).hexdigest(),
                        "new_sha256": hashlib.sha256(data).hexdigest()})

    put(LOCATOR_FN, _b(LOCATOR_FN, LOC_HOOK_ADDR), LOCATOR_ORIG, "字体定位函数入口 -> P1 定位代码")
    put(LOC_HOOK_ADDR, assemble_locator(expect_crc), None, "槽内 TrueType 字体定位代码（P1）")
    return bytes(img), patches


def build(sfl_path: Path, font_path: Path, out_dir: Path) -> dict:
    font = font_path.read_bytes()
    pkg = build_package(font)
    crc = struct.unpack_from("<I", pkg, 12)[0]
    sfl = sfl_path.read_bytes()
    payload, info = sfl_tool.unpack_sfl(sfl)
    if not info["crc_matches"]:
        raise PatchError("official SFL CRC mismatch")
    patched, patches = patch_image(payload, crc)
    if len(patched) > PKG_OFFSET:
        raise PatchError("image already past package offset")
    full = patched + b"\xff" * (PKG_OFFSET - len(patched)) + pkg
    if len(full) > SLOT_PAYLOAD:
        raise PatchError(f"payload {len(full)} B > slot {SLOT_PAYLOAD}")
    out = sfl_tool.pack_sfl(sfl[:SFL_HEADER_SIZE], full, info["tag"])
    out_dir.mkdir(parents=True, exist_ok=True)
    out_sfl = out_dir / "FTX-1_DISPLAY_V0110.SFL"
    out_sfl.write_bytes(out)
    manifest = {"size": len(out), "sfl_crc": sfl_tool.unpack_sfl(out)[1]["declared_crc"],
                "sha256": hashlib.sha256(out).hexdigest(), "font_crc32": f"{crc:08x}",
                "patches": patches}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--sfl", required=True, type=Path)
    b.add_argument("--font", required=True, type=Path)
    b.add_argument("--out", required=True, type=Path)
    a = ap.parse_args(argv)
    m = build(a.sfl, a.font, a.out)
    print(json.dumps({k: m[k] for k in ("size", "sfl_crc", "sha256")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Build the FXP v2.0 DISPLAY V01-10 firmware SFL (Exokernel: L2 MMU + L5 Double-Buffer + GFX/DSP).

    python -B build_fxp_display.py                        # -> build/display/FTX-1_DISPLAY_V0110.SFL
    python -B build_fxp_display.py -o out.SFL --stock path/to/stock.SFL

Input is the stock FTX-1_DISPLAY_V0110.SFL from Yaesu's official firmware package (stock/).
The payload is compiled twice-checked: no VFP/NEON instruction may survive in the soft-float
objects (they run in ISR / Plane 0 context), sizes must fit their holes, and the merged image
is re-extracted and compared against the protected-region list before writing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from fxp_common import BUILD_DIR, STOCK_DISPLAY_SFL, find_zig, rel, run  # noqa: E402
import sfl_image  # noqa: E402

FW_DIR = ROOT / "firmware"
HOST_DIR = ROOT / "host"
DSP_DIR = ROOT / "dsp"
PROTECTED_REGIONS = STOCK_DISPLAY_SFL.with_name("DISPLAY_V0110_protected.json")

IMAGE_BASE = 0x60400000
HOLE_OFFSET = 0x12C670   # .stage1: custom label + NEON trampoline + font/GFX/fast DSP (<= 10970 B)
TAIL_OFFSET = 0x2C2FC0   # .payload: hook vectors + exokernel (<= 0xD040 B), appended after the stock image
VECTOR_OFFSET = 0x80
STAGE1_LIMIT = 10970
TAIL_LIMIT = 0xD040
# SHA-256 of the decoded stock V01-10 image (2026-08 JP package FTX-1_CHN_Firmware_Update_20260828).
STOCK_HASH = "ba4a2fb2b1e7b00f3dd7353efd1548629caa339b77eab0900bed92204d57ceeb"

# (image offset, exact original instruction, with-link, entry symbol) -- order must match the
# vector table in firmware/fxp_display_hooks.S.
HOOKS = (
    (0x038868, "eaa700eb", True,  "func_menu_tile"),
    (0x0232E0, "f0472de9", False, "fxp_touch"),
    (0x02387C, "578a02ea", False, "fxp_panel_hit"),
    (0x0438F4, "bff9ffeb", True,  "fxp_ui_loop_hook"),
    (0x043AE8, "2fb401fa", True,  "fxp_pre_swap"),
    (0x0128B0, "f0402de9", False, "fxp_key_send_hook"),
    (0x014EB0, "38402de9", False, "fxp_enc_hook"),
    (0x045170, "cfffffeb", True,  "fxp_audio_capture"),
    (0x0452B4, "c00086e5", False, "fxp_dma_tx_source"),
    (0x063DBC, "000081e5", False, "fxp_dma_tx_done"),
    (0x0C9D00, "55feffeb", True,  "fxp_uart_readback"),
    (0x07C448, "040084e5", False, "fxp_heap_hook"),
    (0x05FD48, "bb5c00eb", True,  "fxp_pool_hook"),
    (0x0448B8, "050050e3", False, "fxp_fb_get"),
)


def arm_branch(source: int, target: int, link: bool) -> bytes:
    displacement = target - (source + 8)
    if displacement % 4 or not -(1 << 25) <= displacement < (1 << 25):
        raise ValueError(f"Invalid ARM branch {source:#x} -> {target:#x}")
    opcode = 0xEB000000 if link else 0xEA000000
    return struct.pack("<I", opcode | ((displacement // 4) & 0xFFFFFF))


def _verify_soft_float_isr(obj_path: Path) -> None:
    """Ensure fxp_display.o contains no VFP/NEON instructions (safe for Plane 0 ISRs)."""
    from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, Cs

    with obj_path.open("rb") as f:
        ef = ELFFile(f)
        map_by_shndx: dict[int, list[tuple[int, str]]] = {}
        symtab = ef.get_section_by_name(".symtab")
        if symtab is not None:
            for sym in symtab.iter_symbols():
                name = sym.name.split(".", 1)[0]
                if name in ("$a", "$t", "$d"):
                    shndx = sym["st_shndx"]
                    if isinstance(shndx, int):
                        map_by_shndx.setdefault(shndx, []).append((sym["st_value"], name))
        for spans in map_by_shndx.values():
            spans.sort(key=lambda x: x[0])

        cs_arm = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        cs_thumb = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        for shndx, sec in enumerate(ef.iter_sections()):
            if not (sec["sh_flags"] & 4):  # SHF_EXECINSTR
                continue
            code = sec.data()
            spans = map_by_shndx.get(shndx) or [(0, "$t")]
            for idx, (off0, kind) in enumerate(spans):
                off1 = spans[idx + 1][0] if idx + 1 < len(spans) else len(code)
                if kind == "$d" or off1 <= off0:
                    continue
                cs = cs_arm if kind == "$a" else cs_thumb
                for insn in cs.disasm(code[off0:off1], off0):
                    if insn.mnemonic.lower().startswith("v"):
                        raise ValueError(
                            f"ISR safety violation: VFP/NEON insn '{insn.mnemonic} {insn.op_str}' "
                            f"found in soft-float object {obj_path.name} ({sec.name}+0x{insn.address:x})"
                        )


def load_protected_regions(path: Path) -> list[tuple[str, int, int]]:
    """Read the image regions the build must preserve."""
    meta = json.loads(path.read_text(encoding="utf-8"))
    entries = meta if isinstance(meta, list) else meta.get("regions", meta.get("protected", []))
    regions = []
    for item in entries:
        start_s = item.get("start") or item.get("begin")
        end_s = item.get("end") or item.get("limit")
        if start_s is None or end_s is None:
            continue
        start = int(start_s, 0) if isinstance(start_s, str) else int(start_s)
        end = int(end_s, 0) if isinstance(end_s, str) else int(end_s)
        regions.append((item.get("name", f"{start:#x}..{end:#x}"), start, end))
    return regions


def check_protected_regions(img: bytearray, stock: bytes, regions: list[tuple[str, int, int]]) -> None:
    for name, start, end in regions:
        off0 = start - IMAGE_BASE if start >= IMAGE_BASE else start
        off1 = end - IMAGE_BASE if end >= IMAGE_BASE else end
        if img[off0:off1] != stock[off0:off1]:
            raise ValueError(f"Protected DISPLAY region modified: {name} ({start:#x}..{end:#x})")


class DisplayBuild:
    def __init__(self, elf: Path, stage1: bytes, tail: bytes, hooks: list[tuple[int, bytes, bytes]]):
        self.elf, self.stage1, self.tail, self.hooks = elf, stage1, tail, hooks


def compile_display(build_dir: Path, zig: Path) -> DisplayBuild:
    """Cross-compile the FXP payload and derive the byte-verified hook edits from its symbols."""
    bdir = build_dir
    bdir.mkdir(parents=True, exist_ok=True)
    elf_path = bdir / "fxp_display.elf"
    hole_bin = bdir / "fxp_stage1.bin"
    tail_bin = bdir / "fxp_tail.bin"

    common_flags = [
        "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-fno-unwind-tables",
        "-fno-zero-initialized-in-bss", "-ffunction-sections", "-fdata-sections", "-mstrict-align",
        "-Wall", "-Wextra", "-Werror",
        "-I", "include", "-I", "host", "-I", "dsp", "-I", "firmware",
    ]

    # Plane 0 / ISR code and data: pure soft-float, never touches VFP/NEON.
    soft_objs = []
    for src in (FW_DIR / "fxp_display.c", HOST_DIR / "fxp_font.c"):
        obj = bdir / f"{src.stem}.o"
        run(zig, "cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_a9", "-mfloat-abi=soft",
            "-Oz", *common_flags, "-c", rel(src), "-o", rel(obj))
        soft_objs.append(obj)
    _verify_soft_float_isr(bdir / "fxp_display.o")

    # NEON-accelerated GFX + DSP: only ever entered through fxp_vfp_call().
    neon_objs = []
    for src in (DSP_DIR / "fxp_dsp.c", HOST_DIR / "fxp_gfx.c"):
        obj = bdir / f"{src.stem}.o"
        run(zig, "cc", "-target", "thumb-freestanding-eabihf", "-mcpu=cortex_a9", "-mfpu=neon",
            "-mfloat-abi=softfp", "-ffp-contract=off", "-Oz", *common_flags, "-c", rel(src), "-o", rel(obj))
        neon_objs.append(obj)

    hooks_obj = bdir / "fxp_display_hooks.o"
    run(zig, "cc", "-target", "arm-freestanding-eabihf", "-mcpu=cortex_a9", "-marm", "-mfpu=neon",
        "-mfloat-abi=softfp", "-g", "-c", rel(FW_DIR / "fxp_display_hooks.S"), "-o", rel(hooks_obj))

    run(zig, "cc", "-target", "arm-freestanding-eabi", "-nostdlib",
        f"-Wl,-T,{rel(FW_DIR / 'fxp_display.ld')}", "-Wl,-e,fxp_display_entry",
        "-Wl,--gc-sections", "-Wl,--no-undefined",
        rel(hooks_obj), *(rel(o) for o in soft_objs), *(rel(o) for o in neon_objs), "-o", rel(elf_path))

    run(zig, "objcopy", "-O", "binary", "-j", ".stage1", rel(elf_path), rel(hole_bin))
    run(zig, "objcopy", "-O", "binary", "-j", ".payload", rel(elf_path), rel(tail_bin))
    hole_bytes = hole_bin.read_bytes()
    tail_bytes = tail_bin.read_bytes()

    with elf_path.open("rb") as f:
        ef = ELFFile(f)
        s1 = ef.get_section_by_name(".stage1")
        s2 = ef.get_section_by_name(".payload")
        if s1["sh_addr"] != IMAGE_BASE + HOLE_OFFSET or len(hole_bytes) > STAGE1_LIMIT:
            raise ValueError(f"Invalid .stage1 size/addr: {len(hole_bytes)} B @ {s1['sh_addr']:#x}")
        if s2["sh_addr"] != IMAGE_BASE + TAIL_OFFSET or len(tail_bytes) > TAIL_LIMIT:
            raise ValueError(f"Invalid .payload size/addr: {len(tail_bytes)} B @ {s2['sh_addr']:#x}")

        symtab = ef.get_section_by_name(".symtab")
        hooks: list[tuple[int, bytes, bytes]] = []
        for idx, (offset, expected, link, name) in enumerate(HOOKS):
            vec_sym = symtab.get_symbol_by_name(f"vector_{name}")[0]
            addr = vec_sym["st_value"]
            if addr != IMAGE_BASE + TAIL_OFFSET + VECTOR_OFFSET + 4 * idx:
                raise ValueError(f"Unexpected vector slot {idx} for {name}: {addr:#x}")
            hooks.append((offset, bytes.fromhex(expected), arm_branch(IMAGE_BASE + offset, addr, link)))

        # Custom FUNC-menu tile label: widen the r12 compare and load "PLUGINS" through a literal.
        lbl_addr = symtab.get_symbol_by_name("fxp_custom_label")[0]["st_value"]
        trampoline = bytes.fromhex("dff800f0") + struct.pack("<I", lbl_addr)
        hooks.append((0xC04D6, bytes.fromhex("092b"), bytes.fromhex("0f2b")))
        hooks.append((0x1F3A8, bytes.fromhex("bcf1080f03d80349"), trampoline))

    return DisplayBuild(elf_path, hole_bytes, tail_bytes, hooks)


def build_display_sfl(out_path: Path, stock_sfl: Path, zig: Path, build_dir: Path,
                      protected_json: Path = PROTECTED_REGIONS) -> str:
    """Merge the compiled payload into the stock SFL; returns the SHA-256 of the merged image."""
    stock_bytes = stock_sfl.read_bytes()
    stock = sfl_image.read_display(stock_sfl)
    if hashlib.sha256(stock).hexdigest() != STOCK_HASH:
        raise ValueError(f"Unexpected stock DISPLAY V01-10 baseline SHA-256 in {stock_sfl}")
    regions = load_protected_regions(protected_json)

    built = compile_display(build_dir, zig)
    tail_image = bytes(TAIL_OFFSET - len(stock)) + built.tail
    sfl_bytes = sfl_image.merge_display(
        stock_bytes, built.stage1, HOLE_OFFSET, tail_image, built.hooks, TAIL_OFFSET + VECTOR_OFFSET
    )

    _, final_img = sfl_image.split_display(sfl_bytes)
    check_protected_regions(final_img, stock, regions)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(sfl_bytes)
    digest = hashlib.sha256(final_img).hexdigest()
    print(
        f"[+] {out_path.name}: stage1={len(built.stage1)}/{STAGE1_LIMIT} B, "
        f"tail={len(built.tail)}/{TAIL_LIMIT} B, protected regions {len(regions)} checked, "
        f"SHA-256={digest}"
    )
    return digest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zig", type=Path, help="zig executable (default: $FXP_ZIG, tools/zig/, or PATH)")
    ap.add_argument("--build-dir", type=Path, default=BUILD_DIR / "display")
    ap.add_argument("--stock", type=Path, default=STOCK_DISPLAY_SFL, help="Stock FTX-1_DISPLAY_V0110.SFL")
    ap.add_argument("--protected-json", type=Path, default=PROTECTED_REGIONS,
                    help="Protected-region list (default: stock/DISPLAY_V0110_protected.json)")
    ap.add_argument("-o", "--out", type=Path, default=BUILD_DIR / "display" / "FTX-1_DISPLAY_V0110.SFL")
    args = ap.parse_args()
    build_display_sfl(args.out, args.stock, args.zig or find_zig(), args.build_dir, args.protected_json)


if __name__ == "__main__":
    main()

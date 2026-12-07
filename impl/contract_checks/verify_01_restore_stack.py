#!/usr/bin/env python3
"""Verify Batch 1 #1: LZ4 EXIT animation does not overflow fsx_restore_stack."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_PC, UC_ARM_REG_SP

ROOT = Path(__file__).resolve().parents[2]
IMPL = ROOT / "impl"
sys.path.insert(0, str(IMPL))
sys.path.insert(0, str(ROOT / "tools"))

import make_ftx1anim  # noqa: E402
from test_fsx_r9 import R9Machine, SENTINEL_RET  # noqa: E402


def make_lz4_anim(w: int = 800, h: int = 480, frames: int = 2) -> bytes:
    """Build a valid FTX1ANIM (compression=2 LZ4) file via make_ftx1anim."""
    out_path = ROOT / "tmp" / "verify-b1" / "exit_lz4_test.ftx1off"
    imgs = []
    for f in range(frames):
        im = Image.new("RGBA", (w, h), (16 + f * 20, 48, 96, 255))
        d = ImageDraw.Draw(im)
        d.rectangle((40 + f * 60, 40, 240 + f * 60, 200), fill=(240, 200, 64, 255))
        imgs.append(im)
    make_ftx1anim.encode_file(
        imgs, out_path, scale=1.0, position=(0, 0), fps=33.0,
        key_interval=1, background=0x0843, canvas=(w, h), compression="lz4",
    )
    info = make_ftx1anim.inspect_file(out_path)
    assert info["frames"] == frames
    return out_path.read_bytes()


def main() -> None:
    lz4_exit = make_lz4_anim(800, 480, frames=2)
    m = R9Machine(load_d1=True, use_shadow=True, use_flm2=True, skip_splash=True)
    m.vfs_ui["EXIT.ftx1off"] = lz4_exit

    # Seed SWAP regions and enter desktop.
    m.run_from_root_hook(max_ticks=8)

    swap = m.vfs["SWAP.BIN"]
    rcnt = struct.unpack_from("<I", swap, 8)[0]
    saved = []
    for i in range(rcnt):
        addr, size, off, _ = struct.unpack_from("<4I", swap, 56 + i * 16)
        saved.append((addr, size, swap[off:off + size]))

    raw_elf = (ROOT / "out" / "fsx-r9.elf").read_bytes()
    e_shoff, = struct.unpack_from("<I", raw_elf, 32)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", raw_elf, 46)
    shstr_off, shstr_sz = struct.unpack_from("<II", raw_elf, e_shoff + e_shstrndx * e_shentsize + 16)
    shstr = raw_elf[shstr_off:shstr_off + shstr_sz]
    sym_off = sym_sz = str_off = str_sz = 0
    for i in range(e_shnum):
        name_i, _t, _f, _a, foff, sz = struct.unpack_from("<6I", raw_elf, e_shoff + i * e_shentsize)
        nm = shstr[name_i:].split(b"\0", 1)[0].decode("ascii", "replace")
        if nm == ".symtab":
            sym_off, sym_sz = foff, sz
        elif nm == ".strtab":
            str_off, str_sz = foff, sz
    strtab = raw_elf[str_off:str_off + str_sz]
    stack_start = m.syms["fsx_restore_stack"]
    stack_size = 0
    for off in range(sym_off, sym_off + sym_sz, 16):
        sn, sv, ss, _i, _o, _x = struct.unpack_from("<IIIBBH", raw_elf, off)
        if strtab[sn:].split(b"\0", 1)[0].decode("ascii", "replace") == "fsx_restore_stack":
            stack_start, stack_size = sv, ss
            break
    assert stack_size == 4096, f"Unexpected stack size {stack_size}"
    stack_end = stack_start + stack_size

    # Guard zone immediately below fsx_restore_stack (isolated directly above .rodata)
    guard_lo = stack_start - 2048
    guard_hi = stack_start
    guard_hits: list[tuple[int, int, int, int]] = []
    min_sp = [stack_end]
    in_restore = [False]
    decode_hits = [0]
    validate_hits = [0]

    def on_enter_restore(uc, _a, _s, _ud) -> None:
        in_restore[0] = True
        cur_sp = uc.reg_read(UC_ARM_REG_SP)
        paint_end = min(cur_sp - 32, stack_end)
        if paint_end > stack_start:
            uc.mem_write(stack_start, b"\xCC" * (paint_end - stack_start))

    def on_guard_write(uc, _access, address, size, value, _ud) -> None:
        if in_restore[0]:
            guard_hits.append((address, size, uc.reg_read(UC_ARM_REG_PC), uc.reg_read(UC_ARM_REG_SP)))

    def on_code_sp(uc, address, _s, _ud) -> None:
        if in_restore[0]:
            sp = uc.reg_read(UC_ARM_REG_SP)
            if sp < min_sp[0]:
                min_sp[0] = sp
            if address == (m.syms["anim_decode_frame"] & ~1):
                decode_hits[0] += 1
            elif address == (m.syms["anim_validate_file"] & ~1):
                validate_hits[0] += 1

    restore_addr = m.syms["swap_restore_on_temp"] & ~1
    m.mu.hook_add(UC_HOOK_CODE, on_enter_restore, begin=restore_addr, end=restore_addr)
    m.mu.hook_add(UC_HOOK_MEM_WRITE, on_guard_write, begin=guard_lo, end=guard_hi - 1)
    for fn_name in ("anim_validate_file", "anim_decode_frame", "swap_finish_restore_on_temp"):
        fa = m.syms[fn_name] & ~1
        m.mu.hook_add(UC_HOOK_CODE, on_code_sp, begin=fa, end=fa)
    h_ret = m.mu.hook_add(UC_HOOK_CODE, lambda uc, _a, _s, _d: uc.emu_stop(),
                          begin=0x60443AEC, end=0x60443AEC)

    m.touch_queue = [(2, 470, 24), (1, 0, 0), (0, 0, 0)]
    m.delay_count = 0
    m.max_delays = 200
    m._ret(0)
    pc = m.mu.reg_read(UC_ARM_REG_PC) | (1 if (m.mu.reg_read(UC_ARM_REG_CPSR) & 0x20) else 0)
    m.mu.emu_start(pc, SENTINEL_RET, count=1_500_000_000)
    m.mu.hook_del(h_ret)

    assert not m.shutdown_called, "LZ4 exit restore hit fallback shutdown!"
    assert m.root_original_calls == 1, "Did not return to stock root!"
    assert validate_hits[0] >= 1, f"anim_validate_file did not validate the EXIT animation (hits={validate_hits[0]})"
    assert decode_hits[0] >= 2, f"anim_decode_frame did not run on LZ4 EXIT anim (hits={decode_hits[0]})"
    source = (ROOT / "impl" / "fsx.c").read_text(encoding="utf-8")
    validate_body = source.split("static uint32_t FSX_COLD_EXT anim_validate_file", 1)[1].split(
        "static uint32_t FSX_COLD_EXT", 1)[0]
    assert "anim_decode_frame(" not in validate_body, "File validation must not pre-decode animation frames"
    assert guard_hits == [], f"RESTORE STACK OVERFLOW! Guard writes below {stack_start:#x}: {guard_hits[:8]}"
    assert min_sp[0] >= stack_start, f"SP dipped below stack_start: {min_sp[0]:#x} < {stack_start:#x}"

    stack_mem = bytes(m.mu.mem_read(stack_start, stack_size))
    untouched = 0
    for b in stack_mem:
        if b == 0xCC:
            untouched += 1
        else:
            break
    peak_bytes = stack_size - untouched
    assert peak_bytes < 2560, f"Restore stack peak usage unexpectedly high: {peak_bytes} B"

    for addr, size, expected in saved:
        actual = bytes(m.mu.mem_read(addr, size))
        assert actual == expected, f"Region {addr:#x} not restored identically after LZ4 exit"

    print(f"PASS verify_01_restore_stack: file_validate={validate_hits[0]}, decode={decode_hits[0]}, "
          f"guard_hits=0, min_sp={min_sp[0]:#x}, stack_range=[{stack_start:#x},{stack_end:#x}), "
          f"peak_used={peak_bytes}/{stack_size} B")


if __name__ == "__main__":
    main()

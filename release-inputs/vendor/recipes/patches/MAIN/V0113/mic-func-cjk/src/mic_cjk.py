"""MAIN V0113 MIC P1..P4 值 22..24 补丁的构建脚本（只服务该基线版本）。

解 SFL → 在 S-Record 文本里原地改数据字节并重算每行校验和 → pack_sfl。
不追加记录、不改记录地址/长度；所有写入点先比对原字节。

值 22..24 的执行路径见 modules/MAIN/V0113/topics/mic-func/REPORT.md §5/§10：
手咪 P 键是键码 859..862，唯一分派调用点 0xFFEED0DA 改为调用 C2 钩子，
钩子只接管 22..24，其余原样回调 0xFFF02E41。

用法: python -I patches/MAIN/V0113/mic-func-cjk/src/mic_cjk.py build --sfl <SFL> --out <DIR>
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "tools"))
import flatten  # noqa: E402
import sfl_tool  # noqa: E402

SFL_SHA256 = "de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c"
PAYLOAD_SHA256 = "66ae62ac55858e86454f7dac18e4a7e0eaad812b269fda6421d72cac83c3d597"
IMAGE_BASE = 0xFE7F5D00

TEXT_TABLE = 0xFFE87663
TEXT_STRIDE = 21
OLD_COUNT = 22
C2_TEXT = 0xFFF68E00
P_HOOK = 0xFFF69010
FUNC_ENTRY = 0xFFEFDF89
ORIG_DISPATCH = 0xFFF02E41
HOOK_SITE = 0xFFEED0DA

NEW_TEXT = {
    22: bytes([0x81, 0x82, 0x83, 0x84, 0x85]),  # 短按上一次
    23: bytes([0x81, 0x82, 0x86, 0x87]),        # 短按菜单
    24: bytes([0x88, 0x82, 0x86, 0x87]),        # 长按菜单
}
# src/pkey_hook.S 在基址 P_HOOK 下的汇编结果；tests/test_mic_cjk.py 重新汇编后比对。
HOOK_BYTES = bytes.fromhex(
    "60809081808ab88176015b03234376015f03223dfbeac0474b1e58e1755116200e7551172013755118"
    "20152e24b08a6102211e66012e13b08a610221140fb08a6112210d66112e026280052f4ff902b881b0"
    "8a628005dc9df902")

CODE_SITES = [
    (0xFFF21B37, "3D 85 15", "3D 85 18", "MIC P1 描述符 +42 上限 21→24"),
    (0xFFF21BA7, "3D 85 15", "3D 85 18", "MIC P2 描述符 +42 上限 21→24"),
    (0xFFF21C17, "3D 85 15", "3D 85 18", "MIC P3 描述符 +42 上限 21→24"),
    (0xFFF21C87, "3D 85 15", "3D 85 18", "MIC P4 描述符 +42 上限 21→24"),
    (0xFFF12E92, "75 42 15", "75 42 18", "P1 步进回调上限 21→24"),
    (0xFFF12EA6, "75 42 15", "75 42 18", "P2 步进回调上限 21→24"),
    (0xFFF12EBA, "75 42 15", "75 42 18", "P3 步进回调上限 21→24"),
    (0xFFF12ECE, "75 42 15", "75 42 18", "P4 步进回调上限 21→24"),
    (0xFFF07ADB, "75 51 16", "75 51 19", "文本表钳位 22→25"),
]
# 6 字节 mov.l #imm32；rx-elf-as 对 <0x1000000 的值默认给 5 字节 imm24 形式，
# 这里保留原指令的 6 字节编码，避免后续指令错位。
MOVL32_SITES = [
    (0xFFF07AE8, TEXT_TABLE, C2_TEXT, 0x22, "文本表基址 → C2"),
]


@dataclass
class Write:
    addr: int
    old: bytes
    new: bytes
    zone: str
    purpose: str


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def rd(flat: bytes, addr: int, size: int) -> bytes:
    return flat[addr - IMAGE_BASE:addr - IMAGE_BASE + size]


def bsr_a(addr: int, target: int) -> bytes:
    """bsr.a：05 + 相对指令地址的 24 位小端有符号位移。"""
    disp = (target - addr) & 0xFFFFFF
    if disp & 0x800000:
        disp -= 0x1000000
    return b"\x05" + (disp & 0xFFFFFF).to_bytes(3, "little")


def c2_text(flat: bytes) -> bytes:
    text = rd(flat, TEXT_TABLE, OLD_COUNT * TEXT_STRIDE)
    for v in (22, 23, 24):
        body = NEW_TEXT[v]
        text += body + b" " * (TEXT_STRIDE - len(body))
    if C2_TEXT + len(text) > P_HOOK:
        raise SystemExit(f"文本表 {len(text)} B 越过钩子起点 {P_HOOK:#x}")
    if P_HOOK % 4:
        raise SystemExit(f"钩子起点 {P_HOOK:#x} 未按 4 字节对齐")
    return text


def design_writes(flat: bytes) -> list[Write]:
    writes = []
    for addr, old, new, purpose in CODE_SITES:
        writes.append(Write(addr, bytes.fromhex(old), bytes.fromhex(new), "entry", purpose))
    for addr, old_target, new_target, prefix, purpose in MOVL32_SITES:
        old = bytes([0xFB, prefix]) + struct.pack("<I", old_target)
        new = bytes([0xFB, prefix]) + struct.pack("<I", new_target)
        writes.append(Write(addr, old, new, "entry", purpose))
    writes.append(Write(HOOK_SITE, bsr_a(HOOK_SITE, ORIG_DISPATCH), bsr_a(HOOK_SITE, P_HOOK),
                        "entry", "P 键分派入口 → C2 钩子"))
    writes.append(Write(C2_TEXT, rd(flat, C2_TEXT, len(c2_text(flat))), c2_text(flat), "C2",
                        "值文本 25×21 B"))
    writes.append(Write(P_HOOK, rd(flat, P_HOOK, len(HOOK_BYTES)), HOOK_BYTES, "C2",
                        "P 键分派钩子 90 B"))
    return writes


def parse_srec(payload: bytes) -> list[dict]:
    recs = []
    for idx, line in enumerate(payload.splitlines(keepends=True)):
        t = line.rstrip(b"\r\n")
        if not t.startswith(b"S3"):
            continue
        if t != t.lstrip():
            raise SystemExit(f"第 {idx + 1} 行有前导空白")
        n = int(t[2:4], 16)
        addr = int(t[4:12], 16)
        ln = n - 5
        data = bytes.fromhex(t[12:12 + 2 * ln].decode())
        ck = int(t[12 + 2 * ln:14 + 2 * ln], 16)
        if (sum(bytes([n]) + addr.to_bytes(4, "big") + data) + ck) & 0xFF != 0xFF:
            raise SystemExit(f"S3 记录校验和错误：{t[:16]!r}")
        recs.append({"idx": idx, "addr": addr, "n": n, "data": bytearray(data), "line": line})
    return recs


def apply_writes(payload: bytes, writes: list[Write]) -> bytes:
    recs = parse_srec(payload)
    by_idx = {r["idx"]: r for r in recs}
    index = []
    for r in recs:
        index.append((r["addr"], r["addr"] + len(r["data"]), r))
    lines = payload.splitlines(keepends=True)
    touched = set()
    for w in writes:
        for i in range(w.addr, w.addr + len(w.old)):
            hit = [(lo, hi, r) for lo, hi, r in index if lo <= i < hi]
            if len(hit) != 1:
                raise SystemExit(f"{i:#x}: 命中 {len(hit)} 条 S3 记录（必须恰好 1 条）")
            r = hit[0][2]
            off = i - r["addr"]
            if r["data"][off] != w.old[i - w.addr]:
                raise SystemExit(f"{i:#x}: 原字节 {r['data'][off]:#04x} != 声明 {w.old[i - w.addr]:#04x}")
            r["data"][off] = w.new[i - w.addr]
            touched.add(r["idx"])
    for idx in sorted(touched):
        r = by_idx[idx]
        t = r["line"].rstrip(b"\r\n")
        trail = r["line"][len(t):]
        rec = bytes([r["n"]]) + r["addr"].to_bytes(4, "big") + bytes(r["data"])
        ck = (~sum(rec)) & 0xFF
        lines[idx] = b"S3" + b"%02X%08X" % (r["n"], r["addr"]) + bytes(r["data"]).hex().upper().encode() \
            + b"%02X" % ck + trail
    return b"".join(lines)


def record_layout(payload: bytes) -> list[tuple[int, int, int]]:
    return [(r["addr"], len(r["data"]), r["n"]) for r in parse_srec(payload)]


def build(sfl_path: Path, out_dir: Path) -> Path:
    raw = sfl_path.read_bytes()
    if sha(raw) != SFL_SHA256:
        raise SystemExit(f"{sfl_path}: sha256 与基线不符")
    payload, info = sfl_tool.unpack_sfl(raw)
    if not info["crc_matches"]:
        raise SystemExit("输入 SFL CRC 不符")
    if sha(payload) != PAYLOAD_SHA256:
        raise SystemExit("解码载荷 sha256 与基线不符")
    base, flat = flatten.srec_to_flat(payload)
    if base != IMAGE_BASE:
        raise SystemExit(f"平坦镜像基址 {base:#x} != {IMAGE_BASE:#x}")

    writes = design_writes(flat)
    new_payload = apply_writes(payload, writes)
    if record_layout(new_payload) != record_layout(payload):
        raise SystemExit("S3 记录地址/长度发生变化")
    if len(new_payload) != len(payload):
        raise SystemExit(f"载荷长度变化 {len(payload)} -> {len(new_payload)}")

    out = sfl_tool.pack_sfl(raw[:sfl_tool.HEADER_SIZE], new_payload, info["tag"])
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / sfl_path.name
    dst.write_bytes(out)
    verify(raw, out, writes)
    return dst


def verify(raw_in: bytes, raw_out: bytes, writes: list[Write]) -> None:
    payload_in, _ = sfl_tool.unpack_sfl(raw_in)
    payload_out, info = sfl_tool.unpack_sfl(raw_out)
    if not info["crc_matches"]:
        raise SystemExit("产物 SFL CRC 不符")
    if len(payload_out) != len(payload_in):
        raise SystemExit("产物载荷长度变化")
    if record_layout(payload_out) != record_layout(payload_in):
        raise SystemExit("产物 S3 记录地址/长度变化")

    base_in, flat_in = flatten.srec_to_flat(payload_in)
    base_out, flat_out = flatten.srec_to_flat(payload_out)
    if (base_in, len(flat_in)) != (base_out, len(flat_out)):
        raise SystemExit("产物平坦镜像范围变化")
    allowed = [(w.addr - base_in, w.addr - base_in + len(w.old)) for w in writes]
    diffs = []
    for i, (a, b) in enumerate(zip(flat_in, flat_out)):
        if a != b and not any(lo <= i < hi for lo, hi in allowed):
            diffs.append(i)
    if diffs:
        raise SystemExit(f"{len(diffs)} 个字节在声明区间外被改动，首个偏移 {diffs[0] + base_in:#x}")
    for w in writes:
        got = flat_out[w.addr - base_in:w.addr - base_in + len(w.new)]
        if got != w.new:
            for i in range(len(w.new)):
                if got[i] != w.new[i]:
                    raise SystemExit(f"{w.addr + i:#x}: 新字节 {got[i]:#04x} != 设计 {w.new[i]:#04x}")
    changed = sum(1 for a, b in zip(payload_in, payload_out) if a != b)
    print(f"平坦镜像差异 {sum(1 for a, b in zip(flat_in, flat_out) if a != b)} B；"
          f"S-Record 文本差异 {changed} B")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--sfl", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    dst = build(a.sfl, a.out)
    raw = dst.read_bytes()
    _, info = sfl_tool.unpack_sfl(raw)
    print(f"{dst}\nsha256 {sha(raw)}\ncrc {info['declared_crc']}\nsize {len(raw)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

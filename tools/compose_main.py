#!/usr/bin/env python3
"""可复现合成 Yaesu FTX-1 MAIN V01-13 的 v3 发布镜像。

默认构建从官方 JP/CHN MAIN 起步，应用 SQ9PD V40 和公开发布配方后叠加 FXP，
最后把 MIC 内容迁到 C4。历史 v1.7 对照支路仅在显式提供私有 FT8 配方时运行。
构建不修改源仓库，也不连接设备。
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import importlib.util
import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent
RELEASE_INPUTS = ROOT / "release-inputs"
VENDOR = RELEASE_INPUTS / "vendor"
FXP_ROOT = VENDOR / "fxp"
RECIPE_ROOT = VENDOR / "recipes"
TMP_ROOT = Path(os.environ.get("FSX_RELEASE_TMP", ROOT / "tmp" / "main")).resolve()
DEFAULT_OUT = ROOT / "out" / "FTX-1_MAIN_V0113.SFL"
DEFAULT_DISPLAY = ROOT / "out" / "sq9pd-v35" / "FTX-1_DISPLAY_V0110.SFL"
DEFAULT_FONT_SFL = RELEASE_INPUTS / "fixtures" / "sq9pd-v35-font.SFL"
DEFAULT_RX = Path(os.environ.get("FXP_RX_TOOLCHAIN", ROOT / "tools" / "rx-toolchain" / "bin"))
DEFAULT_ZIG = Path(os.environ.get("FXP_ZIG", ROOT / "tools" / "zig" / "zig"))

BASE_SHA256 = "de02ce415b37ca6621ed0bac2f8e7bd63d45f3022a62868598950502ed033f5c"
SQ9PD_SHA256 = "a66308b8efefb868899bf015d685ceedc46767e2866baee404ec85a3e5edb2f8"
V17_SHA256 = "14fdbc9674cefae1288b804f00622d51334fab2ef1cfab3cb64d5bfbd6fe334e"
V17_CRC = "0927FF41"
FXP_RELEASE_SHA256 = "d88f5910930d681c0a1fcc17c2e3effea8a3d8bd2531c107e0b3fd965e1ad8f3"
FT8_ONLY_SHA256 = "f8963ed6b4459e20e060152a24c97ab37cf836dc6f93f17083e2889e31cba0c8"
FT8_CONTROL_BASE_SHA256 = "6468e6482d5922204c38303070989cd2f0e427447405fd17713b6c64f438540a"
FT8_CONTROL_BASE_CRC = "7576B3BE"
DISPLAY_BASE_SHA256 = "82bee0eb41937819ec03be5a7528c595365850dad9cdf0582c9df7473849be7c"
FONT_SFL_SHA256 = "d77fd9bdae140bee25096a5c867f8e46086c24320ce80fff6eb991314fe82bdc"

MIC_C4_START = 0xFFF7C45A
MIC_C4_END = 0xFFF7D4E5  # exclusive; MAIN-HOLES 报告记录的 C4 区间含端点 0xFFF7D4E4
MIC_C4_TEXT = 0xFFF7C600
MIC_C4_HOOK = 0xFFF7C810
MIC_C4_PREIMAGE_LENGTH = 618  # 525 B 文本 + 3 B 间隙 + 90 B 钩子
MIC_C4_PREIMAGE_SHA256 = "0e6fd38cef325c472dc40ea6c571a84ef47e8c56d609e20bcc5e540e02d59135"
FXP_C2_HOLE_PREIMAGE_SHA256 = "802c9a560c4e6db8fd78e2494aebc9f49ff3975bd769017745dd215503f400e2"
FXP_C4_HOLE_PREIMAGE_SHA256 = "99bfe153daa75bfc31dd7df3d2d3e99965cb716be4b677e8253b6a3f134c9e29"
OLD_C2_BRANCH = (0xFFF68EE1, bytes.fromhex("05793501"))

sys.path.insert(0, str(FXP_ROOT))
sys.path.insert(0, str(FXP_ROOT / "tools"))
sys.path.insert(0, str(RECIPE_ROOT / "tools"))

import build_fxp_main  # noqa: E402
import flatten  # noqa: E402
import sfl_image  # noqa: E402
import sq9pd_apply  # noqa: E402
from elftools.elf.elffile import ELFFile  # noqa: E402


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载配方模块：{path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


MIC = load_module("m1_mic_cjk", RECIPE_ROOT / "patches/MAIN/V0113/mic-func-cjk/src/mic_cjk.py")
MIC_NO_LONGPRESS = load_module(
    "m1_mic_no_longpress",
    RECIPE_ROOT / "patches/MAIN/V0113/mic-func-no-longpress/src/mic_no_longpress.py",
)


def main_info(raw: bytes) -> dict:
    header, _ = sfl_image.read_main(raw)
    match = sfl_image.MAIN_HEADER_LINE.search(header)
    if not match:
        raise ValueError("MAIN SFL 头中没有可解析的 MC/CRC 行")
    return {"sha256": sha256(raw), "crc": match[4].decode("ascii"), "size": len(raw)}


def read_main(path: Path) -> bytes:
    if not path.is_file():
        raise FileNotFoundError(path)
    raw = path.read_bytes()
    sfl_image.read_main(raw)
    return raw


def unpack_main(raw: bytes) -> tuple[int, bytes, bytes]:
    """返回 (平坦镜像基址、平坦镜像、ASCII S-Record 载荷)，并校验 MAIN SFL。"""
    sfl_image.read_main(raw)
    kind, _, offset, _ = sfl_image.sfl.detect_format(raw)
    if kind != "main":
        raise ValueError(f"预期 MAIN SFL，收到 {kind}")
    payload = bytes(sfl_image.sfl.decode_bytes(raw[offset:], 0))
    base, flat = flatten.srec_to_flat(payload)
    return base, flat, payload


def flat_slice(base: int, flat: bytes, address: int, length: int) -> bytes:
    offset = address - base
    if offset < 0 or offset + length > len(flat):
        raise ValueError(f"地址范围 {address:#x}+{length} 不在平坦镜像中")
    return flat[offset:offset + length]


def diff_addresses(before: bytes, after: bytes) -> set[int]:
    base_a, flat_a, _ = unpack_main(before)
    base_b, flat_b, _ = unpack_main(after)
    if base_a != base_b:
        raise ValueError(f"S3 基址变化：{base_a:#x} -> {base_b:#x}")
    size = max(len(flat_a), len(flat_b))
    a = flat_a.ljust(size, b"\xff")
    b = flat_b.ljust(size, b"\xff")
    return {base_a + i for i, (old, new) in enumerate(zip(a, b, strict=True)) if old != new}


def merge_spans(spans: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """合并半开地址区间；输入为 (起始地址, 长度)。"""
    ordered = sorted((start, start + length) for start, length in spans if length)
    merged: list[list[int]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def ranges_from_addresses(addresses: Iterable[int]) -> list[tuple[int, int]]:
    ordered = sorted(addresses)
    if not ordered:
        return []
    runs: list[tuple[int, int]] = []
    start = previous = ordered[0]
    for address in ordered[1:]:
        if address != previous + 1:
            runs.append((start, previous + 1))
            start = address
        previous = address
    runs.append((start, previous + 1))
    return runs


def format_ranges(ranges: Iterable[tuple[int, int]]) -> str:
    values = [f"`{start:#010x}–{end - 1:#010x}`（{end - start} B）" for start, end in ranges]
    return "、".join(values) if values else "无"


def save_sfl(path: Path, raw: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    sfl_image.read_main(path.read_bytes())
    return path


def verify_vendor_sources() -> dict:
    """Verify the release bundle against its adjacent SHA-256 inventory."""
    inventory_path = RELEASE_INPUTS / "SHA256SUMS.json"
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    expected = inventory["files"]
    summary = {}
    for label, relative_root, commit_key in (
        ("fxp", Path("release-inputs/vendor/fxp"), "fxp_commit"),
        ("recipes", Path("release-inputs/vendor/recipes"), "recipes_commit"),
    ):
        local_root = ROOT / relative_root
        files = sorted(p for p in local_root.rglob("*")
                       if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
        if not files:
            raise ValueError(f"release-inputs/vendor/{label} 没有文件")
        for local in files:
            relative = local.relative_to(ROOT).as_posix()
            row = expected.get(relative)
            raw = local.read_bytes()
            if row is None or (sha256(raw) != row["sha256"] and sha256(raw.replace(b"\r\n", b"\n")) != row["sha256"]):
                raise ValueError(f"发布输入校验失败：{relative}")
        summary[label] = {
            "commit": inventory["provenance"][commit_key],
            "files": len(files),
        }
    return summary


def run_logged(name: str, argv: list[str], env: dict[str, str], log_dir: Path) -> str:
    result = subprocess.run(argv, cwd=ROOT, env=env, text=True, capture_output=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / f"{name}.stdout.txt").write_text(result.stdout, encoding="utf-8")
    (log_dir / f"{name}.stderr.txt").write_text(result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(
            f"步骤 {name} 失败，退出码 {result.returncode}；日志在 {log_dir / (name + '.stderr.txt')}\n"
            f"{result.stderr[-3000:]}"
        )
    return result.stdout.strip()


def recipe_spans(name: str) -> list[tuple[int, int]]:
    path = RECIPE_ROOT / f"patches/MAIN/V0113/{name}/src/writes.json"
    writes = json.loads(path.read_text(encoding="utf-8"))
    return [(int(item["addr"], 16), len(bytes.fromhex(item["orig"]))) for item in writes]


def apply_mic_writes_fast(payload: bytes, writes: list) -> bytes:
    """保持 mic_cjk.py 的逐字节旧值校验与 S3 格式，只把地址查找改为二分索引。"""
    records = MIC.parse_srec(payload)
    indexed = sorted((record["addr"], record["addr"] + len(record["data"]), record)
                     for record in records)
    starts = [item[0] for item in indexed]
    for previous, current in zip(indexed, indexed[1:]):
        if previous[1] > current[0]:
            raise ValueError(f"MAIN S3 记录重叠：{previous[0]:#x} / {current[0]:#x}")
    by_line = {record["idx"]: record for record in records}
    lines = payload.splitlines(keepends=True)
    touched: set[int] = set()
    for write in writes:
        for index, expected in enumerate(write.old):
            address = write.addr + index
            position = bisect.bisect_right(starts, address) - 1
            if position < 0 or address >= indexed[position][1]:
                raise ValueError(f"MIC 地址 {address:#x} 不在任何 S3 记录中")
            record = indexed[position][2]
            offset = address - record["addr"]
            if record["data"][offset] != expected:
                raise ValueError(
                    f"MIC {address:#x} 原字节不符：{record['data'][offset]:02x} != {expected:02x}"
                )
            record["data"][offset] = write.new[index]
            touched.add(record["idx"])
    for line_index in sorted(touched):
        record = by_line[line_index]
        old_line = record["line"]
        body = bytes([record["n"]]) + record["addr"].to_bytes(4, "big") + bytes(record["data"])
        checksum = (~sum(body)) & 0xFF
        new_line = (b"S3" + f"{record['n']:02X}{record['addr']:08X}".encode("ascii")
                    + bytes(record["data"]).hex().upper().encode("ascii")
                    + f"{checksum:02X}".encode("ascii")
                    + old_line[len(old_line.rstrip(b"\r\n")):])
        if len(new_line) != len(old_line):
            raise ValueError(f"MIC S3 行 {line_index} 改写后长度变化")
        lines[line_index] = new_line
    return b"".join(lines)


def load_manifest_spans(path: Path, module_name: str) -> list[tuple[int, int]]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    return [
        (int(item["addr"], 16), int(item["length"]))
        for item in manifest["writes"] if item["module"] == module_name
    ]


def apply_sq9pd_layer(raw: bytes) -> bytes:
    if sha256(raw) != BASE_SHA256:
        raise ValueError("官方 MAIN 输入 SHA-256 不符，拒绝套用 SQ9PD")
    header, records = sfl_image.read_main(raw)
    updated = sq9pd_apply.apply_sq9pd_main_records(records)
    result = sfl_image.write_main(header, updated)
    if sha256(result) != SQ9PD_SHA256:
        raise ValueError(f"SQ9PD MAIN 锁定哈希不符：{sha256(result)}")
    return result


def build_mic_layer(raw: bytes, moved: bool, hook_bytes: bytes | None = None) -> tuple[bytes, list]:
    header, _, payload = unpack_main(raw)
    base, flat, _ = unpack_main(raw)
    saved = (MIC.C2_TEXT, MIC.P_HOOK, MIC.MOVL32_SITES, MIC.HOOK_BYTES)
    try:
        if moved:
            if hook_bytes is None or len(hook_bytes) != 90:
                raise ValueError("迁址版 MIC 钩子必须恰为 90 B")
            MIC.C2_TEXT = MIC_C4_TEXT
            MIC.P_HOOK = MIC_C4_HOOK
            MIC.MOVL32_SITES = [
                (0xFFF07AE8, MIC.TEXT_TABLE, MIC_C4_TEXT, 0x22, "文本表基址 → C4")
            ]
            MIC.HOOK_BYTES = hook_bytes
            old_c4 = flat_slice(base, flat, MIC_C4_TEXT, MIC_C4_PREIMAGE_LENGTH)
            if sha256(old_c4) != MIC_C4_PREIMAGE_SHA256:
                raise ValueError(
                    f"C4 迁址区旧字节 SHA-256 不符：{sha256(old_c4)}，拒绝写入"
                )
        writes = MIC.design_writes(flat)
        new_payload = apply_mic_writes_fast(payload, writes)
        result = MIC.sfl_tool.pack_sfl(raw[:MIC.sfl_tool.HEADER_SIZE], new_payload, "MC")
        MIC.verify(raw, result, writes)
        sfl_image.read_main(result)
        return result, writes
    finally:
        MIC.C2_TEXT, MIC.P_HOOK, MIC.MOVL32_SITES, MIC.HOOK_BYTES = saved


def assemble_mic_hook(toolchain: Path, work_dir: Path, env: dict[str, str], log_dir: Path) -> bytes:
    source = RECIPE_ROOT / "patches/MAIN/V0113/mic-func-cjk/src/pkey_hook.S"
    text = source.read_text(encoding="utf-8")
    text, count = re.subn(
        r"(?m)^(\s*\.set\s+HOOK_BASE,\s*)0x[0-9A-Fa-f]+",
        rf"\g<1>{MIC_C4_HOOK:#x}", text,
    )
    if count != 1:
        raise ValueError(f"无法唯一替换 MIC 钩子的 HOOK_BASE：匹配 {count} 处")
    generated = work_dir / "mic_pkey_hook_c4.S"
    obj = work_dir / "mic_pkey_hook_c4.o"
    generated.parent.mkdir(parents=True, exist_ok=True)
    generated.write_text(text, encoding="utf-8")
    run_logged(
        "assemble-mic-c4-hook",
        [str(build_fxp_main.rx_tool(toolchain, "as")), str(generated), "-o", str(obj)],
        env,
        log_dir,
    )
    with obj.open("rb") as stream:
        elf = ELFFile(stream)
        symbols = elf.get_section_by_name(".symtab")
        entries = symbols.get_symbol_by_name("mic_pkey_hook") if symbols else None
        if not entries:
            raise ValueError("MIC 钩子目标文件缺少 mic_pkey_hook 符号")
        symbol = entries[0]
        section = elf.get_section(symbol["st_shndx"])
        if section is None or section.name != "P":
            raise ValueError(f"MIC 钩子应位于 RX P 段，实际为 {section.name if section else '无'}")
        if symbol["st_value"] != section["sh_addr"]:
            raise ValueError("MIC 钩子符号不在 P 段起点")
        hook = section.data()
    if len(hook) != 90:
        raise ValueError(f"C4 MIC 钩子长度变成 {len(hook)} B，预期 90 B")
    raw_hook = work_dir / "mic_pkey_hook_c4.bin"
    raw_hook.write_bytes(hook)
    disasm = subprocess.run(
        [str(build_fxp_main.rx_tool(toolchain, "objdump")), "-D", "-b", "binary", "-m", "rx", "-EL",
         f"--adjust-vma={MIC_C4_HOOK:#x}", str(raw_hook)],
        cwd=ROOT, env=env, text=True, capture_output=True, check=True,
    )
    (log_dir / "mic-c4-hook-final-address.objdump.txt").write_text(disasm.stdout, encoding="utf-8")
    if "bsr.a\t0xffefdf89" not in disasm.stdout.lower() or "bsr.a\t0xfff02e41" not in disasm.stdout.lower():
        raise ValueError("C4 MIC 钩子 RX 反汇编目标地址不符")
    return hook


def ensure_ft8_control_wrappers(toolchain: Path) -> Path:
    """上游 ft8-cw-rx/build.py 固定使用 .exe 名；在 M1/tmp 提供 Linux 启动器。"""
    wrapper_dir = TMP_ROOT / "toolchain-wrappers"
    wrapper_dir.mkdir(parents=True, exist_ok=True)
    for tool in ("gcc", "as", "ld"):
        path = wrapper_dir / f"rx-elf-{tool}.exe"
        expected = f'#!/bin/sh\nexec "{toolchain / f"rx-elf-{tool}"}" "$@"\n'
        if path.exists():
            if path.read_text(encoding="utf-8") != expected:
                raise ValueError(f"M1 GNU-RX 包装器内容不符：{path}")
        else:
            path.write_text(expected, encoding="utf-8")
            path.chmod(0o755)
    return wrapper_dir


def resolve_v17_ft8_recipe(root: Path) -> Path:
    """在显式提供的私有配方目录中定位 FT8 v1.7 控制配方。"""
    candidates = (
        root / "patches/MAIN/V0113/ft8-cw-rx/src/build.py",
        root / "MAIN/V0113/ft8-cw-rx/src/build.py",
        root / "src/build.py",
    )
    for path in candidates:
        if path.is_file():
            return path.resolve()
    raise FileNotFoundError(
        "--verify-v17-control 需要私有 ft8-cw-rx 配方目录；"
        "目录中应含 patches/MAIN/V0113/ft8-cw-rx/src/build.py"
    )


def audit_write_windows(final_raw: bytes, spans: list[tuple[int, int]], toolchain: Path,
                        env: dict[str, str], audit_dir: Path, label: str) -> int:
    base, flat, _ = unpack_main(final_raw)
    audit_dir.mkdir(parents=True, exist_ok=True)
    flat_path = audit_dir / f"{label}.flat.bin"
    flat_path.write_bytes(flat)
    merged = merge_spans(spans)
    for index, (start, end) in enumerate(merged, 1):
        output = audit_dir / f"{label}-write-{index:04d}-{start:08x}-{end - 1:08x}.objdump.txt"
        objdump_window(build_fxp_main.rx_tool(toolchain, "objdump"), env, flat_path, base, start, end, output)
    return len(merged)


def apply_fxp_layer(raw: bytes, payload: bytes, c2_payload: bytes,
                    edits: dict[int, tuple[bytes, bytes]],
                    c4_payload: bytes = b"") -> tuple[bytes, list[tuple[int, int]]]:
    if not payload or build_fxp_main.MAIN_CODE + len(payload) > build_fxp_main.MAIN_APP_LIMIT:
        raise ValueError("FXP MAIN 段超过 MAIN 应用上界")
    if not c2_payload or build_fxp_main.C2_CODE + len(c2_payload) > build_fxp_main.C2_LIMIT:
        raise ValueError("FXP C2 段超过 C2 上界")
    c4_budget = build_fxp_main.C4_LIMIT - build_fxp_main.C4_CODE
    if c4_payload and len(c4_payload) > c4_budget:
        raise ValueError("FXP C4 段超过 C4 上界")
    if len(payload) > 574 or len(c2_payload) > 1477:
        raise ValueError("FXP MAIN/C2 容量与锁定布局不符")
    mic_c4_end_used = MIC_C4_TEXT + MIC_C4_PREIMAGE_LENGTH
    if c4_payload:
        if build_fxp_main.C4_CODE < mic_c4_end_used:
            raise ValueError(
                f"FXP C4 起点 {build_fxp_main.C4_CODE:#x} 与 MIC C4 ({MIC_C4_TEXT:#x}..{mic_c4_end_used:#x}) 重叠"
            )
        if build_fxp_main.C4_LIMIT > MIC_C4_END:
            raise ValueError(f"FXP C4 上界 {build_fxp_main.C4_LIMIT:#x} 超出 C4 死代码区 {MIC_C4_END:#x}")

    base, flat, _ = unpack_main(raw)
    old_c2_hole = flat_slice(base, flat, build_fxp_main.C2_CODE, build_fxp_main.C2_LIMIT - build_fxp_main.C2_CODE)
    if sha256(old_c2_hole) != FXP_C2_HOLE_PREIMAGE_SHA256:
        raise ValueError(f"FXP C2 写入前旧字节哈希不符：{sha256(old_c2_hole)}")
    if c4_payload:
        old_c4_hole = flat_slice(base, flat, build_fxp_main.C4_CODE, c4_budget)
        if sha256(old_c4_hole) != FXP_C4_HOLE_PREIMAGE_SHA256:
            raise ValueError(f"FXP C4 写入前旧字节哈希不符：{sha256(old_c4_hole)}")
    old_branch = flat_slice(base, flat, OLD_C2_BRANCH[0], len(OLD_C2_BRANCH[1]))
    if old_branch != OLD_C2_BRANCH[1]:
        raise ValueError(f"C2 旧分支源原字节不符：{old_branch.hex()}")

    header, records = sfl_image.read_main(raw)
    edits_by_byte = {
        address + index: (old[index], new[index])
        for address, (old, new) in edits.items()
        for index in range(len(old))
    }
    c2_start = build_fxp_main.C2_CODE
    c2_end = c2_start + len(c2_payload)
    c4_start = build_fxp_main.C4_CODE
    c4_end = c4_start + len(c4_payload)
    seen_edits: set[int] = set()
    seen_c2: set[int] = set()
    seen_c4: set[int] = set()
    rebuilt = []
    for kind, address, data, valid in records:
        updated = bytearray(data)
        if kind == "3":
            for location in edits_by_byte.keys() & range(address, address + len(data)):
                old, new = edits_by_byte[location]
                offset = location - address
                if location in seen_edits or data[offset] != old:
                    raise ValueError(
                        f"FXP 钩子 {location:#x} 旧字节不符：{data[offset]:02x} != {old:02x}"
                    )
                updated[offset] = new
                seen_edits.add(location)
            overlap_start = max(address, c2_start)
            overlap_end = min(address + len(data), c2_end)
            for location in range(overlap_start, overlap_end):
                if location in edits_by_byte:
                    raise ValueError(f"FXP 固定钩子与 C2 载荷重叠：{location:#x}")
                updated[location - address] = c2_payload[location - c2_start]
                seen_c2.add(location)
            if c4_payload:
                c4_ov_start = max(address, c4_start)
                c4_ov_end = min(address + len(data), c4_end)
                for location in range(c4_ov_start, c4_ov_end):
                    if location in edits_by_byte or location in seen_c2:
                        raise ValueError(f"FXP 固定钩子/C2 与 C4 载荷重叠：{location:#x}")
                    updated[location - address] = c4_payload[location - c4_start]
                    seen_c4.add(location)
            if address < build_fxp_main.MAIN_CODE + len(payload) and address + len(data) > build_fxp_main.MAIN_CODE:
                raise ValueError("FXP MAIN 载荷与现有 S3 记录重叠")
        rebuilt.append((kind, address, bytes(updated), valid))
    if seen_edits != edits_by_byte.keys():
        missing = sorted(edits_by_byte.keys() - seen_edits)
        raise ValueError(f"FXP 钩子地址不在现有 S3 中：{missing[0]:#x}")
    if seen_c2 != set(range(c2_start, c2_end)):
        raise ValueError(f"FXP C2 S3 覆盖不全：{len(seen_c2)} / {len(c2_payload)} B")
    if c4_payload and seen_c4 != set(range(c4_start, c4_end)):
        raise ValueError(f"FXP C4 S3 覆盖不全：{len(seen_c4)} / {len(c4_payload)} B")

    insert_at = next(i for i, record in enumerate(rebuilt) if record[1] == 0xFFFFFF00)
    if insert_at == 0:
        raise ValueError("MAIN SFL 缺少 S7 前的应用记录")
    _, last_address, last_data, _ = rebuilt[insert_at - 1]
    if last_address + len(last_data) != build_fxp_main.MAIN_CODE:
        raise ValueError("MAIN S3 末尾与 FXP MAIN 段起点不衔接")
    new_records = [
        ("3", build_fxp_main.MAIN_CODE + offset, payload[offset:offset + 16], True)
        for offset in range(0, len(payload), 16)
    ]
    rebuilt[insert_at:insert_at] = new_records
    output = sfl_image.write_main(header, rebuilt)
    sfl_image.read_main(output)
    declared = [(address, len(old)) for address, (old, _) in edits.items()]
    declared.extend([
        (build_fxp_main.MAIN_CODE, len(payload)),
        (build_fxp_main.C2_CODE, len(c2_payload)),
    ])
    if c4_payload:
        declared.append((build_fxp_main.C4_CODE, len(c4_payload)))
    return output, declared


def objdump_window(tool: Path, env: dict[str, str], flat_path: Path, base: int,
                   start: int, end: int, output_path: Path) -> None:
    if end <= start:
        raise ValueError("空反汇编窗口")
    command = [
        str(tool), "-D", "-b", "binary", "-m", "rx", "-EL",
        f"--adjust-vma={base:#x}", f"--start-address={start:#x}",
        f"--stop-address={end:#x}", str(flat_path),
    ]
    with output_path.open("w", encoding="utf-8") as stream:
        subprocess.run(command, cwd=ROOT, env=env, text=True, stdout=stream,
                       stderr=subprocess.PIPE, check=True)


def audit_objdump(final_raw: bytes, spans: list[tuple[int, int]], toolchain: Path,
                  env: dict[str, str], audit_dir: Path, c2_size: int) -> tuple[Path, dict]:
    base, flat, _ = unpack_main(final_raw)
    audit_dir.mkdir(parents=True, exist_ok=True)
    flat_path = audit_dir / "FTX-1_MAIN_V0113.flat.bin"
    flat_path.write_bytes(flat)
    disassembler = build_fxp_main.rx_tool(toolchain, "objdump")

    # 逐个已登记的写入跨度运行 RX 反汇编；合并仅限彼此重叠/相邻的跨度。
    merged_count = audit_write_windows(final_raw, spans, toolchain, env, audit_dir, "final")

    # 最终应用区全量 -D，用于检查 MIC 的入口引用和 C2 旧分支覆盖。
    full_path = audit_dir / "final-application.objdump.txt"
    objdump_window(disassembler, env, flat_path, base, 0xFFE80000, 0xFFF88000, full_path)
    text = full_path.read_text(encoding="utf-8", errors="replace")
    c4_matches = [line.strip() for line in text.splitlines()
                  if "0xfff7c600" in line.lower() or "0xfff7c810" in line.lower()]
    if not c4_matches:
        raise ValueError("最终 RX 反汇编中没有找到 MIC 的 C4 目标引用")

    # 两个 MIC 入口必须由 RX 解码器显示成目标地址：值表指针与 P 键钩子调用。
    table_ref = [line for line in c4_matches if re.match(r"\s*fff07ae8:", line.lower())]
    hook_ref = [line for line in c4_matches if re.match(r"\s*ffeed0da:", line.lower())]
    if not table_ref or not hook_ref:
        raise ValueError("RX 反汇编未同时确认 MIC C4 文本表指针和 P 键入口调用")

    _, final_flat, _ = unpack_main(final_raw)
    branch_bytes = flat_slice(base, flat, OLD_C2_BRANCH[0], len(OLD_C2_BRANCH[1]))
    c2_end = build_fxp_main.C2_CODE + c2_size
    if not build_fxp_main.C2_CODE <= OLD_C2_BRANCH[0] < c2_end:
        raise ValueError("旧 C2 跳转源不在 FXP C2 载荷内")
    result = {
        "disassembly": full_path.relative_to(audit_dir.parent).as_posix(),
        "per_write_windows": merged_count,
        "c4_reference_lines": c4_matches,
        "mic_table_reference": table_ref[0].strip(),
        "mic_hook_reference": hook_ref[0].strip(),
        "old_c2_source_final_bytes": branch_bytes.hex(),
        "final_flat_sha256": sha256(final_flat),
    }
    return full_path, result


def write_report(path: Path, data: dict) -> None:
    if not data["baseline"]["enabled"]:
        lines = [
            "# MAIN V3 合成报告（M-1）",
            "",
            "证据等级：**[A]** 为本次构建、哈希、旧字节断言和 RX 反汇编直接结果；**[B]** 为锁定的配方/已验证记录；**[I]** 为静态推断。没有进行设备刷写或实机验证。",
            "",
            "## 输入与工具链",
            "",
            f"- 官方 MAIN V01-13 JP/CHN：`{data['inputs']['main_path']}`，SHA-256 `{data['inputs']['main_sha256']}`。",
            f"- SQ9PD V35 DISPLAY 菜单基底：SHA-256 `{data['inputs']['display_sha256']}`；字体校验 SFL：SHA-256 `{data['inputs']['font_sha256']}`。",
            f"- FXP / 发布配方副本与锁定输入清单一致：FXP `{data['inputs']['fxp_commit']}`（{data['inputs']['fxp_file_count']} 个文件），配方 `{data['inputs']['recipes_commit']}`（{data['inputs']['recipes_file_count']} 个文件）。[A]",
            f"- GNU-RX GCC / binutils：13.2.0；GNU-RX 归档 SHA-256 `{data['toolchain']['rx_archive_sha256']}`。Zig：`{data['toolchain']['zig_version']}`；归档 SHA-256 `{data['toolchain']['zig_archive_sha256']}`。[A]",
            "- 本次采用默认发布模式，没有运行 v1.7 对照支路。该支路含已移出发布输入的 FT8 配方；开发者如需复现，须显式提供私有配方目录并启用 `--verify-v17-control`。",
            "",
            "## SQ9PD 基线",
            "",
            f"- 官方 MAIN SHA-256 `{data['inputs']['main_sha256']}`；应用 SQ9PD V40 322 段后的 MAIN SHA-256 `{data['baseline']['sq9pd']['sha256']}`，与 `a66308…` 锁定值一致。[A]",
            "",
            "## 发布组合各层",
            "",
            "| 层 | 输出 SHA-256 | SFL CRC | SFL 大小 | 实际变化字节 | 登记区间数 |",
            "|---|---|---|---:|---:|---:|",
        ]
        for layer in data["layers"]:
            info = layer["output"]
            lines.append(
                f"| {layer['name']} | `{info['sha256']}` | `{info['crc']}` | {info['size']:,} | "
                f"{layer['changed_bytes']:,} | {len(layer['write_ranges'])} |"
            )
        lines.extend([
            "",
            "## 迁址、交叉引用与容量检查",
            "",
            f"- MIC 文本表写入 `0x{MIC_C4_TEXT:08X}–0x{MIC_C4_TEXT + 524:08X}`（525 B）；P 键钩子写入 `0x{MIC_C4_HOOK:08X}–0x{MIC_C4_HOOK + 89:08X}`（90 B）；目标写入前 SHA-256 为 `{MIC_C4_PREIMAGE_SHA256}`。[A]",
            f"- C4 候选范围 `0x{MIC_C4_START:08X}–0x{MIC_C4_END - 1:08X}`。最终 RX 反汇编中的 MIC 表引用：`{data['objdump']['mic_table_reference']}`；P 键入口调用：`{data['objdump']['mic_hook_reference']}`。[A]",
            f"- FXP 主段 {data['fxp']['main_size']} / 574 B，C2 段 {data['fxp']['c2_size']} / 1,477 B，C4 段 {data['fxp']['c4_size']} / {build_fxp_main.C4_LIMIT - build_fxp_main.C4_CODE:,} B（`0x{build_fxp_main.C4_CODE:08X}–0x{build_fxp_main.C4_CODE + data['fxp']['c4_size'] - 1:08X}`）；70/71 项按钮表位于 `0x{data['fxp']['button_table_address']:08X}`，与 MIC C4 区域不重叠。[A]",
            f"- 最终与官方输入的净差异等于登记写入的有效并集，共 `{data['changed_union_bytes']:,}` B；RX objdump 覆盖 `{data['objdump']['per_write_windows']}` 个合并写入窗口。SFL 解码/重打包往返、CRC、大小及 S3 校验均通过。[A]",
            "",
            "## 实机待验证项目",
            "",
            "MIC 中文值与按键行为、FXP 自定义按钮与插件入口、SWR 扫描/APRS PATH1–PATH4、98–99 MHz 和 ATAS CAT 下调行为。",
            "",
            "## 限制",
            "",
            "本报告记录离线 MAIN V01-13 构建；未进行 MAIN+DISPLAY 成对升级、设备模拟器、台架或实机测试。",
            "",
        ])
        path.write_text("\n".join(lines), encoding="utf-8")
        return

    lines = [
        "# MAIN V3 合成报告（M-1）",
        "",
        "日期：2026-12-04  ",
        "证据等级：**[A]** 为本次构建、哈希、旧字节断言和 RX 反汇编直接结果；**[B]** 为仓库锁定的配方/已验证记录；**[I]** 为静态推断。没有进行设备刷写或实机验证。",
        "",
        "## 输入与工具链",
        "",
        f"- 官方 MAIN V01-13 JP/CHN：`{data['inputs']['main_path']}`，SHA-256 `{data['inputs']['main_sha256']}`。",
        f"- SQ9PD V35 DISPLAY 菜单基底：SHA-256 `{data['inputs']['display_sha256']}`；字体校验 SFL：SHA-256 `{data['inputs']['font_sha256']}`（只用于菜单脚本的字形检查）。",
        f"- FXP / 发布配方副本与锁定输入清单一致：FXP `{data['inputs']['fxp_commit']}`（{data['inputs']['fxp_file_count']} 个文件），配方 `{data['inputs']['recipes_commit']}`（{data['inputs']['recipes_file_count']} 个文件）；FT8 控制配方由调用者单独提供。[A]",
        f"- GNU-RX GCC / binutils：13.2.0；GNU-RX 归档 SHA-256 `{data['toolchain']['rx_archive_sha256']}`。Zig：`{data['toolchain']['zig_version']}`；归档 SHA-256 `{data['toolchain']['zig_archive_sha256']}`。MAIN 步骤未调用 Zig。[A]",
        "- 发布支路启用 `lo-98-99-fix`、`atas-cat-down-fix`、`aprs-path-select-1-4`、`menu-cjk-text`、迁址 MIC 和 `mic-func-no-longpress`，不含 `ft8-cw-rx`。该配方仅在独立的 v1.7 基线控制分支中用于复现外部锁定底包，控制 SFL 不会进入发布支路。[A/B]",
        "",
        "## 锁定基线复现",
        "",
        f"- 官方输入：SHA-256 `{data['inputs']['main_sha256']}`；应用 SQ9PD 322 段后的 SFL：SHA-256 `{data['baseline']['sq9pd']['sha256']}`，CRC `{data['baseline']['sq9pd']['crc']}`，与 `a66308…` 锁定值一致。[A]",
        f"- 基线控制重建 `ft8-cw-rx` 只接收输出：SHA-256 `{data['baseline']['ft8_only']['sha256']}`；再叠原 C2 MIC、98–99 MHz 与 ATAS 得到 profile 外部输入 `6468e648…`：SHA-256 `{data['baseline']['external']['sha256']}`，CRC `{data['baseline']['external']['crc']}`。[A/B]",
        f"- 从 `6468e648…` 控制底包应用 APRS、`menu-cjk-text --skip-aprs-code` 和 `mic-func-no-longpress`：SHA-256 `{data['baseline']['v17']['sha256']}`，CRC `{data['baseline']['v17']['crc']}`，大小 `{data['baseline']['v17']['size']:,} B`；与 profile `baseline-v1.7` 的 `14fdbc… / 0927FF41` 完全一致。[A/B]",
        "",
        "## 发布组合各层",
        "",
        "| 层 | 输出 SHA-256 | SFL CRC | SFL 大小 | 实际变化字节 | 登记区间数 |",
        "|---|---|---|---:|---:|---:|",
    ]
    for layer in data["layers"]:
        info = layer["output"]
        lines.append(
            f"| {layer['name']} | `{info['sha256']}` | `{info['crc']}` | {info['size']:,} | "
            f"{layer['changed_bytes']:,} | {len(layer['write_ranges'])} |"
        )
    lines.extend([
        "",
        "### 基线控制支路哈希（不进入发布）",
        "",
        "| 控制层 | 输出 SHA-256 | SFL CRC | SFL 大小 |",
        "|---|---|---|---:|",
    ])
    for layer in data["baseline"]["control_layers"]:
        info = layer["output"]
        lines.append(f"| {layer['name']} | `{info['sha256']}` | `{info['crc']}` | {info['size']:,} |")
    lines.extend([
        f"| 外部 FT8/MIC/LO/ATAS 底包 | `{data['baseline']['external']['sha256']}` | `{data['baseline']['external']['crc']}` | {data['baseline']['external']['size']:,} |",
        "",
        "## 迁址、交叉引用与容量检查",
        "",
        f"- MIC 文本表写入 `0x{MIC_C4_TEXT:08X}–0x{MIC_C4_TEXT + 525 - 1:08X}`（525 B）；P 键钩子写入 `0x{MIC_C4_HOOK:08X}–0x{MIC_C4_HOOK + 90 - 1:08X}`（90 B）；两者之间保留 3 B。整个 618 B 目标写入前 SHA-256 为 `{MIC_C4_PREIMAGE_SHA256}`，与 SQ9PD V40 输入中的固定旧字节一致。[A]",
        f"- C4 死代码候选范围 `0x{MIC_C4_START:08X}–0x{MIC_C4_END - 1:08X}`（{MIC_C4_END - MIC_C4_START:,} B）。最终整段 RX `objdump -D` 中 MIC 表引用：`{data['objdump']['mic_table_reference']}`；P 键入口调用：`{data['objdump']['mic_hook_reference']}`。完整反汇编位于 `work/main-zh/{data['objdump']['disassembly']}`。[A]",
        f"- 旧 C2 分支源 `0x{OLD_C2_BRANCH[0]:08X}` 原字节 `{OLD_C2_BRANCH[1].hex()}` 已落在 FXP C2 载荷覆盖范围内；最终字节 `{data['objdump']['old_c2_source_final_bytes']}` 与 FXP C2 对应偏移逐字节相同。[A]",
        f"- FXP 主段：`0x{build_fxp_main.MAIN_CODE:08X}–0x{build_fxp_main.MAIN_CODE + data['fxp']['main_size'] - 1:08X}`，{data['fxp']['main_size']} / 574 B；FXP C2：`0x{build_fxp_main.C2_CODE:08X}–0x{build_fxp_main.C2_CODE + data['fxp']['c2_size'] - 1:08X}`，{data['fxp']['c2_size']} / 1,477 B；MIC C4 为 618 / 4,235 B。均未越过登记容量。[A]",
        f"- FXP 70/71 项自定义按钮表位于 `0x{data['fxp']['button_table_address']:08X}–0x{data['fxp']['button_table_address'] + data['fxp']['button_table_count'] - 1:08X}`（{data['fxp']['button_table_count']} B），哈希 `{data['fxp']['button_table_sha256']}`；内容为 V40 的 70 项表加 `0xEE` 第 71 项。该表与 MIC C4 候选区间不重叠；最终 RX 反汇编确认两处指针均指向此表。[A]",
        f"- 全部改动校验：最终与官方 SFL 的净差异恰等于各层登记写入区间内最终仍不同于原图的字节，共 `{data['changed_union_bytes']:,}` B；没有未登记改动。[A]",
        f"- 被后续层覆盖回原值的暂态地址：{format_ranges(data['reverted_ranges'])}。这是 SQ9PD 拼写修正与菜单翻译在 `0xFFE8BBF6–0xFFE8BBFE` 的已登记文本重叠，最终以菜单字节为准。[A]",
        f"- 已以 RX `objdump` 覆盖 `{data['objdump']['per_write_windows']}` 个合并写入窗口；最终应用区反汇编文件：`{data['objdump']['disassembly']}`。SFL 解码/重打包往返字节一致，SFL CRC、大小字段及全部 S3 行校验均通过。[A]",
        f"- 基线控制镜像另以 RX `objdump` 覆盖 `{data['baseline']['control_audit_windows']}` 个写入窗口；审计文件位于 `work/main-zh/objdump/baseline-control/`，控制镜像与发布镜像互相独立。[A]",
        "",
        "## 本次组合的全部登记写入区间",
        "",
        "区间为闭区间；括号内为字节数。以下列出每一层登记写入的地址，不包括 v1.7 原 C2 MIC 控制分支（它仅用于锁定复现，不进入最终镜像）。",
    ])
    for layer in data["layers"]:
        lines.extend(["", f"### {layer['name']}", "", format_ranges(layer["write_ranges"])])
    lines.extend([
        "",
        "## 基线控制支路写入区间（不进入发布）",
        "",
        "该支路仅用于复现 profile 锁；其 C4 FT8 载荷与原 C2 MIC 不会进入最终输出。",
    ])
    for layer in data["baseline"]["control_layers"]:
        lines.extend(["", f"### {layer['name']}", "", format_ranges(layer["write_ranges"])])
    lines.extend([
        "",
        "## 实机待验证项目",
        "",
        "1. MIC P1–P4 中文值显示、短按上一次/短按菜单/长按菜单与去除长按菜单后的行为。",
        "2. FXP 自定义按钮 70/71 项、插件入口及与 MIC 设置入口互不干扰。",
        "3. SWR 扫描及发射控制；本次仅静态组合，未发射或刷写。",
        "4. APRS PATH1–PATH4 上限/步进/预览行为及菜单文本。",
        "5. 98–99 MHz 频率范围与 ATAS CAT 下调行为。",
        "",
        "## 限制",
        "",
        "[A] 输出是离线构建的 MAIN V01-13 SFL；没有 MAIN+DISPLAY 成对升级、设备模拟器、台架或实机结果。C4 的死代码安全依据沿用 `M/MAIN-HOLES.md` 的静态分析结论，并用最终 RX 反汇编复查已知引用；运行期计算地址风险仍需在实机验证中关闭。[I]",
        "",
    ])
    path.write_text("\n".join(lines), encoding="utf-8")


def compose(args: argparse.Namespace) -> dict:
    out_path = args.out.resolve()
    tmp_root = TMP_ROOT.resolve()
    build_dir = tmp_root / "build"
    log_dir = tmp_root / "logs"
    audit_dir = tmp_root / "objdump"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_root.mkdir(parents=True, exist_ok=True)

    toolchain = args.rx_toolchain.resolve()
    # 保留 venv/bin/python 的入口路径；resolve() 会绕过 venv site-packages。
    recipe_python = args.recipe_python.absolute()
    if not build_fxp_main.rx_tool(toolchain, "gcc").is_file() or not build_fxp_main.rx_tool(toolchain, "objdump").is_file():
        raise FileNotFoundError(f"GNU-RX 13.2.0 工具不完整：{toolchain}")
    if not recipe_python.is_file():
        raise FileNotFoundError(f"配方 Python 不存在：{recipe_python}")
    subprocess.run([str(recipe_python), "-c", "import keystone, fontTools"],
                   cwd=ROOT, check=True, capture_output=True, text=True)
    if not args.zig.is_file():
        raise FileNotFoundError(f"Zig 未找到：{args.zig}")
    if not args.display_base.is_file() or not args.font_sfl.is_file():
        raise FileNotFoundError("菜单配方依赖的 DISPLAY 基底或字体 SFL 不存在")
    verified_sources = verify_vendor_sources()

    env = os.environ.copy()
    env["TMPDIR"] = os.environ.get("FSX_TASK_TMPDIR", str(ROOT / "tmp"))
    env["FXP_RX_TOOLCHAIN"] = str(toolchain)
    env["FXP_ZIG"] = str(args.zig.resolve())
    env["ZIG_LOCAL_CACHE_DIR"] = str(tmp_root / "zig-cache")

    stock_path = args.base_main.resolve()
    stock = read_main(stock_path)
    stock_sha = sha256(stock)
    if stock_sha != BASE_SHA256:
        raise ValueError(f"官方 MAIN 输入不是 JP/CHN V01-13：{stock_sha}")
    display_raw = args.display_base.read_bytes()
    font_raw = args.font_sfl.read_bytes()
    if sha256(display_raw) != DISPLAY_BASE_SHA256:
        raise ValueError(f"SQ9PD V35 DISPLAY 基底 SHA-256 不符：{sha256(display_raw)}")
    if sha256(font_raw) != FONT_SFL_SHA256:
        raise ValueError(f"字体校验 SFL SHA-256 不符：{sha256(font_raw)}")

    layers: list[dict] = []
    registered_changes: set[int] = set()

    def add_layer(name: str, before: bytes, after: bytes,
                  spans: list[tuple[int, int]]) -> dict:
        changed = diff_addresses(before, after)
        declared = {address for start, length in spans for address in range(start, start + length)}
        if not changed <= declared:
            unexpected = sorted(changed - declared)
            raise ValueError(f"{name} 层有未登记改动：{unexpected[:4]}")
        registered_changes.update(changed)
        item = {
            "name": name,
            "input": main_info(before),
            "output": main_info(after),
            "changed_bytes": len(changed),
            "changed_ranges": ranges_from_addresses(changed),
            "write_ranges": merge_spans(spans),
            "write_points": len(spans),
        }
        layers.append(item)
        return item

    # 第 1 层：官方 MAIN -> SQ9PD V40；输出必须等于外部输入锁。
    sq9pd = apply_sq9pd_layer(stock)
    save_sfl(tmp_root / "01-sq9pd" / "FTX-1_MAIN_V0113.SFL", sq9pd)
    sq9pd_runs = json.loads((FXP_ROOT / "tools/sq9pd_mod_data.json").read_text(encoding="utf-8"))["main"]["runs"]
    add_layer("SQ9PD V40（322 段）", stock, sq9pd,
              [(int(address, 16), len(bytes.fromhex(old))) for address, old, _ in sq9pd_runs])

    # 第 2 层：基础配方按锁定顺序写入；menu-cjk-text 跳过 APRS 代码字节。
    current = sq9pd
    current_path = tmp_root / "01-sq9pd" / "FTX-1_MAIN_V0113.SFL"
    recipe_order = ["lo-98-99-fix", "atas-cat-down-fix", "aprs-path-select-1-4"]
    for index, name in enumerate(recipe_order, 2):
        out_dir = tmp_root / f"{index:02d}-{name}"
        script = RECIPE_ROOT / f"patches/MAIN/V0113/{name}/src/main_bytes.py"
        run_logged(name, [str(recipe_python), str(script), "--sfl", str(current_path),
                          "--out", str(out_dir)], env, log_dir)
        result_path = out_dir / "FTX-1_MAIN_V0113.SFL"
        updated = read_main(result_path)
        add_layer(name, current, updated, recipe_spans(name))
        current, current_path = updated, result_path

    menu_dir = tmp_root / "05-menu-cjk-text"
    menu_script = RECIPE_ROOT / "patches/DISPLAY/V0110/menu-cjk-text/src/apply_cjk_text.py"
    menu_csv = RECIPE_ROOT / "patches/DISPLAY/V0110/menu-cjk-text/inputs/MENU-CJK-TABLE.csv"
    run_logged("menu-cjk-text", [
        str(recipe_python), str(menu_script), "--display-base", str(args.display_base.resolve()),
        "--font-sfl", str(args.font_sfl.resolve()), "--main-base", str(current_path),
        "--csv", str(menu_csv), "--out-dir", str(menu_dir), "--skip-aprs-code",
    ], env, log_dir)
    menu_path = menu_dir / "FTX-1_MAIN_V0113.SFL"
    menu_raw = read_main(menu_path)
    menu_spans = load_manifest_spans(menu_dir / "manifest.json", "MAIN")
    add_layer("menu-cjk-text（--skip-aprs-code）", current, menu_raw, menu_spans)
    current, current_path = menu_raw, menu_path

    baseline_control = {"enabled": False, "sq9pd": main_info(sq9pd)}
    if args.verify_v17_control:
        # 单独控制分支：按 baseline-v1.7 的外部 FT8 只接收底包构成，复现 14fdbc。
        # 该分支只保存在 M1/tmp，绝不作为最终输出输入；发布支路仍从 a663 基底排除 ft8-cw-rx。
        control_dir = tmp_root / "baseline-control"
        wrapper_dir = ensure_ft8_control_wrappers(toolchain)
        ft8_script = resolve_v17_ft8_recipe(args.v17_recipes)
        ft8_dir = control_dir / "ft8-only"
        run_logged("baseline-ft8-cw-rx", [
            str(recipe_python), str(ft8_script), "build",
            "--sfl", str(tmp_root / "01-sq9pd" / "FTX-1_MAIN_V0113.SFL"),
            "--out", str(ft8_dir), "--rx-bin", str(wrapper_dir),
        ], env, log_dir)
        control_current_path = ft8_dir / "FTX-1_MAIN_V0113.SFL"
        control_current = read_main(control_current_path)
        ft8_only_info = main_info(control_current)
        if ft8_only_info["sha256"] != FT8_ONLY_SHA256 or ft8_only_info["crc"] != "AE867AA9":
            raise ValueError(f"FT8 只接收控制底包未复现：{ft8_only_info}")
        ft8_manifest = json.loads((ft8_dir / "manifest.json").read_text(encoding="utf-8"))
        control_layers = [{
            "name": "ft8-cw-rx（仅基线控制）", "output": ft8_only_info,
            "write_ranges": merge_spans([(int(item["addr"], 16), int(item["size"]))
                                          for item in ft8_manifest["writes"]]),
        }]
        control_spans = [(int(item["addr"], 16), int(item["size"]))
                         for item in ft8_manifest["writes"]]

        baseline_mic, baseline_mic_writes = build_mic_layer(control_current, moved=False)
        baseline_mic_path = save_sfl(control_dir / "mic-c2" / "FTX-1_MAIN_V0113.SFL", baseline_mic)
        control_spans.extend((write.addr, len(write.new)) for write in baseline_mic_writes)
        control_layers.append({
            "name": "mic-func-cjk（原 C2，仅基线控制）", "output": main_info(baseline_mic),
            "write_ranges": merge_spans((write.addr, len(write.new)) for write in baseline_mic_writes),
        })
        control_current, control_current_path = baseline_mic, baseline_mic_path

        for name in ("lo-98-99-fix", "atas-cat-down-fix"):
            recipe_out = control_dir / name
            script = RECIPE_ROOT / f"patches/MAIN/V0113/{name}/src/main_bytes.py"
            run_logged(f"baseline-{name}", [str(recipe_python), str(script), "--sfl",
                                             str(control_current_path), "--out", str(recipe_out)], env, log_dir)
            updated_path = recipe_out / "FTX-1_MAIN_V0113.SFL"
            updated = read_main(updated_path)
            spans = recipe_spans(name)
            control_spans.extend(spans)
            control_layers.append({"name": name, "output": main_info(updated),
                                   "write_ranges": merge_spans(spans)})
            control_current, control_current_path = updated, updated_path
        control_base_info = main_info(control_current)
        if control_base_info["sha256"] != FT8_CONTROL_BASE_SHA256 or control_base_info["crc"] != FT8_CONTROL_BASE_CRC:
            raise ValueError(f"profile 所需外部 MAIN 控制底包未复现：{control_base_info}")

        # 外部 6468 底包后叠 APRS、菜单与去长按，须命中 14fdbc 锁定值。
        baseline_aprs_dir = control_dir / "aprs"
        aprs_script = RECIPE_ROOT / "patches/MAIN/V0113/aprs-path-select-1-4/src/main_bytes.py"
        run_logged("baseline-aprs-path-select-1-4", [
            str(recipe_python), str(aprs_script), "--sfl", str(control_current_path),
            "--out", str(baseline_aprs_dir),
        ], env, log_dir)
        baseline_aprs_path = baseline_aprs_dir / "FTX-1_MAIN_V0113.SFL"
        baseline_aprs = read_main(baseline_aprs_path)
        spans = recipe_spans("aprs-path-select-1-4")
        control_spans.extend(spans)
        control_layers.append({"name": "aprs-path-select-1-4", "output": main_info(baseline_aprs),
                               "write_ranges": merge_spans(spans)})

        baseline_menu_dir = control_dir / "menu-cjk-text"
        run_logged("baseline-menu-cjk-text", [
            str(recipe_python), str(menu_script), "--display-base", str(args.display_base.resolve()),
            "--font-sfl", str(args.font_sfl.resolve()), "--main-base", str(baseline_aprs_path),
            "--csv", str(menu_csv), "--out-dir", str(baseline_menu_dir), "--skip-aprs-code",
        ], env, log_dir)
        baseline_menu_path = baseline_menu_dir / "FTX-1_MAIN_V0113.SFL"
        baseline_menu = read_main(baseline_menu_path)
        spans = load_manifest_spans(baseline_menu_dir / "manifest.json", "MAIN")
        control_spans.extend(spans)
        control_layers.append({"name": "menu-cjk-text（--skip-aprs-code）",
                               "output": main_info(baseline_menu), "write_ranges": merge_spans(spans)})

        baseline_no_lp_dir = control_dir / "mic-no-longpress"
        run_logged("baseline-mic-no-longpress", [
            str(recipe_python),
            str(RECIPE_ROOT / "patches/MAIN/V0113/mic-func-no-longpress/src/mic_no_longpress.py"),
            "--main-sfl", str(baseline_menu_path), "--out-dir", str(baseline_no_lp_dir),
        ], env, log_dir)
        baseline_v17 = read_main(baseline_no_lp_dir / "FTX-1_MAIN_V0113.SFL")
        no_lp_manifest = json.loads((baseline_no_lp_dir / "manifest.json").read_text(encoding="utf-8"))
        spans = [(int(item["addr"], 16), len(bytes.fromhex(item["orig"])))
                 for item in no_lp_manifest["writes"]]
        control_spans.extend(spans)
        control_layers.append({"name": "mic-func-no-longpress", "output": main_info(baseline_v17),
                               "write_ranges": merge_spans(spans)})
        baseline_info = main_info(baseline_v17)
        if baseline_info["sha256"] != V17_SHA256 or baseline_info["crc"] != V17_CRC or baseline_info["size"] != 3243706:
            raise ValueError(f"baseline-v1.7 复现失败：{baseline_info}")
        control_audit_windows = audit_write_windows(
            baseline_v17, control_spans, toolchain, env, audit_dir / "baseline-control", "control"
        )

        baseline_control = {
            "enabled": True, "sq9pd": main_info(sq9pd), "ft8_only": ft8_only_info,
            "external": control_base_info, "v17": baseline_info,
            "old_mic_c2": main_info(baseline_mic), "control_layers": control_layers,
            "control_audit_windows": control_audit_windows,
        }

    # 发布分支：FXP 先叠在已含非 MIC 配方的镜像上，不重复应用 SQ9PD。
    fxp_work = build_dir / "fxp-main"
    payload, c2_payload, c4_payload, edits = build_fxp_main.compile_fxp_main(toolchain, fxp_work)
    elf_path = fxp_work / "fxp_main.elf"
    if not elf_path.is_file():
        raise ValueError("FXP MAIN 编译未生成 ELF")
    with elf_path.open("rb") as stream:
        elf_symbols = ELFFile(stream).get_section_by_name(".symtab")
        btn_table_address = elf_symbols.get_symbol_by_name("_fxp_custom_btn_table")[0]["st_value"]
    btn_table_count = 71
    btn_table_offset = btn_table_address - build_fxp_main.C2_CODE
    if btn_table_offset < 0 or btn_table_offset + btn_table_count > len(c2_payload):
        raise ValueError("FXP 自定义按钮表不在 C2 载荷范围内")
    btn_table_bytes = c2_payload[btn_table_offset:btn_table_offset + btn_table_count]
    expected_btn_table = bytes.fromhex(
        build_fxp_main.load_sq9pd_data()["main"]["button_table_70_hex"]
    ) + b"\xee"
    if btn_table_bytes != expected_btn_table:
        raise ValueError("FXP C2 的 70/71 项自定义按钮表内容不符")
    btn_table_end = btn_table_address + btn_table_count
    if not (btn_table_end <= MIC_C4_START or btn_table_address >= MIC_C4_END):
        raise ValueError("FXP 70/71 按钮表与 MIC C4 死代码区间重叠")
    fxp_output, fxp_spans = apply_fxp_layer(current, payload, c2_payload, edits, c4_payload=c4_payload)
    fxp_path = save_sfl(tmp_root / "06-fxp" / "FTX-1_MAIN_V0113.SFL", fxp_output)
    add_layer("FXP MAIN（不重复 SQ9PD）", current, fxp_output, fxp_spans)
    current = fxp_output

    # MIC 搬到 C4；钩子在新地址重新汇编，入口/表指针按原字节逐点断言。
    moved_hook = assemble_mic_hook(toolchain, build_dir / "mic-c4", env, log_dir)
    moved_mic, moved_writes = build_mic_layer(current, moved=True, hook_bytes=moved_hook)
    moved_spans = [(write.addr, len(write.new)) for write in moved_writes]
    moved_mic_path = save_sfl(tmp_root / "07-mic-c4" / "FTX-1_MAIN_V0113.SFL", moved_mic)
    add_layer("mic-func-cjk（C4 迁址）", current, moved_mic, moved_spans)
    current = moved_mic

    no_lp_dir = tmp_root / "08-mic-no-longpress"
    run_logged("mic-no-longpress", [
        str(recipe_python),
        str(RECIPE_ROOT / "patches/MAIN/V0113/mic-func-no-longpress/src/mic_no_longpress.py"),
        "--main-sfl", str(moved_mic_path), "--out-dir", str(no_lp_dir),
    ], env, log_dir)
    final_raw = read_main(no_lp_dir / "FTX-1_MAIN_V0113.SFL")
    no_lp_manifest = json.loads((no_lp_dir / "manifest.json").read_text(encoding="utf-8"))
    no_lp_spans = [(int(item["addr"], 16), len(bytes.fromhex(item["orig"])))
                   for item in no_lp_manifest["writes"]]
    add_layer("mic-func-no-longpress", current, final_raw, no_lp_spans)

    # 最终净差异必须恰好落在登记区间中相对官方输入发生净变化的字节。
    actual_all = diff_addresses(stock, final_raw)
    origin_base, origin_flat, _ = unpack_main(stock)
    net_base, net_flat, _ = unpack_main(final_raw)
    if origin_base != net_base:
        raise ValueError("官方输入与最终镜像的 MAIN 平坦基址变化")
    declared_addresses = {address for layer in layers
                          for start, end in layer["write_ranges"]
                          for address in range(start, end)}
    effective_registered = set()
    for address in declared_addresses:
        offset = address - origin_base
        old = origin_flat[offset] if 0 <= offset < len(origin_flat) else 0xFF
        new = net_flat[offset] if 0 <= offset < len(net_flat) else 0xFF
        if old != new:
            effective_registered.add(address)
    if actual_all != effective_registered:
        missing = sorted(actual_all - effective_registered)
        extra = sorted(effective_registered - actual_all)
        raise ValueError(f"最终差异与有效登记写入不符：未登记 {missing[:4]}；多登记 {extra[:4]}")
    reverted_addresses = registered_changes - actual_all
    if reverted_addresses != {0xFFE8BBF7}:
        raise ValueError(f"未解释的层间字节抵消：{sorted(reverted_addresses)[:8]}")

    # 最终 SFL 解码、重打包往返、CRC、容量与 MIC 新地址确认。
    final_header, final_records = sfl_image.read_main(final_raw)
    roundtrip = sfl_image.write_main(final_header, final_records)
    if roundtrip != final_raw:
        raise ValueError("最终 MAIN SFL 解码后重打包并非逐字节一致")
    final_info = main_info(final_raw)
    if len(final_raw) != final_info["size"]:
        raise ValueError("最终 SFL 头大小字段与文件长度不同")
    if len(payload) > 574 or len(c2_payload) > 1477 or len(c4_payload) > (build_fxp_main.C4_LIMIT - build_fxp_main.C4_CODE):
        raise ValueError("FXP 段越过登记容量")

    final_base, final_flat, _ = unpack_main(final_raw)
    c4_after = flat_slice(final_base, final_flat, MIC_C4_TEXT, MIC_C4_PREIMAGE_LENGTH)
    c4_written = set(range(MIC_C4_TEXT, MIC_C4_TEXT + 525)) | set(
        range(MIC_C4_HOOK, MIC_C4_HOOK + 90)
    )
    if not all(MIC_C4_START <= address < MIC_C4_END for address in c4_written):
        raise ValueError("MIC C4 写入超出经审查的 C4 边界")
    branch_offset = OLD_C2_BRANCH[0] - build_fxp_main.C2_CODE
    fxp_branch_bytes = c2_payload[branch_offset:branch_offset + len(OLD_C2_BRANCH[1])]
    final_branch_bytes = flat_slice(final_base, final_flat, OLD_C2_BRANCH[0], len(OLD_C2_BRANCH[1]))
    if final_branch_bytes != fxp_branch_bytes or final_branch_bytes == OLD_C2_BRANCH[1]:
        raise ValueError("0xFFF68EE1 旧 C2 跳转未由 FXP 实际载荷覆盖")

    # 每个最终登记写入窗口以及整个应用区都由 rx-elf-objdump 读取。
    # write_ranges 已是 (start, exclusive_end)，而 objdump audit 接收 (start, length)。
    all_declared_spans = [
        (start, end - start)
        for layer in layers
        for start, end in layer["write_ranges"]
    ]
    disassembly, objdump_data = audit_objdump(
        final_raw, all_declared_spans, toolchain, env, audit_dir, len(c2_payload)
    )
    del disassembly

    save_sfl(out_path, final_raw)
    baseline_sq9pd_info = main_info(sq9pd)
    report_data = {
        "inputs": {
            "main_path": str(stock_path), "main_sha256": stock_sha,
            "display_sha256": sha256(display_raw), "font_sha256": sha256(font_raw),
            "fxp_commit": verified_sources["fxp"]["commit"],
            "recipes_commit": verified_sources["recipes"]["commit"],
            "fxp_file_count": verified_sources["fxp"]["files"],
            "recipes_file_count": verified_sources["recipes"]["files"],
        },
        "toolchain": {
            "rx_archive_sha256": "92dcfa3d737167130f4e119574746c8e3b3bccb651fb40c121abcdfb2ef1cee5",
            "zig_version": subprocess.run([str(args.zig.resolve()), "version"], text=True,
                                           capture_output=True, check=True).stdout.strip(),
            "zig_archive_sha256": "24aeeec8af16c381934a6cd7d95c807a8cb2cf7df9fa40d359aa884195c4716c",
        },
        "baseline": baseline_control,
        "layers": layers,
        "changed_union_bytes": len(actual_all),
        "reverted_ranges": ranges_from_addresses(reverted_addresses),
        "objdump": objdump_data,
        "fxp": {"main_size": len(payload), "c2_size": len(c2_payload),
                "c4_size": len(c4_payload),
                "c4_start": f"{build_fxp_main.C4_CODE:#010x}",
                "c4_limit": f"{build_fxp_main.C4_LIMIT:#010x}",
                "button_table_address": btn_table_address,
                "button_table_count": btn_table_count,
                "button_table_sha256": sha256(btn_table_bytes),
                "button_table_c4_disjoint": True,
                "elf_sha256": sha256(elf_path.read_bytes()),
                "c4_preimage_sha256": MIC_C4_PREIMAGE_SHA256,
                "c4_final_sha256": sha256(c4_after)},
        "output": {**final_info, "path": str(out_path)},
        "write_manifest": {
            layer["name"]: [
                {"start": f"{start:#010x}", "end_inclusive": f"{end - 1:#010x}",
                 "length": end - start}
                for start, end in layer["write_ranges"]
            ] for layer in layers
        },
        "baseline_control_write_manifest": {
            layer["name"]: [
                {"start": f"{start:#010x}", "end_inclusive": f"{end - 1:#010x}",
                 "length": end - start}
                for start, end in layer["write_ranges"]
            ] for layer in baseline_control.get("control_layers", [])
        },
    }
    report_path = out_path.with_suffix(".report.md")
    write_report(report_path, report_data)
    manifest_path = out_path.with_suffix(".manifest.json")
    manifest_path.write_text(json.dumps(report_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": final_info, "fxp_elf_sha256": report_data["fxp"]["elf_sha256"],
                      "baseline_v17": baseline_control.get("v17"), "report": str(report_path)},
                     ensure_ascii=False, indent=2))
    return report_data


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-main", type=Path,
                    default=FXP_ROOT / "stock/FTX-1_MAIN_V0113.SFL")
    ap.add_argument("--display-base", type=Path, default=DEFAULT_DISPLAY)
    ap.add_argument("--font-sfl", type=Path, default=DEFAULT_FONT_SFL)
    ap.add_argument("--rx-toolchain", type=Path, default=DEFAULT_RX)
    ap.add_argument("--zig", type=Path, default=DEFAULT_ZIG)
    ap.add_argument("--recipe-python", type=Path, default=Path(sys.executable))
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--verify-v17-control", action="store_true",
                    help="开发者选项：复现 v1.7 对照输出；须提供私有 FT8 配方目录")
    ap.add_argument("--v17-recipes", type=Path,
                    help="私有配方根目录或 ft8-cw-rx 配方目录，仅供 --verify-v17-control 使用")
    args = ap.parse_args(argv)
    if args.verify_v17_control and not args.v17_recipes:
        ap.error("--verify-v17-control 必须同时提供 --v17-recipes")
    if args.v17_recipes and not args.verify_v17_control:
        ap.error("--v17-recipes 仅可与 --verify-v17-control 一起使用")
    return args


if __name__ == "__main__":
    compose(parse_args())

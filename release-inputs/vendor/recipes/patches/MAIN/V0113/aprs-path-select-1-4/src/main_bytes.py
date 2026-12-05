#!/usr/bin/env python3
"""按虚拟地址改写 MAIN V0113 SFL 中已有的 S-Record 数据字节（等长，不追加记录）。

每个写入点先比对原字节，任何一处不符即退出；产物用原 576 字节头重新封装，
并回读校验写入字节与 SFL CRC。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools" / "sfl_tool.py").exists())
sys.path.insert(0, str(ROOT / "tools"))
import sfl_tool  # noqa: E402

ADDR_LEN = {"1": 2, "2": 3, "3": 4}


def patch_payload(payload: bytes, addr: int, orig: bytes, new: bytes) -> bytes:
    """在 ASCII S-Record 文本里定位 addr，替换数据字节，保持行长与记录顺序。"""
    done = 0
    out = []
    for line in payload.splitlines(keepends=True):
        if not line.startswith(b"S") or chr(line[1]) not in ADDR_LEN:
            out.append(line)
            continue
        rec = bytes.fromhex(line[2:].decode("ascii"))
        if (sum(rec[:-1]) + rec[-1]) & 0xFF != 0xFF:
            raise SystemExit(f"S-Record 校验和错误：{line[:16]!r}")
        al = ADDR_LEN[chr(line[1])]
        base = int.from_bytes(rec[1:1 + al], "big")
        data = bytearray(rec[1 + al:-1])
        if done < len(orig) and base <= addr + done < base + len(data):
            off = addr + done - base
            take = min(len(data) - off, len(orig) - done)
            if data[off:off + take] != orig[done:done + take]:
                raise SystemExit(
                    f"0x{addr + done:08X} 原字节不符：{data[off:off + take].hex()} != {orig[done:done + take].hex()}")
            data[off:off + take] = new[done:done + take]
            done += take
            body = rec[1:1 + al] + bytes(data)
            rec = bytes([len(body) + 1]) + body
            rec += bytes([0xFF - (sum(rec) & 0xFF)])
            ending = line[len(line.rstrip(b"\r\n")):]
            out.append(b"S" + line[1:2] + rec.hex().upper().encode("ascii") + ending)
        else:
            out.append(line)
    if done != len(orig):
        raise SystemExit(f"0x{addr:08X}+{len(orig)} 未被任一记录覆盖（已写 {done} B）")
    return b"".join(out)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sfl", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--writes", type=Path, default=Path(__file__).with_name("writes.json"),
                    help="写入表 JSON：addr/orig/new/purpose")
    ap.add_argument("--patch-json", type=Path, default=Path(__file__).parents[1] / "patch.json")
    args = ap.parse_args(argv)

    spec = json.loads(args.patch_json.read_text(encoding="utf-8"))
    writes = json.loads(args.writes.read_text(encoding="utf-8"))
    raw = args.sfl.read_bytes()
    # 每个写入点的原字节由 patch_payload 逐点校验；整体哈希只在输入恰为官方基线时比对，
    # 以便配方叠在其它配方（SQ9PD、FT8、菜单文本）的输出上。
    is_baseline = hashlib.sha256(raw).hexdigest() == spec["baseline"]["sfl_sha256"]
    payload, info = sfl_tool.unpack_sfl(raw)
    if info["tag"] != "MC" or not info["crc_matches"]:
        raise SystemExit(f"{args.sfl}: tag/CRC 不符")
    for w in writes:
        addr = int(w["addr"], 16)
        orig, new = bytes.fromhex(w["orig"]), bytes.fromhex(w["new"])
        if len(orig) != len(new):
            raise SystemExit(f"{w['addr']}: 原/新长度不同")
        payload = patch_payload(payload, addr, orig, new)
    out = sfl_tool.pack_sfl(raw[:sfl_tool.HEADER_SIZE], payload, "MC")
    out_name = args.out / "FTX-1_MAIN_V0113.SFL"
    out_name.parent.mkdir(parents=True, exist_ok=True)
    out_name.write_bytes(out)
    back, back_info = sfl_tool.unpack_sfl(out)
    if back != payload or not back_info["crc_matches"]:
        raise SystemExit("产物回读不一致")
    print(f"{out_name} {hashlib.sha256(out).hexdigest()} CRC {back_info['declared_crc']}"
          f"{'' if is_baseline else '（非官方基线输入：已按写入点原字节校验）'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

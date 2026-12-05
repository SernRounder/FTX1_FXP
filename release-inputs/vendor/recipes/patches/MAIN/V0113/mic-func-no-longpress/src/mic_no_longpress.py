#!/usr/bin/env python3
"""v1.4: drop the "长按菜单" (long-press menu) item from the five MAIN MIC P
menus by decrementing the per-menu item value 24 -> 23.

Each site is a 3-byte field in a repeated menu record; the tool checks the
exact original bytes before writing and refuses on any mismatch.  Run it on the
MAIN SFL that already carries the CJK text layer.

    0xFFF21B37 / 0xFFF21BA7 / 0xFFF21C17 / 0xFFF21C87   3d 85 18 -> 3d 85 17
    0xFFF12E92 / 0xFFF12EA6 / 0xFFF12EBA / 0xFFF12ECE   75 42 18 -> 75 42 17
    0xFFF07ADB                                          75 51 19 -> 75 51 18
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

REPO = next(q for q in Path(__file__).resolve().parents if (q / "patches").is_dir())
ACT = REPO / "patches/DISPLAY/V0110/menu-cjk-text/src/apply_cjk_text.py"
spec = importlib.util.spec_from_file_location("act", ACT)
act = importlib.util.module_from_spec(spec)
sys.modules["act"] = act
spec.loader.exec_module(act)

PATCHES = [
    # (addr, orig, new, note)
    *[(a, bytes.fromhex("3d8518"), bytes.fromhex("3d8517"), "MIC P 菜单项值 24->23")
      for a in (0xFFF21B37, 0xFFF21BA7, 0xFFF21C17, 0xFFF21C87)],
    *[(a, bytes.fromhex("754218"), bytes.fromhex("754217"), "MIC P 菜单项值 24->23")
      for a in (0xFFF12E92, 0xFFF12EA6, 0xFFF12EBA, 0xFFF12ECE)],
    (0xFFF07ADB, bytes.fromhex("755119"), bytes.fromhex("755118"), "MIC 菜单项值 25->24"),
]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--main-sfl", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    args = ap.parse_args(argv)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    sfl = args.main_sfl.read_bytes()
    payload, info = act.sfl_unpack(sfl)
    if info["tag"] != "MC":
        raise ValueError(f"MAIN SFL tag {info['tag']} != MC")
    img = act.SRecImage(payload)

    for addr, orig, new, note in PATCHES:
        cur = img.read(addr, len(orig))
        if cur != orig:
            raise ValueError(f"{addr:#x} 原字节不符：{cur.hex()} != {orig.hex()}"
                             f"（可能已打过本补丁）")
    for addr, orig, new, note in PATCHES:
        img.write(addr, new)

    new_payload = img.serialize()
    new_sfl = act.sfl_pack(sfl[:act.HEADER_SIZE], new_payload, "MC")
    chk, chk_info = act.sfl_unpack(new_sfl)
    if chk != new_payload:
        raise ValueError("MAIN SFL 往返不一致")
    chk_img = act.SRecImage(chk)
    for addr, orig, new, note in PATCHES:
        got = chk_img.read(addr, len(new))
        if got != new:
            raise ValueError(f"{addr:#x} 写入后字节不符：{got.hex()}")

    manifest = {
        "tool": "mic_no_longpress.py",
        "input": {"path": str(args.main_sfl), "sha256": hashlib.sha256(sfl).hexdigest(),
                  "crc": info["crc"]},
        "output": {"path": "FTX-1_MAIN_V0113.SFL",
                   "sha256": hashlib.sha256(new_sfl).hexdigest(),
                   "size": len(new_sfl), "crc": chk_info["crc"]},
        "writes": [{"addr": f"{a:#x}", "orig": o.hex(), "new": n.hex(), "note": note}
                   for a, o, n, note in PATCHES],
        "changed_bytes": len(PATCHES),
    }
    (args.out_dir / "FTX-1_MAIN_V0113.SFL").write_bytes(new_sfl)
    (args.out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(manifest["output"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

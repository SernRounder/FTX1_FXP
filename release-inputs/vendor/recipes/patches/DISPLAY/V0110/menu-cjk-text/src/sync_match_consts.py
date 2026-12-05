#!/usr/bin/env python3
"""Keep DISPLAY's menu-matching constants equal to MAIN's (translated) menu text.

DISPLAY V0110 recognises the FIRMWARE UPDATE row by strcmp() of the current
menu group name and item title against two pool constants:
  0x604C6834: strcmp(group, 0x606BF60E "EXTENSION SETTING   ")  (20 B + NUL)
  0x604C68F4: strcmp(title, 0x606BF623 "FIRMWARE UPDATE      ") (21 B + NUL)
When MAIN translates those fields the comparison fails and the update page
never opens.  This tool copies the exact MAIN field bytes into the DISPLAY
constants (same length, NUL kept), so the translated menu still matches.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = next(q for q in Path(__file__).resolve().parents if (q / "tools" / "sfl_tool.py").exists())
sys.path.insert(0, str(REPO / "tools"))
from sfl_tool import pack_sfl, unpack_sfl  # noqa: E402

DISPLAY_BASE = 0x60400000
PAIRS = [
    # (DISPLAY const addr, length, original English, MAIN field addr)
    (0x606BF60E, 20, b"EXTENSION SETTING   ", 0xFFE86468 + 20 * 4),
    (0x606BF623, 21, b"FIRMWARE UPDATE      ", 0xFFE8D17D),
]


def srec_map(payload: bytes) -> dict[int, int]:
    m: dict[int, int] = {}
    for line in payload.decode("ascii", "replace").split():
        if line.startswith("S3"):
            n = int(line[2:4], 16)
            a = int(line[4:12], 16)
            for i, b in enumerate(bytes.fromhex(line[12:12 + 2 * (n - 5)])):
                m[a + i] = b
    return m


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--display-sfl", required=True, type=Path)
    ap.add_argument("--main-sfl", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    args = ap.parse_args(argv)

    raw = args.display_sfl.read_bytes()
    disp, info = unpack_sfl(raw)
    disp = bytearray(disp)
    main_map = srec_map(unpack_sfl(args.main_sfl.read_bytes())[0])

    writes = []
    for addr, length, english, main_addr in PAIRS:
        off = addr - DISPLAY_BASE
        cur = bytes(disp[off:off + length + 1])
        if cur != english + b"\0":
            raise SystemExit(f"0x{addr:08X}: DISPLAY 常量不是原厂英文：{cur!r}")
        field = bytes(main_map[main_addr + i] for i in range(length))
        if 0 in field:
            raise SystemExit(f"MAIN 0x{main_addr:08X} 字段含 NUL，无法作为 strcmp 常量")
        disp[off:off + length] = field
        writes.append({"addr": f"0x{addr:08X}", "length": length, "orig": english.hex(),
                       "new": field.hex(), "main_field": f"0x{main_addr:08X}"})

    out = pack_sfl(raw[:576], bytes(disp), info["tag"])
    if unpack_sfl(out)[0] != bytes(disp):
        raise SystemExit("SFL 往返不一致")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / args.display_sfl.name).write_bytes(out)
    manifest = {"tool": "sync_match_consts.py", "input": hashlib.sha256(raw).hexdigest(),
                "main": hashlib.sha256(args.main_sfl.read_bytes()).hexdigest(),
                "output": hashlib.sha256(out).hexdigest(), "writes": writes}
    (args.out_dir / "match-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

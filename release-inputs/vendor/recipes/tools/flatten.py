"""把 SFL 解码载荷展开成平坦镜像 flat.bin（S-Record 按地址铺开、空隙填 0xFF；ASCII-HEX 直接解码）。

用法: python -I tools/flatten.py <payload.bin> <flat.bin>
输出 flat.bin 与 flat.json（base、size、sha256、来源格式）。DISPLAY/IFDSP 载荷本身就是平坦镜像，不需要本工具。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ADDR_LEN = {"1": 2, "2": 3, "3": 4}


def srec_to_flat(text: bytes) -> tuple[int, bytes]:
    chunks = []
    for line in text.splitlines():
        if not line.startswith(b"S") or chr(line[1]) not in ADDR_LEN:
            continue
        rec = bytes.fromhex(line[2:].decode("ascii"))
        if (sum(rec[:-1]) + rec[-1]) & 0xFF != 0xFF:
            raise SystemExit(f"S-Record 校验和错误: {line[:20]!r}")
        al = ADDR_LEN[chr(line[1])]
        chunks.append((int.from_bytes(rec[1:1 + al], "big"), rec[1 + al:-1]))
    lo = min(a for a, _ in chunks)
    hi = max(a + len(d) for a, d in chunks)
    img = bytearray(b"\xff" * (hi - lo))
    for a, d in chunks:
        img[a - lo:a - lo + len(d)] = d
    return lo, bytes(img)


def main(argv: list[str]) -> int:
    src, dst = Path(argv[0]), Path(argv[1])
    data = src.read_bytes()
    if data.startswith(b"S0"):
        base, flat, kind = *srec_to_flat(data), "srecord"
    elif re.fullmatch(rb"[0-9A-Fa-f\s]+", data):
        base, flat, kind = 0, bytes.fromhex(re.sub(rb"\s", b"", data).decode("ascii")), "ascii-hex"
    else:
        raise SystemExit(f"{src}: 已是二进制载荷，无需展开")
    dst.write_bytes(flat)
    meta = {"source": str(src), "format": kind, "base": f"{base:#x}", "size": len(flat),
            "sha256": hashlib.sha256(flat).hexdigest()}
    dst.with_suffix(".json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(meta))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

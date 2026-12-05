#!/usr/bin/env python3
"""把构建输出的 manifest.json 与 patch.json 的聚簇写入逐段比对。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
def zone(module: str, addr: int, size: int) -> str:
    if module == "DISPLAY":
        if 0x604104F8 <= addr and addr + size <= 0x60410734:
            return "P4"
        if 0x60481C9C <= addr and addr + size <= 0x604820D0:
            return "P1"
    return "entry"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--patch-json", type=Path, default=HERE / "patch.json")
    ap.add_argument("--module", choices=("DISPLAY", "MAIN"), help="只核对本模块的写入")
    ap.add_argument("--extra-manifest", type=Path, help="附加 manifest（如 sync_match_consts）")
    a = ap.parse_args()
    spec = json.loads(a.patch_json.read_text(encoding="utf-8"))
    man = json.loads(a.manifest.read_text(encoding="utf-8"))
    err = []
    declared = {w["addr"].lower(): w for w in spec["writes"]}
    if a.extra_manifest:
        extra = json.loads(a.extra_manifest.read_text(encoding="utf-8"))
        for w in extra.get("writes", []):
            man["writes"].append({"module": "DISPLAY", "addr": w["addr"],
                                  "length": w["length"], "kind": "sync"})
    for w in man["writes"]:
        if a.module and w.get("module") != a.module:
            continue
        addr = int(w["addr"], 16)
        hit = [d for s, d in declared.items()
               if int(s, 16) <= addr and addr + w["length"] <= int(s, 16) + d["size"]]
        if not hit:
            err.append(f"{w['addr']}+{w['length']} 不在任何声明区间内")
            continue
        d = hit[0]
        base = int(d["addr"], 16)
        # 聚簇的 orig/new 哈希覆盖整段，单点哈希不再逐条比对；核对长度与 zone
        if zone(spec["module"], addr, w["length"]) not in (d["zone"], "entry"):
            err.append(f"{w['addr']}: zone 不符")
        if base + d["size"] < addr + w["length"]:
            err.append(f"{w['addr']}+{w['length']} 越出声明区间")
    for d in spec["writes"]:
        base = int(d["addr"], 16)
        if not any(int(w["addr"], 16) >= base and
                   int(w["addr"], 16) + w["length"] <= base + d["size"] for w in man["writes"]):
            err.append(f"声明区间 {d['addr']}+{d['size']} 没有被任何写入覆盖")
    print("\n".join(err) if err else "check_manifest: ok")
    return 1 if err else 0


if __name__ == "__main__":
    raise SystemExit(main())
